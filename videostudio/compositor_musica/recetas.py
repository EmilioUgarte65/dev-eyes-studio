# -*- coding: utf-8 -*-
"""Recetas por género: tempo, compás, armonía, batería, instrumentos con su patrón idiomático, celdas de melodía, golpes, final y mezcla.

Una pista se escribe «papel|instrumento|patrón|opciones». Papeles: bajo, acordes, arpegio, colchon, contra, riff, melodia, adorno.
Opciones: e=min-max (energía en que suena), oct, vol (dB), pan, arm (terceras|sextas|octavas|bloque), n (voces), dur (largo 0.1-1.2),
centro (nota media), tras (traste de guitarra), doblar (id de instrumento que dobla la melodía con mucha energía), vel.
"""
from __future__ import annotations

import copy

CELDAS = {
    "cumbia": ["-.5 .5 .5 .5 1 1", ".5 .5 -.5 .5 .5 .5 1", "-.5 .5 1 -.5 .5 1", ".5 .5 .5 .5 .75 .25 1"],
    "sonidera": ["1 .5 .5 1 -1", "-.5 .5 .5 .5 1.5 -.5", ".75 .25 .5 .5 1 -1", ".5 .5 .5 .5 1 1"],
    "polka": [".5 .25 .25 .5 .5 .5 .5 1", ".5 .5 .5 .5 .25 .25 .25 .25 1", "-.5 .5 .5 .5 1 1", ".5 .25 .25 .5 .25 .25 .5 .5 1"],
    "vals": ["1 1 1", "2 1", "1.5 .5 1", "1 .5 .5 1", "3", ".5 .5 1 1"],
    "ranchera": ["2 1", "1.5 .5 1", "1 1 1", "3", "1 .5 .5 1"],
    "banda": [".5 .5 .25 .25 .5 1 1", "1 .5 .5 .5 .5 1", ".25 .25 .25 .25 .5 .5 1 1", "1.5 .5 1 -1"],
    "tumbado": [".5 .5 .25 .25 .25 .25 1", ".25 .25 .25 .25 .5 .5 1", "1 .5 .25 .25 1", "-.5 .25 .25 .5 .5 1"],
    "tumbado4": [".25 .25 .25 .25 .5 .5 .5 .5 1", "-.5 .25 .25 .5 .5 1 1", "1 .5 .25 .25 .25 .25 .5 1"],
    "huapango": [".5 .5 .5 .5 .5 .5", "1 .5 1 .5", ".5 1 .5 .5 .5", "1.5 .5 .5 .5", "1 .5 .5 .5 .5"],
    "bolero": ["1 .333 .333 .334 1 1", "1.5 .5 1 -1", "-.5 .5 .5 .5 1 1", ".333 .333 .334 1 2"],
    "salsa": ["-.25 .25 .5 .25 .5 .25 .5 .5 -1", ".5 .25 .5 .25 .5 -.5 .5 .25 .25 -.5", "-.5 .25 .25 .5 .5 1 -1"],
    "merengue": [".25 .25 .5 .25 .25 .5 .25 .25 .25 .25 1", ".5 .25 .25 .5 .5 .5 .25 .25 1", "-.25 .25 .25 .25 .5 .5 1 1"],
    "bachata": [".5 .5 .25 .25 .5 .5 .5 1", "-.5 .25 .25 .5 .5 .5 .5 1", ".5 .5 .5 .5 1 -.5 .5", ".25 .25 .25 .25 .5 .5 1 1"],
    "urbano": ["-.5 .5 .5 .25 .25 .5 .5 1", ".75 .75 .5 .75 .75 .5", ".5 .5 .5 .5 1 -1", "-.25 .25 .5 .5 .5 1 -1"],
    "trap": ["1.5 .5 1 -1", "-.5 .5 .333 .333 .334 1 -1", ".75 .75 .5 1 -1", "1 .5 .5 2"],
    "lofi": ["-.5 .5 .333 .333 .334 1 -1", "1 -.5 .5 1 -1", ".667 .333 .667 .333 1 -1", "-1 .5 .5 1.5 -.5"],
    "pop": [".5 .5 .5 .5 1 1", "-.5 .5 .5 .5 .75 .25 1", "1 .5 .5 1 -1", ".75 .75 .5 1 1"],
    "rock": ["1 .5 .5 1 1", "1.5 .5 1 1", "-.5 .5 .5 .5 1.5 .5", ".5 .5 .5 .5 2"],
    "metal": [".25 .25 .5 .25 .25 .5 1 1", "1 1 .5 .5 1", ".25 .25 .25 .25 .25 .25 .25 .25 2"],
    "funk": ["-.25 .25 .5 .25 .25 .5 -.5 .5 1", ".25 .25 -.25 .25 .5 .5 -1 1", "-.5 .25 .25 .5 .25 .25 -1 1"],
    "disco": ["-.5 .5 .5 .5 1 1", ".5 .25 .25 .5 .5 1 -1", "1 .5 .5 .5 .5 1", "-.5 .5 1 -.5 .5 1"],
    "house": ["-.5 .5 -.25 .25 .5 .5 -.5 1", ".75 .75 .5 -1 1", "-.5 .5 .5 .5 -1 1"],
    "trance": [".25 .25 .25 .25 .5 .25 .25 .5 .5 1", ".75 .75 .5 .75 .75 .5", "1.5 .5 1.5 .5"],
    "electro": [".5 .25 .25 .5 .5 .25 .25 .5 1", ".75 .75 .5 1 1", "-.5 .25 .25 .5 .5 1 1"],
    "synthwave": ["1.5 .5 1 1", "1 .5 .5 2", "3 .5 .5", ".75 .75 .5 2"],
    "swing": [".667 .333 .667 .333 1 -1", "-.667 .333 .667 .333 .667 .333 1", "1 -.667 .333 .667 .333 1", "-1 .667 .333 1 -.667 .333"],
    "bossa": ["-.5 .5 .5 .5 1 1", "1.5 .5 -.5 .5 1", ".5 1 .5 1 -1", "-.5 1 .5 .5 1.5"],
    "samba": [".25 .5 .25 .5 .5 .25 .5 .25 1", "-.25 .25 .5 .25 .5 .25 1 1", ".5 .25 .25 .5 .5 1 1"],
    "blues": ["-.667 .333 .667 .333 1 -1", ".667 .333 1 .667 .333 1", "-1 .667 .333 1.667 -.333", ".333 .333 .334 1 2"],
    "reggae": ["-.5 .5 .5 .5 1 -1", "1 .5 .5 -1 1", "-1 .5 .5 1 1", ".5 .5 1 -2"],
    "ska": [".5 .5 -.5 .5 1 -1", "1 .5 .5 .5 .5 1", "-.5 .5 .5 .5 1 1"],
    "afro": ["-.25 .25 .5 .5 .25 .25 .5 .5 1", ".75 .75 .5 -.5 .5 1", ".5 .25 .5 .25 .5 -1 1"],
    "country": [".5 .25 .25 .5 .5 1 1", "1 .5 .5 1 1", ".5 .5 .5 .25 .25 1 1"],
    "flamenco": [".25 .25 .25 .25 .5 .5 1 1", ".333 .333 .334 1 .5 .5 1", "-.5 .5 .25 .25 .5 2", ".5 .5 .25 .25 .25 .25 1 1"],
    "buleria": [".5 .5 .25 .25 .5 1", ".25 .25 .25 .25 .5 .5 1", "-.5 .5 1 1"],
    "tango": ["-.5 .5 .25 .25 .5 1 1", "1.5 .5 1 1", ".5 .5 .5 .5 1 -1", "-.25 .25 .25 .25 1 1 1"],
    "epica": ["2 1 1", "3 1", "1.5 .5 2", "1 1 2", "4"],
    "epica3": ["2 1", "1.5 .5 1", "3", "1 1 1"],
    "lenta": ["2 2", "3 1", "1 1 2", "1.5 .5 2", "4"],
    "emotiva": ["1 1 1.5 .5", "1.5 .5 2", "-.5 .5 .5 .5 2", "2 1 1", "1 .5 .5 2"],
    "comedia": [".5 -.5 .5 -.5 .25 .25 .5 1", "-.5 .25 .25 .5 .5 .5 -.5 1", ".25 .25 .25 .25 .5 -.5 1 -1", ".5 .5 -.5 .5 1 -1"],
    "clasica": ["1 .5 .5 1 1", ".5 .5 .5 .5 1 1", "1.5 .5 1 1", ".25 .25 .25 .25 1 .5 .5 1"],
    "infantil": ["1 1 .5 .5 1", ".5 .5 .5 .5 1 1", "1 .5 .5 1 -1", "1 1 2"],
    "circo": [".25 .25 .25 .25 .5 .5 1 1", ".5 .25 .25 .5 .25 .25 .5 .5 1", ".5 .5 .25 .25 .25 .25 1 1"],
    "chip": [".5 .25 .25 .5 .5 .25 .25 .5 1", ".25 .25 .25 .25 .5 .5 .5 .5 1", ".75 .75 .5 1 1"],
    "western": ["1.5 .5 2", "-.5 .5 .25 .25 .5 2", "1 1 2", "2 .5 .5 1"],
    "noticias": [".5 .25 .25 1 .5 .5 1", "1 .5 .5 2", ".75 .25 1 2"],
    "deportiva": [".5 .5 .5 .5 1 1", "1 .5 .5 .75 .25 1", ".75 .25 .5 .5 2"],
    "sensual": ["-.5 .5 .333 .333 .334 1.5 -.5", "1.5 .5 -1 1", "-1 .5 .5 2"],
    "misterio": ["1 -.5 .5 2", "2 -1 1", "-1 .5 .5 2", ".5 .5 3"],
    "ambient": ["4", "3 -1", "2 2", "-2 2"],
    "villancico": ["1 .5 .5 1 1", ".5 .5 1 .5 .5 1", "1 1 2", "1.5 .5 1 1"],
}

# balance objetivo por perfil: dB por banda (32-64, 64-128, 128-250, 250-500, 500-1k, 1-2k, 2-4k, 4-8k, 8-14k, 14-20k Hz) respecto a 500-1000 Hz
PERFILES = {
    "pop": (9, 9, 5, 2, 0, -3, -4, -5, -9, -17), "tropical": (6, 9, 5, 3, 0, -2, -3, -5, -10, -18), "regional": (1, 8, 5, 3, 0, -2, -3, -7, -12, -20),
    "urbano": (13, 10, 4, 1, 0, -4, -5, -6, -10, -18), "electro": (13, 9, 3, 1, 0, -3, -3, -5, -8, -16), "rock": (7, 9, 6, 3, 0, -1, -3, -5, -10, -18),
    "jazz": (2, 8, 6, 3, 0, -5, -7, -9, -14, -22), "acustico": (-1, 7, 7, 4, 0, -4, -6, -9, -15, -23), "orquesta": (2, 6, 6, 4, 0, -4, -8, -11, -17, -25),
    "epico": (11, 11, 6, 3, 0, -4, -6, -8, -13, -21), "piano": (-2, 5, 7, 5, 0, -6, -11, -16, -24, -32), "ambient": (6, 8, 7, 4, 0, -6, -10, -14, -20, -28),
    "lofi": (9, 9, 6, 3, 0, -5, -9, -14, -22, -30), "chip": (3, 6, 4, 2, 0, -1, -3, -6, -9, -17), "comedia": (-1, 6, 6, 4, 0, -3, -6, -9, -14, -22),
    "dub": (10, 11, 5, 2, 0, -5, -7, -9, -13, -21),
}

GENEROS: dict = {}


def _g(clave, nombre, desc, alias="", **k):
    k.setdefault("compas", "4/4")
    k.setdefault("swing", 0.0)
    k.setdefault("humano", 0.5)
    k.setdefault("bombeo", 0.0)
    k.setdefault("variantes", [])
    k.setdefault("golpe", "banda")
    k.setdefault("relleno", "pop")
    k.setdefault("remate", "")
    k.setdefault("espacio", "sala")
    k.setdefault("forma", "A A' B A'")
    k.setdefault("celdas", "pop")
    k.setdefault("cadencia", False)
    k.setdefault("kit", "acustico")
    k.setdefault("bat", "nada")
    k.setdefault("silencio", 0.5)
    k.setdefault("saltos", 0.35)
    GENEROS[clave] = {"clave": clave, "nombre": nombre, "desc": desc, "alias": [a.strip() for a in alias.split(",") if a.strip()], **k}


# ====================================================================== MÉXICO Y CUMBIA
_g("cumbia", "Cumbia", "Cumbia tropical con acordeón, congas, güiro y bajo bailador", "cumbia tropical, cumbia colombiana, tropical, vallenato, taqueria, taquería, fonda, antojitos, sabor, guapachosa, cumbia mexicana",
   bpm=(88, 98, 108), tono="Am", esc="menor_armonica", acordes=["Am | Am | E7 | Am", "Dm | Am | E7 | Am"], kit="tropical", bat="cumbia", perfil="tropical", golpe="tropical",
   relleno="tropical", remate="x.x. X...", celdas="cumbia", cadencia=True,
   pistas=["bajo|bajo cumbia|cumbia 2", "acordes|piano de salsa|cumbia|e=.3-1 vol=-2", "acordes|guitarra limpia|contratiempo|e=.5-1 vol=-4 pan=-.5 dur=.5", "contra|metales salsa|metales salsa|e=.75-1 vol=-2",
           "melodia|acordeon vallenato|cumbia|arm=terceras doblar=metales_salsa"],
   variantes=[{"pistas": ["bajo|bajo cumbia|cumbia", "acordes|acordeon|cumbia acordeon|e=.3-1 vol=-3", "acordes|guitarra nylon|contratiempo|e=.45-1 vol=-3 pan=.4 dur=.5", "contra|trombones|metales salsa|e=.75-1",
                          "melodia|clarinete|cumbia|arm=terceras doblar=clarinetes_banda"], "acordes": ["Dm | Gm | A7 | Dm", "Dm | C | Bb | A7"], "tono": "Dm"},
              {"pistas": ["bajo|bajo cumbia|cumbia 2", "acordes|piano de salsa|montuno|e=.4-1 vol=-3", "contra|metales salsa|metales salsa|e=.7-1", "melodia|trompetas|cumbia|arm=terceras"], "acordes": ["C | F | G7 | C", "C | Am | Dm G7 | C"], "tono": "C", "esc": "mayor"}])
_g("cumbia_sonidera", "Cumbia sonidera", "Cumbia lenta de sonidero con sinte y órgano, güiro al frente y eco", "sonidera, sonidero, cumbia rebajada, cumbia de barrio, tianguis",
   bpm=(78, 86, 94), tono="Am", esc="menor", acordes=["Am | Dm | E7 | Am", "Am | G | F | E7"], kit="tropical", bat="cumbia sonidera", perfil="tropical", golpe="tropical", relleno="tropical", remate="x..x X...",
   celdas="sonidera", cadencia=True, espacio="placa",
   pistas=["bajo|bajo cumbia|sonidera", "acordes|organo cumbia|sonidera|vol=-2 dur=.5", "acordes|guitarra limpia|cumbia guitarra|e=.5-1 vol=-6 pan=-.45", "colchon|cuerdas sinte|redondas|e=.6-1 vol=-9",
           "melodia|sinte cumbia|sonidera|doblar=acordeon"],
   variantes=[{"pistas": ["bajo|bajo cumbia|sonidera", "acordes|acordeon|sonidera|vol=-2 dur=.45", "acordes|organo cumbia|redondas|e=.5-1 vol=-10", "melodia|keytar|sonidera|arm=terceras"], "acordes": ["Dm | Bb | C | Dm", "Dm | Gm | A7 | Dm"], "tono": "Dm"}])
_g("cumbia_villera", "Cumbia villera", "Cumbia argentina con keytar, octapad y bajo marcado", "villera, cumbia argentina, cumbia pop",
   bpm=(88, 96, 104), tono="Em", esc="menor", acordes=["Em | C | D | Em", "Em | G | D | B7"], kit="reggaeton", bat="cumbia villera", perfil="tropical", golpe="tropical", relleno="tropical", remate="x.x. X...", celdas="sonidera", cadencia=True,
   pistas=["bajo|bajo funk sinte|villera|vol=1", "acordes|organo cumbia|contratiempo|dur=.4", "acordes|piano de salsa|cumbia|e=.6-1 vol=-5", "melodia|keytar|sonidera"],
   variantes=[{"pistas": ["bajo|bajo cumbia|cumbia", "acordes|guitarra skank|contratiempo|dur=.4 pan=-.4", "acordes|organo cumbia|sonidera|vol=-4", "melodia|acordeon|cumbia"], "acordes": ["Am | F | G | Am", "Am | F | C | E7"], "tono": "Am"}])
_g("norteno", "Norteño", "Polka norteña de acordeón y bajo sexto", "norteña, norteno, polka, polka norteña, carne asada, rancho, cantina, ranchero norteño, tex mex, conjunto",
   bpm=(104, 114, 124), tono="G", esc="mayor", acordes=["G | G | D7 | G", "G | C | D7 | G", "G G7 | C | D7 | G"], kit="norteno", bat="norteno polka", perfil="regional", golpe="norteno", relleno="norteno", remate="x.x. X...", celdas="polka", cadencia=True,
   espacio="cuarto", pistas=["bajo|bajo electrico|norteno bajeo", "acordes|bajo sexto|bajo sexto polka|vol=0 pan=.25", "melodia|acordeon norteno|polka|arm=terceras"],
   variantes=[{"pistas": ["bajo|tololoche|polka", "acordes|bajo sexto|polka|pan=.25", "contra|sax banda|metales disco|e=.7-1 vol=-3", "melodia|acordeon norteno|polka|arm=sextas doblar=sax_alto"], "acordes": ["C | F | G7 | C", "C | C | G7 | C"], "tono": "C"},
              {"compas": "3/4", "bpm": (138, 150, 164), "bat": "norteno vals", "celdas": "vals", "remate": "x.x.X.", "acordes": ["D | D | A7 | A7 | A7 | A7 | D | D"], "tono": "D",
               "pistas": ["bajo|bajo electrico|vals", "acordes|bajo sexto|bajo sexto vals|pan=.25", "melodia|acordeon norteno|vals|arm=terceras"]}])
_g("banda", "Banda sinaloense", "Banda con tuba, tambora, charchetas, clarinetes y trompetas", "banda sinaloense, sinaloense, tamborazo, tambora, quebradita, fiesta de pueblo, jaripeo, feria",
   bpm=(108, 120, 130), tono="Bb", esc="mayor", acordes=["Bb | Bb | F7 | Bb", "Bb | Eb | F7 | Bb"], kit="banda", bat="banda", perfil="regional", golpe="banda", relleno="banda", remate="x.xx X...", celdas="banda", cadencia=True, espacio="sala",
   pistas=["bajo|tuba banda|tuba banda|vol=1", "acordes|charcheta|charchetas|dur=.4 n=3", "contra|trombones|metales disco|e=.6-1 vol=-1", "melodia|clarinetes banda|banda|arm=terceras doblar=trompetas"],
   variantes=[{"bat": "quebradita", "bpm": (118, 128, 138), "pistas": ["bajo|tuba banda|quebradita|vol=1", "acordes|charcheta|contratiempo fuerte|dur=.35 n=3", "contra|metales|metales funk|e=.6-1 vol=-2", "melodia|trompetas|banda|arm=terceras doblar=clarinetes_banda"], "acordes": ["F | F | C7 | F", "F | Bb | C7 | F"], "tono": "F"},
              {"compas": "3/4", "bat": "banda vals", "bpm": (132, 144, 156), "celdas": "ranchera", "remate": "x.x.X.", "acordes": ["Eb | Eb | Bb7 | Bb7 | Bb7 | Bb7 | Eb | Eb"], "tono": "Eb",
               "pistas": ["bajo|tuba banda|vals|vol=1", "acordes|charcheta|charchetas vals|dur=.4 n=3", "melodia|trompetas|ranchera|arm=terceras doblar=clarinetes_banda"]}])
_g("mariachi", "Mariachi", "Ranchera de mariachi con trompetas, violines, vihuela y guitarrón", "ranchera, mariachi, charro, jalisco, mexicana, mexicano, tequila, fiestas patrias, 15 de septiembre, serenata, garibaldi",
   bpm=(96, 108, 118), tono="C", esc="mayor", acordes=["C | C | G7 | C", "C | F | G7 | C", "C C7 | F Fm | C G7 | C"], kit="tropical", bat="nada", perfil="regional", golpe="mariachi", relleno="ninguno", remate="x.x. X...", celdas="polka", cadencia=True,
   espacio="sala", pistas=["bajo|guitarron|polka|vol=1", "acordes|vihuela|vihuela polka|pan=-.3", "acordes|guitarra nylon|polka|pan=.35 vol=-3", "contra|violines mariachi|metales disco|e=.45-1 vol=-1", "melodia|trompetas mariachi|ranchera|arm=terceras doblar=violines_mariachi"],
   variantes=[{"compas": "3/4", "bpm": (112, 126, 140), "celdas": "ranchera", "remate": "x.x.X.", "acordes": ["G | G | D7 | D7 | D7 | D7 | G | G", "G | G7 | C | C | G | D7 | G | G"], "tono": "G",
               "pistas": ["bajo|guitarron|vals bajo|vol=1", "acordes|vihuela|vihuela vals|pan=-.3", "acordes|guitarra nylon|vals|pan=.35 vol=-3", "colchon|violines mariachi|redondas|e=.5-1 vol=-6", "melodia|trompetas mariachi|ranchera|arm=terceras"]},
              {"compas": "6/8", "bpm": (112, 122, 132), "celdas": "huapango", "remate": "X.x.X.", "acordes": ["D | G | A7 | D"], "tono": "D",
               "pistas": ["bajo|guitarron|son|vol=1", "acordes|vihuela|vihuela son|pan=-.3", "acordes|guitarra nylon|son jalisciense|pan=.35 vol=-2", "melodia|trompetas mariachi|huapango|arm=terceras doblar=violines_mariachi"]}])
_g("corrido_tumbado", "Corrido tumbado", "Requinto rápido, tololoche, guitarras y trombón; actitud callada", "tumbado, corridos, corrido, bélico, belico, sierreño, sierreno, corridos tumbados, alterado",
   bpm=(126, 136, 148), compas="3/4", tono="Am", esc="menor", acordes=["Am | Am | G | G | F | F | E7 | E7", "Am | Am | F | F | C | C | G | E7"], kit="acustico", bat="nada", perfil="acustico", golpe="tumbado", relleno="ninguno", remate="x.x.X.", celdas="tumbado",
   espacio="cuarto", humano=0.6, pistas=["bajo|tololoche|tumbado|vol=2", "acordes|bajo sexto|tumbado|pan=-.35", "acordes|guitarra folk|bajo sexto vals|e=.5-1 pan=.35 vol=-3", "contra|charcheta|charchetas vals|e=.75-1 vol=-2 n=3", "melodia|docerola|tumbado|e=.3-1 doblar=trombon"],
   variantes=[{"compas": "4/4", "bpm": (88, 98, 108), "celdas": "tumbado4", "remate": "x.x. X...", "acordes": ["Em | C | G | D", "Em | Am | D | B7"], "tono": "Em",
               "pistas": ["bajo|tololoche|tumbado 4|vol=2", "acordes|bajo sexto|tumbado 4|pan=-.35", "acordes|guitarra folk|contratiempo|e=.55-1 pan=.35 vol=-3", "contra|trombones|metales disco|e=.7-1 vol=-1", "melodia|docerola|tumbado4|arm=terceras"]}])
_g("huapango", "Huapango", "Son huasteco: violín, jarana, huapanguera y el 6/8 contra 3/4", "son huasteco, huasteco, huasteca, son jarocho, veracruz, jarocho",
   bpm=(112, 122, 134), compas="6/8", tono="D", esc="mayor", acordes=["D | G | A7 | D", "D | A7 | A7 | D"], kit="acustico", bat="nada", perfil="regional", golpe="mariachi", relleno="ninguno", remate="X.x.X.", celdas="huapango", cadencia=True, humano=0.65,
   pistas=["bajo|guitarra huapanguera|huapango|oct=-1 vol=1", "acordes|vihuela|huapango|pan=-.3", "acordes|guitarra huapanguera|huapango|pan=.35 vol=-3", "melodia|violin huasteco|huapango|arm=octavas_no"],
   variantes=[{"acordes": ["C | F | G7 | C"], "tono": "C", "pistas": ["bajo|guitarron|son", "arpegio|arpa jarocha|ostinato 6x8|pan=.3 vol=-2", "acordes|vihuela|son jalisciense|pan=-.35", "melodia|arpa jarocha|huapango|oct=1 doblar=requinto"]}])
_g("bolero", "Bolero", "Bolero romántico con requinto, guitarras, bongó y maracas", "boleros, trio, trío, romántica antigua, romantico, romántico, serenata romántica, amor, boda",
   bpm=(78, 88, 98), tono="Am", esc="menor_armonica", acordes=["Am | Dm | E7 | Am", "Am Am/G | F E7 | Dm G7 | C E7"], kit="tropical", bat="bolero", perfil="acustico", golpe="suave", relleno="tropical", remate="x... X...", celdas="bolero", cadencia=True,
   pistas=["bajo|contrabajo|bolero", "acordes|guitarra bolero|bolero arpegio|pan=-.3", "acordes|guitarra nylon|bolero|e=.5-1 pan=.35 vol=-3", "colchon|cuerdas lentas|redondas|e=.65-1 vol=-6", "melodia|requinto|bolero|arm=terceras"],
   variantes=[{"acordes": ["Cmaj7 | Am7 | Dm7 | G7", "Cmaj7 C7 | Fmaj7 Fm6 | Em7 A7 | Dm7 G7"], "tono": "C", "esc": "mayor", "pistas": ["bajo|contrabajo|bolero", "acordes|piano|bolero arpegio|vol=-2", "acordes|guitarra bolero|bolero|pan=-.4 vol=-3", "colchon|cuerdas lentas|redondas|e=.45-1 vol=-5", "melodia|trompeta suave|bolero|doblar=violines"]}])
# ====================================================================== CARIBE
_g("salsa", "Salsa", "Salsa dura: piano montuno, tumbao, clave 2-3, trompetas y trombones", "salsa dura, caribe, caribeña, caribeno, cubana, latina, latino, son cubano, son, habana, sabrosa",
   bpm=(90, 96, 104), tono="Dm", esc="menor", acordes=["Dm Gm | A7 Dm", "Dm Em7b5 | A7 Dm", "Dm C | Bb A7"], kit="tropical", bat="salsa", perfil="tropical", golpe="salsa", relleno="tropical", remate="x..x X...", celdas="salsa", cadencia=True, humano=0.5,
   pistas=["bajo|baby bass|tumbao|vol=2", "acordes|piano de salsa|montuno|oct=0", "contra|metales salsa|metales salsa|e=.6-1", "melodia|trompetas|salsa|arm=terceras doblar=trombones"],
   variantes=[{"bat": "son cubano", "pistas": ["bajo|contrabajo|son tumbao", "acordes|tres cubano|montuno 2|pan=.3", "acordes|guitarra nylon|montuno acordes|pan=-.35 vol=-4", "melodia|trompeta con sordina|salsa"], "acordes": ["C F | G7 C", "C F | G7 F"], "tono": "C", "esc": "mayor"},
              {"pistas": ["bajo|baby bass|tumbao simple|vol=2", "acordes|piano de salsa|montuno 2", "contra|trombones|metales salsa|e=.5-1", "melodia|trombones|salsa|arm=terceras"], "acordes": ["Gm Cm | D7 Gm"], "tono": "Gm"}])
_g("merengue", "Merengue", "Merengue con tambora, güira, jaleo de saxofones y piano", "dominicana, merengue tipico, republica dominicana, fiesta tropical",
   bpm=(126, 136, 148), tono="Am", esc="menor_armonica", acordes=["Am | E7 | E7 | Am", "Am | Dm | E7 | Am"], kit="tropical", bat="merengue", perfil="tropical", golpe="salsa", relleno="tropical", remate="x.x. X...", celdas="merengue", cadencia=True,
   pistas=["bajo|baby bass|merengue|vol=1", "acordes|piano de salsa|merengue", "arpegio|sax banda|jaleo|e=.6-1 vol=-2 dur=.5", "contra|metales salsa|metales salsa|e=.75-1", "melodia|trompetas|merengue|arm=terceras"],
   variantes=[{"pistas": ["bajo|bajo electrico|merengue 2", "acordes|acordeon|merengue|vol=-2 dur=.5", "acordes|guitarra limpia|contratiempo|e=.5-1 pan=.4 vol=-4", "melodia|acordeon|merengue|arm=terceras doblar=sax_alto"], "acordes": ["C | G7 | G7 | C", "C | F | G7 | C"], "tono": "C", "esc": "mayor"}])
_g("bachata", "Bachata", "Bachata con requinto, güira, bongó y bajo sincopado", "bachatera, romántica tropical, desamor",
   bpm=(116, 124, 132), tono="Am", esc="menor", acordes=["Am | F | C | G", "Am | Dm | G | C", "F | G | Em | Am"], kit="tropical", bat="bachata", perfil="tropical", golpe="tropical", relleno="tropical", remate="x.x. X...", celdas="bachata", espacio="placa",
   pistas=["bajo|bajo electrico|bachata|vol=1", "acordes|guitarra folk|bachata segunda|pan=-.35 vol=-1", "arpegio|requinto bachata|bachata arpegio|e=0-.75 pan=.25 vol=-1", "colchon|cuerdas|redondas|e=.75-1 vol=-9", "melodia|requinto bachata|bachata|arm=terceras"],
   variantes=[{"bat": "bachata mambo", "acordes": ["Em | C | G | D"], "tono": "Em", "pistas": ["bajo|bajo electrico|bachata mambo|vol=1", "acordes|guitarra limpia|bachata segunda|pan=-.35 vol=-2", "arpegio|requinto bachata|bachata requinto|e=0-.8 pan=.25", "melodia|requinto bachata|bachata|oct=0"]}])
_g("reggaeton", "Reguetón", "Perreo con dembow, sub y pluck pegajoso", "regueton, reguetón, reggaetón, perreo, urbano, antro, latino urbano, fiesta",
   bpm=(88, 94, 100), tono="Am", esc="menor", acordes=["Am | F | C | G", "Am | G | F | E7", "Dm | Am | Bb | F"], kit="reggaeton", bat="reggaeton", perfil="urbano", golpe="urbano", relleno="trap", remate="x..x X...", celdas="urbano", bombeo=0.25, humano=0.2, espacio="placa",
   pistas=["bajo|bajo sub|reggaeton|vol=2", "arpegio|pluck|pluck reggaeton|vol=-1", "acordes|guitarra nylon|dembow|e=.55-1 pan=-.3 vol=-5", "colchon|pad analogo|redondas|e=.4-1 vol=-9", "melodia|lead suave|urbano|doblar=marimba"],
   variantes=[{"bat": "reggaeton suave", "pistas": ["bajo|bajo sub|reggaeton|vol=2", "acordes|rhodes|reggaeton stab|vol=-2 dur=.5", "arpegio|guitarra limpia|afro guitarra|e=.5-1 pan=.35 vol=-4", "melodia|flauta|urbano"], "acordes": ["Fm | Db | Ab | Eb"], "tono": "Fm"},
              {"pistas": ["bajo|808|reggaeton|vol=2", "acordes|stab|reggaeton stab|vol=-3", "colchon|pad oscuro|redondas|vol=-8", "melodia|lead sierra|urbano|e=.5-1"], "acordes": ["Cm | Cm | Ab | Bb"], "tono": "Cm"}])
_g("dembow", "Dembow dominicano", "Dembow rápido y percusivo", "dembo, dembow dominicano, teteo",
   bpm=(112, 118, 124), tono="Am", esc="frigia", acordes=["Am | Am | Bb | Am", "Am | G | Am | G"], kit="reggaeton", bat="dembow", perfil="urbano", golpe="urbano", relleno="trap", remate="x..x X...", celdas="urbano", humano=0.2, bombeo=0.15, espacio="cuarto",
   pistas=["bajo|808|dembow|vol=2", "acordes|stab|dembow|vol=-2 dur=.4", "arpegio|pluck|pluck reggaeton|e=.5-1 vol=-3", "melodia|silbido sinte|urbano|e=.4-1"],
   variantes=[{"pistas": ["bajo|bajo sub|tresillo|vol=2", "acordes|organo house|dembow|dur=.35 vol=-2", "melodia|marimba|urbano|doblar=lead_sierra"], "acordes": ["Dm | C | Dm | C"], "tono": "Dm", "esc": "menor"}])
_g("trap_latino", "Trap latino", "Trap con guitarra y 808 largo", "trap en español, trap latino, trap romantico",
   bpm=(128, 138, 146), tono="Em", esc="menor", acordes=["Em | C | G | D", "Em | Am | C | B7"], kit="trap", bat="trap latino", perfil="urbano", golpe="urbano", relleno="trap", remate="x..x X...", celdas="trap", humano=0.2, espacio="placa",
   pistas=["bajo|808 larga|808 trap|vol=2", "arpegio|guitarra nylon|trap arpegio|vol=0 pan=-.1", "colchon|pad oscuro|redondas|e=.35-1 vol=-9", "melodia|guitarra nylon|trap|e=.4-1 oct=1 doblar=lead_suave"],
   variantes=[{"pistas": ["bajo|808 larga|808 trap|vol=2", "arpegio|cristal fm|trap arpegio|vol=-2", "colchon|voz sinte|redondas|e=.4-1 vol=-9", "melodia|flauta|trap|e=.4-1"], "acordes": ["Cm | Ab | Fm | G7"], "tono": "Cm"}])
_g("trap", "Trap", "Trap oscuro: 808, hats con redobles y campana", "hip hop moderno, trap oscuro, rap, street, calle, flow, sneakers",
   bpm=(132, 140, 148), tono="Cm", esc="menor_armonica", acordes=["Cm | Cm | Ab | G7", "Cm | Ab | Fm | G7"], kit="trap", bat="trap", perfil="urbano", golpe="urbano", relleno="trap", remate="x..x X...", celdas="trap", humano=0.15, espacio="placa",
   pistas=["bajo|808 larga|808 trap|vol=2", "arpegio|cristal fm|trap piano|vol=-1", "acordes|cuerdas spiccato|staccato 4|e=.7-1 vol=-6", "colchon|pad oscuro|redondas|e=.3-1 vol=-9", "melodia|campanas tubulares|trap|e=.4-1 vol=-2 doblar=lead_suave"],
   variantes=[{"pistas": ["bajo|808 larga|808 trap|vol=2", "arpegio|piano suave|trap arpegio|vol=-1", "colchon|coro|redondas|e=.5-1 vol=-8", "melodia|flauta|trap|e=.45-1"], "acordes": ["Dm | Bb | Gm | A7"], "tono": "Dm"},
              {"pistas": ["bajo|808 larga|808 simple|vol=2", "acordes|metales|epico metales|e=.8-1 vol=-1 dur=.4", "arpegio|pluck|trap arpegio|vol=-4", "melodia|metales|trap|e=.6-1"], "acordes": ["Fm | Fm | Db | C7"], "tono": "Fm"}])
_g("drill", "Drill", "Drill con 808 que se desliza y hats en tresillo", "drill uk, uk drill, drill mexicano, agresivo urbano",
   bpm=(138, 142, 146), tono="Fm", esc="menor_armonica", acordes=["Fm | Fm | Db | C7", "Fm | Db | Bbm | C7"], kit="trap", bat="drill", perfil="urbano", golpe="urbano", relleno="trap", remate="x..x X...", celdas="trap", humano=0.15, espacio="placa",
   pistas=["bajo|808 larga|808 drill|vol=2", "arpegio|piano suave|trap arpegio|vol=-1", "colchon|cuerdas lentas|redondas|e=.3-1 vol=-7", "melodia|violin|trap|e=.45-1 doblar=coro"],
   variantes=[{"pistas": ["bajo|808 larga|808 drill|vol=2", "arpegio|guitarra nylon|trap arpegio", "colchon|coro|redondas|e=.4-1 vol=-8", "melodia|ney|trap|e=.45-1"], "acordes": ["Cm | Ab | Bb | G7"], "tono": "Cm"}])
_g("boom_bap", "Boom bap", "Hip hop clásico con piano, contrabajo y tarola gorda", "hip hop, rap clásico, hip hop 90s, noventero, old school, boombap",
   bpm=(84, 90, 96), tono="Dm", esc="dorica", acordes=["Dm9 | Dm9 | Gm9 | A7#9", "Dm7 | Bbmaj7 | Gm7 | A7"], kit="boombap", bat="boom bap", perfil="urbano", golpe="urbano", relleno="pop", remate="x..x X...", celdas="lofi", swing=0.28, humano=0.6, espacio="cuarto",
   pistas=["bajo|contrabajo|boom bap|vol=2", "acordes|piano lofi|boom bap", "acordes|rhodes|rhodes sincopado|e=.55-1 vol=-5", "contra|metales funk|metales golpe|e=.75-1 vol=-4", "melodia|vibrafono|lofi|e=.4-1 doblar=sax_tenor"],
   variantes=[{"pistas": ["bajo|bajo motown|boom bap|vol=2", "acordes|rhodes|lofi", "melodia|trompeta con sordina|lofi|e=.4-1"], "acordes": ["Am9 | Fmaj7 | Dm9 | E7#9"], "tono": "Am"}])
_g("lofi", "Lo-fi", "Beat relajado con rhodes, vinilo y cinta que flota", "lo-fi, lofi hip hop, lofi, estudiar, relajado, relajada, chill, café, cafeteria, cafetería, tranquila, tutorial, calma",
   bpm=(70, 78, 86), tono="C", esc="mayor", acordes=["Fmaj9 | Em7 | Dm9 | Cmaj9", "Dm9 | G13 | Cmaj9 | Am9"], kit="lofi", bat="lofi", perfil="lofi", golpe="suave", relleno="jazz", remate="", celdas="lofi", swing=0.25, humano=0.7, vinilo=True, espacio="cuarto", silencio=0.0,
   pistas=["bajo|bajo motown|lofi|vol=1", "acordes|rhodes lofi|lofi|n=5", "arpegio|guitarra limpia|indie notas|e=.55-1 vol=-6 pan=.35", "melodia|piano lofi|lofi|e=.35-1"],
   variantes=[{"pistas": ["bajo|bajo sub|lofi|vol=1", "acordes|piano lofi|rhodes|n=5", "arpegio|kalimba|gotas|e=.5-1 vol=-6", "melodia|rhodes lofi|lofi|e=.4-1 oct=1"], "acordes": ["Am9 | Dm9 | G13 | Cmaj9"], "tono": "Am", "esc": "menor"}])
# ====================================================================== POP Y ROCK
_g("pop", "Pop", "Pop luminoso con piano, guitarras y coro de sintes", "pop, alegre, feliz, comercial, promo, anuncio, energética, energetica, contento, optimista, verano",
   bpm=(104, 114, 124), tono="C", esc="mayor", acordes=["C | G | Am | F", "F | G | Am | C", "Am | F | C | G"], kit="pop", bat="pop", perfil="pop", golpe="pop", relleno="pop", remate="x.x. X...", celdas="pop", bombeo=0.12,
   pistas=["bajo|bajo electrico|pop", "acordes|piano pop|pop ritmico|vol=-1", "acordes|guitarra folk doble|folk rasgueo|e=.5-1 vol=-4", "arpegio|pluck|arpegio 8|e=.35-.85 vol=-5", "colchon|supersierra|redondas|e=.85-1 vol=-6", "melodia|lead suave|pop|doblar=lead_sierra"],
   variantes=[{"bat": "pop 4x4", "pistas": ["bajo|bajo sierra|pop sincopado", "acordes|supersierra|pop ritmico|e=.6-1 vol=-3 dur=.6", "acordes|piano pop|negras|e=0-.6", "arpegio|pluck|arpegio 16|vol=-5", "melodia|lead sierra|pop"], "acordes": ["Am | F | C | G"], "tono": "Am", "bombeo": 0.35},
              {"pistas": ["bajo|bajo electrico|rock", "acordes|ukulele|ukulele|pan=-.3", "acordes|piano pop|pop piano|e=.5-1 vol=-3", "melodia|silbido|pop|doblar=glockenspiel"], "acordes": ["G | D | Em | C"], "tono": "G"}])
_g("indie", "Indie", "Indie con guitarras limpias, toms y campanitas cortas de guitarra", "indie pop, indie rock, alternativa, alternativo, juvenil, hipster, road trip, viaje",
   bpm=(112, 122, 134), tono="D", esc="mayor", acordes=["D | A | Bm | G", "G | D | Em | Bm"], kit="indie", bat="indie", perfil="pop", golpe="rock", relleno="rock", remate="x.x. X...", celdas="pop", espacio="placa",
   pistas=["bajo|bajo pua|corcheas", "acordes|guitarra folk doble|indie|vol=-2", "arpegio|guitarra limpia|indie notas|pan=.4", "colchon|organo gospel|redondas|e=.6-1 vol=-10", "melodia|guitarra limpia|pop|oct=1 pan=-.3 doblar=lead_suave"],
   variantes=[{"pistas": ["bajo|bajo synthwave|corcheas", "arpegio|guitarra limpia|arpegio 16|pan=.4", "acordes|guitarra crunch|rock abierto|e=.6-1 vol=-4", "colchon|cuerdas sinte|redondas|e=.4-1 vol=-8", "melodia|lead suave|pop"], "acordes": ["Am | F | C | G"], "tono": "Am", "esc": "menor"}])
_g("rock", "Rock", "Rock de guitarras dobles, bajo con púa y batería en vivo", "rock and roll, rockero, rockera, guitarra eléctrica, garage, motor, coches, autos, camioneta, taller mecánico",
   bpm=(118, 128, 140), tono="Em", esc="pentatonica_menor", acordes=["E5 | G5 | D5 | A5", "E5 | C5 | G5 | D5"], kit="rock", bat="rock", perfil="rock", golpe="rock", relleno="rock", remate="x.x. X...", celdas="rock", espacio="sala",
   pistas=["bajo|bajo rock|rock|vol=-1", "acordes|guitarra ritmica rock|rock abierto", "acordes|guitarra crunch|palm mute 8|e=0-.7 vol=-3", "acordes|organo rock|redondas|e=.75-1 vol=-10", "melodia|guitarra solista|rock"],
   variantes=[{"acordes": ["A5 | D5 | E5 | D5"], "tono": "A", "esc": "mixolidia", "pistas": ["bajo|bajo rock|rock|vol=-1", "acordes|guitarra crunch|rock", "acordes|piano de cantina|pop piano|e=.6-1 vol=-6", "melodia|guitarra solista|rock|arm=terceras"]},
              {"bat": "rock balada", "bpm": (76, 84, 92), "acordes": ["C | G | Am | F"], "tono": "C", "esc": "mayor", "pistas": ["bajo|bajo electrico|pop", "arpegio|guitarra limpia|arpegio guitarra|pan=-.3", "acordes|guitarra ritmica rock|power redondas|e=.6-1 vol=-2", "colchon|cuerdas|redondas|e=.5-1 vol=-7", "melodia|guitarra solista|rock"]}])
_g("punk", "Punk", "Punk rápido y directo, tres acordes y coro de guitarras", "punk rock, pop punk, rebelde, skate, patineta",
   bpm=(168, 178, 190), tono="C", esc="mayor", acordes=["C5 | G5 | A5 | F5", "A5 | F5 | C5 | G5"], kit="rock", bat="punk", perfil="rock", golpe="rock", relleno="rock", remate="x.x. X...", celdas="rock", humano=0.45, espacio="cuarto",
   pistas=["bajo|bajo rock|punk|vol=-1", "acordes|guitarra punk|punk|dur=.9", "melodia|guitarra solista|rock|arm=octavas"],
   variantes=[{"acordes": ["E5 | B5 | C#5 | A5"], "tono": "E", "pistas": ["bajo|bajo pua|corcheas", "acordes|guitarra punk|palm mute 8|e=0-.65", "acordes|guitarra punk|punk|e=.65-1", "melodia|guitarra solista|rock"]}])
_g("metal", "Metal", "Metal con palm mute, doble bombo y riff en menor", "heavy metal, metalera, pesado, pesada, agresivo, agresiva, brutal, gimnasio pesado",
   bpm=(128, 140, 154), tono="Em", esc="frigia", acordes=["E5 | E5 | F5 | G5", "E5 | G5 | C5 | B5"], kit="metal", bat="metal", perfil="rock", golpe="rock", relleno="metal", remate="xxx. X...", celdas="metal", humano=0.25, espacio="cuarto",
   pistas=["bajo|bajo rock|metal|vol=-1", "acordes|guitarra metal|metal|tras=0 oct=-1", "acordes|guitarra metal|power redondas|e=.85-1 vol=-4", "colchon|coro|redondas|e=.85-1 vol=-12", "melodia|guitarra solista|metal|arm=terceras"],
   variantes=[{"bat": "metal galope", "pistas": ["bajo|bajo rock|galope|vol=-1", "acordes|guitarra metal|galope|oct=-1", "melodia|guitarra solista|metal|arm=terceras"], "acordes": ["E5 | C5 | D5 | E5", "E5 | G5 | D5 | A5"], "esc": "menor"}])
_g("funk", "Funk", "Funk con guitarra en 16avos, clavinet, slap y metales", "funky, groove, groovy, con swing callejero, james",
   bpm=(98, 106, 114), tono="Em", esc="dorica", acordes=["Em9 | Em9 | A9 | A9", "Em7 | Em7 | A9 | Bm7"], kit="funk", bat="funk", perfil="pop", golpe="funk", relleno="rock", remate="x.xx X...", celdas="funk", swing=0.08, espacio="cuarto",
   pistas=["bajo|bajo slap|funk|vol=1", "acordes|guitarra funk|funk 16|pan=-.45 n=3 tras=5", "acordes|clavinete|clav|pan=.4 vol=-3 dur=.4", "contra|metales funk|metales funk|e=.55-1", "melodia|sax alto|funk|doblar=metales_funk"],
   variantes=[{"pistas": ["bajo|bajo funk sinte|funk 2|vol=1", "acordes|guitarra funk|funk 2|pan=-.45 n=3 tras=5", "acordes|organo gospel|rhodes sincopado|e=.5-1 vol=-6", "contra|metales funk|metales funk|e=.6-1", "melodia|lead analogo|funk"], "acordes": ["Am9 | Am9 | D9 | D9"], "tono": "Am"}])
_g("disco", "Disco", "Disco con cuerdas, guitarra chucu y bajo en octavas", "disco, setentas, 70s, bola disco, nu disco, pista de baile, glamour",
   bpm=(114, 120, 126), tono="Am", esc="menor", acordes=["Am7 | Dm7 | G7 | Cmaj7", "Fmaj7 | G | Em7 | Am7"], kit="disco", bat="disco", perfil="pop", golpe="funk", relleno="pop", remate="x.x. X...", celdas="disco", bombeo=0.1,
   pistas=["bajo|bajo electrico|disco octavas|vol=1", "acordes|guitarra funk|disco guitarra|pan=-.45 n=3 tras=5", "acordes|rhodes|charleston|e=.3-1 vol=-5", "contra|cuerdas disco|metales disco|e=.55-1 vol=-1", "colchon|cuerdas|redondas|e=.8-1 vol=-9", "melodia|cuerdas disco|disco|arm=octavas doblar=metales"],
   variantes=[{"pistas": ["bajo|bajo funk sinte|disco|vol=1", "acordes|guitarra funk|funk 2|pan=-.45 n=3 tras=5", "acordes|piano house|house piano|e=.5-1 vol=-3", "colchon|cuerdas disco|redondas|e=.6-1 vol=-7", "melodia|lead analogo|disco"], "acordes": ["Dm7 | Am7 | Bbmaj7 | C"], "tono": "Dm"}])
_g("city_pop", "City pop", "Pop japonés ochentero: acordes con novena, slap y metales", "citypop, japones, japonesa, ochentera elegante, aor, yacht",
   bpm=(100, 108, 116), tono="C", esc="mayor", acordes=["Fmaj7 | E7#9 | Am9 | C9", "Fmaj9 | G | Em7 | Am9"], kit="80s", bat="city pop", perfil="pop", golpe="funk", relleno="80s", remate="x.xx X...", celdas="disco", espacio="placa",
   pistas=["bajo|bajo slap|city pop|vol=1", "acordes|piano electrico 80|city pop|vol=0", "acordes|guitarra funk|funk 2|e=.4-1 pan=-.45 n=3 tras=5 vol=-3", "contra|metales funk|metales funk|e=.65-1 vol=-2", "colchon|cuerdas sinte|redondas|e=.5-1 vol=-9", "melodia|sax alto|disco|doblar=lead_suave"],
   variantes=[{"pistas": ["bajo|bajo slap|funk|vol=1", "acordes|rhodes|rhodes sincopado", "arpegio|guitarra limpia|afro guitarra|e=.4-1 pan=.4 vol=-4", "contra|metales funk|metales disco|e=.6-1", "melodia|lead suave|disco"], "acordes": ["Dm9 | G13 | Cmaj9 | Am9"], "tono": "C"}])
# ====================================================================== ELECTRÓNICA
_E = dict(humano=0.08, relleno="electro", golpe="electro", perfil="electro", espacio="placa", filtro_build=True)
_g("house", "House", "House con piano, órgano y palmas", "dance, club, antro elegante, moda, pasarela, fashion",
   bpm=(120, 124, 128), tono="Am", esc="menor", acordes=["Am7 | F | C | G", "Dm7 | Am7 | Em7 | G"], kit="house", bat="house", bombeo=0.45, celdas="house", remate="x..x X...",
   pistas=["bajo|bajo organo|house|vol=1", "acordes|piano house|house piano", "acordes|organo house|house stab|e=.5-1 vol=-5", "colchon|pad analogo|redondas|e=.35-1 vol=-8", "melodia|lead analogo|house"],
   variantes=[{"pistas": ["bajo|bajo house|house contratiempo|vol=1", "acordes|acorde house|house stab", "arpegio|pluck|arpegio 16|e=.6-1 vol=-6", "colchon|cuerdas sinte|redondas|e=.5-1 vol=-8", "melodia|voz sinte|house|doblar=lead_sierra"], "acordes": ["Fm7 | Ab | Eb | Bbm7"], "tono": "Fm"}], **_E)
_g("deep_house", "Deep house", "Deep house cálido con acordes menores y bajo redondo", "deep, lounge, hotel, elegante, elegancia, lujo, joyería, joyeria, sofisticada, sofisticado, boutique, premium, perfume",
   bpm=(116, 121, 125), tono="Am", esc="dorica", acordes=["Am9 | Am9 | Fmaj7 | Em7", "Dm9 | Am9 | Dm9 | Em7"], kit="house", bat="deep house", bombeo=0.35, celdas="house", remate="",
   pistas=["bajo|bajo house|deep|vol=1", "acordes|rhodes|deep|n=5", "acordes|stab dub|dub techno|e=.45-1 vol=-6", "colchon|pad calido|redondas|vol=-7", "melodia|lead suave|house|e=.4-1 vol=-2 doblar=sax_soprano"],
   variantes=[{"pistas": ["bajo|bajo sub|deep|vol=1", "acordes|piano electrico 80|deep|n=5", "arpegio|marimba|gotas|e=.5-1 vol=-5", "colchon|pad analogo|redondas|vol=-7", "melodia|sax tenor|house|e=.4-1"], "acordes": ["Cm9 | Abmaj7 | Fm9 | Gm7"], "tono": "Cm"}], **{**_E, "golpe": "suave_electro"})
_g("techno", "Techno", "Techno hipnótico de 132 con ácido y percusión", "tecno, techno, rave, industrial, futurista, tecnología, tecnologia, fabrica, maquina",
   bpm=(128, 132, 136), tono="Am", esc="frigia", acordes=["Am | Am | Am | Bb", "Am | Am | C | Bb"], kit="techno", bat="techno", bombeo=0.5, celdas="electro", remate="x..x X...",
   pistas=["bajo|bajo acido|acido|vol=0", "bajo|bajo sub|techno|vol=0 e=.45-1", "acordes|stab dub|techno stab|vol=-2", "colchon|dron|redondas|vol=-9", "melodia|lead analogo|electro|e=.65-1 vol=-3"],
   variantes=[{"pistas": ["bajo|bajo sierra|techno|vol=1", "acordes|stab|techno stab|e=.4-1 vol=-3", "arpegio|arpegio sinte|arpegio 16|e=.5-1 vol=-5", "colchon|pad oscuro|redondas|vol=-8"], "acordes": ["Fm | Fm | Fm | Gb"], "tono": "Fm"}], **_E)
_g("trance", "Trance", "Trance eufórico con arpegio y supersierras", "trance, euforica, eufórica, festival, edm, epica electronica",
   bpm=(134, 138, 142), tono="Am", esc="menor", acordes=["Am | F | C | G", "F | G | Am | Em"], kit="house", bat="trance", bombeo=0.55, celdas="trance", remate="x.x. X...",
   pistas=["bajo|bajo sierra|trance|vol=1", "arpegio|pluck trance|trance arpegio|vol=-1", "acordes|supersierra|trance puerta|e=.75-1 vol=-2 dur=.8", "colchon|pad brillante|redondas|e=.2-1 vol=-7", "melodia|lead sierra|trance|e=.55-1"],
   variantes=[{"pistas": ["bajo|bajo synthwave|trance|vol=1", "arpegio|pluck trance|arpegio 16|vol=-1", "acordes|supersierra|redondas|e=.8-1 vol=-3", "colchon|cuerdas sinte|redondas|vol=-7", "melodia|lead sierra|trance|e=.5-1 arm=octavas"], "acordes": ["Dm | Bb | F | C"], "tono": "Dm"}], **_E)
_g("drum_and_bass", "Drum and bass", "DnB a 174 con reese y tarola al frente", "dnb, drum n bass, jungle, velocidad, extremo, extrema, adrenalina, carrera",
   bpm=(170, 174, 178), tono="Fm", esc="menor", acordes=["Fm | Db | Ab | Eb", "Fm | Fm | Db | Eb"], kit="dnb", bat="dnb", bombeo=0.25, celdas="synthwave", remate="x..x X...",
   pistas=["bajo|reese|dnb|vol=1", "arpegio|piano electrico 80|arpegio 8|e=.3-1 vol=-4", "colchon|pad brillante|redondas|vol=-6", "melodia|lead suave|synthwave|doblar=lead_sierra"],
   variantes=[{"pistas": ["bajo|bajo fm|dnb|vol=1", "acordes|stab|reggaeton stab|e=.6-1 vol=-5", "colchon|pad oscuro|redondas|vol=-7", "melodia|voz sinte|synthwave"], "acordes": ["Gm | Gm | Eb | F"], "tono": "Gm"}], **_E)
_g("dubstep", "Dubstep", "Dubstep con bajo que vibra y medio tiempo", "dubstep, wobble, brostep, robots, transformers",
   bpm=(138, 140, 144), tono="Em", esc="frigia", acordes=["Em | Em | C | D", "Em | F | Em | D"], kit="dubstep", bat="dubstep", bombeo=0.3, celdas="trap", remate="x..x X...",
   pistas=["bajo|wobble|dubstep|e=.7-1 vol=2", "bajo|bajo sub|redondas|e=0-.7", "arpegio|pluck|trap arpegio|e=0-.8 vol=-2", "colchon|pad oscuro|redondas|vol=-8", "acordes|stab|techno stab|e=.8-1 vol=-5", "melodia|lead sierra|trap|e=.4-.8"],
   variantes=[{"pistas": ["bajo|wobble|dubstep|e=.7-1 vol=2", "bajo|reese|redondas|e=0-.7", "arpegio|piano|piano emotivo|e=0-.7 vol=-2", "colchon|cuerdas lentas|redondas|e=0-.8 vol=-6", "melodia|voz sinte|trap|e=.4-1"], "acordes": ["Dm | Bb | Gm | A"], "tono": "Dm"}], **_E)
_g("synthwave", "Synthwave", "Synthwave ochentero con bajo en corcheas y tarola con eco cortado", "ochentas, 80s, ochentera, retro, neon, neón, retrowave, stranger, nostalgia electronica",
   bpm=(92, 102, 112), tono="Am", esc="menor", acordes=["Am | F | C | G", "F | G | Am | Am"], kit="80s", bat="synthwave", bombeo=0.2, celdas="synthwave", remate="x.x. X...",
   pistas=["bajo|bajo synthwave|synthwave 16|vol=1", "arpegio|arpegio sinte|synthwave arpegio|e=.35-1 vol=-3", "colchon|pad analogo|redondas|vol=-5", "acordes|metales sinte|negras|e=.8-1 vol=-6", "melodia|lead analogo|synthwave"],
   variantes=[{"pistas": ["bajo|bajo synthwave|synthwave|vol=1", "arpegio|pluck|synthwave 8|vol=-3", "colchon|cuerdas sinte|redondas|vol=-5", "melodia|lead suave|synthwave|doblar=guitarra_solista"], "acordes": ["Em | C | G | D"], "tono": "Em"}], **{**_E, "relleno": "80s", "golpe": "ochentas"})
# ====================================================================== JAZZ, BRASIL, BLUES, JAMAICA, ÁFRICA
_g("jazz_swing", "Jazz swing", "Trío de swing con contrabajo caminando y sax", "jazz, swing, big band, bar elegante, coctel, vino, restaurante elegante, gatsby, años 20, traje",
   bpm=(132, 148, 166), tono="C", esc="mayor", acordes=["Dm7 | G7 | Cmaj7 | A7", "Cmaj7 | A7 | Dm7 | G7", "Fmaj7 | Fm6 | Em7 A7 | Dm7 G7"], kit="jazz", bat="swing", perfil="jazz", golpe="jazz", relleno="jazz", remate="x..x X...", celdas="swing", swing=0.62, humano=0.75, cadencia=True, espacio="cuarto",
   pistas=["bajo|contrabajo|walking|vol=1", "acordes|piano|charleston|n=4 centro=64", "contra|metales|charleston|e=.8-1 vol=-3", "melodia|sax tenor|swing|doblar=trompeta_solista"],
   variantes=[{"bat": "swing escobillas", "pistas": ["bajo|contrabajo|walking|vol=1", "acordes|guitarra jazz|freddie|pan=-.3 n=4", "acordes|piano|jazz|vol=-3 n=4", "melodia|trompeta con sordina|swing"], "acordes": ["Am7 | D7 | Gmaj7 | Em7"], "tono": "G"},
              {"bpm": (160, 176, 190), "kit": "jazz", "pistas": ["bajo|contrabajo|walking|vol=1", "acordes|piano|charleston|vol=-2 n=4", "contra|metales|charleston|e=.5-1", "melodia|saxofones|swing|arm=bloque doblar=trompetas"], "acordes": ["C6 | A7 | Dm7 | G7"], "tono": "C"}])
_g("bossa_nova", "Bossa nova", "Bossa suave con guitarra nylon, aro y flauta", "bossa, brasileña suave, brasil, playa elegante, spa playa, cafe brasileño, brunch",
   bpm=(116, 126, 138), tono="C", esc="mayor", acordes=["Cmaj9 | D9 | Dm7 G13 | Cmaj9", "Am9 | D9 | Dm9 | G13"], kit="escobillas", bat="bossa", perfil="jazz", golpe="suave", relleno="bossa", remate="", celdas="bossa", humano=0.6, cadencia=True, espacio="cuarto", silencio=0.0,
   pistas=["bajo|contrabajo|bossa|vol=1", "acordes|guitarra bossa|bossa guitarra|n=4", "acordes|rhodes|redondas|e=.5-1 vol=-9 n=4", "melodia|flauta|bossa|doblar=piano"],
   variantes=[{"pistas": ["bajo|contrabajo|bossa|vol=1", "acordes|guitarra bossa|bossa|n=4", "colchon|cuerdas lentas|redondas|e=.55-1 vol=-8", "melodia|sax tenor|bossa|doblar=vibrafono"], "acordes": ["Fmaj7 | G13 | Gm9 | C9"], "tono": "F"}])
_g("samba", "Samba", "Samba con surdo, tamborim, pandeiro y cavaquinho", "carnaval, brasileña, brasil fiesta, batucada, rio",
   bpm=(96, 102, 110), tono="C", esc="mayor", acordes=["C6 | A7 | Dm7 | G7", "C | C7 | F Fm | C G7"], kit="tropical", bat="samba", perfil="tropical", golpe="tropical", relleno="samba", remate="x.xx X...", celdas="samba", cadencia=True, humano=0.6,
   pistas=["bajo|bajo electrico|samba", "acordes|ukulele|samba|pan=-.35", "acordes|guitarra nylon|bossa|pan=.35 vol=-3", "contra|metales salsa|metales salsa|e=.75-1 vol=-2", "melodia|flauta|samba|doblar=trompetas"],
   variantes=[{"pistas": ["bajo|bajo electrico|samba 2", "acordes|guitarra nylon|samba|pan=-.3", "acordes|piano de salsa|montuno acordes|e=.5-1 vol=-4", "melodia|silbido|samba|doblar=metales_salsa"], "acordes": ["Am7 | Dm7 | E7 | Am7"], "tono": "Am", "esc": "menor"}])
_g("blues", "Blues", "Blues shuffle con guitarra llorona y órgano", "blues, bar de carretera, whisky, motocicleta, texas, barbacoa, bbq",
   bpm=(92, 104, 118), tono="A", esc="blues", acordes=["A7 | D7 | A7 | A7 | D7 | D7 | A7 | E7", "A7 | A7 | D7 | A7 | E7 | D7 | A7 | E7"], kit="rock", bat="blues shuffle", perfil="rock", golpe="rock", relleno="jazz", remate="x..x X...", celdas="blues", swing=0.66, humano=0.75, espacio="cuarto",
   pistas=["bajo|bajo electrico|shuffle|vol=1", "acordes|guitarra crunch|boogie|vol=-3 tras=0", "acordes|organo gospel|blues organo|e=.4-1 vol=-6", "acordes|piano de cantina|blues|e=.65-1 vol=-6", "melodia|guitarra blues|blues|saltos=.3"],
   variantes=[{"pistas": ["bajo|contrabajo|blues cuadrado|vol=1", "acordes|piano de cantina|blues|vol=-1", "acordes|guitarra limpia|blues organo|e=.5-1 vol=-5 pan=-.35", "melodia|armonica|blues"], "acordes": ["E7 | A7 | E7 | E7 | A7 | A7 | E7 | B7"], "tono": "E"}])
_g("reggae", "Reggae", "Reggae roots con skank, burbuja de órgano y bajo gordo", "reggae, jamaica, rasta, playa, relax playa, caribe relajado, hamaca, sol",
   bpm=(70, 76, 84), tono="Am", esc="menor", acordes=["Am | Dm | Am | G", "C | G | Am | F"], kit="acustico", bat="reggae", perfil="dub", golpe="tropical", relleno="reggae", remate="x..x X...", celdas="reggae", humano=0.55, espacio="placa",
   pistas=["bajo|bajo motown|reggae|vol=3", "acordes|guitarra skank|reggae skank|pan=-.4 n=3 tras=5 dur=.4", "acordes|organo reggae|reggae burbuja|pan=.35 vol=-1 dur=.5", "colchon|organo gospel|redondas|e=.4-1 vol=-8", "contra|metales funk|metales ska|e=.75-1 vol=-3", "melodia|metales|reggae|e=.4-1 arm=terceras doblar=sax_tenor"],
   variantes=[{"bat": "reggae steppers", "pistas": ["bajo|bajo sub|reggae 2|vol=3", "acordes|stab dub|reggae skank|vol=-2", "acordes|organo reggae|reggae burbuja|vol=-4 dur=.4", "melodia|armonica|reggae|e=.4-1"], "acordes": ["Em | Em | Am | Bm"], "tono": "Em"}])
_g("ska", "Ska", "Ska brincado con metales y guitarra a contratiempo", "ska, skatepark, rocksteady, brincar, slam",
   bpm=(148, 160, 172), tono="C", esc="mayor", acordes=["C | Am | F | G", "Am | G | F | E7"], kit="rock", bat="ska", perfil="rock", golpe="salsa", relleno="rock", remate="x.x. X...", celdas="ska", humano=0.5,
   pistas=["bajo|bajo electrico|walking|vol=1", "acordes|guitarra skank|ska|pan=-.4 n=3 tras=5 dur=.35", "acordes|organo reggae|ska|pan=.35 vol=-4 dur=.35", "contra|metales salsa|metales ska|e=.6-1 vol=-1", "melodia|trombones|ska|arm=terceras doblar=trompetas"],
   variantes=[{"pistas": ["bajo|bajo pua|walking|vol=1", "acordes|guitarra skank|ska|pan=-.4 n=3 tras=5 dur=.35", "acordes|guitarra punk|punk|e=.85-1 vol=-4", "melodia|sax alto|ska|arm=terceras doblar=trompetas"], "acordes": ["Dm | Bb | C | A7"], "tono": "Dm", "esc": "menor"}])
_g("afrobeats", "Afrobeats", "Afrobeats con guitarra, shaker y bajo juguetón", "afrobeat, afro, africana, africano, nigeria, afropop",
   bpm=(98, 104, 112), tono="Am", esc="menor", acordes=["Am | F | C | G", "Dm | F | Am | G"], kit="afro", bat="afrobeats", perfil="urbano", golpe="tropical", relleno="tropical", remate="x..x X...", celdas="afro", humano=0.35, bombeo=0.12,
   pistas=["bajo|bajo sub|afrobeats|vol=2", "arpegio|guitarra limpia|afro guitarra|pan=-.3", "acordes|rhodes|afro teclas|vol=-2 dur=.6", "acordes|marimba|reggaeton stab|e=.6-1 vol=-6", "melodia|lead suave|afro|doblar=sax_alto"],
   variantes=[{"pistas": ["bajo|bajo motown|afrobeats|vol=2", "acordes|guitarra skank|afro teclas|pan=-.35 dur=.4", "contra|metales funk|metales funk|e=.5-1", "acordes|organo gospel|redondas|e=.5-1 vol=-10", "melodia|sax tenor|afro"], "acordes": ["Em7 | Em7 | A7 | A7"], "tono": "Em", "esc": "dorica"}])
_g("amapiano", "Amapiano", "Amapiano con log drum, shaker y teclas profundas", "ama piano, sudafrica, sudáfrica, piano africano",
   bpm=(110, 113, 116), tono="Am", esc="dorica", acordes=["Am9 | Fmaj7 | Dm9 | Em7", "Dm9 | Em7 | Am9 | Am9"], kit="amapiano", bat="amapiano", perfil="urbano", golpe="suave_electro", relleno="electro", remate="x..x X...", celdas="afro", humano=0.25, bombeo=0.15, espacio="placa",
   pistas=["bajo|log drum|log amapiano|vol=3", "acordes|rhodes|amapiano|n=5", "colchon|pad calido|redondas|vol=-8", "arpegio|piano suave|gotas|e=.5-1 vol=-4", "melodia|silbido sinte|afro|e=.45-1 vol=-2"],
   variantes=[{"pistas": ["bajo|log drum|log amapiano|vol=3", "acordes|piano house|amapiano|n=5 vol=-1", "colchon|cuerdas sinte|redondas|vol=-8", "melodia|flauta|afro|e=.45-1"], "acordes": ["Cm9 | Abmaj7 | Fm9 | Gm7"], "tono": "Cm"}])
# ====================================================================== FOLK, ESPAÑA, RÍO DE LA PLATA
_g("country", "Country", "Country con guitarra de bajo y rasgueo, pedal steel y tren de tarola", "country, vaquero, vaquera, granja, campo, texano, nashville",
   bpm=(100, 110, 122), tono="G", esc="mayor", acordes=["G | C | G | D", "G | Em | C | D"], kit="indie", bat="country", perfil="acustico", golpe="rock", relleno="rock", remate="x.x. X...", celdas="country", humano=0.6, cadencia=True, espacio="cuarto",
   pistas=["bajo|bajo motown|country", "acordes|guitarra folk doble|country chicka|vol=-1", "arpegio|banjo|banjo|e=.6-1 pan=.35 vol=-5", "colchon|pedal steel|redondas|e=.4-1 vol=-6", "melodia|violin folk|country|doblar=guitarra_slide"],
   variantes=[{"bat": "country tren", "bpm": (108, 118, 128), "pistas": ["bajo|contrabajo|country", "acordes|guitarra folk doble|country chicka", "acordes|mandolina|mandolina chop|e=.5-1 pan=.4 vol=-4", "arpegio|banjo|banjo|pan=-.35 vol=-3", "melodia|violin folk|country|arm=terceras"], "acordes": ["D | G | D | A"], "tono": "D"}])
_g("folk", "Folk acústico", "Folk de guitarra con pisadas y palmas", "folk, acústica, acustica, acustico, fogata, natural, orgánico, organica, campo, artesanal, mermelada, huerto, familia",
   bpm=(92, 102, 114), tono="G", esc="mayor", acordes=["G | D | Em | C", "C | G | D | Em"], kit="indie", bat="folk pisada", perfil="acustico", golpe="suave", relleno="pop", remate="x.x. X...", celdas="pop", humano=0.65, espacio="cuarto",
   pistas=["bajo|contrabajo|folk", "acordes|guitarra folk doble|folk rasgueo|e=.4-1 vol=-1", "arpegio|guitarra folk|folk dedos|e=0-.7 pan=-.2", "acordes|mandolina|arpegio 16|e=.65-1 pan=.4 vol=-5", "melodia|silbido|pop|doblar=violin_folk"],
   variantes=[{"pistas": ["bajo|contrabajo|folk", "acordes|ukulele|ukulele|pan=-.3", "arpegio|guitarra folk|arpegio guitarra|pan=.3 vol=-2", "acordes|acordeon|redondas|e=.6-1 vol=-9", "melodia|glockenspiel|pop|doblar=silbido"], "acordes": ["D | A | Bm | G"], "tono": "D"}])
_g("flamenco", "Flamenco", "Rumba flamenca con palmas, cajón y guitarra", "flamenca, españa, español, española, espanola, rumba, gitano, gitana, andaluz, sevilla, toros, paella, tapas",
   bpm=(100, 110, 120), tono="E", esc="frigia_mayor", acordes=["Am | G | F | E", "E | F | G | F"], kit="acustico", bat="rumba flamenca", perfil="acustico", golpe="flamenco", relleno="flamenco", remate="x.x. X...", celdas="flamenco", humano=0.6, acorde_final="E", espacio="sala",
   pistas=["bajo|bajo fretless|flamenco", "acordes|guitarra flamenca|rumba|pan=-.3", "acordes|guitarra flamenca|flamenco arpegio|e=0-.6 pan=.3 vol=-2", "melodia|guitarra flamenca|flamenco|doblar=violin"],
   variantes=[{"bat": "tangos flamencos", "pistas": ["bajo|contrabajo|flamenco", "acordes|guitarra flamenca|flamenco arpegio|pan=-.25", "acordes|guitarra flamenca|rumba|e=.6-1 pan=.35 vol=-3", "melodia|guitarra flamenca|flamenco|oct=0"], "acordes": ["Dm | C | Bb | A"], "tono": "A", "acorde_final": "A"},
              {"compas": "3/4", "bpm": (176, 190, 206), "bat": "buleria", "celdas": "buleria", "remate": "x.x.X.", "pistas": ["bajo|contrabajo|buleria", "acordes|guitarra flamenca|buleria|pan=-.25", "melodia|guitarra flamenca|buleria|e=.4-1"], "acordes": ["A | Bb | A | Bb | Gm | F | A | A"], "tono": "A", "acorde_final": "A"}])
_g("tango", "Tango", "Tango con bandoneón, violín, piano y contrabajo marcado", "milonga, argentina, buenos aires, drama elegante, pasión, pasion",
   bpm=(112, 122, 132), tono="Am", esc="menor_armonica", acordes=["Am | Am | E7 | Am", "Dm | Am | B7 | E7"], kit="orquesta", bat="nada", perfil="acustico", golpe="tango", relleno="ninguno", remate="x... X...", celdas="tango", cadencia=True, humano=0.6,
   pistas=["bajo|contrabajo|tango|vol=1", "acordes|piano|tango|vol=0 n=4 dur=.6", "acordes|bandoneon|tango sincopa|e=.35-1 vol=-3 dur=.4 pan=.2", "colchon|cuerdas|redondas|e=.75-1 vol=-8", "melodia|violin|tango|doblar=bandoneon"],
   variantes=[{"pistas": ["bajo|contrabajo|milonga|vol=1", "acordes|guitarra flamenca|tango sincopa|pan=-.3", "acordes|piano|bandoneon|e=.5-1 vol=-4 n=4 dur=.5", "melodia|bandoneon|tango|arm=terceras doblar=violin"], "acordes": ["Dm | Gm | A7 | Dm"], "tono": "Dm"}])
# ====================================================================== CINE Y TV
_g("epica", "Cinematográfica épica", "Orquesta épica: taikos, ostinato de cuerdas, cornos y coro", "epica, épica, tráiler, trailer, cinematográfica, cinematografica, heroica, héroe, heroe, superhéroe, hazaña, grandioso, imponente, cine, película, pelicula, guerra, batalla",
   bpm=(84, 94, 104), tono="Dm", esc="menor", acordes=["Dm | Bb | F | C", "Dm | Bb | Gm | A"], kit="epico", bat="epica", perfil="epico", golpe="epico", relleno="orquesta", remate="x.xx X...", celdas="epica", acorde_final="D", espacio="catedral", silencio=1.0,
   pistas=["bajo|bajos de cuerda|epico|vol=1", "acordes|chelos|ostinato 16|vol=0 dur=.55", "acordes|violines|spiccato|e=.55-1 vol=-2 dur=.5", "colchon|metales graves|redondas|e=.65-1 vol=-2", "colchon|coro ah y oh|redondas|e=.75-1 vol=-4", "acordes|metales epicos|epico metales|e=.85-1 vol=-2", "melodia|cornos|epica|e=.35-1 doblar=trompetas"],
   variantes=[{"compas": "12/8", "bpm": (88, 98, 110), "bat": "epica 6x8", "celdas": "epica", "remate": "X.x X..", "acordes": ["Cm | Ab | Eb | Bb"], "tono": "Cm", "acorde_final": "C",
               "pistas": ["bajo|bajos de cuerda|ostinato 6x8", "acordes|chelos|ostinato 6x8|dur=.55", "acordes|violines|ostinato 6x8|e=.6-1 vol=-3 oct=1 dur=.5", "colchon|metales graves|redondas|e=.6-1 vol=-2", "colchon|coro|redondas|e=.75-1 vol=-4", "melodia|cornos|epica|e=.35-1 doblar=violines"]},
              {"pistas": ["bajo|dron|redondas|vol=-2", "acordes|cuerdas spiccato|ostinato|dur=.5", "acordes|piano|pulso 8|e=0-.6 vol=-4", "colchon|cornos|redondas|e=.5-1 vol=-3", "acordes|metales epicos|epico metales|e=.8-1", "melodia|violines|epica|e=.4-1 doblar=cornos"], "acordes": ["Em | C | G | D"], "tono": "Em", "acorde_final": "Em"}])
_g("suspenso", "Suspenso", "Tensión: ostinato grave, pulsos y cuerdas en trémolo", "suspenso, thriller, tensión, tension, persecución, persecucion, intriga, investigación, crimen, detective",
   bpm=(96, 108, 120), tono="Cm", esc="menor_armonica", acordes=["Cm | Cm | Ab | G", "Cm | Cm | Fm | G"], kit="epico", bat="suspenso", perfil="epico", golpe="epico", relleno="orquesta", remate="X...", celdas="misterio", espacio="catedral", silencio=1.0, acorde_final="Cm",
   pistas=["bajo|contrabajo arco|pedal|vol=0 dur=.5", "acordes|cuerdas spiccato|ostinato|vol=-1 dur=.5", "arpegio|piano suave|trap piano|e=.3-.8 vol=-3", "colchon|violines tremolo|redondas|e=.4-1 vol=-6", "colchon|dron|redondas|vol=-6", "contra|metales graves|metales golpe|e=.7-1", "melodia|chelo|misterio|e=.3-1 doblar=cornos"],
   variantes=[{"bat": "reloj", "pistas": ["bajo|bajo sub|pulso|vol=0", "acordes|pizzicato|ostinato|vol=0", "arpegio|marimba|ostinato|e=.4-1 vol=-5", "colchon|pad oscuro|redondas|vol=-6", "colchon|violines tremolo|redondas|e=.6-1 vol=-5", "melodia|celesta|misterio|e=.3-1"], "acordes": ["Am | Am | F | E"], "tono": "Am", "acorde_final": "Am"}])
_g("terror", "Terror", "Terror: cúmulos, trémolos, caja de música y golpes", "terror, miedo, horror, halloween, fantasma, dia de muertos oscuro, zombie, zombi, susto, embrujada",
   bpm=(64, 72, 84), tono="Cm", esc="disminuida", acordes=["Cm | Cdim7 | Abm | Cm", "Cm | F#dim7 | Cm | Bdim7"], kit="epico", bat="terror", perfil="epico", golpe="terror", relleno="ninguno", remate="", celdas="misterio", espacio="catedral", silencio=1.0, acorde_final="Cdim7", saltos=0.5,
   pistas=["bajo|contrabajo arco|redondas|vol=1", "colchon|violines tremolo|redondas|vol=-2 n=3 centro=80", "colchon|dron|redondas|vol=-3", "colchon|coro|redondas|e=.5-1 vol=-5", "arpegio|piano|trap piano|e=.4-.8 vol=-5 oct=1", "contra|metales graves|metales golpe|e=.75-1", "melodia|caja de musica|misterio|e=0-.8"],
   variantes=[{"pistas": ["bajo|dron|redondas|vol=1", "colchon|cuerdas tremolo|redondas|vol=-2", "colchon|pad metal|redondas|vol=-6", "acordes|chelos|staccato 4|e=.6-1 vol=-2", "melodia|theremin|misterio|e=.2-1"], "acordes": ["Am | D#dim7 | Fm | Am"], "tono": "Am", "acorde_final": "Am"}])
_g("comedia", "Comedia", "Pizzicato, fagot y percusión traviesa; el silencio antes del chiste", "comedia, que dé risa, que de risa, risa, chistoso, chistosa, gracioso, graciosa, travieso, divertido, divertida, pizzicato, torpe, caricatura, cómica, comica, humor",
   bpm=(100, 112, 124), tono="C", esc="mayor", acordes=["C | G7 | C | G7", "C | A7 | D7 | G7", "C | F | F#dim7 | C G7"], kit="orquesta", bat="comedia", perfil="comedia", golpe="comedia", relleno="comedia", remate="x... X...", celdas="comedia", cadencia=True, silencio=1.0, espacio="sala", saltos=0.55,
   pistas=["bajo|pizzicato grave|comedia|vol=2", "acordes|pizzicato|comedia|vol=0", "acordes|acordeon|contratiempo|e=.7-1 vol=-8 dur=.3", "contra|metales|metales golpe|e=.8-1 vol=-3 dur=.4", "melodia|clarinete|comedia|doblar=xilofono"],
   variantes=[{"pistas": ["bajo|tuba|comedia|vol=0", "acordes|pizzicato|pizz|vol=0", "arpegio|marimba|pizz arpegio|e=.45-1 vol=-4", "melodia|fagot|comedia|doblar=flauta"], "acordes": ["Dm | A7 | Dm | A7"], "tono": "Dm", "esc": "menor_armonica"},
              {"pistas": ["bajo|contrabajo|comedia|vol=1", "acordes|ukulele|contratiempo|pan=-.3", "acordes|pizzicato|pizz alterno|pan=.3 vol=-2", "melodia|silbido|comedia|doblar=glockenspiel"], "acordes": ["F | C7 | F | C7"], "tono": "F"}])
_g("emotiva_piano", "Piano emotivo", "Piano íntimo con cuerdas que crecen", "emotiva, emotivo, emocional, triste, tristeza, piano, llorar, conmovedor, nostalgia, nostálgica, recuerdo, despedida, homenaje, melancólica, mama, mamá, día de las madres",
   bpm=(62, 70, 80), tono="C", esc="mayor", acordes=["Am | F | C | G", "C | G/B | Am | F", "F | C/E | Dm | G"], kit="orquesta", bat="nada", perfil="piano", golpe="suave", relleno="ninguno", remate="", celdas="emotiva", humano=0.9, espacio="catedral", silencio=0.0,
   pistas=["acordes|piano suave|piano emotivo|vol=0 vel=.8", "bajo|chelos|redondas|e=.45-1 vol=-4", "colchon|cuerdas lentas|redondas|e=.5-1 vol=-5", "colchon|violines lentos|redondas|e=.8-1 vol=-6 oct=1", "melodia|piano suave|emotiva|e=.15-1 doblar=violin"],
   variantes=[{"compas": "3/4", "celdas": "vals", "bpm": (78, 88, 98), "pistas": ["acordes|piano suave|piano vals|vel=.8", "bajo|contrabajo arco|redondas|e=.5-1 vol=-5", "colchon|cuerdas lentas|redondas|e=.45-1 vol=-5", "melodia|piano suave|vals|e=.15-1 doblar=chelo"], "acordes": ["Dm | Bb | F | C"], "tono": "Dm", "esc": "menor"},
              {"pistas": ["acordes|piano fieltro|piano emotivo 2|vel=.8", "bajo|chelos|redondas|e=.25-1 vol=-3", "colchon|pad calido|redondas|e=.3-1 vol=-9", "colchon|cuerdas lentas|redondas|e=.6-1 vol=-5", "melodia|piano fieltro|emotiva|e=.15-1 doblar=chelo"], "acordes": ["G | D/F# | Em | C"], "tono": "G"}])
_g("corporativa", "Corporativa", "Corporativa optimista: guitarra apagada, piano, palmas y campanas de guitarra", "corporativo, empresa, empresarial, negocio, presentación, startup, motivacional, motivadora, inspiradora, inspirador, éxito, equipo, oficina, institucional, confianza, inmobiliaria",
   bpm=(108, 116, 124), tono="D", esc="mayor", acordes=["D | A | Bm | G", "G | D | A | Bm"], kit="pop", bat="corporativa", perfil="pop", golpe="pop", relleno="pop", remate="x.x. X...", celdas="pop", bombeo=0.1, espacio="placa",
   pistas=["bajo|bajo electrico|corcheas|e=.4-1", "acordes|guitarra apagada|palm mute 8|pan=-.35", "acordes|piano pop|corporativa|vol=-1 e=.25-1", "arpegio|guitarra limpia|arpegio 8|e=.45-1 pan=.4 vol=-4", "colchon|cuerdas|redondas|e=.65-1 vol=-6", "melodia|glockenspiel|pop|e=.5-1 vol=-3 doblar=lead_suave"],
   variantes=[{"pistas": ["bajo|bajo sierra|corcheas|e=.4-1 vol=-1", "arpegio|pluck|arpegio 16|vol=-2", "acordes|piano pop|negras|vol=-1", "colchon|pad brillante|redondas|e=.4-1 vol=-8", "melodia|marimba|pop|e=.4-1 doblar=lead_suave"], "acordes": ["C | G | Am | F"], "tono": "C"}])
_g("ambient", "Ambient", "Texturas largas que respiran, sin prisa", "ambient, ambiental, meditación, meditacion, fondo, atmosférica, atmosferica, minimalista, agua, niebla",
   bpm=(60, 70, 80), tono="C", esc="lidia", acordes=["Cmaj9 | Em7 | Am9 | Fmaj9", "Cadd9 | D | Em7 | Cadd9"], kit="lofi", bat="ambient", perfil="ambient", golpe="suave", relleno="ninguno", remate="", celdas="ambient", humano=0.8, espacio="catedral", silencio=0.0,
   pistas=["bajo|bajo sub|redondas|e=.3-1 vol=-4", "colchon|pad calido|redondas|vol=0 n=4", "colchon|coro espacial|redondas|e=.4-1 vol=-6", "arpegio|piano fieltro|gotas|vol=-2", "arpegio|kalimba|gotas|e=.55-1 vol=-6 oct=1", "melodia|lead suave|ambient|e=.4-1 vol=-3"],
   variantes=[{"pistas": ["colchon|pad analogo|redondas|n=4", "colchon|cuerdas lentas|redondas|e=.4-1 vol=-4", "arpegio|arpa|arpegio amplio|vol=-3", "bajo|chelos|redondas|e=.4-1 vol=-5", "melodia|flauta|ambient|e=.4-1 vol=-3"], "acordes": ["Dmaj9 | F#m7 | Bm9 | Gmaj9"], "tono": "D"}])
_g("new_age", "New age", "Arpa, flauta y pads; sensación de spa", "new age, spa, masaje, yoga, relajación, relajacion, bienestar, zen, naturaleza, clínica, dental, piel, belleza suave",
   bpm=(66, 76, 86), tono="G", esc="mayor", acordes=["Gadd9 | Em7 | Cmaj7 | Dsus4", "G | D/F# | Em7 | Cadd9"], kit="orquesta", bat="ambient", perfil="ambient", golpe="suave", relleno="ninguno", remate="", celdas="lenta", humano=0.8, espacio="catedral", silencio=0.0,
   pistas=["bajo|contrabajo arco|redondas|e=.4-1 vol=-5", "arpegio|arpa|arpegio amplio|vol=0", "colchon|pad tibio|redondas|vol=-5", "arpegio|piano suave|gotas|e=.5-1 vol=-5", "colchon|cuerdas lentas|redondas|e=.6-1 vol=-7", "colchon|violines lentos|redondas|e=.7-1 vol=-9 oct=1", "melodia|flauta|lenta|e=.3-1 vol=-3 doblar=sax_soprano"],
   variantes=[{"pistas": ["arpegio|guitarra nylon|arpegio amplio", "colchon|pad halo|redondas|vol=-7", "bajo|bajo fretless|redondas|e=.4-1 vol=-4", "melodia|zampona|lenta|e=.3-1 doblar=violines"], "acordes": ["Am7 | Fmaj7 | Cmaj7 | G"], "tono": "Am", "esc": "dorica"}])
_g("clasica", "Orquestal clásica", "Orquesta clásica ligera con alberti, cuerdas y maderas", "clásica, clasica, orquesta, orquestal, sinfónica, sinfonica, mozart, museo, aristocrática, realeza, ópera, gala",
   bpm=(108, 120, 132), tono="C", esc="mayor", acordes=["C | G7 | C | G7", "C | Am | Dm G7 | C", "C F | C G7 | Am D7 | G7"], kit="orquesta", bat="nada", perfil="orquesta", golpe="orquesta", relleno="orquesta", remate="x.x. X...", celdas="clasica", cadencia=True, humano=0.6, espacio="sala_concierto",
   pistas=["bajo|chelos|negras|vol=0 dur=.5", "acordes|violas|alberti|vol=0 dur=.5", "acordes|pizzicato|negras|vol=-2", "acordes|clarinete|alberti|e=.8-1 vol=-5 dur=.5 n=3", "colchon|cornos|redondas|e=.65-1 vol=-6", "contra|metales epicos|metales golpe|e=.85-1 vol=-2", "melodia|violines|clasica|doblar=flauta"],
   variantes=[{"pistas": ["acordes|clavecin|alberti|vol=-1", "bajo|chelos|negras|dur=.6", "colchon|violas|redondas|e=.5-1 vol=-4", "melodia|violines|clasica|arm=terceras doblar=oboe"], "acordes": ["G | D7 | G | C D7"], "tono": "G"}])
_g("vals", "Vals", "Vals de salón con cuerdas y maderas", "vals, waltz, quinceañera, quince años, xv años, boda clásica, baile de salon, princesa, cuento",
   bpm=(150, 164, 180), compas="3/4", tono="G", esc="mayor", acordes=["G | G | D7 | D7 | D7 | D7 | G | G", "G | Em | Am | D7 | G | Em | D7 | G"], kit="orquesta", bat="vals", perfil="orquesta", golpe="orquesta", relleno="ninguno", remate="x.x.X.", celdas="vals", cadencia=True, espacio="sala_concierto",
   pistas=["bajo|pizzicato grave|vals bajo|vol=2", "acordes|violas|clasico vals|dur=.4", "acordes|arpa|clasico vals|e=.4-1 vol=-4", "colchon|cornos|redondas|e=.7-1 vol=-7", "melodia|violines|vals|doblar=flauta arm=octavas"],
   variantes=[{"pistas": ["bajo|contrabajo|vals", "acordes|piano|piano vals|vol=-1", "acordes|acordeon|charchetas vals|e=.5-1 vol=-5 dur=.4", "melodia|violin|vals|doblar=clarinete"], "acordes": ["Am | Am | E7 | E7 | E7 | E7 | Am | Am"], "tono": "Am", "esc": "menor_armonica"}])
_g("infantil", "Infantil", "Infantil con ukelele, xilófono y palmas", "infantil, niños, ninos, niñas, kinder, kínder, escuela, juguetes, bebé, bebe, tierno, tierna, mascotas, perritos, jardín de niños, cumpleaños, piñata",
   bpm=(108, 118, 130), tono="C", esc="mayor", acordes=["C | F | G | C", "C | Am | F | G"], kit="tropical", bat="infantil", perfil="comedia", golpe="comedia", relleno="comedia", remate="x.x. X...", celdas="infantil", cadencia=True, espacio="cuarto", saltos=0.45,
   pistas=["bajo|tuba|infantil|vol=-2", "acordes|ukulele|ukulele|pan=-.25", "acordes|pizzicato|contratiempo|e=.45-1 pan=.3 vol=-3", "arpegio|marimba|musica caja|e=.6-1 vol=-6", "melodia|xilofono|infantil|doblar=silbido"],
   variantes=[{"pistas": ["bajo|contrabajo|infantil", "acordes|toy piano|contratiempo|vol=-3", "acordes|guitarra nylon|folk rasgueo|e=.4-1 pan=-.3 vol=-3", "melodia|flauta dulce|infantil|arm=terceras doblar=glockenspiel"], "acordes": ["F | Bb | C | F"], "tono": "F"}])
_g("navidena", "Navideña", "Navideña original con cascabeles, celesta, cuerdas y metales", "navidad, navideño, navidena, navideña, villancico, santa, posada, invierno, nieve, regalos, diciembre, año nuevo, aguinaldo",
   bpm=(104, 116, 130), tono="C", esc="mayor", acordes=["C | F | G7 | C", "C | Am | Dm G7 | C", "F | C | D7 | G7"], kit="orquesta", bat="navidena", perfil="orquesta", golpe="orquesta", relleno="orquesta", remate="x.x. X...", celdas="villancico", cadencia=True, espacio="sala_concierto",
   pistas=["bajo|contrabajo|country|vol=1", "acordes|piano|contratiempo|vol=-2", "acordes|pizzicato|pizz|e=.3-1 vol=-3", "colchon|cuerdas|redondas|e=.45-1 vol=-5", "contra|metales|metales disco|e=.75-1 vol=-3", "melodia|celesta|villancico|arm=terceras doblar=violines"],
   variantes=[{"kit": "jazz", "bat": "swing", "swing": 0.6, "celdas": "swing", "bpm": (126, 138, 150), "pistas": ["bajo|contrabajo|walking|vol=1", "acordes|piano|charleston|n=4", "contra|metales|charleston|e=.7-1 vol=-3", "melodia|vibrafono|swing|doblar=metales"], "acordes": ["C6 | A7 | Dm7 | G7"], "percusion_extra": {"cascabeles": "x.x.x.x.x.x."}},
              {"pistas": ["arpegio|arpa|arpegio amplio|vol=-1", "bajo|chelos|redondas|vol=-3", "colchon|coro|redondas|vol=-3", "arpegio|caja de musica|musica caja|vol=-4", "melodia|violines|villancico|e=.4-1"], "acordes": ["G | Em | C | D7"], "tono": "G", "bat": "nada", "percusion_extra": {"cascabeles": "x... x... x... x..."}}])
_g("circo", "Circo", "Marcha de circo con órgano, tuba y platillos", "circo, payaso, payasos, feria antigua, cirquero, malabares, magia",
   bpm=(112, 124, 138), tono="C", esc="mayor", acordes=["C | C | G7 | G7 | G7 | G7 | C | C", "C | E7 | A7 | D7 | G7 | G7 | C | C"], kit="banda", bat="circo", perfil="comedia", golpe="orquesta", relleno="orquesta", remate="x.x. X...", celdas="circo", cadencia=True, espacio="sala", saltos=0.3,
   pistas=["bajo|tuba|circo|vol=1", "acordes|calliope|organo circo|vol=-3 dur=.4", "acordes|trombones|contratiempo|e=.5-1 vol=-4 dur=.35", "contra|metales|metales golpe|e=.8-1 vol=-2", "melodia|calliope|circo|doblar=piccolo"],
   variantes=[{"pistas": ["bajo|tuba|circo|vol=1", "acordes|acordeon|contratiempo|dur=.35", "acordes|clarinetes banda|contratiempo|e=.5-1 vol=-5 dur=.3", "melodia|piccolo|circo|doblar=trompetas"], "acordes": ["F | F | C7 | C7 | C7 | C7 | F | F"], "tono": "F"}])
_g("western", "Western", "Spaghetti western: silbido, guitarra con trémolo, galope y coro", "western, vaqueros, viejo oeste, oeste, duelo, desierto, pistolero, cowboy, spaghetti",
   bpm=(88, 98, 112), tono="Dm", esc="menor", acordes=["Dm | Dm | F | C", "Dm | Bb | C | Dm"], kit="orquesta", bat="western", perfil="epico", golpe="epico", relleno="orquesta", remate="x.xx X...", celdas="western", espacio="catedral", silencio=1.0,
   pistas=["bajo|contrabajo|western|vol=1", "acordes|guitarra folk|western|pan=-.3", "arpegio|guitarra western|western guitarra|e=0-.8 pan=.2", "colchon|coro|redondas|e=.65-1 vol=-5", "colchon|cuerdas|redondas|e=.5-1 vol=-7", "melodia|silbido western|western|doblar=trompeta_solista"],
   variantes=[{"bat": "galope", "bpm": (112, 122, 134), "pistas": ["bajo|contrabajo|galope|vol=0", "acordes|guitarra folk doble|galope", "colchon|cuerdas|redondas|e=.5-1 vol=-6", "contra|metales|metales golpe|e=.7-1 vol=-1", "melodia|guitarra western|western|doblar=trompetas"], "acordes": ["Am | G | F | E"], "tono": "Am"}])
_g("ocho_bits", "8-bit", "Consola retro: pulsos, triángulo y arpegios", "8-bit, 8bit, chiptune, retro videojuego, nintendo, arcade retro, pixel, pixeles, consola",
   bpm=(132, 146, 160), tono="C", esc="mayor", acordes=["C | G | Am | F", "Am | F | G | E"], kit="chip", bat="chip", perfil="chip", golpe="chip", relleno="chip", remate="x.x. X...", celdas="chip", humano=0.0, espacio="seco", saltos=0.45,
   pistas=["bajo|chip triangulo|chip|vol=2", "arpegio|chip pulso|chip arpegio|vol=-5", "acordes|chip fino|reggaeton stab|e=.6-1 vol=-8 n=2", "melodia|chip cuadrada|chip|arm=terceras"],
   variantes=[{"bat": "chip rapido", "bpm": (150, 164, 176), "pistas": ["bajo|chip triangulo|corcheas|vol=2", "arpegio|chip fino|chip arpegio|vol=-5", "melodia|chip pulso|chip|arm=octavas"], "acordes": ["Am | G | F | E"], "tono": "Am", "esc": "menor_armonica"}])
_g("videojuego_pelea", "Videojuego de pelea", "Juego de pelea: ostinato, guitarras, taikos y lead de arcade", "pelea, juego, videojuego, arcade, gamer, combate, boss, jefe final, lucha, lucha libre, arena, gaming, esports",
   bpm=(144, 152, 160), tono="Dm", esc="menor_armonica", acordes=["Dm | Bb | C | A", "Dm | C | Bb | A"], kit="pelea", bat="pelea", perfil="rock", golpe="pelea", relleno="rock", remate="x.x. X...", celdas="electro", humano=0.15, acorde_final="D", espacio="sala",
   pistas=["bajo|bajo sierra|pelea|vol=1", "acordes|guitarra metal|galope|e=.6-1 vol=-2 oct=-1", "acordes|cuerdas spiccato|ostinato|vol=-1 dur=.45", "arpegio|chip pulso|chip arpegio|e=.8-1 vol=-12", "acordes|metales epicos|epico metales|e=.8-1 vol=-3", "melodia|lead sierra|electro|arm=octavas doblar=metales"],
   variantes=[{"pistas": ["bajo|bajo fm|pelea|vol=1", "acordes|guitarra punk|punk|e=.55-1 vol=-2", "arpegio|arpegio sinte|arpegio 16|vol=-4", "colchon|coro|redondas|e=.7-1 vol=-8", "melodia|guitarra solista|electro|arm=terceras"], "acordes": ["Am | F | G | E"], "tono": "Am", "acorde_final": "A"}])
_g("deportiva", "Deportiva", "Himno deportivo: pisotones, palmas, metales y guitarra", "deporte, deportes, deportiva, deportivo, fútbol, futbol, gol, estadio, gimnasio, gym, crossfit, entrenamiento, box, boxeo, liga, equipo campeón, campeones",
   bpm=(112, 122, 134), tono="Em", esc="menor", acordes=["Em | C | G | D", "Em | G | D | A"], kit="rock", bat="deportiva", perfil="rock", golpe="pelea", relleno="rock", remate="x.xx X...", celdas="deportiva", espacio="sala",
   pistas=["bajo|bajo rock|deportiva|vol=0", "acordes|guitarra punk|rock abierto|e=.5-1 vol=-2", "acordes|metales|epico metales|e=.7-1 vol=-1", "acordes|cuerdas spiccato|spiccato|e=.35-1 vol=-4 dur=.5", "colchon|coro ah y oh|redondas|e=.8-1 vol=-7", "melodia|trompetas|deportiva|arm=terceras doblar=cornos"],
   variantes=[{"bat": "pisoton", "bpm": (84, 92, 100), "pistas": ["bajo|808|808 simple|vol=1", "acordes|guitarra ritmica rock|power redondas|e=.6-1 vol=-2", "acordes|metales graves|metales golpe|e=.5-1", "colchon|coro|redondas|e=.75-1 vol=-6", "melodia|cornos|deportiva|e=.4-1 doblar=trompetas"], "acordes": ["Am | F | C | G"], "tono": "Am"}])
_g("noticias", "Noticias", "Cortinilla de noticiero: cuerdas insistentes, metales y pulsos", "noticiero, noticia, informativo, urgente, última hora, ultima hora, elecciones, reportaje, periodismo",
   bpm=(116, 126, 136), tono="Dm", esc="menor", acordes=["Dm | Bb | C | Dm", "Dm | F | C | A"], kit="electro", bat="noticias", perfil="epico", golpe="epico", relleno="orquesta", remate="x.xx X...", celdas="noticias", espacio="sala", acorde_final="D",
   pistas=["bajo|bajo sierra|noticias|vol=0", "acordes|cuerdas spiccato|noticias|vol=0 dur=.5", "arpegio|marimba|ostinato 16|e=.3-1 vol=-6", "acordes|metales|metales golpe|e=.55-1", "colchon|pad brillante|redondas|e=.4-1 vol=-10", "melodia|cornos|noticias|e=.45-1 doblar=trompetas"],
   variantes=[{"pistas": ["bajo|bajo synthwave|noticias|vol=0", "arpegio|arpegio sinte|arpegio 16|vol=-3", "acordes|piano pop|noticias|vol=-2", "acordes|cuerdas|pulso 8|e=.5-1 vol=-4 dur=.5", "melodia|metales|noticias|e=.5-1"], "acordes": ["Am | F | G | Am"], "tono": "Am", "acorde_final": "A"}])
_g("sensual", "Sensual", "Sensual y lento: bajo redondo, rhodes, sax y aro", "sensual, seductora, seductor, sexy, erótica, lencería, r&b, rnb, soul, noche, velas, perfume intimo",
   bpm=(72, 82, 92), tono="Am", esc="dorica", acordes=["Am9 | Dm9 | Fmaj7 | E7#9", "Dm9 | G13 | Cmaj9 | E7#9"], kit="lofi", bat="sensual", perfil="dub", golpe="suave", relleno="jazz", remate="", celdas="sensual", swing=0.12, humano=0.65, espacio="placa", silencio=0.5,
   pistas=["bajo|bajo fretless|sensual|vol=2", "acordes|rhodes|sensual|n=5", "acordes|guitarra funk|funk 2|e=.55-1 pan=-.4 vol=-8 n=3 tras=5", "colchon|pad calido|redondas|e=.4-1 vol=-8", "melodia|sax tenor|sensual|e=.3-1"],
   variantes=[{"pistas": ["bajo|bajo sub|sensual|vol=2", "acordes|piano electrico 80|sensual|n=5", "colchon|cuerdas lentas|redondas|e=.5-1 vol=-7", "melodia|guitarra limpia|sensual|e=.3-1 doblar=trompeta_con_sordina"], "acordes": ["Cm9 | Fm9 | Abmaj7 | G7#9"], "tono": "Cm"}])
_g("misterio", "Misterio", "Misterio con celesta, pizzicato, clarinete y contrabajo", "misterioso, misteriosa, enigma, secreto, escape room, magico oscuro, acertijo, bosque",
   bpm=(84, 94, 106), tono="Em", esc="menor_armonica", acordes=["Em | C | Am | B7", "Em | F | Em | B7"], kit="orquesta", bat="misterio", perfil="orquesta", golpe="suave", relleno="ninguno", remate="x... X...", celdas="misterio", espacio="sala_concierto", silencio=1.0, saltos=0.5,
   pistas=["bajo|pizzicato grave|comedia|vol=2", "arpegio|celesta|trap arpegio|vol=-2", "acordes|pizzicato|pizz|e=.45-1 vol=-2", "colchon|violines tremolo|redondas|e=.5-1 vol=-8", "colchon|chelos|redondas|e=.35-1 vol=-6", "melodia|clarinete|misterio|e=.3-1 doblar=flauta"],
   variantes=[{"pistas": ["bajo|contrabajo|comedia|vol=1", "arpegio|arpa|arpegio 8|vol=-1", "acordes|vibrafono|redondas|e=.3-1 vol=-5", "colchon|pad oscuro|redondas|vol=-9", "melodia|fagot|misterio|e=.3-1 doblar=celesta"], "acordes": ["Am | Dm | F | E7"], "tono": "Am"}])
_g("espias", "Espías", "Espías: bajo cromático, guitarra surf, bongós y metales con sordina", "espía, espia, espías, espias, agente secreto, agente, como película de espías, robo, atraco, infiltrado, casino, gato sigiloso",
   bpm=(116, 128, 140), tono="Em", esc="menor_armonica", acordes=["Em | Em | C7 | B7", "Em | Em6 | C7 | B7"], kit="jazz", bat="espias", perfil="jazz", golpe="jazz", relleno="jazz", remate="x..x X...", celdas="swing", swing=0.6, humano=0.6, espacio="sala", acorde_final="Em6", silencio=1.0,
   pistas=["bajo|contrabajo|espias|vol=2", "acordes|vibrafono|charleston|vol=-5", "acordes|guitarra surf|blues|e=0-.75 pan=.3 vol=-2", "contra|metales|espias|e=.55-1 vol=0", "melodia|guitarra surf|swing|e=.3-1 doblar=trompeta_con_sordina"],
   variantes=[{"pistas": ["bajo|bajo electrico|espias|vol=2", "acordes|organo reggae|charleston|vol=-4", "contra|metales|charleston|e=.6-1", "melodia|sax tenor|swing|e=.3-1 doblar=flauta"], "acordes": ["Am | Am | F7 | E7"], "tono": "Am", "acorde_final": "Am6"}])
_g("espacial", "Espacial", "Espacial: arpegios, pads enormes y pulso futurista", "espacio, espacial, galaxia, ciencia ficción, ciencia ficcion, scifi, sci-fi, astronauta, nave, futuro, inteligencia artificial, ia, robot, alien",
   bpm=(92, 104, 116), tono="Am", esc="lidia", acordes=["Am | F | C | Em", "Fmaj7 | G | Am | Em"], kit="electro", bat="espacial", perfil="electro", golpe="electro", relleno="electro", remate="x... X...", celdas="synthwave", humano=0.1, bombeo=0.2, espacio="catedral", filtro_build=True,
   pistas=["bajo|bajo synthwave|synthwave|vol=0 e=.4-1", "bajo|dron|redondas|e=0-.4 vol=-3", "arpegio|arpegio sinte|arpegio 16|vol=-3", "colchon|pad brillante|redondas|vol=-3", "colchon|coro espacial|redondas|e=.6-1 vol=-6", "melodia|theremin|synthwave|e=.35-1 doblar=lead_sierra"],
   variantes=[{"pistas": ["bajo|reese|redondas|vol=0", "arpegio|cristal fm|trance arpegio|vol=-4", "colchon|pad analogo|redondas|vol=-2", "colchon|cuerdas lentas|redondas|e=.6-1 vol=-6", "melodia|lead suave|synthwave|e=.4-1 doblar=cornos"], "acordes": ["Dm | Bb | F | C"], "tono": "Dm", "esc": "dorica"}])
_g("hawaiana", "Hawaiana", "Ukelele, guitarra deslizada y percusión de playa", "hawaiana, hawaii, hawái, surf, isla, coco, piña, tiki",
   bpm=(100, 110, 120), tono="C", esc="mayor", acordes=["C | F | G7 | C", "C | Am | Dm | G7"], kit="tropical", bat="bossa", perfil="acustico", golpe="suave", relleno="bossa", remate="x.x. X...", celdas="reggae", cadencia=True, espacio="cuarto",
   pistas=["bajo|contrabajo|country", "acordes|ukulele|ukulele|pan=-.25", "acordes|guitarra nylon|arpegio guitarra|e=.4-1 pan=.3 vol=-3", "colchon|steel drum|redondas|e=.7-1 vol=-10", "melodia|pedal steel|reggae|doblar=marimba"],
   variantes=[{"pistas": ["bajo|contrabajo|folk", "acordes|ukulele|contratiempo|pan=-.25", "arpegio|marimba|musica caja|e=.4-1 pan=.3 vol=-4", "melodia|silbido|reggae|doblar=steel_drum"], "acordes": ["G | C | D7 | G"], "tono": "G"}])
_g("andina", "Andina", "Charango, quena, zampoñas y bombo", "andina, andino, peru, perú, bolivia, inca, montaña, sierra, llama, condor",
   bpm=(96, 106, 118), tono="Am", esc="pentatonica_menor", acordes=["Am | G | F | G", "Am | C | G | Am"], kit="tropical", bat="folk pisada", perfil="acustico", golpe="suave", relleno="ninguno", remate="x.x. X...", celdas="pop", espacio="sala",
   pistas=["bajo|guitarra nylon|corcheas|oct=-1", "acordes|charango|folk rasgueo|pan=-.3", "acordes|guitarra nylon|rumba|e=.5-1 pan=.35 vol=-4 tras=5 n=4", "melodia|quena|pop|arm=terceras doblar=zampona"],
   variantes=[{"pistas": ["bajo|contrabajo|folk", "acordes|charango|arpegio 16|pan=-.3", "acordes|guitarra nylon|folk rasgueo|pan=.3 vol=-3", "melodia|zampona|pop|doblar=quena"], "acordes": ["Em | G | D | Em"], "tono": "Em"}])
_g("arabe", "Árabe", "Oriente medio: escala frigia mayor, ney, percusión y cuerdas", "arabe, árabe, oriental, desierto arabe, egipto, medio oriente, danza del vientre, kebab, turco",
   bpm=(92, 102, 114), tono="D", esc="frigia_mayor", acordes=["D | D | Eb | D", "D | Eb | Cm | D"], kit="tropical", bat="afrobeats", perfil="tropical", golpe="epico", relleno="tropical", remate="x..x X...", celdas="flamenco", espacio="sala", acorde_final="D",
   pistas=["bajo|contrabajo|flamenco|vol=1", "acordes|sitar|ostinato|vol=-3 pan=.3", "colchon|cuerdas|redondas|e=.5-1 vol=-6", "acordes|cuerdas spiccato|reggaeton stab|e=.6-1 vol=-5 dur=.5", "melodia|ney|flamenco|doblar=violines"],
   variantes=[{"pistas": ["bajo|dron|redondas|vol=-3", "acordes|guitarra flamenca|rumba|pan=-.3", "colchon|cuerdas|redondas|e=.6-1 vol=-7", "melodia|violin huasteco|flamenco|doblar=ney"], "acordes": ["A | Bb | A | Gm"], "tono": "A", "acorde_final": "A"}])


# ------------------------------------------------------------------ lectura
def _opciones(txt: str) -> dict:
    o = {}
    for par in txt.split():
        k, _, v = par.partition("=")
        if k == "e":
            a, _, b = v.partition("-")
            o["energia"] = [float(a or 0), float(b or 1)]
        elif k in ("arm", "doblar"):
            o[k] = v.replace("_", " ") if k == "doblar" else (v if v in ("terceras", "sextas", "octavas", "bloque") else "")
        else:
            try:
                o[k] = float(v)
            except ValueError:
                continue
    return o


def pista(txt: str) -> dict:
    p = (txt.split("|") + ["", "", "", ""])[:4]
    return {"papel": p[0], "instrumento": p[1], "patron": p[2], **_opciones(p[3])}


def receta(clave: str, variante: int | None = None) -> dict:
    """Receta completa (copia) del género con la variante pedida (0 = base)."""
    g = copy.deepcopy(GENEROS[clave])
    vs = g.pop("variantes")
    n = len(vs) + 1
    v = 0 if variante is None else int(variante) % n
    if v:
        g.update(vs[v - 1])
    g["variante"] = v
    g["n_variantes"] = n
    g["pistas"] = [pista(p) for p in g["pistas"]]
    return g


def lista() -> list:
    return list(GENEROS)
