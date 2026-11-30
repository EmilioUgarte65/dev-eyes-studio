# -*- coding: utf-8 -*-
"""CLI del pipeline.

  python -m videostudio.pipeline crear "Mi tráiler" [--carpeta DIR]
  python -m videostudio.pipeline agregar PROYECTO archivo1 archivo2 ... [--rol video|musica|logo] [--copiar]
  python -m videostudio.pipeline cuestionario PROYECTO respuestas.json
  python -m videostudio.pipeline generar PROYECTO [--modelo sonnet]   (análisis + plan + validación + preview)
  python -m videostudio.pipeline analizar|preview|final PROYECTO
  python -m videostudio.pipeline ajustar PROYECTO "baja los textos"
  python -m videostudio.pipeline validar PROYECTO
  python -m videostudio.pipeline deshacer PROYECTO
  python -m videostudio.pipeline historial PROYECTO

PROYECTO = carpeta del proyecto o su nombre dentro de <Dev-eyes Studio>/proyectos.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from .pasos import ejecutar, validar
from .proyecto import PROYECTOS_DEFECTO, Proyecto


def _proy(x: str) -> Proyecto:
    return Proyecto(x if os.path.isdir(x) else os.path.join(PROYECTOS_DEFECTO, x))


def main(argv=None) -> int:
    for f in (sys.stdout, sys.stderr):
        try:
            f.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(prog="python -m videostudio.pipeline")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("crear"); s.add_argument("nombre"); s.add_argument("--carpeta")
    s = sub.add_parser("agregar"); s.add_argument("proyecto"); s.add_argument("archivos", nargs="+")
    s.add_argument("--rol", choices=["video", "musica", "logo"]); s.add_argument("--copiar", action="store_true")
    s = sub.add_parser("cuestionario"); s.add_argument("proyecto"); s.add_argument("json")
    for n in ("generar", "analizar", "preview", "final", "validar", "deshacer", "historial"):
        s = sub.add_parser(n); s.add_argument("proyecto")
        if n in ("generar",):
            s.add_argument("--modelo"); s.add_argument("--mosaicos", action="store_true")
        if n in ("preview", "final"):
            s.add_argument("--forzar", action="store_true")
    s = sub.add_parser("ajustar"); s.add_argument("proyecto"); s.add_argument("instruccion"); s.add_argument("--modelo")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "crear":
            p = Proyecto.crear(a.nombre, a.carpeta)
            print(p.carpeta)
        elif a.cmd == "agregar":
            p = _proy(a.proyecto)
            for f in a.archivos:
                m = p.agregar_medio(f, a.rol, a.copiar)
                print(f"+ {m['rol']}: {m['ruta']}")
            print("alias:", {v: os.path.basename(k) for k, v in p.alias_medios().items()})
        elif a.cmd == "cuestionario":
            p = _proy(a.proyecto)
            with open(a.json, encoding="utf-8-sig") as fh:
                p.guardar_cuestionario(json.load(fh))
            print("cuestionario guardado")
        elif a.cmd == "validar":
            r = validar(_proy(a.proyecto))
            for e in r["errores"]:
                print("ERROR:", e)
            for w in r["avisos"]:
                print("aviso:", w)
            print("Plan válido" if r["ok"] else "Plan inválido")
            return 0 if r["ok"] else 2
        elif a.cmd == "deshacer":
            d = _proy(a.proyecto).deshacer()
            print(f"Ahora en la versión {d['n']} ({d['accion']}: {d.get('resumen', '')})")
        elif a.cmd == "historial":
            for v in _proy(a.proyecto).historial():
                print(f"{'*' if v['actual'] else ' '} v{v['n']:03d} {v['ts']} {v['accion']:8s} "
                      f"{v.get('instruccion') or v.get('resumen') or ''}")
        else:
            kw = {k: getattr(a, k) for k in ("modelo", "mosaicos", "forzar") if hasattr(a, k)}
            if a.cmd == "ajustar":
                kw["instruccion"] = a.instruccion
            ejecutar(_proy(a.proyecto), a.cmd, **kw)
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
