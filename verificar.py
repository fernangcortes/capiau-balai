# -*- coding: utf-8 -*-
"""CapIAu Balai — verificação ad-hoc (não substitui pytest; cobre regressões conhecidas).

Uso: .venv/Scripts/python verificar.py
Sai com 0 se tudo passar; imprime PASS/FAIL por checagem.
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

results = []
def rec(n, c, e=""):
    results.append((n, bool(c), e))

# 1) sintaxe de todo o app/
import compileall
rec("compileall app/", bool(compileall.compile_dir(str(ROOT / "app"), quiet=1)))

# 2) funções puras dos coletores (regressões de mesclagem/derivação de nomes)
from app.collectors import id_to_name, clean_name, compact
casos_id = [
    ("GitHub.cli", "GitHub CLI"),
    ("GitHub.CopilotApp", "Copilot App"),
    ("Microsoft.VisualStudioCode", "Visual Studio Code"),
    ("Adobe.Acrobat.Pro", "Acrobat Pro"),
    ("AntibodySoftware.WizTree", "Wiz Tree"),
    ("Python.Python.3.12", "Python"),
]
for pid, esperado in casos_id:
    rec(f"id_to_name({pid})", id_to_name(pid) == esperado, id_to_name(pid))
casos_clean = [
    ("Adobe Acrobat (64-bit)", "adobeacrobat"),
    ("WizTree v4.32", "wiztree"),
    ("Lidarr version 3.1.0", "lidarr"),
    ("NDI 6 Tools", "nditools"),
]
for nome, esperado in casos_clean:
    rec(f"clean_name({nome!r})", compact(clean_name(nome)) == esperado, compact(clean_name(nome)))

# 3) classificador (regressões: Copilot MS vs GitHub Copilot, VS Code, componentes)
from app.classifier import classify
rec("Copilot (MS) = sistema", classify("Copilot", "Microsoft Corporation")[0] == "sistema")
rec("GitHub Copilot = ferramenta",
    classify("GitHub Copilot", "GitHub Inc.", winget_id="GitHub.CopilotApp")[0] == "ferramenta")
rec("VS Code = ferramenta",
    classify("Microsoft Visual Studio Code (User)", "Microsoft Corporation")[0] == "ferramenta")
rec("Python Documentation = dependencia",
    classify("Python 3.14.7 Documentation (64-bit)", "Python Software Foundation")[0] == "dependencia")

# 4) search._first_vec aceita os 3 formatos do fastembed
import numpy as np
from app import search as sm
rec("vec lista", [round(x, 3) for x in sm._first_vec([np.array([1.0, 2.0])])] == [1.0, 2.0])
rec("vec 1d", [round(x, 3) for x in sm._first_vec(np.array([1.0, 2.0]))] == [1.0, 2.0])
rec("vec 2d", [round(x, 3) for x in sm._first_vec(np.array([[1.0, 2.0]]))] == [1.0, 2.0])

# 5) config: fallback de embeddings existe no fastembed
from app import config
rec("EMBED_FALLBACK = MiniLM-v2",
    config.EMBED_FALLBACK == "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")

# 6) artefatos de distribuição
exe = ROOT / "dist" / "CapIAuBalai" / "CapIAuBalai.exe"
rec("exe existe", exe.exists(), str(exe))
rec("dados do exe tem banco", (exe.parent / "dados" / "capiau.db").exists())
rec("banco dev existe", (ROOT / "dados" / "capiau.db").exists())
lnk = Path.home() / "Desktop" / "CapIAu Balai.lnk"
if lnk.exists():
    out = subprocess.run(
        ["powershell.exe", "-NoProfile", "-Command",
         "(New-Object -ComObject WScript.Shell).CreateShortcut('" + str(lnk) + "').TargetPath"],
        capture_output=True, text=True, timeout=60).stdout.strip()
    rec("atalho aponta pro exe", out.lower() == str(exe).lower(), out)
else:
    rec("atalho aponta pro exe", False, "sem .lnk")

# 7) docs da nova sessão
docs = ROOT / "docs" / "prompts-nova-sessao.md"
if docs.exists():
    d = docs.read_text(encoding="utf-8")
    rec("docs prompts completos", d.count("Me faça perguntas") >= 12 and "Plano de commits" in d)
else:
    rec("docs prompts completos", False, "arquivo ausente")

fails = [n for n, c, e in results if not c]
for n, c, e in results:
    print(("PASS " if c else "FAIL ") + n + (f"  [{e}]" if e else ""))
print()
print("RESULTADO:", "TODOS PASS" if not fails else f"{len(fails)} FALHA(S): {fails}")
sys.exit(0 if not fails else 1)
