# Recortes de persona (`videostudio/recortes`)

Sirve para tres cosas que hicieron vistosa la entrevista de referencia:

- **Texto detrás de la persona**: una palabra gigante («PENDIENTE») que pasa por detrás de quien habla.
- **Freeze tipo sticker**: el video se congela, el fondo se apaga y la persona queda recortada con un contorno
  blanco, una sombra y un pequeño giro, como una calcomanía.
- **PiP**: una ventanita (redonda, con esquinas redondeadas o con la persona recortada) encima del video.

Todo corre en la computadora, en CPU, sin enviar nada a internet (solo la primera vez se bajan los modelos).

## 1. Cómo se usa en un plan

Dentro de una toma, en `cuadro.persona`:

```json
"cuadro": {
  "persona": {
    "recorte": true,
    "freeze": [{"cue": "c_no", "dur": 0.5, "estilo": "sticker", "contorno": 10, "giro": -4}],
    "pip": [{"t": 3.0, "dur": 2.0, "zona": "arriba", "forma": "redondeada", "escala": 0.35}]
  }
}
```

- `recorte: true` pide las máscaras de toda la toma. Con eso, cualquier gráfico con `"plano": "detras_persona"`
  queda detrás de la persona.
- `freeze`: cada uno con **un** ancla de tiempo (`cue`, `t` en segundos de la salida, o `en` = segundos desde que
  empieza la toma) y `dur`. `estilo`: `sticker` (contorno + sombra), `recorte` (persona sola) o `sin_recorte`.
  Ajustes opcionales: `contorno` (px para un lado corto de 1080; lo que se ve bien es **6–14**), `giro` (grados,
  sentido horario), `escala`, `sombra` (0–1), `sombra_desfase` [x, y], `color_contorno` (#RRGGBB), `oscurecer`,
  `desaturar`, `tinte`, `tinte_fuerza`, `desenfoque_fondo`, `pop` (segundos que dura la entrada con rebote).
- `pip`: ancla de tiempo + `dur`, `zona`, `forma` (`redondeada`, `circulo`, `persona`), `escala`, `borde`, `radio`,
  `sombra`, `caja` [x, y, w, h] para escoger qué parte del cuadro se ve.

El validador (`recortes.validar`) avisa de claves desconocidas, anclas repetidas o faltantes y números fuera de rango.

## 2. Cómo funciona (en corto)

**Video** (`calidad: "video"`, lo normal). Para cada cuadro de la toma:

1. Un modelo chiquito de Google (segmentador de selfie de MediaPipe, 244 KB) dice qué píxeles son persona.
   Trabaja en 256×256, así que su borde es grueso.
2. **Estabilidad**: lo que dijo el modelo en el cuadro anterior se «arrastra» al cuadro actual siguiendo el
   movimiento (flujo óptico) y se promedia con lo nuevo. Donde la imagen cambió mucho (un brazo que entra, un
   whip) manda lo nuevo; en un corte de plano se olvida el pasado. Así la orilla no tiembla y no deja estela.
3. **Borde fino**: un *guided filter* a color pega la orilla a los bordes reales de la imagen (pelo, hombros,
   manos). Se calcula a ¼ de resolución y se aplica a la completa: es rápido.
4. **Limpieza**: se borran manchas lejanas (una silla, un reflejo) y se tapan hoyitos.

Se guarda una máscara PNG gris por cuadro (lado corto ≤ 720) en la caché, con un índice `deveyes-mascaras/1`.

**Alta** (para el freeze, un solo cuadro): un modelo más grande (selfie multiclase, 16 MB, separa pelo, piel y
ropa) mira dos recortes, el cuerpo y la cabeza ampliada (el pelo sale con el doble de detalle), y un guided filter a
color a resolución completa pega el borde a la imagen. Tarda 1–3 s por cuadro y se guarda en la caché (lado corto
≤ 1080). Un *matting* de forma cerrada (pymatting) se puede encender con `DEVEYES_RECORTES_MATTING=1`, pero casi no se
nota y tarda 23–256 s por cuadro (ver §5).

**Sticker**: la silueta se engorda N píxeles con un campo de distancia suavizado (esquinas redondas, sin dientes),
la persona se pone encima con su orilla un poco recortada (el velo con color del fondo queda bajo el blanco: sin
halo), se gira y escala alrededor del centro de la persona y al final se agrega la sombra (la luz no gira con el
sticker). Si la persona toca el borde del cuadro, ahí no se dibuja contorno.

## 3. Uso desde Python

```python
from videostudio import recortes
idx = recortes.preparar("media/a.mp4", ss=0.37, dur_src=8.0, fps=30, cache_dir=cache.raiz)   # una vez por toma
m = recortes.mascara(idx, 2.5)                     # float32 0..1 en coordenadas de la FUENTE (tiempo de fuente)
capa = recortes.ocultar_tras_persona(capa, m_salida)   # m_salida = m llevada a la salida con la matriz de cámara
fz = recortes.freeze("media/a.mp4", 5.03, cache.raiz)  # máscara en alta del cuadro que se ve en 5.03 s
cuadro = recortes.componer_freeze(img, recortes.mascara(fz, 5.03, tam=(W, H)), {"contorno": 10}, t_local=0.1)
ventana = recortes.pip(img, m, {"forma": "circulo", "escala": 0.3})
```

Prueba visual rápida (escribe una tira JPG con «texto detrás» en 4 cuadros + un freeze, y sus medidas):

```
python -m videostudio.recortes prueba media/a.mp4 --ss 10 --dur 4 --texto PENDIENTE --salida tira.jpg
```

Convenciones: imágenes entre módulos en RGBA **premultiplicado** float32 0..1; máscaras float32 0..1; medidas en
px@1080. El número de cuadro `j` es el de la fuente decodificada (base 0); un tiempo t usa el cuadro que se ve en t:
`j = floor(t·fps + 0.001)`. Si la fuente tiene el doble de fps que la salida (60 → 30) se calcula una máscara de
cada dos y `mascara` mezcla las vecinas.

## 4. Medidas (9-nov-2026, clip de prueba 720×1280 de cabeza parlante)

| Qué | Meta | Medido |
|---|---|---|
| Parpadeo de la máscara con el orador quieto (177 pares, sin cortes ni whips) | < 3 % | **0.20 %** en todo el cuadro; **2.27 %** en la banda del contorno alineada con flujo (la medida estricta de la entrevista v2, que allá daba 2.9–3.5 % con BiRefNet) |
| Contorno del sticker (pedido 10) | 6–14 px@1080 | **9.9** (p10 9.3, p90 10.8); 6 y 14 pedidos → ±1.6 en pruebas |
| Halo: alfa > 0.02 fuera de la silueta dilatada | < 1 % | **0.0 %**; anillo junto a la persona a 0.4–0.5 % del blanco |
| Velocidad a 720p en CPU | ≥ 15 c/s | 5–7 c/s **con la máquina al 99–100 %** (otros agentes; una operación de prueba tardaba 4.8–8.9× lo normal). Normalizado: ~22 ms por cuadro ≈ **45 c/s** en libre (ver HANDOFF) |
| Disco | — | 5.7–8.1 MB por 6 s de máscaras 720×1280 (PNG nivel 1) |

Para volver a medir la velocidad en una máquina libre:
`python -m videostudio.recortes preparar media/a.mp4 --ss 0 --dur 6` (las medidas salen en `medidas` del índice).

## 5. Decisiones y por qué

- **MediaPipe y no BiRefNet** (lo de la entrevista v2): BiRefNet daba bordes preciosos pero usaba ~7 GB de RAM y
  ~1 s por cuadro. El segmentador de selfie pesa 244 KB y corre a decenas de cuadros por segundo; el guided filter
  y la estabilidad temporal recuperan buena parte de la diferencia.
- **El multiclase solo para el freeze**: tarda ~210 ms por llamada (para video no alcanza), pero en un cuadro suelto
  da mejor pelo.
- **rembg `u2net_human_seg` no se usa**: se bajó (176 MB) y se comparó en dos freezes del clip de prueba. Contorno y
  halo iguales (9.0 px, 0 %), borde del pelo parecido, pero metió como persona el respaldo de una silla y un objeto
  rojo sobre la mesa; además tarda 42 s en cargar la primera vez. No es claramente mejor → no vale sus 176 MB.
- **Matting de forma cerrada apagado por defecto**: frente al guided filter a color, la diferencia no se ve en el
  sticker (el contorno blanco tapa el borde fino) y cuesta 23 s por cuadro, 256 s la primera vez (numba compila).
- **Estabilidad temporal fuerte (peso 0.8)**: con 0.65 el parpadeo quieto era 2.47 % en la banda; con 0.8, 2.27 %.
  El pasado pierde peso donde el modelo cambia mucho, así que tras un whip la máscara vuelve en 1–2 cuadros.
- **Trampa de lectura** (heredada de la v2): pedirle a ffmpeg `-ss k/fps + 0.001` devuelve el cuadro k+1. Aquí se
  busca medio cuadro antes y se lee en secuencia (`lector.leer`), con una prueba que lo verifica.

## 6. Límites

- Varias personas: se conservan las que tengan al menos 12 % del tamaño de la mayor; una persona muy al fondo puede
  perderse.
- Objetos pegados a la persona (una laptop en las manos) a veces entran en la máscara.
- En un whip con mucho desenfoque la máscara puede quedar vacía en esos cuadros (no hay persona reconocible).
- Sin internet y sin modelos bajados, todo sigue funcionando sin recorte (el texto «detrás» se ve delante y el freeze
  sale sin recortar), con aviso.
