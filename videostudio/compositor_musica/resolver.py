# -*- coding: utf-8 -*-
"""Del español natural al género: «algo tropical para una taquería», «elegante», «que dé risa», «como película de espías»."""
from __future__ import annotations

import difflib

from . import recetas as G
from .instrumentos import normal

# frases que mandan sobre todo lo demás (los estilos de siempre y pedidos comunes)
DIRECTOS = {"energetica": "pop", "epica": "epica", "juego": "videojuego_pelea", "alegre": "pop", "suave": "lofi", "tecno": "techno", "lo fi": "lofi",
            "hip hop": "boom_bap", "ochentera": "synthwave", "afrobeats amapiano": "afrobeats", "country folk": "country", "piano triste": "emotiva_piano",
            "musica clasica": "clasica", "de espias": "espias", "pelicula de espias": "espias", "pelicula de terror": "terror", "pelicula de miedo": "terror",
            "pelicula de accion": "epica", "pelicula de vaqueros": "western", "ciencia ficcion": "espacial", "estilo mexicano": "mariachi", "muy mexicano": "mariachi",
            "de novela": "bolero", "telenovela": "bolero", "cumbia sonidera": "cumbia_sonidera", "trap latino": "trap_latino", "deep house": "deep_house",
            "latin trap": "trap_latino", "r b": "sensual", "dia de muertos": "mariachi", "dia del padre": "banda", "dia de la madre": "emotiva_piano", "dia de las madres": "emotiva_piano",
            "san valentin": "bolero", "14 de febrero": "bolero", "fin de ano": "navidena", "buen fin": "disco", "black friday": "house", "oferta": "pop", "promocion": "pop", "rebajas": "disco",
            "ferreteria": "corporativa", "pintura": "pop", "construccion": "rock", "albaniles": "norteno", "constructora": "corporativa", "hospital": "new_age", "doctor": "corporativa",
            "restaurante mexicano": "mariachi", "tacos": "cumbia", "mariscos": "banda", "pizzeria": "swing", "sushi": "city_pop", "hamburguesas": "rock", "panaderia": "folk", "cafe": "bossa_nova",
            "barberia": "boom_bap", "estetica": "deep_house", "veterinaria": "infantil", "floreria": "vals", "abogados": "corporativa", "banco": "corporativa", "app": "corporativa",
            "software": "corporativa", "moda": "deep_house", "tenis": "trap", "cerveza": "cumbia", "lujoso": "deep_house", "tierna": "infantil", "rapida": "drum_and_bass", "lenta": "emotiva_piano"}
DIRECTOS["pizzeria"] = "tango"
VACIAS = set("de del la el los las un una unos unas para que como con en y o a algo musica musical tipo estilo estilo genero cancion tema pista fondo video muy mas bien "
             "quiero ponle haz dame sea suene suena onda asi me mi mis tu su por al lo le pelicula peli ambiente".split())


def _tabla():
    t = []
    for k, g in G.GENEROS.items():
        t.append((normal(k), k, 1.0))
        t.append((normal(g["nombre"]), k, 1.0))
        for a in g["alias"]:
            t.append((normal(a), k, 0.9))
    for f, k in DIRECTOS.items():
        if k in G.GENEROS or k == "swing":
            t.append((normal(f), "jazz_swing" if k == "swing" else k, 0.97))
    return t


_TABLA = None


def resolver(texto) -> dict:
    """{'genero', 'nombre', 'confianza' 0..1, 'alternativas': [(genero, confianza)]}. Nunca falla: si no entiende, pop con confianza baja."""
    global _TABLA
    if _TABLA is None:
        _TABLA = _tabla()
    n = normal(texto if isinstance(texto, (str, int, float)) else "")[:300]
    pts: dict = {}
    if n:
        rel = f" {n} "
        palabras = [w for w in n.split() if w not in VACIAS]
        for frase, k, peso in _TABLA:
            if not frase:
                continue
            if frase == n or (palabras and frase == " ".join(palabras)):
                s = peso
            elif f" {frase} " in rel:
                largo = len(frase.split())
                s = peso * min(0.96, 0.7 + 0.1 * largo + 0.01 * min(10, len(frase)) + (0.12 if peso == 1.0 else 0.0))
                pos = rel.find(f" {frase} ") / max(1, len(rel))
                s -= 0.06 * pos                       # lo primero que se dice pesa un poco más
            else:
                continue
            a = pts.get(k, 0.0)
            pts[k] = max(a, s) + (0.02 if a else 0.0)
        if not pts:
            for w in palabras:
                if len(w) < 4:
                    continue
                for frase, k, peso in _TABLA:
                    for fw in frase.split():
                        if len(fw) < 4:
                            continue
                        if fw[:5] == w[:5] and len(w) >= 5:
                            pts[k] = max(pts.get(k, 0), 0.62 * peso)
                        else:
                            r = difflib.SequenceMatcher(None, w, fw).ratio() if abs(len(w) - len(fw)) <= 3 and w[0] == fw[0] else 0
                            if r >= 0.8:
                                pts[k] = max(pts.get(k, 0), 0.6 * peso * r)
    orden = sorted(((min(1.0, v), k) for k, v in pts.items()), key=lambda x: -x[0])
    if not orden:
        return {"genero": "pop", "nombre": G.GENEROS["pop"]["nombre"], "confianza": 0.2, "alternativas": []}
    c, k = orden[0]
    return {"genero": k, "nombre": G.GENEROS[k]["nombre"], "confianza": round(c, 2), "alternativas": [(b, round(a, 2)) for a, b in orden[1:4]]}
