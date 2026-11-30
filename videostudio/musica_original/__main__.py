# -*- coding: utf-8 -*-
"""CLI de la música y efectos originales.

  python -m videostudio.musica_original estilos
  python -m videostudio.musica_original demo <carpeta> [--dur 15] [--semilla 0]
  python -m videostudio.musica_original musica --dur 14.5 --estilo juego --golpes 0,3.2,7.5,12 [--bpm 150]
         [--semilla 0] [--final corto|seco|fundido] [--voz 0.06-1.9,3.95-5.4] [--lufs -14.5] <salida.wav>
  python -m videostudio.musica_original sfx <nombre> <salida.wav> [--dur 0.4] [--semilla 0] [--param clave=valor]
  python -m videostudio.musica_original sfx lista
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time


def _num_lista(s: str | None) -> list[float]:
    if not s:
        return []
    return [float(x) for x in s.replace(";", ",").split(",") if x.strip()]


def _tramos(s: str | None) -> list[tuple[float, float]]:
    out = []
    for parte in (s or "").split(","):
        if "-" in parte:
            a, b = parte.split("-", 1)
            out.append((float(a), float(b)))
    return out


def _valor(v: str):
    try:
        return json.loads(v)
    except ValueError:
        return v


def _resumen(r: dict) -> str:
    claves = ("ruta", "beats_json", "estilo", "bpm", "dur", "golpes", "principales", "final_t", "lufs", "pico_dbtp",
              "pico_dbfs", "error_rejilla_ms", "reduccion_limitador_db", "avisos")
    return json.dumps({k: r[k] for k in claves if k in r}, ensure_ascii=False)


def demo(carpeta: str, dur: float = 15.0, semilla: int = 0) -> dict:
    """Una pista de `dur` s por estilo (con golpes de teaser) + todos los efectos en <carpeta>/sfx."""
    from . import ESTILOS, SFX, generar_musica, generar_sfx
    os.makedirs(carpeta, exist_ok=True)
    golpes = [g for g in (0.0, 1.2, 3.8, 6.4, 9.6, 11.2) if g < dur - 1.5]
    out = {"musica": [], "sfx": []}
    for est in ESTILOS:
        t0 = time.perf_counter()
        r = generar_musica(os.path.join(carpeta, f"musica_{est}.wav"), duracion=dur, estilo=est, golpes=golpes,
                           semilla=semilla)
        r["segundos"] = round(time.perf_counter() - t0, 2)
        print(f"  {est:11s} {r['bpm']:7.2f} bpm  {r['lufs']:6.2f} LUFS  {r['pico_dbtp']:6.2f} dBTP  "
              f"golpes {r['golpes']}  ({r['segundos']} s)")
        out["musica"].append(r)
    d_sfx = os.path.join(carpeta, "sfx")
    for nombre in SFX:
        r = generar_sfx(nombre, os.path.join(d_sfx, f"{nombre}.wav"), semilla=semilla)
        print(f"  sfx {nombre:15s} {r['dur']:.3f} s  ancla {r['ancla']:.3f}  pico {r['pico_dbfs']:.2f} dBFS")
        out["sfx"].append(r)
    with open(os.path.join(carpeta, "demo.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m videostudio.musica_original")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("estilos")
    d = sub.add_parser("demo")
    d.add_argument("carpeta")
    d.add_argument("--dur", type=float, default=15.0)
    d.add_argument("--semilla", type=int, default=0)
    m = sub.add_parser("musica")
    m.add_argument("salida")
    m.add_argument("--dur", type=float, required=True)
    m.add_argument("--estilo", default="energetica")
    m.add_argument("--golpes", default="")
    m.add_argument("--bpm", type=float)
    m.add_argument("--semilla", type=int, default=0)
    m.add_argument("--final", default="corto")
    m.add_argument("--voz", default="", help="tramos con voz: 0.06-1.9,3.95-5.4")
    m.add_argument("--lufs", type=float, default=-14.5)
    s = sub.add_parser("sfx")
    s.add_argument("nombre")
    s.add_argument("salida", nargs="?")
    s.add_argument("--dur", type=float)
    s.add_argument("--semilla", type=int, default=0)
    s.add_argument("--param", action="append", default=[])
    a = ap.parse_args(argv)

    from . import generar_musica, generar_sfx, lista_estilos, params_sfx, SFX
    if a.cmd == "estilos":
        for e in lista_estilos():
            print(f"{e['id']:11s} {e['bpm']:>4} bpm ({e['rango_bpm'][0]}-{e['rango_bpm'][1]})  {e['descripcion']}")
        return 0
    if a.cmd == "demo":
        demo(a.carpeta, a.dur, a.semilla)
        return 0
    if a.cmd == "musica":
        r = generar_musica(a.salida, duracion=a.dur, bpm=a.bpm, estilo=a.estilo, golpes=_num_lista(a.golpes),
                           semilla=a.semilla, final=a.final, voz_tramos=_tramos(a.voz), objetivo_lufs=a.lufs)
        print(_resumen(r))
        return 0
    if a.cmd == "sfx":
        if a.nombre == "lista":
            for k in SFX:
                print(f"{k:15s} {params_sfx(k)}")
            return 0
        if not a.salida:
            print("falta la salida .wav", file=sys.stderr)
            return 2
        params = {}
        for p in a.param:
            k, _, v = p.partition("=")
            params[k] = _valor(v)
        r = generar_sfx(a.nombre, a.salida, dur=a.dur, semilla=a.semilla, **params)
        print(json.dumps(r, ensure_ascii=False))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
