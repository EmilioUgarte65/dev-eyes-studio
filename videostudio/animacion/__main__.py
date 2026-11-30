# -*- coding: utf-8 -*-
"""CLI del motor de animación.

  python -m videostudio.animacion presets
  python -m videostudio.animacion preset logo_cae --out escena.json [--param logo=C:/logo.png --param dur=4]
  python -m videostudio.animacion render escena.json --out salida.mov|salida.webm|carpeta|cuadro.png [--fps 30]
         [--escala 0.5] [--dur 4] [--desde 0] [--trabajadores N]
  python -m videostudio.animacion firma firma.jpg --out firma.json [--vista control.png]
  python -m videostudio.animacion firma --texto "Carlos M." --out firma.json
"""
from __future__ import annotations

import argparse
import json
import sys


def _valor(v: str):
    try:
        return json.loads(v)
    except ValueError:
        return v


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m videostudio.animacion")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("presets")
    p = sub.add_parser("preset")
    p.add_argument("nombre")
    p.add_argument("--out", required=True)
    p.add_argument("--param", action="append", default=[])
    r = sub.add_parser("render")
    r.add_argument("escena")
    r.add_argument("--out", required=True)
    r.add_argument("--fps", type=float, default=30)
    r.add_argument("--escala", type=float, default=1.0)
    r.add_argument("--dur", type=float)
    r.add_argument("--desde", type=float, default=0.0)
    r.add_argument("--trabajadores", type=int)
    f = sub.add_parser("firma")
    f.add_argument("imagen", nargs="?")
    f.add_argument("--texto")
    f.add_argument("--fuente")
    f.add_argument("--out", required=True)
    f.add_argument("--vista")
    a = ap.parse_args(argv)

    if a.cmd == "presets":
        from .presets import lista
        for x in lista():
            print(f"{x['id']:18} {x['nombre']} - {x['descripcion']}")
        return 0
    if a.cmd == "preset":
        from .presets import crear
        params = dict(kv.split("=", 1) for kv in a.param)
        esc = crear(a.nombre, **{k: _valor(v) for k, v in params.items()})
        with open(a.out, "w", encoding="utf-8") as fh:
            json.dump(esc, fh, ensure_ascii=False, indent=1)
        print(a.out)
        return 0
    if a.cmd == "render":
        import os
        from .render import RenderError, renderizar
        try:
            info = renderizar(a.escena, a.out, fps=a.fps, escala=a.escala, dur=a.dur, desde=a.desde,
                              trabajadores=a.trabajadores, base_dir=os.getcwd(),
                              progreso=lambda x: print(f"\r{x * 100:5.1f} %", end="", file=sys.stderr))
        except RenderError as e:
            print(f"\nerror: {e}", file=sys.stderr)
            return 3
        print(file=sys.stderr)
        print(json.dumps(info, ensure_ascii=False, indent=1))
        return 0
    if a.cmd == "firma":
        from . import firma as F
        if a.texto:
            d = F.desde_texto(a.texto, a.fuente)
        elif a.imagen and a.imagen.lower().endswith(".svg"):
            with open(a.imagen, encoding="utf-8") as fh:
                d = F.desde_svg(fh.read())
        elif a.imagen:
            d = F.desde_imagen(a.imagen)
        else:
            print("falta la imagen o --texto", file=sys.stderr)
            return 2
        with open(a.out, "w", encoding="utf-8") as fh:
            json.dump(d, fh, ensure_ascii=False)
        if a.vista and d.get("trazos"):
            F.vista_previa(d, a.vista)
        print(f"{a.out}: {d.get('n_trazos', len(d.get('svg', [])))} trazos")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
