# -*- coding: utf-8 -*-
"""Sincronización de un micrófono externo con el video por correlación cruzada (como PluralEyes).

Método: GCC-PHAT parcial (correlación cruzada con el espectro blanqueado, exponente 0.75) sobre audio
mono a 8 kHz filtrado a la banda 150-3800 Hz, más interpolación parabólica del pico (resolución
sub-muestra). La confianza es la altura del pico sobre el siguiente pico lejano (> 50 ms).

Convención: `desfase_s` = segundo del VIDEO en el que empieza el archivo externo.
   voz_en_video(t) = externo(t - desfase_s)
   desfase > 0: el externo empezó a grabar después que el video.
"""
from __future__ import annotations

import numpy as np

from .util import decodificar

SR_SYNC = 8000


def _preparar(x: np.ndarray, sr: int) -> np.ndarray:
    from scipy.signal import butter, sosfiltfilt
    sos = butter(4, [150, min(3800, sr / 2 - 100)], btype="band", fs=sr, output="sos")
    y = sosfiltfilt(sos, x).astype(np.float32)
    return y - y.mean()


def correlacionar(ref: np.ndarray, ext: np.ndarray, sr: int = SR_SYNC, max_desfase: float | None = None,
                  beta: float = 0.75) -> dict:
    """ref(t) ≈ ext(t - desfase). Devuelve {desfase_s, confianza, pico}."""
    a, b = _preparar(ref, sr), _preparar(ext, sr)
    n = 1
    while n < len(a) + len(b):
        n *= 2
    A = np.fft.rfft(a, n)
    B = np.fft.rfft(b, n)
    G = A * np.conj(B)
    G /= np.abs(G) ** beta + 1e-12
    c = np.fft.irfft(G, n)
    c = np.concatenate([c[-(len(b) - 1):], c[:len(a)]]) if len(b) > 1 else c[:len(a)]
    lags = np.arange(-(len(b) - 1), len(a))
    if max_desfase is not None:
        m = np.abs(lags) <= int(max_desfase * sr)
        c, lags = c[m], lags[m]
    ca = np.abs(c)
    i = int(np.argmax(ca))
    # interpolación parabólica
    frac = 0.0
    if 0 < i < len(ca) - 1:
        y0, y1, y2 = ca[i - 1], ca[i], ca[i + 1]
        den = y0 - 2 * y1 + y2
        if abs(den) > 1e-12:
            frac = 0.5 * (y0 - y2) / den
    lejos = np.abs(lags - lags[i]) > int(0.05 * sr)
    segundo = float(ca[lejos].max()) if lejos.any() else 0.0
    return dict(desfase_s=float((lags[i] + frac) / sr), confianza=round(float(ca[i] / (segundo + 1e-12)), 2),
                pico=float(ca[i]), invertido=bool(c[i] < 0))


def sincronizar(ruta_video: str, ruta_externo: str, pista_video: int = 0, pista_externo: int = 0,
                max_s: float | None = 600, max_desfase: float | None = None) -> dict:
    """Desfase del archivo externo respecto al video. Devuelve {desfase_s, desfase_ms, confianza, fiable}."""
    ref = decodificar(ruta_video, sr=SR_SYNC, pista=pista_video, dur=max_s)
    ext = decodificar(ruta_externo, sr=SR_SYNC, pista=pista_externo, dur=max_s)
    r = correlacionar(ref, ext, SR_SYNC, max_desfase=max_desfase)
    r["desfase_ms"] = round(r["desfase_s"] * 1000, 2)
    r["desfase_s"] = round(r["desfase_s"], 5)
    r["fiable"] = r["confianza"] >= 1.5
    return r
