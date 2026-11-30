# -*- coding: utf-8 -*-
"""Sonidos sintetizados del compositor: un sintetizador sustractivo/FM en numba con presets, y percusiones que no trae el banco
(güira, guacharaca, tambora, cajón, 808, tarolas de los 80, polvo de vinilo…). Las baterías electrónicas reutilizan `Sinte`.
"""
from __future__ import annotations

import math

import numpy as np

from videostudio.musica_original import dsp
from videostudio.musica_original.dsp import SR, filtrar, muestras, seno_barrido, svf, tiempo
from videostudio.musica_original.instrumentos import Sinte

from .sf2 import HAY_NUMBA, njit

# preset: sierra, pulso, tri, seno, ruido, ancho, voces, det(cents), abrir, sub, fm_razon, fm_idx, fm_tau, fc, env(octavas), tau_f, q,
#         seguir, drive, a, d, s, r, vib_hz, vib_cents, vib_ret, lfo_hz, lfo_oct, penv_cents, penv_tau
_CAMPOS = ("sierra", "pulso", "tri", "seno", "ruido", "ancho", "voces", "det", "abrir", "sub", "fm_r", "fm_i", "fm_tau", "fc", "env",
           "tau_f", "q", "seguir", "drive", "a", "d", "s", "r", "vib_hz", "vib_c", "vib_ret", "lfo_hz", "lfo_oct", "penv", "ptau")
_BASE = dict(sierra=0.0, pulso=0.0, tri=0.0, seno=0.0, ruido=0.0, ancho=0.5, voces=1, det=0.0, abrir=0.0, sub=0.0, fm_r=0.0, fm_i=0.0,
             fm_tau=0.3, fc=8000.0, env=0.0, tau_f=0.2, q=0.75, seguir=0.3, drive=0.0, a=0.004, d=0.2, s=0.7, r=0.06, vib_hz=5.3,
             vib_c=0.0, vib_ret=0.2, lfo_hz=0.0, lfo_oct=0.0, penv=0.0, ptau=0.03)


def _p(**k):
    return {**_BASE, **k}


SINTES = {
    "supersierra": _p(sierra=1, voces=7, det=16, abrir=0.9, sub=0.15, fc=3200, env=1.6, tau_f=0.25, a=0.006, d=0.5, s=0.75, r=0.18),
    "acorde house": _p(sierra=0.6, pulso=0.5, voces=3, det=9, abrir=0.6, fc=900, env=2.4, tau_f=0.14, q=1.0, d=0.25, s=0.25, r=0.1),
    "stab": _p(sierra=1, voces=5, det=14, abrir=0.7, fc=600, env=3.2, tau_f=0.09, q=1.2, a=0.002, d=0.12, s=0.15, r=0.08, drive=0.5),
    "stab dub": _p(sierra=1, pulso=0.4, voces=3, det=7, abrir=0.5, fc=420, env=2.0, tau_f=0.12, q=1.6, a=0.002, d=0.16, s=0.05, r=0.12),
    "pluck": _p(sierra=0.9, pulso=0.3, voces=2, det=8, abrir=0.5, fc=500, env=3.2, tau_f=0.1, a=0.002, d=0.22, s=0.0, r=0.1),
    "pluck trance": _p(sierra=1, voces=5, det=12, abrir=0.9, fc=700, env=3.0, tau_f=0.16, a=0.002, d=0.3, s=0.1, r=0.2),
    "arpegio sinte": _p(pulso=0.7, sierra=0.5, ancho=0.35, voces=2, det=6, abrir=0.4, fc=900, env=2.2, tau_f=0.12, q=1.3, a=0.002, d=0.16, s=0.2, r=0.06),
    "pad analogo": _p(sierra=1, voces=5, det=12, abrir=1.0, fc=1100, env=0.7, tau_f=1.5, q=0.7, a=0.35, d=1.0, s=0.85, r=0.7, lfo_hz=0.13, lfo_oct=0.35),
    "pad calido": _p(tri=0.8, sierra=0.35, voces=4, det=8, abrir=0.9, fc=800, env=0.3, tau_f=2.0, a=0.5, d=1.0, s=0.9, r=0.9, lfo_hz=0.09, lfo_oct=0.3),
    "pad oscuro": _p(sierra=1, voces=5, det=20, abrir=1.0, sub=0.4, fc=420, env=0.6, tau_f=2.5, q=1.0, a=0.6, d=2.0, s=0.9, r=1.0, lfo_hz=0.17, lfo_oct=0.5),
    "pad brillante": _p(sierra=1, pulso=0.3, voces=7, det=14, abrir=1.0, fc=2600, env=0.5, tau_f=1.0, a=0.25, d=1.0, s=0.85, r=0.8, lfo_hz=0.21, lfo_oct=0.25),
    "cuerdas sinte": _p(sierra=1, voces=6, det=11, abrir=1.0, fc=2400, env=0.3, tau_f=0.8, a=0.14, d=0.8, s=0.9, r=0.35, vib_hz=5.0, vib_c=5),
    "metales sinte": _p(sierra=1, voces=5, det=10, abrir=0.8, fc=600, env=2.6, tau_f=0.5, q=0.9, a=0.03, d=0.5, s=0.75, r=0.14),
    "lead analogo": _p(sierra=0.8, pulso=0.5, ancho=0.4, voces=2, det=7, abrir=0.3, fc=1700, env=1.4, tau_f=0.3, q=1.1, a=0.008, d=0.3, s=0.8, r=0.12, vib_c=14, vib_ret=0.22, drive=0.4),
    "lead sierra": _p(sierra=1, voces=5, det=13, abrir=0.6, fc=2600, env=1.5, tau_f=0.25, a=0.005, d=0.3, s=0.75, r=0.12, vib_c=8, vib_ret=0.25),
    "lead suave": _p(tri=1.0, seno=0.4, voces=2, det=5, abrir=0.3, fc=2600, env=0.5, tau_f=0.4, a=0.02, d=0.4, s=0.8, r=0.14, vib_c=12, vib_ret=0.25),
    "silbido sinte": _p(seno=1.0, tri=0.12, ruido=0.015, fc=5000, a=0.03, d=0.3, s=0.9, r=0.1, vib_c=22, vib_hz=5.6, vib_ret=0.12),
    "theremin": _p(seno=1.0, tri=0.25, fc=3500, a=0.06, d=0.4, s=0.95, r=0.2, vib_c=38, vib_hz=6.0, vib_ret=0.05),
    "sinte cumbia": _p(pulso=0.8, sierra=0.35, ancho=0.3, voces=2, det=10, abrir=0.3, fc=1900, env=1.0, tau_f=0.2, q=1.4, a=0.006, d=0.2, s=0.75, r=0.06, vib_c=18, vib_hz=6.2, vib_ret=0.1, penv=-60, ptau=0.03),
    "keytar": _p(sierra=0.7, pulso=0.6, ancho=0.25, voces=3, det=12, abrir=0.4, fc=2400, env=1.2, tau_f=0.15, q=1.6, a=0.004, d=0.2, s=0.7, r=0.05, vib_c=16, vib_ret=0.12),
    "chip cuadrada": _p(pulso=1, ancho=0.5, fc=15000, seguir=0, a=0.001, d=0.1, s=0.6, r=0.02, vib_c=18, vib_hz=7, vib_ret=0.12),
    "chip pulso": _p(pulso=1, ancho=0.25, fc=15000, seguir=0, a=0.001, d=0.08, s=0.5, r=0.02),
    "chip fino": _p(pulso=1, ancho=0.125, fc=15000, seguir=0, a=0.001, d=0.12, s=0.45, r=0.02),
    "chip triangulo": _p(tri=1, fc=15000, seguir=0, a=0.001, d=0.2, s=0.9, r=0.015),
    "piano fm": _p(seno=1, fm_r=1.0, fm_i=1.1, fm_tau=0.5, voces=2, det=5, abrir=0.6, fc=6500, a=0.002, d=0.9, s=0.0, r=0.18),
    "piano electrico 80": _p(seno=1, fm_r=14.0, fm_i=0.35, fm_tau=0.08, voces=2, det=6, abrir=0.8, fc=9000, a=0.002, d=1.2, s=0.0, r=0.22),
    "organo house": _p(seno=1, fm_r=2.0, fm_i=0.8, fm_tau=0.15, voces=1, fc=4000, a=0.002, d=0.25, s=0.45, r=0.05),
    "cristal fm": _p(seno=1, fm_r=3.5, fm_i=0.9, fm_tau=0.25, voces=2, det=4, abrir=0.7, fc=7000, a=0.002, d=0.6, s=0.0, r=0.3),
    "bajo sub": _p(seno=1, tri=0.15, fc=900, a=0.008, d=0.5, s=0.85, r=0.05, drive=0.5),
    "bajo sierra": _p(sierra=1, sub=0.8, fc=260, env=2.2, tau_f=0.12, q=1.1, a=0.003, d=0.3, s=0.7, r=0.04, drive=0.8),
    "bajo acido": _p(sierra=1, fc=160, env=3.4, tau_f=0.12, q=5.0, a=0.002, d=0.25, s=0.6, r=0.03, drive=1.6),
    "bajo synthwave": _p(sierra=1, pulso=0.4, voces=2, det=7, abrir=0.0, sub=0.6, fc=380, env=1.8, tau_f=0.11, q=1.0, a=0.002, d=0.2, s=0.65, r=0.03, drive=0.5),
    "bajo house": _p(seno=0.8, sierra=0.35, sub=0.5, fc=300, env=1.9, tau_f=0.09, q=0.9, a=0.003, d=0.25, s=0.55, r=0.04, drive=0.6),
    "bajo organo": _p(seno=1, fm_r=1.0, fm_i=0.9, fm_tau=0.12, fc=1400, a=0.003, d=0.22, s=0.5, r=0.04, drive=0.6),
    "bajo fm": _p(seno=1, fm_r=1.0, fm_i=2.4, fm_tau=0.18, sub=0.5, fc=2600, a=0.002, d=0.3, s=0.65, r=0.04, drive=0.6),
    "bajo funk sinte": _p(pulso=0.8, sierra=0.5, ancho=0.4, sub=0.5, fc=240, env=3.0, tau_f=0.1, q=2.2, a=0.002, d=0.25, s=0.55, r=0.03, drive=0.7),
    "reese": _p(sierra=1, voces=3, det=22, abrir=0.25, sub=0.9, fc=520, env=0.6, tau_f=0.5, q=0.9, a=0.008, d=0.5, s=0.9, r=0.06, drive=0.9, lfo_hz=0.35, lfo_oct=0.7),
    "wobble": _p(sierra=1, pulso=0.6, voces=3, det=14, abrir=0.3, sub=0.9, fc=420, env=0.0, q=2.2, a=0.004, d=0.5, s=1.0, r=0.04, drive=1.6, lfo_hz=4.0, lfo_oct=2.2),
    "808": _p(seno=1, tri=0.06, fc=1600, seguir=0, a=0.002, d=1.1, s=0.0, r=0.08, drive=1.3, penv=1500, ptau=0.018),
    "808 larga": _p(seno=1, tri=0.1, fc=1400, seguir=0, a=0.002, d=2.4, s=0.0, r=0.1, drive=1.8, penv=1200, ptau=0.02),
    "log drum": _p(seno=1, fm_r=1.0, fm_i=1.2, fm_tau=0.05, tri=0.2, fc=1700, seguir=0.2, a=0.001, d=0.42, s=0.0, r=0.09, drive=1.9, penv=500, ptau=0.03),
    "dron": _p(sierra=1, voces=4, det=14, abrir=0.8, sub=0.8, fc=260, env=0.4, tau_f=3.0, q=0.9, a=0.8, d=2.0, s=0.95, r=1.0, lfo_hz=0.11, lfo_oct=0.7),
    "organo iglesia sinte": _p(seno=1, pulso=0.2, ancho=0.3, voces=3, det=6, abrir=0.8, sub=0.4, fc=2400, a=0.05, d=0.5, s=0.95, r=0.4),
    "voz sinte": _p(sierra=0.8, ruido=0.02, voces=4, det=12, abrir=0.8, fc=900, env=0.4, q=2.4, tau_f=0.6, a=0.09, d=0.5, s=0.85, r=0.25, vib_c=10, vib_ret=0.2),
}


@njit(cache=True, fastmath=True, nogil=True)
def _sustractivo(out, i0, n_nota, f0, p, gl, gr, vel, curva, semilla, expr):
    B = 32
    sr = 48000.0
    N = out.shape[0]
    nv = int(p[6])
    fases = np.empty(nv)
    dts = np.empty(nv)
    gls = np.empty(nv)
    grs = np.empty(nv)
    s = semilla & 0x7FFFFFFF
    norma = 1.0 / nv ** 0.6
    for v in range(nv):
        s = (s * 1103515245 + 12345) & 0x7FFFFFFF
        fases[v] = (s >> 8) / 8388608.0
        u = 0.0 if nv == 1 else (v - (nv - 1) / 2.0) / ((nv - 1) / 2.0)
        dts[v] = 2.0 ** (u * p[7] / 1200.0)
        pn = u * p[8] if v % 2 == 0 else u * p[8] * 0.8
        gls[v] = math.cos((pn + 1) * math.pi / 4) * 1.41421 * norma
        grs[v] = math.sin((pn + 1) * math.pi / 4) * 1.41421 * norma
    a, d, sus, r = p[19], p[20], p[21], p[22]
    n_max = n_nota + int(sr * r * 5.0)
    fsub = 0.0
    ffm = 0.0
    z = np.zeros(4)
    amp_prev = 0.0
    nc = curva.shape[0]
    ne = expr.shape[0]
    n = 0
    k = 0
    drive = 1.0 + p[18]
    inv = 1.0 / math.tanh(drive) if p[18] > 0 else 1.0
    while n < n_max:
        t = n / sr
        c = p[28] * math.exp(-t / p[29]) if p[28] != 0.0 else 0.0
        if p[24] != 0.0 and t > p[25]:
            c += p[24] * min(1.0, (t - p[25]) / 0.25) * math.sin(6.283185307 * p[23] * (t - p[25]))
        if nc > 0:
            c += curva[k if k < nc else nc - 1]
        f = f0 * 2.0 ** (c / 1200.0)
        env = t / a if t < a else sus + (1.0 - sus) * math.exp(-(t - a) / d)
        if n >= n_nota:
            env *= math.exp(-((n - n_nota) / sr) / r)
        if ne > 0:
            env *= expr[k if k < ne else ne - 1]
        oct_ = p[14] * math.exp(-t / p[15]) * (0.45 + 0.55 * vel)
        if p[26] > 0.0:
            oct_ += p[27] * math.sin(6.283185307 * p[26] * t - 1.2)
        fc = p[13] * (f / 261.6) ** p[17] * 2.0 ** oct_ * (0.6 + 0.4 * vel)
        if fc > 19000.0:
            fc = 19000.0
        if fc < 30.0:
            fc = 30.0
        g = math.tan(math.pi * fc / sr)
        a1 = 1.0 / (1.0 + g * (g + 1.0 / p[16]))
        a2 = g * a1
        a3 = g * a2
        idx = p[11] * math.exp(-t / p[12]) * (0.5 + 0.5 * vel)
        da = (env - amp_prev) / B
        am = amp_prev
        dt0 = f / sr
        for j in range(B):
            l = 0.0
            rr = 0.0
            mod = 0.0
            if p[10] > 0.0:
                ffm += dt0 * p[10]
                ffm -= math.floor(ffm)
                mod = idx * math.sin(6.283185307 * ffm)
            for v in range(nv):
                dt = dt0 * dts[v]
                ph = fases[v] + dt
                ph -= math.floor(ph)
                fases[v] = ph
                y = 0.0
                if p[0] > 0.0:
                    q = 2.0 * ph - 1.0
                    if ph < dt:
                        tt = ph / dt
                        q -= tt + tt - tt * tt - 1.0
                    elif ph > 1.0 - dt:
                        tt = (ph - 1.0) / dt
                        q -= tt * tt + tt + tt + 1.0
                    y += p[0] * q
                if p[1] > 0.0:
                    q = 2.0 * ph - 1.0
                    if ph < dt:
                        tt = ph / dt
                        q -= tt + tt - tt * tt - 1.0
                    elif ph > 1.0 - dt:
                        tt = (ph - 1.0) / dt
                        q -= tt * tt + tt + tt + 1.0
                    p2 = ph + p[5]
                    p2 -= math.floor(p2)
                    q2 = 2.0 * p2 - 1.0
                    if p2 < dt:
                        tt = p2 / dt
                        q2 -= tt + tt - tt * tt - 1.0
                    elif p2 > 1.0 - dt:
                        tt = (p2 - 1.0) / dt
                        q2 -= tt * tt + tt + tt + 1.0
                    y += p[1] * (q - q2) * 0.5
                if p[2] > 0.0:
                    y += p[2] * (2.0 * abs(2.0 * ph - 1.0) - 1.0)
                if p[3] > 0.0:
                    y += p[3] * math.sin(6.283185307 * ph + mod)
                l += y * gls[v]
                rr += y * grs[v]
            if p[9] > 0.0:
                fsub += dt0 * 0.5 if f0 > 70.0 else dt0
                fsub -= math.floor(fsub)
                y = p[9] * math.sin(6.283185307 * fsub)
                l += y
                rr += y
            if p[4] > 0.0:
                s = (s * 1103515245 + 12345) & 0x7FFFFFFF
                y = p[4] * ((s >> 8) / 4194304.0 - 1.0)
                l += y
                rr += y
            v3 = l - z[1]
            v1 = a1 * z[0] + a2 * v3
            v2 = z[1] + a2 * z[0] + a3 * v3
            z[0] = 2.0 * v1 - z[0]
            z[1] = 2.0 * v2 - z[1]
            l = v2
            v3 = rr - z[3]
            v1 = a1 * z[2] + a2 * v3
            v2 = z[3] + a2 * z[2] + a3 * v3
            z[2] = 2.0 * v1 - z[2]
            z[3] = 2.0 * v2 - z[3]
            rr = v2
            if p[18] > 0.0:
                l = math.tanh(l * drive) * inv
                rr = math.tanh(rr * drive) * inv
            am += da
            o = i0 + n + j
            if o >= N:
                return
            if o >= 0:
                out[o, 0] += l * am * gl
                out[o, 1] += rr * am * gr
        amp_prev = env
        n += B
        k += 1


def _sustractivo_np(out, i0, n_nota, f0, p, gl, gr, vel, curva, semilla, expr):
    """Respaldo sin numba: mismo timbre básico con un filtro por STFT."""
    d = dict(zip(_CAMPOS, p))
    n = int(min(n_nota + SR * d["r"] * 4, out.shape[0] - max(0, i0)))
    if n <= 8:
        return
    t = tiempo(n)
    c = d["penv"] * np.exp(-t / d["ptau"])
    if curva.shape[0]:
        c = c + np.repeat(curva, 32)[np.minimum(np.arange(n), curva.shape[0] * 32 - 1)]
    f = f0 * 2.0 ** (c / 1200.0)
    x = np.zeros(n)
    nv = int(d["voces"])
    for v in range(nv):
        u = 0.0 if nv == 1 else (v - (nv - 1) / 2) / ((nv - 1) / 2)
        fv, ph = f * 2 ** (u * d["det"] / 1200), (v * 0.37 + semilla % 97 / 97.0) % 1
        if d["sierra"]:
            x += d["sierra"] * dsp.sierra(fv, n, ph)
        if d["pulso"]:
            x += d["pulso"] * dsp.pulso(fv, n, d["ancho"], ph)
        if d["tri"]:
            x += d["tri"] * dsp.triangulo(fv, n, ph)
        if d["seno"]:
            m = d["fm_i"] * np.exp(-t / d["fm_tau"]) * np.sin(2 * np.pi * np.cumsum(fv * d["fm_r"]) / SR) if d["fm_r"] else 0.0
            x += d["seno"] * np.sin(2 * np.pi * np.cumsum(fv) / SR + m)
    x /= nv ** 0.6
    if d["sub"]:
        x += d["sub"] * np.sin(2 * np.pi * np.cumsum(f * (0.5 if f0 > 70 else 1)) / SR)
    fc = np.clip(d["fc"] * (f0 / 261.6) ** d["seguir"] * 2 ** (d["env"] * np.exp(-t / d["tau_f"]) + d["lfo_oct"] * np.sin(2 * np.pi * d["lfo_hz"] * t - 1.2)), 30, 19000)
    x = svf(x, fc, d["q"])
    if d["drive"] > 0:
        x = np.tanh(x * (1 + d["drive"])) / math.tanh(1 + d["drive"])
    e = np.where(t < d["a"], t / d["a"], d["s"] + (1 - d["s"]) * np.exp(-(t - d["a"]) / d["d"]))
    e = np.where(t > n_nota / SR, e * np.exp(-(t - n_nota / SR) / d["r"]), e)
    if expr.shape[0]:
        e = e * np.repeat(expr, 32)[np.minimum(np.arange(n), expr.shape[0] * 32 - 1)]
    x = x * e
    s = max(0, -i0)
    out[i0 + s:i0 + n, 0] += (x[s:] * gl).astype(out.dtype)
    out[i0 + s:i0 + n, 1] += (x[s:] * gr).astype(out.dtype)


_VACIO = np.zeros(0)


def tocar(out: np.ndarray, t: float, nombre: str, midi: float, vel: float, dur: float, *, gan: float = 1.0, pan: float = 0.0,
          curva=None, expr=None, semilla: int = 1, cambios: dict | None = None) -> None:
    """Toca una nota de un sintetizador en `out` (n,2)."""
    d = SINTES[nombre]
    if cambios:
        d = {**d, **cambios}
    p = np.array([float(d[c]) for c in _CAMPOS])
    v = max(0.02, min(1.0, vel / 127.0))
    g = gan * v ** 1.3 * 0.5
    gl, gr = g * math.cos((pan + 1) * math.pi / 4) * 1.41421, g * math.sin((pan + 1) * math.pi / 4) * 1.41421
    f = _sustractivo if (HAY_NUMBA and dsp.numba_activo()) else _sustractivo_np
    f(out, int(round(t * SR)), max(1, int(dur * SR)), dsp.mtof(midi), p, gl, gr, v, _VACIO if curva is None else curva, int(semilla),
      _VACIO if expr is None else expr)


# ====================================================================== percusiones sintetizadas
def _ruido_met(rng, n, f0=40.0):
    """Seis cuadradas inarmónicas (charles/cencerro tipo caja de ritmos)."""
    t = tiempo(n)
    x = np.zeros(n)
    for f in (2.0, 3.0, 4.16, 5.43, 6.79, 8.21):
        x += np.sign(np.sin(2 * np.pi * f * f0 * 4.1 * (1 + rng.normal(0, 0.004)) * t + rng.random() * 6.28))
    return x / 6


class Percusion:
    """Percusiones sintetizadas con variantes (ronda). `dar(nombre)` → arreglo mono o estéreo."""

    def __init__(self, semilla: int):
        self.rng = np.random.default_rng(semilla)
        self.s = Sinte(self.rng)
        self._var: dict = {}
        self._i: dict = {}

    def dar(self, nombre: str, variantes: int = 4) -> np.ndarray:
        v = self._var.get(nombre)
        if v is None:
            f = getattr(self, "_" + nombre, None) or (lambda: self._sinte(nombre))
            v = self._var[nombre] = [np.asarray(f(), np.float32) for _ in range(variantes)]
            self._i[nombre] = 0
        self._i[nombre] += 1 + int(self.rng.integers(max(1, len(v) - 1)))
        return v[self._i[nombre] % len(v)]

    def _sinte(self, nombre):
        s = self.s
        tabla = {"bombo_juego": lambda: s.bombo("juego"), "bombo_electro": lambda: s.bombo("electro"), "bombo_tecno": lambda: s.bombo("tecno"),
                 "bombo_pop": lambda: s.bombo("pop"), "bombo_suave": lambda: s.bombo("suave"), "bombo_trailer": lambda: s.bombo("trailer"),
                 "tarola_sinte": s.tarola, "tarola_grande": lambda: s.tarola(True), "palmas_sinte": s.palmas, "charles_sinte": s.charles,
                 "charles_ab_sinte": lambda: s.charles(True), "shaker_sinte": s.shaker, "aro_sinte": s.aro, "platillo_sinte": s.platillo,
                 "platillo_oscuro": lambda: s.platillo(2.2, True), "taiko_sinte": lambda: s.taiko(72 + self.rng.normal(0, 1.5), 1.1),
                 "taiko_agudo_sinte": lambda: s.taiko(112 + self.rng.normal(0, 3), 0.5), "boom": s.boom}
        if nombre not in tabla:
            raise KeyError(nombre)
        return tabla[nombre]()

    def _n(self, d):
        n = muestras(d)
        return n, tiempo(n), self.rng.standard_normal(n)

    def _bombo_808(self):
        n, t, r = self._n(0.9)
        x = seno_barrido(47 + 130 * np.exp(-t / 0.016)) * np.exp(-t / 0.28)
        return np.tanh((x + filtrar(r, "hp", 2500) * np.exp(-t / 0.003) * 0.25) * 1.5) * np.minimum(1, (0.9 - t) / 0.05)

    def _bombo_lofi(self):
        n, t, r = self._n(0.4)
        x = seno_barrido(56 + 70 * np.exp(-t / 0.03)) * np.exp(-t / 0.13) + filtrar(r, "bp", (300, 2200)) * np.exp(-t / 0.008) * 0.35
        return filtrar(np.tanh(x * 1.6), "lp", 5200)

    def _bombo_dnb(self):
        n, t, r = self._n(0.28)
        x = seno_barrido(62 + 190 * np.exp(-t / 0.014)) * np.exp(-t / 0.085) + filtrar(r, "hp", 2000) * np.exp(-t / 0.004) * 0.4
        return np.tanh(x * 1.9)

    def _bombo_sub(self):
        n, t, r = self._n(0.5)
        return seno_barrido(50 + 60 * np.exp(-t / 0.02)) * np.exp(-t / 0.12) * np.minimum(1, t / 0.002)

    def _bombo_clic(self):
        n, t, r = self._n(0.05)
        return filtrar(r, "bp", (2200, 6500)) * np.exp(-t / 0.004) + np.sin(2 * np.pi * 3100 * t) * np.exp(-t / 0.003) * 0.4

    def _tarola_808(self):
        n, t, r = self._n(0.3)
        tono = np.sin(2 * np.pi * 185 * t) * np.exp(-t / 0.06) * 0.6 + np.sin(2 * np.pi * 330 * t) * np.exp(-t / 0.035) * 0.35
        return np.tanh(tono + filtrar(r, "bp", (1700, 9000)) * np.exp(-t / 0.085) * 0.8)

    def _tarola_lofi(self):
        n, t, r = self._n(0.3)
        x = np.sin(2 * np.pi * 205 * t) * np.exp(-t / 0.05) * 0.6 + filtrar(r, "bp", (900, 5200)) * np.exp(-t / 0.075)
        return np.tanh(filtrar(x, "lp", 6000) * 1.4)

    def _tarola_dnb(self):
        n, t, r = self._n(0.28)
        x = seno_barrido(208 + 90 * np.exp(-t / 0.01)) * np.exp(-t / 0.055) * 0.9 + filtrar(r, "bp", (1400, 11000)) * np.exp(-t / 0.07) * 0.8
        return np.tanh(x * 1.7)

    def _tarola_80(self):
        """Tarola con reverb cortada (gated)."""
        n, t, r = self._n(0.42)
        x = np.sin(2 * np.pi * 178 * t) * np.exp(-t / 0.08) * 0.7 + filtrar(r, "bp", (700, 8000)) * (0.75 * np.exp(-t / 0.05) + 0.4 * (t < 0.21) * np.exp(-t / 0.5))
        x[t > 0.21] *= np.exp(-(t[t > 0.21] - 0.21) / 0.02)
        y = np.roll(filtrar(r, "bp", (700, 7000)), 61) * 0.3 * (t < 0.2)
        return np.stack([np.tanh(x * 1.3 + y), np.tanh(x * 1.3 - y)], 1)

    def _tarola_electro(self):
        n, t, r = self._n(0.3)
        return np.tanh(np.sin(2 * np.pi * 196 * t) * np.exp(-t / 0.045) * 0.6 + filtrar(r, "bp", (1200, 10000)) * np.exp(-t / 0.1) * 0.8)

    def _tarola_dembow(self):
        n, t, r = self._n(0.2)
        x = np.sin(2 * np.pi * 252 * t) * np.exp(-t / 0.028) * 0.8 + filtrar(r, "bp", (1300, 7500)) * np.exp(-t / 0.045) * 0.75
        return np.tanh(x * 1.6)

    def _tom_80(self):
        n, t, r = self._n(0.6)
        return np.tanh(seno_barrido(95 + 130 * np.exp(-t / 0.09)) * np.exp(-t / 0.2) * 1.4 + filtrar(r, "bp", (500, 3000)) * np.exp(-t / 0.05) * 0.2)

    def _tom_80_agudo(self):
        n, t, r = self._n(0.5)
        return np.tanh(seno_barrido(150 + 190 * np.exp(-t / 0.08)) * np.exp(-t / 0.16) * 1.4 + filtrar(r, "bp", (500, 3000)) * np.exp(-t / 0.05) * 0.2)

    def _charles_808(self):
        n, t, r = self._n(0.07)
        return filtrar(_ruido_met(self.rng, n) * 0.7 + r * 0.35, "hp", 7000) * np.exp(-t / (0.016 + 0.004 * self.rng.random()))

    def _charles_ab_808(self):
        n, t, r = self._n(0.4)
        return filtrar(_ruido_met(self.rng, n) * 0.7 + r * 0.35, "hp", 6500) * np.exp(-t / 0.13)

    def _charles_lofi(self):
        n, t, r = self._n(0.08)
        return filtrar(r, "bp", (4500, 10500)) * np.exp(-t / 0.018)

    def _cencerro_808(self):
        n, t, r = self._n(0.35)
        x = np.sign(np.sin(2 * np.pi * 562 * t)) + np.sign(np.sin(2 * np.pi * 845 * t))
        return filtrar(x, "bp", (500, 4500)) * (0.6 * np.exp(-t / 0.015) + 0.4 * np.exp(-t / 0.11)) * 0.5

    def _palmas_808(self):
        return np.tanh(self.s.palmas() * 1.4)

    def _palma_flamenca(self):
        n, t, r = self._n(0.12)
        f = 1300 + 500 * self.rng.random()
        x = filtrar(r, "bp", (f * 0.75, f * 2.2)) * (np.exp(-t / 0.006) + 0.35 * np.exp(-t / 0.028))
        return x * 1.3

    def _palma_sorda(self):
        n, t, r = self._n(0.1)
        return filtrar(r, "bp", (420, 1300)) * (np.exp(-t / 0.009) + 0.3 * np.exp(-t / 0.03)) * 1.4

    def _chasquido_dedos(self):
        n, t, r = self._n(0.14)
        x = filtrar(r, "bp", (1900, 4200)) * (np.exp(-np.abs(t - 0.004) / 0.0025) + 0.25 * np.exp(-t / 0.03))
        return x

    def _guira(self):
        """Güira dominicana: raspado metálico corto y brillante."""
        n, t, r = self._n(0.1)
        gr = 0.55 + 0.45 * np.sin(2 * np.pi * (260 + 60 * self.rng.random()) * t)
        return filtrar(r, "bp", (5200, 13000)) * gr * np.minimum(1, t / 0.006) * np.exp(-t / 0.026)

    def _guira_larga(self):
        n, t, r = self._n(0.2)
        gr = 0.5 + 0.5 * np.sin(2 * np.pi * 230 * t)
        e = np.minimum(1, t / 0.05) * np.where(t > 0.1, np.exp(-(t - 0.1) / 0.03), 1)
        return filtrar(r, "bp", (4800, 12500)) * gr * e

    def _guacharaca(self):
        """Guacharaca / güiro de cumbia: raspado de madera."""
        n, t, r = self._n(0.09)
        fr = 170 + 50 * self.rng.random()
        gr = np.maximum(0, np.sin(2 * np.pi * fr * t)) ** 2
        return filtrar(r, "bp", (2600, 8500)) * (0.25 + 0.9 * gr) * np.minimum(1, t / 0.004) * np.exp(-t / 0.028)

    def _guacharaca_larga(self):
        n, t, r = self._n(0.24)
        gr = np.maximum(0, np.sin(2 * np.pi * np.cumsum(110 + 90 * t / 0.2) / SR)) ** 2
        e = np.minimum(1, t / 0.04) * np.where(t > 0.15, np.exp(-(t - 0.15) / 0.025), 1)
        return filtrar(r, "bp", (2400, 8000)) * (0.2 + gr) * e

    def _tambora(self):
        n, t, r = self._n(0.35)
        return np.tanh((seno_barrido(98 + 45 * np.exp(-t / 0.02)) * np.exp(-t / 0.1) + filtrar(r, "lp", 1300) * np.exp(-t / 0.012) * 0.6) * 1.3)

    def _tambora_palo(self):
        n, t, r = self._n(0.1)
        return filtrar(r, "bp", (1300, 4600)) * np.exp(-t / 0.007) + np.sin(2 * np.pi * 740 * t) * np.exp(-t / 0.014) * 0.5

    def _tambora_aguda(self):
        n, t, r = self._n(0.25)
        return np.tanh(seno_barrido(205 + 60 * np.exp(-t / 0.012)) * np.exp(-t / 0.05) + filtrar(r, "bp", (500, 2800)) * np.exp(-t / 0.01) * 0.5)

    def _cajon(self):
        n, t, r = self._n(0.3)
        return np.tanh((seno_barrido(78 + 40 * np.exp(-t / 0.02)) * np.exp(-t / 0.09) + filtrar(r, "bp", (150, 1100)) * np.exp(-t / 0.018) * 0.5) * 1.3)

    def _cajon_agudo(self):
        n, t, r = self._n(0.18)
        return filtrar(r, "bp", (900, 7000)) * (np.exp(-t / 0.01) + 0.4 * np.exp(-t / 0.045)) + np.sin(2 * np.pi * 235 * t) * np.exp(-t / 0.03) * 0.5

    def _surdo(self):
        n, t, r = self._n(0.7)
        return np.tanh((seno_barrido(68 + 22 * np.exp(-t / 0.05)) * np.exp(-t / 0.22) + filtrar(r, "lp", 700) * np.exp(-t / 0.015) * 0.4) * 1.2)

    def _surdo_mudo(self):
        n, t, r = self._n(0.3)
        return seno_barrido(86 + 20 * np.exp(-t / 0.03)) * np.exp(-t / 0.06) + filtrar(r, "lp", 900) * np.exp(-t / 0.01) * 0.4

    def _tamborim(self):
        n, t, r = self._n(0.1)
        return np.sin(2 * np.pi * (520 + 15 * self.rng.random()) * t) * np.exp(-t / 0.022) * 0.7 + filtrar(r, "bp", (1800, 6500)) * np.exp(-t / 0.008)

    def _pandeiro(self):
        n, t, r = self._n(0.12)
        return filtrar(r, "bp", (5200, 12500)) * np.exp(-t / 0.028) * 0.8 + np.sin(2 * np.pi * 330 * t) * np.exp(-t / 0.02) * 0.2

    def _tamborazo(self):
        """Bombo de banda con su platillo."""
        n, t, r = self._n(0.6)
        x = np.tanh((seno_barrido(62 + 60 * np.exp(-t / 0.025)) * np.exp(-t / 0.085) + filtrar(r, "lp", 1800) * np.exp(-t / 0.012) * 0.7) * 1.3)
        return x

    def _impacto(self):
        n, t, r = self._n(1.3)
        x = seno_barrido(34 + 60 * np.exp(-t / 0.07)) * np.exp(-t / 0.36) + filtrar(r, "lp", 700) * np.exp(-t / 0.06) * 0.5
        return np.tanh((x + filtrar(r, "bp", (900, 6500)) * np.exp(-t / 0.012) * 0.5) * 1.3)

    def _crujido(self):
        n, t, r = self._n(0.06)
        x = filtrar(r, "bp", (700, 9000)) * np.exp(-t / 0.005)
        return np.stack([x, np.roll(x, 7)], 1)

    def _chip_bombo(self):
        n, t, r = self._n(0.16)
        return np.sign(np.sin(2 * np.pi * np.cumsum(70 + 260 * np.exp(-t / 0.018)) / SR)) * np.exp(-t / 0.06) * 0.6

    def _chip_tarola(self):
        n, t, r = self._n(0.16)
        q = np.repeat(r[::6], 6)[:n]
        return np.sign(q) * np.exp(-t / 0.045) * 0.5

    def _chip_charles(self):
        n, t, r = self._n(0.05)
        return np.sign(np.repeat(r[::2], 2)[:n]) * np.exp(-t / 0.014) * 0.35

    def _reves(self):
        x = self.s.platillo(1.6)[::-1].copy()
        x[-muestras(0.004):] *= np.linspace(1, 0, muestras(0.004))[:, None]
        return x

    def vinilo(self, n: int) -> np.ndarray:
        """Polvo y soplo de vinilo, estéreo, muy bajito."""
        x = filtrar(self.rng.standard_normal((n, 2)), "bp", (500, 6000)) * 0.010
        m = int(n / SR * 9)
        for i in self.rng.integers(0, max(1, n - 300), m):
            k = int(self.rng.integers(20, 120))
            x[i:i + k, int(self.rng.integers(2))] += self.rng.standard_normal(k) * np.exp(-np.arange(k) / (k / 4)) * 0.06 * self.rng.random()
        return x
