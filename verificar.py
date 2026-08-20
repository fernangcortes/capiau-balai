# -*- coding: utf-8 -*-
"""CapIAu Balai — atalho para a suíte pytest.

Comando canônico: .venv/Scripts/python -m pytest -q
Este arquivo roda a suíte rápida (o pytest.ini exclui slow/desktop por padrão)
e propaga o exit code. Checagens pesadas e de artefatos rodam sob demanda:
  .venv/Scripts/python -m pytest -m slow      # busca semântica real (embeddings)
  .venv/Scripts/python -m pytest -m desktop   # exe, banco do dist, atalho
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)  # garante que o pytest ache o pytest.ini mesmo rodando de outro cwd

try:
    import pytest
except ImportError:
    print("pytest não instalado — rode: .venv/Scripts/pip install -r requirements-dev.txt")
    sys.exit(2)

sys.exit(pytest.main(["-q"]))
