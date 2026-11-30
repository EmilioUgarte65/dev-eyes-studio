@echo off
rem Dev-eyes Studio - doble clic para usarlo desde la app de Claude (conector MCP local, con respaldo de la configuracion).
rem Para quitarlo:  conectar-claude.bat -Quitar
chcp 65001 >nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\instalar_claude_mcp.ps1" %*
echo.
pause
