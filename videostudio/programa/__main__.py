# -*- coding: utf-8 -*-
"""Captura un programa desde la consola:

    python -m videostudio.programa <url> <carpeta> [--vistas movil,escritorio] [--dur 10] [--paginas 6]
                                   [--sin-recorrido] [--integrar] [--acciones pasos.json] [--json]

<carpeta> puede ser la carpeta de un proyecto (con --integrar se agregan los medios) o cualquier carpeta.
"""
from __future__ import annotations

import argparse
import json
import sys


def main(argv=None) -> int:
    for f in (sys.stdout, sys.stderr):
        try:
            f.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(prog="python -m videostudio.programa", description="Captura un programa web o "
                                 "un repo de GitHub: pantallas, recorridos, marca y ficha.")
    ap.add_argument("url")
    ap.add_argument("carpeta")
    ap.add_argument("--vistas", default="movil,escritorio")
    ap.add_argument("--dur", type=float, default=8.0, help="segundos de cada recorrido (máx. 20)")
    ap.add_argument("--paginas", type=int, default=4, help="páginas internas del menú (máx. 10)")
    ap.add_argument("--sin-recorrido", action="store_true")
    ap.add_argument("--integrar", action="store_true", help="agregar lo capturado como medios del proyecto")
    ap.add_argument("--acciones", help="archivo JSON con los pasos (cuenta de DEMOSTRACIÓN)")
    ap.add_argument("--guion", help="archivo JSON con el guion del recorrido (de-guion/1, docs/programa.md §5.2)")
    ap.add_argument("--sin-usar", action="store_true", help="recorrido de solo bajar (no usa el programa)")
    ap.add_argument("--json", action="store_true", help="imprimir la ficha completa")
    a = ap.parse_args(argv)
    from . import CapturaError, UrlNoPermitida, capturar, texto_para_ia
    op = {"vistas": [v.strip() for v in a.vistas.split(",") if v.strip()], "dur_recorrido": a.dur,
          "paginas": a.paginas, "recorrido": not a.sin_recorrido}
    if a.acciones:
        with open(a.acciones, encoding="utf-8-sig") as fh:
            op["acciones"] = json.load(fh)
    if a.guion:
        with open(a.guion, encoding="utf-8-sig") as fh:
            op["guion"] = json.load(fh)
    if a.sin_usar:
        op["usar"] = False
    try:
        ficha = capturar(a.url, a.carpeta, opciones=op, log=print,
                         progreso=lambda f, d: print(f"[{f * 100:5.1f}%] {d}", flush=True))
    except (UrlNoPermitida, CapturaError, ValueError) as e:
        print(f"No se pudo: {e}", file=sys.stderr)
        return 2
    if a.integrar:
        from .integrar import integrar
        r = integrar(a.carpeta, ficha)
        print(f"Medios agregados: {len(r['agregados'])} (omitidos {len(r['omitidos'])})")
    print(json.dumps(ficha, ensure_ascii=False, indent=1) if a.json else texto_para_ia(ficha))
    return 0


if __name__ == "__main__":
    sys.exit(main())
