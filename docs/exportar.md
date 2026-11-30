# Exportar a Premiere Pro, DaVinci Resolve y OTIO (`videostudio/exportar`)

**Fecha:** 29-sep-2026 · **Paquete:** `videostudio/exportar` · **Dependencias:** `opentimelineio` 0.18,
`otio-fcp-adapter`, `otio-fcpx-xml-adapter` (solo para el `.otio` y la validación; el FCP7 XML y el FCPXML se
escriben directamente).

Pedido: *"exportar lo editado a Premiere (y de paso DaVinci Resolve) para seguir editando ahí"*.

## 1. Uso

```powershell
python -m pip install opentimelineio otio-fcp-adapter otio-fcpx-xml-adapter
python -m videostudio.exportar PLAN.json --formato premiere|resolve|otio|todos --out CARPETA
       [--horneado h264|prores] [--copiar-fuentes nada|audio|todo] [--marcadores compases|beats|secciones]
       [--cache DIR] [--jobs N] [--sin-validar]
python -m videostudio.exportar verificar CARPETA --referencia RENDER_DEL_MOTOR.mp4   # reconstrucción y PSNR
python -m videostudio.exportar reubicar CARPETA                                     # tras mover la carpeta
```

Desde Python (para el botón de la app):

```python
from videostudio.exportar import exportar_proyecto
info = exportar_proyecto(plan_path, destino, formato="todos", progreso=lambda etapa, f: ...)
# info["archivos"] -> {"premiere": ".../proyecto.xml", "resolve": ".../proyecto.fcpxml", "otio": ..., "leeme": ...}
# info["validacion"]["ok"] -> True/False
```

Códigos de salida del CLI: 0 OK, 2 plan inválido, 3 falló ffmpeg, 4 exportó pero la validación encontró errores.
Etapas de `progreso`: `tomas`, `capas`, `overlays`, `audio`, `listo`.

## 2. Carpeta de salida (autocontenida)

| Archivo | Contenido |
|---|---|
| `proyecto.xml` | Final Cut Pro 7 XML (xmeml v4): Premiere > Archivo > Importar. Resolve también lo lee |
| `proyecto.fcpxml` | FCPXML 1.9: Resolve > Archivo > Importar > Timeline |
| `proyecto.otio` | OpenTimelineIO nativo, con rutas **relativas** a la carpeta |
| `textos.csv` / `textos.srt` | cada texto con tiempo, cuadros, tipografía, tamaño, color, borde, sombra, anim y posición |
| `LEEME.txt` | pasos de importación en Premiere y Resolve, qué es editable, lista de cosas a revisar |
| `media/tomas` | tomas horneadas (render intermedio del motor, H.264 CRF 12, o ProRes 422 con `--horneado prores`) |
| `media/overlays` | textos/logos/resplandores a pantalla completa: PNG fijo + `.mov` ProRes 4444 con alfa de entrada/salida |
| `media/textos` | PNG de cada texto sin posicionar |
| `media/capas` | `letterbox.png`, `vineta.png`, `flash_###.mov`, `fundido_entrada/salida.mov` |
| `media/sfx` | cada SFX sintetizado en WAV (mismo generador que el motor) |
| `media/luts` | `look_plan.cube` (el `eq` del look como LUT 3D) + las LUT del catálogo usadas por efectos |
| `media/audio/mezcla_motor.wav` | la mezcla final exacta del motor (pista de referencia desactivada) |
| `media/fuentes` | música (y videos con `--copiar-fuentes todo`); música "alineada" (ver §4) |
| `exportacion.json`, `validacion.json`, `verificacion*.{json,png,wav}` | estadísticas y pruebas |

Las rutas en los XML son absolutas (`file://`), como exigen los formatos; `reubicar` las reescribe si se mueve la
carpeta. En el `.otio` son relativas. Los archivos de `media/tomas` son enlaces duros a la caché del motor cuando
están en la misma unidad (no ocupan espacio doble y sobreviven si se borra la caché).

## 3. Pistas

Video (de abajo arriba): **Tomas** (V1) · **Crudas (desactivadas)** · **Flashes** · **Viñeta** · **Letterbox** ·
**Overlays 1..n** · **Marca de agua** · **Fundido**. Audio: **Música** · **SFX** (y SFX 2.. si se solapan) · **Voz** ·
**Audio original** (si el plan tiene `voz`) · **Referencia: mezcla del motor** (desactivada).

- **V1**: cada toma *cruda* apunta al archivo original con su in real (`inicio`), duración × velocidad y la velocidad
  como Time Remap; la escala uniforme (Movimiento > Escala) cubre el recuadro de la imagen como el motor. Una toma
  va **horneada** si tiene zoom animado, paneo, shake, congelado, rampa, desenfoque, oscurecer, recorte asimétrico o
  efectos del catálogo; entonces V1 lleva el render del motor (mismo encuadre, 1920×780 centrado) y la cruda
  equivalente va en V2 **desactivada** (con velocidad media en las rampas). El motivo queda en el comentario del clip.
- Tomas `negro` sin efectos = huecos.
- **Transiciones**: `fade`/`dissolve` → Disolución cruzada; `fadeblack`/`fadewhite` → Dip to Color (negro/blanco);
  transiciones del catálogo que el motor une con `fade` (zoom_blur, spin, whip) → disolución (sus efectos van
  horneados en las tomas). Las demás (pixelize, zoomin, circleopen, glitch, pixel_disolver...) → corte + marcador
  "Transición: nombre dur". Se conserva la temporización del motor (el clip saliente se alarga `dur`): la
  transición se centra en `inicio + n/2` y usa la media sobrante como handles; junto a un hueco usa
  `start-black`/`end-black`.
- **Overlays**: se animan cuadro por cuadro replicando `engine/final.py` (escala de punch/slam, fundidos por cuadro
  como el filtro `fade`, slide, `linea`, posición truncada a par como `overlay` sobre yuv420p, arranque en
  `trunc(t_in·fps)`). La parte quieta es un PNG a pantalla completa; la entrada y la salida, `.mov` con alfa. Las
  anims del catálogo de texto (máquina, glitch_texto, contador...) van completas en `.mov`.
- **Capas**: viñeta = el mismo `vignette` de ffmpeg aplicado a un cuadro gris, como negro con alfa (corregido para el
  negro 16 de YUV); letterbox; flashes como blanco con alfa (el motor suma brillo: aproximado); fundidos a negro.
- **Look**: no se puede expresar en XML → `look_plan.cube` para una capa de ajuste con Lumetri (Premiere) o el nodo
  de la línea de tiempo (Resolve). Fidelidad medida contra el `eq` del motor: 49 dB PSNR.
- **Audio**: tramos de música sobre el archivo original (crossfades como transición Cross Fade 0 dB), cada SFX con
  su nivel, voz y audio original por piezas (si hay `voz`). Como no hay `loudnorm`, se mide la sonoridad de la mezcla
  exportada y se suma una ganancia común a todos los niveles para acercarse a `lufs + ganancia_final` (≈ −15.3 LUFS).
  El ducking no se exporta (nota en el LEEME).
- **Marcadores de secuencia**: compases de la música (o beats), secciones (tramos con su etiqueta), grupos y
  transiciones convertidas en corte.

**Escenas animadas** (overlays con `escena`, 30-sep-2026): salen como `.mov` ProRes 4444 con alfa
(`yuva444p12le`, `O<n>_<id>_anim.mov`) en las pistas «Overlays k», cada una en la primera pista libre que no se cruce
con otro overlay; la secuencia la renderiza el motor de animación (navegador headless) una sola vez y se reusa de la caché.
Probado con un plan sintético y con la copia de Prueba_de_fuego_2 (5 escenas, exportación completa en 284 s).

## 4. Detalles de formato

- **FCP7 XML**: cuadros enteros; `start/end = -1` junto a transiciones; velocidad con filtro `timeremap` y, como
  FCP7, `in/out/duration` en tiempo de media estirada (segundo·fps/velocidad); audio estéreo "explotado" en dos
  pistas (`premiereTrackType="Stereo"`, canales enlazados); niveles con `audiolevels`; clips desactivados con
  `<enabled>FALSE</enabled>`; escala con `Basic Motion`.
- Solo hay cuadros enteros: si todos los tramos de una canción caen en la misma fracción de cuadro (lo normal, salen
  de la rejilla de compases; p. ej. `primer_beat` 0.05 s = 1.5 cuadros), se guarda en `media/fuentes` una copia de la
  canción con ese pedacito de silencio al inicio y los in quedan exactos. Si no, se redondean (≤ 17 ms).
- **FCPXML 1.9**: V1 es la historia principal (huecos, `asset-clip srcEnable="video"`, `transition`); todo lo demás
  son clips conectados (lane 1.. video, −1.. audio) colgados del elemento de V1 que cubre su inicio. Las
  transiciones deben ser simétricas y de cuadros pares: las impares se acortan 1 cuadro. Velocidad con `timeMap`,
  escala con `adjust-transform` relativa al ajuste "fit", nivel con `adjust-volume`, imágenes con `<video>`.
- **OTIO**: Track por pista, `Gap`, `Transition` (in/out offset), `LinearTimeWarp`, `enabled=False`, marcadores en
  `tracks.markers`; metadatos `deveyes` con rol, notas, escala y nivel.

## 5. Pruebas (29-sep-2026)

Exportaciones en `%TEMP%\claude\...\scratchpad\studio_export\{trailer_export, prueba_export, prueba2_export}`,
comparadas con un render fresco del motor de cada plan (`ref_*.mp4`).

| Plan | Tomas (crudas/horneadas) | Transiciones reales | Pistas V/A | Clips | Validación | OTIO ida y vuelta | PSNR reconstrucción (medio / mín) | Audio |
|---|---|---|---|---|---|---|---|---|
| `ejemplos/trailer_v2_1` | 71 (0/71) | 3 | 11 / 4 | 298 | OK | 0 rangos distintos | 36.7 / 27.8 dB | desfase 0.0 ms |
| `Prueba_de_fuego_OBRA_MAESTRA` | 75 (0/75) | 4 | 8 / 4 | 215 | OK | 0 | 42.2 / 29.9 dB | 0.0 ms |
| `Prueba_de_fuego_2_OBRA_MAESTRA` (efectos/presets) | 76 (3/73) | 4 | 13 / 4 | 294 | OK | 0 | 31.0 / 12.4 dB | 0.0 ms |

Validación automática (`validacion.json`): XML bien formado; conteo de pistas y clips igual al modelo; V1 + huecos =
duración total en cuadros; sin solapes; `out − in` = duración + handles; in/out dentro de cada fuente (ffprobe);
todos los archivos existen; reimportación con `fcp_xml` de OTIO (mismas pistas, clips y rangos de V1); en FCPXML,
continuidad de la historia principal y posición absoluta de cada clip conectado igual al modelo; `.otio` releído
con rutas relativas válidas. El adaptador `fcpx_xml` de OTIO no puede releer clips conectados a un `<gap>` (limitación
del adaptador, queda como aviso).

Reconstrucción (`verificar`): se lee `proyecto.xml` sin usar el modelo interno, se compone cada cuadro como lo haría
el editor (V1 con escala y transiciones, `look_plan.cube`, capas y overlays) y se compara con el render del motor. El
PSNR de ~30 dB en cuadros normales viene de la codificación (NVENC final vs. H.264 intermedio) y de las
aproximaciones de flashes/viñeta; la imagen coincide visualmente (mosaico en `verificacion_mosaico.png`). Los cuadros
de 12-17 dB del plan 2 son entradas `slam` de overlays al final: el motor los muestra 1 cuadro más tarde porque en
ese plan las tomas de 0.25 s (7.5 cuadros) hacen que el video del motor sume 2416 cuadros para 80 s (ver §6). V1
coincide con el motor en desfase 0 en todos los cuadros medidos.

## 6. Pendientes / ganchos para otros paquetes

- **engine (integración)**: con tomas de duración fraccionaria en cuadros (p. ej. `beats: 0.5` a 120 BPM y 30 fps),
  cada toma se redondea por separado y el video acumula deriva frente a la música y los overlays (plan 2: 2416
  cuadros para 80 s, el final se corta). Conviene redondear sobre el tiempo acumulado (cuadro de fin = round(t_fin·fps)).
- **engine**: exponer una función pública para los argumentos del codificador intermedio (hoy se replica
  `render.render` para acertar la caché de tomas) y `_x_linea` / `_tramos_voz_plan` como API pública.
- **app (editor)**: botón "Exportar a Premiere/Resolve" → `exportar_proyecto(plan, carpeta, "todos", progreso=...)`
  y abrir la carpeta; mostrar `info["validacion"]["ok"]` y el LEEME.
- La voz (`voz` en el plan) está implementada pero sin prueba con datos reales (ningún plan de prueba la usa).

## 7. Revisar al abrir en Premiere / Resolve (no se pudo probar aquí)

- Premiere: tomas crudas con velocidad ≠ 100 % empiezan en el cuadro correcto (convención de media estirada).
- Premiere: "Dip to Color Dissolve" llega como Fundido a negro/blanco; los audios llegan estéreo.
- Premiere: PNG/.mov a pantalla completa al 100 % (sin "Escalar al tamaño del cuadro"); V2 desactivada; marcadores.
- Resolve: escala de las tomas crudas (`adjust-transform` sobre "fit"), alfa de los ProRes 4444 (Straight), clips
  conectados a los huecos del inicio.
- Comparar un par de cuadros con el render del motor.

## 8. Cambios del 5-oct-2026 (rendimiento y voz IA)

- **Reutiliza la caché del render**: las tomas horneadas usan los mismos intermedios que el render final
  (`engine.calidad.perfil`, NVENC si hay GPU), así que tras un render no se rehacen (antes se rehacían con libx264
  porque la clave de caché era otra). `Exportador(..., calidad=)` permite elegir el modo.
- **Overlays en paralelo y con caché**: los PNG y `.mov` ProRes 4444 de los overlays se generan en 4 hilos y se
  guardan en `<caché>/export_ov` por contenido; exportar de nuevo solo rehace los que cambiaron.
- Tiempos (Prueba_de_fuego_2, 80 s, 5 escenas; laptop compartida con otros procesos): en frío 353 s (antes 284 s
  medido el 29-sep en otra carga); con la caché del render 93 s la primera vez y **52 s** las siguientes (antes 145 s).
- **Voz generada con IA** (docs/voces.md §6): si una locución de `voz.continua` trae `_tts.sintetica` o
  `_tts.clonada`, su clip en la pista «Voz» se llama `voz_continua_NN_VOZ_IA[_clonada]`, se agrega un marcador
  «Voz IA» (texto, voz y consentimiento) y el LEEME.txt abre con un AVISO de voz generada con IA.
