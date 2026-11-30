@echo off
rem Dev-eyes Studio - arranca la interfaz local y abre el navegador.
rem Opciones: iniciar.bat --puerto 8766   |   iniciar.bat --sin-navegador
chcp 65001 >nul
title Dev-eyes Studio
cd /d "%~dp0"
rem Variables opcionales en .env (copia de .env.example; lineas VAR=valor, # = comentario)
if exist ".env" for /f "usebackq eol=# tokens=1,* delims==" %%a in (".env") do if not "%%b"=="" set "%%a=%%b"

rem version instalada: usa su propio Python
set "PY="%~dp0motor\venv\Scripts\python.exe""
if exist "%~dp0motor\instalado.json" goto arrancar
set "PY=python"
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>nul
if not errorlevel 1 goto arrancar
set "PY=py -3"
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>nul
if errorlevel 1 goto sinpython

:arrancar
%PY% -m videostudio.ajustes.lanzar %*
if errorlevel 1 (
  echo.
  echo [ERROR] Dev-eyes Studio se cerro con un error. Lee el mensaje de arriba.
  echo Si no sabes que hacer, manda una captura de esta ventana a Sistemas.
  pause
)
exit /b

:sinpython
echo.
echo [ERROR] No encontre Python 3.11 o posterior.
echo Instala Python 3.12 desde https://www.python.org/downloads/ (marca "Add python.exe to PATH")
echo o ejecuta en PowerShell:  winget install Python.Python.3.12
echo Despues vuelve a abrir iniciar.bat.
echo.
pause
exit /b 1
