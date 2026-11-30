# Voces sintéticas: TTS, voces del perfil, efectos, diseño y clonación con consentimiento

**Fecha:** 5-oct-2026 · **Paquete:** `videostudio/voces` · **Panel:** `videostudio/app/static/voces_panel.js` ·
**API:** `/api/voces/*` (`videostudio/voces/api.py`) · **Dependencias:** `requirements-voces.txt` ·
**Pruebas:** `python -m unittest videostudio.voces.tests.test_voces` (23 pruebas), `…test_fish` (16) y `…test_tomas` (12)

> **9-nov-2026: Fish Audio y elección de tomas.** La voz de las promos es Fish Audio «09 Chica enérgica» (motor `fish`,
> voz del perfil `narrador_fish`), que pasa a ser la **narradora predeterminada** cuando hay llave. `voces/tomas.py` pide
> varias tomas por frase y se queda con la mejor (whisper). Todo en el §9.

Lo local y gratuito funciona sin preguntas pendientes. El usuario todavía no decidió dos cosas: si quiere
ElevenLabs y si clonará voces reales. Por eso:

- **ElevenLabs** está implementado como adaptador opcional y queda **desactivado** mientras no haya clave **y** no se active
  a propósito. Las pruebas usan un transporte simulado y no gastan créditos.
- **La clonación** solo se activa con un consentimiento registrado (nombre, fecha y alcance, el mismo criterio que el reemplazo de
  cara en PENDIENTES §2). Todo audio lleva marca de procedencia y queda en la auditoría.

No se edita `videostudio/voz/` (micrófono, separación y ducking). Solo se reutilizan sus subtítulos (`agrupar`, `a_srt`)
y whisper. La voz generada entra al plan con el mecanismo que ya existe, `voz.continua`.

---

## 1. Uso rápido

```powershell
python -m pip install -r requirements-voces.txt
python -m videostudio.voces descargar todo          # opcional: si no, se descarga al primer uso, con progreso
python -m videostudio.voces voces                   # voces del perfil
python -m videostudio.voces decir "¡Hola, soy M!" --voz m --efectos eco --out hola.wav
python -m videostudio.voces disenar "voz grave, lenta, de señor mayor" --guardar abuelo
python -m videostudio.voces demo                    # salidas\demo_voces_w1.mp4 (+ .wav y .srt)
python -m videostudio.voces marca archivo.wav       # ¿tiene la marca de procedencia?
```

```python
from videostudio.voces import voz, dialogo, voces_del_perfil, voz_de_personaje, agregar_a_plan
r = voz("¡Qué onda! Soy M.", "m")             # id del perfil, nombre de personaje ("M") o definición en línea
r["ruta"], r["url"], r["dur"]                 # WAV 48 kHz mono, /api/voces/audio/<id>.wav
r["palabras"]   # [{"t0": 0.05, "t1": 0.20, "texto": "¡Qué"}, ...]   segundos desde el inicio del WAV
r["visemas"]    # [{"t0": 0.05, "t1": 0.09, "v": "E"}, ...]          v ∈ X A E I O U MBP FV L S R CH
r["subtitulos"], r["srt"]                     # líneas [[t0,t1,texto]] con las reglas de voz/subtitulos.py
```

Parámetros de `voz(texto, voz, velocidad=None, tono=None, emocion=None, efectos=None, alinear="auto", proyecto=None)`:
`velocidad` (0.5–2), `tono` (semitonos, con formantes preservados), `emocion` (`neutral`, `alegre`, `emocionado`, `triste`,
`enojado`, `calmado`, `misterioso`), `efectos` (lista o nombre de cadena, que **se suma** a los efectos de la voz) y
`alinear="whisper"` (refina los tiempos con faster-whisper si reconoce el mismo número de palabras).
Hay **caché por hash** de motor, voz, texto, parámetros y efectos en `.cache/voces/tts/`. Si se repite el pedido, no se
vuelve a sintetizar.

## 2. Evaluación de motores y licencias (verificado el 5-oct-2026)

| Motor | Licencia (código / pesos) | ¿Uso comercial? | Español | Estado |
|---|---|---|---|---|
| **Kokoro-82M** vía `kokoro-onnx` 0.6.1 | MIT / **Apache-2.0** | **Sí** | `ef_dora` (mujer), `em_alex` y `em_santa` (hombres). Acento neutro, no mexicano | **Implementado** (motor por defecto) |
| **Piper** (`piper-tts` 1.8, OHF-Voice/piper1-gpl) | **GPL-3.0** (el repo MIT de rhasspy se archivó en oct-2025) / voces aparte | Sí: el audio generado no queda bajo la GPL. Uso interno sin problema. Si algún día se **distribuye** la app a terceros con Piper dentro, hay que cumplir la GPL o quitar este motor | **es_MX**: `ald` (dataset Unlicense, dominio público; afinado desde es_ES davefx) y `claude` (la ficha dice apache-2.0, pero el dataset sale de un Space de HF sin origen documentado: **usar con cautela**, se prefiere `ald`) | **Implementado** |
| **Chatterbox multilingüe** (Resemble AI) | **MIT** | Sí | Sí (23 idiomas), con emoción (`exaggeration`) y clonación zero-shot. Trae la marca de agua PerTh | **Adaptador opcional, no instalado** (ver §2.3) |
| ElevenLabs (API) | Servicio de pago | Solo en planes de pago (el plan gratis exige atribución y no permite uso comercial) | Sí (`eleven_multilingual_v2`) | **Adaptador opcional, desactivado sin clave** |
| **Fish Audio** (API, 9-nov-2026) | Servicio en la nube | Según el plan de la cuenta del usuario (la que ya paga). `s2.1-pro-free` cuesta $0 con «uso justo» para desarrollo | Sí: «09 Chica enérgica», es-MX, con etiquetas de emoción | **Implementado** (la voz de las promos; ver §9) |
| XTTS-v2 (Coqui) | Coqui Public Model License | **No** (solo uso no comercial) | Sí | **Descartado** |
| F5-TTS | Código MIT, pero los **pesos** preentrenados son CC-BY-NC (dataset Emilia) | **No** | Sí | **Descartado** |

Notas:

- **espeak-ng** (GPL-3) hace los fonemas de Kokoro (`espeakng-loader`) y de Piper (incluido en la rueda). Rige lo mismo que para
  Piper: uso interno sin problema, y el audio generado no queda bajo la GPL.
- Ninguno de los dos motores locales trae una voz mexicana con licencia limpia **y** buena calidad a la vez. Piper `ald` es la
  única es_MX de dominio público. Kokoro suena más natural, pero con acento neutro.

### 2.1 Calidad y velocidad medidas (i5-12450H, CPU)

| | Kokoro fp16 (4 hilos) | Piper es_MX ald / claude |
|---|---|---|
| Primera llamada (carga y compilación del grafo) | 10–30 s | ~1 s |
| Después (frase de 3.8 s) | **1.1 s** (≈0.3× tiempo real) | **0.25 s** |
| Tiempos de palabras | Duración por fonema (salida `duration` del modelo de `model-files-v1.1`) | Muestras por fonema (con `onnx`) |
| "la empresa 2026" | "te ve", "dos mil veintiséis" | igual |

- El Kokoro **int8** resultó 10 veces más lento en esta CPU y no se usa. Con 8 hilos va peor que con 4 (por los E-cores, igual
  que Demucs).
- **Inteligibilidad (whisper `small` sobre el demo):** narrador, M, la voz diseñada, el teléfono, la radio, el gigante, el
  pequeñito y el susurro se transcriben bien. N con caricatura se entendió como "M" (es una sola letra, aguda). El robot salió
  como "Modor Robots activado" y el estadio con eco fuerte casi no se entiende (es lo que se espera del efecto).
- **Sincronía de los subtítulos frente a whisper:** el inicio de cada línea cae a una mediana de **77 ms** y un máximo de
  271 ms. Whisper también tiene su error, del orden de 100 ms.

### 2.2 Tiempos de palabras (para lip-sync y subtítulos)

1. El motor da fonemas con tiempos, y los espacios y la puntuación separan las palabras habladas.
2. Las palabras escritas se alinean con las habladas por **programación dinámica**. Una palabra escrita puede ocupar varias
   habladas: "TV" ocupa dos (te ve) y "2026" tres (dos mil veintiséis). Se minimiza el desajuste de longitud.
3. Las palabras de ElevenLabs salen de su alineación por caracteres. Cuando no hay tiempos (Chatterbox), se estiman por
   energía y longitud. `alinear="whisper"` es opcional.
4. Los efectos que cambian la duración (`velocidad`) reescalan los tiempos.
5. Los visemas salen de la ortografía española, repartidos dentro de cada palabra (las vocales pesan más). Entre palabras
   separadas va `X` (reposo).

### 2.3 Chatterbox: ¿cabe en 4 GB?

**No con holgura.** El modelo base (~0.5 B parámetros) pide unos 4–6 GB de VRAM y el multilingüe unos 7 GB. La RTX 3050 de
4 GB se quedaría corta, así que correría en CPU, lento: decenas de segundos por frase. Además, `chatterbox-tts` 0.1.7 **fija
torch 2.6, numpy 1.26 y transformers 5.2**, y eso rompería Demucs y torch 2.13+cu130 de la voz. Por eso **no se instaló**.
El adaptador (`motores/chatterbox.py`) lo usa desde un **entorno virtual aparte** por subproceso
(`motores/_chatterbox_worker.py`):

```powershell
python -m venv C:\deveyes_chatterbox
C:\deveyes_chatterbox\Scripts\python -m pip install chatterbox-tts
setx DEVEYES_CHATTERBOX_PY C:\deveyes_chatterbox\Scripts\python.exe     # o <perfil>\voces\chatterbox.json {"python": "..."}
```

Sin eso, el motor aparece como "no disponible" y la clonación local no se activa.

## 3. Voces guardadas del perfil

Se guardan en `<perfil>\voces\voces.json` (perfil de `videostudio.perfiles`). Siempre existen estas voces predefinidas, y
si se editan, su versión queda en el perfil y se puede **restaurar**:

| id | Motor y voz | Ajustes |
|---|---|---|
| `narrador_estudio` | Kokoro `em_alex` | neutral |
| `m` (personaje **M**) | Kokoro, mezcla `em_santa` 0.6 + `em_alex` 0.4 | tono −2, alegre, 8-bit suave |
| `n` (personaje **N**) | Kokoro `ef_dora` | tono +3, velocidad 1.1, emocionado, caricatura 0.5 |
| `narrador_mx` | Piper `es_MX-ald-medium` | acento mexicano |
| `narrador_fish` | Fish Audio `35929683c49c4ec0bf779dc07d22620b` («09 Chica enérgica») | velocidad 1.1, neutral (la emoción va por frase) |

**Narradora predeterminada** (`perfil.narrador_defecto()`): `narrador_fish` si Fish tiene llave y está activo (y no se
borró del perfil); si no, `narrador_estudio`. `voces_del_perfil()` agrega `disponible` y `predeterminada` a cada voz y pone la
predeterminada primero; `GET /api/voces/perfil` trae `predeterminada`, y el panel la elige sola en «Generar».

Definición de una voz: `{nombre, motor, voz (id o {"mezcla": {...}}), velocidad, tono, formantes, emocion, efectos[],
personaje, origen (predefinida|propia|diseñada|clonada), consentimiento, descripcion, opciones}`.
**"Voces del perfil"** para otros módulos: `voces_del_perfil()` o `GET /api/voces/perfil/resumen`. Devuelve
`[{id, nombre, personaje, motor, origen, descripcion, emocion, disponible, predeterminada}]`. `voz_de_personaje("M")` busca
por el campo `personaje`.

## 4. Efectos de voz (locales) y cadenas

`efectos.py` implementa estos efectos. Casi todos van por ffmpeg (rubberband, acrusher, aecho y filtros). El robot y el
susurro se hacen en numpy con STFT.

| tipo | Qué hace | Parámetros |
|---|---|---|
| `tono` | Más agudo o más grave. `formantes=preservar` mantiene el timbre; `desplazar` lo cambia | `semitonos`, `formantes` |
| `caricatura` | +5 st con los formantes arriba | `intensidad` |
| `pequenito` / `gigante` | +8 st / −6 st con formantes; el gigante suma graves y resonancia | `intensidad` |
| `robot` | Fase cero por cuadro con salto igual al periodo (voz monótona) + modulación en anillo | `frecuencia`, `metal` |
| `8bit` | Bitcrush y reducción de muestras | `bits`, `reduccion` |
| `radio` / `telefono` | Banda estrecha + compresión + saturación / 8 kHz | `distorsion` |
| `eco`, `estadio`, `sala` | Repeticiones y reverberación (con cola) | `retardo_ms`, `decaimiento`, `repeticiones`, `tamano` |
| `susurro` | Magnitud original con fase aleatoria (sin tono) y sin graves | `mezcla` |
| `velocidad`, `volumen` | Tempo sin cambiar el tono / ganancia | `factor`, `db` |

- **Cadenas de fábrica:** `ardilla`, `villano`, `robot_8bit`, `locutor_radio`, `llamada`, `anuncio_estadio`, `fantasma`,
  `gigante` y `pequenito`. Las cadenas propias se guardan en el perfil (`POST /api/voces/efectos/cadenas` o desde el panel)
  y se usan por nombre.
- **Emoción o estilo:** si el motor no la controla de forma nativa (Kokoro y Piper), se aproxima con prosodia (velocidad y
  tono) y efectos suaves (`ESTILOS`). Chatterbox la pasa como `exaggeration` y ElevenLabs como `style`.

## 5. Diseño de voz y clonación

### 5.1 Diseño de voces sintéticas (`diseno.py`)

`disenar({"tono": "grave|medio|agudo", "ritmo": "lento|normal|rapido", "energia": "baja|media|alta",
"edad": "nino|joven|adulto|mayor", "genero": "hombre|mujer|neutro"})` también acepta texto libre ("voz grave, lenta y con
mucha energía, de señor mayor"). Devuelve una voz Kokoro hecha así:

- **Mezcla ponderada de vectores de estilo:** las voces en español más un 30 % del timbre de otra voz del modelo, elegida de
  forma determinista por la descripción. "Otra variante" cambia la semilla.
- **Velocidad, tono y formantes:** para un niño, +4 st con formantes arriba; para una persona mayor, −1 st, más lenta y con
  algo de sala.
- **Emoción según la energía.**

Se guarda con `origen: "diseñada"` y no imita a ninguna persona real. Con ElevenLabs activo,
`POST /api/voces/disenar/elevenlabs` usa su Voice Design (`/v1/text-to-voice/design`).

### 5.2 Clonación con consentimiento (`clonacion.py`)

1. **Registrar el consentimiento** (`POST /api/voces/consentimientos`, formulario del panel). Datos:
   - nombre completo, fecha (no futura) y alcance;
   - usos (`clonar` siempre, más `narracion`, `personaje`, `publicidad` o `interno`), proyectos (`todos` o una lista) y
     vencimiento opcional;
   - quién registra y la relación con la empresa;
   - **5 declaraciones obligatorias:** es del equipo o la empresa (no es figura pública ni ajena), es mayor de edad, acepta el
     uso con IA, sabe que puede revocar, y no habrá uso sexual, difamatorio, engañoso ni suplantación;
   - **muestra de voz** de 5 s a 5 min;
   - autorización firmada (opcional) y/o una grabación de la persona leyendo la frase "Yo, X, autorizo a la empresa…" (opcional).
     Whisper verifica que diga "autorizo" y su nombre.

   Los archivos se copian a `<perfil>\voces\consentimientos\<id>\` con su SHA-256.
2. **Clonar** (`POST /api/voces/clonar`): solo con un consentimiento **vigente** que incluya `clonar`, y con Chatterbox
   (venv) o ElevenLabs activos. Si la muestra cambió después de registrarse, se bloquea.
3. **Cada uso** pasa por `verificar_uso`, que exige lo siguiente:
   - consentimiento vigente (ni revocado ni vencido);
   - proyecto dentro del alcance;
   - texto sin contenido prohibido (sexual, difamación, fraude o suplantación).

   Una voz con muestra no se puede crear ni usar fuera de este flujo: ni en línea, ni copiándola a otra voz.
4. **Revocar** (`POST /api/voces/consentimientos/{id}/revocar`) bloquea al instante todas las voces que dependen de ese
   consentimiento.
5. **Auditoría:** `<perfil>\voces\auditoria.jsonl` (`GET /api/voces/auditoria`) registra consentimientos, clonaciones,
   cada generación con voz clonada, los bloqueos y las revocaciones, con usuario y fecha.

### 5.3 Procedencia (todo audio generado)

- **Marca inaudible:** ruido de espectro ensanchado con semilla "DEVEYES" en 2.5–7 kHz, a −22 dB de la energía de la propia voz
  en esa banda. La relación señal/marca es de unos 40 dB. `detectar_marca` da un puntaje z: unos 0±1.5 sin marca y de 8 a 17
  con marca en frases de 1 a 5 s (umbral 5).
- **Metadatos INFO** en el WAV: `comment = "Voz sintética (IA) · Dev-eyes Studio · motor … · origen … · consentimiento …"`.
- **Ficha `<wav>.procedencia.json`:** texto, motor, voz, origen, consentimiento, efectos, fecha y SHA-256.
- Chatterbox añade además PerTh.
- En el plan, cada locución lleva `_tts.sintetica`, `_tts.clonada` y `_tts.consentimiento`. Así la exportación puede poner la
  etiqueta visible "voz generada con IA" (pendiente del agente de exportar).

## 6. Integración (contratos para los otros agentes)

### 6.1 Plan: pista de voz y subtítulos (`plan.py`)

```python
info = agregar_a_plan(plan, r, en=12.0, volumen=1.0, subtitulos=True)   # r = voz(...)
```

- Agrega `plan.voz.fuentes[<wav>] = {"separar": false, "limpiar": false, "normalizar": true}` y un elemento en
  `voz.continua`: `{fuente, desde: 0, hasta: dur, en, volumen, fundido, etiqueta, _tts: {id, texto, voz, personaje, …}}`.
  Valida contra `schema/plan.schema.json`. Hereda el **ducking** y la mezcla final de `engine/audio.py`, y se probó
  renderizando el audio de una copia de proyecto: la voz suena a −21.7 dBFS en su tramo.
- Si el plan no tenía `voz`, se crea con `sincronizada: false` y `original.modo: ninguno`, para no cambiar el resto del audio.
- Con `subtitulos=True` se agregan overlays `sub_tts_<id>_NN` (`pos: abajo`, `anim: ninguna`), con los tiempos reales de cada
  palabra más `en`.
- `quitar_de_plan(plan, id)` y `locuciones(plan)`.
- HTTP: `POST /api/voces/plan/{pid}/agregar {texto, voz | id, en, subtitulos, volumen}` copia el WAV (y su ficha) a
  `<proyecto>\media\voces\` y guarda una versión del plan (`voz_ia`). `GET /api/voces/plan/{pid}` lista las locuciones y
  `DELETE /api/voces/plan/{pid}/{id}` quita una.

### 6.2 Caras (lip-sync)

Usar `voz(texto, voz)["palabras"]` y `["visemas"]`, con tiempos relativos al WAV. Hay que sumar el `en` de la locución en el
plan (`_tts` de `voz.continua`). `VISEMAS = ["X","A","E","I","O","U","MBP","FV","L","S","R","CH"]`. Por HTTP:
`POST /api/voces/decir` devuelve lo mismo, y `GET /api/voces/locucion/{id}` recupera una locución ya generada.

### 6.3 Personajes

La ficha tiene un campo de voz que guarda el **id** de una voz del perfil (lista en `GET /api/voces/perfil/resumen`).
`voz("…", "M")` también acepta el nombre del personaje si alguna voz tiene `personaje: "M"`.

### 6.4 Escenas (globos y blips)

`dialogo([{"voz": "m", "texto": "…"}, {"voz": "n", "texto": "…", "emocion": "alegre"}], pausa=0.35)` devuelve
`{lineas: [{…locución, en}], dur}`. Los tiempos de palabras permiten que el globo escriba al ritmo de la voz. Los blips
pueden seguir usándose cuando no se quiera voz hablada.

### 6.5 Chat (la IA narra o hace voces)

La IA puede pedir una locución con `POST /api/voces/plan/{pid}/agregar {"texto": "...", "voz": "narrador_estudio" | "m" | "n" |
<id>, "en": <s>, "subtitulos": true}`. Para saber qué voces hay, `GET /api/voces/perfil/resumen` (cuesta pocos tokens).
`emocion` y `efectos` (nombres de cadena: `robot_8bit`, `villano`…) son opcionales. Voces clonadas: solo se usan si su
consentimiento cubre el proyecto. Si no, la API responde 400 con el motivo, que se le muestra al usuario. La IA no puede
crear ni clonar voces por su cuenta.
Con la voz de Fish conviene pedir la **mejor de N tomas**: el mismo endpoint acepta `"tomas": 3` (más `"hueco_s"`,
`"marca_fonetica"` y `"redacciones"`), ver §9.4.

### 6.6 Editor (panel)

- `voces_panel.js` define `DEVEYES.voces = {montar(cont, {pid}), decir(texto, voz, op), alPlan(pid, id, en, {subtitulos}), api}`.
  Si existe `DEVEYES.registrarPanel`, se registra solo como `{id: "voces", titulo: "Voces", icono: "mic", montar}`.
  **Pendiente del agente del editor:** agregar `"voces_panel.js"` a `opcionales` en `editor_api.py` (`/api/editor/modulos`)
  o al `index.html`. El panel usa `DEED.E.pid` y `DEED.E.t`, la posición del cabezal, para "Agregar a la pista de voz".
- Pestañas:
  - **Generar:** texto, voz, emoción, velocidad, tono, efectos y cadena. Se puede escuchar con las palabras resaltadas
    (al hacer clic se salta a esa palabra), agregar a la pista de voz con subtítulos, bajar el SRT y arrastrar.
  - **Mis voces:** editar, probar, restaurar y borrar.
  - **Diseñar.**
  - **Clonar:** formulario de consentimiento, lista de consentimientos con revocar y la auditoría.
  - **Motores:** estado, licencias, descarga de modelos con barra de progreso, y clave y activación de ElevenLabs.
- **Arrastre a la línea de tiempo:** `application/x-deveyes` =
  `{k: "medio", tipo: "audio", rol: "voz", ruta, nombre, dur, voz_tts: {id, url, texto, voz, palabras, visemas, clonada}}`.
  El editor actual ya acepta `k: "medio"`. Para que caiga en la pista de voz (`voz.continua`) en lugar de una pista de audio
  común, el editor debe detectar `voz_tts` y llamar a `DEVEYES.voces.alPlan(pid, voz_tts.id, t)`. Al terminar, el panel lanza
  `deveyes:plan-cambiado`.

### 6.7 Endpoints

| Método y ruta | Uso |
|---|---|
| `GET /api/voces/motores` · `GET /api/voces/motores/{id}/voces` | motores, licencias, capacidades y modelos |
| `GET /api/voces/modelos` · `POST /api/voces/modelos/{id}/descargar` | progreso de la descarga (bytes/total), en segundo plano |
| `POST /api/voces/decir` | `{texto, voz, velocidad?, tono?, emocion?, efectos?, alinear?, proyecto?}` → locución |
| `GET /api/voces/audio/{id}.wav` · `GET /api/voces/locucion/{id}` | audio / JSON con tiempos |
| `GET /api/voces/perfil` · `GET …/perfil/resumen` · `PUT/DELETE …/perfil/{id}` · `POST …/perfil/{id}/restaurar` | voces del perfil |
| `GET /api/voces/efectos` · `POST/DELETE /api/voces/efectos/cadenas` | catálogo y cadenas propias |
| `GET /api/voces/disenar/opciones` · `POST /api/voces/disenar` · `POST /api/voces/disenar/elevenlabs` | diseño |
| `GET/POST /api/voces/consentimientos` · `POST …/{id}/revocar` · `POST /api/voces/clonar` · `GET /api/voces/auditoria` | clonación |
| `POST /api/voces/procedencia/verificar` | sube un WAV → marca y metadatos |
| `GET/POST /api/voces/elevenlabs` | `{activo, clave}` (la clave nunca se devuelve) |
| `GET /api/voces/fish` · `POST /api/voces/fish` | estado `{configurada, activo, disponible, clave_de, modelo, velocidad, voz_defecto, voces, modelos}`; el POST acepta `{activo, clave, borrar_clave, modelo, velocidad, voz_defecto, voces, probar}`. La llave nunca se devuelve |
| `POST /api/voces/tomas` | `{texto, voz?, n=3, hueco_s?, marca_fonetica?, redacciones?, emocion?}` → locución (como `/decir`) + `tomas` (resumen) |
| `GET/POST /api/voces/plan/{pid}…` | ver §6.1; `…/agregar` acepta además `tomas`, `hueco_s`, `marca_fonetica`, `redacciones` |

## 7. Pruebas y demo

- `python -m unittest videostudio.voces.tests.test_voces` (perfil y caché temporales, 23 pruebas):
  - tiempos (siglas y números), visemas, todos los efectos (el tono ×2 se mide en el espectro) y marca de agua (detección y
    falsos positivos);
  - perfil, caché, emoción, diálogo, diseño, plan (validado con el esquema) y clonación completa con un motor falso
    (alcance, contenido prohibido, revocación y auditoría);
  - ElevenLabs con `httpx.MockTransport` (TTS con tiempos, diseño y clonación);
  - API con TestClient, incluido el plan de un proyecto temporal;
  - Kokoro y Piper reales (se saltan si no hay modelos).
- **Servidor de prueba en el puerto 8809** con una copia de un proyecto, perfil y caché temporales. Con Edge (Playwright)
  se probó el panel: generar con la voz de M + robot, ver las 8 palabras con tiempo y agregar a la pista de voz en 2.0 s con
  subtítulos. `plan.json` de la copia quedó con `voz.continua` y `sub_tts_*`, y el render de audio lo mezcla.
- **Demo:** `salidas\demo_voces_w1.mp4` (36 s, 1280×720, con `.wav` y `.srt`). Incluye:
  - narrador del estudio, M (8-bit), N (caricatura) y una voz diseñada (grave, lenta, señor mayor);
  - un muestrario de efectos: robot, radio, teléfono, gigante, pequeñito, susurro y estadio;
  - el nombre de quien habla, la línea de subtítulo y la **palabra que suena** resaltada con los tiempos del motor.

## 8. Pendiente

- ElevenLabs ya no hace falta para las promos: la voz elegida por el usuario es Fish (§9).
- Respuestas del usuario: ¿Clonar alguna voz real (con permiso)? Si dice que sí a la clonación local,
  hay que crear el venv de Chatterbox (§2.3) y probarlo con una muestra real. Va en CPU en esta laptop.
- Pendientes de otros agentes:
  - Editor: montar el panel y soltar `voz_tts` en la pista de voz.
  - Caras: consumir los visemas.
  - Exportar: etiqueta visible "voz generada con IA" cuando haya `_tts.sintetica` o `_tts.clonada`.
- Una voz es_MX con licencia limpia y más natural que Piper `ald`: entrenar o afinar Piper o Kokoro con grabaciones propias
  del equipo (con consentimiento).

## 9. Fish Audio: la voz de las promos (9-nov-2026)

El usuario eligió **Fish Audio «09 Chica enérgica»** para todos los videos (nada robótico, nunca edge-tts). Es el servicio
que ya paga, así que VideoStudio lo usa directo. Archivos: `voces/motores/fish.py` (motor), `voces/tomas.py` (elección de
tomas), `voces/perfil.py` (`narrador_fish` y la predeterminada), `voces/api.py` y la tarjeta en `voces_panel.js`.

### 9.1 Configuración y llave

La llave se busca en este orden y gana la primera que exista:

1. **Ajustes de VideoStudio**: `<carpeta de config>\fish.key` (junto a `config.json`), **cifrada con DPAPI** (ligada al
   usuario de Windows, con `ajustes/sistema._dpapi`). Se guarda desde Voces › Motores › Fish Audio o con
   `POST /api/voces/fish {"clave": "..."}`;
2. variable de entorno `DEVEYES_FISH_KEY`;
3. respaldo: `~/.dexter/tts.json`, campo `fish_api_key` (`DEVEYES_FISH_RESPALDO` cambia la ruta; vacía = sin respaldo).

La llave **nunca** se devuelve por la API (solo `configurada: true/false` y de dónde salió, `clave_de`), no se guarda en
el objeto del motor, no aparece en errores ni registros (si el servidor la repite en un error, se tapa con `***`) y no se
imprime. «Probar llave» hace `GET /model?self=true&page_size=1`, que no gasta créditos.

Los demás ajustes van en `<perfil>\voces\fish.json`: `activo` (por defecto sí), `modelo` (`s2.1-pro-free`), `velocidad`
(1.1), `voz_defecto` y `voces` propias `[{nombre, reference_id, descripcion}]`. Solo se aceptan los modelos que lista la
documentación (`s2.1-pro-free`, `s2.1-pro`, `s2-pro`, `s1`, `drama-3`): Fish manda cualquier otro a `s2.1-pro`, que es de
pago.

### 9.2 Petición y voces

`POST https://api.fish.audio/v1/tts` con `Authorization: Bearer …`, encabezado `model: s2.1-pro-free` y cuerpo
`{text, reference_id, format: "wav", sample_rate: 44100, latency: "normal", chunk_length: 300, normalize: true,
prosody: {speed, volume: 0, normalize_loudness: true}}` (verificado en docs.fish.audio el 9-nov-2026). La respuesta es
WAV (o MP3 con `opciones={"formato": "mp3"}`); se lee con soundfile (o ffmpeg) y se entrega a 48 kHz mono.

- Timeouts: 15 s para conectar, 120 s para leer.
- **Reintentos:** 429 y 5xx, y fallas de red, hasta 3 veces más con espera de 3, 6 y 12 s (Fish no manda `Retry-After`).
  401 (llave), 402 (saldo) y 403 (permiso) no se reintentan y dan un mensaje claro.
- **Voces:** «09 Chica enérgica» de fábrica, más las propias de `fish.json`, más las de tu cuenta (`GET /model?self=true`,
  endpoint verificado; se guardan 10 minutos y, si falla, queda la lista manual). Las voces públicas de Fish no se listan:
  se agregan a mano por su `reference_id` (en fish.audio, la liga de la voz).
- Fish no devuelve tiempos de palabras: el núcleo los estima (o `alinear="whisper"`), y la elección de tomas los saca de
  whisper.

### 9.3 Emoción por frase

Fish S2 lee **etiquetas entre corchetes** al inicio de la frase, sin decirlas: `[excited]`, `[shouting]`, `[curious]`,
`[confident]`, `[proud]`, `[whispering]` (se pueden juntar: `[excited] [shouting] ¡Aguas!`). Hay dos formas de usarlas:

- escribirlas en el texto: `voz("[shouting] ¡Aguas!", "narrador_fish")`;
- o pasar `emocion`: el motor declara `capacidades.emocion = True`, así que el núcleo no le aplica efectos de audio y el
  motor pone la etiqueta (`emocionado → [excited]`, `alegre → [happy]`, `triste → [sad]`, `enojado → [angry]`,
  `calmado → [calm]`, `misterioso → [whispering]`; una palabra en inglés como `shouting` se usa tal cual). Si el texto ya
  trae etiqueta, manda la del texto.

Para dirección, la misma voz más formal: `[confident]`. Al corregir un detalle no se aplana todo: el gancho se queda
enérgico.

### 9.4 Elección de tomas (`voces/tomas.py`)

La misma frase no sale igual dos veces, y el nombre de la marca es lo que más falla. En los teasers de referencia, el nombre (siglas + una palabra) se
oyó mal o pegado en una sola palabra y solo 3 de 12 tomas sirvieron. Por eso se piden varias tomas y se elige la mejor:

```python
from videostudio.voces import tomas
r = tomas.mejores_tomas("[excited] ¡Atrápalo en nuestro programa!", tomas.generador("narrador_fish"), n=6, hueco_s=2.4,
                        marca_fonetica={"nuestro programa": "nuestro nombre"}, redacciones=["[excited] ¡Atrápalo, en nuestro programa!"])
r["ruta"], r["dur"], r["lufs"]          # WAV 48 kHz mono, recortado y a −16 LUFS
r["palabras"]                           # [[palabra, t0, t1], ...] como las oyó whisper
r["palabras_guion"]                     # [[palabra, t0, t1], ...] con las palabras del guion («TV» ocupa «te ve»)
r["validas"], r["total"], r["elegida"], r["tomas"], r["aviso"]

loc = tomas.voz_con_tomas("[shouting] ¡Aguas!", "narrador_fish", n=3, hueco_s=0.9)   # mismo formato que voces.voz()
```

- `n` (1–12; 3 por defecto) se reparte entre redacciones × velocidades (1.0 y 1.1 por defecto). Cada toma es una
  petición al motor.
- `generar(texto, velocidad)` puede ser cualquier función que devuelva una ruta, `(audio, sr)` o una `Sintesis`.
  `tomas.generador(voz)` la arma con una voz del perfil; sin voz usa la predeterminada. No aplica los efectos de la voz, y
  las voces clonadas no pasan por aquí.
- Una toma es **válida** si cumple todo esto:
  1. se entiende: parecido ≥ 0.85 (difflib sobre palabras normalizadas) contra el guion literal y contra su forma
     fonética (`marca_fonetica`; las siglas de 2 a 4 mayúsculas se deletrean solas: «TV» ≈ «te ve»);
  2. whisper no oye ninguna etiqueta;
  3. cabe en `hueco_s`;
  4. no tiene silencios internos de más de 0.42 s;
  5. no corta la última sílaba (últimos 30 ms 18 dB bajo el pico);
  6. tono con vida: desviación de 1.2 a 9 semitonos (librosa.pyin, si está instalado);
  7. entonación: «?» solo si el guion es pregunta.
- Gana la de mejor `nota = tono + 2·logprob − 0.6·max(0, hueco − 0.2)`. Si ninguna es válida, gana la que tenga menos
  fallas (pesadas) y mejor parecido, y `aviso` lo dice. **Sin faster-whisper** se elige por duración y nivel, y `aviso`
  dice que no se comprobó que se entienda.
- **Limpieza:** recorte a −50 dB que deja 60 ms de aire al inicio y 80 ms al final, con fundidos de 8–12 ms. Luego la
  ganancia exacta a −16 LUFS y, si los picos pasarían de −1.5 dBTP, un limitador rápido con `latency=1` para no mover
  las palabras. loudnorm solo no basta: en clips de menos de 3 s trabaja lineal y el pico lo deja 1–2 LU abajo (medido:
  −17.9 en lugar de −16).
- **Caché:** las tomas quedan en `.cache/voces/tomas/<clave>/`, más `tomas.json` con todas las métricas. Pedir lo mismo
  otra vez no vuelve a gastar, y subir `n` solo pide las que faltan. `voz_con_tomas` deja el resultado en la caché `tts`
  (sirve `/api/voces/audio/{id}.wav` y `plan.agregar_a_plan`).
- Whisper: `small` en CPU int8, con el mismo cargador que los subtítulos (`DEVEYES_TOMAS_WHISPER` cambia el modelo).

### 9.5 Costos y límites

- `s2.1-pro-free`: $0 por millón de bytes, «uso justo» para desarrollo y pruebas, sin garantías de latencia. `s2.1-pro` y
  `s2-pro` cuestan $15 por millón de bytes UTF-8. `s1` se retira el 31-dic-2026. Una frase de teaser son unos 40 bytes,
  así que 12 tomas son unos 500 bytes.
- Límite de Fish: **peticiones simultáneas** (5 en el plan inicial), no por minuto. Aquí las tomas se piden una por una.
- Tiempo medido en esta laptop: una petición de ~2 s de audio tarda ~5 s. `mejores_tomas` con n=3 tardó ~45 s, casi todo
  en cargar whisper y torch y en medir el tono.
- La marca sigue siendo lo difícil. Whisper a veces junta las siglas y la palabra del nombre en una sola y la toma se rechaza (igual que en los
  teasers). Para nombres propios conviene subir `n` y revisar a mano la toma elegida.

### 9.6 Pruebas

- `test_fish` (16, sin red, con `httpx.MockTransport`) prueba:
  - la forma de la petición (encabezados `model` y `Authorization`, y el cuerpo);
  - el orden de la llave (Ajustes > entorno > respaldo) y que en disco va cifrada;
  - que la llave no aparezca en errores, trazas, registros, `repr`, `config()` ni respuestas de la API;
  - los reintentos en 429, 5xx y red caída, y que no reintente en 401, 402 ni 400;
  - MP3, etiquetas, voces de la cuenta y la narradora predeterminada.
- `test_tomas` (12, señales sintéticas con un transcriptor falso) prueba:
  - formas fonéticas y alineación del guion;
  - cola cortada, hueco interno y tono;
  - que elija la toma que se entiende y cabe;
  - entonación y redacciones, el caso en que ninguna es válida y el caso sin whisper;
  - la caché, que se rinda cuando el generador falla, y `voz_con_tomas` con la API.
- **Prueba real (9-nov):**
  - una petición directa: «[excited] ¡Esto es Dev-eyes Studio!» dio 2.09 s, PCM 48 kHz mono;
  - `mejores_tomas` con n=3: «[excited] ¡Atrápalo en TV Foco!» dio 1 válida de 3. Las otras dos se oyeron con el nombre pegado y
    «tefoco». La elegida (v1.1) quedó en 1.59 s, −16.09 LUFS y −2.45 dBTP, con las palabras amarradas
    (`TV` 0.80–0.97 s).
