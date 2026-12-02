# Instrucciones para la IA (Muse, Manus, ChatGPT, Codex, Claude, Antigravity, Gemini…)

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

## Configurar la voz (una sola vez)

1. Con el guion, dale estas instrucciones tal cual (si ya tiene clave, que la pegue y listo):
   > Para narrar tu video hace falta una clave (API key) de Fish Audio. Es gratis y no pide tarjeta.
   > 1. Abre https://fish.audio/app/developers/get-started/ en tu navegador.
   > 2. Crea tu cuenta (con Google o con tu correo). Si te llega un correo para confirmarla, confírmala y vuelve a abrir esa página.
   > 3. Pícale a «Get your API key».
   > 4. Cópiala en ese momento: solo se ve una vez.
   > 5. Pégala aquí en el chat y yo la dejo configurada.
2. No abras tu navegador ni crees la cuenta por él, no lo mandes a menús ni le abras ventanas. Si se atora, pídele captura y ayúdale con ese paso. Mientras, sigue con el mock-up.
3. Guarda la clave tú: herramienta `conectar_voz` con `clave`, o en terminal `printf '%s' "$CLAVE" | python3 nube.py clave mi-video`. Debe contestar que quedó conectada. No la escribas en archivos del proyecto ni la repitas en el chat.
4. Pregúntale **cómo quiere la voz** (hombre o mujer, edad, tono) o si ya tiene una liga de fish.audio. Busca con `elegir_voz` (`buscar`) o `python3 nube.py voces mi-video "locutora cálida"`.
5. Dale de 3 a 5 opciones con su liga para oírlas. No elijas por él ni sugieras voces de famosos o de personajes ajenos.
6. Guarda la que diga: `elegir_voz` con `id`, o `python3 nube.py voz mi-video <liga>`.

## Si tienes las herramientas `dev-eyes-studio` (conector en la PC del usuario)

Úsalas en este orden: `guia_de_guion` → `revisar_guion` → **alto** → `guia_de_lienzo` (mockup: true) → `ver_mockup` (ensenar: true) → **alto** → `componer_musica` → `guia_de_lienzo` → `ver_pelicula` (ensenar: true) → **alto** → `crear_video`. Para la voz: `conectar_voz` y `elegir_voz` (antes de `componer_musica`).

## Si trabajas en tu propia computadora de la nube (Muse, Manus, ChatGPT, Claude…) o solo tienes una terminal

El usuario no tiene nada instalado: todo se hace en TU computadora. Un solo comando la prepara (no necesitas ser administrador) y las demás órdenes van por el mismo archivo:

```bash
git clone https://github.com/EmilioUgarte65/dev-eyes-studio && cd dev-eyes-studio
python3 nube.py                                # prepara todo; debe acabar en TODO LISTO. Con --fondo si tu terminal corta las órdenes largas
python3 nube.py estado                         # cómo va lo de --fondo
python3 nube.py inicio mi-video                # qué preguntar; pon el logo y los archivos en mi-video/archivos/
python3 nube.py guia   mi-video guion          # cómo se escribe → guion.json
python3 nube.py guion  mi-video                # ALTO 1: enseña la tabla y pide la clave de la voz
python3 nube.py clave  mi-video                # guarda la clave de Fish Audio (por la entrada estándar)
python3 nube.py voces  mi-video "locutora cálida"   # opciones para que el usuario las oiga y elija
python3 nube.py voz    mi-video <id o liga>
python3 nube.py aprobar mi-video guion  --dijo "…"
python3 nube.py guia   mi-video mockup         # → mockup.js
python3 nube.py mockup mi-video                # ALTO 2: enseña mockup.jpg
python3 nube.py aprobar mi-video mockup --dijo "…"
python3 nube.py guia   mi-video musica         # → musica.json
python3 nube.py musica mi-video
python3 nube.py guia   mi-video pelicula       # → pelicula.js
python3 nube.py previa mi-video --fondo        # ALTO 3 (cuando `estado mi-video` diga TERMINÓ): entrega previa.mp4 y cuadros.jpg
python3 nube.py aprobar mi-video previa --dijo "…"
python3 nube.py final  mi-video --fondo        # video.mp4
```

- **Permisos de internet:** si tu plataforma pregunta al usuario antes de salir a internet, avísale ANTES qué va a ver y para qué: `github.com` y `githubusercontent.com` (el proyecto y los instrumentos), `pypi.org` y `files.pythonhosted.org` (piezas de Python), `deb.debian.org`, `cdn.playwright.dev` o `registry.npmjs.org` (el navegador que dibuja) y `api.fish.audio` (la voz). Si algo queda bloqueado, `nube.py` te dice cuál: pídele que lo autorice y repite.
- **El navegador que dibuja es el que instala `nube.py`**, no el de tu plataforma: no abras el editor ni páginas en tu navegador.
- **La clave de la voz:** si tu plataforma tiene dónde guardar secretos que tu terminal pueda leer, que el usuario la ponga ahí como `DEVEYES_FISH_KEY`, en vez de pegarla en el chat. Si no, la pega en el chat y avísale que después puede borrarla en fish.audio.
- **Enseñar:** adjunta o incrusta `mockup.jpg`, `cuadros.jpg`, `previa.mp4` y `video.mp4` en el chat. Si tu plataforma no los muestra, déjalos como archivos para abrir o descargar y dile dónde están; no los cambies por una descripción.
- **Archivos del usuario:** si no te llegó el logo, pídeselo antes del mock-up.
- **Tarda:** la primera preparación puede llevar de 5 a 25 minutos según tu red, y cada entrega de un video corto, varios minutos. Usa `--fondo`, avísale al usuario y revisa con `estado`; si dice SIGUE, espera.
- **No repitas la instalación** en cada video: queda en `.nube/`. Si tu plataforma guarda habilidades, guarda como habilidad «hacer videos con Dev-eyes Studio: entrar a esta carpeta, `git pull` y seguir `AGENTS.md`» (ya viene lista en `.agents/skills/dev-eyes-studio/SKILL.md`).
- En Windows sin la app, lo mismo con `python -m pip install -r requirements-nube.txt` y `python -m videostudio.paso <orden>`.

Si en tu entorno no se puede instalar algo, **dilo y pregunta**; no lo sustituyas por otra cosa.

## Si te piden instalar la app en la PC

Windows: descarga el instalador de *Releases* y ejecútalo; después `conectar-chatgpt.bat`, `conectar-antigravity.bat` o `conectar-claude.bat`.

## Si te piden cambiar el código

Lee `MAPA-DEL-PROYECTO.html` y `docs/`. Pruebas por módulo: `python -m unittest videostudio.<paquete>.tests.<prueba>`. Al cambiar la app se actualiza su mapa (`herramientas/mapa/`).
