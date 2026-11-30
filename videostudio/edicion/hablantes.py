# -*- coding: utf-8 -*-
"""Hablantes con una heurística ligera (sin pyannote): tono (F0) por frase y dos grupos si se separan claramente.

    from videostudio.edicion import hablantes
    h, info = hablantes.asignar(x16k, palabras, frases)   # h = ["h1", "h1", "h2", ...] (uno por palabra)
    info -> {"n": 2, "f0_hz": [128.0, 214.0], "metodo": "tono"}

F0 por autocorrelación en ventanas de 40 ms (cada 10 ms) solo dentro de las palabras; mediana por frase; k-medias
de 2 grupos en log2(F0). Se aceptan 2 hablantes solo si los centros están a >= 3 semitonos, cada grupo tiene
>= 15 % de las frases y la separación es >= 2 desviaciones. Si no, todos son «h1». Límite honesto: dos voces con
tono parecido quedan como una; el lado de la cara (G) se puede sumar después (`pistas_cara`).
"""
from __future__ import annotations

SR = 16000


def f0_cuadros(x, t0: float, t1: float, sr: int = SR, ventana: float = 0.04, paso: float = 0.01,
               fmin: float = 70.0, fmax: float = 400.0, umbral: float = 0.45):
    """F0 (Hz) de los cuadros sonoros de [t0, t1] (lista vacía si no hay)."""
    import numpy as np
    w, h = int(sr * ventana), int(sr * paso)
    i0, i1 = max(0, int(t0 * sr)), min(len(x), int(t1 * sr))
    if i1 - i0 < w:
        return np.zeros(0)
    ini = np.arange(i0, i1 - w + 1, h)
    fr = np.stack([x[i:i + w] for i in ini]).astype(np.float64)
    fr -= fr.mean(axis=1, keepdims=True)
    fr *= np.hanning(w)
    n = 1 << int(np.ceil(np.log2(2 * w)))
    X = np.fft.rfft(fr, n=n, axis=1)
    ac = np.fft.irfft(np.abs(X) ** 2, n=n, axis=1)[:, :w]
    r0 = ac[:, :1] + 1e-12
    acn = ac / r0
    lmin, lmax = int(sr / fmax), min(w - 2, int(sr / fmin))
    seg = acn[:, lmin:lmax]
    k = np.argmax(seg, axis=1)
    pico = seg[np.arange(len(k)), k]
    lag = (k + lmin).astype(np.float64)
    # interpolación parabólica del pico
    a = acn[np.arange(len(k)), np.clip(k + lmin - 1, 0, w - 1)]
    b = pico
    c = acn[np.arange(len(k)), np.clip(k + lmin + 1, 0, w - 1)]
    den = a - 2 * b + c
    lag = lag + np.where(np.abs(den) > 1e-9, 0.5 * (a - c) / den, 0.0)
    energia = r0[:, 0]
    ok = (pico >= umbral) & (energia > np.percentile(energia, 30) if len(energia) > 3 else pico >= umbral)
    return (sr / lag[ok]) if ok.any() else np.zeros(0)


def _kmedias2(v):
    import numpy as np
    c = np.array([np.percentile(v, 20), np.percentile(v, 80)], dtype=np.float64)
    for _ in range(30):
        lab = np.argmin(np.abs(v[:, None] - c[None, :]), axis=1)
        nc = np.array([v[lab == j].mean() if (lab == j).any() else c[j] for j in (0, 1)])
        if np.allclose(nc, c):
            break
        c = nc
    return c, lab


def asignar(x, palabras: list, frases: list, *, sr: int = SR) -> tuple[list, dict]:
    """Un hablante por palabra («h1», «h2») y un resumen."""
    import numpy as np
    n = len(palabras)
    if x is None or not n or not frases:
        return ["h1"] * n, {"n": 1, "metodo": "ninguno"}
    pos = {w["i"]: k for k, w in enumerate(palabras)}
    f0_fr = []
    for f in frases:
        vals = []
        for i in range(f["i0"], f["i1"] + 1):
            w = palabras[pos[i]] if i in pos else None
            if w is not None:
                vals.extend(f0_cuadros(x, w["a"], w["b"], sr=sr).tolist())
        f0_fr.append(float(np.median(vals)) if len(vals) >= 3 else None)
    vals = np.array([np.log2(v) for v in f0_fr if v], dtype=np.float64)
    info = {"n": 1, "metodo": "tono"}
    if len(vals) >= 4:
        c, lab = _kmedias2(vals)
        sep = abs(c[1] - c[0])
        cuota = min((lab == 0).mean(), (lab == 1).mean())
        disp = np.sqrt(np.mean([(vals[lab == j] - c[j]).var() for j in (0, 1) if (lab == j).sum() > 1] or [0.0]))
        if sep >= 0.25 and cuota >= 0.15 and sep >= 2.0 * max(disp, 1e-6):
            info = {"n": 2, "f0_hz": [round(float(2 ** c[0]), 1), round(float(2 ** c[1]), 1)], "metodo": "tono"}
            primero = None
            etiq_fr = []
            ult = None
            for v in f0_fr:
                if v is None:
                    etiq_fr.append(ult)
                    continue
                j = int(np.argmin(np.abs(np.log2(v) - c)))
                if primero is None:
                    primero = j
                ult = "h1" if j == primero else "h2"
                etiq_fr.append(ult)
            etiq_fr = [e or "h1" for e in etiq_fr]
            out = ["h1"] * n
            for f, e in zip(frases, etiq_fr):
                for i in range(f["i0"], f["i1"] + 1):
                    if i in pos:
                        out[pos[i]] = e
            return out, info
        if len(vals):
            info["f0_hz"] = [round(float(2 ** np.median(vals)), 1)]
    return ["h1"] * n, info
