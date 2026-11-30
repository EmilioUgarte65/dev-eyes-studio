# -*- coding: utf-8 -*-
"""Curvas de la cámara virtual: easings, resortes, envolventes de golpe, sacudidas, deriva de mano y whip.

Todo vectorizado con numpy sobre un arreglo de tiempos `t` (segundos) y PURO (mismo `t` → mismo valor), para que la
cámara compuesta por tramos en procesos distintos dé exactamente lo mismo que de una vez. Parámetros portados de la
cámara de la entrevista (`escena.py` + `camara_v2.py`, docs/aprendizajes/tecnica-trailer-entrevista.md §3.4).

    import numpy as np
    from videostudio.camara import curvas
    t = np.arange(90) / 30.0
    z = 1.2 + 0.08 * curvas.golpe(t - 1.0, ataque=0.06, mantener=0.0, soltar=0.6)   # pico exacto en t = 1.0
"""
from __future__ import annotations

import math

import numpy as np

# curvas con que se LLEGA a una clave desde la anterior (corte = salto en la clave)
EASES = ("corte", "resorte", "suave", "rapido", "lineal", "entrada", "salida", "mantener")


def suave(u):
    """Smoothstep quíntico (0→1, derivadas 1.ª y 2.ª nulas en los extremos)."""
    u = np.clip(u, 0.0, 1.0)
    return u * u * u * (u * (6 * u - 15) + 10)


def resorte_paso(d, f: float = 2.2, z: float = 0.55):
    """Respuesta al escalón de un resorte amortiguado (0 → 1 con rebote). `d` = s desde que arranca (<0 → 0)."""
    d = np.asarray(d, dtype=np.float64)
    w = 2 * math.pi * f
    wd = w * math.sqrt(1 - z * z)
    dd = np.maximum(d, 0.0)
    v = 1 - np.exp(-z * w * dd) * (np.cos(wd * dd) + z * w / wd * np.sin(wd * dd))
    return np.where(d > 0, v, 0.0)


def _pico_impulso(z: float) -> tuple[float, float]:
    """(tiempo del pico en unidades de 1/w, valor del pico) de e^{-z w d} sin(wd d) con w = 1."""
    wd = math.sqrt(1 - z * z)
    dp = math.atan2(wd, z) / wd
    return dp, math.exp(-z * dp) * math.sin(wd * dp)


def impulso(d, dur: float = 0.75, z: float = 0.38):
    """Impulso con rebote: arranca en d = 0 (el cue), llega a 1 (el pico) unos 0.09·dur/0.75 s después, rebota al
    otro lado y se apaga (< 2 %) a los `dur` s. Es el tilt de `camara_v2.resorte_imp` (f 2.2, ζ 0.38 con dur 0.75),
    con el pico normalizado a 1 para que `grados` sea el giro máximo real."""
    d = np.asarray(d, dtype=np.float64)
    dur = max(0.05, float(dur))
    w = 3.9 / (z * dur)                      # e^{-z w dur} = 2 %
    _dp, vp = _pico_impulso(z)
    wd = w * math.sqrt(1 - z * z)
    dd = np.maximum(d, 0.0)
    v = np.exp(-z * w * dd) * np.sin(wd * dd) / vp
    return np.where((d > 0) & (d < dur), v, 0.0)


def ease(nombre: str, t, t0: float, t1: float):
    """Fracción 0..1 del cambio entre dos claves (t0 → t1) con la curva `nombre`. `resorte` arranca en t0 y puede
    pasarse de 1 (rebota) y seguir asentándose después de t1; `corte`/`mantener` saltan en t1."""
    t = np.asarray(t, dtype=np.float64)
    if nombre in ("corte", "mantener") or t1 - t0 <= 1e-9:
        return np.where(t >= t1 - 1e-9, 1.0, 0.0)
    if nombre == "resorte":
        return resorte_paso(t - t0, 2.2, 0.55)
    u = np.clip((t - t0) / (t1 - t0), 0.0, 1.0)
    if nombre == "suave":
        return suave(u)
    if nombre == "rapido":
        return 1 - (1 - u) ** 3
    if nombre == "entrada":
        return u * u
    if nombre == "salida":
        return 1 - (1 - u) ** 2
    return u                                   # lineal


def claves(t, lista: list, base: float):
    """Valor por cuadro de una propiedad con claves `[(t_k, v_k, ease_k)]` (ease = cómo se llega a la clave k).

    Superposición de cambios: v(t) = base + Σ (v_k − v_{k−1}) · E_k(t). Es continua salvo en `corte` y permite que un
    `resorte` siga rebotando después de su clave. Si no hay clave en t <= 0, la de arranque vale `base`."""
    t = np.asarray(t, dtype=np.float64)
    out = np.full(t.shape, float(base))
    ks = sorted(lista, key=lambda k: k[0])
    if not ks:
        return out
    prev_t, prev_v = 0.0, float(base)
    for k, (tk, vk, ek) in enumerate(ks):
        tk, vk = float(tk), float(vk)
        if k == 0 and tk <= 1e-9:            # la primera clave en 0 fija el arranque
            out += vk - prev_v
            prev_t, prev_v = tk, vk
            continue
        if tk < prev_t:
            tk = prev_t
        out += (vk - prev_v) * ease(ek or "suave", t, prev_t, tk)
        prev_t, prev_v = tk, vk
    return out


def golpe(d, ataque: float = 0.06, mantener: float = 0.0, soltar: float = 0.6, rebote: bool = True):
    """Envolvente de un golpe de zoom con el PICO (=1) exactamente en d = 0 (el cue).
    Sube en `ataque` s (ease-out cúbico), se sostiene `mantener` s y se suelta en `soltar` s (coseno) con un
    bamboleo como el de la entrevista (sin(18 d)·e^{−6 d}) que crece a medida que suelta, así nunca supera el pico."""
    d = np.asarray(d, dtype=np.float64)
    a = max(1e-3, float(ataque))
    out = np.zeros(d.shape)
    sube = (d >= -a) & (d < 0)
    u = (d + a) / a
    out = np.where(sube, 1 - (1 - np.clip(u, 0, 1)) ** 3, out)
    out = np.where((d >= 0) & (d <= mantener), 1.0, out)
    r = d - mantener
    s = max(1e-3, float(soltar))
    baja = (r > 0) & (r < s)
    v = 0.5 * (1 + np.cos(math.pi * np.clip(r / s, 0, 1)))
    if rebote:
        rr = np.maximum(r, 0)
        v = v + 0.6 * np.sin(18 * rr) * np.exp(-6 * rr) * (1 - v) * v
    return np.where(baja, v, out)


def asentar(d, dur: float = 0.35):
    """Asentamiento tras un corte: 1 en d = 0 y cae a ~0 en `dur` s con un rebote leve (1 − resorte)."""
    d = np.asarray(d, dtype=np.float64)
    dur = max(0.05, float(dur))
    z = 0.6
    f = 4.0 / (z * dur) / (2 * math.pi)      # se asienta (2 %) en dur
    v = 1 - resorte_paso(d, f, z)
    return np.where((d >= 0) & (d < 1.6 * dur), v, 0.0)


def sacudida(d, px: float, dur: float = 0.5, fase: float = 0.0):
    """(dx, dy, rot) de una sacudida que arranca en d = 0: amplitud `px` (px@1080) con caída e^{−8 d}; el giro es
    0.08°·amplitud como en `camara_v2.py`. Determinista (la fase sale de la semilla)."""
    d = np.asarray(d, dtype=np.float64)
    act = (d >= 0) & (d < dur)
    dd = np.maximum(d, 0.0)
    a = px * np.exp(-dd * 8.0)
    dx = np.where(act, a * np.sin(dd * 83 + fase * 7), 0.0)
    dy = np.where(act, 0.8 * a * np.cos(dd * 67 + fase * 3), 0.0)
    rot = np.where(act, 0.08 * a * np.sin(dd * 51 + fase), 0.0)
    return dx, dy, rot


def sacudida_clasica(d, px: float, fps: float):
    """La sacudida del zoompan clásico (`engine/video.py`): A·e^{−n/4}·sin(2.3 n), 0.6·A·e^{−n/4}·cos(1.7 n)."""
    d = np.asarray(d, dtype=np.float64)
    n = np.maximum(d, 0.0) * fps
    e = np.where(d >= 0, px * np.exp(-n / 4.0), 0.0)
    return e * np.sin(n * 2.3), 0.6 * e * np.cos(n * 1.7)


def deriva(t, fuerza: float, fase: float = 0.0):
    """Deriva de mano (dx, dy en px@1080; rot en grados): con fuerza 1 = la de la entrevista (≈ 2–3 px y 0.6°)."""
    t = np.asarray(t, dtype=np.float64)
    if fuerza <= 0:
        z = np.zeros(t.shape)
        return z, z.copy(), z.copy()
    dx = 2.2 * np.sin(t * 0.83 + 0.4 + fase) + 1.2 * np.sin(t * 1.9 + 2 * fase)
    dy = 1.8 * np.sin(t * 0.67 + 1.3 + fase) + 1.0 * np.sin(t * 1.53 + 3 * fase)
    rot = 0.6 * np.sin(t * 0.55 + fase)
    return dx * fuerza, dy * fuerza, rot * fuerza


def whip_desplazamiento(t, a: float, m: float, b: float, L: float):
    """Desplazamiento VIRTUAL del contenido (px, + = en la dirección del whip) en [a, b]: sale acelerando (u³) hasta
    −0.85·L en m y entra frenando desde +0.85·L ((1−u)³), como `camara_v2.whip_off`. Fuera de [a, b] vale 0."""
    t = np.asarray(t, dtype=np.float64)
    out = np.zeros(t.shape)
    if m > a:
        u = np.clip((t - a) / (m - a), 0, 1)
        out = np.where((t >= a) & (t < m), -0.85 * L * u ** 3, out)
    if b > m:
        u = np.clip((t - m) / (b - m), 0, 1)
        out = np.where((t >= m) & (t <= b), 0.85 * L * (1 - u) ** 3, out)
    return out


def campana(t, a: float, b: float):
    """sin² en [a, b] (0 en los bordes, 1 al centro): el zoom extra que esconde el whip bajo el desenfoque."""
    t = np.asarray(t, dtype=np.float64)
    if b <= a:
        return np.zeros(t.shape)
    u = (t - a) / (b - a)
    return np.where((u >= 0) & (u <= 1), np.sin(math.pi * np.clip(u, 0, 1)) ** 2, 0.0)


def gauss_1d(x, sigma: float):
    """Suavizado gaussiano de fase cero (bordes reflejados). sigma en muestras."""
    x = np.asarray(x, dtype=np.float64)
    if sigma <= 0.05 or len(x) < 3:
        return x.copy()
    r = int(math.ceil(3 * sigma))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    p = np.pad(x, r, mode="reflect") if len(x) > r else np.pad(x, r, mode="edge")
    return np.convolve(p, k, mode="valid")
