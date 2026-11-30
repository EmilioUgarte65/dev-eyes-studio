"""Análisis de música sin LLM: BPM, primer beat, rejilla de beats y downbeats, secciones por energía.

Pensado para música con tempo estable (BGM, electrónica, corporativa). Pasos:
  1. Decodifica a mono 22.05 kHz con ffmpeg (sirve para WAV/MP3/M4A y para la pista de un video).
  2. Envolvente de onsets (librosa si está; si no, flujo espectral con numpy) con salto de 128
     muestras (~5.8 ms) para tener precisión fina en la fase.
  3. BPM inicial por autocorrelación de la envolvente y refinamiento por "peine": se prueba
     BPM ±3 % en pasos de 0.02 y todas las fases, y gana la rejilla que más energía de onset captura.
  4. Downbeats: de las 4 fases posibles del compás, la que más golpe grave (bombo) y más saltos de
     energía concentra.
  5. Secciones: energía RMS por compás agrupada en frases de 4 compases; frases vecinas parecidas
     se fusionan y se etiquetan intro / build / drop / break / outro / medio.
"""
from __future__ import annotations

import math
import time

import numpy as np

from . import ffutil

try:
    import librosa  # type: ignore
    _HAY_LIBROSA = True
except Exception:  # pragma: no cover
    _HAY_LIBROSA = False

SR = 22050
HOP = 128
PARAMS_AUDIO = {"beats_por_compas": 4, "compases_por_frase": 4, "bpm_min": 70.0, "bpm_max": 180.0}


def _stft_mag(y: np.ndarray, n_fft: int = 1024, hop: int = HOP) -> np.ndarray:
    if y.size < n_fft:
        y = np.pad(y, (0, n_fft - y.size))
    n = 1 + (y.size - n_fft) // hop
    idx = np.arange(n_fft)[None, :] + hop * np.arange(n)[:, None]
    ventana = np.hanning(n_fft).astype(np.float32)
    # por bloques para no reventar memoria en pistas largas
    out = []
    for k in range(0, n, 4096):
        out.append(np.abs(np.fft.rfft(y[idx[k:k + 4096]] * ventana, axis=1)).astype(np.float32))
    return np.concatenate(out, axis=0)  # (frames, bins)


def _onsets_numpy(y: np.ndarray, sr: int) -> tuple[np.ndarray, np.ndarray]:
    """(envolvente general, envolvente grave <150 Hz) con flujo espectral log."""
    S = np.log1p(10.0 * _stft_mag(y))
    flujo = np.maximum(0.0, np.diff(S, axis=0, prepend=S[:1]))
    freqs = np.fft.rfftfreq(1024, 1.0 / sr)
    general = flujo.mean(axis=1)
    grave = flujo[:, freqs < 150].mean(axis=1)
    return general, grave


def _onsets(y: np.ndarray, sr: int) -> tuple[np.ndarray, np.ndarray]:
    if _HAY_LIBROSA:
        general = librosa.onset.onset_strength(y=y, sr=sr, hop_length=HOP, n_fft=1024)
        grave = librosa.onset.onset_strength(y=y, sr=sr, hop_length=HOP, n_fft=1024, fmax=150, n_mels=8)
        return general.astype(np.float32), grave.astype(np.float32)
    return _onsets_numpy(y, sr)


def _bpm_inicial(env: np.ndarray, p: dict, desde: float = 0.0) -> float:
    """BPM por autocorrelación de la envolvente de onsets (hasta 120 s desde que empieza a sonar).

    Probado contra librosa.beat.beat_track: es ~50x más rápido y en la pista de referencia da
    120.2 BPM contra 117.5 de beat_track (el real es 120); el peine lo afina después.
    """
    fr = SR / HOP
    a = int(desde * fr)
    e = env[a:a + int(fr * 120)]
    e = e - e.mean()
    ac = np.correlate(e, e, mode="full")[len(e) - 1:]
    lag_min, lag_max = int(fr * 60 / p["bpm_max"]), int(fr * 60 / p["bpm_min"])
    lag_max = min(lag_max, len(ac) - 1)
    lag = lag_min + int(np.argmax(ac[lag_min:lag_max]))
    return 60.0 * fr / lag


def _peine(env: np.ndarray, fr: float, bpm0: float) -> tuple[float, float, float]:
    """Refina BPM y fase. Devuelve (bpm, fase_s, calidad)."""
    n = env.size
    env_n = env / (env.mean() + 1e-9)
    mejor = (bpm0, 0.0, -1.0)
    for bpm in np.arange(bpm0 * 0.97, bpm0 * 1.03, 0.02):
        periodo = 60.0 / bpm * fr  # en cuadros de envolvente
        k = np.arange(int(n / periodo))
        if k.size < 8:
            continue
        fases = np.arange(0, periodo, 1.0)
        pos = np.rint(fases[:, None] + k[None, :] * periodo).astype(int)
        pos = np.clip(pos, 0, n - 1)
        puntajes = env_n[pos].mean(axis=1)
        j = int(np.argmax(puntajes))
        if puntajes[j] > mejor[2]:
            mejor = (float(bpm), float(fases[j] / fr), float(puntajes[j]))
    return mejor


def _fase(env: np.ndarray, fr: float, bpm: float) -> tuple[float, float]:
    """Mejor fase (s) para un BPM fijo, con resolución de un cuadro de envolvente (~5.8 ms)."""
    n = env.size
    env_n = env / (env.mean() + 1e-9)
    periodo = 60.0 / bpm * fr
    k = np.arange(max(1, int(n / periodo)))
    fases = np.arange(0, periodo, 1.0)
    pos = np.clip(np.rint(fases[:, None] + k[None, :] * periodo).astype(int), 0, n - 1)
    puntajes = env_n[pos].mean(axis=1)
    j = int(np.argmax(puntajes))
    return float(fases[j] / fr), float(puntajes[j])


def _rms_db(y: np.ndarray, sr: int, t0: float, t1: float) -> float:
    a, b = int(t0 * sr), int(t1 * sr)
    tramo = y[a:b]
    if tramo.size == 0:
        return -120.0
    return 20 * math.log10(float(np.sqrt(np.mean(tramo ** 2))) + 1e-9)


def analizar_audio(ruta: str, meta: dict, params: dict | None = None, log=print) -> dict:
    p = dict(PARAMS_AUDIO, **(params or {}))
    t_ini = time.perf_counter()
    y = ffutil.audio_mono(ruta, SR)
    dur = y.size / SR
    if dur < 2.0:
        return {"tipo": "audio", "dur": round(dur, 2), "error": "audio demasiado corto"}
    env, grave = _onsets(y, SR)
    fr = SR / HOP

    # inicio real de la música (primer momento con nivel > -45 dBFS)
    ventana = int(0.02 * SR)
    niveles = np.sqrt(np.convolve(y ** 2, np.ones(ventana) / ventana, mode="same")[::ventana])
    sonando = np.nonzero(20 * np.log10(niveles + 1e-9) > -45)[0]
    inicio = float(sonando[0] * ventana / SR) if sonando.size else 0.0

    bpm0 = _bpm_inicial(env, p, inicio)
    while bpm0 < p["bpm_min"]:
        bpm0 *= 2
    while bpm0 > p["bpm_max"]:
        bpm0 /= 2
    bpm, fase, calidad = _peine(env, fr, bpm0)
    # si el BPM refinado queda a menos de 0.15 de un entero, se redondea (BGM hecha en DAW)
    if abs(bpm - round(bpm)) < 0.15:
        bpm = float(round(bpm))
        fase, calidad = _fase(env, fr, bpm)
    periodo = 60.0 / bpm

    primer_beat = fase
    while primer_beat + periodo < inicio - 0.02:
        primer_beat += periodo
    beats = np.arange(primer_beat, dur, periodo)

    # --- downbeats: la fase de compás donde más cambia la energía (los cambios de sección caen en
    # el downbeat) y, con menos peso, donde más pega el bombo ---
    bpc = int(p["beats_por_compas"])
    rms_beat = np.array([_rms_db(y, SR, b, b + periodo) for b in beats])
    # novedad = |energía del compás que empieza en el beat i - energía del compás anterior|; con
    # ventanas de un compás los acentos periódicos se cancelan y solo quedan los cambios de sección
    nov = np.array([abs(rms_beat[i:i + bpc].mean() - rms_beat[i - bpc:i].mean())
                    if bpc <= i <= len(rms_beat) - bpc else 0.0 for i in range(len(rms_beat))])
    idx_env = np.clip(np.rint(beats * fr).astype(int), 0, grave.size - 1)
    g = grave[idx_env] / (grave.mean() + 1e-9)
    top = max(4, len(beats) // (bpc * 8))
    nov_f = np.array([np.sort(nov[f::bpc])[-top:].mean() if nov[f::bpc].size else 0.0 for f in range(bpc)])
    g_f = np.array([g[f::bpc].mean() if g[f::bpc].size else 0.0 for f in range(bpc)])
    # la novedad solo cuenta si de verdad distingue fases (>1 dB de diferencia entre ellas)
    puntaje_fase = (nov_f - nov_f.min()) / max(float(nov_f.max() - nov_f.min()), 1.0)         + 0.25 * g_f / (g_f.max() + 1e-9)
    f_down = int(np.argmax(puntaje_fase))
    downbeats = beats[f_down::bpc]
    compas = periodo * bpc

    # --- energía por compás y secciones ---
    rms_compas = np.array([_rms_db(y, SR, d, d + compas) for d in downbeats])
    if rms_compas.size:
        lo, hi = np.percentile(rms_compas, 5), np.percentile(rms_compas, 95)
        e_compas = np.clip((rms_compas - lo) / max(hi - lo, 1e-6), 0, 1)
    else:
        e_compas = rms_compas
    cpf = int(p["compases_por_frase"])
    frases = []
    # la primera frase empieza en 0 (antes del primer downbeat puede haber anacrusa)
    for k in range(0, len(downbeats), cpf):
        t0 = 0.0 if k == 0 else float(downbeats[k])
        t1 = float(downbeats[k + cpf]) if k + cpf < len(downbeats) else dur
        frases.append([t0, t1, float(e_compas[k:k + cpf].mean())])
    secciones: list[list] = []
    for f in frases:
        if secciones and abs(secciones[-1][2] - f[2]) < 0.12:
            s = secciones[-1]
            n_prev = (s[1] - s[0])
            n_new = (f[1] - f[0])
            s[2] = (s[2] * n_prev + f[2] * n_new) / (n_prev + n_new)
            s[1] = f[1]
        else:
            secciones.append(list(f))
    etiquetadas: list[dict] = []
    hubo_drop = False
    for i, (t0, t1, e) in enumerate(secciones):
        prev = secciones[i - 1][2] if i > 0 else None
        sig = secciones[i + 1][2] if i + 1 < len(secciones) else None
        bajo_prev = prev is not None and e < prev - 0.15 and e < 0.55
        if e >= 0.72:
            tipo = "drop"
        elif not hubo_drop and (i == 0 or (e < 0.35 and all(x["tipo"] == "intro" for x in etiquetadas))):
            tipo = "intro"
        elif i == len(secciones) - 1 and e < 0.35:
            tipo = "outro"
        elif bajo_prev:
            tipo = "break"
        elif not hubo_drop or (sig is not None and sig >= 0.72 and sig > e):
            tipo = "build"
        else:
            tipo = "medio"
        hubo_drop = hubo_drop or tipo == "drop"
        if etiquetadas and etiquetadas[-1]["tipo"] == tipo:
            u = etiquetadas[-1]
            d0, d1 = u["t1"] - u["t0"], t1 - t0
            u["energia"] = round((u["energia"] * d0 + e * d1) / (d0 + d1), 2)
            u["t1"] = round(t1, 2)
        else:
            etiquetadas.append({"t0": round(t0, 2), "t1": round(t1, 2), "tipo": tipo, "energia": round(e, 2)})

    # --- golpes fuertes (picos de onset grave, separados >= 2 compases) y silencios ---
    golpes = []
    orden = np.argsort(grave)[::-1]
    for i in orden[:2000]:
        t = i / fr
        if all(abs(t - gt) >= 2 * compas for gt in golpes):
            golpes.append(t)
        if len(golpes) >= 12:
            break
    golpes = sorted(round(float(t), 2) for t in golpes)
    niv_db = 20 * np.log10(niveles + 1e-9)
    ref = float(np.percentile(niv_db, 90))
    silencios = [{"t0": round(a * ventana / SR, 2), "t1": round(b * ventana / SR, 2)}
                 for a, b in _rachas(niv_db < ref - 30, int(0.25 * SR / ventana))]

    t_tot = time.perf_counter() - t_ini
    log(f"  audio: {bpm:.2f} BPM, primer beat {primer_beat:.3f} s, {len(beats)} beats, "
        f"{len(etiquetadas)} secciones ({t_tot:.1f} s)")
    return {
        "tipo": "audio", "dur": round(dur, 2),
        "bpm": round(bpm, 2), "bpm_inicial": round(bpm0, 2), "calidad_rejilla": round(calidad, 2),
        "primer_beat": round(primer_beat, 3), "inicio_sonido": round(inicio, 3),
        "beats_por_compas": bpc, "compas_s": round(compas, 4),
        "primer_downbeat": round(float(downbeats[0]), 3) if len(downbeats) else None,
        "secciones": etiquetadas, "golpes": golpes, "silencios": silencios,
        "beats": [round(float(b), 3) for b in beats],
        "downbeats": [round(float(b), 3) for b in downbeats],
        "energia_compas": [round(float(e), 2) for e in e_compas],
        "motor": "librosa" if _HAY_LIBROSA else "numpy",
        "tiempos_s": {"total": round(t_tot, 2)},
    }


def _rachas(mask: np.ndarray, min_len: int) -> list[tuple[int, int]]:
    out, i, n = [], 0, len(mask)
    while i < n:
        if mask[i]:
            j = i
            while j < n and mask[j]:
                j += 1
            if j - i >= min_len:
                out.append((i, j))
            i = j
        else:
            i += 1
    return out
