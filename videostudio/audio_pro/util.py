# -*- coding: utf-8 -*-
"""Utilidades de audio del paquete `audio_pro`: decodificar con ffmpeg, leer/escribir WAV/FLAC, sonoridad BS.1770,
pico verdadero x4, limitador con anticipación, seguidor de envolvente y filtros de fase cero.

Todo trabaja a 48 kHz, en `float32`/`float64` de numpy. Los subprocesos de ffmpeg se registran en la tarea
(`engine/procesos.py`), así que «Cancelar» los mata.

    from videostudio.audio_pro import util
    x = util.decodificar("media/entrevista.mp4", canales=1)      # (n,) float32 a 48 kHz, o None si no hay audio
    util.lufs(np.stack([x, x], 1))                                 # sonoridad integrada (LUFS)
"""
from __future__ import annotations

import functools
import os

import numpy as np

SR = 48000

# K-weighting de BS.1770-4 a 48 kHz (mismos coeficientes que ebur128)
_KB1, _KA1 = [1.53512485958697, -2.69169618940638, 1.19839281085285], [1.0, -1.69065929318241, 0.73248077421585]
_KB2, _KA2 = [1.0, -2.0, 1.0], [1.0, -1.99004745483398, 0.99007225036621]


# ====================================================================== ffmpeg
def _ff():
    from ..engine import ffmpeg as ff
    return ff


def correr(args: list, *, timeout: float | None = None):
    """ffmpeg registrado en la tarea actual (cancelable). Devuelve CompletedProcess con stdout en bytes."""
    from ..engine import procesos
    cmd = [_ff().FFMPEG, "-hide_banner", "-nostdin", "-v", "error"] + [str(a) for a in args]
    return procesos.correr(cmd, timeout=timeout)


@functools.lru_cache(maxsize=256)
def _info_audio(ruta: str, tam, mtime) -> dict:
    try:
        p = _ff().probe(ruta)
    except Exception:  # noqa: BLE001 - archivo ilegible: se trata como «sin audio»
        return {"pistas": 0}
    pistas = [s for s in p.get("streams", []) if s.get("codec_type") == "audio"]
    dur = None
    try:
        dur = float(p.get("format", {}).get("duration"))
    except (TypeError, ValueError):
        pass
    if not pistas:
        return {"pistas": 0, "dur": dur}
    s = pistas[0]
    return {"pistas": len(pistas), "sr": int(s.get("sample_rate") or 0), "canales": int(s.get("channels") or 0),
            "dur": dur}


def info_audio(ruta: str) -> dict:
    """{pistas, sr, canales, dur} del primer audio de `ruta` (pistas = 0 si no tiene)."""
    try:
        st = os.stat(ruta)
    except OSError:
        return {"pistas": 0}
    return _info_audio(os.path.abspath(ruta), st.st_size, st.st_mtime_ns)


def decodificar(ruta: str, *, sr: int = SR, canales: int = 1, inicio: float | None = None,
                dur: float | None = None, pista: int = 0) -> np.ndarray | None:
    """Audio de `ruta` como float32: (n,) si `canales` = 1, (n, 2) si 2. Mono se duplica, 44.1 kHz se remuestrea.
    None si el archivo no tiene audio."""
    if info_audio(ruta).get("pistas", 0) <= pista:
        return None
    args = []
    if inicio:
        args += ["-ss", f"{max(0.0, inicio):.6f}"]
    args += ["-i", ruta]
    if dur is not None:
        args += ["-t", f"{max(0.0, dur):.6f}"]
    args += ["-map", f"0:a:{pista}", "-vn", "-sn", "-dn", "-ac", str(canales), "-ar", str(sr), "-f", "f32le", "-"]
    p = correr(args)
    if p.returncode != 0:
        raise RuntimeError(f"no pude decodificar el audio de {os.path.basename(ruta)}: "
                           f"{(p.stderr or b'').decode('utf-8', 'replace').strip()[-300:]}")
    x = np.frombuffer(p.stdout, dtype=np.float32).copy()
    if canales > 1:
        x = x[: x.size // canales * canales].reshape(-1, canales)
    return x


def leer(ruta: str, *, canales: int | None = None) -> np.ndarray:
    """WAV/FLAC con soundfile (float64). `canales` = 1 → mono (promedio); 2 → estéreo (mono duplicado)."""
    import soundfile as sf
    x, sr = sf.read(ruta, dtype="float64", always_2d=True)
    if sr != SR:
        from math import gcd

        from scipy.signal import resample_poly
        g = gcd(SR, sr)
        x = resample_poly(x, SR // g, sr // g, axis=0)
    if canales == 1:
        return x.mean(axis=1)
    if canales == 2 and x.shape[1] == 1:
        return np.repeat(x, 2, axis=1)
    if canales == 2 and x.shape[1] > 2:
        return x[:, :2]
    return x


def escribir(ruta: str, x: np.ndarray, *, subtipo: str = "FLOAT", formato: str | None = None) -> str:
    """Escritura atómica (`.tmp` + `os.replace`). FLAC solo admite PCM_16/PCM_24."""
    import soundfile as sf
    ruta = os.path.abspath(ruta)
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    base, ext = os.path.splitext(ruta)
    tmp = f"{base}.tmp{os.getpid()}{ext}"
    if formato == "FLAC" or ext.lower() == ".flac":
        formato, subtipo = "FLAC", ("PCM_24" if subtipo == "FLOAT" else subtipo)
        x = np.clip(x, -1.0, 1.0 - 1e-7)
    sf.write(tmp, np.asarray(x, dtype=np.float32), SR, subtype=subtipo, format=formato)
    os.replace(tmp, ruta)
    return ruta


def filtrar_ffmpeg(x: np.ndarray, filtro: str, tmp_dir: str, *, compensar: bool = True,
                   largo: int | None = None) -> np.ndarray:
    """Pasa `x` (mono o estéreo, 48 kHz) por un filtro de audio de ffmpeg y lo regresa del MISMO largo (o `largo`).
    `compensar`: quita el retardo que mete el filtro (afftdn retrasa ~25 ms), medido una vez con un barrido."""
    if not filtro or filtro == "anull":
        return x
    os.makedirs(tmp_dir, exist_ok=True)
    a = os.path.join(tmp_dir, f"ff_in_{os.getpid()}_{id(x)}.wav")
    b = os.path.join(tmp_dir, f"ff_out_{os.getpid()}_{id(x)}.wav")
    try:
        escribir(a, x)
        canales = 1 if x.ndim == 1 else x.shape[1]
        p = correr(["-y", "-i", a, "-af", filtro, "-ac", canales, "-ar", SR, "-c:a", "pcm_f32le", b])
        if p.returncode != 0:
            raise RuntimeError(f"ffmpeg falló con el filtro '{filtro[:80]}': "
                               f"{(p.stderr or b'').decode('utf-8', 'replace').strip()[-300:]}")
        y = leer(b, canales=canales if canales == 2 else 1)
    finally:
        for f in (a, b):
            try:
                os.remove(f)
            except OSError:
                pass
    if compensar:
        r = retardo_filtro(filtro, tmp_dir)
        if r > 0:
            y = y[r:]
    n = x.shape[0] if largo is None else int(largo)
    if y.shape[0] < n:
        pad = [(0, n - y.shape[0])] + ([(0, 0)] if y.ndim > 1 else [])
        y = np.pad(y, pad)
    return y[:n].astype(x.dtype, copy=False)


@functools.lru_cache(maxsize=32)
def _retardo(filtro: str, tmp_dir: str) -> int:
    n = SR * 2
    t = np.arange(n) / SR
    barrido = (0.4 * np.sin(2 * np.pi * (150 * t + 900 * t * t)) * np.sin(np.pi * t / 2)).astype(np.float32)
    y = filtrar_ffmpeg(barrido, filtro, tmp_dir, compensar=False)
    from scipy.signal import correlate
    m = int(0.2 * SR)
    a = barrido[: SR].astype(np.float64)
    c = correlate(np.asarray(y[: SR + m], dtype=np.float64), a, mode="valid", method="fft")
    return int(np.argmax(c))


def retardo_filtro(filtro: str, tmp_dir: str) -> int:
    """Muestras de retardo que introduce un filtro de ffmpeg (0..0.2 s), medido por correlación (cacheado)."""
    return _retardo(filtro, os.path.abspath(tmp_dir))


# ====================================================================== medidas
def _k(x1: np.ndarray) -> np.ndarray:
    from scipy.signal import lfilter
    return lfilter(_KB2, _KA2, lfilter(_KB1, _KA1, x1))


def lufs(x: np.ndarray) -> float:
    """Sonoridad integrada BS.1770-4 (bloques de 400 ms con 75 % de traslape, compuertas −70 y −10). −inf si es silencio.
    Mono se mide como un canal (no se duplica): para comparar con un estéreo, pásalo como (n, 2)."""
    x = np.asarray(x, dtype=np.float64)
    if x.ndim == 1:
        x = x[:, None]
    blk = SR // 10
    nb = x.shape[0] // blk
    if nb < 4:
        return float("-inf")
    ms = np.zeros(nb)
    for c in range(x.shape[1]):
        k = _k(x[:, c])
        ms += (k[: nb * blk].reshape(nb, blk) ** 2).mean(1)
    z = (ms[:-3] + ms[1:-2] + ms[2:-1] + ms[3:]) / 4
    lv = -0.691 + 10 * np.log10(z + 1e-20)
    z1 = z[lv > -70]
    if z1.size == 0:
        return float("-inf")
    thr = -0.691 + 10 * np.log10(z1.mean()) - 10
    z2 = z[(lv > -70) & (lv > thr)]
    if z2.size == 0:
        return float("-inf")
    return float(-0.691 + 10 * np.log10(z2.mean()))


def pico_4x(x: np.ndarray, chunk: int = 5 * SR, pad: int = 64) -> np.ndarray:
    """Pico por muestra con sobremuestreo x4 (pico verdadero aproximado), por bloques para gastar poca memoria."""
    from scipy.signal import resample_poly
    x = np.asarray(x, dtype=np.float64)
    if x.ndim == 1:
        x = x[:, None]
    n = len(x)
    pk = np.empty(n)
    for a in range(0, n, chunk):
        s0, s1 = max(0, a - pad), min(n, a + chunk + pad)
        up = np.abs(resample_poly(x[s0:s1], 4, 1, axis=0)).max(1)
        up = up[: len(up) // 4 * 4].reshape(-1, 4).max(1)
        m = min(chunk, n - a)
        pk[a:a + m] = up[a - s0:a - s0 + m]
    return pk


def tp_db(x: np.ndarray) -> float:
    if np.asarray(x).size == 0:
        return float("-inf")
    return float(20 * np.log10(pico_4x(x).max() + 1e-12))


def db(v: float) -> float:
    return float(20 * np.log10(max(float(v), 1e-12)))


def rms_db(x: np.ndarray) -> float:
    x = np.asarray(x, dtype=np.float64)
    if x.size == 0:
        return float("-inf")
    return float(10 * np.log10(np.mean(x ** 2) + 1e-20))


def limitador(x: np.ndarray, techo_db: float, *, look: float = 0.002, solt: float = 0.08,
              blk: int = 24) -> tuple[np.ndarray, np.ndarray]:
    """Limitador de pico verdadero (x4) con anticipación `look` y salida `solt`. → (señal, ganancia por muestra)."""
    from scipy.ndimage import minimum_filter1d
    x = np.asarray(x, dtype=np.float64)
    pk = pico_4x(x)
    techo = 10 ** (techo_db / 20)
    g = np.minimum(1.0, techo / np.maximum(pk, 1e-9))
    nb = len(g) // blk + 1
    gp = np.pad(g, (0, nb * blk - len(g)), constant_values=1.0).reshape(nb, blk).min(1)
    L = int(np.ceil(look * SR / blk))
    gm = minimum_filter1d(gp, size=2 * L + 1, mode="nearest")
    out = _seguidor(gm, 0.0, solt, blk / SR)
    out = minimum_filter1d(out, size=3, mode="nearest")
    gs = np.interp(np.arange(len(x)), np.arange(nb) * blk + blk / 2, out)
    gs = np.minimum(gs, g)   # el interpolado nunca deja pasar un pico sobre el techo
    y = x * (gs[:, None] if x.ndim > 1 else gs)
    return y, gs


def _seguidor(v: np.ndarray, ataque: float, solt: float, dt: float) -> np.ndarray:
    """Seguidor asimétrico sobre un vector por bloques: baja con `ataque` (0 = instantáneo) y sube con `solt`."""
    ka = np.exp(-dt / ataque) if ataque > 0 else 0.0
    kr = np.exp(-dt / solt) if solt > 0 else 0.0
    out = np.empty_like(v, dtype=np.float64)
    cur = float(v[0]) if len(v) else 0.0
    for i, s in enumerate(v):
        k = ka if s < cur else kr
        cur = k * cur + (1 - k) * s
        out[i] = cur
    return out


def suavizar_db(g: np.ndarray, ataque: float = 0.03, solt: float = 0.15, blk: int = 48) -> np.ndarray:
    """Seguidor asimétrico sobre ganancias en dB por muestra: baja rápido (ataque) y sube lento (soltar)."""
    g = np.asarray(g, dtype=np.float64)
    n = len(g)
    if n == 0:
        return g
    nb = n // blk + 1
    gp = np.pad(g, (0, nb * blk - n), mode="edge").reshape(nb, blk).min(1)
    out = _seguidor(gp, ataque, solt, blk / SR)
    return np.interp(np.arange(n), np.arange(nb) * blk + blk / 2, out)


def sos(tipo: str, f, orden: int = 2):
    from scipy.signal import butter
    return butter(orden, f, tipo, fs=SR, output="sos")


def cero_fase(x: np.ndarray, tipo: str, f, orden: int = 2) -> np.ndarray:
    """Filtro Butterworth de fase cero (sosfiltfilt) sobre el eje 0."""
    from scipy.signal import sosfiltfilt
    if x.shape[0] < 64:
        return np.zeros_like(x)
    return sosfiltfilt(sos(tipo, f, orden), x, axis=0)


def env_rms_db(x: np.ndarray, ventana: float = 0.02) -> np.ndarray:
    """Envolvente RMS en dB por muestra (ventana deslizante)."""
    m = x.mean(axis=1) if x.ndim > 1 else x
    w = max(1, int(ventana * SR))
    c = np.cumsum(np.concatenate([[0.0], np.asarray(m, dtype=np.float64) ** 2]))
    e = (c[w:] - c[:-w]) / w
    e = np.concatenate([np.full(w // 2, e[0] if e.size else 0.0), e, np.full(len(m) - e.size - w // 2,
                                                                            e[-1] if e.size else 0.0)])
    return 10 * np.log10(e[: len(m)] + 1e-20)


def fusionar(tramos: list, hueco: float = 0.0) -> list:
    """Une tramos [a, b] que se tocan o están a menos de `hueco` s."""
    out = []
    for a, b in sorted([float(a), float(b)] for a, b in tramos if b > a):
        if out and a - out[-1][1] <= hueco:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def mascara(tramos: list, n: int, pre: float = 0.0, post: float = 0.0) -> np.ndarray:
    e = np.zeros(n)
    for a, b in tramos:
        i0, i1 = max(0, int((a - pre) * SR)), min(n, int((b + post) * SR))
        if i1 > i0:
            e[i0:i1] = 1.0
    return e


def ajustar_largo(x: np.ndarray, n: int) -> np.ndarray:
    if x.shape[0] >= n:
        return x[:n]
    pad = [(0, n - x.shape[0])] + ([(0, 0)] if x.ndim > 1 else [])
    return np.pad(x, pad)


def pan_potencia(x: np.ndarray, pan: float) -> np.ndarray:
    """Mono → estéreo con paneo de igual potencia; estéreo → balance (pan −1..1)."""
    a = (float(np.clip(pan, -1, 1)) + 1) * np.pi / 4
    gl, gr = np.cos(a) * np.sqrt(2), np.sin(a) * np.sqrt(2)
    if x.ndim == 1:
        return np.stack([x * gl, x * gr], 1)
    return np.stack([x[:, 0] * min(1.0, gl), x[:, 1] * min(1.0, gr)], 1)
