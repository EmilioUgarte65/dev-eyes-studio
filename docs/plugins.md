# Plugins de efectos y transiciones (`videostudio/plugins`)

Efectos, transiciones y overlays **de usuario** que se guardan como **código** y se usan para siempre sin IA.
Se crean con IA ("transición donde la imagen se rompe como vidrio"), a mano (modo Avanzado), o se importan
(.defx, gl-transitions). Cada versión es inmutable: un plan que guardó `id@versión` se ve igual siempre.

- Código: `videostudio/plugins/` (manifest, sandbox, params, motores, motor_js, biblioteca, integracion, prueba, ia,
  importar_gl, api). Pruebas: `videostudio/plugins/tests/test_plugins.py`.
- Biblioteca incluida: `assets/plugins/` (30 transiciones de gl-transitions + 4 ejemplos `de.*`, uno por motor).
- Interfaz: `app/static/plugins_panel.js` (biblioteca, Crear con IA y editor de código) y la página
  independiente `/plugins.html` (pestañas Efectos · Código · Mi estilo).
- CLI: `python -m videostudio.plugins listar | importar-gl [RUTA] | exportar REF SALIDA | importar X.defx | probar REF | crear "..." [--guardar]`.

## 1. Formato `defx/1`

Una carpeta por versión: `<biblioteca>/<id>/<versión>/`

```
manifest.json
shader.glsl | filtro.txt | codigo.js     (según el motor; "codigo" en el manifest puede nombrarlo)
preview.mp4, miniatura.png               (los genera la prueba automática al instalar)
```

```jsonc
{
  "formato": "defx/1",
  "id": "usr.vidrio",                 // minúsculas, con un punto: gl.* (gl-transitions), de.* (app), usr.* (usuario), emp.* (empresa)
  "version": "1.0.0",                 // x.y.z; una versión instalada no cambia nunca
  "nombre": "Vidrio roto", "categoria": "Deformación",
  "tipo": "transicion",               // efecto | transicion | texto | generador
  "motor": "glsl",                    // glsl | ffmpeg | js   (efecto: los 3; transición: glsl, ffmpeg; texto/generador: js, glsl)
  "descripcion": "La imagen se rompe como vidrio y los pedazos caen.",
  "autor": "IA (Claude)", "licencia": "propia",
  "duracion_sugerida": 0.6,           // transiciones (s)
  "orden": 45,                        // opcional: posición en la fase post (30 color, 40 luz, 50 capas, 60 textura)
  "parametros": [
    {"id": "fuerza", "nombre": "Fuerza", "tipo": "num", "min": 0, "max": 1, "defecto": 0.5, "animable": true}
  ],
  "origen": "…atribución si viene de otro proyecto…",
  "creado_con_ia": {"pedido", "modelo", "tokens", "tokens_total", "costo_usd", "intentos", "fecha"},
  "sha256": "huella (manifest + código); va en la clave de caché"
}
```

Tipos de parámetro: `num`, `int`, `bool`, `color` (#RRGGBB), `enum` (+`opciones`), `str` (solo JS), `vec2|3|4`
(solo GLSL). `desde`, `hasta`, `t`, `al_beat`, `cada`, `efecto`, `tipo`, `dur`, `id` están reservados. El inspector
genera los controles solo a partir de `parametros` (`DEVEYES.plugins.controles`).

## 2. Motores

| Motor | Código | Render final | Visor del editor |
|---|---|---|---|
| **ffmpeg** (efecto) | cadena de filtros con `{variables}` | la misma cadena en la fase *post* de la toma | "Render real" (servidor) |
| **ffmpeg** (transición) | expresión de `xfade` custom (`A`, `B`, `P`, `X`, `Y`, `W`, `H`) | `xfade=transition=custom:expr=…` | "Render real" |
| **glsl** (transición) | formato **gl-transitions**: `vec4 transition(vec2 uv)` con `getFromColor`, `getToColor`, `progress`, `ratio`; parámetros = `uniform float x; // = 1.0` | ffmpeg **libplacebo** (Vulkan) | **WebGL** con el mismo código |
| **glsl** (efecto) | `vec4 efecto(vec2 uv)` con `getColor`, `tiempo`, `progress`, `golpe`, `resolucion`, `ratio` | libplacebo en la fase *post* | WebGL |
| **js** | `function dibujar(ctx, t, p, info)` en un canvas 2D transparente; `info = {W,H,fps,dur,progreso,golpe,cuadro,escala}` | navegador headless (el del motor de animación) → capa `.mov` con alfa encima de la toma | Worker en vivo |

Variables de las plantillas ffmpeg: cada parámetro `{p}` (expresión en `t` si está animado), `{p_T}` (en `T`, para
`geq`), `{p_r}/{p_g}/{p_b}` para colores, `{golpe}`/`{golpe_T}` (1 en cada golpe y decae), `{progreso}` (0→1 en la
ventana), `{W}`, `{H}`, `{S}` (escala a 1920), `{fps}`, `{dur}`, `{desde}`, `{hasta}`. Etiquetas internas `[a]` se
prefijan solas. Si el efecto tiene ventana (`desde`/`hasta`), se aplica con `split` + `overlay=enable`.

### 2.1 Motor GLSL elegido: **libplacebo de ffmpeg** (con el MISMO shader en WebGL para el visor)

- El ffmpeg de la app (gyan.dev 8.1 full) trae `libplacebo` y Vulkan; en esta laptop usa la RTX 3050
  (arranque ~2.5 s por instancia; 1080p a >100 fps). No hace falta navegador ni copiar cuadros.
- El shader del plugin se envuelve en un *user shader* de libplacebo (`//!HOOK MAIN`) generado en
  `motores.glsl_libplacebo_*`: los `uniform` pasan a variables asignadas en `hook()` (constantes o expresiones de
  keyframes/beat en función del tiempo), el tiempo sale del contador `frame` del filtro y `uv` se voltea para que el
  origen sea abajo-izquierda como en gl-transitions/WebGL. El texto va a `<caché>/plugins/shaders/<hash>.glsl`
  (**caché por hash**: mismo shader y valores → mismo archivo → misma clave de toma).
- **Transiciones**: la cola de A y la cabeza de B se apilan (`vstack`) y el shader devuelve la mezcla en la mitad de
  arriba; ese tramo reemplaza la cabeza de B (`overlay` sobre B, que conserva su base de tiempo) y un
  `xfade=transition=custom:expr='B'` hace la unión, así duración, offset y base de tiempo son idénticos a un xfade
  normal (`motores.filtro_union_glsl`).
- **Sin Vulkan** (otra PC): las transiciones GLSL se hacen como `fade` y los efectos GLSL se omiten con un aviso
  (`libplacebo_disponible()`); los motores ffmpeg y JS funcionan igual. Alternativa documentada si hiciera falta:
  render WebGL en el headless del motor de animación (más lento: copia cuadro a cuadro).
- Visor: `GET /api/plugins/{ref}/shader_webgl` devuelve el mismo código envuelto para WebGL1 (texturas `de_from`,
  `de_to`/`de_src`, subidas con `UNPACK_FLIP_Y`), que `DEVEYES.plugins.visorGL(canvas)` dibuja en vivo.

## 3. Uso en el plan

```jsonc
// efecto (toma, grupo o raíz; mismos desde/hasta/t/al_beat/cada que el catálogo)
{"efecto": "usr.gameboy@1.0.0", "fuerza": 0.8, "desde": 1, "hasta": 3}
// parámetros animables: keyframes (s desde el inicio del efecto, valor, ease lineal|suave|entrada|salida) o al beat
{"efecto": "de.pulso_color", "saturacion": {"kf": [[0, 0.2], [1.5, 2.0, "suave"]]}, "brillo": {"al_beat": true, "base": 0, "pico": 0.2, "caida": 8, "cada": 1}}
// transición: el tipo es la referencia; parámetros con ?k=v (valores JSON)
"transicion": {"tipo": "gl.circulo@1.0.0?opening=false&smoothness=0.1", "dur": 0.6}
```

- **Versionado**: `id` sin versión = la más nueva instalada. Al ACEPTAR/guardar un plan hay que fijarla:
  `videostudio.plugins.fijar_versiones(plan_crudo)` reescribe `usr.x` → `usr.x@1.2.0` (efectos y transiciones).
  `refs_en_plan(plan)` lista los plugins que usa un plan (para exportarlos con el proyecto).
- El schema (`efectos/esquema.py`) acepta nombres con patrón de plugin (`id.con.punto(@x.y.z)`); los parámetros
  los valida el plugin al compilar la toma (mensaje con sugerencia: `no tiene el parámetro 'fuersa' (¿quisiste decir…?)`).
- Caché: la clave de la toma incluye el filtro (con la ruta del shader por hash) y `["plugin", ref, huella]`; la de
  la unión incluye `defx:id@ver#huella?params` o la expresión xfade.
- Exportación a Premiere: la unión y las tomas ya salen horneadas (igual que las transiciones del catálogo).

## 4. Bibliotecas y perfiles

| Biblioteca | Dónde | Quién |
|---|---|---|
| personal | `<carpeta del perfil>\plugins` = `%APPDATA%\DevEyesStudio\perfiles\principal\plugins` (hoy) | cada perfil |
| empresa | carpeta compartida: `%APPDATA%\DevEyesStudio\plugins.json` → `{"empresa": "\\\\servidor\\Videos\\plugins"}` (o `DEVEYES_PLUGINS_EMPRESA`); `POST /api/plugins/config` | todos los perfiles |
| incluida | `assets\plugins` (solo lectura para el usuario) | todos |

Rutas por perfil: **nunca** fijas; salen de `videostudio.perfiles.carpeta_perfil()` (`perfil_actual()` →
`{id, carpeta}`; hoy siempre "principal"; migra sola `estilo.json`/`plugins\` si estaban en la raíz de
`%APPDATA%\DevEyesStudio`). El agente de perfiles solo tiene que cambiar `perfiles.id_actual()`.
Borradores de IA: `<perfil>\plugins_borradores\`; registro de tokens: `<perfil>\plugins_ia.jsonl`.
Variables para pruebas: `DEVEYES_PLUGINS_PERSONAL`, `DEVEYES_PLUGINS_EMPRESA`, `DEVEYES_PLUGINS_CONFIG`, `DEVEYES_PERFILES_DIR`,
`DEVEYES_PERFIL`, `DEVEYES_PLUGINS_BORRADORES`.

**.defx**: zip con `<id>/<versión>/…` (uno o varios plugins). `exportar(ref, salida)`, `importar(ruta, origen)`;
al importar se revisan las rutas del zip (sin `..`, absolutas ni `:`), tamaño (30 MB), manifest, sandbox y se
hace la prueba de 1 s.

## 5. Seguridad (sandbox)

- **ffmpeg**: lista blanca de filtros (`sandbox.FILTROS_PERMITIDOS`: color, desenfoques, distorsión, mezcla…);
  prohibidos `movie`, `amovie`, `sendcmd`, `zmq`, `frei0r`, `ladspa`, `subtitles`, `drawtext`, `lut3d`,
  `libplacebo`, `concat`, protocolos (`http`, `file:`…), rutas y variables de entorno; opciones con
  `file|path|font|shader|script…`; etiquetas solo internas (`[a]`, nunca `[0:v]`); sin saltos de línea. Se valida la
  plantilla y otra vez ya expandida. Las transiciones ffmpeg son solo una expresión (sin comillas, `[`, `;`).
- **GLSL**: sin acceso a archivos ni red por naturaleza; se rechazan `#include`, `#extension`, `#version`,
  `#pragma`, directivas `//!` y texturas extra (`sampler2D`); todos los uniforms deben ser parámetros declarados.
- **JS**: validación estática (sin `fetch`, `XMLHttpRequest`, `WebSocket`, `importScripts`, `import`, `eval`,
  `Function`, `constructor`, `self`, `globalThis`, `document`, `window`, `postMessage`, acceso `obj['…']`, plantillas
  con backtick…); corre en un **Worker** (sin DOM) cuyo ámbito sombrea esas APIs como parámetros `undefined`, el
  runtime las borra del Worker antes de dibujar y se sirve con `Content-Security-Policy: default-src 'none'`.
  Un bucle infinito se corta por tiempo (300 s en render).
- **Prueba automática al instalar** (`prueba.probar_carpeta`): renderiza 1 s de muestra con el motor real sobre
  `assets/plugins/_muestras/{a,b}.mp4` y guarda `preview.mp4` + `miniatura.png`; si falla, no se instala.

## 6. Puntos de extensión en el motor (aditivos, 1-2 líneas cada uno)

| Archivo | Cambio |
|---|---|
| `efectos/nucleo.py::buscar` | si el nombre no está en el registro: `plugins.buscar_efecto(nombre)` (devuelve un `Efecto` normal) |
| `efectos/esquema.py::fragmento` | `PATRON_PLUGIN` en `$defs/efecto` (y regenerado `plan.schema.json` con `python -m videostudio.efectos schema`) |
| `engine/video.py::unir_grupos` | `trans = fijar_transiciones(trans)` antes de la clave; `filtro_transicion(...) or xfade` |
| `engine/render.py::unir_por_grupos` | lo mismo en la unión por racimos (la que usa el render actual) |
| `engine/video.py` / `engine/render.py` (llamadas a `ff.run` de tomas, unión y racimos) | `args_vulkan(filtro) +` al inicio de los argumentos (solo agrega algo si el filtro usa libplacebo) |
| `app/server.py` | `include_router` de `/api/plugins` y `/api/estilo` |

Pendiente opcional para el agente de formatos/plan: permitir `"transicion": {"tipo", "dur", "params": {...}}` en el
schema (hoy los parámetros van en `tipo` como `?k=v`, que no cambia el schema).
Para el cerebro: `plugins.catalogo_llm()` devuelve 1-2 líneas con los plugins instalados para agregarlas al catálogo
del prompt (no se agregó al catálogo base para no cambiar su tamaño medido).

## 7. Crear con IA (y variantes)

`ia.crear(descripcion, tipo=None)` → prompt corto (~650 tokens: formato del manifest, reglas por motor y un ejemplo
mínimo, más el `estilo.resumen_para_ia(corto=True)`) → `brain.cli_claude.ejecutar_claude` (schema local
`{manifest, codigo}`) → validación (manifest + sandbox + compilación) → **vista previa real** de 2 s (efecto) o de la
transición sobre los clips de muestra. Si algo falla, **un** reintento pasándole el error y su respuesta. Queda un
**borrador** (`<perfil>\plugins_borradores\<id>\`) con `preview.mp4`; al **aceptar** se guarda en la biblioteca
personal como código (ids `usr.*`, se evita pisar uno existente) y desde ahí se usa sin IA.
`ia.variante(ref, instruccion, como_nuevo=False)` ajusta uno existente: por defecto crea la **siguiente versión** del
mismo id (las anteriores quedan intactas). Tokens por creación: en el manifest (`creado_con_ia`) y en
`plugins_ia.jsonl`; también se registra en el estilo (`plugin_creado`/`plugin_aceptado`).

Resultado real (30-sep-2026): ver §10.

## 8. API `/api/plugins`

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/api/plugins?tipo=` | lista (versión más nueva de cada id) + bibliotecas + `libplacebo` |
| GET/POST | `/api/plugins/config` | carpeta de empresa |
| GET | `/api/plugins/catalogo_llm` | texto para el prompt |
| GET | `/api/plugins/muestras/{a,b}.mp4` | clips de muestra (visor) |
| POST | `/api/plugins/validar` `{manifest, codigo}` | errores de manifest/sandbox/compilación |
| POST | `/api/plugins/shader_webgl` · GET `/api/plugins/{ref}/shader_webgl` | fragment shader WebGL |
| POST | `/api/plugins/worker` · GET `/api/plugins/{ref}/worker.js` | Worker JS aislado |
| POST | `/api/plugins/preview` `{manifest, codigo, valores, dur}` | render real → `{url}` |
| POST | `/api/plugins/guardar` `{manifest, codigo, origen}` | prueba + instala |
| POST | `/api/plugins/importar` (multipart `archivo`) · GET `/api/plugins/{ref}/exportar` | .defx |
| POST | `/api/plugins/ia/crear` `{descripcion, tipo}` · `/api/plugins/ia/variante` `{ref, instruccion, como_nuevo}` | → `{trabajo}` |
| GET | `/api/plugins/trabajos/{id}` | `{estado: trabajando|listo|error, resultado: {manifest, codigo, uso, borrador, preview_url}}` |
| POST | `/api/plugins/borradores/{bid}/aceptar` `{manifest?, codigo?}` · `/descartar` | guardar / tirar |
| GET | `/api/plugins/{ref}` · `/archivo/{preview.mp4|miniatura.png}` · DELETE `/api/plugins/{ref}?origen=` | detalle / archivos / borrar |

## 9. Contrato del panel (para el agente de paridad)

Cargar los módulos (no dependen de `editor*.js`): `<script src="plugins_panel.js"></script>` y
`<script src="estilo_panel.js"></script>` después de `app.js`. Si existe `DEVEYES.registrarPanel(def)` al cargarse, se
registran solos con `{id: "plugins", titulo: "Efectos y transiciones", icono: "sparkles", montar(contenedor, op)}` y
`{id: "mi_estilo", titulo: "Mi estilo", icono: "palette", montar(contenedor)}`. Si no, móntalos a mano:

```js
DEVEYES.plugins.montarPanel(div, { tipo: "transicion", alElegir: (ref, p) => { /* insertar en el plan: {"tipo": ref} o {"efecto": ref} */ } });
DEVEYES.plugins.montarEditor(div, { ref: "usr.vidrio@1.0.0", alGuardar: (p) => … });   // modo Avanzado (params | código | vista previa)
DEVEYES.plugins.controles(div, plugin.parametros, valores, (nuevos, id) => …);          // inspector de un efecto/transición plugin
const v = DEVEYES.plugins.visorGL(canvas); v.cargar(await (await fetch(`/api/plugins/${ref}/shader_webgl`)).text());
v.dibujar({a: videoA, b: videoB, progress, tiempo, golpe, valores, parametros});   // visor en vivo (mismo shader que el render)
DEVEYES.plugins.visorJS(canvas, {ref}).dibujar(t, valores, {golpe, progreso});
DEVEYES.estilo.montar(div);  DEVEYES.estilo.registrar("edicion_manual", {antes, despues, desc});
```
`DEVEYES.plugins.listar(tipo)` devuelve los resúmenes (`ref, nombre, categoria, tipo, motor, parametros, preview…`)
para poblar el panel de Efectos/Transiciones del editor con sus categorías. Al insertar un plugin en el plan,
usar el `ref` con versión (`id@x.y.z`).

## 10. Resultados (30-sep-2026)

- **Biblioteca incluida**: 30 transiciones de gl-transitions (todas MIT, sin texturas; atribución en cada manifest
  y licencia en `assets/plugins/_licencias/gl-transitions-LICENSE.txt`) + 4 ejemplos `de.*` (MIT): `de.pulso_color`
  (ffmpeg, efecto al beat), `de.lente_crt` (GLSL, efecto), `de.destellos_js` (JS, overlay) y
  `de.barrido_diagonal` (ffmpeg, transición). Las 34 pasaron la prueba de 1 s (import total: 56 s).
- **Creación real con IA** (Claude Code CLI; el CLI reportó `claude-opus-5-5`), ambas al PRIMER intento:
  - `usr.pantalla_game_boy@1.0.0` (efecto GLSL: 4 verdes, pixelado, rejilla LCD, late al beat): 22.8 s,
    ~3.6k tokens (1.4k de prompt en caché de escritura, 2.2k de salida incl. 0.9k de razonamiento), 0.055 USD.
  - `usr.vidrio_roto_caida@1.0.0` (transición GLSL: vidrio que se rompe y cae): 52.6 s, ~6.3k tokens (1.4k prompt,
    4.9k salida incl. 3.3k de razonamiento), 0.109 USD.
  - Guardadas en `%APPDATA%\DevEyesStudio\perfiles\principal\plugins\`; registro en `plugins_ia.jsonl`.
- **Demo**: `salidas/demo_plugins.mp4` (1920×1080, 26.4 s): cubo, zoom cruzado, glitch memorias, gota, puerta,
  pixelar, remolino, corazón, **vidrio roto (IA)**, barrido diagonal y el **efecto Game Boy (IA)** al beat, rotulados.
  Render con caché vacía 3 min 24 s (la unión con 9 shaders ~2 min). Plan: en el scratchpad del agente.
- Suite completa: 260 pruebas OK (6 omitidas); `DEVEYES_PLUGINS_RENDER=1` agrega el render real de los 3 motores.
- Nota: más de ~5 `libplacebo` en un mismo grafo fallan al crear dispositivos Vulkan; por eso las llamadas de
  ffmpeg con shaders agregan `-init_hw_device vulkan=devk -filter_hw_device devk` (`plugins.args_vulkan(filtro)`,
  en `engine/render.py`, `engine/video.py` y `plugins/prueba.py`).

## 11. Render (5-oct-2026)

- Transición de plugin no instalada (borrada o de otro perfil): `fijar_transiciones` la cambia por `fade` y lo deja
  en los avisos del render (antes el render se caía con PluginError).
- Vulkan: un dispositivo por proceso (`args_vulkan`) y como mucho `DEVEYES_VULKAN_PROCESOS` (3) procesos de ffmpeg con
  libplacebo a la vez (`engine/ffmpeg.py`), para no agotar los 4 GB de VRAM que comparten con NVENC.
- Cancelar: los ffmpeg con libplacebo se registran en la tarea y «Cancelar» los detiene (`engine/procesos.py`).
- (9-nov-2026) **GPU de libplacebo**: `-init_hw_device vulkan=devk` elegía el dispositivo 0, que en esta laptop es la
  Intel UHD (la RTX 3050 es el 1). `args_vulkan` ahora detecta una vez por proceso la GPU «(discrete)» de la lista
  de Vulkan de ffmpeg y usa `vulkan=devk:<índice>`. `DEVEYES_VULKAN_DISPOSITIVO` la fuerza (índice o parte del nombre,
  p. ej. `NVIDIA`); `defecto` vuelve al comportamiento anterior.

## 12. Formato `defx/2` (Taller de creación, 9-nov-2026)

Superconjunto de `defx/1` para los elementos que crea el Taller (`docs/taller.md`). `defx/1` sigue válido tal cual
(los 34 incluidos validan y renderizan igual). Viven en las mismas bibliotecas (personal/empresa/incluida), con la
misma regla de versiones inmutables.

- `"formato": "defx/2"` es obligatorio para los tipos nuevos: `fondo` (glsl, `vec4 fondo(vec2 uv)`), `filtro_py`
  (py, `filtro.py`), `grafico` (html, `escena.js`), `sonido` (audio, `receta.json`), `pieza` (pieza, `pieza.json`).
  `efecto` y `transicion` también pueden ser `defx/2` (entonces su GLSL usa las reglas estrictas).
- Campos nuevos: `plano` (`fondo|detras_persona|delante|texto|post`), `zonas` `{respeta_caras, respeta_texto}`,
  `eventos_sonido` `[{en: golpe|aparece|t|evento, t?, sonido: "de.sfx_x@1.0.0" | "musica_original:<sfx>", gan_db?}]`,
  `costo` `{ms_cuadro_1080x1920}`, `requiere` (refs con versión; piezas), `ejemplos` `[{params, desc}]`, `critica`
  `{puntaje, ronda, fecha, fuente}`. `critica`, `costo` y `creado_con_ia` no entran en la huella.
- Tipos de parámetro nuevos (solo `defx/2`; datos, nunca código): `texto` (≤ 200), `lista` (≤ 50 números),
  `lista_texto` (≤ 20 × 80), `imagen` (alias de una fuente del plan o archivo propio; solo lectura), `trozos`
  (reservado: el karaoke, lo llena el compositor). Ids reservados además: las claves de un ítem de `graficos`.
- GLSL estricto (`sandbox.validar_glsl(..., estricto=True)`): sin ninguna directiva `#`, sin `texture*`/`sampler`/
  `HOOKED`, sin `while/do`, `for` con límites literales ≤ 64 vueltas (≤ 256 anidados).
- `motores.compilar_prueba` delega `py/html/audio/pieza` a `taller.validar.validar_codigo`;
  `motores.glsl_libplacebo_fondo` envuelve un fondo; `centinela_nan=True` pinta NaN/Inf de magenta (pruebas).
- `integracion.buscar_efecto` solo registra `efecto|texto|generador` (los tipos del Taller no son efectos del
  catálogo); `catalogo_llm()` de plugins lista solo efectos y transiciones (`taller.catalogo_llm()` lista lo demás);
  `fijar_versiones` y `refs_en_plan` también recorren `graficos[].elemento` y `graficos[].sonido`.
- `.defx` con elementos `defx/2`: se importan también sus archivos propios (.svg, .ttf, .woff2, .json, .js...); la
  prueba al instalar (`prueba.probar_carpeta`) usa `taller.prueba.probar_instalacion` para los tipos nuevos.
