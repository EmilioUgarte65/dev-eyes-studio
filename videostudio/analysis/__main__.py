"""CLI: python -m videostudio.analysis <video_o_audio...> --out analisis.json [--sin-cache]"""
from __future__ import annotations

import argparse
import os
import sys
import warnings

from . import analizar


def main(argv=None) -> int:
    warnings.filterwarnings("ignore", category=UserWarning)
    for flujo in (sys.stdout, sys.stderr):
        try:
            flujo.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(prog="python -m videostudio.analysis",
                                 description="Análisis local (sin LLM) de videos y música.")
    ap.add_argument("archivos", nargs="+", help="videos, audios o imágenes")
    ap.add_argument("--out", default="analisis.json", help="ruta del JSON completo (default: analisis.json)")
    ap.add_argument("--sin-cache", action="store_true", help="ignora la caché y vuelve a analizar")
    ap.add_argument("--seg-max", type=float, help="duración máxima de un segmento (s), default 6")
    ap.add_argument("--umbral-escena", type=float, help="umbral de corte de escena, default 27")
    ap.add_argument("--fps-analisis", type=float, help="cuadros/s de análisis, default 10")
    a = ap.parse_args(argv)
    pv = {}
    if a.seg_max:
        pv["seg_max"] = a.seg_max
    if a.umbral_escena:
        pv["umbral_escena"] = a.umbral_escena
    if a.fps_analisis:
        pv["fps"] = a.fps_analisis
    try:
        res = analizar(a.archivos, a.out, params_video=pv, usar_cache=not a.sin_cache)
    except FileNotFoundError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    llm = res["_salida_llm"]
    print(f"\nListo en {res['tiempo_total_s']} s")
    print(f"  completo: {os.path.abspath(a.out)} ({os.path.getsize(a.out) // 1024} KB)")
    print(f"  para LLM: {llm} ({os.path.getsize(llm)} bytes, ~{res['_tokens_llm_aprox']} tokens)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
