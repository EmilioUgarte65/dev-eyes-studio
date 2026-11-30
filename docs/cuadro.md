# Compositor por cuadro (`videostudio/cuadro/`)

El motor de siempre arma cada toma con filtros de ffmpeg (zoom y paneo con `zoompan`). Eso sirve para cortar,
acercar y poner textos encima, pero no alcanza para lo que tienen las piezas finales de los videos de referencia: cámara que sigue
la cara, texto **detrás** de la persona, freeze tipo sticker, luces que no queman la cara, look de cine y grano.

El **compositor por cuadro** hace eso: dibuja la toma cuadro por cuadro en Python (numpy + OpenCV), con el mismo
orden de capas que la entrevista v2, y la guarda en el mismo lugar y con el mismo códec que una toma normal. Todo lo
que viene después (transiciones, textos PNG, audio, pasada final, QA) no cambia.

## 1. Cuándo se usa

Una toma pasa por el compositor si:

- trae `"cuadro": {...}` en el plan, o
- el plan tiene `"cuadro": {"todas": true}`, o
- la toca un ítem de `graficos` o un evento de `luz`.

Las demás siguen el camino clásico **idéntico** al de antes: misma clave de caché y mismo MP4, byte por byte
(comprobado contra el código anterior).

## 2. Qué se le puede pedir a una toma

```jsonc
{"fuente": "A", "inicio": 0.37, "dur": 7.96,
 "cuadro": {
   "camara":  {"modo": "sujeto", "sujeto": "cara", "zoom_base": 1.25, "golpes": [{"cue": "c_gancho", "zoom": 0.18}]},
   "persona": {"recorte": true, "freeze": [{"cue": "c_no", "dur": 0.5, "estilo": "sticker", "contorno": 10}]},
   "look":    {"lut": "assets/luts/promos_epicas.cube", "curva_s": 0.25, "balance": "auto", "vineta": 0.2},
   "grano":   0.25,
   "desenfoque_movimiento": {"subcuadros": 4, "solo_rapidos": true},
   "nitidez": "auto",          // pre-enfoque cuando la cámara amplía la fuente
   "interpolacion": "lineal",  // "cubica" o "lanczos" si hace falta (más lentas)
   "fondo": "#101830",         // color de una toma negra (videos hechos desde cero)
   "luz": true                 // false = esta toma sin luz
 }}
```

| Campo | Lo hace | Notas |
|---|---|---|
| `camara` | paquete G (`docs/camara.md`) | si falta, se traduce el movimiento clásico de la toma (`movimiento`, `zoom`, `keyframes`…) |
| `persona` | paquete H (`docs/recortes.md`) | recorte de la persona; `freeze` con `cue` (tiempo del cue) o `t` (segundos dentro de la toma) |
| `look` | N | `lut` (.cube 3D), `lut_mezcla`, `curva_s` 0..1, `negros`/`blancos`, `balance` ("auto", [r,g,b] o {temperatura, tinte}), `saturacion`, `vibrancia`, `exposicion`, `vineta` |
| `grano` | N | número 0..1 o `{"fuerza", "tamano", "color"}`; 0.25 ≈ ±4 niveles |
| `desenfoque_movimiento` | N | promedia subcuadros del obturador (180°) solo en cuadros rápidos |

Valores comunes para todas las tomas: `"cuadro": {"defectos": {"look": {...}, "grano": 0.2}}` en la raíz del plan.
El `look` de una toma se mezcla campo por campo con el de `defectos`.

## 3. Gráficos (`graficos`)

Elementos del Taller (`docs/taller.md`, `docs/biblioteca-semilla.md`) que el compositor dibuja en su plano:

```jsonc
"graficos": [
  {"id": "f",  "elemento": "de.fondo_rayos", "t_in": 0, "t_out": "fin", "plano": "fondo"},
  {"id": "t1", "elemento": "de.texto_slam", "cue": "c_gancho", "dur": 2.2, "plano": "detras_persona", "zona": "arriba",
   "params": {"texto": "¿YA VISTE LO NUEVO?"}},
  {"id": "kar", "elemento": "de.karaoke_pop", "fuente_texto": "linea", "plano": "texto", "t_in": 0, "t_out": "fin"},
  {"id": "fx", "elemento": "de.fuga_luz", "t_in": 1.0, "dur": 0.8, "plano": "post"}]
```

- **Tiempo**: `t_in` + (`t_out` o `dur`), o `cue` + `dur`, o `desde_palabra` + `hasta_palabra` (`{"medio", "i"}`).
- **Plano** (de abajo hacia arriba): `fondo` (en tomas negras; con recorte de persona, reemplaza el fondo),
  `detras_persona` (la persona queda delante; sin recorte se dibuja delante con aviso), `delante`, `texto`, `post`
  (efectos GLSL/ffmpeg en una 2.ª pasada de ffmpeg sobre la toma ya compuesta).
- **Zona**: `arriba | centro | abajo | auto | [x, y, w, h]`. El motor mide lo que dibuja el elemento y lo mueve a
  esa zona sin tapar caras ni otros textos, dentro del área segura. `escala`, `opacidad`, `modo`
  (`normal | pantalla | agregar | multiplicar`) y `evitar_caras` (en `texto` vale true por defecto).
- **Karaoke**: con `"fuente_texto": "linea"` el motor le pasa al elemento los trozos de 2–4 palabras de la edición
  por palabra en el parámetro reservado `trozos` (tiempos relativos al inicio del ítem).
- Los `fondo` GLSL se dibujan con `taller.render_capa` (MP4 opaco); los `grafico` HTML con el motor de escenas
  (capa FFV1 con alfa). Las capas se cachean por ítem completo y las comparten las tomas que toca.
- Un video **desde cero** = tomas `{"negro": true, "dur": s, "cuadro": {"fondo": "#..."}}` + `graficos`, con
  `"fuentes": {}`.

## 4. Luz (`luz`)

```jsonc
"luz": {"auto_desde_cues": true, "proteger": {"caras": 0.35, "texto": 0.35}, "intensidad": 1.0,
        "eventos": [{"t": 0.0, "efecto": "flash", "fuerza": 3}, {"cue": "c_no", "efecto": "leak", "fuerza": 2, "dur": 0.8}]}
```

Efectos: `flash`, `leak` (fuga de luz cálida), `flare` (anamórfico), `rgb` (aberración / glitch), `pulso`
(exposición al ritmo), `quemado` (tapa un corte), `vineta` (se cierra en el remate), `rayos`, `bloom`, `subida`.
`x`/`y` normalizados (0..1). Es el porte de la luz de la entrevista v2, para cualquier tamaño.

- En las caras (de la cámara de G) y en las cajas de texto, la luz agregada nunca pasa de `proteger` (35 %); el
  flash de 2 cuadros y el pico del quemado sí pasan (hacen de destello del corte).
- `auto_desde_cues`: golpe → flash + pulso; remate → leak + viñeta; título/pregunta → flare; whip → rgb; logo →
  flare + rayos; click → pulso.

## 5. Metraje crudo (ingesta)

Antes del render, cada archivo de video que lo necesite se convierte UNA vez a un proxy (`<caché>/ingesta/`):

| Llega | Sale |
|---|---|
| HDR (HLG/PQ de iPhone/Android) | SDR bt709 con tone mapping «hable» (antes se veía lavado) |
| cuadros de duración variable (VFR) | 30 fps constantes (o 60 si la fuente es de 60 y el plan de 30) |
| girado por metadatos | girado de verdad |
| 10 bits, medidas impares | 8 bits con dither, medidas pares |
| mono, 44.1 kHz o sin audio | estéreo 48 kHz AAC 256k (sin audio → silencio) |

Lo usan las dos rutas (clásica y por cuadro). Un archivo normal no lleva proxy y no cambia nada. Rango completo
(yuvj) solo no obliga a proxy: el motor ya lo maneja.

## 6. Cómo trabaja por dentro

1. `engine/video.py` crea `TomaCuadro` en lugar de `TomaTrabajo` (mismo contrato: `key`, `out`, `frames`,
   `render()`).
2. `render()` prepara lo pesado una sola vez: pista de cámara (G), máscaras (H), capas (Taller/escenas), LUT
   horneada (balance + LUT + curva + vibrancia en una tabla 33³ que ffmpeg aplica con `lut3d`).
3. Reparte la toma en **tramos** de 60 cuadros entre 2–3 procesos (`python -m videostudio.cuadro.trabajador`). Cada
   proceso decodifica su parte con `-ss` exacto, compone y codifica. Componer por tramos da los mismos cuadros que
   de una vez (comprobado con md5).
4. Une los tramos sin recodificar y, si hay efectos del catálogo o `post`, hace una 2.ª pasada de ffmpeg.
5. Si un proceso muere, solo se rehacen sus tramos (2 reintentos; el 2.º con libx264). **Cancelar** mata los
   procesos al instante.

Orden de un cuadro: fuente (recorte, color de la toma, look) → cámara → viñeta → fondo → detrás de la persona →
freeze → delante → texto → luz con zonas protegidas → grano → desenfoque/oscurecer clásicos.

## 7. Ajustes (variables de entorno)

| Variable | Defecto | Qué hace |
|---|---|---|
| `DEVEYES_CUADRO_JOBS` | `min(3, núcleos/4)` | procesos de composición a la vez (para todo el render) |
| `DEVEYES_CUADRO_TRAMO` | 60 | cuadros por tramo (también `cuadro.tramo` en el plan) |
| `DEVEYES_CUADRO_HILOS_CV` | 2 | hilos de OpenCV por proceso |
| `DEVEYES_CUADRO_HILOS_DEC` | 2 | hilos de filtros del decodificador ffmpeg |
| `DEVEYES_CUADRO_CONSERVAR` | 0 | 1 = no borrar la carpeta de tramos al terminar (depuración) |

## 8. Medidas (9-nov-2026, máquina compartida por ~10 agentes)

- Velocidad por proceso (componer + codificar), con cámara + look + luz (5 eventos seguidos) + grano: 4.1 c/s a
  1080×1920 y 10.6 c/s en vista previa 0.5, con la tubería de referencia del contrato a 7.5 c/s (25.6 en máquina
  libre). Normalizado: ~14 c/s y ~36 c/s.
- Disco del intermedio: 2.2–2.6 MB/s a 1080×1920 (NVENC cq 12).
- Cancelar: todos los procesos muertos en 0.09 s.

## 9. Límites

- Los elementos HTML del Taller se dibujan por ítem completo aunque solo una parte caiga en la toma (se comparten).
- La colocación por `zona` es fija durante el ítem (evita la unión de las caras de toda su duración).
- La cámara lenta repite cuadros (no interpola).
- `GLSL` dentro del bucle por cuadro (con zonas protegidas) no existe: los efectos GLSL van en la 2.ª pasada.
