# -*- coding: utf-8 -*-
"""Estilos de la música original. Cada estilo dice su tempo natural, su armonía y cómo toca cada sección según su
energía (0..1), además de su IMPACTO (lo que suena en cada corte) y su SUBIDA (el riser que llega al golpe principal).

| estilo     | para qué                         | bpm (rango)   | armonía                         |
|------------|----------------------------------|---------------|---------------------------------|
| energetica | promo pop/electro                | 126 (118-132) | Am F C G → cierra en C          |
| epica      | tráiler                          | 96 (84-112)   | Dm Bb F C → cierra en D mayor   |
| juego      | arcade / juego de pelea          | 150 (140-160) | Dm Bb C A → cierra en D mayor   |
| alegre     | contento, familiar               | 118 (108-126) | F C Dm Bb → cierra en F         |
| suave      | calma, tutorial                  | 90 (80-100)   | Fmaj7 G Em7 Am7 → cierra en C   |
| tecno      | tecno / tech                     | 130 (124-136) | Am Am F G → cierra en Am        |

Lo que el usuario rechazó y aquí NO existe: campanitas, coros o fanfarrias al final, latidos (en energías bajas
siempre hay ≥3 golpes distintos por compás, nunca un bombo solo), frenones de cinta y sonidos descargados.
"""
from __future__ import annotations

from .instrumentos import acorde

OCHOS = (0, 2, 4, 6, 8, 10, 12, 14)
DIECISEIS = tuple(range(16))


def _hats16(fuerte: float, debil: float) -> dict:
    return {p: (fuerte if p % 2 == 0 else debil) for p in DIECISEIS}


# ====================================================================== juego (persecución v3)
JUEGO_FULL = {"bombo": ((0, 6, 10), 0.95), "tarola": ((4, 12), 0.8),
              "charles": ({**{p: 0.26 for p in (0, 4, 8, 12)}, **{p: 0.18 for p in (2, 6, 10, 14)},
                           **{p: 0.12 for p in range(1, 16, 2)}}, 1.0)}
JUEGO_TOMS = {"bombo": ((0, 8), 0.9), "taiko_agudo": ((4, 12), 0.55), "taiko_medio": ((6, 14), 0.45),
              "charles": (OCHOS, 0.16), "shaker": (_hats16(0.12, 0.07), 1.0)}
JUEGO_SUAVE = {"bombo": ((0, 8), 0.7), "tarola": ((4, 12), 0.45), "charles": (OCHOS, 0.12)}


def _tocar_juego(arr, s):
    e, a, b = s["energia"], s["t0"], s["t1"]
    arr.bateria(JUEGO_FULL if e >= 0.85 else JUEGO_TOMS if e >= 0.6 else JUEGO_SUAVE, a, b)
    arr.bajo("ocho", a, b, 0.85 + 0.15 * e)
    arr.ostinato(a, b, 0.8 + 0.2 * e)
    if e >= 0.85:
        for ta, _tb, _ac in arr.tramos_acorde(a, b):
            if ta > a + 1e-6 and arr.libre(ta, 0.05):
                arr.metal_acorde(ta, 0.22, 0.6)
        arr.arpegio(a, b, 0.8, div=4, inst="chip", figura=(0, 1, 2, 3), oct=1)
    if s["tipo"] == "drop":
        arr.melodia(a, b, "lead_metal", 0.9, octava=69)


def _impacto_juego(arr, t, f, final):
    nombre = arr.acorde_en(t)
    largo = 0.35 if final else (0.7 if f > 1.05 else 0.5 if f >= 0.95 else 0.32)
    arr.metal_acorde(t, largo, f, grande=f >= 0.95, nombre=nombre)
    arr.bat.poner(t, arr.var("taiko_golpe", lambda: arr.s.taiko(68, 1.0), 2), 0.95 * f)
    arr.bombo_golpe(t, f)
    arr.boom(t, f)
    if final:
        arr.platillo(t, 0.7, 0.9)
    elif f >= 0.95:
        arr.platillo(t, f)


def _riser_juego(arr, t, d):
    arr.subida(t, d, 1.0)


# ====================================================================== épica (tráiler)
TRAILER_FULL = {"taiko": ((0, 6, 10), 1.0), "taiko_agudo": ((12, 14), 0.5), "taiko_medio": ((3, 13), 0.4),
                "tarola_grande": ((8,), 0.75), "bombo": ((0, 8), 0.7), "charles": (OCHOS, 0.1)}
TRAILER_MEDIO = {"taiko": ((0, 10), 0.85), "taiko_agudo": ((4, 12), 0.45), "taiko_medio": ((6, 14), 0.4),
                 "bombo": ((0,), 0.55), "shaker": (OCHOS, 0.22)}
TRAILER_BAJO = {"taiko_agudo": ((0, 6, 10, 12), 0.35), "taiko_medio": ((3, 8, 14), 0.3), "shaker": (OCHOS, 0.2)}


def _tocar_epica(arr, s):
    e, a, b = s["energia"], s["t0"], s["t1"]
    arr.bateria(TRAILER_FULL if e >= 0.85 else TRAILER_MEDIO if e >= 0.6 else TRAILER_BAJO, a, b)
    arr.bajo("largo", a, b, 0.8 + 0.2 * e)
    arr.ostinato(a, b, 0.75 + 0.25 * e)
    if e >= 0.7:
        for ta, tb, nombre in arr.tramos_acorde(a, b):
            if arr.libre(ta, 0.05):
                arr.metal_acorde(ta, min(tb - ta, arr.rej.compas) * 0.85, 0.45 + 0.3 * e, nombre=nombre)
    if e >= 0.95:
        arr.pad(a, b, 0.7, fc=2200)
    if s["tipo"] == "drop":
        arr.melodia(a, b, "lead_metal", 0.85, octava=69)


def _impacto_epica(arr, t, f, final):
    nombre = arr.acorde_en(t)
    ac = acorde(nombre)
    x = arr.var(f"braam_{nombre}_{final}", lambda: arr.s.braam(ac["bajo"], 0.6 if final else 0.9), 1)
    arr.mus.poner(t, x, 0.2 * f)
    arr.rev.poner(t, x, 0.1 * f)
    arr.metal_acorde(t, 0.35 if final else 0.5, 0.8 * f, grande=True, nombre=nombre)
    arr.bat.poner(t, arr.var("taiko_epico", lambda: arr.s.taiko(60, 1.2), 2), f)
    arr.bombo_golpe(t, 0.8 * f)
    arr.boom(t, f, 1.4)
    arr.platillo(t, 0.85 * f, 1.0 if final else 1.8)


def _riser_epica(arr, t, d):
    arr.subida(t, d, 1.0, 200, 6000)
    arr.platillo_reves(t, min(d, 1.2), 0.55)


# ====================================================================== energética (promo pop/electro)
ELECTRO_FULL = {"bombo": ((0, 4, 8, 12), 0.95), "palmas": ((4, 12), 0.75), "charles_abierto": ((2, 6, 10, 14), 0.22),
                "charles": (_hats16(0.07, 0.13), 1.0)}
ELECTRO_MEDIO = {"bombo": ((0, 4, 8, 12), 0.9), "palmas": ((4, 12), 0.6), "charles_abierto": ((2, 6, 10, 14), 0.18),
                 "charles": ((1, 3, 5, 7, 9, 11, 13, 15), 0.09), "shaker": (_hats16(0.12, 0.07), 1.0)}
ELECTRO_BAJO = {"bombo": ((0, 8), 0.8), "palmas": ((12,), 0.45), "charles": ((2, 6, 10, 14), 0.16),
                "shaker": (_hats16(0.14, 0.08), 1.0)}


def _tocar_energetica(arr, s):
    e, a, b = s["energia"], s["t0"], s["t1"]
    arr.bateria(ELECTRO_FULL if e >= 0.85 else ELECTRO_MEDIO if e >= 0.6 else ELECTRO_BAJO, a, b)
    if e >= 0.6:
        arr.bajo("offbeat", a, b, 0.9)
    else:
        arr.bajo("sub", a, b, 0.8)
    arr.arpegio(a, b, 0.8 + 0.3 * e, div=4, inst="pluck", figura=(0, 1, 2, 3, 1, 2, 3, 2))
    arr.pad(a, b, 0.5 + 0.5 * e, fc=1400 + 1600 * e)
    if s["tipo"] == "drop":
        arr.melodia(a, b, "lead_sierra", 1.0, octava=72)


def _impacto_energetica(arr, t, f, final):
    voces = acorde(arr.acorde_en(t))["voces"]
    x = arr.var(f"stab_g_{voces}_{final}", lambda: arr.s.stab(voces + [voces[0] + 12], 0.28 if final else 0.32), 1)
    arr.mus.poner(t, x, 0.15 * f)
    arr.rev.poner(t, x, 0.1 * f)
    arr.bombo_golpe(t, f)
    arr.boom(t, 0.75 * f, 1.0)
    arr.platillo(t, 0.75 * f, 0.9 if final else 1.4)
    if not final:
        arr.bat.poner(t, arr.var("palmas", arr.s.palmas), 0.55 * f)


def _riser_energetica(arr, t, d):
    arr.subida(t, d, 1.0, 400, 9000)


# ====================================================================== alegre
POP_FULL = {"bombo": ((0, 8, 10), 0.85), "palmas": ((4, 12), 0.7), "shaker": (_hats16(0.22, 0.12), 1.0),
            "charles_abierto": ((14,), 0.15)}
POP_MEDIO = {"bombo": ((0, 8), 0.8), "palmas": ((4, 12), 0.6), "shaker": (_hats16(0.2, 0.1), 1.0)}
POP_BAJO = {"bombo": ((0,), 0.65), "aro": ((4, 12), 0.45), "shaker": (_hats16(0.18, 0.09), 1.0)}


def _tocar_alegre(arr, s):
    e, a, b = s["energia"], s["t0"], s["t1"]
    arr.bateria(POP_FULL if e >= 0.85 else POP_MEDIO if e >= 0.6 else POP_BAJO, a, b)
    arr.bajo("raiz_quinta", a, b, 0.9)
    arr.acordes_ritmicos(a, b, (2, 6, 10, 14), 0.9, "pluck")
    if e >= 0.7:
        arr.arpegio(a, b, 0.6, div=2, inst="marimba", figura=(0, 1, 2, 3, 2, 1))
    if s["tipo"] == "drop":
        arr.melodia(a, b, "marimba", 1.0, octava=72)


def _impacto_alegre(arr, t, f, final):
    voces = acorde(arr.acorde_en(t))["voces"]
    x = arr.var(f"pluck_g_{voces}_{final}",
                lambda: sum(arr.s.pluck(m + 12, 0.3 if final else 0.4, brillo=1.0, caida=0.2) for m in voces), 1)
    arr.mus.poner(t, x, 0.14 * f)
    arr.rev.poner(t, x, 0.08 * f)
    arr.bombo_golpe(t, f)
    arr.bat.poner(t, arr.var("palmas", arr.s.palmas), 0.6 * f)
    arr.boom(t, 0.5 * f, 0.9)
    arr.platillo(t, 0.5 * f, 0.8 if final else 1.1)


def _riser_alegre(arr, t, d):
    arr.subida(t, d, 0.8, 500, 8000)


# ====================================================================== suave (calma / tutorial)
SUAVE_FULL = {"bombo": ((0, 10), 0.7), "aro": ((4, 12), 0.45), "shaker": (OCHOS, 0.16), "charles": ((3, 7, 11, 15), 0.06)}
SUAVE_MEDIO = {"bombo": ((0, 10), 0.6), "aro": ((4, 12), 0.4), "shaker": (OCHOS, 0.15)}
SUAVE_BAJO = {"aro": ((4, 12), 0.35), "shaker": (OCHOS, 0.14), "charles": ((6, 14), 0.05)}


def _tocar_suave(arr, s):
    e, a, b = s["energia"], s["t0"], s["t1"]
    arr.bateria(SUAVE_FULL if e >= 0.85 else SUAVE_MEDIO if e >= 0.5 else SUAVE_BAJO, a, b)
    arr.bajo("sub", a, b, 0.55)
    arr.pad(a, b, 0.8 + 0.2 * e, fc=1300)
    arr.acordes_ritmicos(a, b, (0, 6, 10), 0.8, "teclas", dur16=3.5)
    if s["tipo"] == "drop":
        arr.melodia(a, b, "pluck", 0.8, octava=72)


def _impacto_suave(arr, t, f, final):
    voces = acorde(arr.acorde_en(t))["voces"]
    x = arr.var(f"teclas_g_{voces}_{final}", lambda: sum(arr.s.teclas(m, 0.45 if final else 0.6) for m in voces), 1)
    arr.mus.poner(t, x, 0.12 * f)
    arr.rev.poner(t, x, 0.1 * f)
    arr.bombo_golpe(t, 0.7 * f)
    arr.boom(t, 0.45 * f, 0.9)


def _riser_suave(arr, t, d):
    arr.subida(t, d, 0.4, 300, 3500, tono=False)
    arr.platillo_reves(t, min(d, 1.5), 0.35)


# ====================================================================== tecno
TECNO_FULL = {"bombo": ((0, 4, 8, 12), 1.0), "charles_abierto": ((2, 6, 10, 14), 0.24),
              "charles": (_hats16(0.08, 0.14), 1.0), "palmas": ((4, 12), 0.6)}
TECNO_MEDIO = {"bombo": ((0, 4, 8, 12), 0.95), "charles_abierto": ((2, 6, 10, 14), 0.2),
               "charles": ((1, 3, 5, 7, 9, 11, 13, 15), 0.08)}
TECNO_BAJO = {"bombo": ((0, 4, 8, 12), 0.85), "charles": ((2, 6, 10, 14), 0.14), "shaker": (_hats16(0.1, 0.06), 1.0)}


def _tocar_tecno(arr, s):
    e, a, b = s["energia"], s["t0"], s["t1"]
    arr.bateria(TECNO_FULL if e >= 0.85 else TECNO_MEDIO if e >= 0.6 else TECNO_BAJO, a, b)
    arr.bajo("acido" if e >= 0.6 else "offbeat", a, b, 0.9)
    if e >= 0.75:
        arr.acordes_ritmicos(a, b, (3, 6, 11) if e < 0.95 else (3, 6, 11, 14), 0.9, "stab")
    else:
        arr.pad(a, b, 0.5, fc=900)


def _impacto_tecno(arr, t, f, final):
    voces = acorde(arr.acorde_en(t))["voces"]
    x = arr.var(f"stab_t_{voces}", lambda: arr.s.stab(voces, 0.22, brillo=0.9), 1)
    arr.mus.poner(t, x, 0.12 * f)
    arr.rev.poner(t, x, 0.12 * f)
    arr.bombo_golpe(t, f)
    arr.boom(t, 0.8 * f, 1.1)
    arr.platillo(t, 0.7 * f, 0.9 if final else 1.3)


def _riser_tecno(arr, t, d):
    arr.subida(t, d, 1.0, 250, 9000)


# ====================================================================== tabla
ESTILOS = {
    "energetica": {
        "nombre": "Energética",
        "descripcion": "promo pop/electro: bombo 4/4, palmas, arpegio pluck, bajo a contratiempo, supersierras",
        "bpm": (118, 132, 126), "progresion": ["Am", "F", "C", "G"], "beats_por_acorde": 4, "final": "C",
        "bombo": "electro", "tipo_bajo": "sierra", "rt": 1.3, "envio": 0.3, "bombeo": 0.38,
        "redoble": True, "redoble_inst": "palmas", "reves": True,
        "mezcla": {"bat": -1.0, "mus": 3.0, "sub": -2.0}, "eq": {"graves_db": -3.0, "agudos_db": 2.5},
        "tocar": _tocar_energetica, "impacto": _impacto_energetica, "riser": _riser_energetica},
    "epica": {
        "nombre": "Épica",
        "descripcion": "tráiler: taikos, ostinato de cuerdas, metales, braams en los golpes",
        "bpm": (84, 112, 96), "progresion": ["Dm", "Bb", "F", "C"], "beats_por_acorde": 4, "final": "D",
        "bombo": "trailer", "tipo_bajo": "sierra", "rt": 2.2, "envio": 0.4, "bombeo": 0.12,
        "redoble": True, "redoble_inst": "tarola", "reves": True,
        "mezcla": {"mus": 1.5}, "eq": {"graves_db": -1.0, "agudos_db": 1.0},
        "tocar": _tocar_epica, "impacto": _impacto_epica, "riser": _riser_epica},
    "juego": {
        "nombre": "Juego",
        "descripcion": "arcade / juego de pelea (persecución v3): 150 bpm, ostinato, metales, taikos, pulso arcade",
        "bpm": (140, 160, 150), "progresion": ["Dm", "Bb", "C", "A"], "beats_por_acorde": 2, "final": "D",
        "bombo": "juego", "tipo_bajo": "sierra", "rt": 1.5, "envio": 0.35, "bombeo": 0.22,
        "redoble": True, "redoble_inst": "tarola", "reves": True,
        "eq": {"agudos_db": 2.0},
        "tocar": _tocar_juego, "impacto": _impacto_juego, "riser": _riser_juego},
    "alegre": {
        "nombre": "Alegre",
        "descripcion": "contento: palmas, shaker, bajo raíz-quinta, acordes a contratiempo, marimba",
        "bpm": (108, 126, 118), "progresion": ["F", "C", "Dm", "Bb"], "beats_por_acorde": 4, "final": "F",
        "bombo": "pop", "tipo_bajo": "pluck", "rt": 1.1, "envio": 0.22, "bombeo": 0.15,
        "redoble": True, "redoble_inst": "palmas", "reves": True,
        "mezcla": {"mus": 1.5}, "eq": {"graves_db": -3.0, "agudos_db": 2.0},
        "tocar": _tocar_alegre, "impacto": _impacto_alegre, "riser": _riser_alegre},
    "suave": {
        "nombre": "Suave",
        "descripcion": "calma / tutorial: pad tibio, teclado, sub, aro y shaker; golpes suaves",
        "bpm": (80, 100, 90), "progresion": ["Fmaj7", "G", "Em7", "Am7"], "beats_por_acorde": 4, "final": "C",
        "bombo": "suave", "tipo_bajo": "sub", "rt": 1.8, "envio": 0.3, "bombeo": 0.08,
        "redoble": False, "reves": False, "chasquido": 0.3,
        "mezcla": {"bat": 1.0, "sub": -3.0}, "eq": {"graves_db": -3.5, "agudos_db": 3.0},
        "tocar": _tocar_suave, "impacto": _impacto_suave, "riser": _riser_suave},
    "tecno": {
        "nombre": "Tecno",
        "descripcion": "tecno: bombo 4/4 duro, bajo ácido en 16avos, stabs, charles abiertos",
        "bpm": (124, 136, 130), "progresion": ["Am", "Am", "F", "G"], "beats_por_acorde": 4, "final": "Am",
        "bombo": "tecno", "tipo_bajo": "sierra", "rt": 1.2, "envio": 0.25, "bombeo": 0.45,
        "redoble": False, "reves": True,
        "mezcla": {"bat": -1.0, "mus": 3.0, "sub": -1.0}, "eq": {"graves_db": -2.0, "agudos_db": 2.0},
        "tocar": _tocar_tecno, "impacto": _impacto_tecno, "riser": _riser_tecno},
}

ALIAS = {"energetico": "energetica", "energético": "energetica", "energética": "energetica", "pop": "energetica",
         "electro": "energetica", "promo": "energetica", "comercial": "energetica",
         "épica": "epica", "epico": "epica", "épico": "epica", "trailer": "epica", "tráiler": "epica",
         "videojuego": "juego", "arcade": "juego", "pelea": "juego", "gamer": "juego",
         "feliz": "alegre", "divertida": "alegre", "calma": "suave", "tranquila": "suave", "tutorial": "suave",
         "lofi": "suave", "techno": "tecno", "tech": "tecno"}


def lista() -> list[dict]:
    return [{"id": k, "nombre": v["nombre"], "descripcion": v["descripcion"], "bpm": v["bpm"][2],
             "rango_bpm": list(v["bpm"][:2])} for k, v in ESTILOS.items()]
