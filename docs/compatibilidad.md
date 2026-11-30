# Compatibilidad con versiones anteriores

Los nombres actuales son `DEVEYES_*` (variables), `%APPDATA%\DevEyesStudio` (perfil), `deveyes/plan@1`, `deveyes-*`, `de-*` y
`defx/*` (formatos) y `de.*` (biblioteca incluida).

Una PC que viene de una versión con otros nombres puede tener `%APPDATA%\DevEyesStudio\legado.json` (o la ruta de
`DEVEYES_LEGADO`). Campos: `app`, `env`, `carpeta_programa`, `ext_proyecto`, `ext_plugin`, `manifiesto_proyecto`, `formatos`,
`semillas`, `voces`, `assets`, `atajos`, `prefijo_plugin`, `prefijo_glsl`. `videostudio/legado.py` la lee al arrancar y traduce lo guardado con esos nombres. Sin el archivo no hace nada.
