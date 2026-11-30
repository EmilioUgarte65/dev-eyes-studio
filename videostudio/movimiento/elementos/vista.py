# -*- coding: utf-8 -*-
"""Ver y medir un dibujo: hoja JPEG, página interactiva y calidad objetiva."""
from __future__ import annotations

import base64

from . import formato


def _datos(d: dict, marca, params=None) -> dict:
    return {"dibujo": d, "marca": {k: v for k, v in (marca or {}).items() if k in ("color", "color2", "nombre") and v}, "params": params or {}}


def imagen(dibujo, *, fondo="auto", marca=None, n=6, estilo=None) -> bytes:
    from .. import salida
    from ..catalogo import CATALOGO
    d = formato.normalizar(_de(dibujo))
    estilo = estilo if estilo in CATALOGO else "ilustrado"      # un estilo escrito libre se ve en el neutro
    r = salida._tibio.pedir({"_f": "hojaDibujo", **_datos(d, marca), "estilo": estilo or "ilustrado", "fondo": fondo, "n": max(1, min(16, int(n)))})
    return base64.b64decode(r["jpeg"])


def _de(x):
    if isinstance(x, str) and not x.lstrip().startswith("{"):
        from . import almacen
        return almacen.cargar(x)
    return x


def pieza(dibujo, *, marca=None, estilo=None) -> dict:
    """Pieza de un solo elemento (para verla en vivo): entra, reposa, hace sus acciones y sale."""
    d = formato.normalizar(_de(dibujo))
    acc = [k[7:] for k in (d.get("estados") or {}) if k.startswith("accion:")][:4]
    dur = 2.4 + 1.9 * len(acc) + 1.0
    el = {"id": "x", "dibujo": d, "x": 0.5, "y": 0.5, "escala": 1.75, "en": 0.12, "habla": True,
          "accion": [{"hace": a, "en": 2.4 + 1.9 * i} for i, a in enumerate(acc)]}
    if "sale" in (d.get("estados") or {}):
        el["sale"] = dur - 0.7
    from ..catalogo import CATALOGO
    e = estilo if estilo in CATALOGO else "ilustrado"
    return {"aspecto": "1:1", "estilo": e, "musica": False, "marca": dict(marca or {"color": "#E4572E", "color2": "#2E86AB"}), "voz": False,
            "escenas": [{"tipo": "escena", "dur": min(30, dur), "elementos": [el], "energia": 0.3,
                         **({"escenario": {"nombre": "plano", "cielo": ["#cfe3f7", "#e4eef6", "#f5ead2"]}} if e in ("ilustrado", "caricatura") else {})}]}


def html(dibujo, *, marca=None, estilo=None) -> str:
    from .. import paquete
    from ..pieza import normalizar
    return paquete.html_previa(normalizar(pieza(dibujo, marca=marca, estilo=estilo)))


def medir(dibujo, *, marca=None) -> dict:
    """Mide de verdad (lo dibuja). ok=False solo por defectos graves; lo demás va en «problemas» con ok=True."""
    from .. import salida
    e = formato.validar(_de(dibujo) if not isinstance(dibujo, str) or not dibujo.lstrip().startswith("{") else dibujo)
    if e:
        return {"ok": False, "graves": e, "problemas": e}
    d = formato.normalizar(_de(dibujo))
    try:
        r = salida._tibio.pedir({"_f": "medirDibujo", **_datos(d, marca)})
    except Exception as ex:
        return {"ok": False, "graves": [f"No se pudo dibujar: {str(ex)[:300]}"], "problemas": [f"No se pudo dibujar: {str(ex)[:300]}"]}
    g, p = [], []
    if r["nan"]:
        g.append("Hay valores que no son números (NaN): revisa divisiones y tiempos.")
    if max(r["cobertura"], r["cobertura_oscuro"]) < 0.006:
        g.append("No se ve nada en reposo: revisa posiciones, tamaños y que «caja» corresponda a lo dibujado.")
    elif max(r["cobertura"], r["cobertura_oscuro"]) < 0.05 and not any(k in x for x in d["partes"] for k in ("cuerda", "emisor", "vapor", "brazo")):
        p.append("Se ve muy chico: la «caja» es más grande que el dibujo. Ajústala al tamaño real (ancho y alto de lo dibujado).")
    if r["borde"] > 90:
        g.append("Se sale del cuadro: agranda «caja» para que cubra todo el dibujo.")
    elif r["borde"] > 24 and not any("cuerda" in x or "emisor" in x for x in d["partes"]):
        p.append("Toca los bordes: agranda un poco «caja».")
    m = r["movimiento"]
    if max(m.values()) < 0.04:
        g.append("No se mueve nada: agrega «anim» (osc, viento, resorte) o estados.")
    elif m["reposo"] < 0.012:
        p.append("En reposo casi no se mueve: agrega un balanceo, parpadeo o respiración.")
    for a in r["acciones"]:
        if m.get(a, 0) < 0.12:
            p.append(f"La acción «{a}» casi no se nota.")
    if r["ms_inicio"] > 4000 or r["ms_cuadro"] > 70:
        g.append(f"Cuesta demasiado dibujarlo ({r['ms_cuadro']} ms por cuadro): menos partículas o copias.")
    elif r["ms_cuadro"] > 30:
        p.append(f"Es pesado ({r['ms_cuadro']} ms por cuadro a tamaño chico).")
    if min(r["contraste_claro"], r["contraste_oscuro"]) < 22 and d.get("sombra") != "no":
        p.append("Se pierde sobre fondos " + ("claros" if r["contraste_claro"] < r["contraste_oscuro"] else "oscuros") + ": usa tonos más contrastados o un borde.")
    if r["parpadeo"] > 2:
        p.append("Parpadea en reposo.")
    if r["saltos"] > 2:
        p.append("Hay saltos bruscos en reposo: suaviza los canales.")
    return {"ok": not g, "graves": g, "problemas": g + p, **r}
