# Interacciones entre animaciones (5-oct-2026)

Los actores de una escena (personajes 2D con huesos, modelos 3D, imágenes, objetos, partículas, globos) reaccionan
unos a otros. Todo es **determinista por t** (igual en vista previa y render) y queda como keyframes, IK con
ventana y comportamientos **editables**.

| Pieza | Archivo |
|---|---|
| Traducción del guion (lenguaje alto, prediseñadas, reglas) | `videostudio/animacion/interacciones.py` |
| Integración en el compositor (dos pasadas para reglas por colisión, proximidad, fin o globo) | `videostudio/animacion/compositor.py` |
| Runtime: `puntoDe`, `eventos`, IK con ventana | `app/static/anim/core/motor.js` |
| Runtime: `pegar`, `arco`, `encarar`, `perseguir`, `huir` y `cuando` en los disparadores | `app/static/anim/core/comportamientos.js` |
| Pruebas | `videostudio/animacion/tests/test_interacciones.py` |
| Demo | `salidas/demo_escenas_w1.mp4` (16:9) y `salidas/demo_escenas_w1_9x16.mp4` |

## 1. En el guion (lo que escribe la IA)

`"interacciones": [...]` dentro del `guion` de un overlay. Cada elemento es un **texto** o un **objeto**:

```jsonc
"interacciones": [
  "M le pasa la moneda a N y N celebra a los 6",           // lenguaje alto (interpretar)
  "Cuando M toca a N, N salta",
  {"tipo": "chocar_manos", "entre": ["M", "Zorro"], "t": 2.2},
  {"tipo": "pasar_objeto", "de": "M", "a": "N", "objeto": "moneda", "t": 6, "aparece": 4,
   "luego": [{"quien": "N", "hace": "celebrar"}]},
  {"mira": "N", "a": "M", "desde": 1, "hasta": 8},          // también "sigue" y {"huye": "N", "de": "M"}
  {"pegar": "logo", "a": "M", "hueso": "mano_d", "desde": 2},   // parenting de un objeto a un hueso
  {"cuando": {"fin": "i2"}, "entonces": [{"sonido": "ding"}, {"particulas": "estrellas", "en": "N"}, {"camara": "pulso"}]}
]
```

Cada interacción recibe un `id` (`i1`, `i2`… en orden) que usan las reglas (`"fin": "i2"`) y el editor.

### 1.1 Prediseñadas

| tipo | Qué hace |
|---|---|
| `chocar_manos` | caminan al punto medio; las manos cercanas suben con IK al mismo punto; palmada, estrellas y pulso de cámara. Con un actor sin brazos (3D, imagen, silueta) la mano del otro va a su punto `mano` en vivo y él brinca |
| `pasar_objeto` | el objeto (alias de medio o "moneda"; si no, una estrella) va pegado a la mano de A; A lo ofrece (IK), B lo toma (IK) y pasa a la mano de B. Si B no tiene brazos, el objeto vuela en arco a su `boca` |
| `lanzar_objeto` | como pasar, desde más lejos, en arco alto con giros |
| `abrazo` | se juntan; ambas manos de cada uno a la espalda del otro; corazones |
| `apreton` | manos cercanas al mismo punto a media altura, con 3-4 sacudidas |
| `empujon` | A llega, empuja con las dos manos; B sale despedido (keyframes + inclinación), golpe y temblor |
| `persecucion` | B corre hacia el borde y A lo sigue con retardo (`dur`, `sale`) |
| `baile` | los dos bailan sincronizados, de frente, con las manos unidas que se mecen (`bpm`) |

Opciones comunes: `t`, `dur`, `caminar` (s de acercamiento), `luego` (acciones al terminar), `objeto`,
`tamano_objeto` (fracción del lado menor), `fuerza` (empujón).

### 1.2 Reglas "cuando… entonces…"

Disparadores (`cuando`): `{"t": s}`, `{"beat": N}`, `{"colision": [A, B]}` (alias `toca`), `{"proximidad": [A, B],
"distancia": 0.15}` (fracción del ancho o px), `{"fin": "M"}` / `{"fin": "M:caminar"}` / `{"fin": "i2"}`,
`{"globo": "frase"}` (cuando termina de escribirse) y `{"impacto": "moneda"}` (física, ver §3). `retraso` opcional.

Acciones (`entonces`, una o lista): animación o movimiento (`{"quien", "hace", "hacia", "entra", "sale", …}` como
las `acciones` del guion), `{"sonido": "ding"}`, `{"particulas": "chispas|estrellas|humo|confeti|monedas|corazones",
"en": "N" | [x, y]}`, `{"camara": "temblor|pulso|zoom"}`, `{"globo": {"quien", "texto", "emocion"}}`,
`{"mira": "N", "a": "M"}` y `{"aparece": "logo", "como": "pop"}`.

Colisión, proximidad, fin y globo dependen de la escena ya armada: el compositor hace una **primera pasada** sin
esas reglas, mide los tiempos (cajas aproximadas por keyframes, 30 Hz) y compone la definitiva con todo en tiempos
fijos. Si un disparador nunca ocurre, se avisa y la regla no se aplica.

### 1.3 Lenguaje alto (`interacciones.interpretar`)

Reconoce: «X y Y chocan las manos / choca los cinco con», «X le pasa / da / entrega / lanza la Z a Y», «X abraza a
Y», «se abrazan», «se dan la mano», «X empuja a Y», «X persigue a Y», «X y Y bailan / X baila con Y», «X mira /
sigue a Y», «X huye de Y», «Cuando X toca a Y, Y salta», más «y Y celebra/salta/saluda…» (acción `luego`) y «a los
6 s / en el segundo 6 / en 6 s» (tiempo).

## 2. Runtime (motor de animación)

### 2.1 Puntos con nombre y parenting a huesos

`escena.puntoDe(id, nombre, t)` → `[x, y]` en coordenadas de escena (también en `estado.escena.puntoDe`):
- **rig2d**: extremo del hueso posado (animación + IK + espejo): `mano_d`, `mano_i`, `cabeza`, `pie_d`… o
  `"<hueso>:inicio"`. Alias: `mano` → `mano_d`, `pies` → `pie_d`.
- otros actores: `params.puntos[nombre]` (`[u, v]` del recuadro; el compositor se los pone a los modelos 3D:
  `mano`, `boca`, `cabeza`, `frente`, `lomo`, `pecho`, `espalda`) o puntos típicos (`centro`, `cabeza`, `pies`,
  `mano`, `torso`…).
- contrato opcional para cualquier actor: `export function punto(nombre, t, estado) → [x, y]` locales.

### 2.2 Comportamientos nuevos

| tipo | params |
|---|---|
| `pegar` | `objetivo`, `punto` (hueso o punto), `offset [dx, dy]`, `rot` (hereda el giro), `desde`, `hasta` |
| `arco` | `de {objetivo, punto}`, `a {objetivo, punto}`, `desde`, `hasta`, `altura`, `giros`, `ease` |
| `encarar` | `objetivo`, `frente` (1 si de origen mira a la derecha, -1 si a la izquierda), `zona` px |
| `perseguir` | `objetivo`, `retardo` (0.6), `distancia` px (160), `lado`, `vertical` |
| `huir` | `objetivo`, `distancia` px (180), `inclinar` grados, `lado` |

Varios `pegar` con ventanas encadenan el objeto de mano en mano (pegar → arco → pegar).

### 2.3 Eventos entre actores (`cuando`)

Cualquier comportamiento con eventos (`disparador`, `pulso`, `parpadeo`… y en la cámara `shake`, `pulso`) acepta
`"cuando": {"tipo": "colision|proximidad|separacion|impacto|fin", "a", "b", "distancia", "encoger" (0.25), "desde",
"hasta", "paso" (1/30), "una_vez", "retraso", "umbral"}`. `escena.eventos(cuando)` busca los instantes a paso fijo
desde `desde` (memoizado) y SIN aplicar los comportamientos con `cuando` (no hay recursión): es puro respecto de t.

### 2.4 IK con ventana (para rig2d, lo resuelve el motor)

`params.ik` de un `rig2d` admite, además de lo de `docs/rigging.md` §4: `desde`, `hasta`, `fundido` (peso que entra
y sale), objetivo en keyframes `[{t, x, y, ease}]` y objetivo **dinámico** `{"actor": "Zorro", "punto": "mano"}` (la
mano sigue el punto de otro actor; ese punto se calcula sin IK, así no hay ciclos). Con `espacio: "escena"` el motor
convierte el objetivo a px locales del actor teniendo en cuenta el espejo y se lo pasa a `rig2d` como
`espacio: "motor"`.

**Nota para el agente de rig:** `objetivoEn` de `rig2d.js` no considera `params.espejo` con `espacio: "escena"`
(la mano iría al lado reflejado). El motor ya lo corrige antes de llegar a rig2d; si se arregla allá, conservar el
valor `"motor"` como "ya convertido". Pedido: exportar `punto(nombre, t, estado)` desde rig2d (hoy el motor usa
`poseEn` + `nucleo.matrices`, que funciona igual).

### 2.5 Física

Choques, rebotes y empujes de objetos rígidos siguen siendo los de planck.js (`fisica` en los actores). Las reglas
con `{"impacto": "<id>"}` se resuelven en el runtime: solo pueden hacer saltar, sacudir, pulsar, girar, parpadear a
un actor o sacudir la cámara (los sonidos de un impacto físico no se conocen al componer).

## 3. Contrato del panel «Interacciones» del editor (lo monta el agente del editor)

- **Fuente de verdad**: la lista `guion.interacciones` del overlay en `ia/plan.json`. El panel la muestra, la
  edita y guarda; la app recompone la escena (mismo flujo que editar el guion). No editar el JSON de la escena.
- **Marcadores**: la escena compuesta trae `escena.interacciones = [{id, tipo, t, hasta, entre: [ids],
  descripcion}]` (también en `informe.interacciones`). Pintarlos en la línea de tiempo de la escena (de `t` a `hasta`,
  `t` en s desde `t_in` del overlay) con su `descripcion`; clic → seleccionar la interacción en el panel.
- **Formulario por fila**: tipo (prediseñada, mirada/seguir/huir, pegar, regla) → campos:
  - prediseñadas: `entre` (dos personajes de la escena), `t`, `dur`, `objeto` (si aplica), `luego` (acciones).
  - regla: «Cuando» (t, beat, colisión, proximidad + distancia, fin de… [personaje o interacción], frase de globo,
    impacto) y «Entonces» (lista: animación, mover, sonido, partículas, cámara, globo, mirar, aparecer).
  - texto libre: un campo «Descríbelo» que guarda la cadena tal cual (se interpreta al componer).
- **Avisos**: `informe.avisos` (p. ej. «el disparador … no ocurre en la escena») se muestran bajo el panel.
- API útil: `POST /api/anim/interacciones/interpretar {texto}` → `{"interacciones": [...]}` (para previsualizar lo
  que entendió la app de un texto) y `GET /api/anim/interacciones/tipos` → prediseñadas, disparadores y acciones.

## 4. Límites conocidos

- Los puntos de los modelos 3D son fijos en su recuadro (no siguen huesos 3D): el hocico del zorro se aproxima.
- Colisión/proximidad del compositor usan cajas aproximadas por keyframes (no por la silueta ni por comportamientos);
  las del runtime (`cuando`) usan las cajas reales del actor.
- Las interacciones no recolocan a un personaje que ya se movió con comportamientos (seguir/perseguir).
