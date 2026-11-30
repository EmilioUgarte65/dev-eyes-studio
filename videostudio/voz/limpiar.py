# -*- coding: utf-8 -*-
"""Limpieza de la voz: pasa-altos, reducción de ruido (afftdn de ffmpeg o noisereduce) y normalización
de sonoridad en 2 pasadas (loudnorm lineal: una sola ganancia, no bombea ni mueve el tiempo)."""
from __future__ import annotations

import functools
import json
import os
import threading
import re

import numpy as np

from .util import FFMPEG, clave, dir_cache, ff, id_archivo

LUFS_VOZ = -16.0


AFFTDN = "afftdn=nr=12:nf=-40:tn=1"


@functools.lru_cache(maxsize=8)
def retardo_filtro(filtro: str, sr: int = 48000) -> float:
    """Retardo (s) que introduce un filtro de ffmpeg, medido con un barrido de prueba.
    afftdn retrasa la señal medio cuadro de análisis (25 ms en ffmpeg 8.1): hay que compensarlo o la voz
    llegaría tarde respecto al video."""
    import tempfile
    from .sincro import correlacionar
    from .util import decodificar
    d = tempfile.mkdtemp(prefix="deveyes_ret_")
    a, b = os.path.join(d, "a.wav"), os.path.join(d, "b.wav")
    try:
        ff(["-f", "lavfi", "-i", f"aevalsrc=0.5*sin(2*PI*(200+800*t)*t)*sin(PI*t*3):s={sr}:d=3", "-c:a", "pcm_s16le", a])
        ff(["-i", a, "-af", filtro, "-c:a", "pcm_s16le", b])
        r = correlacionar(decodificar(b, sr, alinear=False), decodificar(a, sr, alinear=False), sr, max_desfase=0.3)
        return round(r["desfase_s"] * sr) / sr
    finally:
        for f in (a, b):
            if os.path.exists(f):
                os.remove(f)
        os.rmdir(d)


def _medir_lufs(ruta: str, pre: str) -> dict | None:
    import subprocess
    af = (pre + "," if pre else "") + f"loudnorm=I={LUFS_VOZ}:TP=-1.5:LRA=11:print_format=json"
    p = subprocess.run([FFMPEG, "-hide_banner", "-nostdin", "-i", ruta, "-af", af, "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", p.stderr)
    if not m:
        return None
    d = json.loads(m.group(0))
    try:
        if float(d["input_i"]) < -70:
            return None
    except ValueError:
        return None
    return d


def _noisereduce(ruta: str, tramos_voz: list | None, out: str):
    import noisereduce as nr
    import soundfile as sf
    x, sr = sf.read(ruta, dtype="float32", always_2d=True)
    x = x.mean(axis=1)
    ruido = None
    if tramos_voz:
        m = np.ones(len(x), bool)
        for a, b in tramos_voz:
            m[int(a * sr):int(b * sr)] = False
        if m.sum() > sr * 0.5:
            ruido = x[m]
    y = nr.reduce_noise(y=x, sr=sr, y_noise=ruido, stationary=ruido is not None, prop_decrease=0.85)
    sf.write(out, np.clip(y, -1, 1), sr, subtype="PCM_16")


def compuerta(ruta: str, tramos: list, out: str, atenuacion_db: float = -40.0, margen: float = 0.15,
              rampa: float = 0.06):
    """Atenúa todo lo que queda fuera de los tramos de voz (quita la música que se cuela en la voz separada)."""
    import soundfile as sf
    x, sr = sf.read(ruta, dtype="float32", always_2d=True)
    x = x.mean(axis=1)
    g_min = 10 ** (atenuacion_db / 20)
    env = np.zeros(len(x), np.float32)
    t = np.arange(len(x), dtype=np.float64) / sr
    for a, b in tramos:
        i0, i1 = max(0, int((a - margen - rampa) * sr)), min(len(x), int((b + margen + rampa) * sr) + 1)
        tt = t[i0:i1]
        w = np.clip((tt - (a - margen - rampa)) / rampa, 0, 1) * np.clip(((b + margen + rampa) - tt) / rampa, 0, 1)
        env[i0:i1] = np.maximum(env[i0:i1], w)
    sf.write(out, np.clip(x * (g_min + (1 - g_min) * env), -1, 1), sr, subtype="PCM_16")


def limpiar_voz(ruta: str, reduccion: str | bool = "afftdn", normalizar: bool = True, tramos_voz: list | None = None,
                sr: int = 48000, cache_dir: str | None = None, usar_compuerta: bool = False, pasa_altos: bool = True) -> str:
    """Devuelve un WAV mono `sr` con la voz limpia. reduccion: 'afftdn' | 'noisereduce' | False.
    usar_compuerta: atenúa -40 dB fuera de `tramos_voz` (para voz separada con Demucs)."""
    if reduccion is True:
        reduccion = "afftdn"
    k = clave("limpiar2", id_archivo(ruta), reduccion or "", normalizar, sr, LUFS_VOZ,
              tramos_voz if usar_compuerta else None, pasa_altos)
    out = os.path.join(dir_cache("limpia", cache_dir), f"{k}.wav")
    if os.path.exists(out):
        return out
    fuente = ruta
    tmp_nr = None
    tmp_gate = None
    if usar_compuerta and tramos_voz is not None:
        tmp_gate = out[:-4] + f".gate{os.getpid()}_{threading.get_ident()}.wav"
        compuerta(ruta, tramos_voz, tmp_gate)
        fuente = ruta = tmp_gate
    pre = ["highpass=f=70"] if pasa_altos else ["anull"]  # (el IIR gira la fase de los graves)
    if reduccion == "noisereduce":
        try:
            tmp_nr = out[:-4] + f".nr{os.getpid()}_{threading.get_ident()}.wav"
            _noisereduce(ruta, tramos_voz, tmp_nr)
            fuente = tmp_nr
        except ImportError:
            reduccion = "afftdn"
    if reduccion == "afftdn":
        import soundfile as sf
        sr_in = sf.info(fuente).samplerate
        ret = retardo_filtro(AFFTDN, sr_in)
        pre.append(AFFTDN)
        if ret > 0:  # compensa el retardo del filtro: la voz debe quedar al mismo tiempo que el video
            pre.append(f"atrim=start_sample={int(round(ret * sr_in))},asetpts=PTS-STARTPTS,apad=pad_dur={ret:.6f}")
    cadena = ",".join(pre)
    if normalizar:
        med = _medir_lufs(fuente, cadena)
        if med:
            cadena += (f",loudnorm=I={LUFS_VOZ}:TP=-1.5:LRA=11:linear=true:measured_I={med['input_i']}:"
                       f"measured_TP={med['input_tp']}:measured_LRA={med['input_lra']}:"
                       f"measured_thresh={med['input_thresh']}:offset={med['target_offset']}")
    tmp = out[:-4] + f".tmp{os.getpid()}_{threading.get_ident()}.wav"
    ff(["-i", fuente, "-af", cadena, "-ac", 1, "-ar", sr, "-c:a", "pcm_s16le", tmp], desc="limpiar voz")
    os.replace(tmp, out)
    for f in (tmp_nr, tmp_gate):
        if f and os.path.exists(f):
            os.remove(f)
    return out
