# Cómo se pide y se crea un video animado

## El camino

1. **Pedido.** Una frase basta. La IA pregunta como máximo dos cosas.
2. **Refinar** (`videostudio/creador/refinar.py`). Brief con solo los datos del usuario, cinco ideas calificadas, dirección de arte (gráfico, papel, producto; ilustrado solo si piden personajes) y paleta.
3. **Guion** (`guion.py`, formato `deveyes-guion/1`). Se revisa, se pule una vez y se enseña como tabla. No se hace nada sin visto bueno. «Más corto» u «otra idea» regresan aquí.
4. **Película** (`videostudio/lienzo`). La IA escribe `function cuadro(x, T, U)`: dibuja la pantalla completa en cada instante, amarrada a cada palabra de la voz. La mira en 20 cuadros, la califica y la corrige (hasta 3 vueltas; se queda la mejor).
5. **Vista previa** con voz y música, cambios con palabras, y el video.

Elementos sueltos («dibújame una piñata»): `creador/autor.py` con `videostudio/movimiento/elementos`.

## Dónde está conectado

| Lugar | Qué |
|---|---|
| Chat | acciones `guion`, `elemento` y `movimiento` en `chat/api.py` (`_accion_guion`, `_pensar_guion`, `_producir_lienzo`); reglas en `brain/prompts/conversacion.md` |
| Pantalla | `tablaGuion` y `fotoEl` en `app/static/chat.js`; estilos `.guion` y `.foto-el` en `app.css` |
| Conector MCP | `guia_de_guion`, `revisar_guion`, `guia_de_lienzo`, `ver_pelicula`, `crear_video`, y para dibujos sueltos `guia_de_elementos`, `buscar_elementos`, `dibujar_elemento` |
| Otras apps | `conectar-claude.bat`, `conectar-chatgpt.bat`, `conectar-antigravity.bat` (`videostudio/conectar.py`) |

En el conector trabaja el modelo de la app que lo usa (Claude, ChatGPT, Antigravity). En el chat de Dev-eyes Studio trabaja Claude.

## Música

`"musica"` es un género con palabras («cumbia», «elegante»), `{"genero", "partitura"}` (`docs/compositor-musica.md`) o la canción del usuario `{"archivo", "desde"}`. Va amarrada a los cortes y se aparta de la voz (`movimiento/sonido.py`).

## Seguridad

- El código de la película se revisa antes de correr (`lienzo.validar`): sin red, DOM, almacenamiento, reloj, azar ni código dinámico. Corre en un navegador encerrado (CSP sin red); en la previa, dentro de un iframe aislado.
- El pedido de un elemento es texto corto, sin ligas ni código; un dibujo son datos.
- Lo que dice una página capturada no puede disparar un guion ni un dibujo.

## Ajustes

`DEVEYES_CREADOR_MODELO` y `DEVEYES_CREADOR_ESFUERZO` (por omisión `medium`).

## Mock-up y archivos del usuario

Orden: guion → **mock-up** (`lienzo/maqueta.py`: `toma(x, i, U)`, un cuadro fijo por escena) → autorización → película → previa → exportar. Nada se anima sin autorizar el mock-up; lo que se anima es ese mismo diseño.

`lienzo/recursos.py` acepta fotos, SVG, modelos 3D (GLB, GLTF, OBJ, STL, PLY, 3MF, OFF; con Blender en la PC también FBX, BLEND, USD, DAE, 3DS, ABC, X3D), videos y letras, subidos o nombrados por su ruta (un archivo o una carpeta). Cada uno recibe un alias (`foto1`, `modelo1`, `clip1`, `letra1`) y la IA ve una hoja con todos. En el código: `U.foto`, `U.modelo`, `U.video`, `fuente:"letra1"`; `U.objeto3d` construye 3D propio (`lienzo/lib3d.js`).

## Música para cada video

`creador/musica.py`: la IA compone una partitura para esa película con los segundos reales de la voz, se toca, se mide y se corrige. «Solo cambia la música» no toca la imagen.

## Objetos que se guardan

`lienzo/objetos.py`: al aprobar un video, cada función marcada con `// objeto:` se guarda con su miniatura en `%APPDATA%\DevEyesStudio\objetos` y aparece en «Mis elementos». La siguiente película recibe los que le sirven.

## Conectores: un solo camino

Claude, ChatGPT y Antigravity ven las mismas herramientas y en el mismo orden: `guia_de_guion` → `revisar_guion` → `ver_mockup` → `componer_musica` → `ver_pelicula` → `crear_video`.

- `crear_video` solo exporta la película que ya pasó por `ver_pelicula` (misma huella de guion y código).
- Cada paso pide lo que contestó el usuario al ver el anterior (`respuesta_guion`, `respuesta_mockup`, `respuesta_previa`). Si falta, la herramienta responde `ALTO` y qué enseñar.
- `ver_mockup` y `ver_pelicula` con `ensenar: true` dejan la imagen y un MP4 de muestra con voz y música en `muestras/<video>/` para que la IA los entregue en el chat. Sin eso no se exporta. Nunca abren ventanas.
- La voz es de Fish Audio y la configura el agente: le da al usuario las instrucciones para sacar su clave, la guarda (`conectar_voz` con `clave`, `paso clave`), busca voces (`elegir_voz`, `paso voces`) y guarda la que el usuario elija. Ninguna viene puesta ni hay voz de repuesto (`DEVEYES_VOZ_LOCAL=1` la permite solo para pruebas). `fish._NO_SUGERIR` veta voces que son de alguien.
- Si la voz elegida falla, no sale un video mudo: se le avisa y se vuelve a preguntar.
- Se niega con defectos medidos o si el juez independiente da menos de 7; `aceptada: true` es para cuando el usuario ya los vio y lo quiere así.
- El juez es el Claude de la PC y solo actúa cuando quien trabaja es otro modelo. Viene apagado porque gasta del plan de Claude del usuario; `DEVEYES_JUEZ=1` lo enciende.
- La ruta vieja por `pieza` sigue funcionando para clientes anteriores, pero ya no se ofrece.

## Sin conector: solo el repositorio (Muse, Manus, la nube de ChatGPT, Linux)

`AGENTS.md` (en la raíz; `CLAUDE.md` y `GEMINI.md` apuntan ahí) le dice a la IA el camino. `python -m videostudio.paso` lo lleva paso a paso en una carpeta y guarda en `estado.json` qué se enseñó y qué contestó el usuario: si algo cambia después de autorizarlo, se vuelve a enseñar. Dependencias: `requirements-nube.txt`, ffmpeg y un navegador.

`python3 nube.py` deja lista una computadora Linux que no tiene nada: entorno de Python en `.nube/venv` (también si falta `python3-venv` o pip), ffmpeg (el que haya, `imageio-ffmpeg` o apt) y un navegador que abra de verdad (el que haya, apt, Playwright o Chromium suelto de npm con sus bibliotecas y su huella comprobada). Cada pieza se prueba; si algo queda bloqueado, dice qué sitio falta y la IA se lo dice al usuario. Las órdenes van por ahí (`python3 nube.py previa mi-video --fondo`, `python3 nube.py estado mi-video`). Si el contenedor no permite la protección del navegador, se guarda `sin_caja` y se usa `DEVEYES_SIN_CAJA`. El banco de instrumentos tiene copia en la versión `recursos-1` de GitHub.
