@echo off
rem Dev-eyes Studio - doble clic para usarlo desde Antigravity (conector MCP local, con respaldo de la configuracion).
rem Para quitarlo:  conectar-antigravity.bat -Quitar
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONPATH=%~dp0."
set "PYTHONIOENCODING=utf-8"
set "PY=python"
if exist "%~dp0motor\venv\Scripts\python.exe" set "PY=%~dp0motor\venv\Scripts\python.exe"
"%PY%" -m videostudio.conectar antigravity %*
echo.
pause
