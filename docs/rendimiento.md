# Rendimiento del motor y la exportación (5-oct-2026)

Laptop i5-12450H (8 núcleos / 12 hilos) + RTX 3050 Laptop (4 GB, driver 591.59), ffmpeg 8.1 full.
Prueba: `ejemplos/trailer_v2_1.plan.json` (81 s, 1920x1080@30, 73 tomas, 35 overlays) y la copia de
`Prueba_de_fuego_2_OBRA_MAESTRA` (80 s, 5 escenas animadas) para la exportación.

> Ojo con los números: la laptop la compartían, mientras medía, otros 8 agentes (pruebas, renders, VS Code, Teams):
> carga de 33-73 % ANTES de empezar cada medición. Las mediciones finales se hicieron con 25-30 % de carga previa. En la máquina libre
> los tiempos son menores (el 29-sep, sin carga, el render en frío de la versión anterior tardaba 128.5 s; hoy, con
> carga, 291 s).

## Antes y después

| Caso | Antes (motor del 30-sep) | Después |
|---|---|---|
| Render final en frío (caché vacía) | 291 s con carga (128.5 s sin carga, 29-sep): tomas 105 s, unión 42 s, audio 138 s*, PNG 5 s, final 26-115 s | **48.7 s** (carga 25-30 %): tomas 27 s (8 en paralelo, NVENC), racimos +5 s, segmentos +15 s; audio 21 s y PNG 0.8 s en paralelo |
| Tras cambiar un texto | 21.3 s sin carga (1 PNG + pasada final completa de 81 s) | **5.3 s** (1 PNG + 1 segmento de 8 s + unión sin recodificar) |
| Tras cambiar el zoom de una toma | 66 s sin carga (toma + base completa + final) | **7.6 s** (1 toma + 1 racimo + 1 segmento) |
| Sin cambios | 0.0 s | 0.4 s (comprueba la caché) |
| Solo tomas (73), libx264 CRF 12 vs NVENC p4 | 78.4 s (6 en paralelo) | **27.6 s** (NVENC, 8 en paralelo) |
| Pasada final (81 s) | 26 s sin carga, 1 proceso | 15 s tras la última toma (10 segmentos en canal) |
| Exportar a Premiere con la caché del render | 145 s (tomas rehechas con libx264, overlays en serie) | **93 s** la primera vez, **52 s** las siguientes |
| Exportar a Premiere en frío (sin render previo) | 284 s (29-sep, otra carga) | 353 s con carga (tomas 160 s, overlays 136 s) |

\* el audio (loudnorm a 192 kHz) es CPU pura; con 8 tomas en paralelo compite por la CPU. Ahora corre en un hilo
aparte, en paralelo con las tomas, y no suma al total.

Metas: final de 80 s < 60 s en frío (**cumplida**: 48.7 s), < 15 s tras un cambio pequeño (**cumplida**: 5.3 s),
Premiere < 90 s (**cumplida con la caché del render en la segunda exportación (52 s); la primera, 93 s**).
SSIM del tráiler contra `salidas/trailer_v2_1_desde_json.mp4`: **0.9927** (meta ≥ 0.98; la versión anterior daba
0.9935 en esta misma máquina: la diferencia es ruido de NVENC). 2430/2430 cuadros, 81.000 s.

## Qué cambió

1. **«h264_nvenc no está disponible; uso libx264»** (`engine/ffmpeg.py`). Causa: `nvenc_disponible()` hacía UNA
   prueba con `lru_cache`; si en ese instante no había sesión NVENC libre (la RTX 3050 de consumo admite 8 sesiones
   simultáneas en TODO el sistema: la app del usuario, otra vista previa u otro programa las usan), el proceso del
   servidor quedaba en libx264 para siempre. Ahora: el «sí» se recuerda, el «no» caduca en 60 s; un semáforo limita
   las sesiones del proceso (`DEVEYES_NVENC_SESIONES`, 6: deja 2 libres); si una codificación falla por sesiones se
   reintenta 2 veces y, si sigue, SOLO ese comando pasa a libx264 (`ffmpeg.a_cpu`) y queda en
   `info["avisos_encoder"]`.
2. **NVENC bien usado**: intermedios (tomas y racimos) con NVENC p4 CQ 12 en Rápida/Normal (antes libx264 CRF 12:
   78 → 28 s las 73 tomas); salida p5 + lookahead + AQ (como antes) en Normal, p2 en Rápida, libx264 en Máxima.
3. **Sin doble codificación en la salida**: la pasada final va por **segmentos** de ~8 s cortados en los bordes entre
   racimos (cortes sin transición); cada segmento lee solo sus racimos, solo los overlays/flashes que lo tocan, y se
   cachea por contenido en `<caché>/final/<clave>.ts`. Se unen con concat **sin recodificar** (stream copy) y el audio
   va en AAC precodificado (`audio/<clave>.m4a`) también por stream copy. Los overlays que empezaron antes del
   segmento se leen desde el cuadro que hace falta (`filtro_final(..., desde=)`), sin generar y tirar lo anterior
   (esto solo bajó la pasada final de 35 a 18 s).
4. **Smart render**: cambia un texto → solo se rehace su PNG y el segmento donde aparece; cambia una toma → la toma,
   su racimo (si tiene transición) y su segmento.
5. **En canal** (`render._canal`): tomas, racimos y segmentos en UN pool; cada racimo arranca en cuanto están sus
   tomas y cada segmento en cuanto están sus racimos y los overlays. Las tomas largas primero.
6. **Audio y overlays en paralelo** con las tomas (hilos aparte). Las escenas animadas (navegador headless) se
   renderizan de 2 en 2, y una escena de más de 40 s usa 4 navegadores (antes 3).
7. **Paralelismo para el i5-12450H**: tomas 8 en paralelo con NVENC (6 con libx264; `DEVEYES_JOBS`), segmentos hasta 4
   (`DEVEYES_JOBS_FINAL`), NVENC 6 sesiones, Vulkan/libplacebo 3 procesos (`DEVEYES_VULKAN_PROCESOS`).
8. **-hwaccel cuda** solo para fuentes de 1440p o más (`DEVEYES_HWACCEL=auto|si|no`): en 1080p o menos la CPU
   decodifica igual de rápido y cada contexto CUDA gasta VRAM. Filtros por GPU: el zoompan (Ken Burns, el costo
   principal de cada toma) no tiene equivalente en GPU en ffmpeg; libplacebo podría hacer el recorte subpíxel por
   cuadro, pero comparte la VRAM con NVENC y cambiaría el aspecto de todas las tomas: queda como siguiente paso.
9. **Vulkan compartido**: un dispositivo por proceso (`plugins.args_vulkan`) y como mucho 3 procesos a la vez.
10. **Exportar a Premiere** reutiliza las tomas del render (mismos intermedios NVENC; antes se rehacían con libx264
    porque la clave de caché era otra) y genera los overlays (PNG + ProRes 4444) en 4 hilos con caché
    `<caché>/export_ov`.
11. **Calidad Rápida / Normal / Máxima** con tiempo estimado (`engine/calidad.py`, `/api/render/presets`,
    `/api/proyectos/{pid}/estimar`); los factores se recalibran solos con cada render
    (`%LOCALAPPDATA%\DevEyesStudio\tiempos_render.json`).
12. **Cola y presets por plataforma** (`engine/lote.py`, tarea `lote`): docs/uso-app.md §7.2 y docs/formatos.md §7.
13. **Cancelar** (`engine/procesos.py`): cada tarea registra sus ffmpeg, navegadores headless y libplacebo; cancelar
    los mata (árbol completo) y desde ese momento la tarea no lanza procesos nuevos. Probado: un render final se
    detiene en ~2 s y no queda ningún ffmpeg; un render con escenas cierra sus navegadores.

## Variables

| Variable | Defecto | Qué hace |
|---|---|---|
| `DEVEYES_CALIDAD_RENDER` | normal | rapida / normal / maxima |
| `DEVEYES_ENCODER` | auto | auto / nvenc / cpu (Ajustes) |
| `DEVEYES_NVENC_SESIONES` | 6 | sesiones NVENC simultáneas de este proceso |
| `DEVEYES_JOBS` / `DEVEYES_JOBS_FINAL` | 8 (NVENC) / 4 | tomas y segmentos en paralelo |
| `DEVEYES_SEGMENTO_S` | 8 | duración objetivo de los segmentos de la pasada final |
| `DEVEYES_HWACCEL` | auto | NVDEC para fuentes ≥ 1440p |
| `DEVEYES_VULKAN_PROCESOS` | 3 | procesos con libplacebo a la vez |

## Pendiente

- Bajar más el render en frío (con la laptop muy cargada, >70 %, sube a 85-120 s): el costo que queda es CPU (zoompan sobre la imagen 2x de cada toma
  y la viñeta de la pasada final). Siguiente paso: zoompan por GPU con libplacebo (recorte subpíxel por cuadro) y
  viñeta precalculada como máscara.
- La primera exportación a Premiere con caché (93 s) gasta ~45 s en codificar overlays ProRes 4444 a pantalla
  completa: se podrían exportar del tamaño del recuadro del texto en vez de 1920x1080.
