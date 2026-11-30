# -*- coding: utf-8 -*-
"""Demo: narrador, Leo y Nico con efectos, una voz diseñada y un muestrario de efectos, con subtítulos por palabra.
    python -m videostudio.voces demo  ->  salidas/demo_voces_w1.mp4 (+ .wav y .srt)
"""
from __future__ import annotations

import os
import subprocess

import numpy as np

from .diseno import disenar
from .nucleo import voz
from .tiempos import a_srt
from .util import FFMPEG, RAIZ_PROYECTO, SR, escribir_wav, leer_wav

GUION = [
    ("narrador_estudio", None, None, "Narrador del estudio", "Hola, soy el narrador de la empresa. Hoy les presento las nuevas voces del estudio."),
    ("m", None, None, "M (8-bit, grave)", "¡Qué onda! Soy M, y suelo hablar con un toque retro."),
    ("n", None, None, "N (caricatura)", "¡Y yo soy N, la más rápida del equipo!"),
    ("__diseno__", None, None, "Voz diseñada: grave, lenta, señor mayor", "Yo soy una voz nueva, diseñada a partir de una descripción."),
    ("narrador_mx", None, [{"tipo": "robot", "frecuencia": 100}], "Efecto robot", "Modo robot activado."),
    ("narrador_mx", None, [{"tipo": "radio"}], "Efecto radio", "Les hablamos desde la radio."),
    ("narrador_estudio", None, [{"tipo": "telefono"}], "Efecto teléfono", "¿Bueno? ¿Me escuchas?"),
    ("narrador_estudio", None, [{"tipo": "gigante"}], "Efecto gigante", "Soy un gigante."),
    ("narrador_estudio", None, [{"tipo": "pequenito"}], "Efecto pequeñito", "Y yo, pequeñito."),
    ("n", "misterioso", [{"tipo": "susurro"}], "Susurro", "Esto es un secreto."),
    ("narrador_estudio", "emocionado", [{"tipo": "estadio"}], "Estadio", "¡Gooool de la empresa!"),
]


FUENTE = "'C\\:/Windows/Fonts/arialbd.ttf'"


def _dt(i: int, d: str, texto: str, a: float, b: float, extra: str) -> str:
    """drawtext con el texto en un archivo (sin problemas de escape) y visible en [a, b)."""
    p = os.path.join(d, f"t{i:05d}.txt")
    with open(p, "w", encoding="utf-8") as f:
        f.write(texto)
    pf = p.replace("\\", "/").replace(":", "\\:")
    return f"drawtext=fontfile={FUENTE}:textfile='{pf}':enable='between(t,{a:.3f},{b:.3f})':{extra}"


def demo(salida: str | None = None) -> dict:
    import shutil
    import tempfile
    salida = salida or os.path.join(RAIZ_PROYECTO, "salidas", "demo_voces_w1.mp4")
    os.makedirs(os.path.dirname(salida), exist_ok=True)
    base = os.path.splitext(salida)[0]
    partes, eventos, srt_pal, t, info = [np.zeros(int(0.6 * SR), np.float32)], [], [], 0.6, []
    disenada = disenar("voz grave, lenta, de señor mayor", nombre="Voz diseñada (demo)")
    for vid, emo, ef, quien, texto in GUION:
        r = voz(texto, disenada if vid == "__diseno__" else vid, emocion=emo, efectos=ef)
        x, _ = leer_wav(r["ruta"])
        partes += [x, np.zeros(int(0.5 * SR), np.float32)]
        eventos.append((t, t + r["dur"], "quien", quien))
        cues, _ = a_srt(r["palabras"], desplazamiento=t)
        eventos += [(a, b + 0.15, "linea", linea) for a, b, linea in cues]
        eventos += [(p["t0"] + t, p["t1"] + t, "palabra", p["texto"]) for p in r["palabras"]]   # palabra que suena
        srt_pal += [{**p, "t0": p["t0"] + t, "t1": p["t1"] + t} for p in r["palabras"]]
        info.append({"quien": quien, "voz": r["voz"], "dur": r["dur"], "tiempos": r["tiempos"], "en": round(t, 3),
                     "palabras": len(r["palabras"]), "desde_cache": r["desde_cache"]})
        t += r["dur"] + 0.5
    audio = np.concatenate(partes)
    wav = escribir_wav(base + ".wav", audio, SR)
    _, srt = a_srt(srt_pal)
    with open(base + ".srt", "w", encoding="utf-8") as f:
        f.write(srt)
    dur = len(audio) / SR
    tmpd = tempfile.mkdtemp(prefix="deveyes_demo_")
    estilo = {"quien": "fontsize=40:fontcolor=0xFFD700:x=(w-text_w)/2:y=110",
              "linea": "fontsize=44:fontcolor=white:borderw=3:x=(w-text_w)/2:y=h-120",
              "palabra": "fontsize=84:fontcolor=0x6EE7FF:borderw=4:x=(w-text_w)/2:y=170"}
    capas = ",".join(_dt(i, tmpd, txt, a, b, estilo[k]) for i, (a, b, k, txt) in enumerate(eventos))
    titulo = _dt(99999, tmpd, "Dev-eyes Studio · Voces", 0, 1e6, "fontsize=26:fontcolor=white@0.6:x=40:y=30")
    grafo = os.path.join(tmpd, "grafo.txt")
    with open(grafo, "w", encoding="utf-8") as f:
        f.write(f"[1:a]showwaves=s=1280x200:mode=cline:colors=0x6EE7FF:rate=30[w];[0:v][w]overlay=0:300[v0];"
                f"[v0]{titulo},{capas}[v]")
    cmd = [FFMPEG, "-hide_banner", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=0x1b1530:s=1280x720:r=30:d={dur:.3f}",
           "-i", wav, "-/filter_complex", grafo, "-map", "[v]", "-map", "1:a", "-c:v", "libx264", "-pix_fmt", "yuv420p",
           "-crf", "23", "-c:a", "aac", "-b:a", "160k", "-shortest", salida]
    r = subprocess.run(cmd, capture_output=True, text=True)
    shutil.rmtree(tmpd, ignore_errors=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[:300] + " ... " + r.stderr[-300:])
    return {"video": salida, "wav": wav, "srt": base + ".srt", "dur": round(dur, 2), "lineas": info}
