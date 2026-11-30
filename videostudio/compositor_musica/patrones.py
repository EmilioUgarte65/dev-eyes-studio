# -*- coding: utf-8 -*-
"""Patrones rítmicos con nombre. Todo son rejillas de texto: un compás se divide en tantos pasos como letras (los espacios no cuentan;
`|` separa compases).

Batería:   X acento · x normal · o fantasma · r redoble doble · t triple · f flam · . nada.   `pieza@0.6` = solo con energía ≥ 0.6;
           `pieza@0.3-0.7` = entre esas energías.
Bajo:      R raíz · 5 quinta · 3 tercera · 7 séptima · 8 octava · 4 · 6 · 2 · N raíz del acorde que viene · a aproximación · - sigue · . nada.
           Mayúscula/minúscula en r: 'r' raíz suave. Nombre especial: 'walking'.
Acordes:   x rasgueo/acorde · X acento · o suave · d rasgueo abajo · u arriba · m apagado · n acorde que viene (anticipado) · b bajo del acorde ·
           q quinta grave · 1-9 notas del acorde de grave a aguda (arpegio) · - sigue · . nada.
Riff:      dígitos = grados de la escala (a = 10 …); se usa en papel 'riff' con motivos en vez de rejilla.
"""
from __future__ import annotations

BATERIAS = {
    # ---------------------------------------------------------------- latinos
    "cumbia": {"bombo": "X... ..x. X... ....", "aro@0-0.6": ".... x... .... x...", "tarola@0.6": ".... x... .... x.xx", "guiro_largo": "x... x... x... x...",
               "guacharaca": "..xx ..xx ..xx ..xx", "conga": "..x. ..xX ..x. ..xx", "conga_grave@0.5": ".... .... X... ....", "cencerro@0.65": "X.x. X.x. X.x. X.x.",
               "maracas@0.4": "..x. ..x. ..x. ..x.", "timbal@0.85": ".... .... .... ..xx"},
    "cumbia sonidera": {"bombo": "X... .... X... ..x.", "tarola@0.5": ".... X... .... X...", "guiro_largo": "X... X... X... X...", "guiro": "..xx ..xx ..xx ..xx",
                        "conga": "..xx ..x. ..xx ..xX", "conga_grave": "X... .... X..x ....", "cencerro@0.55": "X... x... X... x.x.", "timbal@0.8": ".... .... .... x.xx",
                        "charles@0.6": "..x. ..x. ..x. ..x."},
    "cumbia villera": {"bombo": "X... ...x ..x. ....", "tarola": ".... X... .... X..x", "guiro_largo": "X... X... X... X...", "guiro": "..xx ..xx ..xx ..xx",
                       "palmas@0.7": ".... X... .... X...", "conga": "..x. ..xx ..x. ..xx", "timbal@0.75": ".... ...x .... .xx.", "cencerro@0.6": "x.x. x.x. x.x. x.x."},
    "norteno polka": {"bombo": "X... X... X... X...", "tarola": "..x. ..X. ..x. ..X.", "charles@0.4": "..x. ..x. ..x. ..x.", "charles_pie@0-0.4": "..x. ..x. ..x. ..x.",
                      "platillo@0.95": "X... .... .... ....", "tarola2@0.8": ".... .... .... ..rr"},
    "norteno vals": {"bombo": "X... .... ....", "tarola": ".... x... x...", "charles": ".... x... x...", "aro@0-0.4": ".... x... x..."},
    "norteno bolero": {"bombo": "X... ..x. x... ....", "aro": "..x. x... ..x. x...", "charles": "x.x. x.x. x.x. x.x."},
    "banda": {"tamborazo": "X... X... X... X...", "tarola_banda": "..x. ..x. ..x. ..Xr", "platillo_banda@0.55": "x... x... x... x...", "tarola_banda@0.8": ".... .... ..rr r.xr"},
    "banda vals": {"tamborazo": "X... .... ....", "tarola_banda": ".... x.o. x.oo", "platillo_banda@0.6": "X... .... ...."},
    "quebradita": {"tamborazo": "X..x ..X. X..x ..X.", "tarola_banda": "x.xx x.xx x.xx X.rr", "platillo_banda@0.5": "..x. ..x. ..x. ..x."},
    "bolero": {"bongo": "X.oo x.oo x.oo x.o.", "bongo_grave": ".... .... .... ..X.", "maracas": "x.x. x.x. x.x. x.x.", "conga@0.5": ".... .... .... x.x.", "claves@0.6": "x..x ..x. ..x. x..."},
    "salsa": {"claves@0-0.7": "x..x ..x. ..x. x...", "conga_muda": "..X. .... ..X. ....", "conga": "o... ..xX o... ..xX", "conga_grave@0.6": "...o .... .x.. ....",
              "bongo@0-0.65": "X.ox x.ox X.ox x.oo", "bongo_grave@0-0.65": ".... ..x. .... ..x.", "cascara@0-0.7": "x.x. xx.x x.xx .x.x", "cencerro@0.65": "X.xx X.x. X.xx X.x.",
              "timbal@0.85": ".... .... .... ..xx", "maracas": "x.xx x.xx x.xx x.xx", "bombo@0.8": "...x ..x. ...x ..x.", "guiro@0.4": "X..x x..x X..x x..x"},
    "son cubano": {"claves": "x..x ..x. ..x. x...", "bongo": "X.ox x.ox X.ox x.oo", "bongo_grave": ".... ..x. .... ..x.", "maracas": "x.xx x.xx x.xx x.xx", "conga@0.5": "o... ..xX o... ..xX", "cencerro@0.8": "X.xx X.x. X.xx X.x."},
    "merengue": {"tambora": "x... ..x. x... xxX.", "tambora_palo": "..xx x..x ..xx ....", "tambora_aguda": ".... x... .... ..xx", "guira": "X.xx X.xx X.xx X.xx", "conga@0.4": "..x. ..xx ..x. ..xx", "bombo": "X... X... X... X...",
                 "cencerro@0.85": "x... x... x... x...", "platillo@0.97": "x... .... .... ...."},
    "bachata": {"guira": "X.xx X.xx X.xx X.xx", "bongo": "X.ox x.ox X.ox ..oo", "bongo_grave": ".... .... .... X.x.", "bombo@0.5": "X... .... X... ....", "aro@0.4": ".... .... .... x...", "guira_larga@0.7": ".... .... .... x..."},
    "bachata mambo": {"guira": "XxxX xxXx XxxX xxXx", "bongo": "X.ox X.ox X.ox X.oo", "bongo_grave": ".... ..x. .... X.x.", "bombo": "X... X... X... X...", "cencerro": "x... x... x... x..."},
    "huapango": {"aro@2": "x"},
    "son jalisciense": {"palma_sorda@2": "x"},
    # ---------------------------------------------------------------- urbanos
    "reggaeton": {"bombo": "X... X... X... X...", "tarola": "...x ..X. ...x ..X.", "charles@0.5": "x.x. x.x. x.x. x.x.", "shaker@0.7": "x.xx x.xx x.xx x.xx", "charles_abierto@0.75": "..x. ..x. ..x. ..x.",
                  "aro@0.6": ".... .x.. .... .x..", "timbal@0.9": ".... .... .... .xxx"},
    "reggaeton suave": {"bombo": "X... .... X... ....", "tarola": "...x ..X. ...x ..X.", "charles@0.4": "x.x. x.x. x.x. x.x.", "shaker@0.5": "xoxo xoxo xoxo xoxo"},
    "dembow": {"bombo": "X..x X... X..x X...", "tarola": "...X ..X. ...X ..Xx", "charles": "x.xx x.xx x.xx x.xx", "timbal@0.6": "x..x ..x. x..x .xx.", "palmas@0.8": ".... X... .... X...", "conga@0.5": "..x. .x.x ..x. .xx."},
    "trap": {"bombo": "X... .... ..x. ....|X... ..x. ...x ....", "tarola": ".... .... X... ....", "charles": "x.x. x.x. x.x. x.xr|x.x. xrx. x.xt x.x.", "charles_abierto@0.7": ".... .... .... ..x.", "palmas@0.6": ".... .... X... ....",
             "aro@0.75": "...x .... .... .x.."},
    "trap latino": {"bombo": "X... ...x ..x. ....|X... ..x. .x.. ....", "tarola": ".... .... X... ....", "charles": "x.x. x.xr x.x. x.x.|x.xt x.x. x.x. xrxr", "aro@0.5": "...x ..x. .... ..x.", "palmas@0.6": ".... .... X... ....", "shaker@0.7": "x.xx x.xx x.xx x.xx"},
    "drill": {"bombo": "X... ...x ..x. ....|X..x .... ..x. .x..", "tarola": ".... .... X... ....|.... .... X... ..x.", "charles": "x..x ..x. x..x ..xr|x..x ..xt x..x ..x.", "aro@0.6": "..x. .x.. .... .x..", "charles_abierto@0.8": ".... .... .... x..."},
    "boom bap": {"bombo": "X... ...x ..X. ....|X..x .... ..X. ..x.", "tarola": ".... X..o .o.. X...|.... X... .o.o X..o", "charles": "x.x. x.x. x.x. x.x.", "charles_abierto@0.7": ".... .... .... ..x.", "shaker@0.8": "x.xx x.xx x.xx x.xx"},
    "lofi": {"bombo": "X... ..x. ..x. ....|X... ...x ..x. ....", "tarola": ".... X... .... X..o", "charles": "x.x. x.xo x.x. x.x.", "aro@0.6": ".... .... .x.. ....", "charles_abierto@0.7": ".... .... .... ..o."},
    # ---------------------------------------------------------------- pop y rock
    "pop": {"bombo": "X... ..x. X.x. ....", "tarola": ".... X... .... X...", "charles@0-0.8": "x.x. x.x. x.x. x.x.", "charles_abierto@0.85": "..x. ..x. ..x. ..x.", "charles@0.8": "x.xx x.xx x.xx x.xx", "palmas@0.75": ".... x... .... x...", "pandereta@0.85": "..x. ..x. ..x. ..x."},
    "pop 4x4": {"bombo": "X... X... X... X...", "tarola@0.5": ".... X... .... X...", "palmas": ".... X... .... X...", "charles@0.4": "..x. ..x. ..x. ..x.", "shaker@0.6": "x.xx x.xx x.xx x.xx"},
    "corporativa": {"bombo@0.45": "X... .... X... ....", "bombo@0.75": ".... ..x. .... ..x.", "palmas@0.5": ".... x... .... x...", "chasquido@0-0.6": ".... x... .... x...", "shaker": "x.xo x.xo x.xo x.xo", "pandereta@0.8": ".... X... .... X...", "charles@0.7": "..x. ..x. ..x. ..x."},
    "indie": {"bombo": "X... X... X... X...", "tarola": ".... X... .... X...", "charles_abierto@0.75": "..x. ..x. ..x. ..x.", "charles@0-0.75": "x.x. x.x. x.x. x.x.", "pandereta@0.7": "x.x. X.x. x.x. X.x.", "tom3@0-0.4": "x.x. x.x. x.x. x.x."},
    "rock": {"bombo": "X... ..x. X.x. ....|X... ..x. X.x. ..x.", "tarola": ".... X... .... X...", "charles@0-0.75": "X.x. X.x. X.x. X.x.", "ride@0.75-0.9": "X.x. X.x. X.x. X.x.", "charles_abierto@0.9": "X... X... X... X...", "platillo@0.97": "X... .... .... ...."},
    "rock balada": {"bombo": "X... .... ..x. ....", "tarola": ".... X... .... X...", "ride@0.6": "x.x. x.x. x.x. x.x.", "charles@0-0.6": "x.x. x.x. x.x. x.x."},
    "punk": {"bombo": "X.x. ..X. x.x. ..x.", "tarola": "..X. ..X. ..X. ..X.", "charles_abierto": "X.x. X.x. X.x. X.x.", "platillo@0.9": "X... .... .... ...."},
    "metal": {"bombo": "XxxX xxXx xXxx XxXx", "bombo@0-0.6": "X..X ..X. X..X ....", "tarola": ".... X... .... X...", "china@0.85": "X... X... X... X...", "ride@0.5-0.85": "X.x. X.x. X.x. X.x.", "charles_abierto@0-0.5": "X... X... X... X..."},
    "metal galope": {"bombo": "X.xx X.xx X.xx X.xx", "tarola": ".... X... .... X...", "china@0.8": "X... X... X... X...", "charles_abierto@0-0.8": "X... X... X... X..."},
    "funk": {"bombo": "X..x .... ..x. .x..|X..x ..x. ..x. ....", "tarola": ".... X..o .o.. X..o", "charles": "x.xx x.xx x.xx x.x.", "charles_abierto@0.5": ".... .... .... ..x.", "cencerro@0.85": "x... x... x... x...", "conga@0.6": "..x. .x.x ..x. .xx."},
    "disco": {"bombo": "X... X... X... X...", "tarola": ".... X... .... X...", "charles_abierto": "..X. ..X. ..X. ..X.", "charles": "x... x... x... x...", "palmas@0.7": ".... X... .... X...", "pandereta@0.6": "x.xx x.xx x.xx x.xx", "conga@0.6": "..xx .x.. ..xx .xx."},
    "city pop": {"bombo": "X... ..x. ..X. ....|X... ..x. .xX. ....", "tarola": ".... X..o .o.. X...", "charles": "x.xx x.xx x.xx x.xx", "charles_abierto@0.6": ".... .... .... ..x.", "pandereta@0.75": ".... X... .... X...", "conga@0.6": "..x. .x.x ..x. .x.x"},
    "synthwave": {"bombo": "X... X... X... X...", "tarola": ".... X... .... X...", "charles": "x.xx x.xx x.xx x.xx", "charles_abierto@0.75": "..x. ..x. ..x. ..x.", "tom1@0.8": ".... .... .... ..x.", "tom3@0.8": ".... .... .... ...x"},
    # ---------------------------------------------------------------- electrónica
    "house": {"bombo": "X... X... X... X...", "palmas@0.4": ".... X... .... X...", "charles_abierto@0.5": "..X. ..X. ..X. ..X.", "charles@0.6": "x.xx x.xx x.xx x.xx", "shaker@0.75": "xoxo xoxo xoxo xoxo", "aro@0.65": "...x ..x. .... .x.."},
    "deep house": {"bombo": "X... X... X... X...", "aro": "...x .... ..x. ....", "palmas@0.6": ".... x... .... x...", "charles_abierto@0.5": "..x. ..x. ..x. ..x.", "shaker": "xoxo xoxo xoxo xoxo", "conga@0.6": "..x. .x.. ..xx ...x"},
    "techno": {"bombo": "X... X... X... X...", "charles_abierto@0.45": "..X. ..X. ..X. ..X.", "palmas@0.7": ".... X... .... X...", "charles": "xoxo xoxo xoxo xoxo", "ride@0.85": "..x. ..x. ..x. ..x.", "aro@0.6": "...x ..x. ...x .x..", "tom3@0.5": "..x. ...x ..x. ..x."},
    "trance": {"bombo": "X... X... X... X...", "palmas@0.6": ".... X... .... X...", "charles_abierto": "..X. ..X. ..X. ..X.", "charles@0.6": "xoxx xoxx xoxx xoxx", "ride@0.9": "x.x. x.x. x.x. x.x."},
    "dnb": {"bombo": "X... .... ..X. ....", "tarola": ".... X..o .o.. X..o", "charles": "x.x. x.x. x.x. x.x.", "ride@0.75": "x.x. x.x. x.x. x.x.", "shaker@0.5": "xoxo xoxo xoxo xoxo", "bombo@0.9": ".... .... ...x ...."},
    "dubstep": {"bombo": "X... ..x. .... ....|X..x .... .... ..x.", "tarola": ".... .... X... ....", "charles": "x..x ..x. x..x ..x.", "charles_abierto@0.7": ".... ..x. .... ..x.", "aro@0.6": "..x. .... ...x ...."},
    "ambient": {"shaker@0.7": "o.o. o.o. o.o. o.o.", "taiko@0.85": "x... .... .... ...."},
    "chip": {"bombo": "X... ..x. X... ..x.", "tarola": ".... X... .... X..x", "charles": "x.xx x.xx x.xx x.xx"},
    "chip rapido": {"bombo": "X.x. ..x. X.x. ..x.", "tarola": ".... X... .... X.xx", "charles": "xxxx xxxx xxxx xxxx"},
    "pelea": {"bombo": "X..x ..x. X.x. ..x.", "tarola": ".... X... .... X..x", "charles": "xxxx xxxx xxxx xxxx", "taiko@0.6": "X... ..x. X... .xx.", "taiko_agudo@0.8": "..xx ..xx ..xx ..xx", "platillo@0.95": "X... .... .... ...."},
    # ---------------------------------------------------------------- jazz, brasil, caribe, áfrica
    "swing": {"ride": "X..x.xX..x.x", "charles_pie": "...x.....x..", "bombo@0.5": "o.....o.....", "tarola@0.5": ".....o.....o|..o.....o..o", "tarola@0.8": ".....x......"},
    "swing escobillas": {"tarola2": "x..o.ox..o.o", "charles_pie": "...x.....x..", "ride@0.6": "x..x.xx..x.x", "bombo@0.6": "o.....o....."},
    "bossa": {"aro": "x..x ..x. ..x. .x..|..x. .x.. x..x ..x.", "bombo": "X..x X..x X..x X..x", "charles": "xoxo xoxo xoxo xoxo", "charles_pie": ".... x... .... x...", "shaker@0.5": "x.xx x.xx x.xx x.xx"},
    "samba": {"surdo_mudo": "x... .... x... ....", "surdo": ".... X... .... X...", "tamborim": "x.xx .x.x x.x. xx.x", "pandeiro": "XoxX oxXo XoxX oxXo", "shaker": "XoxX XoxX XoxX XoxX", "cuica@0.8": "..x. ..x. .x.. x...", "agogo@0.6": "x..x ..x. .x.x ....", "agogo_grave@0.6": "..x. .... x... x.x.", "tarola@0.6": "xoxX ooxo xoxX ooxX"},
    "blues shuffle": {"ride@0.6": "X.xX.xX.xX.x", "charles@0-0.6": "X.xX.xX.xX.x", "bombo": "X.....X.....|X.....X..x..", "tarola": "...X.....X..", "tarola2@0.6": ".....o.....o"},
    "reggae": {"bombo": ".... .... X... ....", "aro": ".... .... X... ....", "charles": "XoX. XoX. XoX. XoXo", "shaker": "x.xo x.xo x.xo x.xo", "charles_abierto@0.7": ".... ..x. .... ....", "pandereta@0.7": "..x. ..x. ..x. ..x.", "bongo@0.6": ".... ...x .... .xx."},
    "reggae steppers": {"bombo": "X... X... X... X...", "aro": ".... .... X... ....", "charles": "x.xo x.xo x.xo x.xo", "shaker@0.6": "xoxo xoxo xoxo xoxo"},
    "ska": {"bombo": "X... X... X... X...", "tarola": ".... X... .... X...", "charles_abierto@0.7": "..x. ..x. ..x. ..x.", "charles@0-0.7": "..x. ..x. ..x. ..x.", "tarola2@0.85": ".... .... .... ..xx"},
    "afrobeats": {"bombo": "X..x .... X... ....", "aro": "...x ..x. ...x ..x.", "shaker": "x.xx x.xx x.xx x.xx", "conga@0.5": "..x. .xx. ..x. .x.x", "tarola@0.7": ".... .... .... x...", "agogo@0.7": "x..x ..x. x... x...", "charles_abierto@0.75": "..x. .... ..x. ....", "conga_grave@0.6": ".... x... .... x..x"},
    "amapiano": {"bombo@0.6": "X... X... X... X...", "bombo@0-0.6": "X... .... .... ....", "shaker": "XoxX oxXo XoxX oxXo", "aro": "..x. .x.. .x.. x...", "tarola@0.6": ".... .x.. ..x. ....", "conga@0.6": "x..x ..x. .x.. ..xx", "charles_abierto@0.7": "..x. ..x. ..x. ..x."},
    # ---------------------------------------------------------------- folk
    "country tren": {"bombo": "X... x... X... x...", "tarola": "oXoX oXoX oXoX oXXX"},
    "country": {"bombo": "X... ..x. X... ....", "tarola": ".... X... .... X...", "charles@0-0.8": "x.x. x.x. x.x. x.x.", "ride@0.8": "x.x. x.x. x.x. x.x.", "pandereta@0.7": ".... x... .... x..."},
    "folk pisada": {"bombo": "X... X... X... X...", "palmas@0.6": ".... X... .... X...", "pandereta@0.5": "..x. ..x. ..x. ..x.", "shaker": "x.xx x.xx x.xx x.xx"},
    "rumba flamenca": {"cajon": "X..x ..x. X... ..x.", "cajon_agudo": ".... X..o .o.. X..o", "palma_flamenca": "..x. ..x. ..x. ..x.", "palma_sorda": "x... x... x... x...", "castanuelas@0.8": ".... .... .... xrrx"},
    "tangos flamencos": {"cajon": "X... .... X.x. ....", "cajon_agudo": ".... X.x. ..o. X...", "palma_sorda": "..x. x.x. ..x. x.x.", "palma_flamenca@0.5": ".... x..x .... x..x"},
    "buleria": {"cajon": "x..x ..x. x.x.", "palma_flamenca": "..X. .X.X .X.X", "palma_sorda": "xxxx xxxx xxxx", "cajon_agudo@0.5": "..x. .x.x .x.x"},
    "vals": {"bombo@0.6": "X... .... ....", "tarola@0.75": ".... o... o...", "triangulo@0.6": ".... x... x...", "platillos_orq@0.95": "X... .... ...."},
    "circo": {"bombo": "X... X... X... X...", "tarola": "..x. ..x. ..x. ..xr", "platillos_orq@0.6": "X... .... X... ....", "silbato@0.97": "..x. .... .... ....", "woodblock@0.4": "..x. ..x. ..x. ..x."},
    "infantil": {"bombo": "X... .... X... ....", "palmas@0.5": ".... x... .... x...", "woodblock": "x..x ..x. x..x ..x.", "triangulo@0.6": "x... .... .... ....", "shaker@0.5": "x.xx x.xx x.xx x.xx", "pandereta@0.8": ".... x... .... x..."},
    "navidena": {"cascabeles": "x.x. x.x. x.x. x.x.", "bombo@0.5": "X... .... X... ....", "tarola@0.7": ".... x... .... x...", "triangulo@0.6": "x... .... x... ....", "platillos_orq@0.95": "X... .... .... ...."},
    "western": {"bombo": "X... .... x... ....", "tarola": ".... ..rr .... x.rr", "palmas@0.75": ".... x... .... x...", "castanuelas@0.8": ".... .... ..x. xrx.", "taiko@0.8": "X... ..x. X... ..x.", "pandereta@0.6": "..x. ..x. ..x. ..x."},
    "galope": {"woodblock": "x.xx x.xx x.xx x.xx", "bombo": "X... x... X... x...", "tarola@0.6": "x.xx x.xx x.xx X.xx", "taiko@0.8": "X... ..x. X... ..x.", "castanuelas@0.7": "..rr ..rr ..rr ..rr"},
    # ---------------------------------------------------------------- cine y tv
    "epica": {"taiko": "X... ..x. X.x. ..x.", "taiko_agudo@0.5": "..xx ..xx ..xx ..xx", "bombo_orq@0.6": "X... .... .... ....", "tarola@0.8": ".... X..x .... X.rr", "platillos_orq@0.95": "X... .... .... ....", "bombo@0.85": "X... .... X... ...."},
    "epica 6x8": {"taiko": "X..x..X..x.x", "taiko_agudo@0.5": ".xx.xx.xx.xx", "bombo_orq@0.6": "X...........", "platillos_orq@0.95": "X..........."},
    "suspenso": {"charles@0.5": "x..x ..x. x..x ..x.", "taiko@0.6": "X... .... .... ..x.", "bombo_orq@0.75": "X... .... .... ....", "woodblock@0-0.7": "x... x... x... x...", "aro@0.6": "..x. ...x .... .x.."},
    "reloj": {"woodblock": "x... .... x... ....", "woodblock_grave": ".... x... .... x...", "charles@0.5": "x.xx x.xx x.xx x.xx", "taiko@0.65": "X... .... ..x. ....", "bombo_orq@0.85": "X... .... .... ...."},
    "terror": {"bombo_orq@0.6": "X... .... .... .x..", "vibraslap@0.95": "x... .... .... ...."},
    "comedia": {"woodblock": "x... ..x. .... x...", "temple@0.6": ".... x..x .... ..x.", "triangulo@0.6": "x... .... .... ....", "aro@0.5": ".... x... .... x...", "bombo@0.6": "x... .... x... ...."},
    "espias": {"ride": "X.xX.xX.xX.x", "charles_pie": "...x.....x..", "bongo@0.4": "x..x.xx..x.x", "bombo@0.6": "X.....x.....", "tarola@0.7": ".....x...x.."},
    "marcha": {"tarola": "x.xx x.xx x.rr x.x.", "bombo": "X... X... X... X...", "platillos_orq@0.75": "..X. ..X. ..X. ..X."},
    "deportiva": {"bombo": "X..x ..X. X..x ..X.", "tarola": ".... X... .... X.rr", "palmas@0.6": ".... X... .... X...", "charles@0.5": "x.xx x.xx x.xx x.xx", "taiko@0.8": "X... ..x. X... .xx.", "platillo@0.95": "X... .... .... ...."},
    "pisoton": {"bombo": "X.X. .... X.X. ....", "palmas": ".... X... .... X...", "taiko@0.7": "X.X. .... X.X. ....", "charles@0.75": "x.xx x.xx x.xx x.xx", "tarola@0.8": ".... X... .... X..."},
    "noticias": {"bombo": "X... ..x. X... ..x.", "tarola": ".... X... .... X...", "charles": "xxxx xxxx xxxx xxxx", "taiko@0.6": "X... ..x. ..x. ....", "shaker@0.5": "xoxo xoxo xoxo xoxo"},
    "sensual": {"bombo": "X... .... ..x. ....", "aro": ".... X... .... X...", "charles": "x.xo x.xo x.xo x.xo", "shaker@0.5": "xoxo xoxo xoxo xoxo", "conga@0.6": "..x. ...x ..x. .x.."},
    "misterio": {"triangulo@0.4": "x... .... .... ..x.", "woodblock@0.5": "..x. .... ...x ....", "bombo_orq@0.7": "X... .... .... ....", "shaker@0.6": "x..x ..x. x..x ..x."},
    "espacial": {"bombo@0.6": "X... .... ..x. ....", "charles@0.5": "x..x ..x. x..x ..x.", "taiko@0.75": "X... .... .... ....", "tarola@0.8": ".... .... X... ....", "shaker@0.6": "xoxo xoxo xoxo xoxo"},
    "tango": {"bombo@2": "x"},
    "nada": {},
}

BAJOS = {
    "redondas": "R--- ---- ---- ----", "blancas": "R--- ---- R--- ----", "negras": "R-.. R-.. R-.. R-..", "corcheas": "R.R. R.R. R.R. R.R.", "corcheas ligadas": "R-R- R-R- R-R- R-R-", "dieciseisavos": "RRRR RRRR RRRR RRRR",
    "cumbia": "R--- .... 5-.. R-..", "cumbia 2": "R-.. ..5. 5-.. 8-..|R-.. ..5. 5-.. a-..", "sonidera": "R--. ..R. 5--. 8--.|R--. ..R. 5--. 5.a.", "villera": "R-.. ..R. 5-.. 5.R.",
    "polka": "R-.. 5-.. R-.. 5-..|R-.. 5-.. R-.. 5.a.", "vals": "R--- .... ....|5--- .... ....", "vals bajo": "R--- .... ....", "tuba banda": "R-.. 5-.. R-.. 5-..|R-.. 5-.R R.5. 3.a.", "quebradita": "R-.R ..5. R-.R ..5.",
    "norteno bajeo": "R-.. 5-.. 8-.. 5.3.|R-.. 5-.. R.2. 3.5.", "tumbado": "R--- 5--- 5---|R--- 5--- 3.5.", "tumbado 4": "R-.. ..5. R-.. 5-..|R-.. ..5. 8.5. 3.2.",
    "huapango": "R--- 5--- R-a-|R--- 5--- 8-5-", "son": "R-.. 5-.. 8-..|R-.. 3-.. 5-..", "bolero": "R--- ..5. 5--- R---", "tumbao": "...5 ..N- ...5 ..N-", "tumbao simple": "R-.5 ..N- ...5 ..N-", "son tumbao": "R... ..5- ..R- ..N-",
    "merengue": "R-.. R-.. 5-.. 5-..|R-.. R-.. 5-.. 3.5.", "merengue 2": "R... 5... R... 5.RR", "bachata": "R--- ..R. 5--. 8--.", "bachata mambo": "R-.. R-.. 5-.. 8-..",
    "tresillo": "R--R --R- R--R --R-", "dembow": "R--. ..R. R--. ..R.", "reggaeton": "R--- ..R- R--- ..R-|R--- ..R- R--R ..5-", "808 trap": "R--- ---- ..R- ----|R--- ..R- ...5 ----", "808 drill": "R--- ---R --5- ----|R--8 ---- --3- -5--", "808 simple": "R--- ---- ---- ----|R--- ---- ..5- ----",
    "boom bap": "R--. ...R ..R- ..5.|R--R .... ..5- ..a.", "lofi": "R--- ..5- ---- ..R.|R--- ..8- --5- ..a.", "pop": "R--- ..R. R-R- ..5.", "pop sincopado": "R--R --R- R--R --R-", "corchea puntillo": "R--R --R- R--R --R-",
    "rock": "R.R. R.R. R.R. R.R.|R.R. R.R. R.R. 5.a.", "punk": "RRRR RRRR RRRR RRRR", "galope": "R.RR R.RR R.RR R.RR", "metal": "R..R ..R. R..R ....|R..R ..R. R.3. 2.1.", "funk": "R..R .... .R8. 7.5.|R..8 ..R. ..7. 8.a.", "funk 2": "R.RR ..8. 7.R. .5.7",
    "disco octavas": "R.8. R.8. R.8. R.8.", "disco": "R.8. R.8. 5.8. 7.a.", "house contratiempo": "..R. ..R. ..R. ..R.", "house": "R..R ..R. .R.. R.8.|R..R ..R. .R.. 5.7.", "deep": "R--. ..R. .8.. 7.5.", "techno": ".RRR .RRR .RRR .RRR", "acido": "R.8R .R.8 R.R. 8R7R", "trance": ".RRR .RRR .RRR .RRR",
    "dnb": "R--- ---- --R- ----|R--- ---- 5-3- ----", "dubstep": "R--- ---- R--- ----|R--- R--- 8--- 5---", "synthwave": "R.R. R.R. R.R. R.R.", "synthwave 16": "R.RR R.RR R.RR R.RR", "city pop": "R..R ..8. .5.. 7.a.|R..R .8.. 5.7. 8.a.",
    "bossa": "R--5 --5- R--5 --5-", "samba": "R--. 5--R R--. 5--R", "samba 2": "R-.5 5--R R-.5 5-.R", "shuffle": "R.RR.R5.56.6|7.76.65.53.a", "blues cuadrado": "R..R..5..5..|6..6..5..3..", "walking": "walking", "reggae": "R--- ..R- 5-3- ..5.|R-.. R-R. 3-5- 8-..", "reggae 2": "R... .... R.R. 5.8.|R... ..5. R... ....", "ska": "walking",
    "afrobeats": "R--R ..R. ..5. R...|R--R ..R. 8.5. R...", "log amapiano": "...R ..R. .R.R ..8.|.... R..R .5.R .8R.", "country": "R--- 5--- R--- 5---|R--- 5--- R-2- 3-5-", "folk": "R--- .... 5--- ....", "flamenco": "R--. ..R. 5--. ..R.", "buleria": "R--- ..5. 8---", "tango": "R-.. R-.. R-.. R-.a", "tango sincopa": "R--R --R. R-.. R-.a", "milonga": "R--R --5- R--R --5-",
    "pedal": "R-R- R-R- R-R- R-R-", "epico": "R--- ---- R--- --R-", "ostinato 6x8": "R.RR.RR.RR.R", "pulso": "R... R... R... R...", "comedia": "R... .... 5... ....|R... 5... R.3. 5...", "circo": "R... 5... R... 5...", "marcha": "R... 5... R... 5...", "infantil": "R--. .... 5--. ....", "espias": "R..R.3..5..7|8..7..5..a..", "pelea": "R.RR .RR. R.RR R.8.", "chip": "R.8. R.8. R.8. R.8.", "noticias": "RRRR RRRR RRRR RRRR", "sensual": "R--- ..5- --8- ..7.", "deportiva": "R..R ..R. R..R R.a.", "western": "R--- .... 5--- ....", "trip": "R--- ---R ..5- ----",
}

ACORDES = {
    "redondas": "x--- ---- ---- ----", "blancas": "x--- ---- x--- ----", "negras": "x--. x--. x--. x--.", "corcheas": "X.x. x.x. X.x. x.x.", "sostenido": "x--- ---- ---- ----",
    "contratiempo": "..x. ..x. ..x. ..x.", "contratiempo fuerte": "..X. ..X. ..X. ..X.", "cumbia": "..x. ..xx ..x. ..x.", "cumbia acordeon": "..x. ..x. ..x. .xx.", "cumbia guitarra": "m.xm m.xm m.xm m.xm", "sonidera": "..x. ..x. ..x. ..x.|..x. ..xx ..x. .xx.",
    "polka": "..d. ..u. ..d. ..u.", "bajo sexto polka": "b.d. q.d. b.d. q.du", "bajo sexto vals": "b... d... d.u.", "charchetas": "..x. ..x. ..x. ..x.", "charchetas vals": ".... x... x...", "vals": ".... x... x...", "vihuela vals": ".... d.u. d.u.", "vihuela polka": "..du ..du ..du ..du", "vihuela son": "d.du .ud. d.du",
    "tumbado": "b.du d.du d.u.", "tumbado 4": "b.d. u.du b.du d.u.", "huapango": "X.du .uX. dudu", "son jalisciense": "X.d. u.d. X.d.", "bolero arpegio": "1.35 3.53 1.35 3.53", "bolero": "b.x. x.xo b.x. x.xo",
    "montuno": "1..3 .2.3 1.3. 2.31", "montuno 2": "13.2 .31. 3.2. 3.1.", "montuno acordes": "x.x. .xx. .x.x .xx.", "merengue": "X.xx .xx. X.xx .xx.", "jaleo": "1323 1323 1323 1323", "bachata segunda": "b.du ..du b.du ..du", "bachata arpegio": "1.53 5.35 1.53 5.3.", "bachata requinto": "1.35 .53. 1.35 5.31",
    "reggaeton stab": "x..x ..x. x..x ..x.", "dembow": "x..x ..x. x..x ..x.", "pluck reggaeton": "3..5 ..3. 1..5 ..3.", "trap arpegio": "1.3. 5.3. 4.3. 5.3.|1.3. 5.3. 2.3. 5.6.", "trap piano": "1--- 5--- 3--- 5---", "rhodes": "x--- ..o. x--- ....", "rhodes sincopado": "x-.. ..x- --.. x-..|x-.. ..x- --.x ....", "boom bap": "x--. .... ..x- --..", "lofi": "x--- ---- ..o- --..|x--- ---- .x-- --..",
    "pop piano": "x.x. x.x. x.x. x.x.", "pop ritmico": "x--x --x- x--x --x-", "corporativa": "x.x. x.xx .xx. x.x.", "palm mute": "xxxx xxxx xxxx xxxx", "palm mute 8": "x.x. x.x. x.x. x.x.", "ukulele": "d.d. .udu d.d. .udu", "folk rasgueo": "d... d.du .udu d.du", "folk dedos": "b.35 q.53 b.35 q.53", "arpegio guitarra": "b.34 5.43 b.34 5.43", "arpegio 16": "1235 4532 1235 4532", "arpegio 8": "1.3. 5.3. 4.3. 5.3.", "arpegio sube": "1.2. 3.4. 5.4. 3.2.", "arpegio amplio": "b.q. 3.5. 4.5. 3.5.", "indie": "d.du .udu d.du .udu", "indie notas": "5.3. 5.4. 3.5. 4.3.",
    "rock": "X.x. x.X. x.x. X.x.", "rock abierto": "X--- ..x- X--- x-x-", "power redondas": "X--- ---- ---- ----", "punk": "dddd dddd dddd dddd", "metal": "XmmX mmXm mXmm Xmm.", "galope": "X.mm x.mm x.mm x.mm", "funk 16": "m.xm .mxm m.xm xm.m", "funk 2": ".mxm m.xm .xm. mxm.", "clav": "x.mx .xm. x.mx m.xm", "disco cuerdas": "x--- ---- .... ..xx", "disco guitarra": "m.xx m.xx m.xx m.xx",
    "house piano": "X..x ..x. .x.. x...", "house stab": "..x. .x.. ..x. ..x.", "deep": "...x ..x- ---. ....", "dub techno": "..x. .... ...x ....", "techno stab": "...x ..x. ...x ....", "trance arpegio": "1353 6353 1353 6353", "trance puerta": "x.xx .xx. xx.x x.x.", "dnb pad": "x--- ---- ---- ----", "synthwave arpegio": "1353 8353 1353 8353", "synthwave 8": "1.3. 5.3. 8.5. 3.5.", "city pop": "x..x ..x. .x.x ..x.",
    "jazz": "..x- .... ...x ....|x-.. ..x- .... ....", "charleston": "x--...x.....|..x-....x...", "freddie": "x..x..x..x..", "bossa": "x..x ..x. ..x. x...", "bossa guitarra": "b..x .x.. qx.. x.x.|bx.x ..x. q..x .x..", "samba": "x.x. .x.x .x.x x.x.", "blues": "x..x..x..x..", "blues organo": "x-----...x..", "boogie": "1.31.35.35.3", "reggae skank": ".... x... .... x...", "reggae burbuja": "..o. x.o. ..o. x.o.", "ska": "..x. ..x. ..x. ..x.", "afro guitarra": "3.5. 43.5 .3.4 5.3.", "afro teclas": "x..x ..x. ..x. ....", "amapiano": "x--. ..x- ---. ..x.|x--. .... x--. x...",
    "country chicka": "b.d. q.d. b.d. q.du", "banjo": "1353 1535 1353 1535", "mandolina chop": "..m. ..x. ..m. ..x.", "rumba": "d.mu d.mu d.mu dudu", "flamenco arpegio": "1.35 8.53 1.35 8.53", "buleria": "d.ud .ud. udud", "tango": "X... x... X... x..x", "tango sincopa": "x..X ..x. X... x...", "bandoneon": "X.x. x.X. ..x. x.x.",
    "spiccato": "x.xx x.xx x.xx x.xx", "spiccato 8": "x.x. x.x. x.x. x.x.", "ostinato": "1.31 .13. 1.31 .1.3", "ostinato 16": "1121 1311 1121 1311", "ostinato 6x8": "1.31.31.31.3", "epico redondas": "x--- ---- ---- ----", "tremolo": "x--- ---- ---- ----", "pizz": "x... ..x. x... x...", "pizz alterno": "b... x... q... x...", "pizz arpegio": "1.3. 5.3. 1.3. 5..3", "comedia": "..x. ..x. ..x. ..x.", "piano emotivo": "1.35 8.53 1.35 8.53", "piano emotivo 2": "b.q. 3.5. 8.5. 3.5.", "piano vals": "b... x... x...", "ambient": "x--- ---- ---- ----", "alberti": "1.5. 3.5. 1.5. 3.5.", "clasico vals": ".... x... x...", "organo circo": "..x. ..x. ..x. ..x.", "musica caja": "5.3. 1.3. 5.8. 3.5.", "western": "b... x.xx q... x...", "chip arpegio": "1358 5313 1358 5313", "noticias": "x.xx .xx. x.x. xx.x", "metales golpe": "X..x .... .... ....|.... .... ..x. X...", "metales salsa": "X.x. .... .... ....|.... ..xx .x.X ....", "metales funk": "X... .... ..xx ....|.... ..x. .... x.X.", "metales ska": "X.xx .x.. .... ....|X.xx .x.x ..X. ....", "metales disco": ".... .... .... x.xx|X... .... .... ....", "sensual": "x--- ..x. --.. ....", "espias": "x..x.....x..|.....x......", "western guitarra": "1.5. 8.5. 1.5. 3.5.",
    "epico metales": "X--- ---- X--- ----", "staccato 4": "x... x... x... x...", "pulso 8": "x.x. x.x. x.x. x.x.", "cuartos": "x-.. x-.. x-.. x-..", "sube": "1.2. 3.4. 5.6. 7.8.", "gotas": "5... ..8. .... 3...|..8. .... 5... ..6.", "respiracion": "x--- ---- ---- ----|.... .... .... ....",
}

# rellenos (últimos 1-2 tiempos de una sección); rejillas de 4 pasos por tiempo
RELLENOS = {
    "tropical": [{"timbal": "x.xx xrxX", "timbal_grave": ".... ...."}, {"timbal": "xxx. x.X.", "conga": "..xx .xxx"}, {"conga": "xxxx xxxX", "timbal": ".... xrXx"}],
    "banda": [{"tarola_banda": "xrxr rrrr", "platillo_banda": ".... ...."}, {"tarola_banda": "x.xr xrrr", "tamborazo": "X... X.XX"}],
    "norteno": [{"tarola": "x.xx xrrx"}, {"tarola": "..xx rrrr", "tom2": "x... ...."}, {"tarola": "xrxx ....", "tom2": ".... xx..", "tom3": ".... ..xx"}],
    "rock": [{"tarola": "X.xx ....", "tom1": ".... xx..", "tom3": ".... ..xx", "bombo": "X... x..."}, {"tarola": "xxxx xxxx"}, {"tom1": "xx.. ....", "tom2": "..xx ....", "tom3": ".... xxXX"}],
    "metal": [{"tarola": "xxxx ....", "tom1": ".... xxxx", "bombo": "XxXx XxXx"}, {"tarola": "x..x ..x.", "tom3": ".xx. xx.X", "bombo": "X.X. X.X."}],
    "pop": [{"tarola": ".... x.xx"}, {"tarola": "..x. x.xx", "bombo": "X... ...."}, {"tom1": "..xx ....", "tom3": ".... x.x.", "tarola": ".... .x.x"}],
    "electro": [{"tarola": "x.x. xxxx"}, {"palmas": "..x. x.xx"}, {"tarola": "xxxx rrrr"}],
    "trap": [{"charles": "xxxx rrrr", "tarola": ".... ..xx"}, {"charles": "ttrr rrrr"}, {"tarola": "..x. x.xx", "charles": "rrrr ...."}],
    "80s": [{"tom1": "x.x. ....", "tom2": ".... x.x.", "tom3": ".... .x.X"}, {"tarola": "x.xx ....", "tom3": ".... xxxx"}],
    "jazz": [{"tarola": "o.xo .xox"}, {"tarola": "x.x. xox.", "bombo": "..x. ..x."}],
    "orquesta": [{"tarola": "oooo xxxX", "taiko": "X... X.X."}, {"taiko": "x.x. xxxx", "taiko_agudo": "..x. xxxx"}, {"bombo_orq": "o.o. xxxX"}],
    "flamenco": [{"cajon_agudo": "xxxx xxxx", "castanuelas": ".... rrrx"}, {"palma_flamenca": "xxx. xxx.", "cajon": "X..x ..X."}],
    "samba": [{"tamborim": "xxxx xxxx", "tarola": "xrxr xrxr"}, {"surdo": "X.X. X.X.", "cuica": "..x. x.x."}],
    "comedia": [{"woodblock": "x.x. x...", "temple": ".x.x ...."}, {"aro": "x... ...."}],
    "chip": [{"tarola": "xxxx xxxx"}, {"tarola": "x.xx x.xX"}],
    "reggae": [{"timbal": "X..x xrx."}, {"tarola": "x.xx ..X."}],
    "bossa": [{"aro": "x.xx .x.x"}, {"tarola": "o.xo x.x."}],
    "ninguno": [],
}

FAMILIA_RELLENO = {"cumbia": "tropical", "salsa": "tropical", "merengue": "tropical", "bachata": "tropical", "bolero": "tropical", "son": "tropical"}


def pasos(rejilla: str) -> list:
    """'x.. .|X...' → [['x','.',…], […]] por compás."""
    out = []
    for c in str(rejilla).split("|"):
        f = [ch for ch in c if not ch.isspace()]
        if f:
            out.append(f[:64])
    return out[:16]
