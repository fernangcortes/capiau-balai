# -*- coding: utf-8 -*-
"""CapIAu Balai — API web (FastAPI)."""
import datetime
import json
import logging
import os
import sys
import threading
import time
import webbrowser

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import ai as aimod
from . import collectors, config, db as dbmod, exporters as exp, search as searchmod

app = FastAPI(title="CapIAu Balai")

jobs: dict[str, dict] = {}
_lock = threading.Lock()


def d():
    return dbmod.connect()


def _start_job(name: str, fn):
    with _lock:
        jobs[name] = {"status": "running", "done": False, "result": None, "error": None, "progress": None}
    def runner():
        def cb(a=None, b=None):
            with _lock:
                if a is not None and b is not None:
                    jobs[name]["progress"] = {"feito": a, "total": b}
                else:
                    jobs[name]["progress"] = a
        try:
            res = fn(cb)
            with _lock:
                jobs[name].update(status="done", done=True, result=res)
        except Exception as e:
            with _lock:
                jobs[name].update(status="error", done=True, error=str(e))
    threading.Thread(target=runner, daemon=True).start()


@app.on_event("startup")
def _startup():
    dbmod.init()
    db = d()
    n = db.execute("SELECT COUNT(*) c FROM apps").fetchone()["c"]
    db.close()
    if n == 0 and dbmod.get_setting(d(), "scan_on_start", "1") == "1":
        _start_job("scan", lambda cb: collectors.scan_all(cb))

    def _warm():
        try:
            db2 = d()
            searchmod.get_embedder(db2, wait=True)
            db2.close()
        except Exception:
            pass
    threading.Thread(target=_warm, daemon=True).start()

    if os.environ.get("CAPIAU_NO_BROWSER") != "1":
        threading.Thread(target=lambda: (time.sleep(1.2), webbrowser.open(f"http://{config.HOST}:{config.PORT}")), daemon=True).start()


def _rows(cursor):
    return [dict(r) for r in cursor.fetchall()]


# ------------------------------------------------------------------ estado
@app.get("/api/state")
def state():
    db = d()
    st = {
        "apps": db.execute("SELECT COUNT(*) c FROM apps").fetchone()["c"],
        "visiveis": db.execute("SELECT COUNT(*) c FROM apps WHERE hidden=0 AND hidden_auto=0").fetchone()["c"],
        "novos": db.execute("SELECT COUNT(*) c FROM apps WHERE is_new=1").fetchone()["c"],
        "sem_descricao": db.execute("SELECT COUNT(*) c FROM apps WHERE enriched=0 AND hidden_auto=0").fetchone()["c"],
        "extensoes": db.execute("SELECT COUNT(*) c FROM extensions").fetchone()["c"],
        "ext_novas": db.execute("SELECT COUNT(*) c FROM extensions WHERE is_new=1").fetchone()["c"],
        "pacotes": db.execute("SELECT COUNT(*) c FROM packages").fetchone()["c"],
        "relacoes_ia": db.execute("SELECT COUNT(*) c FROM relations WHERE kind='ia'").fetchone()["c"],
        "sugestoes_nao_lidas": db.execute("SELECT COUNT(*) c FROM suggestions WHERE status='new'").fetchone()["c"],
        "sugestoes_total": db.execute("SELECT COUNT(*) c FROM suggestions WHERE status IN ('new','read')").fetchone()["c"],
    }
    db.close()
    return st


@app.get("/api/jobs")
def jobs_state():
    with _lock:
        return jobs


# ------------------------------------------------------------------ apps
@app.get("/api/apps")
def apps_list(show_hidden: bool = False, only_new: bool = False):
    db = d()
    q = "SELECT * FROM apps WHERE 1=1"
    if not show_hidden:
        q += " AND hidden=0 AND hidden_auto=0"
    if only_new:
        q += " AND is_new=1"
    rows = _rows(db.execute(q + " ORDER BY name COLLATE NOCASE"))
    db.close()
    return {"items": rows}


@app.get("/api/apps/{app_id}")
def app_detail(app_id: int):
    db = d()
    r = db.execute("SELECT * FROM apps WHERE id=?", (app_id,)).fetchone()
    if not r:
        raise HTTPException(404)
    rels = _rows(db.execute(
        "SELECT r.*, a2.name AS outro_nome FROM relations r JOIN apps a2 ON "
        "(a2.id = CASE WHEN r.app_a=? THEN r.app_b ELSE r.app_a END) WHERE r.app_a=? OR r.app_b=?",
        (app_id, app_id, app_id)))
    pkgs = _rows(db.execute(
        "SELECT p.id, p.name FROM packages p JOIN package_items pi ON pi.package_id=p.id WHERE pi.app_id=?",
        (app_id,)))
    db.close()
    return {"app": dict(r), "relacoes": rels, "pacotes": pkgs}


class AppPatch(BaseModel):
    hidden: int | None = None
    is_new: int | None = None
    category: str | None = None
    description: str | None = None
    tags: list[str] | None = None


@app.post("/api/apps/{app_id}")
def app_patch(app_id: int, body: AppPatch):
    db = d()
    sets, vals = [], []
    for k in ("hidden", "is_new"):
        v = getattr(body, k)
        if v is not None:
            sets.append(f"{k}=?"); vals.append(v)
    if body.category is not None:
        sets.append("category=?"); vals.append(body.category)
    if body.description is not None:
        sets.append("description=?"); vals.append(body.description)
    if body.tags is not None:
        sets.append("tags=?"); vals.append(json.dumps(body.tags, ensure_ascii=False))
    if sets:
        vals.append(app_id)
        db.execute(f"UPDATE apps SET {','.join(sets)} WHERE id=?", vals)
        db.commit()
        dbmod.update_fts_row(db, app_id)
    db.close()
    return {"ok": True}


# ------------------------------------------------------------------ busca
@app.get("/api/search")
def search(q: str = "", show_hidden: bool = False):
    db = d()
    res = searchmod.query(db, q, limit=50, show_hidden=show_hidden)
    db.close()
    return res


# ------------------------------------------------------------------ grafo
@app.get("/api/graph")
def graph(com_extensoes: bool = False, com_pacotes: bool = True):
    db = d()
    nodes, edges = [], []
    for r in db.execute("SELECT * FROM apps WHERE hidden=0 AND hidden_auto=0").fetchall():
        nodes.append({"id": r["id"], "tipo": "app", "nome": r["name"],
                      "categoria": r["category"] or "Outro", "versao": r["version"]})
    if com_pacotes:
        for p in db.execute("SELECT * FROM packages").fetchall():
            nodes.append({"id": f"pkg:{p['id']}", "tipo": "pacote", "nome": p["name"], "categoria": "pacote"})
            for pi in db.execute("SELECT app_id FROM package_items WHERE package_id=?", (p["id"],)).fetchall():
                edges.append({"from": f"pkg:{p['id']}", "to": pi["app_id"], "rotulo": "contém", "tipo": "pacote"})
    vscode_id = None
    for r in db.execute("SELECT id,name FROM apps WHERE name LIKE '%visual studio code%'").fetchall():
        vscode_id = r["id"]; break
    if com_extensoes:
        for e in db.execute("SELECT * FROM extensions WHERE hidden=0").fetchall():
            nodes.append({"id": f"ext:{e['id']}", "tipo": "extensao", "nome": e["ext_id"].split(".")[-1],
                          "categoria": "extensão", "versao": e["ext_id"]})
            if vscode_id:
                edges.append({"from": vscode_id, "to": f"ext:{e['id']}", "rotulo": "contém", "tipo": "contem"})
    for r in db.execute("SELECT * FROM relations").fetchall():
        edges.append({"from": r["app_a"], "to": r["app_b"], "rotulo": r["label"], "tipo": r["kind"]})
    db.close()
    return {"nodes": nodes, "edges": edges}


# ------------------------------------------------------------------ extensões
@app.get("/api/extensions")
def extensions(show_hidden: bool = False):
    db = d()
    q = "SELECT * FROM extensions"
    if not show_hidden:
        q += " WHERE hidden=0"
    rows = _rows(db.execute(q + " ORDER BY ext_id"))
    db.close()
    return {"items": rows}


class ExtPatch(BaseModel):
    hidden: int | None = None
    is_new: int | None = None


@app.post("/api/extensions/{ext_id}")
def extension_patch(ext_id: int, body: ExtPatch):
    db = d()
    if body.hidden is not None:
        db.execute("UPDATE extensions SET hidden=? WHERE id=?", (body.hidden, ext_id))
    if body.is_new is not None:
        db.execute("UPDATE extensions SET is_new=? WHERE id=?", (body.is_new, ext_id))
    db.commit()
    db.close()
    return {"ok": True}


# ------------------------------------------------------------------ pacotes
@app.get("/api/packages")
def packages():
    db = d()
    rows = _rows(db.execute("SELECT p.*, (SELECT COUNT(*) FROM package_items pi WHERE pi.package_id=p.id) AS n FROM packages p ORDER BY p.name"))
    db.close()
    return {"items": rows}


class PkgNew(BaseModel):
    name: str


@app.post("/api/packages")
def package_new(body: PkgNew):
    db = d()
    name = body.name.strip()
    if not name:
        raise HTTPException(400, "nome vazio")
    cur = db.execute("INSERT OR IGNORE INTO packages (name, created) VALUES (?, ?)",
                     (name, datetime.date.today().isoformat()))
    db.commit()
    pid = cur.lastrowid or db.execute("SELECT id FROM packages WHERE name=?", (name,)).fetchone()["id"]
    db.close()
    return {"id": pid}


@app.get("/api/packages/{pid}")
def package_detail(pid: int):
    db = d()
    p = db.execute("SELECT * FROM packages WHERE id=?", (pid,)).fetchone()
    if not p:
        raise HTTPException(404)
    apps = _rows(db.execute(
        "SELECT a.* FROM apps a JOIN package_items pi ON pi.app_id=a.id WHERE pi.package_id=? ORDER BY a.name",
        (pid,)))
    db.close()
    return {"pacote": dict(p), "apps": apps}


@app.post("/api/packages/{pid}/toggle/{app_id}")
def package_toggle(pid: int, app_id: int):
    db = d()
    ex = db.execute("SELECT 1 FROM package_items WHERE package_id=? AND app_id=?", (pid, app_id)).fetchone()
    if ex:
        db.execute("DELETE FROM package_items WHERE package_id=? AND app_id=?", (pid, app_id))
    else:
        db.execute("INSERT OR IGNORE INTO package_items (package_id, app_id) VALUES (?,?)", (pid, app_id))
    db.commit()
    db.close()
    return {"ok": True}


class PkgPatch(BaseModel):
    name: str | None = None
    note: str | None = None


@app.post("/api/packages/{pid}")
def package_patch(pid: int, body: PkgPatch):
    db = d()
    if body.name is not None and body.name.strip():
        db.execute("UPDATE packages SET name=? WHERE id=?", (body.name.strip(), pid))
    if body.note is not None:
        db.execute("UPDATE packages SET note=? WHERE id=?", (body.note, pid))
    db.commit(); db.close()
    return {"ok": True}


@app.delete("/api/packages/{pid}")
def package_del(pid: int):
    db = d()
    db.execute("DELETE FROM package_items WHERE package_id=?", (pid,))
    db.execute("DELETE FROM packages WHERE id=?", (pid,))
    db.commit(); db.close()
    return {"ok": True}


@app.get("/api/packages/{pid}/export")
def package_export(pid: int, fmt: str = "winget"):
    db = d()
    rows = exp.app_rows(db, [r["id"] for r in db.execute(
        "SELECT app_id AS id FROM package_items WHERE package_id=?", (pid,)).fetchall()])
    p = db.execute("SELECT name FROM packages WHERE id=?", (pid,)).fetchone()
    db.close()
    if fmt == "winget":
        return {"content": exp.winget_import_json(rows), "filename": f"{p['name']}-winget.json"}
    if fmt == "choco":
        return {"content": exp.choco_line(rows), "filename": None}
    if fmt == "markdown":
        return {"content": exp.markdown(rows), "filename": f"{p['name']}.md"}
    raise HTTPException(400)


@app.post("/api/packages/{pid}/summary")
def package_summary(pid: int):
    db = d()
    res = aimod.package_summary(db, pid)
    db.close()
    return {"resumo": res}


@app.post("/api/packages/{pid}/unigetui")
def package_unigetui(pid: int):
    db = d()
    rows = exp.app_rows(db, [r["id"] for r in db.execute(
        "SELECT app_id AS id FROM package_items WHERE package_id=?", (pid,)).fetchall()])
    db.close()
    ids = [r["winget_id"] for r in rows if r.get("winget_id")]
    if not ids:
        return {"ok": False, "msg": "nenhum item tem winget id"}
    exp.open_unigetui(ids)
    return {"ok": True}


# ------------------------------------------------------------------ ações
class ActionBody(BaseModel):
    ids: list[str]


@app.post("/api/actions/unigetui")
def action_unigetui(body: ActionBody):
    exp.open_unigetui(body.ids)
    return {"ok": True}


@app.post("/api/actions/winget")
def action_winget(body: ActionBody):
    exp.open_winget_terminal(body.ids)
    return {"ok": True}


# ------------------------------------------------------------------ jobs de IA
@app.post("/api/jobs/scan")
def job_scan():
    _start_job("scan", lambda cb: collectors.scan_all(cb))
    return {"ok": True}


@app.post("/api/jobs/enrich")
def job_enrich():
    def run(cb):
        db = d()
        ids = [r["id"] for r in db.execute(
            "SELECT id FROM apps WHERE enriched=0 AND hidden_auto=0 ORDER BY is_new DESC LIMIT 60").fetchall()]
        db.close()
        if not ids:
            return {"enriquecidos": 0, "msg": "nada a enriquecer"}
        db = d()
        res = aimod.enrich_apps(db, ids, cb)
        db.close()
        return res
    _start_job("enrich", run)
    return {"ok": True}


@app.post("/api/jobs/relations")
def job_relations():
    def run(cb):
        db = d()
        res = aimod.generate_relations(db, cb)
        db.close()
        return res
    _start_job("relations", run)
    return {"ok": True}


@app.post("/api/jobs/reindex")
def job_reindex():
    def run(cb):
        db = d()
        res = searchmod.reindex_all(db, cb)
        db.close()
        return {"indexados": res}
    _start_job("reindex", run)
    return {"ok": True}


@app.post("/api/jobs/suggest")
def job_suggest():
    def run(cb):
        db = d()
        res = aimod.generate_suggestions(db, cb)
        db.close()
        return res
    _start_job("suggest", run)
    return {"ok": True}


# ------------------------------------------------------------------ sugestões
@app.get("/api/suggestions")
def suggestions():
    db = d()
    rows = _rows(db.execute("SELECT * FROM suggestions WHERE status IN ('new','read') ORDER BY id DESC"))
    app_names = {r["id"]: r["name"] for r in db.execute("SELECT id, name FROM apps").fetchall()}
    for s in rows:
        try:
            s["liga_nomes"] = [app_names.get(int(i), str(i)) for i in json.loads(s["links"] or "[]")]
        except Exception:
            s["liga_nomes"] = []
    db.close()
    return {"items": rows}


@app.post("/api/suggestions/mark_read")
def suggestions_read():
    db = d()
    db.execute("UPDATE suggestions SET status='read' WHERE status='new'")
    db.commit(); db.close()
    return {"ok": True}


@app.post("/api/suggestions/{sid}/dismiss")
def suggestion_dismiss(sid: int):
    db = d()
    db.execute("UPDATE suggestions SET status='dismissed' WHERE id=?", (sid,))
    db.commit(); db.close()
    return {"ok": True}


# ------------------------------------------------------------------ configurações
@app.get("/api/settings")
def settings_get():
    db = d()
    s = {k: dbmod.get_setting(db, k) for k in config.DEFAULTS}
    has_key = bool(s.get("openrouter_key"))
    s["openrouter_key"] = ""
    s["has_key"] = has_key
    s["modelos_embeds"] = ["intfloat/multilingual-e5-large", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"]
    db.close()
    return s


class SettingsBody(BaseModel):
    openrouter_key: str | None = None
    model: str | None = None
    embed_model: str | None = None
    sugestoes_auto: str | None = None
    notificar_dot: str | None = None
    scan_on_start: str | None = None
    mostrar_ocultos: str | None = None


@app.post("/api/settings")
def settings_post(body: SettingsBody):
    db = d()
    for k, v in body.model_dump().items():
        if v is not None and k != "openrouter_key":
            dbmod.set_setting(db, k, v)
    if body.openrouter_key:
        dbmod.set_setting(db, "openrouter_key", body.openrouter_key.strip())
    db.close()
    return {"ok": True}


@app.get("/api/embed/status")
def embed_status():
    db = d()
    st = searchmod.embed_status(db)
    db.close()
    return st


@app.post("/api/shutdown")
def shutdown():
    def _die():
        time.sleep(0.4)
        os._exit(0)
    threading.Thread(target=_die, daemon=True).start()
    return {"ok": True}


# ------------------------------------------------------------------ estático
if config.WEB.exists():
    app.mount("/static", StaticFiles(directory=str(config.WEB)), name="static")

@app.get("/")
def index():
    return FileResponse(config.WEB / "index.html")


def _setup_logging():
    """Exe sem console tem stdout/stderr = None — o dictConfig padrão do uvicorn
    quebra nisso (DefaultFormatter chama isatty()). Log vai para arquivo."""
    try:
        handlers = [logging.FileHandler(config.DADOS / "servidor.log", encoding="utf-8")]
        if sys.stdout is not None:
            handlers.append(logging.StreamHandler(sys.stdout))
        logging.basicConfig(level=logging.INFO, handlers=handlers, force=True)
    except Exception:
        pass


def main():
    dbmod.init()
    _setup_logging()
    # log_level info: com log_config=None as mensagens do uvicorn propagam pro
    # handler de arquivo (com "warning" o servidor.log ficaria vazio em uso normal)
    uvicorn.run(app, host=config.HOST, port=config.PORT, log_level="info", log_config=None)


if __name__ == "__main__":
    main()
