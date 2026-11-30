# Editor de video (espacio de trabajo principal)

**Fecha:** 30-sep-2026 · **Paquetes:** `videostudio/editor` (lógica del servidor) y `videostudio/app`
(`editor_api.py`, `static/editor.js`, `static/editor_insp.js`, `static/editor_player.js`, `static/editor.css`).

Editor al estilo de CapCut o Premiere: medios, visor con reproducción fluida, inspector, Asistente IA y línea de
tiempo multipista. Cada cambio es una operación que el servidor aplica, valida con el motor y guarda en `plan.json`
con historial. La interfaz no muestra JSON ni nombres internos: todo va con etiquetas en español llano.

## 1. Montaje (contrato con la app)

```js
await window.DEVEYES.abrirEditor(proyectoId, contenedor);  // construye TODO el editor dentro de `contenedor` (100vh)
window.DEVEYES.cerrarEditor();                              // pausa y deja de escuchar el teclado
window.dispatchEvent(new CustomEvent("deveyes:plan-cambiado", { detail: { pid } }));  // el editor recarga el plan
```

- `editor.js` carga por su cuenta `editor_insp.js` y `editor_player.js` (desde la misma carpeta) y agrega
  `tokens.css` y `editor.css` si la página no los tiene. A `index.html` le basta con `<script src="editor.js">`.
- **Barra única.** Si la página tiene `#appbar-editor` (la barra de `app.js`), el editor monta ahí sus acciones
  principales: estado de guardado, Versiones, Vista previa y Exportar. Sin app, las pone en una barra propia
  (`.deed.con-top`). Las herramientas de edición van en la barra de la línea de tiempo (`#tl-barra`).
- **Paneles de la biblioteca para otros módulos:**
  - Firma: `window.DEVEYES.registrarPanel(nombre, montarFn, {titulo, icono})`.
  - La pestaña **Animar** ya existe, con su contenedor `#bib-panel-animar` (`.bib-panel[data-panel="animar"]`).
  - Mientras nadie la registra, muestra un estado vacío con el botón **Editor de huesos**, que abre
    `/anim/rig/editor.html` en una pestaña nueva (`DEVEYES.abrirEditorHuesos(rig?)`).
  - Registrar `"animar"` hace que el editor llame a `montarFn(contenedor, {pid, editor: window.DEED})` al abrir
    la pestaña, otra vez por cada proyecto o si se vuelve a registrar.
  - Con otro nombre, se agrega una pestaña nueva (`icono` es un nombre Lucide).
  - Ejemplo: `DEVEYES.registrarPanel("animar", (el, {pid}) => { el.innerHTML = "…"; }, {titulo: "Animar", icono: "person-standing"})`.
  - `editor_anim.js` registra «animar» (ver §2.1).
- La pestaña **Asistente IA** llama a `window.DEVEYES.montarChat(proyectoId, contenedor)` si existe. Si no existe,
  muestra un respaldo mínimo: Generar/Regenerar y un cuadro para pedir ajustes con `tareas/ajustar`. El botón
  Generar usa `window.DEVEYES.nuevoProyecto(pid)` si existe. **El chat debe emitir `deveyes:plan-cambiado`** cada vez que
  aplique un ajuste o genere un plan.
- Compatibilidad: `window.Editor.abrir(pid)` monta el editor dentro de `#tab-editor` de la app anterior.

## 2. Pantalla

Cabe en 1366x768 sin scroll de página. Los paneles se pueden redimensionar y el tamaño se recuerda. Sistema de
diseño: `docs/diseno.md`.

| Zona | Qué hay |
|---|---|
| Barra única (de la app) | **Guardado hh:mm:ss** · **Versiones** (miniatura, descripción humana, tokens de la IA, "Usar esta versión") · **Vista previa** (render exacto con efectos del rango I/O o de todo) · **Exportar** (Video MP4 = render final; proyecto editable para Premiere / DaVinci = `exportar_proyecto(..., "todos")`) · centro de tareas · Asistente IA · **?** ayuda · interruptor **Simple / Avanzado** |
| Izquierda (biblioteca) | Pestañas en rejilla. **Medios**: Importar y "Desde carpeta" con la ventana nativa de Windows (sin copiar), arrastrar archivos del sistema, miniaturas y duración; cada tarjeta muestra su rol y un ícono si tiene nota, y un clic abre el rol y «¿Cómo te gustaría usarlo?» (ver `uso-app.md` §5.1); si está vacío dice "Arrastra tus videos aquí". **Texto**: plantillas, estilos y animaciones. **Efectos**. **Transiciones**. **Audio**: sonidos con vista previa y la música del proyecto. **Animar**: espacio preparado (§1) |
| Centro | Barra del visor (resolución, **área segura** 93 %/90 %, **guías** de tercios y centro, **zoom** Ajustar/25-200 %), visor y transporte: timecode, inicio, cuadro anterior/siguiente, play, final, marca **fx** y "Ver con efectos", pantalla completa; en modo Avanzado también I/O y calidad del visor (fluido / cuadro exacto) |
| Derecha | **Inspector**: título con el color del tipo, lo básico arriba sin plegar y cada sección (`<h4>`) en un panel plegable que recuerda si lo cerraste (`deed_insp_plegados`); los fotogramas clave y los «avanzados» solo en modo Avanzado, con un botón «Más opciones en modo Avanzado». **Asistente IA** |
| Abajo | Barra de herramientas (deshacer/rehacer · Seleccionar V, Cortar C, Texto T · Imán N, Ripple R* · Dividir, Copiar, Borrar, Marcador M* · estado · zoom con deslizador · altura S/M/L). Línea de tiempo: capas **V2, V3…**, **V1**, Efectos, Música, Sonidos y Voz. *Solo en modo Avanzado |

**Cabeceras de pista** (`fila()` en `editor.js`), con estado por proyecto en `localStorage deed_pistas_<pid>`:
- **Candado:** la pista no se mueve, recorta, corta ni borra, pero se puede seleccionar para ver el inspector.
- **Ojo** (V1 y capas): oculta la pista en el visor mientras editas. No afecta el render. V1 oculta el video;
  V2 y las siguientes ocultan sus textos e imágenes, también al reproducir.
- **Silencio** y **solo** (audio; solo, en modo Avanzado).
- **Asa inferior:** cambia la altura de la pista (0.6-3x; doble clic la deja normal). El botón S/M/L de la barra
  cambia la altura de todas.
- Una franja con el color del tipo de clip.

**Clips:** los colores por tipo vienen de los tokens `--clip-*` y un ícono Lucide (máscara CSS, sin DOM extra)
indica el tipo. El nombre se trunca y el tooltip lo muestra completo. Las miniaturas van al 50 % de opacidad y
las ondas en blanco translúcido. La **regla** tiene divisiones menores y el **cabezal** es una línea roja de 2 px
con una cabeza grande. El timecode del cabezal también aparece en la esquina de la regla.

**Estados vacíos que enseñan:**
- Línea de tiempo: «Tu línea de tiempo está vacía», con **Importar videos** y **Pídele a la IA…**.
- Visor: «Tu video aparecerá aquí».
- Medios: «Arrastra tus videos aquí».

## 2.1 Animaciones (escenas del motor `/anim`, rigging y modelos 3D) — `editor_anim.js`

- **Visor:** un `<canvas id="visor-escenas">` encima del video dibuja con `cargarEscena` (`/anim/core/motor.js`) las
  escenas activas en `t_in ≤ t < t_out`, en pausa, al arrastrar el cabezal y al reproducir (lo llama `paso()` del
  player). Caché LRU de 14 escenas cargadas por `JSON.stringify` (con los recursos compartidos entre versiones) y
  precarga de las que empiezan en los próximos 3 s. Sin `ritmo` propio, cada escena recibe los beats del plan
  (`vista.beats − t_in`). El ojo de la capa la oculta. Al reproducir la vista previa renderizada se oculta (ya viene horneada).
- **Elegir y mover:** clic en el visor → `esc.tocar()` (de la capa más alta a la más baja) selecciona la escena y el
  actor; la caja se dibuja con `esc.estado(t)` (ámbar = elegido, las demás tenues). Arrastrar mueve `x/y` del actor y
  de sus keyframes, con vista previa en vivo (~20 recargas/s) y un solo `lista_props` al soltar (Ctrl+Z lo deshace).
- **Pestaña Animar** (`DEVEYES.registrarPanel("animar")`):
  - Animaciones de un clic (`GET /api/anim/presets`) con miniatura animada a ~15 cuadros/s (solo con el panel a la
    vista y en pausa). Clic → `POST /api/anim/preset {ancho, alto, dur: 4}` (el logo del proyecto va a `logo_cae`) →
    `lista_nuevo` en el cabezal, en la primera capa libre ≥ V3.
  - «Con tus archivos»: medios con rol personaje o logo → «Animar a este personaje», «Logo que cae», «Ondear».
  - Personaje con huesos: movimiento (lista de `GET /api/rig/animaciones?rig=` si el servidor la tiene, según
    `/openapi.json`; si no, las procedurales de `rig2d`) → ventana nativa → `POST /api/rig/crear` (con `cuadro=0`:
    una hoja de sprites usa su primer cuadro) con progreso en el centro de tareas y acción «Editar huesos» → actor
    `rig2d` con el pivote en los pies (`ancla`), caminar/correr cruzan la pantalla. Botones «Editor de huesos» y
    «Crear animación nueva…» (`/anim/rig/editor.html?rig=&modo=animar`).
  - Firma animada: escribir un nombre (firma manuscrita) o «Desde una foto o SVG…» (se lee por `/api/anim/recurso`
    y se sube a `POST /api/anim/firma`) → preset `firma_animada`.
  - Modelo 3D (.glb/.gltf, ventana nativa) y «Zorro de ejemplo».
  - API para pruebas: `DEED.anim.insertarPreset(id)`, `crearPersonaje(ruta, anim)`, `modelo3d(ruta)`,
    `firmaTexto(txt)`, `stats()`.
- **Inspector «Animación»** (`ED.inspEscena`): actores con ícono y tipo; Transformar (X, Y, escala, rotación y
  opacidad: si el actor tiene keyframes, se desplazan todos); propiedades del tipo (personaje: movimiento, velocidad,
  intensidad, tamaño, espejo, editar huesos; modelo 3D; texto; imagen; firma; partículas; tipos nuevos como `globo`:
  su texto y los parámetros que apuntan a otro actor); Comportamientos en lenguaje llano con interruptor, sus
  parámetros principales («Rebote», «Al ritmo de la música»…) y «Agregar comportamiento» con descripción; Mundo y
  ritmo (Gravedad, Suelo, Paredes, Al ritmo de la música, Variación = semilla y «Variar»); Tiempo y capa; JSON (Avanzado).
- **Línea de tiempo:** las escenas van en V3+ con el color `--clip-escena` y su ícono; se mueven, recortan, dividen,
  duplican y borran con las `lista_*` de siempre. La fila solo con escenas dice «animación».
- **Medido** (Edge headless 1366x768, i5-12450H + RTX 3050, proyecto de 80 s): reproducir con una escena activa da
  60 fps de interfaz y 30 fps de video, 0 cuadros perdidos (igual que sin escena); dibujar la escena cuesta 0.3-0.5 ms
  de mediana por cuadro (p95 0.6-1.5 ms, máx. 4.2 ms).

## 3. Reproducción en vivo (`editor_player.js` + `editor/proxies.py`)

- **Proxies:**
  - Uno por fuente de video, con su recorte: MP4 de 480 px de alto, cuadro clave cada 8 cuadros y audio AAC mono.
  - Se generan una sola vez con NVENC (`h264_nvenc -preset p1`); si no hay NVENC, con libx264 ultrafast.
  - Caché en `.cache/editor/proxies`. Un video de 14 min tardó unos 30 s.
  - Mientras se generan, el visor muestra el avance y usa cuadros del servidor.
- **Video:**
  - Usa tres `<video>`: el clip actual, el anterior (durante una transición) y el siguiente, precargado.
  - Salta entre clips según la línea de tiempo, con su velocidad, rampa y congelar.
  - La cámara (zoom y paneo con la curva del motor, más los keyframes) se aplica como `transform` CSS.
  - Las transiciones entre escenas se ven como fundido cruzado.
  - También se ven en vivo: desenfoque, fundido a negro del clip, letterbox, look (filtros CSS), viñeta, destellos
    y fundidos del proyecto.
- **Audio (WebAudio):**
  - Tramos de música con volumen, fundidos y crossfade, igual que el motor.
  - Sonidos sintetizados con las mismas expresiones del motor (`/api/editor/sfx/{tipo}`).
  - La voz sincronizada suena desde el proxy en los clips a velocidad 1.
  - Silenciar y solo afectan solo a lo que se escucha al editar, no al render.
  - No suenan la voz en off ni el ducking.
- **Textos:** el PNG del motor con su animación de entrada y salida (fade, punch, slam, slide) y sus keyframes. Las
  animaciones letra por letra se ven como fundido durante la reproducción; en pausa se ve el cuadro exacto.
- **Efectos del catálogo:** no se ven en vivo. El transporte muestra **fx** y el botón "Ver con efectos", que
  renderiza ese tramo con `render(..., rango=(a, b))`.
- **Scrubbing:** al arrastrar el cabezal, el visor busca en el proxy (hay un cuadro clave cada 8 cuadros).
- **Medido** en Edge headless a 1366x768 (i5-12450H + RTX 3050), durante 7 s de reproducción:
  - Interfaz (requestAnimationFrame): **60 fps**.
  - Video presentado: **29-30 fps** (la fuente es de 30 fps).
  - Cuadros perdidos (`getVideoPlaybackQuality`): **0**.
  - Arrastrar el cabezal en 20 pasos: 0.35 s.

## 4. Edición

- **Selección múltiple:** Shift o Ctrl + clic, recuadro arrastrando en vacío y Ctrl+A (todo lo de la pista). Se
  puede mover en grupo (textos, efectos, sonidos, música, voz) y borrar en grupo. El inspector ofrece acciones en
  lote.
- **Copiar y pegar** (Ctrl+C / Ctrl+V): pega en el cabezal, también entre proyectos (vía `localStorage`). Los clips
  de video se insertan en el corte más cercano. Si la fuente no existe en el otro proyecto, se agrega.
- **Ripple (R):** al cambiar la duración de un clip (recortar, duración, velocidad, borrar, insertar, duplicar), los
  textos, efectos globales, sonidos y destellos que empiezan después se recorren lo mismo.
- **Capas:** arrastra un texto o una imagen a otra fila (V2, V3…) o elige "Capa" en el inspector. La capa más alta
  se dibuja encima (campo `pista`).
- **Fotogramas clave:**
  - Se crean en el inspector con "◆ Añadir en el cabezal" y se elige la curva: suave, lineal, acelera, frena o salto.
  - Textos e imágenes: mover X/Y, escala, opacidad y rotación. Si el texto ya tiene keyframes, arrastrarlo en el
    visor crea o actualiza el keyframe del cabezal.
  - Clips: zoom y paneo.
  - En la pista se ven como rombos.
- **Texto:**
  - Estilo: resplandor, contorno, sombra, alineación, interlineado, espaciado entre letras, degradado y caja de fondo.
    Estos cambios van al estilo propio del texto.
  - **Plantillas** (un clic o arrastrar): Título grande, Subtítulo, Tercio inferior, Llamada a la acción, Neón y Cita
    en dos líneas.
- **Audio por clip:**
  - Música: línea de volumen arrastrable (0-200 %) y asas de fundido de entrada y salida.
  - Voz en off: la misma línea de volumen y asas para su fundido.
  - Sonidos: volumen.
  - La onda se dibuja a 100 muestras/s, con pico y promedio.
- **Pulido:** menú contextual (clic derecho), panel de atajos (?), zoom a la selección (Z) y ver todo (Shift+Z),
  marcadores (M, por proyecto, guardados en el navegador), J/K/L y autoguardado visible. La línea de tiempo está
  virtualizada: solo dibuja lo visible más una pantalla a cada lado. Medido: 145 clips, 7 ms por redibujado; 378
  clips, 11 ms (210 en el DOM).

**Atajos:**

| Tecla | Acción |
|---|---|
| Espacio · J/K/L | Reproducir o pausar · atrás 1 s / pausa / adelante 1 s |
| ←/→ (Shift: 1 s) · ↑/↓ · Inicio/Fin | Un cuadro · corte anterior/siguiente · principio/final |
| V · C · T | Selección · Cortar · texto nuevo |
| S · Supr | Dividir en el cabezal · borrar |
| Ctrl+C/V/D/Z/Y/A | Copiar, pegar, duplicar, deshacer, rehacer, seleccionar la pista |
| N · R · M | Imán · ripple · marcador |
| I/O/X | Entrada, salida y quitar rango |
| +/− · Z/Shift+Z · F | Zoom · zoom a la selección / ver todo · pantalla completa |
| Alt al arrastrar · ? | Sin imán · panel de ayuda con atajos (buscable) |
| Ctrl + rueda | Zoom de la línea de tiempo |

## 5. Servidor

**Operaciones** (`POST …/editor/op`): siguen las de antes (`toma_*`, `grupo_*`, `efecto_*`, `lista_*`,
`seccion_props`, `estilo_propio`, `lote`). Nuevas:
- `lista_pegar` `{lista, items, dt}`: pega con ids nuevos y sin el prefijo `auto_`.
- `ripple: true`: indicador que se puede agregar a cualquier `toma_*`.

**Rutas nuevas:**

| Ruta | Para qué |
|---|---|
| `GET …/editor/proxies?generar=1` | estado de los proxies `{alias: {estado, pct}}`; con `generar=1` también los genera |
| `GET …/editor/proxy?fuente=` | el MP4 proxy (acepta Range) |
| `GET …/editor/audio?fuente=` | archivo de música para WebAudio |
| `GET /api/editor/sfx/{tipo}` | WAV del sonido sintetizado |
| `GET …/editor/overlays_todos` | todos los textos con PNG, geometría, animación, capa y transformaciones |
| `GET …/editor/onda?fuente=&por_s=` | forma de onda (10-200 muestras/s) |
| `GET …/editor/versiones`, `GET …/editor/version_mini?n=` | historial legible (descripción, tokens) y miniatura de cada versión |
| `POST …/editor/exportar`, `GET …/editor/exportar`, `POST …/editor/exportar/abrir`, `GET …/editor/exportar/leeme` | exportación a Premiere/DaVinci en segundo plano (etapas tomas, capas, overlays, audio, listo) en `<proyecto>\exportar\<fecha>` |

- La vista previa de un rango usa `engine.render(..., rango=(a, b))` nativo, sin sub-plan. `editor/rango.py` queda
  como respaldo por si el motor no lo admite.
- `texto_vivo` usa `engine.plan.normalizar_overlay` y separa escala, opacidad, rotación y keyframes. El visor
  dibuja el PNG base y aplica esas transformaciones con CSS, con las mismas curvas que `engine.plan.interpolar` /
  `EASES`.
- `guardado` usa `Proyecto.actualizar_version` para fusionar en una sola versión las ediciones de una sesión.

## 6. Pruebas (30-sep-2026)

- `python -m unittest videostudio.editor.tests.test_editor`: 24 OK. Las nuevas cubren pegar, ripple, la vista con
  cámara/capas/audio, la separación de transformaciones, proxies (206 con Range), audio, sfx, `overlays_todos`,
  versiones y miniatura.
- Suite completa (`python -m unittest discover -s videostudio -p "test_*.py"`): 119 OK, 4 omitidas.
- Recorrido en Edge headless (CDP) sobre copias de los proyectos en la carpeta temporal, con un servidor en el
  puerto 8767. No hubo errores de consola del editor. Se probó:
  - reproducción (cuadros en tres tiempos distintos y en una transición) y scrubbing;
  - multiselección con Shift, copiar y pegar, selección con recuadro;
  - keyframes de texto y de cámara;
  - texto con resplandor (plantilla Neón) y con caja;
  - volumen y fundido arrastrando, silenciar una pista;
  - menú contextual, atajos, versiones, menú Exportar y Asistente IA;
  - capturas a 1366x768 y 1920x1080, guardadas en `…\scratchpad\studio_editor2\capturas`.

## 6.1 Rediseño de la interfaz (30-sep-2026)

- Recorrido en Edge headless contra un servidor de prueba en el puerto 8773, con copias de los proyectos
  (`…\scratchpad\studio_diseno\recorrido.mjs`). Todo salió bien:
  - abrir un proyecto y reproducir (61 fps en la interfaz);
  - editar un texto y deshacerlo con Ctrl+Z;
  - modo Simple y modo Avanzado;
  - el candado impide mover un clip; el ojo oculta los textos en el visor;
  - área segura, guías y zoom del visor;
  - el chat con historial, con **Ver el resultado** y **Deshacer**;
  - la pestaña Animar y la ayuda (?);
  - el recorrido;
  - el foco con Tab;
  - la vista previa de un rango y el MP4 final: los dos en el centro de tareas, sin bloquear, y el MP4 avisa con
    **Descargar**;
  - Ajustes y Dependencias.
- Consola sin errores.
- `renderTimeline` con 78 clips (135 elementos): 9.4 ms de mediana al ver todo, antes 14.5 ms; con zoom 4x,
  5.5 ms, antes 8.7 ms. Misma máquina y método (`perf.mjs`).

## 7. Pendiente en archivos de otros (resuelto el 30-sep-2026)

- `engine/final.py`: el primer cuadro de `punch`/`slam` salía con alfa 0 → corregido (reloj del fundido adelantado
  un cuadro; ver `plan-formato.md` §9.6).
- `efectos/texto_fx.py`: las animaciones letra por letra ya respetan resplandor, degradado, caja y varias líneas.
- `efectos/compilar.py` (`_zoompan`): las tomas con efectos aplican los keyframes de cámara
  (`engine.video.expr_keyframes`).
- `app.js`: el teclado ya no falla sin el DOM anterior; `DEVEYES.abrirEditor` es de la app y llama a
  `DEVEYES.editorMontar` (de `editor.js`), que ya no la reemplaza; `#tab-editor` se quitó de `index.html`.
- `editor.js`: al deshacer/rehacer o recargar se descarta la vista en vivo del texto (antes el visor seguía
  mostrando el texto escrito aunque el plan ya se había deshecho). Ctrl+K abre la pestaña Asistente IA; el chat
  se monta con bienvenida y opciones.

## 8. Paridad con Premiere y After Effects (30-sep-2026)

Detalle, tabla de brecha y pendientes en `docs/paridad-premiere-ae.md`. Módulos nuevos (los carga `editor.js`):

- `editor_bib.js`: biblioteca ordenada. Acordeón (`ED.bib.acordeon(cont, secciones, {clave})`, también lo usa Animar),
  buscador global, Favoritos, Recientes, tarjetas uniformes con «Ver más» y el panel Proyecto (bandejas, lista/iconos,
  orden, filtro, selección múltiple). Contratos para otros módulos:
  - `DEVEYES.registrarPanel({id, titulo, icono, montar})` (forma de objeto): `plugins` se monta como «Mis efectos» y
    «Mis transiciones» (`montar(cont, {tipo, alElegir(ref)})`; elegir aplica el efecto a la toma seleccionada o como
    efecto global, y la transición en el corte del clip seleccionado); `mi_estilo` va en Ajustes › Mi estilo y en el
    menú del espacio de trabajo. La forma clásica `registrarPanel(nombre, fn, op)` sigue igual.
  - `DEVEYES.registrarCategoria(pestaña, {id, items | montar})`: una categoría propia dentro de una pestaña.
- `editor_pro.js`: pistas libres (`clips`), focalización de pista, herramientas (A, B, Shift+B, C, Y, U, P, H), monitor
  de origen (`ED.pro.abrirOrigen(medio)`, `ED.pro.colocar("insertar"|"sobrescribir")`), secuencias en pestañas, área
  de trabajo, marcadores del plan, mapa de contenido del análisis, visor por capas, medidores dB, voz en off,
  estabilizar y espacios de trabajo (`DEVEYES.espacioTrabajo(id)`).
- Módulos opcionales de otros equipos: `GET /api/editor/modulos` dice cuáles existen (`editor_guias.js`,
  `plugins_panel.js`, `estilo_panel.js`) y solo esos se cargan (sin 404 en la consola). `index.html` carga
  `estilo_panel.js` y `plugins_panel.js` después de `editor.js`. Con `editor_guias.js`, el menú Exportar trae
  «Crear versión para 9:16 / 1:1 / 4:5…» y se quita el botón provisional.
- `DEVEYES.estilo.registrar("edicion_manual", {op, desc, lista, props})` después de cada edición guardada (no en
  deshacer/rehacer).
- El editor de huesos se abre DENTRO de la app (`DEVEYES.abrirEditorHuesos(rig, "huesos"|"animar")`, de `editor_anim.js`).

**Atajos nuevos:** A (pista hacia adelante; Shift = todas), B (rizo), Shift+B (rodillo), Y (slip), U (slide), P (pluma),
H (mano), «,» insertar y «.» sobrescribir desde el origen, Ctrl+L enlazar/desenlazar, Shift+Supr borrar con ripple,
Alt+1…4 espacios de trabajo; con el monitor de origen enfocado, I/O/Espacio/J/K/L/← → van al origen.

**Rutas nuevas del servidor:**

| Ruta | Para qué |
|---|---|
| `GET/PUT …/editor/bandejas` | bandejas del panel Proyecto (`<proyecto>/editor_bandejas.json`) |
| `POST …/editor/grabar` | voz en off del micrófono → WAV en `media/` con rol voz |
| `POST/GET …/editor/estabilizar` | vid.stab en segundo plano (clave, estado, pct, ruta) |
| `GET …/editor/audio_ext?fuente=` | audio de cualquier fuente (M4A en caché) para las pistas A en vivo |
| `GET …/editor/sfx_archivo?i=` | sfx con archivo propio (blips de las escenas); la vista usa su duración real |
| `GET …/editor/contenido` | mapa de contenido del análisis (tramos con etiqueta y clase) |
| `GET /api/editor/modulos` | módulos opcionales presentes |

**Operaciones nuevas** (`editor/pistas.py`): `clip_colocar`, `clip_ripple_borrar`, `pista_cerrar_hueco`, `toma_roll`,
`toma_slip`, `toma_slide`, `clip_roll`, `clip_slip`, `clip_slide`, `clips_enlazar`, `clips_desenlazar`,
`audio_fundido_cruzado`, `secuencia_nueva|activar|renombrar|borrar|anidar`, `area_trabajo`, `estabilizado_aplicar`.
Las `lista_*` aceptan `clips` y `marcadores`; en `clips`, mover/recortar/dividir/borrar arrastran a los enlazados
salvo `solo: true`, y `lista_mover` acepta `pista`.

**Otros cambios:** `editor/modelo.posiciones` usa `engine.formatos.posiciones` (vertical y cuadrado); los sfx con
`archivo` suenan en vivo; el inspector de escenas nombra los actores `globo` (texto, a quién apunta, estilo, emoción),
`fondo`, `corazones`, `silueta` y `aparicion`; Animar › Firmas y apariciones usa `/api/anim/firma_descrita`,
`/aparicion`, `/interpretar` y Presets de escena usa `/api/anim/escenas` + `/componer` (los sonidos van a `sfx`).

## 9. Mejoras generales del editor (5-oct-2026, bloques A, B, I, J y parte de C, D, E, G, K)

Módulos nuevos (los carga `editor.js` en orden, después de `editor_pro.js`): `editor_rapida.js`, `editor_ia.js`,
`editor_export.js`, `editor_extra.js` y `editor_escena_ui.js`. Servidor: `videostudio/editor/rapida.py`,
`director.py`, `salida.py` y rutas al final de `app/editor_api.py`. Pruebas: `videostudio/editor/tests/test_mejoras.py`.

### 9.1 Ganchos nuevos de `editor.js` (para módulos)
- `ED.ganchosMenu.push(fn(items, d))`: agrega opciones al clic derecho. `ED.ganchosTecla.push(fn(e, ctrl, enCampo))`
  (devuelve true si atendió la tecla): corre antes de los atajos del editor. `ED.ganchosTimeline.push(fn)`: después de
  cada redibujado de la línea de tiempo.
- `ED.antesDePlay()`: si devuelve true, el play lo atendió otro (render de fondo). Evento de ventana `deed:editado`
  `{desc, op, previo}` tras cada edición guardada.
- `ED.comando({id, titulo, grupo, atajo, icono, accion, cuando, claves})`: entra a la paleta (Ctrl+P).
- `ED.panelDerecho(id, {titulo, corto, icono, montar(cont, {pid, editor}), alMostrar(cont)})` = `DEVEYES.registrarPanelDerecho`:
  pestaña del panel derecho (con más de 3 pestañas solo la activa muestra texto). `ED.abrirDer(id)` (también "insp" e "ia").
- `DEVEYES.registrarSeccionInspector(id, fn(cont, {sel, multi, actor, editor}))`: sección propia en el inspector
  (`actor` = actor elegido de una escena: `{i, id, actor, escena, guardar(escenaNueva)}`, de `ED.anim.actorSel()`).
- `DEVEYES.registrarPanel(nombre, …)` llamado antes de montar el editor ya crea su pestaña al montarse.
  `DEVEYES.registrarCategoria` acepta categorías propias en cualquier pestaña (no solo «plugins»), p. ej. Texto › Títulos animados.

### 9.2 A. Edición rápida (`editor_rapida.js`, `editor/rapida.py`)
- **Guion** (panel derecho): `POST …/editor/transcripcion {modelo, idioma}` transcribe con faster-whisper (misma caché que
  el análisis) en segundo plano; `GET …/editor/transcripcion?silencio=0.7&muletillas=1` devuelve las palabras en
  segundos de SALIDA (recalculadas con el plan actual: tomas sin rampa ni congelado) y la propuesta de limpieza. La
  palabra que suena se resalta; clic = ir ahí; seleccionar palabras + Supr = `tramos_quitar` (un solo Ctrl+Z). Las
  pausas largas salen como cápsulas (clic = quitarla) y las muletillas subrayadas.
- **Quitar silencios y muletillas**: ventana con la pausa mínima y muletillas sí/no, cuánto se ahorra y un botón.
- Operaciones: `tramos_quitar {tramos}` (divide y borra en V1; lo de después se recorre y lo que empezaba dentro se
  queda en el inicio del corte), `cortes_en {tiempos}`, `cortes_beat {a, b, cada}`, `multicam_angulo {a, b, fuente, desfases}`.
- **Escenas**: clic derecho en un clip → «Cortar en cada cambio de escena» (`POST …/editor/escenas {fuente, g, k}`: los
  cortes del análisis si existen; si no, `ffmpeg select=gt(scene,0.32)` con caché). **Al ritmo**: con rango I/O o
  selección, «Cortar al ritmo (cada beat / cada compás)».
- **Multicámara**: elegir los videos → `POST …/editor/multicam {fuentes}` (correlación de audio de `voz.sincro`; guarda
  `<proyecto>/editor_multicam.json`) → barra de ángulos: en pausa, 1-9 cambia el clip del cabezal; reproduciendo, cada
  tecla marca un corte y al pausar se aplican todos en un lote.
- **Proxies automáticos**: al cambiar los medios, `GET …/editor/proxies_medios?generar=1` genera la versión ligera de los
  videos de más de 150 MB aunque no estén en la línea de tiempo (no corre en modo de bajo consumo).
- **Paleta de comandos** (Ctrl+P o Ctrl+Shift+P): ~70 acciones con búsqueda difusa y recientes.

### 9.3 B. IA dentro del editor (`editor_ia.js`, `editor/director.py`)
- Clic derecho → **«✦ Pídele a la IA…»** con chips; manda a la conversación del chat (`montarChat(...).enviar`) el pedido
  con el contexto de la selección («Sobre el texto «HOLA» (overlays[1], 0:00.0-0:00.3): …»).
- **Sugerencias** (foco con contador junto al estado de la línea de tiempo; `GET …/editor/sugerencias`): tomas repetidas,
  tramos sin acción (muertos del análisis) o muy largos, textos ilegibles o fuera del video, audio saturado; «Arreglar»
  (una operación) o «Ignorar» (se recuerda).
- **Revisión de director** (`GET …/editor/revision`): ritmo, claridad, legibilidad y audio de 0 a 10 con arreglos de un
  clic y «Pedirle a la IA una revisión más profunda».
- **Versiones A/B**: `version_ab {variante: rapida | tranquila | corta}` crea una secuencia «Versión B · …» (pestañas de
  secuencias); la original no cambia. O «Que la IA proponga otra» (chat).
- **Textos para publicar** (`POST …/editor/publicacion {ia}`): título, descripción, hashtags y capítulos (grupos con
  nombre, al menos 3 de 10 s); con `ia: true` usa `brain.proveedores` (tarea «ajuste»). Se guarda en `<proyecto>/publicacion.json`.

### 9.4 C. Texto
- Subtítulos desde la voz (`POST …/editor/subtitulos {estilo: reels | clasico}`): reels = 1-3 palabras en mayúsculas al
  centro con «Golpe» (estilo `reels`), en la capa V3.
- Traducir (`POST …/editor/traducir {idioma}`, IA): crea la secuencia «Versión en <idioma>» con los textos traducidos.
- Ortografía (`POST …/editor/ortografia?ia=0|1`): reglas locales (acentos comunes, palabras repetidas, ¿ ¡, espacios) y,
  con un botón, la IA; se elige qué aplicar.
- Texto › **Títulos animados**: tercio inferior, contador, Top 5, máquina de escribir, subrayado y llamada a la acción.

### 9.5 I. Exportar (`editor_export.js`, `editor/salida.py`)
- El botón Exportar abre la ventana: calidad **Rápida / Normal / Máxima** y plataformas (YouTube, Shorts, TikTok, Reels,
  Instagram cuadrado, LinkedIn, WhatsApp, pantalla de evento) con su tiempo estimado (`GET …/editor/estimar`). Presets:
  `GET /api/editor/exportar/presets` = los del motor (`engine/calidad.py`) si existen.
- **Cola** (`GET/POST …/editor/cola`, `…/cola/cancelar|reintentar|limpiar`, `…/cola/archivo?id=`): cada trabajo congela el
  plan al encolarse (`<proyecto>/.cola_<id>.plan.json`, con `engine.calidad.aplicar_plataforma`) y se renderiza en el
  hilo `cola-<pid>` con `render(calidad, plataforma)`; se puede seguir editando. Estado en `<proyecto>/editor_cola.json`
  (lecturas y escrituras con candado y reintento: en Windows `os.replace` falla si otro hilo tiene el archivo abierto).
  Si la app se cerró a medio render, el trabajo pasa a «error» con «Reintentar». Avisos en el centro de tareas.
- Más formatos: **portada automática** (`POST …/editor/portada {titulo}`: el cuadro más nítido, luminoso y colorido +
  título con contorno), GIF (rango I/O o clip, máx. 15 s), solo audio (m4a/mp3/wav) y fotogramas en ZIP
  (`POST …/editor/derivado`, del último MP4 de la cola o de `final.mp4`), proyecto para Premiere/DaVinci y versión 9:16.

### 9.6 J. Rendimiento y estabilidad
- **J2 render de fondo**: con el editor quieto 5 s, los tramos con efectos (de hasta 12 s) se renderizan solos
  (`POST …/editor/fondo {rangos, hash}` → `salidas/fondo/<clave>.mp4`; no corre si hay otra tarea o la cola está
  renderizando). Franja sobre la regla: roja = falta, verde = listo. Al reproducir sobre un tramo verde se ve el render
  con efectos y al terminar sigue la vista en vivo.
- **J3 advertencias tempranas** (`GET …/editor/diagnostico`): errores de validación, archivos que faltan («Buscar el
  archivo» = relinkear), clips que piden más video del que hay, imágenes y tipografías faltantes y poco disco. Chip con
  contador en la barra; también arriba de la ventana Exportar.
- **J4 bajo consumo** (paleta, o aviso con batería < 35 %): sin render de fondo, sin proxies de medios no usados y sin
  animaciones decorativas.

### 9.7 G, K, E y paneles de otros módulos
- Biblioteca › **Buscar**: búsqueda por contenido (`GET …/editor/buscar?q=`: voz, escenas y etiquetas del análisis,
  textos), estrellas y etiquetas por medio, colecciones inteligentes, **Consolidar** (`POST …/editor/consolidar`: copia a
  `medios_consolidados` y cambia las fuentes con una operación), **Relinkear** y **Papelera**
  (`<proyecto>/editor_medios_meta.json`).
- Panel **Historial**: cada edición con una miniatura del visor; clic = deshacer o rehacer hasta ese paso.
- **Apariencia y accesibilidad**: tema claro, oscuro o como Windows (tokens redefinidos en `:root.tema-claro`), letra
  grande, alto contraste, menos movimiento y **atajos Premiere** (Ctrl+K divide, Q/W recortan al cabezal, Ctrl+M exporta)
  o **CapCut** (Ctrl+B, Q/W, Ctrl+E); con ellos el Asistente queda en Ctrl+Shift+K. **Modo mínimo**: solo visor, chat y exportar.
- Tutoriales por función (Guion, Exportar, IA, Paleta) y **scopes** (histograma RGB y forma de onda) en modo Avanzado.
- Color: `engine/color_correccion.py` (`filtro`, `estadisticas`, `igualar`) es un **gancho mínimo**: el motor aún no lo llama.
- `editor_escena_ui.js` monta **Reglas** (panel derecho, `DEVEYES.abrirReglas(pid, rid)`, evento `deveyes:abrir-reglas`,
  marcadores por coincidencia y re-aplicar 8 s después de una edición a mano si hay reglas activas, con el interruptor
  «Aplicar solas»), **Interacciones** (edita `guion.interacciones` del overlay de escena y recompone con
  `/api/anim/componer`; marcadores de `escena.interacciones`) y la sección **Boca y expresión** del inspector para los
  actores `cara` (emoción, lip-sync desde globos, pista de voz o texto con `/api/caras/visemas`, apertura, suavizado,
  parpadeo, mirada viva, postura, volver a detectar) o «Agregar cara animada» en un `rig2d`.
- **Voces** (`voces_panel.js`, opcional): va en Audio › Voces; soltar un arrastre con `voz_tts` llama a
  `DEVEYES.voces.alPlan(pid, id, t)`; los clips de voz con `_tts.sintetica` o `_tts.clonada` llevan la etiqueta «voz IA».
- Personajes: `DEVEYES.montarPersonajes(cont, {pid, editor, cerrar})` se abre a pantalla completa con «Volver al editor»
  (paleta › Abrir Personajes); sin el módulo, estado vacío.

### 9.8 Pruebas (5-oct-2026)
- `python -m unittest videostudio.editor.tests.test_mejoras` (12, con un render de la cola de verdad); suite completa
  417 OK, 6 omitidas.
- Recorrido en Edge headless a 1366x768 y 1920x1080 contra un servidor de prueba aislado (puerto 8807, DEVEYES_PROYECTOS,
  DEVEYES_PERFILES_DIR, DEVEYES_EMPRESA_DIR, DEVEYES_CONFIG y DEVEYES_LOG_DIR en la carpeta temporal) con copias de los proyectos y
  un video con voz sintética: guion (52 palabras, 3 muletillas, 4 pausas), borrar palabras (28 → 26.6 s), limpieza
  (−8.8 s), subtítulos reels, menú con «Pídele a la IA» (envío interceptado), sugerencias y arreglo, revisión de
  director, versión B, publicar, ortografía, títulos animados, multicámara (desfase −1.50 s detectado y ángulo
  aplicado), exportar 2 plataformas mientras se edita, diagnóstico, render de fondo (franja verde y play con efectos),
  bajo consumo, buscar «ruleta» (voz y texto), historial, tema claro, alto contraste, modo mínimo, tutorial, scopes,
  atajos CapCut, sección externa del inspector, Reglas, Interacciones, Audio › Voces y etiqueta «voz IA», cortes al
  beat y en cambios de escena. Consola sin errores de JavaScript (solo 404/400 esperados de las pruebas negativas).
  Capturas: `…\scratchpad\w1_editor\capturas3` y `capturas4`.
- Aviso para el motor: un render 9:16 «rápida» con ~20 textos se quedó colgado en un segmento final (ffmpeg con muchas
  entradas PNG en bucle); plan de reproducción en `…\scratchpad\w1_editorepro_segmento_reels.plan.json`.
  Cancelar desde la cola sí lo detiene.
- Pendiente del editor: paridad P1 (keyframes de posición/escala/rotación en clips libres, efectos sobre capas de
  ajuste, seguimiento de un punto), D (mezclador, limpieza de voz, música), E (controles de color), K2 y K8.
