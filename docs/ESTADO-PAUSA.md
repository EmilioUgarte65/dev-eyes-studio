# Estado al 9-nov-2026: VideoStudio aprende a hacer videos de programas

Rama `aprendizajes-videos-de-programas`. En un día se integró lo aprendido haciendo nuestros videos de referencia (tráiler,
teasers y entrevista) y la función «dame la liga de un programa». Seis paquetes en paralelo y una integración:

- **Captura de programas** (`videostudio/programa`, docs/programa.md): de la liga (web app, PWA o repo de GitHub) a
  pantallas de celular y escritorio, recorridos grabados, logo, colores y la ficha para la IA.
- **Voz Fish Audio** + la mejor de N tomas (`voces/motores/fish.py`, `voces/tomas.py`, docs/voces.md §9): la
  narradora predeterminada si hay llave; subtítulos sin `[etiquetas]`.
- **Tipo «promo de app»** (perfil `app`, `plan_app.md`, reglas duras en `pipeline/gusto.py`) y la semilla de gustos
  `promos_epicas` (docs/estilo.md §6). **Ya se sembró en el perfil Principal** (9-nov 10:21, respaldo del estilo
  anterior fuera del repo): formato 9:16, 15 s, textos grandes con slam, whip, efectos de cámara y la lista de
  «nunca» (campanitas, latidos, negro al inicio, voz robótica, huecos de música, texto antes que la voz, agrandar el
  logo). Se quita en Ajustes › Mi estilo.
- **Revisión de calidad** del render final (`engine/qa.py`, docs/calidad.md), nivelado medido a −14 LUFS exacto y
  presets de WhatsApp.
- **Música y efectos originales** (`videostudio/musica_original`, docs/musica-original.md).
- **Conocimiento**: docs/produccion-videos-de-programas.md, docs/aprendizajes/ y las guías `produccion.md` (plan) y
  `produccion_chat.md` (chat, reinyectada por huella en sesiones abiertas).
- **Integración** (docs/uso-app.md §3.1.2): la liga en el chat lanza la captura antes de la IA; marca del programa en
  el kit del proyecto (logo sin fondo y lockup, color del logo); formulario «Cuenta de prueba» (nunca por el chat);
  3 ideas; música original si no hay pista; «Ponle la voz» desde `_locucion`; QA en el chat y en Exportar.

Pruebas: 46 módulos en verde (ver README «Pruebas»). Prueba real con excalidraw.com: teaser 9:16 de 15.0 s,
−14.2 LUFS, −1.5 dBTP, gancho en el cuadro 0 y cierre con el logo; se ve correcto pero **monótono** (la página es un
lienzo casi vacío). Pendientes honestos: PENDIENTES.md §10. **Antes de publicar**: escuchar la música original y
confirmar la licencia de Fish (`s2.1-pro-free` es de uso justo para pruebas).

# Pausa (6-oct-2026)

El usuario pidió "pausa todo de momento". Se detuvo a media edición el agente de **PERSONAJES GENERATIVOS**: ficha de personaje como "prompt maestro" que cubre todo el perfil, generar poses, vistas y hojas de sprites, foto o dibujo → 3D (opción de conservar cabeza y pies), video de referencia → personaje de la biblioteca, y fichas de Leo y Nico con su lore. El reemplazo de cara (deepfake) quedó fuera de alcance. Sus carpetas: videostudio\personajes\, videostudio\generativo\, app\static\personajes\ y scratchpad\w2_personajes. Antes de retomar, correr la suite (al pausar, la tanda del 5-oct estaba en verde con 417 pruebas).

Pendientes de respuesta del usuario: ElevenLabs (sí o no; desde el 9-nov las promos usan Fish Audio), clonar voces reales (sí o no), DeepFace (análisis facial) como pendiente, y lanzar la tanda del ejecutable. La carpeta basura C:\c (pruebas de escenas) debe borrarla el usuario: el sistema bloqueó borrarla.

# Pausa parcial (30-sep-2026, tarde)

A pedido del usuario se detuvieron DOS agentes a media edición, para priorizar "recursos del proyecto y que la IA mueva y anime personajes":
- **Rig: calidad con fotos reales.** Iba ajustando la detección de huecos: distinguía grietas finas del fondo real entre brazos y cabeza. Pendientes: las uniones que se estiren sin partirse (piezas traslapadas), cero huecos dentro de la silueta, "Regenerar con versión nueva", las 2 fotos del usuario (playera roja y blusa naranja) y la cabeza cortada.
- **Escenas: personajes 3D en escenas, fondos creados por IA en código (SVG, pixel, shader o 3D) y fondos como imagen con OpenAI.** Iba aplicando ediciones a compositor.py. Estado a medias: revisar compositor.py.

Retomarlos cuando termine el agente de recursos.

- **[Bug nuevo del usuario, para el agente de rig] PERSONAJES EN POSE T DE FRENTE.** Las animaciones funcionan distinto con ellos. En la captura: foto real de un hombre en pose T (brazos horizontales en reposo), clip "Saludar". El brazo derecho sube bien, pero el izquierdo se cruza por encima de la cara y la tapa. Causa probable: los clips se crearon pensando en un reposo con los brazos abajo, y se aplican como rotaciones RELATIVAS al reposo del rig. En un rig en T, "bajar el brazo" o "saludar" queda con 90° de más o de menos, y la resta de ángulos no contempla el lado. Arreglo:
  - Normalizar el retarget contra una pose canónica: detectar el tipo de reposo (brazos abajo, A o T) al crear el rig.
  - Guardar los clips en ángulos absolutos respecto a la pose canónica, o convertirlos al vuelo con el offset de reposo por hueso y lado.
  - Probar las 28 animaciones con un rig en T y con uno con los brazos abajo, con capturas.
  - Opción en el editor: "Pose de reposo: brazos abajo / A / T" para corregirla a mano.

# Estado al pausar (30-sep-2026)

El usuario pausó el proyecto por límite de tokens. Cuatro agentes se detuvieron A MEDIO TRABAJO:
sus archivos pueden estar a medias. Antes de seguir: correr
`python -m unittest discover -s videostudio -p "test_*.py"` y revisar la app.

## Terminado y funcionando antes de la pausa
Motor por plan JSON, análisis base, conversación única con Claude CLI, voz/micrófono, efectos,
exportación a Premiere/DaVinci, editor tipo CapCut, rediseño UX (ui-ux-pro-max), Ajustes con
instalador de Claude Code, medios con rol y nota, motor de animación, rigging 2D/3D e integración
de la animación al editor.

## Detenidos a medias (retomar)
1. **Análisis por tipo de video** (analysis\perfiles\, chat\, pipeline\proyecto.py y pasos.py).
   Iba en el turno del chat: tipo de video por chip y bandera para lanzar el análisis.
2. **Biblioteca de animaciones de personaje** (animacion\rig\, anim\rig\, rig2d.js,
   assets\animaciones\). Además, pedidos pendientes: botón «Volver» en el editor de huesos
   (abrirlo dentro de la app) y cuidar los bordes al deformar (malla que cubra el contorno,
   nearest en pixel art, alfa premultiplicado, sin membranas ni grietas).
   Iba revisando la función de editor_anim.js que abre el editor de huesos.
3. **Escenas compuestas por la IA** (animacion\compositor.py, sonidos.py, escena.py, actor globo,
   su sección en prompts). Iba por el script de prueba de punta a punta (escena romántica Leo y Nico).
   Pendientes recibidos: alias de fuentes en escenas y rutas relativas en el visor.
4. **Formatos profesionales** (texto que cabe, zonas seguras, reencuadre 9:16, «Crear versión
   para…»). Iba en el reencuadre de efectos (camara.py, nucleo.py, compilar.py y seguimiento.py).

## Pendiente sin empezar
- Voces (TTS/clonación): esperando respuestas del usuario (¿ElevenLabs?, ¿clonar voz real?).
- Ejecutable (.exe) para repartir la app.
- En el proyecto Prueba_de_fuego_2 el QR quedó marcado como logo: cambiar su rol.
