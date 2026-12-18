@echo off
rem CapIAu Balai - sobe o servidor (ou reusa o que ja esta rodando) e abre o navegador
cd /d "%~dp0"
curl -s -o nul --max-time 3 http://127.0.0.1:8770/api/state
if %errorlevel%==0 goto ja_rodando
echo [CapIAu Balai] subindo o servidor...
start "" ".venv\Scripts\pythonw.exe" capiau.py
timeout /t 4 /nobreak >nul
curl -s -o nul --max-time 3 http://127.0.0.1:8770/api/state
if %errorlevel%==0 (
  echo [CapIAu Balai] servidor no ar - abrindo o navegador...
  start "" http://127.0.0.1:8770
) else (
  echo [CapIAu Balai] ERRO: o servidor nao respondeu.
  echo [CapIAu Balai] Veja o log em dados\servidor.log
)
timeout /t 6 /nobreak >nul
exit /b 0
:ja_rodando
echo [CapIAu Balai] servidor ja estava rodando - abrindo o navegador...
start "" http://127.0.0.1:8770
timeout /t 4 /nobreak >nul
exit /b 0
