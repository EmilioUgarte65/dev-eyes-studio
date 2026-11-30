<#
.SYNOPSIS
  Exporta el perfil de usuario de Dev-eyes Studio (%APPDATA%\DevEyesStudio) a un .zip SIN secretos.

.DESCRIPTION
  Copia ajustes, perfiles (estilo, prefs, plugins personales, kit de marca, plantillas, voces, fondos) y la
  biblioteca de empresa. NO copia:
    - claude_token.dpapi, openai.key, *_clave.dpapi  (claves cifradas con DPAPI: solo sirven en ESTA PC y usuario)
    - la clave de ElevenLabs dentro de voces\elevenlabs.json (se copia el archivo sin el campo "clave")
    - respaldos\ (zips que pueden incluir claves), logs\ y carpetas .cache*
  En la otra PC: scripts\importar_perfil.ps1 -Zip <archivo>, y luego iniciar sesion de nuevo en Claude Code /
  Codex y volver a escribir las claves de API en Ajustes.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\exportar_perfil.ps1
  powershell -ExecutionPolicy Bypass -File scripts\exportar_perfil.ps1 -Destino D:\perfil_deveyes.zip
#>
param(
  [string]$Origen = (Join-Path $env:APPDATA 'DevEyesStudio'),
  [string]$Destino = ''
)
$ErrorActionPreference = 'Stop'
if (-not (Test-Path $Origen)) { throw "No existe $Origen (no hay perfil que exportar)." }
if (-not $Destino) {
  $Destino = Join-Path (Get-Location) ("perfil_deveyes_{0}_{1}.zip" -f $env:COMPUTERNAME, (Get-Date -Format 'yyyyMMdd_HHmm'))
}
$utf8 = New-Object System.Text.UTF8Encoding $false
$tmp = Join-Path ([IO.Path]::GetTempPath()) ("deveyes_export_" + [guid]::NewGuid().ToString('N'))
$raiz = (Resolve-Path $Origen).Path.TrimEnd('\')
$omitidos = New-Object System.Collections.Generic.List[string]
try {
  New-Item -ItemType Directory -Path $tmp | Out-Null
  foreach ($f in Get-ChildItem -Path $raiz -Recurse -File -Force) {
    $rel = $f.FullName.Substring($raiz.Length + 1)
    $partes = $rel -split '\\'
    $secreto = ($f.Extension -in '.dpapi', '.key') -or ($f.Name -like '*token*')
    $excluida = ($partes[0] -in 'respaldos', 'logs') -or (@($partes | Where-Object { $_ -like '.cache*' }).Count -gt 0)
    if ($secreto -or $excluida) { $omitidos.Add($rel); continue }
    $dst = Join-Path $tmp $rel
    New-Item -ItemType Directory -Path (Split-Path $dst) -Force | Out-Null
    if ($f.Name -eq 'elevenlabs.json') {
      $j = [IO.File]::ReadAllText($f.FullName, $utf8) | ConvertFrom-Json
      if ($j.PSObject.Properties['clave']) { $j.PSObject.Properties.Remove('clave'); $omitidos.Add("$rel (campo clave)") }
      [IO.File]::WriteAllText($dst, ($j | ConvertTo-Json -Depth 20), $utf8)
    } else {
      Copy-Item -LiteralPath $f.FullName -Destination $dst
    }
  }
  $leeme = @(
    "Perfil de Dev-eyes Studio exportado de $env:COMPUTERNAME ($env:USERNAME) el $(Get-Date -Format 's').",
    "Importar en otra PC: powershell -ExecutionPolicy Bypass -File scripts\importar_perfil.ps1 -Zip <este zip>",
    "No incluye secretos: inicia sesion de nuevo en Claude Code/Codex y vuelve a poner las claves en Ajustes.",
    "", "Omitidos:") + $omitidos
  [IO.File]::WriteAllLines((Join-Path $tmp '_LEEME_EXPORTACION.txt'), [string[]]$leeme, $utf8)
  if (Test-Path $Destino) { Remove-Item -LiteralPath $Destino -Force }
  Compress-Archive -Path (Join-Path $tmp '*') -DestinationPath $Destino
  Write-Host "Perfil exportado: $Destino"
  Write-Host ("Omitidos por secretos/caches: {0}" -f $omitidos.Count)
  $omitidos | ForEach-Object { Write-Host "  - $_" }
} finally {
  Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
}
