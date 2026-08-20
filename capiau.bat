@echo off
rem CapIAu Balai - modo dev: sobe o servidor e abre o navegador
cd /d "%~dp0"
start "" ".venv\Scripts\pythonw.exe" capiau.py
