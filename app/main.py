# -*- coding: utf-8 -*-
"""CapIAu Balai — API web (FastAPI)."""
import datetime
import json
import logging
import os
import re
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
from . import collectors, config, db as dbmod, exporters as exp, launcher, search as searchmod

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
    if rows:
        keys = [r["key"] for r in rows]
        ph = ",".join("?" * len(keys))
        by_key: dict[str, list] = {}
        for pr in db.execute(f"SELECT key, path, kind FROM tool_paths WHERE key IN ({ph})", keys):
            by_key.setdefault(pr["key"], []).append(
                {"path": pr["path"], "kind": pr["kind"],
                 "flag": collectors.flag_location(pr["path"])})
        for r in rows:
            r["paths"] = by_key.get(r["key"], [])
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
    paths = _rows(db.execute("SELECT path, kind FROM tool_paths WHERE key=?", (r["key"],)))
    for p in paths:
        p["flag"] = collectors.flag_location(p["path"])
    db.close()
    return {"app": dict(r), "relacoes": rels, "pacotes": pkgs, "paths": paths}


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


@app.post("/api/apps/{app_id}/open")
def app_open(app_id: int):
    """Abre o programa instalado (resolução: install_location → App Paths → Start Menu → shell)."""
    db = d()
    r = db.execute("SELECT * FROM apps WHERE id=?", (app_id,)).fetchone()
    db.close()
    if not r:
        raise HTTPException(404)
    return launcher.open_app(dict(r))


# ------------------------------------------------------------------ busca
@app.get("/api/search")
def search(q: str = "", show_hidden: bool = False):
    db = d()
    res = searchmod.query(db, q, limit=50, show_hidden=show_hidden)
    db.close()
    return res


# ------------------------------------------------------------------ ferramentas CLI
@app.get("/api/tools/report")
def tools_report():
    """Relatório das ferramentas de linha de comando: cópias múltiplas,
    lugares suspeitos e lista completa com caminhos."""
    db = d()
    rows = _rows(db.execute(
        "SELECT a.id, a.name, a.key, a.version, a.source, a.install_location, "
        "tp.path, tp.kind FROM apps a LEFT JOIN tool_paths tp ON tp.key=a.key "
        "WHERE a.hidden=0 AND a.hidden_auto=0 ORDER BY a.name COLLATE NOCASE"))
    by_id: dict[int, dict] = {}
    for r in rows:
        it = by_id.setdefault(r["id"], {
            "id": r["id"], "name": r["name"], "key": r["key"], "version": r["version"],
            "source": r["source"], "install_location": r["install_location"], "paths": []})
        if r["path"]:
            it["paths"].append({"path": r["path"], "kind": r["kind"],
                                "flag": collectors.flag_location(r["path"])})
    items = sorted(by_id.values(), key=lambda x: collectors.compact(x["name"]))
    for i in items:
        i["kind"] = "+".join(dict.fromkeys(p["kind"] for p in i["paths"] if p["kind"]))
    duplicados = [i for i in items if len(i["paths"]) > 1]
    suspeitos = []
    for i in items:
        for p in i["paths"]:
            if p["flag"]:
                suspeitos.append({"id": i["id"], "name": i["name"],
                                  "path": p["path"], "motivo": p["flag"]})
        if i["install_location"]:
            f = collectors.flag_location(i["install_location"])
            if f:
                suspeitos.append({"id": i["id"], "name": i["name"],
                                  "path": i["install_location"], "motivo": f})
    db.close()
    return {
        "items": items, "duplicados": duplicados, "suspeitos": suspeitos,
        "resumo": {
            "com_caminhos": len([i for i in items if i["paths"]]),
            "duplicados": len(duplicados),
            "suspeitos": len(suspeitos),
            "cli": len([i for i in items if i["source"] == "cli"]),
        },
    }


# ------------------------------------------------------------------ grafo
def _norm_pub(p):
    """Normaliza publisher para agrupar famílias (ex.: 'Adobe Inc.' == 'adobe')."""
    if not p:
        return ""
    s = p.strip().lower().split("\\")[0]
    s = re.sub(r"\b(inc|llc|ltd|corp|corporation|gmbh|co|sa|s\.a)\.?$", "", s)
    return re.sub(r"\s+", " ", s).strip(" .,")


def _graph_data(db, com_extensoes=False, com_pacotes=True, com_categorias=True,
                com_familias=True, com_ia=True):
    """Monta nós e arestas do grafo em camadas: ia, família, categoria, pacote, extensões."""
    nodes, edges = [], []
    apps = [dict(r) for r in db.execute(
        "SELECT * FROM apps WHERE hidden=0 AND hidden_auto=0").fetchall()]
    app_ids = {a["id"] for a in apps}
    for a in apps:
        nodes.append({"id": a["id"], "tipo": "app", "nome": a["name"],
                      "categoria": a["category"] or "Outro", "versao": a["version"]})
    # -- integrações apontadas pela IA (vínculos reais entre programas)
    if com_ia:
        for r in db.execute("SELECT * FROM relations WHERE kind='ia'").fetchall():
            if r["app_a"] in app_ids and r["app_b"] in app_ids:
                edges.append({"from": r["app_a"], "to": r["app_b"],
                              "rotulo": r["label"], "tipo": "ia", "detalhe": r["detail"] or ""})
    # -- famílias: mesmo publisher normalizado (2+ apps)
    if com_familias:
        fam: dict[str, list[dict]] = {}
        for a in apps:
            k = _norm_pub(a["publisher"])
            if k:
                fam.setdefault(k, []).append(a)
        for members in fam.values():
            if len(members) < 2:
                continue
            pub = members[0]["publisher"]
            ids = [m["id"] for m in members]
            if len(members) <= 8:
                for i in range(len(ids)):
                    for j in range(i + 1, len(ids)):
                        edges.append({"from": ids[i], "to": ids[j],
                                      "rotulo": "mesma família", "tipo": "familia",
                                      "detalhe": pub})
            else:  # famílias grandes viram estrela para não virar emaranhado
                for other in ids[1:]:
                    edges.append({"from": ids[0], "to": other,
                                  "rotulo": "mesma família", "tipo": "familia",
                                  "detalhe": pub})
    # -- categorias: hub por categoria (2+ apps), garante que nenhum app fique solto
    if com_categorias:
        por_cat: dict[str, list[dict]] = {}
        for a in apps:
            por_cat.setdefault(a["category"] or "Outro", []).append(a)
        for cat, members in por_cat.items():
            if len(members) < 2:
                continue
            nid = f"cat:{cat}"
            nodes.append({"id": nid, "tipo": "categoria", "nome": cat, "categoria": "hub"})
            for m in members:
                edges.append({"from": nid, "to": m["id"], "rotulo": "pertence", "tipo": "categoria"})
    # -- pacotes definidos pelo usuário
    if com_pacotes:
        for p in db.execute("SELECT * FROM packages").fetchall():
            nodes.append({"id": f"pkg:{p['id']}", "tipo": "pacote", "nome": p["name"], "categoria": "pacote"})
            for pi in db.execute("SELECT app_id FROM package_items WHERE package_id=?", (p["id"],)).fetchall():
                if pi["app_id"] in app_ids:
                    edges.append({"from": f"pkg:{p['id']}", "to": pi["app_id"],
                                  "rotulo": "contém", "tipo": "pacote"})
    # -- extensões do VS Code
    if com_extensoes:
        vscode_id = None
        for r in db.execute("SELECT id,name FROM apps WHERE name LIKE '%visual studio code%'").fetchall():
            vscode_id = r["id"]; break
        for e in db.execute("SELECT * FROM extensions WHERE hidden=0").fetchall():
            nodes.append({"id": f"ext:{e['id']}", "tipo": "extensao", "nome": e["ext_id"].split(".")[-1],
                          "categoria": "extensão", "versao": e["ext_id"]})
            if vscode_id:
                edges.append({"from": vscode_id, "to": f"ext:{e['id']}", "rotulo": "contém", "tipo": "contem"})
    return nodes, edges


@app.get("/api/graph")
def graph(com_extensoes: bool = False, com_pacotes: bool = True, com_categorias: bool = True,
          com_familias: bool = True, com_ia: bool = True):
    db = d()
    nodes, edges = _graph_data(db, com_extensoes, com_pacotes, com_categorias, com_familias, com_ia)
    db.close()
    return {"nodes": nodes, "edges": edges}


@app.get("/api/graph/report")
def graph_report():
    """Relatório das ligações: resumo, apps isolados, hubs, famílias e relações da IA."""
    db = d()
    nodes, edges = _graph_data(db, com_extensoes=False, com_pacotes=True,
                               com_categorias=True, com_familias=True, com_ia=True)
    by_tipo: dict[str, int] = {}
    degree: dict = {}
    for e in edges:
        by_tipo[e["tipo"]] = by_tipo.get(e["tipo"], 0) + 1
        degree[e["from"]] = degree.get(e["from"], 0) + 1
        degree[e["to"]] = degree.get(e["to"], 0) + 1
    app_nodes = [n for n in nodes if n["tipo"] == "app"]
    isolados = sorted(
        ({"id": n["id"], "nome": n["nome"], "categoria": n["categoria"]}
         for n in app_nodes if degree.get(n["id"], 0) == 0),
        key=lambda x: x["nome"].lower())
    hubs = [{"nome": n["nome"], "grau": degree.get(n["id"], 0), "categoria": n["categoria"]}
            for n in sorted(app_nodes, key=lambda x: -degree.get(x["id"], 0))[:10]]
    por_cat: dict[str, int] = {}
    for e in edges:
        if e["tipo"] == "categoria" and str(e["from"]).startswith("cat:"):
            por_cat[str(e["from"])[4:]] = por_cat.get(str(e["from"])[4:], 0) + 1
    cats = [{"categoria": k, "apps": v} for k, v in sorted(por_cat.items(), key=lambda kv: -kv[1])]
    fam: dict[str, list] = {}
    for a in db.execute("SELECT name,publisher FROM apps WHERE hidden=0 AND hidden_auto=0").fetchall():
        k = _norm_pub(a["publisher"])
        if k:
            fam.setdefault(k, []).append({"nome": a["name"], "publisher": a["publisher"]})
    familias = [{"publisher": v[0]["publisher"], "apps": sorted(x["nome"] for x in v)}
                for v in fam.values() if len(v) >= 2]
    familias.sort(key=lambda f: -len(f["apps"]))
    rel_ia = [{"a": r["na"], "b": r["nb"], "rotulo": r["label"], "detalhe": r["detail"] or ""}
              for r in db.execute(
        "SELECT r.label, r.detail, a.name na, b.name nb FROM relations r "
        "JOIN apps a ON a.id=r.app_a JOIN apps b ON b.id=r.app_b "
        "WHERE r.kind='ia' ORDER BY a.name COLLATE NOCASE").fetchall()]
    db.close()
    return {"resumo": {"apps": len(app_nodes), "arestas": len(edges), "por_tipo": by_tipo,
                       "isolados": len(isolados)},
            "isolados": isolados, "hubs": hubs, "categorias": cats,
            "familias": familias, "relacoes_ia": rel_ia}


@app.get("/api/graph/app/{app_id}")
def graph_app(app_id: int):
    """Todas as ligações de um app, por camada, com a explicação de cada uma."""
    db = d()
    r = db.execute("SELECT * FROM apps WHERE id=?", (app_id,)).fetchone()
    if not r:
        db.close()
        raise HTTPException(404)
    nodes, edges = _graph_data(db, com_extensoes=False, com_pacotes=True,
                               com_categorias=True, com_familias=True, com_ia=True)
    names = {n["id"]: n["nome"] for n in nodes}
    cats = {n["id"]: n["nome"] for n in nodes if n["tipo"] == "categoria"}
    lig: dict[str, list] = {"ia": [], "familia": [], "categoria": [], "pacote": []}
    for e in edges:
        a, b = e["from"], e["to"]
        if a != app_id and b != app_id:
            continue
        t = e["tipo"]
        other = b if a == app_id else a
        if t == "ia":
            lig["ia"].append({"outro_id": other, "outro_nome": names.get(other, "?"),
                              "rotulo": e["rotulo"], "detalhe": e.get("detalhe") or ""})
        elif t == "familia":
            lig["familia"].append({"outro_id": other, "outro_nome": names.get(other, "?"),
                                   "publisher": e.get("detalhe") or ""})
        elif t == "categoria":
            hub = a if str(a).startswith("cat:") else b
            lig["categoria"].append({"nome": cats.get(hub, "?")})
        elif t == "pacote":
            hub = a if str(a).startswith("pkg:") else b
            lig["pacote"].append({"nome": names.get(hub, "?")})
    db.close()
    return {"app": dict(r), "ligacoes": lig}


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
