# -*- coding: utf-8 -*-
"""CLI de voz:

python -m videostudio.voz pistas     video.mp4                      # pistas de audio + % de voz de cada una
python -m videostudio.voz detectar   video.mp4 [--separar si|no|auto] [--vad auto|silero|webrtc|energia]
python -m videostudio.voz separar    video.mp4 [--pista 0] [--dispositivo auto|cpu|cuda]
python -m videostudio.voz sincro     video.mp4 micro.m4a            # desfase del micro externo en ms
python -m videostudio.voz quitar     video.mp4 --modo voz|resto|nada|pistas --out salida.mp4
python -m videostudio.voz analisis   proyecto/analisis.json         # agrega la voz al análisis (y al .llm.json)
python -m videostudio.voz preparar   plan.json                      # precalcula las voces de un plan (caché)
python -m videostudio.voz subtitulos plan.json --srt salida.srt [--plan-out plan_subs.json] [--modelo small]
"""
from __future__ import annotations

import argparse
import json
import sys


def _si_no(v):
    return {"si": True, "sí": True, "no": False}.get(v, v)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m videostudio.voz", description="Voz: detectar, separar, sincronizar")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pistas"); p.add_argument("video")
    p = sub.add_parser("detectar"); p.add_argument("video"); p.add_argument("--separar", default="auto")
    p.add_argument("--vad", default="auto")
    p = sub.add_parser("separar"); p.add_argument("video"); p.add_argument("--pista", type=int, default=0)
    p.add_argument("--dispositivo", default="auto"); p.add_argument("--trozo", type=float, default=30.0)
    p = sub.add_parser("sincro"); p.add_argument("video"); p.add_argument("externo")
    p.add_argument("--max-desfase", type=float, default=None)
    p = sub.add_parser("quitar"); p.add_argument("video"); p.add_argument("--modo", default="voz")
    p.add_argument("--out", required=True)
    p = sub.add_parser("analisis"); p.add_argument("analisis_json"); p.add_argument("--separar", default="auto")
    p = sub.add_parser("preparar"); p.add_argument("plan")
    p = sub.add_parser("subtitulos"); p.add_argument("plan"); p.add_argument("--srt")
    p.add_argument("--plan-out"); p.add_argument("--modelo", default="small")
    a = ap.parse_args(argv)

    def show(x):
        print(json.dumps(x, ensure_ascii=False, indent=1))

    if a.cmd == "pistas":
        from .pistas import elegir_pista_voz, perfil_pistas
        pp = perfil_pistas(a.video)
        show(dict(pistas=pp, eleccion=elegir_pista_voz(pp)))
    elif a.cmd == "detectar":
        from .analisis import analizar_voz_fuente, compactar_voz
        r = analizar_voz_fuente(a.video, separar=_si_no(a.separar), metodo_vad=a.vad, log=print)
        show(dict(origen=r.get("origen"), voz_s=r.get("voz_s"), vad=r.get("vad"), tiempo_s=r.get("tiempo_s"),
                  compacto=compactar_voz(r)))
    elif a.cmd == "separar":
        from .separar import separar
        show(separar(a.video, a.pista, dispositivo=a.dispositivo, trozo_s=a.trozo, log=print))
    elif a.cmd == "sincro":
        from .sincro import sincronizar
        show(sincronizar(a.video, a.externo, max_desfase=a.max_desfase))
    elif a.cmd == "quitar":
        from .quitar import quitar_audio
        show(quitar_audio(a.video, a.out, a.modo))
    elif a.cmd == "analisis":
        from .analisis import integrar_en_analisis
        show(integrar_en_analisis(a.analisis_json, separar=_si_no(a.separar)))
    elif a.cmd == "preparar":
        from ..engine.audio import _tramos_voz_plan
        from ..engine.plan import cargar_plan
        plan, _ = cargar_plan(a.plan)
        v = _tramos_voz_plan(plan)
        if not v:
            print("el plan no tiene sección 'voz'")
            return 1
        show(dict(fuentes={s: {k: p.get(k) for k in ("origen", "voz_s", "desfase_s", "separacion")}
                           for s, p in v["prep"].items()},
                  piezas_voz=len(v["piezas_voz"]), continua=len(v["continua"]),
                  segundos_con_voz_en_salida=round(sum(b - a for a, b in v["con_voz"]), 2)))
    elif a.cmd == "subtitulos":
        from .subtitulos import subtitular_plan
        r = subtitular_plan(a.plan, a.plan_out, a.srt, modelo=a.modelo)
        show(dict(lineas=len(r["cues"]), primeras=r["cues"][:5], tiempos=r["transcripciones"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
