# -*- coding: utf-8 -*-
"""Abrir programas instalados a partir do Balai (ação "abrir").

Resolução em cascata — o primeiro acerto vence:
1. install_location (registro de desinstalação) → exe mais parecido na pasta
2. App Paths do registro (HKLM/HKCU) — cobre chrome.exe, Code.exe, obs64.exe…
3. atalhos .lnk do Start Menu (ProgramData + AppData) casando por nome
4. fallback: cmd /c start <nome> (resolução do shell: PATH + App Paths)

Nenhuma etapa abre "qualquer coisa": exe/atalho só é usado com um score
mínimo de semelhança com o nome do app (ou com o último segmento do winget id).
"""
import os
import re
import subprocess
from pathlib import Path

from .collectors import clean_name, compact

EXE_BAD = ("unins", "uninst", "setup", "install", "update", "crash",
           "helper", "broker", "service", "elevator", "report",
           "sync", "dsc", "tweak")
LNK_BAD = ("help", "uninstall", "unins", "readme", "manual", "license",
           "about", "docs", "documentation")
# tokens genéricos demais para virar comando no `where` (control → Painel de Controle…)
PATH_BAD = ("control", "panel", "panels", "studio", "player", "media", "center",
            "manager", "editor", "viewer", "console", "remote", "desktop",
            "client", "server", "service", "services", "pack", "codec",
            "runtime", "redistributable", "sdk", "build", "tools", "tool",
            "launcher", "app", "apps", "core", "common", "update", "setup",
            "install", "uninstall", "help", "readme", "docs", "manual",
            "license", "support", "sdk", "api")
APP_PATHS_KEY = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"
SCORE_ABRE_EXE = 45
SCORE_ABRE_LNK = 60


def _identidades(app: dict) -> list[tuple[str, str]]:
    """Pares (tipo, forma compacta) que representam o app ao casar nomes."""
    out = []
    if app.get("winget_id"):
        last = app["winget_id"].rsplit(".", 1)[-1]
        if last:
            out.append(("wg", compact(last)))
    for s in (app.get("name") or "", clean_name(app.get("name") or "")):
        c = compact(s)
        if c:
            out.append(("name", c))
    return out


def _exe_score(base: str, app: dict) -> float:
    """0-100: quão bem um nome (exe/atalho, sem extensão) representa o app.

    Exe derivado (ident do app + sufixo: "...Updater", "...Sync") recebe nota
    baixa — é apoio, não o programa em si.
    """
    b = compact(base)
    if not b:
        return 0
    for tipo, c in _identidades(app):
        if c == b:
            return 100 if tipo == "name" else 90
        if c in b:
            # exe = ident + sufixo → apoio (updater/sync/helper…), não o app
            return 25
        if b in c:
            # exe é o núcleo do nome do app (Acrobat ⊂ Adobe Acrobat)
            return 60 + 20 * (len(b) / len(c))
    for tok in re.findall(r"[a-z0-9]{3,}", (app.get("name") or "").lower()):
        if tok in b or b in tok:
            return 50
    return 0


def _from_install_location(app: dict) -> Path | None:
    """Exe mais parecido com o app dentro da pasta de instalação."""
    loc = (app.get("install_location") or "").strip().strip('"')
    if not loc:
        return None
    root = Path(loc)
    if not root.is_dir():
        return None
    best, best_score, vistos = None, 0.0, 0
    for dirpath, dirnames, filenames in os.walk(root):
        rel = Path(dirpath).relative_to(root)
        if len(rel.parts) > 3:
            dirnames[:] = []
            continue
        # poda: pastas de suporte/localização não têm o exe principal
        dirnames[:] = [d for d in dirnames
                       if not d.startswith((".", "_"))
                       and d.lower() not in ("locales", "resources", "icons",
                                             "fonts", "themes", "plugins")]
        for fn in filenames:
            if not fn.lower().endswith(".exe"):
                continue
            vistos += 1
            stem = Path(fn).stem
            if any(bad in stem.lower() for bad in EXE_BAD):
                continue
            s = _exe_score(stem, app)
            if s > best_score:
                best, best_score = Path(dirpath) / fn, s
                if s >= 90:
                    return best
            if vistos >= 600:
                return best if best_score >= SCORE_ABRE_EXE else None
    return best if best_score >= SCORE_ABRE_EXE else None


def _reg_default(key):
    """Valor default de uma chave do registro (None se não houver)."""
    try:
        import winreg
        return winreg.QueryValueEx(key, None)[0]
    except OSError:
        try:
            import winreg
            return winreg.QueryValueEx(key, "")[0]
        except OSError:
            return None


def _from_app_paths(app: dict) -> Path | None:
    """App Paths do registro (HKLM/HKCU): caminho direto de exes conhecidos."""
    try:
        import winreg
    except ImportError:
        return None
    candidatos = []
    if app.get("winget_id"):
        last = app["winget_id"].rsplit(".", 1)[-1]
        if last and last.lower() != "exe":
            candidatos.append(last)
    n = compact(app.get("name") or "")
    if n:
        candidatos.append(n)
    cn = compact(clean_name(app.get("name") or ""))
    if cn and cn != n:
        candidatos.append(cn)
    # o exe principal costuma ser a última palavra do nome (Code.exe, chrome.exe…)
    toks = re.findall(r"[A-Za-z0-9]{4,}", app.get("name") or "")
    if toks and toks[-1].lower() not in (c.lower() for c in candidatos):
        candidatos.append(toks[-1])
    for raiz in ("HKEY_LOCAL_MACHINE", "HKEY_CURRENT_USER"):
        try:
            key = winreg.OpenKey(getattr(winreg, raiz), APP_PATHS_KEY)
        except OSError:
            continue
        try:
            for cand in candidatos:
                try:
                    sub = winreg.OpenKey(key, cand + ".exe")
                except OSError:
                    continue
                try:
                    val = _reg_default(sub)
                finally:
                    winreg.CloseKey(sub)
                if val and Path(val).is_file():
                    return Path(val)
        finally:
            winreg.CloseKey(key)
    return None


def _candidatos_nome(app: dict) -> list[str]:
    """Nomes curtos que podem ser o comando/exe do app (winget last, nome compacto, tokens)."""
    out = []
    if app.get("winget_id"):
        last = app["winget_id"].rsplit(".", 1)[-1]
        if last and last.lower() != "exe":
            out.append(last)
    n = compact(app.get("name") or "")
    if n:
        out.append(n)
    cn = compact(clean_name(app.get("name") or ""))
    if cn and cn != n:
        out.append(cn)
    for tok in re.findall(r"[A-Za-z0-9]{4,}", app.get("name") or ""):
        if tok.lower() not in (c.lower() for c in out):
            out.append(tok)
    return out


def _from_path_lookup(app: dict) -> Path | None:
    """`where.exe <nome>` — resolve CLIs e apps cujo exe está no PATH (gh, deno, ffmpeg…)."""
    for nome in _candidatos_nome(app):
        if nome.lower() in PATH_BAD:
            continue
        try:
            r = subprocess.run(["where.exe", nome], capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=10,
                               creationflags=subprocess.CREATE_NO_WINDOW)
        except Exception:
            continue
        if r.returncode != 0:
            continue
        for linha in r.stdout.splitlines():
            linha = linha.strip()
            if not linha.lower().endswith(".exe"):
                continue
            if "venv" in linha.lower() or "\\scripts\\" in linha.lower():
                continue  # exe de ambiente virtual, não o app instalado
            if Path(linha).is_file():
                return Path(linha)
    return None


def _from_known_paths(app: dict) -> Path | None:
    """Caminhos conhecidos de apps MSIX/novos que não criam atalho nem App Paths
    (Windows Terminal, Teams, Claude, Outlook…)."""
    last = ""
    if app.get("winget_id"):
        last = app["winget_id"].rsplit(".", 1)[-1]
    la = os.environ.get("LOCALAPPDATA", "")
    candidatos = []
    if la:
        if last:
            candidatos.append(Path(la) / "Microsoft" / "WindowsApps" / f"{last}.exe")
        candidatos.append(Path(la) / "AnthropicClaude" / "claude.exe")
        candidatos.append(Path(la) / "Microsoft" / "Teams" / "current" / "Teams.exe")
    for p in candidatos:
        if p.is_file():
            return p
    # MSIX com hash: C:\\Program Files\\WindowsApps\\<Publisher>.<Nome>_<ver>_<hash>\\<nome>.exe
    if last:
        try:
            wa = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "WindowsApps"
            if wa.is_dir():
                for d in wa.glob(f"*{last}*/"):
                    exe = d / f"{last}.exe"
                    if exe.is_file():
                        return exe
        except OSError:
            pass
    return None


def _from_start_menu(app: dict) -> Path | None:
    """Atalho .lnk do Start Menu cujo nome casa com o app."""
    roots = []
    for env in ("PROGRAMDATA", "APPDATA"):
        base = os.environ.get(env)
        if base:
            roots.append(Path(base) / "Microsoft" / "Windows"
                         / "Start Menu" / "Programs")
    best, best_score = None, 0.0
    for root in roots:
        if not root.is_dir():
            continue
        for lnk in root.rglob("*.lnk"):
            stem = lnk.stem
            if any(bad in stem.lower() for bad in LNK_BAD):
                continue
            s = _exe_score(stem, app)
            if s > best_score:
                best, best_score = lnk, s
                if s >= 100:
                    return best
    return best if best_score >= SCORE_ABRE_LNK else None


def _open_shell_fallback(app: dict) -> str | None:
    """Último recurso: deixa o shell resolver (PATH + App Paths)."""
    for alvo in _candidatos_nome(app):
        if " " in alvo:
            continue
        try:
            subprocess.Popen(["cmd", "/c", "start", "", alvo],
                             creationflags=subprocess.CREATE_NO_WINDOW)
            return alvo
        except Exception:
            continue
    return None


def _loc_com_exes(loc: str) -> bool:
    """A pasta de instalação contém pelo menos um .exe? (poda rasa p/ não varrer tudo)."""
    root = Path(loc)
    if not root.is_dir():
        return False
    for dirpath, dirnames, filenames in os.walk(root):
        rel = Path(dirpath).relative_to(root)
        if len(rel.parts) > 3:
            dirnames[:] = []
            continue
        dirnames[:] = [d for d in dirnames
                       if not d.startswith((".", "_"))
                       and d.lower() not in ("locales", "resources", "icons",
                                             "fonts", "themes", "plugins")]
        if any(fn.lower().endswith(".exe") for fn in filenames):
            return True
    return False


def open_app(app: dict) -> dict:
    """Abre o programa instalado. Retorna {ok, via, alvo|msg}."""
    loc = (app.get("install_location") or "").strip().strip('"')
    target = _from_install_location(app)
    if target is None and loc and _loc_com_exes(loc):
        # a pasta de instalação é conhecida mas não tem exe compatível com o
        # nome do app — desiste (não abre o executável de outro programa)
        return {"ok": False, "msg": "pasta de instalação sem executável compatível"}
    if target is None:
        target = (_from_app_paths(app)
                  or _from_start_menu(app)     # GUI apps ganham o atalho…
                  or _from_known_paths(app)    # …MSIX/novos (Terminal, Teams, Claude)…
                  or _from_path_lookup(app))   # …CLIs caem no PATH (gh, deno…)
    if target is None:
        nome = _open_shell_fallback(app)
        if nome:
            return {"ok": True, "via": "shell", "alvo": nome}
        return {"ok": False, "msg": "não achei executável nem atalho deste programa"}
    startfile = getattr(os, "startfile", None)
    if startfile is None:
        return {"ok": False, "msg": "os.startfile indisponível neste sistema"}
    try:
        startfile(str(target))
        via = "exe" if Path(target).suffix.lower() == ".exe" else "atalho"
        return {"ok": True, "via": via, "alvo": str(target)}
    except OSError as e:
        return {"ok": False, "msg": f"falha ao abrir: {e}"}
