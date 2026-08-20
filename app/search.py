# -*- coding: utf-8 -*-
"""Busca híbrida: FTS5 (exata) + vetores (semântica) com fastembed."""
import json
import re
import threading

import numpy as np

from . import config, db as dbmod

_emb = None
_dim = None
_emb_name = None
_loading = False
_lock = threading.Lock()


def _first_vec(sample):
    """Extrai o primeiro vetor de um batch do fastembed (aceita lista ou array direto)."""
    if isinstance(sample, (list, tuple)):
        sample = sample[0]
    if hasattr(sample, "ndim") and sample.ndim == 2:
        sample = sample[0]
    return sample


def get_embedder(db, force=False, wait=False):
    """Carrega o modelo. Se já estiver carregando e wait=False, retorna (None, None)."""
    global _emb, _dim, _emb_name, _loading
    if _emb is not None and not force:
        return _emb, _dim
    with _lock:
        if _emb is not None and not force:
            return _emb, _dim
        if _loading and not wait:
            return None, None
        _loading = True
    try:
        from fastembed import TextEmbedding

        name = dbmod.get_setting(db, "embed_model", config.DEFAULT_EMBED_MODEL)
        candidates = [name, config.EMBED_FALLBACK]
        try:
            for mname in TextEmbedding.list_supported_models():
                if "multilingual" in mname.lower() and mname not in candidates:
                    candidates.append(mname)
        except Exception:
            pass
        last_err = None
        for cand in candidates:
            try:
                m = TextEmbedding(model_name=cand, cache_dir=str(config.MODEL_DIR), threads=2)
                dim = int(len(_first_vec(next(m.embed(["teste"])))))
                _emb, _dim, _emb_name = m, int(dim), cand
                dbmod.set_setting(db, "embed_model", cand)
                return m, int(dim)
            except Exception as e:
                last_err = e
        raise RuntimeError(f"nenhum modelo de embedding carregou: {last_err}")
    finally:
        _loading = False


def _app_text(r) -> str:
    tags = ""
    try:
        tags = " ".join(json.loads(r["tags"] or "[]"))
    except Exception:
        pass
    return " | ".join(x for x in [r["name"], r["category"], tags, r["description"]] if x)


def reindex_app(db, app_id):
    try:
        m, dim = get_embedder(db)
    except Exception:
        return
    mode = dbmod.vec_setup(db, dim)
    row = db.execute("SELECT * FROM apps WHERE id=?", (app_id,)).fetchone()
    if not row:
        return
    vec = [float(x) for x in _first_vec(next(m.embed([_app_text(row)])))]
    dbmod.vec_upsert(db, mode, app_id, vec)


def reindex_all(db, progress=None):
    m, dim = get_embedder(db, wait=True)
    try:
        db.execute("DROP TABLE IF EXISTS app_vec")  # recria com a dimensão do modelo atual
    except Exception:
        pass
    mode = dbmod.vec_setup(db, dim)
    rows = db.execute("SELECT * FROM apps").fetchall()
    texts = [_app_text(r) for r in rows]
    total = len(rows)
    done = 0
    B = 16
    for i in range(0, total, B):
        batch = rows[i : i + B]
        vecs = m.embed(texts[i : i + B])
        for r, v in zip(batch, vecs):
            dbmod.vec_upsert(db, mode, r["id"], [float(x) for x in _first_vec(v)])
            done += 1
        if progress:
            progress(done, total)
    db.commit()
    return done


def _fts_query(q: str) -> str:
    toks = re.findall(r"[A-Za-zÀ-ÿ0-9\.\-\+]+", q.lower())
    toks = [t for t in toks if len(t) > 1][:8]
    if not toks:
        return ""
    parts = [f'"{t}"' for t in toks[:-1]]
    if toks:
        parts.append(f'"{toks[-1]}"*')
    return " OR ".join(parts)


def query(db, q: str, limit=40, show_hidden=False) -> dict:
    q = (q or "").strip()
    results = []
    if not q:
        where = "" if show_hidden else "WHERE hidden=0 AND hidden_auto=0"
        rows = db.execute(
            f"SELECT * FROM apps {where} ORDER BY name LIMIT ?", (limit,)
        ).fetchall()
        return {"items": [dict(r) | {"matched_by": ""} for r in rows], "tipo": "lista"}

    fts_hits, vec_hits = {}, {}
    try:
        mq = _fts_query(q)
        if mq:
            for r in db.execute(
                "SELECT rowid, bm25(apps_fts) AS score FROM apps_fts WHERE apps_fts MATCH ? LIMIT 40",
                (mq,),
            ).fetchall():
                fts_hits[r["rowid"]] = r["score"]
    except Exception:
        pass

    try:
        m, dim = get_embedder(db)
        if m is not None:
            mode = dbmod.vec_setup(db, dim)
            v = [float(x) for x in _first_vec(next(m.embed([q])))]
            vec_hits = dict(dbmod.vec_search(db, mode, v, limit=limit))
    except Exception:
        pass

    # fusão RRF
    scores: dict[int, float] = {}
    matched: dict[int, set] = {}
    for rank, (aid, _s) in enumerate(sorted(fts_hits.items(), key=lambda x: (x[1] is None, x[1] or 0))):
        scores[aid] = scores.get(aid, 0) + 1.0 / (60 + rank)
        matched.setdefault(aid, set()).add("texto")
    for rank, (aid, _d) in enumerate(sorted(vec_hits.items(), key=lambda x: x[1])):
        scores[aid] = scores.get(aid, 0) + 1.0 / (60 + rank)
        matched.setdefault(aid, set()).add("semantica")

    ordered = sorted(scores.items(), key=lambda x: -x[1])[:limit]
    for aid, s in ordered:
        r = db.execute("SELECT * FROM apps WHERE id=?", (aid,)).fetchone()
        if r is None:
            continue
        if not show_hidden and (r["hidden"] or r["hidden_auto"]):
            continue
        d = dict(r)
        d["matched_by"] = ",".join(sorted(matched.get(aid, set())))
        d["_score"] = round(s, 4)
        results.append(d)
    return {"items": results, "tipo": "busca"}


def embed_status(db) -> dict:
    global _dim, _loading
    if _loading:
        return {"carregado": False, "estado": "baixando modelo…", "modelo": dbmod.get_setting(db, "embed_model", config.DEFAULT_EMBED_MODEL)}
    try:
        m, dim = get_embedder(db)
        loaded = m is not None
    except Exception:
        loaded = False
        dim = None
    return {
        "carregado": loaded,
        "dimensao": dim or _dim,
        "modelo": dbmod.get_setting(db, "embed_model", config.DEFAULT_EMBED_MODEL),
    }
