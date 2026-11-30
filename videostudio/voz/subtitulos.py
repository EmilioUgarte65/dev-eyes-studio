# -*- coding: utf-8 -*-
"""Subtítulos: transcripción con faster-whisper (palabras con tiempo) -> SRT y overlays del plan.

La transcripción se hace sobre la voz limpia de cada fuente (segundos de la FUENTE) y se cachea. Después,
cada palabra se lleva a la línea de tiempo con las mismas piezas que usa el audio (voz sincronizada y
voz continua), así los subtítulos caen exactamente donde suena la voz.
"""
from __future__ import annotations

import functools
import json
import os
import time

from .util import clave, dir_cache, id_archivo


_GPU_FALLO = False  # faster-whisper ya falló en GPU en este proceso -> todo lo demás va a CPU


@functools.lru_cache(maxsize=2)
def _modelo(nombre: str, dispositivo: str):
    if dispositivo == "auto":
        dispositivo = os.environ.get("DEVEYES_WHISPER_DISPOSITIVO", "auto")  # "cpu" fuerza CPU
    # Antes de cargar ctranslate2: torch inicializa SU cuDNN y se agregan las DLL de cuBLAS 12 (util.py).
    from .util import habilitar_dll_cuda, iniciar_cudnn_torch
    iniciar_cudnn_torch()
    if dispositivo != "cpu":
        habilitar_dll_cuda()
    from faster_whisper import WhisperModel
    if dispositivo == "auto":
        try:
            import ctranslate2
            dispositivo = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
        except Exception:
            dispositivo = "cpu"
    try:
        return WhisperModel(nombre, device=dispositivo, compute_type="int8_float16" if dispositivo == "cuda" else "int8")
    except Exception:
        if dispositivo != "cpu":
            return WhisperModel(nombre, device="cpu", compute_type="int8")
        raise


def transcribir(ruta_audio: str, modelo: str = "small", idioma: str = "es", dispositivo: str = "auto",
                cache_dir: str | None = None) -> dict:
    """{segmentos:[{t0,t1,texto}], palabras:[[t0,t1,palabra]], tiempo_s} en segundos del audio."""
    global _GPU_FALLO
    k = clave("whisper", id_archivo(ruta_audio), modelo, idioma)
    f = os.path.join(dir_cache("subtitulos", cache_dir), f"{k}.json")
    if os.path.exists(f):
        with open(f, encoding="utf-8") as fh:
            return json.load(fh)
    t0 = time.perf_counter()
    # si la GPU ya falló en esta sesión, no se reintenta: ctranslate2 queda colgado al volver a usar ese modelo
    m = _modelo(modelo, "cpu" if _GPU_FALLO else dispositivo)
    from .util import decodificar
    # se decodifica con ffmpeg (no con PyAV: faster-whisper 1.2 choca con av 19 en 'metadata_errors')
    x = decodificar(ruta_audio, sr=16000, alinear=False)

    def correr(mod):
        segs, info = mod.transcribe(x, language=idioma, word_timestamps=True, vad_filter=True, beam_size=5)
        o = dict(segmentos=[], palabras=[], idioma=info.language)
        for s in segs:  # (la transcripción ocurre al iterar)
            o["segmentos"].append(dict(t0=round(s.start, 3), t1=round(s.end, 3), texto=s.text.strip()))
            for w in (s.words or []):
                o["palabras"].append([round(w.start, 3), round(w.end, 3), w.word.strip()])
        return o
    try:
        out = correr(m)
    except RuntimeError as e:  # GPU sin cuBLAS/cuDNN 12 (DLL), sin memoria, etc. -> CPU
        msg = str(e).lower()
        if getattr(getattr(m, "model", None), "device", "cpu") == "cpu" or not any(
                s in msg for s in ("cublas", "cudnn", "cuda", "out of memory", ".dll")):
            raise
        _GPU_FALLO = True
        out = correr(_modelo(modelo, "cpu"))
        out["aviso"] = f"faster-whisper falló en GPU ({str(e)[:120]}): se transcribió en CPU"
    out["tiempo_s"] = round(time.perf_counter() - t0, 2)
    with open(f, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False)
    return out


def _hms(t: float) -> str:
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def a_srt(cues: list) -> str:
    return "\n".join(f"{i}\n{_hms(a)} --> {_hms(b)}\n{txt}\n" for i, (a, b, txt) in enumerate(cues, 1))


def agrupar(palabras: list, max_car: int = 42, max_dur: float = 3.5, max_hueco: float = 0.6) -> list:
    """Palabras [[t0,t1,w]] (ordenadas) -> líneas [[t0,t1,texto]]."""
    cues, cur = [], []
    for w in palabras:
        if cur:
            txt = " ".join(x[2] for x in cur + [w])
            corte = len(w) > 3 and len(cur[-1]) > 3 and w[3] != cur[-1][3]      # otra toma
            fin_frase = cur[-1][2][-1:] in ".?!" and len(" ".join(x[2] for x in cur)) > 12
            if corte or fin_frase or len(txt) > max_car or w[1] - cur[0][0] > max_dur or w[0] - cur[-1][1] > max_hueco:
                cues.append([cur[0][0], cur[-1][1], " ".join(x[2] for x in cur)])
                cur = []
        cur.append(w)
    if cur:
        cues.append([cur[0][0], cur[-1][1], " ".join(x[2] for x in cur)])
    return [[round(a, 3), round(b, 3), t] for a, b, t in cues]


def palabras_en_salida(voz: dict, transcripciones: dict) -> list:
    """Lleva las palabras de cada fuente a la salida usando las piezas del audio (engine.audio)."""
    out = []
    piezas = [(src, ss, t, d, vel) for src, ss, t, d, vel in voz["piezas_voz"]]
    piezas += [(c["src"], c["a"], c["t"], c["b"] - c["a"], 1.0) for c in voz["continua"]]
    for k, (src, ss, t, d, vel) in enumerate(piezas):
        tr = transcripciones.get(src)
        if not tr:
            continue
        fin = ss + d * vel
        for a, b, w in tr["palabras"]:
            centro = (a + b) / 2
            if ss <= centro < fin:
                out.append([t + (max(a, ss) - ss) / vel, t + (min(b, fin) - ss) / vel, w, k])
    return sorted(out)


def subtitular_plan(ruta_plan: str, salida_plan: str | None = None, srt: str | None = None, modelo: str = "small",
                    estilo: dict | None = None, log=print) -> dict:
    """Transcribe la voz del plan, escribe el SRT de la salida y (opcional) un plan con overlays de subtítulos."""
    from ..engine.audio import _tramos_voz_plan
    from ..engine.plan import cargar_plan
    plan, _ = cargar_plan(ruta_plan)
    voz = _tramos_voz_plan(plan, log=log)
    if not voz:
        raise ValueError("el plan no tiene sección 'voz'")
    trans = {}
    for src, p in voz["prep"].items():
        log(f"   transcribiendo {os.path.basename(src)} ({modelo})")
        trans[src] = transcribir(p["voz"], modelo=modelo)
    cues = agrupar(palabras_en_salida(voz, trans))
    cues = [[a, min(b + 0.15, plan.total), t] for a, b, t in cues]
    for i in range(len(cues) - 1):  # sin solapes
        cues[i][1] = min(cues[i][1], cues[i + 1][0])
    if srt:
        with open(srt, "w", encoding="utf-8") as fh:
            fh.write(a_srt(cues))
    if salida_plan:
        with open(ruta_plan, encoding="utf-8-sig") as fh:
            data = json.load(fh)
        # 42 caracteres caben en ~90 % del ancho
        est = dict(tamano=max(18, int(round(plan.W * 0.031))), color="blanco", pos="abajo", anim="ninguna")
        est.update(estilo or {})
        ovs = [o for o in data.get("overlays", []) if not str(o.get("id", "")).startswith("sub_")]
        for i, (a, b, t) in enumerate(cues):
            if b - a < 0.2:
                continue
            ovs.append(dict(id=f"sub_{i:03d}", texto=t, t_in=round(a, 3), t_out=round(b, 3), **est))
        data["overlays"] = ovs
        with open(salida_plan, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
    return dict(cues=cues, transcripciones={os.path.basename(k): v.get("tiempo_s") for k, v in trans.items()})
