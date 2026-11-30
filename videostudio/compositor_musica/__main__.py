# -*- coding: utf-8 -*-
"""python -m videostudio.compositor_musica generos | resolver TEXTO | preparar | prompt | musica … | evaluar WAV | demo CARPETA"""
from __future__ import annotations

import argparse
import html
import json
import os
import subprocess
import sys
import time

from . import GENEROS, evaluar, generar, generos, preparar, prompt_para_ia, resolver

PELICULA = {"duracion": 15.0, "golpes": [0, 2.1, 4.4, 7.2, {"t": 10.0, "tipo": "principal"}, 12.6, {"t": 13.9, "tipo": "final"}], "voz_tramos": [(0.4, 1.9), (4.6, 6.9)]}
SEIS = ("cumbia", "epica", "comedia", "trap", "emotiva_piano", "banda")


def _mp3(wav: str, mp3: str) -> None:
    from videostudio.musica_original.dsp import ffmpeg
    subprocess.run([ffmpeg() or "ffmpeg", "-v", "error", "-y", "-i", wav, "-c:a", "libmp3lame", "-b:a", "192k", mp3], check=True,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    os.remove(wav)


def demo(carpeta: str, solo=None, dur: float = 20.0) -> None:
    """Un MP3 de 20 s por género, la misma película de 15 s en 6 géneros y una página para escucharlos."""
    os.makedirs(os.path.join(carpeta, "pelicula"), exist_ok=True)
    datos_json = os.path.join(carpeta, "datos.json")
    datos = {"generos": {}, "pelicula": {}}
    if os.path.isfile(datos_json):
        with open(datos_json, encoding="utf-8") as fh:
            datos = json.load(fh)
    for k in GENEROS:
        if solo and k not in solo:
            continue
        wav = os.path.join(carpeta, k + ".wav")
        r = generar(wav, duracion=dur, genero=k, variante=0, semilla=21)
        e = evaluar(wav, r)
        _mp3(wav, wav[:-4] + ".mp3")
        os.remove(r["beats_json"])
        datos["generos"][k] = {"bpm": round(r["bpm"]), "puntaje": e["puntaje"], "problemas": e["problemas"], "segundos": r["segundos"]["total"], "lufs": r["lufs"], "dbtp": r["pico_dbtp"]}
        print(f"{k:22s} {e['puntaje']:3d} {r['segundos']['total']:5.1f} s {e['problemas']}", flush=True)
    for k in SEIS:
        if solo and k not in solo and "pelicula" not in solo:
            continue
        wav = os.path.join(carpeta, "pelicula", k + ".wav")
        r = generar(wav, genero=k, variante=0, semilla=5, **PELICULA)
        e = evaluar(wav, r)
        _mp3(wav, wav[:-4] + ".mp3")
        os.remove(r["beats_json"])
        datos["pelicula"][k] = {"bpm": round(r["bpm"], 1), "puntaje": e["puntaje"], "problemas": e["problemas"], "golpe_error_ms": e["medidas"]["golpe_error_ms"], "segundos": r["segundos"]["total"]}
        print(f"película · {k:22s} {e['puntaje']:3d} {r['segundos']['total']:5.1f} s {e['problemas']}", flush=True)
    with open(datos_json, "w", encoding="utf-8") as fh:
        json.dump(datos, fh, ensure_ascii=False, indent=1)
    _pagina(carpeta, datos)


def _pagina(carpeta: str, datos: dict) -> str:
    def tarjeta(k, sub, pie):
        g = GENEROS[k]
        return (f'<article data-t="{html.escape((g["nombre"] + " " + g["desc"] + " " + " ".join(g["alias"])).lower())}"><h3>{html.escape(g["nombre"])}</h3><p>{html.escape(g["desc"])}</p>'
                f'<audio controls preload="none" src="{sub}{k}.mp3"></audio><small>{pie}</small></article>')
    uno = "".join(tarjeta(k, "", f'{d["bpm"]} bpm') for k, d in datos["generos"].items() if k in GENEROS)
    dos = "".join(tarjeta(k, "pelicula/", f'{d["bpm"]} bpm · mismos cortes') for k, d in datos["pelicula"].items() if k in GENEROS)
    doc = f"""<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Música por género</title>
<style>:root{{color-scheme:light dark;--f:#f6f5f2;--t:#1d1c1a;--c:#fff;--b:#ddd8cf;--a:#b4441e}}@media(prefers-color-scheme:dark){{:root{{--f:#171614;--t:#efece6;--c:#22201d;--b:#3a362f;--a:#f08a5d}}}}
*{{box-sizing:border-box}}body{{margin:0 auto;max-width:1160px;padding:28px 18px 60px;background:var(--f);color:var(--t);font:16px/1.45 system-ui,sans-serif}}h1{{margin:0 0 6px;font-size:1.9rem}}h2{{margin:34px 0 12px}}
p{{margin:0 0 10px}}input{{width:100%;max-width:440px;padding:11px 14px;font:inherit;border:1px solid var(--b);border-radius:10px;background:var(--c);color:inherit;margin-top:10px}}
main{{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,300px),1fr));gap:14px}}article{{background:var(--c);border:1px solid var(--b);border-radius:14px;padding:14px 16px}}article.suena{{border-color:var(--a);box-shadow:0 0 0 1px var(--a)}}
h3{{margin:0 0 4px;font-size:1.06rem}}article p{{font-size:.9rem;opacity:.8;min-height:2.6em}}audio{{width:100%;height:38px}}small{{opacity:.65}}</style>
<h1>Música por género</h1><p>Todo es original y se toca aquí mismo, sin internet. Dale play; al empezar una se para la anterior.</p><input id="q" type="search" placeholder="Buscar: taquería, boda, gimnasio, risa…" aria-label="Buscar">
<h2>La misma película de 15 segundos, 6 géneros</h2><p>Cortes en 2.1, 4.4, 7.2, 10.0 (el golpe fuerte), 12.6 y 13.9 s; alguien habla de 0.4 a 1.9 y de 4.6 a 6.9.</p><main>{dos}</main>
<h2>{len(datos["generos"])} géneros, 20 segundos cada uno</h2><main>{uno}</main>
<script>const A=[...document.querySelectorAll('audio')];A.forEach(a=>{{a.onplay=()=>{{A.forEach(b=>b!==a&&b.pause());a.parentNode.classList.add('suena')}};a.onpause=()=>a.parentNode.classList.remove('suena')}});
q.oninput=()=>{{const v=q.value.trim().toLowerCase();document.querySelectorAll('article').forEach(x=>x.hidden=v&&!x.dataset.t.includes(v))}}</script></html>"""
    ruta = os.path.join(carpeta, "indice.html")
    with open(ruta, "w", encoding="utf-8") as fh:
        fh.write(doc)
    return ruta


def _golpes(txt):
    return [float(x) for x in txt.split(",") if x.strip()] if txt else []


def main(argv=None) -> int:
    a = argparse.ArgumentParser(prog="python -m videostudio.compositor_musica")
    s = a.add_subparsers(dest="orden", required=True)
    s.add_parser("generos")
    s.add_parser("preparar")
    s.add_parser("prompt")
    s.add_parser("resolver").add_argument("texto", nargs="+")
    s.add_parser("evaluar").add_argument("wav")
    d = s.add_parser("demo")
    d.add_argument("carpeta")
    d.add_argument("--solo", default="")
    m = s.add_parser("musica")
    m.add_argument("salida")
    m.add_argument("--dur", type=float, required=True)
    m.add_argument("--genero", default="pop")
    m.add_argument("--partitura")
    m.add_argument("--golpes", default="")
    m.add_argument("--voz", default="", help="0.4-1.9,4.6-6.9")
    m.add_argument("--semilla", default="0")
    m.add_argument("--variante", type=int)
    m.add_argument("--final", default="corto")
    o = a.parse_args(argv)
    if o.orden == "generos":
        for g in generos():
            print(f"{g['clave']:22s} {g['nombre']:28s} {g['bpm'][0]}-{g['bpm'][2]} bpm  {g['compas']:5s} {g['variantes']} variantes  {g['desc']}")
    elif o.orden == "preparar":
        print(preparar(verificar=True))
    elif o.orden == "prompt":
        print(prompt_para_ia())
    elif o.orden == "resolver":
        print(json.dumps(resolver(" ".join(o.texto)), ensure_ascii=False))
    elif o.orden == "evaluar":
        print(json.dumps(evaluar(o.wav), ensure_ascii=False, indent=1))
    elif o.orden == "demo":
        t = time.time()
        demo(o.carpeta, [x for x in o.solo.split(",") if x] or None)
        print(f"{time.time() - t:.0f} s")
    else:
        part = None
        if o.partitura:
            with open(o.partitura, encoding="utf-8") as fh:
                part = fh.read()
        voz = [tuple(float(x) for x in v.split("-")) for v in o.voz.split(",") if v]
        sem = int(o.semilla) if o.semilla.lstrip("-").isdigit() else o.semilla
        r = generar(o.salida, duracion=o.dur, genero=o.genero, partitura=part, golpes=_golpes(o.golpes), voz_tramos=voz, semilla=sem, final=o.final, variante=o.variante)
        r.pop("analisis")
        print(json.dumps(r, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    for f in (sys.stdout, sys.stderr):
        try:
            f.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    sys.exit(main())
