# -*- coding: utf-8 -*-
"""Línea de comandos del motor de escenas (para autores de elementos y pruebas a mano).

    python -m videostudio.escenas validar assets/plugins/de.texto_slam/1.0.0
    python -m videostudio.escenas render  assets/plugins/de.texto_slam/1.0.0 --salida tmp/slam --dur 2.2 \
        --params "{\"texto\": \"HOLA\"}" [--W 1080 --H 1920 --fps 30 --gpu auto --vista-previa --png 0,15,30]
    python -m videostudio.escenas eventos assets/plugins/de.texto_slam/1.0.0 --dur 2.2
"""
from __future__ import annotations

import argparse
import json
import os
import sys


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m videostudio.escenas", description="Motor de escenas HTML/three.js")
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validar", help="chequeo estático de seguridad")
    v.add_argument("carpeta")
    for nombre in ("render", "eventos"):
        r = sub.add_parser(nombre)
        r.add_argument("carpeta")
        r.add_argument("--params", default="{}", help="JSON con los parámetros")
        r.add_argument("--W", type=int, default=1080)
        r.add_argument("--H", type=int, default=1920)
        r.add_argument("--fps", type=float, default=30.0)
        r.add_argument("--dur", type=float, default=2.0)
        r.add_argument("--gpu", default="auto", choices=("auto", "gpu", "swiftshader"))
        r.add_argument("--base-dir", default=None, help="carpeta base de rutas relativas de parámetros imagen")
        if nombre == "render":
            r.add_argument("--salida", required=True)
            r.add_argument("--desde", type=float, default=0.0)
            r.add_argument("--hasta", type=float, default=None)
            r.add_argument("--supermuestreo", type=int, default=2)
            r.add_argument("--trabajadores", type=int, default=None)
            r.add_argument("--vista-previa", action="store_true")
            r.add_argument("--sin-desenfoque", action="store_true")
            r.add_argument("--sin-cache", action="store_true")
            r.add_argument("--png", default="", help="cuadros a exportar como PNG (p. ej. 0,15,30)")
    a = ap.parse_args(argv)
    from . import EscenaError, eventos, render, validar_elemento
    if a.cmd == "validar":
        errs = validar_elemento(a.carpeta)
        print("válido" if not errs else "\n".join(errs))
        return 0 if not errs else 1
    try:
        params = json.loads(a.params)
    except ValueError as ex:
        print(f"--params no es JSON: {ex}", file=sys.stderr)
        return 2
    try:
        if a.cmd == "eventos":
            print(json.dumps(eventos(a.carpeta, params, W=a.W, H=a.H, dur=a.dur, fps=a.fps, gpu=a.gpu,
                                     base_dir=a.base_dir), ensure_ascii=False, indent=1))
            return 0
        man = render(a.carpeta, params, W=a.W, H=a.H, fps=a.fps, dur=a.dur, desde=a.desde, hasta=a.hasta,
                     salida=a.salida, supermuestreo=a.supermuestreo, trabajadores=a.trabajadores, gpu=a.gpu,
                     vista_previa=a.vista_previa, desenfoque=not a.sin_desenfoque, cache=not a.sin_cache,
                     base_dir=a.base_dir, progreso=lambda f: print(f"\r{f * 100:5.1f} %", end="", flush=True))
        print()
        if a.png:
            import cv2
            from . import capa as C
            carpeta = os.path.dirname(man["ruta"])
            for n in (int(x) for x in a.png.split(",") if x.strip()):
                if 0 <= n < man["n"]:
                    cv2.imwrite(os.path.join(carpeta, f"cuadro_{n:05d}.png"), C.leer_cuadro(man, n, recto=True))
        print(json.dumps({k: man[k] for k in ("ruta", "n", "W", "H", "fps", "modo", "medidas", "eventos", "cajas",
                                              "registro", "bloqueados")}, ensure_ascii=False, indent=1))
        return 0
    except EscenaError as ex:
        print(str(ex), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
