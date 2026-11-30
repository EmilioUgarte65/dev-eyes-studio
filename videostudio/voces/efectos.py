# -*- coding: utf-8 -*-
"""Efectos de voz locales y cadenas guardables.

Una cadena es una lista ordenada: [{"tipo": "tono", "semitonos": 3}, {"tipo": "eco", "retardo_ms": 200}, ...].
    aplicar(x, sr, cadena) -> (y, factor_duracion)      # factor != 1 solo con "velocidad"
Casi todo va por ffmpeg (rubberband para tono con o sin formantes, acrusher, aecho, filtros);
"robot" y "susurro" se hacen en numpy (STFT).
"""
from __future__ import annotations

import numpy as np

from .util import VocesError, ffmpeg_filtro

# tipo -> (nombre, parámetros por defecto, descripción)
EFECTOS: dict[str, dict] = {
    "tono":       {"nombre": "Tono (agudo/grave)", "params": {"semitonos": 3.0, "formantes": "preservar"},
                   "desc": "Sube o baja el tono. formantes=preservar mantiene el timbre natural; desplazar lo cambia"},
    "caricatura": {"nombre": "Caricatura", "params": {"intensidad": 1.0}, "desc": "Voz de dibujo animado (aguda, formantes arriba)"},
    "pequenito":  {"nombre": "Pequeñito", "params": {"intensidad": 1.0}, "desc": "Personaje diminuto"},
    "gigante":    {"nombre": "Gigante", "params": {"intensidad": 1.0}, "desc": "Voz enorme y grave con resonancia"},
    "robot":      {"nombre": "Robot", "params": {"frecuencia": 90.0, "metal": 0.3}, "desc": "Monótono metálico"},
    "8bit":       {"nombre": "8-bit (bitcrush)", "params": {"bits": 5, "reduccion": 6}, "desc": "Consola retro"},
    "radio":      {"nombre": "Radio", "params": {"distorsion": 0.3}, "desc": "Banda estrecha y saturada"},
    "telefono":   {"nombre": "Teléfono", "params": {}, "desc": "Línea telefónica (8 kHz)"},
    "eco":        {"nombre": "Eco", "params": {"retardo_ms": 260.0, "decaimiento": 0.45, "repeticiones": 3}, "desc": "Repeticiones"},
    "estadio":    {"nombre": "Estadio", "params": {"tamano": 1.0}, "desc": "Reverberación de lugar enorme"},
    "sala":       {"nombre": "Sala", "params": {"tamano": 1.0}, "desc": "Reverberación corta de cuarto"},
    "susurro":    {"nombre": "Susurro", "params": {"mezcla": 1.0}, "desc": "Quita la vibración de las cuerdas vocales"},
    "velocidad":  {"nombre": "Velocidad", "params": {"factor": 1.15}, "desc": "Más rápido o lento sin cambiar el tono"},
    "volumen":    {"nombre": "Volumen", "params": {"db": 0.0}, "desc": "Ganancia"},
}

# Preajustes listos (cadenas): se pueden guardar con otro nombre en el perfil (perfil.py)
CADENAS: dict[str, list] = {
    "ardilla":   [{"tipo": "caricatura", "intensidad": 1.3}],
    "villano":   [{"tipo": "tono", "semitonos": -4, "formantes": "desplazar"}, {"tipo": "sala", "tamano": 0.7}],
    "robot_8bit": [{"tipo": "robot", "frecuencia": 110}, {"tipo": "8bit", "bits": 6, "reduccion": 4}],
    "locutor_radio": [{"tipo": "radio", "distorsion": 0.15}],
    "llamada":   [{"tipo": "telefono"}],
    "anuncio_estadio": [{"tipo": "estadio"}],
    "fantasma":  [{"tipo": "susurro", "mezcla": 0.8}, {"tipo": "eco", "retardo_ms": 380, "decaimiento": 0.5}],
    "gigante":   [{"tipo": "gigante"}],
    "pequenito": [{"tipo": "pequenito"}],
}

# Estilo o emoción para motores sin control nativo: velocidad y tono de la prosodia + efectos suaves
ESTILOS: dict[str, dict] = {
    "neutral":    {"velocidad": 1.0, "semitonos": 0.0, "efectos": []},
    "alegre":     {"velocidad": 1.07, "semitonos": 1.0, "efectos": []},
    "emocionado": {"velocidad": 1.15, "semitonos": 2.0, "efectos": [{"tipo": "volumen", "db": 1.5}]},
    "triste":     {"velocidad": 0.88, "semitonos": -1.0, "efectos": [{"tipo": "volumen", "db": -2}]},
    "enojado":    {"velocidad": 1.05, "semitonos": -0.5, "efectos": [{"tipo": "radio", "distorsion": 0.05, "_suave": True}]},
    "calmado":    {"velocidad": 0.93, "semitonos": -0.5, "efectos": []},
    "misterioso": {"velocidad": 0.9, "semitonos": -1.0, "efectos": [{"tipo": "susurro", "mezcla": 0.35}]},
}


def _p(e: dict, k: str):
    return e.get(k, EFECTOS[e["tipo"]]["params"].get(k))


def _rubber(semitonos: float, formantes: str) -> str:
    f = "preserved" if formantes in ("preservar", "preserved") else "shifted"
    return f"rubberband=pitch={2 ** (float(semitonos) / 12):.5f}:formant={f}:pitchq=quality"


def _filtro(e: dict) -> str | None:
    """Filtro ffmpeg del efecto (None si se hace en numpy)."""
    t = e["tipo"]
    if t == "tono":
        return _rubber(_p(e, "semitonos"), _p(e, "formantes"))
    if t == "caricatura":
        i = float(_p(e, "intensidad"))
        return _rubber(5.0 * i, "desplazar") + ",highpass=f=120,treble=g=3"
    if t == "pequenito":
        i = float(_p(e, "intensidad"))
        return _rubber(8.0 * i, "desplazar") + ",highpass=f=250"
    if t == "gigante":
        i = float(_p(e, "intensidad"))
        return (_rubber(-6.0 * i, "desplazar") + ",bass=g=6:f=110,apad=pad_dur=0.6,"
                "aecho=0.9:0.6:45|90:0.35|0.2,lowpass=f=6000")
    if t == "8bit":
        bits, red = int(_p(e, "bits")), int(_p(e, "reduccion"))
        return f"acrusher=bits={bits}:samples={max(1, red)}:mode=lin:aa=0:mix=1,lowpass=f=7000"
    if t == "radio":
        d = float(_p(e, "distorsion"))
        if e.get("_suave"):
            return f"acompressor=threshold=0.15:ratio=4:attack=5:release=80,asoftclip=type=tanh:param={1 + 2 * d:.2f}"
        return (f"highpass=f=300,lowpass=f=3400,acompressor=threshold=0.08:ratio=8:attack=3:release=60,"
                f"asoftclip=type=tanh:param={1 + 4 * d:.2f},volume=0.9")
    if t == "telefono":
        return "aresample=8000,highpass=f=400,lowpass=f=3000,acompressor=threshold=0.1:ratio=6,volume=1.2"
    if t == "eco":
        d, dec, n = float(_p(e, "retardo_ms")), float(_p(e, "decaimiento")), int(_p(e, "repeticiones"))
        n = max(1, min(6, n))
        ds = "|".join(str(int(d * (k + 1))) for k in range(n))
        decs = "|".join(f"{dec ** (k + 1):.3f}" for k in range(n))
        return f"apad=pad_dur={d * n / 1000 + 0.3:.2f},aecho=0.85:0.9:{ds}:{decs}"
    if t in ("estadio", "sala"):
        s = float(_p(e, "tamano"))
        if t == "estadio":
            ds, decs, cola = [90, 170, 260, 390, 540, 720], [0.5, 0.42, 0.34, 0.26, 0.18, 0.12], 1.4
        else:
            ds, decs, cola = [23, 41, 67, 97], [0.35, 0.28, 0.2, 0.12], 0.3
        return (f"apad=pad_dur={cola * s:.2f},aecho=0.8:0.85:" + "|".join(str(max(1, int(d * s))) for d in ds) + ":"
                + "|".join(str(x) for x in decs) + (",lowpass=f=7000" if t == "estadio" else ""))
    if t == "velocidad":
        f = float(min(4.0, max(0.25, _p(e, "factor"))))
        return f"rubberband=tempo={f:.4f}:pitchq=quality"
    if t == "volumen":
        return f"volume={float(_p(e, 'db')):.2f}dB"
    return None


def _stft(x, n=1024, h=256):
    from scipy.signal import stft
    return stft(x, nperseg=n, noverlap=n - h)


def _istft(Z, n=1024, h=256):
    from scipy.signal import istft
    return istft(Z, nperseg=n, noverlap=n - h)[1].astype(np.float32)


def robot(x: np.ndarray, sr: int, frecuencia: float = 90.0, metal: float = 0.3) -> np.ndarray:
    """Robotización: fase cero por cuadro y salto = periodo del tono deseado (voz monótona), más modulación en anillo."""
    N = 1024
    H = max(64, int(sr / max(30.0, float(frecuencia))))
    w = np.hanning(N).astype(np.float32)
    xp = np.concatenate([np.zeros(N, np.float32), x.astype(np.float32), np.zeros(N, np.float32)])
    y = np.zeros(len(xp) + N, np.float32)
    norma = np.zeros_like(y)
    for i in range(0, len(xp) - N, H):
        fr = xp[i:i + N] * w
        mag = np.abs(np.fft.rfft(fr))
        g = np.fft.fftshift(np.fft.irfft(mag, N)).astype(np.float32) * w
        y[i:i + N] += g
        norma[i:i + N] += w * w
    y = (y / np.maximum(norma, 1e-3))[N:N + len(x)]
    if metal > 0:
        t = np.arange(len(y)) / sr
        y = (1 - metal) * y + metal * y * np.sin(2 * np.pi * 30.0 * t).astype(np.float32)
    return y.astype(np.float32)


def susurro(x: np.ndarray, sr: int, mezcla: float = 1.0) -> np.ndarray:
    """Magnitud original con fase aleatoria (sin periodicidad = sin tono), quitando graves."""
    f, _, Z = _stft(x)
    rng = np.random.default_rng(1234)    # determinista (caché por hash)
    Zs = np.abs(Z) * np.exp(1j * rng.uniform(-np.pi, np.pi, Z.shape))
    Zs[f < 400] *= 0.15
    s = _istft(Zs)[: len(x)]
    if len(s) < len(x):
        s = np.pad(s, (0, len(x) - len(s)))
    rms = lambda a: float(np.sqrt(np.mean(a ** 2)) + 1e-9)
    s *= rms(x) / rms(s) * 0.9
    m = float(min(1.0, max(0.0, mezcla)))
    return ((1 - m) * x + m * s).astype(np.float32)


def validar(cadena) -> list[dict]:
    if cadena is None:
        return []
    if isinstance(cadena, str):
        if cadena not in CADENAS:
            raise VocesError(f"Cadena de efectos desconocida: {cadena}")
        return [dict(e) for e in CADENAS[cadena]]
    out = []
    for e in cadena:
        if isinstance(e, str):
            e = {"tipo": e}
        if not isinstance(e, dict) or e.get("tipo") not in EFECTOS:
            raise VocesError(f"Efecto de voz desconocido: {e}")
        out.append(dict(e))
    return out


def aplicar(x: np.ndarray, sr: int, cadena) -> tuple[np.ndarray, float]:
    """Aplica la cadena en orden. Agrupa los efectos de ffmpeg seguidos en una sola llamada."""
    cadena = validar(cadena)
    factor = 1.0
    pendientes: list[str] = []
    y = np.asarray(x, dtype=np.float32)

    def vaciar():
        nonlocal y
        if pendientes:
            y = ffmpeg_filtro(y, sr, ",".join(pendientes))
            pendientes.clear()
    for e in cadena:
        if e["tipo"] == "velocidad":
            factor /= float(min(4.0, max(0.25, _p(e, "factor"))))
        f = _filtro(e)
        if f:
            pendientes.append(f)
            continue
        vaciar()
        if e["tipo"] == "robot":
            y = robot(y, sr, float(_p(e, "frecuencia")), float(_p(e, "metal")))
        elif e["tipo"] == "susurro":
            y = susurro(y, sr, float(_p(e, "mezcla")))
    vaciar()
    return y, factor


def catalogo() -> dict:
    return {"efectos": EFECTOS, "cadenas": CADENAS, "estilos": {k: {"velocidad": v["velocidad"], "semitonos": v["semitonos"]}
                                                               for k, v in ESTILOS.items()}}
