# -*- coding: utf-8 -*-
"""Mapeo fuente -> línea de tiempo: dónde cae en la salida cada tramo de cada fuente.

Replica la aritmética del motor de video (engine/video.py): el grupo i empieza en `grupo.inicio` (suma de
las duraciones anteriores; el xfade arranca justo ahí) y dentro del grupo las tomas se concatenan con
duración exacta en cuadros (round(d*fps)/fps). La toma k muestra la fuente en [ss, ss + d*vel].
"""
from __future__ import annotations

import os


def _flags_voz_crudos(raw: dict) -> list:
    """Lista paralela a las tomas normalizadas: valor de 'voz' de cada toma (None si no lo trae)."""
    out = []
    for g in raw.get("timeline", []):
        gl = []
        for t in g.get("tomas", []):
            if "serie" in t:
                gl += [t.get("voz")] * len(t["serie"])
            else:
                gl.append(t.get("voz"))
        out.append(gl)
    return out


def colocaciones(plan) -> list[dict]:
    """[{src, ss, vel, t, d, voz, rampa, congelar, negro, ref}] en orden de la línea de tiempo."""
    flags = _flags_voz_crudos(plan.raw)
    fps = plan.fps
    out = []
    for gi, g in enumerate(plan.grupos):
        t = g.inicio
        fl = flags[gi] if gi < len(flags) else []
        for k, sh in enumerate(g.tomas):
            dq = round(sh.d * fps) / fps
            out.append(dict(src=None if sh.negro else os.path.normcase(os.path.abspath(sh.src)), ss=sh.ss,
                            vel=sh.vel, t=round(t, 6), d=dq, voz=fl[k] if k < len(fl) else None,
                            rampa=bool(sh.ramp), congelar=bool(sh.freeze), negro=bool(sh.negro), ref=sh.ref))
            t += dq
    return out


def fuente_a_salida(col: list, src: str, tramos: list) -> list:
    """Lleva tramos [a, b] (segundos de la fuente `src`) a la salida, a través de las tomas que la usan
    a velocidad 1 (o con atempo). Devuelve [[t0, t1], ...] de salida (puede repetir si una toma se reusa)."""
    src = os.path.normcase(os.path.abspath(src))
    out = []
    for c in col:
        if c["src"] != src or c["negro"] or c["congelar"] or c["rampa"]:
            continue
        a0, a1 = c["ss"], c["ss"] + c["d"] * c["vel"]
        for a, b in tramos:
            x, y = max(a, a0), min(b, a1)
            if y > x:
                out.append([round(c["t"] + (x - a0) / c["vel"], 3), round(c["t"] + (y - a0) / c["vel"], 3)])
    return sorted(out)
