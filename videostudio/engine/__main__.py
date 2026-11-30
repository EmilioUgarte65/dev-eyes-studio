# -*- coding: utf-8 -*-
"""CLI del motor.

    python -m videostudio.engine render PLAN.json --out salida.mp4 [--preview] [--rango A B] [--cache DIR] [--jobs N]
                                        [--forzar] [-v]
    python -m videostudio.engine validar PLAN.json [--analisis analisis.json]
    python -m videostudio.engine info PLAN.json
"""
from __future__ import annotations

import argparse
import os
import sys

from . import ffmpeg as ff
from .ffmpeg import FFmpegError
from .plan import PlanError, cargar_plan


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="python -m videostudio.engine", description="Motor de render de Dev-eyes Studio")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("render", help="renderiza un plan a MP4")
    r.add_argument("plan")
    r.add_argument("--out", help="MP4 de salida (por defecto, junto al plan)")
    r.add_argument("--cache", help="carpeta de caché (por defecto <Dev-eyes Studio>/.cache/render o $DEVEYES_CACHE)")
    r.add_argument("--jobs", type=int, help="tomas en paralelo (por defecto, núcleos/2, máx. 6)")
    r.add_argument("--forzar", action="store_true", help="rehace la pasada final aunque nada haya cambiado")
    r.add_argument("--preview", action="store_true",
                   help="vista previa rápida a media resolución (960x540), con su propia caché")
    r.add_argument("--escala", type=float, help="escala de la vista previa (por defecto $DEVEYES_ESCALA_PREVIEW o 0.5)")
    r.add_argument("--rango", nargs=2, type=float, metavar=("A", "B"),
                   help="solo el tramo [A, B) en segundos de la salida (misma caché que el render completo)")
    r.add_argument("-v", "--verbose", action="store_true", help="muestra los comandos de ffmpeg")
    v = sub.add_parser("validar", help="valida el plan y muestra errores en español")
    v.add_argument("plan")
    v.add_argument("--analisis", help="analisis.json: valida además las tomas contra el análisis "
                                      "(dentro de la fuente, tramos muertos, tramos a evitar)")
    i = sub.add_parser("info", help="muestra la estructura del plan normalizado")
    i.add_argument("plan")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "validar":
            plan, avisos = cargar_plan(a.plan)
            for x in avisos:
                print("aviso:", x)
            if a.analisis:
                from videostudio.pipeline.integracion import validar_plan_con_analisis
                errs, avs = validar_plan_con_analisis(a.plan, a.analisis)
                for x in avs:
                    print("aviso (análisis):", x)
                if errs:
                    raise PlanError(errs)
            print(f"Plan válido: {plan.total:.2f} s, {len(plan.grupos)} grupos, "
                  f"{sum(len(g.tomas) for g in plan.grupos)} tomas, {len(plan.overlays)} overlays")
            return 0
        if a.cmd == "info":
            plan, avisos = cargar_plan(a.plan)
            print(f"{plan.titulo}: {plan.W}x{plan.H}@{plan.fps}, imagen {plan.VW}x{plan.VH}, {plan.total:.2f} s")
            for g in plan.grupos:
                tr = f"{g.transicion[0]} {g.transicion[1]}s" if g.transicion else "corte"
                print(f"  {g.id:12s} T={g.inicio:6.2f}  dur={g.dur:6.2f}  tomas={len(g.tomas):3d}  entrada: {tr}")
            print(f"  música: {len(plan.tramos)} tramos | sfx: {len(plan.sfx)} | flashes: {len(plan.flashes)}")
            return 0
        from .render import render
        ff.VERBOSE = a.verbose
        rango = tuple(a.rango) if a.rango else None
        if rango and rango[1] <= rango[0]:
            print(f"--rango: B ({rango[1]:g}) debe ser mayor que A ({rango[0]:g})", file=sys.stderr)
            return 2
        sufijo = (f".rango_{rango[0]:g}-{rango[1]:g}" if rango else "") + (".preview.mp4" if a.preview else ".mp4")
        out = a.out or os.path.splitext(os.path.abspath(a.plan))[0] + sufijo
        render(a.plan, out, cache_dir=a.cache, jobs=a.jobs, forzar=a.forzar, preview=a.preview, escala=a.escala,
               rango=rango)
        return 0
    except PlanError as e:
        print(str(e), file=sys.stderr)
        return 2
    except ValueError as e:   # p. ej. rango fuera del video
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    except FFmpegError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
