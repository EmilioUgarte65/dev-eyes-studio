# Biblioteca semilla: los mejores efectos, gráficos y sonidos que vienen con VideoStudio

**Fecha:** 9-nov-2026 · **Paquete:** S3 · **Código:** `assets/plugins/de.<id>/1.0.0/` + `videostudio/semilla/` ·
**LUT:** `assets/luts/promos_epicas.cube` · **Pruebas:** `python -W ignore -m unittest videostudio.semilla.tests.test_semilla`

## 1. Qué es

Son 28 elementos del Taller (formato `defx/2`) que vienen con la app. Sirven para dos cosas:

1. **Usarlos tal cual** en cualquier video (con sus parámetros: colores de marca, textos, logo, tiempos).
2. **Enseñarle a la IA cómo se hace bien**: cuando el cerebro crea un efecto o un gráfico nuevo, el Taller le pasa
   2-3 de estos como ejemplo. Por eso marcan la vara de calidad.

Salen de las piezas finales que el usuario aprobó de los videos de referencia (la entrevista v2.1, el tráiler v6 y los teasers de la
campaña: fondo de rayos, títulos con contorno grueso, logo que aterriza con destello, confeti, chispas, monedas, líneas
de velocidad). Nada está amarrado al programa de referencia: los colores, los textos y el logo son **parámetros**.

Reglas de calidad que cumplen todos (las del usuario):

- Movimiento con **anticipación, rebote y asentamiento** (nunca lineal): `eOutBack`, resortes que se asientan.
- Texto con **contorno grueso + sombra dura** (y un segundo contorno en lo importante).
- **Nítido, sin dientes**: los gráficos se dibujan al doble y se bajan premultiplicados; los rayos del fondo miden su
  borde en píxeles.
- **Desenfoque de movimiento** en lo rápido (subcuadros del motor de escenas; muestras promediadas en luz casi lineal
  en los GLSL, para que las estelas no se oscurezcan).
- **Sin campanitas, ding ni fanfarria** (ni al final): golpes cortos, soplos y caída natural.
- **Nunca agranda un logo**: `de.logo_aterriza` lo dibuja a su tamaño nativo o menor.
- **Dentro del área segura de la red** (la de `engine/formatos.py`; Reels: x 6-88 %, y 14-70 %): los textos se centran
  en x = 0.47 con ancho ≤ 76 % y, por defecto, quedan debajo de donde suele ir la cara (altura ≈ 0.57-0.63); las
  partículas (confeti, monedas, líneas) se apagan suave fuera de ella. `"area": "completa"` las deja llenar el cuadro
  (videos sin interfaz encima, horizontales).

## 2. Cómo se usan en un plan

```jsonc
// gráfico HTML (lo compone el compositor por cuadro); tiempo por t_in/dur, por cue o por palabra
{"id": "t1", "elemento": "de.texto_slam@1.0.0", "cue": "c_gancho", "dur": 2.2, "plano": "detras_persona",
 "params": {"texto": "¿YA VISTE|LO NUEVO|DE HOY?", "linea_clave": 1}}
// karaoke: el compositor le pasa los trozos de la línea de palabras
{"id": "kar", "elemento": "de.karaoke_pop@1.0.0", "fuente_texto": "linea", "plano": "texto", "t_in": 0, "t_out": "fin"}
// fondo procedural (desde cero)
{"id": "f", "elemento": "de.fondo_rayos@1.0.0", "t_in": 12.0, "t_out": "fin", "plano": "fondo",
 "params": {"color_centro": "#FF7A1A", "color_borde": "#B3170F"}}
// efecto GLSL en una toma (desde/hasta en s de la toma)
{"efecto": "de.fuga_luz@1.0.0", "desde": 3.2, "hasta": 4.0, "angulo": 180, "proteger": 1}
// transición GLSL
"transicion": {"tipo": "de.whip_direccional@1.0.0?direccion=arriba", "dur": 0.35}
// pieza (receta que combina): se expande en gráficos + luz + sonidos
{"id": "p1", "elemento": "de.pieza_golpe_titulo@1.0.0", "cue": "c_gancho", "params": {"texto": "¡ES TUYO!"}}
```

- Los **sonidos** se piden solos: cada elemento declara `eventos_sonido` (p. ej. el slam pide un whoosh al aparecer y
  `de.sfx_golpe` al aterrizar) y el bus de audio los pone en el cuadro exacto (`"sonido": "auto"`, el defecto).
- El LUT va en el look: `"cuadro": {"defectos": {"look": {"lut": "assets/luts/promos_epicas.cube"}}}`.
- Cuadro 0 limpio (regla de la entrevista v2.1): no pongas un flash ni una fuga de luz en el primer cuadro del video.

## 3. Catálogo

Miniaturas en `assets/plugins/<id>/1.0.0/miniatura.png` y vista previa en `preview.mp4` (540×960; las de sonidos y
piezas traen audio). Costo = ms por cuadro a 1080×1920 (GLSL: pasada de GPU; HTML: dibujo en la página a 2×).

### 3.1 Efectos, transición y fondo (GLSL, libplacebo)

| Elemento | Tipo | Para qué sirve | Miniatura |
|---|---|---|---|
| `de.fuga_luz` | efecto | Light leak cálido (ámbar, magenta, rojo) que barre el cuadro; remates, cambios de tema. Protege la cara si le das `proteger` | `assets/plugins/de.fuga_luz/1.0.0/miniatura.png` |
| `de.bloom` | efecto | Resplandor de las luces altas (solo el exceso; no lava los blancos); logo, chispas, escenas brillantes | `assets/plugins/de.bloom/1.0.0/miniatura.png` |
| `de.grano_pelicula` | efecto | Grano orgánico de cine (más en medios tonos); acabado final de todo el video | `assets/plugins/de.grano_pelicula/1.0.0/miniatura.png` |
| `de.flash` | efecto | Flash de 2-3 cuadros con caída y quemado de exposición; cortes y golpes (al inicio o en cada golpe) | `assets/plugins/de.flash/1.0.0/miniatura.png` |
| `de.whip_direccional` | transición (+ variante efecto) | Barrido de cámara con desenfoque real; cambio rápido de toma o de tema | `assets/plugins/de.whip_direccional/1.0.0/miniatura.png` |
| `de.zoom_blur` | efecto | Desenfoque radial con empujón (zoom-through) antes/después de un corte o al golpe | `assets/plugins/de.zoom_blur/1.0.0/miniatura.png` |
| `de.glitch_rgb` | efecto | Separación RGB que se apaga en 3-6 cuadros + bandas y bloques; golpes digitales, errores | `assets/plugins/de.glitch_rgb/1.0.0/miniatura.png` |
| `de.fondo_rayos` | fondo | Fondo de marca con rayos que giran, resplandor y motitas; firma, presentaciones, videos desde cero | `assets/plugins/de.fondo_rayos/1.0.0/miniatura.png` |

### 3.2 Gráficos (HTML/canvas, motor de escenas)

| Elemento | Para qué sirve | Miniatura |
|---|---|---|
| `de.texto_slam` | Título que llega grande y golpea, renglón por renglón (separa con `\|`), con la palabra clave en oro; ganchos y remates | `assets/plugins/de.texto_slam/1.0.0/miniatura.png` |
| `de.texto_pop` | Texto corto o pastilla que hace pop (ESTE LUNES, +50 PUNTOS) | `assets/plugins/de.texto_pop/1.0.0/miniatura.png` |
| `de.karaoke_pop` | Subtítulo karaoke de 2-4 palabras, palabra dicha en color, claves en oro | `assets/plugins/de.karaoke_pop/1.0.0/miniatura.png` |
| `de.titulo_pregunta` | Pregunta o remate grande sobre una banda diagonal; puede ir detrás de la persona | `assets/plugins/de.titulo_pregunta/1.0.0/miniatura.png` |
| `de.confeti` | Confeti con física (explosión, lluvia o cañones) | `assets/plugins/de.confeti/1.0.0/miniatura.png` |
| `de.destellos` | Chispas de 4 puntas: ráfaga, anillo o titilar alrededor de algo | `assets/plugins/de.destellos/1.0.0/miniatura.png` |
| `de.monedas` | Monedas que saltan y caen girando en 3D (premios, dinero, puntos) | `assets/plugins/de.monedas/1.0.0/miniatura.png` |
| `de.lineas_velocidad` | Líneas de anime alrededor del sujeto o rayas de lado | `assets/plugins/de.lineas_velocidad/1.0.0/miniatura.png` |
| `de.logo_aterriza` | El logo cae, se aplasta, brilla (destello recortado a su forma); firma | `assets/plugins/de.logo_aterriza/1.0.0/miniatura.png` |
| `de.telefono` | Teléfono flotante con capturas de pantalla, giro 3D, cambio de pantalla y acercamiento | `assets/plugins/de.telefono/1.0.0/miniatura.png` |
| `de.notificacion` | Notificación push que baja, vibra y brilla | `assets/plugins/de.notificacion/1.0.0/miniatura.png` |
| `de.contador` | Número que cuenta como odómetro con golpe final y etiqueta | `assets/plugins/de.contador/1.0.0/miniatura.png` |

### 3.3 Sonidos (recetas de `musica_original`, sin archivos descargados)

| Elemento | Qué suena | Ancla | Miniatura |
|---|---|---|---|
| `de.sfx_whoosh` | Soplo que cruza (entradas, whips, barridos) | su centro | `assets/plugins/de.sfx_whoosh/1.0.0/miniatura.png` |
| `de.sfx_golpe` | Golpe seco grave + retumbe corto (aterrizajes, cortes fuertes) | 0 | `assets/plugins/de.sfx_golpe/1.0.0/miniatura.png` |
| `de.sfx_monedas` | Clics metálicos escalonados con brillo agudo, sin cola | 0 | `assets/plugins/de.sfx_monedas/1.0.0/miniatura.png` |
| `de.sfx_brillo` | Soplo que sube con un velo de granitos (destello de logo); no es campanita | su pico | `assets/plugins/de.sfx_brillo/1.0.0/miniatura.png` |
| `de.sfx_pop` | Pop de burbuja (algo que aparece) | 0 | `assets/plugins/de.sfx_pop/1.0.0/miniatura.png` |

### 3.4 Piezas (recetas que combinan; cero código)

| Elemento | Qué arma | Miniatura |
|---|---|---|
| `de.pieza_golpe_titulo` | Slam cuyo primer renglón aterriza EN el cue + flash + retumbe grave | `assets/plugins/de.pieza_golpe_titulo/1.0.0/miniatura.png` |
| `de.pieza_sticker` | Lo que va con el congelado tipo sticker (whoosh, flash, líneas, chispas, pastilla con la frase). El congelado en sí va en `toma.cuadro.persona.freeze` en el mismo cue | `assets/plugins/de.pieza_sticker/1.0.0/miniatura.png` |
| `de.pieza_logo_final` | Firma: fondo de rayos + logo que aterriza en el cue + destello + chispitas; golpe y soplo, sin campanitas | `assets/plugins/de.pieza_logo_final/1.0.0/miniatura.png` |

## 4. Verificar la biblioteca

```python
from videostudio import semilla
r = semilla.verificar_todo()                       # valida + prueba + critica los 28 (tarda ~30 min con crítica IA)
r["resumen"]                                       # {n, validos, aprobados, puntaje_min, puntaje_medio, faltan}
semilla.verificar_todo(["de.flash"], W=540, H=960) # uno solo, rápido
```

- Usa `taller.validar`, `taller.probar` (sobre una **copia** de la carpeta: el repo no se ensucia) y
  `critico.revisar_elemento`. Si el Taller o el crítico no están, marca el elemento como omitido.
- En los GLSL el costo que se le da al crítico es el medido en GPU (está en el manifest, `costo`); el de la tubería
  por cuadro de `probar` queda como `ms_cuadro_p95_tuberia`.
- `escribir_critica=True` guarda el puntaje en el manifest (`critica`, campo que no cambia la huella).

## 5. Cambiar o agregar

- Una versión instalada **no cambia nunca**: para mejorar un elemento se crea `1.1.0` (otra carpeta); los planes que
  guardaron `@1.0.0` se siguen viendo igual.
- Para algo que no existe (una gráfica de barras, una caja registradora…) se usa el Taller (`crear`): la IA lo escribe
  tomando estos elementos como ejemplo. Gráficas de barras, infografías y caja registradora **no** están aquí a
  propósito: son la prueba de que el Taller sabe crear.

## 6. Límites conocidos

- La variante de efecto del whip (`efecto.glsl`, campo `variante_efecto` del manifest) necesita que el Taller la
  registre como efecto; mientras tanto el whip se usa como transición.
- El karaoke espera los tiempos de `trozos` en segundos locales del elemento (desde su `t_in`).
- Sin `logo` el logo que aterriza dibuja un emblema de muestra; sin `pantalla` el teléfono muestra una pantalla de
  muestra genérica (tarjetas grises). Ninguna trae datos ni caras reales.
- Los sonidos están medidos (pico −1 dBFS, colas cortas), no escuchados por una persona.
