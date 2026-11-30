# -*- coding: utf-8 -*-
"""Efectos de sonido hechos en código (nada descargado), con las recetas de los teasers de referencia.

    from videostudio.musica_original import generar_sfx
    r = generar_sfx("check", "audio/check.wav")
    r["ruta"], r["dur"], r["ancla"]   # ancla = segundo del archivo que debe caer en el evento visual

Todos salen en WAV 48 kHz estéreo, 16 bits, normalizados a −1 dBFS de pico (nunca más), cortos y sin colas largas.
Para colocarlos: `t_inicio = t_evento − ancla` (el riser tiene ancla = su final: termina EXACTO en el golpe).

| nombre         | qué es                                                        | ancla        |
|----------------|---------------------------------------------------------------|--------------|
| whoosh         | soplo que pasa de un lado a otro (cruce de dos bandas de ruido) | su centro    |
| swish          | trazo ascendente (pasabanda que sube 700→2600 Hz)             | su pico      |
| golpe          | golpe seco (seno que cae + crack)                             | 0            |
| impacto        | impacto grande: sub 82→32 Hz + crack + cola grave             | 0            |
| boom           | solo el sub (retumbe)                                          | 0            |
| riser          | subida de ruido + sierra que termina en el golpe              | su final     |
| caida          | downlifter corto después de un golpe                          | 0            |
| platillo_reves | platillo al revés que termina en el golpe                     | su final     |
| pop            | burbuja/pop corto                                             | 0            |
| clic_ui        | clic de interfaz                                              | 0            |
| notificacion   | ping de UI de dos notas, seco (no es campana)                 | 0            |
| exito          | arpegio ascendente corto (do-mi-sol-do), seco, < 0.6 s        | 0            |
| check          | el aprobado: swish + exito a +0.03 s, y silencio              | 0.03         |
| glitch         | tartamudeo digital                                            | 0            |
| cristal        | cristal corto (granitos agudos de < 20 ms, sin resonar)       | 0            |
| confeti        | pop + crujidos de confeti                                     | 0            |
"""
from __future__ import annotations

import hashlib
import inspect
import json
import math
import os

import numpy as np

from . import dsp
from .dsp import SR, filtrar, muestras, seno_barrido, svf, tiempo
from .instrumentos import Sinte

PICO = 10 ** (-1.02 / 20)      # −1 dBFS con margen para el redondeo a 16 bits
VERSION = 1


def _env_cola(n: int, fade: float = 0.004) -> np.ndarray:
    e = np.ones(n)
    m = min(n, muestras(fade))
    e[-m:] = np.linspace(1, 0, m)
    return e


# ====================================================================== recetas (regresan (señal, ancla))
def _whoosh(s: Sinte, dur: float = 0.45, f0: float = 400.0, f1: float = 3500.0, sube: bool = False,
            pan_de: float = -0.6, pan_a: float = 0.6):
    n = muestras(dur)
    k = tiempo(n) / dur
    a = filtrar(s.ruido(n), "bp", (max(40, f0 * 0.6), min(20000, f0 * 1.7)))
    b = filtrar(s.ruido(n), "bp", (max(40, f1 * 0.6), min(20000, f1 * 1.7)))
    m = a * np.cos(k * np.pi / 2) + b * np.sin(k * np.pi / 2)
    e = (k ** 1.8) * (1 - np.clip((k - 0.94) / 0.06, 0, 1)) if sube else np.sin(np.pi * k) ** 1.5
    return dsp.pan(m * e, pan_de + (pan_a - pan_de) * k), (dur if sube else dur * 0.5)


def _swish(s: Sinte, dur: float = 0.45, f0: float = 700.0, f1: float = 2600.0, ataque: float = 0.3, q: float = 1.0):
    """Trazo ascendente (el 'golpeRuido' pasabanda 700→2600 Hz con ataque de 0.3 s del juego)."""
    n = muestras(dur)
    t = tiempo(n)
    ataque = min(ataque, dur * 0.85)
    fc = f0 * (f1 / f0) ** np.clip(t / dur, 0, 1)
    l = svf(s.ruido(n), fc, q, "bp")
    r = svf(s.ruido(n), fc * 1.03, q, "bp")
    sube_ = np.clip(t / ataque, 0, 1) ** 1.5
    baja = np.where(t > ataque, np.exp(-(t - ataque) / max(0.02, (dur - ataque) / 3.0)), 1.0)
    e = sube_ * baja * _env_cola(n, 0.01)
    x = np.stack([l * 0.8 + r * 0.2, r * 0.8 + l * 0.2], 1) * e[:, None]
    return x, ataque


def _golpe(s: Sinte, dur: float = 0.5, f: float = 62.0):
    n = muestras(dur)
    t = tiempo(n)
    cuerpo = seno_barrido(f * (0.7 + 0.6 * np.exp(-t / 0.03))) * np.exp(-t / 0.12)
    crack = filtrar(s.ruido(n), "hp", 1500) * np.exp(-t / 0.012) * 0.5
    return np.tanh((cuerpo + crack) * 1.5) * _env_cola(n, 0.02), 0.0


def _impacto(s: Sinte, dur: float = 1.1):
    n = muestras(dur)
    t = tiempo(n)
    sub = seno_barrido(32 + 50 * np.exp(-t / 0.08)) * np.exp(-t / 0.35)
    crack = filtrar(s.ruido(n), "bp", (900, 7000)) * np.exp(-t / 0.05) * 0.7
    cola = filtrar(s.ruido(n), "lp", 900) * np.exp(-t / 0.25) * 0.25
    x = np.tanh((sub + crack + cola) * 1.4) * _env_cola(n, 0.05)
    return np.stack([x, np.roll(x, 11)], 1), 0.0


def _boom(s: Sinte, dur: float = 1.3):
    x = np.tanh(s.boom(dur) * 1.3) * _env_cola(muestras(dur), 0.05)
    return x, 0.0


def _riser(s: Sinte, dur: float = 1.6, f0: float = 300.0, f1: float = 7000.0, tono: bool = True):
    return s.subida(dur, f0, f1, tono), dur


def _caida(s: Sinte, dur: float = 0.8):
    return s.caida(dur), 0.0


def _platillo_reves(s: Sinte, dur: float = 0.6):
    return s.platillo_al_reves(dur), dur


def _pop(s: Sinte, dur: float = 0.14, f: float = 900.0):
    n = muestras(dur)
    t = tiempo(n)
    tono = seno_barrido(f * 0.4 + f * 0.6 * np.exp(-t / 0.012)) * np.exp(-t / 0.03)
    clic = filtrar(s.ruido(n), "bp", (1000, 5000)) * np.exp(-t / 0.003) * 0.6
    return np.tanh((tono + clic) * 1.2) * _env_cola(n, 0.01), 0.0


def _clic_ui(s: Sinte, dur: float = 0.05, f: float = 2200.0):
    n = muestras(dur)
    t = tiempo(n)
    x = filtrar(s.ruido(n), "hp", 2500) * np.exp(-t / 0.0015) + np.sin(2 * np.pi * f * t) * np.exp(-t / 0.006) * 0.4
    return x * _env_cola(n, 0.005), 0.0


def _blip(f: float, dur: float, caida: float, n_total: int, i0: int) -> np.ndarray:
    n = muestras(dur)
    t = tiempo(n)
    x = dsp.triangulo(f, n) * np.minimum(1.0, t / 0.003) * np.exp(-t / caida) * _env_cola(n, 0.008)
    out = np.zeros(n_total)
    m = min(n, n_total - i0)
    out[i0:i0 + m] = x[:m]
    return out


def _notificacion(s: Sinte, dur: float = 0.3, f1: float = 987.77, f2: float = 1318.5):
    n = muestras(dur)
    x = _blip(f1, 0.08, 0.035, n, 0) + _blip(f2, min(0.13, dur - 0.09), 0.045, n, muestras(0.085))
    return filtrar(x, "lp", 6500), 0.0


def _exito(s: Sinte, dur: float = 0.5, notas=(523.25, 659.25, 783.99, 1046.5), paso: float = 0.075):
    """Arpegio de éxito SECO (sin capa de campanas, sin eco): triángulo cada 0.075 s; la última apenas más larga."""
    n = muestras(dur)
    x = np.zeros(n)
    for i, f in enumerate(notas):
        ultima = i == len(notas) - 1
        d = min(0.17 if ultima else 0.085, dur - i * paso - 0.01)
        if d <= 0.01:
            break
        x += _blip(f, d, 0.075 if ultima else 0.045, n, muestras(i * paso)) * (0.85 + 0.05 * i)
    return filtrar(x, "lp", 7500), 0.0


def _check(s: Sinte, dur: float = 0.55, retraso: float = 0.03, nivel_exito_db: float = -2.0):
    """El 'check' aprobado: trazo que sube (swish) + arpegio de éxito a +0.03 s, y después silencio.
    Se equilibran por energía (RMS), no por pico: el arpegio queda `nivel_exito_db` bajo el trazo."""
    n = muestras(dur)
    sw, _ = _swish(s, min(0.45, dur))
    ex, _ = _exito(s, min(0.5, dur - retraso))
    x = np.zeros((n, 2))
    x[: sw.shape[0]] += sw / (np.sqrt(np.mean(sw ** 2)) + 1e-12)
    i0 = muestras(retraso)
    m = min(ex.shape[0], n - i0)
    ex = ex / (np.sqrt(np.mean(ex[ex != 0] ** 2)) + 1e-12) * 10 ** (nivel_exito_db / 20)
    x[i0:i0 + m] += ex[:m, None]
    return x, retraso


def _glitch(s: Sinte, dur: float = 0.35, bits: int = 5):
    n = muestras(dur)
    r = s.rng
    canales = []
    for _c in range(2):
        x = np.zeros(n)
        i = 0
        while i < n:
            seg = int(r.uniform(0.008, 0.045) * SR)
            j = min(n, i + seg)
            m = j - i
            tipo = r.integers(4)
            t = np.arange(m) / SR
            if tipo == 0:
                y = np.sign(np.sin(2 * np.pi * r.uniform(180, 2200) * t))
            elif tipo == 1:
                y = filtrar(r.standard_normal(m), "hp", 1200) if m > 8 else np.zeros(m)
            elif tipo == 2:
                y = np.sin(2 * np.pi * r.uniform(60, 400) * t) * 0.9
            else:
                y = np.zeros(m)
            paso = int(r.integers(4, 17))
            y = np.repeat(y[::paso], paso)[:m]
            if m > 16:
                y[:8] *= np.linspace(0, 1, 8)
                y[-8:] *= np.linspace(1, 0, 8)
            x[i:j] = y * r.uniform(0.5, 1.0)
            i = j
        q = 2 ** (bits - 1)
        canales.append(np.round(x * q) / q)
    x = np.stack(canales, 1)
    return x * _env_cola(n, 0.006)[:, None], 0.0


def _cristal(s: Sinte, dur: float = 0.45, granos: int = 42):
    n = muestras(dur)
    t = tiempo(n)
    r = s.rng
    x = np.zeros((n, 2))
    crack = filtrar(s.ruido(n), "hp", 3000) * np.exp(-t / 0.008)
    x += crack[:, None] * 0.9
    for _ in range(granos):
        t0 = min(dur - 0.03, r.exponential(dur * 0.22))
        i0 = muestras(t0)
        d = r.uniform(0.006, 0.02)
        m = min(n - i0, muestras(d * 5))
        tt = np.arange(m) / SR
        g = np.sin(2 * np.pi * r.uniform(2500, 9000) * tt) * np.exp(-tt / d) * (1 - t0 / dur) ** 1.5
        p = r.uniform(-0.8, 0.8)
        x[i0:i0 + m, 0] += g * math.cos((p + 1) * math.pi / 4) * 0.6
        x[i0:i0 + m, 1] += g * math.sin((p + 1) * math.pi / 4) * 0.6
    x = filtrar(x, "hp", 1500)
    return x * _env_cola(n, 0.02)[:, None], 0.0


def _confeti(s: Sinte, dur: float = 0.6, crujidos: int = 26):
    n = muestras(dur)
    t = tiempo(n)
    pop = filtrar(s.ruido(n), "bp", (600, 4000)) * np.exp(-t / 0.02)
    crep = np.zeros(n)
    m = muestras(0.004)
    for _ in range(crujidos):
        i = int(s.rng.random() * (dur - 0.1) * SR)
        crep[i:i + m] += s.ruido(m) * np.exp(-np.arange(m) / (m / 4)) * (1 - i / n)
    crep = filtrar(crep, "hp", 3000)
    return (pop + crep * 0.5) * _env_cola(n, 0.02), 0.0


SFX = {"whoosh": _whoosh, "swish": _swish, "golpe": _golpe, "impacto": _impacto, "boom": _boom, "riser": _riser,
       "caida": _caida, "platillo_reves": _platillo_reves, "pop": _pop, "clic_ui": _clic_ui,
       "notificacion": _notificacion, "exito": _exito, "check": _check, "glitch": _glitch, "cristal": _cristal,
       "confeti": _confeti}
ALIAS = {"soplo": "whoosh", "zum": "whoosh", "trazo": "swish", "subida": "riser", "hit": "golpe", "golpe_seco": "golpe",
         "impact": "impacto", "retumbe": "boom", "downlifter": "caida", "reves": "platillo_reves", "click": "clic_ui",
         "clic": "clic_ui", "ping": "notificacion", "notificación": "notificacion", "logro": "exito", "éxito": "exito",
         "palomita": "check", "aprobado": "check", "glass": "cristal", "vidrio": "cristal"}


def _semilla_int(semilla) -> int:
    if isinstance(semilla, (int, np.integer)):
        return int(semilla)
    return int(hashlib.sha1(str(semilla).encode("utf-8")).hexdigest()[:8], 16)


def ancla_sfx(nombre: str, **params) -> float:
    """Segundo del archivo que debe coincidir con el evento, sin sintetizar (sale de los parámetros)."""
    k = nombre_sfx(nombre) or nombre
    p = {**params_sfx(k), **params}
    if k == "whoosh":
        return float(p["dur"]) if p["sube"] else float(p["dur"]) / 2
    if k == "swish":
        return min(float(p["ataque"]), float(p["dur"]) * 0.85)
    if k in ("riser", "platillo_reves"):
        return float(p["dur"])
    if k == "check":
        return float(p["retraso"])
    return 0.0


def nombre_sfx(nombre: str) -> str | None:
    k = str(nombre).strip().lower()
    return k if k in SFX else ALIAS.get(k)


def params_sfx(nombre: str) -> dict:
    """Parámetros que acepta un efecto, con sus valores por defecto."""
    f = SFX[nombre_sfx(nombre) or nombre]
    return {p.name: p.default for p in list(inspect.signature(f).parameters.values())[1:]}


def sintetizar_sfx(nombre: str, *, dur: float | None = None, semilla=0, **params) -> tuple[np.ndarray, float]:
    """(señal estéreo normalizada a −1 dBFS, ancla en s) sin escribir archivo."""
    k = nombre_sfx(nombre)
    if not k:
        raise ValueError(f"efecto '{nombre}' desconocido (hay: {', '.join(SFX)})")
    f = SFX[k]
    validos = params_sfx(k)
    malos = [p for p in params if p not in validos]
    if malos:
        raise TypeError(f"el efecto '{k}' no acepta {', '.join(malos)} (sí: {', '.join(validos)})")
    if dur is not None:
        params["dur"] = float(dur)
    rng = np.random.default_rng(np.random.SeedSequence([_semilla_int(semilla), 77, list(SFX).index(k)]))
    x, ancla = f(Sinte(rng), **params)
    x = dsp.estereo(x)
    pk = float(np.abs(x).max())
    if pk > 1e-12:
        x = x * (PICO / pk)
    return x, float(ancla)


def generar_sfx(nombre: str, salida_wav: str, *, dur: float | None = None, semilla=0, **params) -> dict:
    """Sintetiza el efecto `nombre` y lo escribe en `salida_wav` (48 kHz estéreo 16 bits, pico −1 dBFS).
    Regresa {ruta, nombre, dur, ancla, pico_dbfs, rms_dbfs, semilla, params}."""
    x, ancla = sintetizar_sfx(nombre, dur=dur, semilla=semilla, **params)
    ruta = os.path.abspath(salida_wav)
    dsp.escribir_wav(ruta, x)
    return {"ruta": ruta, "nombre": nombre_sfx(nombre), "dur": round(x.shape[0] / SR, 4), "ancla": round(ancla, 4),
            "pico_dbfs": round(dsp.pico_dbfs(x), 2), "rms_dbfs": round(dsp.rms_dbfs(x), 2), "semilla": semilla,
            "params": {**params, **({"dur": dur} if dur is not None else {})}}


def sfx_en_carpeta(nombre: str, carpeta: str, *, dur: float | None = None, semilla=0, **params) -> dict:
    """Como `generar_sfx` con nombre por hash de parámetros; si el WAV ya existe se reutiliza."""
    k = nombre_sfx(nombre) or nombre
    clave = hashlib.sha1(json.dumps(["sfx", VERSION, k, dur, semilla, params], sort_keys=True, default=str)
                         .encode("utf-8")).hexdigest()[:12]
    ruta = os.path.join(carpeta, f"sfx_{k}_{clave}.wav")
    if os.path.isfile(ruta):
        x = dsp.leer_audio(ruta)
        ancla = ancla_sfx(k, **({**params, "dur": dur} if dur is not None else params))
        return {"ruta": os.path.abspath(ruta), "nombre": k, "dur": round(x.shape[0] / SR, 4), "ancla": round(ancla, 4),
                "desde_cache": True}
    r = generar_sfx(k, ruta, dur=dur, semilla=semilla, **params)
    r["desde_cache"] = False
    return r
