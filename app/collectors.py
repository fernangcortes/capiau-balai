# -*- coding: utf-8 -*-
"""Coletores: winget export, choco list, registro (PowerShell), extensões VS Code.
Mesclagem por identidade compacta (exata → contenção com razão >= 0.75)."""
import datetime
import json
import re
import subprocess
import sys
from pathlib import Path

from . import config, db as dbmod
from .classifier import classify

TODAY = lambda: datetime.date.today().isoformat()

VENDORS = {
    "microsoft", "google", "adobe", "oracle", "moonshotai", "codeium", "anthropic",
    "github", "openjs", "mozilla", "7zip", "golang", "appwork", "teamlidarr",
    "logseq", "xavierroche", "thedocumentfoundation", "dbeaver", "postman",
    "insomnia", "wez", "alacritty", "jqlang", "charmbracelet", "jesseduffield",
    "sharkdp", "junegunn", "burntsushi", "mintplexlabs", "elementlabs", "ollama",
    "neovim", "zed", "bitfocus", "audacity", "darktable", "kde", "blackmagicdesign",
    "nilesoft", "revouninstaller", "realix", "crystaldew", "tailscale", "syncthing",
    "bitwarden", "keepassxcteam", "zotero", "voidtools", "ditto", "sharex",
    "nickemanarin", "gyan", "yt-dlp", "localsend", "rustdesk", "distroav",
    "alexx2000", "gne", "denoland", "sylikc", "codecguide", "python", "squirrels",
    "antibodysoftware", "imagemagick",
}
JUNK = {"exe", "full", "beta", "preview"}
COMPOUND = {"github": "GitHub", "gitlab": "GitLab"}
ACRONYMS = {"cli": "CLI", "sdk": "SDK", "ide": "IDE", "api": "API", "ssh": "SSH",
            "vpn": "VPN", "pdf": "PDF", "raw": "RAW", "http": "HTTP", "gif": "GIF",
            "ffmpeg": "FFmpeg", "7zip": "7-Zip", "vscode": "VS Code"}


def compact(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def id_to_name(pid: str) -> str:
    parts = pid.split(".")
    start = 0
    while start < len(parts) - 1 and parts[start].lower() in VENDORS:
        start += 1
    def build(segments):
        words = []
        for p in segments:
            if not p or p.lower() == "exe":
                continue
            if p.lower() in COMPOUND:
                seg = COMPOUND[p.lower()]
            else:
                seg = re.sub(r"([a-z])([A-Z])", r"\1 \2", p)
                seg = re.sub(r"([A-Za-z])(\d)", r"\1 \2", seg)
                seg = seg.replace("-", " ").replace("_", " ")
            for w in seg.split():
                wl = w.lower()
                if wl.isdigit():
                    continue
                if wl in JUNK and len(segments) > 1:
                    continue
                disp = ACRONYMS.get(wl, w)
                if words and words[-1].lower() == disp.lower():
                    continue  # evita "Python Python"
                words.append(disp)
        return words
    words = build(parts[start:])
    if not words and start > 0:
        words = build(parts)
    # nome curto demais (ex.: "Q", "CLI") → inclui o último fornecedor (ImageMagick Q, GitHub CLI)
    if words and len(" ".join(words)) <= 3 and start > 0:
        words = build(parts[start - 1 :])
    return " ".join(words) if words else pid


def clean_name(n: str) -> str:
    s = re.sub(r"\([^()]*\)", " ", n or "")  # remove parênteses (aninhados em 2 passes)
    s = re.sub(r"\([^()]*\)", " ", s)
    s = re.sub(r"\s+(x86|x64|amd64|arm64)\b", " ", s, flags=re.I)
    s = re.sub(r"\s+version\b", " ", s, flags=re.I)
    s = re.sub(r"\s+v?\d+(\.\d+)*(-\d+)?", " ", s)  # versão em qualquer posição
    for _ in range(2):
        s = re.sub(r"\s+(beta|preview|full|all users)\s*$", "", s, flags=re.I)
    return " ".join(s.split())


def _sim(a: str, b: str) -> float:
    """Razão de contenção entre formas compactas (0 se não contiver)."""
    ca, cb = compact(a), compact(b)
    if not ca or not cb:
        return 0.0
    small, big = (ca, cb) if len(ca) <= len(cb) else (cb, ca)
    if len(small) < 8:
        return 0.0
    if small not in big:
        return 0.0
    return len(small) / len(big)


def _run(cmd, timeout=180):
    return subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def _asset_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS) / "assets"
    return config.ASSETS


def winget_export() -> list[dict]:
    out = config.TMP_DIR / "winget_export.json"
    try:
        _run(["cmd", "/c", "winget", "export", "-o", str(out),
              "--accept-source-agreements", "--disable-interactivity"], timeout=300)
    except Exception:
        return []
    if not out.exists():
        return []
    try:
        data = json.loads(out.read_text(encoding="utf-8-sig"))
    except Exception:
        return []
    pkgs = []
    for src in data.get("Sources", []):
        for p in src.get("Packages", []):
            pid = (p.get("PackageIdentifier") or "").strip()
            if pid:
                pkgs.append({"id": pid, "version": p.get("Version")})
    return pkgs


def choco_list() -> list[dict]:
    try:
        r = _run(["choco", "list", "-r"], timeout=120)
    except Exception:
        return []
    out = []
    for line in r.stdout.splitlines():
        line = line.strip()
        if "|" in line:
            name, _, ver = line.partition("|")
        else:
            parts = line.split()
            if len(parts) >= 2:
                name, ver = parts[0], parts[1]
            else:
                continue
        out.append({"name": name.strip(), "version": ver.strip()})
    return out


def registry_scan() -> list[dict]:
    outfile = config.TMP_DIR / "reg_export.json"
    script = _asset_dir() / "scan_registry.ps1"
    try:
        _run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
              "-File", str(script), "-OutFile", str(outfile)], timeout=120)
    except Exception:
        return []
    if not outfile.exists():
        return []
    try:
        data = json.loads(outfile.read_text(encoding="utf-8"))
    except Exception:
        return []
    return [
        {
            "name": (i.get("Nome") or "").strip(),
            "publisher": (i.get("Editor") or "").strip(),
            "version": i.get("Versao"),
            "install_date": i.get("Data"),
        }
        for i in data if i.get("Nome", "").strip()
    ]


def vscode_extensions() -> list[dict]:
    try:
        r = _run(["cmd", "/c", "code", "--list-extensions", "--show-versions"], timeout=120)
    except Exception:
        return []
    out = []
    for line in r.stdout.splitlines():
        line = line.strip()
        if "@" in line:
            ext_id, _, ver = line.rpartition("@")
            out.append({"ext_id": ext_id.strip(), "version": ver.strip()})
        elif line and "." in line:
            out.append({"ext_id": line, "version": ""})
    return out


def scan_all(progress=None) -> dict:
    """Varre tudo e mescla no banco. progress(chave, n) é callback opcional."""
    db = dbmod.connect()
    empty = db.execute("SELECT COUNT(*) c FROM apps").fetchone()["c"] == 0

    def prog(k, n):
        if progress:
            progress(k, n)

    wing = winget_export(); prog("winget", len(wing))
    choco = choco_list(); prog("choco", len(choco))
    reg = registry_scan(); prog("registro", len(reg))
    exts = vscode_extensions(); prog("extensoes", len(exts))

    rows: dict[str, dict] = {}
    for p in wing:
        key = "wg:" + p["id"].lower()
        rows[key] = {
            "key": key, "name": id_to_name(p["id"]), "winget_id": p["id"],
            "version": p.get("version"), "source": "winget",
        }

    def find_match(name: str) -> str | None:
        cleaned = clean_name(name)
        cn = compact(cleaned)
        if not cn:
            return None
        best, best_score = None, 0.0
        for k, v in rows.items():
            cands = [v.get("winget_id"), v.get("choco_id"), v.get("name")]
            if v.get("winget_id"):
                cands.append(v["winget_id"].rsplit(".", 1)[-1])
            for c in cands:
                if not c:
                    continue
                if compact(c) == cn:
                    return k  # exata vence na hora
                s = _sim(c, cleaned)
                if s >= 0.75 and s > best_score:
                    best, best_score = k, s
        return best

    for r in reg:
        k = find_match(r["name"])
        if k:
            rows[k]["name"] = r["name"]
            rows[k]["publisher"] = r["publisher"]
            rows[k]["install_date"] = r["install_date"]
            if not rows[k].get("version"):
                rows[k]["version"] = r["version"]
        else:
            key = "rg:" + compact(clean_name(r["name"]))
            if key in rows:
                rows[key].setdefault("publisher", r["publisher"])
                rows[key].setdefault("install_date", r["install_date"])
                if not rows[key].get("version"):
                    rows[key]["version"] = r["version"]
            else:
                rows[key] = {
                    "key": key, "name": r["name"], "publisher": r["publisher"],
                    "version": r["version"], "install_date": r["install_date"],
                    "source": "registro",
                }

    for c in choco:
        k = find_match(c["name"])
        if k:
            rows[k]["choco_id"] = c["name"]
            if not rows[k].get("version"):
                rows[k]["version"] = c["version"]
            continue
        # aliases do choco (python3 -> python, python314 -> python, vcredist140 -> vcredist…)
        attached = False
        cn = compact(c["name"])
        for v2 in rows.values():
            cc = v2.get("choco_id")
            if cc and (cn.startswith(compact(cc)) or compact(cc).startswith(cn)):
                if abs(len(cn) - len(compact(cc))) <= 5:
                    attached = True
                    break
        if attached:
            continue
        key = "ch:" + cn
        if key in rows:
            rows[key].setdefault("choco_id", c["name"])
        else:
            rows[key] = {
                "key": key, "name": re.sub(r"[-_]", " ", c["name"]).title(),
                "choco_id": c["name"], "version": c["version"], "source": "choco",
            }

    n_novos = n_att = 0
    for k, v in rows.items():
        exists = db.execute("SELECT id FROM apps WHERE key=?", (k,)).fetchone()
        cat, motivo = classify(v["name"], v.get("publisher"), v.get("choco_id"), v.get("winget_id"))
        if exists:
            db.execute(
                "UPDATE apps SET name=?, publisher=?, version=?, winget_id=?, choco_id=?, "
                "install_date=?, last_seen=?, source=? WHERE id=?",
                (v["name"], v.get("publisher"), v.get("version"), v.get("winget_id"), v.get("choco_id"),
                 v.get("install_date"), TODAY(), v["source"], exists["id"]),
            )
            n_att += 1
        else:
            cur = db.execute(
                "INSERT INTO apps (key,name,publisher,version,winget_id,choco_id,install_date,"
                "hidden_auto,is_new,first_seen,last_seen,source) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (k, v["name"], v.get("publisher"), v.get("version"), v.get("winget_id"), v.get("choco_id"),
                 v.get("install_date"), 1 if cat != "ferramenta" else 0, 0 if empty else 1,
                 TODAY(), TODAY(), v["source"]),
            )
            n_novos += 1
            dbmod.update_fts_row(db, cur.lastrowid)

    n_sum = db.execute(
        "UPDATE apps SET last_seen=NULL WHERE last_seen IS NOT NULL AND last_seen<?", (TODAY(),)
    ).rowcount

    n_ext = 0
    for e in exts:
        exists = db.execute("SELECT id FROM extensions WHERE ext_id=?", (e["ext_id"],)).fetchone()
        if exists:
            db.execute("UPDATE extensions SET last_seen=? WHERE id=?", (TODAY(), exists["id"]))
        else:
            db.execute(
                "INSERT INTO extensions (ext_id,name,is_new,first_seen,last_seen) VALUES (?,?,?,?,?)",
                (e["ext_id"], e["ext_id"], 0 if empty else 1, TODAY(), TODAY()),
            )
            n_ext += 1

    db.commit()
    total = db.execute("SELECT COUNT(*) c FROM apps").fetchone()["c"]
    db.close()

    return {
        "winget": len(wing), "choco": len(choco), "registro": len(reg),
        "extensoes": len(exts), "novos": n_novos, "atualizados": n_att,
        "ext_novos": n_ext, "total": total, "saidos": n_sum,
    }
