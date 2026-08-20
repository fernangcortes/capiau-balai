# -*- coding: utf-8 -*-
"""Heurística: separar ferramenta de sistema/dependência."""
import re

# Nomes de produtos Microsoft que SÃO ferramentas (exceções à regra do publisher)
MS_TOOLS = re.compile(
    r"visual studio code|vs code|powertoys|windows terminal|"
    r"visual studio 20\d\d(?!.*build)|visual studio community|professional|enterprise|"
    r"sql server management|ssms",
    re.IGNORECASE,
)

SISTEMA = re.compile(
    r"^(kb|qfe)\d+|windows (mail|media player|photo viewer|nt|defender|subsystem|"
    r"software development kit|sdk|iot|mobile|desktop runtime|desktop targeting|"
    r"app certification|team extension|kits)|internet explorer|microsoft edge$|"
    r"microsoft 365 copilot|microsoft copilot$|windowsappruntime|cortana|"
    r"paint$|notepad$|calculadora|media feature pack|diagnosticshub",
    re.IGNORECASE,
)

DEPENDENCIA = re.compile(
    r"redistributable|visual c\+\+|vcredist|\.net\s|\.net$|sdk|runtime|driver|"
    r"language pack|help pack|targeting pack|update for|hotfix|service pack|manifest|workload|"
    r"reference assemblies|setup configuration|wmi provider|installer$|msbuild|"
    r"certification kit|build tools|msi$|desktop extension|maintenance service|"
    r"service components|components$|"
    r"codec(?!\s*pack)|firmware|bootstrap|templates|apphost",
    re.IGNORECASE,
)

# Ids winget/choco de sistema (mesmo sem nome legível)
SIS_ID = re.compile(
    r"^microsoft\.(vclibs|windowsappruntime|dotnet|windowsdesktopruntime|windows\s*sdk|"
    r"appinstaller|edge$|onedrive|ui\.xaml|openjdk|sticky|store|windowsstore|vcredist|vcpp)|"
    r"^microsoft\.dotnet\.|\.sdk\.|\.runtime\.|dotnetfx|^vcredist",
    re.IGNORECASE,
)

PYTHON_JUNK = re.compile(
    r"development libraries|documentation|executables|standard library|tcl/tk|"
    r"test suite|pip bootstrap|add to path|core interpreter|assistance",
    re.IGNORECASE,
)

SYSTEM_PUBLISHERS = {
    "Microsoft Corporation": "sistema",
    "Microsoft": "sistema",
    "NewTek": "dependencia",
    "Windows": "sistema",
}

ADOBE_JUNK = re.compile(r"genuine service|refresh manager|update service|licensing|uxp", re.IGNORECASE)
BM_JUNK = re.compile(r"common components|utility$|accelerator", re.IGNORECASE)


def classify(name: str, publisher: str | None, choco_id: str | None = None, winget_id: str | None = None) -> tuple[str, str]:
    """Retorna ('ferramenta'|'sistema'|'dependencia', motivo)."""
    n = (name or "").strip()
    p = (publisher or "").strip()

    # Instalado deliberadamente via choco = ferramenta (exceto pacotes internos)
    if choco_id:
        if re.match(r"^(chocolatey|.*extension|KB\d|dotnetfx|vcredist|windowsupdate|.*workload|visualstudio-installer)", choco_id, re.IGNORECASE):
            return "dependencia", "pacote interno do chocolatey"
        return "ferramenta", "instalado via choco"

    if winget_id and SIS_ID.search(winget_id):
        return "dependencia", f"id de sistema ({winget_id})"

    if p.startswith("Python Software") and PYTHON_JUNK.search(n):
        return "dependencia", "componente do instalador Python"

    if re.match(r"^uninstall\b", n, re.IGNORECASE):
        return "dependencia", "helper de desinstalação"

    if p in SYSTEM_PUBLISHERS and not MS_TOOLS.search(n):
        tag = SYSTEM_PUBLISHERS[p]
        if SISTEMA.search(n) or DEPENDENCIA.search(n):
            return tag, "componente de sistema"
        return tag, f"publisher '{p}'"

    if p.startswith("Adobe") and ADOBE_JUNK.search(n):
        return "dependencia", "serviço interno Adobe"
    if p.startswith("Blackmagic") and BM_JUNK.search(n):
        return "dependencia", "componente interno Blackmagic"

    if SISTEMA.search(n):
        return "sistema", "padrão de nome de sistema"
    if DEPENDENCIA.search(n):
        return "dependencia", "padrão de nome de dependência"
    return "ferramenta", ""
