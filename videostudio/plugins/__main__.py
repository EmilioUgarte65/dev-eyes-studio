# -*- coding: utf-8 -*-
"""python -m videostudio.plugins listar | importar-gl [RUTA] [--todas] | exportar REF SALIDA | importar ARCHIVO.defx
                                 | probar REF | crear "descripción" [--tipo efecto|transicion] | demo"""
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
    ap = argparse.ArgumentParser(prog="python -m videostudio.plugins")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("listar")
    g = sub.add_parser("importar-gl")
    g.add_argument("ruta", nargs="?")
    g.add_argument("--todas", action="store_true")
    g.add_argument("--destino", default="incluida")
    e = sub.add_parser("exportar")
    e.add_argument("ref")
    e.add_argument("salida")
    i = sub.add_parser("importar")
    i.add_argument("archivo")
    i.add_argument("--destino", default="personal")
    p = sub.add_parser("probar")
    p.add_argument("ref")
    c = sub.add_parser("crear")
    c.add_argument("descripcion")
    c.add_argument("--tipo", default=None)
    c.add_argument("--guardar", action="store_true")
    a = ap.parse_args(argv)
    from . import biblioteca as bib
    if a.cmd == "listar":
        for r in bib.listar():
            print(f"{r['ref']:<34} {r['tipo']:<10} {r['motor']:<6} {r['origen']:<9} {r['nombre']}")
    elif a.cmd == "importar-gl":
        from .importar_gl import importar
        r = importar(a.ruta, a.destino, todas=a.todas)
        print(f"importadas {len(r['ok'])}; con error {len(r['error'])}")
        for k, v in r["error"].items():
            print(f"  - {k}: {v}")
    elif a.cmd == "exportar":
        print(bib.exportar(a.ref, a.salida))
    elif a.cmd == "importar":
        for pl in bib.importar(a.archivo, a.destino):
            print("instalado", pl.ref, "en", pl.carpeta)
    elif a.cmd == "probar":
        from .prueba import probar_carpeta
        print(json.dumps(probar_carpeta(bib.cargar(a.ref).carpeta), ensure_ascii=False))
    elif a.cmd == "crear":
        from .ia import crear
        r = crear(a.descripcion, tipo=a.tipo)
        print(json.dumps({k: v for k, v in r.items() if k != "codigo"}, ensure_ascii=False, indent=2))
        if a.guardar:
            from .ia import aceptar
            print("guardado:", aceptar(r["borrador"]).ref)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
