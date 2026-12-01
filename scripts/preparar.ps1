# Dev-eyes Studio - deja todo listo en esta PC (lo llama el instalador y «Reparar Dev-eyes Studio»).
# Baja Python, las librerias y ffmpeg DENTRO de la carpeta de la app (motor\): no toca el Python ni el PATH de la PC.
# Cada linea "PASO n/6 texto" la muestra el instalador. Todo queda en motor\instalacion.log.
param([switch]$SinClaude)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$raiz = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$motor = Join-Path $raiz 'motor'
New-Item -ItemType Directory -Force $motor | Out-Null
$log = Join-Path $motor 'instalacion.log'
function Nota($t) { Add-Content -Path $log -Value ("{0:HH:mm:ss} {1}" -f (Get-Date), $t) -Encoding UTF8 }
function Paso($n, $t) { Write-Host "PASO $n/6 $t"; Nota "PASO $n $t" }
function Correr([string]$exe, [string[]]$a, [int]$veces = 5) {
  for ($i = 1; $i -le $veces; $i++) {
    $ErrorActionPreference = 'Continue'
    & $exe @a 2>&1 | ForEach-Object { Nota "$_" }
    $c = $LASTEXITCODE; $ErrorActionPreference = 'Stop'
    if ($c -eq 0) { return }
    Nota "intento $i fallo ($c): $exe $a"; Start-Sleep -Seconds (6 * $i)
  }
  throw "No se pudo completar un paso. Revisa tu internet y usa Reparar Dev-eyes Studio. (detalle en $log)"
}
function Bajar($url, $destino, $sha) {
  for ($i = 1; $i -le 3; $i++) {
    try {
      $w = New-Object Net.WebClient; $w.DownloadFile($url, $destino)
      $h = [Security.Cryptography.SHA256]::Create(); $fs = [IO.File]::OpenRead($destino)
      try { $hx = [BitConverter]::ToString($h.ComputeHash($fs)).Replace('-', '') } finally { $fs.Dispose() }
      if ($hx -eq $sha) { return }
      Nota "huella distinta en $url"
    } catch { Nota "descarga $i fallo: $($_.Exception.Message)" }
    Start-Sleep -Seconds (3 * $i)
  }
  throw "No se pudo descargar un componente. Revisa tu internet y usa Reparar Dev-eyes Studio."
}
try {
  Set-Location -LiteralPath $raiz      # rutas relativas: uv corta las de -c en los espacios (la carpeta se llama Dev-eyes Studio)
  $libre = (Get-PSDrive ($raiz.Substring(0, 1))).Free / 1GB
  if ($libre -lt 5 -and -not (Test-Path (Join-Path $motor 'instalado.json'))) { throw ("Hacen falta 5 GB libres en el disco (tienes {0:N1})." -f $libre) }
  $uv = Join-Path $motor 'uv.exe'
  $env:UV_PYTHON_INSTALL_DIR = Join-Path $motor 'python'
  $env:UV_CACHE_DIR = Join-Path $motor 'cache'
  $env:UV_NO_CONFIG = '1'; $env:PYTHONUSERBASE = Join-Path $motor 'nada'; $env:UV_LINK_MODE = 'copy'
  $py = Join-Path $motor 'venv\Scripts\python.exe'

  Paso 1 'Preparando Python...'
  if (-not (Test-Path $py)) {
    try { Correr $uv @('python', 'install', '3.12', '--no-bin') 2 } catch { Nota 'python install: se busca el Python ya bajado' }
    $base = Get-ChildItem (Join-Path $motor 'python\cpython-3.12.*\python.exe') -ErrorAction SilentlyContinue | Sort-Object { [int64]((Split-Path $_.DirectoryName -Leaf) -replace '^cpython-3\.12\.(\d+).*','$1') } | Select-Object -Last 1
    if (-not $base) { throw 'No se pudo descargar Python. Revisa tu internet y usa Reparar Dev-eyes Studio.' }
    Correr $uv @('venv', (Join-Path $motor 'venv'), '--python', $base.FullName, '--clear')
  }
  Paso 2 'Instalando el editor...'
  Correr $uv @('pip', 'install', '--python', $py, '-r', 'requirements.txt', '-r', 'requirements-app.txt', '-r', 'requirements-captura.txt', 'psutil', 'numba', 'scipy', 'soundfile', '-c', 'constraints-probado.txt')
  Paso 3 'Instalando el analisis de video (es lo mas pesado)...'
  Correr $uv @('pip', 'install', '--python', $py, 'torch==2.13.0', 'torchvision==0.28.0', '--index-url', 'https://download.pytorch.org/whl/cpu')
  Correr $uv @('pip', 'install', '--python', $py, '-r', 'requirements-analisis.txt', '-r', 'requirements-taller.txt', 'faster-whisper', 'silero-vad', 'matplotlib', 'flatbuffers', 'sounddevice', 'kokoro-onnx==0.6.1', '-c', 'constraints-probado.txt')
  Correr $uv @('pip', 'install', '--python', $py, '--no-deps', 'mediapipe==1.0.1', 'absl-py')
  Paso 4 'Instalando el motor de video...'
  if (-not (Test-Path (Join-Path $motor 'ffmpeg\bin\ffmpeg.exe'))) {
    $zip = Join-Path $motor 'ffmpeg.zip'
    Bajar 'https://github.com/BtbN/FFmpeg-Builds/releases/download/autobuild-2026-10-31-12-59/ffmpeg-n8.1.3-27-g8dca1586f4-win64-gpl-8.1.zip' $zip '401DFFCF14C301082E1FC03B0BC876B92EA676BFC521FC56E80A1537D137034F'
    $tmp = Join-Path $motor 'ff_tmp'
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
    [IO.Compression.ZipFile]::ExtractToDirectory($zip, $tmp)
    if (Test-Path (Join-Path $motor 'ffmpeg')) { Remove-Item (Join-Path $motor 'ffmpeg') -Recurse -Force }
    Move-Item (Get-ChildItem $tmp -Directory)[0].FullName (Join-Path $motor 'ffmpeg')
    Remove-Item $tmp, $zip -Recurse -Force
    Remove-Item (Join-Path $motor 'ffmpeg\bin\ffplay.exe') -ErrorAction SilentlyContinue
  }
  Paso 5 'Comprobando que todo funcione...'
  '{"version": 1}' | Set-Content (Join-Path $motor 'instalado.json') -Encoding ASCII
  Push-Location $raiz
  Correr $py @('-W', 'ignore', '-c', 'import videostudio, shutil; import videostudio.app.server, videostudio.mcp_server, videostudio.lienzo, videostudio.creador, videostudio.compositor_musica, videostudio.motores_externos, videostudio.cuadro, playwright, cv2, torch, mediapipe, faster_whisper; assert shutil.which(chr(102)+chr(102)+chr(109)+chr(112)+chr(101)+chr(103)), 1') 1
  try { Correr $py @('-W', 'ignore', '-m', 'videostudio.voces', 'descargar', 'kokoro') 2 } catch { Nota 'la voz sin internet se baja en el primer video' }
  try { Correr $py @('-W', 'ignore', '-c', 'from videostudio import compositor_musica as m; m.preparar(); m.calentar()') 1 } catch { Nota 'los instrumentos de la musica se bajan en el primer video' }
  Pop-Location
  Remove-Item (Join-Path $motor 'cache') -Recurse -Force -ErrorAction SilentlyContinue
  if ($SinClaude) { Paso 6 'Listo' } else {
    Paso 6 'Conectando con Claude...'
    $tiene = (Get-Command claude -ErrorAction SilentlyContinue) -or (Test-Path "$env:USERPROFILE\.local\bin\claude.exe") -or (Get-ChildItem "$env:USERPROFILE\.vscode\extensions\anthropic.claude-code-*" -ErrorAction SilentlyContinue)
    if (-not $tiene) {
      try { Correr 'powershell' @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', 'irm https://claude.ai/install.ps1 | iex') 2 } catch { Nota 'Claude Code quedo pendiente (se instala desde Ajustes de la app)' }
    }
    try { Correr 'powershell' @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "$raiz\scripts\instalar_claude_mcp.ps1") 1 } catch { Nota "conector pendiente: $($_.Exception.Message)" }
  }
  Write-Host 'LISTO'; Nota 'LISTO'
  exit 0
} catch {
  Remove-Item (Join-Path $motor 'instalado.json') -ErrorAction SilentlyContinue
  Nota "ERROR $($_.Exception.Message)"
  Copy-Item $log (Join-Path $env:TEMP 'Dev-eyes-instalacion.log') -Force -ErrorAction SilentlyContinue     # aunque se quite la app, queda el porque
  Write-Host "ERROR $($_.Exception.Message)"
  exit 1
}
