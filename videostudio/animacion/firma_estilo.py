# -*- coding: utf-8 -*-
"""Firma DESCRITA: "firma rápida y elegante con rúbrica al final, tinta dorada, que brille la punta" →
opciones del actor `firma` + extras (rúbrica, subrayado, sello, destellos) + sonido de pluma sincronizado.

    from videostudio.animacion import firma_estilo as FE
    FE.interpretar("trazo lento como pluma fuente, tinta azul, subrayado al terminar")
    r = FE.escena(texto="Carlos M.", descripcion="...", ancho=1920, alto=1080)   # o trazos=/imagen=/svg=
    r["escena"], r["sonidos"], r["opciones"], r["entendido"]
"""
from __future__ import annotations

import math
import os
import re
import tempfile

from . import sonidos as S
from .escena import FORMATO

COLORES = {"dorad": ("#D4A017", ["#8C6A12", "#F5D77A", "#B8860B"]), "oro": ("#D4A017", ["#8C6A12", "#F5D77A", "#B8860B"]),
           "platead": ("#C0C4CC", ["#8A8F98", "#F2F4F7", "#9AA0A6"]), "azul marino": ("#1B2A4A", None),
           "azul": ("#1F3A93", None), "negr": ("#111111", None), "roj": ("#B3261E", None), "verde": ("#1E7B45", None),
           "blanc": ("#F4F4F8", None), "morad": ("#6B3FA0", None), "rosa": ("#E0457B", None), "caf": ("#5A3A22", None)}
PLUMAS = [(r"pluma fuente|estilogr|plumilla", "fuente"), (r"plum[oó]n|marcador|sharpie", "marcador"),
          (r"bol[ií]grafo|pluma bic", "boligrafo"), (r"l[aá]piz", "lapiz"), (r"gis|tiza|pizarr", "gis"),
          (r"pincel|brocha|caligraf", "pincel")]
DEFECTO = {"velocidad": 1.0, "ease": "lineal", "velocidad_variable": True, "pausa": 0.12, "orden": "natural",
           "pluma": "fuente", "grosor": 1.0, "color": "#F4F4F8", "degradado": None, "rubrica": False,
           "subrayado": True, "brillo": True, "sello": False, "sonido": False, "destellos": True}


def interpretar(texto: str, base: dict | None = None) -> dict:
    """Texto libre → opciones (las no mencionadas quedan como en `base` o DEFECTO) + "entendido" (frases)."""
    t = (texto or "").lower()
    op = {**DEFECTO, **(base or {})}
    ent = []

    def hay(p):
        return re.search(p, t) is not None
    if hay(r"muy r[aá]pid"):
        op["velocidad"], _ = 1.9, ent.append("muy rápida")
    elif hay(r"r[aá]pid|veloz|[aá]gil|decidid"):
        op["velocidad"], _ = 1.45, ent.append("rápida")
    elif hay(r"muy lent"):
        op["velocidad"], _ = 0.5, ent.append("muy lenta")
    elif hay(r"lent|pausad|con calma|tranquil|ceremon"):
        op["velocidad"], _ = 0.7, ent.append("lenta")
    if hay(r"constante|parej|mec[aá]nic|uniforme"):
        op.update(velocidad_variable=False, ease="lineal")
        ent.append("ritmo parejo")
    elif hay(r"natural|humana|a mano"):
        op["velocidad_variable"] = True
    if hay(r"acelera"):
        op["ease"] = "entrada"
        ent.append("acelera")
    elif hay(r"frena|desacelera|termina (lento|despacio)"):
        op["ease"] = "salida"
        ent.append("frena al final")
    if hay(r"sin pausas|de corrido|de un solo trazo"):
        op["pausa"] = 0.02
        ent.append("sin pausas")
    elif hay(r"pausas largas|pausas marcadas"):
        op["pausa"] = 0.32
    if hay(r"derecha a izquierda|al rev[eé]s"):
        op["orden"] = "inverso"
        ent.append("de derecha a izquierda")
    elif hay(r"primero el apellido"):
        op["orden"] = "apellido_primero"
        ent.append("primero el apellido")
    elif hay(r"primero el nombre"):
        op["orden"] = "natural"
        ent.append("primero el nombre")
    for pat, pl in PLUMAS:
        if hay(pat):
            op["pluma"] = pl
            ent.append({"fuente": "pluma fuente", "boligrafo": "bolígrafo", "lapiz": "lápiz"}.get(pl, pl))
            break
    if hay(r"muy grues|gruesa|gorda|firme|marcad"):
        op["grosor"] = 1.5
        ent.append("trazo grueso")
    elif hay(r"(trazo|l[ií]nea|letra|firma) fin[ao]|delgad|ligera|sutil"):
        op["grosor"] = 0.7
        ent.append("trazo fino")
    m = re.search(r"#[0-9a-f]{6}", t)
    if m:
        op.update(color=m.group(0), degradado=None)
    else:
        for k, (c, dg) in COLORES.items():
            if k in t:
                op.update(color=c, degradado=dg)
                ent.append("tinta " + {"dorad": "dorada", "oro": "dorada", "platead": "plateada", "negr": "negra",
                                       "roj": "roja", "blanc": "blanca", "morad": "morada", "caf": "café"}.get(k, k))
                break
    if hay(r"sin r[uú]brica"):
        op["rubrica"] = False
    elif hay(r"r[uú]brica|floritura|firula|remate"):
        op["rubrica"] = True
        ent.append("con rúbrica")
    if hay(r"sin subrayado|no subray"):
        op["subrayado"] = False
    elif hay(r"subray"):
        op["subrayado"] = True
        ent.append("subrayado")
    if hay(r"sin brillo|sin destello"):
        op.update(brillo=False, destellos=False)
    elif hay(r"brill|destell|luminos|m[aá]gic"):
        op["brillo"] = True
        ent.append("punta que brilla")
    if hay(r"sello|estamp"):
        op["sello"] = True
        ent.append("sello al final")
    if hay(r"sin sonido|en silencio"):
        op["sonido"] = False
    elif hay(r"sonido|que suene|se escuche|rasgu"):
        op["sonido"] = True
        ent.append("sonido de pluma")
    op["entendido"] = ent
    return op


# ------------------------------------------------------------------ tiempos (misma cuenta que actores/firma.js)
def _costos(trazos, k, pausa, variable=True):
    """[(costo_inicio, costo_fin) por trazo], costo_total — igual que cargar() de firma.js."""
    costo, rangos = 0.0, []
    for s in trazos:
        c0 = costo
        for i in range(1, len(s)):
            L = math.hypot(s[i][0] - s[i - 1][0], s[i][1] - s[i - 1][1]) * k
            curv = 0.0
            if variable and i > 1:
                a1 = math.atan2(s[i - 1][1] - s[i - 2][1], s[i - 1][0] - s[i - 2][0])
                a2 = math.atan2(s[i][1] - s[i - 1][1], s[i][0] - s[i - 1][0])
                da = abs(a2 - a1)
                if da > math.pi:
                    da = 2 * math.pi - da
                curv = min(3.0, da * 2.2)
            costo += L * (1 + curv)
        rangos.append((c0, costo))
        costo += pausa * 900
    return rangos, max(1.0, costo)


EASES = {"lineal": lambda u: u, "entrada": lambda u: u * u, "salida": lambda u: 1 - (1 - u) ** 2,
         "suave": lambda u: u * u * (3 - 2 * u)}


def tramos_de_trazo(trazos, k, pausa, inicio, dur, ease="lineal", variable=True) -> list[list[float]]:
    """Segundos (de la escena) en que la pluma dibuja cada trazo: para el sonido de pluma."""
    rangos, total = _costos(trazos, k, pausa, variable)
    f = EASES.get(ease, EASES["lineal"])
    n = 400
    us = [f(i / n) for i in range(n + 1)]

    def t_de(c):   # inversa numérica del progreso
        x = c / total
        for i, v in enumerate(us):
            if v >= x:
                return inicio + dur * i / n
        return inicio + dur
    return [[round(t_de(a), 4), round(t_de(b), 4)] for a, b in rangos if b > a]


def _ordenar(trazos, orden):
    if orden == "inverso":
        return list(reversed(trazos))
    if orden == "apellido_primero":   # el hueco horizontal más grande separa nombre y apellido
        xs = sorted(((min(p[0] for p in s), max(p[0] for p in s), i) for i, s in enumerate(trazos)))
        mejor, corte, fin = 0, None, -1e9
        for x0, x1, _ in xs:
            if fin > -1e9 and x0 - fin > mejor:
                mejor, corte = x0 - fin, x0
            fin = max(fin, x1)
        if corte is None:
            return trazos
        return [s for s in trazos if min(p[0] for p in s) >= corte] + [s for s in trazos if min(p[0] for p in s) < corte]
    return trazos


def escena(trazos: dict | None = None, texto: str | None = None, imagen: str | None = None, svg: str | None = None,
           descripcion: str | None = None, opciones: dict | None = None, ancho: int = 1920, alto: int = 1080,
           ancho_firma: float | None = None, x: float | None = None, y: float | None = None, inicio: float = 0.2,
           carpeta: str | None = None, semilla: int = 4) -> dict:
    """Escena de la firma según la descripción (y/o `opciones`, que mandan). {escena, sonidos, opciones, entendido}."""
    from . import firma as F
    op = interpretar(descripcion or "", opciones)
    if opciones:
        op.update({k: v for k, v in opciones.items() if k != "entendido"})
    if trazos is None:
        trazos = F.desde_texto(texto) if texto else F.desde_imagen(imagen) if imagen else F.desde_svg(svg) if svg else None
    if not trazos or not trazos.get("trazos"):
        raise ValueError("no hay trazos: pasa trazos, texto, imagen o svg")
    lista = _ordenar([list(map(list, s)) for s in trazos["trazos"]], op["orden"])
    ancho_firma = ancho_firma or min(ancho * 0.6, 1000)
    k = ancho_firma / trazos["ancho"]
    alto_firma = trazos["alto"] * k
    x, y = x or ancho / 2, y or alto / 2
    _, total = _costos(lista, k, op["pausa"], op["velocidad_variable"])
    largo = sum(math.hypot(s[i][0] - s[i - 1][0], s[i][1] - s[i - 1][1]) for s in lista for i in range(1, len(s))) * k
    dur = max(0.8, min(8.0, (largo / 1400 + len(lista) * op["pausa"]) * 1.1 / op["velocidad"]))
    grosores = {"boligrafo": 0.6, "marcador": 1.0}
    p = {"trazos": {"ancho": trazos["ancho"], "alto": trazos["alto"], "trazos": lista}, "ancho": round(ancho_firma, 1),
         "color": op["color"], "grosor": op["grosor"] * grosores.get(op["pluma"], 1.0), "inicio": inicio, "dur": round(dur, 3),
         "pausa": op["pausa"], "ease": op["ease"], "velocidad_variable": op["velocidad_variable"], "brillo": op["brillo"],
         "pluma": "marcador" if op["pluma"] == "boligrafo" else op["pluma"]}
    if op["pluma"] == "boligrafo":
        p["grosor_marcador"] = 3
    if op.get("degradado"):
        p["degradado"] = op["degradado"]
    act = [{"id": "firma", "tipo": "firma", "x": x, "y": y, "params": p}]
    fin = inicio + dur
    t_fx = fin
    col = op["color"]
    abajo = y + alto_firma * 0.55
    if op["rubrica"]:
        w = ancho_firma
        d = (f"M{w * 0.55:.0f} 30 C {w * 0.95:.0f} -40 {w * 1.02:.0f} 60 {w * 0.7:.0f} 70 "
             f"S {w * 0.1:.0f} 40 {w * 0.05:.0f} 80 S {w * 0.6:.0f} 110 {w * 0.98:.0f} 60")
        act.append({"id": "rubrica", "tipo": "forma", "x": x, "y": abajo + alto_firma * 0.2, "params": {
            "forma": "trazo", "d": d, "borde": col, "grosor": max(3, 5 * op["grosor"]),
            "dibujar": {"desde": round(t_fx + 0.05, 3), "dur": round(0.7 / op["velocidad"], 3), "ease": "cubica_salida"}}})
        t_fx += 0.7 / op["velocidad"] + 0.05
    if op["subrayado"]:
        act.append({"id": "linea", "tipo": "forma", "x": x, "y": abajo + (alto_firma * 0.2 + 75 if op["rubrica"] else 0), "params": {
            "forma": "trazo", "d": f"M0 10 Q {ancho_firma * 0.5:.0f} -12 {ancho_firma * 0.9:.0f} 6", "borde": col,
            "grosor": max(3, 5 * op["grosor"]), "dibujar": {"desde": round(t_fx + 0.1, 3), "dur": 0.45, "ease": "cubica_salida"}}})
        t_fx += 0.55
    if op["destellos"] and op["brillo"]:
        act.append({"id": "destellos", "tipo": "particulas", "x": x + ancho_firma * 0.4, "y": abajo,
                    "params": {"preset": "estrellas", "rafagas": [{"t": round(t_fx + 0.05, 3), "n": 16}], "velocidad": 300}})
    snd = []
    if op["sello"]:
        r = min(alto_firma, ancho_firma * 0.2) * 0.5 + 40
        ts = round(t_fx + 0.2, 3)
        sx, sy = x + ancho_firma * 0.5 + r * 0.9, y - alto_firma * 0.45
        comp = [{"tipo": "aparecer", "en": ts, "dur": 0.25, "modo": "pop", "desde_escala": 2.4}]
        act.append({"id": "sello", "tipo": "forma", "x": sx, "y": sy, "rot": -12, "t_in": ts,
                    "params": {"forma": "circulo", "radio": r, "borde": "#C0392B", "grosor": 10, "relleno": "rgba(192,57,43,0.12)"},
                    "comportamientos": comp})
        act.append({"id": "sello_txt", "tipo": "texto", "x": sx, "y": sy, "rot": -12, "t_in": ts,
                    "params": {"texto": op.get("sello_texto", "✔"), "tamano": round(r), "color": "#C0392B", "sombra": False},
                    "comportamientos": comp})
        snd.append({"tipo": "sello", "t": ts + 0.12})
        t_fx = ts + 0.5
    if op["sonido"]:
        tr = tramos_de_trazo(lista, k, op["pausa"], inicio, dur, op["ease"], op["velocidad_variable"])
        snd.append({"trazo": {"lapiz": "lapiz", "gis": "gis", "pincel": "brocha", "marcador": "marcador"}.get(op["pluma"], "pluma"),
                    "tramos": tr, "t": inicio})
    esc = {"formato": FORMATO, "ancho": ancho, "alto": alto, "duracion": round(t_fx + 1.0, 2), "semilla": semilla,
           "recursos": {}, "actores": act}
    from .aparicion import sonidos_a_archivos
    carpeta = carpeta or os.path.join(tempfile.gettempdir(), "deveyes_firmas")
    return {"escena": esc, "sonidos": sonidos_a_archivos(snd, os.path.join(carpeta, "sonidos")),
            "opciones": {k2: v for k2, v in op.items() if k2 != "entendido"}, "entendido": op["entendido"], "dur": dur}
