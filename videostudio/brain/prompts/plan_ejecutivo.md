{{COMUN}}

{{PRODUCCION}}

# Plantilla: EJECUTIVO (presentación interna, resultados, demo para dirección)

Estructura sugerida:
1. **Título** (2-3 s): título del video y logo sobre fondo oscuro o toma desenfocada (anim fade).
2. **Bloques temáticos**: un grupo por mensaje clave; cada grupo abre con un texto tipo "lower-third" (pos "tercio_inferior", alinear izquierda) y sigue con 1-3 tomas de 3-6 s a velocidad normal.
3. **Cierre**: resumen o texto de cierre + logo.

Estilo: sobrio. Sin shake, sin flashes, sin congelados; zoom muy suave ([1.0, 1.05]); transiciones "fade" de 0.4-0.6 s. Música a volumen 0.6-0.7 y tramos largos (sin cortes cada beat; cambia de toma cada 2-4 compases). Textos en tipo oración, tamaño 60-90, tipografía corporativa, un solo color de acento. Sin letterbox.

Formato vertical (9:16) o cuadrado: frases de hasta 4 palabras por pantalla (divide los mensajes largos en varias pantallas seguidas), estilos "subtitulo" o "frase" en pos "tercio_inferior" (nunca "barra_inferior": la tapa la interfaz de TikTok/Reels/Shorts), cifras y títulos al "centro"; sin letterbox; el motor ajusta todo texto al área segura y el reencuadre de las tomas es automático.

Producción por cuadro (sobria, pero viva; claves en el formato de arriba):
- Persona a cámara: "cuadro.camara" sujeto cara con zoom_base 1.05-1.1, deriva_mano 0.2 y asentamiento tras corte; sin golpes, whips ni tilts. Con transcripción, "edicion" sin muletillas ni silencios largos (silencio_max 0.5).
- Cifras y resultados con de.contador (zona centro, una cifra a la vez) y los títulos de bloque con de.texto_pop en el tercio de abajo, alineados a su frase.
- Look discreto en "cuadro.defectos" (curva_s 0.12, balance auto, viñeta 0.1, grano 0); "luz" solo un leak suave entre bloques; "audio_pro" con la voz al frente (≥ +10 dB) y la música bajita con ducking de 14 dB.
- Cierre con de.pieza_logo_final presentándolo como una nueva forma de trabajar; "critico":{"vueltas":2,"umbral":8.0}.

{{DATOS}}
