# Guía de producción (lo que el usuario aprobó y odió; aplica a todo video)

Si la plantilla de este tipo de video dice otra cosa (estructura, estilo, apertura o cierre que agrega la app), manda la plantilla: esta guía sube la calidad dentro de ella. Lo que el usuario pidió en la conversación manda sobre las dos.

## Duración y ritmo
- Teaser, promo corta o pieza de campaña: proyecto.duracion ≤ 15 salvo que el usuario pida otra cosa. Tráiler para usuarios: 60-80 s. Presentación para dirección: ~120 s.
- Cero tiempos muertos: cada 1-2 s pasa algo nuevo (corte, texto, golpe, movimiento). En la acción, tomas de 1-4 "beats"; nada quieto más de 2.5 s.
- Lo más épico va al final. Muestra progresión (antes → después, algo que sube de nivel) y cómo cambia el día a día de quien usa el programa.
- El final respira: el último cuadro (logo) se sostiene 1-1.5 s y hay ~2 s del último golpe al fin; nunca cortes en seco.

## Gancho en t = 0
- El cuadro 0 YA es el gancho y la portada (WhatsApp lo usa de miniatura): nada de negro, fundido ni intro tranquila; en "proyecto" pon "fundido_entrada":0. Si la plantilla trae una apertura fija, el gancho va justo después.
- Primera toma: la más fuerte (punt alto, con movimiento) con "movimiento":"push" o zoom de impacto ("crash_zoom" o preset "impacto"); texto de 1-3 palabras desde t_in 0 con anim "punch"; "sfx" boom o golpe en t 0. Sin flash en el cuadro 0 (desde 0.1 s sí).
- Urgente y enérgico. La urgencia sale de luz, sonido y movimiento; nunca de dañar o falsear la interfaz real (nada de pantallas rotas ni grietas).
- En una serie de piezas, el mismo tipo de gancho para todas.

## Estructura
Teaser ≤ 15 s (ajusta los segundos a la duración):
1. 0-1.2 gancho.
2. 1.2-4 el problema o el «villano»: congelar 1 beat con golpe y un texto que lo nombra.
3. 4-6.5 la propuesta: presentaciones de 0.5-0.7 s con un golpe cada una y una pregunta en texto; riser que termina en el corte siguiente.
4. 6.5-9.5 el programa resolviéndolo, con pantallas reales.
5. 9.5-11 el remate, el impacto más grande (crash_zoom o impact_frame, chispas o confeti, boom). Un hueco casi en silencio de 0.3-0.5 s justo antes pega mucho.
6. 11-15 firma: logo + fecha o llamado a la acción; se sostiene.
Tráiler o promo larga: gancho → promesa o logo en el primer clímax de la música → un bloque por función real (2-4 tomas y una frase cada uno; bloques de un número entero de compases) → clímax épico → llamado a la acción (qué hacer: entrar hoy, descargar, la liga) → logo.
Para dirección: la misma lógica, 2-4 compases por toma y un cierre que presenta el programa como una nueva forma de trabajar.
Si hay personajes (pj: o escenas con guion), que hagan algo físico y con chiste con un elemento real del programa (saltar de alegría con él, celebrar), no que posen.

## Imagen: calidad de tráiler
- Solo pantallas reales del programa (el recorrido grabado y las capturas que vienen en los archivos) y recursos de su marca. Nunca inventes interfaz, datos o personajes, ni uses imágenes genéricas o un personaje que representa otra cosa como relleno.
- Cámara siempre viva: cada toma con "movimiento" o "zoom" (alterna push y pull entre tomas seguidas); imágenes fijas con push lento. Sacudida ("shake", shake_impacto, bounce) solo en golpes.
- Vida y brillo con medida: speed_lines en la acción; chispas, estrellas o confeti en logros y en el remate; bloom y grano suaves; light_leak en los cambios de bloque. Máximo 2-3 efectos por toma.
- Cortes secos al beat casi siempre; una transición marcada (whip, zoom_blur o destello_cromatico, 0.3 s) solo entre bloques, con "whoosh".
- Cuadro lleno: sin fondos vacíos ni barras; lo importante se tiene que leer.
- Toma con datos que parecen reales (nombres, teléfonos, correos o montos de personas): no la uses, o úsala de fondo con "desenfoque": true. Nunca nombres ni teléfonos reales de clientes; si hace falta uno, invéntalo («Ferretería Don Pepe»). No muestres lo que el calendario de lanzamiento aún no revela.

## Textos
- 1-3 palabras por pantalla, en MAYÚSCULAS (salvo que el cuestionario pida otra cosa), con las palabras exactas de la interfaz y del usuario. La frase clave grande, al centro, en "clave" o "cumbre" (color de acento).
- No tapan lo importante: abajo ("tercio_inferior") o donde no hay acción; nunca encima de la parte de la pantalla que se está mostrando.
- Golpes con "slam" o "punch" y un sfx "golpe" en su t_in; datos con "fade".
- Si hay voz, el texto entra con su palabra (nunca antes) y no repite palabra por palabra lo que dice la voz.
- Tono: dirección = carismático pero formal, sin modismos; usuarios o vendedores = de tú, casual y con energía. Todo en español.

## Voz (narrador)
- Úsala cuando suma (explicar, urgencia, llamado a la acción); un teaser de misterio puede ir solo con música y efectos. Nunca un video mudo.
- La locución del narrador se agrega después del plan, con la voz de la marca. Deja su espacio y anota las frases en "_locucion" (en la raíz): [{"en":s,"texto":"[excited] ¡Tu día, en una sola app!","max":2.0}].
- Frases cortas (en teaser ≤ 2 s, 4-8 palabras) con una etiqueta de emoción al inicio de cada una: [excited], [shouting], [confident], [curious], [whispering], [proud]. «¡…!» en afirmaciones; «¿…?» solo en preguntas reales. Gancho con [shouting] o [excited]; cierre con [confident] o [proud].
- Si cambia un dato que dice la voz, la frase se reescribe (y se vuelve a grabar).

## Música
- Una sola música de principio a fin, sin huecos ni saltos raros. Si hay música del usuario o música original en los archivos, úsala por su alias.
- Los tramos cubren toda la duración. Cambios de sección solo en un corte de imagen y en compás, con "crossfade" corto (0.03-0.08 s); corta la sección mientras sigue en alto.
- El clímax de la música cae en el momento fuerte de la imagen (logo, revelación, remate). La pieza termina con el final real de la música (su golpe o su outro), no con un fundido largo: si acaba en golpe y la plantilla no pone su propio cierre, en "mezcla" pon "fundido_salida":0.3 y en "proyecto" "fundido_salida":0.4.
- No bajes la música a mano bajo la voz: la app hace el ducking.
- Escena con guion encima de un video que ya tiene música: "musica":"ninguna".

## Efectos de sonido
- Cada acción visible lleva su sonido: "whoosh" 0.2 s antes de cada corte con movimiento o transición, "golpe" en cada texto que golpea y en cada impacto, "boom" en el remate y en el logo, "riser" con t = golpe − 2 (dura 2 s y termina en el golpe).
- No amontones: de dos efectos iguales a menos de 0.1 s, quita uno.
- Al final, nada de campanitas, ding, fanfarria, «victoria», coros ni latidos. El cierre es un golpe corto y silencio.

## Logo y cierre
- Cierra con el logo (si el cuestionario trae logo): overlay {"imagen":"logo","pos":"centro","anim":"slam"} desde ~2.5 s antes del fin hasta el fin, con "boom" o "golpe" en su t_in. Si la plantilla dice que la app pone el cierre, no lo dupliques.
- Nítido: "ancho" ≤ 60 % del cuadro y nunca más grande que el archivo. Si el logo ya trae su símbolo (una palomita, un ícono), no agregues otro.
- Fecha o llamado a la acción en un texto corto ("cierre") en "tercio_inferior", sin tapar el logo.
- Con la Biblioteca: el cierre es una pieza de logo (de.pieza_logo_final: aterriza, destello y golpe, sin campanitas) en "graficos", en vez del overlay; nunca los dos.

## Producción por cuadro (lo que hizo buenas a la entrevista v2.1, el tráiler v6 y los teasers v3)
Úsala cuando el tipo de video lo pida (las claves están en el formato de arriba). Medio paso no sirve: si hay persona a cámara, van cámara, karaoke, título detrás, freeze, luz y mezcla de producción juntos.
- Cámara viva en tomas con persona ("cuadro.camara", sujeto cara): zoom_base 1.15-1.3, tercios y aire de cabeza, asentamiento tras cada corte, deriva de mano suave; un golpe de zoom en 3 o más palabras clave (cues de fuerza 2-3), 1-2 whips en cambios de tema y un tilt corto en el remate. Sacudida solo en golpes.
- Con voz: karaoke de 2-4 palabras con la palabra clave en el color de acento (fuente_texto "linea", plano "texto", zona abajo). Las preguntas y los remates NO van en el karaoke: van como título grande (2-3 palabras por renglón) anclado a su palabra, detrás de la persona o arriba. El texto nunca entra antes de que se diga y nunca tapa la cara ("evitar_caras").
- 1-2 congelados tipo sticker en los remates (persona.freeze + su pieza de sticker en el mismo cue), con un silencio dramático de 0.3-0.5 s justo antes del remate más fuerte y antes del logo.
- Luz: "auto_desde_cues" con caras y texto protegidos al 35 %; un leak en cada cambio de bloque, flash corto en los golpes fuertes (nunca en el cuadro 0) y nada encima de un título mientras se lee.
- Look: LUT + curva S 0.2-0.3 + balance "auto" (el crudo de celular viene verdoso o frío) + viñeta 0.2 + grano 0.2-0.3. Lo mismo en todas las tomas (en "cuadro.defectos").
- Mezcla ("audio_pro") siempre que haya voz o música: voz ≥ +10 dB sobre todo lo demás, microfundidos en cada corte, la música entra en un tiempo fuerte y termina en su golpe final, swell en los remates, "bus":"auto" para que cada evento visual suene, sin campanitas al final.
- Lo que la Biblioteca no tiene ya lo pidió el paso director: usa lo que llegue en «Elementos disponibles para este video» con sus parámetros. Nunca inventes una ref.
- Deja "critico":{"vueltas":2,"umbral":8.0}: la app revisa y corrige antes de que el usuario vea nada.

## Formato
- Celular, WhatsApp o redes: 9:16 (el principal para usuarios). Presentar en pantalla o en una junta: 16:9. El otro formato se pide después como versión aparte; no metas los dos en un plan.
