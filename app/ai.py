# -*- coding: utf-8 -*-
"""IA via OpenRouter (grátis): enriquecimento, relações, resumos de pacote, sugestões."""
import datetime
import json
import os
import re
import time
from pathlib import Path

import httpx

from . import config, db as dbmod

SYS_PERFIL = (
    "O usuário é um profissional de produção audiovisual e desenvolvedor 'vibe coder': "
    "usa o computador como ferramenta de trabalho — produção de vídeo 4K/RAW, edição, "
    "live/streaming (OBS, vMix, NDI, ATEM), servidores de mídia (Jellyfin, rclone), "
    "automação, IA para codificação (VS Code, Copilot), design e infraestrutura local "
    "(Docker). NÃO invente usos lúdicos ou pessoais para as ferramentas: descreva "
    "aplicativos pelo seu papel profissional/técnico real. "
    "Responda SEMPRE em português do Brasil e em JSON estrito, sem markdown."
)


def _key_from_hermes_env() -> str:
    # fallback: .env do Hermes (descoberto pelo home do usuário, sem caminho fixo)
    env_path = Path(os.environ.get("HERMES_HOME", Path.home() / "AppData/Local/hermes")) / ".env"
    try:
        for line in open(env_path, encoding="utf-8", errors="ignore"):
            line = line.strip()
            if line.startswith("OPENROUTER_API_KEY="):
                return line.split("=", 1)[1].strip().strip('"')
    except Exception:
        pass
    return ""


def get_key(db) -> str:
    k = dbmod.get_setting(db, "openrouter_key", "")
    if not k:
        k = _key_from_hermes_env()
        if k:
            dbmod.set_setting(db, "openrouter_key", k)
    return k


def _extract_json(text: str):
    if not text:
        return None
    t = re.sub(r"```(?:json)?", "", text).strip()
    i, j = t.find("{"), t.rfind("}")
    if i == -1 or j <= i:
        return None
    try:
        return json.loads(t[i : j + 1])
    except Exception:
        return None


def chat(db, messages, model=None, retries=2, timeout=240) -> dict | None:
    key = get_key(db)
    if not key:
        return None
    model = model or dbmod.get_setting(db, "model", config.DEFAULT_MODEL)
    payload = {
        "model": model,
        "messages": messages,
        "temperature": 0.4,
        "response_format": {"type": "json_object"},
    }
    for attempt in range(retries + 1):
        try:
            r = httpx.post(
                config.OPENROUTER_URL,
                headers={"Authorization": f"Bearer {key}"},
                json=payload,
                timeout=timeout,
            )
            if r.status_code == 200:
                content = r.json()["choices"][0]["message"]["content"]
                return _extract_json(content)
        except Exception:
            pass
        time.sleep(1.5 * (attempt + 1))
    return None


# ------------------------------------------------------------------ enriquecimento
def enrich_apps(db, ids: list[int], progress=None) -> dict:
    rows = [dict(r) for r in db.execute(
        f"SELECT id,name,publisher,version FROM apps WHERE id IN ({','.join('?' * len(ids))})", ids
    ).fetchall()]
    B = 8
    ok = 0
    for i in range(0, len(rows), B):
        batch = rows[i : i + B]
        listing = "\n".join(
            f"id={a['id']} | nome={a['name']} | editor={a['publisher'] or '?'} | versão={a['version'] or '?'}"
            for a in batch
        )
        resp = chat(db, [
            {"role": "system", "content": SYS_PERFIL + (
                " Você enriquece o catálogo de aplicativos instalados do usuário. Para cada app, "
                "devolva: descricao (1-2 frases, PT-BR, dizendo O QUE ele faz e PARA QUE serve no "
                "contexto do usuário), categoria (uma destas: Audiovisual, Áudio, Streaming, "
                "Desenvolvimento, IA, Utilitários, Rede/Servidor, Mídia, Design, Escritório, "
                "Segurança, Jogos, Outro), e tags (3-6 palavras-chave PT-BR). Retorne "
                '{"apps":[{"id":N,"descricao":"...","categoria":"...","tags":["..."]}]}. '
                "Se não conhecer o app, infira pela função típica e diga 'provável' na descricao."
            )},
            {"role": "user", "content": listing},
        ])
        if resp and isinstance(resp.get("apps"), list):
            for a in resp["apps"]:
                try:
                    aid = int(a.get("id"))
                except Exception:
                    continue
                db.execute(
                    "UPDATE apps SET description=?, category=?, tags=?, enriched=1 WHERE id=?",
                    ((a.get("descricao") or "")[:600], a.get("categoria") or "Outro",
                     json.dumps([str(t) for t in a.get("tags", [])][:6], ensure_ascii=False), aid),
                )
                dbmod.update_fts_row(db, aid)
                ok += 1
        if progress:
            progress(i + len(batch), len(rows))
        time.sleep(1.2)
    db.commit()
    return {"enriquecidos": ok}


# Grupos de categorias com afinidade — a geração roda um lote por grupo
# (respostas menores = sem timeout) e depois uma chamada "ponte" entre grupos.
GRUPOS_RELACOES = [
    ("produção audiovisual e mídia", ["Audiovisual", "Streaming", "Áudio", "Mídia", "Design", "Jogos"]),
    ("desenvolvimento, infraestrutura e escritório", ["Desenvolvimento", "IA", "Rede/Servidor", "Escritório", "Utilitários", "Outro"]),
]

_REL_EXTRA = (
    " Dada a lista de apps instalados (com descrição), construa o grafo de integrações REAIS. "
    "Para cada PAR de apps com relação verdadeira — integração direta (ex.: NDI conecta OBS e "
    "vMix), fluxo de trabalho (ex.: rclone sincroniza para Jellyfin), dependência, "
    "compatibilidade, plugin ou complemento — devolva uma relação. "
    "CUBRA O MÁXIMO DE APPS POSSÍVEL: todo app que se integra a outro deve aparecer em pelo "
    "menos 1 relação. NÃO INVENTE: se não tem certeza de como os dois apps interagem, não "
    "inclua o par. Uma única relação por par (a melhor). "
    'Retorne {"relacoes":[{"a":id,"b":id,"rotulo":"...","juntos":"..."}]} onde "rotulo" tem '
    '2-4 palavras PT-BR e "juntos" é UMA frase curta (máx 110 caracteres) explicando O QUE OS '
    'DOIS PROGRAMAS FAZEM JUNTOS no fluxo de trabalho do usuário (ex.: "o rclone sincroniza a '
    'mídia para a pasta que o Jellyfin transmite"). Seja específico e concreto.'
)


def _lista_rels(rows, com_desc=True):
    return "\n".join(
        f"id={r['id']} | {r['name']} | editor={r['publisher'] or '?'} | "
        f"categoria={r['category'] or '?'}" + (f" | {(r['description'] or '').strip()[:110]}" if com_desc else "")
        for r in rows
    )


def _salvar_relacoes(db, rels) -> int:
    n = 0
    for r in rels:
        try:
            a, b = int(r["a"]), int(r["b"])
        except Exception:
            continue
        if a == b:
            continue
        lo, hi = min(a, b), max(a, b)
        detail = (r.get("juntos") or "").strip()[:300]
        db.execute("DELETE FROM relations WHERE app_a=? AND app_b=? AND kind='ia'", (lo, hi))
        db.execute(
            "INSERT INTO relations (app_a,app_b,label,kind,detail) VALUES (?,?,?,?,?)",
            (lo, hi, (r.get("rotulo") or "")[:60], "ia", detail),
        )
        n += 1
    db.commit()
    return n


def generate_relations(db, progress=None) -> dict:
    rows = [dict(r) for r in db.execute(
        "SELECT id,name,publisher,category,description FROM apps "
        "WHERE hidden_auto=0 AND hidden=0 ORDER BY id LIMIT 200"
    ).fetchall()]
    if len(rows) < 5:
        return {"relacoes": 0}
    removed = db.execute("DELETE FROM relations WHERE kind='ia'").rowcount
    db.commit()
    # divide por grupos de afinidade; o que não cair em grupo vira grupo extra
    grupos: list[list[dict]] = []
    usados: set[int] = set()
    for _nome, cats in GRUPOS_RELACOES:
        g = [r for r in rows if (r["category"] or "Outro") in cats]
        grupos.append(g)
        usados.update(r["id"] for r in g)
    resto = [r for r in rows if r["id"] not in usados]
    if resto:
        grupos.append(resto)
    n = 0
    # fatias pequenas: o modelo grátis trava/tima fora em respostas longas
    FATIA = 34
    fatias: list[list[dict]] = []
    for g in grupos:
        fatias.extend(g[i : i + FATIA] for i in range(0, len(g), FATIA))
    fatias = [f for f in fatias if len(f) >= 3]
    etapas = len(fatias) + 1
    for fi, f in enumerate(fatias, start=1):
        resp = chat(db, [
            {"role": "system", "content": SYS_PERFIL + f" Até {min(50, len(f) * 2)} relações." + _REL_EXTRA},
            {"role": "user", "content": _lista_rels(f)},
        ], retries=1)
        if resp and isinstance(resp.get("relacoes"), list):
            n += _salvar_relacoes(db, resp["relacoes"])
        if progress:
            progress(f"lote {fi}/{etapas}", None)
        time.sleep(1.2)
    # ponte: integrações entre apps de grupos diferentes (ex.: rclone → Jellyfin)
    resp = chat(db, [
        {"role": "system", "content": SYS_PERFIL +
         " Agora aponte APENAS integrações entre apps de DOMÍNIOS DIFERENTES (audiovisual ↔ "
         "desenvolvimento/rede, etc.). Até 25 relações. Não repita pares já feitos." + _REL_EXTRA},
        {"role": "user", "content": _lista_rels(rows, com_desc=False)},
    ], retries=1)
    if resp and isinstance(resp.get("relacoes"), list):
        n += _salvar_relacoes(db, resp["relacoes"])
    if progress:
        progress(f"{etapas}/{etapas}", None)
    return {"relacoes": n, "removidas": removed}


def package_summary(db, pkg_id: int) -> str:
    rows = [dict(r) for r in db.execute(
        "SELECT a.name, a.category, a.description FROM apps a "
        "JOIN package_items pi ON pi.app_id=a.id WHERE pi.package_id=?", (pkg_id,)
    ).fetchall()]
    if not rows:
        return ""
    listing = "\n".join(f"- {r['name']} ({r['category'] or '?'}): {r['description'] or ''}" for r in rows)
    resp = chat(db, [
        {"role": "system", "content": SYS_PERFIL + (
            " Descreva em 2-4 frases (PT-BR) o que o usuário consegue FAZER com esse conjunto "
            "de aplicativos juntos: fluxos, casos de uso e integrações. Sem markdown. "
            'Retorne {"resumo":"..."}.'
        )},
        {"role": "user", "content": listing},
    ])
    if resp and resp.get("resumo"):
        db.execute("UPDATE packages SET summary=? WHERE id=?", (resp["resumo"][:800], pkg_id))
        db.commit()
        return resp["resumo"][:800]
    return ""


def generate_suggestions(db, progress=None) -> dict:
    catalog = [dict(r) for r in db.execute(
        "SELECT id,name,category FROM apps WHERE hidden_auto=0 AND hidden=0 ORDER BY name"
    ).fetchall()]
    try:
        pool = json.loads((config.ASSETS / "candidatos.json").read_text(encoding="utf-8"))
    except Exception:
        pool = []
    catalog_txt = "\n".join(f"id={r['id']} | {r['name']} | {r['category'] or '?'}" for r in catalog)
    pool_txt = "\n".join(
        f"- {c['nome']} | winget={c.get('winget_id') or '-'} | choco={c.get('choco_id') or '-'} | {c.get('nota','')}"
        for c in pool
    )
    resp = chat(db, [
        {"role": "system", "content": SYS_PERFIL + (
            " Você sugere ferramentas novas para o usuário. Analise o catálogo instalado dele e a "
            "lista de candidatos; escolha 5-8 candidatos que COMPLETEM o ecossistema dele (evite "
            "recomendar algo que ele já tem). Você pode adicionar no máximo 2 sugestões próprias de "
            "tecnologias muito novas/consolidadas que não estão na lista (com winget_id se souber). "
            'Retorne {"sugestoes":[{"nome":"...","winget_id":"...","choco_id":"...",'
            '"porque":"1-2 frases ligando aos apps DELE (cite ids)","liga":[ids]}]}.'
        )},
        {"role": "user", "content": "CATÁLOGO INSTALADO:\n" + catalog_txt + "\n\nCANDIDATOS:\n" + pool_txt},
    ])
    n = 0
    if resp and isinstance(resp.get("sugestoes"), list):
        for s in resp["sugestoes"]:
            name = (s.get("nome") or "").strip()
            if not name:
                continue
            db.execute(
                "INSERT INTO suggestions (name,winget_id,choco_id,why,links,status,created) "
                "VALUES (?,?,?,?,?,?,?)",
                (name[:120], s.get("winget_id") or "", s.get("choco_id") or "",
                 (s.get("porque") or "")[:500], json.dumps(s.get("liga") or []),
                 "new", datetime.date.today().isoformat()),
            )
            n += 1
    db.commit()
    return {"sugestoes": n}
