# -*- coding: utf-8 -*-
"""Suíte canônica do CapIAu Balai (portada do antigo verificar.py).

Comando: .venv/Scripts/python -m pytest -q

Marcadores (fora da suíte padrão, ver pytest.ini):
  slow    — pesados: carregam modelo de embeddings / exigem catálogo indexado
  desktop — dependem de artefatos do build e do desktop (exe, banco do dist, atalho)

Sob demanda:
  .venv/Scripts/python -m pytest -m slow
  .venv/Scripts/python -m pytest -m desktop
"""
import compileall
import re
import subprocess
from pathlib import Path

import numpy as np
import pytest

from app import config
from app import db as dbmod
from app import search as sm
from app.classifier import classify
from app.collectors import clean_name, compact, id_to_name

ROOT = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------- sintaxe
def test_sintaxe_app():
    assert compileall.compile_dir(str(ROOT / "app"), quiet=1)


# ---------------------------------------------------------------- coletores
@pytest.mark.parametrize("pid,esperado", [
    ("GitHub.cli", "GitHub CLI"),
    ("GitHub.CopilotApp", "Copilot App"),
    ("Microsoft.VisualStudioCode", "Visual Studio Code"),
    ("Adobe.Acrobat.Pro", "Acrobat Pro"),
    ("AntibodySoftware.WizTree", "Wiz Tree"),
    ("Python.Python.3.12", "Python"),
])
def test_id_to_name(pid, esperado):
    assert id_to_name(pid) == esperado


@pytest.mark.parametrize("nome,esperado", [
    ("Adobe Acrobat (64-bit)", "adobeacrobat"),
    ("WizTree v4.32", "wiztree"),
    ("Lidarr version 3.1.0", "lidarr"),
    ("NDI 6 Tools", "nditools"),
])
def test_clean_name(nome, esperado):
    assert compact(clean_name(nome)) == esperado


# ---------------------------------------------------------------- classificador
@pytest.mark.parametrize("nome,pub,winget_id,esperado", [
    ("Copilot", "Microsoft Corporation", None, "sistema"),
    ("GitHub Copilot", "GitHub Inc.", "GitHub.CopilotApp", "ferramenta"),
    ("Microsoft Visual Studio Code (User)", "Microsoft Corporation", None, "ferramenta"),
    ("Python 3.14.7 Documentation (64-bit)", "Python Software Foundation", None, "dependencia"),
])
def test_classifier(nome, pub, winget_id, esperado):
    kwargs = {"winget_id": winget_id} if winget_id else {}
    assert classify(nome, pub, **kwargs)[0] == esperado


# ---------------------------------------------------------------- search._first_vec
@pytest.mark.parametrize("amostra", [
    [np.array([1.0, 2.0])],
    np.array([1.0, 2.0]),
    np.array([[1.0, 2.0]]),
])
def test_first_vec_formatos(amostra):
    assert [round(x, 3) for x in sm._first_vec(amostra)] == [1.0, 2.0]


# ---------------------------------------------------------------- config
def test_embed_fallback():
    assert config.EMBED_FALLBACK == "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


# ---------------------------------------------------------------- docs
def test_docs_prompts_completos():
    # arquivo de trabalho local (não versionado no repo público) — pula no CI
    docs = ROOT / "docs" / "prompts-nova-sessao.md"
    if not docs.exists():
        pytest.skip("docs/prompts-nova-sessao.md ausente (arquivo local de trabalho)")
    texto = docs.read_text(encoding="utf-8")
    assert "Plano de commits" in texto, "seção 'Plano de commits' ausente no doc"
    partes = re.split(r"(?m)^(?=## Prompt )", texto)
    blocos = [p for p in partes if p.startswith("## Prompt ")]
    assert len(blocos) >= 12, f"esperado >= 12 prompts, achei {len(blocos)}"
    for b in blocos:
        assert "Me faça perguntas" in b, "prompt sem a instrução final 'Me faça perguntas'"


# ---------------------------------------------------------------- artefatos de distribuição (desktop)
@pytest.mark.desktop
def test_artefatos_distribuicao():
    exe = ROOT / "dist" / "CapIAuBalai" / "CapIAuBalai.exe"
    assert exe.exists(), f"exe ausente: {exe}"
    assert (exe.parent / "dados" / "capiau.db").exists(), "banco não copiado para dist\\CapIAuBalai\\dados\\"
    assert (ROOT / "dados" / "capiau.db").exists(), "banco dev ausente (dados/capiau.db)"


@pytest.mark.desktop
def test_atalho_desktop():
    exe = ROOT / "dist" / "CapIAuBalai" / "CapIAuBalai.exe"
    lnk = Path.home() / "Desktop" / "CapIAu Balai.lnk"
    assert lnk.exists(), f"atalho ausente: {lnk}"
    out = subprocess.run(
        ["powershell.exe", "-NoProfile", "-Command",
         "(New-Object -ComObject WScript.Shell).CreateShortcut('" + str(lnk) + "').TargetPath"],
        capture_output=True, text=True, timeout=60,
    ).stdout.strip()
    assert out.lower() == str(exe).lower(), f"atalho aponta para: {out}"


# ---------------------------------------------------------------- busca semântica real (slow)
@pytest.mark.slow
def test_busca_semantica_gravar_tela_acha_obs():
    if not config.DB_PATH.exists():
        pytest.skip("banco dev não existe (dados/capiau.db)")
    db = dbmod.connect()
    try:
        m, dim = sm.get_embedder(db, wait=True)
        assert m is not None, "nenhum modelo de embeddings carregou"
        assert dim and dim > 0, f"dimensão inválida: {dim}"
        res = sm.query(db, "gravar a tela", limit=40)
        obs = next((it for it in res["items"] if "obs" in it["name"].lower()), None)
        assert obs is not None, (
            "OBS não veio na busca 'gravar a tela' — índice de vetores vazio? "
            "topo: " + ", ".join(it["name"] for it in res["items"][:10])
        )
        assert "semantica" in (obs.get("matched_by") or ""), (
            f"OBS apareceu só por texto (matched_by={obs.get('matched_by')!r}) — vetores não usados"
        )
    finally:
        db.close()
