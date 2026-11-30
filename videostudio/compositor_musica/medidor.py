# -*- coding: utf-8 -*-
"""Sonoridad BS.1770 y pico real rápidos (numba); sin numba se usan los de `musica_original.dsp` (mismo resultado)."""
from __future__ import annotations

import math

import numpy as np

from videostudio.musica_original import dsp
from videostudio.musica_original.dsp import SR

from .sf2 import HAY_NUMBA, njit

_C = np.array(list(dsp._K1[0]) + list(dsp._K1[1]) + list(dsp._K2[0]) + list(dsp._K2[1]), np.float64)
_H4 = np.array(dsp._FASES4, np.float32)


@njit(cache=True, fastmath=True, nogil=True)
def _bloques_k(x, c, b):
    """Energía ponderada K por bloques de `b` muestras (suma de canales)."""
    n = x.shape[0]
    out = np.zeros(n // b + 1)
    for ch in range(2):
        p1 = p2 = q1 = q2 = 0.0      # forma directa II transpuesta, dos biquads
        for i in range(n):
            v = float(x[i, ch])
            y = c[0] * v + p1
            p1 = c[1] * v - c[4] * y + p2
            p2 = c[2] * v - c[5] * y
            w = c[6] * y + q1
            q1 = c[7] * y - c[10] * w + q2
            q2 = c[8] * y - c[11] * w
            out[i // b] += w * w
    return out / b


@njit(cache=True, fastmath=True, nogil=True)
def _pico4(x, h, minimo):
    """Envolvente de pico real (4×); donde la muestra y vecinas no llegan a `minimo` se deja el pico de muestra."""
    n = x.shape[0]
    T = h.shape[1]
    m = T // 2
    out = np.zeros(n, np.float32)
    for ch in range(2):
        for i in range(n):
            a = abs(x[i, ch])
            if a > out[i]:
                out[i] = a
            lo = i - 1 if i > 0 else 0
            hi = i + 1 if i < n - 1 else n - 1
            if a < minimo and abs(x[lo, ch]) < minimo and abs(x[hi, ch]) < minimo:
                continue
            if i < m or i > n - m - 1:
                continue
            for f in range(4):
                s = 0.0
                for k in range(T):
                    s += x[i + m - 1 - k, ch] * h[f, k]
                if s < 0:
                    s = -s
                if s > out[i]:
                    out[i] = s
    return out


def _nb() -> bool:
    return HAY_NUMBA and dsp.numba_activo()


def _f32(x):
    return np.ascontiguousarray(x, np.float32)


def sonoridad_activa(x) -> float:
    """Sonoridad K (dB) solo donde suena (bloques de 0.2 s a menos de 12 dB del más fuerte)."""
    if _nb():
        e = _bloques_k(_f32(x), _C, SR // 5)
    else:
        y = dsp.k_ponderar(x)
        p = (y ** 2).sum(1)
        b = SR // 5
        n = max(1, p.shape[0] // b)
        e = p[: n * b].reshape(n, -1).mean(1)
    m = float(e.max())
    if m <= 1e-12:
        return -120.0
    return -0.691 + 10 * math.log10(float(e[e > m * 0.06].mean()))


def lufs(x) -> float:
    """Sonoridad integrada BS.1770-4 (bloques de 0.4 s cada 0.1 s, compuertas −70 y −10)."""
    if not _nb() or x.shape[0] < SR // 2:
        return dsp.lufs(x)
    e = _bloques_k(_f32(x), _C, SR // 10)[: x.shape[0] // (SR // 10)]
    z = np.convolve(e, np.ones(4) / 4, "valid")
    z = z[z > 10 ** ((-70 + 0.691) / 10)]
    if not z.size:
        return float("-inf")
    r = z.mean() * 0.1
    z = z[z > r]
    return float(-0.691 + 10 * math.log10(z.mean()))


def sonoridad_corta(x, seg: float = 0.4) -> np.ndarray:
    """Curva de sonoridad momentánea (dB) cada 0.1 s."""
    if _nb():
        e = _bloques_k(_f32(x), _C, SR // 10)
    else:
        p = (dsp.k_ponderar(x) ** 2).sum(1)
        n = p.shape[0] // (SR // 10)
        e = p[: n * (SR // 10)].reshape(n, -1).mean(1)
    k = max(1, int(seg * 10))
    z = np.convolve(e, np.ones(k) / k, "same")
    return -0.691 + 10 * np.log10(np.maximum(z, 1e-12))


def pico_real(x, minimo: float = 0.0) -> np.ndarray:
    if not _nb():
        return dsp.pico_real(np.asarray(x, np.float64))
    return _pico4(_f32(x), _H4, float(minimo))


def pico_dbtp(x) -> float:
    if not np.size(x):
        return -240.0
    pk = float(np.abs(x).max())
    return dsp.db(float(pico_real(x, pk * 0.6).max()))


def limitar(x, techo_db: float = -1.6, techo_tp_db: float = -1.4, anticipacion: float = 0.004, salida: float = 0.08):
    """Limitador con anticipación (como `dsp.limitar`, más rápido). Regresa (señal, reducción máxima dB)."""
    if not _nb():
        return dsp.limitar(np.asarray(x, np.float64), techo_db, techo_tp_db, anticipacion, salida)
    x = _f32(x)
    techo = 10 ** (techo_db / 20)
    tp = 10 ** (techo_tp_db / 20)
    pk = np.abs(x).max(1)
    nec = np.minimum(1.0, techo / np.maximum(pk, 1e-9))
    nec = np.minimum(nec, tp / np.maximum(pico_real(x, techo * 0.6), 1e-9))
    if nec.min() >= 1.0:
        return x, 0.0
    w = dsp.muestras(anticipacion)
    B = 48
    n = nec.shape[0]
    nb = -(-n // B)
    b = np.concatenate([nec, np.ones(nb * B - n, nec.dtype)]).reshape(nb, B).min(1)
    k = w // B + 1
    b = np.minimum.reduce([np.concatenate([b[j:], np.ones(j)]) if j >= 0 else np.concatenate([np.ones(-j), b[:j]]) for j in range(-1, k + 1)])
    ar = math.exp(-B / (salida * SR))
    seg = np.empty(nb)
    y = 1.0
    for i in range(nb):
        v = b[i]
        y = v if v < y else v + (y - v) * ar
        seg[i] = y
    s = np.convolve(np.concatenate([np.full(k, seg[0]), seg, np.full(k, seg[-1])]), np.ones(k) / k, "same")[k:-k] if k > 1 else seg
    g = np.interp(np.arange(n), np.arange(nb) * B + B / 2, s)
    g = np.minimum(g, nec)
    return (x * g[:, None]).astype(np.float32), -dsp.db(float(g.min()))
