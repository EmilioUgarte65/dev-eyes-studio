# Catálogo de efectos (`videostudio/efectos`)

Efectos de cámara, tiempo, estilo/glitch, color, distorsión, partículas pixel art, transiciones y texto animado
para el motor de Dev-eyes Studio. Cada efecto es **un nombre + parámetros con defaults**; se aplica por toma, por
grupo o por rango de tiempo global, y los que son "de golpe" (⏱) se pueden sincronizar al beat.

- Código: `videostudio/efectos/` (registro en `nucleo.py`, un módulo por categoría).
- Reel para elegir: `salidas/catalogo_efectos.mp4` (cada efecto 2-3 s, rotulado en la barra inferior).
- Demo de presets: `salidas/demo_presets.mp4` (30 s).
- Planes de ambos: `videostudio/efectos/demos/*.plan.json` (se regeneran con `python -m videostudio.efectos.demos.construir`).
- Catálogo compacto para el LLM (generado del registro): `videostudio/brain/prompts/efectos.md`.
- Fragmento de schema: `videostudio/efectos/schema_efectos.json`, ya fusionado en `plan.schema.json` (ver §8).

## 1. Uso en el plan

```jsonc
// en una toma (tiempos locales a la toma: 0 = el corte)
{ "fuente": "B", "inicio": 214, "beats": 4,
  "efectos": ["impacto", {"efecto": "bounce", "fuerza": 0.05}, {"efecto": "lut", "nombre": "neon_gamer", "intensidad": 0.8}] }

// en un grupo: se aplican a CADA toma del grupo (ideal para series/montajes: un golpe en cada corte)
{ "id": "drop", "efectos": [{"efecto": "crash_zoom", "fuerza": 0.2, "retorno": true}], "tomas": [ ... ] }

// globales (raíz del plan): desde/hasta/t en segundos de SALIDA; sin desde/hasta = todo el video
"efectos": [ {"efecto": "vhs", "desde": 54, "hasta": 62}, {"preset": "climax_gamer", "desde": 66, "hasta": 74} ]

// transiciones del catálogo: igual que las de xfade
{ "transicion": {"tipo": "zoom_blur", "dur": 0.4}, "tomas": [ ... ] }

// texto animado letra por letra: nuevos valores de "anim" en los overlays
{ "texto": "+2,500 PTS", "estilo": "acento", "t_in": 30, "t_out": 33, "anim": "contador" }
```

Formas de un efecto: `"nombre"` · `{"efecto": "nombre", ...parámetros}` · `"preset"` · `{"preset": "nombre", "desde",
"hasta", "t", "al_beat", "cada", "intensidad"}` (intensidad escala fuerza/intensidad/cantidad/opacidad de todos sus
componentes). Los parámetros desconocidos o fuera de rango dan error con sugerencia
(`el efecto 'crash_zoom' no tiene el parámetro 'fuersa' (¿quisiste decir 'fuerza'?)`).

### Tiempos y ritmo

- **Ventana**: todos aceptan `desde`/`hasta`. En toma y grupo son segundos locales a la toma; en la raíz, de salida.
  Un efecto global que cruza varias tomas se reparte automáticamente (y las partículas siguen siendo continuas:
  se calculan en forma cerrada a partir del tiempo global).
- **Golpes (⏱)**: `t` = instante del golpe (por defecto, el inicio de la ventana = el corte); `al_beat: true` lo
  repite en cada beat de la ventana; `cada` = cada cuántos beats (0.5 corcheas, 1, 2, 4 = cada compás; con 4 caen en
  los compases reales de la canción).
- **Rejilla de beats**: sale de `musica.bpm` + `primer_beat` + `tramos` (cada tramo se mapea a su posición de salida,
  así que los beats siguen a la canción reeditada). Se puede dar explícita con la raíz `"ritmo": {"beats": [...]}`
  (p. ej. los beats de `analysis.json`) o corregir con `"ritmo": {"desfase": 0.02}`. Sin música: un beat cada 0.5 s.
- **Escala**: los parámetros en px están referidos a 1920 px de lado mayor; en vista previa (mitad de resolución) se
  escalan solos.

## 2. Cómo funciona (para quien mantenga el motor)

`engine/video.py` llama a `efectos.integracion.preparar_plan()`. Si el plan no usa efectos ni transiciones del
catálogo, devuelve `None` y **todo sigue por el camino clásico** (mismo filtro y misma clave de caché, verificado toma
por toma con el tráiler). Si los usa, cada toma con efectos se compila con `efectos.Compilacion`, que reproduce la
cadena clásica (recorte → velocidad → scale 2x → zoompan → trim → desenfoque → oscurecer) e inserta ganchos:

| Fase | Dónde | Ejemplos |
|---|---|---|
| fuente | tras el recorte, sobre el video original | reencuadre 9:16 |
| tiempo | tras `fps=`, antes de la cámara | reversa, boomerang, stutter (`loop`), slow-mo (`minterpolate`) |
| cámara | dentro de las expresiones de `zoompan` (+ `rotate` después) | crash/snap zoom, bounce, shake, cámara en mano, ken burns, seguir, roll, dutch |
| post | sobre la toma encuadrada, ordenado por capas | distorsión → óptica → tiempo (eco) → color (LUT) → luz (bloom) → partículas → textura (glitch, VHS) → golpes (flash) |

Entradas extra por toma (capas de partículas `.mov` qtrle con alfa, capas de luz `.mp4`, texturas PNG, segundas fuentes
para pantalla dividida/PiP) se generan antes del render con candado por archivo y se cachean en
`<caché>/efectos/{capas,luts,texturas,seguimiento}`. La clave de caché de una toma con efectos incluye
`efectos.VERSION` (súbela si cambias un generador).

Transiciones del catálogo: `preparar_tomas` reescribe `grupo.transicion` a `custom:expr='...'` (o `fade`) para el
xfade de la unión y agrega efectos a la **cola** de la toma saliente y a la **cabeza** de la entrante (zoom, giro,
barrido, desenfoque radial...).

Texto animado: `engine/texto.py::png_overlay` genera una secuencia `f_%05d.png` (una imagen por cuadro) y devuelve
el patrón; la pasada final la lee igual que un PNG (`-loop 1 -framerate fps -i patrón`).


## 3. Catálogo completo (generado del registro)

⏱ = acepta `t`, `al_beat`, `cada`. Costo medido: ver §6.

### Cámara

| Efecto | ⏱ | Costo | Descripción | Parámetros (defecto) |
|---|---|---|---|---|
| `bounce` (alias: zoom_beat, pulso) | sí | bajo | Zoom pulsado al beat: pequeño golpe de zoom en cada beat que decae. | `fuerza`=0.06: Zoom extra en el golpe<br>`caida`=9.0: Rapidez de la caída (1/s)<br>`al_beat`=true: En cada beat<br>`cada`=1: Cada cuántos beats |
| `camara_mano` (alias: handheld) |  | bajo | Cámara en mano orgánica (ruido suave tipo perlin en x, y y giro). | `fuerza`=10.0: Amplitud en px (referencia 1920)<br>`velocidad`=1.0: Rapidez del movimiento<br>`giro`=0.4: Giro máximo en grados (0 = sin rotación) |
| `crash_zoom` (alias: zoom_golpe) | sí | bajo | Zoom de golpe hacia el centro (o un punto) con desenfoque radial en el ataque. | `fuerza`=0.35: Zoom extra (0.35 = +35 %)<br>`ataque`=0.09: Segundos que tarda en llegar<br>`retorno`=false: Vuelve al encuadre original después<br>`mantener`=0.25: Con retorno: segundos que se sostiene<br>`soltar`=0.35: Con retorno: segundos que tarda en volver<br>`blur`=true: Desenfoque radial durante el ataque<br>`x`=0.5: Centro horizontal del zoom (0..1)<br>`y`=0.5: Centro vertical del zoom (0..1) |
| `dolly_zoom` (alias: vertigo) |  | medio | Efecto vértigo: el centro conserva su tamaño mientras el fondo se estira (zoom + distorsión de lente animada). | `fuerza`=0.5: Intensidad (0.2 sutil, 1 extremo)<br>`sentido`="entra": entra: el fondo se acerca; sale: se aleja<br>`curva`="ease_in_out": Curva |
| `dutch` (alias: dutch_tilt) |  | bajo | Dutch tilt: la cámara se inclina y se queda inclinada con una deriva lenta. | `grados`=-6.0: Inclinación en grados<br>`entrada`=0.5: Segundos que tarda en inclinarse<br>`deriva`=1.0: Deriva lenta en grados |
| `impact_frame` (alias: cuadro_impacto) | sí | bajo | Impact frame: 1-3 cuadros invertidos o en alto contraste en el golpe (estilo anime). | `modo`="bn": bn: blanco y negro duro; invertir: negativo; rojo: rojo y negro<br>`cuadros`=2: Cuadros de duración<br>`umbral`=0.45: Con bn/rojo: umbral de luz |
| `ken_burns` |  | bajo | Paneo + zoom lento con curva de easing (ease, back, elástico, rebote). | `zoom_ini`=1.05: Zoom inicial<br>`zoom_fin`=1.25: Zoom final<br>`x_ini`=-0.5: Posición horizontal inicial (-1..1 del margen)<br>`x_fin`=0.5: Posición horizontal final<br>`y_ini`=0.0: Posición vertical inicial<br>`y_fin`=0.0: Posición vertical final<br>`curva`="ease_in_out": Curva |
| `parallax` (alias: orbita) |  | medio | Parallax falso 2.5D / órbita: el suelo se mueve más que el cielo (desplazamiento por altura). | `fuerza`=36.0: Desplazamiento máximo del primer plano en px (referencia 1920)<br>`modo`="orbita": orbita: vaivén lateral; barrido: un solo recorrido<br>`ciclos`=0.5: Con orbita: vaivenes en la ventana<br>`profundidad`=1.6: Curva de profundidad (más = más diferencia suelo/cielo)<br>`desenfoque_fondo`=0.0: Desenfoque del fondo (sigma) para separar capas |
| `rack_focus` |  | bajo | Rack focus: el desenfoque entra o sale (con respiración de foco). | `modo`="entra": entra: de borroso a nítido; sale: de nítido a borroso<br>`radio`=14.0: Desenfoque máximo (sigma, referencia 1920)<br>`dur`=0.8: Segundos del cambio de foco |
| `reencuadre` (alias: reencuadre_9x16) |  | bajo | Reencuadre inteligente para 9:16 (u otra proporción): sigue al sujeto o pone el cuadro completo sobre un fondo desenfocado. | `modo`="seguir": seguir: recorte que sigue al sujeto; fondo: cuadro completo + fondo desenfocado; mixto: recorte amplio + fondo<br>`suavizado`=1.0: Segundos de suavizado del seguimiento<br>`amplitud`=1.8: Con mixto: cuánto más ancho que 9:16 es el recorte |
| `roll` (alias: rotacion) |  | bajo | Rotación de cámara (roll) animada: ida, vuelta u oscilación. | `grados`=8.0: Ángulo máximo en grados<br>`modo`="ida": ida: 0→grados; vuelta: grados→0; oscilar: ±grados<br>`ciclos`=1.0: Con oscilar: ciclos completos en la ventana<br>`curva`="ease_in_out": Curva |
| `seguir` (alias: seguimiento) |  | bajo | Sigue al sujeto: encuadra el centroide del movimiento (OpenCV), suavizado. | `zoom`=1.45: Zoom del encuadre<br>`suavizado`=0.6: Segundos de suavizado de la trayectoria<br>`fuerza`=0.85: Cuánto sigue al sujeto (0 = centro fijo, 1 = total) |
| `shake_impacto` (alias: shake_dir) | sí | bajo | Sacudón direccional por impacto con decaimiento (ángulo, fuerza, frecuencia). | `fuerza`=28.0: Amplitud en px (referencia 1920)<br>`angulo`=20.0: Dirección en grados (0 = horizontal, 90 = vertical)<br>`caida`=7.0: Rapidez del decaimiento (1/s)<br>`frecuencia`=14.0: Oscilaciones por segundo |
| `snap_zoom` | sí | bajo | Zoom por escalones secos al beat (1x, 1.15x, 1.3x...) y vuelve a empezar. | `paso`=0.12: Zoom que suma cada escalón<br>`niveles`=3: Escalones antes de volver a 1x<br>`al_beat`=true: Un escalón por beat<br>`cada`=1: Cada cuántos beats |
| `tilt_shift` |  | bajo | Tilt-shift (maqueta): franja nítida y el resto desenfocado, color más vivo. | `centro`=0.58: Centro vertical de la franja nítida (0..1)<br>`ancho`=0.28: Alto de la franja nítida (0..1)<br>`radio`=9.0: Desenfoque fuera de la franja<br>`saturacion`=1.3: Saturación extra |
| `whip_pan` (alias: latigazo) |  | bajo | Whip pan: barrido rápido con desenfoque de movimiento direccional (salida, entrada o ambos). | `modo`="salida": salida: al final de la ventana; entrada: al inicio; ambos<br>`direccion`="izq": Hacia dónde gira la cámara<br>`dur`=0.3: Duración del barrido (s)<br>`blur`=60.0: Desenfoque máximo en px (referencia 1920) |
| `zoom_punto` |  | bajo | Zoom suave hacia un punto del cuadro (x, y de 0 a 1). | `x`=0.5: Punto horizontal (0 = izquierda)<br>`y`=0.5: Punto vertical (0 = arriba)<br>`zoom`=1.6: Zoom final<br>`zoom_ini`=1.0: Zoom inicial<br>`curva`="ease_in_out": Curva |

### Tiempo

| Efecto | ⏱ | Costo | Descripción | Parámetros (defecto) |
|---|---|---|---|---|
| `boomerang` |  | bajo | Ida y vuelta (adelante y atrás), una o varias veces. | `ciclos`=1: Idas y vueltas en la toma |
| `eco` (alias: estela, echo) |  | bajo | Eco / estela: rastro de luz (lagfun) o imágenes fantasma (tmix). | `modo`="luz": luz: estela de brillos (lagfun); fantasma: copias semitransparentes (tmix)<br>`decaimiento`=0.93: Con luz: persistencia (0.8 corta, 0.98 larga)<br>`cuadros`=6: Con fantasma: cuadros mezclados |
| `frame_skip` (alias: en_dos) |  | bajo | Salto de cuadros (animación 'en dos' o 'en tres'): movimiento entrecortado. | `paso`=2: Mantiene cada cuadro N veces |
| `motion_blur` |  | bajo | Desenfoque de movimiento real (mezcla ponderada de cuadros consecutivos). | `cuadros`=3: Cuadros mezclados (2-7) |
| `reversa` (alias: reverse) |  | bajo | La toma corre hacia atrás. |  |
| `slowmo_suave` (alias: slowmo) |  | bajo | Cámara lenta suave: interpola cuadros (mezcla barata o flujo óptico mci, muy lento). | `velocidad`=0.4: Velocidad (si la toma ya tiene velocidad < 1, se usa la de la toma)<br>`modo`="mezcla": mezcla: fundido entre cuadros (rápido); mci: interpolación por movimiento (~25x más lento, deforma el pixel art) |
| `strobe` (alias: estrobo) | sí | bajo | Estroboscopio: cuadros en negro o blanco al ritmo. | `color`="negro": negro o blanco<br>`cuadros`=2: Cuadros apagados por golpe<br>`opacidad`=0.85: Opacidad del apagón<br>`al_beat`=true: Al beat<br>`cada`=0.5: Cada cuántos beats (0.5 = corcheas) |
| `stutter` (alias: repetir) | sí | bajo | Stutter: repite un fragmento de pocos cuadros en cada beat (tartamudeo / freeze al beat). | `cuadros`=3: Cuadros del fragmento (1 = freeze)<br>`repeticiones`=2: Veces que se repite<br>`al_beat`=true: En cada beat<br>`cada`=1: Cada cuántos beats |

### Estilo y glitch

| Efecto | ⏱ | Costo | Descripción | Parámetros (defecto) |
|---|---|---|---|---|
| `aberracion` (alias: aberracion_cromatica) |  | medio | Aberración cromática radial (los bordes se separan en rojo/azul, como un lente). | `fuerza`=0.5: 0.2 sutil, 1 fuerte |
| `bloom` (alias: glow) | sí | medio | Bloom / glow: las luces irradian un halo suave (puede latir al beat). | `umbral`=0.62: Desde qué brillo irradia (0..1)<br>`radio`=40.0: Tamaño del halo en px (referencia 1920)<br>`fuerza`=0.7: Opacidad del halo |
| `crt` (alias: arcade) |  | medio | CRT / arcade: scanlines, máscara RGB, curvatura de pantalla, brillo y parpadeo. | `curvatura`=0.5: Curvatura del tubo (0 = plano, 1 = muy curvo)<br>`scanlines`=0.4: Intensidad de las líneas<br>`brillo`=0.35: Resplandor del fósforo |
| `datamosh` |  | medio | Datamosh simulado: los píxeles se arrastran y derriten siguiendo la imagen (melt). | `fuerza`=0.4: Cuánto se derrite<br>`arrastre`=4: Cuadros que se arrastran (estela) |
| `flash` (alias: destello) | sí | bajo | Destello de color (blanco por defecto) que decae; sirve al corte o al beat. | `intensidad`=0.8: Opacidad del destello<br>`caida`=0.18: Segundos que tarda en desaparecer<br>`color`="#FFFFFF": Color |
| `glitch` | sí | medio | Glitch digital: franjas desplazadas, bloques intercambiados, RGB separado y ruido. | `intensidad`=0.6: 0.2 sutil, 1 destructivo<br>`dur`=0.22: Duración de cada ráfaga (s)<br>`continuo`=false: Glitch continuo en toda la ventana (en vez de ráfagas) |
| `grano` (alias: film_grain) |  | bajo | Grano de película (solo luminancia, fino para no ensuciar el pixel art). | `fuerza`=9.0: Intensidad del grano (4 sutil, 20 fuerte) |
| `halation` |  | medio | Halation: halo rojo-anaranjado alrededor de las luces (película). | `umbral`=0.55: Desde qué brillo<br>`radio`=22.0: Tamaño del halo<br>`fuerza`=0.6: Opacidad<br>`color`="#FF5A1F": Color del halo |
| `invertir` | sí | bajo | Inversión de color en el golpe (unos cuadros en negativo). | `cuadros`=3: Cuadros invertidos por golpe |
| `lens_flare` (alias: flare) |  | alto | Destello de lente anamórfico con fantasmas que cruza el cuadro. | `x_ini`=0.15: Posición horizontal inicial de la fuente de luz (0..1)<br>`x_fin`=0.75: Posición final<br>`y`=0.28: Altura de la fuente de luz (0..1)<br>`color`="#9FD8FF": Color de la raya anamórfica<br>`opacidad`=0.9: Opacidad |
| `light_leak` (alias: fuga_luz) |  | medio | Light leaks: manchas de luz cálida que cruzan el cuadro (capa generada). | `opacidad`=0.65: Opacidad<br>`paleta`="calida": calida, magenta, fria, arcoiris<br>`velocidad`=1.0: Velocidad de las manchas |
| `pixelar` (alias: pixelado) | sí | bajo | Pixelado: bloques grandes en el golpe que se refinan (o constante). | `tamano`=28.0: Tamaño máximo del bloque en px (referencia 1920)<br>`dur`=0.2: Duración del pixelado en cada golpe (s)<br>`continuo`=false: Pixelado constante en toda la ventana |
| `rgb_split` (alias: split_rgb) | sí | bajo | Separación RGB animada (canales rojo y azul que se abren al beat). | `fuerza`=12.0: Separación máxima en px (referencia 1920)<br>`base`=0.25: Separación permanente (0..1 de la máxima)<br>`caida`=7.0: Rapidez con que se cierra tras el golpe<br>`al_beat`=true: Se abre en cada beat<br>`cada`=1: Cada cuántos beats |
| `vhs` |  | medio | VHS: imagen suave, color sangrado, ruido, líneas de tracking, temblor y 'PLAY'. | `intensidad`=0.8: 0.3 sutil, 1 muy gastado<br>`osd`=true: Muestra 'PLAY ►' en la esquina |

### Color

| Efecto | ⏱ | Costo | Descripción | Parámetros (defecto) |
|---|---|---|---|---|
| `color_pop` |  | medio | Color pop: todo en blanco y negro excepto un tono (p. ej. el dorado de las monedas). | `tono`=45.0: Tono que se conserva en grados (0 rojo, 45 dorado, 120 verde, 210 azul)<br>`ancho`=30.0: Tolerancia en grados |
| `duotono` (alias: duotone) |  | medio | Duotono / neón: la imagen en dos colores (sombras y luces). | `sombras`="#1A0B3D": Color de las sombras<br>`luces`="#FF3EA5": Color de las luces<br>`contraste`=1.25: Contraste previo<br>`intensidad`=1.0: Mezcla con el original |
| `lut` (alias: gradacion) |  | medio | Gradación con LUT 3D: cine_teal_orange, neon_gamer, retro_8bit, epico_oscuro, atardecer, noche_fria, blanqueado, vhs_desvaido. | `nombre`="cine_teal_orange": LUT<br>`intensidad`=1.0: Mezcla con el original (0..1) |
| `posterizar` |  | bajo | Posterizado: reduce los niveles de color (look de cartel / 8 bits). | `niveles`=5: Niveles por canal |

### Distorsión

| Efecto | ⏱ | Costo | Descripción | Parámetros (defecto) |
|---|---|---|---|---|
| `caleidoscopio` (alias: kaleido) |  | bajo | Caleidoscopio: cuadrante central girando, reflejado 4 veces. | `giro`=25.0: Grados por segundo<br>`zoom`=1.0: Zoom del cuadrante |
| `calor` (alias: heat_haze) |  | medio | Heat haze: la imagen ondula como aire caliente (más fuerte abajo). | `fuerza`=4.0: Amplitud en px (referencia 1920)<br>`zona`="abajo": abajo: crece hacia el suelo; todo: uniforme |
| `espejo` |  | bajo | Espejo: la mitad del cuadro reflejada (horizontal, vertical o cuádruple). | `modo`="horizontal": horizontal (izquierda->derecha), vertical (arriba->abajo), cuadruple |
| `onda_expansiva` (alias: shockwave) | sí | alto | Onda expansiva: un anillo que deforma la imagen y se expande desde el golpe. | `x`=0.5: Centro horizontal<br>`y`=0.5: Centro vertical<br>`fuerza`=40.0: Desplazamiento máximo en px (referencia 1920)<br>`velocidad`=1700.0: Velocidad del anillo en px/s (referencia 1920)<br>`ancho`=70.0: Grosor del anillo en px<br>`dur`=0.8: Segundos que dura cada onda |
| `pantalla_dividida` (alias: split_screen) |  | bajo | Pantalla dividida en 2, 3 o 4 paneles que entran deslizándose. | `paneles`=2: 2, 3 (columnas) o 4 (2x2)<br>`fuentes`=null: Alias de las otras fuentes (por defecto, la misma de la toma)<br>`inicios`=null: Segundos de fuente de los otros paneles (por defecto, +8 s, +16 s...)<br>`borde`=8.0: Grosor de la separación en px<br>`color_borde`="#0A0A14": Color de la separación<br>`entrada`=0.35: Segundos de la animación de entrada (0 = sin animación) |
| `pip` (alias: picture_in_picture) |  | bajo | Picture-in-picture animado: una segunda toma en una esquina con borde y sombra. | `fuente`=null: Alias de la fuente (por defecto, la misma de la toma)<br>`inicio`=null: Segundo de la fuente (por defecto, +10 s)<br>`escala`=0.34: Ancho del recuadro (0..1 del cuadro)<br>`esquina`="arriba_der": Esquina<br>`borde`=6.0: Grosor del borde en px<br>`color_borde`="#FFD23F": Color del borde<br>`anim`="pop": pop (escala con rebote) o slide (entra desde el costado) |
| `ripple` |  | medio | Ondas de agua concéntricas continuas. | `x`=0.5: Centro horizontal<br>`y`=0.5: Centro vertical<br>`fuerza`=7.0: Amplitud en px (referencia 1920)<br>`longitud`=90.0: Distancia entre ondas en px<br>`velocidad`=4.0: Velocidad de las ondas |
| `zoom_radial` (alias: zoom_blur, radial_blur) | sí | bajo | Desenfoque radial (zoom blur): sensación de velocidad hacia el centro. | `fuerza`=0.08: Longitud del desenfoque (0.03 sutil, 0.2 extremo)<br>`x`=0.5: Centro horizontal<br>`y`=0.5: Centro vertical<br>`dur`=0.25: Con t/al_beat: duración de cada golpe<br>`continuo`=true: En toda la ventana (si no, solo en los golpes) |

### Partículas y overlays

| Efecto | ⏱ | Costo | Descripción | Parámetros (defecto) |
|---|---|---|---|---|
| `chispas` | sí | medio | Chispas pixel art que estallan desde un punto con gravedad (al corte o al beat). | `x`=0.5: Origen horizontal (0..1)<br>`y`=0.62: Origen vertical (0..1)<br>`cantidad`=1.0: Multiplicador de cantidad<br>`velocidad`=1.0: Multiplicador de velocidad<br>`paleta`="fuego": Colores<br>`brillo`=0.6: Halo de luz alrededor<br>`pixel`=4: Tamaño del píxel de la partícula (referencia 1920) |
| `confeti` | sí | bajo | Confeti: cañones desde las esquinas inferiores o lluvia desde arriba, girando. | `modo`="canones": canones: desde abajo; lluvia: cae desde arriba<br>`cantidad`=1.0: Multiplicador de cantidad<br>`pixel`=5: Tamaño del píxel |
| `estrellas` | sí | medio | Destellos de estrella pixel art que aparecen y desaparecen (más en cada beat). | `tasa`=5.0: Estrellas por segundo (además de las del beat)<br>`cantidad`=1.0: Multiplicador<br>`paleta`="oro": Colores<br>`al_beat`=true: Ráfaga en cada beat<br>`pixel`=5: Tamaño del píxel |
| `humo` | sí | bajo | Humo pixelado (tramado) que sube y se expande; continuo o en bocanadas al golpe. | `x`=0.5: Origen horizontal<br>`y`=0.95: Origen vertical<br>`ancho`=0.12: Dispersión horizontal del origen<br>`tasa`=7.0: Bocanadas por segundo (continuo)<br>`viento`=8.0: Viento lateral<br>`color`="#8C8C96": Color<br>`cantidad`=1.0: Multiplicador<br>`pixel`=6: Tamaño del píxel |
| `lluvia` |  | bajo | Lluvia pixel art diagonal con salpicaduras en el suelo. | `cantidad`=1.0: Multiplicador de gotas<br>`angulo`=12.0: Inclinación en grados<br>`velocidad`=1.0: Velocidad<br>`color`="#BFD9FF": Color<br>`suelo`=0.93: Altura del suelo para las salpicaduras (0..1)<br>`pixel`=3: Tamaño del píxel |
| `marco_manga` (alias: impacto_manga) | sí | bajo | Marco de impacto manga: líneas de enfoque negras y destello, unos cuadros. | `cuadros`=6: Cuadros que dura<br>`x`=0.5: Centro horizontal<br>`y`=0.5: Centro vertical |
| `polvo` |  | medio | Motas de polvo flotando con brillo intermitente (ambiente). | `cantidad`=1.0: Multiplicador de cantidad<br>`velocidad`=1.0: Deriva<br>`color`="#FFE9C4": Color<br>`pixel`=4: Tamaño del píxel |
| `rafagas_luz` (alias: god_rays) | sí | medio | Ráfagas de luz (god rays) desde un punto, girando lento y latiendo al beat. | `x`=0.5: Fuente horizontal<br>`y`=-0.08: Fuente vertical (negativo = arriba del cuadro)<br>`color`="#FFD99A": Color<br>`cantidad`=1.0: Cantidad de rayos<br>`opacidad`=0.55: Opacidad |
| `speed_lines` (alias: lineas_velocidad) |  | medio | Líneas de velocidad estilo anime (radiales, parpadean). | `hueco`=0.42: Tamaño del hueco central (0..1)<br>`cantidad`=1.0: Densidad<br>`color`="#FFFFFF": Color<br>`x`=0.5: Centro horizontal<br>`y`=0.5: Centro vertical<br>`opacidad`=0.85: Opacidad |

### LUTs (`{"efecto": "lut", "nombre": ..., "intensidad": 0..1}`)

Archivos `.cube` 33³ generados con numpy en `assets/efectos/luts/` (regenerar: `python -m videostudio.efectos assets`). La intensidad parcial genera una LUT mezclada en la caché (no cuesta más en el render).

- `cine_teal_orange`: Cine: sombras verde azulado, pieles y luces naranjas
- `neon_gamer`: Neón gamer: saturado, negros morados, luces cian
- `retro_8bit`: Retro 8-bit: colores cuantizados a la paleta NES (interpolación nearest para que los colores queden cuantizados)
- `epico_oscuro`: Épico oscuro: contraste duro, frío en sombras, poco color
- `atardecer`: Cálido atardecer: naranjas y rosas, sombras moradas
- `noche_fria`: Frío noche: azul, oscuro y desaturado
- `blanqueado`: Bleach bypass: plata, contraste alto y poco color
- `vhs_desvaido`: VHS desvaído: negros levantados y color lavado

## 4. Presets

- **`impacto`**: Golpe de corte: crash zoom + sacudón + flash + chispas + aberración cromática. Componentes: `crash_zoom`, `shake_impacto`, `flash`, `chispas`, `aberracion`, `impact_frame`.
- **`climax_gamer`**: Clímax al beat: zoom pulsado, RGB split, LUT neón, bloom, estrellas y glitch cada compás. Componentes: `lut`, `bounce`, `rgb_split`, `bloom`, `estrellas`, `glitch`.
- **`intro_cinematica`**: Apertura de cine: LUT teal-orange, rack focus de entrada, paneo lento, grano, polvo y light leak. Componentes: `lut`, `ken_burns`, `rack_focus`, `grano`, `polvo`, `light_leak`.
- **`cierre_epico`**: Final épico: LUT épico oscuro, dolly zoom, ráfagas de luz, halation, bloom y polvo dorado. Componentes: `lut`, `dolly_zoom`, `rafagas_luz`, `halation`, `bloom`, `polvo`.
- **`retro_arcade`**: Máquina arcade: CRT con curvatura + LUT 8-bit + pixelado al beat. Componentes: `lut`, `crt`, `pixelar`.
- **`golpe_manga`**: Golpe estilo anime: impact frame + marco manga + speed lines + sacudón. Componentes: `impact_frame`, `marco_manga`, `speed_lines`, `shake_impacto`, `crash_zoom`.
- **`recuerdo_vhs`**: Flashback VHS: VHS + LUT desvaído + frame skip. Componentes: `lut`, `vhs`, `frame_skip`.
- **`velocidad`**: Sensación de velocidad: speed lines + zoom radial + motion blur + cámara en mano. Componentes: `speed_lines`, `zoom_radial`, `motion_blur`, `camara_mano`.

## 5. Transiciones y texto animado

Transiciones (`"transicion": {"tipo": ..., "dur": 0.3-0.6}`). Se suman a todas las de xfade:

- `glitch`: Bloques y franjas de glitch mezclan una toma con otra (xfade custom por píxel)
- `zoom_blur`: Zoom con desenfoque radial hacia dentro y salida desde lejos (xfade fade + efectos en cola/cabeza)
- `spin`: Giro rápido con zoom y desenfoque (xfade fade + efectos en cola/cabeza)
- `whip`: Whip pan: barrido lateral con desenfoque de movimiento (xfade fade + efectos en cola/cabeza)
- `destello_cromatico`: Destello blanco con separación RGB (xfade custom por píxel)
- `light_leak`: Fuga de luz cálida que tapa el corte (xfade custom por píxel)
- `diamante`: Rombo que se abre desde el centro (xfade custom por píxel)
- `estrella`: Estrella de 5 puntas que se abre desde el centro (xfade custom por píxel)
- `pixel_disolver`: Disolución por bloques de píxel al azar (xfade custom por píxel)
- `tinta`: Mancha de tinta que se expande desde una esquina con borde oscuro (xfade custom por píxel)

Animaciones de texto (`"anim"` de un overlay de texto):

- `maquina`: máquina de escribir: letra por letra con cursor que parpadea
- `glitch_texto`: texto que aparece 'decodificándose' con RGB separado y franjas; ráfagas de glitch cada ~1 s
- `contador`: el primer número del texto cuenta desde 0 ("+2,500 PTS", "$1000", "99%") y hace pop al llegar
- `temblor`: cada letra tiembla sin parar (tensión, miedo, frío)
- `caida`: las letras caen una por una desde arriba con rebote
- `subrayado`: el texto con una barra que se dibuja debajo de izquierda a derecha
- `marco`: un marco que se traza alrededor del texto

## 6. Costo de render

Medido en esta laptop (i5-12450H, RTX 3050 4 GB): una toma de 2 s a 1920×780 renderizada sola (libx264 ultrafast),
contra la misma toma sin efectos (**0.63 s**). Los datos completos están en `videostudio/efectos/costos_medidos.json`.

| Efecto | s por toma de 2 s | × base |
|---|---|---|
| `onda_expansiva` | 5.09 | 8.1× |
| `lens_flare` | 4.42 | 7.0× |
| `vhs` | 3.39 | 5.4× |
| `ripple` | 3.32 | 5.3× |
| `glitch` | 2.87 | 4.6× |
| `calor` | 2.76 | 4.4× |
| `estrellas` | 2.74 | 4.3× |
| `polvo` | 2.72 | 4.3× |
| `dolly_zoom` | 2.65 | 4.2× |
| `chispas` | 2.62 | 4.2× |
| `speed_lines` | 2.21 | 3.5× |
| `parallax` | 2.16 | 3.4× |
| `datamosh` | 2.10 | 3.3× |
| `rafagas_luz` | 1.86 | 3.0× |

Los demás están entre 0.55 y 1.5 s (casi gratis: los de cámara viven dentro del zoompan que ya existía).
Referencias de proyectos completos:
- `salidas/catalogo_efectos.mp4` (206 s, 102 tomas, 99 textos): 6 min 36 s con caché vacía (tomas 201 s en 4 hilos,
  unión 123 s por los 10 xfade custom a 1920, pasada final 57 s).
- `salidas/demo_presets.mp4` (30 s, presets apilados de 4-6 efectos por toma): 3 min 50 s con caché vacía.
- Con caché, cambiar un texto o un rótulo solo rehace la pasada final.

Consejos: ≤ 3-4 efectos por toma; los de costo alto (onda_expansiva, lens_flare) mejor en ventanas cortas; usar vista
previa (`preview=True`, mitad de resolución) para iterar.

## 7. Descartado o limitado (y por qué)

- **slowmo_suave modo `mci`** (minterpolate por flujo óptico): se deja como opción pero NO es el default: 72 s para
  3 s de video a 1920×780 (~25× más lento) y deforma el pixel art (bordes que "nadan"). El default es `mezcla`
  (fundido entre cuadros, barato).
- **Mapas de profundidad reales** (MiDaS/DPT): descartados por peso (modelo + GPU de 4 GB). El parallax/órbita 2.5D
  usa la altura como profundidad (el suelo se mueve más que el cielo), que en un plataformero lateral funciona bien,
  más un desenfoque opcional del fondo.
- **Datamosh real** (reusar vectores de movimiento del códec): no es viable dentro de la cadena de filtros. Queda un
  datamosh *simulado* (estela + auto-desplazamiento por luminancia): se ve como "derretido", menos fiel que un
  datamosh de P-frames. Úsalo en ventanas cortas.
- **Aberración cromática animada por beat**: la radial es fija por ventana (reescalar por cuadro es caro); para la
  animada al beat está `rgb_split`.
- **Transiciones que remapean píxeles dentro de xfade** (spin, zoom, whip): xfade custom solo mezcla píxel a píxel,
  así que esas se hacen con efectos en la cola/cabeza de las tomas + un fade corto.
- **Reencuadre 9:16 automático**: es opt-in (`{"efecto": "reencuadre"}`, típicamente global). Nota: sin él, un plan
  9:16 con fuentes 16:9 se *estira* (el `scale` clásico no conserva proporción); conviene que el cerebro lo agregue
  siempre en planes verticales.
- Textos animados con `linea` (varias piezas en una línea): no soportado (la pasada final abre el PNG para medirlo).

## 8. Fragmento de schema (FUSIONADO en `videostudio/schema/plan.schema.json` desde el 29-sep-2026)

`videostudio/efectos/schema_efectos.json` es un JSON Patch (RFC 6902) generado del registro
(`python -m videostudio.efectos schema`). Operaciones:

| op | path | qué hace |
|---|---|---|
| add | `/$defs/efecto` | un efecto: nombre, `{efecto, ...}` o `{preset, ...}` |
| add | `/$defs/listaEfectos` | array de `efecto` |
| add | `/properties/efectos` | efectos globales en la raíz |
| add | `/properties/ritmo` | `{beats: [...], desfase}` (rejilla explícita, p. ej. del análisis) |
| add | `/$defs/tomaBase/properties/efectos` | efectos por toma (vale también para `serie`) |
| add | `/$defs/grupo/properties/efectos` | efectos por grupo |
| replace | `/$defs/overlay/properties/anim/enum` | agrega maquina, glitch_texto, contador, temblor, caida, subrayado, marco |
| replace | `/$defs/grupo/properties/transicion/description` | menciona las transiciones del catálogo |

Ya está fusionado de forma permanente. Si cambias el registro (efectos, presets, transiciones o anims de texto),
corre `python -m videostudio.efectos schema`: reescribe `schema_efectos.json` y lo vuelve a fusionar en
`plan.schema.json` (`esquema.fusionar_en_schema_real()`, idempotente). La prueba
`engine.tests.test_engine.test_schema_tiene_efectos_fusionados` falla si el schema quedó desactualizado.
El schema valida la forma; los parámetros de cada efecto los valida `videostudio.efectos.validar_plan(data)`, que
ahora corre dentro de `engine.plan.cargar_plan()` (así lo ven `engine validar`, el pipeline y el render).
`efectos.esquema.usar_schema_temporal(ruta)` sigue existiendo, pero ya no hace nada porque detecta el schema
fusionado.

## 9. Pendientes para otros módulos (resueltos el 29-sep-2026)

- `engine/render.py` pasa `fps=plan.fps` a `png_overlay`.
- `engine/final.py`: las anims de texto nuevas van sin fundido de entrada (las clásicas no cambian).
- `engine/plan.py::cargar_plan` llama a `efectos.validar_plan(data)` (y por tanto `engine validar`).
- `brain`: el prompt del plan incluye el catálogo **compacto** (`brain/prompts/efectos.md`, ~2.8 KB, generado con
  `python -m videostudio.efectos prompt`; la versión larga está en `catalogo_llm(completo=True)`). El de ajuste
  lo incluye solo si el pedido habla de efectos, looks o transiciones.
- Planes verticales y cuadrados: `_comun.md` pide el reencuadre y el pipeline lo agrega siempre (`pipeline/gusto.regla_formato`,
  `{"efecto": "reencuadre", "modo": "auto"}` global) si falta. Layouts pila/fondo/seguir/HUD: ver [`formatos.md`](formatos.md).

## 10. Retrocompatibilidad (29-sep-2026)

- `ejemplos/trailer_v2_1.plan.json`: `preparar_plan()` devuelve `None` (camino clásico). Las 73 tomas tienen filtro,
  entradas y clave de caché **idénticos** a los del `video.py` anterior (comparación cadena por cadena).
- Render completo con caché vacía (91 s): **bit a bit igual** (SSIM 1.000000, PSNR inf) al render hecho con el
  `video.py` original en el mismo motor.
- Contra `salidas/trailer_v2_1_desde_json.mp4` (referencia anterior): SSIM global 0.9940; por cuadro de muestra
  0.989-0.998. La diferencia (incluido el 0.989 en t=58) es idéntica con el `video.py` original: viene del cambio de
  parámetros de NVENC de la pasada final hecho en `engine/ffmpeg.py` después de generar esa referencia.

## 11. Pruebas

```powershell
python -m unittest videostudio.efectos.tests.test_efectos                       # 13 pruebas de generación (<1 s)
$env:DEVEYES_FX_RENDER=1; python -m unittest videostudio.efectos.tests.test_efectos # + render de 2 s por efecto, transición y preset (~25 s)
python -m videostudio.efectos catalogo | prompt | schema | assets | validar PLAN
```
