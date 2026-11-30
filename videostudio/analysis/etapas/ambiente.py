# -*- coding: utf-8 -*-
"""Audio de ambiente sin modelos: picos de energía y aplausos probables (ruido ancho: planitud espectral alta en
1-8 kHz con energía sostenida). Las risas no se detectan de forma fiable con esta heurística."""
from __future__ import annotations

import numpy as np

from .. import ffutil

SR = 16000


def _tramos(mask: np.ndarray, hop: float, min_s: float) -> list:
    out, i, n = [], 0, len(mask)
    while i < n:
        if mask[i]:
            j = i
            while j < n and mask[j]:
                j += 1
            if (j - i) * hop >= min_s:
                out.append([round(i * hop, 1), round(j * hop, 1)])
            i = j
        else:
            i += 1
    return out


def analizar_ambiente(ruta: str, params: dict) -> dict:
    y = ffutil.audio_mono(ruta, SR)
    hop = float(params["hop"])
    h = int(SR * hop)
    n = len(y) // h
    if n < 8:
        return {"picos": [], "aplausos": [], "hop": hop}
    fr = y[: n * h].reshape(n, h)
    db = 20 * np.log10(np.sqrt((fr ** 2).mean(axis=1)) + 1e-9)
    win = np.hanning(2048).astype(np.float32)
    seg = fr[:, :2048] * win
    mag = np.abs(np.fft.rfft(seg, axis=1)) + 1e-9
    f = np.fft.rfftfreq(2048, 1 / SR)
    banda = mag[:, (f >= 1000) & (f <= 7500)]
    plan = np.exp(np.log(banda).mean(axis=1)) / banda.mean(axis=1)   # 0-1 (1 = ruido blanco)
    frac_banda = (banda ** 2).sum(axis=1) / (mag ** 2).sum(axis=1)    # un golpe grave no es aplauso
    plan = np.where(frac_banda > 0.25, plan, 0.0)
    k = max(1, int(1.0 / hop))
    suave = np.convolve(db, np.ones(k) / k, mode="same")
    med = float(np.median(suave))
    # picos: máximos locales > p90 y > mediana + 8 dB, separados >= 8 s
    umbral = max(float(np.percentile(suave, 90)), med + 8)
    orden = np.argsort(-suave)
    picos, sep = [], int(8 / hop)
    for i in orden:
        if suave[i] < umbral or len(picos) >= 10:
            break
        if all(abs(i - j) >= sep for j in picos):
            picos.append(int(i))
    picos = sorted(picos)
    plan_s = np.convolve(plan, np.ones(k) / k, mode="same")
    aplausos = _tramos((plan_s > 0.35) & (suave > med + 6), hop, 1.5)
    return {"hop": hop, "db_mediana": round(med, 1),
            "picos": [[round(i * hop, 1), round(float(suave[i] - med), 1)] for i in picos],
            "aplausos": aplausos, "golpes": golpes(y)}


def golpes(y: np.ndarray, sr: int = SR, paso: float = 0.02, salto_db: float = 12.0, max_n: int = 400) -> list:
    """Transitorios fuertes (golpe, portazo, disparo, aplauso suelto): [[t, dB de subida], ...]. Ventanas de 20 ms;
    un golpe = el nivel sube >= `salto_db` sobre el mínimo de los 100 ms previos y queda >= mediana + 10 dB."""
    h = int(sr * paso)
    n = len(y) // h
    if n < 10:
        return []
    db = 20 * np.log10(np.sqrt((y[: n * h].reshape(n, h) ** 2).mean(axis=1)) + 1e-9)
    med = float(np.median(db))
    prev = np.minimum.reduce([np.roll(db, k) for k in range(1, 6)])
    prev[:5] = db[:5]
    subida = db - prev
    cand = np.where((subida >= salto_db) & (db >= med + 10))[0]
    out, ult = [], -1e9
    for i in cand:
        if (i - ult) * paso >= 0.25:
            out.append([round(i * paso, 2), round(float(subida[i]), 1)])
            ult = i
    if len(out) > max_n:
        out = sorted(sorted(out, key=lambda g: -g[1])[:max_n])
    return out
