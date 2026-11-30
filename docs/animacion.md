# Motor de animación de escenas (`app/static/anim` + `videostudio/animacion`)

**Fecha:** 30-sep-2026. Un solo runtime en JavaScript (ES modules, sin dependencias salvo `vendor/planck.mjs`)
dibuja las escenas en la **vista previa del editor** y en el **render final** (navegador headless → secuencia PNG
con alfa → overlay del motor). Es determinista: el mismo `t` da siempre los mismos píxeles (sin `Math.random`,
todo azar sale de `core/azar.js` con semilla; la física corre a paso fijo desde t=0).

## 1. Estructura

| Ruta | Qué es |
|---|---|
| `videostudio/app/static/anim/core/motor.js` | `cargarEscena(json, opciones)` → `Escena` (`estado(t)`, `dibujar(ctx, t)`) |
| `core/ease.js`, `core/azar.js`, `core/ruta.js` | curvas, azar con semilla + ruido, rutas SVG (parser propio, sin DOM) |
| `core/comportamientos.js`, `core/fisica.js` | comportamientos tipo juego y física 2D (planck.js, paso fijo con historial) |
| `core/recursos.js` | cargador de imágenes/fuentes/JSON para el navegador |
| `actores/<tipo>.js` | un módulo por tipo de actor (carga dinámica por nombre) |
| `vendor/planck.mjs` | planck.js 1.5.0 (MIT, port de Box2D) |
| `demo.html` | página de prueba con los presets y controles (`http://127.0.0.1:<puerto>/anim/demo.html`) |
| `render.html` | página que usa `videostudio/animacion/render.py` para sacar cuadros |
| `videostudio/animacion/` | `escena.py` (validar/normalizar), `presets.py`, `firma.py`, `render.py`, `api.py` (router FastAPI) |

## 2. La escena (`deveyes/escena@1`)

Es una capa del plan: un overlay con la clave `escena` (en vez de `texto`/`imagen`/`resplandor`). Ocupa todo el
cuadro (W×H del proyecto, fondo transparente) desde `t_in` hasta `t_out`. `escena` es un objeto o la ruta a un
`.escena.json`. Los tiempos **dentro** de la escena son segundos desde `t_in` (0 = aparece la capa).

```jsonc
{
  "formato": "deveyes/escena@1",
  "ancho": 1920, "alto": 1080,           // espacio de coordenadas (px); el motor lo escala al tamaño del plan
  "semilla": 7,                          // todo el azar (wiggle, partículas, confeti) sale de aquí
  "fondo": null,                         // null = transparente; o "#101018"
  "recursos": { "logo": "C:/…/logo.png" },   // alias → ruta local (o URL); los actores usan el alias
  "ritmo": { "bpm": 120, "primer_beat": 0.05, "desfase": 0 },   // o { "beats": [0.5, 1.0, …] } (s de la escena)
  "fisica": { "gravedad": 2400, "suelo": 1000, "paredes": true, "hz": 120 },
  "camara": { "x": 960, "y": 540, "zoom": 1, "rot": 0, "keyframes": [], "comportamientos": [] },
  "actores": [ actor, … ]                // se dibujan por "z" y luego en orden de la lista
}
```

Cuando el motor la compone, rellena `ritmo` con la rejilla de beats del plan (`efectos.integracion.rejilla_beats`,
ya en segundos de la escena) si la escena no trae una propia.

### 2.1 Actor

```jsonc
{
  "id": "logo", "tipo": "imagen",        // tipo = nombre del módulo actores/<tipo>.js
  "params": { "src": "logo", "ancho": 600 },   // lo que recibe cargar(params, recursos)
  "x": 960, "y": 300,                    // posición del PIVOTE en px de la escena
  "escala": 1, "escala_x": 1, "escala_y": 1, "rot": 0,   // rot en grados, horario
  "opacidad": 1, "pivote": [0.5, 0.5],   // pivote relativo a limites() (0,0 = esquina sup. izq.)
  "z": 0, "padre": null,                 // padre = id de un actor "grupo": hereda su transformación
  "t_in": 0, "t_out": null,              // ventana de vida (s de la escena); fuera no se dibuja
  "keyframes": [ { "t": 0, "y": -200, "ease": "salida" }, { "t": 0.6, "y": 300 } ],
  "comportamientos": [ { "tipo": "flotar", "amplitud": 12 } ]
}
```

Keyframes: `t` en segundos **de la escena**; cada propiedad (`x, y, escala, escala_x, escala_y, rot, opacidad`) se
interpola solo entre los keyframes que la definen, con el `ease` del keyframe de origen (misma regla que
`engine.plan.interpolar`). Curvas: `lineal, entrada, salida, suave, mantener` (las del motor) + `entrada_salida,
cubica_salida, atras, atras_entrada, elastico, rebote, expo_salida, seno`.

Orden de evaluación por cuadro: base → keyframes → comportamientos en el orden de la lista (cada uno recibe la
transformación que dejó el anterior) → padre → cámara.

## 3. CONTRATO DE ACTORES (para quien escriba `actores/<tipo>.js`)

Cada tipo es un **módulo ES** en `videostudio/app/static/anim/actores/<tipo>.js` que exporta:

```js
export const tipo = "rig2d";                 // igual al nombre del archivo
export const usa3d = false;                  // true → el runtime le pasa un contexto WebGL (ver abajo)

// Se llama UNA vez al cargar la escena (en paralelo con los demás actores). Devuelve "datos" (lo que quieras:
// imágenes decodificadas, mallas, huesos...). No dibujes aquí. No uses Math.random: usa recursos.azar(n).
export async function cargar(params, recursos) { return { img: await recursos.imagen(params.src) }; }

// Recuadro natural del actor en SU espacio local, antes de escala/rotación: {x, y, w, h}. Opcional
// (defecto {x:0,y:0,w:0,h:0}). El pivote se mide sobre este recuadro. La física lo usa como caja de colisión.
export function limites(t, estado) { return { x: 0, y: 0, w: estado.datos.img.width, h: estado.datos.img.height }; }

// Opcional: pivote propuesto por el actor ([px, py] relativo a limites()) si la escena NO trae "pivote"
// (p. ej. un rig propone los pies). Se llama una vez, después de cargar().
export function pivoteDefecto(datos, params) { return [0.5, 1.0]; }

// Dibuja el actor en el instante t (s de la escena). El ctx YA viene transformado: posición, rotación, escala,
// pivote, opacidad (globalAlpha), padre y cámara. Dibuja en coordenadas locales del recuadro de limites().
// Debe ser PURA respecto de t: mismo t → mismos trazos (puede memoizar, no acumular estado entre llamadas).
export function dibujar(ctx, t, estado) { ctx.drawImage(estado.datos.img, 0, 0); }
```

`estado` (lo arma el runtime en cada llamada):

| Campo | Contenido |
|---|---|
| `datos` | lo que devolvió `cargar` |
| `params` | los `params` del actor (ya con los valores por defecto que no son del actor) |
| `actor` | el JSON completo del actor (id, keyframes...) |
| `t_local` | `t - actor.t_in` |
| `tf` | transformación final en el mundo `{x, y, sx, sy, rot, opacidad}` (rot en grados) |
| `escena` | `{ancho, alto, semilla, ritmo, beats(a, b, cada), ultimoBeat(t, cada), impactos(id, t), transformDe(id, t)}`. `beats` = beats en [a, b); `impactos` = contactos físicos `[[t, fuerza]]`; `transformDe(id, t)` = transformación en el mundo de OTRO actor `{x, y, sx, sy, rot, op, visible, matriz, caja}` (para IK, mirar, seguir) |
| `azar(n)` | generador con semilla estable por actor (`azar(0)` ≠ `azar(1)`); devuelve `() => [0,1)` |
| `ruido(x, canal)` | ruido 1D suave con semilla, en [-1, 1] |
| `mundo(ctx)` | pone `ctx` en coordenadas de ESCENA (cámara incluida, sin la transformación del actor): para partículas que ya salieron del emisor |
| `transformEn(t2)` | transformación en el mundo del mismo actor en otro instante (p. ej. dónde estaba el emisor) |
| `gl` | solo si `usa3d`: `{canvas, gl}` WebGL2 (o WebGL1) del tamaño del lienzo de salida, compartido entre actores 3D, con `preserveDrawingBuffer`. El actor dibuja ahí (limpiándolo antes) y lo compone con `ctx.drawImage(estado.gl.canvas, …)`. Para dibujar en pantalla completa usa `estado.mundo(ctx)` o `ctx.setTransform(1,0,0,1,0,0)` |
| `escala_salida` | px del lienzo por px de escena (0.5 en vista previa a mitad) |

`recursos` (en `cargar`): `url(src)` → URL servible · `imagen(src)` → `Promise<HTMLImageElement|ImageBitmap>` ·
`texto(src)` / `json(src)` / `binario(src)` (ArrayBuffer, para .glb) · `fuente(familia, url?)` (espera a que la
fuente esté lista) · `azar(n)` · `gl()` → mismo objeto que `estado.gl` · `entorno` = `"navegador"` o `"node"`
(en Node, en las pruebas, `imagen()` devuelve `{width, height}` falsos y no hay DOM).

Reglas: nada de `Date.now()`, `performance.now()`, `Math.random()` ni estado mutable entre cuadros que cambie el
dibujo (el editor salta a cualquier t, hacia adelante o hacia atrás). Si tu actor necesita simular, simula desde
`t_in` a paso fijo y memoiza. Un error en `cargar` no tumba la escena: el actor se marca con error y se dibuja un
recuadro rojo punteado.

Actores incluidos: `imagen` (y `sprite`, alias con hoja de sprites), `texto`, `forma`, `grupo`, `particulas`,
`firma`. Los de rigging (`rig2d`, `modelo3d`) los escribe otro módulo con este mismo contrato.

## 4. Actores incluidos (params)

- **imagen / sprite**: `src`, `ancho` o `alto` (conserva proporción), `pixelado` (sin suavizado, para pixel art),
  `hoja: {columnas, filas, cuadros, fps, bucle=true, inicio=0}`, `espejo`.
- **texto**: `texto` (admite `\n`), `fuente` ("Segoe UI Black"), `tamano` (120), `color`, `borde`, `borde_color`,
  `sombra` (true), `alineacion`, `peso`, `interletra`.
- **forma**: `forma` = `rect | circulo | estrella | linea | trazo`; `ancho, alto, radio, esquinas, puntas,
  radio_interior, x2, y2` (línea), `d` (trazo SVG); `relleno`, `borde`, `grosor`, `progreso` (0-1: dibujo parcial
  del contorno; con `dibujar: {desde, dur, ease}` se anima).
- **grupo**: sin dibujo propio; los actores con `padre: <id>` heredan su transformación.
- **particulas**: `preset` = `chispas | confeti | humo | monedas | estrellas`; `tasa` (por s, continuo),
  `rafagas: [{t, n}]`, `disparos: {al_beat, cada, n, desde, hasta}`, `vida`, `velocidad`, `angulo`,
  `dispersion`, `gravedad`, `suelo` (y en px de escena, rebote), `rebote`, `colores`, `tamano`, `sprite`,
  `max` (tope), `al_impacto: <id>` (ráfaga en cada impacto físico de ese actor), `hoja: {columnas, fps}` (sprite animado). Cada partícula se calcula en forma cerrada desde su nacimiento (sin estado).
- **firma**: `trazos` (lo que devuelve `videostudio/animacion/firma.py`: `{ancho, alto, trazos: [[[x, y, grosor],
  …], …]}`, o su alias en recursos), o `svg: ["M…", …]`; `ancho` (px en la escena), `color` ("#101828"),
  `grosor` (multiplica), `inicio`, `dur`, `pausa` (entre trazos), `velocidad_variable` (true: frena en curvas),
  `brillo` (punta luminosa), `color_brillo`.

## 5. Comportamientos (apilables, parametrizables)

Todos aceptan `desde`/`hasta` (s de la escena) y `peso` (0-1, mezcla con lo anterior).

| `tipo` | Parámetros (defecto) | Qué hace |
|---|---|---|
| `fisica` | `cuerpo` (dinamico/estatico/cinematico), `forma` (caja/circulo), `densidad` 1, `rebote` 0.4, `friccion` 0.3, `vel` [vx, vy] px/s, `giro` °/s, `fijo_rot` false, `escala_caja` 1 | cuerpo en el mundo planck: gravedad, suelo, paredes y colisiones entre actores. Nace en `t_in` con la pose que dan sus keyframes |
| `flotar` | `amplitud` 12, `periodo` 2.4, `giro` 0 | sube y baja suave (seno) |
| `oscilar` | `prop` (x/y/rot/escala), `amplitud`, `periodo`, `fase` | seno sobre cualquier propiedad |
| `wiggle` | `amplitud` 10, `frecuencia` 2, `rot` 0, `escala` 0 | ruido con semilla en x/y/rot/escala |
| `ruta` | `d` (SVG) o `puntos` [[x,y]…] (Catmull-Rom), `dur`, `inicio`, `ease`, `orientar` false, `bucle`, `relativo` | recorre la curva, opcionalmente orientado a la tangente |
| `orbita` | `centro` [x,y] o `objetivo`, `radio` 200, `radio_y`, `periodo` 3, `fase`, `sentido` 1, `orientar` | gira alrededor |
| `mirar` | `objetivo`, `desfase` 0 | rota hacia otro actor |
| `seguir` | `objetivo`, `retardo` 0.25, `offset` [0,0], `suavizado` 0 | va detrás de otro actor (posición del objetivo en t − retardo) |
| `resorte` | `props` ["x","y"], `rigidez` 170, `amortiguacion` 12 | los cambios de keyframe llegan con rebote de resorte |
| `aparecer` | `en` (t_in), `dur` 0.45, `modo` pop/rebote/elastico/caer/deslizar, `desde_escala` 0 | entrada con rebote |
| `desaparecer` | `en`, `dur` 0.3, `modo` pop/fundido/encoger | salida |
| `squash` | `fuerza` 0.25, `al_beat` / `en` [t…], `dur` 0.35 | squash & stretch (también reacciona al tocar suelo si hay `fisica`) |
| `disparador` | `al_beat` true, `cada` 1, `en` [t…], `accion` saltar/girar/pulso/sacudir/parpadeo, `altura`, `grados`, `dur` | reacción a beats o tiempos |
| `llegar` | `en`, `dur` 0.8, `x`, `y`, `rot`, `escala`, `ease` atras | mezcla lo que haya (incluida la física) hacia un destino |
| `pulso` | `escala` 0.08, `al_beat` true, `cada` 1 | late con la música |
| `parpadeo` | `frecuencia` 8, `min` 0 | titila |

Cámara (`escena.camara.comportamientos`): `seguir` (`objetivo`, `suavizado`, `offset`), `shake` (`impactos: <id>` = sacude con cada impacto físico de ese actor, `fuerza` 18,
`frecuencia` 20, `caida` 6, `en`/`al_beat`), `zoom` (`de`, `a`, `desde`, `dur`, `ease`), `pulso` (zoom al beat).

## 6. Render y composición

`python -m videostudio.animacion render escena.json --out carpeta|x.mov|x.webm|x.mp4|cuadro.png [--escala 0.5]
[--fps 30] [--dur 4] [--desde 0] [--trabajadores N]`.

- `videostudio/animacion/render.py` levanta un servidor HTTP local efímero (127.0.0.1, puerto libre; sirve `anim/`, la
  configuración y los recursos por `/r?ruta=`) y lanza Edge/Chrome headless (`DEVEYES_NAVEGADOR` fuerza uno; también sirve el
  Chromium de `ms-playwright`) con `anim/render.html`, que dibuja cada cuadro en un `OffscreenCanvas` y lo sube como PNG
  con alfa. No necesita paquetes de Python extra (ni playwright ni websockets).
- `.mov` = ProRes 4444 (`yuva444p10le`), `.webm` = VP9 con alfa (`yuva420p`), `.png` = un cuadro en `--desde`.
- Varios `trabajadores` = varios navegadores, cada uno con un tramo de cuadros. Como el runtime es determinista, el
  resultado es idéntico píxel a píxel (probado).
- **Motor**: un overlay `{"escena": {...} | "x.escena.json", "t_in", "t_out", "pista"}` se valida al cargar el plan
  (errores con sugerencia, p. ej. `el actor 'particula' no existe (¿quisiste decir 'particulas'?)`). Recibe en `ritmo` la
  rejilla de beats del plan (en segundos de la escena) y `png_overlay` lo renderiza a
  `<caché>/png/<hash>_escena/f_%05d.png`: cuadro completo W×H del plan, o a la mitad con `--preview`. La pasada final lo
  lee como cualquier secuencia. La clave incluye la escena, la fecha y el tamaño de sus recursos, fps, duración, tamaño y
  el hash del código JS del runtime (`escena.version_runtime()`, que abarca `core/`, `actores/` y `vendor/`). Sin
  navegador, el render falla con un `RenderError` claro.
- Cambios aditivos en el motor: `schema/plan.schema.json` (`overlay.escena`), `engine/plan.py` (tipo `escena`, `anim` por
  defecto `ninguna`, `completar_ritmo`), `engine/texto.py` (`png_overlay` → `animacion.render.secuencia_overlay`) y
  `engine/render.py` (en vista previa, la escena se dibuja al tamaño reducido). Un plan sin escenas no cambia en nada.

### Velocidad medida (i5-12450H + RTX 3050, Edge headless, 1920×1080 con alfa)

| Caso | Cuadros/s |
|---|---|
| 5 s (150 cuadros), 1 navegador, incluido ~1 s de arranque | 23-30 (confeti 24.9, monedas 26.3, texto con física 22.7, logo 30.3) |
| 20 s (600 cuadros) de monedas: 1 / 2 / 3 navegadores | 26.5 / **43.5** / 46.8 |
| Demo de 20 s: 6 escenas (762 cuadros) dentro del motor | 24 (31.8 s en la etapa de overlays) |
| Escena de rigging (2 rig2d + 2 modelos 3D con three.js), 1280×720 | 26 |
| Dibujo en vivo en el editor o la demo (canvas, sin codificar PNG) | 1-4 ms por cuadro |

Por defecto usa 1 navegador con menos de 240 cuadros, 2 hasta 600 y 3 a partir de ahí. El cuello de botella es la
codificación PNG.

## 7. Presets de un clic (`videostudio/animacion/presets.py`)

`crear(nombre, **params)` devuelve una escena editable. Todos aceptan `ancho`, `alto`, `dur` y `semilla`.

| Preset | Qué hace | Parámetros propios |
|---|---|---|
| `logo_cae` | El logo cae con física, rebota con squash, suelta chispas y sacude la cámara en cada impacto; al final se endereza | `logo` (ruta), `ancho_logo` 720, `suelo`, `rebote` 0.55, `chispas` |
| `monedas_beat` | Dos "cofres" lanzan ráfagas de monedas pixel art en cada beat (rebotan en el suelo); destellos cada 2 beats y pulso de cámara | `sprite` + `hoja {columnas, fps}` (moneda animada), `cada`, `n`, `suelo`, `bpm`/`ritmo` (si falta, se usa el del plan) |
| `personaje_ruta` | Un sprite (hoja animada) salta de plataforma en plataforma por una ruta de curvas; squash y polvo al aterrizar | `sprite`, `hoja`, `alto_personaje`, `pivote`, `saltos`, `altura` |
| `firma_animada` | La firma se dibuja trazo a trazo con brillo; luego aparecen un subrayado y destellos | `trazos` (de firma.py, o la ruta a su JSON), `svg`, `ancho_firma`, `color`, `brillo`, `subrayado` |
| `texto_fisica` | Las letras caen con física (chocan entre sí y con el suelo) y después se arman en su lugar con rebote | `texto`, `tamano`, `color`, `armar` (s), `suelo`, `y` |
| `confeti_victoria` | Dos cañones y una lluvia de confeti; el título aparece con pop, late y flota | `texto`, `tamano`, `color`, `y` |

CLI: `python -m videostudio.animacion presets` · `python -m videostudio.animacion preset logo_cae --out e.json --param logo=C:/logo.png --param dur=4`.

## 8. Firmas (`videostudio/animacion/firma.py`)

- `desde_imagen(ruta|bytes|PIL)` hace estos pasos:
  1. Normaliza el fondo con un cierre morfológico (quita las sombras de una foto).
  2. Binariza con Otsu y limpia las motas.
  3. Saca el esqueleto con scikit-image o, si no está instalado, con Zhang-Suen propio.
  4. Arma el grafo de extremos y cruces y poda las espuelas.
  5. Une tramos por continuidad de dirección, como iría la pluma.
  6. Ordena de izquierda a derecha: entre los próximos candidatos elige el más cercano a la pluma.
  7. Suaviza y simplifica con RDP.

  Cada punto es `[x, y, grosor]`, con grosor = 2 × la distancia al borde. Tarda ~0.5 s con una foto de 1840 px.
- `desde_texto(texto, fuente=None)` rasteriza con una fuente manuscrita del sistema (Segoe Script, Ink Free, Lucida
  Handwriting...) y sigue el mismo proceso. `desde_svg(svg)` extrae `path`, `polyline` y `line` para `params.svg`.
- `firma_de_prueba(salida)` genera una "foto" de firma (tinta azul, papel con sombra, giro y ruido). `vista_previa(d, png)`
  dibuja los trazos numerados en su orden.
- El actor `firma` reparte el tiempo por "costo" (largo × (1 + curvatura)): frena en las curvas, hace pausas de pluma entre
  trazos y dibuja una punta luminosa con chispitas deterministas. No se usa potrace: el esqueleto da el recorrido de la
  pluma, que es lo que se anima, y potrace daría contornos.
- CLI: `python -m videostudio.animacion firma foto.jpg --out firma.json --vista control.png` o `--texto "Carlos M."`.

## 9. API (`videostudio/animacion/api.py`, montada en `app/server.py`)

| Ruta | Para qué |
|---|---|
| `GET /api/anim/tipos` | Actores, comportamientos, comportamientos de cámara, formato y si hay navegador para renderizar |
| `GET /api/anim/presets` | `[{id, nombre, descripcion}]` |
| `POST /api/anim/preset` | `{preset, params}` → `{escena}` |
| `POST /api/anim/validar` | `{escena}` → `{errores}` |
| `POST /api/anim/cuadro` | `{escena, t, escala=0.5, base_dir?}` → PNG del cuadro exacto (render headless, ~1.3 s; se cachea por hash) |
| `POST /api/anim/render` | `{escena, formato: mov/webm/mp4/png, fps, dur, escala, salida?}` → `{id, archivo}`, en segundo plano (por defecto en `salidas/anim/`) |
| `GET /api/anim/render/{id}` | `{estado: trabajando/listo/error, pct, info, archivo, error}` |
| `POST /api/anim/firma` | multipart `archivo` (imagen o SVG) o `texto` (+ `fuente`, `ancho`, `color`) → `{firma: resumen, actor}` (actor `firma` listo para insertar) |
| `GET /api/anim/recurso?ruta=` | Sirve imágenes, JSON, fuentes, modelos y videos locales al runtime del navegador |

`/anim/demo.html` (la sirve la app) tiene:
- presets de un clic;
- reproducción, línea de tiempo y velocidad;
- fondo: tablero, oscuro o un video local;
- cajas de los actores;
- firma desde texto o desde un archivo;
- el JSON editable;
- "Cuadro exacto", que compara el dibujo en vivo con el render del servidor.

Acepta en la URL `?preset=&t=&fondo=&cajas=1&play=1`.

## 10. Integración con el editor (HECHA el 30-sep-2026; detalle en `editor.md` §2.1)

Quedó en `app/static/editor_anim.js` (módulo nuevo que carga `editor.js`), con ganchos en `editor.js`, `editor_insp.js`
y `editor_player.js`; servidor en `editor/texto_vivo.py`, `editor/modelo.py` y `editor/operaciones.py` (id `escena`).
Lo que sigue es el contrato original, cumplido; las diferencias:
- `texto_vivo` devuelve la escena con las rutas ya absolutas (y lee la ruta `.escena.json`); `render_overlay` rechaza
  escenas (`TextoError`).
- Un solo `<canvas id="visor-escenas">` para todas las escenas (orden por capa), dibujado en pausa, scrub y reproducción.
- El inspector edita la escena completa con `lista_props {escena}` (no por ruta `escena.actores[k]`).
- La etiqueta es `✨ <nombre> (N actores)`; la línea de tiempo quita el emoji y usa el ícono `--ico-clip` de escena.

API del runtime para el visor:
- `import { cargarEscena } from "/anim/core/motor.js"`.
- `esc.dibujar(ctx, t)`: t en segundos de la escena (t_editor − t_in); se escala sola al tamaño del canvas.
- `esc.estado(t)`: cajas para la selección y las asas.
- `esc.tocar(x, y, t)`: actor bajo el cursor, en px de escena.
- `esc.transformDe(id, t)`.

Cambios necesarios:

1. `editor/texto_vivo.py` (`activos` y `todos`): **saltar los overlays con `"escena"`**. Hoy llamarían a `png_overlay`, que
   renderiza la secuencia completa en el navegador headless, y después `_tam()` falla con el patrón `f_%05d.png`. Deben
   devolver `{"i", "tipo": "escena", "escena": o["escena"], "t_in", "t_out", "pista"}`.
2. `editor/modelo.py`: en `vista()`, usar `("texto", "imagen", "resplandor", "escena")` para `tipo`. En `etiqueta_overlay`,
   devolver `"✨ Escena (N actores)"` para `escena`.
3. `editor_player.js`:
   - Por cada escena activa, un `<canvas>` encima del video (del tamaño del cuadro, `pointer-events: none`).
   - Cargarla con `cargarEscena(json)` y cachearla por `JSON.stringify`.
   - En cada cuadro de reproducción y al hacer scrub: `esc.dibujar(ctx, t - t_in)` si `t_in ≤ t < t_out`; si no, `clearRect`.
   - Si la escena no trae `ritmo`, pasarle `ritmo: {beats: vista.beats.map(b => b - t_in)}`, igual que hace el motor.
4. `editor.js`:
   - Pestaña **Animación** en el panel izquierdo con los presets (`GET /api/anim/presets`).
   - Al hacer clic: `POST /api/anim/preset {preset, params: {ancho: W, alto: H, dur: 4}}` y después la operación que ya
     existe, `{"op": "lista_nuevo", "lista": "overlays", "item": {"escena": escena, "t_in": cabezal, "t_out": cabezal + 4, "pista": N}}`.
   - Botón "Firma…": `POST /api/anim/firma` y usar `actor.params.trazos` como `params.trazos` del preset `firma_animada`.
5. Inspector de una escena:
   - lista de actores (id y tipo);
   - posición, escala, rotación y opacidad, con `lista_props` sobre `escena.actores[k]`;
   - activar o desactivar comportamientos (`activo: false`);
   - semilla;
   - "Abrir en el editor JSON".

   En el visor, seleccionar con `esc.tocar()` y dibujar las cajas con `esc.estado(t)`.
6. Línea de tiempo: dibujar las escenas en las filas V2+ igual que los textos (con la etiqueta del punto 2) y permitir
   recortarlas y moverlas con las operaciones `lista_*` que ya existen.

## 11. Pruebas

`python -m unittest videostudio.animacion.tests.test_animacion` corre 13 pruebas:
- validación con sugerencias, presets, clave de caché y rutas relativas;
- **determinismo** del runtime en Node para 5 presets: el mismo t da las mismas llamadas de dibujo, hacia adelante, hacia
  atrás y en otro proceso; la semilla cambia el azar;
- **física**: cae, rebota, reposa en el suelo y una caja queda encima de otra;
- beats, órbita, mirar, grupos y ruta orientada;
- firma: imagen → trazos ordenados, texto, SVG y esqueleto de respaldo;
- render: **mismos píxeles** con 1 y 3 navegadores en otro orden, y `.mov` ProRes 4444 con alfa;
- el overlay `escena` dentro del motor: rejilla de beats, secuencia cacheada y error con sugerencia.

El arnés de Node es `videostudio/animacion/tests/runtime_node.mjs`.

Demo: `salidas/demo_animacion.mp4` (20 s de gameplay real con música; los 6 presets con sprites del juego y el logo).
Capturas: `salidas/capturas_animacion/`.
