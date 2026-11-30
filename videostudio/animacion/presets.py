# -*- coding: utf-8 -*-
"""Presets de un clic: cada uno devuelve una escena `deveyes/escena@1` lista para usar (y editar).

    from videostudio.animacion.presets import crear
    esc = crear("logo_cae", logo="C:/…/logo.png", dur=4)
"""
from __future__ import annotations

import math
import os

from .escena import FORMATO

FUENTE_TITULO = r"C:\Windows\Fonts\seguibl.ttf"


def _base(ancho, alto, dur, semilla=1, **extra):
    return {"formato": FORMATO, "ancho": ancho, "alto": alto, "duracion": dur, "semilla": semilla,
            "recursos": {}, "actores": [], **extra}


def _texto_actor(id_, texto, x, y, tamano=150, color="#FFFFFF", **kw):
    return {"id": id_, "tipo": "texto", "x": x, "y": y,
            "params": {"texto": texto, "tamano": tamano, "color": color, "fuente": "Segoe UI Black", **kw}}


# ------------------------------------------------------------------ 1. logo que cae y rebota
def logo_cae(ancho=1920, alto=1080, dur=4.0, logo=None, ancho_logo=720, suelo=None, rebote=0.55, chispas=True,
             semilla=1, **_):
    esc = _base(ancho, alto, dur, semilla)
    suelo = suelo if suelo is not None else alto * 0.5 + ancho_logo * 0.18
    esc["fisica"] = {"gravedad": 3200, "suelo": suelo, "paredes": False}
    if logo:
        esc["recursos"]["logo"] = logo
        act = {"id": "logo", "tipo": "imagen", "params": {"src": "logo", "ancho": ancho_logo}}
    else:
        act = _texto_actor("logo", "LOGO", 0, 0, 200, "#FFD23F")
    act.update(x=ancho / 2, y=-alto * 0.35, rot=-6, comportamientos=[
        {"tipo": "fisica", "rebote": rebote, "friccion": 0.4, "vel": [0, 600], "giro": 14},
        {"tipo": "squash", "fuerza": 0.22, "dur": 0.4},
        {"tipo": "llegar", "en": dur * 0.62, "dur": 0.5, "rot": 0, "ease": "atras"},
    ])
    esc["actores"].append(act)
    if chispas:
        esc["actores"].append({"id": "polvo", "tipo": "particulas", "z": -1,
                               "params": {"preset": "chispas", "al_impacto": "logo", "n_impacto": 30, "angulo": -90,
                                          "dispersion": 160, "velocidad": 1000, "area": ancho_logo * 0.3, "area_y": 0.05},
                               "comportamientos": [{"tipo": "seguir", "objetivo": "logo", "retardo": 0,
                                                    "offset": [0, ancho_logo * 0.12]}]})
    esc["camara"] = {"comportamientos": [{"tipo": "shake", "impactos": "logo", "fuerza": 26, "caida": 7}]}
    return esc


# ------------------------------------------------------------------ 2. monedas que explotan al beat
def monedas_beat(ancho=1920, alto=1080, dur=5.0, bpm=None, primer_beat=0.0, sprite=None, hoja=None, cada=1, n=16,
                 semilla=2, ritmo=None, suelo=None, **_):
    esc = _base(ancho, alto, dur, semilla)
    if ritmo or bpm:        # sin ritmo propio: dentro de un plan se usa la rejilla de beats de la música
        esc["ritmo"] = ritmo or {"bpm": bpm, "primer_beat": primer_beat}
    suelo = suelo if suelo is not None else alto - 70
    params = {"preset": "monedas", "disparos": {"al_beat": True, "cada": cada, "n": n}, "suelo": suelo,
              "velocidad": 1250, "dispersion": 100, "tamano": 46, "vida": 2.4, "rebote": 0.5}
    if sprite:
        esc["recursos"]["moneda"] = sprite
        params["sprite"] = "moneda"
        if hoja:
            params["hoja"] = hoja          # {columnas, fps}: moneda girando con su propia animación
    for i, x in enumerate((ancho * 0.25, ancho * 0.75)):
        esc["actores"].append({"id": f"cofre{i}", "tipo": "particulas", "x": x, "y": suelo - 20,
                               "params": {**params, "semilla": i, "angulo": -90 + (15 if i == 0 else -15)}})
    esc["actores"].append({"id": "brillo", "tipo": "particulas", "x": ancho / 2, "y": alto * 0.55,
                           "params": {"preset": "estrellas", "disparos": {"al_beat": True, "cada": cada * 2, "n": 14},
                                      "velocidad": 520, "area": 300}})
    esc["camara"] = {"comportamientos": [{"tipo": "pulso", "escala": 0.03, "cada": cada}]}
    return esc


# ------------------------------------------------------------------ 3. personaje que salta por una ruta
def personaje_ruta(ancho=1920, alto=1080, dur=5.0, sprite=None, hoja=None, alto_personaje=150, saltos=4,
                   altura=220, pixelado=True, pivote=None, semilla=3, **_):
    esc = _base(ancho, alto, dur, semilla)
    y0 = alto * 0.78
    xs = [ancho * (0.1 + 0.8 * i / saltos) for i in range(saltos + 1)]
    ys = [y0 - (i % 2) * 90 for i in range(saltos + 1)]
    d = f"M{xs[0]:.0f} {ys[0]:.0f}"
    largos = []
    for i in range(1, saltos + 1):
        cx = round((xs[i - 1] + xs[i]) / 2)
        cy = round(min(ys[i - 1], ys[i]) - altura * 2)   # control de la cuadrática: la cima queda a `altura`
        x0, y0, x1, y1 = round(xs[i - 1]), round(ys[i - 1]), round(xs[i]), round(ys[i])
        d += f" Q{cx} {cy} {x1} {y1}"
        pts = [((1 - u) ** 2 * x0 + 2 * (1 - u) * u * cx + u * u * x1, (1 - u) ** 2 * y0 + 2 * (1 - u) * u * cy + u * u * y1)
               for u in (k / 64 for k in range(65))]
        largos.append(sum(math.dist(a, b) for a, b in zip(pts, pts[1:])))
    t0, t1 = 0.3, dur - 0.6
    acum, aterrizajes = 0.0, []
    for L in largos:            # la ruta va a velocidad constante: cada aterrizaje cae en su fracción de largo
        acum += L
        aterrizajes.append(round(t0 + (t1 - t0) * acum / sum(largos), 3))
    # plataformas
    for i, (x, y) in enumerate(zip(xs, ys)):
        esc["actores"].append({"id": f"plat{i}", "tipo": "forma", "x": x, "y": y + 12, "z": -2,
                               "params": {"forma": "rect", "ancho": 170, "alto": 24, "esquinas": 8,
                                          "relleno": "#2B2F4A", "borde": "#FFD23F", "grosor": 4},
                               "comportamientos": [{"tipo": "aparecer", "en": 0.05 * i, "modo": "pop", "dur": 0.35}]})
    if sprite:
        esc["recursos"]["heroe"] = sprite
        pj = {"id": "heroe", "tipo": "sprite", "params": {"src": "heroe", "alto": alto_personaje, "pixelado": pixelado}}
        if hoja:
            pj["params"]["hoja"] = hoja
        pj["pivote"] = pivote or [0.5, 1.0]      # los pies (en hojas con aire abajo, p. ej. [0.5, 0.7])
    else:
        pj = {"id": "heroe", "tipo": "forma", "pivote": [0.5, 1.0],
              "params": {"forma": "rect", "ancho": 90, "alto": 120, "esquinas": 18, "relleno": "#FF3366",
                         "borde": "#0A0A14", "grosor": 6}}
    # la ruta se recorre con velocidad por tramos: un salto por tramo (ease suave dentro de cada salto)
    pj["comportamientos"] = [
        {"tipo": "ruta", "d": d, "inicio": t0, "dur": t1 - t0, "ease": "lineal"},
        {"tipo": "squash", "en": aterrizajes, "fuerza": 0.28, "dur": 0.35},
    ]
    esc["actores"].append(pj)
    esc["actores"].append({"id": "polvo", "tipo": "particulas", "z": -1,
                           "params": {"preset": "humo", "tasa": 0, "rafagas": [{"t": t, "n": 7} for t in aterrizajes],
                                      "velocidad": 160, "dispersion": 140, "angulo": -90, "tamano": 30, "vida": 0.9,
                                      "area": 40, "area_y": 0.1},
                           "comportamientos": [{"tipo": "seguir", "objetivo": "heroe", "retardo": 0}]})
    esc["camara"] = {"comportamientos": [{"tipo": "shake", "en": aterrizajes, "fuerza": 8, "caida": 10}]}
    return esc


# ------------------------------------------------------------------ 4. firma animada
def firma_animada(ancho=1920, alto=1080, dur=4.0, trazos=None, svg=None, ancho_firma=900, color="#F4F4F8",
                  brillo=True, subrayado=True, semilla=4, **_):
    esc = _base(ancho, alto, dur, semilla)
    t_firma = max(1.0, dur - 1.4)
    p = {"ancho": ancho_firma, "color": color, "brillo": brillo, "dur": t_firma, "inicio": 0.2, "grosor": 1.0}
    if trazos is not None:
        if isinstance(trazos, str):
            esc["recursos"]["firma"] = trazos
            p["trazos"] = "firma"
        else:
            p["trazos"] = trazos
    elif svg:
        p["svg"] = svg
    esc["actores"].append({"id": "firma", "tipo": "firma", "x": ancho / 2, "y": alto / 2, "params": p})
    if subrayado:
        esc["actores"].append({"id": "linea", "tipo": "forma", "x": ancho / 2, "y": alto / 2 + 150,
                               "params": {"forma": "trazo", "d": f"M0 10 Q {ancho_firma * 0.5:.0f} -12 {ancho_firma * 0.9:.0f} 6",
                                          "borde": color, "grosor": 5,
                                          "dibujar": {"desde": t_firma + 0.15, "dur": 0.5, "ease": "cubica_salida"}}})
        esc["actores"].append({"id": "destellos", "tipo": "particulas", "x": ancho / 2 + ancho_firma * 0.4, "y": alto / 2 + 150,
                               "params": {"preset": "estrellas", "rafagas": [{"t": t_firma + 0.6, "n": 16}], "velocidad": 300}})
    return esc


# ------------------------------------------------------------------ 5. texto que se arma con física
def _anchos_letras(texto, tamano, fuente=FUENTE_TITULO):
    try:
        from PIL import ImageFont
        f = ImageFont.truetype(fuente, tamano)
        return [f.getlength(c) for c in texto]
    except Exception:
        return [tamano * (0.35 if c == " " else 0.66) for c in texto]


def texto_fisica(ancho=1920, alto=1080, dur=5.0, texto="¡GAME ON!", tamano=180, color="#FFD23F", armar=None,
                 suelo=None, y=None, semilla=5, **_):
    import random
    rnd = random.Random(semilla)            # solo para diseñar la escena (el render no usa azar externo)
    esc = _base(ancho, alto, dur, semilla)
    esc["fisica"] = {"gravedad": 2600, "suelo": suelo if suelo is not None else alto - 60, "paredes": True}
    y = y if y is not None else alto / 2
    ws = _anchos_letras(texto, tamano)
    total = sum(ws)
    x = ancho / 2 - total / 2
    armar = armar if armar is not None else min(dur - 1.2, 2.4)
    for i, (c, w) in enumerate(zip(texto, ws)):
        cx = x + w / 2
        x += w
        if c.strip() == "":
            continue
        a = _texto_actor(f"l{i}", c, rnd.uniform(ancho * 0.15, ancho * 0.85), -150 - rnd.uniform(0, 500), tamano, color,
                         borde=10, sombra=True)
        a["rot"] = rnd.uniform(-40, 40)
        a["t_in"] = round(i * 0.06, 3)
        a["comportamientos"] = [
            {"tipo": "fisica", "rebote": 0.35, "friccion": 0.5, "densidad": 1, "vel": [rnd.uniform(-200, 200), 0],
             "giro": rnd.uniform(-180, 180), "escala_caja": 0.95},
            {"tipo": "llegar", "en": round(armar + i * 0.035, 3), "dur": 0.7, "x": round(cx, 1), "y": y, "rot": 0,
             "ease": "atras"},
            {"tipo": "disparador", "en": [round(armar + 0.9, 3)], "accion": "pulso", "escala": 0.25, "dur": 0.45},
        ]
        esc["actores"].append(a)
    esc["camara"] = {"comportamientos": [{"tipo": "shake", "en": [round(armar + 0.75, 3)], "fuerza": 14, "caida": 8}]}
    return esc


# ------------------------------------------------------------------ 6. confeti de victoria
def confeti_victoria(ancho=1920, alto=1080, dur=5.0, texto="¡VICTORIA!", tamano=210, color="#FFD23F", y=None,
                     semilla=6, **_):
    y = y if y is not None else alto * 0.45
    esc = _base(ancho, alto, dur, semilla)
    for i, (x, ang) in enumerate(((ancho * 0.04, -62), (ancho * 0.96, -118))):
        esc["actores"].append({"id": f"canon{i}", "tipo": "particulas", "x": x, "y": alto + 20, "z": 2,
                               "params": {"preset": "confeti", "rafagas": [{"t": 0.25, "n": 160}, {"t": 1.4, "n": 90}],
                                          "angulo": ang, "dispersion": 32, "velocidad": 2100, "semilla": i}})
    esc["actores"].append({"id": "lluvia", "tipo": "particulas", "x": ancho / 2, "y": -40, "z": 1,
                           "params": {"preset": "confeti", "tasa": 40, "desde": 0.8, "angulo": 90, "dispersion": 40,
                                      "velocidad": 150, "gravedad": 300, "area": ancho / 2, "area_y": 0.02, "vida": 4.5}})
    t = _texto_actor("titulo", texto, ancho / 2, y, tamano, color, borde=14)
    t["comportamientos"] = [{"tipo": "aparecer", "en": 0.2, "modo": "pop", "dur": 0.55},
                            {"tipo": "pulso", "al_beat": False, "en": [0.9, 1.4, 1.9, 2.4, 2.9, 3.4], "escala": 0.06},
                            {"tipo": "flotar", "amplitud": 10, "periodo": 2.2}]
    esc["actores"].append(t)
    esc["actores"].append({"id": "chispa", "tipo": "particulas", "x": ancho / 2, "y": y, "z": 3,
                           "params": {"preset": "estrellas", "rafagas": [{"t": 0.3, "n": 40}], "velocidad": 900, "area": 200}})
    esc["camara"] = {"comportamientos": [{"tipo": "shake", "en": [0.25], "fuerza": 16, "caida": 6},
                                         {"tipo": "zoom", "de": 1.08, "a": 1.0, "desde": 0.2, "dur": 0.8, "ease": "cubica_salida"}]}
    return esc


def _escena_compuesta(preset, ancho=1920, alto=1080, dur=10.0, estilo=None, semilla=None, dialogos=None, **_):
    """Escena del compositor (videostudio/animacion/compositor.py) con personajes de relleno (siluetas); los
    personajes, el fondo y los textos se cambian después en el inspector o con un guion completo."""
    from .compositor import componer, guion_ejemplo
    g = guion_ejemplo(preset)
    g.update(blips=False, musica="ninguna", dur=dur)
    if estilo:
        g["estilo"] = estilo
    if dialogos:
        g["dialogos"] = dialogos
    esc = componer(g, ancho=ancho, alto=alto, dur=dur, semilla=semilla)["escena"]
    esc.pop("informe", None)
    return esc


def dialogo(**kw):
    return _escena_compuesta("dialogo", **kw)


def escena_romantica(**kw):
    return _escena_compuesta("romantica", **{"dur": 16.0, **kw})


PRESETS = {
    "dialogo": (dialogo, "Diálogo", "Dos personajes platican con globos que se escriben letra por letra."),
    "escena_romantica": (escena_romantica, "Escena romántica", "Atardecer, globos elegantes, se acercan y salen corazones."),
    "logo_cae": (logo_cae, "Logo que cae y rebota", "El logo cae con física, rebota con squash, chispas y sacudida."),
    "monedas_beat": (monedas_beat, "Monedas que explotan al beat", "Ráfagas de monedas pixel art en cada beat."),
    "personaje_ruta": (personaje_ruta, "Personaje que salta por una ruta", "Un sprite salta de plataforma en plataforma."),
    "firma_animada": (firma_animada, "Firma animada", "La firma se dibuja trazo a trazo con brillo en la punta."),
    "texto_fisica": (texto_fisica, "Texto que se arma con física", "Las letras caen, chocan y luego se ordenan."),
    "confeti_victoria": (confeti_victoria, "Confeti de victoria", "Cañones de confeti y un título que salta."),
}


def lista() -> list[dict]:
    return [{"id": k, "nombre": v[1], "descripcion": v[2]} for k, v in PRESETS.items()]


def crear(nombre: str, **params) -> dict:
    if nombre not in PRESETS:
        import difflib
        s = difflib.get_close_matches(nombre, list(PRESETS), n=1)
        raise KeyError(f"el preset '{nombre}' no existe" + (f" (¿quisiste decir '{s[0]}'?)" if s else ""))
    return PRESETS[nombre][0](**params)
