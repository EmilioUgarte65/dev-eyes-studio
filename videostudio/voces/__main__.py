# -*- coding: utf-8 -*-
"""CLI de voces:
    python -m videostudio.voces motores
    python -m videostudio.voces descargar kokoro|piper_es_MX-ald-medium|todo
    python -m videostudio.voces voces
    python -m videostudio.voces decir "Hola, soy M" --voz m [--efectos robot,eco] [--emocion alegre] [--out x.wav]
    python -m videostudio.voces disenar "voz grave, lenta, de señor mayor" [--guardar id]
    python -m videostudio.voces demo [--out salidas\\demo_voces_w1.mp4]
    python -m videostudio.voces marca archivo.wav
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys


def _prog(b, t, msg):
    if t:
        sys.stdout.write(f"\r{msg}: {b / 1e6:6.1f} / {t / 1e6:.1f} MB ({100 * b / t:5.1f} %)")
        sys.stdout.flush()


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="python -m videostudio.voces")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("motores")
    d = sub.add_parser("descargar"); d.add_argument("modelo")
    sub.add_parser("voces")
    d = sub.add_parser("decir"); d.add_argument("texto"); d.add_argument("--voz", default="narrador_estudio")
    d.add_argument("--efectos"); d.add_argument("--emocion"); d.add_argument("--velocidad", type=float)
    d.add_argument("--tono", type=float); d.add_argument("--out"); d.add_argument("--alinear", default="auto")
    d = sub.add_parser("disenar"); d.add_argument("descripcion"); d.add_argument("--guardar")
    d = sub.add_parser("demo"); d.add_argument("--out", default=None)
    d = sub.add_parser("marca"); d.add_argument("archivo")
    a = ap.parse_args(argv)

    from . import diseno, modelos, motores, perfil, procedencia
    from .nucleo import voz
    if a.cmd == "motores":
        print(json.dumps({"motores": motores.listar(), "modelos": modelos.estado()}, ensure_ascii=False, indent=1))
    elif a.cmd == "descargar":
        for mid in (modelos.MODELOS if a.modelo == "todo" else [a.modelo]):
            modelos.asegurar(mid, _prog)
            print(f"\n{mid}: listo")
    elif a.cmd == "voces":
        for v in perfil.listar():
            print(f"{v['id']:<16} {v['motor']:<10} {v.get('personaje') or '':<3} {v.get('nombre')}")
    elif a.cmd == "decir":
        ef = [{"tipo": t} for t in a.efectos.split(",")] if a.efectos else None
        r = voz(a.texto, a.voz, velocidad=a.velocidad, tono=a.tono, emocion=a.emocion, efectos=ef, alinear=a.alinear, progreso=_prog)
        if a.out:
            shutil.copy2(r["ruta"], a.out)
        print(json.dumps({k: r[k] for k in ("ruta", "dur", "tiempos", "palabras")}, ensure_ascii=False))
    elif a.cmd == "disenar":
        v = diseno.disenar(a.descripcion)
        if a.guardar:
            v = perfil.guardar(v, a.guardar)
        print(json.dumps(v, ensure_ascii=False, indent=1))
    elif a.cmd == "marca":
        print(procedencia.detectar_marca(a.archivo), procedencia.ficha(a.archivo))
    elif a.cmd == "demo":
        from .demo import demo
        print(json.dumps(demo(a.out), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
