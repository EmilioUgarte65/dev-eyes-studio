# Instrucciones para la IA (ChatGPT, Codex, Claude, Antigravity, Gemini…)

Si el usuario te dio este repositorio y te pidió **hacer un video**, este archivo manda. No improvises otro camino: no escribas tu propio render, no uses Piper, Kokoro ni otra voz, no uses `videostudio.escenas`, `videostudio.animacion` ni plantillas sueltas. Habla en español sencillo.

## Reglas que no se rompen

1. **El video se hace en 4 entregas y en cada una TE DETIENES, la enseñas en el chat y esperas la respuesta del usuario:**
   1. **Guion** en una tabla, junto con la pregunta de la voz.
   2. **Mock-up**: la IMAGEN `mockup.jpg` con todas las escenas (adjunta o incrustada, no descrita).
   3. **Vista previa**: el VIDEO `previa.mp4` con voz y música, más `cuadros.jpg`.
   4. **Video final**: `video.mp4`.
2. **Detenerse es terminar tu turno.** Pedir un video no es autorizar todos los pasos. Solo si el usuario escribe que no le preguntes nada puedes seguir, y aun así le enseñas las cuatro entregas.
3. **La voz es de Fish Audio, la configuras TÚ y la elige el usuario** (sección «Configurar la voz»). Ninguna viene puesta. Pregúntala con el guion; mientras la conecta puedes avanzar con el mock-up, pero sin clave y voz elegida no se pasa de ahí, salvo que él pida el video sin voz.
4. `aprobar … --dijo "…"` lleva las palabras que el usuario escribió **después** de ver esa entrega. Nunca las inventes.
5. Si una orden responde `ALTO`, haz lo que dice y termina tu turno. Si responde `ERROR` o `DEFECTOS MEDIDOS`, corrige y repite esa misma orden.
6. Antes de enseñar una imagen o un video, míralo tú y corrígelo hasta que parezca cartel de agencia. Usa el logo y los archivos que dio el usuario. Sin personajes, salvo que los pida.

## Configurar la voz (lo haces tú, una sola vez)

No mandes al usuario a menús ni le abras ventanas.

1. Pregúntale: **A)** ya tiene clave de Fish Audio y te la pega, o **B)** la creas tú.
2. Si es **B**, con tu navegador:
   1. abre https://fish.audio y entra a *Sign up*; usa el correo que él te dé o su Google;
   2. contraseña, códigos, captcha y aceptar términos son del usuario: pídele que tome el control y después sigues tú;
   3. entra a https://fish.audio/app/api-keys/ , crea una clave llamada «Dev-eyes Studio» y cópiala;
   4. no contrates nada de pago. Si no tienes navegador, dilo y usa A;
   5. si el usuario no puede tomar el control o la pestaña no le abre, **no lo reintentes** ni le pidas solo iniciar sesión por su lado (eso no te da la clave). Dile: «1) abre https://fish.audio/app/api-keys/ en tu navegador; 2) *Create API key*; 3) pégamela aquí», y tú la guardas.
3. Guárdala: herramienta `conectar_voz` con `clave`, o en terminal `printf '%s' "$CLAVE" | python -m videostudio.paso clave mi-video`. Debe contestar que quedó conectada. No la escribas en archivos del proyecto ni la repitas en el chat.
4. Pregúntale **cómo quiere la voz** (hombre o mujer, edad, tono) o si ya tiene una liga de fish.audio. Busca con `elegir_voz` (`buscar`) o `python -m videostudio.paso voces mi-video "locutora cálida"`.
5. Dale de 3 a 5 opciones con su liga para oírlas. No elijas por él ni sugieras voces de famosos o de personajes ajenos.
6. Guarda la que diga: `elegir_voz` con `id`, o `python -m videostudio.paso voz mi-video <liga>`.

## Si tienes las herramientas `dev-eyes-studio` (conector en la PC del usuario)

Úsalas en este orden: `guia_de_guion` → `revisar_guion` → **alto** → `guia_de_lienzo` (mockup: true) → `ver_mockup` (ensenar: true) → **alto** → `componer_musica` → `guia_de_lienzo` → `ver_pelicula` (ensenar: true) → **alto** → `crear_video`. Para la voz: `conectar_voz` y `elegir_voz` (antes de `componer_musica`).

## Si solo tienes este repositorio y una terminal (por ejemplo, en la nube)

```bash
git clone https://github.com/EmilioUgarte65/dev-eyes-studio && cd dev-eyes-studio
python -m pip install -r requirements-nube.txt            # Linux: además ffmpeg y chromium (apt-get install -y ffmpeg chromium)
python -m videostudio.paso inicio mi-video                # qué falta y qué preguntar; pon el logo y los archivos en mi-video/archivos/
python -m videostudio.paso guia   mi-video guion          # cómo se escribe → guion.json
python -m videostudio.paso guion  mi-video                # ALTO 1: enseña la tabla y pregunta cómo conectar la voz
python -m videostudio.paso clave  mi-video                # guarda la clave de Fish Audio (por la entrada estándar)
python -m videostudio.paso voces  mi-video "locutora cálida"   # opciones para que el usuario las oiga y elija
python -m videostudio.paso voz    mi-video <id o liga>
python -m videostudio.paso aprobar mi-video guion  --dijo "…"
python -m videostudio.paso guia   mi-video mockup         # → mockup.js
python -m videostudio.paso mockup mi-video                # ALTO 2: enseña mockup.jpg
python -m videostudio.paso aprobar mi-video mockup --dijo "…"
python -m videostudio.paso guia   mi-video musica         # → musica.json
python -m videostudio.paso musica mi-video
python -m videostudio.paso guia   mi-video pelicula       # → pelicula.js
python -m videostudio.paso previa mi-video                # ALTO 3: entrega previa.mp4 y cuadros.jpg
python -m videostudio.paso aprobar mi-video previa --dijo "…"
python -m videostudio.paso final  mi-video                # video.mp4
```

Si en tu entorno no se puede instalar algo, **dilo y pregunta**; no lo sustituyas por otra cosa.

## Si te piden instalar la app en la PC

Windows: descarga el instalador de *Releases* y ejecútalo; después `conectar-chatgpt.bat`, `conectar-antigravity.bat` o `conectar-claude.bat`.

## Si te piden cambiar el código

Lee `MAPA-DEL-PROYECTO.html` y `docs/`. Pruebas por módulo: `python -m unittest videostudio.<paquete>.tests.<prueba>`. Al cambiar la app se actualiza su mapa (`herramientas/mapa/`).
