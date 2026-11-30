# Escenas compuestas por la IA, globos con blips, sonidos 8-bit, firmas descritas y apariciones

**Fecha:** 30-sep-2026. Problema real: el usuario pidió «invéntate la historia, súper romántico, Leo y Nico hablando» y la IA
contestó «no puedo crear un escenario nuevo» y «no puedo crear sonidos de bits». Las dos cosas eran falsas: el motor de
animación (`docs/animacion.md`) y los rigs (`docs/rigging.md`) permiten **componer** escenas, y el audio se puede
**sintetizar**. Este módulo lo conecta con la IA.

## 1. Piezas

| Archivo | Qué hace |
|---|---|
| `videostudio/animacion/compositor.py` | Guion de alto nivel → escena `deveyes/escena@1` + sonidos. `expandir_plan()` lo integra al plan. 5 presets de escena |
| `videostudio/animacion/sonidos.py` | Síntesis 8-bit/chiptune con numpy: blips de voz por letra, SFX retro, roces de pluma/lápiz/gis/brocha, música chiptune. WAV 48 kHz con caché |
| `videostudio/animacion/firma_estilo.py` | Firma DESCRITA en lenguaje natural → opciones del actor `firma` + rúbrica, subrayado, sello, destellos y sonido de pluma sincronizado |
| `videostudio/animacion/aparicion.py` | Imagen que APARECE animada (16 estilos) con descripción en lenguaje natural; boceto, capas y contorno (Canny + esqueleto de `firma.py`) |
| `app/static/anim/actores/globo.js` | Globo de diálogo/pensamiento (pixel, cómic, elegante), typewriter, emociones, colita que sigue al personaje |
| `actores/fondo.js` | Cielo procedural (atardecer, noche, día, amanecer), degradado y viñeta |
| `actores/corazones.js` | Corazones que suben (suaves o pixel), forma cerrada |
| `actores/silueta.js` | Personaje de relleno cuando falta la imagen |
| `actores/aparicion.js` | Los estilos de aparición |
| `actores/firma.js` (aditivo) | `pluma` fuente, marcador, lapiz, gis o pincel; `degradado` (tinta metálica); `grosor_marcador` |

Cambios aditivos fuera de mi carpeta:
- `schema/plan.schema.json`: `overlay.guion` y `sfx[].archivo`. `archivo` es alternativa a `tipo`.
- `engine/plan.py`:
  - compone un `guion` sin `escena` al cargar;
  - `sfx` con archivo = `("@<ruta>", t, vol)`;
  - pasa `fuentes` a `spec_overlay`.
- `engine/audio.py`: mezcla los sfx con archivo en su tiempo exacto, con `adelay` en muestras. El contenido del archivo entra en la clave de caché.
- `animacion/escena.py`: en `spec_overlay`, los alias de `fuentes` («logo», «img1»…) se vuelven rutas. Se descartan los metadatos del compositor.
- `pipeline/integracion.py`: `preparar_plan` llama a `_componer_escenas`, que usa `expandir_plan` con los medios del proyecto de `analisis.carpeta_salida`. Si falta algo, deja un evento oculto en la conversación.
- `animacion/api.py`: endpoints nuevos (§6).
- `animacion/presets.py`: presets de un clic `dialogo` y `escena_romantica`.

## 2. Guion de escena (lo que escribe Claude)

Un overlay del plan con `guion`. La app compone la escena, no el LLM, así que Claude no escribe el JSON del runtime:

```json
{"guion": {"preset": "romantica", "fondo": "img3",
           "personajes": [{"id": "M", "medio": "img1"}, {"id": "N", "medio": "img2"}],
           "dialogos": [["M", "N… ¿tienes un minuto?"], ["N", "Para ti, siempre ❤", "amor"]],
           "efectos": [{"tipo": "corazones", "t": 18}, {"tipo": "aparicion", "imagen": "logo", "descripcion": "sello", "t": 27}],
           "titulo": {"texto": "M ❤ N", "t": 25}},
 "t_in": 0, "t_out": 30, "pista": 2}
```

| Clave | Valores |
|---|---|
| `preset` | `dialogo`, `romantica`, `celebracion`, `presentacion`, `tutorial` (valores por defecto; lo escrito manda) |
| `fondo` | Una de estas opciones:<br>• alias o nombre de una imagen: se recorta para cubrir el cuadro;<br>• `"A@12.5"`: cuadro del video, sacado con ffmpeg y desenfocado;<br>• `atardecer`, `noche`, `dia`, `amanecer`, `degradado` o `#hex`: dibujado;<br>• `transparente`: encima del gameplay.<br>Sin fondo se usa el medio con rol `fondo` o, si no hay, el del preset. |
| `personajes` | Cada uno lleva:<br>• `id`;<br>• `medio`: alias; si falta, se busca un medio con rol `personaje` cuya nota o nombre contenga el id como palabra;<br>• `lado`: `izq`, `der`, `centro` o 0-1;<br>• `voz`: `grave`, `media`, `aguda`, `dulce`, `robot` o `narrador`;<br>• `cps` (letras por segundo), `escala`, `color`;<br>• `copia_de` + `tinte`: recolorea a otro personaje;<br>• `huesos: false`: sin rig.<br>Sin imagen se usa una **silueta** y queda aviso en `faltantes`. |
| `dialogos` | `[quien, texto, emocion?]` o `{quien, texto, emocion, t, tipo: pensamiento, estilo}`. Emociones: `normal`, `amor`, `grito`, `susurro`, `pensamiento`. Se secuencian sin encimarse; si no caben, se aceleran (hasta 2×) y queda aviso |
| `acciones` | `{t, quien, hace, a (x 0-1 u otro personaje), dur}`. `hace`:<br>• si hay biblioteca de clips (`assets/animaciones`): cualquier clip, por ejemplo `caminar`, `saltar`, `saludar`, `celebrar`, `asentir`, `pensar`, `senalar`, `negar`, `latir` o `victoria`;<br>• si no la hay, las procedurales.<br>También `entrar`/`salir` (keyframes de x). `saltar` agrega su SFX |
| `efectos` | Partículas: `corazones`, `confeti`, `chispas`, `monedas`, `estrellas`, `brillos` y `humo`.<br>Otros: `flash`, `titulo`, `aparicion` (imagen + estilo o descripción) y `firma` (texto + descripción).<br>Cualquier SFX por nombre.<br>Todos con `t` y `hasta` |
| `camara` | `fija`, `zoom_lento`, `romantica` (acercamiento a la pareja), `pulso`, o una lista `[{t, zoom, a: id\|pareja}]` |
| `estilo`, `musica`, `dur` | Globos `pixel`/`comic`/`elegante` (auto = pixel si los sprites son pixel art, con alfa 0/255). Música: `auto`, `proyecto`, `ninguna`, `romantica`, `alegre`, `epica` o `tutorial`; `auto` sintetiza chiptune solo si el plan no trae música |

**Qué hace cada preset:**
- `romantica`:
  - la cámara lenta se logra con la velocidad de las animaciones en 0.75;
  - blips triangulares suaves, viñeta rosa y globos elegantes (o pixel);
  - al 62 % de la escena los personajes caminan uno hacia el otro y «laten»;
  - corazones desde el 55 %, con zoom a 1.3 sobre la pareja.
- `celebracion`: confeti y victoria, con los personajes saltando o celebrando.
- `presentacion`: el personaje entra, hace la pose `victoria` y aparece su nombre, con brillos y un powerup.
- `tutorial`: narrador en la esquina y música tranquila.

**Personajes:** el rig se crea una vez con `rig.construir.crear_rig`. Si la imagen es una hoja de sprites, se usa el primer
cuadro. Hay un índice por contenido en `assets/rigs/_compositor_indice.json` (~6 s la primera vez, con RTMPose). El pivote
sale del ancla del rig, y se aplica espejo para que los personajes se miren.

**Animación de cada personaje:**
- humanoide con biblioteca de clips: base `respirar` + acciones encadenadas + capa `asentir` en `cabeza+` mientras habla;
- humanoide sin biblioteca: capas procedurales y poses de cabeza;
- imagen sin huesos: flotar y oscilar al hablar;
- silueta: rebota al hablar.

**En el plan** (`expandir_plan`):
- la escena se escribe en `<proyecto>/escenas/g<hash>.escena.json` y el overlay queda
  `{"guion", "escena": "escenas/g….escena.json", …}`, compacto para `ia/plan.json`;
- no se recompone si el hash (guion, tamaño, duración, medios, ¿hay música?) no cambió;
- si el usuario editó la escena en el editor (objeto con el mismo `guion_hash`), se respeta;
- los sonidos van a `sfx` como `{"archivo": "escenas/sonidos/….wav", "t": t_in + t, "volumen"}`, y los que generó antes el
  compositor se reemplazan en cada pasada;
- para cambiar la escena, Claude edita su `guion`.

**Video que es todo escena:** el timeline lleva una toma `{"negro": true, "dur": D}`.

### 2.1 Recursos y acciones de alto nivel (30-sep-2026)

- `personajes[].rig`: alias de recursos `pj:M` (o nombre, id de rig, `rig:<id>` o ruta de rig.json); se usa el rig tal
  cual (sprites y movimientos). Sin `rig` ni `medio`, un personaje cuyo id coincide con un personaje del proyecto
  («M») usa ese rig antes que buscar imágenes. `pos: [x, y]` (0-1, y = pies) y `lado` `esquina_izq|esquina_der`.
- `quien` en acciones o diálogos puede ser `pj:M`, `3d:fox`, `logo`, `img2`: se declara solo (logo/imagen sin huesos).
- Acciones: `{t: s | "beat:N", quien, hace, dur, hacia: [x,y] | x | "N", entra | sale: izq|der|arriba|abajo|
  cae_rebota|aparece|crece|girando, escala, rota, voltea, ease}` → keyframes x/y/escala/rot/opacidad/escala_x del
  actor (editables a mano). `hacia` sin `hace` = caminar si es humanoide. `beat:N` usa `musica.bpm/primer_beat`
  del plan (lo inyecta `expandir_plan` como `_ritmo`).
- Encima del video: overlay con `guion` y `fondo: "transparente"`. Ajustes: la IA edita solo ese guion.
- Prueba real (copia del proyecto del usuario, puerto 8790, Opus): «haz una escena donde Leo y Nico platiquen» → usó
  `pj:M`/`pj:N` sin pedirlos (1 llamada, 29 s, ctx 33.8k); «que M camine hacia N y lo salude, y que N celebre»
  (9 s); «pon a M saludando en la esquina… en el segundo 10» (16 s). Capturas en
  `…\scratchpad\studio_recursos\capturas\`. Pruebas: `videostudio.pipeline.tests.test_recursos` (8).

## 3. Globo (`globo.js`)

**Typewriter (`tiemposLetras`, idéntico a `sonidos.tiempos_letras`):**
- cada carácter (code point) tarda `1/cps`;
- `, ; :` suman 0.16 s;
- `. ! ? …` suman 0.36 s, una vez al final de un grupo como «...» o «?!»;
- un salto de línea suma 0.2 s.

La prueba compara JS y Python a 1e-9.

**Emociones:**
- `amor`: ❤ que suben, temblor y texto rosa;
- `grito`: letra ×1.3, picos (cómic), sacudida y pop mayor;
- `susurro`: letra ×0.78 y borde punteado;
- `pensamiento`: nube con colita de burbujas.

**Estilos:**
- `pixel`: bloques, colita escalonada, cursor y fuente Consolas;
- `comic`: Comic Sans con borde negro;
- `elegante`: Georgia itálica sobre fondo oscuro con borde dorado.

**Colita y posición:**
- la colita apunta a la parte de arriba de la caja de `objetivo` (`escena.transformDe`) y lo sigue si se mueve;
- el globo usa `seguir` con un desplazamiento sobre la cabeza;
- si se sale de la pantalla, el cuerpo se corre y la colita sigue apuntando.

Etiqueta con el nombre y color por personaje.

## 4. Sonidos (`sonidos.py`)

**Blips de voz:**
- un blip por letra o dígito, en `round(t·48000)` exacto;
- timbre por personaje: `base` en Hz, `onda` cuadrada, triangular o pulso, `duty`, `variacion`;
- vocales: a 0, e +3, i +7, o −2 y u −5 semitonos (× variación); consonantes: ±2 según la letra;
- mayúscula: +1 semitono;
- por emoción: `amor` es triangular con vibrato y 0.8× de velocidad; `grito` es +5 st, cuadrada y 1.25×; `susurro` mezcla ruido, a 0.45 de volumen y 0.75×.

**Otros sonidos:**
- SFX: salto, moneda, powerup, corazon (amor), golpe, pasos, sobre, victoria, sello, escaner, glitch, papel y puf;
- trazos: pluma, lapiz, marcador, gis y brocha (ruido en banda con grano), solo en los tramos en que se dibuja;
- música: romantica (84 BPM, IV-V-iii-vi), alegre, epica y tutorial, con bajo triangular, arpegio de pulso, melodía con semilla y hi-hat de ruido.

## 5. Firma descrita y apariciones

**Firma descrita.** `firma_estilo.interpretar(texto)` entiende estos rasgos:

| Rasgo | Ejemplos de lo que entiende |
|---|---|
| Velocidad | muy rápida, rápida, lenta, muy lenta |
| Ritmo | parejo, acelera, frena al final, sin pausas, pausas largas |
| Orden | derecha a izquierda, primero el apellido (corta en el hueco horizontal más grande) |
| Pluma | fuente, marcador, bolígrafo, lápiz, gis, pincel |
| Grosor | grueso, fino |
| Tinta | dorada o plateada (con degradado metálico), azul, negra, roja, #hex… |
| Remates | rúbrica, subrayado, brillo en la punta, sello (✔ rojo con golpe) |
| Sonido | sonido de pluma, sincronizado con los trazos (misma cuenta de costo que `firma.js`) |

Las `opciones` (controles del panel) mandan sobre el texto. Devuelve `entendido` (frases) para mostrarle al usuario.

**Apariciones.** `aparicion.interpretar(texto)` y `aparicion.escena(imagen, estilo|descripcion, …)`. Estilos:
- pizarron: contorno trazado con el actor `firma` y marcador, luego el color;
- boceto: lápiz por esquiva de color, luego pincel;
- pincel, tinta y acuarela: máscaras en un lienzo auxiliar;
- pixel: bloques y pixelado que se define;
- rompecabezas;
- particulas: celdas de la imagen que se juntan;
- barrido: lineal, diagonal, circular, diamante o persiana, en 4 direcciones;
- escaner;
- holograma y glitch;
- papel;
- sello;
- capas: posterizada → media → final;
- fundido.

Cada estilo trae su sonido opcional (marcador, lápiz, brocha, powerup, escáner, glitch, papel, sello, puf). En la
escena compuesta se usan como efectos `aparicion` y `firma`. La mano que dibuja en el pizarrón está pendiente.

## 6. API (`/api/anim/…`, para el panel «Firmas y apariciones» de Animar)

| Ruta | Qué hace |
|---|---|
| `GET /api/anim/escenas` | Presets de escena compuesta |
| `POST /api/anim/componer` | `{guion, ancho, alto, dur?, carpeta? (proyecto), fuentes?}` → `{escena, sonidos, informe}` |
| `GET /api/anim/apariciones` | `{estilos: [{id, nombre, descripcion, dur, sonido}], firma_opciones}` (controles y valores por defecto) |
| `POST /api/anim/interpretar` | `{tipo: firma\|aparicion, texto}` → opciones entendidas, para llenar los controles |
| `POST /api/anim/aparicion` | `{imagen, estilo?, descripcion?, ancho, alto, dur?, ancho_img?, forma?, direccion?, color?, sonido?}` → `{escena, sonidos, info}` |
| `POST /api/anim/firma_descrita` | `{texto\|trazos\|imagen\|svg, descripcion?, opciones?, ancho, alto}` → `{escena, sonidos, opciones, entendido}` |
| `GET /api/anim/presets` | Incluye `dialogo` y `escena_romantica` (siluetas, sin sonidos) |

Los `sonidos` que devuelven van al plan como `sfx: {"archivo", "t": t_in + t, "volumen"}`.

## 7. Prompt de la IA

- `brain/prompts/conversacion.md`, sección «Escenas compuestas: lo que SÍ puedes crear»:
  - el catálogo de lo que se puede y no se puede hacer (video generativo fotorrealista: futuro proveedor por API);
  - la regla «nunca digas "no puedo" si se puede componer»;
  - qué material pedir;
  - el formato del guion.
- `_comun.md`: una regla para el plan.

Tamaño medido: ~1.15k tokens (+~0.15k con firma y aparición).

## 8. Pruebas

`python -m unittest videostudio.animacion.tests.test_escenas_ia` corre 15 pruebas:
- compositor completo con reportes;
- 5 presets;
- diálogos acelerados;
- `expandir_plan` idempotente, con guion cambiado y con edición a mano respetada;
- alias y rutas;
- blips alineados en ms con silencio en las pausas;
- tiempos JS = Python;
- SFX y música;
- globo determinista en 4 estilos y emociones, y que sigue al personaje;
- texto parcial por t;
- sfx con archivo en el motor, sonando en su tiempo exacto, y error si falta;
- firma descrita;
- 16 estilos de aparición;
- aparición determinista en Node.

## 8.1 Prueba real con Claude (30-sep-2026, copia de Prueba_de_fuego_2, puerto 8777)

Se subieron `M_obrero_idle.png` (rol personaje, nota «M»), `N_idle.png` (hoja real de N, de `N_sprites_transparentes.zip`;
no hizo falta el placeholder) y `atardecer_construccion.png` (rol fondo). El mensaje del usuario fue: «Invéntate la
historia, súper romántico, Leo y Nico hablando, vertical de 30 s».

**Lo que pasó:**
1. Claude PROPUSO la escena: «al atardecer, en la obra, Leo y Nico se encuentran, platican con globos, caen corazones, "M ❤ N"
   y cierre con logo». No dijo «no puedo».
2. Con «¡Sí, ármalo!», escribió un guion `romantica` con 6 diálogos (dos con `amor`), acciones, corazones y título, sobre
   una toma negra de 30 s, más el logo y «PRÓXIMAMENTE».
3. La app compuso la escena: rigs humanoides de Leo y Nico, fondo de rol `fondo` y globos pixel con blips. Los 8 sfx se
   agregaron con su archivo. La música fue la del proyecto (M2), así que no se generó chiptune.
4. Se validó a la primera y se renderizó la vista previa en 40 s.

**Resultados:**
- Video: `salidas/demo_escena_romantica.mp4` (540×960, 30 s).
- Capturas: `salidas/capturas_escenas_ia/`:
  - `demo_mosaico.png` y `demo_t*.png`;
  - `compositor_romantica_directo.png`;
  - `apariciones_*.png`;
  - `firma_descrita_*.png`.

| Turno | Entrada nueva | Caché leída | Caché escrita | Salida (razonamiento) | ctx | Tiempo | USD equiv. |
|---|---|---|---|---|---|---|---|
| 1. Pedido (crea la sesión y propone la escena) | 4 | 10,084 | 10,740 | 1,074 (278) | 12.0k | 10.5 s | 0.056 |
| 2. «¡Sí, ármalo!» | 2 | 10,740 | 494 | 60 | 11.2k | 2.5 s | 0.005 |
| 3. Generar el plan (Write del guion) | 4 | 46,000 | 25,095 | 1,541 (438) | 40.9k | 12.7 s | 0.125 |

Corrección tras la prueba: con la cámara `romantica` el título quedaba fuera del cuadro por el zoom. Ahora va sobre las
cabezas (`VERSION comp2`).

## 8.2 Personajes 3D, fondos de IA, interacciones, formatos y mano del pizarrón (5-oct-2026)

- **Personajes 3D mezclados con 2D**: `{"id": "Zorro", "modelo": "zorro" | "<alias .glb>"}`. Recuadro = 1,25 × el alto
  de personaje con los pies en `PIE_3D` (0,82) sobre el mismo `suelo` que los 2D, sombra 2D común (elipse que sigue
  al actor), mirando a la pareja (`giro` ±90°). Las acciones se traducen a clips del modelo por nombre y sinónimos
  (`caminar` → Walk, `correr` → Run, `respirar` → Idle/Survey…); las que el modelo no tiene (saltar, celebrar,
  saludar, bailar…) se hacen con saltitos deterministas sobre el clip base. Trae `params.puntos` (mano/hocico,
  cabeza, lomo…) para interacciones.
- **Fondos creados por IA en código** (svg por capas, pixel art, shader GLSL, escena 3D con three.js), biblioteca por
  perfil, variantes y uso como recurso del proyecto: `docs/fondos-ia.md`. En el guion `"fondo": {"crear", "tipo"}`,
  `{"biblioteca": id}` o `"fondo:<id>"`. Fondos como imagen: gancho a la capa de proveedores (mismo doc, §5).
- **Interacciones entre actores** (contacto, reglas cuando/entonces, miradas, prediseñadas con IK, parenting a
  huesos, lenguaje alto): `docs/interacciones.md`. `informe` ahora trae también `acciones` (segmentos por personaje),
  `interacciones` y, en `dialogos`, `texto` y `fin_texto`.
- **Escenas independientes de la resolución**: las escenas con `guion` ya se recomponen al formato del plan (el hash
  incluye W×H). Las escenas escritas o editadas a mano que llegan con otro tamaño se reescalan solas al
  renderizar (`escena.spec_overlay` → `escena.reescalar(esc, W, H)`): posiciones relativas (x/ancho, y/alto),
  tamaños con min(W2/W, H2/H), fondos que cubren, IK y cámara convertidos; `"reescalar": false` en la escena lo
  desactiva; `modo="ajustar"` = mismo factor y centrado.
- **Globos en el área segura**: el compositor pasa `area_segura` (`engine.formatos.area_segura(W, H, plataforma)`;
  plataforma del guion o de `proyecto.plataforma`) y el actor `globo` se corre para no salirse de ella (también en
  vertical). `ancho_max` se limita al área y el tamaño de letra baja hasta que el texto cabe (`_tam_que_cabe`).
- **Mano o lápiz visible en el pizarrón**: actor `firma` con `params.mano` (`true`/`"mano"`, `"lapiz"`,
  `"lapiz_solo"`, `"marcador_solo"`, `tamano_mano`, `color_piel`, `color_manga`): sigue la punta del trazo, se queda
  donde terminó el trazo anterior en las pausas, entra y sale por abajo a la derecha. Se activa al describir la
  aparición «…con una mano que dibuja» o con `{"tipo": "aparicion", "estilo": "pizarron", "mano": true}`.
- SFX nuevos: `palmada` (alias aplauso, choque, clap) y `ding` (campana).
- **Caras** (`VERSION comp3`): al final de `componer` se llama `caras.escena.agregar_caras(esc, emociones=guion_a_caras(guion),
  voces=…)`: boca sincronizada con los blips de sus globos, emociones (globo y acciones `expresion`) y mirada, en cada
  rig2d humanoide (`docs/caras.md`). Voz real: `personajes[i].voz_audio = {"audio": wav, "t": s, "palabras"?}`.
  `"caras": false` en el guion lo desactiva; si falla, la escena sigue y queda un aviso.
- Pruebas: `videostudio/animacion/tests/test_interacciones.py` (14). Demo: `salidas/demo_escenas_w1.mp4` (16:9) y
  `salidas/demo_escenas_w1_9x16.mp4` (M con huesos + zorro 3D sobre el fondo 3D «Obra al atardecer» creado por
  Claude; chocan las manos, M le pasa una moneda, estrellas y «ding» al terminar). Script en el scratchpad de la sesión
  (`w1_escenas/demo.py`).

## 9. Pendientes

- `exportar/construir.py` (agente del editor): un sfx `("@ruta", t, vol)` debe usar el archivo en vez de `M.wav_sfx(tipo)`.
  Si no, la exportación a Premiere/DaVinci falla con planes que tengan escenas compuestas. Igual en `editor/modelo.py`
  (`SFX_DUR`) y `editor/proxies.py`, si se quiere oír el blip en el editor.
- `pipeline/pasos.py` (agente del análisis):
  - lo ideal es pasar `proy.carpeta` a `preparar_plan`, porque hoy se usa `analisis["carpeta_salida"]`;
  - generar exige al menos un video, pero una escena compuesta no lo necesita.
- **Proveedor de video generativo por API (futuro):** un tercer tipo de overlay `{"generado": {"proveedor", "prompt",
  "dur", "semilla", "referencias": [alias]}}`.
  - Ajustes guardaría la clave y el proveedor.
  - Un paso `pipeline` pediría el clip (asíncrono, con caché por hash del prompt) y lo pondría como fuente de video `genN`, para usarlo como toma normal o como fondo de un guion (`"fondo": "gen1@0"`).
  - El compositor seguiría haciendo personajes, globos y sonidos encima.
  - En el prompt, el catálogo cambiaría «NO: video fotorrealista» por «sí, con costo y espera».
