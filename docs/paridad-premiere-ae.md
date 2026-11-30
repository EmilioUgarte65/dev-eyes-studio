# Paridad con Premiere Pro y After Effects

**Fecha:** 30-sep-2026 · **Pedido del usuario:** una captura de Premiere Pro («que no te falte integrar nada de eso o
de lo que tiene After Effects») y, antes, «menos desorden, submenús desplegables». **Archivos:** `app/static/editor_pro.js`
(pistas, herramientas, monitor de origen, secuencias, audio, espacios de trabajo), `editor_bib.js` (biblioteca ordenada y
panel Proyecto), `editor.js`, `editor_insp.js`, `editor_player.js`, `editor_anim.js`, `editor.css`,
`editor/pistas.py` (operaciones), `editor/estabilizar.py`, `engine/capas.py` (render por capas), `app/editor_api.py`,
`schema/plan.schema.json` (aditivo).

Estado: **Hecho** (funciona en la app y en el render), **Parcial** (existe, con límites dichos) o **Falta**.
Prioridad: **P1** (lo siguiente), **P2** (valioso) o **P3** (nicho o muy caro).

## 1. Premiere Pro (lo de la captura y un poco más)

| Función | Estado | Cómo quedó / cómo se haría | Prio. |
|---|---|---|---|
| Espacios de trabajo Importar · Editar · Exportar (+ Animar) | **Hecho** | Pestañas en la barra (Alt+1…4). Cada uno acomoda paneles, monitor y biblioteca; «Guardar este diseño» y «Restablecer» por espacio (localStorage). Exportar abre un panel con MP4, vista previa del área, Premiere/DaVinci y versiones por formato | — |
| Panel Proyecto con **bandejas** | **Hecho** | Bandejas (carpetas) en acordeón, crear, renombrar, quitar, mover con arrastre o menú; se guardan en `<proyecto>/editor_bandejas.json` (`GET/PUT …/editor/bandejas`) | — |
| Vista de iconos / lista, buscador, orden, filtro, contador de seleccionados | **Hecho** | Orden por nombre, duración, tipo o recientes; filtro por tipo o rol; selección con clic, Ctrl y Shift; «N elementos · M seleccionados» | — |
| Bandejas anidadas (subcarpetas) y etiquetas de color | Falta | `bandejas[].padre` y árbol en el acordeón | P3 |
| Pestañas Propiedades · Plantillas de gráficos (MOGRT) · Texto · Efectos | **Parcial** | Propiedades = Inspector (secciones plegables); Plantillas de gráficos = Texto › Plantillas; Efectos = biblioteca con categorías. No hay formato .mogrt (se usan plantillas propias) | P3 |
| **Monitor de origen** con timecode, I/O, Insertar y Sobrescribir | **Hecho** | Doble clic en un medio → monitor de origen (conmuta con Programa o **dividido** si caben ≥ 900 px). I/O, ir a I/O, J/K/L, Espacio, «,» insertar y «.» sobrescribir en las pistas focalizadas (`clip_colocar`) | — |
| Exportar fotograma, calidad 1/2 y «Ajustar» | **Hecho** | Fotograma a resolución completa (JPG del servidor); calidad Auto / 1/2 (proxy) / Completa; el video siempre ajustado al panel | — |
| Arrastrar solo video o solo audio | **Hecho** | Dos asas en el monitor de origen; se sueltan en una pista V o A | — |
| Varias **secuencias** en pestañas | **Hecho** | `secuencia` (activa) + `secuencias` (las demás). Nueva vacía, duplicar, renombrar (doble clic), borrar; cambiar de pestaña es una operación (Ctrl+Z la deshace) | — |
| Anidar una secuencia como clip (precomp) | **Hecho** | Clip `tipo: "secuencia"`; el motor la renderiza aparte (caché) y la compone como un video, con su audio si se pide | — |
| «Anidar selección» (convertir clips elegidos en secuencia) | Falta | Copiar los tomas/clips del rango a `secuencias` y dejar un clip anidado | P2 |
| **Pistas V1-Vn y A1-An libres** (clips con huecos en cualquier pista) | **Hecho** | V1 sigue siendo la pista principal magnética (grupos de tomas); V2+ y A1+ son libres (`clips`). Arrastre entre pistas del mismo tipo | — |
| V1 también libre (huecos en la pista principal) | Parcial | En V1 se simulan huecos con tomas en negro; convertir V1 a clips libres cambiaría todo el pipeline de la IA | P3 |
| **Focalización de pista** (track targeting) | **Hecho** | Botón V / A en cada cabecera: destino de insertar, sobrescribir, pegar del origen y grabación | — |
| Bloqueo, ojo, M (silencio), S (solo) | **Hecho** | Ya existían; ahora también en las pistas A libres | — |
| Sincronizar (sync lock) | Parcial | Siempre activo: el ripple de V1 corre textos, efectos, sonidos y clips libres. Falta el interruptor por pista | P2 |
| Grabar voz en off (micrófono) | **Hecho** | Botón de micrófono en cada pista A (y en Audio): MediaRecorder mientras suena el programa → `POST …/editor/grabar` (WAV 48 kHz en `media/`, rol voz) → clip en la pista A desde el cabezal | — |
| Clips con **fx**, video y audio **enlazados** | **Hecho** | Insignia fx (máscaras, fusión, mate); `enlace` une video y audio: se mueven, recortan, dividen y borran juntos; interruptor «Selección enlazada» y Ctrl+L (enlazar/desenlazar) | — |
| **Marcadores** con nombre, color y nota | **Hecho** | En el plan (`marcadores`), M agrega/quita, doble clic en la regla edita; con duración opcional; el imán se pega a ellos. Los viejos marcadores de localStorage no se migran | — |
| **Barra de área de trabajo** | **Hecho** | Franja superior de la regla (arrastrar crea, mover bordes o el área; doble clic la quita); la vista previa y «Vista previa exacta del área» la usan | — |
| Herramienta **selección** / **seleccionar pista hacia adelante** (A; Shift = todas) | **Hecho** | Paleta con grupos desplegables | — |
| **Rizo (ripple)** B | **Hecho** | En V1 marca las operaciones con ripple; en pistas libres recorta y corre lo que sigue en esa pista. Shift+Supr = borrar con ripple; «cerrar hueco» (op) | — |
| **Rodillo (roll)** Shift+B | **Hecho** | `toma_roll` y `clip_roll`: mueve el corte, la duración total no cambia | — |
| **Cuchilla** C | **Hecho** | Ya existía; ahora también en clips libres (con sus enlazados) | — |
| **Deslizar contenido (slip)** Y y **deslizar clip (slide)** U | **Hecho** | `toma_slip/slide`, `clip_slip/slide` con arrastre | — |
| **Pluma** P (keyframes de opacidad y volumen) | **Hecho** | Clic sobre un clip libre crea un fotograma (y = valor); los puntos se arrastran y Alt+clic los quita; en el render `volumen_kf` y `opacidad_kf` son exactos | — |
| Pluma sobre la música y la voz del proyecto (tramos) | Falta | El motor solo tiene volumen fijo + fundidos por tramo; habría que pasarles `volumen_kf` como a los clips | P2 |
| Rectángulo / forma | Parcial | Máscaras rectángulo, elipse y pluma sobre clips. Faltan capas de forma vectorial (ver AE) | P2 |
| **Mano** H | **Hecho** | Desplaza la línea de tiempo | — |
| Texto T | **Hecho** | Ya existía | — |
| Reencuadre automático | Parcial | Efecto `reencuadre` (catálogo) y versiones 9:16/1:1/4:5 del agente de formatos (menú Exportar). Falta seguimiento de sujeto por caras (hay datos de `caras` en el análisis) | P2 |
| **Medidores de audio (dB)** | **Hecho** | Master L/R en dBFS con pico (WebAudio, AnalyserNode) y un medidor fino por pista en la cabecera; también al grabar | — |
| Mezclador de pistas (panorama, efectos de audio por pista) | Falta | Nodos de panorama y EQ por pista en WebAudio y `pan`/`equalizer` en `mezclar_audio_capas` | P2 |
| Fundidos cruzados de audio | **Hecho** | «Fundido cruzado con el siguiente» (`audio_fundido_cruzado`): solapa y pone fundidos; la música ya tenía crossfade | — |
| **Estabilizar** (Warp Stabilizer) | **Hecho** | vid.stab de ffmpeg (verificado en este build, 8.1) en dos pasadas con caché y progreso en el centro de tareas; la toma o el clip pasa a la versión estabilizada (Ctrl+Z vuelve) | — |
| Transiciones de audio y video por arrastre | **Hecho** | Ya existían en V1; plugins en «Mis transiciones» | — |
| Lumetri (curvas, ruedas de color, LUT) | Parcial | Look global, efecto `lut` y capas de ajuste con contraste/saturación/brillo/tono; faltan curvas y ruedas | P2 |
| Subtítulos / transcripción en el panel | Parcial | La voz se transcribe (análisis y `voz/`); falta un panel de subtítulos editables | P2 |
| Proxies | **Hecho** | Ya existían (480p) | — |
| Cola de exportación (Media Encoder) | Parcial | Centro de tareas no bloqueante con MP4, vista previa, Premiere/DaVinci y versiones; no hay cola con varios preajustes a la vez | P3 |

## 2. After Effects

| Función | Estado | Cómo quedó / cómo se haría | Prio. |
|---|---|---|---|
| **Composiciones y precomps** | **Hecho** | Secuencias anidadas (arriba). Una secuencia puede anidarse varias veces; se detectan ciclos | — |
| **Máscaras** con pluma, feather, invertir y animables | **Hecho** | Rectángulo, elipse y pluma (con «suavizar curva» Catmull-Rom), calado, expansión, opacidad, invertir, modo sumar/restar/intersectar y fotogramas clave de forma. Render exacto con PIL (PNG o secuencia de PNG si hay animación); en el visor, SVG como `mask-image` | — |
| Máscara con curvas Bézier (manejadores) | Parcial | Hoy: polígono o curva suave que pasa por los puntos; faltan manejadores | P2 |
| **Formas vectoriales** (capas de forma) | Falta | Actor `forma` del runtime de animación existe; faltaría una capa `forma` de clip con relleno/trazo y rasterizar con PIL/cairo | P2 |
| **Mates de pista** (alfa y luma, invertidos) | **Hecho** | `mate: {clip, tipo, invertir}`: el clip mate recorta al clip y deja de verse. Render exacto (alphaextract/luma × alfa); en vivo, aproximado con `mask-image` si el mate es una imagen | — |
| **Modos de fusión** | **Hecho** | 13 modos (normal, multiplicar, pantalla, superponer, añadir, aclarar, oscurecer, diferencia, luz suave/fuerte, exclusión, sobreexponer, subexponer): `blend` + `maskedmerge` en el motor; `mix-blend-mode` en el visor | — |
| **Capas de ajuste** | **Hecho** | Clip `tipo: "ajuste"`: contraste, saturación, brillo, tono, desenfoque, nitidez, B/N, invertir, viñeta; con opacidad y máscaras. Motor: filtros con `enable`/`maskedmerge`. Visor: `backdrop-filter` (en Edge headless sin GPU no se ve; con GPU sí) | — |
| Efectos del catálogo en capas de ajuste | Falta | Compilar `efectos/compilar.py` sobre la base en el tramo (hoy solo en tomas y en la pista Efectos global) | P1 |
| Opacidad, escala, posición, rotación por clip | **Hecho** | Inspector + arrastre en el visor; opacidad animable | — |
| Keyframes de posición/escala/rotación de clips libres | Falta | Igual que `opacidad_kf`: `overlay` con expresiones x/y en ffmpeg o PNG por cuadro | P1 |
| **Animadores de texto** (por carácter con rangos) | Parcial | Animaciones letra por letra del motor (máquina, caída, glitch…); falta el rango selector y propiedades libres por carácter | P2 |
| **Graph editor** | Falta | Curvas de velocidad/valor por keyframe (hoy: 5 curvas fijas). Un editor de curvas Bézier en el inspector y `EASES` con tangentes | P2 |
| **Expresiones** | Falta | Subconjunto seguro (wiggle, loopOut, time, linear) evaluado en Python y JS, sin `eval` libre | P3 |
| **Motion tracking** (seguimiento de punto) | Falta | OpenCV (CSRT/KCF) sobre el proxy → `keyframes` x/y de un clip o texto; el runtime de animación ya tiene el comportamiento `seguir` | P1 |
| **Camera tracker** 3D | Falta | Requiere SfM (COLMAP o similar); muy caro para esta máquina | P3 |
| **Roto Brush** | Falta | Segmentación por video (SAM 2 local en GPU de 4 GB, o rembg por cuadro) → máscara animada (ya soportada) | P2 |
| **Puppet** | Parcial | Rig 2D con huesos del agente de rig (personajes e imágenes) en escenas animadas; no se aplica a un clip de video | P3 |
| **Capas 3D, cámaras y luces** | Parcial | Modelos 3D (.glb) en escenas animadas; faltan capas 2.5D con cámara y luces por composición | P3 |
| **Time remapping** | Parcial | Velocidad, rampa de dos tramos, congelar y reversa (efecto); falta una curva de tiempo con keyframes | P2 |
| **Motion blur** | Parcial | Efecto `motion_blur` (tiempo); falta desenfoque de movimiento real a partir de los keyframes | P3 |
| **Cola de render** | Parcial | Centro de tareas (ver Premiere) | P3 |

## 3. Orden visual («menos desorden»)

- **Biblioteca** (skill ui-ux-pro-max: *Progressive disclosure*, *Content density*, tooltips para la ayuda):
  - pestañas en una fila; la activa muestra su nombre y las demás solo el ícono;
  - buscador **global** (busca en todas las pestañas y agrupa «Efectos · 2»);
  - categorías en **acordeón** (una abierta a la vez, se recuerda por pestaña) con contador;
  - **Favoritos** (estrella) y **Recientes** (lo último que arrastraste o usaste) arriba;
  - tarjetas uniformes 16:10 con el nombre en una línea y la descripción en el tooltip;
  - 8 por categoría y «Ver más».
- **Efectos** › Combinaciones · Cámara · Glitch y estilo · Color · Distorsión · Tiempo · Partículas · Mis efectos (plugins).
- **Transiciones** › Suaves · Barridos · Formas · Especiales · Mis transiciones (plugins).
- **Animar** › Firmas y apariciones («descríbelo con tus palabras») · Personajes (movimientos con vista previa) · Presets de escena (incluye las escenas compuestas con globos y sonidos) · Partículas · 3D.
- **Inspector:** ya tenía secciones plegables; los clips nuevos siguen el mismo patrón (Transformar, Opacidad y fusión, Máscaras, Mate de pista, Audio, Acciones).
- Capturas de antes y después: §5.

## 4. Modelo del plan (aditivo y retrocompatible)

Claves nuevas de la raíz (schema actualizado; un plan sin ellas se renderiza idéntico):

| Clave | Contenido |
|---|---|
| `clips` | `[{id, tipo: video\|imagen\|audio\|ajuste\|secuencia, pista, fuente\|secuencia, inicio, en, dur, velocidad, enlace, opacidad, opacidad_kf, fusion, escala, x, y, rotacion, mascaras, mate, ajuste, volumen, volumen_kf, fade_in, fade_out, …}]` |
| `marcadores` | `[{t, dur?, nombre, color, nota}]` |
| `area_trabajo` | `{desde, hasta}` |
| `secuencia` / `secuencias` | la activa `{id, nombre}` y las demás con su `timeline`, `overlays`, `clips`, audio y marcadores |

- **Motor:** `engine/capas.py` se engancha en `render.py` con dos líneas (después de unir V1 y después del audio). Los clips se componen sobre V1 en orden de pista; los textos y overlays del motor quedan siempre encima (en el visor en vivo también).
- **Validación:** `pipeline/integracion.validar_todo` usa el schema, que ya conoce las claves nuevas.

## 5. Pruebas (30-sep-2026)

- `python -m unittest videostudio.editor.tests.test_pistas` (11): insertar y sobrescribir en V1 y V2, audio enlazado, tallar, abrir hueco, enlaces (mover, dividir, borrar), ripple y cerrar hueco, roll/slip/slide de tomas y clips, fundido cruzado, secuencias (crear, cambiar, anidar, protección de ciclos), marcadores, área, estabilizado y schema.
- `python -m unittest videostudio.engine.tests.test_capas` (5, render real a 320x180 midiendo píxeles): máscara PIL (invertir y animada), multiplicar dentro de la máscara, capa de ajuste en B/N con tiempo, opacidad y escala, mate luma, secuencia anidada, audio de la pista A en su tiempo y plan sin clips con la misma clave.
- `ejemplos/trailer_v2_1.plan.json`: render final en 41 s; **SSIM 0.9935** contra `salidas/trailer_v2_1_desde_json.mp4`.
- Recorrido en Edge headless (servidor de prueba 8780, copias de los proyectos) a 1366x768 y 1920x1080 (`…\scratchpad\studio_paridad\recorrido.mjs`), **consola sin errores**, sin scroll de página. Capturas en
  `C:\Users\carlo\AppData\Local\Temp\claude\c--Users-carlo-Videos-<otro proyecto>\35167820-47cc-4ce9-ba57-c3c09acae1b6\scratchpad\studio_paridad\`:
  - `antes\` (1366x768): `bib_*` y `inspector_clip`;
  - `despues\` (`_1366x768` y `_1920x1080`): `editor_general`, `bib_efectos`, `bib_busqueda_global`, `bib_transiciones`, `bib_animar`, `medios_bandejas_iconos`, `medios_lista`, `monitor_origen`, `timeline_pistas`, `herramientas_grupo`, `marcador_editar`, `composicion_inspector`, `vista_previa_capas`, `medidores_audio`, `grabando_voz`, `estabilizar_tareas`, `espacio_importar|animar|exportar|editar`, `plugins_mis_efectos`, `guias_zona_segura`;
  - `motor\mosaico.png`: render con pluma animada, elipse con calado, pantalla, B/N de ajuste, mate alfa con el logo y secuencia anidada.
- Medido: medidores activos (35-52 % ≈ −30 a −20 dBFS con la música), voz grabada con el micrófono falso de Edge (3 s) en A2, estabilizado de un clip de 4 s en ~2 s (caché después).

## 6. Pendientes priorizados

1. **P1** Keyframes de posición, escala y rotación de clips libres (motor y visor).
2. **P1** Efectos del catálogo sobre capas de ajuste.
3. **P1** Motion tracking de un punto (OpenCV) → keyframes o comportamiento `seguir`.
4. **P2** Anidar selección; sync lock por pista; mezclador con panorama y EQ; pluma sobre la música y la voz.
5. **P2** Graph editor, time remapping con curva, Roto (SAM 2 o rembg), animadores de texto por rango, formas vectoriales, Bézier con manejadores, curvas/ruedas de color.
6. **P3** Expresiones, camera tracker 3D, capas 3D con cámaras y luces, puppet sobre video, motion blur real, cola con varios preajustes, bandejas anidadas, .mogrt.
7. Visor en vivo: la capa de ajuste usa `backdrop-filter` (necesita GPU), la secuencia anidada se ve como un recuadro (la vista previa renderizada es exacta) y el mate con video no se aproxima en vivo.
