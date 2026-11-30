# Calidad de salida: revisión automática, nivel de audio y entrega compatible

Actualizado el 9-nov-2026. Código: `videostudio/engine/qa.py` (medir y corregir audio, hoja de contacto, revisión,
copia para WhatsApp), `engine/audio.py` (`nivelar`), `engine/ffmpeg.py` (`COLA_COLOR`, `args_salida`),
`engine/final.py`, `engine/render.py` (`verificar_audio`), `engine/calidad.py` y `engine/formatos.py` (presets de
WhatsApp). Pruebas: `python -W ignore -m unittest videostudio.engine.tests.test_qa`.

## 1. Por qué existe

Al entregar nuestros videos de referencia falló justo lo que nadie medía:

- un final salió en **yuvj420p** (rango completo) y **el reproductor de Windows no lo abrió**;
- se pidió **-14 LUFS** y se midió **-15.3 / -15.5** (el motor usaba `loudnorm` de una pasada y además restaba
  -1.3 dB de «ganancia final»);
- un **hueco de -28 dB a media frase** solo apareció midiendo el volumen cada 50 ms;
- el vertical se etiquetó `instagram_1x1` porque no había preset de **estado de WhatsApp**;
- piezas de 60 fps a 37 Mb/s eran **demasiado pesadas** para mandarlas por WhatsApp;
- la sonoridad variaba de -11 a -20 LUFS entre piezas.

Ahora el motor entrega bien por defecto y `qa.revisar()` lo comprueba sobre el MP4 terminado.

## 2. Qué revisa `qa.revisar()` y con qué umbral

Gravedad: **error** = no se entrega así (`ok` queda en `false`); **aviso** = conviene revisarlo; **info** = dato útil.

| Código | Gravedad | Cuándo salta | Qué hacer |
|---|---|---|---|
| `archivo_no_existe`, `archivo_ilegible`, `sin_video` | error | no hay archivo, ffprobe no lo lee (MP4 cortado) o no tiene imagen | volver a renderizar |
| `codec_video` | error | el video no es H.264 | exportar en H.264 |
| `perfil_h264` | aviso | perfil distinto de High/Main/Baseline | `-profile:v high` |
| `pix_fmt_yuvj` | error | **yuvj420p** o rango `pc` | el motor ya sale en yuv420p tv; para un archivo ajeno, `qa.copia_whatsapp()` |
| `pix_fmt` | error | cualquier otro que no sea `yuv420p` (yuv444p, 10 bits...) | `-pix_fmt yuv420p` |
| `dimensiones_impares` | error | ancho o alto impar | medidas pares |
| `color_sin_etiquetas` / `color_no_bt709` | aviso | sin etiquetas de color, o distintas de bt709 | exportar con etiquetas bt709 |
| `sin_faststart` | aviso | el índice (`moov`) va después de los datos | re-empaquetar con `-movflags +faststart` |
| `duracion_larga` | error | dura más que `duracion_max` (+0.02 s) | recortar |
| `sin_audio` | aviso | no hay pista de audio | revisar la mezcla |
| `codec_audio` | error | el audio no es AAC | AAC |
| `audio_48k` | aviso | el audio no va a 48 kHz | `-ar 48000` |
| `audio_silencio` | aviso | sonoridad integrada < -50 LUFS | revisar la mezcla |
| `audio_volumen` | aviso (1-2 LU) / error (> 2 LU) | a más de **±1 LU** del objetivo | `qa.corregir_audio()` (sin re-renderizar) |
| `audio_recortado` | error | pico de muestra ≥ -0.1 dBFS | `qa.corregir_audio()` |
| `audio_pico` | error | pico verdadero > **-1 dBTP** | `qa.corregir_audio()` |
| `audio_hueco` | aviso | ventanas de 50 ms que caen **> 20 dB** bajo la mediana de alrededor (1.5 s antes y después) durante **≥ 150 ms**, con audio activo (> -45 dBFS) antes **y** después | escucharlo: si no es pausa a propósito, juntar la música o rellenar |
| `portada_negra` / `portada_vacia` | error en tipos cortos, aviso en el resto | cuadro 0 negro (luma media < 28 y p95 < 44, en RGB) o vacío (energía de bordes < 0.6: un solo color) | empezar con el gancho armado; `proyecto.fundido_entrada = 0` |
| `final_sin_firma` | aviso | el último tramo no se queda quieto **≥ 0.9 s** (la firma del logo pide 1-1.5 s) | dejar el logo fijo ~1 s |
| `peso_whatsapp` | aviso | **> 16 MB** o **> 12 Mb/s** | `qa.copia_whatsapp()` |
| `fps_alto` | info | más de 30 fps | la copia de WhatsApp lo baja a 30 |

**Tipos** (`tipo=`): definen la duración máxima por defecto y si el gancho del cuadro 0 es obligatorio.

| tipo | duración máx. | gancho obligatorio | firma final |
|---|---|---|---|
| `teaser` | 15 s | sí | sí |
| `estado` | 60 s | sí | sí |
| `promo`, `app`, `anuncio`, `reel`, `marketing`, `producto`, `videojuego`, `memes`, `entretenimiento` | — | sí | sí |
| `evento`, `ejecutiva` | — | no | sí |
| `entrevista`, `tutorial`, `educativo` | — | no | no |
| `None` (sin tipo) | — | no | sí (aviso) |

`duracion_max=` manda sobre el tipo. El objetivo de volumen sale de `mezcla.lufs` del `plan.json` del proyecto, o
-14 si no hay plan.

**Cómo se mide el final quieto**: se toman los últimos 2 s a 10 cuadros por segundo, en gris y chicos. Los cuadros
planos (el negro del fundido) no cuentan; cada cuadro se normaliza (media 0, desviación 1) y se compara con el último
cuadro con contenido. Así un fundido a negro sobre el logo cuenta como «quieto».

**Huecos de audio**: RMS de ventanas de 50 ms (mono, 16 kHz). La regla pide audio activo antes y después, así que la
entrada y la caída final a silencio no cuentan. En un video solo de voz, las pausas entre frases pueden salir como
hueco: por eso es aviso, no error.

## 3. Nivel de audio del motor (modo «medido»)

Antes: `loudnorm=I=-14:TP=-1.5:LRA=11` de una pasada (modo dinámico) y luego `volume=-1.3dB` → -15.3 LUFS.

Ahora (`engine/audio.py`):

1. `render_audio` deja la mezcla **sin nivelar** en WAV flotante (no se recorta aunque pase de 0 dBFS); las pistas A
   de `engine/capas.py` también se suman en flotante.
2. `nivelar()` mide la mezcla completa (EBU R128, `ebur128=peak=true`), aplica una **ganancia lineal** al objetivo y
   un **limitador de pico verdadero aproximado** (a 192 kHz, 4 veces la frecuencia) con techo
   `min(true_peak, -1) - 0.5` dB (-2.0 dBTP con el plan por defecto). Mide otra vez y, si el limitador se comió
   volumen, repite (máximo 3 veces). Se cachea por contenido.
3. Al terminar el render (final completo, no vista previa ni rango), `render.verificar_audio()` mide el MP4 (el AAC
   sube el pico hasta ~0.7 dB) y, si quedó a más de 0.5 LU del objetivo o con el pico arriba de `true_peak`, lo
   corrige con `qa.corregir_audio()`: **solo se rehace el audio; el video se copia sin recodificar**.

Resultado medido: objetivo -14 → **-14.0 LUFS** en el MP4. El render anota `audio_nivel` y `audio_medido` en
`info` y en el `.render.json`.

Notas:

- `ganancia_final_db` ya no baja el nivel final en este modo: el objetivo es `lufs`. `lra` tampoco aplica (la
  ganancia es lineal: no comprime la dinámica).
- Para volver al modo de antes: `"mezcla": {"_nivelado": "dinamico"}` en el plan o `DEVEYES_NIVELADO=dinamico`.
- `DEVEYES_QA_AUDIO=0` apaga la medición del MP4 terminado.
- No se usa `loudnorm` en dos pasadas: cuando el pico no cabe, cae solo a modo dinámico y vuelve a fallar el
  objetivo. Ganancia lineal + limitador siempre llega.

## 4. Codificación entregable

Toda salida del motor (final, rango y vista previa) termina así:

- filtro `COLA_COLOR` (`engine/ffmpeg.py`): `scale=in_range=auto:out_range=tv:in_color_matrix=auto:out_color_matrix=bt709,
  format=yuv420p,setparams=range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709`;
- argumentos `args_salida()`: `-pix_fmt yuv420p`, `-profile:v high` (libx264 y NVENC) y
  `-color_range tv -colorspace bt709 -color_primaries bt709 -color_trc bt709`;
- `-movflags +faststart`, AAC a 48 kHz;
- medidas pares: un plan con medidas impares se corrige al cargarlo (aviso «no es par»).

La elección NVENC / libx264 no cambió. Si NVENC no tiene sesión libre y cae a libx264, se conserva el perfil High.

**Por qué se convierte la matriz de color**: lo que VideoStudio pasa de RGB a YUV (imágenes, textos PNG, escenas del
navegador) queda en BT.601 sin etiqueta. Solo etiquetar bt709 movía el verde puro a (0, 215, 0); convirtiendo, sale
(0, 253, 0) y el rojo de marca (226, 37, 37) en 320x180 y en 1920x1080. Una fuente ya etiquetada bt709 (teléfono, OBS)
no se vuelve a convertir. Antes, el HD sin etiqueta se veía con ese corrimiento en Windows y en los navegadores (que
asumen bt709 para HD): ahora los colores de marca salen exactos en todos lados.

## 5. Hoja de contacto (`qa.hoja_contacto`)

`n` cuadros (12 por defecto) repartidos por igual: el primero es el cuadro 0 («INICIO») y el último es el último
cuadro («FIN»), cada uno con su tiempo en amarillo. Horizontal: 4 columnas de 240 px; vertical: 6 columnas de 160 px
(~960 px de ancho, 60-150 KB). La revisión la deja en `<proyecto>/ia/revision/<nombre>_hoja.jpg` para que la IA la
mire con `Read` (~500-700 tokens de imagen).

## 6. WhatsApp: estado y copia ligera

| Preset | Dónde | Qué hace |
|---|---|---|
| `whatsapp_estado` | `engine/formatos.py` (zonas) + `engine/calidad.py` (codificación) | 1080x1920, zonas del estado (barras, foto y nombre arriba ~10 %; «Responder» abajo ~12 % y el texto de quien publica encima), 30 fps, techo 8 Mb/s, AAC 128k |
| `whatsapp_ligero` | `engine/calidad.py` | formato del proyecto, techo 7 Mb/s y ≤ 16 MB, 30 fps, AAC 128k (15 s caben a 1080p) |
| `whatsapp` (ya existía) | `engine/calidad.py` | «720p» = **lado corto** 720 (720x1280 en vertical; antes bajaba a 404x720), ≤ 16 MB, 30 fps |

Para un MP4 ya hecho, sin volver a renderizar:

```python
from videostudio.engine import qa
r = qa.copia_whatsapp("salidas/final.mp4")      # → salidas/final.whatsapp.mp4
# {ok, salida, mb, mbps_video, ancho, alto, fps, audio, avisos}
```

libx264 High yuv420p tv bt709, CRF 20 con techo de tasa (≤ 7 Mb/s y lo que quepa en 16 MB), 60 fps → 30 fps, AAC 128k
48 kHz, faststart. Si para caber hace falta bajar de 3 Mb/s, el lado corto baja a 720 px. Si el AAC sube el pico
arriba de -1 dBTP, se corrige el audio de la copia.

## 7. Cómo leer el reporte

`<proyecto>/salidas/final.qa.json`:

```json
{
  "ok": true,
  "archivo": "…/salidas/final.mp4",
  "tipo": "teaser",
  "problemas": [
    {"codigo": "final_sin_firma", "gravedad": "aviso",
     "mensaje": "El final solo se queda quieto 0.4 s; la firma del logo pide 1-1.5 s quieto.",
     "sugerencia": "Deja el logo fijo al menos 1 s antes de terminar."}
  ],
  "medidas": {
    "duracion": 14.8, "ancho": 1080, "alto": 1920, "fps": 30, "codec_video": "h264", "perfil": "High",
    "pix_fmt": "yuv420p", "color_range": "tv", "color_space": "bt709", "faststart": true, "mb": 9.6, "mbps": 5.2,
    "audio": {"codec": "aac", "sample_rate": 48000, "canales": 2, "kbps": 256},
    "objetivo_lufs": -14, "lufs_i": -14.0, "lra": 4.1, "tp": -1.6, "max_db": -1.7, "huecos": [],
    "portada": {"luma": 121.0, "luma_p95": 225.1, "bordes": 8.28, "negra": false, "vacia": false},
    "final": {"quieto_s": 0.4, "negro_s": 0.0, "cuadros": 20}, "whatsapp_ligera_conviene": false
  },
  "hoja": "…/ia/revision/final_hoja.jpg", "hoja_rel": "ia/revision/final_hoja.jpg",
  "qa_json": "…/salidas/final.qa.json"
}
```

`qa.resumen_texto(r)` (3-8 líneas para el chat):

```
Revisión de final.mp4: lista para entregar (1 cosa(s) por revisar).
Video: 1080x1920 · 30 fps · 14.8 s · H.264 yuv420p · 9.6 MB (5.2 Mb/s).
Audio: -14.0 LUFS (objetivo -14), pico -1.6 dBTP, sin huecos.
Revisar: El final solo se queda quieto 0.4 s; la firma del logo pide 1-1.5 s quieto. Deja el logo fijo al menos 1 s antes de terminar.
Hoja de contacto: ia/revision/final_hoja.jpg
```

Orden de los problemas: errores, avisos, info. `huecos` es `[[t0, t1, nivel_db], …]` (nivel RMS medio del hueco en
dBFS); `huecos_detalle` agrega el nivel de alrededor y la caída.

## 8. Contrato para otros módulos

```python
from videostudio.engine import qa
qa.revisar(ruta_mp4, carpeta_proyecto, *, tipo=None, duracion_max=None, objetivo_lufs=None, hoja=True, guardar=True) -> dict
qa.resumen_texto(resultado) -> str
qa.medir_audio(ruta) -> {lufs_i, lra, tp, max_db, mean_db, huecos, huecos_detalle, duracion, hay_audio}
qa.sonoridad(ruta) -> {lufs_i, lra, tp, umbral, max_db, mean_db, hay_audio}      # una sola decodificación
qa.corregir_audio(ruta_mp4, objetivo_lufs=-14, pico_dbtp=-1.0, *, salida=None, tolerancia_lu=1.0, kbps=None) -> dict
qa.hoja_contacto(ruta, salida_jpg, n=12) -> str
qa.copia_whatsapp(ruta_mp4, salida=None, *, mb_max=16, mbps_max=7, fps_max=30, audio_kbps=128) -> dict
```

Nada de esto usa red ni tokens. `revisar` nunca cambia el video; `corregir_audio` y `copia_whatsapp` escriben a un
temporal, lo validan con ffprobe y luego lo renombran (un MP4 cortado nunca reemplaza al bueno). Todos los ffmpeg se
registran en la tarea actual (`engine/procesos.py`), así que se cancelan con el render.

Para enganchar la revisión al render del proyecto (lo hace el integrador en `pipeline/pasos.render()`, justo
después de `_render(...)`): `qa.revisar(proy.salida(preview), proy.carpeta, tipo=<tipo_video>)` y guardar
`qa.resumen_texto(...)` en el evento del chat.

## 9. Pruebas

`python -W ignore -m unittest videostudio.engine.tests.test_qa` (19 pruebas, ~25 s, medios sintéticos de 160x90 con
lavfi): yuvj420p detectado, hueco de 300 ms detectado (y el algoritmo con casos límite), cuadro 0 negro (error en
teaser, aviso sin tipo), volumen corregido a -14 ±1 LU con pico ≤ -1 dBTP **sin recodificar el video** (MD5 del video
igual), hoja de contacto, medidas impares, duración máxima, faststart, archivo roto, copia de WhatsApp (60 → 30 fps,
yuv420p tv), y del motor: render con fuente de rango completo → yuv420p tv bt709 High + -14 LUFS, medidas impares
corregidas, «720p» como lado corto, presets de WhatsApp y modo dinámico disponible.

## 10. Límites conocidos

- Las zonas del estado de WhatsApp son aproximadas (WhatsApp no publica guía): compruébalas con la guía del visor.
- La firma final y el gancho se juzgan por medidas simples (quietud, luma, bordes): no saben si lo que se ve es el
  logo. La hoja de contacto es para que la IA o el usuario lo confirmen.
- En voz sola, las pausas largas entre frases pueden salir como «hueco» (aviso).
- El limitador del nivel medido es de pico verdadero aproximado (sobremuestreo x4); la medición final del MP4 es la
  que manda y corrige lo que falte.
- El cambio de matriz de color hace que, en HD, verdes y rojos se vean un poco más saturados que en los renders
  anteriores (los de antes eran los corridos).

## 11. Ronda 2: el crítico interno usa esta revisión (9-nov-2026)

`qa.revisar` revisa que el MP4 **se pueda entregar** (formato, volumen, cuadro 0, firma). Desde la ronda 2, el
**crítico interno** (`videostudio/critico/`, detalle en [critico.md](critico.md)) revisa además que **se vea bien**
antes de enseñarlo: texto sobre caras, cortes por el borde, negro inicial, huecos sin voz ni movimiento, logo
agrandado, campanitas al final, duración contra lo pedido, voz sobre la música, parpadeo, texto ilegible y video
«plano»; luego pide una crítica visual a Claude, corrige el plan con parches y vuelve a hacer la vista previa (hasta
2 vueltas). `qa.py` no cambió: el crítico lo llama con `hoja=False, guardar=False` y convierte sus problemas en
chequeos:

| problema de `qa.revisar` | chequeo del crítico | gravedad en vista previa | en el final |
|---|---|---|---|
| `audio_volumen`, `audio_pico` | `lufs_tp` | leve (el final se corrige solo, §3) | la de qa (error = grave) |
| `audio_recortado` | `lufs_tp` | grave o media | grave |
| `sin_audio`, `audio_silencio` | `lufs_tp` | media (nunca se entrega mudo) | media |
| `audio_hueco` | `lufs_tp` | leve | leve |
| `portada_negra`, `portada_vacia` | `portada` | grave | grave |
| `final_sin_firma` | `firma_final` | media | media |
| códec, `pix_fmt*`, medidas impares… | `formato` | (no aplica: la vista previa no es entregable) | grave |

La duración la juzga el crítico contra lo **pedido** (cuestionario o `plan.critico.duracion_objetivo`), no solo
contra el máximo del tipo. Informes: `<proyecto>/ia/revision/ronda_<n>/informe.json` (`deveyes-critica/1`), con su
`hoja.jpg`, `tira_<momento>.jpg` y `critica.jpg`; la hoja de `qa.revisar` sigue en `ia/revision/<nombre>_hoja.jpg`.
