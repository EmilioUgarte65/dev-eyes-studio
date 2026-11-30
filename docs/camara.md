# Cámara virtual por cuadro (`videostudio/camara/`)

La cámara virtual decide, en cada cuadro de una toma, **qué parte del video original se ve**. Funciona como un
camarógrafo:

- sigue a la persona;
- la encuadra bien;
- se acerca de golpe en las palabras clave;
- se asienta después de cada corte;
- se mueve un poquito, como si la cámara estuviera en la mano;
- hace barridos rápidos (whip) y se ladea (tilt).

Imita a la cámara de la entrevista de referencia (`escena.py` + `camara_v2.py`), pero sirve para cualquier video.

La usa el compositor por cuadro (paquete N) en las tomas que traen `cuadro`. Las tomas clásicas siguen con el zoompan
de ffmpeg.

## Lo más importante

- **La ventana nunca sale del video original.** Si un giro o un barrido iba a enseñar un borde, la cámara sube el zoom
  lo mínimo o mueve el centro, y lo avisa.
- **Funciona con cualquier aspecto.** De horizontal (16:9) a vertical (9:16), de cuadrado a vertical, etc. Con
  `zoom` 1.0 la salida cubre la fuente con el mínimo recorte.
- **Es determinista.** El mismo plan da exactamente la misma cámara en cualquier proceso. Así N puede renderizar la
  toma por tramos en paralelo.

## Cómo se escribe en el plan

Va dentro de la toma, en `cuadro.camara`. Los tiempos `t` cuentan desde el inicio de la toma. Un `cue` es el id de un
cue del plan (F lo convierte a tiempo absoluto). Cada golpe, clave, whip, tilt o sacudida lleva `t` o `cue`, y
opcionalmente `desfase` en segundos.

```json
"cuadro": {"camara": {
  "modo": "sujeto", "sujeto": "cara",
  "encuadre": {"tercios": true, "aire_cabeza": 0.08},
  "golpes": [{"cue": "c_gancho", "zoom": 0.12}, {"cue": "c_no", "fuerza": 3, "doble": true}],
  "claves": [{"t": 3.0, "zoom": 1.35, "ease": "suave"}],
  "whip": [{"cue": "c_whip1", "dir": "derecha"}],
  "tilt": [{"cue": "c_no", "fuerza": 2}],
  "sacudidas": [{"cue": "c_gancho", "fuerza": 0.6}]
}}
```

### Modo y sujeto

| Campo | Valores | Qué hace |
|---|---|---|
| `modo` | `fijo` (por defecto), `sujeto` | `fijo`: la cámara no sigue a nadie (centro fijo o claves). `sujeto`: sigue a lo que diga `sujeto`. |
| `sujeto` | `cara`, `cursor`, `acciones`, `movimiento`, `auto` | `cara`: la cara más grande. `cursor`: el puntero en grabaciones de pantalla. `acciones`: las cajas de clics y escritura que marca A2. `movimiento`: la región que contiene más actividad. `auto`: `cara` si hay caras; si no, `movimiento`. |
| `zoom_base` | número 1–4 o `"auto"` | `auto` con caras: acerca hasta que la cara mide `encuadre.tam_cara` del alto. No amplía la fuente más de 2×. |
| `zoom_max` | número | Tope de zoom. |
| `centro` | `[x, y]` | Centro de la ventana en modo fijo (0..1 de la fuente). |

### Encuadre (`encuadre`)

- `tercios` (sí por defecto): los ojos van en la línea del tercio superior. En salidas horizontales, si la persona mira
  hacia un lado, la cara va en el tercio contrario.
- `aire_cabeza` (0.08): espacio mínimo arriba de la cabeza, como fracción del alto.
- `aire_mirada` (0.06): espacio extra hacia donde mira la persona. Se calcula con los puntos de YuNet (nariz contra
  ojos).
- `tam_cara` (0.20): tamaño de la cara para `zoom_base: "auto"`.
- `x`, `y`: dónde va la cara en la salida, si quieres forzarlo. Por ejemplo, `y: 0.55` deja espacio para un título
  arriba.

### Seguimiento (`seguir`)

La cámara sigue «con pereza»: no persigue cada movimiento de la cabeza.

- **Plano quieto:** si la cara no sale de la zona muerta, el encuadre del plano queda **fijo**, como en la entrevista.
- **Persona que se mueve:** la cámara la acompaña con suavizado y sin retraso.
- En cada corte de plano de la fuente, la cámara **salta** al nuevo encuadre; no se desliza.

Parámetros:

- `zona_muerta` (0.035 del cuadro);
- `suavizado` (0.35 s).

### Claves (`claves`)

`{"t" | "cue", "zoom", "x", "y", "sujeto_x", "sujeto_y", "pan_x", "pan_y", "rot", "ease"}`.

El `ease` dice **cómo se llega a esa clave** desde la anterior:

| `ease` | Cómo se llega |
|---|---|
| `corte` | Salto en ese instante. |
| `resorte` | Llega con rebote, en ~0.5 s. |
| `suave` | Curva quíntica. |
| `rapido` | Arranca rápido y frena. |
| `lineal`, `entrada`, `salida` | Igual que en las tomas clásicas. |

Con una sola clave, la cámara parte del encuadre automático y llega a la clave.

Qué mueve cada campo:

- `x` / `y`: el centro de la ventana (modo fijo).
- `sujeto_x` / `sujeto_y`: dónde va la persona en la salida.
- `pan_x` / `pan_y`: igual que el pan clásico (−1..1).

### Golpes de zoom (`golpes`)

El zoom llega a su **pico exacto en el cue** (±1 cuadro).

| Campo | Por defecto | Qué hace |
|---|---|---|
| `zoom` | según `fuerza`: 0.05 / 0.08 / 0.12 (fuerza 1 / 2 / 3) | Cuánto zoom suma el golpe. |
| `ataque` | 0.06 s | Lo que tarda en llegar al pico. |
| `mantener` | 0 s | Cuánto se queda en el pico. |
| `soltar` | 0.6 s | Lo que tarda en regresar, con un bamboleo suave. |
| `doble` | — | Repite el golpe 0.22 s después, al 60 %. Es el «snap zoom» de la entrevista. |
| `desenfoque` | — | Agrega desenfoque de zoom mientras sube. |
| `rebote` | `true` | Con `false`, el regreso va sin bamboleo. |

### Whip (`whip`)

`{"cue", "dir": derecha|izquierda|arriba|abajo, "dur": 0.22, "fuerza"}`.

Es un barrido muy rápido. El contenido sale acelerando y entra frenando. Lleva **desenfoque direccional solo dentro del
intervalo [a, b] del whip**: unos 300 px@1080 en el centro.

Si el cue cae en un corte entre dos tomas, cada toma pinta su mitad: la primera la salida y la siguiente la entrada.
Para esto el whip **debe ir anclado a un cue**. Durante el whip la cámara se acerca un poco (escondido bajo el
desenfoque) para tener espacio sin salirse de la fuente.

### Tilt y sacudidas

- **Tilt** (`tilt`): `{"cue", "grados" | "fuerza", "dur": 0.75}`. La cámara se ladea con rebote, como el dutch tilt de
  la entrevista. Con `fuerza` alterna el lado; el giro real es 1.7° / 3.0° / 4.3°.
- **Sacudida** (`sacudidas`): `{"cue", "fuerza": 0..1 | "px", "dur": 0.5, "giro": true}`. `fuerza` 1 equivale a 26
  px@1080; la sacudida cae en ~0.5 s y también gira un poco.

### Más ajustes

| Campo | Por defecto | Qué hace |
|---|---|---|
| `deriva_mano` | 1.0 con caras o movimiento; 0 en pantallas | Movimiento suave de cámara en mano: unos 2–3 px y 0.6°. |
| `asentar_tras_corte` | 0.35 s | Al empezar la toma y en cada corte de la fuente, entra 2.2 % más cerca y se asienta. También acepta `{"dur", "zoom"}`. |
| `acciones` | — | Para A2. Ver la tabla de abajo. |
| `auto_cues` | `false` | Con `true`, los cues de tipo `golpe` y `remate` dan golpe (y sacudida si su fuerza es ≥ 2), y los de tipo `whip` dan whip. |
| `desenfoque_cortes` | 0 | De 0 a 1: desenfoque de zoom ±3 cuadros alrededor de los cortes. |

Ajustes de `acciones`:

| Campo | Por defecto | Qué hace |
|---|---|---|
| `anticipo` | 0.25 s | La cámara **llega antes** de cada clic o escritura. |
| `ir` | 0.45 s | Lo que tarda el viaje hasta la caja. |
| `mantener` | 1.0 s | Cuánto se queda encuadrada después del último evento. |
| `soltar` | 0.6 s | Lo que tarda en volver al plano abierto. |
| `llenar` | 0.45 | Qué tanto del cuadro ocupa la caja. |
| `zoom_max` | 2.2 | Tope de zoom; además, la fuente nunca se amplía más de 4×. |
| `agrupar` | 1.6 s | Eventos más juntos que esto se encadenan sin volver al plano abierto. |

## Cómo lo usa N (API)

```python
from videostudio import camara
errs = camara.validar(spec, "timeline[0].tomas[2].cuadro.camara")      # al validar el plan
spec = sh.cuadro.get("camara") or camara.desde_toma_clasica(sh)        # toma sin cámara: la clásica traducida
p = camara.pista(sh.src, sh.ss, dur_fuente, plan.fps, cache_dir, sujeto=spec.get("sujeto", "cara"))
cam = camara.resolver(spec, ctx, pista=p, toma=sh, src_wh=(w_dec, h_dec))
tr = cam.en(n)                          # {"cx","cy","zoom","rot","mb","caras","vel"}
M = camara.matriz(tr, (w_dec, h_dec), (plan.VW, plan.VH))
img = cv2.warpAffine(fuente, M, (plan.VW, plan.VH), flags=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_REFLECT)
```

Cómo sabe la cámara en qué segundo de la fuente está cada cuadro:

- Si N le pasa `ctx.fuente` (`ss`, `vel`, `rampa`, `congelar`, `ancho`, `alto`, como lo arma `cuadro/compositor.py`),
  la cámara saca de ahí el mapa de tiempo y el aspecto. Así los cortes de la fuente y los clics caen en el cuadro
  correcto aunque haya velocidad o rampa.
- Si no, usa `toma=sh` o `t_fuente`.

Un recorte con posición se pasa como `recorte_px=(x, y, w, h)`.

Qué significa cada campo de `tr`:

- `mb`: desenfoque de movimiento.
  - `{"tipo": "direccional", "fuerza": px@1080, "angulo": 0|90}`: whip.
  - `{"tipo": "zoom", "fuerza": 0..0.08, "centro": [x, y]}`: golpes con desenfoque y cortes.
- `vel`: cuántos px@1080 se mueve la imagen en ese cuadro. Sirve para decidir el desenfoque por subcuadros.
  `cam.en(n + 0.25)` interpola subcuadros.
- `caras`: cajas de cara en la SALIDA. Las usan N, para no poner luz ni texto encima, y P, para el chequeo «texto
  sobre cara».

Otras funciones de `cam`:

- `cam.huella()` entra a la clave de caché de la toma.
- `cam.eventos()` da whips, golpes, sacudidas, tilts y acciones en tiempo absoluto, para que M ponga sonidos.
- `cam.guardar(ruta)` escribe `deveyes-camara/1`, para depurar.

Detalles de `pista`:

- Usa YuNet (el modelo de `analysis.etapas.caras`) cada 5 cuadros, flujo óptico entre detecciones y suavizado
  one-euro de ida y vuelta.
- Detecta cortes de plano: secos, de planos casi iguales y transiciones rápidas.
- Se guarda en caché en `<caché>/camara/pista_<hash>.json`.

## Límites conocidos

- El seguimiento del **cursor** usa `analysis.etapas.cursor`, que funciona en pantallas quietas (apps, documentos).
  En juegos o videos con mucho movimiento no lo encuentra: la cámara queda abierta y avisa. Para programas, lo mejor
  son las acciones de A2 (`sujeto: "acciones"`).
- Con muchas personas, sigue a la cara más grande y se queda con ella hasta el siguiente corte. Las demás caras sí
  salen en `caras`, para protegerlas.
- No hay «wrap» en el whip (la entrevista mostraba el otro lado de la imagen): aquí la ventana no sale de la fuente y
  el barrido se vende con el desenfoque.
- Una fuente de baja resolución en vertical ya viene muy ampliada: el zoom a acciones se limita para no verse borroso.

## Pruebas

```powershell
python -W ignore -m unittest videostudio.camara.tests.test_camara videostudio.camara.tests.test_seguimiento
```

Son 34 pruebas sintéticas: sin red y sin caras reales. Cubren:

- geometría y cobertura con giros, whips y sacudidas al azar;
- golpes en su cue;
- whip solo dentro de [a, b] y cruzando el corte entre tomas;
- plano quieto sin temblor;
- salto en cortes de plano;
- anticipo de acciones;
- reencuadre 16:9 → 9:16;
- toma clásica traducida;
- determinismo y `en(n)` < 2 ms;
- seguimiento sobre un video sintético con un corte.
