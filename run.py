# -*- coding: utf-8 -*-
"""Modo desenvolvedor: sobe o servidor e abre o navegador."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV_PY = ROOT / ".venv" / "Scripts" / "python.exe"

if __name__ == "__main__":
    py = str(VENV_PY if VENV_PY.exists() else sys.executable)
    subprocess.run([py, str(ROOT / "capiau.py")], cwd=str(ROOT))
