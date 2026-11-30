# -*- coding: utf-8 -*-
"""Toca los eventos del arreglo y los mezcla: instrumentos, batería, salas, retardo, bombeo, compresión, ecualización y masterización.

Cada pista se nivela por sonoridad medida según su papel (así un preset fuerte no tapa a nadie), lleva su ecualización y sus envíos; la
mezcla se acerca al balance de graves/medios/agudos del género, y sale a −14.5 LUFS con pico real < −1 dBTP.
"""
from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from videostudio.musica_original import dsp
from videostudio.musica_original.dsp import SR

from . import instrumentos as I
from . import medidor, sf2, sintes, sonidos
from .recetas import PERFILES
from .sf2 import HAY_NUMBA, njit

try:
    from scipy import fft as _fft
    _KW = {"workers": 2}
except Exception:  # pragma: no cover
    _fft = np.fft
    _KW = {}

F32 = np.float32
HILOS = 4


def _rfft(x, L):
    return _fft.rfft(x, L, axis=0, **_KW)


def _irfft(X, L):
    return _fft.irfft(X, L, axis=0, **_KW)


# ====================================================================== filtros en frecuencia
_REJ = 2.0 ** np.linspace(math.log2(8.0), math.log2(24000.0), 700)
_LFR: dict = {}


def curva_eq(fr: np.ndarray, hp=0, lp=0, campanas=()) -> np.ndarray:
    """Magnitud de la EQ en las frecuencias `fr` (se calcula en una rejilla logarítmica y se interpola)."""
    H = np.ones_like(_REJ)
    if hp:
        H /= np.sqrt(1.0 + (hp / _REJ) ** 4)
    if lp:
        H /= np.sqrt(1.0 + (_REJ / lp) ** 4)
    for f, db, q in campanas:
        H *= 10 ** (db / 20 * np.exp(-0.5 * (np.log2(_REJ / f) * q * 1.6) ** 2))
    return en_frecuencias(H, fr)


def en_frecuencias(H, fr):
    k = fr.shape[0]
    if k not in _LFR:
        if len(_LFR) > 6:
            _LFR.clear()
        x = (np.log2(np.maximum(fr, 8.0)) - math.log2(8.0)) / (math.log2(24000.0) - math.log2(8.0)) * (len(_REJ) - 1)
        i = np.minimum(x.astype(np.int32), len(_REJ) - 2)
        _LFR[k] = (i, (x - i).astype(F32))
    i, fra = _LFR[k]
    H = H.astype(F32)
    out = H[i] + (H[i + 1] - H[i]) * fra
    out[0] *= 0.0 if fr[0] == 0 and H[0] < 0.5 else 1.0
    return out


# ====================================================================== dinámica
@njit(cache=True, fastmath=True, nogil=True)
def _compresor(x, umbral, razon, at, re, rodilla):
    n = x.shape[0]
    B = 32
    g = np.empty(n // B + 2)
    env = 0.0
    k = 0
    for i in range(0, n, B):
        m = 0.0
        for j in range(i, min(n, i + B)):
            a = abs(x[j, 0])
            b = abs(x[j, 1])
            if b > a:
                a = b
            m += a * a
        m = math.sqrt(m / B)
        c = at if m > env else re
        env = m + (env - m) * c
        db = 20.0 * math.log10(env + 1e-9) - umbral
        if db <= -rodilla / 2:
            r = 0.0
        elif db < rodilla / 2:
            r = (1.0 / razon - 1.0) * (db + rodilla / 2) ** 2 / (2 * rodilla)
        else:
            r = (1.0 / razon - 1.0) * db
        g[k] = 10.0 ** (r / 20.0)
        k += 1
    g[k] = g[k - 1]
    for i in range(0, n, B):
        a = g[i // B]
        b = g[i // B + 1]
        for j in range(i, min(n, i + B)):
            v = a + (b - a) * (j - i) / B
            x[j, 0] *= v
            x[j, 1] *= v


def comprimir(x, umbral_db, razon, ataque=0.012, salida=0.12, rodilla=6.0):
    x = np.ascontiguousarray(x, F32).copy()
    f = 32 / SR
    if HAY_NUMBA and dsp.numba_activo():
        _compresor(x, float(umbral_db), float(razon), math.exp(-f / ataque), math.exp(-f / salida), float(rodilla))
        return x
    lv = np.sqrt(dsp.suavizar((x.astype(float) ** 2).mean(1), 12.0).clip(1e-12))
    d = np.maximum(0.0, 20 * np.log10(lv) - umbral_db)
    return (x * (10 ** (d * (1 / razon - 1) / 20))[:, None]).astype(F32)


@njit(cache=True, fastmath=True, nogil=True)
def _lp_movil(x, fc):
    z = np.zeros(4)
    for i in range(x.shape[0]):
        if i % 32 == 0:
            f = fc[i // 32]
            g = math.tan(math.pi * f / 48000.0)
            a1 = 1.0 / (1.0 + g * (g + 1.15))
            a2 = g * a1
            a3 = g * a2
        for c in range(2):
            v3 = x[i, c] - z[2 * c + 1]
            v1 = a1 * z[2 * c] + a2 * v3
            v2 = z[2 * c + 1] + a2 * z[2 * c] + a3 * v3
            z[2 * c] = 2 * v1 - z[2 * c]
            z[2 * c + 1] = 2 * v2 - z[2 * c + 1]
            x[i, c] = v2


@njit(cache=True, fastmath=True, nogil=True)
def _biquads(x, c):
    """Cadena de biquads (b0 b1 b2 a1 a2 por fila) sobre estéreo, en el sitio."""
    n = x.shape[0]
    for f in range(c.shape[0]):
        b0, b1, b2, a1, a2 = c[f, 0], c[f, 1], c[f, 2], c[f, 3], c[f, 4]
        for ch in range(2):
            z1 = 0.0
            z2 = 0.0
            for i in range(n):
                v = x[i, ch]
                y = b0 * v + z1
                z1 = b1 * v - a1 * y + z2 + 1e-18
                z2 = b2 * v - a2 * y
                x[i, ch] = y


def _coef(tipo, f, q=0.707, db=0.0):
    """Biquad RBJ normalizado."""
    w = 2 * math.pi * min(f, SR * 0.47) / SR
    c, al = math.cos(w), math.sin(w) / (2 * q)
    if tipo == "hp":
        b, a = ((1 + c) / 2, -(1 + c), (1 + c) / 2), (1 + al, -2 * c, 1 - al)
    elif tipo == "lp":
        b, a = ((1 - c) / 2, 1 - c, (1 - c) / 2), (1 + al, -2 * c, 1 - al)
    else:
        A = 10 ** (db / 40)
        b, a = (1 + al * A, -2 * c, 1 - al * A), (1 + al / A, -2 * c, 1 - al / A)
    return [v / a[0] for v in b] + [a[1] / a[0], a[2] / a[0]]


def ecualizar(x, hp=0, lp=0, campanas=()):
    """EQ de pista: pasaaltos, pasabajos y campanas (f, dB, q)."""
    if HAY_NUMBA and dsp.numba_activo():
        c = ([_coef("hp", hp)] if hp else []) + ([_coef("lp", lp)] if lp else []) + [_coef("pk", f, q * 0.9, db) for f, db, q in campanas]
        if not c:
            return x
        x = np.ascontiguousarray(x, F32)
        _biquads(x, np.array(c))
        return x
    n = x.shape[0]
    L = dsp.largo_rapido(n + SR // 4)
    return _irfft(_rfft(x, L) * curva_eq(np.fft.rfftfreq(L, 1 / SR), hp, lp, campanas)[:, None], L)[:n]


# ====================================================================== salas
_SALAS = {"seco": (0.22, 0.004, 6000, 250, 0.35), "cuarto": (0.45, 0.008, 7500, 200, 0.8), "estudio": (0.6, 0.012, 8000, 200, 0.85), "sala": (1.1, 0.018, 7500, 190, 1.0),
          "placa": (1.5, 0.014, 9500, 260, 0.95), "sala_concierto": (2.0, 0.028, 7000, 160, 1.15), "catedral": (3.0, 0.034, 6000, 150, 1.25)}
_IR: dict = {}


def respuesta(espacio: str) -> np.ndarray:
    """Respuesta de sala estéreo: primeras reflexiones sueltas + cola que pierde agudos más rápido que graves."""
    if espacio in _IR:
        return _IR[espacio]
    rt, pre, lp, hp, _ = _SALAS[espacio]
    rng = np.random.default_rng(4001 + sorted(_SALAS).index(espacio))
    n = dsp.muestras(min(rt * 1.1, 3.0))
    t = dsp.tiempo(n)
    cola = np.zeros((n, 2))
    for banda, factor in (((hp, 500), 1.15), ((500, 2200), 1.0), ((2200, lp), 0.62)):
        r = np.stack([rng.standard_normal(n), rng.standard_normal(n)], 1)
        cola += dsp.filtrar(r, "bp", banda) * np.exp(-t * 6.9 / (rt * factor))[:, None]
    cola *= np.minimum(1.0, t / (0.012 + 0.02 * min(1.0, rt / 2)))[:, None]
    cola /= np.sqrt((cola ** 2).sum() / 2)
    temp = np.zeros((n, 2))
    for k in range(14):
        tt = 0.004 + 0.06 * min(1.0, 0.4 + rt / 2) * rng.random() ** 1.3
        i = int(tt * SR)
        if i < n - 1:
            c = int(rng.integers(2))
            g = (1 - tt / 0.09) * (0.55 + 0.45 * rng.random()) * (1 if rng.random() < 0.6 else -1)
            temp[i, c] += g
            temp[min(n - 1, i + int(rng.integers(4, 30))), 1 - c] += g * 0.5
    temp = dsp.filtrar(temp, "bp", (hp * 1.2, 6500))
    temp /= np.sqrt((temp ** 2).sum() / 2) + 1e-9
    ir = cola * 0.85 + temp * 0.5
    ir = np.concatenate([np.zeros((dsp.muestras(pre), 2)), ir])
    _IR[espacio] = (ir / np.sqrt((ir ** 2).sum() / 2)).astype(F32)
    return _IR[espacio]


# ====================================================================== tocar instrumentos
_ADEL: dict = {}


def adelanto(sf, banco: int, prog: int, key: int) -> float:
    """Cuánto tarda en oírse el ataque de un preset (s): esas notas se tocan antes para caer a tiempo."""
    k = (banco, prog, key // 12)
    if k not in _ADEL:
        x = np.zeros((int(0.25 * SR), 2), F32)
        sf2.nota(sf, x, 0.0, banco, prog, key, 96, 0.25)
        a = np.abs(x).max(1)
        a = np.maximum.accumulate(a)
        m = a[-1]
        _ADEL[k] = min(0.045, float(np.argmax(a > 0.3 * m)) / SR) if m > 1e-5 else 0.0
    return _ADEL[k]


def _curvas(dur: float, ex: dict, f: dict, rng, bpm: float, t: float):
    """(curva en cents, expresión) por bloques de 32 muestras, o None."""
    cu = exr = None
    nb = int((dur + 0.6) * SR / 32) + 2
    tt = np.arange(nb) * 32 / SR
    if ex.get("desliza"):
        s = ex.get("desliza_s", 0.06)
        cu = ex["desliza"] * 100.0 * np.clip(1.0 - tt / s, 0, 1) ** 1.3
    if ex.get("vib"):
        v = ex["vib"] * (0.85 + 0.3 * rng.random())
        ret = min(0.35, 0.16 + dur * 0.12)
        w = v * np.clip((tt - ret) / 0.25, 0, 1) * np.sin(2 * np.pi * (5.1 + 0.6 * rng.random()) * tt + rng.random())
        cu = w if cu is None else cu + w
    if ex.get("caida"):
        i = max(0.06, dur - 0.16)
        w = -700.0 * np.clip((tt - i) / 0.22, 0, 1) ** 1.6
        cu = w if cu is None else cu + w
        exr = np.clip(1 - (tt - i) / 0.3, 0.0, 1.0) ** 0.8
    if f["flotar"]:      # cinta que flota
        w = f["flotar"] * np.sin(2 * np.pi * 0.55 * (tt + t)) + f["flotar"] * 0.35 * np.sin(2 * np.pi * 4.3 * (tt + t))
        cu = w if cu is None else cu + w
    if ex.get("cres"):
        a, b, c = ex["cres"]
        k = np.clip(tt / max(0.2, dur), 0, 1)
        w = np.where(k < 0.5, a + (b - a) * k * 2, b + (c - b) * (k - 0.5) * 2)
        exr = w if exr is None else exr * w
    if f["tremolo"]:
        w = 1 - 0.16 * (0.5 + 0.5 * np.sin(2 * np.pi * f["tremolo"] * (tt + t)))
        exr = w if exr is None else exr * w
    return cu, exr


def tocar_pista(buf: np.ndarray, eventos, f: dict, rng, sf, bpm: float) -> None:
    """Toca los eventos de una pista en `buf` (n,2). Doble toma, capas, ronda, vibrato, deslices, caídas y expresión."""
    if f["sinte"]:
        cambios = None
        if f["sinte"] == "wobble":
            cambios = {"lfo_hz": bpm / 60.0 * 2}
        for q, (t, d, m, v, ex) in enumerate(eventos):
            cu, er = _curvas(d, ex, f, rng, bpm, t)
            if f["sinte"] == "wobble" and q % 3 == 2:
                cambios = {"lfo_hz": bpm / 60.0 * 3}
            elif f["sinte"] == "wobble":
                cambios = {"lfo_hz": bpm / 60.0 * (4 if q % 2 else 2)}
            sintes.tocar(buf, t, f["sinte"], m, v, d, curva=cu, expr=er, semilla=int(rng.integers(1 << 30)), cambios=cambios)
        return
    if sf is None:
        return _tocar_sin_banco(buf, eventos, f, rng)
    tomas = ((-0.82, 0.0), (0.82, 0.006)) if f["doble"] else ((0.0, 0.0),)
    nc = len(f["capas"])
    for ti, (pan_t, ret) in enumerate(tomas):
        for t, d, m, v, ex in eventos:
            exacta = ex.get("exacta")
            cu, er = _curvas(d, ex, f, rng, bpm, t)
            for ci, (bk, pr, db, cents, oc) in enumerate(f["capas"]):
                key = m + oc
                ad = adelanto(sf, bk, pr, int(key)) if f["familia"] not in ("piano", "guitarra", "electrica", "perc_afinada", "arpa", "pizz") else 0.0
                j = 0.0
                if f["seccion"] > 1 and ci:
                    j = float(rng.uniform(0.002, 0.012)) * (0.3 if exacta else 1)
                if ti and not exacta:
                    j += ret + float(rng.normal(0, 0.004))
                pan = pan_t
                if nc > 1 and f["ancho"] and not f["doble"]:
                    pan = f["ancho"] * 0.45 * (1 if ci % 2 else -1)
                vv = v + float(rng.normal(0, 2.0)) * (0 if exacta else 1)
                sf2.nota(sf, buf, max(0.0, t - ad + j), bk, pr, key, vv, d + ad, gan=10 ** (db / 20) * (0.8 if f["doble"] else 1.0), pan=pan,
                         cents=cents + float(rng.normal(0, 2.2)), brillo=float(rng.normal(0, 130)), vfc=f["vfc"], curva=cu, expr=er,
                         inicio=float(rng.uniform(0, 0.0012)) if f["familia"] in ("guitarra", "electrica", "bajo") and not exacta else 0.0,
                         ahogo=ex.get("ahogo") or f["ahogo"], ataque=f["ataque"], suelta=f["suelta"], abrir_pan=f["ancho"])


_RESPALDO = {"bajo": "bajo house", "pad": "pad calido", "coro": "pad calido", "cuerda": "cuerdas sinte", "cuerda_solo": "lead suave", "metal": "metales sinte",
             "madera": "lead suave", "acordeon": "sinte cumbia", "organo": "organo house", "piano": "piano fm", "tecla": "piano fm", "perc_afinada": "cristal fm",
             "guitarra": "pluck", "electrica": "pluck", "arpa": "pluck", "pizz": "pluck", "lead": "lead analogo", "efecto": "stab", "timbal": "bajo sub"}


def _tocar_sin_banco(buf, eventos, f, rng):
    """Sin el banco de instrumentos todo suena con sintetizadores parecidos (nunca mudo)."""
    n = _RESPALDO.get(f["familia"], "piano fm")
    for t, d, m, v, ex in eventos:
        sintes.tocar(buf, t, n, m, v, d, semilla=int(rng.integers(1 << 30)))


# ====================================================================== batería
NIVEL = {"bombo": 0, "bombo2": -1, "tarola": -1.5, "tarola2": -3, "palmas": -4, "aro": -8, "charles": -8.5, "charles_abierto": -9.5, "charles_pie": -13, "ride": -11.5,
         "campana_ride": -12, "platillo": -10.5, "platillo2": -11.5, "splash": -13, "china": -13, "tom1": -5, "tom2": -5, "tom3": -4.5, "pandereta": -14, "cencerro": -13,
         "cencerro_808": -13, "conga": -7.5, "conga_muda": -9, "conga_grave": -7, "bongo": -10, "bongo_grave": -9, "timbal": -8, "timbal_grave": -8, "cascara": -13,
         "claves": -13, "guiro": -11, "guiro_largo": -11, "guira": -11.5, "guira_larga": -11.5, "guacharaca": -10.5, "guacharaca_larga": -10.5, "maracas": -14, "cabasa": -13,
         "shaker": -13, "agogo": -15, "agogo_grave": -15, "triangulo": -18, "triangulo_mudo": -19, "silbato": -15, "cuica": -13, "surdo": -2, "surdo_mudo": -5,
         "tamborim": -11, "pandeiro": -11, "palma_flamenca": -8, "palma_sorda": -9, "cajon": -2.5, "cajon_agudo": -6, "tambora": -3.5, "tambora_palo": -10,
         "tambora_aguda": -7, "taiko": -1, "taiko_agudo": -6, "bombo_orq": -2, "platillos_orq": -10, "woodblock": -11, "woodblock_grave": -11, "temple": -10,
         "castanuelas": -12, "cascabeles": -13, "vibraslap": -13, "chasquido": -7, "boom": -2, "impacto": -2, "tamborazo": -0.5, "platillo_banda": -8,
         "tarola_banda": -2, "reves": -10}


class Bateria:
    def __init__(self, kit: str, sf, rng, humano: float):
        self.kit, self.sf, self.rng, self.h = I.KITS[kit], sf, rng, humano
        self.perc = sintes.Percusion(int(rng.integers(1 << 30)))
        self._c: dict = {}
        self._norma: dict = {}

    def _capa(self, capa, vel: int, var: int) -> np.ndarray:
        """Audio de una capa a esa velocidad (cuantizada) y variante."""
        k = (capa, vel, var)
        if k in self._c:
            return self._c[k]
        if capa[0] == "syn":
            x = self.perc.dar(capa[1])
            x = x if x.ndim == 2 else np.repeat(x[:, None], 2, 1)
            g = (vel / 100.0) ** 1.5
            y = x * g
            if vel < 80 and self.h > 0.1:        # suave = más oscuro
                y = 0.6 * y + 0.4 * np.concatenate([y[:1], (y[1:] + y[:-1]) / 2])
        else:
            if self.sf is None:
                return np.zeros((8, 2), F32)
            bk, pr, key = (128, capa[1], capa[2]) if capa[0] == "sf" else (capa[1], capa[2], capa[3])
            largo = 2.6 if key in (49, 51, 52, 55, 57, 59) else 1.4
            y = np.zeros((int(largo * SR), 2), F32)
            cents = (0, 9, -11, 5)[var % 4] * (0.3 + self.h)
            sf2.nota(self.sf, y, 0.0, bk, pr, key, vel, largo - 0.1, cents=cents, brillo=(0, -260, 180, -90)[var % 4] * self.h * 1.5, vfc=3000, abrir_pan=0.4)
            a = np.abs(y).max(1)
            fin = int(np.nonzero(a > 1e-4)[0].max()) + 1 if a.max() > 1e-4 else 8
            y = y[:fin]
        y = y.astype(F32)
        if capa not in self._norma:      # la primera vez siempre se pide a velocidad 100: de ahí sale el nivel
            self._norma[capa] = max(1e-4, float(np.abs(y).max()))
        y = y / self._norma[capa]
        self._c[k] = y
        return y

    def tocar(self, buf, env, eventos, golpe: bool = False):
        n = buf.shape[0]
        for q, (t, pieza, vel) in enumerate(eventos):
            capas = self.kit.get(pieza)
            if not capas:
                continue
            v = max(16, min(127, int(round(vel / 7.0) * 7)))
            var = 0 if golpe else int(self.rng.integers(4))
            i0 = int(round(t * SR))
            g0 = 10 ** (NIVEL.get(pieza, -8) / 20)
            p = I.pan_pieza(pieza)
            if self.h > 0.1 and not golpe:
                p += float(self.rng.normal(0, 0.03))
            gl, gr = math.cos((p + 1) * math.pi / 4) * 1.41421, math.sin((p + 1) * math.pi / 4) * 1.41421
            s = I.envio_pieza(pieza)
            for capa in capas:
                if capa not in self._norma:
                    self._capa(capa, 100, 0)
                x = self._capa(capa, v, var)
                g = g0 * 10 ** (capa[-1] / 20)
                m = min(x.shape[0], n - i0)
                if m <= 0 or i0 < 0:
                    continue
                w = x[:m] * np.array([gl * g, gr * g], F32)
                buf[i0:i0 + m] += w
                if s:
                    env[i0:i0 + m] += w * s


# ====================================================================== subidas
def subidas(arr, perc, sf, n: int) -> np.ndarray:
    x = np.zeros((n, 2), F32)
    s = perc.s

    def poner(t, y, g):
        y = np.asarray(y, F32)
        y = y if y.ndim == 2 else np.repeat(y[:, None], 2, 1)
        i = int(round(t * SR))
        if i < 0:
            y, i = y[-i:], 0
        m = min(y.shape[0], n - i)
        if m > 0:
            x[i:i + m] += y[:m] * g
    for t, d, fam in arr.subidas:
        d = max(0.2, d)
        if fam == "reves":
            poner(t - d, s.platillo_al_reves(d), 0.22)
            continue
        if fam in ("electro", "electro_suave", "chip"):
            poner(t - d, s.subida(d, 300, 7000 if fam != "electro_suave" else 5000, fam != "chip"), 0.42 if fam == "electro" else 0.26)
            poner(t - min(d, 0.9), s.platillo_al_reves(min(d, 0.9)), 0.26)
        elif fam == "orquesta":
            dd = min(d, 2.2)
            poner(t - min(dd, 1.4), s.platillo_al_reves(min(dd, 1.4)), 0.36)
            if sf is not None:
                ac = _ac(arr, t - 0.05)
                nb = int((dd + 0.2) * SR / 32)
                e = np.linspace(0.05, 1.0, nb) ** 1.8
                r = 60 + (ac["raiz"] % 12)
                y = np.zeros((int((dd + 0.15) * SR), 2), F32)
                for m in (r, r + 7, r + 12, r + 24):
                    if m <= 95:
                        sf2.nota(sf, y, 0.0, 20, 44, m, 100, dd, expr=e, ahogo=0.05)
                tt = 0.0
                while tt < dd - 0.03:
                    sf2.nota(sf, y, tt, 0, 47, 38 + (ac["raiz"] - 2) % 12, 30 + 80 * (tt / dd) ** 1.3, 0.3, gan=0.8, ahogo=0.2)
                    tt += 0.068
                y[-int(0.15 * SR):] *= np.linspace(1, 0, int(0.15 * SR))[:, None].astype(F32)
                poner(t - dd, y[: int(dd * SR)], 0.36)
            poner(t - dd, s.subida(dd, 200, 3500, False), 0.16)
        elif fam == "comedia":
            poner(t - min(d, 0.5), s.platillo_al_reves(min(d, 0.5)), 0.14)
        else:
            dd = min(d, 1.3)
            poner(t - dd, s.platillo_al_reves(dd), 0.3 if fam == "reves_redoble" else 0.18)
            if fam == "reves_redoble":
                poner(t - dd, s.subida(dd, 400, 4500, False), 0.12)
    for t in [p for p in arr.pl.principales]:
        if arr.p["tipo_golpe"] in ("electro", "urbano", "pelea", "ochentas", "epico"):
            poner(t, s.caida(0.9), 0.2)
    return x


def _ac(arr, t):
    from .compositor import acorde_en
    return acorde_en(arr.pl, arr.pl.mapa.beat(t))


# ====================================================================== la mezcla completa
PAPEL_DB = {"bajo": -19.0, "acordes": -23.5, "arpegio": -24.0, "colchon": -25.5, "contra": -22.0, "melodia": -19.5, "riff": -20.0, "adorno": -24.0}
PERFIL_DB = {   # bateria, bajo, armonía, melodía
    "pop": (2.5, 0, -0.5, 0), "tropical": (2.5, 1, -0.5, 0.5), "regional": (1.5, 0.5, 0.5, 1), "urbano": (3, 2.5, -1, -0.5), "electro": (3, 1.5, -0.5, -0.5),
    "rock": (4, 0, 0, 0), "jazz": (0, 1, 0, 1), "acustico": (0, 0.5, 1, 1), "orquesta": (-2, 0, 1, 1), "epico": (3.5, 0, -0.5, 0), "piano": (-4, -1, 2, 2),
    "ambient": (-5, -1, 2, 0), "lofi": (1.5, 1, 0.5, -1), "chip": (1, 0, 0, 1), "comedia": (0.5, 2, 2, 0.5), "dub": (2, 3, -0.5, 0)}
# cuánto se aprieta el groove (compresión + saturación): lo denso de un anuncio contra el aire de un piano
PEGA = {"piano": 1.25, "ambient": 1.2, "lofi": 1.6, "acustico": 1.9, "jazz": 2.0, "orquesta": 2.0, "comedia": 2.1, "dub": 2.1, "regional": 2.3}      # golpes contra groove
APRIETE = {"pop": 1.9, "urbano": 2.1, "electro": 2.2, "rock": 2.1, "epico": 1.9, "tropical": 1.8, "regional": 1.6, "dub": 1.7, "chip": 1.6, "lofi": 1.9, "jazz": 1.25,
           "acustico": 1.4, "orquesta": 1.2, "piano": 1.0, "ambient": 1.0, "comedia": 1.3}
PAN_PISTA = (0.0, -0.28, 0.3, -0.45, 0.42, -0.2, 0.22)


def precargar(arr, sf) -> None:
    """Decodifica en paralelo todas las muestras que se van a usar."""
    if sf is None:
        return
    ids = set()

    def de(inst, evs):
        f = I.ficha(inst)
        for bk, pr, _, _, oc in f["capas"]:
            for key, v in {(int(round(m + oc)), int(max(1, min(127, round(vel))))) for _, _, m, vel, _ in evs}:
                if 0 <= key <= 127:
                    ids.update(z["s"] for z in sf.voces(bk, pr, key, v))
    for pid, evs in arr.notas.items():
        de(instrumento_de(arr, pid), evs)
    for (inst, _, _, _), evs in arr.gnotas.items():
        de(inst, evs)
    kit = I.KITS[arr.p["kit"]]
    for pieza in {x[1] for x in arr.bat} | {x[1] for x in arr.gbat}:
        for c in kit.get(pieza, ()):
            if c[0] == "sf":
                ids.update(z["s"] for z in sf.voces(128, c[1], c[2], 100))
            elif c[0] == "sfm":
                ids.update(z["s"] for z in sf.voces(c[1], c[2], c[3], 100))
    sf.precargar(sorted(ids))


def instrumento_de(arr, pid: str) -> str:
    for ps in arr.p["pistas"]:
        if ps["id"] == pid:
            return ps["instrumento"]
    return arr.meta[pid]["instrumento"]


def _amp(y, amp: float):
    """Amplificador: saturación asimétrica + gabinete (se filtra después en la EQ)."""
    pk = float(np.percentile(np.abs(y), 99.5)) + 1e-6
    z = y / pk * amp * 1.4
    return (np.tanh(z + 0.12) - math.tanh(0.12)).astype(F32)


def mezclar(arr, semilla: int, *, objetivo_lufs=-14.5, pico_dbfs=-1.6, final="corto", partes: dict | None = None, rapida: bool = False) -> tuple:
    """(audio (n,2) float32, medidas). Con `partes` (dict) deja groove/impactos/subidas ya ecualizados."""
    pl, p = arr.pl, arr.p
    n = int(round(pl.dur * SR))
    sf = sf2.abrir(sonidos.ruta_banco()) if sonidos.disponible() else None
    rng = np.random.default_rng([semilla, 11])
    precargar(arr, sf)
    L = dsp.largo_rapido(n + SR // 2)
    fr = np.fft.rfftfreq(L, 1 / SR)
    d_bat, d_baj, d_arm, d_mel = PERFIL_DB[p["perfil"]]
    _, _, _, _, hum_sala = _SALAS[p["espacio"]]
    envio = np.zeros((n, 2), F32)
    ret = np.zeros((n, 2), F32)
    bus_mus = np.zeros((n, 2), F32)
    bus_baj = np.zeros((n, 2), F32)
    bus_bat = np.zeros((n, 2), F32)
    imp = np.zeros((n, 2), F32)
    n_arm = sum(1 for ps in p["pistas"] if ps["papel"] in ("acordes", "arpegio", "colchon") and ps["id"] in arr.notas)
    ganancias: dict = {}
    medidas: dict = {"pistas": {}}

    def cadena(y, f, papel):
        """Amplificador, EQ, saturación y coro de una pista."""
        if f["amp"]:
            y = _amp(y, f["amp"])
        hp, lp, eq = f["hp"], f["lp"], list(f["eq"])
        if f["amp"]:
            lp = min(lp or 4300, 4300)
            eq += [(1500, 1.5, 0.9), (3200, -2.5, 1.0), (420, -1.5, 1.0), (120, 2.0, 1.2)]
        if papel in ("acordes", "arpegio", "colchon", "contra"):
            hp = max(hp, 120 if papel != "colchon" else 140)
            eq += [(280, -1.5, 1.0)]
        y = ecualizar(y, hp, lp, eq)
        if f["drive"]:
            pk = float(np.percentile(np.abs(y), 99.7)) + 1e-6
            g = 1.0 + f["drive"]
            y = np.tanh(y / pk * g).astype(F32)
        if f["coro"]:      # coro suave: copias retrasadas que se mueven
            t = np.arange(n)
            m = y.mean(1)
            for c, fase in ((0, 0.0), (1, 2.1)):
                dly = (0.011 + 0.0028 * np.sin(2 * np.pi * 0.7 * t / SR + fase)) * SR
                ix = np.maximum(0, t - dly)
                i = ix.astype(np.int32)
                fra = (ix - i).astype(F32)
                y[:, c] += f["coro"] * (m[i] * (1 - fra) + m[np.minimum(i + 1, n - 1)] * fra)
        return y

    k_pan = 0
    pistas = [ps["id"] for ps in p["pistas"] if ps["id"] in arr.notas] + [k for k in arr.notas if k in arr.meta and "instrumento" in arr.meta[k]]
    fichas = [next((x for x in p["pistas"] if x["id"] == pid), None) or {**arr.meta[pid], "id": pid} for pid in pistas]

    def hacer(q):
        """Una pista completa (en su hilo): tocar, cadena y nivel por sonoridad medida."""
        ps, pid = fichas[q], pistas[q]
        f = I.ficha(ps["instrumento"])
        buf = np.zeros((n, 2), F32)
        tocar_pista(buf, arr.notas[pid], f, np.random.default_rng([semilla, 100 + q]), sf, pl.bpm)
        y = cadena(buf, f, ps["papel"])
        S = medidor.sonoridad_activa(y)
        obj = PAPEL_DB[ps["papel"]] + float(ps.get("vol", 0.0))
        if ps["papel"] == "bajo":
            obj += d_baj
        elif ps["papel"] in ("melodia", "riff", "contra", "adorno"):
            obj += d_mel
        else:
            obj += d_arm - 1.3 * max(0, n_arm - 2)
        g = 10 ** ((obj - S) / 20) if S > -110 else 0.0
        return f, (y * g).astype(F32), g, S

    with ThreadPoolExecutor(HILOS) as ex:
        hechas = list(ex.map(hacer, range(len(pistas))))
    for ps, pid, (f, y, g, S) in zip(fichas, pistas, hechas):
        ganancias[(ps["instrumento"], ps["papel"])] = g
        pan = ps.get("pan")
        if pan is None:
            if ps["papel"] in ("bajo", "melodia", "colchon"):
                pan = 0.0
            else:
                k_pan += 1
                pan = PAN_PISTA[k_pan % len(PAN_PISTA)]
        if pan and not f["doble"]:
            y = y * np.array([min(1.0, 1 - pan * 0.9), min(1.0, 1 + pan * 0.9)], F32)
        medidas["pistas"][pid] = round(S, 1)
        if ps["papel"] == "bajo":
            bus_baj += y
        else:
            bus_mus += y
        if f["sala"]:
            envio += y * (f["sala"] * (1.15 if ps["papel"] in ("melodia", "colchon") else 1.0))
        rt = f["retardo"] + (0.1 if ps["papel"] == "melodia" and f["familia"] in ("lead", "electrica") else 0)
        if rt:
            ret += y * rt
    del hechas
    # batería
    bat = Bateria(p["kit"], sf, rng, p["humano"])
    env_b = np.zeros((n, 2), F32)
    bat.tocar(bus_bat, env_b, arr.bat)
    if np.any(bus_bat):
        bus_bat = ecualizar(bus_bat, 34, 0, [(330, -2.0, 1.0), (4200, 1.0, 0.8)])
        S = medidor.sonoridad_activa(bus_bat)
        gb = 10 ** ((-17.5 + d_bat - S) / 20)
        if arr.p["perfil"] in ("piano", "ambient", "orquesta"):      # percusión escasa: no se infla
            gb = min(gb, 1.2)
        gb = min(gb, 4.0)
        bus_bat *= gb
        env_b *= gb
        # compresión en paralelo: cuerpo sin matar el golpe
        pc = comprimir(bus_bat, -30, 6, 0.004, 0.09) * 1.0
        bus_bat = bus_bat * 0.82 + pc * 0.75
        if p["espacio"] != "seco":      # el cuarto donde está la batería (lo que le falta a una caja de ritmos de los 90)
            ic = respuesta("cuarto")
            Lb = dsp.largo_rapido(n + ic.shape[0])
            cu = _irfft(_rfft(bus_bat, Lb) * _rfft(ic, Lb), Lb)[:n]
            bus_bat = bus_bat + cu * (0.16 if p["perfil"] in ("urbano", "electro", "lofi") else 0.26)
    else:
        gb = 0.45
    # impactos: los mismos instrumentos, exactos
    claves = list(arr.gnotas)

    def hacer_g(q):
        inst, vol, pan, papel = claves[q]
        f = I.ficha(inst)
        buf = np.zeros((n, 2), F32)
        tocar_pista(buf, arr.gnotas[claves[q]], f, np.random.default_rng([semilla, 500 + q]), sf, pl.bpm)
        y = cadena(buf, f, papel)
        g = ganancias.get((inst, papel))
        if g is None:
            S = medidor.sonoridad_activa(y)
            g = 10 ** ((PAPEL_DB[papel] - 1 + vol - S) / 20) if S > -110 else 0.0
        y = (y * g * 0.82).astype(F32)
        if pan and not f["doble"]:
            y = y * np.array([min(1.0, 1 - pan), min(1.0, 1 + pan)], F32)
        return f, y

    with ThreadPoolExecutor(HILOS) as ex:
        for f, y in ex.map(hacer_g, range(len(claves))):
            imp += y
            envio += y * f["sala"] * 1.2
    imp_b, env_i = np.zeros((n, 2), F32), np.zeros((n, 2), F32)
    bat.tocar(imp_b, env_i, arr.gbat, golpe=True)
    cr = bat.perc.dar("crujido")
    suave = p["tipo_golpe"] in ("suave", "suave_electro", "tango", "mariachi", "comedia", "jazz")
    for t in pl.golpes_t + [arr.seg(x) for x in arr._remate]:
        i = int(round(t * SR))
        m = min(cr.shape[0], n - i)
        if m > 0:
            imp_b[i:i + m] += cr[:m] * (0.2 if suave else 0.24)
    imp += imp_b * gb * 0.95
    envio += env_b * hum_sala + env_i * gb * 1.1
    sub = subidas(arr, bat.perc, sf, n) * (0.55 * max(0.35, gb))
    if p["vinilo"]:
        bus_mus += (bat.perc.vinilo(n) * 0.5).astype(F32)
    # retardo a tempo (ping-pong de corchea con puntillo) y sala
    if np.any(ret):
        ret = ecualizar(ret, 350, 3800)
        d8 = int(60 / pl.bpm * (0.75 if pl.bpm < 150 else 1.5) * SR)
        eco = np.zeros((n, 2), F32)
        g = 1.0
        for k in range(1, 5):
            if d8 * k >= n:
                break
            s_ = ret[: n - d8 * k] * g
            eco[d8 * k:] += s_[:, ::-1] if k % 2 else s_
            g *= 0.46
        bus_mus += eco
        envio += eco * 0.25
    envio = ecualizar(envio, 240, 0, [(400, -2.5, 0.8)])      # la sala no lleva lodo
    ir = respuesta(p["espacio"])
    Lc = dsp.largo_rapido(n + ir.shape[0])
    wet = _irfft(_rfft(envio, Lc) * _rfft(ir, Lc), Lc)[:n] * float(hum_sala * p["reverb"] * 0.95)
    # bombeo y espacio para el bombo
    bomba = _bombeo(arr, max(p["bombeo"], 0.0))
    bus_mus = (bus_mus + wet) * bomba[:, None]
    bus_baj = bus_baj * (_bombeo(arr, max(p["bombeo"], 0.28 if arr.bombos else 0.0), 0.11)[:, None])
    if p["filtro_build"] and HAY_NUMBA and dsp.numba_activo():
        _abrir_filtro(arr, bus_mus)
    if pl.voz:
        bus_mus = _hueco_voz(bus_mus, pl.voz, fr, L)
    # el bajo se acerca al peso de graves del género antes de ecualizar todo
    d = np.array(PERFILES[p["perfil"]], float) - medir_bandas(bus_bat + bus_mus + bus_baj)
    d -= d[2:8].mean()
    bomba_bat = _bombeo(arr, 0.22, 0.09)      # la música se quita un instante cuando pegan bombo y tarola
    bus_mus *= bomba_bat[:, None]
    if np.any(bus_baj):
        gl = float(np.clip(0.55 * (0.35 * d[0] + 0.65 * d[1]), -3.5, 5.0))
        bus_baj *= 10 ** (gl / 20)
        medidas["bajo_db"] = round(gl, 1)
    arco = _arco(arr, n)[:, None]
    groove = (bus_mus + bus_baj) * arco
    bus_bat = bus_bat * np.sqrt(arco)
    hp_ = _hueco_previo(arr, n)[:, None] * _silencio_corte(arr, n)[:, None]
    groove *= hp_
    bus_bat *= hp_
    med = float(np.percentile(np.sqrt(dsp.suavizar(((groove + bus_bat).astype(float) ** 2).mean(1), 10).clip(1e-12)), 85)) + 1e-9
    ref = 0.16 / med
    ap = APRIETE.get(p["perfil"], 1.5)
    groove = comprimir(groove * ref, -15.5 - 2.5 * (ap - 1), 1.6 + 0.7 * (ap - 1), 0.02, 0.16) * (1 + 0.15 * (ap - 1))
    imp, sub = imp * ref, sub * ref
    # música y bajo se saturan aparte; la batería va encima, con su propio tope, para que el golpe no se pierda en la pared
    groove = np.tanh(groove * ap) / ap
    bus_bat = bus_bat * ref
    tb = 1.15 * float(np.percentile(np.abs(bus_bat).max(1), 99.7)) + 1e-6
    groove = (groove + np.tanh(bus_bat / tb) * tb).astype(F32)
    # los impactos pegan encima del groove, pero sin aplastarlo: pico ≈ 2 veces el del groove, con saturación suave
    pg = float(np.percentile(np.abs(groove).max(1), 99.9)) + 1e-6
    pi_ = float(np.abs(imp).max()) + 1e-6
    k_imp = PEGA.get(p["perfil"], 2.5)
    imp = imp * min(1.25, max(0.12, k_imp * pg / pi_))
    techo_i = 0.8 * k_imp * pg
    imp = (np.tanh(imp / techo_i) * techo_i).astype(F32)
    # la subida nunca llega más fuerte que su golpe
    ps_ = float(np.abs(sub).max()) + 1e-9
    sub = (sub * min(1.0, (0.2 if suave else 0.3) * float(np.abs(imp).max()) / ps_)).astype(F32)
    total = groove + imp + sub
    # balance del género
    H, dif = _igualar(total, p["perfil"], fr, L)
    Hm = curva_eq(fr, 30, 0) * H
    if partes is not None:
        for nom, x in (("groove", groove), ("impactos", imp), ("subidas", sub)):
            partes[nom] = _mono_grave(_irfft(_rfft(x, L) * Hm[:, None], L)[:n], fr, L)
        total = partes["groove"] + partes["impactos"] + partes["subidas"]
    else:
        total = _mono_grave(_irfft(_rfft(total, L) * Hm[:, None], L)[:n], fr, L)
    medidas["balance_corregido_db"] = [round(float(x), 1) for x in dif]
    ganancia, red = 1.0, 0.0
    if objetivo_lufs is not None:
        for _ in range(1 if rapida else 2):
            Lu = medidor.lufs(total)
            if not math.isfinite(Lu):
                break
            g = 10 ** ((objetivo_lufs - Lu) / 20)
            ganancia *= g
            total, r = medidor.limitar(total * g, pico_dbfs, pico_dbfs + 0.2)
            red = max(red, r)
            if abs(objetivo_lufs - Lu) < 0.3:
                break
    if red > 7.5:
        medidas["aviso"] = f"el limitador redujo {red:.1f} dB en el pico más alto"
    total = _cierre(total, final, pl.final_t, 60 / pl.bpm)
    medidas.update(reduccion=red, ganancia=ganancia, banco=sf is not None)
    return total, medidas


def _mono_grave(x, fr, L):
    """Debajo de 120 Hz todo al centro."""
    n = x.shape[0]
    lado = (x[:, 0] - x[:, 1]) * 0.5
    S = _fft.rfft(lado.astype(F32), L, **_KW) * (1.0 / (1.0 + (120.0 / np.maximum(fr, 1e-3)) ** 6)).astype(F32)
    lado = _fft.irfft(S, L, **_KW)[:n]
    m = (x[:, 0] + x[:, 1]) * 0.5
    return np.stack([m + lado, m - lado], 1).astype(F32)


def _igualar(x, perfil, fr, L):
    """EQ suave hacia el balance del género (a ±4.5 dB): H(f) y la diferencia medida por banda."""
    m = medir_bandas(x)
    obj = np.array(PERFILES[perfil], float)
    d = obj - m
    d -= d[1:8].mean()
    g = np.clip(d * 0.65, -5.0, 4.5)
    g[0] = np.clip(g[0], -5, 3.5)
    g[-1] = np.clip(g[-1], -5, 3.0)
    return en_frecuencias(10 ** (np.interp(np.log2(_REJ), np.log2(np.array(_CENTROS)), g) / 20), fr), d


_BORDES = (32, 64, 128, 250, 500, 1000, 2000, 4000, 8000, 14000, 20000)
_CENTROS = tuple(math.sqrt(a * b) for a, b in zip(_BORDES, _BORDES[1:]))


def medir_bandas(x) -> np.ndarray:
    """Nivel medio (dB) por banda de octava, relativo a 500-1000 Hz."""
    m = np.asarray(x, F32).mean(1) if x.ndim == 2 else x
    n = m.shape[0]
    L = dsp.largo_rapido(n)
    P = np.abs(_fft.rfft(m, L, **_KW)) ** 2
    f = np.fft.rfftfreq(L, 1 / SR)
    e = [float(P[(f >= a) & (f < b)].sum()) + 1e-12 for a, b in zip(_BORDES, _BORDES[1:])]
    d = 10 * np.log10(np.array(e))
    return d - d[4]


def _bombeo(arr, prof: float, caida: float | None = None) -> np.ndarray:
    n = int(round(arr.pl.dur * SR))
    if prof <= 0 or not (arr.bombos or arr.tarolas):
        return np.ones(n, F32)
    spb = 60 / arr.pl.bpm
    LL = dsp.muestras(spb * 0.9)
    t = dsp.tiempo(LL)
    forma = ((1 - np.exp(-t / 0.003)) * np.exp(-t / (caida or spb * 0.3))).astype(F32)
    env = np.zeros(n, F32)
    for tb, v in arr.bombos + (arr.tarolas if caida == 0.09 else []):
        i = int(round(tb * SR))
        m = min(LL, n - i)
        if m > 0 and i >= 0:
            np.maximum(env[i:i + m], forma[:m] * min(1.0, v), out=env[i:i + m])
    return 1 - prof * env


def _arco(arr, n) -> np.ndarray:
    """Nivel según la energía de cada sección (hasta −5 dB en lo suave) con cambios de 60 ms; los build crecen."""
    g = np.ones(n, F32)
    paso = 480
    b = np.array([arr.energia(arr.pl.mapa.beat(i * paso / SR)) for i in range(n // paso + 2)])
    db = np.clip((b - 1.0) * 8.5, -6.0, 0.0)
    db = np.convolve(np.pad(db, 3, "edge"), np.ones(7) / 7, "same")[3:-3]
    g[:] = 10 ** (np.interp(np.arange(n), np.arange(len(db)) * paso, db) / 20)
    return g


def _hueco_previo(arr, n) -> np.ndarray:
    g = np.ones(n, F32)
    for t in arr.pl.golpes_t:
        if t < 0.06:
            continue
        pr = any(abs(t - p) < 1e-6 for p in arr.pl.principales)
        d, prof = (0.09, -14.0) if pr else (0.045, -5.0)
        i1 = int(round(t * SR))
        i0 = max(0, i1 - int(d * SR))
        if i1 > i0:
            k = np.linspace(0, 1, i1 - i0) ** 1.5
            np.minimum(g[i0:i1], (10 ** (prof * k / 20)).astype(F32), out=g[i0:i1])
    return g


def _silencio_corte(arr, n):
    """En los silencios antes del golpe se ahogan también las colas (solo queda un hilo de sala)."""
    g = np.ones(n, F32)
    for a, b, total in arr.silencios:
        t0, t1 = arr.seg(a), arr.seg(b)
        if any(abs(t1 - f) < 1e-3 for f in ([arr.pl.final_t] if arr.pl.final_t else [])) and arr._remate:
            continue
        i0, i1 = int(t0 * SR), min(n, int(round(t1 * SR)))
        if i1 - i0 < 64:
            continue
        r = min(int(0.05 * SR), (i1 - i0) // 2)
        k = np.full(i1 - i0, 0.10 if total else 0.3, F32)
        k[:r] = np.linspace(1, k[-1], r)
        np.minimum(g[i0:i1], k, out=g[i0:i1])
    return g


def _abrir_filtro(arr, x):
    """En las subidas de los géneros electrónicos, el filtro de la música se abre hasta el golpe."""
    nb = x.shape[0] // 32 + 2
    fc = np.full(nb, 20000.0)
    hay = False
    for s in arr.pl.secs:
        if s["tipo"] == "build":
            a, b = int(s["t0"] * SR / 32), int(s["t1"] * SR / 32)
            if b - a > 100:
                k = np.linspace(0, 1, b - a)
                fc[a:b] = 1500 * (18000 / 1500) ** (k ** 1.1)
                hay = True
        elif s["tipo"] == "intro" and s["t1"] - s["t0"] > 1.0:
            a, b = int(s["t0"] * SR / 32), int(s["t1"] * SR / 32)
            fc[a:b] = np.linspace(2600, 9000, b - a)
            hay = True
    if hay:
        y = np.ascontiguousarray(x, np.float64)
        _lp_movil(y, np.minimum(fc, 20000.0))
        x[:] = y


def _hueco_voz(x, voz, fr, L):
    """Donde habla la voz: la música baja 1.3 dB y abre un hueco de 1 a 4 kHz."""
    n = x.shape[0]
    k = np.zeros(n, F32)
    for a, b in voz:
        i0, i1 = max(0, int((a - 0.08) * SR)), min(n, int((b + 0.15) * SR))
        if i1 > i0:
            k[i0:i1] = 1
    r = int(0.12 * SR)
    k = np.convolve(np.pad(k, r, "edge"), np.ones(r, F32) / r, "same")[r:-r]
    y = ecualizar(x.copy(), 0, 0, [(2000, -4.0, 0.7)]) * 0.86
    return (x * (1 - k)[:, None] + y * k[:, None]).astype(F32)


def _cierre(x, modo, final_t, spb):
    n = x.shape[0]
    t = dsp.tiempo(n)
    if modo == "seco" and final_t is not None:
        x = x * np.clip((final_t + 0.18 - t) / 0.03, 0, 1)[:, None]
    elif modo == "fundido":
        x = x * (np.clip((t[-1] - t) / max(2 * spb, 1.2), 0, 1) ** 1.6)[:, None]
    elif final_t is not None and t[-1] - final_t > 0.5:      # caída natural: la cola se va apagando hasta el silencio
        r = t[-1] - final_t
        k = np.clip((t - final_t - 0.3 * r) / (0.7 * r), 0, 1)
        x = x * (10 ** (-34 * k ** 1.4 / 20))[:, None].astype(F32)
    f = min(0.3, n / SR / 4)
    return x * (np.clip((t[-1] - t) / f, 0, 1) ** 1.6)[:, None]
