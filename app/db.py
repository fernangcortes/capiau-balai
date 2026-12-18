# -*- coding: utf-8 -*-
"""SQLite: schema, FTS5, vetores (sqlite-vec com fallback numpy) e settings."""
import json
import sqlite3
from pathlib import Path

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS apps (
    id INTEGER PRIMARY KEY,
    key TEXT UNIQUE,                 -- chave estável (winget id ou nome normalizado)
    name TEXT NOT NULL,
    publisher TEXT,
    version TEXT,
    winget_id TEXT,
    choco_id TEXT,
    install_date TEXT,
    category TEXT,
    description TEXT,
    tags TEXT,                       -- JSON list
    hidden INTEGER DEFAULT 0,        -- 1 = usuário escondeu (definitivo até reabrir)
    hidden_auto INTEGER DEFAULT 0,   -- sistema/dependência (heurística)
    is_new INTEGER DEFAULT 0,
    enriched INTEGER DEFAULT 0,
    first_seen TEXT,
    last_seen TEXT,
    source TEXT,
    install_location TEXT
);
CREATE TABLE IF NOT EXISTS extensions (
    id INTEGER PRIMARY KEY,
    ext_id TEXT UNIQUE,
    name TEXT,
    description TEXT,
    category TEXT,
    tags TEXT,
    hidden INTEGER DEFAULT 0,
    enriched INTEGER DEFAULT 0,
    is_new INTEGER DEFAULT 0,
    first_seen TEXT,
    last_seen TEXT
);
CREATE TABLE IF NOT EXISTS packages (
    id INTEGER PRIMARY KEY,
    name TEXT UNIQUE,
    note TEXT,
    summary TEXT,
    created TEXT
);
CREATE TABLE IF NOT EXISTS package_items (
    package_id INTEGER NOT NULL,
    app_id INTEGER NOT NULL,
    PRIMARY KEY (package_id, app_id)
);
CREATE TABLE IF NOT EXISTS relations (
    id INTEGER PRIMARY KEY,
    app_a INTEGER NOT NULL,
    app_b INTEGER NOT NULL,
    label TEXT,
    kind TEXT,                       -- 'ia' | 'categoria' | 'pacote' | 'contem'
    detail TEXT,                     -- explicação do que os dois apps fazem juntos
    UNIQUE (app_a, app_b, kind, label)
);
CREATE TABLE IF NOT EXISTS suggestions (
    id INTEGER PRIMARY KEY,
    name TEXT,
    winget_id TEXT,
    choco_id TEXT,
    why TEXT,
    links TEXT,                      -- JSON de app ids relacionadas
    status TEXT DEFAULT 'new',       -- new | read | dismissed | added
    created TEXT
);
CREATE TABLE IF NOT EXISTS settings (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS tool_paths (
    key TEXT NOT NULL,               -- apps.key — onde a ferramenta foi achada
    path TEXT NOT NULL,
    kind TEXT,                       -- pip | npm | uv | scoop | path | choco | …
    PRIMARY KEY (key, path)
);
"""


def connect() -> sqlite3.Connection:
    db = sqlite3.connect(config.DB_PATH, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA foreign_keys=ON")
    return db


def init():
    db = connect()
    db.executescript(SCHEMA)
    cols = {r["name"] for r in db.execute("PRAGMA table_info(relations)").fetchall()}
    if "detail" not in cols:
        db.execute("ALTER TABLE relations ADD COLUMN detail TEXT")
    acols = {r["name"] for r in db.execute("PRAGMA table_info(apps)").fetchall()}
    if "install_location" not in acols:
        db.execute("ALTER TABLE apps ADD COLUMN install_location TEXT")
    for k, v in config.DEFAULTS.items():
        db.execute("INSERT OR IGNORE INTO settings (k, v) VALUES (?, ?)", (k, v))
    db.commit()
    db.close()


def get_setting(db, k, default=None):
    row = db.execute("SELECT v FROM settings WHERE k=?", (k,)).fetchone()
    if row is None:
        return config.DEFAULTS.get(k, default)
    return row["v"]


def set_setting(db, k, v):
    db.execute(
        "INSERT INTO settings (k, v) VALUES (?, ?) "
        "ON CONFLICT(k) DO UPDATE SET v=excluded.v",
        (k, str(v)),
    )
    db.commit()


# ---------------------------------------------------------------- FTS5
def rebuild_fts(db):
    db.execute("DROP TABLE IF EXISTS apps_fts")
    db.execute(
        "CREATE VIRTUAL TABLE apps_fts USING fts5("
        "name, publisher, category, tags, description, content='apps', content_rowid='id')"
    )
    db.execute("INSERT INTO apps_fts(apps_fts) VALUES('rebuild')")
    db.commit()


def update_fts_row(db, app_id):
    try:
        db.execute("INSERT INTO apps_fts(apps_fts, rowid, name, publisher, category, tags, description) "
                   "VALUES('delete', ?, NULL, NULL, NULL, NULL, NULL)", (app_id,))
        row = db.execute("SELECT name, publisher, category, tags, description FROM apps WHERE id=?", (app_id,)).fetchone()
        if row:
            db.execute(
                "INSERT INTO apps_fts(rowid, name, publisher, category, tags, description) VALUES (?,?,?,?,?,?)",
                (app_id, row["name"], row["publisher"] or "", row["category"] or "", row["tags"] or "", row["description"] or ""),
            )
        db.commit()
    except sqlite3.OperationalError:
        rebuild_fts(db)


# ---------------------------------------------------------------- Vetores
VEC_ACTIVE = None  # 'vec' | 'numpy' | None


def vec_setup(db, dim: int) -> str:
    """Cria/checa o armazenamento vetorial. Retorna o modo ativo."""
    global VEC_ACTIVE
    if VEC_ACTIVE:
        return VEC_ACTIVE
    try:
        import sqlite_vec  # noqa: F401

        db.enable_load_extension(True)
        db.load_extension("vec0")
        db.execute(f"CREATE VIRTUAL TABLE IF NOT EXISTS app_vec USING vec0(embedding float[{int(dim)}])")
        db.execute("CREATE TABLE IF NOT EXISTS vec_meta (k TEXT PRIMARY KEY, v TEXT)")
        db.execute("INSERT OR REPLACE INTO vec_meta (k,v) VALUES ('dim', ?)", (str(int(dim)),))
        db.commit()
        VEC_ACTIVE = "vec"
    except Exception:
        db.execute("CREATE TABLE IF NOT EXISTS app_embeds (app_id INTEGER PRIMARY KEY, vector TEXT)")
        db.commit()
        VEC_ACTIVE = "numpy"
    return VEC_ACTIVE


def vec_dim(db):
    try:
        row = db.execute("SELECT v FROM vec_meta WHERE k='dim'").fetchone()
        return int(row["v"]) if row else None
    except Exception:
        return None


def vec_upsert(db, mode, app_id, vector):
    if mode == "vec":
        db.execute("DELETE FROM app_vec WHERE rowid=?", (app_id,))
        db.execute("INSERT INTO app_vec (rowid, embedding) VALUES (?, ?)", (app_id, json.dumps(vector)))
    else:
        db.execute(
            "INSERT OR REPLACE INTO app_embeds (app_id, vector) VALUES (?, ?)",
            (app_id, json.dumps(vector)),
        )
    db.commit()


def vec_search(db, mode, vector, limit=30):
    """Retorna [(app_id, distancia)] ordenado pela distância (menor = mais perto)."""
    out = []
    if mode == "vec":
        rows = db.execute(
            "SELECT rowid, distance FROM app_vec WHERE embedding MATCH ? ORDER BY distance LIMIT ?",
            (json.dumps(vector), limit),
        ).fetchall()
        out = [(r["rowid"], r["distance"]) for r in rows]
    else:
        rows = db.execute("SELECT app_id, vector FROM app_embeds").fetchall()
        import math

        v = vector
        scored = []
        for r in rows:
            w = json.loads(r["vector"])
            dot = sum(a * b for a, b in zip(v, w))
            na = math.sqrt(sum(a * a for a in v)) or 1.0
            nb = math.sqrt(sum(b * b for b in w)) or 1.0
            scored.append((r["app_id"], 1.0 - dot / (na * nb)))
        scored.sort(key=lambda x: x[1])
        out = scored[:limit]
    return out
