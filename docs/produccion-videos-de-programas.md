# Cómo hacer los videos de un programa a partir de su liga (9-nov-2026)

Manual para personas. Explica, de punta a punta, cómo se produce un video de un programa (web app o repo de GitHub)
con la calidad que el usuario aprobó en nuestro programa: desde que alguien pega la liga hasta que recibe el archivo.

- **De dónde sale:** de la base de conocimiento `docs/aprendizajes/` (lee su `README.md`). Las reglas llevan su número
  (R1–R113) para buscar la cita textual del usuario en `aprendizajes/feedback-usuario.md`.
- **Qué recibe la IA:** una versión compacta de este manual: `videostudio/brain/prompts/produccion.md` (al escribir
  cada plan) y `produccion_chat.md` (en la conversación). Si cambias una regla aquí, revisa también esas dos.
- **Qué hace la app sola y qué no:** §8. Sé honesto con el usuario sobre lo que todavía se hace fuera.
- **Lo propio de una marca** (logo, colores, palabras, voz) va en su ficha; ejemplo: `aprendizajes/caso-referencia.md`.

---

## 0. En una página

1. **Gancho en el primer segundo**, con golpe de sonido en t = 0. Nada de negro ni intro tranquila (R1, R7).
2. **Teasers de máximo 15 s**; tráiler ~75 s; presentación para dirección ~2 min; entrevista completa (R1, R2).
3. **Calidad máxima siempre**: cámara en movimiento, luz, partículas, post. Nunca bajar la calidad por prisa (R63–R65).
4. **Solo pantallas y recursos reales** del programa, capturados con **datos de demostración** (R18, R77, R88).
5. **Voz natural con emoción** (una voz de marca, una emoción por frase); nunca robótica (R42–R47).
6. **Música de principio a fin** y **un sonido por cada acción**; **nada de campanitas, fanfarrias ni latidos** (R52–R59).
7. **Cierre con el logo** del programa, nítido, sin duplicar su símbolo, y un final que respira (R5, R37–R40).
8. **Proponer 3 ideas** con boceto de una línea y que el usuario elija; repensar lo que no le encante (R19, R20).
9. **Borrador con el look final** → revisión automática y autocrítica contra referencias → final (R109–R113).
10. **Entrega** vertical + horizontal + copia ligera para WhatsApp, sin sobrescribir versiones, con la ruta (R91–R95).

---

## 1. El proceso, paso a paso

### 1.1 Entender el programa y el público

- El usuario pega la liga en el chat. La app captura el programa en segundo plano (pantallas de celular y escritorio,
  un recorrido grabado, logo, colores, fuentes y textos, y si pide iniciar sesión) y arma la **Ficha del programa**,
  que recibe la IA (detalle técnico: `docs/programa.md`).
- Mientras tanto, la IA entrevista (una pregunta a la vez, con respuestas rápidas):
  1. ¿Para qué sirve el programa y a quién? (lo confirma contra la ficha).
  2. ¿Quién verá el video? Interno o redes; dirección, usuarios, clientes. **Un video por público** (R99).
  3. ¿Qué deben sentir y **hacer** al terminar? (entrar hoy, descargar, registrarse, aprobar el proyecto) (R15).
  4. ¿Qué 2–4 funciones o pantallas presumir? Con las **palabras exactas de la interfaz** (R35).
  5. ¿Hay fecha de lanzamiento? ¿Qué **no** se puede mostrar todavía? (R12–R14).
  6. Formato y duración; ¿voz?; ¿música propia o original?
- **Tono por público** (R25–R27):
  - Dirección: carismático pero formal, sin modismos ni confianzudo («no puede decir cosas como jala»), con emoción. El
    cierre presenta el programa como una nueva forma de trabajar o de ser productivos.
  - Usuarios o vendedores: de tú, casual y con mucha energía («que no dé hueva»).
- Todo en español, también lo que se le responde al usuario (R28).

### 1.2 Capturar con datos de demostración

- **Nunca** cuentas reales ni datos de clientes reales. Si el programa pide iniciar sesión, se usa una **cuenta de
  demostración con datos inventados**; si no la hay, solo las pantallas públicas. Las contraseñas no se escriben en el
  chat ni en documentos.
- Revisa cada captura: si se ven nombres, teléfonos, correos o montos que parecen reales, esa captura no va en primer
  plano (se tapa, se desenfoca o se descarta). Los negocios se inventan («Ferretería Don Pepe») (R88). Tampoco se
  inventan nombres de personas reales; si no se sabe, se omite (R89).
- **Reusar antes de inventar** (R77–R80): logo, íconos, ilustraciones, personajes y fondos del propio programa. Si el
  programa tiene su motor 3D, de tarjetas o de sonido, se usa ese mismo motor (sale mejor y más barato que rehacerlo).
  Nunca uses un personaje que representa otra cosa como relleno ni dibujos genéricos tipo emoji.
- **Receta manual de los videos de referencia** (cuando hace falta grabar la app real con calidad de tráiler; ver
  `aprendizajes/tecnica-trailer-entrevista.md` §1.4 y `aprendizajes/tecnica-teasers.md` §3.2):
  - servidor de demo aislado, base **temporal** copiada de la demo, integraciones apagadas y fecha fija;
  - datos sembrados (nombres inventados, un «héroe» con buena racha, una cotización que «vence hoy»);
  - **restaurar la base entre tomas** que consumen estado;
  - sesión inyectada para saltar el tour; bloquear service workers y ventanas emergentes; quitar velos;
  - captura en HD con escala 3× y **tiempo virtual** (no la grabación de video de Playwright, que sale borrosa);
  - marcas por evento («vence hoy» en el cuadro 214) para cortar por evento y no por segundos.

### 1.3 Proponer 3 ideas y que el usuario elija

- Propón **3 ideas cortas**, cada una con un **boceto de una línea**: qué se ve en el gancho, el giro y el remate. El
  usuario elige. Si ninguna le encanta, **repiénsalas**; no fuerces una (R19, R20).
- Lo que funcionó (R21 y el análisis de los que gustaron, §4): un personaje u objeto **real** del producto haciendo algo
  **físico y con chiste**, un giro, y cosas reales en pantalla (cartas con caras, ropa del juego). Referencias de cine o
  de juegos que todos reconocen, pero hechas propias, sin recursos ajenos (R23, R60).
- Lo que no funcionó: carteles y texto de relleno; ideas abstractas sin imagen («esto no es una app más»); repetir el
  clímax de otra escena.
- Teasers de expectativa: **insinuar sin revelar** y siempre de acuerdo con el calendario: lo que ya se presentó no se
  vuelve a esconder en silueta (R12, R13).
- Busca **un gancho que sirva para toda la serie**, no uno distinto por pieza (R10).

### 1.4 Guion con gancho en el primer segundo

**El gancho** (R7–R11):
- Atrapa en el **cuadro 0** de un feed sin contexto: movimiento desde el inicio, **sonido fuerte en t = 0**, texto
  corto y grande. El cuadro 0 sirve de **portada** (WhatsApp lo usa de miniatura): limpio y legible.
- Es **urgente y enérgico**. La urgencia sale de luz, sonido y movimiento (sirena, vibración, zoom de impacto), **no de
  dañar la interfaz real** (la «pantalla rota» se vio falsa).
- Al corregirlo, cambia solo lo que se pidió y **no le quites la energía** («mal mal mal… ahora toda la voz se
  escucha muy muy plana»).

**Teaser ≤ 15 s** (plantilla probada, `aprendizajes/tecnica-teasers.md` §2):

| Tramo | Segundos | Qué pasa | Sonido |
|---|---|---|---|
| Gancho | 0 – 1.2 | Algo revienta o viene hacia la cámara; zoom de impacto | Golpe en t = 0; voz a los 0.06 s |
| Problema | 1.2 – 3.8 | Congelado y presentación del «villano» o del problema | Golpe en el congelado |
| Propuesta | 3.8 – 6.4 | Presentaciones rápidas (0.6 s c/u) y una **pregunta** | Un golpe por presentación; riser que termina en el corte |
| Acción | 6.4 – 9.6 | El programa resolviéndolo, con pantallas reales | Ritmo completo |
| Remate | 9.6 – 11.2 | El impacto más grande | El golpe más grande |
| Firma | 11.2 – 14.2 | Logo que aterriza + fecha o llamado a la acción; se sostiene 1–1.5 s | Golpe final corto y caída natural; nada después |

Un **momento de silencio** (0.5 s) antes del remate pega mucho. Ritmos que funcionaron: cascada que acelera (intervalos
de 0.62 a 0.32 s), frenesí tipo tragamonedas (0.22 → 0.07 s), ostinato que acelera hasta cortarse en seco.

**Tráiler para usuarios (~75 s)** (tráiler de los videos de referencia, `aprendizajes/tecnica-trailer-entrevista.md` §1):
- 10 escenas: gancho → problema → logo **en el golpe del clímax de la música** → 5–6 bloques de una función real cada uno
  → ranking o progresión → cierre «Entra hoy» con la liga → remate épico («TEMPORADA 1»).
- Todo amarrado a la rejilla de la música: las escenas duran un número entero de beats.
- La voz de cada escena **cabe** antes del corte (si no, se corrige el guion, no se enciman escenas).

**Presentación para dirección (~2 min):** voz formal con emoción, tomas cortas de 1.5–3 s amarradas a palabras clave,
cifras agregadas reales (nunca datos personales), pantallas de la demo y llamado a la acción («Aprobemos el
lanzamiento»).

**Siempre:** mostrar **cómo cambia el trabajo diario** (R15), la **progresión** o evolución (R17) y lo épico **al
final** (R16). Sin tiempos muertos (R3).

### 1.5 Voz

- **Una voz de marca** elegida por el usuario con muestras (en VideoStudio, Fish Audio; por defecto «la que elija
  enérgica», ver `docs/voces.md`). Si ninguna muestra le gusta, se buscan mejores (R43). **Nunca** voces robóticas ni
  edge-tts (R42, R47).
- **Una etiqueta de emoción por frase**, al inicio: `[excited]`, `[shouting]`, `[confident]`, `[curious]`,
  `[whispering]`, `[proud]`. No se leen en voz alta (R45).
- Frases **cortas** (en teasers, ≤ 2 s cada una), de tú o formales según el público; **nunca leen palabra por palabra
  el texto de la pantalla**. Signos correctos: «¡…!» en afirmaciones, «¿…?» solo en preguntas.
- **Varias tomas por frase y elección automática** (`aprendizajes/tecnica-teasers.md` §5): parecido con el guion ≥ 0.85, no leyó
  una etiqueta, cabe en su hueco, sin silencios internos > 0.42 s, no corta la última sílaba, expresiva (≥ 1.2
  semitonos de variación) y con la entonación correcta. Gana la más expresiva entre las válidas.
- **El nombre de la marca es lo que más falla** (las siglas del nombre salen mal leídas): pide más tomas y compáralas
  contra la forma fonética («nuestro nombre»).
- Limpieza (sin cortar colas) y nivel a −16 LUFS; tiempos por palabra para amarrar textos y efectos.
- Revisa sobre todo **la última frase**, el remate (R49). Si cambia un dato, **se regraba la voz**, no solo el texto
  (R50).

### 1.6 Música y sonido

**Música** (R52–R56):
- **Continua de principio a fin**, sin huecos ni cortes raros. Puede ser la pista del usuario, música de otro proyecto
  suyo o música **original** sintetizada. También se le puede pedir un estilo o un prompt para que él la genere.
- **Pista del usuario, al compás** (`aprendizajes/tecnica-trailer-entrevista.md` §1.7):
  - mide bpm, beats y **fase** en el audio ya editado (no lo supongas: tres medidas de la misma pista daban 1.6 s de
    deriva en 75 s);
  - el **golpe del clímax** cae en el momento fuerte de la imagen (el logo, la revelación);
  - los saltos entre secciones van **en un corte de imagen y en compás**, cortando la sección mientras sigue en alto,
    con crossfade de 30–80 ms que termina en el tiempo fuerte y un whoosh o un título encima;
  - termina con **el golpe final de la propia pista**, sin fundido artificial;
  - mide el volumen cada 50 ms alrededor de cada unión: un hueco de −28 dB entre clímax «se escucha feo».
- **Música original** (`aprendizajes/tecnica-teasers.md` §6.1): rejilla de 140–150 bpm para acción, un golpe en cada corte, risers
  que terminan exacto en el golpe, la melodía solo en los huecos de la voz, cierre en tonalidad mayor y un golpe final
  corto **sin nada después**.
- Bajo un momento cómico, la música baja −6 dB en vez de cortarse.

**Efectos de sonido** (R57–R62):
- **Cada acción visible lleva su sonido**: caídas, entradas, cortes, textos que golpean, el logo. Nunca se entrega un
  video mudo.
- Whoosh unos 0.12–0.2 s antes de cada cambio de escena; riser que termina en el golpe; golpe en cada palabra fuerte.
- Desamontonar: un sonido de la misma familia a menos de 80 ms de otro (150 ms entre pesados) se quita.
- Variantes del mismo efecto para que no suene a ametralladora; paneo según dónde está el objeto.
- **Prohibido:** campanitas o ding al final, fanfarrias, coros sostenidos, **latidos**, frenones de cinta, saltos de
  música y sonidos descargados. Cierre = **golpe corto + caída natural a silencio** (0.12–0.35 s).

**Mezcla** (`aprendizajes/tecnica-teasers.md` §6.5):
- La voz manda: ducking de la música bajo la voz (mejor por bandas: medios −11 dB, graves y agudos −4.5 dB) y efectos
  −6 dB mientras habla. Meta: voz ≥ +10 dB sobre el fondo en 300–4000 Hz en cada palabra.
- Nivel final −14 a −16 LUFS y pico real ≤ −1 dBTP, **medidos en el archivo final** (el objetivo −14 salía −15.5).

### 1.7 Imagen: calidad de tráiler

Referencias del look aprobado: `aprendizajes/referencias/`. Recetas con números: `aprendizajes/tecnica-teasers.md` §3.

- **Render:** con la GPU (no la integrada ni la CPU), a 2× y reducido en luz lineal; todo determinista (azar con
  semilla) para que borrador y final sean idénticos.
- **Cámara siempre en movimiento** (R6, R65, R66): empuje lento durante toda la pieza, deriva de mano suave, paralaje;
  **sacudida solo en golpes**. Tomas de cine: lente que cambia por toma, órbitas, contrapicados.
- **Animación con anticipación, rebase y asentamiento**: nada lineal ni rígido. Squash and stretch en impactos;
  movimiento secundario; personajes que respiran y parpadean.
- **Partículas y efectos hechos con cuidado** (R69): líneas de velocidad, chispas, anillo de impacto, confeti,
  destellos; cuadro de impacto (3 cuadros en negativo + aberración cromática). Nunca figuras planas pegadas encima.
- **Luz:** principal cálida, contraluz frío, borde de color por personaje, sombras de contacto suaves. Nada plano ni
  gris; blancos limpios y colores saturados.
- **Post:** bloom solo en los brillos, gradación suave, viñeta, grano fino, profundidad de campo en primeros planos,
  desenfoque de movimiento real en lo rápido.
- **Pantallas reales** en un teléfono que flota en 3D, con macros nítidos y de fondo la misma pantalla desenfocada.
- **Física creíble** (R68, R70, R110): objetos con grosor que no se atraviesan, sin siluetas encimadas ni fantasmas; lo
  importante se lee desde la cámara.
- **Cuadro lleno**, sin fondo vacío (R22). El estilo 2D que se ve 3D le encanta (R72).
- **Recortes limpios** en pelo, esquinas y ropa; en stickers, fondo transparente real (R73, R74).
- **Fiel al producto** (R71): si el video muestra algo que la app no hace, se arregla en la app o en el video.

### 1.8 Textos y logo

**Textos** (R29–R33):
- 1–3 palabras por pantalla, en MAYÚSCULAS, en español y con el vocabulario del programa. La frase clave, grande, en
  el color de acento y al centro (R31).
- Estilo «de juego»: contorno grueso, sombra dura, relleno con degradado; llegan grandes y «golpean» al asentarse.
- **Nunca aparecen antes de que la voz los diga** (como máximo 0.03–0.06 s antes de la palabra).
- **No tapan lo importante**: van más abajo o donde no hay acción, dentro de las zonas seguras del formato. Cada
  formato tiene su propio acomodo (el horizontal no es un recorte del vertical) (R32).
- Subtítulos quemados para ver sin audio (WhatsApp): trozos de 2–3 palabras con la palabra que se dice en color.

**Logo y cierre** (R37–R40, R5):
- El video cierra con el **logo del programa**: aterriza con impacto, su propio símbolo hace un destello y suena un
  efecto corto. **Si el logo ya trae su símbolo, no se le agrega otro.**
- Nítido: a su resolución o más chico, **nunca agrandado**; con fondo transparente.
- Fecha o llamado a la acción en una píldora corta («ESTE LUNES», «Entra hoy»).
- El último cuadro se sostiene 1–1.5 s; el final **no se corta de golpe** (unos 2 s desde el último golpe).

### 1.9 Render

- **Borrador con el look final** a media resolución (540×960) → revisión → final (1080×1920). Un borrador pobre se
  percibe como «horrendo»: nunca enseñes un borrador sin el look final (R63).
- La PC **renderiza un video a la vez**: la preparación va en paralelo, los renders en serie (R100, R101).
- Final: H.264 High, `yuv420p` en rango tv, BT.709, `faststart`; CRF 15–17 (borrador 20–22). 30 fps salvo acción muy
  rápida (60 fps duplica el render y el peso).
- Escribe a un nombre temporal y renombra solo cuando el archivo se valida (un MP4 interrumpido quedó de 48 bytes).

### 1.10 Revisión automática y autocrítica

- **Revisión automática** después del render (ver `docs/calidad.md`): formato `yuv420p`, sonoridad dentro de ±1 LU del
  objetivo, pico real ≤ −1 dBTP, huecos de audio, primer cuadro negro, duración (≤ 15 s en teasers) y hoja de
  contacto.
- **Mirar los cuadros** (hoja cada 0.5 s y cuadros clave): personajes completos y nada cortado por el borde, textos
  centrados y nítidos, logo sin símbolo duplicado, sin siluetas encimadas ni fantasmas (R110).
- **Sincronía** en 2–3 momentos: el golpe, una palabra con su texto, el logo. El usuario señala el segundo exacto: mide
  ahí (R109).
- **Comparar lado a lado contra las referencias** que gustaron, escribir qué se ve barato y arreglarlo antes de
  entregar (R112).
- **Privacidad** una última vez: ningún dato real sensible, nada que el calendario aún no revela.
- La IA no oye: mide la mezcla y pide al usuario que la escuche antes de compartir (R113). «¿100 % seguro de que quedó
  bien?»: solo di que quedó cuando lo verificaste (R111).

### 1.11 Entrega

- **Vertical** para celular y WhatsApp (el principal para usuarios) y **horizontal** para presentar (R91).
- **Copia ligera para WhatsApp** (en dos pasadas, por debajo de unos 60 MB; para estados, más chica).
- Formato que abra en cualquier reproductor (`yuv420p`; el `yuvj420p` no abre en Windows) (R92).
- **Exportación editable para Premiere** cuando la pidan (R93).
- **Nunca sobrescribir la versión buena**: cada versión en su carpeta o con sufijo; la aprobada se copia aparte antes de
  experimentar (R94).
- **Decir la ruta** del archivo (R95), qué música y qué tipografía se usaron (R36) y dejar el material en bruto
  ordenado (R96).
- Extra útil: versión solo con voz y la narración en WAV, para que el usuario ponga su música.

### 1.12 Corregir sin romper

- **Cambia solo lo que se pidió** (R104) y no aplanes lo que ya funcionaba.
- Si un retoque masivo empeora, **regresa a lo anterior** y arregla una por una (R75).
- Lo que pide a mitad de un trabajo se anota como pendiente y se hace en orden (R105).
- Avísale el avance sin que pregunte (R106); cancela o pausa en cuanto lo pida (R107); cuando dice que algo está mal,
  confírmale que se está rehaciendo (R108).
- Con prisa: entrega ya una versión que sirva y sigue puliendo la buena (R103). Si todo salió horrendo, empieza de cero
  llevando lo aprendido (R102).

---

## 2. Reglas del usuario (G) para revisar antes de entregar

**Duración y ritmo**
- [ ] Teaser ≤ 15 s; otras piezas con su duración (R1, R2).
- [ ] Sin tiempos muertos ni pausas que rompan el timing (R3); mucha energía (R4); movimiento constante (R6).
- [ ] El final respira unos 2 s, no se corta de golpe (R5).

**Gancho e idea**
- [ ] Gancho en el primer segundo, urgente y enérgico, sin efectos falsos (R7–R9); sirve para toda la serie (R10).
- [ ] Insinúa sin revelar y respeta el calendario (R12–R14).
- [ ] Motiva y muestra cómo cambia el trabajo diario (R15); lo épico al final (R16); hay progresión (R17).
- [ ] Usa elementos reales del producto (R18); personajes que hacen algo físico y con chiste (R21); cuadro lleno (R22).

**Tono y texto**
- [ ] Tono según el público; formal para dirección (R25–R27); todo en español (R28).
- [ ] Letra bonita y legible (R29); no tapa lo importante (R30); se adapta a cada formato (R32).
- [ ] El texto no aparece antes que la voz (R33); queda registro de música y tipografía (R36).

**Logo**
- [ ] Cierra con el logo (R37); sin duplicar su símbolo (R38); nítido, sin agrandar, fondo transparente (R40).

**Voz**
- [ ] Natural, fluida, con emoción por frase; nunca robótica ni edge-tts (R42, R45, R47, R51).
- [ ] La voz de la marca, más formal para dirección (R48); el remate suena bien (R49); regrabada si cambió el texto (R50).

**Música y sonido**
- [ ] Música en todo el video, sin huecos ni cortes raros (R52, R53).
- [ ] Un sonido por acción (R57); nada mudo (R56); sin campanitas, fanfarrias ni latidos al final (R58, R59).

**Imagen**
- [ ] Vistoso y bonito, calidad máxima (R63, R64); cámara, luz y efectos (R65); tomas de cine (R66).
- [ ] Fluido y real (R67); objetos con grosor que no se atraviesan (R68); muchas animaciones (R69).
- [ ] Lo importante se lee desde la cámara (R70); fiel a la app (R71); bordes limpios (R73, R74).

**Recursos y privacidad**
- [ ] Reusa los recursos que ya existen o que dio el usuario (R77, R78); nada de relleno ajeno (R79, R80).
- [ ] Sin nombres ni teléfonos reales de clientes; sin inventar personas reales (R88, R89).

**Entrega y proceso**
- [ ] Vertical y horizontal; abre en cualquier reproductor; Premiere si lo pide (R91–R93).
- [ ] Versiones guardadas sin sobrescribir; ruta dicha; material ordenado (R94–R96).
- [ ] Un agente por video; renders en serie; corregir solo lo pedido (R99–R101, R104).
- [ ] Revisado: segundo a segundo, cuadros sin fantasmas, comparado contra referencias, mezcla medida (R109–R113).

---

## 3. Lo que el usuario odió o rechazó, y por qué

| Video | Lo que dijo | Causa | Regla que dejó |
|---|---|---|---|
| Persecución del personaje sorpresa v1 | «la idea es buena pero el video da tremendo asco» | Fantasmas por mal desenfoque de movimiento, luz plana y lavada, estantes como cajas planas, voz robótica, no usaba los dibujos oficiales | Calidad de tráiler, recursos reales, voz Fish |
| Borradores de campaña | «estás haciendo videos demasiado horrendos» | Voz de Microsoft, recursos inventados, poco vistosos | Borrador con el look final |
| Tráiler v5 sin «¡Alerta!» | «mal mal mal… la voz se escucha muy muy plana» | Al corregir se fue la energía del gancho | Corregir solo lo pedido, conservar la urgencia |
| Tráiler v4 | «alerta suena super rata… la pantalla rota se ve bien falso» | Sonido barato y efecto falso sobre la UI | Urgencia con luz, sonido y movimiento |
| Tráiler (primeros cortes) | «el corte… se escucha feo», «se ve un poco fea la letra» | Salto de música a media frase, letra débil, cartas genéricas, tomas planas | Saltos de música en corte y compás; recursos reales |
| Voces de Microsoft y primeras muestras | «son voces muy robóticas», «no me gustó ninguna» | Poco naturales | Una voz natural elegida por el usuario |
| Teaser «cabezas y cuerpos» v2 | «no me agradó… cómo se escuchó al final y el latido» | Fanfarria al final y latido | Cierre corto y seco |
| Teaser-01 v1–v2 | «ponle sonido», «la última campanita… no va» | Salió mudo y luego con campanita | Nunca mudo; sin campanitas |
| Tibu, boceto | «no se le ve la aleta… cartas más gruesas… que no se traspasen» | No se leía desde la cámara; objetos delgados que se atravesaban | Física creíble, que se lea |
| Tibu v3 | «se ve mal en blanco, no pusiste el reverso» | Reverso genérico en lugar del real | Usar el recurso real |
| Pasarela v1 | «cortes de música… raros», «una silueta negra traspasa», «que el final no se corte tan pronto» | Música que se frenaba, siluetas encimadas, final abrupto | Música continua, revisar cuadros, final que respira |
| «El manejo de tu cuenta», primer corte | «cartera, no cuenta… pausas… rompe el timing» | Palabra equivocada y tiempos muertos (14.5 → 11.9 s) | Vocabulario del producto, sin pausas |
| «La moneda de la empresa» | «ese lo odié» | Sin razón dada | Si no gusta, se descarta completa |
| Mascotas a oscuras en teasers | «ya serán mostradas» | No cuadraba con el calendario de revelación | Misterio según el calendario |
| Personajes tipo emoji | «esos personajes no me agradan» | No seguían la temática | Personajes con la misma temática |
| Entrevista v1 (no rechazada) | «prodúcelo mucho mucho más» | Faltaban efectos, cámara, luz y sonido | Producción alta |

## 4. Lo que le gustó, y por qué

| Video | Lo que dijo | Por qué |
|---|---|---|
| Presentación para dirección | «casi está perfecto, solo falta que la música esté en todo el video» | Formal con emoción, edición rítmica |
| Tráiler para usuarios v3 y v4 | «guárdalo porque es muy bueno», «está genial» | Energía, gancho y «TEMPORADA 1» épico |
| Gancho A | «A» | «¡Atención, atención! ¡Apareció un personaje sorpresa!», sirena y zoom al cartel |
| Teaser-01 (los monitos juntos) | «me quedo con… el de los monitos todos juntos» | Simple, lleno y con su sonido |
| Teaser Tibu | «casi excelente» | Cartas reales con caras y guiño a *Tiburón*; referencia de calidad |
| Teaser cambio de ropa v3 | «me quedo con… el cambio de ropa» | Ropa real del juego y chiste físico; referencia de calidad |
| «El manejo de tu cartera» arreglado | «haz la pasarela» (sí al nivel) | Ritmo ágil, cada momento cae en su palabra |
| Arte 2D que se ve 3D | «eso me encantaba» | Volumen sin el costo del 3D |
| Video de otro proyecto de juego | «me encanta el concepto» | Épico; la frase clave grande, amarilla y al centro |

**En común:** algo real del producto haciendo algo físico y chistoso, un giro, y cero carteles o texto de relleno.

---

## 5. Trampas más comunes y su arreglo

| Trampa | Arreglo |
|---|---|
| El navegador sin pantalla dibuja con la CPU o la GPU integrada (lento y feo) | Flags de GPU de alto rendimiento; anotar qué GPU tocó en el log |
| Borrador y final salen distintos | Azar con semilla antes de cargar la escena |
| Las animaciones de la app corren con el reloj real | Reloj falso o tiempo virtual; animaciones CSS en pausa y puestas al tiempo del cuadro |
| Captura borrosa con la grabación de video de Playwright | Captura cuadro a cuadro con escala 3× y tiempo virtual |
| `evaluate` se cuelga con el reloj virtual en pausa | Evaluar sin esperar la promesa; abrir las vistas 3D en tiempo real antes del primer cuadro |
| El recorte de la captura sale en blanco | Sumar el desplazamiento de la página al recorte |
| Logo borroso o con símbolo duplicado | Nunca agrandarlo; destello sobre su propio símbolo |
| Fondo de marca pixelado | Reconstruirlo por código a la resolución final |
| Texto descentrado con espaciado abierto | Centrar por la tinta real, no por la caja |
| La voz lee la etiqueta de emoción o corta la última sílaba | Detectarlo con la transcripción; cola por debajo de −18 dB; dejar 60–80 ms de aire |
| La marca mal pronunciada | Más tomas; comparar contra la forma fonética |
| Pregunta en lugar de afirmación en la voz | Comparar el «?» de la transcripción contra el guion |
| Música que tapa la voz o desaparece | Ducking por bandas con anticipación, no bajar todo |
| Cortes raros de música | Saltos en corte de imagen y en compás; medir el volumen en la unión |
| Sonoridad dispareja entre piezas (−11 a −20 LUFS) | Normalizar por LUFS medido + limitador de pico real; medir el archivo final |
| Campanas, fanfarrias, latidos, frenones | Cierre corto y seco |
| Golpe de audio fuera de su cuadro | Imagen y sonido leen la misma línea de tiempo; verificar el desfase |
| Archivo enorme a 60 fps con grano | Versión de distribución ligera |
| MP4 roto por interrupción | Escribir a temporal, validar y renombrar |
| Pieza de más de 15 s | La revisión falla si se pasa |
| El reproductor de Windows no abre el video | `yuv420p` en rango tv |
| Orillas visibles al sacudir la cámara | Zoom ligero de 1.02 y bordes reflejados |
| Destellos que se comen un título o una cara | Limitar la luz al 35 % sobre caras, subtítulos y títulos |
| Las ediciones a mano se pierden al regenerar | Rehacer encima de la versión editada o pedir al usuario que vuelva a aplicarlas (pendiente en la app) |

---

## 6. Producción con varios agentes (piezas grandes)

Cuándo: una pieza muy producida (la entrevista v2) o varios videos a la vez. **Un agente por video** si los públicos
son distintos (R99); dentro de una pieza grande, **un agente por capa** con un orquestador (R101). Detalle completo:
`aprendizajes/tecnica-trailer-entrevista.md` §3.5–§3.6.

1. **Línea de tiempo maestra única (`cues.json`)**, escrita por el orquestador:
   - cabecera: versión, fps, duración, número de cuadros;
   - rejilla de beats y compases;
   - **zonas** en px del cuadro final (arriba, subtítulos, bordes, teléfono, cierre) y **zonas protegidas** (dónde va
     la cara: ahí no se ponen gráficos);
   - mapa a la fuente (qué cuadro de la fuente va en cada segundo de salida);
   - `eventos[]`: `{t, tipo, fuerza 1–3, palabra, nota…}` (corte, golpe, título, sticker, zoom, whip, freeze,
     silencio dramático, cierre…), con una `nota` en lenguaje natural para el agente dueño;
   - al final se listan los **huecos de más de 1.5 s sin eventos visibles** y se rellenan.
2. **Bandera `CONGELADO`**: un archivo vacío que dice «`cues.json` ya no cambia». Cada agente anota en su salida qué
   versión de cues usó.
3. **Una carpeta por dueño** (gráficos, recortes, luz, sonido). Nadie escribe fuera de la suya; leer la de otros sí,
   copiar en vez de modificar. Al terminar deja **`LISTO`** y un **manifiesto** (por pieza: id, t0, t1, posición del
   centro, capa, cuadros, modo de fusión y los eventos de sonido que pide).
4. **Integrador tolerante**: compone con lo que exista (se puede probar con piezas parciales), con un **orden fijo de
   capas**, render por partes k/n y unión sin recomprimir.
5. **El agente de sonido integra el sonido**: cada evento visual tiene su sonido, desamontona, ducking espectral bajo
   la voz y verifica el requisito de +10 dB por palabra.
6. **Convivencia**: un render pesado a la vez, máximo 2 procesos pesados por agente, presupuesto de disco y revisar el
   espacio libre antes de escrituras grandes, no matar procesos ajenos, no tocar la fuente ni versiones anteriores, solo
   datos de demostración.
7. **Estándar común**: un documento de look, sonido, formato, voz, recursos y reglas que todos leen primero, más una
   pieza de referencia aprobada.
8. **Paquete para Premiere** (si lo piden): grupos con su carpeta de medios, todos los tiempos en cuadros enteros,
   ProRes 4444 con alfa directo recortado al tamaño visible, XML FCP7 armado al final y **verificado recomponiendo**.

---

## 7. La ficha de marca de cada programa

Antes del primer video de un programa, arma su ficha (copia la estructura de `aprendizajes/caso-referencia.md`):
identidad y lema, logo (¿ya trae su símbolo?), colores y fondo, tipografías, **vocabulario obligatorio y prohibido**,
voz elegida, música, personajes y recursos reales, públicos y tono, privacidad (qué datos nunca), calendario (qué no
se revela todavía) y formato. La captura de la liga llena una parte (nombre, logo, colores, fuentes, textos); el resto
se confirma con el usuario.

---

## 8. Qué hace VideoStudio solo y qué todavía se hace fuera

Estado al 9-nov-2026. «Nuevo» = llegó con la rama `aprendizajes-videos-de-programas`. Se probó UNA vez de punta a
punta (excalidraw.com → teaser 9:16 de 15 s, ver `docs/uso-app.md` §3.1.2): funciona, pero con una página casi vacía
el video sale monótono.

**Ronda 2** (rama `calidad-maxima`, 9-nov-2026, «cualquier video con IA, a calidad final desde la primera»): lo que
se hacía fuera para la entrevista v2.1, el tráiler v6 y los teasers v3 pasa a ser nativo, cada parte con su módulo y
su documento: compositor por cuadro e ingesta (`docs/cuadro.md`), cámara (`docs/camara.md`), edición por palabra y
karaoke (`docs/edicion.md`), recortes de persona (`docs/recortes.md`), audio de producción (`docs/audio-pro.md`),
escenas HTML/three.js (`docs/escenas.md`), Taller de creación y biblioteca semilla (`docs/taller.md`,
`docs/biblioteca-semilla.md`), crítico interno (`docs/critico.md`) y el director con plantillas por familia
(`docs/director.md`). Las filas marcadas **Ronda 2** dicen dónde vive cada cosa; la prueba de punta a punta de cada
familia la hace el integrador.

| Paso | VideoStudio lo hace solo | Todavía fuera o pendiente |
|---|---|---|
| Entrevista, brief y plan | Sí: chat con la IA, tipo de video, plan de edición, ajustes por chat. **Ronda 2**: una plantilla por familia (entrevista, tutorial, evento, producto, reel, teaser, explicativo, anuncio, app…) con su receta y un ejemplo que valida; paso director que decide qué usar de la Biblioteca y qué crear (`docs/director.md`) | Medir en videos reales cada familia |
| Guía de producción en cada plan | **Nuevo**: `produccion.md` en todas las plantillas y `produccion_chat.md` en el chat (reinyectada por huella en sesiones abiertas). En la prueba real (9-nov) la IA siguió la entrevista, propuso 3 ideas con boceto y dejó la voz en `_locucion` | Medir en más videos reales si la IA la sigue |
| Pegar una liga y capturar el programa | **Nuevo** (`docs/programa.md`, `docs/uso-app.md` §3.1.2): capturas de celular y escritorio, recorrido grabado cuadro por cuadro con reloj falso, marca (logo sin fondo y lockup, color), aviso de inicio de sesión con formulario «Cuenta de prueba», ficha para la IA | Datos inventados por API, recorridos que «usan» el programa (dibujar, llenar) y acciones con marcas por evento (técnica del walkout y del tráiler): fuera |
| Tipo de video «promo de app o programa» | **Nuevo**: plantilla propia (gancho, beneficios con pantallas reales, llamado a la acción, ≤ 15 s) | — |
| Ideas con boceto | La IA las propone en texto | Bocetos con imagen: fuera |
| Voz Fish con emoción | **Nuevo** (`docs/voces.md`): motor Fish, voz predeterminada, varias tomas con elección automática y tiempos por palabra; chip «Ponle la voz» con las frases de `_locucion` (subtítulos sin etiquetas y solo donde no tapan otro texto) | La voz se agrega **después** del plan; «guion de voz primero» (armar el plan alrededor de la voz medida) y «cambié la voz → recalcula todo»: pendientes |
| Música | Tramos por compás con crossfade, ducking, mezcla por LUFS; **nuevo**: música original sintetizada (`docs/musica-original.md`) | Edición automática de la pista del usuario (detectar clímax, terminar en su golpe final, medir uniones): parcial, se revisa a mano |
| Efectos de sonido | SFX sintetizados por tipo (whoosh, golpe, boom, riser) o por archivo; **nuevo**: efectos originales. **Ronda 2**: bus «evento visual → sonido» y desamontonar en `audio_pro` (`"bus":"auto"`), sin campanitas al final | — |
| Efectos de imagen | Catálogo de cámara, partículas, luz, color, transiciones y presets; escenas animadas con física y personajes. **Ronda 2**: escenas HTML/three.js con contrato `iniciar/dibujar(t)/rapidos/eventos`, Biblioteca semilla (títulos slam y pop, karaoke, teléfono, notificación, contador, partículas, fondo de rayos, logo que aterriza, luz GLSL) y Taller que CREA lo que falte con crítica antes de usarlo | Motor 3D o de sonido del propio programa y física de muchos objetos (Blender): fuera |
| Cámara virtual anclada a una cara (whips, tilts, cobertura) | Parcial: efectos de cámara por toma. **Ronda 2**: cámara por cuadro anclada a cara, cursor o acciones, con golpes en cues, whip, tilt, sacudidas y cobertura (`cuadro.camara`) | — |
| Recorte de persona (texto detrás, freeze tipo sticker) | **Ronda 2**: `cuadro.persona` (texto detrás, freeze sticker) | — |
| Luz con zonas protegidas | Parcial: flash, bloom, light leak. **Ronda 2**: `luz` con caras y texto protegidos y look (LUT, curva S, balance, viñeta, grano) | — |
| Subtítulos | Overlays con palabra resaltada y `.srt`. **Ronda 2**: karaoke nativo (trozos de 2-4 palabras de la línea de palabras + `de.karaoke_pop`, lejos de las caras) | — |
| Formatos | Versión para otra red con textos que caben y zonas seguras | Recomponer la misma animación (no reencuadrar): fuera |
| Revisión automática | **Nuevo** (`docs/calidad.md`): `yuv420p`, sonoridad ±1 LU, pico ≤ −1 dBTP, huecos de audio, primer cuadro negro, hoja de contacto. **Ronda 2**: crítico interno con chequeos medibles y crítica visual contra las referencias, con vueltas antes de mostrar nada (`"critico"`) | — |
| Entrega | Render, copia ligera para WhatsApp (**nuevo**), exportar a Premiere/Resolve/OTIO desde el plan | Paquete Premiere por capas de trabajo hecho fuera del plan: fuera |
| Varios agentes con `cues.json` | **Ronda 2**: la línea maestra vive en el plan (`cues` anclados a palabras, tomas o acciones) y el paso director reparte lo que se usa y lo que se crea | — |
| Ediciones a mano + regenerar | Historial de versiones | Fusionar lo editado a mano con un plan regenerado: pendiente |

Cuando se cierre un pendiente, actualiza esta tabla y, si cambia lo que la IA puede hacer, las guías `produccion*.md`.

---

## 9. Palabras que usamos

- **Gancho:** lo que atrapa en el primer segundo.
- **Beat / compás:** el pulso de la música; un compás son 4 beats. Los cortes caen ahí.
- **Riser:** sonido que sube y termina en un golpe. **Whoosh:** soplo de un movimiento o un corte.
- **Ducking:** bajar la música mientras habla la voz.
- **LUFS / dBTP:** cuánto suena el video en promedio y el pico máximo real; se miden en el archivo final.
- **Llamado a la acción (CTA):** lo que queremos que haga quien lo ve («Entra hoy», la liga).
- **Hoja de contacto:** una imagen con cuadros del video cada medio segundo, para revisarlo de un vistazo.
- **Datos de demostración:** datos inventados para grabar el programa sin mostrar a nadie real.
- **Ficha de marca:** todo lo propio de un programa (logo, colores, palabras, voz…).
