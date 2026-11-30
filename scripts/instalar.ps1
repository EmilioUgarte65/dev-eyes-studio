<#
.SYNOPSIS
  Instala las dependencias de Dev-eyes Studio en el Python que usa iniciar.bat (versiones probadas).

.DESCRIPTION
  Hace lo mismo que Ajustes > Dependencias de la app, pero desde la consola y con las versiones fijadas en
  constraints-probado.txt. La app NO usa venv: instala en el Python 3.12 del PATH (el mismo que abre iniciar.bat).
  No instala ffmpeg ni Claude Code: solo avisa si faltan (la app los instala desde Ajustes, o usa los comandos que
  se muestran).

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\instalar.ps1                  # base: motor, analisis, interfaz
  powershell -ExecutionPolicy Bypass -File scripts\instalar.ps1 -GPU -Voz -Voces -Caras   # todo, con torch CUDA
#>
param([switch]$GPU, [switch]$Voz, [switch]$Voces, [switch]$Caras)
$ErrorActionPreference = 'Stop'
$raiz = Split-Path $PSScriptRoot -Parent
Set-Location $raiz
$c = 'constraints-probado.txt'

$py = 'python'
& $py -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" 2>$null
if ($LASTEXITCODE -ne 0) { throw 'Falta Python 3.11+ en el PATH. Instala:  winget install Python.Python.3.12  (y reabre la consola)' }
& $py --version

function Pip([string[]]$a) { & $py -m pip install @a; if ($LASTEXITCODE -ne 0) { throw "pip fallo: $a" } }

if ($GPU) { Pip @('torch==2.13.0', 'torchvision==0.28.0', '--index-url', 'https://download.pytorch.org/whl/cu130') }
Pip @('-r', 'requirements.txt', '-r', 'requirements-analisis.txt', '-r', 'requirements-app.txt', '-c', $c)
if ($Voz)   { Pip @('-r', 'requirements-voz.txt', '-c', $c) }
if ($Voces) { Pip @('-r', 'requirements-voces.txt', '-c', $c) }
if ($Caras) { Pip @('--no-deps', 'mediapipe==1.0.1', 'absl-py') }

Write-Host ''
foreach ($p in 'ffmpeg', 'ffprobe') {
  if (Get-Command $p -ErrorAction SilentlyContinue) { Write-Host "OK  $p" } else { Write-Host "FALTA $p  ->  winget install Gyan.FFmpeg  (o desde Ajustes de la app)" }
}
if (Get-Command claude -ErrorAction SilentlyContinue) { Write-Host 'OK  Claude Code CLI' }
else { Write-Host 'FALTA Claude Code CLI  ->  Ajustes > Claude Code > Instalar (o: irm https://claude.ai/install.ps1 | iex)' }
if (Get-Command codex -ErrorAction SilentlyContinue) { Write-Host 'OK  Codex CLI (opcional)' }
Write-Host ''
Write-Host 'Listo. Abre iniciar.bat e inicia sesion en Ajustes > Claude Code (cada PC con su propia cuenta).'
