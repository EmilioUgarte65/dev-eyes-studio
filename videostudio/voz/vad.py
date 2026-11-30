# -*- coding: utf-8 -*-
"""Detección de voz (VAD): silero-vad -> webrtcvad -> método por energía y bandas (numpy).

Todas devuelven tramos [t_ini, t_fin] en segundos del audio recibido. Por defecto (`auto`) se usa
silero-vad (red neuronal, CPU, ~1 ms por 30 ms de audio); si no está instalado, webrtcvad; y si tampoco,
el detector por energía en la banda de voz 250-3800 Hz con umbral adaptativo al ruido de fondo.
"""
from __future__ import annotations

import functools

import numpy as np

from .util import fusionar

SR_VAD = 16000


def _post(tramos, hueco, min_dur, pad, dur_total):
    tr = fusionar([[float(a), float(b)] for a, b in tramos], hueco)
    tr = [[max(0.0, a - pad), min(dur_total, b + pad)] for a, b in tr if b - a >= min_dur]
    return [[round(a, 3), round(b, 3)] for a, b in fusionar(tr, 0.0)]


@functools.lru_cache(maxsize=1)
def _modelo_silero():
    from silero_vad import load_silero_vad
    return load_silero_vad()


def vad_silero(x: np.ndarray, sr: int = SR_VAD, umbral: float = 0.5) -> list:
    import torch
    from silero_vad import get_speech_timestamps
    torch.set_num_threads(max(1, min(4, torch.get_num_threads())))
    ts = get_speech_timestamps(torch.from_numpy(np.ascontiguousarray(x, dtype=np.float32)), _modelo_silero(),
                               sampling_rate=sr, threshold=umbral, min_speech_duration_ms=200,
                               min_silence_duration_ms=150, speech_pad_ms=0, return_seconds=False)
    return [[t["start"] / sr, t["end"] / sr] for t in ts]


def vad_webrtc(x: np.ndarray, sr: int = SR_VAD, agresividad: int = 2) -> list:
    import webrtcvad
    v = webrtcvad.Vad(agresividad)
    n = int(sr * 0.03)
    pcm = (np.clip(x, -1, 1) * 32767).astype(np.int16)
    tr, ini = [], None
    for i in range(0, len(pcm) - n + 1, n):
        hab = v.is_speech(pcm[i:i + n].tobytes(), sr)
        t = i / sr
        if hab and ini is None:
            ini = t
        elif not hab and ini is not None:
            tr.append([ini, t])
            ini = None
    if ini is not None:
        tr.append([ini, len(pcm) / sr])
    return tr


def vad_energia(x: np.ndarray, sr: int = SR_VAD) -> list:
    """Energía en la banda de voz (250-3800 Hz) + planitud espectral, con umbral adaptativo e histéresis."""
    hop = int(sr * 0.01)
    win = int(sr * 0.03)
    if len(x) < win:
        return []
    nfr = 1 + (len(x) - win) // hop
    f = np.fft.rfftfreq(win, 1 / sr)
    banda = (f >= 250) & (f <= 3800)
    ventana = np.hanning(win)[None, :]
    e, frac, plan = np.empty(nfr), np.empty(nfr), np.empty(nfr)
    for i0 in range(0, nfr, 4000):  # por bloques: memoria acotada en audios largos
        i1 = min(nfr, i0 + 4000)
        idx = np.arange(win)[None, :] + hop * np.arange(i0, i1)[:, None]
        S = np.abs(np.fft.rfft(x[idx] * ventana, axis=1)) ** 2 + 1e-12
        Sb = S[:, banda]
        e[i0:i1] = 10 * np.log10(Sb.sum(axis=1))
        frac[i0:i1] = Sb.sum(axis=1) / S.sum(axis=1)
        plan[i0:i1] = np.exp(np.mean(np.log(Sb), axis=1)) / np.mean(Sb, axis=1)  # 0 tonal .. 1 ruido
    piso = np.percentile(e, 15)
    techo = np.percentile(e, 95)
    alto = piso + max(6.0, 0.45 * (techo - piso))
    bajo = piso + max(4.0, 0.30 * (techo - piso))
    cand = (frac > 0.3) & (plan < 0.45)
    # suavizado 90 ms
    k = 9
    e_s = np.convolve(e, np.ones(k) / k, mode="same")
    act = np.zeros(nfr, bool)
    on = False
    for i in range(nfr):
        if not on and e_s[i] > alto and cand[i]:
            on = True
        elif on and e_s[i] < bajo:
            on = False
        act[i] = on
    tr, ini = [], None
    for i, a in enumerate(act):
        t = (i * hop + win / 2) / sr
        if a and ini is None:
            ini = t
        elif not a and ini is not None:
            tr.append([ini, t])
            ini = None
    if ini is not None:
        tr.append([ini, len(x) / sr])
    return tr


def metodos_disponibles() -> list:
    out = []
    try:
        import silero_vad  # noqa: F401
        import torch  # noqa: F401
        out.append("silero")
    except Exception:
        pass
    try:
        import webrtcvad  # noqa: F401
        out.append("webrtc")
    except Exception:
        pass
    out.append("energia")
    return out


def detectar_voz_separada(voz: np.ndarray, mezcla: np.ndarray, sr: int = SR_VAD, metodo: str = "auto",
                          hueco: float = 0.35, min_dur: float = 0.25, pad: float = 0.05) -> list:
    """VAD para voz separada con Demucs: tramos detectados en la voz Y confirmados en la mezcla original.

    Demucs deja pasar a la pista de voz algo de la música (sobre todo leads melódicos, como los 8-bit);
    exigir que la mezcla también "suene a voz" elimina esos falsos positivos y afina los bordes."""
    from .util import interseccion
    a = detectar_voz(voz, sr, metodo=metodo, hueco=0.0, min_dur=0.0, pad=0.0)
    b = detectar_voz(mezcla, sr, metodo=metodo, hueco=0.0, min_dur=0.0, pad=0.0)
    comun = []
    for x0, x1 in b:
        comun += interseccion(a, x0, x1)
    dur = min(len(voz), len(mezcla)) / sr
    return _post(comun, hueco, min_dur, pad, dur) if comun else []


def detectar_voz(x: np.ndarray, sr: int = SR_VAD, metodo: str = "auto", hueco: float = 0.35,
                 min_dur: float = 0.25, pad: float = 0.05, devolver_metodo: bool = False):
    """Tramos de voz [[t0, t1], ...] (s). `hueco`: pausas menores se unen (no cortar a media frase).
    `pad`: margen a cada lado. x debe ser mono float32 a `sr` (se remuestrea a 16 kHz si hace falta)."""
    x = np.asarray(x, dtype=np.float32)
    if x.ndim > 1:
        x = x.mean(axis=1)
    if sr != SR_VAD:
        from scipy.signal import resample_poly
        from math import gcd
        g = gcd(sr, SR_VAD)
        x = resample_poly(x, SR_VAD // g, sr // g).astype(np.float32)
        sr = SR_VAD
    dur = len(x) / sr
    orden = metodos_disponibles() if metodo == "auto" else [metodo]
    ultimo = None
    for m in orden:
        try:
            if m == "silero":
                tr = vad_silero(x, sr)
            elif m == "webrtc":
                tr = vad_webrtc(x, sr)
            elif m == "energia":
                tr = vad_energia(x, sr)
            else:
                raise ValueError(f"método de VAD desconocido: {m}")
            res = _post(tr, hueco, min_dur, pad, dur)
            return (res, m) if devolver_metodo else res
        except ImportError as e:
            ultimo = e
            continue
    raise RuntimeError(f"ningún VAD disponible ({ultimo})")
