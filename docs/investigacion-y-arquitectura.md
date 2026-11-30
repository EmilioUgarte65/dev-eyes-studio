# Dev-eyes Studio: investigación y arquitectura

**Proyecto:** app de edición de video automatizada para la empresa
**Fecha:** 29-sep-2026 (todas las fuentes web se consultaron ese día)
**Punto de partida:** el tráiler de *Obra Maestra*, hecho a mano con `render_v1.py` y `render_v2_1.py` (en la carpeta externa de la presentación original)
**Máquina de referencia (medida):** Windows 11, NVIDIA RTX 3050 Laptop con **4 GB de VRAM**, Python 3.12.10, ffmpeg con NVENC, AMF y QSV.

> Cómo leer las marcas: **[V]** = lo verifiqué en una fuente oficial (URL citada). **[S]** = viene de una fuente secundaria (blog o agregador) y conviene confirmarlo. **[NV]** = no está verificado o es mi estimación.

---

## 0. Resumen ejecutivo

1. **Higgsfield sí tiene API pública, pero solo en parte de lo que ofrece.** Hay REST y SDK oficiales (Python y TypeScript) y se paga por uso en dólares [V]. Esa API funciona como un **agregador de modelos**: Kling 3.0, Seedance, Wan, MiniMax, LTX, Grok Imagine, Cinema Studio y otros. **No encontré en la API** las funciones más conocidas de la web: Soul ID (personaje consistente), los más de 100 presets de cámara ni DoP [NV: su página de ayuda no las menciona]. Además, la suscripción de la web y la API **se cobran por separado**.
2. **La mayor parte de CapCut ya se puede hacer con código**, usando el mismo motor del tráiler (ffmpeg + Pillow) más modelos locales: faster-whisper para subtítulos, rembg o MediaPipe para quitar el fondo, PySceneDetect para escenas y librosa para el ritmo. Lo que **no vale la pena** replicar es el editor interactivo de After Effects: máscaras a mano, rotoscopia fina, 3D con cámara y expresiones libres.
3. **Recomiendo una app local para Windows**: backend en Python y la interfaz web servida en `localhost`. El material crudo pesa GB, la GPU está en la máquina y ffmpeg corre local. A internet solo salen dos cosas: la llamada a Claude, con un resumen de texto de unos 15 mil tokens, y las generaciones de video.
4. **Costo de Claude por video: centavos.** Un plan completo cuesta unos 0.13 USD con `claude-sonnet-5`. Cada ajuste al JSON cuesta menos de 0.01 USD (ver §5.6). Lo caro es el **video generativo**: 5 tomas de 5 s cuestan de 1 a 10 USD según el modelo.
5. **El camino para el MVP** es convertir `render_v2_1.py` en un motor que lea un JSON. Hoy ese script ya es, en la práctica, un "plan de edición" escrito a mano: listas `GRUPOS`, `OVERLAYS`, `FLASHES`, `SFX` y `MUSICA_TRAMOS`.

---

## 1. Qué hacen los scripts de referencia (base del motor)

`render_v2_1.py` (412 líneas) y `render_v1.py` (242 líneas) ya resuelven casi todo el "motor épico":

| Concepto del script | Qué hace | Se convierte en el JSON en… |
|---|---|---|
| `MUSICA_TRAMOS` `(inicio, fin, T)` | Reedita la canción por secciones (intro, build, break, drop) en compases de 2 s | `audio.music.edits[]` |
| `GRUPOS[].shots` con `S(src, ss, d, vel, ramp, z, px, sh, freeze, black, blur, dark)` | Tomas con velocidad, speed ramp, zoom/pan (`zoompan`), shake, congelado, desenfoque y fundido | `timeline.groups[].shots[]` |
| `beats(lista, d=0.5)` | Montaje de una toma por beat (120 BPM, 0.5 s = 15 frames) | Tomas con `dur_beats: 1` |
| `trans=("pixelize", 0.3)` → `xfade` | Transiciones entre grupos | `groups[].transition` |
| `TEXTOS` + `OVERLAYS` `(clave, T0, T1, anim, y)` | Texto cinético: PNG hechos con Pillow (sombra, glow) animados con punch, slide, fade o slam | `overlays[]` |
| `FLASHES (T, intensidad)` | Destellos blancos en los golpes | `fx.flashes[]` (o generados con `on_beats`) |
| `SFX (tipo, T)` | whoosh, hit, riser y boom sintetizados | `audio.sfx[]` |
| `VW, VH = 1920x780` + barras | Letterbox cinemascope 2.46:1 | `format.letterbox` |
| `loudnorm=I=-14:TP=-1.5` | Masterización de volumen | `audio.master.lufs` |
| `--grupo N` / `--final` | Vuelve a renderizar solo un grupo y reensambla (caché) | Render incremental por hash de grupo |

**Conclusión:** el motor de plantillas no se empieza de cero. La plantilla "épico" sale de refactorizar este script. "Comercial" y "ejecutivo" son el mismo motor con otros valores por defecto: cortes más lentos, sin shake, tipografía corporativa y lower-thirds.

---

## 2. Investigación A: Higgsfield

### 2.1 ¿Existe una API pública? **Sí, con límites (parcial)**

| Aspecto | Hallazgo | Fuente |
|---|---|---|
| Plataforma | "Open Higgsfield": `open.higgsfield.ai` (antes `cloud.higgsfield.ai`, que ahora redirige con 301) y la consola `console.higgsfield.ai` [V] | https://open.higgsfield.ai/ · https://docs.higgsfield.ai/docs |
| Base URL | `https://api.higgsfield.ai` [V] | https://docs.higgsfield.ai/docs/authentication.md |
| Autenticación | Header `Authorization: Key <KEY_ID>:<KEY_SECRET>`. Las credenciales se crean en la consola. Todavía acepta los headers heredados `hf-api-key`/`hf-secret`. Un error de credenciales responde 401 [V] | ídem |
| Modelo de ejecución | Asíncrono: se envía la petición al endpoint del modelo, se consulta `GET /requests/{id}/status` o se espera un **webhook**. Permite cancelar si está en cola, subir archivos (`upload`), **estimar** el costo antes de enviar e incluir un `Idempotency-Key` [V] | https://docs.higgsfield.ai/docs/api-reference/overview.md |
| SDK | Python: `pip install higgsfield-client`, variables `HF_KEY="key:secret"` o `HF_API_KEY`/`HF_API_SECRET`, uso síncrono y asíncrono, licencia Apache-2.0. Ejemplo: `higgsfield_client.subscribe('bytedance/seedream/v4/text-to-image', arguments={...})`. También hay SDK de TypeScript y una "Agent API" [V] | https://github.com/higgsfield-ai/higgsfield-client |
| Facturación | Saldo en USD, prepago (mínimo **5 USD**), cobro por segundo de video o por imagen. **Separado** de la suscripción web: "Your plan, credits, and Unlimited access exist only on the website; the API runs on its own account balance" [V] | https://higgsfield.ai/creator-hub/help-center/integrations/what-is-the-higgsfield-api |
| Cobros en caso de fallo | Las peticiones fallidas o moderadas (NSFW) no se cobran. Las canceladas antes de empezar se reembolsan. Los créditos caducan al año [V] | https://docs.higgsfield.ai/docs/concepts/billing-and-retention.md |
| Retención | Los resultados están disponibles **al menos 7 días**. Hay que descargarlos [V] | ídem |
| Límites | Por **concurrencia**, variable según la cuenta y el modelo. Ejemplo de error: "Maximum number of concurrent requests (4)", con respuesta 400. No devuelve headers `Retry-After`, así que hay que usar un semáforo y backoff con jitter [V] | https://docs.higgsfield.ai/docs/concepts/rate-limits.md |
| Tiempo de generación | Unos 45 s por petición en promedio (Soul i2i en WaveSpeed) y clips de 5 a 15 s [S]. En la práctica hay que planear **de 1 a 5 min por toma de video** [NV] | https://wavespeed.ai/models/higgsfield/soul/image-to-image · https://videogenapi.com/higgsfield-api |
| Uso comercial | Higgsfield no reclama la propiedad de lo que subes ni de lo que genera. Se puede usar en anuncios y con clientes, en planes gratis y de pago (el plan gratis puede llevar marca de agua). **Ojo:** por defecto usa tu contenido para entrenar sus modelos; solo Enterprise lo excluye. Tampoco permite usar sus resultados para entrenar otros modelos sin permiso escrito [V] | https://higgsfield.ai/creator-hub/help-center/account/who-owns-my-generations-and-can-i-use-them-commercially · https://higgsfield.ai/terms-of-use-agreement |

### 2.2 Catálogo de la API (29-sep-2026, precios con descuento promocional, **cambian seguido**) [V]

Fuente: https://open.higgsfield.ai/ y https://open.higgsfield.ai/explore

| Modelo (id) | Tipo | USD/s | Notas |
|---|---|---|---|
| `kling-video/v3.0` (Kling 3.0) | texto/imagen → video | **0.0462** (-45 %) | Multi-shot, hasta 15 s. **Mejor relación costo/calidad para animar sprites** [NV sobre la calidad con pixel art] |
| `alibaba/wan-3.0` | t2v con audio nativo | **0.025** (-50 %) | El más barato, hasta 30 s |
| `alibaba/wan-3.0-prime` | t2v | 0.0476 | hasta 30 s |
| Wan 2.7 | t2v | 0.05 | "Consistent characters across scenes" |
| `bytedance/seedance-2.5` | t2v | 0.144 | hasta 30 s |
| Seedance 2.0 | t2v | 0.0985 | 4K, hasta 15 s |
| `minimax/h3` | t2v | 0.091 | 2K |
| `lightricks/ltx-2.5/fast` / Pro | t2v | 0.09 / 0.12 | **Los únicos con controles de cámara explícitos en el catálogo** |
| `xai/grok-imagine-video/v1.5` | t2v | 0.08 | 1080p |
| `higgsfield/cinema-studio/4.0` | t2v | 0.2057 | "Automatic scene direction", hasta 30 s. Candidato para **intros cinemáticas** |
| `higgsfield/genjutsu` | motion transfer (video → video) | 0.159 | Conserva el movimiento y la cámara del video de origen |
| `higgsfield-ai/soul/v2` | imagen | 0.0032 /img | retrato/moda |
| Ideogram 4.0 / Recraft 4.1 / Z-Image Turbo | imagen | 0.03 / 0.035 / 0.015 | Útiles para fondos y key art |

**Lo que NO aparece en la API** [NV, por ausencia en la documentación consultada]: **Soul ID** (personaje entrenado y consistente), los **más de 100 presets de cámara** de Cinema Studio en la web (https://higgsfield.ai/blog/sould-id-best-character-consistency describe esas funciones en la app web), **DoP** como producto de la web, lipsync y Veo. Aunque la página de ayuda cita "Soul Cinema, DoP" en el catálogo, la página explore no los listaba ese día. **Hay que confirmarlo en la consola** con una cuenta real.

**Consecuencia para el diseño:** la app no debe depender de Higgsfield. Lo correcto es un **adaptador de "proveedor generativo"** con una interfaz común (`submit`, `poll`, `download`, `estimate`) y tres implementaciones: Higgsfield, fal.ai y Google (Veo). Con eso se puede cambiar de proveedor según el precio o la calidad.

### 2.3 Alternativas con API (precio aproximado por segundo de video)

| Proveedor / modelo | USD/s | Marca | Fuente |
|---|---|---|---|
| Higgsfield → Kling 3.0 | 0.046 (promo) | [V] | open.higgsfield.ai |
| Kling API oficial | desde ~0.075 (Kling 3.0) | [S] | https://kling.ai/dev/pricing · https://renderful.ai/blog/kling-api-pricing |
| fal.ai → Kling 3.0 Pro i2v | 0.112 sin audio, 0.168 con audio | [S] | https://fal.ai/models/fal-ai/kling-video/v3/pro/image-to-video |
| fal.ai → Wan 2.5 | ~0.05 | [S] | https://www.teamday.ai/blog/ai-api-pricing-comparison-2026 |
| Runway API Gen-4 Turbo / Gen-4.5 | 0.05 / 0.12 (1 crédito = 0.01 USD, recarga mínima de 10 USD) | [S] | https://apiframe.ai/guides/runway-api-guide |
| Google Veo 3.1 (Gemini API) | 0.40 estándar, Fast 0.10 a 0.12, Lite ~0.03, 4K 0.60 | [S; la página oficial es https://ai.google.dev/gemini-api/docs/pricing y **hay que confirmarlo ahí**] | https://ai.google.dev/gemini-api/docs/pricing |
| Luma Ray 2 | ~0.08 a 0.19 (unos 0.95 USD por 5 s en 1080p) | [S] | https://lumalabs.ai/api · https://www.eesel.ai/blog/luma-ai-pricing |
| Replicate (Wan y otros) | 0.07 a 0.25 | [S] | https://replicate.com/pricing |

**Video generativo local** (Wan o LTX en tu propia GPU): **no es práctico con 4 GB de VRAM** [NV: esos modelos piden en general 8 a 24 GB]. Descartado para esta máquina.

---

## 3. Investigación B: stack por función

Plataforma: Windows 11 con RTX 3050 de 4 GB. "GPU" significa CUDA en esta tarjeta; "CPU" significa que funciona sin GPU, más lento.

| Herramienta | Función de CapCut/AE que cubre | Licencia | Windows local | Notas |
|---|---|---|---|---|
| **ffmpeg** (filtros `xfade`, `zoompan`, `setpts`, `minterpolate`, `lut3d`, `colorbalance`, `eq`, `overlay`, `drawtext`, `subtitles`/`ass`, `loudnorm`, `afade`, `chromakey`, `boxblur`, `vidstab*`) | Cortes, velocidad, transiciones, Ken Burns, color/LUT, chroma, subtítulos quemados, mezcla y normalización de audio | LGPL/GPL (la build con libx264 y vid.stab es GPL). Para **uso interno no hay problema**; solo importa si se distribuye el binario | CPU, con codificación por **NVENC** (`h264_nvenc`) verificada en esta máquina | Ya es la base del tráiler |
| **Pillow** (y opcionalmente **skia-python**) | Texto cinético, títulos, glow, sombras, key art y mosaicos | HPND (Pillow) / BSD (Skia) | CPU | Enfoque actual: PNG + `overlay` animado |
| **Remotion** (React) | Motion graphics tipo AE: textos animados complejos, gráficas, lower-thirds, plantillas de marca | **Licencia especial**: gratis para personas y empresas de **hasta 3 empleados**; si no, "Company License" (unos 25 USD por asiento al mes; los renders se cobran aparte) [S] | Node + Chrome headless; render por CPU | https://www.remotion.dev/docs/license/pricing · **la empresa probablemente necesita la licencia de pago** |
| **Motion Canvas** (TypeScript) | Igual que arriba, orientado a animaciones con código | MIT [NV: recuerdo; hay que confirmarlo en el repo] | Node; exporta secuencia de imágenes o video | Alternativa gratuita a Remotion. Menos pensado para render por lotes o de forma "headless" |
| **faster-whisper** (CTranslate2) / Whisper | Subtítulos automáticos, transcripción y detección de silencios hablados | MIT | **GPU** (con 4 GB caben los modelos small/medium en int8 y large-v3 int8 con lo justo [NV]) o CPU | Timestamps por palabra, que permiten subtítulos animados "estilo CapCut" |
| **rembg** (u2net / BiRefNet / isnet) | Quitar fondo de imagen (sprites, fotos, logo) | MIT (los pesos tienen su propia licencia, en general Apache/MIT) | CPU / GPU (onnxruntime) | Por fotograma sirve, pero parpadea en video |
| **MediaPipe** (Selfie/Image Segmentation) | Quitar fondo de personas en video en tiempo real | Apache-2.0 | CPU (muy rápido) | Calidad media y solo personas |
| **RobustVideoMatting (RVM)** | Quitar fondo de personas en video, con coherencia temporal | **GPL-3.0** | GPU (liviano) o CPU | Mejor que MediaPipe en cabello y bordes. GPL no importa si es solo de uso interno |
| **SAM 2** (Meta) | "Seleccionar objeto y seguirlo" (máscara de cualquier objeto en video) | Apache-2.0 | GPU: los modelos tiny/small caben en 4 GB [NV]; en CPU es muy lento | Lo más cercano a Roto Brush de AE |
| **OpenCV** (trackers CSRT/KCF, optical flow) | Tracking de movimiento (pegar texto o sticker a un objeto) y estabilización manual | Apache-2.0 | CPU (opcionalmente CUDA) | Para pegar texto a un objeto se combina con SAM 2 |
| **vid.stab** (`vidstabdetect`/`vidstabtransform` dentro de ffmpeg) | Estabilización | GPL-2.0 | CPU | Ya viene en ffmpeg si se compiló con `--enable-libvidstab` [NV: hay que revisar la build instalada] |
| **librosa** | BPM, beats, onsets, secciones de la música y energía | ISC | CPU | Automatiza lo que en el tráiler medí a mano (120 BPM, primer beat en 0.05 s) |
| **aubio** | Beat y onsets en tiempo real, muy rápido | **GPL-3.0** | CPU | Alternativa; librosa basta |
| **PySceneDetect** | Detección de cortes o escenas en el material crudo | BSD-3 | CPU (usa OpenCV) | Detectores de contenido, adaptativo y de umbral |
| **Real-ESRGAN** | Mejorar resolución (upscaling) | BSD-3 | GPU (con tiles en 4 GB) / ncnn-vulkan portable | Útil para sprites pequeños antes de animarlos |
| **RIFE** (Practical-RIFE) | Interpolación de fotogramas: cámara lenta suave | MIT [NV sobre el fork concreto] | GPU | Mejor cámara lenta que `setpts` solo |
| **Kokoro-82M** (TTS) | Voz en off local, **incluye español** | Apache-2.0 [S] | CPU / GPU (muy liviano) | https://huggingface.co/hexgrad/Kokoro-82M. Hay que probar la calidad del acento mexicano [NV] |
| **Piper** (OHF-Voice/piper1-gpl) | TTS local rápido, voces es_MX | **GPL-3.0** desde 2025 (antes MIT) [S] | CPU | https://github.com/OHF-Voice/piper1-gpl |
| **ElevenLabs / Azure / Google TTS** (API) | Voz en off de calidad "comercial", clonación | Comercial y de pago [NV sobre precios] | Nube | Para voz de marca vale la pena pagarlo |
| **LUTs `.cube`** (`lut3d` de ffmpeg) | Filtros y color grading "tipo CapCut" | Depende de cada LUT (hay packs gratuitos con licencia comercial) | CPU | Se incluye un set curado por plantilla |
| **Demucs** (opcional) | Separar voz y música (ducking y limpieza) | MIT | GPU/CPU | Solo si se mezcla material con voz |

---

## 4. Investigación C: CapCut y After Effects → factibilidad por código

Leyenda: 🟢 **fácil** (días, con herramientas probadas) · 🟡 **con esfuerzo** (semanas o calidad variable) · 🔴 **no práctico** (mejor hacerlo a mano en AE/CapCut o con IA generativa).

| Función | Herramienta | Nivel |
|---|---|---|
| Cortar, recortar, reordenar y quitar tramos muertos | ffmpeg + análisis (movimiento y silencio) | 🟢 |
| Corte al ritmo (beat-sync) | librosa + motor | 🟢 (ya hecho a mano en el tráiler) |
| Velocidad constante, speed ramp y congelado | `setpts`, tramos y `tpad`/`loop` | 🟢 (ya hecho) |
| Cámara lenta suave | RIFE | 🟡 |
| Transiciones (fade, wipe, pixelize, zoom, glitch) | `xfade` (unas 50 integradas) + shaders propios | 🟢 básicas / 🟡 personalizadas |
| Zoom, pan, Ken Burns y shake | `zoompan` y expresiones (ya hecho) | 🟢 |
| Texto animado y títulos cinéticos | Pillow + overlay (ya hecho) / Remotion | 🟢 presets / 🟡 animación por letra |
| Subtítulos automáticos con estilo (palabra resaltada) | faster-whisper + ASS (libass) | 🟢 |
| Plantillas de marca (logo, colores, lower-thirds, cierre) | Motor + Pillow/Remotion | 🟢 |
| Filtros y LUTs, corrección de color básica | `lut3d`, `eq`, `colorbalance` | 🟢 |
| Auto-reframe 16:9 → 9:16 siguiendo al sujeto | detección (MediaPipe/YOLO) + recorte suavizado | 🟡 |
| Quitar fondo de personas | RVM / MediaPipe | 🟡 (bien en personas, regular en bordes) |
| Quitar fondo de cualquier objeto o sprite | rembg (imagen) / SAM 2 (video) | 🟢 imagen / 🟡 video |
| Chroma key (pantalla verde) | `chromakey`/`colorkey` + despill | 🟢 |
| Estabilización | vid.stab | 🟢 |
| Tracking (pegar texto o sticker a un objeto) | OpenCV CSRT / SAM 2 + transformaciones | 🟡 |
| Música: ducking, fades, loudness y SFX | ffmpeg (`sidechaincompress`, `loudnorm`) + banco de SFX | 🟢 |
| Voz en off (TTS) | Kokoro/Piper local o ElevenLabs | 🟢 |
| Reducción de ruido de voz | `afftdn`/`arnndn` (ffmpeg) / Demucs | 🟢 / 🟡 |
| Upscaling | Real-ESRGAN | 🟢 (lento) |
| Stickers, emojis y GIFs animados | overlay de PNG/APNG/WebM con alfa | 🟢 |
| Efectos "IA" de CapCut (estilo anime, cara expresiva, lipsync) | APIs generativas (Higgsfield, fal) | 🟡 (costo por segundo y calidad variable) |
| Animar personajes desde sprites | Kling/Wan image-to-video vía API | 🟡 [NV: el pixel art suele "derretirse"; hay que probar] |
| Máscaras a mano y rotoscopia fina (Roto Brush) | SAM 2 aproxima | 🟡 a 🔴 (sin corrección manual no es perfecto) |
| Motion graphics complejas (formas, trayectorias, easing por keyframe) | Remotion / Motion Canvas | 🟡 (cada plantilla se programa) |
| Expresiones de AE y rigs (Duik) | — | 🔴 |
| 3D con cámara, luces y extrusión (Element 3D, Cinema 4D Lite) | Blender por script (bpy) sería la vía | 🔴 para esta app |
| Motion tracking con cámara 3D (camera tracker) | — | 🔴 |
| Partículas avanzadas (Trapcode) | Shaders / partículas 2D simples sí | 🟡 simple / 🔴 avanzado |
| Editor visual de timeline con arrastrar y soltar | Construirlo en la UI | 🟡 a 🔴 (proyecto grande; hay que evitarlo en el MVP y editar por JSON o chat) |

**Mensaje honesto para el usuario:** la app puede llegar a un **nivel "CapCut automático"** muy alto y a un **nivel "After Effects por plantillas"**, es decir, animaciones de marca que se programan una vez y se reutilizan. No reemplaza el trabajo artesanal de AE (3D, rotoscopia fina, expresiones). Para eso está el video generativo o seguir usando AE en casos puntuales.

---

## 5. Investigación D: arquitectura propuesta

### 5.1 ¿App local o web? **Local (Windows), con UI web en localhost**

| Criterio | Local | Web (servidor) |
|---|---|---|
| Material crudo de varios GB | ✅ Se lee del disco | ❌ Hay que subirlo (lento y con costo de almacenamiento) |
| GPU para whisper, SAM 2 y RIFE | ✅ La RTX 3050 ya está | ❌ Servidor con GPU: 0.5 a 1.5 USD/h [NV] |
| Render con ffmpeg y NVENC | ✅ Gratis | 💲 Cómputo |
| Colaboración multiusuario | ❌ Una persona por máquina | ✅ |
| Llaves de API (Claude, Higgsfield) | Se guardan en el equipo (Windows Credential Manager / `.env`) | Se guardan en el servidor (mejor para muchos usuarios) |
| Tiempo de desarrollo | ✅ Menor | ❌ Más: auth, colas, almacenamiento, despliegue |

**Recomendación:** app local. El backend va en **Python (FastAPI)** y la UI es **web local** (React + Vite, o algo más simple como HTMX) abierta en el navegador, con la opción de empaquetarla después con **Tauri** o **pywebview** como un .exe. Así se reutiliza todo el código Python del tráiler y la UI puede migrar a web en el futuro sin reescribirla.

### 5.2 Componentes

```
┌───────────────────────── UI (navegador, localhost) ─────────────────────────┐
│ Cuestionario → Biblioteca de medios → Plan (vista previa) → Ajustes (chat)  │
└──────────────────────────────────┬───────────────────────────────────────────┘
                                   │ REST + WebSocket (progreso)
┌──────────────────────────── Backend FastAPI ─────────────────────────────────┐
│ 1. Ingesta: copia/proxy 540p, ffprobe, hash                                  │
│ 2. Analizador (sin LLM): PySceneDetect, librosa, movimiento/silencio,        │
│    mosaicos (contact sheets), whisper opcional → analysis.json               │
│ 3. Planificador: resume analysis.json + cuestionario → Claude → plan.json    │
│    (validado con JSON Schema; ajustes = JSON Patch)                          │
│ 4. Motor de render: plantillas (epico/comercial/ejecutivo) → ffmpeg          │
│    (grupos cacheados por hash, preview 540p rápido, final 1080p NVENC)       │
│ 5. Generativo: adaptador Higgsfield / fal / Veo (cola, costo estimado,       │
│    aprobación del usuario antes de gastar)                                   │
│ 6. Assets: fuentes, LUTs, SFX, logos, paletas por marca (brand kit)          │
│ Cola de trabajos (proceso local, p.ej. `huey`/`rq`-lite o asyncio)           │
└──────────────────────────────────────────────────────────────────────────────┘
Proyecto en disco:  MiProyecto/ {media/, proxies/, analysis.json, plan.json,
                    plan.history/ (versiones), cache/, renders/}
```

### 5.3 Flujo del cuestionario

1. **Tipo de video:** tráiler épico / comercial / ejecutivo / reel social. Esto define la plantilla y sus valores por defecto.
2. **Formato y duración:** 16:9, 9:16 o 1:1; 15, 30, 60 o 90 s o "libre". Con letterbox o sin él.
3. **Mensajes:** de 3 a 8 frases clave en orden (p. ej. "SALTA", "CADA NIVEL ES ÚNICO"), además de un CTA y un texto de cierre.
4. **Marca:** nombre, logo (PNG), colores (se extraen del logo de forma automática y se pueden editar), tipografía y un brand kit guardado para reutilizarlo.
5. **Música:** subir una pista (se analizan BPM y secciones) o elegirla de la biblioteca. Tipo de energía: tensa, épica o corporativa.
6. **Material crudo:** arrastrar videos e imágenes. Opcionalmente, marcar "momentos obligatorios" (timestamps).
7. **Voz y subtítulos:** ninguno / subtítulos del audio / voz en off TTS con un guion.
8. **Generativo (opcional):** qué tomas faltan (p. ej. "intro cinemática", "animar al personaje X desde este sprite"), con un **presupuesto máximo en USD** y un modelo preferido.
9. **Confirmar:** muestra el costo estimado (Claude + generativo) y el tiempo antes de ejecutar.

### 5.4 Qué recibe Claude (sin mandar video)

El análisis local se **resume en texto compacto**. Claude nunca recibe el video:

- La lista de escenas: `{id, src, t0, t1, motion: 0-1, brightness, dominant_colors, tag?}`. Unos 25 tokens por escena.
- La música: BPM, offset del primer beat, secciones `[{t0, t1, tipo: intro|build|break|drop|outro, energía}]` y golpes fuertes.
- El cuestionario y el catálogo de plantillas y efectos disponibles (enums).
- *(Opcional, v2)* De 10 a 20 **mosaicos** (contact sheets) como imágenes, para que Claude "vea" el contenido y etiquete las escenas. Suma unos 1,500 tokens por imagen [NV].

### 5.5 Formato del plan de edición (JSON), ejemplo concreto

```json
{
  "schema": "de-editplan/1.0",
  "project": "Trailer Obra Maestra",
  "template": "epico",
  "format": { "w": 1920, "h": 1080, "fps": 30, "letterbox": { "content_h": 780 } },
  "duration_s": 81.0,
  "brand": {
    "name": "OBRA MAESTRA",
    "logo": "assets/logo_demo.png",
    "colors": { "primary": "#FFD23F", "text": "#FFFFFF", "bg": "#000000" },
    "font_title": "Segoe UI Black"
  },
  "music": {
    "file": "media/eme_ene_8bit.wav",
    "bpm": 120, "first_beat_s": 0.05,
    "edits": [
      { "src_in": 10.05, "src_out": 16.05, "at": 0.0,  "label": "arranque" },
      { "src_in": 24.05, "src_out": 40.05, "at": 6.0,  "label": "build" },
      { "src_in": 48.05, "src_out": 72.05, "at": 30.0, "label": "drop" }
    ]
  },
  "timeline": [
    {
      "id": "g1", "label": "arranque tenso",
      "transition_in": { "type": "fade", "dur": 0.5 },
      "shots": [
        { "id": "s1", "scene": "B#041", "src_in": 186.0, "dur": 3.5,
          "speed": 0.6, "zoom": [1.05, 1.25], "pan_x": [0, 0.3] }
      ]
    },
    {
      "id": "g3", "label": "drop",
      "transition_in": { "type": "fadewhite", "dur": 0.2 },
      "shots": [
        { "id": "s20", "scene": "B#012", "src_in": 100.3, "dur": 6, "speed": 2.5,
          "zoom": [1.15, 1.04], "shake": 40 },
        { "id": "s21", "pattern": "one_per_beat", "beats": 1,
          "scenes": ["A#003", "B#025", "B#057", "B#060"], "zoom": [1.10, 1.02], "shake": 26 },
        { "id": "s30", "gen": "gen1", "dur": 4 }
      ]
    }
  ],
  "overlays": [
    { "id": "t1", "text": "NUNCA JUGARÁS", "style": "title_xl", "at": 30.0, "until": 31.5,
      "anim": "slam", "pos": "center" },
    { "id": "t2", "text": "DOS VECES", "style": "title_xl", "color": "primary",
      "at": 32.0, "until": 34.0, "anim": "punch", "pos": "center" },
    { "id": "logo_end", "asset": "brand.logo", "at": 76.0, "until": 81.0, "anim": "fade", "pos": "center" }
  ],
  "fx": {
    "flashes": { "on": "downbeats", "range": [30, 54], "intensity": 0.45,
                 "extra": [{ "at": 30.0, "intensity": 1.0 }] },
    "lut": "luts/epico_teal_orange.cube"
  },
  "audio": {
    "sfx": [ { "type": "riser", "at": 27.5 }, { "type": "boom", "at": 30.0 } ],
    "voiceover": null,
    "master": { "lufs": -14, "true_peak": -1.5 }
  },
  "generative": [
    { "id": "gen1", "provider": "higgsfield", "model": "kling-video/v3.0",
      "mode": "image-to-video", "input_image": "media/sprite_obrero.png",
      "prompt": "8-bit construction worker character running and jumping across scaffolding, side view, smooth pixel-art animation, dramatic sunset sky, camera slowly tracking right",
      "duration_s": 5, "aspect": "16:9", "max_cost_usd": 0.50, "status": "pending" }
  ],
  "subtitles": null
}
```

**Reglas del formato:**
- Todos los tiempos van en segundos de salida (`at`). Las tomas se encadenan por `dur`. `pattern: one_per_beat` se expande en el motor, sin gastar tokens.
- `scene` apunta a los ids de `analysis.json`. El motor **valida** que `src_in + dur*speed` quede dentro de la escena. Si no, lo recorta y avisa.
- **Los ajustes son un JSON Patch (RFC 6902).** Por ejemplo, ante "haz el drop más rápido y cambia el texto 2 a 'SIEMPRE NUEVO'", Claude devuelve:
  `[{"op":"replace","path":"/timeline/1/shots/1/beats","value":0.5},{"op":"replace","path":"/overlays/1/text","value":"SIEMPRE NUEVO"}]`.
  Así el plan no se regenera, cada cambio se puede deshacer y se guarda en `plan.history/`.
- El motor vuelve a renderizar solo los grupos cuyo hash cambió (como hoy hace `--grupo N`).

### 5.6 Estimación de tokens y costo de Claude API

Precios por millón de tokens (MTok), tomados de la referencia actual del SDK de Claude (caché al 24-jun-2026). La lectura de caché cuesta aproximadamente el 10 % del input (el valor exacto de Opus 5.5 es 0.20 USD). **Hay que confirmarlos en https://www.anthropic.com/pricing antes de presupuestar.**

| Modelo | Input USD/MTok | Output USD/MTok |
|---|---|---|
| `claude-haiku-4-5-20251001` | 1.00 | 5.00 |
| `claude-sonnet-5` | 2.00 | 10.00 |
| `claude-opus-5-5` | 4.00 | 20.00 |

Consumo estimado [NV, medirlo en el MVP con `usage`] para un video de 60 a 90 s con unas 250 escenas analizadas:

| Llamada | Input | Output (incluye razonamiento) | Haiku 4.5 | Sonnet 5 | Opus 5.5 |
|---|---|---|---|---|---|
| Plan inicial (system + esquema ~5k, escenas ~7k, música ~1k, cuestionario ~1k, catálogo ~1k) | ~15k | ~10k | ~0.07 USD | **~0.13 USD** | ~0.26 USD |
| + mosaicos (opcional, 15 imágenes) | +~22k | — | +0.02 | +0.04 | +0.09 |
| Ajuste por chat (prefijo en caché, devuelve JSON Patch) | ~16k (casi todo en caché) + 200 | ~1–2k | <0.01 | **~0.01–0.02** | ~0.03–0.04 |
| Prompts para el generativo (dentro del plan o en una llamada aparte) | ~2k | ~1k | <0.01 | ~0.01 | ~0.03 |

**Por video completo con 10 ajustes: unos 0.30 USD con Sonnet 5.** Recomiendo **Sonnet 5 por defecto**, Opus 5.5 como opción "calidad máxima" para el plan inicial y Haiku 4.5 para tareas menores: etiquetar escenas o traducir textos. Usar *structured outputs* (`output_config.format`) con el JSON Schema del plan garantiza que el JSON salga válido.

### 5.7 Costo del generativo por video

| Escenario | Modelo | Cálculo | USD |
|---|---|---|---|
| 5 tomas de 5 s (animar sprites) | Higgsfield Kling 3.0 (promo) | 25 s × 0.0462 | **~1.16** |
| Ídem, sin la promoción | Kling vía fal (Pro i2v) | 25 s × 0.112 | ~2.80 |
| Intro cinemática de 10 s | Higgsfield Cinema Studio 4.0 | 10 × 0.2057 | ~2.06 |
| Intro de 8 s de calidad máxima con audio | Veo 3.1 estándar | 8 × 0.40 | ~3.20 |
| Pruebas y descartes (factor realista ×3) | — | — | **de 3 a 15 USD por video** [NV] |

La app debe mostrar el costo estimado (Higgsfield tiene un endpoint *estimate*), pedir aprobación y llevar un **tope mensual**.

### 5.8 Fases de desarrollo

Esfuerzo en semanas de 1 desarrollador trabajando con Claude Code [NV: estimación].

| Fase | Alcance | Resultado verificable | Esfuerzo |
|---|---|---|---|
| **F0: Motor desde el JSON** | Refactorizar `render_v2_1.py` en un paquete `deveyes.render` que lea `plan.json` (esquema 1.0), con caché por grupo y preview 540p con NVENC. Convertir a mano el tráiler actual en `plan.json` | El tráiler v2.1 sale **idéntico** desde el JSON | 1–1.5 sem |
| **F1: MVP** | Cuestionario (UI local), ingesta y proxies, analizador (PySceneDetect, librosa, movimiento), llamada a Claude con structured outputs, validación, plantilla **épico**, ajustes con JSON Patch, historial y deshacer | De material crudo a tráiler en unos 15 min sin tocar código | 3–4 sem |
| **F2: Plantillas y "CapCut básico"** | Plantillas **comercial** y **ejecutivo**, formatos 9:16/1:1, brand kit, LUTs, subtítulos con faster-whisper (estilo palabra), TTS con Kokoro, SFX y ducking | 3 tipos de video y reels verticales con subtítulos | 3–4 sem |
| **F3: Generativo** | Adaptador de proveedores (Higgsfield, fal, Veo), cola, estimación de costo y aprobación, prompts generados por Claude, rembg/Real-ESRGAN para preparar sprites, integración al timeline | "Anima este sprite" termina insertado en el video | 2–3 sem |
| **F4: "AE por plantillas"** | Motion graphics más ricos (Remotion con licencia o Motion Canvas), animación de texto por letra, auto-reframe, tracking OpenCV/SAM 2, RIFE, quitar fondo en video (RVM) | Lower-thirds y títulos de nivel "agencia", y texto que sigue objetos | 4–6 sem |
| **F5 (opcional): Editor visual** | Timeline editable en la UI (arrastrar tomas, recortar) sincronizado con el JSON, instalador .exe (Tauri/pywebview) | Ajustes finos sin chat | 4–8 sem |

**Riesgos principales:** (1) la calidad de los planes de Claude en videos que no son gameplay; se mitiga con plantillas estrictas y ejemplos few-shot. (2) Los 4 GB de VRAM limitan SAM 2, whisper-large y RIFE en 4K. (3) Precios y catálogo del generativo muy volátiles; se mitiga con el adaptador. (4) La licencia de Remotion si la empresa tiene más de 3 empleados. (5) Los derechos de la música y de los modelos generativos: Higgsfield entrena con tu contenido salvo en Enterprise.

---

## 6. Preguntas abiertas para el usuario

1. **¿Quién va a usar la app?** Solo tú en esta laptop, o varias personas o equipos. Esto decide entre local y web a mediano plazo.
2. **¿Cuántos empleados tiene la empresa?** Si son más de 3, Remotion requiere licencia de pago. La alternativa es Motion Canvas o seguir con Pillow.
3. **¿Qué formatos importan más?** Tráiler 16:9, reels 9:16, presentaciones ejecutivas. ¿En qué orden?
4. **¿Hay otra PC con más GPU?** La laptop tiene una RTX 3050 de 4 GB. Con 8 GB o más se abren SAM 2 y RIFE a mayor resolución y whisper-large.
5. **Presupuesto mensual para generativo y API:** ¿un tope, por ejemplo 20 o 50 USD al mes?
6. **Higgsfield:** ¿ya tienes una suscripción web? Se cobra aparte de la API. ¿Te interesan Soul ID y los presets de cámara? Parecen exclusivos de la web; lo confirmo con una cuenta de API (mínimo 5 USD).
7. **Contenido y privacidad:** ¿te importa que Higgsfield use tus sprites para entrenar (salvo con plan Enterprise)? Si te importa, conviene fal o Google.
8. **Voz en off:** ¿con voz sintética local gratuita (Kokoro/Piper, calidad media) o con un servicio de pago de voz de marca (ElevenLabs)?
9. **Música:** ¿siempre vendrá de ustedes (pistas propias como la de *musica ejemplo*) o hace falta una biblioteca con licencia?
10. **Idioma de la interfaz y los textos:** ¿solo español o también inglés?

---

## 7. Fuentes (consultadas el 29-sep-2026)

- Higgsfield API, documentación: https://docs.higgsfield.ai/docs · https://docs.higgsfield.ai/docs/llms.txt
- Autenticación: https://docs.higgsfield.ai/docs/authentication.md
- Referencia de la API: https://docs.higgsfield.ai/docs/api-reference/overview.md
- Facturación y retención: https://docs.higgsfield.ai/docs/concepts/billing-and-retention.md
- Límites: https://docs.higgsfield.ai/docs/concepts/rate-limits.md
- Catálogo y precios: https://open.higgsfield.ai/ · https://open.higgsfield.ai/explore
- SDK de Python: https://github.com/higgsfield-ai/higgsfield-client
- API vs. suscripción: https://higgsfield.ai/creator-hub/help-center/integrations/what-is-the-higgsfield-api
- Propiedad y uso comercial: https://higgsfield.ai/creator-hub/help-center/account/who-owns-my-generations-and-can-i-use-them-commercially · https://higgsfield.ai/terms-of-use-agreement
- Soul ID (web): https://higgsfield.ai/blog/sould-id-best-character-consistency
- Tiempos (secundario): https://wavespeed.ai/models/higgsfield/soul/image-to-image · https://videogenapi.com/higgsfield-api
- fal.ai Kling 3 Pro i2v: https://fal.ai/models/fal-ai/kling-video/v3/pro/image-to-video
- Kling API: https://kling.ai/dev/pricing · https://renderful.ai/blog/kling-api-pricing
- Runway API: https://apiframe.ai/guides/runway-api-guide
- Veo (Gemini API): https://ai.google.dev/gemini-api/docs/pricing
- Luma: https://lumalabs.ai/api · https://www.eesel.ai/blog/luma-ai-pricing
- Replicate: https://replicate.com/pricing · Comparativa: https://www.teamday.ai/blog/ai-api-pricing-comparison-2026
- Remotion, licencia: https://www.remotion.dev/docs/license/pricing · https://github.com/remotion-dev/remotion/blob/main/LICENSE.md
- Kokoro: https://huggingface.co/hexgrad/Kokoro-82M · Piper: https://github.com/OHF-Voice/piper1-gpl
- Precios de Claude: referencia del SDK de Claude (caché 2026-06-24); hay que confirmarlos en https://www.anthropic.com/pricing
- Licencias de ffmpeg, PySceneDetect, librosa, aubio, OpenCV, MediaPipe, SAM 2, RVM, Real-ESRGAN, faster-whisper, rembg, vid.stab y Demucs: de conocimiento previo, **sin verificar hoy** [NV]. Revisarlas en cada repositorio antes de distribuir.
