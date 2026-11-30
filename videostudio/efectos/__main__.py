# -*- coding: utf-8 -*-
"""CLI del catálogo de efectos.

    python -m videostudio.efectos catalogo      imprime el catálogo corto (el del prompt del LLM)
    python -m videostudio.efectos schema        reescribe schema_efectos.json y lo fusiona en schema/plan.schema.json
    python -m videostudio.efectos assets        regenera assets/efectos (LUTs, texturas, sprites)
    python -m videostudio.efectos prompt        reescribe videostudio/brain/prompts/efectos.md
    python -m videostudio.efectos validar PLAN  valida los efectos de un plan
"""
from __future__ import annotations

import json
import os
import sys


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if not argv:
        print(__doc__)
        return 0
    cmd = argv[0]
    if cmd == "catalogo":
        from . import catalogo_llm
        print(catalogo_llm())
    elif cmd == "schema":
        from .esquema import escribir_fragmento, fusionar_en_schema_real
        print(escribir_fragmento())
        print(fusionar_en_schema_real(), "(fusionado)")
    elif cmd == "assets":
        from .assets import generar_assets
        for r in generar_assets():
            print(r)
    elif cmd == "prompt":
        from . import catalogo_llm
        from .nucleo import RAIZ_PROYECTO
        ruta = os.path.join(RAIZ_PROYECTO, "videostudio", "brain", "prompts", "efectos.md")
        with open(ruta, "w", encoding="utf-8") as fh:
            fh.write("<!-- Generado con `python -m videostudio.efectos prompt` desde el registro de efectos. "
                     "No editar a mano. -->\n")
            fh.write(catalogo_llm())
        print(ruta)
    elif cmd == "validar" and len(argv) > 1:
        from . import validar_plan
        with open(argv[1], encoding="utf-8-sig") as fh:
            errs = validar_plan(json.load(fh))
        for e in errs:
            print(" -", e)
        print("OK" if not errs else f"{len(errs)} error(es)")
        return 1 if errs else 0
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
