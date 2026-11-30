# Música y efectos originales (sintetizados en código)

**Fecha:** 9-nov-2026 · **Paquete:** `videostudio/musica_original` · **Dependencias:** numpy (numba opcional; ya están
en la máquina) · **Pruebas:** `python -W ignore -m unittest videostudio.musica_original.tests.test_musica`

Este paquete hace la música y los efectos de sonido **en código**, sin bajar nada de internet: así se hicieron los
teasers de los videos de referencia (la persecución v3 es la referencia). La música **sigue al montaje**: se le dan la duración y los
tiempos de los cortes, y regresa una pista que pega un golpe en cada corte, con una subida que termina exacto en el golpe
principal y un final corto que se apaga solo.

---

## 1. Uso rápido

```powershell
python -m videostudio.musica_original estilos
python -m videostudio.musica_original musica --dur 14.5 --estilo juego --golpes 0,3.2,7.5,12 salidas\musica.wav
python -m videostudio.musica_original musica --dur 30 --estilo suave --voz 0.5-4.2,6-9.8 salidas\tutorial.wav
python -m videostudio.musica_original sfx check salidas\check.wav
python -m videostudio.musica_original sfx lista
python -m videostudio.musica_original demo salidas\demo_musica      # 1 pista de 15 s por estilo + todos los efectos
```

```python
from videostudio.musica_original import generar_musica, generar_sfx, mezclar

r = generar_musica("audio/musica.wav", duracion=14.5, estilo="juego", golpes=[0, 1.2, 3.8, 6.4, 9.6, 11.2, 13.6])
r["bpm"]          # 150.0 (elegido para que los golpes caigan en la rejilla)
r["beats"]        # [0.0, 0.4, 0.8, ...]   tiempos de cada tiempo (s)
r["compases"]     # [0.0, 1.6, 3.2, ...]   inicio de cada compás
r["golpes"]       # cortes con impacto (incluye el golpe final)
r["principales"]  # golpes con subida (riser) que termina EXACTO en ellos
r["final_t"]      # golpe final; después solo hay caída natural a silencio
r["lufs"], r["pico_dbtp"]     # ≈ −14.5 LUFS, < −1 dBTP
r["beats_json"]   # audio/musica.beats.json (mismo esquema que el análisis de música de VideoStudio)

e = generar_sfx("check", "audio/check.wav")      # e["ancla"] = 0.03 → colócalo en t_evento − 0.03
```

---

## 2. Estilos

| Estilo | Para qué | Tempo (rango) | Armonía | Qué suena |
|---|---|---|---|---|
| `energetica` | promo pop/electro (por defecto) | 126 (118–132) | Am F C G → cierra en C | bombo 4/4, palmas, charles, arpegio pluck, bajo a contratiempo con bombeo, supersierras, lead en el drop |
| `epica` | tráiler | 96 (84–112) | Dm Bb F C → cierra en **re mayor** | taikos, ostinato de cuerdas, metales, *braam* grave en los golpes, reverb grande |
| `juego` | arcade / juego de pelea (la persecución v3) | 150 (140–160) | Dm Bb C A → cierra en **re mayor** | ostinato en 16avos, bajo en octavos, metales, taikos, pulso arcade, melodía de metales |
| `alegre` | contento, familiar | 118 (108–126) | F C Dm Bb → cierra en F | palmas, shaker, bajo raíz-quinta, acordes a contratiempo, marimba |
| `suave` | calma, tutorial | 90 (80–100) | Fmaj7 G Em7 Am7 → cierra en C | pad tibio, teclado, sub, aro y shaker; golpes suaves |
| `tecno` | tecno / tech | 130 (124–136) | Am Am F G → cierra en Am | bombo 4/4 duro, bajo ácido en 16avos, stabs, charles abiertos |

También entiende sinónimos: `trailer`/`épica` → `epica`, `arcade`/`pelea`/`videojuego` → `juego`, `pop`/`promo`/
`comercial` → `energetica`, `tutorial`/`calma`/`lofi` → `suave`, `techno` → `tecno`.

**La energía decide qué suena.** Cada sección tiene una energía de 0 a 1: con poca energía hay menos batería (pero nunca
un bombo solo: eso suena a latido), con mucha entra todo. Un *build* largo sube de energía en su segunda mitad y, si
termina en el golpe principal, lleva redoble (tarola o palmas) y subida.

---

## 3. API

### `generar_musica(salida_wav, *, duracion, bpm=None, estilo="energetica", golpes=(), secciones=None, semilla=0, final="corto", voz_tramos=None, objetivo_lufs=-14.5, pico_dbfs=-1.6, stems=None, entrada=None, golpe_final=None, pre_entrada="intro") -> dict`

- **`duracion`**: el WAV dura exactamente `round(duracion × 48000)` muestras (48 kHz, estéreo, 16 bits).
- **`bpm`**: si es `None`, prueba los tempos del rango del estilo (cada 0.05) y elige el que deja los golpes sobre la
  rejilla de octavos (o 16avos), lo más cerca del tempo natural. `error_rejilla_ms` dice qué tan bien quedó.
- **`golpes`**: tiempos de corte en segundos, o `{"t": 9.6, "tipo": "principal"|"corte"|"final", "fuerza": 1.2}`.
  En cada uno hay un **impacto exacto en la muestra** (acorde del estilo + bombo + sub + platillo…). La batería del
  groove se calla ±60 ms alrededor (sin *flams*) y antes de cada golpe se abre un huequito (−6 dB en 50 ms; −14 dB en
  90 ms antes del principal) para que pegue.
- **Golpe principal**: si no marcas uno, se elige el corte con más aire antes (y más tarde en el video). Lleva una
  **subida que termina exacto en su muestra**. Los cortes con ≥ 1.5 s de aire llevan un platillo al revés corto.
- **`secciones`**: `None` = automáticas a partir de los golpes (gancho si hay golpe en 0, medio, *build* antes del
  principal, *drop* después, firma antes del final). O una lista `[{"t0", "t1", "tipo", "energia"?}]` o
  `[[tipo, t0, t1, energia?]]` con `tipo` ∈ `intro`, `build`, `drop`, `break`, `medio`, `outro`. Sin golpes, una pista
  corta hace intro → build → drop; una larga repite frases de 4 compases (medio, build, drop, break…).
- **`final`**: `"corto"` (por defecto: golpe final 0.8–1.4 s antes del fin y caída natural a silencio), `"seco"`
  (se corta 0.15 s después del golpe final), `"fundido"` (sin golpe final; se apaga en los últimos 2 tiempos; útil
  como fondo de tutorial). Si el último golpe pedido queda a ≤ 1.4 s del fin, ese es el golpe final.
- **`voz_tramos`**: `[(t0, t1), …]` donde habla la voz: la melodía no se pone ahí (en la persecución la melodía de
  metales iba solo en los huecos de la voz).
- **`semilla`**: misma semilla → mismo WAV, bit por bit.
- **`stems`**: carpeta opcional; ahí escribe `groove.wav`, `impactos.wav` y `subidas.wav` (antes del limitador, con la
  misma ganancia que la mezcla menos `stems_atenuacion_db` para que no saturen; sumados dan la mezcla). Sirven para que
  el motor agache solo el groove bajo la voz y deje los impactos, o para revisar.
- Regresa `{ruta, beats_json, bpm, beats, compases, golpes, principales, final_t, final, secciones, risers, lufs,
  pico_dbtp, pico_dbfs, dur, estilo, semilla, error_rejilla_ms, reduccion_limitador_db, avisos, numba}` (+ `stems`).

**Música anclada (ronda 2, nov-2026; parámetros nuevos, todo lo de antes sale igual bit por bit):**

- **`entrada=1.37`**: el segundo donde ENTRA la música. Ahí cae un **tiempo fuerte exacto** (la rejilla arranca
  ahí) con su impacto y, si hay espacio, una subida que termina en él. Antes suena un arranque suave
  (`pre_entrada="intro"`, por defecto) o nada (`pre_entrada="silencio"`: cero hasta 5 ms antes del golpe, sin subida).
- **`golpe_final=16.8`**: el segundo EXACTO del golpe final. El tempo se ajusta (dentro del rango del estilo) para que
  ese golpe caiga en un tiempo, de preferencia en compás entero desde la entrada; después viene la caída natural. Con
  `final="fundido"` se usa `"corto"` (un golpe final no se funde).
- El resultado trae además `entrada` y `pre_entrada`, y el `.beats.json` los guarda (`"entrada"`, `"final": {"t"}`).
- `elegir_rejilla(golpes, rango, bpm, fase=, exactos=)`: la misma idea para quien solo quiera la rejilla.
- Lo usa `videostudio.audio_pro` (docs/audio-pro.md): la música original entra en el cue de entrada y su golpe final cae
  en el logo, sin editar nada después.

```python
r = generar_musica("audio/m.wav", duracion=18.1, estilo="energetica", entrada=1.2, golpe_final=16.8, semilla=3)
r["entrada"], r["final_t"], r["bpm"]      # 1.2, 16.8, 119.23 (31 tiempos exactos entre los dos)
```

**`<salida>.beats.json`** (p. ej. `musica.wav` → `musica.beats.json`) tiene el mismo esquema que
`videostudio.analysis.audio.analizar_audio` (`tipo`, `dur`, `bpm`, `primer_beat`, `beats_por_compas`, `compas_s`,
`primer_downbeat`, `secciones [{t0,t1,tipo,energia}]`, `golpes`, `silencios`, `beats`, `downbeats`,
`energia_compas`) más los alias compactos `beat0`/`downbeat0` y datos propios (`estilo`, `principales`, `final`,
`risers`, `lufs`). La rejilla es **exacta** (no estimada): el motor puede cortar sobre ella como sobre cualquier pista
subida, y mejor.

`musica_en_carpeta(carpeta, duracion=…, estilo=…, **kw)` hace lo mismo con nombre por hash de parámetros y reutiliza
el WAV si ya existe (como `animacion/sonidos.wav_musica`).

### `generar_sfx(nombre, salida_wav, *, dur=None, semilla=0, **params) -> dict`

Todos en WAV 48 kHz estéreo con pico de −1 dBFS (nunca más), cortos y sin colas largas. `ancla` es el segundo del
archivo que debe caer en el evento visual: colócalo en `t_evento − ancla`.

| Efecto | Qué es | Dur. | Ancla | Parámetros |
|---|---|---|---|---|
| `whoosh` | soplo que pasa de un lado a otro | 0.45 | centro (o el final con `sube=True`) | `dur, f0, f1, sube, pan_de, pan_a` |
| `swish` | trazo ascendente 700→2600 Hz | 0.45 | su pico (0.3) | `dur, f0, f1, ataque, q` |
| `golpe` | golpe seco | 0.5 | 0 | `dur, f` |
| `impacto` | sub 82→32 Hz + crack + cola grave | 1.1 | 0 | `dur` |
| `boom` | retumbe sub | 1.3 | 0 | `dur` |
| `riser` | subida que termina en el golpe | 1.6 | su final | `dur, f0, f1, tono` |
| `caida` | *downlifter* tras un golpe | 0.8 | 0 | `dur` |
| `platillo_reves` | platillo al revés | 0.6 | su final | `dur` |
| `pop` | burbuja / aparición | 0.14 | 0 | `dur, f` |
| `clic_ui` | clic de interfaz | 0.05 | 0 | `dur, f` |
| `notificacion` | ping de dos notas, seco | 0.3 | 0 | `dur, f1, f2` |
| `exito` | arpegio do-mi-sol-do, seco | 0.5 | 0 | `dur, notas, paso` |
| `check` | **el aprobado**: swish + éxito a +0.03 s | 0.55 | 0.03 | `dur, retraso, nivel_exito_db` |
| `glitch` | tartamudeo digital | 0.35 | 0 | `dur, bits` |
| `cristal` | cristal corto (granitos < 20 ms) | 0.45 | 0 | `dur, granos` |
| `confeti` | pop + crujidos | 0.6 | 0 | `dur, crujidos` |

Sinónimos: `trazo`→swish, `subida`→riser, `hit`→golpe, `palomita`/`aprobado`→check, `ping`→notificacion,
`clic`→clic_ui, `soplo`/`zum`→whoosh. `sfx_en_carpeta(nombre, carpeta, …)` cachea por hash.

### `mezclar(pistas, salida_wav, *, voz=None, objetivo_lufs=-14.5, pico_dbfs=-1.6, duracion=None, niveles=None, agache=None) -> dict`

Pre-mezcla de música + efectos (+ voz) con la receta de la persecución v3:
- pistas: `"musica.wav"` (música en t=0) o `{"ruta"|"audio", "t", "bus": "musica"|"fx"|"voz", "vol_db", "pan"}`;
- la voz lleva pasaaltos de 90 Hz y un poco de presencia;
- **la música se agacha por bandas bajo la voz**: medios −11 dB, graves y agudos −4.5 dB, anticipación de 30 ms,
  ataque 15 ms y salida 220 ms; los efectos bajan −6 dB mientras hay voz;
- niveles por sonoridad medida: voz −16 LUFS, música −23, efectos −24; total −14.5 LUFS; limitador con anticipación
  (−1.6 dBFS de muestra, −1.4 dBTP) → pico real < −1 dBTP; fundido final de 0.12 s.
- regresa `{ruta, dur, lufs, pico_dbfs, pico_dbtp, buses, agache_max_db, reduccion_limitador_db, avisos}`.

El motor de VideoStudio (`engine/audio.py`) hace su propia mezcla final con `loudnorm`; `mezclar` sirve para preparar
una **cama** (música + efectos en un solo WAV) que entra al plan como una sola pista, o para flujos propios.

---

## 4. Cómo usarla desde un plan

1. Decide los cortes del video y la duración total. Con las ayudas del editor:
   ```python
   from videostudio.editor import modelo as M
   t, cortes = 0.0, []
   for gi in range(len(plan.get("timeline") or [])):
       for _, _, toma in M.tomas_planas(plan, gi):
           cortes.append(round(t, 4))
           t += M.dur_toma(toma, plan)
   total = t
   ```
   Si las tomas del plan están en `beats`, pasa el mismo tempo: `bpm=plan["musica"]["bpm"]`.
2. Genera la música en la carpeta del proyecto (con caché):
   ```python
   from videostudio.musica_original import musica_en_carpeta
   r = musica_en_carpeta(os.path.join(carpeta_proyecto, "audio"), duracion=total, estilo="juego", golpes=cortes,
                         voz_tramos=[(0.06, 1.9), (3.95, 5.4)])
   ```
3. Métela al plan como cualquier música (una sola pieza, de principio a fin):
   ```python
   plan.setdefault("fuentes", {})["musica_original"] = r["ruta"]
   plan["musica"] = {"fuente": "musica_original", "bpm": r["bpm"], "primer_beat": r["beats"][0],
                     "tramos": [{"desde": 0.0, "hasta": total, "en": 0.0}]}
   ```
   Su `musica.beats.json` trae la rejilla EXACTA. El análisis automático (`analysis/audio.py`) acierta el tempo de
   estas pistas pero puede equivocar la fase del compás (en la prueba del 9-nov dijo tiempo fuerte en 0.81 s cuando era
   0.0), así que conviene que el análisis use el `.beats.json` cuando exista (pendiente del integrador).
4. Efectos: por cada acción visible, `generar_sfx(...)` (o `sfx_en_carpeta`) y una entrada en `plan.sfx`:
   `{"archivo": "audio/sfx/check.wav", "t": t_evento - ancla, "volumen": 0.8}` (el motor ya acepta `archivo`).
5. Cierre con logo: el `check` en el destello del símbolo del logo (si el logo ya trae su símbolo, no se agrega otro).

---

## 5. Lo que le gusta al usuario y lo que no (se respeta en el código)

**Le gusta**
- Música **de principio a fin**, sin huecos ni cortes raros ni saltos (R52, R53).
- **Cada acción con su sonido** (R57); nunca un video mudo por defecto (R56).
- Música épica en las presentaciones de personajes (R55); referencias de cine que todos reconocen (R60).
- El **check aprobado**: un "fiuu" que sube y un arpegio corto, seguido de silencio (R62).
- Golpe en cada corte, subidas que llegan exacto, final con golpe corto y caída natural.
- Puede traer **su propia pista** o pedir un **prompt** para generarla él (R54): en ese caso no uses este paquete para
  la música; analiza su pista y úsala.

**No le gusta (aquí no existe)**
- Campanitas o *chimes* al final (R58); colas sostenidas de coro o fanfarria (R59).
- Pulsos tipo **latido** (R59): con poca energía siempre hay ≥ 3 golpes distintos por compás.
- Frenones de cinta y saltos de música (pasarela).
- Sonidos descargados: todo se sintetiza aquí.

---

## 6. Detalles técnicos

- **Osciladores** sierra y pulso con PolyBLEP (sin aliasing audible); **filtro SVF** (Simper) de corte por muestra con
  numba; sin numba, respaldo por STFT con la respuesta compleja del SVF (`DEVEYES_SIN_NUMBA=1` lo fuerza).
- Filtros fijos de **fase cero** en frecuencia; la división en 3 bandas es complementaria (suma exacta).
- **Reverb sintética**: ruido × e^(−6.9 t/RT), LP 6.5 kHz, HP 180 Hz, pre-retardo 18 ms.
- **Bombeo** desde los bombos (más en energética y tecno), **pegamento** (compresión suave + `tanh`) solo en el groove:
  los impactos y subidas van en su propio bus y pegan encima.
- **Sonoridad BS.1770-4** calculada aquí (coincide con `ebur128` de ffmpeg a ±0.05 LU) y **pico real** con
  sobremuestreo 4×. Limitador con anticipación de 4 ms y salida de 80 ms; si iba a reducir más de 6 dB, baja el nivel
  en vez de aplastar los golpes (lo avisa en `avisos`).
- Tiempo de render: unos 3–10 s por cada 15 s de música, según el estilo y la carga de la máquina (épica es la más pesada).

## 7. Límites conocidos

- Nadie la ha escuchado todavía: está medida (LUFS, picos, espectrogramas, caída final), no oída. Pídele al usuario
  que la escuche antes de compartir (R113).
- Compás de 4/4 solamente; sin cambios de tempo dentro de la pieza.
- Si los golpes pedidos no caben en ningún tempo del rango, el groove queda a unos ms de ellos (`error_rejilla_ms`);
  los impactos siempre caen exactos.
