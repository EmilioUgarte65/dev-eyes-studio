# Compositor de música (cualquier género, como datos)

**Fecha:** 30-nov-2026 · **Paquete:** `videostudio/compositor_musica` · **Dependencias:** las que ya hay (numpy, scipy, soundfile, numba; sin
numba, scipy o soundfile también funciona, más lento) · **Pruebas:** `python -W ignore -m unittest videostudio.compositor_musica.tests.test_compositor`

Música instrumental original de **71 géneros** (2 a 3 variantes cada uno), compuesta como una **partitura en JSON** (la escribe una IA o sale de
la receta del género), tocada con instrumentos reales, siempre sin internet, amarrada a los cortes de la película. No reemplaza a
`musica_original` (sus 6 estilos y sus efectos siguen igual); usa su DSP y su mezcla.

---

## 1. Uso

```python
from videostudio.compositor_musica import generar, resolver, validar, generos, prompt_para_ia, evaluar, previa, preparar

r = generar("m.wav", duracion=15, genero="algo tropical para una taquería", semilla="mi pieza",
            golpes=[0, 2.1, 4.4, {"t": 10.0, "tipo": "principal"}, 13.9], voz_tramos=[(0.4, 1.9), (4.6, 6.9)])
r = generar("m.wav", duracion=15, partitura=json_de_la_ia, golpes=cortes)
evaluar("m.wav", r)        # {"puntaje": 96, "problemas": [...], "medidas": {...}, "aprobado": True}
```

```powershell
python -m videostudio.compositor_musica generos
python -m videostudio.compositor_musica resolver como película de espías
python -m videostudio.compositor_musica musica --dur 15 --genero norteño --golpes 0,3.2,7.5,10,13.9 --voz 0.4-1.9 m.wav
python -m videostudio.compositor_musica demo salidas\musica\generos      # un MP3 por género + indice.html
```

| Función | Qué hace |
|---|---|
| `generar(salida_wav, *, duracion, genero=None, partitura=None, golpes=(), secciones=None, semilla=0, final="corto", voz_tramos=None, objetivo_lufs=-14.5, stems=None, bpm=None, pico_dbfs=-1.6, entrada=None, variante=None)` | Mismo contrato que `generar_musica` (mismas llaves y mismo `.beats.json`) + `genero, variante, banco, creditos, analisis, segundos`. `genero` acepta la clave o texto libre. Misma semilla = mismo WAV bit por bit |
| `generar_en_carpeta(carpeta, *, duracion, **k)` | Igual, con nombre por hash y caché |
| `previa(genero=None, partitura=None, *, salida_wav=None, duracion=8, semilla=0, variante=None)` | Muestra corta (caché en `DEVEYES_CACHE`) |
| `generos()` / `resolver(texto)` | Catálogo / español natural → `{genero, nombre, confianza, alternativas}` (nunca falla; < 0.5 = no estaba claro) |
| `validar(x)` | Cualquier cosa → partitura completa con `avisos`; nunca truena |
| `prompt_para_ia()` | Instrucciones para la IA que compone (1,100–1,180 tokens) |
| `evaluar(wav, info)` | Crítico por medición |
| `preparar()` / `disponible()` / `calentar()` | Baja el banco (una vez) / si ya está / compila numba (una vez por máquina, ~20 s) |

---

## 2. Los instrumentos y su licencia

**Banco:** `MuseScore_General.sf3` 0.2 (38 MB, 259 presets, 40+ baterías, cuerdas por sección, piano por capas). Se guarda una sola vez en
`%APPDATA%\DevEyesStudio\sonidos\`, **nunca en el repo**.

| | |
|---|---|
| URL fija | `https://ftp.osuosl.org/pub/musescore/soundfont/MuseScore_General/MuseScore_General.sf3` (sitio oficial) |
| sha256 | `5b85b6c2c61d10b2b91cddd41efcce7b25cd31c8271d511c73afafbef20b6fa3` (39,900,972 bytes) |
| Licencia | **MIT**: usar, copiar, modificar, distribuir y vender, conservando los avisos. `MuseScore_General_License.md` (sha256 `5ad8d737…50b4b9`) se baja junto al banco y los créditos van en `CREDITOS` / `r["creditos"]` |
| Salida comercial | Sin restricción sobre la música hecha con él |

*Por qué no GeneralUser GS:* suena parecido y pesa 31 MB, pero su propia licencia dice que el autor «no puede estar 100 % seguro de dónde
salieron todas las muestras» y que eso «puede preocupar en un producto comercial». *Por qué un reproductor propio (`sf2.py`, numpy + numba) y no
fluidsynth/tinysoundfont:* son otra dependencia nativa y no dejan controlar cada nota (curva de afinación, expresión, brillo, arranque de la
muestra), que es justo lo que quita lo «MIDI barato». Las muestras Ogg se decodifican solo cuando se usan, en paralelo.

Sin internet y sin banco todo suena con sintetizadores (aviso en `avisos`); `DEVEYES_SIN_DESCARGAS=1` evita la descarga y
`DEVEYES_SOUNDFONT=ruta` usa otro banco. Lo que el banco no trae (güira, guacharaca, tambora, cajón, palmas flamencas, surdo, tarolas 808/80s/
lo-fi/dembow, log drum, reese, wobble, supersierra, chip…) se sintetiza en `sintes.py`.

---

## 3. Partitura `deveyes-partitura/1`

Todo es opcional: lo que falta sale de la receta del género. Se corrige, se recorta y se avisa; no hay código.

| Llave | Valores |
|---|---|
| `genero`, `variante`, `bpm` (número o `[min, max]`), `compas` | 4/4 3/4 2/4 6/8 12/8 9/8 5/4 7/8 7/4 6/4 5/8 |
| `tonalidad`, `escala` | `"Am"`, `"Do mayor"`; mayor, menor, menor_armonica, dorica, frigia, frigia_mayor, lidia, mixolidia, pentatonica(_menor), blues, disminuida… |
| `acordes` | `"Am \| F G \| C \| E7"` o `{"A": …, "B": …}` (cifrado inglés o español, extensiones, bajo con `/`) |
| `secciones` | `{tipo, t0, t1 (o compases/dur), energia 0-1, acordes, melodia (false o motivo), solo, sin, silencio_final (tiempos)}`; tipos intro, verso, estribillo, build, drop, break, medio, puente, outro |
| `pistas` | `{papel, instrumento, patron, energia [min,max], vol, pan, oct, n, dur, centro, arm, doblar, vel}`; hasta 14 |
| `bateria` | `{kit, patron, rejilla: {"bombo": "X... ..x.", "cencerro@0.6": "…"}}` |
| `motivos`, `forma` | `{"A": "5:.5 5:.5 6:1 8:2!"}` y `"A A' B A'"` |
| `golpes`, `tipo_golpe`, `final`, `mezcla` | igual que en `generar`; `final: {tipo, remate: "x.x. X"}`; `mezcla: {espacio, reverb, perfil}` |
| `swing`, `humano`, `bombeo`, `silencio_previo`, `acorde_final`, `vinilo` | 0–1 (o tiempos) |

**Rejillas** (un compás = tantas letras como pasos; `|` separa compases). Batería: `X x o r t f .` y `pieza@0.6` / `pieza@0.3-0.7` por energía.
Bajo: `R r 5 3 7 8 4 6 2 N(acorde que viene) a(aproximación) - .` o `walking`. Acordes: `x X o d u m n b q 1-9 - .`. Hay 86 baterías,
92 bajos y 141 acompañamientos con nombre en `patrones.py` (cumbia, tumbao, montuno, bajo sexto polka, charchetas, skank, dembow…).

---

## 4. Cómo trabaja

1. **Tempo** (`compositor.elegir_tempo`): prueba el rango del género cada 0.1 bpm para que los cortes caigan en pulso o medio pulso y reparte el
   sobrante (≤ 3.5 %) con un **mapa de tempo** por tramos, como en cine: cada corte queda exacto. El golpe principal y el final reinician el
   compás, así que siempre caen en tiempo fuerte.
2. **Arreglo**: la energía de cada sección decide quién suena; rellenos idiomáticos antes de subir, silencio antes del golpe principal (todo se
   ahoga; queda solo la subida), remate al unísono antes del final. Donde alguien habla **no hay melodía ni contracantos** y la música abre un hueco de 1–4 kHz.
3. **Melodía**: celdas rítmicas del género → 64 candidatas → la mejor por reglas (un solo clímax, 62 % de grados conjuntos, saltos compensados,
   notas del acorde en lo fuerte) → A A' B A' con variación. Nunca sale de una canción existente.
4. **Interpretación**: guitarras con digitación real y rasgueo (abajo/arriba, cuerda por cuerda), conducción de voces en teclados, adelanto
   automático del ataque lento (cuerdas, acordeón), secciones con dos tomas desafinadas, guitarras dobles con amplificador, vibrato que entra
   tarde, deslices, apoyaturas, caídas de metales, crescendos, pedal, ronda en percusión, microtiempo por instrumento.
5. **Mezcla**: cada pista se nivela por **sonoridad medida** según su papel, EQ, envíos a sala y eco a tempo; bajo y bombo se hacen espacio;
   batería con compresión en paralelo y cuarto propio; el balance se acerca al perfil del género; graves al centro; −14.5 LUFS, ≤ −1.4 dBTP.

El final respeta los gustos del usuario: golpe corto y caída natural, sin campanitas, coros ni fanfarria sostenida.

## 5. El crítico (`critico.py`)

Puntaje 0–100 (80 = aprobado) por medición: golpes (≤ 16 ms y que resalten), balance contra el perfil, arco de energía, pegada de la percusión
(la música de referencia de los videos anteriores mide 2.0), notas fuera del acorde/escala, choques, lodo, silencios, saturación, fase, repetición
y señas de MIDI barato (velocidades iguales, ametralladora, casi mono). `espectrograma(wav, png, info)` dibuja la pieza para mirarla y
`comparar(wav, referencia)` la pone junto a un video. **No oye**: un 100 quiere decir «sin defectos medibles», no «va a gustar».

## 6. Integración con `movimiento/sonido.py`

- Cambiar `mo.generar_musica(tmp, duracion=…, estilo=est, …)` por `compositor_musica.generar(tmp, duracion=…, genero=est, …)`: mismas llaves. Los
  nombres de estilo de siempre se entienden (`energetica`→pop, `juego`→videojuego_pelea, `suave`→lofi, `tecno`→techno, `epica`, `alegre`→pop).
- Los golpes `{t, tipo, fuerza}`, `voz_tramos`, `semilla` de texto y `final` son idénticos. La caché debe incluir la fecha de `motor.py`/`recetas.py`.
- La IA puede mandar una partitura: pasarle `prompt_para_ia()` + la lista de cortes y tramos de voz, y meter la respuesta tal cual en `partitura=`.
- Para el usuario: `resolver(texto)`; si `confianza < 0.5`, ofrecer `alternativas` o `previa()`.
- Instalador: llamar `preparar()` (o incluir el banco en el instalador con su licencia: MIT lo permite).

## 7. Límites conocidos

- Nadie la ha escuchado: está medida y mirada en espectrogramas. Pídele al usuario que escuche `salidas\musica\generos\indice.html`.
- Los solistas de viento y cuerda (sax, trompeta, violín) son la parte más «de banco»: una sola capa por nota. Suenan mejor doblados o en sección.
- Sin voces cantadas. Un solo tempo base por pieza (salvo el ajuste a los cortes).
- Tiempos medidos (i5-12450H, 12 hilos): 20 s de música en 1.7–4.7 s (mediana 3.3); hasta 10 s con la máquina al tope por otros programas; 60 s
  en 8 s; previa de 8 s en 1.2 s; proceso nuevo con todo e importar, 15 s de película en 5.2 s.
- La primera vez en un proceso numba carga su caché (1–2 s; la primera vez en la máquina compila, ~20 s).
