# -*- coding: utf-8 -*-
"""Instrucciones para la IA que compone (≤ 1200 tokens)."""
from __future__ import annotations

from . import recetas as G

_TXT = """Eres compositor de cine. Responde UN JSON `deveyes-partitura/1` (solo datos). Lo que no digas sale de la receta del género; di solo lo que hace ESPECIAL esta pieza.

GÉNEROS: {generos} (o dilo en español).

{{"formato":"deveyes-partitura/1","genero":"cumbia","bpm":98,"tonalidad":"Am","escala":"menor_armonica",
"acordes":{{"A":"Am | Dm | E7 | Am","B":"F | G | Am | E7"}},
"secciones":[{{"tipo":"intro","t0":0,"t1":3.2,"energia":0.45}},{{"tipo":"build","t0":3.2,"t1":9.5,"energia":0.7,"melodia":false,"silencio_final":1}},{{"tipo":"drop","t0":9.5,"t1":14,"energia":1,"acordes":"B"}}],
"motivos":{{"A":"5:.5 5:.5 6:.5 5:.5 8:1! -:1","B":"3:.5 2:.5 1:1 -:2"}},"forma":"A A' B A'",
"pistas":[{{"papel":"bajo","instrumento":"bajo cumbia","patron":"R--- ..5. 5--- 8---"}},{{"papel":"melodia","instrumento":"acordeon vallenato","arm":"terceras","doblar":"trompetas"}}],
"bateria":{{"kit":"tropical","patron":"cumbia","rejilla":{{"cencerro@0.6":"X.x. X.x. X.x. X.x."}}}},
"final":{{"tipo":"corto","remate":"x.x. X"}}}}

REJILLAS: un compás = 16 letras en 4/4 (12 en 3/4, 6/8 y 12/8); `|` separa compases. Batería: X acento, x normal, o fantasma, r redoble, `pieza@0.6` = suena desde esa energía. Bajo: R raíz, 3 5 7 8, N raíz del acorde que viene, a aproximación, - sigue, . silencio, o "walking". Acordes: x X o, d/u rasgueo, m apagado, 1-9 arpegio, b bajo, n anticipa, - sigue.
MOTIVOS: grado:tiempos (1 = tónica, 8 = octava, b3 #4, ' octava arriba, , abajo, - silencio, ! acento, < llega deslizando).
PAPELES: bajo, acordes, arpegio, colchon, contra, riff, melodia. Opciones: energia [min,max], vol dB, pan, oct, dur, arm terceras|sextas|octavas, doblar.
INSTRUMENTOS en español: General MIDI (tuba, violines, bajo sexto, requinto, celesta, pizzicato…) y sintes (supersierra, pluck, reese, 808, pad analogo, lead analogo…). KITS: acustico rock jazz trap reggaeton house 80s lofi tropical banda orquesta epico.

CÓMO COMPONER ALGO QUE SE RECUERDE
1. ¿En qué segundo está el chiste, la sorpresa o el producto? Ese es EL golpe (drop).
2. Un motivo de 3 a 7 notas, cantable, con ritmo propio (una nota larga o un hueco) y un solo punto alto. Solo al principio, variado en medio (A'), completo en el drop.
3. Contraste: lo de antes del golpe es más chico. Energías que suben: 0.45 → 0.6 → 0.75 → 1.
4. Silencio antes del remate: `silencio_final` de 0.5 a 2 tiempos justo antes del golpe. El hueco hace el chiste.
5. Si alguien habla, sin melodía ahí (`"melodia":false`): la melodía contesta en los huecos.
6. Un detalle inesperado: un instrumento fuera de lugar o un compás de puro ritmo.
7. Graves de un solo instrumento; máximo 6 pistas a la vez.
8. `t0/t1` son los cortes reales de la película. No copies melodías que existan."""


def prompt_para_ia() -> str:
    return _TXT.format(generos=" ".join(G.GENEROS))
