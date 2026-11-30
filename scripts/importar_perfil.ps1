<#
.SYNOPSIS
  Importa un perfil de Dev-eyes Studio exportado con exportar_perfil.ps1 en %APPDATA%\DevEyesStudio.

.DESCRIPTION
  Cierra Dev-eyes Studio antes de importar. Si ya hay un perfil en esta PC, primero lo respalda en
  %APPDATA%\DevEyesStudio\respaldos\antes_de_importar_<fecha>.zip y luego COMBINA: los archivos del zip
  reemplazan a los del mismo nombre; las claves que ya hubiera en esta PC se conservan.
  Despues: abre iniciar.bat, ve a Ajustes > Claude Code e inicia sesion (la sesion y las claves no viajan), y
  revisa la carpeta de proyectos en Ajustes si en la otra PC era distinta.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\importar_perfil.ps1 -Zip .\perfil_deveyes_PC1_20261009_1200.zip
#>
param(
  [Parameter(Mandatory = $true)][string]$Zip,
  [string]$Destino = (Join-Path $env:APPDATA 'DevEyesStudio')
)
$ErrorActionPreference = 'Stop'
if (-not (Test-Path $Zip)) { throw "No existe $Zip" }
$utf8 = New-Object System.Text.UTF8Encoding $false
$tmp = Join-Path ([IO.Path]::GetTempPath()) ("deveyes_import_" + [guid]::NewGuid().ToString('N'))
try {
  Expand-Archive -LiteralPath $Zip -DestinationPath $tmp
  Remove-Item -LiteralPath (Join-Path $tmp '_LEEME_EXPORTACION.txt') -ErrorAction SilentlyContinue

  if (Test-Path $Destino) {
    $resp = Join-Path $Destino 'respaldos'
    New-Item -ItemType Directory -Path $resp -Force | Out-Null
    $zipResp = Join-Path $resp ("antes_de_importar_{0}.zip" -f (Get-Date -Format 'yyyyMMdd_HHmmss'))
    $items = Get-ChildItem -LiteralPath $Destino -Force | Where-Object { $_.Name -ne 'respaldos' }
    if ($items) { Compress-Archive -Path $items.FullName -DestinationPath $zipResp; Write-Host "Respaldo previo: $zipResp" }
  } else {
    New-Item -ItemType Directory -Path $Destino | Out-Null
  }
  Copy-Item -Path (Join-Path $tmp '*') -Destination $Destino -Recurse -Force

  # Rutas de la otra PC que aqui no existen: avisar (y limpiar la del CLI de Claude para que se detecte sola)
  $cfg = Join-Path $Destino 'config.json'
  if (Test-Path $cfg) {
    $j = [IO.File]::ReadAllText($cfg, $utf8) | ConvertFrom-Json
    $cambio = $false
    if ($j.PSObject.Properties['claude_cli'] -and $j.claude_cli -and -not (Test-Path $j.claude_cli)) {
      Write-Host "Aviso: la ruta de Claude Code '$($j.claude_cli)' no existe aqui; se deja vacia (deteccion automatica)."
      $j.claude_cli = ''; $cambio = $true
    }
    if ($j.PSObject.Properties['carpeta_proyectos'] -and $j.carpeta_proyectos -and -not (Test-Path $j.carpeta_proyectos)) {
      Write-Host "Aviso: la carpeta de proyectos '$($j.carpeta_proyectos)' no existe en esta PC. Cambiala en Ajustes."
    }
    if ($cambio) { [IO.File]::WriteAllText($cfg, ($j | ConvertTo-Json -Depth 20), $utf8) }
  }
  foreach ($p in Get-ChildItem -Path (Join-Path $Destino 'perfiles') -Filter 'perfil.json' -Recurse -ErrorAction SilentlyContinue) {
    $j = [IO.File]::ReadAllText($p.FullName, $utf8) | ConvertFrom-Json
    if ($j.PSObject.Properties['carpeta_proyectos'] -and $j.carpeta_proyectos -and -not (Test-Path $j.carpeta_proyectos)) {
      Write-Host "Aviso: el perfil '$($j.nombre)' usa la carpeta de proyectos '$($j.carpeta_proyectos)', que no existe aqui."
    }
  }
  Write-Host "Perfil importado en $Destino"
  Write-Host "Falta: abrir iniciar.bat > Ajustes > Claude Code > Iniciar sesion (y Codex/claves de API si las usas)."
} finally {
  Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
}
