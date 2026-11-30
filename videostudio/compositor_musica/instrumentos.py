# -*- coding: utf-8 -*-
"""Catálogo de instrumentos en español: los 128 General MIDI, secciones y capas del banco, sintetizadores y baterías.

Cada instrumento dice cómo se toca y cómo se mezcla: familia (decide articulación y humanización), capas del banco, rango cómodo,
ecualización, saturación/amplificador, ancho, paneo y envíos a sala/retardo. `buscar(nombre)` entiende acentos, plurales y sinónimos.
"""
from __future__ import annotations

import difflib
import re
import unicodedata

from .sintes import SINTES

GM = ("piano|piano brillante|piano electrico de cola|piano de cantina|piano electrico|piano electrico fm|clavecin|clavinete|celesta|"
      "glockenspiel|caja de musica|vibrafono|marimba|xilofono|campanas tubulares|salterio|organo hammond|organo percusivo|organo rock|"
      "organo de iglesia|armonio|acordeon|armonica|bandoneon|guitarra nylon|guitarra acustica|guitarra jazz|guitarra limpia|"
      "guitarra apagada|guitarra overdrive|guitarra distorsion|armonicos de guitarra|contrabajo pizzicato|bajo electrico|bajo con pua|"
      "bajo fretless|bajo slap|bajo pop|bajo sinte 1|bajo sinte 2|violin|viola|chelo|contrabajo|cuerdas tremolo|cuerdas pizzicato|arpa|"
      "timbales orquesta|cuerdas|cuerdas lentas|cuerdas sinteticas|cuerdas sinteticas 2|coro|voz oh|voz sintetica|golpe de orquesta|"
      "trompeta|trombon|tuba|trompeta con sordina|cornos|metales|metales sinteticos|metales sinteticos 2|sax soprano|sax alto|sax tenor|"
      "sax baritono|oboe|corno ingles|fagot|clarinete|piccolo|flauta|flauta dulce|zampona|soplo de botella|shakuhachi|silbido|ocarina|"
      "lead cuadrada|lead diente de sierra|lead caliope|lead chiffer|lead charang|lead voz|lead quintas|bajo y lead|fantasia|pad tibio|"
      "polisinte|pad coro espacial|pad vidrio|pad metal|pad halo|pad barrido|lluvia de hielo|banda sonora|cristal|atmosfera|brillo|"
      "duendes|gotas de eco|tema espacial|sitar|banjo|shamisen|koto|kalimba|gaita|violin folk|shenai|campanita|agogos|steel drum|"
      "woodblock afinado|taiko afinado|tom melodico|tambor sintetico|platillo al reves|ruido de traste|soplo|mar|pajaros|telefono|"
      "helicoptero|aplausos|disparo").split("|")

# familia → (hp, lp, sala, retardo, vfc, humano_ms, ancho)
FAMILIAS = {
    "piano": (45, 0, 0.16, 0.0, 2600, 5, 0.9), "tecla": (70, 0, 0.12, 0.04, 2400, 5, 0.8), "perc_afinada": (120, 0, 0.2, 0.06, 2000, 5, 0.8),
    "organo": (70, 0, 0.14, 0.0, 1200, 6, 0.8), "acordeon": (110, 0, 0.13, 0.0, 2000, 7, 0.7), "guitarra": (85, 0, 0.12, 0.0, 3000, 6, 0.8),
    "electrica": (95, 6500, 0.1, 0.05, 2600, 6, 0.8), "bajo": (32, 0, 0.02, 0.0, 2600, 5, 0.25), "cuerda": (60, 0, 0.24, 0.0, 2600, 9, 0.75),
    "cuerda_solo": (120, 0, 0.24, 0.06, 2600, 8, 0.6), "pizz": (70, 0, 0.26, 0.0, 2200, 7, 1.0), "coro": (110, 0, 0.35, 0.0, 2000, 10, 1.0),
    "metal": (90, 0, 0.18, 0.0, 3400, 7, 0.7), "madera": (150, 0, 0.2, 0.04, 2400, 8, 0.6), "pad": (110, 0, 0.3, 0.0, 1800, 4, 1.0),
    "lead": (140, 0, 0.14, 0.16, 2000, 4, 0.6), "arpa": (60, 0, 0.26, 0.04, 2200, 6, 0.9), "efecto": (60, 0, 0.3, 0.0, 1500, 3, 1.0),
    "timbal": (40, 0, 0.24, 0.0, 2400, 4, 0.7),
}


def _gm(prog: int, fam: str, lo: int, hi: int, **k) -> dict:
    return {"capas": [(0, prog, 0.0, 0.0, 0)], "familia": fam, "rango": (lo, hi), **k}


INSTRUMENTOS: dict = {}
_fam_gm = {}
for _a, _b, _f, _lo, _hi in ((0, 3, "piano", 28, 96), (4, 5, "tecla", 36, 88), (6, 7, "tecla", 36, 84), (8, 15, "perc_afinada", 60, 96),
                             (16, 20, "organo", 36, 88), (21, 23, "acordeon", 53, 88), (24, 25, "guitarra", 40, 79), (26, 31, "electrica", 40, 81),
                             (32, 39, "bajo", 28, 55), (40, 40, "cuerda_solo", 55, 88), (41, 41, "cuerda_solo", 48, 76),
                             (42, 42, "cuerda_solo", 36, 69), (43, 43, "cuerda_solo", 28, 52), (44, 44, "cuerda", 36, 88), (45, 45, "pizz", 36, 88),
                             (46, 46, "arpa", 36, 91), (47, 47, "timbal", 38, 57), (48, 51, "cuerda", 36, 91), (52, 54, "coro", 45, 79),
                             (55, 55, "efecto", 40, 76), (56, 56, "metal", 55, 82), (57, 57, "metal", 40, 69), (58, 58, "bajo", 26, 53),
                             (59, 59, "metal", 55, 82), (60, 60, "metal", 41, 72), (61, 63, "metal", 45, 79), (64, 64, "madera", 58, 84),
                             (65, 65, "madera", 52, 80), (66, 66, "madera", 46, 74), (67, 67, "madera", 38, 64), (68, 68, "madera", 60, 86),
                             (69, 69, "madera", 54, 79), (70, 70, "madera", 36, 69), (71, 71, "madera", 52, 86), (72, 72, "madera", 74, 100),
                             (73, 75, "madera", 62, 91), (76, 79, "madera", 62, 88), (80, 87, "lead", 48, 88), (88, 95, "pad", 43, 79),
                             (96, 103, "pad", 48, 84), (104, 108, "guitarra", 48, 84), (109, 111, "madera", 55, 84), (112, 119, "perc_afinada", 48, 84),
                             (120, 127, "efecto", 40, 80)):
    for _i in range(_a, _b + 1):
        _fam_gm[_i] = (_f, _lo, _hi)
for _i, _nom in enumerate(GM):
    INSTRUMENTOS[_nom] = _gm(_i, *_fam_gm[_i])


def _def(nombre: str, capas, fam: str, rango, **k):
    INSTRUMENTOS[nombre] = {"capas": [tuple(c) for c in capas], "familia": fam, "rango": rango, **k}


# ---- capas y secciones (banco, programa, dB, cents, octava)
_def("piano", [(0, 0, 0, 0, 0)], "piano", (28, 96), eq=[(250, -1.5, 1.0), (4500, 1.5, 0.8)])
_def("piano suave", [(8, 0, 0, 0, 0)], "piano", (28, 96), vfc=4200, eq=[(3000, -2, 0.7)], sala=0.24)
_def("piano fieltro", [(8, 0, 0, 0, 0)], "piano", (28, 96), vfc=5200, lp=3800, sala=0.28, ataque=0.004)
_def("piano pop", [(0, 1, 0, 0, 0)], "piano", (28, 96), eq=[(300, -2, 1), (5000, 2, 0.7)])
_def("piano de salsa", [(0, 1, 0, 0, 0)], "piano", (36, 100), eq=[(250, -3, 0.9), (2500, 2.5, 0.8)], sala=0.1)
_def("acordeon", [(8, 21, 0, 0, 0), (0, 21, -3, 0, 0)], "acordeon", (53, 88), eq=[(1800, 2, 0.8)])
_def("acordeon norteno", [(0, 21, 0, 0, 0), (8, 21, -2, 4, 0)], "acordeon", (55, 91), eq=[(2400, 3, 0.8), (400, -2, 1)])
_def("acordeon vallenato", [(0, 21, 0, 0, 0), (0, 23, -5, 5, 0)], "acordeon", (55, 88), eq=[(2000, 2.5, 0.8)])
_def("bajo sexto", [(8, 25, 0, 0, 0), (0, 25, -3, 5, -12)], "guitarra", (40, 74), eq=[(180, 1.5, 1), (2800, 2, 0.8)], ancho=0.6)
_def("docerola", [(8, 25, 0, 0, 0), (16, 25, -7, 6, 0)], "guitarra", (43, 81), eq=[(3200, 2.5, 0.8)])
_def("guitarra de 12 cuerdas", [(8, 25, 0, 0, 0)], "guitarra", (40, 79))
_def("requinto", [(0, 24, 0, 0, 0), (0, 25, -9, 3, 0)], "guitarra", (52, 86), eq=[(2600, 3, 0.8), (200, -2, 1)], sala=0.18, retardo=0.05)
_def("requinto bachata", [(0, 27, 0, 0, 0), (0, 25, -5, 4, 0)], "guitarra", (52, 88), eq=[(3000, 3.5, 0.8)], sala=0.14, retardo=0.12, coro=0.5)
_def("vihuela", [(8, 24, 0, 0, 0), (0, 24, -4, 4, 12)], "guitarra", (55, 84), eq=[(2200, 2.5, 0.8)], ahogo=0.09)
_def("guitarra huapanguera", [(0, 24, 0, 0, 0), (0, 25, -6, 6, 0)], "guitarra", (40, 76), ahogo=0.16)
_def("guitarron", [(0, 32, 0, 0, 0), (0, 24, -4, 3, 12)], "bajo", (33, 57), eq=[(900, 2, 0.9)], suelta=0.1)
_def("tololoche", [(0, 32, 0, 0, 0)], "bajo", (28, 55), eq=[(110, 1.5, 1), (1400, 3, 0.8)])
_def("contrabajo", [(0, 32, 0, 0, 0)], "bajo", (28, 55), eq=[(1100, 2, 0.9)])
_def("contrabajo arco", [(50, 49, 0, 0, 0), (50, 48, -3, 0, 0)], "cuerda", (28, 55))
_def("guitarra flamenca", [(0, 24, 0, 0, 0)], "guitarra", (40, 84), eq=[(2600, 4, 0.7), (180, -2, 1)], ahogo=0.16)
_def("guitarra bolero", [(0, 24, 0, 0, 0)], "guitarra", (40, 79), eq=[(250, 1, 1)], sala=0.18)
_def("guitarra bossa", [(0, 24, 0, 0, 0)], "guitarra", (40, 79), vfc=3800)
_def("guitarra folk", [(0, 25, 0, 0, 0)], "guitarra", (40, 81), eq=[(220, -2, 1), (3500, 2.5, 0.8)])
_def("guitarra folk doble", [(0, 25, 0, 0, 0)], "guitarra", (40, 81), eq=[(220, -2, 1), (3500, 2.5, 0.8)], doble=True)
_def("mandolina", [(16, 25, 0, 0, 0)], "guitarra", (55, 88), eq=[(3000, 2, 0.8)])
_def("ukulele", [(8, 24, 0, 0, 0)], "guitarra", (57, 84), eq=[(300, -2, 1)])
_def("tres cubano", [(8, 25, 0, 0, 0), (16, 25, -4, 5, 0)], "guitarra", (52, 84), eq=[(2500, 2.5, 0.8)])
_def("guitarra limpia", [(0, 27, 0, 0, 0)], "electrica", (40, 84), eq=[(2500, 1.5, 0.8)], coro=0.3, sala=0.14)
_def("guitarra funk", [(8, 28, 0, 0, 0), (0, 27, -4, 0, 0)], "electrica", (45, 84), lp=8500, hp=220, eq=[(2400, 3, 0.8)], ahogo=0.04)
_def("guitarra skank", [(0, 27, 0, 0, 0)], "electrica", (50, 84), hp=260, eq=[(1600, 2.5, 0.9)], ahogo=0.05, sala=0.16)
_def("guitarra surf", [(0, 27, 0, 0, 0)], "electrica", (40, 86), eq=[(2800, 3, 0.8)], sala=0.34, tremolo=5.5)
_def("guitarra western", [(0, 27, 0, 0, 0), (0, 25, -6, 4, 0)], "electrica", (40, 84), eq=[(2400, 3, 0.8)], sala=0.34, tremolo=4.6, retardo=0.12)
_def("guitarra ritmica rock", [(0, 29, 0, 0, 0)], "electrica", (40, 76), amp=2.2, doble=True, hp=100)
_def("guitarra crunch", [(0, 27, 0, 0, 0)], "electrica", (40, 79), amp=2.0, doble=True, hp=110)
_def("guitarra metal", [(0, 30, 0, 0, 0)], "electrica", (36, 74), amp=3.2, doble=True, hp=90, ahogo=0.05)
_def("guitarra punk", [(0, 30, 0, 0, 0), (0, 29, -3, 4, 0)], "electrica", (40, 76), amp=2.8, doble=True, hp=110)
_def("guitarra solista", [(0, 29, 0, 0, 0), (0, 30, -6, 5, 0)], "electrica", (52, 88), amp=2.0, hp=160, retardo=0.14, sala=0.16, legato=True)
_def("guitarra blues", [(0, 29, 0, 0, 0), (0, 27, -2, 0, 0)], "electrica", (45, 86), amp=1.3, hp=120, sala=0.14, legato=True)
_def("guitarra palm mute", [(0, 28, 0, 0, 0), (0, 30, -8, 0, 0)], "electrica", (36, 72), amp=2.6, doble=True, hp=90, ahogo=0.03)
_def("guitarra slide", [(0, 25, 0, 0, 0), (8, 26, -3, 0, 0)], "guitarra", (48, 84), sala=0.2, legato=True)
_def("pedal steel", [(8, 26, 0, 0, 0)], "guitarra", (50, 84), sala=0.26, legato=True)
_def("bajo electrico", [(0, 33, 0, 0, 0)], "bajo", (28, 55), eq=[(90, 1, 1), (1500, 2, 0.8)], drive=0.25)
_def("bajo pua", [(0, 34, 0, 0, 0)], "bajo", (28, 55), drive=0.5, eq=[(1800, 2, 0.8)])
_def("bajo rock", [(0, 34, 0, 0, 0), (0, 33, -2, 0, 0)], "bajo", (28, 55), drive=1.0, eq=[(1600, 2.5, 0.8)])
_def("bajo motown", [(0, 33, 0, 0, 0), (0, 37, -5, 0, 0)], "bajo", (28, 55), lp=3200, drive=0.3)
_def("bajo cumbia", [(0, 33, 0, 0, 0), (0, 35, -4, 0, 0)], "bajo", (28, 55), eq=[(80, 1.5, 1)], drive=0.2)
_def("baby bass", [(0, 32, 0, 0, 0), (0, 33, -5, 0, 0)], "bajo", (28, 55), eq=[(700, 2, 0.9)], suelta=0.08)
_def("tuba", [(0, 58, 0, 0, 0)], "bajo", (26, 53), eq=[(220, 1.5, 1), (1200, 2.5, 0.8)], drive=0.3, sala=0.08)
_def("tuba banda", [(0, 58, 0, 0, 0), (0, 57, -9, 0, 0)], "bajo", (28, 55), eq=[(1500, 3, 0.8)], drive=0.5, sala=0.1)
_def("trompetas", [(0, 56, 0, 5, 0), (0, 56, -2, -6, 0)], "metal", (55, 84), ancho=0.7, seccion=2)
_def("trompetas mariachi", [(0, 56, 0, 4, 0), (0, 61, -9, -3, 0)], "metal", (57, 84), eq=[(2600, 2.5, 0.8)], vibrato=14, sala=0.24, seccion=2)
_def("trompeta suave", [(0, 59, 0, 0, 0)], "metal", (55, 82), sala=0.24, vibrato=10)
_def("trompeta solista", [(0, 56, 0, 0, 0)], "metal", (55, 84), vibrato=12, sala=0.2, legato=True)
_def("trombones", [(0, 57, 0, 5, 0), (0, 57, -2, -5, 0)], "metal", (40, 69), ancho=0.8, seccion=2)
_def("charcheta", [(0, 60, 0, 0, 0), (0, 57, -5, 4, 0)], "metal", (48, 72), ahogo=0.06, eq=[(900, 2, 0.9)])
_def("clarinetes banda", [(0, 71, 0, 7, 0), (0, 71, -1, -7, 0)], "madera", (55, 88), seccion=2, vibrato=8)
_def("clarinete", [(0, 71, 0, 0, 0)], "madera", (52, 86), vibrato=6)
_def("metales", [(0, 61, 0, 0, 0), (0, 56, -5, 6, 0)], "metal", (48, 82), ancho=0.9, seccion=2)
_def("metales graves", [(0, 57, 0, 4, 0), (0, 60, -3, -4, 0), (0, 58, -5, 0, -12)], "metal", (36, 64), sala=0.26)
_def("metales epicos", [(0, 60, 0, 4, 0), (0, 57, -2, -4, 0), (0, 61, -4, 0, 0)], "metal", (40, 74), sala=0.32)
_def("metales funk", [(0, 61, 0, 0, 0), (0, 65, -6, 5, 0), (0, 56, -4, -5, 0)], "metal", (50, 82), ahogo=0.06, sala=0.1)
_def("metales salsa", [(0, 56, 0, 5, 0), (0, 57, -2, -5, 0), (0, 61, -7, 0, 0)], "metal", (48, 82), ahogo=0.08, sala=0.14, seccion=2)
_def("cornos", [(0, 60, 0, 4, 0), (0, 60, -2, -5, 0)], "metal", (41, 72), sala=0.34)
_def("saxofones", [(0, 65, 0, 4, 0), (0, 66, -2, -5, 0)], "madera", (46, 79), seccion=2, vibrato=10)
_def("sax banda", [(0, 65, 0, 4, 0), (0, 65, -1, -6, 0)], "madera", (52, 80), vibrato=12, seccion=2)
_def("sax tenor", [(0, 66, 0, 0, 0)], "madera", (46, 74), vibrato=12, legato=True, sala=0.2)
_def("sax alto", [(0, 65, 0, 0, 0)], "madera", (52, 80), vibrato=12, legato=True, sala=0.2)
_def("sax soprano", [(0, 64, 0, 0, 0)], "madera", (58, 84), vibrato=12, legato=True, sala=0.26)
_def("flauta", [(0, 73, 0, 0, 0)], "madera", (62, 93), vibrato=10, legato=True)
_def("violin", [(0, 40, 0, 0, 0)], "cuerda_solo", (55, 91), vibrato=14, legato=True)
_def("violin huasteco", [(0, 110, 0, 0, 0), (0, 40, -4, 3, 0)], "cuerda_solo", (55, 88), vibrato=12, eq=[(2500, 2, 0.8)], ataque=0.006)
_def("violines mariachi", [(20, 48, 0, 4, 0), (25, 48, -1, -5, 0), (0, 40, -7, 0, 0)], "cuerda", (55, 88), eq=[(2200, 2, 0.8)], sala=0.22)
_def("violines", [(20, 48, 0, 0, 0), (25, 48, -2, 6, 0), (0, 40, -8, -3, 0)], "cuerda", (55, 93), sala=0.24)
_def("violines lentos", [(20, 49, 0, 0, 0), (25, 49, -2, 6, 0)], "cuerda", (55, 93), sala=0.34)
_def("violas", [(30, 48, 0, 0, 0), (30, 45, -6, 0, 0)], "cuerda", (48, 79))
_def("chelos", [(40, 48, 0, 0, 0), (40, 49, -3, 4, 0)], "cuerda", (36, 67))
_def("chelo", [(0, 42, 0, 0, 0)], "cuerda_solo", (36, 72), vibrato=12, legato=True, sala=0.3)
_def("bajos de cuerda", [(50, 48, 0, 0, 0)], "cuerda", (28, 50))
_def("cuerdas", [(0, 48, 0, 0, 0), (0, 49, -4, 5, 0)], "cuerda", (36, 91))
_def("cuerdas lentas", [(0, 49, 0, 0, 0), (20, 49, -5, 5, 0)], "cuerda", (36, 91), sala=0.3)
_def("cuerdas spiccato", [(0, 48, 0, 0, 0), (0, 45, -2, 3, 0)], "cuerda", (36, 88), ahogo=0.1, sala=0.26)
_def("cuerdas disco", [(20, 48, 0, 5, 0), (0, 48, -3, -5, 0)], "cuerda", (55, 93), sala=0.2, eq=[(3000, 2, 0.8)])
_def("cuerdas tremolo", [(0, 44, 0, 0, 0)], "cuerda", (36, 91), sala=0.34)
_def("violines tremolo", [(20, 44, 0, 0, 0)], "cuerda", (55, 95), sala=0.36)
_def("pizzicato", [(0, 45, 0, 0, 0), (20, 45, -4, 4, 0)], "pizz", (40, 91))
_def("pizzicato grave", [(40, 45, 0, 0, 0), (50, 45, -2, 0, 0)], "pizz", (28, 64))
_def("coro", [(0, 52, 0, 0, 0)], "coro", (45, 79))
_def("coro ah y oh", [(0, 52, 0, 4, 0), (0, 53, -3, -5, 0)], "coro", (45, 79))
_def("organo cumbia", [(0, 18, 0, 0, 0), (0, 17, -4, 0, 0)], "organo", (48, 88), eq=[(1500, 2.5, 0.8)], vibrato=10)
_def("organo reggae", [(0, 16, 0, 0, 0), (0, 17, -5, 0, 0)], "organo", (48, 84), ahogo=0.05, hp=180)
_def("organo gospel", [(0, 16, 0, 0, 0), (8, 16, -4, 0, 0)], "organo", (36, 88))
_def("rhodes", [(0, 4, 0, 0, 0)], "tecla", (36, 88), coro=0.35, tremolo=4.2, vfc=3400, sala=0.14)
_def("rhodes lofi", [(0, 4, 0, 0, 0), (8, 4, -5, 0, 0)], "tecla", (36, 84), coro=0.4, lp=3600, drive=0.5, vfc=3400, flotar=9)
_def("wurlitzer", [(0, 4, 0, 0, 0), (0, 5, -8, 0, 0)], "tecla", (36, 88), drive=0.5, tremolo=5.2)
_def("piano lofi", [(8, 0, 0, 0, 0)], "piano", (36, 84), lp=3400, drive=0.4, flotar=11, sala=0.18)
_def("piano house", [(0, 1, 0, 0, 0), (0, 2, -6, 0, 0)], "piano", (40, 92), eq=[(300, -3, 0.9), (3500, 3, 0.7)], sala=0.18)
_def("piano de cantina", [(0, 3, 0, 0, 0)], "piano", (36, 96), sala=0.12)
_def("vibrafono", [(0, 11, 0, 0, 0)], "perc_afinada", (53, 89), tremolo=4.0, sala=0.24)
_def("marimba", [(0, 12, 0, 0, 0)], "perc_afinada", (45, 96), sala=0.16)
_def("marimba chiapaneca", [(0, 12, 0, 0, 0), (0, 12, -4, 8, 12)], "perc_afinada", (48, 96), sala=0.14)
_def("caja de musica", [(0, 10, 0, 0, 0)], "perc_afinada", (60, 100), sala=0.28)
_def("glockenspiel", [(0, 9, 0, 0, 0)], "perc_afinada", (72, 103), sala=0.26)
_def("celesta", [(0, 8, 0, 0, 0)], "perc_afinada", (60, 100), sala=0.3)
_def("toy piano", [(0, 10, 0, 0, 0), (0, 3, -6, 0, 12)], "perc_afinada", (60, 96), sala=0.16)
_def("arpa", [(0, 46, 0, 0, 0)], "arpa", (36, 96))
_def("arpa jarocha", [(0, 46, 0, 0, 0), (0, 24, -7, 3, 0)], "arpa", (40, 91), eq=[(2500, 2.5, 0.8)], sala=0.14)
_def("kalimba", [(0, 108, 0, 0, 0)], "perc_afinada", (55, 91), sala=0.22, retardo=0.1)
_def("steel drum", [(0, 114, 0, 0, 0)], "perc_afinada", (53, 86))
_def("silbido western", [(0, 78, 0, 0, 0)], "madera", (67, 91), vibrato=20, legato=True, sala=0.36)
_def("armonica", [(0, 22, 0, 0, 0)], "acordeon", (60, 88), vibrato=12, legato=True, sala=0.2)
_def("banjo", [(0, 105, 0, 0, 0)], "guitarra", (50, 84), eq=[(2500, 2, 0.8)])
_def("violin folk", [(0, 110, 0, 0, 0)], "cuerda_solo", (55, 88), vibrato=8, ataque=0.005)
_def("bandoneon", [(0, 23, 0, 0, 0), (0, 21, -8, -4, 0)], "acordeon", (48, 86), eq=[(1500, 2, 0.8)], vibrato=4)
_def("charango", [(16, 25, 0, 0, 0), (8, 24, -3, 4, 12)], "guitarra", (60, 91))
_def("quena", [(0, 77, 0, 0, 0), (0, 75, -5, 0, 0)], "madera", (62, 88), vibrato=14, legato=True, sala=0.28)
_def("ney", [(0, 77, 0, 0, 0)], "madera", (57, 84), vibrato=14, legato=True, sala=0.32)
_def("calliope", [(0, 82, 0, 0, 0), (0, 72, -8, 0, 12)], "lead", (55, 91), sala=0.16)
_def("orquesta tutti", [(0, 48, 0, 0, 0), (0, 61, -3, 0, 0), (0, 60, -5, 4, 0)], "cuerda", (36, 86), sala=0.34)
_def("golpe de orquesta", [(0, 55, 0, 0, 0)], "efecto", (40, 76), sala=0.3)
_def("timbales orquesta", [(0, 47, 0, 0, 0)], "timbal", (38, 57))
_def("sitar", [(0, 104, 0, 0, 0)], "guitarra", (48, 84), sala=0.2)
_def("trompeta con sordina", [(0, 59, 0, 0, 0)], "metal", (55, 84), vibrato=10, sala=0.22)
_def("coro espacial", [(0, 91, 0, 0, 0)], "pad", (45, 79), sala=0.4)
_def("pad tibio", [(0, 89, 0, 0, 0)], "pad", (43, 79))
_def("pad halo", [(0, 94, 0, 0, 0)], "pad", (45, 79), sala=0.4)

_FAM_SINTE = {"bajo": "bajo", "reese": "bajo", "wobble": "bajo", "808": "bajo", "log": "bajo", "pad": "pad", "cuerdas": "pad", "dron": "pad",
              "voz": "pad", "organo": "organo", "piano": "tecla", "cristal": "tecla", "acorde": "tecla", "stab": "tecla", "supersierra": "tecla"}
for _n in SINTES:
    _f = next((v for k, v in _FAM_SINTE.items() if _n.startswith(k)), "lead")
    _lo, _hi = {"bajo": (24, 55), "pad": (40, 82), "tecla": (43, 86)}.get(_f, (45, 92))
    INSTRUMENTOS[_n] = {"sinte": _n, "capas": [], "familia": _f, "rango": (_lo, _hi)}
INSTRUMENTOS["808"]["drive"] = INSTRUMENTOS["808 larga"]["drive"] = 0.4
for _n in ("pluck", "pluck trance", "arpegio sinte", "cristal fm"):
    INSTRUMENTOS[_n]["retardo"] = 0.2

ALIAS = {"bajo": "bajo electrico", "guitarra": "guitarra folk", "guitarra electrica": "guitarra limpia", "guitarra distorsionada": "guitarra punk",
         "teclado": "rhodes", "sintetizador": "lead analogo", "sinte": "lead analogo", "cuerda": "cuerdas", "orquesta": "orquesta tutti",
         "contrabajo acustico": "contrabajo", "bass": "bajo electrico", "strings": "cuerdas", "brass": "metales", "pad": "pad calido",
         "arpegiador": "arpegio sinte", "organo": "organo gospel", "saxofon": "sax alto", "sax": "sax alto", "saxo": "sax alto",
         "trompeta": "trompeta solista", "violonchelo": "chelo", "cello": "chelo", "flauta traversa": "flauta", "voces": "coro",
         "campanas": "campanas tubulares", "xilofono": "xilofono", "guitarra espanola": "guitarra flamenca", "guitarra clasica": "guitarra nylon",
         "mandolin": "mandolina", "drone": "dron", "sub": "bajo sub", "reese bass": "reese", "vibraphone": "vibrafono", "harp": "arpa",
         "cuatro": "ukulele", "jarana": "vihuela", "quinta huapanguera": "guitarra huapanguera", "bajoquinto": "bajo sexto", "bajo quinto": "bajo sexto",
         "theremín": "theremin", "silbido": "silbido sinte", "piano electrico": "rhodes", "lead": "lead analogo", "trombon": "trombon"}


def normal(s) -> str:
    s = unicodedata.normalize("NFD", str(s).lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


_NORM = {normal(k): k for k in INSTRUMENTOS}
_ALIAS_N = {normal(k): v for k, v in ALIAS.items()}


def buscar(nombre, defecto: str | None = "piano") -> str | None:
    """Nombre del catálogo más parecido (acentos, plurales y sinónimos). None/defecto si no se parece a nada."""
    n = normal(nombre)
    if not n:
        return defecto
    for c in (n, n[:-1] if n.endswith("s") else n + "s", n[:-2] if n.endswith("es") else n):
        if c in _NORM:
            return _NORM[c]
        if c in _ALIAS_N:
            return _ALIAS_N[c]
    m = difflib.get_close_matches(n, list(_NORM) + list(_ALIAS_N), 1, 0.78)
    if m:
        return _NORM.get(m[0]) or _ALIAS_N[m[0]]
    pal = set(n.split())
    cand = [(len(pal & set(k.split())), -len(k), k) for k in list(_NORM) + list(_ALIAS_N)]
    mejor = max(cand)
    if mejor[0] >= 1 and mejor[0] >= len(pal) / 2:
        return _NORM.get(mejor[2]) or _ALIAS_N[mejor[2]]
    return defecto


def ficha(nombre: str) -> dict:
    """Parámetros completos del instrumento (familia + lo propio)."""
    i = INSTRUMENTOS[nombre]
    hp, lp, sala, ret, vfc, hum, ancho = FAMILIAS[i["familia"]]
    return {"nombre": nombre, "hp": hp, "lp": lp, "sala": sala, "retardo": ret, "vfc": vfc, "humano": hum, "ancho": ancho, "eq": [],
            "drive": 0.0, "amp": 0.0, "vibrato": 0, "legato": False, "doble": False, "ahogo": 0.0, "ataque": 0.0, "suelta": 0.0,
            "tremolo": 0.0, "coro": 0.0, "flotar": 0, "seccion": 1, "sinte": None, **i}


# ====================================================================== baterías
# pieza → capas: ("sf", programa_kit, nota, dB) o ("syn", nombre, dB); pan por pieza
_PAN = {"charles": 0.28, "charles_abierto": 0.28, "charles_pie": 0.28, "ride": -0.32, "campana_ride": -0.32, "platillo": -0.22, "platillo2": 0.3,
        "splash": 0.2, "china": 0.4, "tom1": 0.22, "tom2": 0.0, "tom3": -0.28, "conga": 0.24, "conga_muda": 0.24, "conga_grave": 0.3,
        "bongo": -0.26, "bongo_grave": -0.34, "timbal": -0.18, "timbal_grave": -0.28, "cascara": -0.22, "cencerro": -0.1, "claves": 0.36,
        "guiro": 0.34, "guiro_largo": 0.34, "guira": 0.3, "guira_larga": 0.3, "guacharaca": 0.32, "guacharaca_larga": 0.32, "maracas": -0.4,
        "cabasa": -0.4, "shaker": -0.36, "pandereta": 0.4, "agogo": 0.4, "agogo_grave": 0.34, "triangulo": -0.42, "triangulo_mudo": -0.42,
        "palmas": 0.04, "chasquido": 0.1, "palma_flamenca": -0.2, "palma_sorda": 0.24, "tamborim": -0.3, "pandeiro": 0.28, "cuica": 0.4,
        "surdo": 0.0, "taiko_agudo": 0.3, "cascabeles": 0.3, "woodblock": 0.26, "woodblock_grave": 0.2, "castanuelas": -0.28, "tambora": -0.06,
        "tambora_palo": -0.12, "tambora_aguda": 0.06, "cajon_agudo": 0.06, "temple": -0.2, "silbato": 0.3, "vibraslap": 0.3}
_ENVIO = {"bombo": 0.02, "tarola": 0.2, "aro": 0.16, "palmas": 0.2, "tom1": 0.2, "tom2": 0.2, "tom3": 0.2, "platillo": 0.14, "taiko": 0.3,
          "taiko_agudo": 0.3, "bombo_orq": 0.3, "platillos_orq": 0.3, "conga": 0.12, "timbal": 0.16, "chasquido": 0.2}
_NOTAS = {"bombo": 36, "bombo2": 35, "aro": 37, "tarola": 38, "palmas": 39, "tarola2": 40, "tom3": 43, "charles": 42, "charles_pie": 44,
          "charles_abierto": 46, "tom2": 47, "tom1": 50, "platillo": 49, "ride": 51, "china": 52, "campana_ride": 53, "pandereta": 54,
          "splash": 55, "cencerro": 56, "platillo2": 57, "vibraslap": 58, "bongo": 60, "bongo_grave": 61, "conga_muda": 62, "conga": 63,
          "conga_grave": 64, "timbal": 65, "timbal_grave": 66, "agogo": 67, "agogo_grave": 68, "cabasa": 69, "maracas": 70, "silbato": 71,
          "guiro": 73, "guiro_largo": 74, "claves": 75, "woodblock": 76, "woodblock_grave": 77, "cuica": 79, "triangulo_mudo": 80,
          "triangulo": 81, "shaker": 82, "cascabeles": 83, "castanuelas": 85, "surdo_sf": 87, "cascara": 37, "chasquido": 26}
_COMUN = {k: [("sf", 0, n, 0.0)] for k, n in _NOTAS.items()}
_COMUN.update({
    "guira": [("syn", "guira", 0)], "guira_larga": [("syn", "guira_larga", 0)], "guacharaca": [("syn", "guacharaca", 0)],
    "guacharaca_larga": [("syn", "guacharaca_larga", 0)], "tambora": [("syn", "tambora", 0), ("sf", 0, 64, -8)],
    "tambora_palo": [("syn", "tambora_palo", 0), ("sf", 0, 37, -6)], "tambora_aguda": [("syn", "tambora_aguda", 0), ("sf", 0, 62, -6)],
    "cajon": [("syn", "cajon", 0), ("sf", 0, 64, -10)], "cajon_agudo": [("syn", "cajon_agudo", 0), ("sf", 0, 37, -12)],
    "surdo": [("syn", "surdo", 0), ("sf", 48, 36, -8)], "surdo_mudo": [("syn", "surdo_mudo", 0)], "tamborim": [("syn", "tamborim", 0), ("sf", 0, 60, -8)],
    "pandeiro": [("syn", "pandeiro", 0), ("sf", 0, 54, -6)], "palma_flamenca": [("syn", "palma_flamenca", 0), ("syn", "palma_flamenca", -4)],
    "palma_sorda": [("syn", "palma_sorda", 0), ("syn", "palma_sorda", -4)], "chasquido": [("syn", "chasquido_dedos", 0)],
    "taiko": [("syn", "taiko_sinte", 0), ("sfm", 0, 116, 48, -4)], "taiko_agudo": [("syn", "taiko_agudo_sinte", 0), ("sfm", 0, 116, 60, -5)],
    "bombo_orq": [("sfm", 8, 116, 48, 0), ("syn", "impacto", -10)], "platillos_orq": [("sf", 48, 59, 0), ("sf", 0, 49, -5)],
    "cascara": [("sf", 0, 37, 0), ("sf", 0, 65, -14)], "guiro": [("sf", 0, 73, 0)], "temple": [("sfm", 1, 115, 60, 0)],
    "shaker": [("sf", 0, 82, 0), ("syn", "shaker_sinte", -6)], "boom": [("syn", "impacto", 0)], "reves": [("syn", "reves", 0)],
    "castanuelas": [("sfm", 8, 115, 60, 0)], "tamborazo": [("syn", "tamborazo", 0), ("sf", 59, 49, -4)],
    "platillo_banda": [("sf", 58, 79, 0), ("sf", 0, 57, -6)], "tarola_banda": [("sf", 56, 50, 0), ("sf", 0, 40, -3)],
    "cencerro_808": [("syn", "cencerro_808", 0)], "aro_electro": [("syn", "aro_sinte", 0)],
})


def _kit(prog: int, **cambios) -> dict:
    k = dict(_COMUN)
    for p in ("bombo", "bombo2", "aro", "tarola", "tarola2", "tom1", "tom2", "tom3", "charles", "charles_pie", "charles_abierto", "platillo",
              "ride", "china", "campana_ride", "splash", "platillo2"):
        k[p] = [("sf", prog, _NOTAS[p], 0.0)]
    k.update(cambios)
    return k


_ELECTRO = dict(bombo=[("syn", "bombo_electro", 0)], tarola=[("syn", "tarola_electro", 0), ("syn", "palmas_sinte", -7)], palmas=[("syn", "palmas_sinte", 0), ("sf", 0, 39, -8)],
                charles=[("syn", "charles_sinte", 3)], charles_abierto=[("syn", "charles_ab_sinte", 4), ("sf", 24, 46, -6)], platillo=[("syn", "platillo_sinte", 0), ("sf", 0, 49, -6)],
                shaker=[("syn", "shaker_sinte", 0)], aro=[("syn", "aro_sinte", 0)])
KITS = {
    "acustico": _kit(0, bombo=[("sf", 0, 36, 0), ("syn", "bombo_sub", -10)], tarola=[("sf", 0, 38, 0), ("sf", 8, 40, -8)]),
    "pop": _kit(8, bombo=[("sf", 8, 36, 0), ("syn", "bombo_pop", -5)], tarola=[("sf", 8, 38, 0), ("syn", "palmas_sinte", -14)]),
    "indie": _kit(11, bombo=[("sf", 11, 36, 0), ("syn", "bombo_sub", -9)], tarola=[("sf", 11, 38, 0)]),
    "rock": _kit(16, bombo=[("sf", 16, 36, 0), ("syn", "bombo_clic", -12), ("syn", "bombo_sub", -8)], tarola=[("sf", 16, 38, 0), ("sf", 0, 40, -6)]),
    "metal": _kit(17, bombo=[("sf", 17, 36, 0), ("syn", "bombo_clic", -5), ("syn", "bombo_sub", -9)], tarola=[("sf", 16, 38, 0), ("syn", "tarola_grande", -6)]),
    "funk": _kit(0, bombo=[("sf", 2, 36, 0), ("syn", "bombo_sub", -10)], tarola=[("sf", 2, 38, 0), ("sf", 0, 40, -5)]),
    "jazz": _kit(32, bombo=[("sf", 32, 36, -3)]),
    "escobillas": _kit(40),
    "disco": _kit(0, bombo=[("sf", 0, 36, 0), ("syn", "bombo_pop", -4)], tarola=[("sf", 0, 38, 0), ("syn", "palmas_sinte", -9)]),
    "808": _kit(25, bombo=[("syn", "bombo_808", 0)], tarola=[("syn", "tarola_808", 0), ("sf", 25, 38, -6)], palmas=[("syn", "palmas_808", 0)],
                charles=[("syn", "charles_808", 6)], charles_abierto=[("syn", "charles_ab_808", 4)], cencerro=[("syn", "cencerro_808", 0)], platillo=[("syn", "platillo_sinte", 0)]),
    "trap": _kit(25, bombo=[("syn", "bombo_808", 0), ("syn", "bombo_clic", -9)], tarola=[("syn", "tarola_808", 0), ("syn", "palmas_808", -3)], palmas=[("syn", "palmas_808", 0)],
                 charles=[("syn", "charles_808", 6)], charles_abierto=[("syn", "charles_ab_808", 4)], platillo=[("syn", "platillo_sinte", 0)], aro=[("syn", "aro_sinte", 0)]),
    "reggaeton": _kit(25, bombo=[("syn", "bombo_electro", 0), ("syn", "bombo_sub", -4)], tarola=[("syn", "tarola_dembow", 0), ("sf", 25, 40, -8)], palmas=[("syn", "palmas_808", 0)],
                      charles=[("syn", "charles_808", 6)], charles_abierto=[("syn", "charles_ab_808", 4)], platillo=[("syn", "platillo_sinte", 0)], aro=[("syn", "aro_sinte", 0)]),
    "electro": _kit(24, **_ELECTRO),
    "house": _kit(24, **{**_ELECTRO, "bombo": [("syn", "bombo_tecno", -1), ("syn", "bombo_clic", -16)], "tarola": [("syn", "palmas_sinte", 0), ("syn", "tarola_electro", -8)]}),
    "techno": _kit(24, **{**_ELECTRO, "bombo": [("syn", "bombo_tecno", 0)], "tarola": [("syn", "palmas_sinte", 0)]}),
    "dnb": _kit(24, **{**_ELECTRO, "bombo": [("syn", "bombo_dnb", 0), ("syn", "bombo_sub", -6)], "tarola": [("syn", "tarola_dnb", 0), ("sf", 2, 38, -5)],
                       "charles": [("sf", 2, 42, 0)], "charles_abierto": [("sf", 2, 46, 0)], "ride": [("sf", 2, 51, 0)]}),
    "dubstep": _kit(24, **{**_ELECTRO, "bombo": [("syn", "bombo_dnb", 0), ("syn", "bombo_sub", -2)], "tarola": [("syn", "tarola_dnb", 0), ("syn", "tarola_grande", -2)]}),
    "80s": _kit(24, **{**_ELECTRO, "bombo": [("syn", "bombo_pop", 0)], "tarola": [("syn", "tarola_80", 0)], "tom1": [("syn", "tom_80_agudo", 0)], "tom2": [("syn", "tom_80", 0)], "tom3": [("syn", "tom_80", 0)]}),
    "lofi": _kit(8, bombo=[("syn", "bombo_lofi", 0)], tarola=[("syn", "tarola_lofi", 0), ("sf", 0, 37, -9)], charles=[("syn", "charles_lofi", 0)], charles_abierto=[("sf", 8, 46, -4)]),
    "boombap": _kit(8, bombo=[("sf", 8, 36, 0), ("syn", "bombo_lofi", -2)], tarola=[("sf", 2, 38, 0), ("syn", "tarola_lofi", -3)], charles=[("sf", 8, 42, 0)]),
    "tropical": _kit(0, bombo=[("sf", 0, 36, 0), ("syn", "bombo_sub", -8)], tarola=[("sf", 0, 40, 0)]),
    "banda": _kit(0, bombo=[("syn", "tamborazo", 0), ("sf", 59, 49, -3)], tarola=[("sf", 56, 50, 0), ("sf", 0, 40, -3)], platillo=[("sf", 58, 79, 0), ("sf", 0, 57, -6)]),
    "norteno": _kit(0, bombo=[("sf", 0, 36, 0), ("syn", "bombo_sub", -9)], tarola=[("sf", 0, 40, 0), ("sf", 16, 38, -8)]),
    "orquesta": _kit(48, bombo=[("sfm", 8, 116, 48, 0)], tarola=[("sf", 48, 38, 0)], platillo=[("sf", 48, 59, 0), ("sf", 0, 49, -4)], ride=[("sf", 0, 51, 0)]),
    "epico": _kit(48, bombo=[("syn", "bombo_trailer", 0), ("sfm", 8, 116, 45, -2)], tarola=[("sf", 48, 38, 0), ("syn", "tarola_grande", -6)],
                  platillo=[("sf", 48, 59, 0), ("syn", "platillo_oscuro", -2)], tom2=[("syn", "taiko_agudo_sinte", 0), ("sfm", 0, 116, 60, -5)]),
    "chip": _kit(24, bombo=[("syn", "chip_bombo", 0)], tarola=[("syn", "chip_tarola", 0)], charles=[("syn", "chip_charles", 0)], charles_abierto=[("syn", "chip_charles", 2)],
                 platillo=[("syn", "chip_tarola", 3)], tom1=[("syn", "chip_bombo", 0)], tom2=[("syn", "chip_bombo", 0)], tom3=[("syn", "chip_bombo", 0)]),
    "pelea": _kit(16, bombo=[("syn", "bombo_juego", 0), ("sf", 16, 36, -3)], tarola=[("sf", 16, 38, 0), ("syn", "tarola_sinte", -2)]),
    "amapiano": _kit(24, **{**_ELECTRO, "bombo": [("syn", "bombo_suave", 0)], "tarola": [("syn", "aro_sinte", 0), ("sf", 0, 37, -5)]}),
    "afro": _kit(0, bombo=[("syn", "bombo_pop", 0)], tarola=[("sf", 0, 37, 0), ("syn", "aro_sinte", -4)], charles=[("syn", "charles_sinte", -2)]),
}
ALIAS_KIT = {"estandar": "acustico", "standard": "acustico", "bateria": "acustico", "hip hop": "boombap", "electronica": "electro", "electronico": "electro",
             "caja de ritmos": "808", "techno duro": "techno", "orquestal": "orquesta", "sinfonico": "orquesta", "latina": "tropical", "cumbia": "tropical",
             "salsa": "tropical", "drum and bass": "dnb", "ochentas": "80s", "synthwave": "80s", "dembow": "reggaeton", "brush": "escobillas"}


def buscar_kit(nombre, defecto="acustico") -> str:
    n = normal(nombre)
    if n in KITS:
        return n
    if n in ALIAS_KIT:
        return ALIAS_KIT[n]
    m = difflib.get_close_matches(n, list(KITS) + list(ALIAS_KIT), 1, 0.75)
    return ALIAS_KIT.get(m[0], m[0]) if m else defecto


PIEZAS = sorted(set(_COMUN) | {p for k in KITS.values() for p in k})
ALIAS_PIEZA = {"kick": "bombo", "snare": "tarola", "caja": "tarola", "redoblante": "tarola", "hihat": "charles", "hi hat": "charles", "hat": "charles",
               "contratiempo": "charles", "hihat abierto": "charles_abierto", "open hat": "charles_abierto", "crash": "platillo", "clap": "palmas",
               "palma": "palmas", "rim": "aro", "rimshot": "aro", "tom": "tom2", "cowbell": "cencerro", "campana": "cencerro", "congas": "conga",
               "bongos": "bongo", "timbales": "timbal", "maraca": "maracas", "tambourine": "pandereta", "pandero": "pandereta", "snap": "chasquido",
               "chasquidos": "chasquido", "taikos": "taiko", "platillos": "platillo", "clave": "claves", "shakers": "shaker", "triangle": "triangulo",
               "cajón": "cajon", "güira": "guira", "güiro": "guiro"}
_AP = {normal(k): v for k, v in ALIAS_PIEZA.items()}
_PN = {normal(k): k for k in PIEZAS}


def buscar_pieza(nombre) -> str | None:
    n = normal(nombre)
    if n in _PN:
        return _PN[n]
    if n in _AP:
        return _AP[n]
    m = difflib.get_close_matches(n, list(_PN) + list(_AP), 1, 0.8)
    return (_PN.get(m[0]) or _AP.get(m[0])) if m else None


def pan_pieza(p: str) -> float:
    return _PAN.get(p, 0.0)


def envio_pieza(p: str) -> float:
    return _ENVIO.get(p, 0.08)
