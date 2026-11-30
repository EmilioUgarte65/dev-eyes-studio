# -*- coding: utf-8 -*-
"""Línea de comandos de la edición por palabra.

    python -m videostudio.edicion transcribir media/entrevista.mp4 <carpeta_proyecto> A [--modelo small]
    python -m videostudio.edicion texto <carpeta_proyecto>
    python -m videostudio.edicion expandir <plan.json> [-o plan_expandido.json]
    python -m videostudio.edicion linea <plan.json>
    python -m videostudio.edicion cues <plan.json>
"""
from __future__ import annotations

import argparse
import json
import os
import sys


def _plan(ruta: str) -> tuple[dict, str]:
    with open(ruta, encoding="utf-8-sig") as fh:
        return json.load(fh), os.path.dirname(os.path.abspath(ruta))


def main(argv=None) -> int:
    from . import expandir, linea_salida, resolver_cues, texto_para_ia, transcribir
    from ._util import escribir_json
    ap = argparse.ArgumentParser(prog="python -m videostudio.edicion", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("transcribir")
    t.add_argument("ruta")
    t.add_argument("proyecto")
    t.add_argument("alias")
    t.add_argument("--modelo")
    t.add_argument("--forzar", action="store_true")
    sub.add_parser("texto").add_argument("proyecto")
    e = sub.add_parser("expandir")
    e.add_argument("plan")
    e.add_argument("-o", "--salida")
    sub.add_parser("linea").add_argument("plan")
    sub.add_parser("cues").add_argument("plan")
    a = ap.parse_args(argv)
    if a.cmd == "transcribir":
        doc = transcribir(a.ruta, a.proyecto, a.alias, modelo=a.modelo, forzar=a.forzar,
                          progreso=lambda f, d: print(f"  {int(f * 100):3d}% {d}", file=sys.stderr))
        print(json.dumps({"palabras": len(doc["palabras"]), "modelo": doc.get("modelo"),
                          "dispositivo": doc.get("dispositivo"), "tiempo_s": doc.get("tiempo_s"),
                          "avisos": doc.get("avisos")}, ensure_ascii=False))
    elif a.cmd == "texto":
        print(texto_para_ia(a.proyecto))
    elif a.cmd == "expandir":
        plan, base = _plan(a.plan)
        avisos = []
        out = expandir(plan, base, avisos=avisos)
        if a.salida:
            escribir_json(a.salida, out, indent=2)
        print(json.dumps({"resultado": (out.get("edicion") or {}).get("resultado"), "avisos": avisos},
                         ensure_ascii=False, indent=1))
    elif a.cmd == "linea":
        plan, base = _plan(a.plan)
        ln = linea_salida(plan, base)
        print(json.dumps({"dur": ln.dur, "tomas": len(ln.tomas), "palabras": len(ln.palabras), "cortes": ln.cortes,
                          "avisos": ln.avisos} if ln else None, ensure_ascii=False))
    elif a.cmd == "cues":
        plan, base = _plan(a.plan)
        avisos = []
        cs = resolver_cues(plan, linea_salida(plan, base), base_dir=base, avisos=avisos)
        print(json.dumps({"cues": cs, "avisos": avisos}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
