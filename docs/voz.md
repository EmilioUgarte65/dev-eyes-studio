# Voz del micrófono: detectar, separar, quitar y sincronizar

**Fecha:** 29-sep-2026 · **Paquete:** `videostudio/voz` · **Motor:** `videostudio/engine/audio.py` ·
**Dependencias:** `requirements-voz.txt`

Pedido: *"que detecte audios y pueda quitar el audio de los videos y sobreponerlo exactamente donde el
audio del micro está"*. Los videos crudos pueden traer narración o comentarios del micrófono mezclados con
el juego y la música, en una sola pista o en varias (OBS y la grabadora de Windows pueden guardar el micro
aparte). La app ahora:

1. **Detecta** las pistas de audio de cada fuente y los tramos con voz (VAD).
2. **Separa** la voz del juego y la música con Demucs cuando viene mezclada.
3. **Quita** el audio original (todo, o solo juego y música conservando la voz).
4. **Sobrepone la voz sincronizada**: cada toma lleva la voz de su fuente en el mismo instante que la
   imagen, aunque las tomas se corten y reordenen. También admite voz en off continua y ducking.
5. **Sincroniza un micrófono externo** (celular, grabadora) por correlación cruzada y reporta el desfase.
6. **Subtitula** con faster-whisper (SRT y overlays del plan).

---

## 1. Uso rápido

```powershell
cd "C:\Users\carlo\Videos\Dev-eyes Studio"
python -m pip install -r requirements-voz.txt

python -m videostudio.voz pistas     video.mp4                 # pistas + % de voz de cada una y cuál usar
python -m videostudio.voz detectar   video.mp4                 # tramos de voz (separa si hace falta)
python -m videostudio.voz separar    video.mp4 --pista 0       # voz.wav y resto.wav (caché)
python -m videostudio.voz sincro     video.mp4 celular.m4a     # desfase del micro externo en ms
python -m videostudio.voz quitar     video.mp4 --modo voz   --out solo_voz.mp4     # sin juego ni música
python -m videostudio.voz quitar     video.mp4 --modo resto --out sin_voz.mp4      # sin la voz
python -m videostudio.voz quitar     video.mp4 --modo nada  --out mudo.mp4
python -m videostudio.voz quitar     video.mp4 --modo pistas --out 2pistas.mp4     # voz y resto en 2 pistas
python -m videostudio.voz analisis   proyecto\analisis.json    # agrega la voz al análisis y al .llm.json
python -m videostudio.voz preparar   plan.json                 # precalcula las voces de un plan
python -m videostudio.voz subtitulos plan.json --srt salida.srt --plan-out plan_subs.json
```

`quitar` no recodifica la imagen (`-c:v copy`). Desde Python: `from videostudio.voz import ...`
(`listar_pistas`, `perfil_pistas`, `detectar_voz`, `separar`, `sincronizar`, `preparar_voz`,
`analizar_voz_fuente`, `compactar_voz`, `integrar_en_analisis`).

## 2. Cómo funciona

### 2.1 Pistas (`voz/pistas.py`)

- `listar_pistas` usa ffprobe: índice, códec, canales, frecuencia, duración y título (`handler_name`).
- `perfil_pistas` decodifica cada pista a 16 kHz y mide nivel, **fracción con voz** (VAD) y la correlación
  de envolventes entre pistas (una pista "mezcla" de OBS correlaciona fuerte con las otras).
- `elegir_pista_voz`:
  - Una sola pista → la voz viene mezclada → **separar**.
  - Varias → la de más voz. Si la de menos voz ("juego") casi no correlaciona con ella, es el **micrófono
    aislado** y se usa tal cual. Si no, se separa esa pista.
- **Alineación con el reloj del video.** Toda extracción aplica `filtro_alineacion`: si la pista de audio
  arranca después que el contenedor (`start_time` > 0), se rellena con silencio; si arranca antes, se
  recorta. Así el segundo *s* del WAV es el mismo segundo *s* que usa `-ss` en las tomas del motor.

### 2.2 VAD (`voz/vad.py`)

Orden en `auto`: **silero-vad** → **webrtcvad** → **energía**. Todos devuelven `[[t0, t1], ...]`.

- silero-vad 6.2 (red neuronal, CPU, umbral 0.5, mínimo 200 ms de voz y 150 ms de silencio).
- webrtcvad (cuadros de 30 ms, agresividad 2). Rápido, pero con música o juego de fondo marca todo como voz.
- Energía (numpy, sin dependencias): energía en la banda 250–3800 Hz, fracción de energía en esa banda,
  planitud espectral (descarta ruido), umbral adaptativo sobre el piso de ruido e histéresis.
- Post-proceso: une pausas menores de 0.35 s (**no corta a media frase**), descarta tramos menores de
  0.25 s y agrega 50 ms de margen.
- **Voz separada:** `detectar_voz_separada` exige que el tramo suene a voz en la pista separada **y** en la
  mezcla original. Demucs deja pasar a la voz algo de música con melodía (los leads 8-bit se parecen a
  una voz). Esta confirmación elimina esos falsos positivos y afina los bordes (ver §4).

### 2.3 Separación (`voz/separar.py`)

- **Demucs 4.1 `htdemucs`**, stem `vocals`. `resto = mezcla − voz`, exacto a nivel de muestra.
- **Por trozos y en streaming.** ffmpeg entrega el audio por un pipe y nunca se carga el archivo entero.
  Los trozos son de 30 s con 2 s de solape y se unen con un fundido cruzado lineal. Dentro de cada trozo,
  Demucs procesa ventanas de 7.8 s. La memoria queda acotada en unos 0.5 GB de VRAM en GPU o unos
  1–2 GB de RAM en CPU, sin importar la duración.
- **GPU:** si torch ve CUDA se usa. Si falta memoria, el trozo se reintenta en CPU. **En CPU se fijan 4
  hilos:** en el i5-12450H (4 P-cores + 4 E-cores), 4 hilos rinden 1.5 veces más que 8.
- Caché por hash (ruta, tamaño, mtime, pista, modelo y trozo) en `.cache/voz/separacion/`.

### 2.4 Limpieza (`voz/limpiar.py`)

- Reducción de ruido con `afftdn` de ffmpeg (defecto) o `noisereduce`, que usa como perfil de ruido lo
  que el VAD marcó como no-voz.
- **Compuerta** para voz separada: atenúa −40 dB fuera de los tramos de voz, con 150 ms de margen y rampas
  de 60 ms. Así se va la música que se coló en la voz.
- Normalización a **−16 LUFS** con `loudnorm` en 2 pasadas y modo lineal: una sola ganancia, sin bombeo.
- **Trampa encontrada:** `afftdn` **retrasa la señal 25 ms** (medio cuadro de análisis) en ffmpeg 8.1. Eso
  basta para desincronizar la voz. `retardo_filtro()` mide ese retardo al vuelo con un barrido y lo
  compensa (`atrim` + `apad`). Resultado: 0.00 ms.
- El pasa-altos de 70 Hz solo se aplica a micrófonos crudos, no a voz separada: su fase bajaba el SI-SDR de
  12.8 a 7.7 dB sin mejorar lo que se oye.

### 2.5 Micrófono externo (`voz/sincro.py`)

- **GCC-PHAT parcial:** correlación cruzada con el espectro blanqueado (exponente 0.75) sobre mono a 8 kHz
  filtrado a 150–3800 Hz, con interpolación parabólica del pico (resolución sub-muestra).
- `desfase_s` es el **segundo del video donde empieza el archivo externo**. Positivo significa que el
  celular empezó a grabar después.
- La **confianza** es la altura del pico sobre el siguiente pico a más de 50 ms. Se considera fiable si es
  ≥ 1.5.
- Funciona contra la mezcla del video, la pista del juego (por el eco del cuarto) o la pista del micro.

### 2.6 Voz en la línea de tiempo (`voz/mapeo.py` + `engine/audio.py`)

`colocaciones(plan)` replica la aritmética del motor de video:

- El grupo *i* empieza en `grupo.inicio`, que es donde arranca el xfade.
- Dentro del grupo, cada toma dura exactamente `round(dur·fps)/fps`.
- La toma *k* muestra la fuente en `[inicio, inicio + dur·velocidad]`.

`engine/audio.py` coloca la voz de esa fuente en ese mismo tramo, en esa posición de la salida:
`atrim` exacto a la muestra y `adelay` en muestras, con microfundidos de 12 ms en cada corte.

- **Velocidad ≠ 1:** con `voz.velocidad = "silenciar"` (defecto), la toma queda sin voz. Con `"atempo"`,
  la voz se acelera o frena sin cambiar el tono. Las rampas y los congelados siempre van sin voz.
- **Voz continua** (`voz.continua`): la narración `[desde, hasta]` de una fuente se coloca desde `en` sobre
  las tomas que haya. Donde se cruza con voz sincronizada, la reemplaza.
- **Audio original** (`voz.original.modo`): `ninguno` (defecto: se quita), `resto` (juego y música **sin**
  la voz, sincronizados igual) o `completo`.
- **Ducking** (`voz.ducking.modo`): `tramos` (defecto) baja la música y los SFX −12 dB con rampas de 0.25 s
  en los tramos del VAD llevados a la salida. Es predecible y no depende del nivel. `sidechain` usa
  `sidechaincompress` con la voz como señal de control. `ninguno` no baja nada.
- Mezcla final: `amix` de música (con ducking) + original + voz → fundido → `loudnorm` → ganancia (igual
  que en F0).
- **Retrocompatible:** sin la sección `voz`, `render_audio` genera exactamente el mismo filtro y la misma
  clave de caché que antes.

### 2.7 Subtítulos (`voz/subtitulos.py`)

- faster-whisper (modelo `small` por defecto, español, marcas de tiempo por palabra y `vad_filter`) sobre
  la voz limpia de cada fuente. Caché por hash.
- Cada palabra se lleva a la salida con las mismas piezas que usa el audio, así el subtítulo cae donde
  suena la voz.
- Las líneas tienen como máximo 42 caracteres y 3.5 s, y se cortan en pausas de más de 0.6 s.
- Salidas: SRT de la salida y, opcionalmente, un plan con overlays `sub_###` (texto, `pos: "abajo"`,
  `anim: "ninguna"`). Los overlays `sub_*` anteriores se reemplazan.

### 2.8 Análisis para el LLM (`voz/analisis.py`)

`python -m videostudio.voz analisis proyecto/analisis.json` escribe dos cosas:

- En `medios[i].voz` de `analisis.json`: pistas, elección, origen, tramos y método.
- En `videos[i]` de `analisis.llm.json`: `"voz": [[t0,t1],...]` y `"voz_s"`. Además agrega una línea a la
  leyenda.

Los tramos se redondean a 0.1 s y se fusionan hasta quedar en 60 o menos. Una fuente sin voz no agrega
nada. Por ejemplo, 5 frases cuestan unos 25 tokens.

## 3. Sección `voz` del plan

Ver también `docs/plan-formato.md` §3.7. Ejemplo completo:

```jsonc
"voz": {
  "fuentes": { "A": { "separar": true },                       // voz mezclada: Demucs
               "B": { "pista": 1, "separar": false },           // OBS: micro en la pista 1
               "C": { "externo": "cel", "desfase": null } },    // celular: se sincroniza solo
  "velocidad": "silenciar",                                     // o "atempo"
  "original":  { "modo": "resto", "volumen": 0.5 },             // juego sin la voz, bajito
  "continua":  [ { "fuente": "A", "desde": 42.0, "hasta": 55.3, "en": 12.0 } ],
  "ducking":   { "modo": "tramos", "reduccion_db": 12 }
}
```

En una toma, `"voz": false` calla su voz sincronizada. El mínimo es `"voz": {}`, y la app decide todo sola.

## 4. Mediciones (29-sep-2026, i5-12450H + RTX 3050 4 GB)

**Material sintético.** Se generaron 5 frases con el TTS de Windows (Microsoft Sabina, es-MX), con tiempos
reales conocidos. Se mezclaron con 36 s de `Grabación de pantalla 2026-09-29 104051.mp4` (desde el segundo
60, con el audio del juego) y con `musica_ejemplo.wav` (desde 48.05 s). Niveles:
voz −20 dBFS RMS, música −27 y juego −30. Hay tres versiones: **1 pista** (todo mezclado), **2 pistas**
(juego+música | micro) y un **celular externo** (voz + eco del cuarto a −16 dB + ruido, AAC a 44.1 kHz,
que empieza **+1.370 s** después del video). Scripts en el scratchpad `studio_voz/` (`generar.py`,
`medir.py`, `render_prueba.py`, `sep_gpu.py`).

### 4.1 Detección de voz frente a los tiempos reales del TTS

Error de inicio y de fin por frase, en ms (positivo = tarde), sin margen (`pad=0`). La precisión y el
recall se miden por cuadros de 10 ms.

| Método / señal | Inicio medio (máx) | Fin medio (máx) | Precisión | Recall |
|---|---|---|---|---|
| silero / micro aislado (2 pistas) | +20 (28) | +57 (80) | 0.98 | 0.94 |
| webrtc / micro aislado | 0 (20) | +78 (110) | 0.97 | 0.95 |
| energía / micro aislado | +39 (95) | −31 (105) | 1.00 | 0.92 |
| silero / mezcla cruda (1 pista) | +52 (92) | +159 (426) | 0.95 | 0.93 |
| webrtc / mezcla cruda | ✗ marca todo como voz | | 0.44 | 1.00 |
| energía / mezcla cruda | −31 (375) | +369 (1715) | 0.70 | 0.88 |
| silero / voz separada | −121 (652) | +57 (80) | 0.85 | 0.95 |
| **silero / voz separada + confirmada en la mezcla** (lo que usa la app) | **+52 (92)** | **+50 (80)** | **0.98** | **0.93** |

Conclusiones:

- Con el micro aislado o con la voz separada y confirmada, los bordes quedan a menos de 0.1 s, unos 3
  cuadros.
- webrtc y energía no sirven sobre música. Son respaldo solo para pistas de micro.
- El margen por defecto de 50 ms compensa el sesgo "tarde" de silero.

### 4.2 Separación (Demucs htdemucs)

| Medida | Valor |
|---|---|
| SI-SDR de la voz: mezcla de entrada → voz separada | **1.65 dB → 12.84 dB** (+11.2 dB) |
| Correlación con la voz original: entrada → separada | 0.769 → **0.975** |
| Resto (juego + música sin voz) frente al fondo real | SI-SDR 11.05 dB, correlación 0.963, voz residual −13 dB |
| Voz final (separada + compuerta + afftdn + loudnorm) | SI-SDR **13.26 dB**, correlación **0.977** (la compuerta suma +0.4 dB) |
| Desfase introducido por la separación | 0.00 ms |

**Tiempo por minuto de audio:**

| Dispositivo | s por minuto | Notas |
|---|---|---|
| **CPU**, 4 hilos (i5-12450H) | **60–77 s/min** (36 s en 36–41 s; 310 s en 398 s, con otra carga en la máquina) | Con 8 hilos: 237 s/min (los E-cores lo frenan) |
| **GPU** RTX 3050 4 GB (torch 2.13.0+cu130, global) | **8.2 s/min** (36 s en 4.9 s) · **4.7 s/min** (310 s en 24.1 s) | Pico de VRAM: **0.55 GB** (551–554 MB). Mismo SI-SDR (**12.84 dB**) que en CPU |

Desde el 29-sep-2026 el torch global de esta PC es **2.13.0+cu130** (antes 2.13.0+cpu; no hay torchaudio ni
torchvision). `separar()` usa la GPU sola (`dispositivo="auto"`). Se instaló con
`python -m pip install "torch==2.13.0+cu130" --index-url https://download.pytorch.org/whl/cu130
--force-reinstall --no-deps` (sin `+cu130` y sin `--force-reinstall`, pip da por buena la 2.13.0+cpu y no
cambia nada). Para volver a CPU: lo mismo con `torch==2.13.0+cpu` y el índice `whl/cpu`.

### 4.3 Micrófono externo con desfase conocido (+1370 ms)

| Referencia en el video | Desfase medido | Error | Confianza | Tiempo |
|---|---|---|---|---|
| Mezcla de 1 pista | +1370.00 ms | **0.00 ms** | 125 | 9.3 s* |
| Pista del juego (2 pistas; solo el eco del cuarto en común) | +1370.00 ms | **0.00 ms** | 18 | 1.0 s |
| Pista del micro (2 pistas) | +1370.00 ms | **0.00 ms** | 204 | 2.9 s |

\* Incluye decodificar el AAC. La primera llamada de la sesión carga scipy.

### 4.4 Mini plan que corta, reordena y renderiza

El plan `prueba_voz.plan.json` tiene 2 grupos con xfade de 0.4 s y 5 tomas del video de 1 pista en otro
orden: frase 4, frase 2, una toma acelerada ×2, frase 1 y frase 5. Usa `voz.fuentes.A.separar = true`,
ducking por tramos −12 dB y música de fondo. Render completo a 960×540: **14 s** (audio 7.6 s, incluida
la preparación de la voz desde la caché de separación).

Verificación:

- **Voz:** correlación de cada tramo de la salida con la voz original en el tramo de la fuente.
- **Imagen:** cada 3 cuadros de la toma se buscó el cuadro de la fuente más parecido (±8 cuadros).

| Toma (salida ← fuente) | Desfase de la voz | Desfase de la imagen |
|---|---|---|
| 0.00 s ← 20.3 s | **−0.01 ms** | 0 cuadros (9/9 exactos) |
| 3.40 s ← 7.9 s | **−0.01 ms** | 0 cuadros (25/25) |
| 8.30 s ← 0.9 s (después del xfade) | **−0.01 ms** | 0 cuadros (32/32) |
| 12.90 s ← 27.9 s | **−0.01 ms** | 0 cuadros (3/3) |

**Error < 1 cuadro (33 ms): cumplido, con margen (< 0.1 ms).** Antes de compensar `afftdn`, todas las
tomas daban +25 ms (0.75 cuadros). Así se encontró la trampa.

### 4.5 Subtítulos y falsos positivos

- **Subtítulos:** faster-whisper `small` transcribe en **GPU** (int8_float16) con el texto correcto. Sin
  contar la carga del modelo (~4.7 s en ambos casos): 36 s de voz separada en **1.1 s en GPU frente a 5.4 s
  en CPU** (int8), y 288 s de voz en **7.8 s frente a 56 s** (×7). VRAM total ≈ 0.6 GB. Mismas 368
  palabras; en CPU dijo "persona que salta" donde la GPU acierta "personaje salta". El SRT de la salida corta en cada toma y en cada fin de frase. El plan con 8
  overlays `sub_###` valida y renderiza (tamaño = 3.1 % del ancho).
- **Video real sin micrófono** (`104051.mp4`, 310 s, solo juego): el VAD confirmado marcó **10 s en 12
  tramos cortos** (0.5–1.9 s), que se repiten cada ~40 s y probablemente son jingles del juego. El resumen
  para el LLM los marca con `"voz_dudosa": true` (menos del 5 % del video y ningún tramo de 2.5 s o más).

## 5. Integración pendiente (otros dueños)

- **`render.py`: no hace falta ningún cambio.** `render_audio(plan, cache)` conserva su firma. La voz se
  resuelve dentro de la etapa de audio, que se cachea completa por clave. Opcional: pasar `log=log` en
  `render_audio(plan, cache, log=log)` para que los avisos de voz salgan por el mismo log. Hoy salen por
  `print`.
- **`analysis/compacto.py`: resuelto (29-sep-2026).** `analysis.analizar()` conserva `medios[i].voz` del
  `analisis.json` anterior si el archivo es el mismo (ruta, bytes y clave de caché), y `compacto.py` la compacta
  con `compactar_voz` (con `voz_dudosa` y `LEYENDA_VOZ` en la leyenda). Así la voz sobrevive a un re-análisis,
  y el cerebro la recibe en `videos[i].voz` (con el schema completo de `voz` en el prompt solo cuando hay voz).
- **Interfaz o pipeline:** llamar a `integrar_en_analisis()` después de `analizar()` si el usuario marca
  "mis videos tienen narración". Para planes con voz, correr `python -m videostudio.voz preparar plan.json`
  antes del render: separa en segundo plano y muestra el progreso.

## 6. Limitaciones

- La separación en **CPU** tarda más de 1 minuto por minuto de audio. En esta PC ya se usa torch con CUDA
  (≈5 s/min); en una PC sin GPU NVIDIA, un video largo tarda más que su duración.
- Demucs deja música melódica residual en la voz, unos 10 dB por debajo. La compuerta la quita entre
  frases, pero **durante** la frase queda algo de fondo.
- El VAD neuronal (silero) se probó con TTS en español, no con voces reales ruidosas ni con gritos durante
  el juego. Los umbrales pueden necesitar ajuste con material real.
- `atempo` a velocidades muy distintas de 1 suena artificial. Por eso, por defecto, las tomas con voz van
  a 1x.
- La sincronía externa supone el **mismo reloj** en ambos equipos: no corrige deriva. Un celular puede
  derivar unos 20–50 ppm, es decir, de 1 a 3 cuadros en 30 min. Pendiente: medir el desfase al inicio y al
  final y aplicar `atempo`/`asetrate`.
- La voz de una toma que cruza una transición xfade se corta en el inicio del grupo siguiente, con un
  fundido de 12 ms. No hay crossfade de voz durante el xfade.
- En videos sin micrófono pueden aparecer tramos cortos de "voz" (efectos o jingles del juego, ~3 % del
  tiempo). Se marcan como `voz_dudosa`, pero no se descartan.
- faster-whisper usa la GPU gracias a los wheels `nvidia-cublas-cu12` 12.9 y `nvidia-cudnn-cu12` 9.26
  (ctranslate2 4.8.2 pide cuBLAS 12). `util.habilitar_dll_cuda()` agrega `site-packages\nvidia\*\bin` al
  buscador de DLL y al PATH antes de cargar ctranslate2. **Trampa:** torch cu130 y ctranslate2 traen cada
  uno un `cudnn64_9.dll` distinto; si ctranslate2 se carga primero, Demucs falla después en el mismo
  proceso con `CUDNN_STATUS_SUBLIBRARY_VERSION_MISMATCH`. `util.iniciar_cudnn_torch()` inicializa antes el
  cuDNN de torch y así ambos funcionan en cualquier orden. Si la GPU falla (DLL, memoria), transcribe en
  CPU con un `aviso` y el resto del proceso sigue en CPU (reusar el modelo CUDA roto colgaba ctranslate2).
  `DEVEYES_WHISPER_DISPOSITIVO=cpu` fuerza CPU. Además, se evita PyAV (av 19 choca con faster-whisper 1.2): se decodifica con ffmpeg.
- Los subtítulos son overlays PNG por línea (sin resaltado por palabra), y el texto no se ajusta a varias
  líneas.
