# Edición por palabra (`videostudio/edicion/`)

Este módulo es la **columna vertebral** del video: sabe qué palabra se dice y en qué momento. Todo lo demás se pega a
eso: el karaoke, los golpes de cámara, los títulos, los sonidos y los cortes.

Idea clave: la verdad son las **palabras en el tiempo del archivo original** (la «fuente») y el `timeline` del plan.
La línea del video final (la «salida») se **calcula** a partir de ellos. Si alguien mueve una toma, las palabras, el
karaoke y los cues se mueven solos.

## 1. Qué hace, paso por paso

1. **Transcribe** cada video o audio con su tiempo exacto por palabra y qué tan segura está la IA de cada una
   (`prob`). Escribe `<proyecto>\ia\palabras\<alias>.json`.
2. **Corta por palabra**: el cerebro escribe en el plan qué palabras se quedan (`edicion`) y este módulo arma las
   tomas del `timeline` con cortes finos.
3. **Arma la línea de salida** (`ia\linea.json`): cada palabra en el segundo del video final.
4. **Resuelve los cues**: un cue anclado a una palabra queda en el segundo exacto donde suena.
5. **Da los trozos de karaoke** (2 a 4 palabras, con palabra clave).
6. **Da un texto compacto para el cerebro** con índices de palabra, muletillas, repeticiones y silencios.

## 2. Uso rápido

```python
from videostudio import edicion

doc = edicion.transcribir("media/entrevista.mp4", carpeta_proyecto, "A")   # ia/palabras/A.json
avisos = []
plan = edicion.expandir(plan, base_dir, avisos=avisos)     # "edicion" -> "timeline"
linea = edicion.linea_salida(plan, base_dir)               # Linea + ia/linea.json
cues = edicion.resolver_cues(plan, linea, avisos=avisos)   # [{"id", "t", "tipo", "fuerza", "ancla"}]
trozos = edicion.trozos_karaoke(linea, min_p=2, max_p=4)
texto = edicion.texto_para_ia(carpeta_proyecto)            # para los DATOS del cerebro
edicion.mapa(plan).a_salida("A", 12.3)                     # segundo de fuente -> segundo de salida (o None)
edicion.mapa(plan).a_fuente(4.2)                           # segundo de salida -> ("A", 12.3) (o None)
```

Desde la terminal:

```
python -m videostudio.edicion transcribir media/entrevista.mp4 <carpeta_proyecto> A
python -m videostudio.edicion texto <carpeta_proyecto>
python -m videostudio.edicion expandir plan.json -o plan_expandido.json
python -m videostudio.edicion linea plan.json
python -m videostudio.edicion cues plan.json
```

## 3. La transcripción

Es la receta de la entrevista de referencia, hecha general:

- ffmpeg saca el audio a 16 kHz. No se usa PyAV porque faster-whisper 1.2 falla con av 19.
- Se mide el volumen cada 10 ms y se buscan los **tramos con voz**: silencios de 0.12 s o más los separan. El umbral se
  ajusta solo al ruido del archivo, entre −45 y −30 dB (en la entrevista era −40).
- Cada tramo se transcribe por separado, con 0.25 s de margen. Así los tiempos salen mucho mejor que con el archivo
  entero: con ventanas juntas el error del 10 % peor de las palabras sube de 30 a 200 ms.
- Se quitan las palabras repetidas entre ventanas y las alucinaciones en silencio. Las palabras quedan en orden y sin
  encimarse. Se aplica el vocabulario del proyecto (`vocabulario.json`).
- Se calculan frases, silencios, muletillas, frases repetidas, hablantes y cambios de plano.

**Modelo:** `large-v3-turbo` en la tarjeta gráfica (CUDA `int8_float16`). Si no hay CUDA, si quedan menos de 1.1 GB
libres o si algo falla, usa `small` en el procesador. Variables:

| Variable | Para qué | Por defecto |
|---|---|---|
| `DEVEYES_WHISPER_EDICION` | modelo en la tarjeta | `large-v3-turbo` |
| `DEVEYES_WHISPER_EDICION_CPU` | modelo de respaldo en CPU | `small` |
| `DEVEYES_WHISPER_DISPOSITIVO=cpu` | forzar CPU | `auto` |
| `DEVEYES_WHISPER_VRAM_MIN_MB` | memoria libre mínima para usar la tarjeta | 1100 |
| `DEVEYES_WHISPER_LIBERAR` | segundos sin uso antes de soltar el modelo (0 = nunca) | 90 |
| `DEVEYES_WHISPER_IDIOMA` | idioma (`auto` lo detecta) | `es` |

El resultado se guarda en caché (`<caché>\edicion\palabras\`). Si el archivo no cambia, no se vuelve a transcribir.

### Formato `deveyes-palabras/1` (`ia\palabras\<alias>.json`)

```json
{"formato": "deveyes-palabras/1", "medio": "A", "ruta": "media/entrevista.mp4", "modelo": "large-v3-turbo",
 "dispositivo": "cuda", "idioma": "es", "dur": 20.0, "fps": 30.0,
 "palabras": [{"i": 0, "p": "Hola", "a": 0.43, "b": 0.72, "prob": 0.91, "hablante": "h1"}],
 "frases": [{"i0": 0, "i1": 12, "a": 0.43, "b": 6.48, "texto": "..."}],
 "silencios": [[6.48, 6.68]], "muletillas": [23], "repeticiones": [{"grupo": 0, "toma": 1, "i0": 30, "i1": 35,
 "comun_i1": 33, "mejor": false, "prob": 0.62}, {"grupo": 0, "toma": 2, "i0": 36, "i1": 39, "mejor": true,
 "prob": 0.91}], "tramos_voz": [[0.43, 6.48]], "planos": [5.96, 9.63], "hablantes": {"n": 1, "metodo": "tono"},
 "medidas": {"carga_modelo_s": 16.1, "whisper_s": 5.0, "ventanas": 6}, "avisos": []}
```

`a` y `b` son el inicio y el fin de la palabra en segundos de la **fuente**. `i` es el número de la palabra: es lo
que usa el cerebro para editar.

## 4. Editar por palabra: el bloque `edicion` del plan

El cerebro escribe esto en el plan, en vez de las tomas a mano:

```json
"edicion": {"medio": "A", "conservar": [[0, 41], [55, 120]], "quitar_muletillas": true, "silencio_max": 0.30,
            "mejores_tomas": "auto", "pegar_a_planos": true}
```

| Clave | Qué es | Por defecto |
|---|---|---|
| `medio` | alias de `fuentes` | — |
| `conservar` | rangos de palabras `[i0, i1]` en el orden en que deben salir. También `{"medio": "B", "i": [3, 20]}` para otro video o `{"medio": "C", "t": [2.0, 6.5]}` por segundos (sirve para medios sin voz). Sin `conservar`, entra todo el medio | todo |
| `quitar` | rangos que no van, aunque estén en `conservar` | — |
| `quitar_muletillas` | quita «eh», «este…», «o sea»… | `true` |
| `silencio_max` | los silencios más largos se recortan | 0.30 s |
| `mejores_tomas` | si una frase se dijo dos veces, deja la mejor (`"auto"` o `false`) | `"auto"` |
| `pegar_a_planos` | pega el corte al cambio de plano si está a 0.12 s o menos | `true` |
| `cola`, `cola_punto`, `cabeza` | aire que se deja después y antes de las palabras | 0.10 / 0.16 / 0.07 s |
| `claves` | palabras clave para el karaoke | — |
| `toma` | plantilla que se copia a cada toma (por ejemplo `{"cuadro": {...}}`) | — |
| `grupo` | id del grupo que se genera | `g0` |

**Cuándo se expande:** si el plan trae `edicion` y no trae `timeline` (o lo trae vacío), `expandir` genera el
`timeline`. Si trae los dos, **manda el `timeline`** y `edicion` queda como registro de dónde salió. El plan guardado
lleva su `timeline` explícito: se puede editar a mano y exportar a Premiere. Si el plan no trae `voz` ni `audio_pro`,
se agrega `"voz": {"sincronizada": true}` para que se oiga la voz de cada toma. En `edicion.resultado` queda un
resumen: tomas, cortes, segundos quitados, muletillas y astillas.

### Reglas de corte (lo que hace que se vea profesional)

- **Nunca se corta dentro de una palabra.** El corte siempre cae en el hueco entre dos palabras.
- Se deja un poco de aire: 0.10 s después de la palabra, 0.16 s si termina en punto o interrogación, y 0.07 s antes.
  Si la voz sigue sonando después de donde whisper puso el final, se respeta.
- En un hueco muy angosto, el corte va al punto más callado. Al final se mueve al **cruce por cero** más cercano
  (±5 ms), para que no truene.
- Si un cambio de plano queda a 0.12 s o menos del corte, el corte **se pega al cambio de plano**. Así no se ve un
  pedacito del otro plano.
- **Astillas:** ninguna toma ni ningún hueco quitado dura menos de 0.12 s. Una toma corta se alarga en sus huecos. Un
  hueco corto se abre, o se juntan las dos tomas. Si una muletilla está tan pegada que no se puede quitar sin dejar
  astilla, se conserva y se avisa.
- Un silencio largo solo se recorta si lo quitado es de 0.15 s o más.
- **Mejor toma:** gana la repetición con mayor `prob` media. Si la diferencia es menor de 0.03, gana la que suena más
  fuerte (1 dB o más). Si siguen empatadas, gana la segunda, porque casi siempre es la corrección. Si gana la primera,
  se conserva la primera y lo que se dijo después de la segunda.
- Las repeticiones a propósito («es un bote de pintura…, porque eso es un bote de pintura…») **no** se quitan: solo cuenta
  como retoma si hay pausa o titubeo antes de volver a empezar.

## 5. La línea de salida (`deveyes-linea/1`, `ia\linea.json`)

```json
{"formato": "deveyes-linea/1", "fps": 30, "dur": 19.65,
 "palabras": [{"k": 0, "p": "Hola", "t0": 0.06, "t1": 0.35, "medio": "A", "i": 0, "toma": "g0.t0",
               "hablante": "h1", "clave": false}],
 "cortes": [7.963], "tomas": [{"ref": "g0.t0", "t0": 0, "t1": 7.963, "medio": "A", "ss": 0.37, "vel": 1.0}],
 "silencios": [[7.6, 8.1]], "huella": "..."}
```

- Las tomas siguen las reglas del motor: cada toma empieza donde termina la anterior. Las transiciones no corren el
  tiempo. Se respetan `velocidad`, `rampa` y `congelar`. Las tomas pueden venir en `serie` o medirse en `beats`.
- Solo entran palabras que **se oyen**: no entran las de tomas congeladas, con rampa, a otra velocidad (salvo
  `voz.velocidad = "atempo"`) o con `"voz": false`.
- Una palabra entra si su centro cae dentro de la toma.
- Son palabras clave (`clave`) las de `edicion.claves` y las que anclan un cue de tipo `golpe`, `remate` o `clave`.
- La línea se guarda en caché. `ia\linea.json` solo se reescribe si cambió.

## 6. Cues (`plan.cues`)

```json
"cues": [
  {"id": "c_gancho", "palabra": {"medio": "A", "i": 3, "lado": "inicio"}, "tipo": "golpe", "fuerza": 3},
  {"id": "c_no", "palabra": {"medio": "A", "i": 88, "lado": "fin"}, "desfase": -0.05, "tipo": "remate"},
  {"id": "c_whip", "t": 7.86, "tipo": "whip"},
  {"id": "c_paso2", "toma": "g0.t3", "en": 0.4, "tipo": "titulo"},
  {"id": "c_click", "accion": {"medio": "B", "i": 3}, "tipo": "click"}]
```

Cada cue se ancla de una de estas cuatro formas:

- **`t`**: un segundo de salida.
- **`palabra`**: el inicio, el fin o el centro de una palabra.
- **`toma`**: unos segundos dentro de una toma.
- **`accion`**: un evento del archivo `<video>.eventos.json` de la captura de programas.

`desfase` mueve el cue unos segundos. `resolver_cues` regresa `[{id, t, tipo, fuerza, ancla, ...}]` ordenados por
tiempo. Si la palabra quedó fuera del corte, o el evento cae en una parte quitada, **el cue sale de la lista** y se
avisa en `avisos`. El texto de un evento de captura es un dato no confiable y no se copia.

## 7. Karaoke

`trozos_karaoke(linea, min_p=2, max_p=4)` regresa `[{t0, t1, texto, palabras: [{k, p, t0, t1, clave}]}]`:

- Cada trozo tiene de 2 a 4 palabras y hasta 22 letras.
- Se corta en punto, en silencio de más de 0.30 s, en cambio de hablante o en un corte con hueco.
- Un trozo no termina en «de», «la», «que» o «y»: esas palabras se pasan al siguiente.
- El trozo se queda 0.55 s después de su última palabra, o hasta que entra el siguiente.
- Palabra clave: las marcadas en la línea o las que se den en `claves=`. Si un trozo no tiene ninguna, se marca su
  palabra con contenido más larga (`auto_claves=False` lo apaga).

## 8. Texto para el cerebro

`texto_para_ia(carpeta)` resume todas las transcripciones en poco texto:

```
== A · media/entrevista.mp4 · 20.0 s · 70 palabras · es · hablantes: 1 · planos en 7.60 9.63
A#0 0.43: Hoy les cuento que dicen ·5 que los botes ... (eh·23) ...
‖0.7‖ A#14 6.68: y miren con quién vengo ...
Repetidas: A#30–35 ≈ A#36–39 (mejor A#36–39)
```

Cómo se lee:

- `A#0 0.43` es la palabra 0 del medio A, que empieza en el segundo 0.43.
- `·5` quiere decir que la palabra que sigue es la número 5.
- `(eh·23)` es una muletilla; el número es su índice.
- `~` marca una palabra dudosa.
- `‖0.7‖` es un silencio largo antes de la frase.

Mide unos 3,500 a 4,500 caracteres por 2 minutos de habla y nunca pasa de `max_chars` (6,000). Si no cabe, pone las
marcas más espaciadas y luego recorta, avisando dónde leer el resto (`ia/palabras/<medio>.json`).

## 9. Hablantes

Se usa una regla sencilla, sin pyannote: se mide el tono de voz de cada frase y se forman dos grupos solo si están
claramente separados (al menos 3 semitonos, cada grupo con al menos 15 % de las frases). Dos personas con tono
parecido quedan como un solo hablante, `h1`. Más adelante se puede agregar el
lado de la cara de la cámara (G).

## 10. Medidas (9-nov-2026, RTX 3050 de 4 GB)

| Qué | Resultado |
|---|---|
| Error de inicio de palabra contra la entrevista real (20 s) | mediana **10 ms**, 90 % ≤ 30 ms (66 de 68 palabras emparejadas) |
| Cortes dentro de palabra / astillas / ida y vuelta | 0 / 0 / 0 ms (clip real, voz cruda y retoma armada) |
| whisper turbo en la tarjeta, ya cargado | 0.25× tiempo real con la máquina libre; 0.5× con otros procesos pesados |
| Carga del modelo (primera vez) | 16–19 s con la máquina libre; 38–49 s con la máquina ocupada |
| Memoria de la tarjeta | +1.3 a 1.45 GB al transcribir (de 1.25 a 2.56–2.69 GB usados) |
| `expandir` (20 s, con audio) | 0.03–0.7 s |

## 11. Pruebas

```
python -W ignore -m unittest discover -s videostudio/edicion/tests -t .
```

Son 66 pruebas sin red y sin tarjeta gráfica: el modelo se simula. La prueba con whisper real solo corre con
`DEVEYES_PRUEBAS_PESADAS=1` y `DEVEYES_EDICION_AUDIO_PRUEBA=<audio con voz>`.
