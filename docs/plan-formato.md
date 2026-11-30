# Formato del plan de edición (`deveyes/plan@1`) y motor de render F0

El **plan** es un JSON declarativo que describe un video completo: formato, fuentes, música, tomas,
transiciones, textos, flashes, SFX y mezcla. El **motor** (`videostudio/engine`) lo convierte en MP4 con
ffmpeg + Pillow, sin escribir código. Está pensado para que un LLM lo genere: es plano, con valores
por defecto razonables y con estilos reutilizables por nombre.

- Esquema: `videostudio/schema/plan.schema.json` (JSON Schema 2020-12)
- Ejemplo completo: `ejemplos/trailer_v2_1.plan.json` (traducción 1:1 de `render_v2_1.py`)

## 1. Uso

```powershell
cd "C:\Users\carlo\Videos\Dev-eyes Studio"
pip install -r requirements.txt
python -m videostudio.engine validar ejemplos\trailer_v2_1.plan.json
python -m videostudio.engine info    ejemplos\trailer_v2_1.plan.json
python -m videostudio.engine render  ejemplos\trailer_v2_1.plan.json --out salidas\trailer.mp4
```

Opciones de `render`: `--cache DIR`, `--jobs N` (tomas en paralelo; por defecto núcleos/2, máximo 6),
`--forzar` (rehace la pasada final aunque no haya cambios) y `-v` (muestra los comandos de ffmpeg).
Códigos de salida: 0 = OK, 2 = plan inválido, 3 = falló ffmpeg.

Desde Python: `from videostudio.engine import render; render("plan.json", "out.mp4")`.

Junto al MP4 se escribe `<salida>.render.json` con los tiempos por etapa, los aciertos de caché y la
clave de la pasada final.

## 2. Reglas generales

- **Tiempos** en segundos de **salida**. Las excepciones son `inicio` de una toma (segundo de la fuente)
  y `desde`/`hasta` de un tramo de música (segundo de la pista).
- **Rutas** relativas **al archivo del plan**. También se aceptan rutas absolutas y variables `%VAR%`.
- Cualquier clave que empiece con `_` es un comentario (`"_nota": "..."`) y se ignora.
- Las claves desconocidas son **error**. El mensaje sugiere la clave correcta: `campo no reconocido 'zom' (¿quisiste decir 'zoom'?)`.
- La validación tiene tres fases. Primero el esquema (tipos, rangos, enums; desde el 29-sep-2026 incluye
  los efectos). Después los parámetros de cada efecto, preset y transición del catálogo
  (`efectos.validar_plan`, con sugerencias: `el efecto 'crash_zoom' no tiene el parámetro 'fuersa'
  (¿quisiste decir 'fuerza'?)`). Por último las reglas del motor: alias existentes, archivos presentes,
  estilos y posiciones con nombre, transiciones más cortas que sus grupos, `t_out > t_in` y que la suma
  del timeline sea igual a `proyecto.duracion`. `cargar_plan()` (y por tanto `engine validar`, el
  pipeline y el render) corre las tres.

## 3. Estructura

```jsonc
{
  "formato": "deveyes/plan@1",        // obligatorio
  "titulo": "…",
  "proyecto":  { … },                         // obligatorio
  "fuentes":   { "alias": "ruta" | {"ruta", "recorte"} },  // obligatorio
  "colores":   { "amarillo": "#FFD23F" },     // blanco, negro, acento y amarillo ya existen
  "tipografias": { "titulo": "C:/Windows/Fonts/seguibl.ttf" },
  "estilos":   { "barra": { "tipografia": "titulo", "tamano": 130, "color": "blanco" } },
  "musica":    { … },
  "timeline":  [ grupo, … ],                  // obligatorio
  "overlays":  [ overlay, … ],
  "flashes":   [ … ],
  "sfx":       [ … ],
  "mezcla":    { … },
  "voz":       { … },                         // ver §3.7 y docs/voz.md
  "efectos":   [ … ],                         // efectos globales (docs/efectos.md)
  "ritmo":     { "beats": [ … ], "desfase": 0 },  // rejilla de beats explícita (opcional)
  // ronda 2 (9-nov-2026, §11): cada clave la valida su módulo
  "cuadro":    { "todas": false, "defectos": { … } },   // compositor por cuadro (docs/cuadro.md)
  "cues":      [ … ],                         // línea maestra: golpes/remates anclados a palabra (docs/edicion.md)
  "edicion":   { … },                         // edición por palabra (docs/edicion.md)
  "graficos":  [ … ],                         // elementos del Taller por cuadro (docs/cuadro.md §3)
  "luz":       { … },                         // luz con zonas protegidas (docs/cuadro.md §4)
  "audio_pro": { … },                         // audio de producción (docs/audio-pro.md)
  "critico":   { "vueltas": 2, "umbral": 8.0 }   // crítico interno (docs/critico.md)
}
```

`efectos` también existe en cada toma, serie y grupo, y `transicion.tipo` acepta las transiciones del
catálogo (glitch, zoom_blur, pixel_disolver...). `overlay.anim` acepta además `maquina`, `glitch_texto`,
`contador`, `temblor`, `caida`, `subrayado` y `marco`. Todo está en [`docs/efectos.md`](efectos.md).

### 3.1 `proyecto`

| Campo | Defecto | Descripción |
|---|---|---|
| `ancho`, `alto`, `fps` | 1920, 1080, 30 | Formato de salida |
| `duracion` | — | Si se da, el timeline debe sumar exactamente esto |
| `letterbox` | null | `{ "alto_imagen": 780 }`: la imagen se centra con barras negras (cinemascope) |
| `look` | neutro | `contraste`, `saturacion`, `brillo` (ffmpeg `eq`) y `vineta`: `false`, `true` (PI/5), un número en radianes o una expresión como `"PI/4.2"` |
| `fundido_entrada` / `fundido_salida` | 0.3 / 1.3 | Fundido de video desde y hacia negro |
| `posiciones` | — | Redefine o agrega posiciones con nombre (centro Y en px), p. ej. `{"barra_inferior": 1008}` |
| `marca_agua` | null | `{ imagen, ancho=190, desde=0, hasta=fin, pos="barra_superior", alinear="derecha", margen=40, anim="fade" }`. Se dibuja encima de todo |
| `codificacion` | ver abajo | `codec` (`auto`/`libx264`/`h264_nvenc`, defecto `auto` = NVENC si existe), `calidad` (CRF o CQ, 18), `preset_x264` (`slow`), `codec_intermedio` (`libx264`), `calidad_intermedia` (12), `audio_kbps` (256) |

### 3.2 `fuentes`

Tabla de alias: videos, música, logos e imágenes. `"A": "C:/…/grabacion.mp4"` o
`"A": {"ruta": "…", "recorte": 4}`. `recorte` quita bordes del video fuente (px del video original):

| Forma | Ejemplo | Filtro |
|---|---|---|
| entero N: N px de cada borde | `4` | `crop=iw-8:ih-8:4:4` (el de siempre) |
| `[izq, arriba, der, abajo]`: asimétrico | `[2, 10, 6, 0]` | `crop=iw-8:ih-10:2:10` |
| `"w:h:x:y"`: recorte exacto (como `cropdetect`) | `"1490:600:4:4"` | `crop=1490:600:4:4` |

Una lista con los 4 valores iguales equivale al entero (mismo filtro y misma caché). El pipeline convierte el
crop del análisis a entero (si es simétrico ±2 px) o a la lista exacta. En código: `engine/recorte.py`
(`normalizar`, `filtro`, `tamano`, `bordes`, `desde_crop`); en el plan normalizado `Toma.recorte` es un
`int`, una tupla de 4 o el texto `"w:h:x:y"`.

### 3.3 `musica`

```json
"musica": {
  "fuente": "musica", "bpm": 120, "primer_beat": 0.05, "beats_por_compas": 4, "volumen": 1.0,
  "tramos": [
    { "compas_desde": 5,  "compas_hasta": 8,  "en": 0.0,  "etiqueta": "arranque" },
    { "desde": 48.05, "hasta": 72.05, "en": 30.0, "crossfade": 1.0 }
  ]
}
```

- Cada tramo copia `[desde, hasta]` de la pista y lo coloca en el segundo de salida `en`. Así se reedita
  la canción por secciones.
- Los compases se convierten con `primer_beat + compás × beats_por_compas × 60 / bpm`. A 120 BPM en 4/4,
  1 compás = 2 s, así que el compás 5 corresponde a 10.05 s. `en_compas` sirve como alternativa a `en`
  (el compás 0 es el segundo 0 de la salida).
- `crossfade`: segundos de mezcla con el tramo anterior, centrados en `en`. Sin crossfade, cada tramo
  lleva microfundidos (`fade_in` 0.008 y `fade_out` 0.012) para evitar clics.
- Un tramo puede usar otra pista con `fuente` y tener su propio `volumen`.
- `bpm` también habilita `beats` como unidad de duración en las tomas (1 beat = 60/bpm s).

### 3.4 `timeline`: grupos y tomas

Un **grupo** es una secuencia de tomas concatenadas. Entre grupos va una transición `xfade`.

```json
{ "id": "build", "etiqueta": "…", "transicion": { "tipo": "pixelize", "dur": 0.3 },
  "tomas": [ toma | serie, … ] }
```

- `transicion` es la de **entrada** desde el grupo anterior: `null` (corte seco), `"fade"` (0.4 s) o
  `{tipo, dur}`. `tipo` acepta cualquier transición de `xfade`: fade, fadewhite, fadeblack, pixelize,
  zoomin, circleopen, wipeleft, slideleft, dissolve, radial, etc.
- Igual que en el script original, la transición **no acorta** el video: el último clip del grupo
  anterior se alarga `dur` segundos para cubrirla. El grupo *i* empieza en la suma de las duraciones
  anteriores.

**Toma:**

| Campo | Descripción |
|---|---|
| `fuente`, `inicio` | Alias del video y segundo de la fuente donde empieza |
| `dur` o `beats` | Duración en la salida |
| `velocidad` | 0.4 = cámara lenta; 2.5 = acelerado |
| `rampa` | `{v1, v2, cambio}`: speed ramp; la velocidad pasa de v1 a v2 en el segundo `cambio` de la toma |
| `movimiento` | Preset de cámara: `fijo`, `push` (zoom 1.02→1.15), `pull`, `pan_izq`, `pan_der`, `pan_arriba`, `pan_abajo`. Se escala con `intensidad` (1.0) |
| `zoom` | `[z0, z1]` explícito (≥ 1, con ease-out). Tiene prioridad sobre el preset |
| `pan_x`, `pan_y` | `[inicio, fin]` en −1..1 del margen que deja el zoom |
| `shake` | Amplitud en px del sacudón que decae al inicio de la toma (golpe de corte) |
| `congelar` | Congela el primer cuadro (freeze frame) |
| `negro` | Toma en negro, sin fuente |
| `desenfoque` | `true` o un radio: desenfoca y oscurece (fondo para un logo) |
| `oscurecer` | Fundido a negro de N s al final de la toma |

**Serie** (montaje rápido): una toma por cada elemento de la lista, todas con los mismos parámetros:

```json
{ "serie": [["A", 12.0], ["B", 102.0], ["B", 225.0]], "beats": 1, "zoom": [1.10, 1.02], "shake": 26 }
```

### 3.5 `overlays`: texto cinético, imágenes y resplandor

Cada overlay lleva **exactamente uno** de `texto`, `imagen` o `resplandor`. Se dibujan en orden, así que
el último queda encima.

```json
{ "texto": "SALTA", "estilo": "barra", "t_in": 8.0, "t_out": 9.7, "anim": "punch", "pos": "barra_inferior" }
{ "texto": "DOS VECES", "estilo": "cumbre", "tamano": 250, "color": "amarillo", "t_in": 34, "t_out": 35.95, "anim": "slam" }
{ "imagen": "logo", "ancho": 1150, "t_in": 76.05, "t_out": "fin", "anim": "slam", "pos": "centro", "dy": -90 }
{ "resplandor": {}, "t_in": 75.9, "t_out": "fin", "pos": "centro", "dy": -90 }
```

- **Texto**: se genera como PNG con Pillow (relleno, contorno de `max(4, tamano/16)` px y sombra difusa).
  `estilo` apunta a `estilos`, y `tamano`, `color` y `tipografia` en el overlay lo sobrescriben. Un
  estilo admite `tipografia`, `tamano`, `color`, `borde_color` (#0A0A14), `borde`, `sombra` (true) y
  `sombra_opacidad` (0.784).
- **Estilos predefinidos** (desde el 29-sep-2026, `engine/plan.py: ESTILOS_BASE`): se pueden usar sin
  declararlos; lo que el plan declare con el mismo nombre tiene prioridad (los planes existentes no
  cambian). Tamaños de la v2.1 a 1920x1080, tipografía `titulo` = `seguibl.ttf` (Segoe UI Black) y color
  `acento` = `#FFD23F` salvo que el plan defina `colores.acento`:

  | Estilo | Tamaño | Color | Uso |
  |---|---|---|---|
  | `barra` | 130 | blanco | una palabra en la barra inferior |
  | `acento` | 130 | acento | igual, en el color de la marca |
  | `frase` | 110 | blanco | frase de 2-4 palabras en la barra |
  | `cumbre` | 190 | blanco | mensaje clave al centro |
  | `clave` | 250 | acento | golpe final del mensaje clave |
  | `titulo` | 150 | blanco | nombre del juego en el cierre |
  | `cierre` | 80 | acento | PRÓXIMAMENTE / CTA |
  | `presenta` | 54 | blanco | "PRESENTA" bajo el logo de apertura |

  El pipeline copia al plan los estilos base que usa, así `plan.json` queda autocontenido.
- **Imagen**: alias o ruta a un PNG, con `ancho` opcional.
- **Resplandor**: halo blanco elíptico difuso; parámetros `ancho`, `alto`, `margen_x`, `margen_y`,
  `desenfoque` y `opacidad`.
- **Tiempo**: `t_in` y `t_out` (un número o `"fin"`).
- **Animación de entrada**:
  - `fade`: fundido de 0.35 s.
  - `punch`: escala 1.45→1 en 0.14 s.
  - `slam`: escala 2.1→1 en 0.18 s.
  - `slide`: entra desde la derecha en 0.25 s.
  - `ninguna`.
  - Texto animado del catálogo (`maquina`, `glitch_texto`, `contador`, `temblor`, `caida`, `subrayado`,
    `marco`): secuencia PNG por cuadro (a `proyecto.fps`), sin fundido de entrada (la animación ya es la
    entrada).
  - Salida: fundido de 0.35 s (fade) o de 0.12 s (las demás).
- **Posición vertical** (`pos` = centro Y): `centro`, `barra_inferior` y `barra_superior` (centro de cada
  barra del letterbox, o 90 % y 7 % sin letterbox), `arriba` (15 %), `abajo` (85 %) y
  `tercio_inferior` (80 %). También acepta un número en px. `dy` desplaza.
- **Formatos** (30-sep-2026): `proyecto.plataforma`, áreas seguras, posiciones por formato, texto que siempre cabe,
  estilos `reels`/`subtitulo` y `resaltar`: ver [`formatos.md`](formatos.md).
- **Posición horizontal**: centrado por defecto. `x` = centro en px, `dx` desplaza y
  `alinear: izquierda|derecha` con `margen`.
- **`linea`**: los overlays con el mismo valor se colocan juntos en una sola línea centrada, en orden,
  con `separacion` px entre sí (p. ej. "¿LISTO PARA" + "LA OBRA?").

### 3.6 `flashes`, `sfx` y `mezcla`

```json
"flashes": [ { "t": 30, "intensidad": 1.0 }, { "desde": 32, "hasta": 52, "cada": 2, "intensidad": 0.45 } ],
"sfx":     [ { "tipo": "riser", "t": 27.5 }, { "tipo": "boom", "t": 30.0, "volumen": 0.8 } ],
"mezcla":  { "lufs": -14, "true_peak": -1.5, "lra": 11, "ganancia_final_db": -1.3, "fundido_salida": 2.5 }
```

- **Flash**: destello blanco que decae linealmente en `dur` (0.13 s). La forma de serie genera uno cada
  `cada` segundos.
- **SFX** sintetizados con `aevalsrc`: `boom` (1.8 s), `golpe`/`hit` (0.5 s), `riser` (2 s, **termina**
  en t + 2) y `whoosh` (0.45 s).
- **Mezcla** (9-nov-2026): `amix` de música + SFX (+ voz y pistas A) → fundido de salida → **nivelado medido**:
  el motor mide la mezcla (EBU R128), le aplica una ganancia lineal hasta `lufs` **exacto** y un limitador de pico
  verdadero ×4 para que el pico quede ≤ `true_peak`; luego vuelve a medir (hasta 3 intentos) y, ya con el MP4
  terminado, lo verifica otra vez (si se salió, rehace solo el audio). En este modo `ganancia_final_db` y `lra`
  **no se usan**. Con `"_nivelado": "dinamico"` en `mezcla` (o `DEVEYES_NIVELADO=dinamico`) vuelve el modo de antes:
  `loudnorm` de una pasada → `ganancia_final_db` (daba ~1 LU menos que el objetivo, sin medir). Detalle, umbrales y
  el reporte `salidas/<nombre>.qa.json`: [`docs/calidad.md`](calidad.md) §3.

### 3.7 `voz`: narración o comentarios del micrófono

Es opcional. Sin esta sección, el audio es igual que en F0: el audio propio de los videos no se usa. Con
ella, la voz del micrófono de cada fuente se coloca **exactamente sincronizada con su imagen**. El detalle,
las herramientas y las mediciones están en [`docs/voz.md`](voz.md).

```json
"voz": {
  "fuentes":  { "A": { "separar": true }, "B": { "pista": 1, "separar": false },
                "C": { "externo": "cel" } },
  "velocidad": "silenciar",
  "original":  { "modo": "ninguno" },
  "continua":  [ { "fuente": "A", "desde": 42.0, "hasta": 55.3, "en": 12.0 } ],
  "ducking":   { "modo": "tramos", "reduccion_db": 12 }
}
```

| Campo | Defecto | Descripción |
|---|---|---|
| `sincronizada` | true | Cada toma lleva la voz de su fuente en `[inicio, inicio + dur·velocidad]`, en la misma posición de salida que la imagen, incluso con cortes, reordenamientos y xfades |
| `velocidad` | `silenciar` | Tomas a velocidad ≠ 1: `silenciar` o `atempo` (cambia el ritmo, no el tono). `rampa` y `congelar` siempre van sin voz |
| `volumen` | 1.0 | Ganancia de la voz, que ya viene normalizada a −16 LUFS |
| `fuentes.<alias>` | automático | `pista` (índice de la pista con la voz), `separar` (Demucs), `externo` (alias o ruta de un audio aparte) + `desfase` (segundo del video donde empieza; si falta, se calcula por correlación), `limpiar` (`afftdn`/`noisereduce`/false), `normalizar`, `compuerta`, `dispositivo`. Si falta: con varias pistas se usa la del micro; con una sola, se separa |
| `original` | `{modo: "ninguno"}` | Audio original del video: `ninguno` (se quita), `resto` (juego y música **sin** la voz) o `completo`; `volumen` 0.7 |
| `continua` | — | Voz en off: `{fuente, desde, hasta, en}`. `desde`/`hasta` son segundos de la **fuente** y `en` es de salida. Reemplaza a la voz sincronizada donde se cruzan |
| `ducking` | `tramos`, −12 dB | Baja música y SFX mientras hay voz: `tramos` (por el VAD, rampas de 0.25 s, margen 0.1 s), `sidechain` (`sidechaincompress`) o `ninguno` |

En una toma o serie, `"voz": false` calla su voz sincronizada. El audio original sigue sonando.

La mínima expresión es `"voz": {}`. La preparación (separar, limpiar y sincronizar) se cachea en
`.cache/voz` y se adelanta con `python -m videostudio.voz preparar plan.json`. Los subtítulos se agregan
como overlays con `python -m videostudio.voz subtitulos plan.json --plan-out plan_subs.json --srt salida.srt`.

## 4. Ejemplo mínimo

```json
{
  "formato": "deveyes/plan@1",
  "proyecto": { "ancho": 1280, "alto": 720, "look": { "vineta": true } },
  "fuentes": { "A": "media/gameplay.mp4", "m": "media/musica.wav", "logo": "assets/logo.png" },
  "musica": { "fuente": "m", "bpm": 120, "primer_beat": 0.05,
              "tramos": [ { "compas_desde": 5, "compas_hasta": 9, "en": 0 } ] },
  "timeline": [
    { "tomas": [ { "fuente": "A", "inicio": 8, "beats": 4, "movimiento": "pan_der" } ] },
    { "transicion": "circleopen",
      "tomas": [ { "serie": [["A", 546], ["A", 330]], "beats": 2, "movimiento": "push", "shake": 20 } ] }
  ],
  "overlays": [ { "texto": "PRUEBA", "tamano": 90, "color": "#FF3355", "t_in": 0.5, "t_out": 3, "anim": "punch", "pos": "tercio_inferior" },
                { "imagen": "logo", "ancho": 600, "t_in": 5, "anim": "slam" } ],
  "flashes": [ { "t": 4, "intensidad": 0.6 } ],
  "sfx": [ { "tipo": "boom", "t": 4.0 } ]
}
```

## 5. Motor y caché

Hay cinco etapas, cada una con su caché por contenido: `clave = sha256` de todo lo que define el producto,
incluidos la ruta, el tamaño y la fecha de los archivos fuente, los parámetros del codificador y la
versión de caché.

| Etapa | Producto | Se rehace cuando cambia… |
|---|---|---|
| 1. Tomas | `.cache/render/tomas/<h>.mp4` (1920×780, zoompan a 2×, en paralelo) | esa toma: fuente, inicio, duración, velocidad, cámara, o la transición siguiente si es la última del grupo |
| 2. Base | `base/<h>.mp4`: concat sin recodificar dentro de cada grupo + `xfade` entre grupos | cualquier toma o transición |
| 3. Audio | `audio/<h>.wav` | música, SFX o mezcla |
| 4. PNG | `png/<h>.png` | ese texto, estilo o imagen |
| 5. Final | el MP4 pedido (look, flashes, viñeta, letterbox, overlays, fundidos, AAC) | siempre que cambie algo; si nada cambió, se conserva el MP4 (clave en `.render.json`) |

Ubicación de la caché: `C:\Users\carlo\Videos\Dev-eyes Studio\.cache\render` por defecto. Se puede cambiar
con `--cache` o con la variable `DEVEYES_CACHE`. Es compartida entre planes: dos planes con la misma toma la
reutilizan. Ocupa unos 300 MB para el tráiler (tomas en CRF 12 + base) más unos 150 MB por cada base
distinta. **Se puede borrar sin riesgo** en cualquier momento.

Codificación: los intermedios usan libx264 CRF 12 (preset fast). La salida final usa `h264_nvenc`
(p6, `-cq 18`) si la GPU lo permite; si no, libx264 CRF 18 preset slow.

## 6. Prueba de aceptación F0 (29-sep-2026)

Se comparó `ejemplos/trailer_v2_1.plan.json` → `salidas/trailer_v2_1_desde_json.mp4` contra la salida de
`render_v2_1.py`. El archivo `Trailer_v2.1_epico.mp4` no existe: la salida v2.1 quedó guardada como
`la presentación original (Trailer.mp4, carpeta externa)` (11:24, textos en la barra inferior).

| Métrica | Referencia | Motor JSON |
|---|---|---|
| Duración / cuadros | 81.000 s / 2430 | 81.000 s / 2430 |
| Loudness integrado / LRA | −14.0 LUFS / 7.5 LU | −14.0 LUFS / 7.5 LU |
| Audio (resta de señales) | — | −inf dB (**idéntico** bit a bit) |
| SSIM global (peor cuadro) | — | 0.9929 (0.984) |
| PSNR promedio (mínimo) | — | 46.3 dB (41.8 dB) |
| Filtros de las 73 tomas | — | idénticos, cadena por cadena, a los del script |

Mosaico de 8 cuadros lado a lado: `salidas/equivalencia_mosaico.png`. La pequeña diferencia de píxeles
viene del codificador: el script codifica cada grupo de una vez con libx264 y la salida final con
libx264 slow; el motor codifica toma por toma y la salida final con NVENC.

Tiempos en esta laptop (i5-12450H, RTX 3050):

| Caso | Tiempo |
|---|---|
| Render completo con la caché vacía | **128.5 s** (tomas 52 s ×6 en paralelo, base 45 s, audio 5 s, PNG 1 s, final 26 s) |
| Cambiar un texto ("SALTA" → "¡SALTA ALTO!") | **21.3 s**: 73/73 tomas, base y audio desde caché; 1 PNG nuevo + pasada final |
| Cambiar el zoom de una toma | 66 s: 1 toma nueva (2 s) + base (42 s) + final (22 s) |
| Volver a ejecutar sin cambios | 0.0 s |

## 7. Limitaciones conocidas y pendientes

- ~~No hay preview a 540p~~: resuelto con `--preview` (escala 0.5 o `DEVEYES_ESCALA_PREVIEW`) y `--rango A B` (§9).
- La base se rehace completa (unos 42 s) si cambia cualquier toma. Pendiente: cachear por grupo y unir
  solo con xfade.
- Tampoco existe todavía la referencia a escenas de `analysis.json` (`scene: "B#041"`) ni el recorte
  automático de tomas que se salen de la escena. Faltan además `pattern: one_per_beat` sin fuentes
  explícitas, LUTs (`lut3d`), subtítulos, voz en off, ducking, tomas generativas y ajustes por JSON
  Patch con historial. Todo eso es de F1/F2.
- Sin letterbox, `barra_inferior` y `barra_superior` son posiciones aproximadas (90 % y 7 %).
- ~~La animación de texto es por pieza~~: hay animaciones letra por letra (`efectos/texto_fx.py`), también con
  estilo avanzado desde el 30-sep-2026 (§9).
- La caché no se limpia sola.

## 8. Cambios de integración del 29-sep-2026 (para el editor y el exportador)

Todos son retrocompatibles: los planes anteriores validan y renderizan igual (`ejemplos/trailer_v2_1.plan.json`:
73/73 tomas, 5 racimos y 35 PNG desde caché, es decir, filtros y claves idénticos; SSIM 0.9940 contra la
referencia `salidas/trailer_v2_1_desde_json.mp4`).

1. **Schema**: el fragmento de efectos está fusionado en `plan.schema.json` (`$defs.efecto`,
   `$defs.listaEfectos`, `efectos` en raíz/toma/serie/grupo, `ritmo`, anims de texto nuevas en `overlay.anim`).
   El archivo se reescribió con `efectos.esquema.volcar_json` (mismo contenido, otro sangrado).
2. **`fuentes.<alias>.recorte`** acepta entero, `[izq, arriba, der, abajo]` o `"w:h:x:y"`. En el plan normalizado
   `Toma.recorte` puede ser `int`, `tuple` de 4 o `str`: usen `engine/recorte.py` (`filtro`, `tamano`, `bordes`)
   en vez de suponer un entero. Para Premiere: `bordes(rec, W0, H0)` da los px a recortar por lado.
3. **Estilos, tipografía y color predefinidos** (`ESTILOS_BASE`, `TIPOGRAFIAS_BASE`, `COLORES_BASE` en
   `engine/plan.py`; ver §3.5). Un plan puede usar `"estilo": "barra"` sin declararlo. El pipeline los copia al
   plan, pero un lector del JSON crudo debe resolver `estilo` con `{**ESTILOS_BASE, **plan.estilos}` (o usar
   `cargar_plan()`, cuyo `Overlay.spec` ya trae tamaño, color y fuente resueltos).
4. **Validación**: `cargar_plan()` también corre `efectos.validar_plan()`.
5. **Pasada final**: las anims de texto del catálogo no llevan fundido de entrada; `png_overlay` recibe `plan.fps`.
6. **Overlays automáticos**: los que agrega el pipeline llevan `id` con prefijo `auto_` (apertura y cierre) y
   el plan lleva `_gusto` con la lista de cambios. Son overlays normales.

## 9. Cambios del schema y del motor del 30-sep-2026 (editor e integración final)

Retrocompatibles: un plan sin los campos nuevos valida igual y sale igual, salvo el cuadro de entrada de
`punch`/`slam` (punto 6).

**Schema (`videostudio/schema/plan.schema.json`)**

1. **Estilo de texto avanzado** (en `estilos.<nombre>` y en el estilo propio de un overlay): `resplandor`
   `{color, radio, opacidad}`, `alineacion` (`izquierda|centro|derecha`), `interlineado` (multiplicador),
   `espaciado` (px entre letras), `degradado` `{desde, hasta, angulo}` (reemplaza a `color`) y `caja`
   `{color, opacidad, relleno, radio}`. Un `texto` con `\n` se dibuja en varias líneas. Si el spec no trae
   ninguno de esos campos ni `\n`, el PNG y su clave de caché son los de siempre (`engine/texto.py`,
   `usa_texto_avanzado`).
2. **Overlays**: `pista` (capa: 1 = V2, 2 = V3…; se dibuja de la pista 1 hacia arriba), `escala`, `opacidad`,
   `rotacion` (grados, horario) y `keyframes` `[{t, dx, dy, escala, opacidad, rotacion, ease}]` con `t` relativo
   a `t_in`. Cada propiedad se interpola solo entre los keyframes que la definen (`engine.plan.interpolar`,
   curvas `EASES`; por defecto `suave`). Con keyframes el motor genera una secuencia PNG del tamaño del recuadro
   que envuelve todo el movimiento, con la animación de entrada/salida horneada.
3. **Tomas**: `keyframes` `[{t, zoom, pan_x, pan_y, ease}]` (`t` = segundo de salida dentro de la toma). Tienen
   prioridad sobre `zoom`, `pan_x`, `pan_y` y `movimiento` para las propiedades que definen
   (`engine.video.expr_keyframes`).
4. El editor agrega además `id` a lo que crea o pega (sin el prefijo `auto_`) y guarda el historial con
   `Proyecto.actualizar_version` (una versión por sesión de edición).

**Motor**

5. **Render por rango**: `render(..., rango=(a, b))` renderiza solo el tramo `[a, b)` con la misma caché que el
   render completo (solo los racimos que tocan el rango). CLI: `python -m videostudio.engine render plan.json
   --rango 10 13 [--preview]` → `plan.rango_10-13[.preview].mp4`. Rango vacío o fuera del video: código 2.
6. **Entradas `punch`/`slam`**: el fundido de 0.06 s empezaba en t=0 y el primer cuadro salía con alfa 0 (el texto
   aparecía un cuadro tarde). Ahora `filtro_final` adelanta un cuadro el reloj del fundido
   (`setpts=PTS+1/(fps*TB)` antes de `fade=in`; el `fade=out` se corre lo mismo, así que la salida no cambia).
   Solo cambia la cadena de los overlays `punch`/`slam`, pero eso cambia la clave de la pasada final de todo
   plan que los use: **la primera vez se rehace la pasada final** (las tomas, la base, el audio y los PNG siguen
   en caché). Verificado con `ejemplos/trailer_v2_1.plan.json` (26 entradas punch/slam): SSIM global
   **0.9935** contra `salidas/trailer_v2_1_desde_json.mp4` (el código anterior daba 0.9940 contra la misma
   referencia: es ruido de NVENC). Contra el render anterior solo difieren 49 cuadros, todos en las entradas
   punch/slam (el 1.º cuadro ahora se ve al 55 % de opacidad y el 2.º completo).
7. **Texto letra por letra con estilo avanzado** (`efectos/texto_fx.py`): `maquina`, `glitch_texto`, `contador`,
   `temblor`, `caida`, `subrayado` y `marco` respetan resplandor, degradado (fijo sobre el texto completo), caja
   (fija desde el primer cuadro), varias líneas, alineación, interlineado y espaciado. Las secuencias con estilo
   avanzado usan una clave propia (`VERSION_TEXTO_AV_FX = "fxav1"`); las básicas no cambian.
8. **Cámara con efectos** (`efectos/compilar.py`, `_zoompan`): las tomas con efectos del catálogo también aplican
   los `keyframes` de cámara (zoom y paneo); los efectos de cámara (rebote, sacudidas, rotación) se suman encima.
   Tomas sin keyframes: mismo filtro y misma caché.
9. **Variables de Ajustes** (las pone `ajustes/config.aplicar_entorno`):
   - `DEVEYES_ENCODER` (`auto` | `nvenc` | `cpu`) manda sobre los H.264 del plan en `ffmpeg.resolver_codec`: `cpu`
     fuerza libx264; `nvenc` pide h264_nvenc y, si la GPU no lo tiene, usa libx264. Los proxies del editor
     también usan la CPU con `cpu`. Cambiarlo cambia la caché de tomas (el códec es parte de la clave).
   - `DEVEYES_ESCALA_PREVIEW` (0.33 / 0.5 / 0.75; se limita a 0.2–1) es la escala de `--preview` y de la vista
     previa del editor si no se pasa `escala`.
   - `DEVEYES_ESFUERZO_AJUSTE` es el `--effort` de `ajustar_plan` cuando no se pasa `esfuerzo` (defecto `low`). La
     corrección automática de errores de validación sigue en `low`.
   - `DEVEYES_IDIOMA` (`es` | `en`): con `en`, el prompt de generar y de ajustar pide los textos del video en
     inglés (`planificador.nota_idioma`). Con `es` el prompt no cambia (se conserva la caché de prompts).

## 10. Cambios del 5-oct-2026 (rendimiento, blindaje, cancelar, marca)

Retrocompatibles: un plan que validaba sigue validando, salvo tomas con `inicio` fuera de su fuente (punto 1), que
antes fallaban tarde en la unión con un error de ffmpeg.

1. **`inicio` dentro de la fuente** (`engine/plan.py`, `_inicio_dentro`): si `inicio` pasa del final del video de
   la toma → error al cargar («plan.timeline[i].tomas[j].inicio: 95 s pasa del final de la fuente 'A' (dura 80.2 s);
   usa un inicio menor que …»). `inicio` negativo → error. Si la toma se acaba la fuente a la mitad → solo aviso y la
   toma repite el último cuadro (`Toma.rellenar`, `tpad` en el filtro; solo cambia la clave de esas tomas). Duración
   leída con `ffmpeg.duracion()` (ffprobe con caché por ruta, tamaño y fecha). Imágenes fijas: sin cambio.
2. **`proyecto.marca_agua.opacidad`** (0..1, schema): la marca de agua se dibuja con esa opacidad (la pone el kit de
   marca, docs/marca.md).
3. **`_musica_volumen`** (raíz del plan, `[{desde, hasta, db, rampa}]` en segundos de salida): sube o baja la pista
   de música por tramos con rampas (acción «música» de las reglas, docs/reglas.md). `engine/audio.py`; entra a la
   clave del audio solo si existe.
4. **Efecto `lut` con archivo propio**: `{"efecto": "lut", "archivo": "C:/…/mi_look.cube", "intensidad": 0.8}`
   (manda sobre `nombre`; cualquier tamaño de .cube; con intensidad < 1 se mezcla con la identidad en la caché).
5. Plan guardado en ANSI (cp1252) por otro programa: se lee igual (antes UnicodeDecodeError).
6. Plugins de transición no instalados (borrados o de otro perfil): el render sigue con un fundido y lo avisa en el
   log (antes PluginError).
7. Motor: calidad Rápida/Normal/Máxima, pasada final por segmentos con caché, tomas/racimos/segmentos en canal,
   NVENC con límite de sesiones y respaldo por comando, cancelación por tarea: ver `docs/rendimiento.md`.
8. **Corrección de color por toma** (`tomaBase.color`, `engine/color_correccion.py`, conectada al motor):
   `"color": {"exposicion": 0.3, "contraste": 1.1, "saturacion": 1.2, "temperatura": -10, "tinte": 0, "gamma": 1,
   "curva": "s_suave", "ganancia_rgb": [1, 1, 1], "lut": "C:/…/kit.cube", "lut_intensidad": 0.7}` → filtro al final de
   la cadena de la toma (también con efectos). Color match: `color_correccion.igualar_tomas(ref, t_ref, obj, t_obj)`
   devuelve los parámetros. En la exportación a Premiere esas tomas van horneadas. Sin `color`, nada cambia.
9. **Cuelgue en la pasada final** (render 9:16 con muchos textos, 5-oct): si una pieza de la base traía otros
   metadatos de color (p. ej. una toma con `color_range=tv`), ffmpeg 8 rehacía el grafo a media pasada y, si un
   overlay ya había terminado (PNG con `-t` corto), se quedaba esperando para siempre. La base se abre ahora con
   `-reinit_filter 0` (`final.entrada_base`).

## 11. Ronda 2 (9-nov-2026): compositor por cuadro, ingesta y claves nuevas

Detalle en [`docs/cuadro.md`](cuadro.md). Resumen para quien escribe planes:

1. **`toma.cuadro`** (también en tomas `negro`): la toma se compone por cuadro (cámara de `docs/camara.md`, persona
   de `docs/recortes.md`, `look`, `grano`, `desenfoque_movimiento`, `fondo`, `nitidez`, `interpolacion`, `luz`).
   **`cuadro`** en la raíz: `{"todas": true|false, "defectos": {...}, "tramo": 60}`; las tomas con `cuadro`
   heredan `defectos` (el `look` se mezcla campo a campo).
2. **`graficos`**: `[{"id", "elemento", tiempo, "plano", "zona", "escala", "opacidad", "modo", "evitar_caras",
   "fuente_texto", "sonido", "params"}]`; tiempo = `t_in` + (`t_out` | `dur`) | `cue` + `dur` | `desde_palabra` +
   `hasta_palabra`. Las tomas que toca un gráfico pasan solas por el compositor.
3. **`luz`**: `{"auto_desde_cues", "proteger": {"caras", "texto"}, "intensidad", "eventos": [{"t" | "cue",
   "efecto", "fuerza", "dur", "x", "y", ...}]}`. Las tomas que toca un evento pasan solas por el compositor.
4. **`cues`**, **`edicion`**, **`audio_pro`**, **`critico`**: el schema solo pide la forma (objeto o lista); cada
   módulo valida lo fino (`videostudio/cuadro/registro.py`). Si un módulo no está instalado, su clave se acepta
   sin error.
5. **`fuentes`** puede ir vacío (`{}`) en un video hecho desde cero (tomas negras + `graficos`).
6. **Ingesta**: antes del render, los videos HDR, VFR, girados, de 10 bits o con medidas impares se pasan una vez a
   un proxy SDR/CFR (`<caché>/ingesta/`), para las dos rutas. `cargar_plan` ya ve el proxy si existe.
7. **Audio**: si el plan trae `audio_pro` y `audio_pro.activo(plan)`, el audio sale de `audio_pro.render` (M); si no,
   el clásico (idéntico).
8. **Retrocompatible**: un plan sin estas claves da las mismas claves de caché y el mismo MP4 que antes
   (comprobado byte por byte el 9-nov-2026).

