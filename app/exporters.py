# -*- coding: utf-8 -*-
"""Exportações (winget json / choco / markdown) e ações (abrir UniGetUI / winget)."""
import json
import subprocess
import sys
from pathlib import Path

from . import config, db as dbmod

WINGET_EXE = r"C:\Program Files\UniGetUI\UniGetUI.exe"


def app_rows(db, ids: list[int]) -> list[dict]:
    if not ids:
        return []
    q = ",".join("?" * len(ids))
    return [dict(r) for r in db.execute(f"SELECT * FROM apps WHERE id IN ({q})", ids).fetchall()]


def winget_import_json(rows: list[dict]) -> str:
    pkgs = [{"PackageIdentifier": r["winget_id"]} for r in rows if r.get("winget_id")]
    data = {
        "Sources": [{
            "Packages": pkgs,
            "SourceDetails": {
                "Argument": "https://cdn.winget.microsoft.com/cache",
                "Identifier": "Microsoft.Winget.Source_8wekyb3d8bbwe",
                "Name": "winget",
                "Type": "Microsoft.PreIndexed.Package",
            },
        }],
    }
    return json.dumps(data, ensure_ascii=False, indent=2)


def choco_line(rows: list[dict]) -> str:
    pkgs = [r["choco_id"] for r in rows if r.get("choco_id")]
    return ("choco install " + " ".join(pkgs) + " -y") if pkgs else ""


def markdown(rows: list[dict]) -> str:
    out = ["| App | winget | choco |", "|---|---|---|"]
    for r in sorted(rows, key=lambda x: x["name"].lower()):
        out.append(f"| {r['name']} | `{r['winget_id'] or '-'}` | `{r['choco_id'] or '-'}` |")
    return "\n".join(out)


def copy_to_clipboard(text: str):
    try:
        subprocess.run(["clip"], input=text.encode("utf-16-le"), timeout=5)
        return True
    except Exception:
        return False


def _unigetui_cli(args: list[str], timeout=15) -> bool:
    """Roda o CLI do UniGetUI; False se o CLI não respondeu."""
    exe = Path(WINGET_EXE)
    if not exe.exists():
        return False
    try:
        r = subprocess.run([str(exe)] + args, capture_output=True, text=True,
                           timeout=timeout, creationflags=subprocess.CREATE_NO_WINDOW)
        return r.returncode == 0
    except Exception:
        return False


def open_unigetui(ids: list[str]):
    """Abre o UniGetUI já na página do pacote (package show). Fallback: abre o app."""
    if ids and _unigetui_cli(["package", "show", "--id", ids[0], "--source", "winget"]):
        return True
    exe = Path(WINGET_EXE)
    if exe.exists():
        subprocess.Popen([str(exe)], creationflags=subprocess.CREATE_NO_WINDOW)
    return False


def open_winget_terminal(ids: list[str]):
    """Abre um terminal com o comando winget pronto (o usuário confirma)."""
    if not ids:
        return
    cmd = "winget install " + " ".join(f"--id {i}" for i in ids) + " --accept-source-agreements --accept-package-agreements"
    subprocess.Popen(["cmd", "/c", "start", "cmd", "/k", cmd], creationflags=subprocess.CREATE_NO_WINDOW)
