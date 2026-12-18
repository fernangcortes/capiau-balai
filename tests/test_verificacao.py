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
import os
import re
import subprocess
from pathlib import Path

import numpy as np
import pytest

from app import config
from app import db as dbmod
from app import search as sm
from app import collectors
from app.classifier import classify
from app.collectors import clean_name, compact, id_to_name
from app.collectors import tool_name, _tool_key, flag_location, _dedup_paths
from app import launcher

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


# ---------------------------------------------------------------- ferramentas CLI
def test_tool_name():
    assert tool_name("hermes") == "Hermes"
    assert tool_name("ffmpeg") == "FFmpeg"
    assert tool_name("kimi-code") == "Kimi Code"
    assert tool_name("@moonshot-ai/kimi-code") == "Kimi Code"
    assert tool_name("yt-dlp") == "yt-dlp"
    assert tool_name("uv") == "uv"


def test_tool_key():
    assert _tool_key("pip3.14") == "pip"      # pip3.x -> pip
    assert _tool_key("python314") == "python"
    assert _tool_key("kimi-code") == "kimi"   # alias
    assert _tool_key("npm") == "node"         # npm/npx -> node
    assert _tool_key("uvx") == "uvx"
    assert _tool_key("scoop-search") == "scoopsearch"  # ferramentas distintas não mesclam


def test_dedup_paths():
    assert _dedup_paths([r"C:\a\b\t.cmd", r"C:\a\b\t.exe"]) == [r"C:\a\b\t.exe"]
    assert len(_dedup_paths([r"C:\a\t.exe", r"C:\b\t.exe"])) == 2
    assert _dedup_paths([]) == []


def test_flag_location(monkeypatch, tmp_path):
    assert flag_location(r"C:\Users\usuario\Downloads\ffmpeg.exe") == "na pasta Downloads"
    assert flag_location(r"C:\Users\usuario\AppData\Local\Temp\x.exe") == "em pasta temporária"
    assert flag_location(r"C:\yt-dlp\yt-dlp.exe") == "na raiz do disco (pasta própria)"
    assert flag_location(r"C:\tools\dart-sdk\bin\dart.exe") is None
    assert flag_location(r"C:\Python314\python.exe") is None
    assert flag_location(r"C:\Program Files\OBS\obs64.exe") is None
    assert flag_location(r"C:\Users\usuario\scoop\shims\ffmpeg.exe") is None
    assert flag_location("") is None
    # caminho fictício: tmp_path real ficaria dentro de Temp e acertaria o motivo errado
    monkeypatch.setattr(os.path, "expanduser", lambda p="~": r"C:\FGCTEST")
    assert flag_location(r"C:\FGCTEST\Desktop\x.exe") == "solto na área de trabalho"
    assert flag_location(r"C:\FGCTEST\Desktop\programas\x\x.exe") is None


@pytest.mark.slow
def test_cli_scan_real():
    """Varredura real nesta máquina: acha hermes no venv e cópias de pip/python."""
    res = collectors.cli_scan()
    assert isinstance(res, dict) and "tools" in res and "choco_shims" in res
    names = {compact(t["name"]) for t in res["tools"]}
    assert "hermes" in names, "hermes não achado (KNOWN_CLI / varredura do venv)"
    assert any(t["paths"] for t in res["tools"]), "nenhuma ferramenta com caminho"
    assert any(len(t["paths"]) > 1 for t in res["tools"]), "nenhuma cópia duplicada"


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


# ---------------------------------------------------------------- launcher (abrir apps)
@pytest.mark.parametrize("base,app,esperado_min", [
    ("OBS Studio", {"name": "OBS Studio"}, 100),
    ("obs64", {"name": "OBS Studio"}, 45),
    ("chrome", {"name": "Google Chrome"}, 60),
    ("Code", {"name": "Visual Studio Code"}, 60),
    ("rustdesk", {"name": "RustDesk", "winget_id": "RustDesk.RustDesk"}, 90),
    ("firefox", {"name": "Mozilla Firefox", "winget_id": "Mozilla.Firefox"}, 60),
    ("unins000", {"name": "OBS Studio"}, 0),
    ("notepad", {"name": "Bloco de Notas"}, 0),
])
def test_exe_score(base, app, esperado_min):
    assert launcher._exe_score(base, app) >= esperado_min


def test_from_install_location(tmp_path):
    (tmp_path / "OBS Studio.exe").write_text("")
    (tmp_path / "unins000.exe").write_text("")
    (tmp_path / "locales").mkdir()
    app = {"name": "OBS Studio", "install_location": str(tmp_path)}
    alvo = launcher._from_install_location(app)
    assert alvo is not None and alvo.name == "OBS Studio.exe"


def test_from_install_location_subpasta(tmp_path):
    (tmp_path / "bin" / "64").mkdir(parents=True)
    (tmp_path / "bin" / "64" / "obs64.exe").write_text("")
    app = {"name": "OBS Studio", "install_location": str(tmp_path)}
    alvo = launcher._from_install_location(app)
    assert alvo is not None and alvo.name == "obs64.exe"


def test_open_app_abre_exe(monkeypatch, tmp_path):
    exe = tmp_path / "Alvo.exe"
    exe.write_text("")
    abriu = []
    monkeypatch.setattr(launcher.os, "startfile", lambda p: abriu.append(p), raising=False)
    monkeypatch.setattr(launcher, "_from_app_paths", lambda app: None)
    monkeypatch.setattr(launcher, "_from_start_menu", lambda app: None)
    r = launcher.open_app({"name": "Alvo", "install_location": str(tmp_path)})
    assert r["ok"] is True and r["via"] == "exe" and abriu == [str(exe)]


def test_open_app_sem_alvo(monkeypatch):
    monkeypatch.setattr(launcher, "_from_install_location", lambda app: None)
    monkeypatch.setattr(launcher, "_from_app_paths", lambda app: None)
    monkeypatch.setattr(launcher, "_from_start_menu", lambda app: None)
    monkeypatch.setattr(launcher, "_from_path_lookup", lambda app: None)
    monkeypatch.setattr(launcher, "_open_shell_fallback", lambda app: None)
    r = launcher.open_app({"name": "Alvo"})
    assert r["ok"] is False and "não achei" in r["msg"]


def test_open_app_loc_sem_match_nao_cai_em_outros(monkeypatch, tmp_path):
    # InstallLocation preenchido mas sem exe que case → desiste (não abre exe de outro app)
    (tmp_path / "OutraCoisa.exe").write_text("")
    abriu = []
    monkeypatch.setattr(launcher.os, "startfile", lambda p: abriu.append(p), raising=False)
    monkeypatch.setattr(launcher, "_from_app_paths", lambda app: tmp_path / "OutraCoisa.exe")
    r = launcher.open_app({"name": "Alvo", "install_location": str(tmp_path)})
    assert r["ok"] is False and abriu == []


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
