# -*- coding: utf-8 -*-
"""Datos SINTÉTICOS para las pruebas de edición (frases inventadas; nada de personas reales)."""
from __future__ import annotations

import json
import os
import tempfile

from videostudio.edicion import analisis as an


def palabras(texto: str, t0: float = 0.5, dur: float = 0.28, hueco: float = 0.06, pausas: dict | None = None,
             probs: dict | None = None, duraciones: dict | None = None) -> list:
    """Palabras con tiempos regulares; `pausas` = {k: s extra ANTES de la palabra k}."""
    out, t = [], t0
    for k, p in enumerate(texto.split()):
        t += (pausas or {}).get(k, 0.0)
        d = (duraciones or {}).get(k, dur)
        out.append({"i": k, "p": p, "a": round(t, 3), "b": round(t + d, 3), "prob": (probs or {}).get(k, 0.92),
                    "hablante": "h1"})
        t += d + hueco
    return out


def documento(pal: list, alias: str = "A", dur: float | None = None, planos: list | None = None,
              tramos: list | None = None) -> dict:
    pal = an.ordenar(pal)
    mul = an.muletillas(pal)
    return {"formato": "deveyes-palabras/1", "medio": alias, "ruta": f"media/{alias}.mp4", "modelo": "prueba",
            "idioma": "es", "dur": dur if dur is not None else round(pal[-1]["b"] + 1.0, 3), "palabras": pal,
            "frases": an.frases(pal), "silencios": an.silencios(pal, dur), "muletillas": mul,
            "repeticiones": an.repeticiones(pal, muletillas=mul), "planos": planos or [],
            "tramos_voz": tramos or [], "hablantes": {"n": 1}}


def proyecto(docs: dict) -> str:
    """Carpeta temporal con ia/palabras/<alias>.json."""
    d = tempfile.mkdtemp(prefix="deveyes_edicion_")
    os.makedirs(os.path.join(d, "ia", "palabras"))
    for alias, doc in docs.items():
        with open(os.path.join(d, "ia", "palabras", f"{alias}.json"), "w", encoding="utf-8") as fh:
            json.dump(doc, fh, ensure_ascii=False)
    return d


def plan(edicion: dict | None = None, timeline: list | None = None, fuentes: dict | None = None, **extra) -> dict:
    p = {"formato": "deveyes/plan@1", "proyecto": {"ancho": 1080, "alto": 1920, "fps": 30},
         "fuentes": fuentes or {"A": "media/A.mp4"}}
    if edicion is not None:
        p["edicion"] = edicion
    if timeline is not None:
        p["timeline"] = timeline
    p.update(extra)
    return p


def dentro_de_palabra(t: float, pal: list) -> bool:
    return any(w["a"] + 1e-9 < t < w["b"] - 1e-9 for w in pal)
