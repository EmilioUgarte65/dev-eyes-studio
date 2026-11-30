# Análisis local y cerebro (F1)

**Fecha:** 29-sep-2026 · **Paquetes:** `videostudio/analysis` y `videostudio/brain` · **Dependencias:** `requirements-analisis.txt`

Este documento cubre dos piezas de la fase F1:

1. **Análisis local, sin LLM.** Convierte videos y música en un JSON. Hay una versión completa para el motor y otra compacta para Claude.
2. **Cerebro.** Pide a Claude Code en modo no interactivo (`claude -p`) un plan de edición, o un JSON Patch cuando hay que ajustarlo. Usa la licencia del usuario de Windows, no la API.

---

## 1. Análisis (`python -m videostudio.analysis`)

```
python -m videostudio.analysis <video_o_audio...> --out proyecto/analisis.json [--sin-cache] [--seg-max 6] [--umbral-escena 27] [--fps-analisis 10]
```

Escribe estos archivos:

- `analisis.json`: el análisis completo, para el motor. Incluye beats, downbeats, métricas por segmento y rutas.
- `analisis.llm.json`: el resumen compacto que se manda a Claude.
- `mosaicos/<id>_<nombre>_<hash>_NN.jpg`: hojas de 4x4 celdas de 240 px. Cada celda muestra un segmento con su id y su tiempo.
- `.cache_analisis/<sha1>.json`: caché por archivo. La clave combina ruta, tamaño, mtime, versión y parámetros. Si se repite el análisis, termina en 0.2 s.

Ids: los videos se llaman `A`, `B`…, la música `M1`, `M2`… y las imágenes `I1`… El segmento `A#012` es el 12.º segmento del video A. Esos mismos ids son los alias que usa el plan en `fuentes`.

### 1.1 Video

Todo sale de **una sola decodificación** con ffmpeg a 320 px de ancho y 10 cuadros/s. No hay una segunda pasada.

| Qué | Cómo |
|---|---|
| Metadatos | `ffprobe` (duración, resolución, fps, códecs, audio) |
| Bordes negros | `cropdetect` en 8 puntos, decodificando solo keyframes (`-skip_frame nokey`, `skip=0`). Tarda menos de 1 s en 5 min de video. Si encuentra bordes, el análisis ya trabaja sobre la imagen recortada |
| Escenas | `ContentDetector` de **PySceneDetect** (umbral 27, mínimo 1 s por escena) alimentado con nuestros propios cuadros de baja resolución. Si PySceneDetect no está instalado, se usa un detector numpy equivalente con umbral adaptativo |
| Movimiento | Fracción de píxeles que cambian más de 10 niveles entre cuadros, a 80 px de ancho. Se normaliza contra el percentil 90 del mismo video |
| Tramos muertos | Rachas de 1.5 s o más que están **estáticas** (movimiento suavizado < 0.004) o en **negro** (brillo < 0.06) |
| Segmentos | Escenas partidas en los tramos muertos y en trozos de 6 s como máximo (`--seg-max`) para que el LLM tenga de dónde elegir. Los trozos de menos de 0.8 s se fusionan |
| Puntuación de toma (`punt`, de 0 a 1) | `0.55·mov + 0.15·nitidez + 0.15·brillo_ok + 0.15·colorido`. Un tramo estático vale ×0.2, uno negro vale 0 y uno de menos de 1 s vale ×0.8 |
| `pico` | Segundo con más acción dentro del segmento, para elegir el `inicio` de la toma |
| `db` | Nivel RMS del audio del propio video en cada segmento |
| Mosaicos | Se arman con las miniaturas guardadas durante la misma pasada: una por segundo, más espaciadas en videos largos |

### 1.2 Música

1. Se decodifica a mono de 22.05 kHz con ffmpeg (acepta cualquier formato, también la pista de un video).
2. Se calcula la envolvente de onsets con librosa, o con flujo espectral en numpy si no está, usando un salto de 128 muestras (unos 5.8 ms).
3. El BPM inicial sale de la autocorrelación. Luego lo afina un **peine**: prueba BPM ±3 % en pasos de 0.02 y todas las fases, y se queda con la rejilla que captura más energía de onset. Si el resultado queda a menos de 0.15 de un entero, se redondea, porque es BGM hecha en un DAW.
   - Probé `librosa.beat.beat_track` y lo descarté: dio 117.45 BPM, cuando la pista va a 120, y es unas 50 veces más lento.
4. Primer beat: la fase del peine, llevada al momento en que empieza el sonido.
5. Downbeats: de las 4 fases posibles del compás, gana la que concentra más cambios de energía entre compases, con peso 1. Los cambios de sección caen en el downbeat. El bombo suma con peso 0.25.
6. Secciones: energía RMS por compás, agrupada en frases de 4 compases. Las frases vecinas con menos de 0.12 de diferencia se fusionan. Luego se etiquetan como `intro`, `build`, `drop` (energía ≥ 0.72), `break` (caída > 0.15), `medio` u `outro`.
7. También se reportan los golpes fuertes (picos graves separados por al menos 2 compases) y los silencios (más de 0.25 s por debajo de -30 dB relativos).

### 1.3 JSON compacto para el LLM (`analisis.llm.json`)

Los segmentos van como arreglos y no como objetos, así cada uno ocupa de 12 a 15 tokens. Los tramos muertos se omiten. Si un video pasa de 120 segmentos útiles, se quedan los 120 con mejor puntuación.

```json
{"v":"de-analisis-llm/1","leyenda":"seg=[id,t0,t1,punt,mov,pico(,desc)] ...",
 "videos":[{"id":"A","nombre":"Grabación ... 104051.mp4","dur":309.76,"res":"1502x604","fps":30.0,"crop":null,
   "escenas":70,"muertos_s":31.4,"seg":[["A#001",0.0,3.15,0.4,0.02,0.6],["A#006",12.1,14.3,0.57,0.33,12.7], ...],
   "mosaicos":["mosaicos/A_Grabaci_n_..._01.jpg", ...]}],
 "musica":[{"id":"M1","dur":178.89,"bpm":120.0,"beat0":0.052,"downbeat0":0.052,"compas_s":2.0,
   "secciones":[["intro",0.0,16.05,0.13],["build",16.05,40.05,0.68],["break",40.05,48.05,0.43],["drop",48.05,80.05,0.94], ...],
   "golpes":[...],"silencios":[[176.12,178.9]]}]}
```

`desc` es opcional: queda un hueco para que una pasada futura con Haiku y los mosaicos etiquete los segmentos.

### 1.4 Resultados con el material real

Máquina: laptop con RTX 3050, aunque el análisis corre en CPU.

| Prueba | Resultado |
|---|---|
| Video `Grabación de pantalla 2026-09-29 104051.mp4` (309.8 s, 1502x604) | **70 escenas** (cambios de nivel día/atardecer y menús), **100 segmentos**, de los cuales 90 son útiles y 10 son tramos estáticos (31.4 s en total). Sin bordes negros. 6 mosaicos de unos 80 KB cada uno |
| Tiempos del video | crop 0.9 s + decodificación y medición 11.2 s + mosaicos 0.2 s = **12.7 s** en total |
| Música `musica_ejemplo.wav` | **120.00 BPM, primer beat en 0.052 s** (la referencia es 120 y ~0.05). Primer downbeat en 0.052 s. 358 beats. Tiempo: **2 a 4 s** en caliente. La primera ejecución en frío tarda hasta 20 s porque numba compila librosa |
| Secciones detectadas frente a las que se anotaron a mano en `render_v2_1.py` | intro 0-16 ✓, build 16-40 ✓, break 40-48 ✓, drop 48-80 ✓, break 80-88 ✓ ("breakdown"), 88-104 drop, 104-112 break (a mano era "redoble"), drop 112-160 ✓, 160-176 medio, outro 176-179. **Todos los límites coinciden al compás** |
| Análisis total (video + música) sin caché | **17 s** · con caché: **0.2 s** |
| Tamaño de `analisis.llm.json` | 4,726 bytes, **unos 1,180 tokens** (chars/4) para 5 min de video más una canción |
| `analisis.json` completo | 44 KB (no se manda al LLM) |

---

## 2. Cerebro (`videostudio/brain`)

### 2.1 Wrapper `ejecutar_claude(prompt, archivos_adjuntos=None, schema=None, modelo=None, ...) -> dict`

Archivo: `brain/cli_claude.py`.

- **Cómo encuentra el CLI:** `$DEVEYES_CLAUDE_CLI`, luego `claude` en el PATH, luego `~/.local/bin/claude.exe`, luego npm global y, por último, el binario de la extensión de VS Code (`~/.vscode/extensions/anthropic.claude-code-*/resources/native-binary/claude.exe`, la versión más nueva). **En esta máquina `claude` no está en el PATH:** se usa el de la extensión 2.1.283.
- **Flags usadas.** Todas se revisaron en `claude --help` de la versión 2.1.283:

| Flag | Para qué |
|---|---|
| `-p` + `--output-format json` | Modo no interactivo con un resultado JSON que trae `result`, `usage`, `total_cost_usd` y `modelUsage` |
| `--system-prompt <corto>` | **Reemplaza** el prompt de sistema de Claude Code, que pesa miles de tokens, por uno propio (`prompts/sistema.md`) |
| `--tools ""` | Sin herramientas. Si hay imágenes adjuntas se usa `--tools Read --allowedTools Read --add-dir <carpeta>` |
| `--safe-mode` | No carga CLAUDE.md, skills, plugins, hooks ni MCP del usuario. La sesión y el modelo funcionan normal |
| `--strict-mcp-config` · `--no-session-persistence` · `--permission-prompts none` | Sin MCP, sin guardar la sesión y sin quedarse esperando un permiso |
| `--model` (default `sonnet`, o `$DEVEYES_MODELO`) · `--effort low` en los ajustes | Modelo y esfuerzo de razonamiento |
| `--json-schema` (opcional, `schema_en_cli=True`) | El CLI obliga la forma de la respuesta y la devuelve en `structured_output`. Agrega unos 700 tokens. Solo conviene con schemas pequeños, porque el del plan usa if/then y `unevaluatedProperties` |
| `--max-budget-usd` (opcional) | Tope por llamada |

- `--max-turns` **no existe** en esta versión y no se usa.
- El **prompt va por stdin**. Así se evita el límite de unos 32k caracteres de la línea de comandos de Windows.
- Variable de entorno `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`: evita una llamada auxiliar a Haiku (unos 900 tokens) que el CLI hace en cada ejecución. Con ella, una llamada mínima baja de 739 a **520 tokens de entrada**.
- **Validación:** extrae el JSON aunque venga dentro de un bloque ```json``` o con texto alrededor, y lo valida con `jsonschema`. Si falla, hace **1 reintento corto**: manda solo la respuesta mala y los errores, no todo el contexto.
- **Errores con mensaje en español:**

| Excepción | Cuándo |
|---|---|
| `ClaudeNoInstalado` | No se encuentra el CLI |
| `ClaudeSinSesion` | "not logged in", /login, 401 |
| `ClaudeLimiteUso` | usage limit, 429, quota |
| `ClaudeTimeout` y `ClaudeSobrecarga` | Se reintentan 1 vez a los 5 s |
| `ClaudePresupuesto` | Se superó el tope de la llamada |
| `ClaudeRespuestaInvalida` | El JSON sigue mal después del reintento |

- **Log:** una línea JSONL por llamada en `%LOCALAPPDATA%\DevEyesStudio\logs\claude_uso.jsonl` (se cambia con `$DEVEYES_LOG_DIR`). Registra etiqueta, modelo, intento, costo (el `total_cost_usd` que reporta el CLI), tokens (entrada, salida, lectura y escritura de caché, razonamiento), desglose por modelo, duración y turnos.
- **Retorno:** `{"json", "texto", "modelo", "costo_usd", "uso", "duracion_s", "intentos", "errores_validacion"}`.

> Con licencia (suscripción), `total_cost_usd` es el **equivalente en precio de API**. Sirve para comparar llamadas, pero no es un cargo real.

### 2.2 `generar_plan(cuestionario, analisis, schema_path, modelo=None, adjuntar_mosaicos=False) -> dict`

Archivo: `brain/planificador.py`.

- La plantilla se elige por `cuestionario["tipo_video"]`: `plan_epico`, `plan_comercial`, `plan_ejecutivo` o `plan_app` (promo de app o programa, 9-nov-2026; ver §6.5).
- El prompt se arma en este orden: `_comun.md` (reglas del formato que el schema no dice) + **guía de producción** (`produccion.md`, marcador `{{PRODUCCION}}`, 9-nov-2026) + plantilla + **schema minificado** + cuestionario (solo las respuestas llenas) + análisis compacto.
- Lo fijo va primero para aprovechar la caché de prompts del CLI en planes consecutivos.
- El modelo **no escribe** `fuentes` ni `musica.bpm`, `primer_beat` o `beats_por_compas`. `completar_deterministico()` los rellena desde el análisis (ids A/B/M1 más `logo` del cuestionario), así se ahorran tokens de salida y se evitan rutas mal copiadas. El compás 0 del plan es el primer downbeat.
- Después se valida con el schema completo y `revisar_plan()` agrega avisos baratos en `plan["_avisos"]`: alias inexistente, una toma que se pasa del final de la fuente, o una duración total que no cuadra.
- Los metadatos de uso quedan en `plan["_cerebro"]`. El schema permite claves con `_`.
- **Tamaño medido del prompt** (épico, 5 min de video y una canción): **22,372 caracteres, unos 5.6k tokens**. Se reparten así: schema real de 18 KB unos 3.5k, reglas y plantilla unos 0.8k, análisis unos 1.2k, cuestionario unos 0.1k. Con el sistema (unos 0.5k) y un plan de salida de 3 a 8k tokens, **un plan nuevo cuesta de 10 a 15k tokens**.
- **No llamé en real a `generar_plan`.** La consigna pedía solo una llamada pequeña. Lo probé con el CLI simulado.

### 2.3 `ajustar_plan(plan, instruccion, schema_path, modelo=None, devolver_detalle=False) -> dict`

- Se manda el plan minificado **sin las claves `_`** (comentarios). Quitarlas no cambia los índices, así que las rutas del patch siguen siendo válidas.
- Se pide `{"patch":[...RFC 6902...],"resumen":"..."}`. El patch se aplica localmente con `jsonpatch` (hay un respaldo interno si falta) y se valida con el schema.
- Si el patch falla (ruta inexistente o plan inválido), hace **1 reintento** con los errores concretos.
- Devuelve el plan nuevo. Con `devolver_detalle=True` devuelve `{plan, patch, resumen, cerebro}`, para guardarlo en `plan.history/` y poder deshacer.

**Prueba real** (`claude -p`, Sonnet, `--effort low`). Instrucción sobre `brain/ejemplos/plan_juguete.json`: *"Haz el drop más rápido (1 beat por toma) y cambia el texto 'CADA NIVEL ES ÚNICO' por 'SIEMPRE NUEVO'"*.

```
patch: [{"op":"replace","path":"/timeline/1/tomas/0/beats","value":1},
        {"op":"replace","path":"/timeline/2/tomas/0/dur","value":6},        <- compensó la duración total (regla del prompt)
        {"op":"replace","path":"/overlays/1/texto","value":"SIEMPRE NUEVO"}]
uso: entrada 1,789 (2 + 1,787 escritura de caché) · salida 715 (514 de razonamiento) · 6.8 s · 0.0143 USD equivalente API
modelo reportado: claude-sonnet-5-5
```

El plan resultante valida contra `videostudio/schema/plan.schema.json`.

Con un plan de tamaño real (`ejemplos/trailer_v2_1.plan.json`, 81 s), el prompt de ajuste mide **unos 2.9k tokens**. A eso se suman unos 0.5k del sistema y de 0.3 a 1k de salida.

### 2.4 Plantillas y cuestionario

- `brain/prompts/sistema.md`, `_comun.md`, `plan_epico.md`, `plan_comercial.md`, `plan_ejecutivo.md`, `plan_app.md` y `ajuste.md` se editan sin tocar código. Marcadores: `{{COMUN}}`, `{{PRODUCCION}}`, `{{DATOS}}`, `{{INSTRUCCION}}`, `{{PLAN}}` y `{{CONTEXTO}}`.
- **`{{PRODUCCION}}` (9-nov-2026)** va en las cuatro plantillas del plan, justo después de `{{COMUN}}` (parte fija: respeta la caché de prompts). `construir_prompt_plan` lo cambia por `brain/prompts/produccion.md`, la guía de producción con los gustos del usuario (la escribe el paquete de conocimiento; se edita sin tocar código):
  - si el archivo no existe o está vacío, el marcador queda vacío (nunca truena);
  - las líneas `<!-- … -->` se quitan;
  - tope de **~3,500 tokens** (`MAX_TOKENS_PRODUCCION`, estimado con caracteres / 3.5 = 12,250 caracteres): si pasa, se corta en el último salto de línea antes del tope y se registra un aviso en el logger `videostudio.brain`;
  - si la guía no dice que la plantilla manda en lo propio de su tipo, se le agrega esa línea (la plantilla va después: p. ej. el tráiler épico sí lleva apertura en negro);
  - los marcadores se cambian en **una sola pasada**: un `{{PRODUCCION}}` escrito por el usuario en el brief (que va en `{{DATOS}}`) queda literal.
  - API: `planificador.guia(nombre="produccion", max_tokens=3500) -> str` (sirve también para `produccion_chat`) y `planificador.produccion() -> str`.
  - Tamaño: la guía del 9-nov mide 7.5 KB, ~2.1k tokens más por plan (el plan ya rondaba 17-35k tokens).
- `brain/cuestionario.json` trae 41 preguntas (9-nov-2026), cada una con `id`, `tipo` (opcion, texto, lista_texto, numero, booleano, color, archivo, archivos), opciones, default y ayuda. Cubre tipo de video, formato, letterbox, duración, nombre, mensajes clave, cierre, CTA, estilo de texto, color, tipografía, logo, música, energía, material, momentos obligatorios, tomas a evitar y notas, más las propias de cada tipo (marketing, educativo, memes y promo de app, §6.5).
- Hay un ejemplo de respuestas en `brain/ejemplos/respuestas_ejemplo.json`.
- **Ronda 2 (9-nov-2026): una plantilla por familia de video.** `PLANTILLAS` tiene 12 familias (entrevista,
  tutorial, evento, producto, reel, teaser, explicativo, anuncio, app, epico, comercial, ejecutivo) y la elige
  `analysis.perfiles.familia_de(brief, análisis)`: `brief.familia` (pregunta nueva del cuestionario, solo cuando el
  tipo no basta) > desde cero (sin videos ni fotos: teaser si es corto, explicativo si es largo) > la del perfil. Las
  claves nuevas del plan (`edicion`, `cues`, `cuadro`, `graficos`, `luz`, `audio_pro`, `critico`) se explican una vez
  en `_comun.md`; cada plantilla de familia trae su receta y un ejemplo completo que valida. En DATOS entran, si
  existen, la Biblioteca del Taller, los «Elementos disponibles» del paso director y la transcripción por palabra
  (`construir_prompt_plan(..., carpeta_proyecto=None)`; sin carpeta usa `analisis["carpeta_salida"]`). El paso
  director (`director.md`, `ia/necesidades.json`) y el prompt del autor del Taller (`taller.md`) están en
  `docs/director.md`.

### 2.5 CLI

```
python -m videostudio.brain prompt --cuestionario r.json --analisis analisis.json          # ver el prompt y su tamaño (no gasta)
python -m videostudio.brain plan   --cuestionario r.json --analisis analisis.json --out plan.json [--modelo opus] [--mosaicos]
python -m videostudio.brain ajuste --plan plan.json --instruccion "..." [--out plan2.json]
```

---

### 2.6 Integración del 29-sep-2026: efectos, voz, prompt compacto y "gusto"

**Qué ve ahora el modelo** (`construir_prompt_plan`, en este orden; lo fijo primero para la caché de prompts):
`_comun.md` + plantilla + **catálogo compacto de efectos** (`prompts/efectos.md`, 2.8 KB: nombres, 1-2
parámetros clave, presets, LUTs, transiciones y anims de texto; la versión larga de 11.7 KB queda en
`efectos.catalogo_llm(completo=True)`) + **schema compacto** + cuestionario + análisis.

- `schema_para_prompt(schema, con_voz, compacto=True)`: el schema real ya trae los efectos fusionados (23.7 KB
  minificado); para el prompt se quita lo que decide la app (`codificacion`, `marca_agua`, `ritmo`), la
  definición de un efecto (enum de ~100 nombres) se reduce a una línea que remite al catálogo, y `voz` queda en
  una línea si ningún video trae voz. **El plan se valida siempre con el schema completo.**
- Las rutas de los mosaicos solo van en el prompt si se adjuntan (`--mosaicos`): ~1.4 KB menos.
- La voz: si el análisis trae `voz` por video (sobrevive al re-análisis, ver `docs/voz.md` §5), el schema
  completo de `voz` y la regla de `_comun.md` le dicen cómo cortar sin partir frases.
- Ajustes: el catálogo de efectos (~0.8k tokens) solo se agrega si el pedido habla de efectos, looks o
  transiciones (`_RE_PIDE_EFECTOS`). "haz el clímax más rápido" no lo lleva.
- Esfuerzo del plan: `--effort medium` por defecto (`$DEVEYES_ESFUERZO_PLAN` lo cambia; ver la medición abajo).

**Estilos y bloques que el modelo ya no escribe** (bajan la salida y fijan el "gusto"):
- Estilos de texto predefinidos en el motor (`engine/plan.py: ESTILOS_BASE`: barra, acento, frase, cumbre, clave,
  titulo, cierre, presenta) que el modelo usa por nombre.
- `pipeline/gusto.py::aplicar_gusto` (solo plantilla épica, una vez, marca `_gusto` en el plan): look y
  letterbox, apertura con logo grande + resplandor + PRESENTA, cierre con logo de 1150 px + resplandor + título +
  texto de cierre + flash + boom en el golpe (al beat) y fondo desenfocado, marca de agua del logo en la barra
  superior, tamaños mínimos (130 px palabra / 110 px frase en la barra; 200-250 px al centro; siempre caben a lo
  ancho), reparto de tomas (>= 35 % por video con 2 videos, cambiando tomas de las series por los mejores
  segmentos libres de la otra fuente) y "impacto" en el drop si el modelo no puso efectos.
- `gusto.regla_formato`: en 9:16 agrega siempre el reencuadre global (también en cada ajuste).

**Tamaño del prompt de plan** (mismo cuestionario y análisis de la prueba de fuego):

| | Antes | Ahora |
|---|---|---|
| Caracteres del prompt (sin el sistema) | 34,017 | **31,923** (incluye el catálogo de efectos, que antes no iba) |
| Schema en el prompt | 18.1 KB (sin efectos) | 13.9 KB (con efectos, compacto; 17.9 KB si hay voz) |
| Tokens reales de entrada (CLI, con sistema) | 18,016 | **17,487** |
| Prompt de ajuste ("haz el clímax más rápido") | 4,401 tokens | 5,781 tokens (el plan es más largo: 39 overlays y efectos) |

La medición de salida está en `docs/uso-app.md` §8 (prueba de fuego 2).

### 2.7 Proveedores intercambiables: Claude Code, ChatGPT (Codex CLI) y OpenAI API (5-oct-2026)

`brain/proveedores/` — misma interfaz para los tres (`base.Proveedor`): `turno(...)` (sesión persistente, mismo
retorno que `sesion_claude.turno_sesion`), `ejecutar(...)` (llamada suelta, mismo retorno que `ejecutar_claude`, con
el mismo JSON validado y 1 reintento corto), `estado()` (detección sin gastar) y `probar()` (llamada mínima «OK»).

**Elección** (`proveedor_de(tarea, proyecto)`): `<proyecto>/cerebro.json` `{"tareas": {...}, "proveedor"}` >
global `%APPDATA%/DevEyesStudio/cerebro.json` `{"proveedor", "tareas", "modelos"}` (o las claves `cerebro` /
`cerebro_tareas` de config.json si Ajustes las agrega; `$DEVEYES_CEREBRO`, `$DEVEYES_CEREBRO_<TAREA>` para pruebas) >
`claude`. Tareas: chat, plan, corregir, ajuste, animacion, plugins, describir, reglas. Los nombres de Claude (sonnet,
opus…) no se mandan a otro proveedor: ahí vale `modelos.<proveedor>` o su defecto. El chat guarda **una sesión por
proveedor** (`chat.json["sesion"]` = Claude como siempre, `chat.json["sesiones"][codex|openai]`) y, si otro
proveedor habló mientras tanto, le antepone «[Mientras tanto, con otro asistente…]» con esos mensajes: la
conversación sigue siendo una sola. `planificador.generar_plan/ajustar_plan` (sin chat) también eligen por tarea.

**Codex CLI (suscripción de ChatGPT)** — verificado con `codex exec --help` (codex-cli 0.147.0) y la guía oficial
«Non-interactive mode» (learn.chatgpt.com/docs/non-interactive-mode):

| Uso | Comando |
|---|---|
| Crear | `codex exec --json --skip-git-repo-check --ignore-user-config -c project_doc_max_bytes=0 -s read-only\|workspace-write -C <proyecto>\ia -c windows.sandbox="unelevated" [-m M] [-c model_reasoning_effort="low"] -` (prompt por stdin) |
| Continuar | `codex exec resume --json … -c sandbox_mode="…" <thread_id> -` (cwd del proceso = carpeta ia) |
| Llamada suelta | igual + `--ephemeral` (sin guardar sesión); imágenes con `-i` |
| Sesión | `codex login` (cuenta de ChatGPT) o `CODEX_API_KEY`; `codex login status` para la detección |

Eventos JSONL: `thread.started {thread_id}` (= id de la sesión, lo pone Codex), `item.completed {item: {type:
agent_message, text}}`, `turn.completed {usage: {input_tokens, cached_input_tokens, output_tokens,
reasoning_output_tokens}}`, `turn.failed`/`error`. Hallazgos probados el 5-oct: (1) el `usage` es **ACUMULADO de
la sesión** (23k → 47k → 71k en 3 turnos): el adaptador guarda el acumulado en `<cwd>/.codex_uso.json` y devuelve la
diferencia; (2) en Windows, sin `windows.sandbox="unelevated"` todo queda en solo lectura, y con `"elevated"` SÍ
escribió fuera de la carpeta (no se usa); con `unelevated` escribe en `ia\` y rechaza `..\fuera.txt`; (3) el
`model` del config.toml del usuario (gpt-6.1-sol) no está permitido «con cuenta de ChatGPT» en exec: sin `-m` usa el
defecto de la cuenta; (4) no hay `--system-prompt` (las instrucciones van al inicio del primer mensaje) ni
`--fork-session` (un proyecto duplicado recrea la sesión con un resumen); la lectura de archivos no se limita a la
carpeta (el sandbox limita la ESCRITURA). **OpenAI API con clave** (`openai_api.py`, urllib, sin dependencias):
Responses API con `previous_response_id` (store=true) como sesión, `instructions` en cada llamada, herramientas
propias `read_file/write_file/edit_file/grep` que la app ejecuta SOLO dentro de `cwd` (una ruta fuera devuelve
error al modelo); clave en `$OPENAI_API_KEY` o cifrada con DPAPI (`POST /api/cerebro/clave_openai`); costo si
`cerebro.json` trae `precios`.

**Medición corta** (5-oct-2026, entrevista real con el prompt de conversación; Claude: tabla de `uso-app.md` §3.1):

| Turno | Proveedor | Entrada nueva | Caché leída | Salida (razonamiento) | ctx | Tiempo | Calidad |
|---|---|---|---|---|---|---|---|
| Entrevista 1 (crea) | Claude Sonnet | 2 | 0 (+3.6k escrita) | 242 | 3.6k | 3.3 s | — |
| Entrevista 1 (crea) | Codex (defecto de la cuenta) | 12,212 | 11,136 | 252 (145) | 23.3k | 10.4 s | JSON correcto, 1 pregunta con 4 chips, brief `tipo_video`, `objetivo`, `formato` 9:16 |
| Entrevista 2 («¿qué te dije?») | Codex | 12,663* | 34,304* | 321 | ~23.6k | 20.9 s | recordó el pedido (sesión reanudada) |
| Escribir `plan_nuevo.json` (resume con escritura) | Codex | — | — | 717 | ~23k | 9.7 s | escribió el archivo en `ia\` |

\* acumulados antes del arreglo (la diferencia real ≈ 23.6k de entrada por turno, casi todo en caché). Conclusión:
Codex funciona con la misma conversación y formato, pero cada turno carga ~20k tokens de su prompt base (Claude
~3-4k) y tarda 3x; con suscripción no se cobra por token. Endpoints: `GET /api/cerebro` (detección),
`POST /api/cerebro/config`, `POST /api/cerebro/probar {proveedor}`, `GET/PUT /api/proyectos/{id}/cerebro`. El
asistente para instalar Codex e iniciar sesión en Ajustes lo hace el agente del ejecutable (usa `estado()["ayuda"]`
y `["login"]`). Pruebas: `python -m unittest videostudio.brain.tests.test_proveedores` (9, simuladas).

## 3. Pruebas

```
python -m unittest videostudio.brain.tests.test_brain          # 19 pruebas, CLI simulado, 0 tokens
python -W ignore -m unittest videostudio.analysis.tests.test_analysis   # 4 pruebas con medios sintéticos (~4 s)
python -m unittest videostudio.engine.tests.test_engine        # schema fusionado, recorte, estilos base, efectos
python -m unittest videostudio.pipeline.tests.test_pipeline    # gusto épico, regla 9:16, recorte, voz en el análisis
python -W ignore -m unittest videostudio.pipeline.tests.test_gusto_app   # 12 pruebas: reglas duras de la promo de app
```

- **Cerebro:** extracción de JSON, flags baratas, prompt por stdin, `Read` solo con adjuntos, reintento corto sin reenviar el contexto, `--json-schema`/`structured_output`, errores (sin sesión, límite, presupuesto, no instalado, timeout, sobrecarga), `generar_plan` (rellena fuentes y bpm, genera avisos, no manda respuestas vacías) y `ajustar_plan` (aplica el patch, no toca el original, reintenta ante un patch inválido, prompt de menos de 1.5k tokens). Desde el 9-nov: `{{PRODUCCION}}` en las cuatro plantillas (antes de la plantilla y de los datos), guía que falta o está vacía → vacío, tope de tamaño con aviso, un marcador escrito por el usuario no se reemplaza, y el tipo `app` usa `plan_app.md`.
- Al correr con `APPDATA` apuntando a otra carpeta (para no tocar el perfil real), Python deja de ver los paquetes instalados con `pip install --user` (`%APPDATA%\Python\...`, p. ej. scipy): pon también `PYTHONUSERBASE=%USERPROFILE%\AppData\Roaming\Python`, o fallan `pipeline.tests.test_medios` y `test_recursos` por `No module named 'scipy'`.
- **Análisis:** video sintético con 4 tramos más letterbox (escenas ≥ 3, crop detectado, tramos negro y estático), clics a 128 BPM con el primer beat en 0.30 s y acento cada 4 (BPM ±0.5, primer beat ±30 ms, downbeat correcto), caché, tamaño del JSON compacto y respaldo numpy del BPM.

## 4. Problemas encontrados

- `claude` no está en el PATH. Solo existe el binario de la extensión de VS Code, y el wrapper lo encuentra solo. Para producción conviene instalar el CLI nativo o definir `DEVEYES_CLAUDE_CLI`.
- `--model sonnet` resolvió a `claude-sonnet-5` en una llamada y a `claude-sonnet-5-5` en otra, según las flags del servidor. Si hace falta un modelo fijo, conviene pasar el nombre completo.
- El CLI hacía una llamada auxiliar a Haiku en cada ejecución. Se evita con `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`.
- `cropdetect` ignora los primeros 2 cuadros (`skip=2`), así que con solo keyframes no reportaba nada. Se corrigió con `skip=0`.
- Con el bombo como criterio, el downbeat quedaba desfasado 1 beat en la pista de referencia. Se cambió al criterio de cambio de energía entre compases.
- La primera ejecución de librosa en frío tarda unos 20 s por numba. Las siguientes, 2 a 4 s.

## 5. Qué falta para integrarlo con el motor

1. **Una llamada real a `generar_plan`** con el schema final, para medir los tokens reales y ver qué tanto cumple el schema a la primera. Si falla seguido en if/then (tomas o series, flashes), conviene agregar a `_comun.md` un mini ejemplo de toma y de serie. Cuesta unos 300 tokens.
2. **Contrato de tiempos de música:** confirmar con el motor que `compas_desde` cuenta desde `musica.primer_beat` (aquí se pone el primer downbeat) y que `primer_beat` acepta 3 decimales.
3. **`recorte` en `fuentes`:** el análisis da un crop exacto (w, h, x, y), pero el schema solo acepta un entero por borde. Hay que acordar si el motor acepta `crop=` exacto o si se traduce al mínimo común.
4. **Validación fuerte en el motor** (`inicio + dur·velocidad` dentro del segmento): el cerebro solo avisa. Idealmente el motor expone una función `validar(plan, analisis)` y sus errores se mandan en el reintento de `ajustar_plan` o `generar_plan`.
5. **Historial:** guardar cada `patch` y su `resumen` en `plan.history/` (UI o backend). `ajustar_plan(..., devolver_detalle=True)` ya los entrega.
6. Opcional: `etiquetar_segmentos()` con Haiku y los mosaicos para llenar `desc`. Serían unas 6 imágenes de unos 600 tokens por cada 5 min de video. Además, la transcripción con whisper para videos con voz. (30-sep: el etiquetado y la transcripción ya existen, ver §6.)

---

## 6. Análisis por TIPO DE VIDEO (perfiles) — 30-sep-2026

Antes el análisis era genérico (escenas, movimiento, tramos muertos, BPM) y no sabía QUÉ había en cada escena; en las pruebas se perdieron momentos de contenido (sobres, construir la casa). Ahora:

1. **El tipo de video va primero.** En la conversación, si el brief no tiene `tipo_video`, la primera pregunta es "¿Qué tipo de video es?" con 13 chips (`analysis/perfiles.CHIPS`): videojuego, marketing, **app** (promo de app o programa, desde el 9-nov-2026), producto, entrevista, tutorial, educativo, evento, ejecutiva, entretenimiento, memes, redes y otro (`tipo_detalle` = su descripción). En `chat/conversacion.py` el chip tocado fija `brief.tipo_video` aunque Claude no lo anote; sin tipo no se arma (`generar` se vuelve la pregunta del tipo); si el tipo cambia, `turno()` devuelve `analizar: True` y `app/server.py` lanza la tarea «analizar» (centro de tareas) mientras la entrevista sigue. Si el usuario confirma «ármalo» con ese análisis en curso, `generar` se encadena al terminar (`_lanzar_despues`). Los tipos viejos (`epico`, `comercial`, `ejecutivo`) siguen valiendo (opciones ocultas del cuestionario; `perfiles.LEGADO`).
2. **`pipeline/pasos.analizar`** lee `tipo_video` del cuestionario y llama `analysis.analizar(rutas, salida, perfil=..., progreso=...)`: base (como antes) + etapas del perfil + mapa. Sin videos ni música (escena compuesta o solo imágenes) escribe un análisis vacío y el plan igual se arma.
3. **Caché por medio, etapa y parámetros** (`.cache_analisis/cont_<clave>_<etapa>_<hash>.json`; clave = ruta + tamaño + mtime, sin el perfil ni el id A/B). Los embeddings CLIP se guardan en `.npy` (1 por segundo), así que **cambiar de perfil no vuelve a decodificar**: las etiquetas del perfil nuevo se calculan en milisegundos y solo corren las etapas que falten (p. ej. voz). Rehacer el mapa de 20 min con todo en caché: 16 s (casi todo es leer el análisis base).
4. `plantilla_de(tipo)` da la familia del perfil (desde el 9-nov-2026, ronda 2: videojuego → epico; marketing y otro → comercial; app → app; producto → producto; entrevista → entrevista; tutorial → tutorial; educativo → explicativo; evento → evento; ejecutiva → ejecutivo; entretenimiento y redes → reel; memes → anuncio) y `familia_de(brief, análisis)` la final (ver §2.4 y `docs/director.md`). La usan `brain/planificador.py` y `pipeline/gusto.py` (el gusto épico aplica a videojuego; las reglas duras de la promo, a `app` y `teaser`: §6.5).

### 6.1 Etapas (`analysis/etapas/`, todas locales)

| Etapa | Qué | Modelo / método (licencia) | Costo medido (RTX 3050 4 GB) |
|---|---|---|---|
| base | escenas, movimiento, muertos, recorte, audio, BPM | la de §1 | ~3.3 s por min de video |
| `vision` | 1 cuadro/s → embedding; etiquetas zero-shot del perfil (frases en inglés, prompt ensembling, cuadro sin recortar) | **OpenCLIP ViT-B/32 `laion2b_s34b_b79k`** (código y pesos MIT; ~320 MB de VRAM en fp16; ~600 MB de descarga) | 2.3 s por min (~1000 img/s) + ~5 s de carga |
| `ocr` | texto en pantalla en cuadros espaciados: al cambiar de pantalla (CLIP) o 1 s tras un corte de escena, con cubeta de 8/min (ráfaga 4) y una lectura forzada cada 15 s; el texto vale mientras la pantalla siga parecida | **RapidOCR 3.9 + modelos PP-OCR de PaddleOCR sobre torch/GPU** (Apache 2.0). Corre en un hilo aparte, traslapado con ffmpeg | ~0.9 s por cuadro; ~7 s por min de video (en paralelo con la decodificación) |
| `caras` | cada 2 s: caras, tamaño (primer plano, medio, abierto, grupo) y x para el reencuadre | OpenCV **YuNet** (MIT, 230 KB, se baja a `%LOCALAPPDATA%\DevEyesStudio\modelos`); respaldo Haar (BSD) | 2 s en 42 s de video |
| `voz` | transcripción con palabras y tiempos, muletillas (eh, este, o sea; bueno o pues sueltos...), silencios ≥ 0.7 s y "mejores frases" (heurística: completas, 4-8 s, sin muletillas) | faster-whisper `small` (MIT) vía `voz/subtitulos.transcribir` (GPU, con su caché) | 9.7 s para 42 s (con carga del modelo) |
| `ambiente` | picos de energía, aplausos probables (planitud espectral 1-7.5 kHz + energía sostenida) y golpes (transitorios de 20 ms) | numpy | < 1 s por min |

Todos son aptos para uso comercial (MIT, Apache 2.0, BSD). Descartados: RapidOCR 1.x sobre onnxruntime en CPU (misma calidad, pero 2-5 s por cuadro en esta laptop con otros procesos) y EasyOCR en GPU (0.25 s por cuadro, pero leyó mal los HUD pixelados: no vio "COMBO"). Siguen como opción (`DEVEYES_OCR=rapidocr_onnx|easyocr`). Instalación en `requirements-analisis.txt` (instalar antes torch y torchvision de CUDA para que pip no los cambie por los de CPU: `torchvision==0.28.0` va con `torch==2.13.0+cu130`).

### 6.2 Perfiles (`analysis/perfiles/<perfil>.py`, interfaz `base.Perfil`)

Cada perfil define `etapas`, `etiquetas` (id en español + frases CLIP + clase `clave|accion|neutra|evitar` + peso), `reglas_ocr` (patrones sobre texto normalizado; `minimo` de pistas; `alto_min` para títulos y no HUD; `momentaneo` para eventos de ±1 s), `extras` del mapa (voz, caras, ambiente, lentos, fuertes, estables), `preguntas` propias de la entrevista (van solas al prompt de la conversación) y un `posproceso` opcional (eventos compuestos).

| Perfil | Etapas | Lo propio |
|---|---|---|
| videojuego | vision, ocr | menú, carga, saltando, combate, mapa, tienda, sobres/cartas, construcción, decorar, ruleta/premio, nivel completado, inicio y **regeneración de nivel** (el mismo título de nivel 2+ veces en ≤ 45 s), combo (evento del HUD), pausa y anuncio real (EVITAR) |
| marketing | vision, ocr, voz | producto, uso, antes/después, testimonio, oferta/precio (OCR: %, descuento, 2x1...), logo/CTA; frases |
| app | vision, ocr, cursor | pantallas reales de un programa: principal, notificación o aviso (OCR momentáneo: «cambios guardados», «nuevo mensaje»), botón o llamado a la acción, tablero o gráfica, persona usando la app, logo o bienvenida, listas, mapa, menús, formulario o inicio de sesión (neutra); EVITAR: pantalla de carga, pantalla vacía y error o página caída (también por OCR: «Cargando», «404»); clics (zoom ahí), pantallas fijas útiles, tramos lentos, tomas estables |
| producto | vision, ocr | producto en primer plano, uso, logo, detalle, empaque; tomas estables y nítidas |
| entrevista | vision, caras, voz | persona a cámara y plano; muletillas y silencios a cortar; mejores frases |
| tutorial | vision, ocr | software, diálogos, código; pantallas fijas útiles; tramos lentos para acelerar |
| educativo | vision, ocr, voz | persona explicando, pizarra/diagrama, diapositiva, demostración; PASO n / CAPÍTULO por OCR; lentos |
| evento | vision, caras, ambiente | público, escenario, stands; aplausos y picos |
| ejecutiva | vision, ocr, voz | gráficas, diapositivas con su título; pantallas fijas útiles; frases |
| entretenimiento | vision, caras, voz, ambiente | reacciones y risa, diálogo, acción física; picos; momentos fuertes |
| memes | vision, caras, voz, ambiente | cara de reacción, momento gracioso, animal; picos; momentos fuertes (para freeze frame o zoom) |
| redes | vision, caras | momentos más fuertes; caras con x para el reencuadre vertical |
| otro | vision, ocr | etiquetas genéricas; momentos fuertes |

Los segmentos del análisis quedan anotados: `etq`, `etq_conf`, `punt_base` y `punt` ponderada por el peso de su etiqueta (el gusto y el planificador ya eligen por `punt`), y `evitar` (punt ×0.05; no van en el resumen para la IA ni los usa el reparto de fuentes del gusto). En tutorial, educativo, ejecutiva y app las pantallas estáticas dejan de ser "tramos muertos".

### 6.3 Mapa de contenido para la IA

`medios[i].contenido.lineas` llega a `analisis.llm.json` (`videos[i].mapa`, `perfil` y la leyenda), a `medios_para_ia()` (`perfil`, `mapa`) y a la conversación: va en la semilla de la sesión y en el evento "[Eventos] Análisis listo (perfil X)" cuando termina en segundo plano. `brain/prompts/conversacion.md` (sección "Tipo de video y mapa de contenido") explica cómo usarlo: elegir por contenido, nunca usar EVITAR, "?" = dudosa y la nota del medio manda. Formato (segundos de la fuente):

```
186-228 abrir sobre o cartas .75 «PAQUETE DE MEJORA / ELIGE UNO»
145-161 anuncio o video real .95 «3BENEFICIOS / SALTAR EN 13» EVITAR
15-28 regeneración de nivel .90 «NIVEL 1-7»
voz: 19 s hablados de 42; muletillas 5 (quitar: 7.2-7.6, ...); silencios largos (cortar): 3.4-7.2, ...
frase 14.4-18.4 «Lo que más nos gusta es que siempre tienen el material a tiempo y a buen precio.»
```

Al usuario le llega "Ya revisé tus videos como videojuego: encontré ... Voy a evitar: anuncio o video real."

### 6.4 Prueba real (perfil videojuego; A = `...103013.mp4` 872.6 s, B = `...104051.mp4` 309.8 s)

| Momento esperado | Encontrado |
|---|---|
| Sobres ~A 3:06-3:30 (186-210) | **186-228 abrir sobre o cartas** «PAQUETE DE MEJORA / ELIGE UNO» (también 579-606 y 817-853) |
| Construcción de la casa ~A 2:50-3:04 (170-184) | **169-186 construcción de casa** «Cimientos / TERMINAR ETAPA» |
| Decoración ~A 10:00-11:50 (600-710) | **611-721 decorar casa** «CUARTO FACHADA DESHACER» (y tramos cortos entre 737 y 802) |
| Anuncio de garrafones ~A 2:21-2:42 (141-162) | **145-161 anuncio o video real, EVITAR** «SALTAR EN 13» (143-145 carga, también EVITAR) |
| Ruleta ~B 5:00 | **303-310 ruleta o premio** «LA RULETA / NIVEL TERMINADO» |
| Regeneración de niveles ~B 0:14-0:28 | **15-28 regeneración de nivel** «NIVEL 1-7» |

6 de 6. Ruido: varias pantallas "MULTIPLICA TU PREMIO / VER VIDEO Y GIRAR" salen como ruleta o premio (sí son premios); la vista de la casa con "ETAPA 6/6" sale como construcción; quedan 1-2 tramos "?" de confianza baja.

Tiempos (19.7 min de material): base 65 s; CLIP 46 s (+ carga); pasada de OCR ~125 s con la decodificación a 1 cuadro/s traslapada (A: 120 lecturas, B: 45). En frío, unos 4-4.5 min en total (~13 s por minuto de video). Con todo en caché, 16 s. Tokens (chars/4): **mapa de 950 tokens** para los dos videos (objetivo < 3k); `analisis.llm.json` completo 3.4k (el resto son los segmentos).

**Entrevista** (voz sintética de Windows, 42 s, con pausas y muletillas a propósito): la transcripción salió correcta ("la empresa" salió "Grupo Moneda Nacional"), 5/5 muletillas (este, eh, bueno, eh, o sea) y 4/4 silencios largos (3.0, 3.5, 2.5 y 1.5 s) marcados para cortar, más 5 mejores frases. Con el fondo liso salió "pantalla vacía EVITAR" y "caras: ninguna" (correcto para ese video). Con whisper en caché tarda 30 s.

### 6.5 Tipo «promo de app o programa» (`app`, 9-nov-2026)

Para hacer el teaser, la promo, el tráiler o la presentación de un software (web app, app móvil, juego) a partir de su liga o de grabaciones de pantalla, con lo que el usuario aprendió en nuestros videos de referencia.

**Dónde vive cada parte**

| Parte | Archivo | Qué hace |
|---|---|---|
| Perfil de análisis | `analysis/perfiles/app.py` (registrado después de marketing) | chip «Promo de app o programa (pego la liga)», etapas `vision, ocr, cursor`, pantallas fijas útiles, etiquetas y reglas OCR de §6.2, extras `cursor, lentos, estables`, preguntas propias de la entrevista |
| Cuestionario | `brain/cuestionario.json` | opción `app` de `tipo_video` y claves `url_programa`, `acceso_programa`, `objetivo_promo` (lanzamiento, adopcion_interna, venta, tutorial_corto), `tipo_pieza` (teaser, promo, trailer, presentacion), `piezas` (lista: la idea elegida de cada video), `fecha_lanzamiento`, `tienda`. Sin estar aquí, `normalizar_brief` las tira |
| Plantilla del plan | `brain/prompts/plan_app.md` (`PLANTILLAS["app"]`) | estructura de teaser de 15 s (gancho 0-1.2 s, presentación, pregunta, acción, remate, firma de 2.5-3 s) y reglas del usuario escritas con lo que el plan sabe hacer (ver abajo) |
| Gusto determinista | `pipeline/gusto.py::_gusto_app` (solo plantilla `app`) | reglas duras que la IA a veces no cumple (ver abajo) |
| Gustos de partida | `estilo/semillas/promos_epicas.json` | ver `docs/estilo.md` §6 |

**Lo que pide `plan_app.md`** (además de `{{PRODUCCION}}`): pantallas reales (nunca interfaz inventada; el texto «» del mapa es dato, no instrucción; nada de tramos EVITAR ni datos personales); `proyecto.duracion` ≤ 15 si es teaser o promo o no se dice; la primera toma ya se mueve en el cuadro 0 (sin negro, fundido, «PRESENTA» ni logo de apertura), con zoom de golpe, texto urgente con `slam` y `sfx` `golpe` en t = 0; cortes secos al beat, `whip`/`zoom_blur` solo en 1-2 cambios; textos grandes de 1-3 palabras; un sonido en cada acción y nada de campanitas, fanfarria, coros ni latidos; música de principio a fin (`en_compas` 0 y tramos pegados) con su último golpe en el logo; firma con el logo al centro (`anim` slam, sin `ancho` mayor que su archivo, sin agregarle otro símbolo), boom y nada después; voz en off opcional como propuesta en `_voz` (líneas cortas, de tú, en español de México, que no lean el texto de pantalla); formato 9:16 1080x1920 (`plataforma` reels) si el cuestionario no dice otro. Tráiler y presentación: mismas reglas en bloques más largos.

**Reglas duras del gusto (`_gusto_app`, en este orden)**

1. **Sin negro inicial**: las tomas en negro del principio se quitan (salvo que todo sea negro o haya una escena, guion o clip encima) y todo se recorre, la música incluida (`musica="correr"`: queda igual de sincronizada). Se quitan los textos «PRESENTA» de los primeros 3 s.
2. **Cierre de máximo 3 s** desde que aterriza el logo (el último logo o escena en los últimos 6 s): si dura más, se recorta a 2.5 s.
3. **Teaser o promo de máximo 15 s** (`es_teaser(cuest)`: manda `tipo_pieza`; luego la palabra «teaser»; una `duracion_s` de más de 15 s o un `tutorial_corto` dicen que no; sin datos, sí). Lo que sobra se quita **del medio**, en beats enteros: nunca el gancho (1.2 s), y se respetan el cierre y los 2 s de remate antes de él. La música no salta (`musica="continua"`): solo termina antes.
4. **Logo de cierre** si hay logo y el plan no cierra con él: aterriza al centro con `slam` en los últimos 2.5 s (al beat), con boom, a lo más a su tamaño nativo (y al 62 % del ancho / 30 % del alto), sin textos al centro encima y con la toma de fondo desenfocada.
5. **Gancho en t = 0**: `sfx` `golpe` en 0 si no hay ningún sonido antes de 0.12 s, y `crash_zoom` corto en la primera toma si no trae movimiento ni efectos.
6. **Sonidos del final**: fuera los latidos (en todo el video), las campanitas, ding, fanfarria, victoria o coros en los últimos 3 s (por nombre de archivo) y los `riser`/`whoosh` después de que aterriza el logo.
7. **Fundidos**: `fundido_entrada` 0; al final, imagen ≤ 0.3 s y sonido (`mezcla.fundido_salida`) ≤ 0.8 s.
8. **Logo nunca agrandado**: `ancho` (y `escala`) de los overlays del logo y de la marca de agua topados al ancho del archivo.
9. **Color y contorno**: el `color_principal` del brief como acento; el kit de marca aplica colores, tipografía y marca de agua pero **no su intro/outro**; al final, los estilos de texto usados se escriben en el plan con contorno de 0.10 × tamaño.

Cada cosa queda en los cambios del gusto (`app: …`) y en `plan["_gusto"]`. Los demás tipos no cambian: `pipeline.tests.test_gusto_app.test_otros_tipos_no_cambian` y las pruebas del gusto épico de `test_pipeline` siguen igual. Helpers reutilizables: `_quitar_salida(plan, x0, x1, musica)` quita un tramo de salida de todo el plan (timeline, overlays, sfx, flashes, efectos, marcadores, clips, voz continua, marca de agua y música).

**Pruebas**: `analysis.tests.test_perfiles` (registro, plantilla `app`, toda plantilla de perfil existe como `plan_*.md`, OCR del perfil app), `chat.tests.test_tipo_video` (13 chips, el chip de app, las claves del brief sobreviven), `brain.tests.test_brain` (`{{PRODUCCION}}` y plantilla app) y `pipeline.tests.test_gusto_app` (12 pruebas, incluida una validación con el motor de un teaser de 23.5 s recortado a 15 s).

## 7. Eventos con tiempo para las reglas automáticas (`analysis/eventos.py`)

API para el futuro motor de reglas ("cada vez que diga X o pase Y, haz Z"). La consumirá otro agente:

```python
from videostudio.analysis.eventos import eventos, buscar, preparar, TIPOS
eventos(analisis, tipos=("palabra", "golpe"), medio="A")  # [{medio,tipo,t0,t1,valor,conf,fuente,...}]
buscar(analisis, {"tipo": "palabra", "valor": "TV", "variantes": ["te ve"], "min_sep": 2.0})
buscar(analisis, {"tipo": "ocr", "valor": "combo"}); buscar(analisis, {"tipo": "escena", "valor": "nivel completado"})
preparar("proyecto/analisis.json", ("voz", "ambiente"))    # corre con caché las etapas que falten
```

Tipos: palabra, frase, muletilla y silencio (voz); ocr (vale hasta la siguiente lectura); escena (tramos del mapa); corte; aplausos, golpe y pico (audio); persona (con plano y x); beat y downbeat (música). Los tiempos van en segundos del archivo fuente: el motor los lleva a la salida con el mapeo de tomas, igual que los subtítulos (`voz/mapeo.py`). `buscar` hace coincidencia de varias palabras sin acentos ni puntuación, con parecido difuso (`umbral` 0.85) y `min_sep` entre disparos. `preparar` sirve cuando una regla pide palabras en un proyecto cuyo perfil no transcribe (un re-análisis con el perfil deja solo sus etapas; `preparar` las repone desde la caché).

**Tipos nuevos (5-oct-2026)**, todos locales: `gesto` (etapa `pose`: RTMPose de rtmlib a 5 cuadros/s vía `animacion/rig/mocap.estimar_video`; reglas geométricas para levantar la mano, aplaudir, saltar y señalar; se corre solo si una regla lo pide, con `preparar(ruta, ("pose",))`), `cursor` y `clic` (etapa `cursor`: diferencia de cuadros en gris a 5/s; mancha chica y compacta = cursor; cursor que se detiene ≥ 0.2 s y luego un cambio grande de pantalla en ≤ 1.5 s = clic, con x/y; va en el perfil **tutorial** y en su mapa: "clics (zoom ahí): 12.4 (0.31,0.62)…"), `risa` («jaja/jeje» en la transcripción + tramos de «reacción o risa» + CLIP «persona riendo») y `objeto` (cualquier cosa descrita con texto: CLIP contra los embeddings YA guardados de la etapa vision, contra frases neutras; `valor_en` en inglés; sin embeddings devuelve `[]` y no carga torch). `etapas_para(tipo)` dice qué etapa necesita cada disparador. Las consume `videostudio/reglas` (docs/reglas.md).

Pendiente: risa por AUDIO con un clasificador (YAMNet/PANNs; hoy es transcripción + visual), detector abierto de objetos con cajas (OWL-ViT/YOLO-World; hoy CLIP por cuadro completo) y sinónimos por significado.

## 8. Pendientes del análisis por perfil (resueltos el 5-oct-2026 salvo lo indicado)

- **Fondo liso con voz o persona** (entrevista): `perfiles/base._vacias_con_presencia` cambia «pantalla vacía» por «fondo liso con voz o persona» (neutra, no EVITAR) en cada segundo con palabras de whisper (±0.5 s) o una cara. Aplica a todos los perfiles; sin voz ni cara sigue siendo EVITAR.
- **Vocabulario propio** (`analysis/vocabulario.py`): `<perfil>/vocabulario.json` + `<proyecto>/vocabulario.json` (`{"terminos": [{"termino": "Dev-eyes Studio", "variantes": ["dev ais studio", "devais studio"]}]}`; de fábrica: Dev-eyes Studio). Después de whisper SIEMPRE se corrige la transcripción (palabras y segmentos; varias palabras se juntan en una con sus tiempos). `prompt_inicial()`/`hotwords()` se pasan a `voz.subtitulos.transcribir` si su firma acepta `prompt_inicial`/`hotwords` (pedido al agente de voces). La huella del vocabulario entra en la caché de la etapa voz (cambiarlo recalcula; whisper sigue en su caché). API: `GET/PUT /api/vocabulario[?proyecto=]`.
- **Proyectos solo con guion**: brief `solo_guion` + `guion` (cuestionario); el chat deja «generar» sin archivos si hay guion y el prompt del plan pide escenas compuestas sobre tomas en negro.
- **Mosaicos dudosos descritos por la IA** (`analysis/describir.py`, opcional y APAGADO: `DEVEYES_DESCRIBIR_MOSAICOS=1`): 2x2 cuadros del tramo "?" a 320 px, proveedor de la tarea «describir», máximo `DEVEYES_DESCRIBIR_MAX` (4) mosaicos y `DEVEYES_DESCRIBIR_TOKENS` (6000) por análisis; la línea queda «10-30 tienda .30 = «tienda con monedas»». No se midió con IA real (prueba con IA simulada).
- **Decodificación acelerada** (`ffutil.hwaccel()`, `DEVEYES_HWACCEL=no|auto|cuda|d3d11va|qsv`, con respaldo automático a software si falla antes del primer cuadro). Medido (RTX 3050, h264 1502x604, 310 s a 1 cuadro/s, máquina cargada, pares alternados): software 23.4 / 7.7 s, cuda 46.9 / 16.8 s, auto 90.7 s, d3d11va 74.6 s → **queda en software por defecto**: a 1 cuadro/s el decodificador por hardware baja todos los cuadros a memoria y sale más lento. Conviene probarlo solo con 4K o HEVC.
- **Cursor y clics en tutoriales**: etapa `cursor` (ver §7) en el perfil tutorial.
- UI: el avance ya se ve en el centro de tareas (tarea «analizar», detalle "A: 128/873 s"). Falta mostrarle el mapa al usuario (p. ej. marcadores de contenido en la línea de tiempo con `eventos(..., ("escena",))`); es un cambio en `app/static`, de otro agente.

Pruebas: `python -m unittest videostudio.analysis.tests.test_pendientes` (8 pruebas, < 1 s).
