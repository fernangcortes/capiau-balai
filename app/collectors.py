# -*- coding: utf-8 -*-
"""Coletores: winget export, choco list, registro (PowerShell), extensões VS Code.
Mesclagem por identidade compacta (exata → contenção com razão >= 0.75)."""
import datetime
import json
import os
import re
import sqlite3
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
            "install_location": (i.get("Local") or "").strip().strip('"'),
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


# ================================================================ ferramentas CLI
# pip (scripts por python), npm global, uv tool, scoop e varredura do PATH.
# Fontes invisíveis aos outros coletores: hermes, kimi, uv, yt-dlp, dart…
# Cada ferramenta carrega os caminhos onde foi achada → detecta cópias duplicadas
# e instalações fora do lugar (Downloads, Temp, raiz do disco…).

EXE_EXT = (".exe", ".cmd", ".bat", ".ps1", ".sh")

# Em pastas "internas" (venv/Scripts, AppData\Local\hermes\**), só estes exes
# viram ferramenta — o resto é dependência do ambiente (fastapi, uvicorn…).
KNOWN_CLI = {
    "hermes", "claude", "codex", "opencode", "aider", "uv", "uvx", "pipx",
    "gh", "node", "npm", "npx", "python", "pythonw", "pip", "ruff", "pytest",
    "mypy", "ollama", "ffmpeg", "ffprobe", "ffplay", "yt-dlp", "git", "cargo",
    "go", "docker", "kubectl", "terraform", "deno", "bun", "pnpm", "yarn",
    "magick", "sqlite-vec", "fastembed", "windsurf", "antigravity",
}

# compact(alias) -> compact(canônico): junta "kimi-code"+"kimi", "npm"+"node"…
ALIAS_CLI = {"kimicode": "kimi", "npm": "node", "npx": "node"}

# exe curto que deve casar com o app gráfico já conhecido (linha do registro/winget)
CLI_NAME_ALIASES = {"code": "visual studio code"}

# scripts de biblioteca que NÃO são ferramentas mesmo casando com o pacote
PIP_NOISE = {"idna", "pygmentize", "f2py", "isympy", "wheelfile"}

# nomes que ficam em minúsculas, como o próprio projeto escreve
KEEP_LOWER = {"yt-dlp", "uv", "uvx", "pip", "pipx", "pnpm"}

# pastas na raiz do disco que NÃO são suspeitas
ROOT_OK = {"tools", "programs", "programas", "apps", "bin", "opt", "dev"}


def tool_name(stem: str) -> str:
    """Display amigável para nome de executável/pacote."""
    stem = stem.rsplit("/", 1)[-1]
    stem = re.sub(r"^@[^/]+/", "", stem)
    if stem.lower() in KEEP_LOWER:
        return stem
    segs = [s for s in re.split(r"[-_]", stem) if s]
    words = []
    for w in segs:
        wl = w.lower()
        if wl in ACRONYMS:
            words.append(ACRONYMS[wl])
        elif wl in KEEP_LOWER:
            words.append(wl)
        else:
            words.append(w.title())
    return " ".join(words) or stem


def _tool_key(name: str) -> str:
    """Chave de identidade entre fontes CLI: normaliza versões e aliases."""
    ck = compact(name)
    ck = re.sub(r"^(pip|python)[0-9.]*$", r"\1", ck)  # pip3.14 -> pip, python314 -> python
    return ALIAS_CLI.get(ck, ck)


def flag_location(path: str) -> str | None:
    """Motivo de 'lugar estranho' para um caminho, ou None se ok."""
    if not path:
        return None
    pl = path.replace("/", "\\").lower()
    for frag, motivo in (("\\downloads\\", "na pasta Downloads"),
                         ("\\temp\\", "em pasta temporária"),
                         ("$recycle.bin", "na lixeira"),
                         ("\\onedrive\\", "no OneDrive (nuvem)")):
        if frag in pl:
            return motivo
    home = os.path.expanduser("~").lower().rstrip("\\/") + "\\"
    if pl.startswith(home):
        rest = pl[len(home):]
        if rest.count("\\") == 1 and rest.startswith("desktop\\"):
            return "solto na área de trabalho"
    d = Path(path).resolve().parent.as_posix().lower()
    if re.fullmatch(r"[a-z]:/[^/]+", d):
        base = d.rsplit("/", 1)[-1]
        if base not in ROOT_OK and not base.startswith("python"):
            return "na raiz do disco (pasta própria)"
    return None


def _pythons() -> list[Path]:
    """Pythons no PATH (where python), sem alias da WindowsApps nem duplicados."""
    try:
        r = _run(["cmd", "/c", "where", "python"], timeout=60)
    except Exception:
        return []
    out: list[Path] = []
    for line in r.stdout.splitlines():
        p = Path(line.strip())
        if p.name.lower() == "python.exe" and "windowsapps" not in str(p).lower() \
                and p.exists() and p not in out:
            out.append(p)
    return out


def _venv(py: Path) -> bool:
    try:
        r = _run([str(py), "-c", "import sys; print(sys.prefix==sys.base_prefix)"], timeout=60)
        return r.stdout.strip() == "False"
    except Exception:
        return True  # na dúvida, pula (venv lota o inventário de dependências)


def pip_tools(py: Path) -> list[dict]:
    """Exes de console em Scripts do python, com versão do pip list."""
    scripts = py.parent / "Scripts"
    if not scripts.is_dir():
        return []
    try:
        r = _run([str(py), "-m", "pip", "list", "--format=json"], timeout=180)
        pkgs = json.loads(r.stdout)
    except Exception:
        pkgs = []
    ver = {_tool_key(p["name"]): p["version"] for p in pkgs if p.get("name")}
    tools = []
    for f in sorted(scripts.iterdir()):
        if not f.is_file() or f.suffix.lower() not in EXE_EXT:
            continue
        stem = f.stem
        if stem.lower().startswith(("python", "idle")):
            continue
        k = _tool_key(stem)
        if k not in ver and stem.lower() not in KNOWN_CLI:
            continue  # script de biblioteca (normalizer, idna…) — não é ferramenta
        tools.append({"name": tool_name(stem), "version": ver.get(k, ""),
                      "kind": "pip", "paths": [str(f)]})
    return tools


def npm_tools() -> list[dict]:
    try:
        r = _run(["cmd", "/c", "npm", "root", "-g"], timeout=60)
        root = Path(r.stdout.strip())
    except Exception:
        return []
    try:
        r = _run(["cmd", "/c", "npm", "ls", "-g", "--depth=0", "--json"], timeout=120)
        data = json.loads(r.stdout)
    except Exception:
        return []
    tools = []
    for name, info in (data.get("dependencies") or {}).items():
        tools.append({"name": tool_name(name), "version": (info or {}).get("version", ""),
                      "kind": "npm", "paths": [str(root / name)]})
    return tools


def uv_tools() -> list[dict]:
    try:
        r = _run(["cmd", "/c", "uv", "tool", "list"], timeout=120)
    except Exception:
        return []
    tools = []
    for line in r.stdout.splitlines():
        s = line.strip()
        if not s.startswith("- "):
            continue
        m = re.match(r"^(\S+)\s+v?(\d[\w.]*)", s[2:].strip())
        if m:
            tools.append({"name": tool_name(m.group(1)), "version": m.group(2),
                          "kind": "uv", "paths": []})
    return tools


def scoop_tools() -> list[dict]:
    shims = Path(os.path.expanduser("~")) / "scoop" / "shims"
    try:
        r = _run(["cmd", "/c", "scoop", "list"], timeout=120)
    except Exception:
        return []
    tools = []
    for line in r.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2 and not line[:1].isspace() and not parts[0].startswith(("Installed", "----", "Name")):
            tools.append({"name": tool_name(parts[0]), "version": parts[1],
                          "kind": "scoop", "paths": []})
    if shims.is_dir():
        for f in sorted(shims.iterdir()):
            if f.suffix.lower() not in EXE_EXT:
                continue
            for t in tools:
                if compact(t["name"]) == compact(f.stem):
                    t["paths"].append(str(f))
    return tools


def path_walk() -> tuple[list[dict], list[tuple[str, str]]]:
    """Executáveis em pastas de ferramentas do PATH.

    - pastas do usuário (bin, scoop, npm, kimi, dotnet tools, C:\\yt-dlp…) → viram linhas
    - venv/Scripts e AppData\\Local\\hermes\\** → só KNOWN_CLI
    - chocolatey/bin → só devolve (stem, caminho) p/ anexar às linhas choco
    - pastas de sistema / Program Files → fora (registro já cobre)
    """
    tools: dict[str, dict] = {}
    choco_shims: list[tuple[str, str]] = []
    home_l = os.path.expanduser("~").lower()
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        d = entry.strip().strip('"').rstrip("\\/")
        if not d:
            continue
        dl = d.lower()
        if dl.startswith(("c:\\windows", "c:\\program files")) or dl.startswith(("/mingw", "/usr")):
            continue
        if "windowsapps" in dl:
            continue
        if re.search(r"[\\/]git[\\/](usr|mingw\d+)[\\/]bin[\\/]?$", dl):
            continue  # coreutils MSYS do Git for Windows — não são ferramentas do usuário
        if re.search(r"[\\/]scripts[\\/]?$", dl):
            continue  # Scripts de python: pip_tools cuida; venvs entram pelo glob abaixo
        p = Path(d)
        if not p.is_dir():
            continue
        interna = ("venv" in dl) or (dl.startswith(home_l + "\\appdata\\local\\hermes"))
        for f in sorted(p.iterdir()):
            if not f.is_file() or f.suffix.lower() not in EXE_EXT:
                continue
            stem = f.stem
            if interna and stem.lower() not in KNOWN_CLI:
                continue
            if dl == "c:\\programdata\\chocolatey\\bin":
                choco_shims.append((stem, str(f)))
                continue
            t = tools.setdefault(_tool_key(stem), {"name": tool_name(stem),
                                                   "version": "", "kind": "path", "paths": []})
            t["paths"].append(str(f))
    # venvs do hermes não estão garantidamente no PATH — varre explícita
    hermes_root = Path(home_l) / "AppData" / "Local" / "hermes"
    if hermes_root.is_dir():
        for scripts in hermes_root.glob("**/Scripts"):
            if not scripts.is_dir():
                continue
            for f in sorted(scripts.iterdir()):
                if not f.is_file() or f.suffix.lower() not in EXE_EXT:
                    continue
                if f.stem.lower() not in KNOWN_CLI:
                    continue
                t = tools.setdefault(_tool_key(f.stem), {"name": tool_name(f.stem),
                                                         "version": "", "kind": "path", "paths": []})
                t["paths"].append(str(f))
    return list(tools.values()), choco_shims


def _dedup_paths(paths: list[str]) -> list[str]:
    """1 caminho representativo por pasta (prefere .exe)."""
    by_dir: dict[str, str] = {}
    for p in paths:
        f = Path(p)
        d = f.parent.as_posix().lower()
        cur = by_dir.get(d)
        if cur is None or (f.suffix.lower() == ".exe" and not cur.lower().endswith(".exe")):
            by_dir[d] = p
    return sorted(by_dir.values())


def cli_scan() -> dict:
    """Todas as ferramentas de linha de comando, mescladas por identidade.
    Retorna {"tools": [{name, version, kind, paths}], "choco_shims": [(stem, path)]}."""
    all_tools: list[dict] = []
    for py in _pythons():
        if _venv(py):
            continue
        all_tools += pip_tools(py)
    all_tools += npm_tools() + uv_tools() + scoop_tools()
    walked, choco = path_walk()
    all_tools += walked

    merged: dict[str, dict] = {}
    for t in all_tools:
        k = _tool_key(t["name"])
        m = merged.setdefault(k, {"name": "", "version": "", "kinds": [], "paths": []})
        if compact(t["name"]) == k and compact(m["name"]) != k:
            m["name"] = t["name"]  # nome que bate com a chave vence
        elif not m["name"] or len(compact(t["name"])) > len(compact(m["name"])):
            m["name"] = t["name"]
        if t["version"] and not m["version"]:
            m["version"] = t["version"]
        if t["kind"] not in m["kinds"]:
            m["kinds"].append(t["kind"])
        m["paths"] += t["paths"]

    tools = [{"name": m["name"], "version": m["version"], "kind": "+".join(m["kinds"]),
              "paths": _dedup_paths(m["paths"])} for m in merged.values()]
    tools.sort(key=lambda t: compact(t["name"]))
    return {"tools": tools, "choco_shims": choco}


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
            rows[k]["install_location"] = r["install_location"]
            if not rows[k].get("version"):
                rows[k]["version"] = r["version"]
        else:
            key = "rg:" + compact(clean_name(r["name"]))
            if key in rows:
                rows[key].setdefault("publisher", r["publisher"])
                rows[key].setdefault("install_date", r["install_date"])
                rows[key].setdefault("install_location", r["install_location"])
                if not rows[key].get("version"):
                    rows[key]["version"] = r["version"]
            else:
                rows[key] = {
                    "key": key, "name": r["name"], "publisher": r["publisher"],
                    "version": r["version"], "install_date": r["install_date"],
                    "install_location": r["install_location"], "source": "registro",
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

    # ------------------------------------------------------------------ CLI
    # pip/npm/uv/scoop/PATH — fontes invisíveis aos outros coletores. Cada
    # ferramenta carrega os caminhos onde foi achada (cópias duplicadas,
    # lugares suspeitos). tool_paths é repopulada a cada varredura.
    cli = cli_scan(); prog("cli", len(cli["tools"]))
    db.execute("DELETE FROM tool_paths")

    def attach_paths(key, paths, kind):
        for p in paths:
            db.execute("INSERT OR IGNORE INTO tool_paths (key, path, kind) VALUES (?,?,?)",
                       (key, p, kind))

    for t in cli["tools"]:
        busca = CLI_NAME_ALIASES.get(_tool_key(t["name"]), t["name"])
        k = find_match(busca)
        if k:
            if not rows[k].get("version"):
                rows[k]["version"] = t["version"]
            attach_paths(k, t["paths"], t["kind"])
        else:
            key = "cl:" + _tool_key(t["name"])
            if key in rows:
                if not rows[key].get("version"):
                    rows[key]["version"] = t["version"]
                attach_paths(key, t["paths"], t["kind"])
            else:
                rows[key] = {
                    "key": key, "name": t["name"], "version": t["version"],
                    "source": "cli",
                }
                attach_paths(key, t["paths"], t["kind"])

    # shims do chocolatey -> anexa o caminho às linhas choco existentes
    for stem, path in cli["choco_shims"]:
        for k2, v2 in rows.items():
            if v2.get("choco_id") and compact(v2["choco_id"]) == compact(stem):
                attach_paths(k2, [path], "choco")
                break

    n_novos = n_att = 0
    for k, v in rows.items():
        exists = db.execute("SELECT id FROM apps WHERE key=?", (k,)).fetchone()
        cat, motivo = classify(v["name"], v.get("publisher"), v.get("choco_id"), v.get("winget_id"))
        if exists:
            db.execute(
                "UPDATE apps SET name=?, publisher=?, version=?, winget_id=?, choco_id=?, "
                "install_date=?, install_location=?, last_seen=?, source=? WHERE id=?",
                (v["name"], v.get("publisher"), v.get("version"), v.get("winget_id"), v.get("choco_id"),
                 v.get("install_date"), v.get("install_location"), TODAY(), v["source"], exists["id"]),
            )
            n_att += 1
        else:
            cur = db.execute(
                "INSERT INTO apps (key,name,publisher,version,winget_id,choco_id,install_date,"
                "install_location,hidden_auto,is_new,first_seen,last_seen,source) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (k, v["name"], v.get("publisher"), v.get("version"), v.get("winget_id"), v.get("choco_id"),
                 v.get("install_date"), v.get("install_location"), 1 if cat != "ferramenta" else 0, 0 if empty else 1,
                 TODAY(), TODAY(), v["source"]),
            )
            n_novos += 1
            dbmod.update_fts_row(db, cur.lastrowid)

    # poda: linhas derivadas 'cli' que não foram re-detectadas nesta varredura somem
    # (são dados derivados, baratos de reconstruir — não viram lixo acumulado)
    cli_keys = [k for k in rows if k.startswith("cl:")]
    if cli_keys:
        ph = ",".join("?" * len(cli_keys))
        mortos = db.execute(
            f"SELECT id FROM apps WHERE source='cli' AND key NOT IN ({ph})", cli_keys
        ).fetchall()
    else:
        mortos = db.execute("SELECT id FROM apps WHERE source='cli'").fetchall()
    for m in mortos:
        try:
            db.execute("DELETE FROM apps_fts WHERE rowid=?", (m["id"],))
        except sqlite3.DatabaseError:
            dbmod.rebuild_fts(db)  # índice FTS corrompido por acesso concorrente — reconstrói
            break
        db.execute("DELETE FROM apps WHERE id=?", (m["id"],))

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
        "extensoes": len(exts), "cli": len(cli["tools"]), "novos": n_novos,
        "atualizados": n_att, "ext_novos": n_ext, "total": total, "saidos": n_sum,
    }
