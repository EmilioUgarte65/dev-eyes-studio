# Caras: boca con lip-sync, ojos, cejas y expresiones (`videostudio/animacion/caras` + `anim/caras`)

**Fecha:** 5-oct-2026. Le pone cara a cualquier personaje 2D (rig de Leo y Nico en pixel art, dibujos y fotos):
detección de boca, ojos y cejas; visemas en el estilo del personaje; lip-sync automático desde la voz (VAD,
energía y whisper) o desde los blips de los globos; parpadeo y mirada deterministas, y expresiones que además
mueven la postura del rig.

| Ruta | Qué es |
|---|---|
| `videostudio/animacion/caras/deteccion.py` | landmarks (MediaPipe) o heurística de pixel art → spec `de-cara` + parche sin rasgos |
| `videostudio/animacion/caras/visemas.py` | lip-sync en español: `visemas(audio \| texto+tiempos)` → `[[t, visema]]` |
| `videostudio/animacion/caras/expresiones.py` | 8 expresiones + capa de emoción (postura) |
| `videostudio/animacion/caras/escena.py` | `agregar_caras(esc)`, `foto_que_habla(...)`, `actor_cara(...)`, `guion_a_caras(guion)` |
| `videostudio/animacion/caras/api.py` | router `/api/caras/…` (falta montarlo en `app/server.py`, ver §7) |
| `videostudio/animacion/caras/demo.py` | demo `salidas/demo_caras_w1.mp4` |
| `app/static/anim/caras/visemas.js` | formas de visema, blips → visemas, parpadeo y mirada (funciones puras de t) |
| `app/static/anim/caras/expresiones.js` | misma tabla de expresiones + `capaEmocion`, `posturaEn` y `aplicarPostura` (para el rig) |
| `app/static/anim/caras/dibujo.js` | dibujo pixel, ilustrado y foto (malla de triángulos que deforma la boca real) |
| `app/static/anim/caras/montaje.js` | `cargarCara(pc, recursos, rig)`: lo usan el actor `cara` y el gancho de rig2d |
| `app/static/anim/actores/cara.js` | actor `cara` (sobre un rig2d, o foto o dibujo suelto) |
| `assets/caras/<rig>.cara.json` | cara detectada (y ajustada a mano) de cada rig |
| `.cache/caras/face_landmarker.task` | modelo de MediaPipe (3.7 MB; se descarga solo si falta) |

## 1. Detección (investigación y decisión)

| Opción | Licencia | Decisión |
|---|---|---|
| **MediaPipe Face Landmarker** (`mediapipe` 1.0.1, 478 puntos con iris) | Apache-2.0 (código y modelo `face_landmarker.task`) | **Elegido.** CPU con XNNPACK, ~0.05 s por imagen (0.3 s con la carga). Se instaló con `pip install --no-deps mediapipe absl-py` para no meter `opencv-contrib-python` encima de `opencv-python` (las demás dependencias ya estaban). No usa la GPU (no hace falta). |
| dlib 68 puntos / InsightFace | modelos de entrenamiento con restricciones o solo uso no comercial | descartados |
| RTMW (rtmlib, 133 puntos con cara) | Apache-2.0 | posible respaldo: espera un cuerpo, no un retrato |

- **Fotos e ilustraciones:** landmarks → boca (comisuras, borde interior de los labios, nariz, mentón), ojos
  (párpados e iris), cejas y paleta (piel de las mejillas, labio).
- **Pixel art (Leo y Nico):** se estima el bloque del dibujo por autocorrelación de bordes (M 6.25 px, N 8.06 px:
  los sprites están reescalados) y se busca la cara en la caja del hueso `cabeza`, ampliada ×3 sin suavizado.
  M (3/4) sale con MediaPipe; N (perfil) no tiene cara para MediaPipe y usa la **heurística**: máscara de piel →
  componente de la cara → rasgos = píxeles no-piel con piel arriba y abajo (u a los lados), sin tocar el borde de
  la silueta; ojo en la mitad superior hacia el frente, boca en el tercio inferior, ceja encima del ojo (si no
  hay, se dibuja por código con `codigo: true`).
- **Parche:** recorte de la cara con boca, ojos y cejas borrados (pixel art: el color de piel más cercano; foto:
  `cv2.inpaint`). El dibujo pone el parche y encima los rasgos animados.
- **Ajuste manual:** `ajustar(spec, cambios)` / `POST /api/caras/ajustar` (§6).

### Formato `de-cara` (coordenadas en px de la imagen; en un rig, px de `rig.json` = px de su textura)

```jsonc
{ "formato": "de-cara", "version": 1, "estilo": "pixel" | "foto" | "ilustrada", "metodo": "mediapipe" | "heuristica",
  "rig": "n-0cb907", "hueso": "cabeza", "bloque": 8.06, "frente": 1, "manual": false, "confianza": 0.5,
  "cara": [x0, y0, x1, y1],
  "boca": {"x", "y", "ancho", "alto", "angulo", "comisuras"?, "labio_sup"?, "labio_inf"?, "nariz"?, "menton"?},
  "ojos": [{"x", "y", "ancho", "alto", "iris", "r", "parpado_sup"?, "parpado_inf"?}],
  "cejas": [{"x", "y", "ancho", "alto", "codigo"?}],
  "paleta": {"piel", "sombra", "contorno", "boca", "labio", "interior", "dientes", "lengua", "rubor", "blanco_ojo", "pupila", "ceja"},
  "parche": {"x", "y", "png": "data:image/png;base64,…"} }
```

## 2. Visemas y lip-sync (`visemas.py` = `visemas.js`)

`X` cerrada · `A` · `E` (e, i) · `O` · `U` · `MBP` (m, b, **v**, p: en español la v es bilabial) · `FV` (f) ·
`C` (resto de consonantes, semiabierta) · `S` sonrisa (solo expresiones). Cada visema tiene una forma
`{abre, ancho, redondo, dientes, presion, labio_inf, curva}`; el runtime interpola 0.06 s entre visemas.

**API (Python):**

```python
from videostudio.animacion.caras.visemas import visemas
visemas(palabras=[[0.1, 0.5, "Hola"], [0.55, 1.0, "mundo"]])            # tiempos de whisper
visemas(texto="¡Hola, N!", blips=True, cps=15, inicio=2.0)              # boca de un globo con blips
visemas(texto="Buenos días", inicio=1, dur=1.2)                         # texto sin tiempos
visemas(audio="voz.wav", inicio=3.0)                                    # voz: whisper + energía
visemas(audio="voz.wav", texto="Hola a todos", whisper=False)           # voz + texto conocido (sin whisper)
# → [[t, "O"], [t, "C"], …, [t, "X"]]   (t en s de la escena; cada uno se mantiene hasta el siguiente)
```

- **Reglas por letra** (`fonemas_palabra`): dígrafos `ch`, `ll`, `rr`, `qu`/`gu`+e/i (u muda), `h` muda, `y`
  final = i, `x` = dos consonantes. Cada palabra se reparte entre sus fonemas por peso (vocal 1, consonante 0.7,
  bilabial 0.8); los de menos de 45 ms se funden con el vecino salvo los cierres `MBP`; entre palabras con más
  de 90 ms de hueco la boca se cierra.
- **Audio** (`visemas_audio`): `voz.util.decodificar` a 16 kHz → envolvente RMS de 10 ms → tramos con voz
  (umbral entre los percentiles 10 y 95). Con palabras de `voz.subtitulos.transcribir` (faster-whisper,
  tiempos por palabra) se alinea por palabra y la energía cierra la boca en silencios que whisper no marcó.
  Sin whisper y con texto: el texto se reparte en los tramos con voz. Sin nada: solo energía (cruces por cero
  altos → E, fuerte y grave → O, si no A/C). Medido: 6 s de voz TTS → 54 visemas en ~28 s (casi todo es cargar
  whisper `small`).
- **Blips de los globos** (`visemas_blips`): usa `sonidos.tiempos_letras` y `sonidos.suena`, el mismo conteo de
  letras que los blips; cada cambio de boca cae en el milisegundo de su blip. Las consonantes no bilabiales
  anticipan la vocal siguiente (o/u redondean) y las pausas de puntuación cierran la boca. `visemas.js` tiene la
  misma regla (la prueba compara ambas).

## 3. Expresiones y capa de emoción (`expresiones.py` = `expresiones.js`)

`normal, feliz, triste, enojado, sorprendido, asustado, enamorado, pensativo` (+ sinónimos: `amor` →
enamorado, `grito` → enojado, `miedo` → asustado, `pensamiento` → pensativo…). Cada una define:

- `boca {curva, abre, ancho, ladeo}`, `cejas {alto, angulo}` (+ interior arriba = tristeza, − = enojo),
  `ojos {abre, pupila, mirada, rubor}`;
- `postura {cabeza, torso, hombros, velocidad, amplitud, rebote, temblor}`: la **capa de emoción** para el rig.

Tramos: `[{desde, hasta, emocion, intensidad=1, fundido=0.3}]` (s de escena), mezclados con fundido
(`emocionEn` / `emocion_en`). Mientras habla, la boca toma el visema y la expresión suma curva y ancho; en
silencio manda la expresión (p. ej. sonrisa, boca de lado en pensativo).

**API para el agente de rig** (`anim/caras/expresiones.js`):

```js
import { capaEmocion, posturaEn, aplicarPostura } from "../caras/expresiones.js";
capaEmocion("triste", 0.8)   // {cabeza: 11.2, torso: 6.4, hombros: 0.64, velocidad: 0.8, amplitud: 0.76, rebote: 0.6, temblor: 0}
posturaEn(tramos, t)         // la misma, mezclada por tramos
aplicarPostura(R, pose, p, t, {signo: R.frente, peso: 1})   // suma cabeza/torso (+ = hacia abajo o adelante),
                                                            // brazos pegados (hombros) y temblor (9 Hz)
// velocidad, amplitud y rebote son multiplicadores que el rig aplica a sus clips (caminar triste, feliz…)
```

En Python: `capa_emocion(emocion, intensidad)` y `escena.poses_emocion(tramos, frente)` (keyframes `poses` de
rig2d con cabeza y torso; lo usa el adaptador mientras no exista el gancho).

## 4. Dibujo

- **Pixel (Leo y Nico):** parche + boca dibujada por código en bloques del tamaño del pixel art con la paleta del
  personaje (línea de la boca = piel oscurecida y cálida; interior, dientes, lengua; comisuras arriba o abajo
  por la expresión; de perfil la boca abierta se corre un bloque al frente). Ojos reales copiados del dibujo:
  cerrados = línea, medio cerrados = párpado de piel, muy abiertos = un bloque de blanco (ojos de 3+ bloques);
  la pupila se corre 1 bloque con la mirada en ojos de 3+ bloques. Cejas reales desplazadas por bloques (mitad
  interior y exterior por separado para el ángulo). Rubor de 2×1 bloques.
- **Ilustrada:** igual pero boca vectorial (curvas Bézier) y desplazamientos continuos.
- **Foto (deformación de la boca real):** malla de triángulos (16 columnas; 6 filas arriba y 9 abajo) partida
  por el borde interior del labio de abajo: el labio de arriba sube un poco y la mandíbula baja con el mentón;
  el hueco se rellena con el interior de la boca (dientes de arriba dibujados solo si la foto tiene la boca
  cerrada; lengua si abre mucho). El ancho y las comisuras (sonrisa) se mueven en una banda alrededor de los
  labios. Párpados = polígono de piel entre el párpado superior y el inferior + línea de pestañas; mirada =
  malla del iris recortada al contorno del ojo; cejas = malla con caída suave.

## 5. Integración

### 5.1 Actor `cara` (adaptador, funciona hoy)

```jsonc
{ "id": "cara_M", "tipo": "cara", "z": 10.5,
  "params": { "sobre": "M", "rig_actor": { /* copia de id, params, pivote y t_in del actor rig2d M */ },
              "cara": "C:/…/assets/caras/m-d40699.cara.json",
              "hablar": [{"texto": "¡Hola, N!", "desde": 1.9, "cps": 21.7}],     // boca con los blips
              "visemas": [[t, "A"], …],                                         // o lip-sync de una voz
              "emocion": "normal", "emociones": [{"desde": 1.9, "hasta": 4.3, "emocion": "feliz"}],
              "mirada": {"a": "N"},                // o [x, y] o [{t, x, y} | {t, a: "N"}]; mirada_viva: true
              "parpadeo": true, "parpadeo_cada": 4, "ojos_cerrados": [[t0, t1]],
              "amplitud_boca": 1, "transicion": 0.06, "postura": true, "semilla": 7 } }
```

El adaptador recalcula la pose del rig con `rig2d.poseEn` (mismos params) y dibuja en el hueso `cabeza` con la
transformación del actor rig (`escena.transformDe`); si el rig está en un cuadro de sprite real no dibuja.
Foto o dibujo suelto: `{"tipo": "cara", "params": {"src": "foto.jpg", "ancho": 800, "cara": {spec}, "visemas": …}}`.

**Python (para el agente de escenas):**

```python
from videostudio.animacion.caras.escena import agregar_caras, foto_que_habla, guion_a_caras
r = componer(guion, …)
agregar_caras(r["escena"], emociones=guion_a_caras(guion),                 # + emociones de la IA
              voces={"N": {"audio": "voz_n.wav", "t": 3.2}})              # lip-sync de una pista de voz (TTS)
# → una `cara` por personaje rig2d: boca con los blips de SUS globos, emoción del globo (amor, grito…) y las
#   de `emociones`, mirada al otro personaje (o al que habla si son más), postura por `poses` si el rig no trae.
foto_que_habla("foto.jpg", audio="voz.wav", inicio=0.5, x=960, y=500, ancho=800)   # actor listo
```

`guion_a_caras` lee del guion de la IA acciones `{"quien": "N", "hace": "expresion", "emocion": "feliz", "t":
4, "dur": 2}` (o `"hace": "feliz"`) y los diálogos con emoción (`["N", "¡Claro!", "feliz"]`, la emoción viaja
en el globo). Así «N responde feliz» queda como diálogo con emoción `feliz`.

**Para el agente de voces:** `visemas(audio=wav, palabras=[[t0, t1, palabra]], inicio=t)` acepta los tiempos de
palabras que ya tenga el TTS (sin correr whisper) y `agregar_caras(voces={id: {"audio", "t", "palabras"}})`.

### 5.2 Gancho pedido al agente de rig (aún NO existe en rig2d.js al 5-oct)

Lo que necesito en `anim/actores/rig2d.js` (3 cambios; todo lo demás ya está en `anim/caras/montaje.js`):

```js
// 1) cargar(): si hay params.cara, montar la cara
if (params.cara) { const { cargarCara } = await import("../caras/montaje.js"); datos.cara = await cargarCara(params.cara, recursos, rig); }
// 2) poseEn(): capa de emoción (antes de limitar)
if (d.cara && d.cara.postura) d.cara.postura(R, pose, t);
// 3) dibujar(): después de dibujarMalla, con el mismo ctx (sin el espejo aplicado)
if (d.cara) { const ic = d.R.idx.get(d.cara.hueso); if (ic !== undefined)
  d.cara.dibujar(ctx, t, e, { M: M[ic], k: d.k, w: d.w, espejo: !!e.params.espejo, img: d.img }); }
```

`params.cara` = los mismos parámetros del actor `cara` sin `sobre`/`rig_actor` (§5.1). Con el gancho, el actor
`cara` deja de hacer falta (y la postura deja de ir por `poses`). Un `capas_cara` genérico (lista de capas por
hueso) también sirve si llama a `cargarCara` y a esos tres métodos.

### 5.3 Controles para el inspector (los monta el agente del editor)

| Control | Parámetro | API |
|---|---|---|
| Detectar cara / Volver a detectar | — | `GET /api/caras/rig/<id>[?redetectar=1]`, `POST /api/caras/detectar {ruta, estilo, caja}` |
| Arrastrar boca, ojos y cejas en el visor (o en el editor de huesos); ancho y alto con tiradores | `boca/ojos/cejas {x, y, ancho, alto}` | `POST /api/caras/ajustar {rig, cambios}` (rehace el parche y guarda) |
| Estilo (pixel / ilustrada / foto) y paleta (piel, línea de boca, interior, dientes) | `estilo`, `paleta` | igual |
| Lip-sync: «Desde los globos» (automático), «Desde una pista de voz…» (elige el audio), «Desde texto» | `hablar`, `visemas` | `POST /api/caras/visemas {audio \| texto, inicio, blips, cps}` |
| Pista de visemas en la línea de tiempo (keyframes editables, menú con los 9 visemas) | `visemas` | `GET /api/caras/catalogo` |
| Emoción base + tramos de emoción con intensidad (0-1.5) y fundido | `emocion`, `emociones` | catálogo |
| Mirada: fija (x, y), a un actor, keyframes; «mirada viva» | `mirada`, `mirada_viva` | — |
| Parpadeo on/off, cada cuántos s, cerrar ojos en un tramo | `parpadeo`, `parpadeo_cada`, `ojos_cerrados` | — |
| Amplitud de la boca, suavizado entre visemas, «la emoción mueve la postura» | `amplitud_boca`, `transicion`, `postura` | — |

## 6. API `/api/caras` (`caras/api.py`)

`GET /catalogo` (visemas con su forma, expresiones, sinónimos) · `GET /rig/{id}` (spec del rig; la detecta y
guarda la 1.ª vez) · `POST /detectar {ruta, estilo, caja, frente}` · `POST /ajustar {rig | spec+imagen,
cambios}` · `POST /visemas {audio | texto | palabras, inicio, dur, cps, blips, whisper}` → `{visemas}`.

## 7. Pendiente de otros dueños

- `app/server.py`: `from ..animacion.caras.api import router as _router_caras` + `app.include_router(_router_caras)`
  **antes** de los montajes de archivos estáticos (si va después, la ruta comodín responde 404). Probado en una
  copia del servidor en el puerto 8804 con el router al frente: `/catalogo`, `/rig/n-0cb907` y `/visemas` OK.
- rig2d.js: el gancho de §5.2.
- Compositor: llamar a `agregar_caras` después de `componer` (y pasarle `guion_a_caras(guion)` y las voces TTS).
- Editor: los controles de §5.3.
- `requirements-analisis.txt`: `mediapipe==1.0.1` (instalar con `--no-deps` + `absl-py`).

## 8. Pruebas y demo

`python -m unittest videostudio.animacion.caras.tests.test_caras` → **13 pruebas OK** (~35 s):
reglas del español; **visemas de una frase con tiempos**; blips = `sonidos.py` (cada cambio cae en su blip) y
JS = Python; audio con texto y solo energía; **parpadeo determinista** (otro proceso, orden inverso, otra
semilla); tablas JS = Python; **detección en una foto de ejemplo** (astronauta de la NASA, dominio público, de
scikit-image) y en el pixel art de Leo y Nico; estimación del bloque; escena con caras en Node (habla con el blip,
feliz, N escucha, M mira a N, determinista); API.
Arnés de Node: `caras/tests/caras_node.mjs`.

Demo: `python -m videostudio.animacion.caras.demo` → `salidas/demo_caras_w1.mp4` (Leo y Nico platican con globos y
blips, boca sincronizada, expresiones, parpadeo y mirada; luego la foto de la astronauta habla con la voz TTS de
Windows «Sabina» con lip-sync por whisper). Las escenas quedan en `salidas/demo_caras_w1.escenas.json`.

## 9. Limitaciones

- De perfil (N) MediaPipe no ve cara: la heurística puede fallar con otros dibujos → ajuste manual.
- En pixel art la mirada solo se nota en ojos de 3+ bloques (los de Leo y Nico son de 2).
- La deformación de fotos supone la cara casi de frente (sin rotar la malla con `angulo`).
- Sin el gancho, el adaptador duplica el cálculo de la pose del rig por cuadro (~0.1 ms) y la postura de la
  emoción solo se escribe en rigs sin `poses` propias.
