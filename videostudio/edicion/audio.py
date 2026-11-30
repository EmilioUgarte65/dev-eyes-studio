# -*- coding: utf-8 -*-
"""Audio para la edición por palabra: decodificar a 16 kHz (cacheado), energía cada 10 ms, tramos de voz, cruces por
cero y mínimos de energía para poner los cortes en los huecos entre palabras.

    from videostudio.edicion import audio
    x = audio.audio_16k("media/entrevista.mp4")          # float32 mono 16 kHz, t=0 = inicio del contenedor
    db = audio.energia_db(x)                             # dB cada 10 ms
    tramos = audio.tramos_voz(db)                        # [[a, b]] s con voz
    t = audio.cruce_cero(x, 12.345, lim=(12.30, 12.40))  # cruce por cero más cercano (±5 ms)

Se decodifica con ffmpeg (no con PyAV: faster-whisper 1.2 choca con av 19 en `metadata_errors`). El audio se alinea
con el reloj del contenedor (igual que `-ss` del motor de video): si la pista arranca después, se rellena con
silencio; si arranca antes, se recorta.
"""
from __future__ import annotations

import json
import os

from ._util import FFMPEG, FFPROBE, clave, correr, dir_cache, id_archivo

SR = 16000
PASO = 0.01          # s por valor de energía
UMBRAL_MIN, UMBRAL_MAX = -45.0, -30.0


class AudioError(RuntimeError):
    pass


def sondear(ruta: str) -> dict:
    p = correr([FFPROBE, "-v", "error", "-show_format", "-show_streams", "-of", "json", ruta], timeout=60)
    if p.returncode != 0:
        raise AudioError(f"ffprobe no pudo leer {ruta}: {p.stderr.decode('utf-8', 'replace').strip()[-300:]}")
    return json.loads(p.stdout.decode("utf-8", "replace") or "{}")


def _f(x, d=0.0) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return d


def info_medio(ruta: str) -> dict:
    """{"dur", "audio": bool, "video": bool, "fps", "desfase_audio"} de un archivo."""
    pr = sondear(ruta)
    fmt = pr.get("format") or {}
    sts = pr.get("streams") or []
    aud = [s for s in sts if s.get("codec_type") == "audio"]
    vid = [s for s in sts if s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic")]
    fps = None
    if vid:
        num, _, den = str(vid[0].get("avg_frame_rate") or vid[0].get("r_frame_rate") or "0/1").partition("/")
        fps = _f(num) / _f(den, 1.0) if _f(den, 1.0) else None
    t0 = _f(fmt.get("start_time"))
    des = (_f(aud[0].get("start_time"), t0) - t0) if aud else 0.0
    return {"dur": _f(fmt.get("duration")), "audio": bool(aud), "video": bool(vid), "fps": fps,
            "desfase_audio": des}


def audio_16k(ruta: str, info: dict | None = None):
    """Pista de audio 0 como float32 mono 16 kHz alineada al contenedor (cacheada en <caché>/edicion/audio)."""
    import numpy as np
    k = clave("audio16k", id_archivo(ruta))
    f = os.path.join(dir_cache("audio"), f"{k}.npy")
    if os.path.isfile(f):
        try:
            return np.load(f).astype(np.float32)
        except (OSError, ValueError):
            pass
    info = info or info_medio(ruta)
    if not info["audio"]:
        raise AudioError(f"{os.path.basename(ruta)} no tiene pista de audio")
    d = info.get("desfase_audio", 0.0)
    af = (f"adelay={d * 1000:.3f}:all=1" if d > 0.0005 else
          f"atrim=start={-d:.6f},asetpts=PTS-STARTPTS" if d < -0.0005 else "anull")
    p = correr([FFMPEG, "-hide_banner", "-nostdin", "-v", "error", "-i", ruta, "-map", "0:a:0", "-vn", "-af", af,
                "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"], timeout=3600)
    if p.returncode != 0:
        raise AudioError(f"no pude decodificar el audio de {ruta}: "
                         f"{p.stderr.decode('utf-8', 'replace').strip()[-300:]}")
    x = np.frombuffer(p.stdout, dtype=np.float32).copy()
    tmp = f"{f}.tmp{os.getpid()}.npy"
    np.save(tmp, x.astype(np.float16))         # la mitad de disco; sobra para energía y cruces por cero
    os.replace(tmp, f)
    return x


def energia_db(x, sr: int = SR, paso: float = PASO, ventana: float = 0.02):
    """RMS en dB cada `paso` s (ventana centrada de `ventana` s)."""
    import numpy as np
    h, w = int(round(sr * paso)), int(round(sr * ventana))
    n = int(len(x) // h)
    if n <= 0:
        return np.zeros(0, dtype=np.float32)
    x2 = np.concatenate([np.zeros(w // 2, np.float64), np.square(x.astype(np.float64)), np.zeros(w, np.float64)])
    c = np.concatenate([[0.0], np.cumsum(x2)])
    ini = np.arange(n) * h
    e = (c[ini + w] - c[ini]) / w
    return (10 * np.log10(e + 1e-12)).astype(np.float32)


def umbral_voz(db) -> float:
    """Umbral de silencio adaptativo: piso de ruido (percentil 10) + 14 dB, entre -45 y -30 dB (la entrevista: -40)."""
    import numpy as np
    if len(db) == 0:
        return -40.0
    piso = float(np.percentile(db, 10))
    return float(min(UMBRAL_MAX, max(UMBRAL_MIN, piso + 14.0)))


def tramos_voz(db, umbral: float | None = None, min_silencio: float = 0.12, min_voz: float = 0.08,
               paso: float = PASO) -> list:
    """Tramos con voz [[a, b]] (s): separados por silencios >= `min_silencio`; se descartan los < `min_voz`
    (como alinear.py de la entrevista)."""
    import numpy as np
    if len(db) == 0:
        return []
    u = umbral_voz(db) if umbral is None else umbral
    q = np.asarray(db) < u
    ms, mv = int(round(min_silencio / paso)), int(round(min_voz / paso))
    out, ini, i, n = [], None, 0, len(q)
    while i < n:
        if not q[i]:
            if ini is None:
                ini = i
            i += 1
            continue
        j = i
        while j < n and q[j]:
            j += 1
        if ini is not None and (j - i) >= ms:
            out.append((ini, i))
            ini = None
        i = j
    if ini is not None:
        out.append((ini, n))
    return [[round(a * paso, 3), round(b * paso, 3)] for a, b in out if (b - a) >= mv]


def minimo_energia(db, a: float, b: float, paso: float = PASO, preferido: float | None = None) -> float:
    """Instante de menor energía en [a, b] (si hay empate de ±1.5 dB, el más cercano a `preferido`)."""
    import numpy as np
    if b <= a or len(db) == 0:
        return a
    i0, i1 = max(0, int(np.floor(a / paso))), min(len(db), int(np.ceil(b / paso)) + 1)
    if i1 <= i0:
        return a
    seg = np.asarray(db[i0:i1], dtype=np.float64)
    cand = np.nonzero(seg <= seg.min() + 1.5)[0]
    ts = (i0 + cand) * paso
    if preferido is not None:
        k = int(np.argmin(np.abs(ts - preferido)))
    else:
        k = int(np.argmin(seg[cand]))
    return float(min(b, max(a, ts[k])))


def cruce_cero(x, t: float, sr: int = SR, ventana: float = 0.005, lim: tuple | None = None) -> float:
    """Cruce por cero más cercano a `t` dentro de ±`ventana` s (y dentro de `lim`); si no hay, `t`."""
    import numpy as np
    if x is None or len(x) < 2:
        return t
    a, b = t - ventana, t + ventana
    if lim:
        a, b = max(a, lim[0]), min(b, lim[1])
    i0, i1 = max(0, int(np.floor(a * sr))), min(len(x) - 1, int(np.ceil(b * sr)))
    if i1 - i0 < 1:
        return t
    s = np.asarray(x[i0:i1 + 1], dtype=np.float32)
    z = np.nonzero(np.signbit(s[:-1]) != np.signbit(s[1:]))[0]
    if len(z) == 0:
        return t
    # posición sub-muestra por interpolación lineal
    s0, s1 = s[z].astype(np.float64), s[z + 1].astype(np.float64)
    frac = np.where(np.abs(s1 - s0) > 1e-12, s0 / (s0 - s1), 0.0)
    ts = (i0 + z + frac) / sr
    ok = (ts >= a - 1e-9) & (ts <= b + 1e-9)
    if not ok.any():
        return t
    ts = ts[ok]
    return float(ts[int(np.argmin(np.abs(ts - t)))])


def cambios_de_plano(ruta: str, umbral: float = 10.0, info: dict | None = None) -> list:
    """Cambios de plano de un video (s), con el filtro scdet de ffmpeg sobre una copia chica (cacheado)."""
    k = clave("scdet", id_archivo(ruta), umbral)
    f = os.path.join(dir_cache("planos"), f"{k}.json")
    if os.path.isfile(f):
        try:
            with open(f, encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError):
            pass
    info = info or info_medio(ruta)
    if not info.get("video"):
        return []
    p = correr([FFMPEG, "-hide_banner", "-nostdin", "-v", "info", "-i", ruta, "-map", "0:v:0", "-an",
                "-vf", f"scale=192:-2:flags=fast_bilinear,scdet=threshold={umbral:g}", "-f", "null", "-"],
               timeout=3600)
    txt = p.stderr.decode("utf-8", "replace")
    out = []
    import re
    for m in re.finditer(r"lavfi\.scd\.time:\s*([0-9.]+)", txt):
        t = round(float(m.group(1)), 3)
        if not out or t - out[-1] > 0.1:      # dos cuadros seguidos del mismo corte: el primero
            out.append(t)
    tmp = f"{f}.tmp{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(out, fh)
    os.replace(tmp, f)
    return out
