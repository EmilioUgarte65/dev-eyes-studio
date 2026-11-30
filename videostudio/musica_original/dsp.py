# -*- coding: utf-8 -*-
"""Bloques de DSP de la música original: osciladores sin aliasing, filtros, reverb sintética, sonoridad y limitador.

Todo es numpy. numba es opcional: si está, el filtro SVF de corte variable (muestra por muestra) va compilado; si no,
se usa un respaldo por STFT (mismo sonido en la práctica, un poco menos fino en graves). Para forzar el respaldo:
variable de entorno `DEVEYES_SIN_NUMBA=1` o `usar_numba(False)`.

Los filtros fijos son de FASE CERO en frecuencia (magnitud tipo Butterworth): el ruido se filtra antes de ponerle su
envolvente, así que no hay pre-eco. La división en 3 bandas usa máscaras complementarias: graves + medios + agudos
suman exactamente la señal original.

La sonoridad es BS.1770-4 (LUFS integrados con compuertas de −70 LUFS y −10 LU) calculada aquí mismo; el pico real
se estima con sobremuestreo 4× (como ebur128 de ffmpeg).
"""
from __future__ import annotations

import math
import os
import shutil
import subprocess
import wave

import numpy as np

SR = 48000
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# ------------------------------------------------------------------ numba opcional
try:  # pragma: no cover - depende de la máquina
    from numba import njit as _njit
    _HAY_NUMBA = True
except Exception:  # pragma: no cover
    _njit = None
    _HAY_NUMBA = False

_USAR_NUMBA = _HAY_NUMBA and os.environ.get("DEVEYES_SIN_NUMBA", "").strip().lower() not in ("1", "si", "sí", "true")


def usar_numba(si: bool = True) -> bool:
    """Activa o desactiva numba en este proceso (para pruebas). Devuelve si quedó activo."""
    global _USAR_NUMBA
    _USAR_NUMBA = bool(si) and _HAY_NUMBA
    return _USAR_NUMBA


def numba_activo() -> bool:
    return _USAR_NUMBA


def mtof(m: float) -> float:
    """Nota MIDI → Hz (69 = la 440)."""
    return 440.0 * 2.0 ** ((m - 69.0) / 12.0)


def tiempo(n: int) -> np.ndarray:
    return np.arange(n) / SR


def muestras(seg: float) -> int:
    return max(1, int(round(seg * SR)))


# ------------------------------------------------------------------ osciladores
def _fase(freq, n: int, fase0: float):
    """(fase 0..1, incremento por muestra). Con frecuencia fija el incremento es un escalar (más rápido)."""
    f = np.asarray(freq, dtype=np.float64)
    if f.ndim == 0:
        dt = float(f) / SR
        ph = np.arange(n, dtype=np.float64)
        ph *= dt
        ph += fase0
    else:
        dt = np.broadcast_to(f, (n,)) / SR
        ph = np.empty(n)
        ph[0] = fase0
        if n > 1:
            np.cumsum(dt[:-1], out=ph[1:])
            ph[1:] += fase0
    ph -= np.floor(ph)
    return ph, dt


def _blep(ph: np.ndarray, dt) -> np.ndarray:
    """Corrección PolyBLEP de una sierra ingenua cuya fase es `ph` (dt escalar o por muestra)."""
    c = np.zeros_like(ph)
    escalar = np.ndim(dt) == 0
    m = ph < dt
    if m.any():
        t = ph[m] / (dt if escalar else dt[m])
        c[m] = t + t - t * t - 1.0
    m = ph > 1.0 - dt
    if m.any():
        t = (ph[m] - 1.0) / (dt if escalar else dt[m])
        c[m] = t * t + t + t + 1.0
    return c


def sierra(freq, n: int, fase0: float = 0.0) -> np.ndarray:
    """Sierra PolyBLEP (sin aliasing audible). `freq` escalar o arreglo de n (glissando)."""
    ph, dt = _fase(freq, n, fase0)
    return 2.0 * ph - 1.0 - _blep(ph, dt)


def pulso(freq, n: int, ancho: float = 0.5, fase0: float = 0.0) -> np.ndarray:
    """Pulso/cuadrada PolyBLEP (resta de dos sierras desfasadas)."""
    ph, dt = _fase(freq, n, fase0)
    ph2 = ph + ancho
    ph2 -= np.floor(ph2)
    a = 2.0 * ph - 1.0 - _blep(ph, dt)
    b = 2.0 * ph2 - 1.0 - _blep(ph2, dt)
    return (a - b) * 0.5


def triangulo(freq, n: int, fase0: float = 0.0) -> np.ndarray:
    ph, _ = _fase(freq, n, fase0)
    return 2.0 * np.abs(2.0 * ph - 1.0) - 1.0


def seno(freq, n: int, fase0: float = 0.0) -> np.ndarray:
    ph, _ = _fase(freq, n, fase0)
    return np.sin(2.0 * np.pi * ph)


def seno_barrido(f: np.ndarray) -> np.ndarray:
    """Seno con frecuencia variable por muestra (bombos, booms, taikos)."""
    return np.sin(2.0 * np.pi * np.cumsum(f) / SR)


# ------------------------------------------------------------------ envolventes y paneo
def adsr(n: int, a: float, d: float, s: float, r: float, dur: float) -> np.ndarray:
    t = tiempo(n)
    e = np.where(t < a, t / max(a, 1e-4), s + (1.0 - s) * np.exp(-(t - a) / max(d, 1e-4)))
    return np.where(t > dur, e * np.exp(-(t - dur) / max(r, 1e-4)), e)


def pan(mono: np.ndarray, p) -> np.ndarray:
    """Paneo de potencia constante (centro = 1.0 en cada lado). `p` escalar o arreglo en −1..1."""
    p = np.clip(np.asarray(p, dtype=np.float64), -1.0, 1.0)
    l = np.cos((p + 1.0) * np.pi / 4.0) * 1.41421356
    r = np.sin((p + 1.0) * np.pi / 4.0) * 1.41421356
    return np.stack([mono * l, mono * r], 1)


def estereo(x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, dtype=np.float64)
    if x.ndim == 1:
        return np.stack([x, x], 1)
    if x.shape[1] == 1:
        return np.repeat(x, 2, axis=1)
    return x[:, :2]


# ------------------------------------------------------------------ FFT y filtros fijos (fase cero)
def largo_rapido(n: int) -> int:
    """Menor largo >= n cuyos factores son 2, 3 y 5 (FFT rápida)."""
    n = max(1, int(n))
    mejor = 1 << (n - 1).bit_length()
    p5 = 1
    while p5 < mejor:
        p35 = p5
        while p35 < mejor:
            m = p35
            while m < n:
                m *= 2
            if m < mejor:
                mejor = m
            p35 *= 3
        p5 *= 5
    return mejor


def _mag(tipo: str, freqs: np.ndarray, f, orden: int) -> np.ndarray:
    with np.errstate(divide="ignore", invalid="ignore"):
        if tipo in ("lp", "lowpass", "pasabajos"):
            return 1.0 / np.sqrt(1.0 + (freqs / float(f)) ** (2 * orden))
        if tipo in ("hp", "highpass", "pasaaltos"):
            h = 1.0 / np.sqrt(1.0 + (float(f) / np.maximum(freqs, 1e-9)) ** (2 * orden))
            h[freqs <= 0] = 0.0
            return h
        if tipo in ("bp", "bandpass", "pasabanda"):
            f1, f2 = f
            return _mag("hp", freqs, f1, orden) * _mag("lp", freqs, f2, orden)
    raise ValueError(f"tipo de filtro desconocido: {tipo}")


def aplicar_respuesta(x: np.ndarray, H_de_f, relleno: float = 0.5) -> np.ndarray:
    """Multiplica el espectro de `x` (n,) o (n,c) por H(freqs) y regresa la señal del mismo largo.
    El relleno (contra el enrollado circular) es `relleno` s como máximo, o el largo de la señal si es más corta."""
    x = np.asarray(x, dtype=np.float64)
    n = x.shape[0]
    if n == 0:
        return x.copy()
    L = largo_rapido(n + min(int(relleno * SR), max(4096, n)))
    X = np.fft.rfft(x, L, axis=0)
    freqs = np.fft.rfftfreq(L, 1.0 / SR)
    H = H_de_f(freqs)
    if X.ndim == 2:
        H = H[:, None]
    return np.fft.irfft(X * H, L, axis=0)[:n]


def filtrar(x: np.ndarray, tipo: str, f, orden: int = 2) -> np.ndarray:
    """Filtro fijo de fase cero: 'lp' / 'hp' (f en Hz) o 'bp' (f = (f1, f2)); magnitud Butterworth de `orden`."""
    return aplicar_respuesta(x, lambda fr: _mag(tipo, fr, f, orden))


def bandas3(x: np.ndarray, f_graves: float = 220.0, f_agudos: float = 5500.0, orden: int = 4):
    """(graves, medios, agudos) con máscaras complementarias: la suma reconstruye `x` exacta."""
    def g(fr):
        return 1.0 / (1.0 + (fr / f_graves) ** orden)

    def a(fr):
        with np.errstate(divide="ignore"):
            h = 1.0 / (1.0 + (f_agudos / np.maximum(fr, 1e-9)) ** orden)
        h[fr <= 0] = 0.0
        return h

    graves = aplicar_respuesta(x, g)
    agudos = aplicar_respuesta(x, a)
    return graves, x - graves - agudos, agudos


def convolucion(x: np.ndarray, ir: np.ndarray) -> np.ndarray:
    """Convolución lineal por FFT; recorta al largo de `x`. x (n,c), ir (m,c)."""
    n = x.shape[0]
    L = largo_rapido(n + ir.shape[0])
    X = np.fft.rfft(x, L, axis=0)
    I = np.fft.rfft(ir, L, axis=0)
    return np.fft.irfft(X * I, L, axis=0)[:n]


def suavizar(x: np.ndarray, hz: float) -> np.ndarray:
    """Pasabajos suave de fase cero para envolventes (control)."""
    return filtrar(x, "lp", hz, 2)


# ------------------------------------------------------------------ SVF de corte variable
def _svf_py(x, fc, q, sr, modo):  # pragma: no cover - se compila con numba
    ic1 = 0.0
    ic2 = 0.0
    out = np.empty_like(x)
    k = 1.0 / q
    for i in range(x.shape[0]):
        f = fc[i]
        if f > sr * 0.45:
            f = sr * 0.45
        if f < 20.0:
            f = 20.0
        g = math.tan(math.pi * f / sr)
        a1 = 1.0 / (1.0 + g * (g + k))
        a2 = g * a1
        a3 = g * a2
        v3 = x[i] - ic2
        v1 = a1 * ic1 + a2 * v3
        v2 = ic2 + a2 * ic1 + a3 * v3
        ic1 = 2.0 * v1 - ic1
        ic2 = 2.0 * v2 - ic2
        if modo == 0:
            out[i] = v2
        elif modo == 1:
            out[i] = k * v1
        else:
            out[i] = x[i] - k * v1 - v2
    return out


_svf_nb = _njit(cache=True)(_svf_py) if _HAY_NUMBA else None


def _svf_stft(x: np.ndarray, fc: np.ndarray, q: float, modo: int, nfft: int = 1024, hop: int = 256) -> np.ndarray:
    """Respaldo sin numba: STFT con la respuesta compleja del SVF evaluada en el corte de cada cuadro."""
    n = x.shape[0]
    pad = nfft
    xp = np.concatenate([np.zeros(pad), x, np.zeros(pad + nfft)])
    win = np.sqrt(0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(nfft) / nfft))
    nfr = 1 + (xp.shape[0] - nfft) // hop
    idx = np.arange(nfft)[None, :] + hop * np.arange(nfr)[:, None]
    S = np.fft.rfft(xp[idx] * win, axis=1)
    freqs = np.fft.rfftfreq(nfft, 1.0 / SR)
    centro = np.clip(hop * np.arange(nfr) + nfft // 2 - pad, 0, n - 1)
    fcf = np.clip(fc[centro], 20.0, SR * 0.45)
    w = freqs[None, :] / fcf[:, None]
    den = 1.0 - w * w + 1j * w / q
    if modo == 0:
        H = 1.0 / den
    elif modo == 1:
        H = (1j * w / q) / den
    else:
        H = -(w * w) / den
    Y = np.fft.irfft(S * H, nfft, axis=1) * win
    r = nfft // hop
    bloques = np.zeros((nfr + r, hop))
    Yq = Y.reshape(nfr, r, hop)
    for j in range(r):
        bloques[j:j + nfr] += Yq[:, j]
    out = bloques.ravel() / (r / 2.0)
    return out[pad:pad + n]


def svf(x: np.ndarray, fc, q: float = 0.707, modo: str = "lp") -> np.ndarray:
    """Filtro de estado variable (Simper) con corte por muestra. modo: 'lp', 'bp' (pico 1) o 'hp'."""
    x = np.ascontiguousarray(x, dtype=np.float64)
    if x.shape[0] == 0:
        return x.copy()
    fc = np.ascontiguousarray(np.broadcast_to(np.asarray(fc, dtype=np.float64), x.shape))
    m = {"lp": 0, "bp": 1, "hp": 2}[modo]
    if _USAR_NUMBA and _svf_nb is not None:
        return _svf_nb(x, fc, float(q), float(SR), m)
    return _svf_stft(x, fc, float(q), m)


# ------------------------------------------------------------------ reverb sintética
def respuesta_sala(rng: np.random.Generator, rt: float = 1.5, pre: float = 0.018,
                   lp: float = 6500.0, hp: float = 180.0) -> np.ndarray:
    """Respuesta al impulso estéreo: ruido × e^(−6.9 t / RT), LP/HP, pre-retardo; energía 1 por canal."""
    n = muestras(rt * 1.2)
    t = tiempo(n)
    ir = rng.standard_normal((n, 2)) * np.exp(-t * 6.9 / rt)[:, None]
    ir = filtrar(filtrar(ir, "lp", lp), "hp", hp)
    ir *= np.minimum(1.0, t / 0.004)[:, None]
    ir = np.concatenate([np.zeros((muestras(pre), 2)), ir])
    return ir / np.sqrt((ir ** 2).sum() / 2.0)


# ------------------------------------------------------------------ medición
_K1 = ([1.53512485958697, -2.69169618940638, 1.19839281085285], [1.0, -1.69065929318241, 0.73248077421585])
_K2 = ([1.0, -2.0, 1.0], [1.0, -1.99004745483398, 0.99007225036621])


def _potencia_biquad(b, a, cosw: np.ndarray, cos2w: np.ndarray) -> np.ndarray:
    """|H(e^jw)|² de un biquad, sin números complejos (rápido)."""
    nb = b[0] ** 2 + b[1] ** 2 + b[2] ** 2 + 2 * (b[0] * b[1] + b[1] * b[2]) * cosw + 2 * b[0] * b[2] * cos2w
    na = a[0] ** 2 + a[1] ** 2 + a[2] ** 2 + 2 * (a[0] * a[1] + a[1] * a[2]) * cosw + 2 * a[0] * a[2] * cos2w
    return nb / na


def k_ponderar(x: np.ndarray) -> np.ndarray:
    """Ponderación K de BS.1770 (repisa + pasaaltos RLB, coeficientes de 48 kHz) con su magnitud exacta en fase cero.
    Para medir sonoridad solo importa la potencia; coincide con ebur128 de ffmpeg a ±0.05 LU."""
    def H(fr):
        w = 2 * np.pi * fr / SR
        c1, c2 = np.cos(w), np.cos(2 * w)
        return np.sqrt(np.maximum(_potencia_biquad(*_K1, c1, c2) * _potencia_biquad(*_K2, c1, c2), 0.0))
    return aplicar_respuesta(x, H, relleno=1.0)


def lufs(x: np.ndarray) -> float:
    """Sonoridad integrada (LUFS) BS.1770-4. −inf si es silencio."""
    x = estereo(x)
    n = x.shape[0]
    if n == 0:
        return float("-inf")
    y = k_ponderar(x)
    p = (y ** 2).sum(axis=1)
    bloque, salto = muestras(0.4), muestras(0.1)
    if n < bloque:
        z = np.array([p.mean()])
    else:
        cs = np.concatenate([[0.0], np.cumsum(p)])
        ini = np.arange(0, n - bloque + 1, salto)
        z = (cs[ini + bloque] - cs[ini]) / bloque
    with np.errstate(divide="ignore"):
        lk = -0.691 + 10.0 * np.log10(np.maximum(z, 1e-30))
    z = z[lk > -70.0]
    if z.size == 0:
        return float("-inf")
    rel = -0.691 + 10.0 * math.log10(z.mean()) - 10.0
    lk = -0.691 + 10.0 * np.log10(z)
    z = z[lk > rel]
    return float(-0.691 + 10.0 * math.log10(z.mean())) if z.size else float("-inf")


def db(v: float) -> float:
    return 20.0 * math.log10(max(float(v), 1e-12))


def pico_dbfs(x: np.ndarray) -> float:
    return db(np.max(np.abs(x))) if np.size(x) else -240.0


def _interp4():
    """4 filtros polifásicos (sinc con ventana Blackman, 48 coeficientes c/u) en desfases de ±1/8 y ±3/8 de muestra."""
    taps = 48
    t = (np.arange(4 * taps) - (4 * taps - 1) / 2.0) / 4.0
    h = np.sinc(t) * np.blackman(4 * taps)
    return [h[p::4] / h[p::4].sum() for p in range(4)]


_FASES4 = _interp4()


def pico_real(x: np.ndarray) -> np.ndarray:
    """Envolvente de pico real por muestra (máximo de las 4 fases sobremuestreadas, todos los canales)."""
    x = estereo(x)
    out = np.abs(x).max(axis=1).astype(np.float32)
    for c in range(x.shape[1]):
        xc = np.ascontiguousarray(x[:, c], dtype=np.float32)
        for h in _FASES4:
            y = np.convolve(xc, h.astype(np.float32), mode="same")
            np.abs(y, out=y)
            np.maximum(out, y, out=out)
    return out.astype(np.float64)


def pico_dbtp(x: np.ndarray) -> float:
    return db(pico_real(x).max()) if np.size(x) else -240.0


def rms_dbfs(x: np.ndarray) -> float:
    return db(math.sqrt(float(np.mean(np.asarray(x, dtype=np.float64) ** 2)))) if np.size(x) else -240.0


def min_deslizante(x: np.ndarray, w: int) -> np.ndarray:
    """Mínimo en una ventana centrada de `w` muestras (impar), O(n) (van Herk / Gil-Werman)."""
    w = max(1, int(w) | 1)
    if w == 1:
        return x.copy()
    r = w // 2
    p = np.concatenate([np.full(r, x[0]), x, np.full(r, x[-1])])
    n = p.shape[0]
    m = -(-n // w) * w
    p2 = np.concatenate([p, np.full(m - n, np.inf)]).reshape(-1, w)
    g = np.minimum.accumulate(p2, axis=1).ravel()
    h = np.minimum.accumulate(p2[:, ::-1], axis=1)[:, ::-1].ravel()
    return np.minimum(h[: n - w + 1], g[w - 1: n])


def limitar(x: np.ndarray, techo_db: float = -1.6, techo_tp_db: float | None = -1.2,
            anticipacion: float = 0.004, salida: float = 0.08) -> tuple[np.ndarray, float]:
    """Limitador con anticipación: techo de muestra `techo_db` y de pico real `techo_tp_db`.
    Regresa (señal, reducción máxima en dB)."""
    x = estereo(x)
    techo = 10.0 ** (techo_db / 20.0)
    pk = np.abs(x).max(axis=1)
    need = np.minimum(1.0, techo / np.maximum(pk, 1e-12))
    if techo_tp_db is not None:
        tp = pico_real(x)
        need = np.minimum(need, 10.0 ** (techo_tp_db / 20.0) / np.maximum(tp, 1e-12))
    if need.min() >= 1.0:
        return x.copy(), 0.0
    w = muestras(anticipacion)
    need = min_deslizante(need, 2 * w + 1)
    # seguidor ataque/salida por bloques de 1 ms (rápido y determinista)
    B = 48
    nb = -(-need.shape[0] // B)
    pad = np.concatenate([need, np.ones(nb * B - need.shape[0])]).reshape(nb, B).min(axis=1)
    ar = math.exp(-B / (salida * SR))
    seg = np.empty(nb)
    y = 1.0
    for i in range(nb):
        v = pad[i]
        y = v if v < y else v + (y - v) * ar
        seg[i] = y
    g = np.repeat(seg, B)[: need.shape[0]]
    g = np.convolve(np.concatenate([np.full(w, g[0]), g, np.full(w, g[-1])]), np.ones(w) / w, "same")[w:-w]
    g = np.minimum(g, need)
    return x * g[:, None], -db(g.min())


# ------------------------------------------------------------------ WAV y ffmpeg
def ffmpeg() -> str | None:
    return shutil.which("ffmpeg")


def escribir_wav(ruta: str, x: np.ndarray, bits: int = 16) -> str:
    """WAV PCM 48 kHz (estéreo si x es (n,2)). Escritura atómica (tmp + replace)."""
    x = np.asarray(x, dtype=np.float64)
    if x.ndim == 1:
        x = x[:, None]
    os.makedirs(os.path.dirname(os.path.abspath(ruta)) or ".", exist_ok=True)
    if bits == 24:
        v = np.round(np.clip(x, -1.0, 1.0) * 8388607.0).astype("<i4")
        b = v.astype("<u4").view(np.uint8).reshape(-1, 4)[:, :3].tobytes()
        ancho = 3
    else:
        b = np.round(np.clip(x, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()
        ancho = 2
    tmp = ruta + ".tmp"
    with wave.open(tmp, "wb") as w:
        w.setnchannels(x.shape[1])
        w.setsampwidth(ancho)
        w.setframerate(SR)
        w.writeframes(b)
    os.replace(tmp, ruta)
    return ruta


def leer_audio(ruta: str) -> np.ndarray:
    """Cualquier audio → (n, 2) float64 a 48 kHz. WAV PCM se lee directo; lo demás, con ffmpeg."""
    try:
        with wave.open(ruta, "rb") as w:
            if w.getframerate() == SR and w.getcomptype() == "NONE" and w.getsampwidth() in (2, 3, 4):
                ch, ancho, n = w.getnchannels(), w.getsampwidth(), w.getnframes()
                raw = w.readframes(n)
                if ancho == 2:
                    v = np.frombuffer(raw, "<i2").astype(np.float64) / 32768.0
                elif ancho == 3:
                    a = np.frombuffer(raw, np.uint8).reshape(-1, 3)
                    v = (a[:, 0].astype(np.int32) | (a[:, 1].astype(np.int32) << 8) | (a[:, 2].astype(np.int32) << 16))
                    v = np.where(v >= 1 << 23, v - (1 << 24), v).astype(np.float64) / 8388608.0
                else:
                    v = np.frombuffer(raw, "<i4").astype(np.float64) / 2147483648.0
                return estereo(v.reshape(-1, ch))
    except (wave.Error, EOFError):
        pass
    exe = ffmpeg()
    if not exe:
        raise RuntimeError(f"No puedo leer '{ruta}' sin ffmpeg en el PATH (winget install Gyan.FFmpeg).")
    p = subprocess.run([exe, "-v", "error", "-nostdin", "-i", ruta, "-vn", "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"],
                       capture_output=True, creationflags=_NO_WINDOW)
    if p.returncode != 0:
        raise RuntimeError(f"ffmpeg no pudo leer '{ruta}': {p.stderr.decode('utf-8', 'replace')[:300]}")
    return np.frombuffer(p.stdout, "<f4").reshape(-1, 2).astype(np.float64)


def medir_ffmpeg(x: np.ndarray) -> tuple[float, float] | None:
    """(LUFS integrados, pico real dBTP) según `ebur128` de ffmpeg, para verificar. None si no hay ffmpeg."""
    import re
    exe = ffmpeg()
    if not exe:
        return None
    x = estereo(x)
    p = subprocess.run([exe, "-hide_banner", "-nostats", "-f", "f64le", "-ar", str(SR), "-ac", "2", "-i", "-",
                        "-af", "ebur128=peak=true", "-f", "null", "-"],
                       input=np.ascontiguousarray(x, "<f8").tobytes(), capture_output=True, creationflags=_NO_WINDOW)
    e = p.stderr.decode("utf-8", "ignore")
    i = re.findall(r"I:\s+(-?[\d.]+|-inf) LUFS", e)
    tp = re.findall(r"Peak:\s+(-?[\d.]+|-inf) dBFS", e)
    if not i or not tp:
        return None
    return float(i[-1]), float(tp[-1])
