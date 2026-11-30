# Audio de producción (`videostudio/audio_pro`)

Hace con cualquier video lo que hizo a mano el agente de sonido de la entrevista de referencia (v2.1): la voz limpia y
pareja, la música de principio a fin y editada al compás, un sonido para cada cosa que pasa en la imagen, y la voz
siempre clara encima de todo. Se activa poniendo `audio_pro` en el plan. **Sin `audio_pro`, el audio sale idéntico al
de siempre** (`engine/audio.py`).

## 1. Lo que hace, en simple

| Parte | Qué hace | Regla del usuario que cumple |
|---|---|---|
| Voz | quita graves y ruido de fondo (suave), ecualiza, baja las «eses» (de-esser) y comprime un poco; en cada corte cruza los dos pedazos en 12 ms (sin clic); iguala el volumen de cada persona; la deja en −16 LUFS | se entiende todo, sin saltos de volumen |
| Música | entra en un **tiempo fuerte** y termina en el **golpe final** de la canción, con su caída natural; si sobra o falta canción hace UN salto en un beat, pegado a un corte de imagen y fuera de la voz | música de principio a fin; final corto y natural |
| Bajo la voz | la música baja cuando hay voz (siguiendo la voz, no a lo bruto) y además le abre un «hueco» en 1–4 kHz, donde se entiende la voz | la música no tapa |
| Remates | *swells*: la música sube 4 dB en los golpes fuertes; *silencios dramáticos*: la música se calla antes del remate y regresa justo en el golpe; en un *freeze* la música se oye «tapada» (pasa-bajos) | ritmo de tráiler |
| Efectos | junta todo lo que pasa en la imagen (cues, gráficos del Taller, luz, cámara, clics y tecleo de programas) y le da su sonido; si hay muchos juntos quita los que sobran (máx. 2 cada 120 ms) | cada acción con su sonido, sin ruido amontonado |
| Final | en los últimos 3 s no deja campanitas, «ding», fanfarrias ni latidos: los cambia por un golpe o un trazo seco | nada de campanitas al final |
| Revisión | mide, palabra por palabra, que la voz quede ≥ 10 dB arriba de música + efectos; si alguna no llega, baja el fondo solo ahí | voz siempre clara |

La mezcla sale exacta a −14 LUFS y con el pico verdadero bajo −2 dBTP (deja margen al AAC).

## 2. Cómo se pide en el plan

```json
"audio_pro": {
  "voz": {"cadena": "entrevista", "nivelar_por": "hablante", "lufs_voz": -16, "microfundido_ms": 12},
  "musica": {"fuente": "M1", "al_beat": true,
             "entra": {"cue": "c_gancho", "en": "tiempo_fuerte"},
             "termina": {"golpe_final": "auto"},
             "ducking": {"modo": "envolvente", "profundidad_db": 12, "hueco_1_4k_db": 4}},
  "sfx": {"bus": "auto", "desamontonar": {"ventana_s": 0.12, "max_simultaneos": 2},
          "prohibidos_al_final": ["ding", "victoria", "campanita"]},
  "swells": [{"cue": "c_no", "tipo": "subida", "dur": 1.2}],
  "silencios_dramaticos": [{"cue": "c_no", "dur": 0.35}],
  "voz_sobre_resto_db": 10
}
```

Todo es opcional: `"audio_pro": {}` ya hace todo con los valores por defecto (voz de entrevista, efectos automáticos,
swells automáticos). Lo más usado:

- **Voz**
  - `cadena`: `entrevista` (por defecto), `locucion` (voz de estudio o Fish), `celular` (grabación ruidosa), `limpia`
    o `ninguna`; o un objeto propio `{"base": "entrevista", "hpf": 80, "denoise": 8, "eq": [[3000, 2, 1]],
    "deesser": 0.3, "comp": {"threshold": -20, "ratio": 2}}`.
  - `nivelar_por`: `hablante` (usa los hablantes que da la edición por palabra), `fuente`, `toma` o `ninguno`.
  - `fuentes`: `"auto"` (las fuentes con palabras; si no hay, las que el detector de voz oye hablando) o una lista de
    alias. Lo demás que tenga audio (p. ej. clips de un evento) va como **ambiente**, más bajo y agachado bajo la voz.
  - `pistas`: voces en off ya grabadas (`[{"fuente": "VO1", "en": 0.5}]`), p. ej. la de Fish de un video desde cero.
    El render **nunca** llama a Fish (cuesta dinero).
  - Si el plan trae la sección clásica `voz` (micrófono externo, separación de voz, voz continua), se respeta tal cual
    y solo se agrega la cadena.
- **Música** (una de tres):
  - `"original": {"estilo": "energetica", "semilla": 3}` → música compuesta para el video: entra exacto y su golpe final
    cae exacto (docs/musica-original.md, «música anclada»).
  - `"fuente": "M1"` → una canción subida: se buscan sus beats y su golpe final y se edita sola.
  - nada → si el plan trae `musica.tramos` (ya editados por el cerebro) se usan esos.
  - `entra`: `{"t": 1.5}` o `{"cue": "c_gancho"}`; antes de la entrada suena lo que viene antes en la canción, 8 dB más
    bajo (`"pre": "pista"`, `"pre_db": -8`) o nada (`"pre": "silencio"`).
  - `termina.golpe_final`: `"auto"` (el logo/cierre si está en los últimos 4.5 s; si no, 1 s antes del fin), `"logo"`,
    `"fin"`, un segundo o `{"cue": "c_logo"}`.
  - `nivel_db` (−7): la música 7 dB bajo la voz en los huecos; `ducking.profundidad_db` (12): cuánto más baja con voz.
  - `seccion`: `auto` (prefiere la parte con energía, como el coro de la entrevista) o `suave`.
- **Efectos**
  - `bus`: `auto` (todo lo de la imagen), `solo_lista` (solo `sfx.eventos`) o `ninguno`.
  - `eventos`: lista manual `[{"t": 3.2, "sonido": "whoosh", "gan_db": -4}]` (manda sobre lo automático).
  - `cortes: true` pone un whoosh suave en cada corte de imagen (apagado por defecto).
  - `prohibidos_al_final` se suma a la lista fija (campanita, ding, chime, bell, fanfarria, victoria, latido): esa
    lista no se puede apagar. El «check» aprobado de los videos de referencia (trazo + arpegio seco) sí se permite.
- `swells`: `"auto"` (en golpes de fuerza 3), `"ninguno"` o una lista `{"cue"|"t", "tipo": "remate"|"subida", "dur",
  "db"}`.
- `lufs`: objetivo final (por defecto, el de `mezcla.lufs` del plan, −14).

## 3. De dónde salen los sonidos

| Lo que pasa en la imagen | Sonido |
|---|---|
| cue `golpe` / `remate` (fuerza 3) | impacto (sub + crack) |
| cue `titulo`, `slam` | golpe seco + whoosh antes |
| `whip` (cue o cámara de G) | whoosh centrado en el corte |
| `logo` / `cierre` | impacto + destello granulado (sin campanas) |
| `freeze` | golpe + platillo al revés |
| gráfico del Taller | sus `eventos_sonido` (p. ej. `de.texto_slam`: whoosh al aparecer + golpe al aterrizar) |
| gráfico sin eventos | por su nombre (slam, logo, confeti, monedas…); karaoke y fondos **no suenan** |
| luz `flash` / `leak` / `rgb` | aire corto / brillo granulado / glitch; `pulso` y `vineta` **no suenan** (nada de latidos) |
| clic, tecleo, trazo, scroll de un programa (A2) | clic de interfaz, un clic por tecla (0.09 s), trazo, whoosh suave; paneado según dónde está en pantalla |
| `sfx` clásico del plan | se conserva |

Los sonidos son los de `musica_original` (sintetizados, nada descargado), los elementos `sonido` del Taller
(`de.sfx_*`, recetas en capas) o archivos (`archivo:media/sfx/x.wav`). Todos se igualan a la misma sonoridad (−24 dB
con ponderación K) y se colocan en su **ancla** (el whoosh por su centro, el riser por su final).

## 4. Qué deja en disco

En la caché (`<caché>/audio_pro/<clave>/`):

- `mezcla.wav` (48 kHz estéreo, dura exacto lo que el video), `voz.flac`, `musica.flac`, `sfx.flac`, `ambiente.flac`
  (suman la mezcla), `palabras.json`, `eventos_sonido.json` (`deveyes-eventos-sonido/1`) e `informe.json`
  (`deveyes-audio-informe/1`: LUFS, pico, voz sobre el resto, entrada/final de la música, efectos quitados o cambiados,
  clics en cortes, tiempos).
- La clave incluye el plan, los archivos y una **huella del código** de `audio_pro` y `musica_original`: si cambia el
  código no se reutiliza nada viejo. Lo común (voz procesada por bloques, beats, música original) va en
  `<caché>/audio_pro/_comun_<huella>/`.

## 5. Revisar sin oídos

```python
from videostudio import audio_pro
from videostudio.audio_pro.medidas import espectrograma
carpeta = audio_pro.carpeta_stems(wav)
audio_pro.verificar(carpeta)   # {"voz_sobre_resto_db_min", "p05", "palabras_bajo_umbral", "lufs_i", "tp", "pct_ok"...}
espectrograma(carpeta, "revision/audio.png")   # espectrograma + envolventes + barras voz/fondo por palabra
```

Las palabras salen de la línea de la edición por palabra (`edicion.linea_salida`); si no hay, de la energía de la voz
(pedazos de ≤ 0.45 s).

## 6. Medidas (9-nov-2026)

- Entrevista de 18.1 s (material real, solo local): −14.0 LUFS, −2.0 dBTP, voz +19.0 dB sobre el resto en la peor
  palabra (65 de 65 ≥ 10 dB), 3 cortes sin clic, persona más baja +3.3 dB; música original entra a +6 ms del tiempo
  fuerte y su golpe final cae a 0 ms del logo; con una canción editada: +7 ms y +0.8 ms; 16 efectos, máx. 2 en 120 ms.
- Tiempo: 35–55 s para 20 s con la máquina compartida (la mitad es importar scipy/numba la primera vez y componer la
  música original; con caché, < 1 s).

## 7. Límites

- Nadie lo ha **escuchado** todavía: está medido (LUFS, picos, espectrogramas, voz por palabra), no oído. Pídele al
  usuario que lo escuche antes de compartir.
- El de-esser y el compresor son los de ffmpeg (no hay pedalboard); la reducción de ruido es `afftdn` ligera
  (`arnndn` necesita un modelo que no está).
- Editar una canción supone tempo estable en 4/4. Si no se le encuentra golpe final (termina en fundido), se usa su
  último tiempo fuerte y el informe lo dice (`golpe_final_detectado: false`).
- El estiramiento para cuadrar la canción es de ±4 % como máximo (rubberband de ffmpeg); si no alcanza, el sobrante
  se va en el salto (tapado por el corte de imagen).
- La voz de una toma a otra velocidad se calla (o se estira con `voz.velocidad: "atempo"`).
