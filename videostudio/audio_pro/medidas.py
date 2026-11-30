# -*- coding: utf-8 -*-
"""Verificación «sin oídos» de una mezcla de `audio_pro` (como `verificar.py` de la entrevista v2).

- `verificar(carpeta_stems)`: voz sobre música+efectos+ambiente en 300–4000 Hz por palabra (RMS en la ventana de
  cada palabra, peor canal del fondo), sonoridad integrada y pico verdadero de `mezcla.wav` (ebur128 de ffmpeg).
- `clics(voz, cortes)`: busca discontinuidades en los cortes de la voz (segunda diferencia contra su entorno).
- `espectrograma(carpeta_stems, salida_png)`: espectrograma de la mezcla + envolventes de voz/música/efectos + barras
  de voz/fondo por palabra (rojo = bajo el umbral), para revisar con los ojos lo que no se puede oír.

    from videostudio.audio_pro.medidas import verificar, espectrograma
    r = verificar(r"...\\cache\\audio_pro\\<clave>")
    r["voz_sobre_resto_db_min"], r["p05"], r["palabras_bajo_umbral"], r["lufs_i"], r["tp"]
"""
from __future__ import annotations

import json
import os

import numpy as np

from .util import SR, leer

STEMS_FONDO = ("musica", "sfx", "ambiente")


def _stem(carpeta: str, nombre: str):
    for ext in (".flac", ".wav"):
        r = os.path.join(carpeta, nombre + ext)
        if os.path.isfile(r):
            return r
    return None


def _palabras(carpeta: str) -> tuple[list[dict], str]:
    r = os.path.join(carpeta, "palabras.json")
    if not os.path.isfile(r):
        return [], "ninguna"
    with open(r, encoding="utf-8") as fh:
        d = json.load(fh)
    if isinstance(d, dict):
        return d.get("palabras") or [], d.get("origen", "linea")
    return d, "linea"


def verificar(ruta_stems: str, *, umbral: float = 10.0) -> dict:
    """{voz_sobre_resto_db_min, p05, palabras_bajo_umbral [k], lufs_i, tp, n_palabras, pct_ok, umbral, peores}."""
    from ..engine.qa import sonoridad
    from .mezcla import relacion_palabras
    out = {"voz_sobre_resto_db_min": None, "p05": None, "palabras_bajo_umbral": [], "lufs_i": None, "tp": None,
           "n_palabras": 0, "pct_ok": None, "umbral": umbral, "peores": []}
    mz = os.path.join(ruta_stems, "mezcla.wav")
    if os.path.isfile(mz):
        s = sonoridad(mz)
        out["lufs_i"], out["tp"], out["lra"] = s.get("lufs_i"), s.get("tp"), s.get("lra")
    rv = _stem(ruta_stems, "voz")
    palabras, origen = _palabras(ruta_stems)
    out["palabras_origen"] = origen
    if not rv or not palabras:
        return out
    v = leer(rv, canales=1)
    fondo = np.zeros((v.size, 2))
    for nom in STEMS_FONDO:
        r = _stem(ruta_stems, nom)
        if r:
            x = leer(r, canales=2)
            m = min(x.shape[0], fondo.shape[0])
            fondo[:m] += x[:m]
    rel = relacion_palabras(v, fondo, palabras)
    if not rel:
        return out
    vals = np.array([w["rel"] for w in rel])
    out.update(voz_sobre_resto_db_min=round(float(vals.min()), 2), p05=round(float(np.percentile(vals, 5)), 2),
               palabras_bajo_umbral=[w.get("k", i) for i, w in enumerate(rel) if w["rel"] < umbral],
               n_palabras=len(rel), pct_ok=round(100.0 * float((vals >= umbral).mean()), 2),
               mediana=round(float(np.median(vals)), 2),
               peores=[{"k": w.get("k"), "t0": w["t0"], "t1": w["t1"], "rel": w["rel"]}
                       for w in sorted(rel, key=lambda w: w["rel"])[:5]])
    return out


def clics(voz: np.ndarray, cortes: list, *, ventana_ms: float = 3.0, factor: float = 4.0) -> list[float]:
    """Cortes donde la voz da un salto (clic): |segunda diferencia| en ±3 ms > `factor`× la del entorno (±60 ms)."""
    x = np.asarray(voz, dtype=np.float64)
    if x.ndim > 1:
        x = x.mean(1)
    d2 = np.abs(np.diff(x, 2))
    malos = []
    w = int(ventana_ms / 1000 * SR)
    e = int(0.06 * SR)
    for t in cortes:
        i = int(round(t * SR))
        if i - e < 0 or i + e >= d2.size:
            continue
        pico = float(d2[i - w:i + w].max())
        entorno = np.concatenate([d2[i - e:i - w], d2[i + w:i + e]])
        ref = float(np.percentile(entorno, 99.5)) + 1e-9
        if pico > factor * ref and pico > 1e-3:
            malos.append(round(float(t), 4))
    return malos


def espectrograma(ruta_stems: str, salida_png: str, *, zonas: list | None = None, umbral: float = 10.0) -> str:
    """PNG con espectrograma de la mezcla, envolventes de los stems y voz/fondo por palabra."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from scipy.signal import spectrogram

    from .mezcla import relacion_palabras
    mz = leer(os.path.join(ruta_stems, "mezcla.wav"), canales=1)
    dur = mz.size / SR
    filas = 3 + (1 if zonas else 0)
    fig, ax = plt.subplots(filas, 1, figsize=(max(12, dur * 0.6), 3.2 * filas), sharex=not zonas,
                           gridspec_kw={"height_ratios": [3, 1.6, 1.4] + ([2] if zonas else [])})
    f, t, S = spectrogram(mz, SR, nperseg=2048, noverlap=2048 - 512, mode="psd")
    ax[0].pcolormesh(t, f, 10 * np.log10(S + 1e-14), vmin=-130, vmax=-40, cmap="magma", shading="auto")
    ax[0].set_yscale("symlog", linthresh=200)
    ax[0].set_ylim(30, 20000)
    ax[0].set_ylabel("Hz")
    ax[0].set_title("mezcla", loc="left")
    colores = {"voz": "#2a9d8f", "musica": "#e9c46a", "sfx": "#e76f51", "ambiente": "#8d99ae"}
    blk = 2400
    for nom, c in colores.items():
        r = _stem(ruta_stems, nom)
        if not r:
            continue
        x = leer(r, canales=1)
        nb = x.size // blk
        e = 20 * np.log10(np.sqrt((x[: nb * blk].reshape(nb, blk) ** 2).mean(1)) + 1e-9)
        ax[1].plot(np.arange(nb) * blk / SR, e, lw=0.9, label=nom, color=c)
    ax[1].set_ylim(-75, -5)
    ax[1].set_ylabel("dB rms (50 ms)")
    ax[1].legend(loc="upper right", ncol=4)
    ax[1].grid(alpha=0.3)
    palabras, _ = _palabras(ruta_stems)
    rv = _stem(ruta_stems, "voz")
    if palabras and rv:
        v = leer(rv, canales=1)
        fondo = np.zeros((v.size, 2))
        for nom in STEMS_FONDO:
            r = _stem(ruta_stems, nom)
            if r:
                x = leer(r, canales=2)
                m = min(x.shape[0], v.size)
                fondo[:m] += x[:m]
        rel = relacion_palabras(v, fondo, palabras)
        ax[2].bar([(w["t0"] + w["t1"]) / 2 for w in rel], [w["rel"] for w in rel],
                  width=[max(0.04, w["t1"] - w["t0"]) for w in rel],
                  color=["#d62828" if w["rel"] < umbral else "#2a9d8f" for w in rel])
    ax[2].axhline(umbral, color="k", lw=1, ls="--")
    ax[2].set_ylabel("voz/fondo dB\n300-4000 Hz")
    ax[2].set_ylim(0, 45)
    ax[2].set_xlim(0, dur)
    ax[2].set_xlabel("s")
    if zonas:
        a, b, tit = zonas[0]
        seg = mz[int(max(0, a) * SR):int(b * SR)]
        f, t, S = spectrogram(seg, SR, nperseg=1024, noverlap=768, mode="psd")
        ax[3].pcolormesh(t + a, f, 10 * np.log10(S + 1e-14), vmin=-130, vmax=-40, cmap="magma", shading="auto")
        ax[3].set_yscale("symlog", linthresh=200)
        ax[3].set_ylim(30, 20000)
        ax[3].set_title(f"zoom {tit} {a:.2f}-{b:.2f} s", loc="left")
    plt.tight_layout()
    os.makedirs(os.path.dirname(os.path.abspath(salida_png)), exist_ok=True)
    plt.savefig(salida_png, dpi=60)
    plt.close(fig)
    return os.path.abspath(salida_png)
