# -*- coding: utf-8 -*-
"""CLI de exportación.

    python -m videostudio.exportar PLAN.json --formato premiere|resolve|otio|todos --out CARPETA
           [--horneado h264|prores] [--copiar-fuentes nada|audio|todo] [--marcadores compases|beats|secciones]
           [--cache DIR] [--jobs N] [--sin-validar]
    python -m videostudio.exportar verificar CARPETA --referencia RENDER.mp4 [--cuadros 30,450,...]
    python -m videostudio.exportar reubicar CARPETA      # tras mover la carpeta: reescribe las rutas absolutas
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys


def _reubicar(carpeta: str) -> int:
    """Reescribe en proyecto.xml / proyecto.fcpxml las rutas de media/ que apunten a otra carpeta."""
    import urllib.parse
    carpeta = os.path.abspath(carpeta)
    media = os.path.join(carpeta, "media")
    info_p = os.path.join(carpeta, "exportacion.json")
    viejo = None
    if os.path.exists(info_p):
        with open(info_p, encoding="utf-8") as fh:
            viejo = json.load(fh).get("destino")
    if not viejo or os.path.normcase(os.path.abspath(viejo)) == os.path.normcase(carpeta):
        print("La carpeta no se movió (o falta exportacion.json): nada que hacer.")
        return 0
    cambios = 0
    for nombre, pref in (("proyecto.xml", "file://localhost/"), ("proyecto.fcpxml", "file:///")):
        ruta = os.path.join(carpeta, nombre)
        if not os.path.exists(ruta):
            continue
        with open(ruta, encoding="utf-8") as fh:
            txt = fh.read()
        for safe in ("/", "/:"):
            a = pref + urllib.parse.quote(os.path.join(os.path.abspath(viejo), "media").replace("\\", "/"), safe=safe)
            b = pref + urllib.parse.quote(media.replace("\\", "/"), safe=safe)
            n = txt.count(a)
            if n:
                txt = txt.replace(a, b)
                cambios += n
        with open(ruta, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(txt)
    with open(info_p, encoding="utf-8") as fh:
        info = json.load(fh)
    info["destino"] = carpeta
    with open(info_p, "w", encoding="utf-8") as fh:
        json.dump(info, fh, ensure_ascii=False, indent=2)
    print(f"Rutas actualizadas: {cambios} ({viejo} -> {carpeta})")
    return 0


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "reubicar":
        ap = argparse.ArgumentParser(prog="python -m videostudio.exportar reubicar")
        ap.add_argument("carpeta")
        a = ap.parse_args(argv[1:])
        return _reubicar(a.carpeta)
    if argv and argv[0] == "verificar":
        ap = argparse.ArgumentParser(prog="python -m videostudio.exportar verificar")
        ap.add_argument("carpeta")
        ap.add_argument("--referencia", required=True, help="render del motor (MP4) del mismo plan")
        ap.add_argument("--cuadros", help="lista de cuadros separados por coma (por defecto se eligen solos)")
        ap.add_argument("--sin-audio", action="store_true")
        a = ap.parse_args(argv[1:])
        from .validar import cuadros_de_prueba, reconstruir_audio, reconstruir_cuadros
        cuadros = [int(x) for x in a.cuadros.split(",")] if a.cuadros else cuadros_de_prueba(a.carpeta)
        r = reconstruir_cuadros(a.carpeta, a.referencia, cuadros, os.path.join(a.carpeta, "verificacion_mosaico.png"))
        if not a.sin_audio:
            r["audio"] = reconstruir_audio(a.carpeta, a.referencia, os.path.join(a.carpeta, "verificacion_audio.wav"))
        with open(os.path.join(a.carpeta, "verificacion.json"), "w", encoding="utf-8") as fh:
            json.dump(r, fh, ensure_ascii=False, indent=2)
        print(f"PSNR medio {r['psnr_medio']} dB (mínimo {r['psnr_min']}) -> {os.path.join(a.carpeta, 'verificacion.json')}")
        return 0
    ap = argparse.ArgumentParser(prog="python -m videostudio.exportar",
                                 description="Exporta un plan a Premiere (FCP7 XML), Resolve (FCPXML) u OTIO")
    ap.add_argument("plan")
    ap.add_argument("--formato", default="todos", help="premiere | resolve | otio | todos (o varios con coma)")
    ap.add_argument("--out", help="carpeta de salida (por defecto <plan>_export junto al plan)")
    ap.add_argument("--horneado", default="h264", choices=("h264", "prores"))
    ap.add_argument("--copiar-fuentes", default="audio", choices=("nada", "audio", "todo"))
    ap.add_argument("--marcadores", default="compases", choices=("compases", "beats", "secciones"))
    ap.add_argument("--cache")
    ap.add_argument("--jobs", type=int)
    ap.add_argument("--sin-validar", action="store_true")
    a = ap.parse_args(argv)
    from videostudio.engine.plan import PlanError
    from videostudio.engine.ffmpeg import FFmpegError
    from . import exportar_proyecto
    out = a.out or re.sub(r"(\.plan)?\.json$", "", os.path.abspath(a.plan)) + "_export"
    try:
        info = exportar_proyecto(a.plan, out, a.formato, cache_dir=a.cache, jobs=a.jobs, horneado=a.horneado,
                                 copiar_fuentes=a.copiar_fuentes, marcadores=a.marcadores, validar=not a.sin_validar)
    except PlanError as e:
        print(str(e), file=sys.stderr)
        return 2
    except FFmpegError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 3
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    v = info.get("validacion")
    return 0 if (v is None or v.get("ok")) else 4


if __name__ == "__main__":
    sys.exit(main())
