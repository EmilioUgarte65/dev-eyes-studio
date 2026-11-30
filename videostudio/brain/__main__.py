"""CLI del cerebro.

  python -m videostudio.brain plan    --cuestionario r.json --analisis analisis.json --out plan.json [--modelo sonnet] [--mosaicos]
  python -m videostudio.brain ajuste  --plan plan.json --instruccion "haz el drop más rápido" [--out plan2.json]
  python -m videostudio.brain prompt  --cuestionario r.json --analisis analisis.json   (solo muestra el prompt y su tamaño)
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from . import ErrorClaude, ajustar_plan, construir_prompt_plan, generar_plan
from .planificador import cargar_schema

SCHEMA_DEF = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "schema", "plan.schema.json")


def _leer(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def _escribir(p, d):
    with open(p, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)


def main(argv=None) -> int:
    for flujo in (sys.stdout, sys.stderr):
        try:
            flujo.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(prog="python -m videostudio.brain")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for nombre in ("plan", "prompt"):
        s = sub.add_parser(nombre)
        s.add_argument("--cuestionario", required=True)
        s.add_argument("--analisis", required=True)
        s.add_argument("--schema", default=SCHEMA_DEF)
        s.add_argument("--out", default="plan.json")
        s.add_argument("--modelo")
        s.add_argument("--mosaicos", action="store_true", help="deja que Claude vea los mosaicos (más tokens)")
    s = sub.add_parser("ajuste")
    s.add_argument("--plan", required=True)
    s.add_argument("--instruccion", required=True)
    s.add_argument("--schema", default=SCHEMA_DEF)
    s.add_argument("--out")
    s.add_argument("--modelo")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "prompt":
            p = construir_prompt_plan(_leer(a.cuestionario), _leer(a.analisis), cargar_schema(a.schema))
            print(p)
            print(f"\n--- {len(p)} caracteres, ~{len(p) // 4} tokens", file=sys.stderr)
        elif a.cmd == "plan":
            plan = generar_plan(_leer(a.cuestionario), _leer(a.analisis), a.schema, modelo=a.modelo,
                                adjuntar_mosaicos=a.mosaicos)
            _escribir(a.out, plan)
            c = plan["_cerebro"]
            print(f"Plan guardado en {a.out} | {c['modelo']} | {c['uso']} | {c['costo_usd']} USD (equivalente API)")
            for av in plan.get("_avisos", []):
                print("  aviso:", av)
        else:
            d = ajustar_plan(_leer(a.plan), a.instruccion, a.schema, modelo=a.modelo, devolver_detalle=True)
            _escribir(a.out or a.plan, d["plan"])
            print(f"{d['resumen']}\npatch: {json.dumps(d['patch'], ensure_ascii=False)}\n"
                  f"costo: {d['cerebro']['costo_usd']} USD | {d['cerebro']['llamadas'][-1]['uso']}")
    except ErrorClaude as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
