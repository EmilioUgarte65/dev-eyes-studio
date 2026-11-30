# Dev-eyes Studio - registra el conector MCP local en Claude Desktop y Claude Code (un clic, con respaldo).
# Uso:  powershell -ExecutionPolicy Bypass -File scripts\instalar_claude_mcp.ps1 [-Quitar]
param([switch]$Quitar)
$ErrorActionPreference = 'Stop'
$raiz = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$py = Join-Path $raiz 'motor\venv\Scripts\python.exe'   # version instalada: su propio Python
if (-not (Test-Path $py)) { $py = (Get-Command python -ErrorAction SilentlyContinue).Source }
if (-not $py) { throw 'No encontre Python en el PATH. Instala Python 3.11+ o corre scripts\instalar.ps1 primero.' }
$nombre = 'dev-eyes-studio'
# La app de la tienda de Windows (MSIX) lee su propia copia de %APPDATA% dentro de Packages; la normal, %APPDATA%\Claude.
$dirs = @(Get-ChildItem (Join-Path $env:LOCALAPPDATA 'Packages') -Directory -Filter 'Claude_*' -ErrorAction SilentlyContinue |
  ForEach-Object { Join-Path $_.FullName 'LocalCache\Roaming\Claude' })
$clasica = Join-Path $env:APPDATA 'Claude'
if (-not $dirs -or (Test-Path $clasica)) { $dirs += $clasica }

# --- Claude Desktop: se edita el JSON con Python (funciona en Windows PowerShell 5 y en pwsh); respaldo antes de tocar ---
$edit = @'
import json, os, shutil, sys, time
cfg, nombre, py, raiz, quitar = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5] == "1"
datos = {}
if os.path.isfile(cfg):
    txt = open(cfg, encoding="utf-8-sig").read()
    if txt.strip():
        datos = json.loads(txt)
    shutil.copy2(cfg, cfg + ".bak-" + time.strftime("%Y%m%d-%H%M%S"))
servidores = datos.setdefault("mcpServers", {})
if quitar:
    servidores.pop(nombre, None)
else:
    servidores[nombre] = {"command": py, "args": ["-m", "videostudio.mcp_server"], "cwd": raiz,
                          "env": {"PYTHONPATH": raiz, "PYTHONIOENCODING": "utf-8"}}
with open(cfg, "w", encoding="utf-8") as f:
    json.dump(datos, f, ensure_ascii=False, indent=2)
'@
$tmp = Join-Path $env:TEMP 'deveyes_mcp_cfg.py'
Set-Content -Path $tmp -Value $edit -Encoding UTF8
foreach ($dir in $dirs) {
  New-Item -ItemType Directory -Force -Path $dir | Out-Null
  $cfg = Join-Path $dir 'claude_desktop_config.json'
  & $py $tmp $cfg $nombre $py $raiz $(if ($Quitar) { '1' } else { '0' })
  if ($LASTEXITCODE -ne 0) { throw "No pude editar $cfg (no se cambio nada en ese archivo)." }
  Write-Host "Claude Desktop: $(if ($Quitar) {'conector quitado'} else {'conector registrado'}) en $cfg"
}
Remove-Item $tmp -ErrorAction SilentlyContinue

# --- Claude Code (si esta instalado) ---
$claude = (Get-Command claude -ErrorAction SilentlyContinue).Source
if (-not $claude) {
  $claude = Get-ChildItem "$env:USERPROFILE\.vscode\extensions\anthropic.claude-code-*\resources\native-binary\claude.exe" -ErrorAction SilentlyContinue |
    Sort-Object LastWriteTime -Descending | Select-Object -First 1 -ExpandProperty FullName
}
if ($claude) {
  $ErrorActionPreference = 'Continue'
  & $claude mcp remove $nombre --scope user 2>&1 | Out-Null
  if (-not $Quitar) {
    & $claude mcp add $nombre --scope user -e "PYTHONPATH=$raiz" -e 'PYTHONIOENCODING=utf-8' -- $py -m videostudio.mcp_server 2>&1 | Out-Null
    if ($LASTEXITCODE -eq 0) { Write-Host 'Claude Code: conector agregado (alcance usuario).' } else { Write-Host 'Claude Code: no se pudo agregar (Claude Desktop si quedo listo).' }
  } else { Write-Host 'Claude Code: conector quitado.' }
  $ErrorActionPreference = 'Stop'
} else {
  Write-Host 'Claude Code no esta instalado: omitido.'
}
if (-not $Quitar) { Write-Host 'Reinicia Claude Desktop para ver las herramientas de Dev-eyes Studio.' }
