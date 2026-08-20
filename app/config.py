# -*- coding: utf-8 -*-
"""Caminhos e constantes do CapIAu Balai (portátil: tudo relativo ao executável)."""
import os
import sys
from pathlib import Path


def base_dir() -> Path:
    if getattr(sys, "frozen", False):  # PyInstaller
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


BASE_DIR = base_dir()
DADOS = BASE_DIR / "dados"
DB_PATH = DADOS / "capiau.db"
MODEL_DIR = DADOS / "modelos"
TMP_DIR = DADOS / "tmp"
DADOS.mkdir(parents=True, exist_ok=True)
MODEL_DIR.mkdir(parents=True, exist_ok=True)
TMP_DIR.mkdir(parents=True, exist_ok=True)

HOST = "127.0.0.1"
PORT = 8770

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODEL = "deepseek-v4-flash"
DEFAULT_EMBED_MODEL = "intfloat/multilingual-e5-large"
EMBED_FALLBACK = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"

ASSETS = Path(__file__).resolve().parent.parent / "assets"
WEB = Path(__file__).resolve().parent.parent / "web" / "static"

DEFAULTS = {
    "openrouter_key": "",
    "model": DEFAULT_MODEL,
    "embed_model": DEFAULT_EMBED_MODEL,
    "sugestoes_auto": "0",        # checar sugestões ao abrir
    "notificar_dot": "1",         # bolinha laranja no ícone
    "idioma": "pt-BR",
    "scan_on_start": "1",
    "mostrar_ocultos": "0",
}
