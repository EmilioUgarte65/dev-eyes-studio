# -*- coding: utf-8 -*-
"""Quitar o reemplazar el audio de un video sin recodificar la imagen (-c:v copy).

modos:
    voz     conserva solo la voz (juego y música fuera)
    resto   quita la voz y deja el juego/música
    nada    elimina todo el audio
    pistas  deja la voz y el resto como 2 pistas separadas (voz = pista 0)
"""
from __future__ import annotations

import os

from .fuente import preparar_voz
from .util import ff

MODOS = ("voz", "resto", "nada", "pistas")


def quitar_audio(ruta: str, salida: str, modo: str = "voz", cfg: dict | None = None, log=print) -> dict:
    if modo not in MODOS:
        raise ValueError(f"modo '{modo}' no válido; opciones: {', '.join(MODOS)}")
    os.makedirs(os.path.dirname(os.path.abspath(salida)) or ".", exist_ok=True)
    if modo == "nada":
        ff(["-i", ruta, "-map", "0:v", "-c", "copy", "-an", salida], desc="quitar audio")
        return dict(salida=salida, modo=modo)
    p = preparar_voz(ruta, cfg, log=log)
    if modo == "resto" and not p.get("resto"):
        raise ValueError("esta fuente no tiene 'resto' (la voz no venía mezclada con otra cosa)")
    ins = {"voz": [p["voz"]], "resto": [p["resto"]], "pistas": [p["voz"], p.get("resto")]}[modo]
    ins = [i for i in ins if i]
    args = ["-i", ruta]
    for i in ins:
        args += ["-i", i]
    args += ["-map", "0:v"]
    for k in range(len(ins)):
        args += ["-map", f"{k + 1}:a"]
    args += ["-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest"]
    if modo == "pistas":
        args += ["-metadata:s:a:0", "title=voz"] + (["-metadata:s:a:1", "title=resto"] if len(ins) > 1 else [])
    ff(args + [salida], desc="reemplazar audio")
    return dict(salida=salida, modo=modo, origen=p.get("origen"), voz_s=p.get("voz_s"))
