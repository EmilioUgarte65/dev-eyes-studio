# Formatos de salida: áreas seguras, texto que siempre cabe, reencuadre y "Crear versión para…"

Actualizado el 9-nov-2026 (estado de WhatsApp y copia ligera, §1, §4 y §7; antes 30-sep-2026). Calidad de la salida
(yuv420p, nivel de audio, revisión automática): `docs/calidad.md`.
Código: `videostudio/engine/formatos.py` (presets, área segura, posiciones y ajuste de
texto), `engine/plan.py` (lo aplica al normalizar), `efectos/camara.py` + `efectos/seguimiento.py` (reencuadre),
`pipeline/formatos.py` (adaptar un plan a otro formato), `pipeline/gusto.py` (reglas de formato para planes nuevos),
`app/static/editor_guias.js` (guías del visor). Pruebas: `python -m unittest videostudio.engine.tests.test_formatos`.

## 1. Plataformas (`proyecto.plataforma`)

Opcional. Si falta se deduce de la proporción: 16:9 o más ancho → `youtube`; 9:16 → `vertical`; 4:5 → `instagram_4x5`;
1:1 → `instagram_1x1`. Alias: `16:9`, `9:16`, `1:1`, `4:5`, `reel`, `feed`, `presentacion`, `estado`…
Márgenes = área segura para textos (izq, arriba, der, abajo, en fracción del cuadro).

| id | Formato | Márgenes | Zonas de interfaz que se evitan | Fuente |
|---|---|---|---|---|
| `youtube` | 1920x1080 | 3.5 % | controles al pausar (abajo 12 %) | EBU R95 / SMPTE ST 2046-1 (acción segura 93 %) |
| `evento` | 1920x1080 | 5 % | — | títulos seguros 90 % (proyectores con sobrebarrido) |
| `vertical` | 1080x1920 | 6 / 14 / 13 / 26 % | pestañas arriba, botones a la derecha, usuario/descripción/música abajo | unión conservadora de TikTok, Reels y Shorts |
| `tiktok` | 1080x1920 | 6 / 9 / 13 / 24 % | "Siguiendo / Para ti", botones, usuario + descripción + música | TikTok Ads Manager, zona segura In-Feed (APROX.) |
| `reels` | 1080x1920 | 6 / 14 / 12 / 30 % | cámara/título, botones, usuario + descripción + audio | Meta, guía de anuncios de Reels: 14 % arriba, 35 % abajo, 6 % lados (APROX.) |
| `shorts` | 1080x1920 | 6 / 9 / 13 / 25 % | búsqueda, botones, título + canal + suscribirse | especificaciones de YouTube Shorts (APROX.) |
| `whatsapp_estado` | 1080x1920 | 6 / 12 / 6 / 18 % | barras de avance + foto, nombre y hora (arriba 10 %), texto de quien publica (82-88 %), «Responder» y reacciones (abajo 12 %); sin botones a los lados | medido sobre la app (Android/iOS 2025-2026); WhatsApp no publica guía (APROX.) |
| `instagram_1x1` | 1080x1080 | 5 % | — (el feed no dibuja encima) | margen de cortesía (APROX.) |
| `instagram_4x5` | 1080x1350 | 5 % | recorte 3:4 de la cuadrícula del perfil (3 % por lado) | APROX. |

APROX. = las plataformas cambian su interfaz con la versión de la app, el idioma y el teléfono; los números salen de
sus guías para anuncios y se redondearon hacia el lado seguro. Compruébalos con la guía del visor.

**Posiciones con nombre** (`pos`): en horizontal son las de siempre (letterbox incluido). En vertical y cuadrado se
reparten dentro del área segura (`y0` + fracción del alto seguro): `barra_superior` 5 %, `arriba` 12 %,
`tercio_superior` 28 %, `centro` = H/2, `tercio_inferior` y `subtitulos` 80 %, `barra_inferior` 90 %, `abajo` 95 %.
Así `barra_inferior` queda ENCIMA de la barra de TikTok/Reels. **Letterbox**: solo en horizontal (en vertical y
cuadrado se ignora con aviso).

## 2. Texto que siempre cabe

Al normalizar cada texto (`cargar_plan`, `normalizar_overlay`, el texto en vivo del editor y las animaciones letra
por letra, que usan el mismo spec):
1. Si la tinta cabe en el ancho seguro simétrico (`ancho_util`) y en el alto seguro, **no cambia nada** (mismo PNG,
   misma caché: `trailer_v2_1` sale idéntico, 35/35 PNG desde caché, SSIM 0.9935 contra la referencia).
2. Si no: ajuste de línea balanceado (minimiza la línea más ancha, sin viudas), preferencia por menos líneas si basta
   reducir ≤ 15 %; máximo de líneas por estilo (`barra`, `clave`, `titulo`, `reels`, `subtitulo`: 2; `presenta`: 1;
   el resto: 3; un estilo puede fijar `lineas`). Los saltos `\n` del usuario se respetan.
3. Luego reduce el tamaño hasta el mínimo legible (3.5 % del lado corto, 38 px en 1080) y, si ni así cabe, sigue
   reduciendo (nunca se sale del cuadro) y agrega el aviso "texto demasiado largo para <plataforma>".
4. Coloca el centro para que la tinta quede dentro del área segura (vertical/cuadrado, y textos ajustados en
   horizontal); en horizontal sin ajuste solo corrige lo que se sale claramente del cuadro. En vertical/cuadrado las
   imágenes más anchas que el área segura se reducen.
5. Grupos `linea` que no caben: aviso (en vertical/cuadrado conviene apilarlos; "Crear versión para…" lo hace).

**Tamaños relativos**: `engine.plan.estilos_base(W, H)`. 1920x1080 = los de siempre; otro horizontal escala por
alto/1080; vertical usa tamaños propios por ancho (barra/acento 150, frase 120, cumbre 170, clave 210, titulo 140,
reels 140, subtitulo 60 en 1080 de ancho) y cuadrado/4:5 otros (120/100/150/190…). Los estilos que el plan declara
mandan, como siempre.

**Estilo reels** (`estilo: "reels"`, contorno grueso) y `subtitulo` (caja semitransparente). `resaltar` en el
overlay (`{"palabra": k, "color": "acento"}`, -1 = ninguna) colorea la palabra activa; la pieza base y las resaltadas
tienen la misma geometría y se apilan (lo arma `pipeline/formatos.py`).

## 3. Reencuadre profesional (`{"efecto": "reencuadre", "modo": …}`)

| modo | Qué hace | Cuándo |
|---|---|---|
| `auto` | elige por toma | defecto de gusto y de "Crear versión para…" |
| `pila` | (b) arriba el gameplay completo a lo ancho (HUD incluido), abajo la acción ampliada (`zoom_pila` 1.3) que sigue al sujeto; fondo desenfocado del mismo clip | 2.46:1 o 16:9 → vertical/cuadrado, tomas ≥ 1 s |
| `fondo` | (a) cuadro completo al centro (`posicion: centro`) o arriba (`arriba`, deja panel para títulos) sobre el mismo clip ampliado y desenfocado + (d) inserto ampliado del HUD (`hud`: auto/derecha/centro/izquierda/no) | textos clave al centro, tomas cortas |
| `seguir` | (c) recorte a pantalla completa que sigue al sujeto | acción centrada |
| `mixto`, `centro` | los de antes | — |

Seguimiento (`seguimiento.trayectoria`): anticipación (`anticipacion` 0.3 s), zona muerta del 12 % (sin temblores),
límite de velocidad (`velocidad_max` 0.35 anchos/s, pasada hacia delante y hacia atrás: los movimientos grandes
empiezan antes en vez de dar tirones) y suavizado. El HUD se detecta solo (`seguimiento.detectar_hud`: píxeles con
detalle que no cambian en la franja superior a lo largo de la grabación; cacheado por archivo) y (1) no arrastra a la
cámara, (2) el inserto solo aparece si esa toma lo muestra (`hud_visible`: no en menús ni cinemáticas).

`auto`: proporción r = fuente/salida. r ≤ 1.9 → `seguir` si la acción cabe, si no `fondo`. r ≤ 3.3 (16:9 → 9:16),
acción compacta y centrada, toma ≤ 2 s y en gameplay → `seguir`. Si no: `pila` (≥ 1 s) o `fondo`. Con 2.46:1 → 9:16
nunca recorta directo. El letterbox cinematográfico queda solo para 16:9.

## 4. "Crear versión para…" (`pipeline/formatos.py`)

```python
from videostudio.pipeline.formatos import crear_version, crear_version_proyecto
plan_916, cambios = crear_version(plan, "9:16", plataforma=None)       # "9:16" | "1:1" | "4:5" | "16:9"
r = crear_version_proyecto(Proyecto(carpeta), "9:16", "tiktok")        # guarda versión nueva y la vuelve actual
plan_estado, _ = crear_version(plan, "whatsapp_estado")                # una plataforma vale como formato (9:16)
```

`formato_de("whatsapp_estado")` → `("9:16", "whatsapp_estado")`: el formato puede ser un id de plataforma (o su alias,
p. ej. `estado`) y entonces se usa su proporción y sus zonas seguras.

Cuadro y plataforma nuevos, sin letterbox ni posiciones en px; reencuadre por toma (`fondo` donde hay texto clave al
centro, `auto` en el resto); cámara suave (zoom ≤ 1.06) para no recortar el HUD; estilos a los tamaños del formato;
frases largas en pantallas de 2-3 palabras (4 en cuadrado) con la palabra activa resaltada; `barra_inferior` →
`tercio_inferior`; `slam` → `punch` en vertical; grupos `linea` apilados; imágenes, resplandores, márgenes y `dy`
reescalados. Ritmo, música, SFX, flashes y voz no cambian. Las escenas animadas conservan sus coordenadas (aviso).

HTTP: `POST /api/proyectos/{pid}/editor/version_formato {formato, plataforma}` y
`GET /api/editor/formatos?ancho&alto&plataforma` (área segura, zonas y fuentes).

## 5. Editor (`app/static/editor_guias.js`, módulo aparte)

Con "Área segura" encendido dibuja el área de la plataforma (ámbar) y sus zonas de interfaz (rojo); un selector
elige la plataforma (la del video u otra). Los textos cuya tinta (alfa real del PNG) invade una zona o sale del área
se marcan en rojo con el motivo y un aviso en el visor. Incluye el menú "Crear versión para…". Enganche pendiente en
`editor.js`: agregar `"editor_guias.js"` a `cargaModulos` y el ítem del menú Exportar
`["Crear versión para 9:16 / 1:1 / 4:5…", () => ED.guias.menuVersiones(b.left, b.bottom)]` (+ `ED.guias.sinBoton = true`).

## 6. Prueba real (Prueba_de_fuego_2, copia) — `salidas/formatos/`

`plan_9x16.json`, `plan_1x1.json` (hechos con `crear_version_proyecto`), `prueba2_9x16.preview.mp4`,
`prueba2_9x16.mp4` (1080x1920, 80 s), `prueba2_1x1.preview.mp4`, `mosaico_9x16.png`, `mosaico_1x1.png` (8 cuadros) y
`power_up_9x16_despues.png` (el caso de la captura: "Eres mi power-up favorito" ahora en 3 líneas dentro del área
segura, layout pila con el HUD completo). 42/42 textos del 9:16 y 32/32 del 1:1 con la tinta dentro del área segura.

## 7. Cola de render por plataforma (5-oct-2026)

`engine/lote.py` + `engine/calidad.py`: varias versiones del mismo plan de un jalón (16:9, 9:16, 1:1 y presets de
YouTube, Shorts, TikTok, Reels, Instagram 1:1, LinkedIn, WhatsApp, estado de WhatsApp, WhatsApp ligera y pantalla de
evento: formato vía `crear_version`, LUFS, audio, fps máximo, tope de bitrate/peso; «evento» fuerza calidad Máxima).
API: `POST /api/proyectos/{pid}/tareas/lote {trabajos: [...]}` (docs/uso-app.md §7.2). Todas comparten la caché.

**WhatsApp (9-nov-2026)** — el vertical de los videos de referencia se tuvo que etiquetar `instagram_1x1` porque no había preset de
estado, y el preset `whatsapp` bajaba el vertical a 404x720:

| id (`engine.calidad.PLATAFORMAS`) | Formato | Video | Audio | Para qué |
|---|---|---|---|---|
| `whatsapp_estado` | 9:16 1080x1920, zonas del estado (§1) | 30 fps máx., techo 8 Mb/s | AAC 128k, -14 LUFS | publicarlo como estado |
| `whatsapp_ligero` | el del proyecto | 30 fps máx., techo 7 Mb/s y ≤ 16 MB (15 s a 1080p ≈ 13 MB) | AAC 128k, -14 LUFS | mandarlo por chat |
| `whatsapp` | el del proyecto, «720p» = lado corto 720 (720x1280 en vertical) | 30 fps máx., ≤ 16 MB | AAC 128k | piezas largas |

`fps_max` baja los planes de 60 fps a 30 (pesan la mitad). Cuando una plataforma tiene techo de tasa y de peso, manda
el más bajo. Para un MP4 ya renderizado sin volver a renderizar: `engine.qa.copia_whatsapp(mp4)` (docs/calidad.md §6).
Toda salida del motor es H.264 High, yuv420p rango tv, bt709, faststart, AAC 48 kHz (docs/calidad.md §4).
