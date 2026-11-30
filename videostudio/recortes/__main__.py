# -*- coding: utf-8 -*-
"""Línea de comandos de los recortes.

    python -m videostudio.recortes preparar media/a.mp4 --ss 0 --dur 5 [--alta] [--cache DIR]
    python -m videostudio.recortes prueba media/a.mp4 --ss 10 --dur 4 --texto PENDIENTE --salida tira.jpg
"""
from __future__ import annotations

import argparse
import json
import sys


def main(argv=None) -> int:
    from videostudio.engine.cache import CACHE_DEFECTO
    ap = argparse.ArgumentParser(prog="python -m videostudio.recortes")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for nombre in ("preparar", "prueba"):
        p = sub.add_parser(nombre)
        p.add_argument("ruta")
        p.add_argument("--ss", type=float, default=0.0)
        p.add_argument("--dur", type=float, default=3.0)
        p.add_argument("--fps", type=float, default=30.0)
        p.add_argument("--cache", default=CACHE_DEFECTO)
        if nombre == "preparar":
            p.add_argument("--alta", action="store_true")
        else:
            p.add_argument("--texto", default="PENDIENTE")
            p.add_argument("--salida", default="tira_recortes.jpg")
            p.add_argument("--t-freeze", type=float, default=None)
    a = ap.parse_args(argv)
    import cv2
    cv2.setNumThreads(2)
    if a.cmd == "preparar":
        from . import preparar
        idx = preparar(a.ruta, a.ss, a.dur, a.fps, a.cache, calidad="alta" if a.alta else "video")
        idx = {k: v for k, v in idx.items() if k not in ("cuadros", "_ks")}
        print(json.dumps(idx, ensure_ascii=False, indent=1))
    else:
        from .prueba import tira
        med = tira(a.ruta, a.ss, a.dur, a.cache, a.salida, texto=a.texto, t_freeze=a.t_freeze)
        print(json.dumps(med, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
