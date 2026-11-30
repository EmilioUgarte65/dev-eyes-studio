# Rigging 2D con IA y modelos 3D (`videostudio/animacion/rig` + actores `rig2d` / `modelo3d`)

**Fecha:** 30-sep-2026. Pedido: "ponerle huesos a objetos 2D con IA o a objetos 3D para animar cosas más rápido".
Todo corre local en Windows (Python 3.12, RTX 3050 4 GB), sin Docker ni servicios web. Se integra con el motor
de escenas de `docs/animacion.md` (mismo contrato de actores).

**Actualización 30-sep-2026 (tarde):** biblioteca de ANIMACIONES retargeteables y formas de crearlas (§9-§10),
contrato para el panel «Animar» (§11) y calidad del rig por PIEZAS, bordes, fotos y sprites reales (§12).

## 1. Investigación y decisión

| Opción | Qué es | Licencia | Veredicto |
|---|---|---|---|
| **Meta Animated Drawings** ([repo](https://github.com/facebookresearch/AnimatedDrawings)) | detección de figura + segmentación + pose (mmdet/mmpose servidos con **TorchServe en Docker**, Python 3.8) → rig → retarget de BVH | MIT (código y pesos); dataset ChildlikeSHAPES CC BY 4.0 | **No se usa el paquete.** Repo **archivado el 3-sep-2025**, exige Python 3.8 + TorchServe/Docker + mmcv (pesado y roto en Windows/Py3.12). Sí se usa su *idea*: máscara → articulaciones → malla → skinning; su parte de animación (`annotations_to_animation.py`) no necesita TorchServe, pero depende de su propio formato y de OpenGL de escritorio. |
| **RTMPose vía rtmlib** ([rtmlib](https://github.com/Tau-J/rtmlib)) | RTMPose/ViTPose/DWPose en **ONNX Runtime**, sin mmcv/mmpose/mmdet | Apache-2.0 (modelos RTMPose de OpenMMLab: Apache-2.0) | **Elegido para la pose.** `pip install rtmlib --no-deps` (numpy, opencv y onnxruntime ya estaban). RTMPose-m body7 = 48 MB, ~1 s en CPU la 1.ª vez. Sin detector: la caja sale de la máscara. |
| ViTPose-s APT-36K (animales, vía rtmlib) | 17 puntos AP-10K para cuadrúpedos | Apache-2.0 ([easy_ViTPose](https://huggingface.co/JunkyByte/easy_ViTPose)) | Se usa **solo con `tipo=cuadrupedo`** (experimental: no hubo imagen real de animal para probar). |
| MediaPipe Pose Landmarker ([guía](https://ai.google.dev/edge/mediapipe/solutions/vision/pose_landmarker/python)) | 33 puntos, Apache-2.0 | Apache-2.0 | Descartado: entrenado en fotos reales; con dibujos/pixel art falla más que RTMPose (entrenado con HumanArt, que incluye dibujos). Paquete grande. |
| **rembg** ([repo](https://github.com/danielgatis/rembg)) | quitar fondo (U²-Net, IS-Net, BiRefNet…) | MIT (código); modelo `isnet-general-use` Apache-2.0 | **Elegido para fondos no lisos** (instalado 2.0.85 + PyMatting). Ojo: el modelo por defecto `bria-rmbg` es de uso **no comercial**; aquí se fuerza `isnet-general-use`. Si el PNG ya trae alfa, no se usa. Sin rembg: relleno por inundación desde los bordes (fondos lisos). |
| SAM 2 | segmentación por prompts | Apache-2.0 | Descartado por peso (VRAM/descargas) cuando la entrada típica ya trae alfa o fondo liso. |
| **three.js r186** ([docs](https://threejs.org/docs/)) `GLTFLoader`, `AnimationMixer`, `SkinnedMesh` | render 3D en el navegador | MIT | **Elegido para 3D.** Copiado local en `app/static/anim/vendor/three/` (sin CDN). |
| Mixamo | auto-rig + animaciones | servicio web de Adobe | **Solo web, sin API pública**: no se puede automatizar ni correr local. |
| Mesh2Motion ([app](https://github.com/scottpetrovic/mesh2motion-app)) | "Mixamo libre" | MIT + CC0 | Corre local (npm), pero el esqueleto se **coloca a mano**: no es auto-rig. Útil como herramienta aparte. |
| UniRig ([repo](https://github.com/VAST-AI-Research/UniRig)) | auto-rig 3D con IA | MIT | Pide **≥ 8 GB de VRAM**, flash-attn/spconv (Linux): no cabe en la RTX 3050 de 4 GB. |
| Rigify (Blender) | rig semiautomático | GPL | Requiere Blender y trabajo manual. |

**Decisión:** pipeline 2D propio y ligero (numpy/scipy/OpenCV + rtmlib + rembg opcional) y 3D con three.js
reproduciendo los clips que ya traen los `.glb` + un **rig 3D procedural** (`procedural: "tentaculo"`), porque no
hay auto-rig 3D viable local con 4 GB. Retarget de BVH: **no incluido** (dependía de Animated Drawings; las
animaciones son procedurales, ver §4).

## 2. Cómo se arma un rig 2D (`python -m videostudio.animacion.rig imagen.png`)

1. **Máscara** (`mascara.py`): alfa del PNG → o rembg → o inundación. `cuadro=N` parte una hoja de sprites por
   columnas vacías y toma el cuadro N. Recorte con margen y escala a `max_lado` (1024).
2. **Tipo** (`tipo=auto`): corre RTMPose sobre la figura (sobre blanco); si la confianza media ≥ 0.5 y el orden
   vertical hombros > caderas > rodillas > tobillos es plausible → **humanoide**; si no → **objeto**.
   `cuadrupedo` solo si se pide.
3. **Esqueleto** (`esqueleto.py`):
   - humanoide (15 huesos): `pelvis` (raíz) → `torso` → `cabeza`; `brazo/antebrazo/mano_{i,d}` (hijos del torso);
     `muslo/pierna/pie_{i,d}` (hijos de la pelvis). Extremos (manos, pies, cabeza) por rayos hasta el borde.
   - cuadrúpedo: `lomo` → `grupa`, `cabeza`, `cola_1..3`, `muslo/pata_{del,tras}_{i,d}`.
   - objeto: **cadena de N huesos por el eje medial**: esqueletización Zhang-Suen (numpy) + camino más largo;
     si la forma no es delgada (logos, cajas) se usa la **línea central por rebanadas del eje principal (PCA)**.
     `raiz`: auto (izquierda si es ancho, abajo si es alto) | izquierda | derecha | arriba | abajo | centro.
4. **Malla** (`malla.py`): contorno (con huecos; los huecos chicos se tapan) + rejilla hexagonal + puntos sobre
   los huesos → Delaunay (scipy) → se descartan triángulos fuera de la máscara. ~1 500-1 800 vértices.
5. **Pesos** (`pesos.py`): **difusión de calor** de Baran y Popović 2007 (Pinocchio/Blender) sobre la malla,
   con la distancia **normalizada por el grosor de cada hueso** (transformada de distancia) y exponente 3 en
   personajes (transiciones cortas). Máx. 4 huesos por vértice. Alternativa: `--pesos distancia`.
6. **Cortes** (`cortes.py`, solo personajes): donde se tocan partes incompatibles (antebrazo-torso, guante-muslo,
   pierna izquierda-derecha, brazo-cabeza) se **duplican los vértices** para que se separen limpias al moverse
   (no se borra nada: en reposo se ve igual).
7. Salida en `assets/rigs/<id>/` (o `DEVEYES_RIGS`): `rig.json`, `textura.png`, `vista.png`.

Tiempo: ~1,3 s por imagen en CPU (incluida la pose). Formato `rig.json` (`de-rig2d` v1): `tipo, textura, ancho,
alto, ancla [x,y] (pies o raíz), frente (1 = mira a la derecha), huesos [{nombre, padre, inicio, fin, z?}],
malla {vertices [x0,y0,…], triangulos [i,j,k,…]}, pesos {k:4, indices, valores}, animaciones, fuente, pose`.

## 3. API (`videostudio/animacion/rig/api.py`, prefijo `/api/rig`)

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/api/rig` | lista de la biblioteca (`url` y `ruta` de cada `rig.json`) |
| POST | `/api/rig/crear` | multipart `archivo` o `ruta` + `tipo, cuadro, n_huesos, raiz, eje, pesos, nombre, max_lado, usar_ia` |
| GET / PUT | `/api/rig/{id}` | leer / guardar (se valida; la textura no cambia) |
| POST | `/api/rig/{id}/pesos` | `{rig, metodo, remallar}` → rig con pesos (y malla) recalculados, sin guardar |
| GET | `/api/rig/{id}/archivo/{rig.json,textura.png,vista.png}` | archivos |

**Pendiente de registrar** en `videostudio/app/server.py` (no es archivo mío), antes del `mount` de estáticos:
`from videostudio.animacion.rig.api import router as _router_rig` + `app.include_router(_router_rig)`.
Mientras tanto: `python -m videostudio.animacion.rig.render_demo <escena> --servir` levanta un servidor de prueba
(puerto 8772) con estáticos + `/api/rig` + `/api/anim/recurso`.

## 4. Actor `rig2d` (`app/static/anim/actores/rig2d.js`, núcleo en `anim/rig/nucleo.js`)

```jsonc
{ "id": "obrero", "tipo": "rig2d", "x": 120, "y": 650, "pivote": [0.521, 0.962],   // pivote = ancla/ancho, ancla/alto
  "params": { "rig": "C:/…/assets/rigs/obrero/rig.json", "alto": 380,
    "anim": [ {"nombre": "caminar", "hasta": 4.2}, {"nombre": "saludar", "desde": 4.2, "hasta": 6.4},
              {"nombre": "saltar", "desde": 6.4, "fundido": 0.2} ],
    "poses": [ {"t": 7, "huesos": {"cabeza": 0}}, {"t": 7.5, "huesos": {"cabeza": -15}, "ease": "suave"} ],
    "ik": {"hueso": "antebrazo_d", "objetivo": [{"t": 0, "x": 300, "y": 40}, {"t": 2, "x": 360, "y": 90}], "espacio": "local"} },
  "keyframes": [ {"t": 0, "x": 120, "ease": "lineal"}, {"t": 4.2, "x": 470} ] }
```

- `animacion`: clips de la biblioteca (§9). `anim` (procedurales): `caminar, correr, saltar, saludar, respirar, idle, bailar` (al beat de `escena.ritmo` / `bpm`),
  `ondear` (banderas, colas, logos). Cada capa: `peso, velocidad, amplitud, fase, desde, hasta, fundido` y
  extras (`frecuencia`, `onda`, `altura`, `brazo`). Las capas se suman.
- `poses`: rotaciones por hueso en grados (horario), interpoladas con las curvas del motor, sumadas a la anim.
- `ik`: CCD determinista; `cadena` (2 por defecto), `peso`, objetivo fijo o por keyframes, en px del actor
  (`local`) o de la escena (`escena`). Varios IK: lista.
- `espejo`, `pixelado`, `ver_huesos`, `alto`/`ancho`.
- Dibujo: skinning lineal en CPU (1 700 vértices ≈ 0,1 ms) + **WebGL propio compartido** entre todos los
  `rig2d` (mipmaps, alfa premultiplicado), compuesto con `ctx.drawImage` en la transformación del actor;
  respaldo Canvas 2D por triángulo si no hay WebGL. En Node (pruebas) no dibuja.

## 5. Actor `modelo3d` (`app/static/anim/actores/modelo3d.js`)

`params`: `src` (.glb; .gltf con archivos externos por URL http) o `procedural: "tentaculo"`; `ancho, alto`
(recuadro en px de escena); `clip` (nombre/índice, `"ninguno"`), `velocidad`, `clips: [{clip, desde, hasta}]`
(fundido 0,3 s); `giro [x,y,z]`, `rotar` (°/s en Y), `oscilar`, `flotar`, `periodo`; `camara {fov, elevacion,
azimut, distancia}` (encuadre automático); `luz`, `ambiente`, `sombra` (piso invisible con sombra suave PCF),
`opacidad_sombra`; procedural: `color, segmentos, amplitud, frecuencia`. Usa el contexto WebGL compartido del
runtime (`usa3d`), un `WebGLRenderer` por contexto, y el `AnimationMixer` se posiciona con tiempo absoluto
(determinista: saltar a cualquier t da el mismo cuadro).

Modelo de ejemplo: `app/static/anim/rig/modelos/Fox.glb` (Khronos glTF-Sample-Assets; modelo CC0 de
PixelMannen; rig y animaciones Survey/Walk/Run **CC BY 4.0** de tomkranis; conversión CC BY 4.0 de
@AsoboStudio y @scurest: **dar crédito** si se publica; ver `modelos/LICENCIAS.txt`).

## 6. Editor de huesos (`/anim/rig/editor.html?rig=<id>[&modo=animar][&proyecto=<pid>][&anim=<id>]`)

Usa el sistema de diseño (`tokens.css`, Lucide, ámbar de la marca). Barra: **← Volver al editor** (también `Esc`; si hay
cambios pregunta "¿Guardar cambios antes de salir?" Guardar / Descartar / Cancelar), migaja
"Proyecto › Rig|Animar › Personaje: <rig>", pestañas **Rig | Animar**, semáforo de calidad (§12), ayuda `?`,
Deshacer y Guardar. Dentro de la app se abre como vista a pantalla completa (iframe de
`editor_anim.js → abrirAnimar`, también `window.DEVEYES.abrirEditorHuesos(rig, modo)`); avisa al padre con
`postMessage({origen: "deveyes-rig", tipo: "rig-guardado" | "animacion-guardada" | "rig-cerrar"})` y al volver el
visor recarga rigs y animaciones. Suelto (pestaña nueva), Volver lleva a `/#<proyecto>/editor` o a `/`.

- **Rig:** Mover, Agregar, Borrar, Pincel de pesos, IK (con tooltips que explican cada una); Recalcular pesos y
  **Remallar** (rehace por piezas en personajes); huesos marcados en rojo si el semáforo los señala.
- **Animar** (§10): biblioteca con GIF, línea de tiempo por hueso, herramientas Rotar (R), Manos/pies IK (I),
  Raíz (G), Títere (T); papel cebolla; copiar/pegar pose, espejo I↔D (M), clave de todo (K), easing por keyframe,
  duración (escala los keyframes), bucle, Nueva, Desde video…, Con IA…, Combinar…, Guardar en biblioteca global
  o del proyecto.

## 7. Pruebas y resultados

- `python -m unittest videostudio.animacion.rig.tests.test_rig` → **18 pruebas OK** (máscara, hoja de sprites,
  Zhang-Suen, cadenas, humanoide desde puntos, malla, pesos, cortes, validación, remallado, API completa con
  TestClient). Con `DEVEYES_TEST_SPRITE=<idle.png>` corre también la prueba con IA.
- Sprites reales (`M_sprites_transparentes.zip`, obrero pixel art 3840×2160, 4-6 cuadros por hoja):
  RTMPose acertó las 17 articulaciones en idle (confianza 0,69-0,88) y en cuadros de correr/saltar/martillo;
  en "throw" cruza los brazos (hay que corregir en el editor). Capturas en `salidas/rig/`:
  `obrero_malla_pesos.png`, `obrero_huesos_por_region.png`, `obrero_poses.png`, `otros_cuadros_regiones.png`,
  `logo_malla_pesos.png`, `editor.png`, `demo_mosaico.png`.
- Logo de la empresa del caso (4854×1584, sin personaje): tipo objeto, 8 huesos por la línea central, `ondear` limpio.
- Demo: `salidas/demo_rig.mp4` (1280×720, 10 s, 30 fps: obrero caminando → saludando → saltando, logo ondeando,
  zorro 3D caminando y girando con sombra, tentáculo 3D procedural). Escena:
  `videostudio/animacion/rig/ejemplos/demo_rig.escena.json`. Render: 300 cuadros en ~12 s (headless Chrome +
  SwiftShader). También renderiza igual con `python -m videostudio.animacion render`.

**Límites conocidos:** resueltos en buena parte por el rig por piezas (§12). Siguen: lo que queda detrás de un
brazo se rellena con el color del torso más cercano (no se "inventa" el dibujo), y un personaje de una sola vista
no puede girar de verdad (de frente se usan variantes "de frente").

## 8. Cambios propuestos al contrato del runtime (no aplicados)

1. `export function pivoteDefecto(datos)` opcional en el actor: el `rig2d` sabe dónde están los pies (`ancla`);
   hoy hay que escribir `"pivote": [ancla_x/ancho, ancla_y/alto]` a mano en la escena.
2. `estado.escena.transformDe(id, t)` (matriz de mundo de otro actor): para que el IK siga a otro actor
   (`ik.objetivo: "actor:pelota"`). Hoy solo hay objetivo fijo o por keyframes.
3. ~~Registrar `/api/rig` en `server.py`~~ (hecho; `/api/rig/animaciones` va dentro del mismo router).


## 9. Biblioteca de animaciones (clips `de-anim`)

Archivos `assets/animaciones/<id>.anim.json` (+ `<id>.gif` y `<id>.png` de vista previa con un maniquí) y, por
proyecto, `proyectos/<pid>/animaciones/`. Módulos: `videostudio/animacion/rig/clips.py` (formato, muestreo,
retarget, validación, combinar, biblioteca) y su gemelo `app/static/anim/rig/clips.js` (mismo resultado; prueba
de paridad JS↔Python).

```jsonc
{"formato": "de-anim", "version": 1, "id": "caminar", "nombre": "Caminar", "tipo_rig": "humanoide",   // | cadena | cualquiera
 "duracion": 1.1, "bucle": true, "bucle_desde": 0, "fps": 30, "easing": "curva",
 "pistas": {"muslo_i": [[0, -24], [0.55, 24, "suave"]], "torso.sl": [[0, 1], [1.6, 1.01]], "@0.5": [[0, 3]]},
 "raiz": {"dx": [], "dy": [[0, 0], [0.3, -0.07]], "giro": [], "ex": [], "ey": []},
 "eventos": [{"t": 0.6, "nombre": "golpe"}], "etiquetas": ["locomoción", "bucle"], "descripcion": "…",
 "ritmo": {"beats": 2},               // clip al beat: se estira al ritmo de la escena
 "variantes": {"frente": "caminar_frente"},   // se usa sola si el rig está de frente
 "reposo": {…}, "ajuste_reposo": 0,   // (mocap) ángulos de reposo del esqueleto de origen
 "origen": "procedural|poses|titere|video|ia|combinado", "preview": "caminar.gif", "predeterminada": true}
```

- **Convención:** rotación local en grados, sentido horario, SUMADA al reposo del dibujo; el clip mira a la
  DERECHA (si el rig mira a la izquierda se niegan rotaciones, dx y giro); `dx/dy` en fracción del alto del rig
  (dy < 0 sube). Keyframes `[t, valor, ease?]` (el ease es del tramo que sale); easings de `core/ease.js` +
  **`curva`** (Hermite por los vecinos: suave sin paradas).
- **Retarget por nombres:** los 15 huesos del auto-rig (`pelvis, torso, cabeza, brazo/antebrazo/mano_{i,d},
  muslo/pierna/pie_{i,d}`) y alias (`Hips, Spine, Head, LeftArm, LeftForeArm, mixamorig:RightUpLeg, forearm.L,
  brazo_izq…`). Objetos: pistas `"@u"` por posición en la cadena (0 = raíz, 1 = punta) → cualquier cadena de N
  huesos (ramas `seg_b*` en espejo).
- **Límites articulares** (se validan al guardar y se recortan con aviso; el actor también los aplica):
  torso [-40, 75] (+ adelante), cabeza [-45, 45], brazo [-200, 80] (-90 horizontal al frente, -180 arriba),
  antebrazo [-160, 10], mano [-70, 70], muslo [-130, 50], pierna [-5, 160] (+ dobla la rodilla), pie [-75, 90].
- **Predeterminadas (28):** horneadas de las procedurales de `nucleo.js` (`idle, respirar, caminar, correr,
  saltar, saludar, bailar` al beat, `ondear` por cadena, `rebotar`) y nuevas por poses clave (`celebrar,
  senalar, aplaudir, agacharse, golpear_martillo, lanzar, caer, sentarse, pensar, asentir, negar, victoria,
  latir`) + variantes de frente (`caminar_frente, correr_frente, saltar_frente`). Se regeneran con
  `python -m videostudio.animacion.rig.predeterminadas` (hornea con Node y reduce keyframes con RDP; las poses
  apoyan los pies en el piso por cinemática directa).
- **Actor `rig2d`, `params.animacion`:** `"caminar"` | ruta de un `.anim.json` | objeto clip | lista
  `[{animacion, desde, hasta, mezcla=0.3, velocidad, bucle, peso, amplitud, fase, mascara: ["brazo_i+"], modo}]`.
  Sin máscara se encadenan con fundido cruzado normalizado; con máscara son capas ("+" = con hijos; `raiz` mueve
  la raíz; `modo: "sumar"` suma en vez de reemplazar). Globales: `velocidad, mezcla, bucle, amplitud,
  ajuste_reposo, animaciones_dir, proyecto, usar_sprites, sin_limite, sin_variantes`. Resolución de un id:
  `animaciones_dir` → `…/assets/animaciones/` junto a `assets/rigs/<id>/rig.json` → `/api/rig/animaciones/<id>`;
  si no existe y es una procedural (`caminar`…), se usa la procedural. `params.anim` (procedurales) sigue igual.
  Determinista por t.

**API** (`api_anim.py`, montada dentro de `/api/rig`): `GET /api/rig/animaciones?rig=&tipo_rig=&etiqueta=&q=&proyecto=`
(lista), `GET|PUT /api/rig/animaciones/{id}?proyecto=`, `POST /api/rig/animaciones` `{clip, proyecto}` (id libre),
`POST …/{id}/duplicar` `{nombre, nuevo_id, proyecto, destino_proyecto}`, `POST …/{id}/renombrar`,
`DELETE …/{id}` (las predeterminadas piden duplicar o `forzar=1`), `GET …/{id}/preview.gif|png`,
`POST …/validar`, `POST …/combinar` `{spec: {secuencia, capas, mezcla, velocidad, bucle}}`, `POST …/ia`,
`POST …/mocap` + `GET …/tareas/{tid}`.

## 10. Crear animaciones nuevas

1. **Poses con keyframes** (pestaña Animar): mover el cabezal y girar huesos (Rotar) o arrastrar manos y pies (IK)
   crea keyframes (autokey) en la pista del hueso (rombos); arrastrar un rombo lo mueve; doble clic en una fila
   pone clave; easing por keyframe; copiar/pegar pose, espejo I↔D, bucle, duración (escala), papel cebolla (pose
   del keyframe anterior en azul y del siguiente en verde).
2. **Títere en tiempo real:** con la herramienta Títere se arrastra una mano o un pie; el tiempo corre, la IK mueve
   la cadena y se graba cada cuadro; al soltar se suaviza (gauss) y se reduce (RDP 1°).
3. **Desde un video** (`mocap.py`): subir o grabar con la cámara; RTMPose cuadro a cuadro (sin detector: la caja
   sigue a la persona), filtro de confianza con huecos interpolados, suavizado, orientación (si mira a la
   izquierda se refleja e intercambian lados), ángulos del mundo → rotaciones locales, envoltura al rango
   articular (brazo arriba = -180, no +180), pies planos, raíz por la altura de la cadera sobre el piso estimado
   (normalizada por la estatura; `raiz=libre` también dx). Tarea con progreso. CLI:
   `python -m videostudio.animacion.rig.mocap video.mp4 --id mi_salto`.
4. **Con IA por texto** (`ia_anim.py`): una llamada corta a `brain.cli_claude.ejecutar_claude` (esfuerzo bajo)
   con los huesos, límites y significado del signo (~1 100 caracteres); Claude devuelve poses clave compactas,
   se apoyan los pies, se validan y recortan los límites y el clip vuelve SIN guardar para revisarlo.
5. **Combinar:** encadenar clips con fundido, repeticiones y velocidad, más una capa con máscara (p. ej. caminar
   + saludar solo con el brazo) → se hornea en un clip nuevo (`clips.combinar`).

**Calidad medida** (capturas en el scratchpad `studio_anims\capturas\`):
- Mocap con poses sintéticas (ruido 1,5 px y 5 % de puntos perdidos): error medio 1-3° en caminar, martillo y
  victoria, también reflejado (prueba automática < 4°).
- Mocap de un video sintético del obrero haciendo "celebrar" (RTMPose real, 90 cuadros, confianza 0,68): torso y
  piernas 2-5°, brazo del fondo 5-11°; el brazo cercano, con los dos brazos sobre la cabeza, ~40° (RTMPose
  confunde los lados cuando se cruzan). Un video real de dominio público útil (una sola persona de cuerpo entero)
  no se encontró en Commons: los de Muybridge traen varias figuras por cuadro.
- IA: "haz que haga un baile de faraón" (5 s) → 13 pistas, 0 recortes, 8-11 s, ~1 000 tokens de entrada (caché)
  y 1 250-1 320 de salida, US$ 0,017-0,033 por llamada.

## 11. Contrato para el panel «Animar» (lo integra el editor)

- `GET /api/rig/animaciones?rig=<id>[&proyecto=<pid>]` → **lista** `[{id, nombre, etiquetas, duracion, bucle,
  preview_url, miniatura_url, tipo_rig, origen, ambito ("global"|"proyecto"), ruta, url, ritmo, descripcion}]`,
  filtrada por lo que sirve a ese rig (humanoide: humanoide + cadena + cualquiera; objeto: cadena + cualquiera).
- Insertar: actor `rig2d` con `params: {rig: <ruta rig.json>, animacion: <id>}` (global) o
  `animacion: <ruta>` (las del proyecto: usar `ruta` de la lista, sirve también en el render de producción).
  Para encadenar: `animacion: [{animacion, desde, hasta, mezcla}]`.
- Crear una nueva: abrir `/anim/rig/editor.html?rig=<id>&modo=animar&proyecto=<pid>` (dentro de la app con
  `DEVEYES.abrirEditorHuesos(rig, "animar")`); al guardar llega `postMessage {tipo: "animacion-guardada", id, rig}`.

## 12. Calidad del rig: piezas, bordes, fotos y sprites reales

Casos del usuario (capturas "antes / después" en `studio_anims\capturas\`: `antes\completo_100.png`,
`despues3\completo_100.png`, `zoom_comparado.png` (400 %), `foto_comparada.png`, `sprites_hoja.png`):

| Caso | Antes | Después |
|---|---|---|
| 1. Saludar (vel. 1,7, amp. 0,55): membrana del peto y guante en astillas | el torso se estira hasta la mano | el brazo es una pieza; el torso queda intacto con relleno detrás; guante rígido |
| 2. Saltar con brazos cruzando el cuerpo | torso y cinturón en jirones | brazo delante (capa z), torso y bolsas intactos |
| 3. Foto real, huesos mal puestos | manos con un rayo hasta el borde (cruzan el cuerpo), pies de lado | mano ≤ 1/2 antebrazo, pies hacia abajo de frente, semáforo y huesos en rojo si salen de la silueta |
| 4. Correr con una foto de frente | piernas de lado, tubo, brazos imposibles | variante `correr_frente` (en el sitio, sin cruzar) |
| 5. Caminar de frente "todo cortado" | muescas negras y bordes cortados | cobertura 100 %, piezas y `caminar_frente` |

- **Rig por piezas** (`piezas.py`, por defecto en humanoide y cuadrúpedo): segmentación por partes con
  distancia **geodésica que respeta los contornos del dibujo** (el brazo no se come el peto), grupos (núcleo +
  una malla por extremidad), **atlas con una capa por grupo** (ningún grupo arrastra píxeles de otro),
  **relleno detrás** del tronco, **capas z** (lado lejano detrás, cercano delante; de frente, brazos delante),
  **pesos rígidos** por pieza con mezcla corta solo en las articulaciones (manos, pies, cabeza y accesorios no se
  deforman); **fotos → "títere recortado"** (mezcla aún más corta). Formato: `malla.uv`, `textura_tam`,
  `original.png`, `piezas`, `estilo` (dibujo | foto | pixel), `vista` (perfil | tres_cuartos | frente).
- **Bordes:** alfa limpio (rendijas internas tapadas con color, alfa casi nulo → 0, binario en pixel art), color
  extendido hacia lo transparente (defringe), **100 % de los píxeles visibles dentro de la malla** (cuadritos
  extra donde haga falta; también en objetos: logo 99,5 % → 100 %), alfa premultiplicado en WebGL.
  **Pixel art** (detectado por la rejilla de bloques): escalado NEAREST al importar, filtrado NEAREST sin mipmaps
  y "mantener píxeles" (se rasteriza a la resolución del arte y se escala con nearest; `mantener_pixeles: false`
  lo quita).
- **Prueba automática de calidad** (`calidad.py`, `GET /api/rig/{id}/calidad`): huesos dentro de la silueta y
  confianza de la IA; cada animación compatible se deforma en 10 tiempos y se mide el estiramiento de triángulos
  (p99), pliegues y cuánto del núcleo se mueve con una extremidad → semáforo **listo / revisa / no apto** y
  **amplitud segura por animación** (`rig.amplitud_segura`: el actor no pasa de ahí aunque se pida más, salvo
  `sin_limite`). Obrero: estiramiento p99 de 5-8× → 1,1-3×; núcleo arrastrado 1,3 % → ~1 % (mezcla en hombros).
  Fotos: aviso de permiso de la persona.
- **Sprites reales** (`sprites.py`): si el personaje trae hojas (idle, run, jump, hammer, throw…), el actor muestra
  esos cuadros en `correr, saltar, golpear_martillo, lanzar, respirar` en lugar de deformar (escala por el largo
  del torso detectado en cada cuadro, cadera y piso alineados; `usar_sprites: false` para deformar). El obrero ya
  los tiene.

## 13. Pruebas

- `python -m unittest videostudio.animacion.rig.tests.test_clips` → 18 pruebas: formato y límites de toda la
  biblioteca, validación, pistas y bucle, retarget (alias en inglés, espejo, cadenas de 4 y 12 huesos), paridad
  JS↔Python con Node, combinar con capa, mocap con poses sintéticas (normal y reflejado) y confianza baja, IA
  (respuesta validada y CLI falso), API completa, piezas (cobertura 100 %, sin triángulos fuera del alfa, el
  torso no se mueve con el brazo, relleno y capas, pixel art/foto) y calidad del obrero.
- Recorrido en navegador (Edge headless, puerto 8776 con copias; `studio_anims\capturas\recorrido\`): semáforo
  del obrero y de la foto, 3 predeterminadas en el obrero, una nueva por poses (4 keyframes: 0, 0,6, 1,2, 2 s,
  guardada), títere (17 keyframes), IA real (baile de faraón), video (celebrar, 90 cuadros), combinar, salir con
  cambios y la vista dentro de la app (se abre, guarda y al volver recarga). Sin errores de consola.
- Clip de muestra: `salidas/demo_animaciones_personaje.mp4` (10 s: caminar + saludo en capa, pose nueva, baile por
  IA; a la derecha correr y martillo con sprites reales, celebrar desde video y victoria; logo ondeando).

**Pendientes:** z dinámico por keyframe (brazo que pasa de detrás a delante), editor de curvas, restricción de
dirección de codo/rodilla en la IK, mocap con dos brazos cruzados sobre la cabeza, segmentación con un modelo
de "parsing" de personas para fotos con brazos totalmente pegados, el relleno detrás con IA generativa, y
la detección de pixel art cuando la hoja no está alineada a la rejilla.

## 14. Pose de reposo canónica (brazos abajo / A / T), fotos y grietas (30-sep, noche)

- **Reposo:** al crear o regenerar un rig se guarda `rig.reposo = {tipo: "abajo"|"A"|"T", modo, brazos: {hueso:
  grados desde la vertical}}` (abajo < 25°, A < 60°, T ≥ 60°). Los rigs viejos se migran AL CARGAR (Python y JS
  calculan tipo y vista al vuelo, sin reescribir el archivo). En el editor, pestaña Rig: **Pose de reposo:
  automática / brazos abajo / A / T** para corregirla a mano.
- **Retarget contra la pose canónica:** los clips expresan ángulos respecto a brazos y piernas colgando; si el rig
  está en A o en T, el runtime suma por hueso el desfase de reposo (`clips.correcciones` / `enlazar`), y DE FRENTE o
  con los brazos abiertos cada lado se refleja (`signos`): "adelante/arriba" abre hacia afuera en los dos lados. De
  frente, tronco y piernas se contienen (×0,3-0,5). Las procedurales (`params.anim`) se cambian por sus clips en esos
  rigs. Mocap e IA ya generan clips en la pose canónica. Los límites articulares se aplican sin la corrección.
- **Bug corregido:** los clips horneados traen el campo `procedural` (nombre de origen) y `rig2d` lo confundía con
  su marca interna de respaldo: idle, respirar, saludar, caminar, rebotar… se reproducían como procedurales.
- **Uniones que se estiran:** mezcla amplia en hombros/caderas (1,3 × grosor) y codos/rodillas (1,0 ×), manos, pies
  y cabeza como bloque; **traslape** de 2-3 px entre capas (doble cobertura: sin costura semitransparente); relleno
  detrás dentro de la envolvente de TODAS las piezas de atrás (tronco, cadera, piernas) + franja pegada; el núcleo
  no puede tener astillas (pixeles de manga fuera de su envolvente pasan a la extremidad); parches de cobertura por
  baldosa de 6 px con la pieza de sus píxeles (adiós "cuña roja"); margen transparente aunque la figura toque el
  borde de la foto (la cabeza ya no se corta).
- **Prueba de calidad:** además del estiramiento, **grietas en las uniones** (la articulación posada deja de estar
  cubierta → falla); el fondo real entre extremidades separadas no cuenta. `POST /api/rig/{id}/regenerar` rehace un
  rig viejo (respaldo `rig.v1.json`, `textura.v1.png`); el editor lo ofrece solo al abrir un personaje hecho con la
  versión anterior; la lista `/api/rig` trae `viejo: true`. Si la pose detectada es mala (brazos o piernas fuera de
  la silueta) el semáforo queda en rojo y el actor solo respira hasta corregirla (`forzar: true` para ignorarlo).
- **Pruebas:** `TestReposoCanonico` (tipo de reposo, mismo ángulo ±10° en saludar/celebrar/señalar/victoria con
  rigs abajo, A y T, reposo en T queda con brazos abajo y simétrico, ninguna mano cruza la cara en 27 clips × 3
  rigs, paridad JS↔Python en T). Mosaico 28 × 3: `studio_anims\capturas\reposo\mosaico28x3.png`. Fotos del usuario
  regeneradas: `gemini-generated-image-2-2` (playera roja) y `gemini-generated-image-3` (blusa naranja), antes y
  después en `studio_anims\roja\cmp_*.png`.


## 15. Que se vea vivo, pies, principios, interacciones, 2.5D y más animaciones (5-oct)

Módulos nuevos del runtime en `app/static/anim/rig/`: `vida.js`, `principios.js`, `pies.js` y `secundaria.js`.
Cambios en `nucleo.js` (pose con `z`, grupos de dibujo, `ik2`, contorno, pasadas), `clips.js` (pistas `.z`, `lento`,
`curva_mezcla`) y en el actor `actores/rig2d.js`. Todo sigue siendo función pura de `t`: el actor guarda memoria
interna y la física de resortes y el estado de los pies se recalculan a paso fijo de 60 Hz. Pruebas:
`python -m unittest videostudio.animacion.rig.tests.test_vida` (12) y los arneses `tests/vida_node.mjs` y
`tests/rig2d_node.mjs`.

**Orden del cálculo de la pose** (`poseEn`):
1. base (clips, procedurales, poses, `z`);
2. principios;
3. vida;
4. emoción (capa de cara);
5. giros falsos;
6. límites articulares;
7. resortes;
8. IK de usuario e interacciones;
9. pies (IK de piernas y cadera);
10. angostar la cabeza girada.

`poseBase(t, e)` y `poseEn(t, e, {sinPies, sinIK})` están exportadas.

### 15.1 Vida (B): `params.vida` (activa por defecto en humanoides)

Valores: `true | false | {intensidad=1, respiracion=1, idle=true, beat=0, intensidad_mirada=1,
periodo_respiracion=3.6, duracion_accion=3.4, acciones: [...], sutil}`. Atajos: `mirar` (objetivo) y `beat` (0-1).

- **Respiración visible:** el torso se ensancha y se alarga; hombros y cabeza acompañan.
- **Idle inteligente:** con el personaje QUIETO (lo mide `principios`), cada ~3,4 s hace una acción elegida por hash
  de la semilla (el id del actor):
  - `peso`: carga el peso en un pie (cadera de lado, la otra rodilla se afloja; con los pies plantados no se deslizan);
  - `mirar`, `mirar_arriba`, `cuello`, `hombros`;
  - `rascarse`: IK de la mano a la cabeza.

  En fotos y rigs de frente (`sutil`) no levanta los brazos.
- **Mirada:** el objetivo puede ser:
  - `mirar: [x, y]` (escena);
  - `{actor, punto|hueso}` (usa `escena.puntoDe`; contacto visual con `punto: "cabeza"`);
  - `"actor:id"`;
  - keyframes `[{t, x, y}]`.

  Gira la cabeza (y un 20 % el torso) dentro de ±28°. Si el objetivo queda detrás, gira poco y marca `giroCabeza`.
  `direccionMirada(t, e)` devuelve `[dx, dy]` para los ojos de la capa de cara.
- **Cabeza al beat:** asiente en cada beat de `escena.beats` o de `bpm`.
- El parpadeo lo hace la capa de cara (`anim/caras`).

### 15.2 Pies y suelo (D): `params.pies`, `suelo`, `sombra` y `polvo`

- **Pies plantados.** Un pie está apoyado si cumple las tres condiciones:
  - es el más bajo (tolerancia: 2 % del alto);
  - está cerca de su altura de reposo (menos del 9 %);
  - está casi quieto en el mundo (menos de 0,5 altos/s).

  Mientras está apoyado:
  - su suela queda FIJA en la escena donde se apoyó (aunque el actor avance por keyframes) y baja a su piso;
  - la pierna se resuelve con `ik2` (de perfil, la rodilla hacia adelante; de frente conserva la flexión);
  - el pie conserva su ángulo y la cadera baja si la pierna no alcanza.

  El pie entra y sale con suavidad. Si el cuerpo se aleja más de ~12 % del alto (deslizarse en idle), el pie se suelta.

  Para que no patine, mueve el actor a la velocidad de la zancada del clip (caminar: 0,69 × alto px/s).

  Opciones: `{plantar, tolerancia=0.02, max_altura=0.09, max_vel=0.5, max_bloqueo=1.2}`.
- **Terreno:** `suelo` acepta:
  - la y de la escena;
  - una polilínea `[[x, y], …]` (`{puntos, escalones: true}` para escalones);
  - `{actor: id, desfase}` (el techo de su caja).

  Cada pie se apoya en su altura y la cadera queda a la del pie más bajo.
- **Sombra de contacto** (`sombra: true | {opacidad=0.32, ancho=1, color}`): elipse suave bajo los pies que se achica
  y se aclara al despegar.
- **Polvo** (`polvo: true | {color, cantidad=12, pasos=false}`):
  - sale al aterrizar de un salto (aire ≥ 0,14 s con los dos pies arriba, a más del 4 % del alto);
  - con `pasos: true`, también en cada paso;
  - se dibuja en el mundo: se queda donde cayó.

### 15.3 Principios de animación (A): modificadores sobre CUALQUIER clip

Valores de `params.principios`:
- `true` / `"auto"` (por defecto en humanoides): anticipacion 0,35, seguimiento 0,35, squash 0,25, arcos 0,2,
  lento 0,2, micro 0,5 y exageracion 1;
- `false`;
- `{anticipacion, seguimiento, squash, arcos, lento, micro, exageracion}` (0-1).

`intensidad_principios` escala todo.

- **Anticipación y follow-through:** un filtro temporal mira 0,17 s al futuro y al pasado. Antes de un cambio, la pose
  va al lado contrario (agacharse antes de saltar, brazo atrás antes de lanzar); después se pasa y regresa.
- **Overlapping:** antebrazo, mano y cabeza llegan tarde (45 ms × profundidad × `seguimiento`).
- **Squash & stretch:** según la velocidad y la aceleración vertical de la raíz (con volumen constante) y en el torso.
- **Arcos** (la raíz sube al desplazarse) y **slow-in/out** (`lento`; solo en tramos que no son "curva").
- **Holds** con micro-movimientos (`micro`) y **exageración** alrededor del reposo canónico.
- **Personalidades** (`personalidad`):
  - `energico`, `timido`, `robotico` (8 fps, sin overlap), `relajado`, `caricatura`, `realista`;
  - `cansado`, `enojado`, `feliz`, `triste`;
  - o un objeto propio, que puede incluir `postura: {cabeza, torso, brazo…}` y `vida`.
- **Control por máscara:** `control: [{mascara: ["brazo_d+"], amplitud|intensidad, velocidad, desfase}]` aplica
  intensidad, velocidad y desfase solo en esos huesos. Globales: `velocidad`, `amplitud` y `exageracion`.

### 15.4 Interacciones (F): API para el motor de escenas

- **`ik2(R, pose, hueso, objetivo, {flexion, peso, mantener})`** (nucleo.js): IK cerrada de dos huesos.
  - `flexion`: `"auto"` | `"codo"` | `"rodilla"` | `±1` | un polo `[x, y]`.
  - En `params.ik`, con `cadena` 2 (defecto) se usa `ik2` con `flexion`. Con `"ccd"` o una cadena distinta de 2 se usa
    el CCD de antes.
- **`espacio`:**
  - `"local"`: px del actor sin espejo;
  - `"motor"`: ya convertido por el motor (igual que local);
  - `"escena"`: **corregido el 5-oct**. rig2d ya invierte el espejo y el motor puede dejar de compensarlo. Si lo sigue
    haciendo con `"motor"`, no pasa nada.
- **`punto(nombre, t, estado)`** → `[x, y]` LOCALES (contrato opcional del motor). Nombres:
  - `"mano_d"`, `"mano_d:inicio"`, `"<hueso>:centro"`, `"cabeza"`;
  - `"pies"` (entre las suelas);
  - alias: `mano`, `pie`, `pecho`.
- **`transformHueso(nombre, t, estado, punto="fin")`** → `{x, y, rot, escala}` locales. Sirve para pegar objetos a
  la mano heredando el giro (comportamiento `pegar` con `rot`).
- **Reacción con retraso dentro del rig:** una entrada de `animacion` con `reaccion: {actor, evento, retraso?,
  indice=0, despues, duracion}` empieza cuando el clip de OTRO rig2d dispara ese evento (p. ej. `golpe` de
  `golpear_martillo`), más un retraso natural de 0,1-0,3 s (hash del par).
  `eventosClip(datos, params, a, b)` lista los eventos de los clips de un actor en tiempo de escena (útil para
  `cuando` del motor).
- **Alinear las manos de dos personajes:** `ik: {hueso: "antebrazo_i", objetivo: {actor: "N", punto: "mano_d"}}` más
  el clip `dar_mano`. El motor lo resuelve con `punto`, sin la IK del otro, así que no hay ciclos.

### 15.5 Física secundaria (C) y transiciones (E)

- **Resortes** (`resortes`):
  - `true`: huesos llamados pelo, cola, capa, cable, colgante, herramienta, oreja, bufanda, seg_… o con `resorte` en
    el rig;
  - una lista: `["mano_d", "cola_1+"]`;
  - un objeto: `{huesos, rigidez=70, amortiguacion=8, gravedad=0, inercia=1}`.

  Viento: `viento: fuerza | {fuerza, direccion (°), rafagas=0.5}`.

  Actúan la inercia del giro del padre y del desplazamiento del actor, la gravedad y el viento. Se simula a 60 Hz
  desde `t_in` con puntos de control: el cuadro es el mismo hacia adelante o hacia atrás.
- **Transiciones:**
  - fundido con curva (`curva_mezcla`; en rig2d, por defecto `"suave"`);
  - **empate de fase** (`empatar`, por defecto true): el clip con bucle que entra arranca en la fase cuya pose más se
    parece a la del que sale.

### 15.6 Eje Z / 2.5D

- **Profundidad por pieza:**
  - pista `"<hueso>.z"` en clips: capas EXTRA hacia la cámara (+2 = delante del cuerpo, aunque sea el brazo de atrás);
  - `params.z: {hueso: n | [{t, z}]}` y `poses[].z`.

  El orden de dibujo se calcula por GRUPO (núcleo y cada extremidad) en cada cuadro: un brazo pasa por delante o por
  detrás a mitad de la animación (`cruzar_brazos`, `abrazar`, `taparse_cara`).
- **Giros falsos 3D** (número o `[{t, v}]`):
  - `giro_y`: el cuerpo se angosta alrededor del pivote;
  - `giro_cabeza`: la cabeza se angosta y el valor pasa a la capa de cara.

  La vida también los usa al mirar a un lado.
- **Distancia:**
  - `profundidad` (px o `[{t, z}]`) y `focal=1200` → escala `f/(f+z)`;
  - `horizonte` (y de escena): el personaje sube hacia el horizonte;
  - `parallax` (por defecto true) con la cámara de la escena.

  La sombra escala con todo.

### 15.7 Capas de cara (contrato con anim/caras) y contorno

- **`params.cara`** = los parámetros de `anim/caras/montaje.js` (`cara`, `visemas`, `hablar`, `emocion`, `emociones`,
  `mirada`, `parpadeo`…). rig2d hace tres cosas:
  1. al cargar, `cargarCara(params.cara, recursos, rig)`;
  2. antes de los límites, `cara.postura(R, pose, t)`;
  3. dibuja la cara ENTRE el núcleo (cabeza) y las piezas que van delante, así un brazo delante de la cara la tapa.
     Usa `cara.dibujar(ctx, t, e, {M, k, w, espejo, img, objetivo, mirada, giroCabeza, accion, pose, R})` con el ctx
     en el espacio local del actor antes del espejo.

  Sin cara, `emocion` y `emociones` aplican solo la postura (`caras/expresiones.js`). El actor `cara` con `sobre`
  sigue funcionando.
- **`contorno`**: `true | {color="#151515", grosor=2 (px de pantalla)}`. Outline por pieza, consistente al deformar;
  en pixel art con "mantener píxeles" el grosor es 1 píxel del arte.
- **`pivoteDefecto`** (nuevo): si la escena no trae `pivote`, el actor usa el ancla del rig (los pies).

### 15.8 Biblioteca ampliada: 35 animaciones nuevas (60 en total)

| Grupo | Animaciones |
|---|---|
| Gestos | `encogerse_hombros`, `pulgar_arriba`, `cruzar_brazos`, `manos_en_cintura`, `rascarse_cabeza`, `taparse_cara`, `llamar`, `senalar_arriba` |
| Emociones | `triste`, `enojado`, `sorprendido` (take), `asustado`, `nervioso`, `reir` |
| Bailes al beat | `baile_brazos_arriba`, `baile_robot`, `baile_lado` |
| Obra | `cargar_caja`, `palear`, `medir`, `clavar`, `serruchar` (además de `golpear_martillo`) |
| En pareja | `dar_mano`, `abrazar`, `chocar_cinco`, `entregar`, `recibir`, `recibir_golpe`, `empujar` (con eventos `contacto`, `entrega`, `impacto`…) |
| Estilos de caminar (procedurales horneados) | `caminar_cansado`, `caminar_feliz`, `caminar_sigiloso`, `caminar_triste`, `caminar_presumido`, `trotar` |

Convención: `brazo_i` es el brazo que hace el gesto (como en `senalar` y `saludar`); en una máscara usa `brazo_i+`.

Prueba automática de calidad: las 35 pasan `calidad.probar_clip` (estiramiento, pliegues y grietas) en el obrero y en
la foto en T.

### 15.9 Calidad visual (I) y fotos

- **"Fantasma" de la manga al bajar el brazo desde la pose T** (piezas.py). Había dos causas: la manga ancha quedaba
  como torso y el relleno pintaba tronco detrás de la manga. Con los brazos en A o en T, ahora:
  - todo lo que sale de la columna del tronco por arriba de la axila es del brazo (cada píxel va al hueso más cercano
    de su cadena);
  - el relleno no sale de la columna;
  - la mezcla del hombro solo se estira cerca del eje del hueso;
  - el núcleo solo cede a una extremidad lo que está pegado a ella. Así desaparece la astilla roja bajo el brazo al
    saludar.

  Se rehicieron las fotos del usuario `gemini-generated-image-2-2` y `-3` (respaldo `rig.v2.json` / `textura.v2.png`).
- **Gancho para relleno real detrás con IA:** `piezas.registrar_relleno_ia(fn)` o `DEVEYES_RELLENO_IA="mod:func"`.
  `fn(capa_rgba, hueco, contexto) → rgba`; si falla, se usa el relleno clásico.

### 15.10 Exportar el personaje

- CLI: `python -m videostudio.animacion.rig.exportar <rig.json> <animacion> salida.png|.webm|.mov|carpeta
  [--fps 12 --alto 256 --params '{"contorno": true}']`.
- API: `POST /api/rig/{id}/exportar {animacion, formato: hoja|webm|mov, fps, alto, dur, params}`.

Devuelve una hoja de sprites (PNG + JSON `de-hoja-sprites`) o un video con alfa, hechos con el mismo runtime.

**Pendientes:**
- editor de curvas y poses arrastrables en el editor principal;
- importar PSD o partes, y herramientas de malla (vértices, FFD);
- intercambio de partes (manos y bocas por keyframe) y plantillas de rig;
- H (dirección por IA);
- caminar hacia la cámara o alejarse en profundidad de forma automática, y z automático (sin pista);
- segmentación con un modelo de parsing para fotos con los brazos pegados: en la foto sintética con los brazos abajo,
  levantar el brazo todavía arrastra tela.
