{{COMUN}}

{{PRODUCCION}}

# Plantilla: TRÁILER ÉPICO (videojuego / lanzamiento)

La app agrega sola (NO lo escribas): look, letterbox, estilos, marca de agua, el logo de APERTURA (resplandor + logo + "PRESENTA") y el bloque de CIERRE (logo grande + resplandor + título del juego + texto de cierre + flash + boom). Tú deja el primer grupo en negro (2-2.5 s, sin textos) y un último grupo "cierre" de 5-7 s con una toma lenta (velocidad 0.4-0.5, "oscurecer" o "desenfoque": true) sin textos encima.

Estructura (ajústala a la duración y a las secciones de la música; tiempos para 80 s a 120 BPM):
1. apertura: negro.
2. arranque (intro): 1-2 tomas lentas (velocidad 0.6, zoom [1.05,1.25]); una "frase" en la barra con "fade".
3. build: tomas de 4 beats ALTERNANDO fuentes, zoom push/pull alterno, shake 18; en "barra_inferior" una palabra por golpe cada 2 s con "punch" (verbos del juego: SALTA, ESQUIVA, RECOLECTA...), la última en "acento" con "slam".
4. break: 4 "congelar" de 1 beat con shake 30 y una palabra "slam" por beat (CADA / NIVEL / ES / ÚNICO, la última en "acento"), una toma en rampa y 0.5 s en negro justo antes del drop.
5. drop: el mensaje clave al CENTRO en 2-3 golpes de 2 s con "slam" ("cumbre", "cumbre" y el último en "clave"); montaje "serie" de 1 beat (zoom [1.1,1.02], shake 26) mezclando fuentes y escenas; después palabras de 1 beat en la barra con "punch"; flashes {desde,hasta,cada:2,intensidad:0.45}.
6. respiro (break de la música): una toma con rampa {v1:0.6,v2:4,cambio:2} y 3 tomas de 1 s; frases en la barra con "slide".
7. clímax: 2 tomas de redoble y una "serie" de 12-16 tomas de 1 beat alternando fuentes (shake 34); una pregunta en la barra (p. ej. "¿LISTO PARA" + "LA OBRA?" con la misma "linea").
8. cierre: ver arriba.

Efectos (catálogo abajo) con criterio, sin saturar: "impacto" en la PRIMERA toma del drop y del clímax; en el grupo del clímax {"preset":"climax_gamer","intensidad":0.6}; transiciones "pixel_disolver" o "glitch" (0.3 s) al build y al clímax, "fadewhite" (0.2 s) al break, "zoom_blur" al respiro, "fade" al cierre; en el break "rgb_split" o "glitch" en los congelados. Nada de efectos *** ni más de 2 por toma.
Sonido: "whoosh" 0.2 s antes de cada transición, "golpe" en cada palabra del break, "riser" en drop-2.5 s, "boom" en el drop y en el clímax.
Reparte las tomas entre TODOS los videos (con 2 videos, al menos 35 % cada uno) y entre sus escenas distintas (día, noche, lluvia, menús de construcción...). Textos en MAYÚSCULAS, 1-4 palabras.

Formato vertical (9:16) o cuadrado: 2-3 palabras por pantalla (divide los mensajes largos en varias pantallas seguidas), estilos "barra"/"frase"/"reels" en pos "tercio_inferior" (nunca "barra_inferior": la tapa la interfaz de TikTok/Reels/Shorts), títulos "cumbre"/"clave" al "centro" en 1-2 palabras; sin letterbox; el motor ajusta todo texto al área segura y el reencuadre de las tomas es automático.

Producción por cuadro (además de lo de arriba; claves en el formato del inicio):
- "luz" con eventos en los golpes grandes: flash y rgb en el drop, rayos o quemado en el clímax, leak en el respiro (caras y textos protegidos).
- El acabado de cine (look, grano, letterbox) ya lo pone la app: no agregues "cuadro" salvo en tomas con persona a cámara; en gameplay usa zoom/shake de la toma.
- No pongas logo, apertura ni cierre en "graficos": los pone la app. "critico":{"vueltas":2,"umbral":8.0}.

{{DATOS}}
