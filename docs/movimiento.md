# Movimiento: de una idea a un video, con vista previa al instante

`videostudio/movimiento/` es nuestro motor propio de código a video. Se le da una **pieza** (un JSON corto), enseña la
**vista previa en vivo** en milisegundos y, cuando gusta, la convierte en MP4 con música y efectos originales.

No usa servicios de internet ni cuesta nada. Todo se dibuja en la tarjeta gráfica de la PC.

## 1. Lo más corto

```python
from videostudio import movimiento as mov

pieza = mov.sugerir("Lanzamos Luma, la app que ordena tu día. Agenda, pagos, recordatorios")   # sin IA
print(mov.validar(pieza))                    # [] = todo bien; si no, la lista de qué corregir
html = mov.previa_html(pieza)                # página única: se abre y se reproduce
jpg = mov.previa_imagen(pieza)               # guion gráfico con los tiempos (JPEG)
mov.renderizar(pieza, "video.mp4")           # MP4 final
```

## 2. La pieza

```json
{"formato": "deveyes-movimiento/1", "aspecto": "9:16", "estilo": "producto",
 "marca": {"nombre": "Luma", "color": "#6C4DFF", "color2": "#FF7AB6", "logo": "logo.png"},
 "escenas": [
  {"titulo": "Tu día, *en orden*", "sub": "Sin mensajes perdidos"},
  {"tipo": "imagen", "titulo": "Todo en una pantalla", "imagen": "captura.png"},
  {"titulo": "Así de fácil", "items": ["Agenda", "Cobra", "Recuerda"]},
  {"valor": 87, "sufijo": "%", "etiqueta": "menos citas perdidas"},
  {"tipo": "cierre", "titulo": "Empieza hoy", "cta": "luma.app"}]}
```

**Arriba:** `aspecto` (9:16, 1:1, 16:9, 4:5) · `fps` (30) · `marca` (nombre, color, color2, logo) · `estilo` para toda la
pieza · `musica` (true, false o un estilo de música) · `sfx` (true/false) · `bpm` · `energia` (0 calmado … 1.5 al máximo).

**Cada escena** (el tipo se deduce de lo que trae):

| Tipo | Campos | Qué hace |
|---|---|---|
| titulo | `titulo`, `sub`, `antetitulo` | texto protagonista |
| lista | `items` (1 a 6, texto o `{titulo, texto}`), `titulo` | tarjetas escalonadas |
| numero | `valor`, `prefijo`, `sufijo`, `etiqueta` | los dígitos ruedan hasta llegar |
| grafica | `datos` [["Ene", 120], …] de 2 a 12, `grafica` barras o linea | gráfica animada |
| imagen | `imagen` (PNG, JPG, WEBP, SVG), `titulo`, `sub` | captura con marco propio del estilo (teléfono 3D en `producto`) |
| cita | `cita`, `autor` | frase textual |
| cierre | `titulo`, `sub`, `cta` | logo, frase y botón |

Además: `*palabra*` la pinta con el acento; `dur` (si no se da, se calcula por lo que hay que leer); `estilo` y
`transicion` distintos para una escena; `acento` "#hex"; `energia`.

Las imágenes son archivos de la PC o `data:`; nunca ligas de internet.

## 3. Estilos

`cinetico`, `liquido`, `producto`, `neon`, `editorial`, `cristal`, `datos`, `vhs`, `papel`, `lujo`, `hype`, `comic`,
`geometrico`, `brutal`. `mov.estilos()` da su ficha, cuándo usarlos, miniatura y muestra de 4 s
(`videostudio/movimiento/muestras/`). Todos aceptan los 7 tipos de escena, los 4 formatos y cualquier color de marca: la
paleta se deriva del color y los textos se ajustan para que siempre se lean.

**Transiciones:** corte, latigo, zoom, liquida, barras, glitch, papel, trama, luz, pagina, mosaico, iris, cinta, cristal,
cubo. Cada estilo ya trae las suyas.

## 4. Vista previa

- `previa_html(pieza)`: **una sola página** sin red, sin `eval`, sin almacenamiento y con su propia CSP. Pesa 100–350 KB
  más las imágenes. Trae reproducir, repetir, barra y sonido (apagado al inicio; es un borrador sintetizado en el
  navegador, la música buena va en el MP4). Funciona como archivo local y dentro de un `iframe sandbox="allow-scripts"`.
  Baja sola la calidad si el equipo es lento.
- `previa_html(None)`: la **plantilla para MCP Apps** (Claude Desktop). Se presenta con `ui/initialize`, avisa su tamaño y
  dibuja la pieza que llega en `ui/notifications/tool-result` (`structuredContent.pieza` o `_meta.pieza`, que debe venir
  de `mov.normalizar(pieza)`).
- `previa_imagen(pieza, n=8)`: guion gráfico JPEG de hasta 200 KB. El navegador queda tibio 2.5 minutos: la primera tarda
  unos segundos, las demás décimas. `mov.calentar()` lo deja listo desde antes; `mov.cerrar()` lo cierra.
- `previa_video(pieza)`: MP4 a 360p.

## 5. Render

`renderizar(pieza, salida, modo="alta", progreso=None)`; modos `rapido` (720), `alta` (1080, 2× de supermuestreo),
`maxima` y `4k`. Entrega H.264 High, yuv420p, bt709 limitado, AAC 48 kHz, faststart, −14 LUFS. Se cancela con
`engine.procesos.cancelar(tarea)`.

Cómo lo logra rápido: el dibujo, el desenfoque de movimiento, el brillo, la conversión de color y la codificación H.264
ocurren **en la GPU** (WebGL2 + WebCodecs). Por la red local solo pasan los datos ya comprimidos. Si la PC no tiene
codificador, los cuadros crudos van a ffmpeg (NVENC o x264) por el mismo servidor. El sonido se sintetiza a la vez, en
otro proceso, y la música queda en caché (`DEVEYES_CACHE/movimiento_musica`).

## 6. Cómo está hecho

| Archivo | Qué hay |
|---|---|
| `web/01_base.js` | curvas, resortes en forma cerrada, ruido, color OKLCH, matrices |
| `web/02_gl.js` | motor WebGL2: figuras nítidas, vidrio, mallas 3D, bloom, acabado, I420 |
| `web/03_texto.js` | texto letra por letra, acomodo óptimo, animadores |
| `web/04_trans.js` | transiciones |
| `web/05_pieza.js` | línea de tiempo, acomodo por formato, desenfoque automático, escenas base |
| `web/estilos/*.js` | los estilos |
| `web/80_reproductor.js` | vista previa y puente MCP Apps |
| `web/90_exportar.js` | hoja de contacto y render |
| `pieza.py` · `catalogo.py` | formato, errores, sugerencias · fichas |
| `paquete.py` | arma la página y el runtime |
| `salida.py` · `sonido.py` | navegador, render · música y efectos |

Regla de oro: todo es **función pura de `t`**. El mismo código se reproduce en vivo o se pide cuadro por cuadro. El
desenfoque de movimiento es real: el motor mide cuántos píxeles recorre lo más rápido de la escena y promedia de 1 a 16
instantes en luz lineal (hasta 24 en `maxima`).

**Agregar un estilo:** copia uno de `web/estilos/`, cambia `id`, `nombre`, `fuentes` (en ese orden), su `paleta`, `fondo`,
`cam`, `ani`, `panel`… (lo que no redefinas sale de `BASE`) y agrégalo en `catalogo.py`. Fuentes: `fuentes/` (todas OFL,
ver `LICENCIAS-OFL.txt`). Regenera muestras con `python -m videostudio.movimiento.muestras_crear`.

**Escena con código propio:** `{"codigo": "export default { iniciar(ctx){…}, dibujar(t){…} }", "dur": 3}`. Mismo contrato y
chequeo que `docs/escenas.md` (sin `import`; three.js está en `ctx.THREE`). Recibe transiciones, brillo y sonido como las
demás.

## 7. Pruebas

```
python -m unittest videostudio.movimiento.tests.test_pieza
set DEVEYES_PRUEBAS_PESADAS=1 && python -m unittest videostudio.movimiento.tests.test_render
```
