# Dev-eyes Studio

> **¿Eres una IA y te pidieron un video con este repositorio?** Lee y sigue [AGENTS.md](AGENTS.md) antes de hacer nada: son 4 entregas
> (guion → imagen del mock-up → video de muestra → video final) y en cada una te detienes a que el usuario la autorice. La voz (Fish Audio) la conecta el usuario.

## Sin instalar nada: con Muse, Manus, ChatGPT o Claude

Pégale esto a tu IA (si puede, adjunta tu logo):

> Usa https://github.com/EmilioUgarte65/dev-eyes-studio para hacer un video de «lo que quieres». Clónalo en tu computadora de la nube y sigue su AGENTS.md.

La IA prepara su propia computadora (la primera vez tarda de 5 a 25 minutos), te enseña el guion, una imagen del mock-up y un video de muestra antes del final, y te dice cómo sacar tu clave gratis de Fish Audio para la voz. Si tu plataforma te pide permiso para que salga a internet, autorízalo: GitHub, PyPI y Fish Audio.

Editor de video local para Windows con IA: arrastras tus grabaciones, música y logo, platicas con la IA (Claude
Code o Codex) y arma un video editable (línea de tiempo tipo Premiere/CapCut, efectos, textos, animación 2D,
voces, subtítulos) que se exporta a MP4 o a un proyecto de Premiere / DaVinci Resolve. La interfaz es una página
web local (`http://127.0.0.1:8765`) servida por Python (FastAPI) y el render lo hace ffmpeg.

- Uso de la app paso a paso: [docs/uso-app.md](docs/uso-app.md) (empieza por «Primeros pasos»).
- Arquitectura y módulos: carpeta [docs/](docs/) (un documento por módulo).
- Estado del desarrollo: [docs/ESTADO-PAUSA.md](docs/ESTADO-PAUSA.md) y [docs/PENDIENTES.md](docs/PENDIENTES.md).
- Cómo hacer videos de programas con la calidad de los videos de referencia (proceso, gustos del usuario, trampas):
  [docs/produccion-videos-de-programas.md](docs/produccion-videos-de-programas.md) y la base de conocimiento
  docs/aprendizajes/ (cómo agregarle feedback nuevo: su §4).

## «Dame la liga de un programa» (9-nov-2026)

Pega en el chat la liga de una web app, una página o un repo de GitHub (`https://…`, `www.…` o
`github.com/dueño/repo`) y VideoStudio:

1. **la captura en segundo plano** (barra «Capturando tu app», con Cancelar): pantallas de celular (1170x2532) y
   escritorio, un recorrido grabado cuadro por cuadro (MP4 30 fps), su logo, colores y tipografías
   ([docs/programa.md](docs/programa.md)); los recorridos y las mejores capturas entran como archivos del proyecto
   y su marca queda en el kit del proyecto (`<proyecto>\marca.json`, sin tocar tu kit);
2. **sigue la entrevista con lo que vio**: para quién es, qué deben sentir, qué función presumir, **3 ideas** con
   boceto de una línea para que elijas, formato y fecha. Si el programa pide iniciar sesión, te muestra el formulario
   **«Cuenta de prueba»**: la cuenta va directo a la captura, no la ve la IA y no se guarda;
3. **arma el video** con la plantilla «promo de app» (gancho en el primer segundo, ≤ 15 s si es teaser, cierre con
   el logo), **música original** compuesta a la medida de los cortes si no subiste pista, y ofrece **la voz del
   narrador** (Fish Audio, la mejor de 3 tomas, subtítulos sin etiquetas);
4. **revisa el render final** solo: volumen (LUFS), pico, formato, primer cuadro (que no sea negro), firma del
   logo, duración, y deja una hoja de contacto; si pesa mucho para WhatsApp, ofrece la copia ligera
   ([docs/calidad.md](docs/calidad.md)).

Detalle del flujo, endpoints y la prueba real: [docs/uso-app.md](docs/uso-app.md) §3.1.2.

## Requisitos

| Qué | Versión probada | Obligatorio | Notas |
|---|---|---|---|
| Windows | 11 | sí | Usa DPAPI, rutas y lanzadores de Windows. |
| Python | 3.12.10 (mínimo 3.11) | sí | Python normal del sistema con «Add python.exe to PATH». La app **no usa venv**. |
| ffmpeg + ffprobe | 8.1 (build *full* de gyan.dev) | sí | En el PATH. `winget install Gyan.FFmpeg` o desde Ajustes. El build full trae rubberband (voces) y NVENC. |
| Claude Code CLI | actual | sí (o Codex) | Cerebro de la IA. Cuenta de Claude Pro/Max/Team/Enterprise **de cada persona**. |
| Codex CLI | 0.147 | no | Proveedor alternativo (`DEVEYES_CEREBRO=codex`). Requiere Node 22. |
| Edge o Chrome | el de Windows | para animación | Render headless de escenas animadas (se detecta solo). |
| GPU NVIDIA + CUDA 13 | RTX 3050 | no | NVENC y torch con CUDA aceleran render, separación de voz y análisis. Sin GPU todo corre en CPU. |
| Node.js | 22 | no | Solo si instalas Claude Code o Codex con npm. |

Paquetes de Python (todos en `requirements*.txt`; versiones exactas probadas en
[`constraints-probado.txt`](constraints-probado.txt)):

| Archivo | Para qué | Cuándo |
|---|---|---|
| `requirements.txt`, `requirements-analisis.txt`, `requirements-app.txt` | motor, análisis, interfaz | siempre (iniciar.bat los instala solo si faltan) |
| `requirements-voz.txt` | separar y limpiar voz del micrófono, subtítulos (demucs, torch, faster-whisper) | opcional |
| `requirements-voces.txt` | voces sintéticas (Kokoro, Piper) | opcional |
| `requirements-caras.txt` | detección de caras (MediaPipe, **con `--no-deps`**) | opcional |
| `requirements-captura.txt` | capturar una app desde su liga (Playwright con el Edge del sistema, **sin** `playwright install`) | opcional (sin él solo se leen título, colores y logo) |

La música y los efectos originales (`videostudio/musica_original`) no piden paquetes nuevos (numpy y scipy); con
`numba` instalado el filtro va más rápido (opcional; `DEVEYES_SIN_NUMBA=1` usa el respaldo).

## Instalar en otra PC

```powershell
git clone https://github.com/EmilioUgarte65/dev-eyes-studio.git "Dev-eyes Studio"
cd "Dev-eyes Studio"
# 1) Python 3.12 si no está:   winget install Python.Python.3.12   (y abre una consola nueva)
# 2) Dependencias (base; agrega -GPU -Voz -Voces -Caras según lo que vayas a usar):
powershell -ExecutionPolicy Bypass -File scripts\instalar.ps1
# 3) Arrancar:
.\iniciar.bat
```

También funciona sin el paso 2: `iniciar.bat` instala los paquetes base si faltan y **⚙ Ajustes › Dependencias**
instala el resto (ffmpeg, voz, caras, Git, Node, Claude Code) con un botón.

**4) Iniciar sesión en la IA (obligatorio en cada PC).** En **⚙ Ajustes › Claude Code**: *Detectar* → *Instalar* →
*Iniciar sesión* (cuenta de Claude de esa persona) → *Probar conexión*. Si usas Codex, ejecuta `codex login` en
esa PC. Las sesiones y claves **no se copian** entre PCs (ver «Perfil de usuario»).

**Modelos de IA locales**: no están en el repo; se descargan solos la primera vez a `.cache\` (o a la caché de
HuggingFace/torch del usuario): voces Kokoro (~190 MB) y Piper (`python -m videostudio.voces descargar todo`),
MediaPipe `face_landmarker.task`, demucs htdemucs (~80 MB), faster-whisper, CLIP, ViTPose. Necesita internet la
primera vez.

## Configuración

- Lo normal se configura en la app (**⚙ Ajustes**) y se guarda **por usuario de Windows** en
  `%APPDATA%\DevEyesStudio\` (fuera del repo).
- Variables de entorno opcionales: copia [`.env.example`](.env.example) como `.env` y descomenta lo que necesites;
  `iniciar.bat` lo carga al arrancar (`.env` no se versiona). Ninguna es obligatoria.
- Opciones del lanzador: `iniciar.bat --puerto 8766`, `iniciar.bat --sin-navegador`. La API queda en
  `http://127.0.0.1:8765/api/docs`.
- Servicios externos (todos opcionales salvo el cerebro): Claude Code (sesión del usuario) o Codex; OpenAI API
  (`OPENAI_API_KEY`, proveedor `openai` y fondos con IA); ElevenLabs (voces de pago); **Fish Audio** (la narradora
  de las promos). Las claves se escriben en Ajustes y se guardan cifradas con DPAPI.
- **Voz Fish Audio** ([docs/voces.md](docs/voces.md) §9): en **Voces › Motores › Fish Audio** pega la llave,
  actívalo y «Probar llave» (se guarda con DPAPI en `fish.key`; también vale `DEVEYES_FISH_KEY` o, como respaldo,
  `el archivo de `DEVEYES_FISH_RESPALDO`` campo `fish_api_key`). Con la llave, la voz `narrador_fish` (la voz que elija el usuario) pasa a ser la
  **predeterminada** para narrar: la IA la ve en su lista de voces, pone la emoción por frase (`[excited]`,
  `[shouting]`…) y la app elige la mejor de 3 tomas con whisper (~45 s por frase la primera vez). Sin llave se usa
  Kokoro (local). El modelo `s2.1-pro-free` es de uso justo para pruebas: confirma tu plan si publicas mucho.
- **Música original**: si el proyecto no trae pista (o pides «música original»), la app compone una a la medida de
  los cortes (energética, épica, juego, alegre, suave o tecno según el brief) en `<proyecto>\audio\`; ver
  [docs/musica-original.md](docs/musica-original.md). **Escúchala antes de publicar**: está medida, no oída.
- **Revisión de calidad**: cada render final deja `salidas\final.qa.json` (LUFS, pico, formato, primer y último
  cuadro, duración, peso) y `ia\revision\final_hoja.jpg`; el chat y Exportar › Revisión de calidad la muestran
  ([docs/calidad.md](docs/calidad.md)).

## Qué NO está en el repo

- `.cache\` (modelos, proxies, render temporal) y `salidas\` (demos renderizadas): se regeneran. Están en
  `.gitignore`.
- `proyectos\*\salidas\final.mp4`: render final, se vuelve a exportar desde el editor.
- Logs: `%LOCALAPPDATA%\DevEyesStudio\logs`.

### Tus proyectos y medios

`proyectos\` se queda en tu PC: no se sube. Para llevar un proyecto a otra PC usa Biblioteca › Buscar › **Consolidar** (copia
sus archivos dentro del proyecto) y copia su carpeta. Si al abrirlo falta un archivo, el editor ofrece **Buscar el archivo**.
Los personajes con huesos que crees quedan en `assets\rigs\` y tampoco se suben.

## Perfil de usuario (llevar tus ajustes a otra PC)

Todo lo personal vive en `%APPDATA%\DevEyesStudio\`:

| Ruta | Contenido | ¿Portable? |
|---|---|---|
| `config.json`, `perfiles.json`, `plugins.json`, `cerebro.json` | ajustes, perfil activo, carpetas de plugins, proveedor de IA | sí (revisa rutas de carpetas) |
| `perfiles\<id>\perfil.json`, `prefs.json`, `estilo.json` | nombre/color/PIN (hash), espacio de trabajo, perfil de estilo | sí |
| `perfiles\<id>\plugins\`, `plantillas\`, `marca\`, `fondos\`, `voces\` | plugins personales, plantillas, kit de marca, fondos IA, voces | sí |
| `empresa\` | biblioteca de empresa (kit de marca/plantillas compartidos) | sí (o apúntala a red con `DEVEYES_EMPRESA_DIR`) |
| `claude_token.dpapi`, `openai.key`, `perfiles\<id>\fondos\_*_clave.dpapi` | token de Claude y claves de API **cifradas con DPAPI** | **no**: DPAPI solo descifra en la misma PC y usuario de Windows |
| `perfiles\<id>\voces\elevenlabs.json` campo `clave` | clave de ElevenLabs **en texto plano** | no se exporta |
| `respaldos\` | zips automáticos de la app (incluyen los archivos de claves) | no se exporta; no los compartas |

Exportar e importar **sin claves ni sesiones** (cierra la app antes de importar):

```powershell
# En la PC de origen (crea perfil_deveyes_<PC>_<fecha>.zip en la carpeta actual):
powershell -ExecutionPolicy Bypass -File scripts\exportar_perfil.ps1
# En la PC nueva (respalda lo que hubiera en respaldos\ y combina):
powershell -ExecutionPolicy Bypass -File scripts\importar_perfil.ps1 -Zip .\perfil_deveyes_PC_20261009_1200.zip
```

Después de importar: **inicia sesión de nuevo** en Claude Code (Ajustes › Claude Code) o en Codex
(`codex login`), vuelve a escribir las claves de API que uses (OpenAI, ElevenLabs, fondos) en Ajustes y revisa la
carpeta de proyectos si en la otra PC era distinta (el importador avisa). Los zips `perfil_*.zip` contienen datos
personales: no los subas al repo (están en `.gitignore`).

## Pruebas

`videostudio` es un paquete de espacio de nombres, así que `unittest discover` no lo recorre; corre cada módulo:

```powershell
Get-ChildItem videostudio -Recurse -Filter 'test_*.py' | Where-Object FullName -notmatch '__pycache__' | ForEach-Object {
  $m = ($_.FullName.Substring((Get-Location).Path.Length + 1) -replace '\.py$', '') -replace '\\', '.'
  python -W ignore -m unittest $m
}
```

Resultado al 9-nov-2026 en la PC de desarrollo (con `APPDATA` aislado): 46 módulos, 566 pruebas, todas OK (6
omitidas por dependencias opcionales), ~5 min. Las 3 pruebas de
`animacion.tests.test_animacion.TestRender` necesitan lanzar Edge/Chrome headless (fallan si el navegador no puede
abrirse en ese entorno) y las de navegador de `programa.tests.test_programa` se saltan sin Edge/Playwright.

**Ojo con `APPDATA` aislado** (para no tocar tu perfil real): Python deja de ver los paquetes instalados con
`--user` (scipy…); agrega `$env:PYTHONUSERBASE = "$env:USERPROFILE\AppData\Roaming\Python"`. La integración de
«dame la liga» tiene su prueba: `python -W ignore -m unittest videostudio.chat.tests.test_programa` (CLI simulado,
sin red ni tokens).

## Problemas comunes

- **«No encontré Python 3.11 o posterior»**: instala Python 3.12 con «Add python.exe to PATH» y abre `iniciar.bat`
  de nuevo.
- **ffmpeg falta o es viejo**: Ajustes › Dependencias › Instalar (usa `winget install Gyan.FFmpeg`). Si winget
  lo instaló pero la consola es vieja, reinicia la app.
- **La IA no responde / «no hay sesión»**: Ajustes › Claude Code › Iniciar sesión y Probar conexión. Cada PC
  necesita su propia sesión.
- **«Falta el archivo de la fuente…»**: ver «Cómo reconectarlos» arriba.
- **Puerto ocupado**: el lanzador usa el siguiente libre, o fuerza uno con `iniciar.bat --puerto 8766`.
- **mediapipe rompe opencv**: instálalo solo con `--no-deps` (ver `requirements-caras.txt`).
- **Render lento**: sin GPU NVIDIA se usa libx264 y torch en CPU; es normal que tarde más.

## Derechos

© 2026 EmilioUgarte65. Todos los derechos reservados; ver [LICENSE](LICENSE). Lo de terceros conserva su propia licencia.
