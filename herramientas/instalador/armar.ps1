# Arma «Instalar Dev-eyes Studio.exe» en salidas\instalador\ (necesita Inno Setup 6:  winget install JRSoftware.InnoSetup)
param([string]$Version = '1.0.0')
$ErrorActionPreference = 'Stop'
$raiz = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw 'Falta Inno Setup 6:  winget install JRSoftware.InnoSetup' }
$salida = Join-Path $raiz 'salidas\instalador'
$trabajo = Join-Path $env:TEMP 'deveyes_instalador'
if (Test-Path $trabajo) { Remove-Item $trabajo -Recurse -Force }
New-Item -ItemType Directory -Force $salida, "$trabajo\app" | Out-Null
# solo lo que va en el repositorio (nada de proyectos, cachés ni cosas de esta PC)
$env:GIT_DIR = "$trabajo\g"; $env:GIT_WORK_TREE = $raiz; $ErrorActionPreference = 'Continue'
git init -q 2>$null; git config core.autocrlf false; Push-Location $raiz; git add -A 2>$null
$lista = git -c core.quotepath=off ls-files
Pop-Location; Remove-Item Env:GIT_DIR, Env:GIT_WORK_TREE; $ErrorActionPreference = 'Stop'
if ($lista.Count -lt 300) { throw 'La lista de archivos salió incompleta' }
foreach ($f in $lista) {
  if ($f -like 'docs/*' -or $f -like '*/tests/*' -or $f -like 'herramientas/*' -or -not (Test-Path -LiteralPath (Join-Path $raiz $f))) { continue }
  $d = Join-Path "$trabajo\app" $f
  New-Item -ItemType Directory -Force (Split-Path $d) | Out-Null
  Copy-Item -LiteralPath (Join-Path $raiz $f) $d
}
# uv (Astral, Apache-2.0/MIT): baja Python y las librerías; huella fija
$zip = "$trabajo\uv.zip"
(New-Object Net.WebClient).DownloadFile('https://github.com/astral-sh/uv/releases/download/0.12.23/uv-x86_64-pc-windows-msvc.zip', $zip)
if ((Get-FileHash $zip).Hash -ne '75D05DE6762778C31EE183398DE7DD15093FAD0ED90B1F236D8205EA5EC00C90') { throw 'uv: la huella no coincide' }
Expand-Archive $zip "$trabajo\uv"
$icono = Join-Path $PSScriptRoot 'deveyes.ico'
& $iscc /Qp "/DVersion=$Version" "/DOrigen=$trabajo\app" "/DUv=$trabajo\uv\uv.exe" "/DIcono=$icono" "/DSalida=$salida" (Join-Path $PSScriptRoot 'deveyes.iss')
if ($LASTEXITCODE -ne 0) { throw 'Inno Setup falló' }
Get-Item "$salida\Instalar Dev-eyes Studio.exe" | ForEach-Object { "{0} ({1:N1} MB)" -f $_.FullName, ($_.Length / 1MB) }
