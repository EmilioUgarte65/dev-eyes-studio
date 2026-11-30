# Pendientes por agente

Lista de pendientes del proyecto, por agente. Nadie los ejecuta hasta que el usuario lo pida.
Cada pendiente va con su fecha. Estado del proyecto: ver ESTADO-PAUSA.md.

## 1. Análisis por tipo de video
- (pendiente de retomar) Ver ESTADO-PAUSA.md.
- [30-sep] **Más tipos de video, "para cualquier tipo de cosa"**: además de los perfiles actuales, agregar perfiles y plantillas para **marketing** (anuncio, lanzamiento, promoción, testimonios, antes/después, CTA), **entretenimiento** (historias, sketches, compilaciones, reacciones), **educativos** (explicador con narrador, pasos numerados, subtítulos, capítulos, diagramas o textos clave, repaso o quiz al final) y **memes** (texto arriba/abajo estilo Impact, formato de reacción, zoom dramático, freeze frame, efectos de sonido de meme, cortes cómicos, captions tipo "cuando…"). Cada tipo define qué analizar de los videos y su plantilla de edición. Coordinar con el agente 9 para que la IA lo pregunte en la conversación.

- [30-sep, del reporte del análisis] **Pendientes de análisis**: [PARCIAL 5-oct: todo hecho salvo lo marcado; ver analisis-y-cerebro.md §8]
  - [HECHO 5-oct] En el perfil **entrevista**, un fondo liso se marca como "pantalla vacía EVITAR" y podría descartar un video completo: no aplicar esa regla cuando hay voz o una persona.
  - [PARCIAL: corrección local tras whisper, editable por perfil y proyecto (`/api/vocabulario`); falta que voz.subtitulos.transcribir acepte `prompt_inicial`/`hotwords` (agente de voces) y la pantalla en Ajustes] **Vocabulario propio** para la transcripción (hotwords o prompt inicial de whisper con nombres de la empresa y el producto: "la empresa" salió como "Grupo Moneda Nacional"), editable por perfil de usuario.
  - [PARCIAL: gestos con RTMPose, risa por transcripción + visual y objetos con CLIP hechos; falta risa por audio (YAMNet/PANNs) y detector con cajas] Gestos con pose, risas y objetos arbitrarios para las reglas automáticas.
  - [HECHO 5-oct, apagado por defecto; sin medir con IA real] Que Claude describa mosaicos de los tramos dudosos (opcional, con límite de tokens).
  - [HECHO 5-oct: opción DEVEYES_HWACCEL con respaldo; medido y queda en software por defecto porque a 1 cuadro/s fue más lento] Decodificación acelerada por hardware.
  - [HECHO 5-oct] Cursor y clics en tutoriales.
  - [HECHO 5-oct] Permitir proyectos solo con guion, sin archivos.

## 2. Animación de personajes (biblioteca, editor de huesos, bordes)
- (pendiente de retomar) Botón «Volver», abrir el editor de huesos dentro de la app y cuidar los bordes al deformar.
- [30-sep] [HECHO 5-oct: verificado con capturas en salidas/rig_w1; rig por piezas §12-14] **BUG VISTO (captura del usuario: obrero con la animación "saludar", velocidad 1.7, amplitud 0.55)**. Al levantar el brazo derecho hacia adelante:
  - el pecho y el emblema "M" del overol se estiran con el brazo, formando una "membrana" de tela azul del torso a la mano;
  - el guante se deshace en picos o astillas (triángulos alargados);
  - el brazo arrastra píxeles del cuerpo en lugar de moverse como pieza separada.

  Causas probables: pesos del brazo que invaden el torso, triángulos que cruzan de brazo a torso, falta de separación por capas y rotaciones sin límite. Arreglo esperado:
  - **Segmentar el personaje en partes** (brazos, antebrazos, manos, torso, cabeza, piernas) usando las articulaciones de la pose, y **separar la malla** en esas fronteras para que el brazo no arrastre al torso.
  - **Rellenar lo que queda "detrás"** cuando una parte se mueve (inpainting simple del torso bajo el brazo o una capa de relleno), para que no aparezcan huecos.
  - **Orden de capas (z)** por parte: el brazo delante o detrás del torso según la pose.
  - **Pesos rígidos por parte**: manos, guantes y cabeza se mueven como bloque, sin deformarse; la mezcla suave queda solo cerca de la articulación.
  - **Descartar o subdividir triángulos alargados** y limitar el estiramiento máximo por triángulo.
  - **Límites de rotación por articulación**, y que las animaciones predeterminadas (saludar, etc.) no los excedan aunque suban velocidad o amplitud.
  - **Prueba automática de calidad**: renderizar las animaciones en poses extremas y medir el estiramiento o área de triángulos y cuántos píxeles del torso se mueven con el brazo; debe pasar para el obrero y otros sprites.
  - Capturas de antes y después con esta misma pose.
- [30-sep] [HECHO 5-oct: verificado; brazo por delante con capas z dinámicas §15.6] **SEGUNDO CASO DEL MISMO BUG (captura: obrero con "saltar", velocidad 1.7, amplitud 0.55)**. Con los dos brazos hacia adelante cruzando el cuerpo:
  - el torso se rompe en jirones;
  - el cinturón y las bolsas de herramientas se fragmentan;
  - las manos se deshacen en astillas;
  - los brazos se mezclan con el pecho;
  - la cadera y las piernas se deforman con cortes.

  Además de lo anterior:
  - **Cuando un brazo pasa por delante del cuerpo**, el torso debe quedar intacto detrás: pieza separada, capa z correcta y relleno.
  - **Accesorios rígidos** (cinturón, bolsas, herramientas, lentes) sin deformarse: detectarlos o marcarlos en el editor como "pieza rígida".
  - **Las animaciones procedurales deben respetar el tipo de dibujo:** para un sprite de una sola capa, poses más contenidas por defecto. Si la pose pedida rompe la imagen, que la herramienta avise ("esta pose deforma demasiado la imagen") en lugar de mostrarla rota.
  - [HECHO 5-oct, salvo segmentar brazos totalmente pegados con un modelo de parsing] **TERCER CASO (captura: FOTO REAL de una persona de pie con los brazos pegados al cuerpo, animación "saludar", velocidad 1 y amplitud 1)**:
    - **Huesos mal colocados:** los brazos se pusieron horizontales desde los hombros, aunque en la foto van hacia abajo junto al torso. Además, el hueso del torso cruza la cara y la cabeza tiene huesos raros que salen hacia el pelo.
    - **Al animar,** se "jalan" tiras delgadas de píxeles del hombro, la camisa y el pelo hacia afuera, formando brazos falsos como listones, mientras los brazos reales se quedan quietos pegados al cuerpo.

    Arreglo esperado:
    - **Colocación de articulaciones en fotos:** usar la pose detectada con validación. Los huesos deben caer DENTRO de la silueta y sobre la extremidad real; si los brazos están pegados al cuerpo, detectarlo y separar el brazo del torso con segmentación por partes (SAM2/parsing de personas ligero, o el contorno más la pose).
    - **Validar la pose de reposo antes de animar:** si un hueso sale de la silueta o la confianza es baja, marcarlo en el editor y pedir al usuario que lo corrija (con arrastre guiado) en lugar de animar mal.
    - **Mostrar la calidad del rig** con un semáforo: "listo", "revisa brazos" o "no apto para esta animación".
    - **Fotos reales:** la deformación de malla se ve mal. Ofrecer modos alternativos:
      - "títere recortado": partes rígidas con giro en articulaciones, estilo cut-out;
      - movimientos sutiles: respirar, balanceo, parpadeo, parallax;
      - a futuro, un proveedor de video generativo para animar fotos de forma realista.
    - **Detectar si la imagen es foto o dibujo** y elegir el modo por defecto según eso.
    - **Personas reales:** avisar que se necesita el permiso de la persona para animar su imagen.
  - [HECHO 5-oct: correr_frente/trotar de frente] **CUARTO CASO (captura: la misma foto con "correr", amplitud 0.9)**: el cuerpo sigue de frente mientras las piernas "corren" de lado, con una pierna estirada como tubo y los brazos doblados en ángulos imposibles. Con una sola imagen de frente NO se puede correr de lado deformando.
  - [HECHO 5-oct: verificado; además se arregló el «fantasma» de la manga al bajar los brazos desde la T y la astilla al saludar, §15.9] **QUINTO CASO (captura: la foto real con "caminar", amplitud 0.9, brazos en cruz)**: "está todo cortado".
    - **Bordes serruchados:** muescas negras triangulares a lo largo de brazos, mangas y costados de la camisa.
    - **Recortes:** codos y hombros con cortes; las manos adelgazadas; las piernas se cruzan al "caminar" de frente y los pies desaparecen.
    - **Causa probable:** una malla que no cubre el contorno o triángulos descartados en el borde, más una animación de caminar pensada para vista lateral aplicada a una vista frontal.
    - **Arreglo:** cobertura total del contorno (ya pedido en "bordes"), caminar o correr según la orientación detectada (de frente: balanceo y paso en el sitio sin cruzar las piernas; de lado: ciclo completo) y la prueba automática de calidad de bordes.
- [30-sep] **DETALLE DEL FALLO (captura)**: en el diálogo «Animación con IA» se escribió "haz que haga un baile de faraón", con duración de 5 s, y al pulsar Generar salió **"Error: Method Not Allowed"** (HTTP 405).

  Diagnóstico rápido: el endpoint `POST /ia` sí existe en `videostudio\animacion\rig\api_anim.py:108`, un archivo nuevo del agente que se detuvo a medias. Lo más probable:
  - el router de `api_anim.py` no quedó registrado en `app\server.py`, o
  - la app corriendo es anterior a ese archivo (falta reiniciar),

  y la petición cae en otra ruta de `/api/rig/...` que solo acepta GET.

  Arreglo: registrar el router, reiniciar la app, probar este mismo pedido ("baile de faraón", 5 s) y convertir los errores HTTP en mensajes claros en español ("La función de animación con IA no está disponible todavía; reinicia la app" o el motivo real).
- [30-sep] **FALLAS AL QUERER ANIMAR CON IA** (reporte del usuario, todavía sin detalle). Al retomar:
  - pedir o reproducir el caso exacto (qué se escribió, en qué pantalla y qué error o resultado salió);
  - revisar el log de llamadas (%LOCALAPPDATA%\DevEyesStudio\logs\claude_uso.jsonl) y la consola del navegador.

  Ojo: el agente de la biblioteca de animaciones se detuvo A MEDIAS al pausar (incluía "crear animación con IA por texto" y "desde video"), así que la función puede estar incompleta o rota. Primero verificar su estado, terminarla y dar errores claros en español ("no pude generar la animación porque…") en lugar de fallos silenciosos.
- [30-sep] [PARCIAL 5-oct: IK de dos huesos con codo/rodilla, límites, resortes con viento, respirar automático, exportar hoja de sprites o video con alfa (§15.10), gancho de lip-sync (caras); faltan PSD/partes, herramientas de malla, path constraints, intercambio de partes, títere con cámara, editor de curvas y plantillas de rig] **POTENCIAR MUCHO EL EDITOR DE ANIMACIÓN 2D** (petición del usuario: "se puede potenciar mucho este editor"). Llevarlo al nivel de herramientas profesionales de animación 2D por huesos (referentes: Spine, Live2D, Moho, Adobe Character Animator, DragonBones):
  - **Personajes por capas:** importar PSD o PNG por partes (cabeza, torso, brazos, manos, ojos, boca) además de una sola imagen. Si viene una sola imagen, la IA la separa en partes y rellena lo oculto.
  - **Herramientas de malla:** editar vértices, agregar o quitar puntos del contorno, densidad por zona y deformación libre (FFD o warp).
  - **Restricciones:** IK de dos huesos con dirección de codo o rodilla, límites de giro, "path constraints" y huesos que siguen a otros.
  - **Movimiento secundario automático:** física de resortes en pelo, ropa, colas y accesorios (spring bones, jiggle), además de respirar y parpadear automáticos.
  - **Intercambio de partes:** manos, bocas y ojos (sprite swap o draw order por keyframe), con **lip-sync automático** desde la pista de voz (visemas) y expresiones (feliz, enojado, sorprendido).
  - **Títere en vivo con cámara web:** seguimiento de cara y cuerpo para animar al personaje en tiempo real, estilo Character Animator, y grabarlo como clip.
  - **Editor de curvas** (graph editor) para los keyframes, onion skin, línea de tiempo por hueso, capas de animación y mezcla.
  - **Plantillas de rig** (humanoide frontal, humanoide lateral, cuadrúpedo, objeto, bandera o cola) y auto-rig por plantilla.
  - **Vista previa a tamaño final**, con la escena y el fondo del video, y exportación del personaje animado como sprite sheet, video con alfa o formato Spine/JSON.
  - **Calidad garantizada:** prueba automática de bordes, estiramiento y cortes en todas las animaciones predeterminadas antes de ofrecerlas.
- [1-oct] **BOCA PARA LOS PERSONAJES** [PARCIAL 5-oct: hecho en 2D (detección con MediaPipe o heurística de pixel art + ajuste manual, visemas pixel/ilustrada/foto con deformación de la boca real, lip-sync desde voz/TTS (whisper + energía) y desde blips, 8 expresiones, keyframes `visemas`; actor `cara` y `agregar_caras`). Falta: 3D, el gancho en rig2d.js (agente de rig), los controles del inspector (editor) y montar /api/caras en server.py; ver docs/caras.md]: opción de ponerle boca a cualquier personaje animado (2D, y 3D si aplica):
  - detectar la boca en la foto o dibujo (landmarks de cara) o colocarla a mano;
  - juego de bocas (visemas: cerrada, A, E, O, U, M/B/P, F/V, sonrisa) en el estilo del personaje (pixel art para Leo y Nico, ilustrada o deformación de la boca real en fotos);
  - **sincronización automática de labios** con la voz (pista de voz o TTS) y con los blips de los globos;
  - expresiones (feliz, triste, enojado, sorprendido) que se combinan con la boca;
  - control manual por keyframes.
- [1-oct] [PARCIAL 5-oct: +35 (gestos, emociones, bailes, obra, pareja, 6 estilos de caminar) con GIF, etiquetas y prueba de calidad; faltan deportes y entradas/salidas] **MÁS ANIMACIONES PARA LOS PERSONAJES 2D**: ampliar mucho la biblioteca (gestos, emociones, deportes, bailes, trabajo de obra: cargar, martillar, palear, medir; interacciones en pareja; entradas y salidas; ciclos de caminar y correr con estilos: cansado, feliz, sigiloso), con vista previa y por categorías.
- [1-oct] [PARCIAL 5-oct: intensidad/velocidad/desfase por máscara, mezcla con curva y empate de fase, personalidades (§15.3); faltan editor de curvas, poses arrastrables, recortar/encadenar en la línea de tiempo principal y deshacer] **MEJOR CONTROL DE LAS ANIMACIONES 2D**:
  - intensidad, velocidad y amplitud por animación y por parte del cuerpo (máscara de huesos);
  - mezcla entre animaciones con curva;
  - recortar, encadenar y repetir dentro de la línea de tiempo del editor principal (no solo en el editor de huesos);
  - editor de curvas por hueso;
  - poses clave arrastrables en el visor del editor principal;
  - deshacer por paso;
  - presets de "personalidad" (enérgico, tímido, robótico).
- [1-oct] [HECHO 5-oct: z por pieza en clips y keyframes, giros falsos, escala por distancia, parallax y sombra (§15.6); falta z automático sin pista] **EJE Z EN LAS ANIMACIONES 2D (2.5D)**:
  - profundidad por pieza (cabeza, brazos, torso y piernas en capas con z), para que un brazo pase por delante o por detrás del cuerpo a mitad de la animación;
  - giros falsos 3D (rotación en Y con perspectiva o deformación de malla para girar a 3/4 o voltear la cabeza);
  - escalar con la distancia al acercarse o alejarse de la cámara;
  - parallax con la cámara de la escena;
  - movimientos en profundidad (caminar hacia la cámara o alejarse) con sombra en el suelo.
- [1-oct] **CONVERTIR UNA FOTO 2D EN UN MODELO 3D**: a partir de una foto de frente, generar un modelo 3D "inventando" lo que no se ve (espalda, lados) desde lo que hay enfrente, **exceptuando la cabeza y los pies**. Interpretación a confirmar con el usuario: el cuerpo se reconstruye en 3D y la cabeza y los pies se tratan aparte (se conservan de la foto o se modelan con más cuidado), para no deformar la cara ni los pies.
  - Luego auto-rig 3D humanoide para usar animaciones 3D, y que se pueda usar en escenas junto a personajes 2D y 3D.
  - Investigar modelos de imagen→3D con licencia comercial y si caben en la RTX 3050 de 4 GB (p.ej. TripoSR, TRELLIS, InstantMesh, Stable Fast 3D, Hunyuan3D; verificar licencias y VRAM) o servicios por API de pago (Meshy, Tripo) como opción.
  - Personas reales: pedir permiso.
- [1-oct] [PARCIAL 5-oct: B, D, A, C, E hechos; F como API (ik2, punto, transformHueso, reacción con retraso); I: fantasma, outline, pixel art y gancho de relleno IA (§15); G.1 vía caras; faltan H, J, K, L, M] **CALIDAD DE ANIMACIONES E INTERACCIONES 2D** (bloques A a M):
  - **A. Principios de animación (Disney) automáticos:**
    1. anticipación antes de cada acción (agacharse antes de saltar, echar el brazo atrás antes de lanzar);
    2. follow-through y overlapping (pelo, ropa, herramientas y brazos que llegan después);
    3. squash & stretch controlado por pieza;
    4. arcos naturales en las trayectorias (no líneas rectas);
    5. slow-in/slow-out por defecto;
    6. "holds" y micro-movimientos para que nunca quede congelado;
    7. exageración ajustable (de realista a caricatura).
  - **B. Que se vea vivo:**
    1. idle "inteligente" con variaciones aleatorias deterministas (respirar, mover el peso de un pie al otro, mirar alrededor, rascarse);
    2. parpadeo automático; [HECHO 5-oct: determinista por semilla, en el actor `cara`; docs/caras.md]
    3. mirada que sigue al otro personaje o al punto de interés;
    4. cabeza que reacciona a la música (asentir al beat);
    5. respiración visible en el torso.
  - **C. Física secundaria:** resortes en pelo, ropa, capa, cola, cables, herramientas colgantes y cinturón (spring bones, jiggle), viento global, gravedad en accesorios y caída de cosas sueltas.
  - **D. Contacto con el suelo:**
    1. pies plantados sin deslizarse (foot locking con IK);
    2. ajuste al terreno (escaleras, plataformas o rampas del juego);
    3. sombras de contacto suaves que se achican al saltar;
    4. polvo al aterrizar o correr.
  - **E. Transiciones entre animaciones:** blend automático con curvas, poses puente, "motion matching" sencillo (elegir la animación que mejor empata con la pose actual) y sin saltos al cambiar de clip.
  - **F. Interacciones de calidad:**
    1. alinear manos y objetos con IK (dar la mano, pasar un objeto, abrazar);
    2. sincronizar el timing de los dos personajes (acción → reacción con retraso natural de 0.1-0.3 s);
    3. distancia personal y orientación automáticas (se colocan frente a frente a la distancia correcta);
    4. contacto visual;
    5. reacciones en cadena (golpe → retroceso → caída → levantarse);
    6. "beats de comedia" (pausa, doble toma o "take" sorprendido).
  - **G. Actuación y emociones:**
    1. capas de emoción que modifican cualquier animación (caminar triste o caminar feliz: postura, velocidad, altura de hombros); [PARCIAL 5-oct: API lista (capaEmocion/posturaEn/aplicarPostura en anim/caras/expresiones.js) y postura por `poses` en el adaptador; falta que rig2d la aplique y use velocidad/amplitud en sus clips]
    2. expresiones faciales con boca, ojos y cejas; [HECHO 5-oct: feliz, triste, enojado, sorprendido, asustado, enamorado, pensativo]
    3. intensidad emocional por escena; [HECHO 5-oct: `intensidad` por tramo de emoción]
    4. "personalidad" del personaje que la IA respeta en todas sus animaciones.
  - **H. Dirección por IA:** describir la escena ("M entra nervioso, duda, y le da la carta a N") y que la IA componga la actuación completa con timing, miradas, pausas y reacciones; revisión automática de la animación (detectar deslizamientos de pies, poses rotas o tiempos muertos) y sugerencias de mejora.
  - **I. Calidad visual del rig:**
    1. piezas en capas con relleno real detrás (inpainting con IA para lo oculto);
    2. sin fantasmas ni estelas;
    3. pixel art perfecto (rotación con "mantener píxeles");
    4. contorno o outline consistente al deformar;
    5. iluminación y sombra 2D que siguen al personaje (rim light, sombra proyectada según la luz de la escena).
  - **J. Cámara y puesta en escena:** encuadres automáticos de diálogo (plano, contraplano, plano general), zoom a la reacción, cámara que anticipa el movimiento, reglas de los tercios y "línea de 180°" para que no se confundan las direcciones.
  - **K. Sonido sincronizado:** pasos según la superficie, foley automático por acción (agarrar, golpear, aterrizar), blips y voz con lip-sync, y música que acentúa acciones.
  - **L. Rendimiento y fiabilidad:** vista previa fluida a 30-60 fps aunque haya muchos personajes, caché de poses y prueba automática de calidad en cada animación (pies, huecos, estiramiento, cruces raros) antes de mostrarla.
  - **M. Herramientas para el usuario:** grabar la actuación con la cámara web (mocap facial y corporal), "títere" con teclado o gamepad, biblioteca compartida de la empresa, y "copiar la actuación de un personaje a otro".
  - **Orden sugerido (por impacto visible):** B (que se vea vivo) → D (pies y suelo) → A (principios) → F (interacciones) → H (IA como directora). Después: G, C, E, I, J, K, L y M. 
- [30-sep] **GENERAR IMÁGENES NUEVAS DEL PERSONAJE O PERSONA EN OTRAS POSES Y ÁNGULOS** (p.ej. "él corriendo de lado"). A partir de 1 o varias fotos o dibujos, generar con IA:
  - **Vistas nuevas** (perfil, 3/4, espalda) y **poses nuevas**, manteniendo la identidad (cara, ropa, logos) y el estilo (foto, o pixel art para Leo y Nico).
  - **Hojas de sprites completas** de acciones (ciclo de correr o caminar de lado en 6-8 cuadros, saltar, saludar), con fondo transparente, alineadas y del mismo tamaño, para reproducirlas como sprite en lugar de deformar.
  - **Control por pose:** dibujar o elegir la pose con el esqueleto del editor de huesos (o tomarla de un video con el mocap que ya existe) y generar la imagen en esa pose (tipo ControlNet OpenPose).
  - **Opciones de motor**, a investigar con licencias y la VRAM de 4 GB: local (Stable Diffusion 1.5 o SDXL con ControlNet OpenPose y referencia de identidad tipo IP-Adapter; verificar si cabe en 4 GB o si va lento en CPU) o proveedores por API (modelos de imagen con edición por referencia, Higgsfield u otros), como opción de pago configurable en Ajustes.
  - **Flujo en la app:** en el panel «Animar» → "Generar poses o vistas…" → elegir acción y ángulo → previsualizar variantes → aceptar → queda como hoja de sprites del personaje en la biblioteca.
  - **Personas reales:** confirmar el permiso de la persona y marcar el contenido generado.
  - Coordinar con "Otros pendientes: proveedor de video generativo" para animaciones realistas completas.
- [HECHO (sprites.py, §12); verificado 5-oct] **ESTRATEGIA RECOMENDADA PARA PERSONAJES CON SPRITES:** si el personaje ya tiene cuadros de animación dibujados (hojas de sprites del juego: idle, run, jump, throw, hammer…, como las de M_sprites_transparentes.zip), usar esos cuadros reales para esas acciones en lugar de deformar un solo dibujo. Los huesos quedan para movimientos que no existen como sprite o para retoques suaves (respirar, balanceo, mirar), y se puede combinar: el sprite real más huesos solo en partes sueltas.

- [5-oct] **PERFILES DE PERSONAJE (creación y biblioteca de personajes)**: un "personaje" es una ficha reutilizable en todos los proyectos (por perfil de usuario y opcionalmente de empresa) que reúne:
  - nombre y descripción, personalidad y forma de hablar (que la IA respeta);
  - imágenes de referencia (frente, lado, espalda);
  - rig 2D con sus sprites y animaciones;
  - modelo 3D si existe;
  - boca y expresiones;
  - voz (TTS o voz propia con permiso) con su timbre de blips;
  - colores y estilo, frases típicas;
  - poses o vistas generadas.

  **Crear personaje:**
  - desde una imagen o foto;
  - desde una descripción ("obrera joven con casco amarillo, estilo pixel art del juego"), donde la IA genera las vistas y poses (ver "Generar imágenes del personaje" y "foto a 3D");
  - desde un video de referencia.

  Con un personaje se puede hacer TODO lo demás: animaciones, escenas, interacciones, globos y voz, lip-sync, eje Z o 3D, y que la IA lo use por su nombre en cualquier proyecto. Pantalla "Personajes" con galería, edición de la ficha y "usar en este proyecto".
- [5-oct] **VIDEOS CON VIDEO DE REFERENCIA (transferencia de movimiento)**: tomar un video de referencia (una persona bailando, actuando o hablando) y hacer que un personaje (2D, 3D o foto animada) haga exactamente lo mismo:
  - cuerpo: mocap con la pose, que ya existe para rigs 2D: extender a 3D y a fotos;
  - cara y expresiones: seguimiento facial con landmarks → boca, ojos y cejas del personaje;
  - sincronizar con el audio del video de referencia.

  También "rehacer este video con mi personaje": recrear el encuadre, el ritmo y los movimientos de un video de referencia con los personajes y fondos del usuario. Investigar modelos de animación de retratos y transferencia de movimiento que corran local en 4 GB y con licencia comercial (verificar cada licencia: varios proyectos populares usan modelos de detección facial solo para uso no comercial), o proveedores por API de pago como opción.
- [5-oct] **"DEEP FAKE" / REEMPLAZO DE CARA O CUERPO (solo con consentimiento)**: poner la cara o el cuerpo de una persona en otro video (face swap o reenactment), p.ej. que un empleado aparezca en un comercial sin grabarlo de nuevo, o que un personaje del juego tome el lugar de una persona en un video. Es una función de doble uso: implementarla SOLO con salvaguardas obligatorias:
  - consentimiento registrado de cada persona real cuya cara o voz se use (archivo de autorización firmado o casilla con nombre, fecha y alcance, guardado en el proyecto), sin el cual la función no se activa;
  - prohibido usar figuras públicas o personas que no son del equipo o la empresa, y prohibido el contenido sexual, difamatorio o engañoso;
  - marca de agua visible "Contenido generado o alterado con IA" en la exportación (por defecto activada y que solo un administrador de la empresa puede desactivar para usos internos), más metadatos de procedencia (C2PA o etiqueta en los metadatos);
  - registro de auditoría de quién lo generó y con qué fuentes.

  Investigar opciones con licencia comercial (muchos modelos de face swap populares, como los basados en InsightFace, son solo para uso no comercial: verificarlo) o proveedores por API con sus términos.

## 3. Escenas compuestas por la IA (globos, blips, sonidos 8-bit) y firmas
- [HECHO 5-oct] (pendiente de retomar) Ver ESTADO-PAUSA.md. Retomado: compositor.py revisado y terminado (personajes 3D en escenas mezclados con 2D, fondos creados por IA en código con biblioteca por perfil y variantes, gancho para fondos como imagen). Ver docs/escenas-ia.md §8.2 y docs/fondos-ia.md.
- [HECHO 30-sep, revisado 5-oct: firma_estilo.py + actor firma con pruebas; los controles del panel de firma son del agente del editor] [30-sep] **Firma descrita por el usuario**: al crear una firma animada, poder decir cómo es la firma y cómo debe animarse, en texto libre o con opciones. Por ejemplo: "firma rápida y elegante con rúbrica al final", "trazo lento como pluma fuente", "tinta dorada", "subrayado al terminar", "primero el nombre y luego el apellido", "que brille la punta". Se aplica a velocidad y ritmo del trazo, orden de trazos, grosor y presión, tipo de pluma o tinta, color, rúbrica o subrayado, efectos finales (brillo, sello) y sonido de pluma opcional. La IA lo interpreta desde el chat y también hay controles en el panel de firma. Aplica a firmas desde imagen, texto o SVG (animacion\firma.py y el actor firma).

- [HECHO 5-oct: los 16 estilos ya estaban; faltaba la mano o lápiz visible del pizarrón (actor firma, params.mano) y ya está] [30-sep] **ANIMAR LA APARICIÓN DE IMÁGENES, COMO LA FIRMA, PERO DE MUCHAS MANERAS**: así como la firma se "dibuja" trazo a trazo, cualquier imagen (logo, dibujo, foto, ilustración o diagrama) debe poder APARECER animada con estilos distintos:
  - **Dibujo a mano estilo pizarra (whiteboard):** primero se traza el contorno, luego se rellena el color, con una mano o lápiz opcional que dibuja.
  - **Boceto que se colorea:** líneas de lápiz y luego se pinta.
  - **Pincelada o brocha** que va revelando la imagen.
  - **Tinta** que se expande o mancha.
  - **Acuarela** que se esparce.
  - **Aparición pixel a pixel o por bloques 8-bit** (le va al juego).
  - **Rompecabezas** que se arma.
  - **Partículas** que se juntan y forman la imagen.
  - **Barrido con máscara** (formas, diagonal, circular).
  - **Escaneo o líneas de impresora.**
  - **Holograma o glitch** que se estabiliza.
  - **Recorte de papel** que se pega.
  - **Sello** que golpea.
  - **Construcción por capas** (fondo, luego objetos, luego detalles).

  Cada estilo con parámetros (duración, dirección, orden, color de trazo, sonido opcional de lápiz, brocha o sello) y descripción en lenguaje natural igual que la firma ("que se dibuje como en pizarrón y luego se coloree"). Reutilizar la vectorización y el esqueletizado de firma.py para extraer los trazos del contorno.

- [HECHO 5-oct: escena.reescalar automático en spec_overlay, guiones recompuestos al formato, globos con area_segura y letra que cabe; docs/escenas-ia.md §8.2] [30-sep, del reporte de formatos] **Escenas y globos en otros formatos**: las escenas animadas están en px de 1920x1080 y "Crear versión para…" no las reescala (solo avisa). Hacer escenas independientes de la resolución (coordenadas relativas o reescalado al cambiar de formato) y que los globos respeten el área segura con engine.formatos.area_segura(W,H,plataforma) y ajustar(...).

- [HECHO 5-oct, PARCIAL: el panel "Interacciones" del editor y sus marcadores los monta el agente del editor (contrato en docs/interacciones.md §3); los puntos de los modelos 3D son fijos en su recuadro; rig2d debería exportar punto() y considerar el espejo en su IK] [1-oct] **QUE LAS ANIMACIONES INTERACTÚEN ENTRE SÍ**: los actores de una escena (personajes 2D y 3D, objetos, logos, partículas, textos y globos) reaccionan unos a otros, no solo en paralelo:
  - **Contacto y física entre actores:** chocan, se empujan, uno patea o lanza un objeto y el otro lo atrapa; un personaje se sube a una plataforma o carga algo (el objeto queda "pegado" a la mano con parenting a un hueso).
  - **Reacciones por eventos:** "cuando M toca a N, N salta"; "cuando la moneda cae al suelo, explotan partículas y suena *ding*"; "cuando el logo aterriza, la cámara tiembla"; "si M saluda, N responde con otro saludo". Disparadores: colisión, proximidad, fin de una animación, una frase de un globo, un beat o un tiempo. Acciones: animación, movimiento, sonido, partículas, cámara o globo.
  - **Miradas y seguimiento:** que un personaje mire o gire hacia otro, que lo siga, que lo persiga o que huya.
  - **Interacciones prediseñadas:** abrazo, chocar las manos, apretón de manos, pasar un objeto, empujón, persecución, baile en pareja (sincronizando los dos clips y alineando las manos con IK).
  - **Para la IA:** que pueda describirlas en el guion en lenguaje alto ("M le pasa la moneda a N y N celebra") y que el compositor las traduzca a reglas, IK y keyframes editables.
  - **Determinismo:** todo reproducible por t, igual en vista previa y render (la física ya es determinista con planck.js).
  - **En el editor:** un panel de "Interacciones" por escena (lista de reglas "cuando… entonces…", editable) y marcadores en la línea de tiempo donde ocurren.

  Coordinar con el agente 2 (IK, parenting a huesos y clips) y con el runtime de animación (comportamientos y disparadores ya existen: ampliarlos a eventos entre actores).

## 4. Formatos profesionales (texto que cabe, zonas seguras, 9:16)
- (pendiente de retomar) Ver ESTADO-PAUSA.md.

## 5. Voces (TTS, diseño y clonación de voces)
- [PARCIAL: lo local y gratuito HECHO 5-oct (ver docs/voces.md); faltan las respuestas del usuario] Ya funciona:
  - TTS local Kokoro (Apache-2.0) y Piper es_MX (GPL-3, uso interno), con tiempos por palabra y visemas, caché y descarga
    con progreso;
  - voces del perfil (narrador del estudio, Leo y Nico), 14 efectos con cadenas guardables y diseño de voces por descripción;
  - clonación solo con consentimiento registrado, más marca de procedencia y auditoría;
  - integración con la pista de voz del plan y subtítulos, el panel `voces_panel.js` y el demo `salidas/demo_voces_w1.mp4`.

  Falta: ¿ElevenLabs de pago? (adaptador listo, desactivado sin clave) y ¿clonar una voz real? Si la respuesta es sí,
  instalar Chatterbox en un venv aparte (no cabe en 4 GB de VRAM, va por CPU). Otros agentes: el editor debe montar el
  panel y soltar `voz_tts` en la pista de voz; exportar debe poner la etiqueta visible "voz IA".
- [5-oct, del reporte del chat] Que voz.subtitulos.transcribir acepte prompt_inicial y hotwords (el vocabulario propio ya se los pasa si la firma los trae).

## 6. Ejecutable (.exe) e instalación en otras PCs
- (sin empezar)
- [5-oct, del reporte del chat] En el asistente de Ajustes y del primer arranque, instalar e iniciar sesión en **Codex CLI (ChatGPT)** además de Claude Code: brain.proveedores expone estado() con "ayuda" y "login". En Windows, Codex debe correr con `windows.sandbox="unelevated"` (con "elevated" escribió fuera de la carpeta del proyecto en la prueba). Sin `-m` usa el modelo de la cuenta de ChatGPT.
- [5-oct, del reporte de voces] Licencia: **Piper es GPL-3**. Si el ejecutable se reparte fuera de la empresa, cumplir la GPL o quitar Piper (Kokoro, Apache-2.0, queda como motor por defecto).
- [30-sep] **Programa instalable para Windows y Mac**: empaquetar Dev-eyes Studio como aplicación de escritorio, no un .bat con navegador. Windows: instalador .exe o .msi con acceso directo e ícono. Mac: .app en un .dmg, para Apple Silicon e Intel; considerar firma y notarización de Apple para que no la bloquee Gatekeeper. Ventana propia (p.ej. pywebview, Tauri o Electron con el backend Python empaquetado con PyInstaller o similar), que incluya o descargue ffmpeg y las dependencias por plataforma, y que las partes pesadas (torch/CUDA, modelos de IA) se descarguen al primer uso según el equipo (CUDA en Windows con NVIDIA, CPU o Metal/MPS en Mac). Actualizaciones automáticas. Revisar lo que hoy es solo de Windows: diálogo nativo de archivos, NVENC (en Mac: VideoToolbox), rutas, DPAPI para el token (en Mac: Llavero) y tipografías del sistema.
- [30-sep] **Asistente de primer arranque para conectar la IA**: al abrir el programa por primera vez, un asistente paso a paso que ayuda a descargar, instalar e iniciar sesión en **Claude Code CLI o en el CLI de ChatGPT** (el que el usuario elija, o ambos), en Windows y en Mac, con los métodos oficiales de cada plataforma. Que detecte si ya están instalados, pruebe la conexión y deje elegir cuál usar. Reutilizar lo que ya existe en Ajustes > Claude Code y extenderlo a ChatGPT (ver agente 9).
- [30-sep] **Detectar la IA en CADA arranque y enseñar a configurarla**: al abrir el programa, no solo la primera vez, comprobar si hay una IA instalada y con sesión válida (Claude Code o ChatGPT CLI; sesión vencida, CLI desinstalado o sin internet). Si no la hay, mostrar una guía que ENSEÑE en lenguaje sencillo, para personas no técnicas:
  - qué es y para qué la usa la app;
  - qué cuenta o plan necesita cada opción;
  - pasos numerados con capturas o animaciones cortas;
  - un botón "Hazlo por mí" que instala;
  - el inicio de sesión guiado;
  - una prueba final con mensaje de éxito.
  Que se pueda saltar y usar la app sin IA (edición manual), con un aviso discreto y persistente "IA sin configurar → Configurar". Si la sesión vence, avisar y llevar directo al paso de iniciar sesión. Coordinar con el agente 7 para el diseño de la guía.

## 7. Editor e interfaz (UX/UI)
- [30-sep] [PARCIAL: hecho 5-oct (docs/perfiles.md); falta el proveedor ChatGPT (se guarda por perfil, pero todo usa Claude) y que el chat anote el perfil en claude_uso.jsonl] **PERFILES DE USUARIO** (siguiente tanda): el programa permite crear varios perfiles (como en Netflix o en Chrome), y **cada perfil tiene sus propios proyectos**. Cada perfil tiene además:
  - su propio estilo (`estilo.json`);
  - sus plugins personales, favoritos y recientes;
  - su configuración de IA (Claude o ChatGPT, modelo, cuenta o sesión propia);
  - su carpeta de proyectos, preferencias, espacio de trabajo e historial de uso de tokens.

  Pantalla de selección de perfil al abrir (con avatar, nombre y color), crear, editar, borrar (con confirmación y opción de conservar los proyectos), cambiar de perfil desde el menú y PIN opcional. Los plugins y la biblioteca de EMPRESA se comparten entre perfiles. Migrar lo actual a un perfil "Principal". Estructura sugerida: %APPDATA%\DevEyesStudio\perfiles\<id>\{config.json, estilo.json, plugins\} y la carpeta de proyectos por perfil (configurable). Función central perfil_actual() que usen config, estilo, plugins, pipeline y chat.
- [30-sep] **MENOS DESORDEN, SUBMENÚS DESPLEGABLES**: "de momento se ve muy, muy sucio". Reorganizar los paneles (sobre todo **Animar**, y también Efectos, Transiciones, Texto y el inspector) con **categorías plegables** y submenús:
  - Animar › Firmas y apariciones · Personajes · Presets de escena · Partículas · 3D;
  - Efectos › Cámara · Glitch y estilo · Color · Distorsión.
  
  Solo una categoría abierta a la vez (acordeón), buscador arriba, favoritos y recientes, miniaturas más pequeñas y uniformes, y "Ver más" en lugar de mostrar todo. Menos texto visible, ayuda en tooltips. Revisar con el skill ui-ux-pro-max y con capturas de antes y después a 1366x768.

- [1-oct] **MEJORAS GENERALES DEL EDITOR (bloques A a L)**:
  - **A. Edición más rápida:**
    1. edición por texto estilo Descript (borrar palabras de la transcripción corta el video); [HECHO 5-oct]
    2. quitar silencios y muletillas de un clic; [HECHO 5-oct]
    3. detección de escenas al importar (cortar en cada cambio); [HECHO 5-oct: clic derecho «Cortar en cada cambio de escena» con los cortes del análisis o ffmpeg; no corta solo al importar]
    4. "relleno inteligente" para huecos de la línea de tiempo;
    5. cortes al beat automáticos sobre una selección; [HECHO 5-oct]
    6. multicámara (sincronizar varias tomas por audio y cambiar de ángulo en vivo); [HECHO 5-oct]
    7. proxies automáticos para archivos pesados; [HECHO 5-oct]
    8. paleta de comandos (Ctrl+P) para cualquier acción. [HECHO 5-oct]
  - **B. IA dentro del editor (no solo en el chat):**
    1. clic derecho → "pídele a la IA" sobre un clip, texto o rango ("hazlo más dinámico", "ponle subtítulos", "agrégale un efecto que combine"); [HECHO 5-oct]
    2. sugerencias proactivas no intrusivas (tomas repetidas, tramos aburridos, textos ilegibles, audio saturado); [HECHO 5-oct]
    3. "revisión de director" que califica ritmo, claridad del mensaje, legibilidad y audio, con arreglos de un clic; [HECHO 5-oct]
    4. generar varias versiones (A/B) para elegir; [HECHO 5-oct: rápida, tranquila, corta o «que la IA proponga otra»]
    5. resúmenes automáticos: título, descripción, hashtags y capítulos para publicar. [HECHO 5-oct]
  - **C. Texto y subtítulos:**
    1. subtítulos animados estilo reels con estilos de marca; [PARCIAL: subtítulos reels desde la voz con el estilo «reels»; falta tomar el kit de marca y el resaltado palabra por palabra]
    2. traducción automática de subtítulos y textos a otros idiomas (versión en inglés del mismo video); [HECHO 5-oct: crea la secuencia «Versión en <idioma>» con la IA]
    3. editor de títulos con plantillas animadas (tercios inferiores, contadores, listas o "top 5"); [HECHO 5-oct: Texto › Títulos animados]
    4. revisión ortográfica de todo el texto en pantalla. [HECHO 5-oct]
  - **D. Audio profesional:**
    1. mezclador con panorama y EQ; [PENDIENTE: el motor aún no tiene panorama ni EQ por pista]
    2. limpieza de voz con IA (ruido, eco, reverberación); [PENDIENTE (editor): falta el botón que use voz/limpiar.py]
    3. nivelado automático por plataforma (LUFS); [HECHO 5-oct: cada plataforma de Exportar trae su LUFS]
    4. ducking más fino; [PENDIENTE]
    5. biblioteca de música y efectos libres de derechos con búsqueda por estado de ánimo; [PENDIENTE]
    6. ajustar la duración de la música al video (remix automático que corta en compases); [PENDIENTE]
    7. beat markers editables. [PENDIENTE]
  - **E. Color y look:**
    1. corrección de color básica (exposición, balance de blancos, curvas); [PARCIAL: engine/color_correccion.py (gancho, el motor aún no lo llama); faltan los controles]
    2. igualar el color entre clips (color match); [PARCIAL: color_correccion.igualar(); falta conectarlo]
    3. LUTs de marca; [PENDIENTE (hay LUTs en efectos/color.py)]
    4. look automático por tipo de video; [PENDIENTE]
    5. scopes (histograma o forma de onda) en modo Avanzado. [HECHO 5-oct]
  - **F. Marca y plantillas:**
    1. [PARCIAL: hecho 5-oct (docs/marca.md); falta el gancho en gusto.py para tipografía, intro/outro y posición de la marca de agua, y LUT .cube propio en el efecto lut (motor)] KIT DE MARCA por perfil o empresa (logos, colores, tipografías, intro y outro, marca de agua y música): todo video nuevo lo usa;
    2. [HECHO 5-oct] plantillas de proyecto reutilizables ("reel de producto", "testimonio", "anuncio de promoción") con huecos para reemplazar medios;
    3. [HECHO 5-oct] guardar cualquier parte del video como plantilla.
  - **G. Organización y medios:**
    1. búsqueda por contenido ("dónde aparece la ruleta", "cuando dice 'TV'") usando el análisis; [HECHO 5-oct]
    2. etiquetas y calificación de tomas (estrellas); [HECHO 5-oct]
    3. colecciones inteligentes; [HECHO 5-oct]
    4. "consolidar proyecto" (copiar los medios a una carpeta para moverlo o respaldarlo); [HECHO 5-oct]
    5. relinkear medios perdidos; [HECHO 5-oct]
    6. papelera con recuperación. [HECHO 5-oct]
  - **H. Colaboración y revisión:**
    1. [HECHO 5-oct] enlace de revisión con comentarios por tiempo (sobre el video exportado, en la red local);
    2. [HECHO 5-oct] versiones con comparación lado a lado;
    3. [HECHO 5-oct] aprobaciones ("listo para publicar");
    4. [HECHO 5-oct] historial de quién cambió qué (con perfiles);
    5. [HECHO 5-oct] exportar y compartir el proyecto completo (.deproj) entre PCs.
  - **I. Exportación y publicación:**
    1. cola de render (varios videos o formatos de un jalón: 16:9, 9:16 y 1:1); [HECHO 5-oct (UI y cola del editor con el contrato del motor); ver aviso: un segmento final 9:16 con muchos textos se colgó]
    2. presets por plataforma (YouTube, TikTok, Reels, WhatsApp, LinkedIn y pantalla de evento) con peso y calidad óptimos; [HECHO 5-oct]
    3. miniatura o portada generada automáticamente; [HECHO 5-oct]
    4. exportar GIF, audio solo o fotogramas; [HECHO 5-oct]
    5. render en segundo plano mientras sigues editando; [HECHO 5-oct]
    6. publicar directo a redes (fase futura, con permisos).
  - **J. Rendimiento y estabilidad:**
    1. [PARCIAL: hecho 5-oct (docs/colaboracion.md §5); falta que el editor use DEVEYES.autoguardado.borrador para lo que aún no llega al servidor] autoguardado y recuperación tras un cierre inesperado;
    2. reproducción fluida con muchas capas (render de fondo de lo que tiene efectos, como Premiere); [HECHO 5-oct: render de fondo de los tramos con efectos y franja roja/verde]
    3. advertencias tempranas de errores en lugar de fallar al exportar; [HECHO 5-oct]
    4. modo de bajo consumo para laptops. [HECHO 5-oct]
  - **K. Experiencia de uso:**
    1. tutoriales interactivos por función; [PARCIAL: 4 tutoriales (Guion, Exportar, IA, Paleta)]
    2. tooltips con mini videos; [PENDIENTE]
    3. deshacer visual (historial con miniaturas); [HECHO 5-oct]
    4. modo "Simple" todavía más simple (solo chat, vista previa y exportar); [HECHO 5-oct: modo mínimo]
    5. atajos personalizables y compatibles con Premiere o CapCut; [PARCIAL: perfiles Premiere y CapCut; falta editar atajos uno por uno]
    6. tema claro u oscuro; [HECHO 5-oct]
    7. accesibilidad (tamaño de letra, alto contraste y teclado); [HECHO 5-oct]
    8. idioma de la interfaz en inglés. [PENDIENTE]
  - [HECHO 5-oct] **L. Métricas y aprendizaje:** que el perfil de estilo aprenda también qué videos funcionaron (el usuario marca "este funcionó bien"), y un panel de uso (tiempo de edición ahorrado y tokens gastados por proyecto).
  - **Orden sugerido (por impacto):** F (kit de marca y plantillas) → A (edición por texto, silencios, cortes al beat) → B (IA dentro del editor y revisión de director) → I (cola y presets por plataforma) → J (autoguardado y recuperación). Después: C, D, E, G, H, K y L.

- [5-oct, del reporte del editor] El diálogo "Recuperar tu trabajo" (autoguardado, dlg-recuperar) aparece al abrir proyectos copiados y, mientras está abierto, bloquea todos los atajos del editor: que no aparezca con proyectos copiados o importados sin cierre inesperado real, y que no bloquee el teclado (o que se cierre con Esc).
- [5-oct, del reporte del motor] Pendientes cruzados:
  - en editor\rango.py:109/141, float(e["t"]) falla si llega "beat:N" sin normalizar: usar la normalización del pipeline;
  - la cola del editor (editor\salida.py) debe pasar calidad= y plataforma= a render() para tener calidad real por plataforma;
  - docs\reglas.md todavía dice que la acción "música" no está soportada (ya funciona);
  - un efecto con nombre inexistente da error de validación en vez de descartarse con aviso;
  - Premiere en frío sin render previo tarda unos 353 s: falta Ken Burns (zoompan) por GPU y más paralelismo.
- [5-oct, del reporte del editor] Faltan: D (mezclador con panorama y EQ, limpieza de voz, biblioteca de música, ajustar la música por compases), paridad P1 (keyframes en clips libres, efectos sobre capas de ajuste, seguimiento de movimiento), resaltado palabra por palabra y kit de marca en los subtítulos reels, tooltips con video e interfaz en inglés.

## 8. Motor, efectos y exportación
- [1-oct] **EXPORTAR MÁS RÁPIDO** [HECHO 5-oct: frío 48.7 s (antes 128-291 s), cambio de texto 5.3 s, zoom 7.6 s, Premiere 52 s con caché (93 s la primera); SSIM 0.9927; ver docs/rendimiento.md. PARCIAL: Premiere en frío sin render previo sigue lento (353 s con carga) y el zoompan por GPU queda como siguiente paso] (el agente se detuvo a pedido del usuario, posiblemente con cambios a medias en engine\render.py, ffmpeg.py, final.py, video.py, capas.py, audio.py, exportar\ o animacion\render.py: correr la suite antes de retomar). Tarea completa:
  - perfilar por etapa con caché fría y caliente;
  - revisar por qué a veces sale "h264_nvenc no está disponible; uso libx264" (límite de sesiones NVENC simultáneas de la RTX 3050 o DEVEYES_ENCODER);
  - NVENC bien usado (p1-p4), sin doble codificación, con concat o stream copy de lo que no cambia;
  - paralelismo ajustado al i5-12450H y al límite de NVENC;
  - -hwaccel cuda y filtros por GPU donde convengan;
  - escenas en headless más paralelas;
  - Vulkan compartido;
  - audio en paralelo;
  - "smart render" de solo lo que cambió;
  - exportación a Premiere reutilizando la caché y con NVENC por defecto;
  - opción de calidad Rápida, Normal o Máxima con tiempo estimado;
  - tabla de antes y después en docs\rendimiento.md.

  Metas: final de 80 s en menos de 60 s en frío y menos de 15 s tras un cambio pequeño; exportar a Premiere en menos de 90 s.
- [1-oct] **BLINDAJE** [HECHO 5-oct: plan crudo + estado «recuperable» + POST /reintentar y /soporte (contrato en docs/uso-app.md §7.1 para el chat), normalización tolerante, errores amigables + errores.jsonl, fuzz de 45 casos con render y exportación (pipeline/tests/test_robustez.py) incluido el plan real; falta el botón en el chat (agente del chat)] (agente detenido por el usuario, sin terminar, posiblemente con cambios a medias en pipeline\, engine\plan.py, animacion\compositor.py, escena.py, editor\, chat\ o chat.js):
  - nunca perder el trabajo de la IA: plan crudo guardado y botón "Reintentar sin volver a llamar a la IA";
  - normalización tolerante del plan que escribe la IA;
  - auditoría de accesos frágiles (compositor.py e["tipo"] y s["tipo"], engine\plan.py:955 s["tipo"]…);
  - fuzz de planes con todas las combinaciones (incluido el caso real de Video_nuevo_30_09_10_23_a_m\ia\plan_nuevo.json);
  - errores amigables en español con "Copiar detalles para soporte".
- [1-oct] **Cancelar render** [HECHO 5-oct: nunca 500; registro de procesos por tarea (engine/procesos.py) que detiene ffmpeg, navegadores headless y libplacebo; probado en el puerto 8801 (se corta en ~2 s, sin ffmpeg vivos)]: el botón de cancelar de la app respondió error 500 al intentar detener un render final (POST /api/proyectos/{pid}/cancelar). Corregir y probar que detenga sus procesos de ffmpeg.
- [30-sep] **CREAR TIPOS NUEVOS DE EFECTOS Y TRANSICIONES CON CÓDIGO, QUE QUEDEN GUARDADOS PARA SIEMPRE**: un sistema de efectos y transiciones "de usuario" (plugins) para que la biblioteca crezca y no dependa de lo que trae la app.
  - **Formato de plugin:** una carpeta o archivo por efecto con nombre, categoría, descripción, parámetros (tipo, rango y default, para generar sus controles solos en el inspector), miniatura o preview animado y el código en uno de estos motores:
    - (a) plantilla de filtros de ffmpeg con variables;
    - (b) **shader GLSL** (para transiciones, compatible con el formato abierto de gl-transitions, licencia MIT, que trae decenas de transiciones listas para importar; para efectos, un shader por cuadro);
    - (c) JS o canvas del runtime de animación.

    Render con ffmpeg (filtros o un paso GLSL: evaluar libplacebo o glsl de ffmpeg, o render en headless con WebGL como el motor de animación) y el mismo shader en el visor en vivo del editor.
  - **Crear con IA:** "crea una transición donde la imagen se rompe como vidrio" o "un efecto de pantalla de Game Boy". La IA escribe el shader o filtro, la app lo compila y prueba en un clip de muestra, muestra la vista previa, deja ajustar los parámetros y, al aceptar, lo guarda en la biblioteca.
  - **Crear a mano:** un editor de código con vista previa en vivo (modo Avanzado).
  - **"Siempre está ahí":** biblioteca personal y de la empresa (carpeta compartida o sincronizable), con versiones. Los planes guardan qué versión usaron, para que un proyecto viejo se siga viendo igual. Se puede exportar e importar (compartir con el equipo). Validación de seguridad y sandbox: el código de terceros no puede tocar archivos ni red.
  - **Integración:** aparecen en el panel de Efectos o Transiciones (con su categoría), en el catálogo que conoce la IA y en la exportación a Premiere (horneados como hoy).
  - [30-sep] **Se hace en CÓDIGO para que el día de mañana se pueda usar sin IA**: todo lo que la IA crea (efectos, transiciones, animaciones y reglas) queda guardado como código o archivo reutilizable que funciona sin volver a llamar a la IA.
- [30-sep] **PERFIL DE ESTILO DEL USUARIO**: un archivo por persona (p.ej. %APPDATA%\DevEyesStudio\estilo.json, exportable) que recopila automáticamente el estilo de video de quien usa el programa: tipografías, colores, tamaños y posición de textos, ritmo de corte, transiciones y efectos que usa o que deshace, duración típica, formatos, música, looks de color, cierres, logos y los ajustes que pide seguido a la IA. Se usa para:
  - que la IA proponga en su estilo;
  - que las plantillas sin IA partan de sus preferencias.

  Visible y editable en Ajustes ("Mi estilo"), con opción de borrar o pausar el aprendizaje.
- [30-sep] **Paridad con Premiere y After Effects** (captura de Premiere del usuario): ver la tarea del agente de paridad.

## 9. Conversación con la IA (chat, prompts)
- [5-oct, del reporte de perfiles] **Conectar el chat con perfiles y marca**:
  - inyectar marca.resumen_para_ia(...) al crear la sesión;
  - anotar el perfil en claude_uso.jsonl;
  - que el proveedor elegido por perfil (Claude o ChatGPT) se use de verdad en toda la app (hoy todo sigue usando Claude aunque el perfil guarde otro);
  - que las pruebas y servidores de prueba aíslen DEVEYES_PERFILES_DIR y DEVEYES_CONFIG.
- [PARCIAL: capa de proveedores (Claude, Codex CLI, OpenAI API) por Ajustes/proyecto/tarea, detección y prueba de conexión hechas y medidas; falta el asistente para instalar e iniciar sesión en Ajustes (agente del ejecutable) y medir el plan completo con Codex] [30-sep] **Integración con ChatGPT**: que el "cerebro" no dependa solo de Claude. Hacer una capa de proveedores intercambiables (Claude Code CLI como hoy, y ChatGPT) que se elige en Ajustes, por proyecto o por tarea (entrevista, plan, ajustes, animaciones por texto). Investigar la opción equivalente a Claude CLI que use la suscripción de ChatGPT de cada persona (p.ej. el CLI de OpenAI Codex con inicio de sesión de ChatGPT) y, aparte, la API de OpenAI con clave. Mantener la conversación única por proyecto, el mismo formato de plan y las mismas validaciones. Asistente en Ajustes para instalarlo e iniciar sesión, igual que con Claude. Medir costo y calidad de los dos.
- [PARCIAL: motor de reglas, API y contrato hechos (docs/reglas.md); falta el panel «Reglas» del editor (agente del editor) y subir/bajar la música por momentos (motor)] [30-sep] **REGLAS AUTOMÁTICAS "CADA VEZ QUE… HAZ…"**: poder darle a la IA instrucciones como "cada vez que la persona en el video diga X o haga Y, pon este sonido o haz esta cosa". Ejemplos: "cada vez que diga 'TV' pon un *ding* y el logo", "cuando se ría pon risas de fondo", "cuando salte el personaje, sonido de salto 8-bit", "cuando aparezca un combo en pantalla, zoom y destello", "cuando diga una cifra, muéstrala en grande", "cuando diga una muletilla, córtala".
  - **Disparadores (del análisis, agente 1):**
    - palabras o frases en la transcripción (con variantes y sinónimos);
    - acciones o gestos detectados (saltar, señalar, aplaudir, reírse, levantar la mano);
    - eventos en pantalla (texto OCR, etiquetas de escena: combo, nivel completado, moneda);
    - audio (aplausos, golpe, silencio);
    - beats de la música;
    - aparición de una persona u objeto.
  - **Acciones (motor, agente 8):** sonido (de la biblioteca, sintetizado o subido por el usuario), efecto visual o preset (zoom, destello, shake, emoji o sticker, partículas), texto o subtítulo destacado, animación o escena, cortar o acelerar, cambio de cámara o encuadre, música (bajar o subir).
  - **Cómo se usa:** en el chat en lenguaje natural ("cada vez que…"), y la IA lo convierte en una regla visible y editable en un panel "Reglas" (activar o desactivar, ver todas las coincidencias en la línea de tiempo con marcadores, aprobar o descartar una por una, ajustar el desfase y la duración, y evitar repeticiones con un tiempo mínimo entre disparos). Las reglas se re-aplican solas si cambia la edición o se agrega material, y se pueden guardar como plantilla para otros proyectos.
- [PARCIAL: todo lo del chat hecho; «plantillas sin IA desde estilo.defaults_plantilla()» y registrar el estilo desde el pipeline son del motor] [30-sep, del reporte de plugins] **Conectar el chat con el estilo y los plugins**:
  - inyectar estilo.resumen_para_ia() al crear la sesión (y reinyectar solo si cambia);
  - llamar estilo.registrar("ajuste_ia" | "plan_aceptado" | "descartado", …) desde chat y pipeline;
  - sumar plugins.catalogo_llm() al catálogo del prompt;
  - acción del chat "crear efecto" que use plugins.ia (crear o variante) y lo agregue al plan;
  - las plantillas sin IA deben partir de estilo.defaults_plantilla();
  - llamar plugins.fijar_versiones(plan) al aceptar un plan.
- [30-sep, del reporte de plugins] **Motor** [HECHO 5-oct: error claro al cargar si «inicio» pasa del final de la fuente; si la toma se acaba la fuente, aviso y repite el último cuadro]: validar en el plan que el "inicio" de una toma no pase del final de su fuente (hoy falla tarde, en la unión). Opcional: transicion.params en el schema.
- [HECHO 5-oct] [30-sep, del reporte de formatos] **Acción del chat "versión para otro formato"**: que al pedir "hazme la versión para TikTok" la IA llame a pipeline.formatos.crear_version_proyecto(proy, formato, plataforma) (acción "version_formato" con {formato, plataforma} en chat\ y en los prompts de conversación). También inyectar en la sesión estilo.resumen_para_ia() del perfil de estilo cuando exista.
- [HECHO 5-oct] [30-sep] **Tipos de video en la entrevista**: que la IA ofrezca y entienda marketing, entretenimiento, educativo y memes (ver agente 1), con preguntas propias de cada tipo. Educativo: nivel del público y qué deben aprender. Memes: el chiste, el formato de meme y la referencia. Marketing: producto, oferta y llamado a la acción.

## 10. Videos de programas («dame la liga»), voz Fish, música original y revisión de calidad (9-nov-2026)

Lo que quedó hecho está en docs/uso-app.md §3.1.2 y docs/produccion-videos-de-programas.md. Lo que **no** está
hecho todavía (honesto):

**Del flujo completo (prueba real con excalidraw.com)**
- [9-nov] **Videos monótonos con páginas casi vacías**: la captura solo baja, mueve el cursor y abre páginas
  internas; no «usa» el programa (dibujar, llenar un formulario, abrir un menú). Falta un recorrido con acciones
  pensadas por la IA a partir de la ficha (p. ej. «dibuja un rectángulo y una flecha») o grabar pasos que dé el
  usuario. Los teasers de referencia se veían bien porque había pantallas ricas y escenas propias.
- [9-nov] **Falsos «EVITAR» del análisis en capturas de la app**: el perfil `app` marcó el recorrido de escritorio
  de Excalidraw como «error o página caída» (.90) por su aviso «Browser storage can be cleared unexpectedly» y el
  plan lo evitó, aunque el evento le dice a la IA que puede ser una confusión. Ajustar el umbral de CLIP para medios
  que capturó la propia app (la página cargó bien) o exigir lectura OCR de error.
- [9-nov] **Escenas HTML/three.js propias por video** (los teasers de referencia tenían escenas hechas a mano: tarjetas
  que caen, contadores, partículas): VideoStudio todavía no las genera por video.
- [9-nov] **Subtítulos tipo karaoke nativos** (palabra por palabra con la voz): hoy hay subtítulos por frase y el
  «resaltar» de palabras del texto en pantalla; no un karaoke amarrado a `palabras_guion` de las tomas de Fish.
- [9-nov] **Exportar a Premiere/DaVinci estas piezas**: la exportación ya pasa la mezcla de referencia nivelada,
  pero no se probó con un proyecto de promo de app (música original + voz Fish + logo compuesto).
- [9-nov] **Captura más rápida**: 75-80 s por sitio sencillo (3-4 min uno grande) porque cada cuadro del recorrido
  se toma uno por uno; opciones: `vistas: ["movil"]`, menos `paginas`, o screencast en tiempo real para clics.
- [9-nov] **Logo del cierre discreto**: nunca se agranda (regla del usuario), así que un logo de 82 px o un lockup
  de 552 px se ve chico en 1080x1920. Falta capturar el logo a 3x (el elemento del encabezado en el contexto de
  celular) o pedirle al usuario su logo en alta.
- [9-nov] **Flujo «guion de voz primero»** (sintetizar, medir y armar el plan alrededor de la voz): hoy la voz se
  agrega después del plan con las frases de `_locucion` y su hueco (`max`).
- [9-nov] **Autorevisión visual** (`DEVEYES_AUTOREVISION=1`: que la IA mire la hoja de contacto y proponga arreglos):
  no está cableada; la IA solo recibe el resumen del QA.
- [9-nov] **Ligas sin `http`/`www`** («excalidraw.com» suelto en una frase) no disparan la captura a propósito (se
  confunde con texto normal); la IA puede lanzarla con la acción `programa`.
- [9-nov] Las herramientas (`Read`) se encienden en la entrevista al haber capturas y ya no se apagan en esa sesión
  (~3k tokens por turno, en caché).
- [9-nov] La música original se recorta de nuevo tras un ajuste, pero no se re-arregla alrededor de la voz
  (`voz_tramos`): la melodía puede quedar bajo una frase; el motor sí agacha la música bajo la voz.

**Límites que dejaron los paquetes (de sus HANDOFF)**
- Captura (A): DNS rebinding muy rápido y *workers* dedicados podrían escapar del filtro de peticiones; el reloj
  falso no controla el scroll suave nativo ni videos lentos; sin Playwright solo hay meta/manifest/logos; avisos de
  cookies no fijos quedan en la captura; recorridos mudos; textos de botones a veces son de la interfaz («GO»); las
  fuentes solo se leen por nombre (no se bajan las webfonts; convertir woff2→ttf con fontTools sería un extra).
- Voz Fish (B): whisper a veces junta las siglas y la palabra del nombre en una sola (conviene `tomas` ≥ 6 con la marca); solo voces de
  fábrica, propias y de la cuenta (las públicas se agregan a mano); no está 100 % claro si S2 trata `[excited]` como
  control (whisper revisa que no se lea); **licencia `s2.1-pro-free` = uso justo para pruebas: confirmar el plan del
  usuario antes de publicar mucho**; DPAPI solo en Windows; `voz_con_tomas` no aplica efectos ni tono y rechaza voces
  clonadas; la caché de tomas no se limpia sola.
- Promo de app y gusto (C): el «primer overlay en t ≈ 0» se cumple con el sonido y el zoom, no moviendo el texto;
  el recorte a 15 s deja la música continua (el golpe final puede no caer exacto con el logo); `es_teaser` solo lee
  el brief (teaser + «30 s» gana teaser); campanitas detectadas por nombre de archivo; la semilla `promos_epicas` (whip,
  efectos de cámara, 9:16, 15 s) es global por perfil y quizá no convenga a perfiles de videos ejecutivos; el gusto
  épico sigue fijando siempre el acento (el color del kit no entra en el épico).
- Calidad (D): la salida ahora es bt709 real (verdes y rojos un poco más saturados que los renders viejos; el primer
  render de cada proyecto rehace la pasada final); con mezclas muy comprimidas el limitador puede dejarla un poco
  bajo el objetivo (la medición del MP4 lo corrige o avisa); pausas largas en piezas de solo voz salen como «hueco»
  (aviso); gancho y firma se miden por luma/quietud (no reconocen el logo); las zonas del estado de WhatsApp son
  aproximadas; `copia_whatsapp` siempre usa libx264 (≈ 30 s por 15 s); falta la forma de onda con cortes y la
  sincronía audio-video por evento.
- Música original (E): **nadie la ha oído** (está medida, no escuchada: pedirle al usuario que la escuche); solo 4/4
  y tempo fijo, melodía simple; 3-10 s de render por cada 15 s; con golpes que no caben en un tempo el groove queda
  13-22 ms fuera (los impactos sí caen exactos).
- Conocimiento (K): una sola guía de plan para todas las plantillas (la plantilla manda); la tabla «qué hace
  VideoStudio solo» del manual (§8) describe la integración del 9-nov: revisar tras más pruebas reales.

## Otros pendientes (sin agente asignado todavía)
- [30-sep] **Proveedor de video e imagen generativa (opcional, de pago)**: conectar por API un servicio de generación (Higgsfield, que el usuario ya tiene, u otros) para crear tomas o fotos nuevas que no existen en el material: animar fotos de forma realista, generar poses o vistas de personajes e intros cinematográficas. Configurable en Ajustes, con tope de gasto y estimación de costo antes de generar. Recordatorio: la suscripción web de Higgsfield no incluye la API y Higgsfield entrena con el contenido subido salvo en el plan Enterprise.

