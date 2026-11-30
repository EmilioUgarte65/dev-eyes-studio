# -*- coding: utf-8 -*-
"""Lector y reproductor propio de SoundFont 2/3 (numpy + numba; sin numba hay respaldo en numpy).

Por qué propio: las alternativas (fluidsynth, tinysoundfont, sf2utils) son otra dependencia nativa y no dejan controlar cada nota
(curva de afinación, expresión, brillo, arranque de la muestra), que es lo que quita el sonido a «MIDI barato». Lee bancos, presets,
zonas, envolventes de volumen y modulación, LFO, filtro, bucles, ajuste por teclado y moduladores de velocidad.
Las muestras SF3 (Ogg Vorbis) se decodifican solo cuando se usan (soundfile; si falta, ffmpeg).
"""
from __future__ import annotations

import io
import math
import struct
import subprocess
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from videostudio.musica_original import dsp
from videostudio.musica_original.dsp import SR

try:
    from numba import njit
    HAY_NUMBA = True
except Exception:  # pragma: no cover
    HAY_NUMBA = False

    def njit(*a, **k):
        return a[0] if (a and callable(a[0])) else (lambda f: f)

BLOQUE = 32
_DEF = {8: 13500, 21: -12000, 23: -12000, 25: -12000, 26: -12000, 27: -12000, 28: -12000, 30: -12000, 33: -12000, 34: -12000,
        35: -12000, 36: -12000, 38: -12000, 56: 100, 46: -1, 47: -1, 58: -1}
_SOLO_INST = {0, 1, 2, 3, 4, 12, 45, 46, 47, 50, 54, 57, 58}


def _tc(v: float) -> float:
    return 2.0 ** (max(-16000.0, min(8000.0, v)) / 1200.0)


def _concavo_neg(v: float) -> float:
    return 1.0 if v <= 0.5 else min(1.0, -(5.0 / 12.0) * math.log10(v / 127.0))


def _curva_mod(src: int, vel: float, key: float):
    """Valor 0..1 (o -1..1) de un modulador cuya fuente es velocidad (2) o nota (3). None si es otra fuente."""
    if src & 0x80:
        return None
    n = src & 0x7F
    if n not in (2, 3):
        return None
    x = min(127.0, max(0.0, vel if n == 2 else key))
    neg, bip, tipo = (src >> 8) & 1, (src >> 9) & 1, (src >> 10) & 0x3F
    if tipo == 0:
        y = x / 128.0
        y = 1.0 - y if neg else y
    elif tipo == 1:
        y = _concavo_neg(x) if neg else _concavo_neg(127.0 - x)
    elif tipo == 2:
        y = 1.0 - (_concavo_neg(127.0 - x) if neg else _concavo_neg(x))
    else:
        y = float(x >= 64)
        y = 1.0 - y if neg else y
    return 2 * y - 1 if bip else y


class SoundFont:
    def __init__(self, ruta: str):
        self.ruta = ruta
        with open(ruta, "rb") as fh:
            self.d = fh.read()
        d = self.d
        if d[:4] != b"RIFF" or d[8:12] != b"sfbk":
            raise ValueError("no es un SoundFont")
        L: dict = {}

        def trozos(o, e):
            while o + 8 <= e:
                n = struct.unpack_from("<I", d, o + 4)[0]
                yield d[o:o + 4], o + 8, n
                o += 8 + n + (n & 1)
        for i, o, n in trozos(12, len(d)):
            if i == b"LIST":
                for j, p, m in trozos(o + 4, o + n):
                    L[j] = (p, m)
        self._smpl = L[b"smpl"][0]

        def tab(k, dt):
            p, m = L[k]
            dt = np.dtype(dt)
            return np.frombuffer(d, dt, m // dt.itemsize, p)
        gen = [("g", "<u2"), ("v", "<i2")]
        mod = [("src", "<u2"), ("dst", "<u2"), ("am", "<i2"), ("as", "<u2"), ("tr", "<u2")]
        bolsa = [("g", "<u2"), ("m", "<u2")]
        self.phdr = tab(b"phdr", [("nom", "S20"), ("pr", "<u2"), ("bk", "<u2"), ("bag", "<u2"), ("l", "<u4"), ("g", "<u4"), ("m", "<u4")])
        self.pbag, self.ibag = tab(b"pbag", bolsa), tab(b"ibag", bolsa)
        self.pgen, self.igen = tab(b"pgen", gen), tab(b"igen", gen)
        self.pmod, self.imod = tab(b"pmod", mod), tab(b"imod", mod)
        self.inst = tab(b"inst", [("nom", "S20"), ("bag", "<u2")])
        self.shdr = tab(b"shdr", [("nom", "S20"), ("a", "<u4"), ("b", "<u4"), ("la", "<u4"), ("lb", "<u4"), ("sr", "<u4"),
                                  ("key", "u1"), ("cor", "i1"), ("lk", "<u2"), ("tp", "<u2")])
        self.presets = {(int(p["bk"]), int(p["pr"])): i for i, p in enumerate(self.phdr[:-1])}
        self._zonas: dict = {}
        self._mue: dict = {}
        self._voces: dict = {}

    # ------------------------------------------------------------ zonas
    @staticmethod
    def _gens(tab, a, b) -> dict:
        out = {}
        for r in tab[a:b]:
            g, v = int(r["g"]), int(r["v"])
            out[g] = (v & 0xFF, (v >> 8) & 0xFF) if g in (43, 44) else v
        return out

    @staticmethod
    def _mods(tab, a, b) -> dict:
        return {(int(r["src"]), int(r["dst"]), int(r["as"])): int(r["am"]) for r in tab[a:b]}

    def _bolsas(self, bag, gen, mod, a, b, terminal):
        """[(gens, mods)] de una lista de zonas con la global ya aplicada."""
        gg, gm, out = {}, {}, []
        for k in range(a, b):
            g = self._gens(gen, int(bag[k]["g"]), int(bag[k + 1]["g"]))
            m = self._mods(mod, int(bag[k]["m"]), int(bag[k + 1]["m"]))
            if terminal not in g:
                if k == a:
                    gg, gm = g, m
                continue
            out.append(({**gg, **g}, {**gm, **m}))
        return out

    def zonas(self, banco: int, prog: int) -> list:
        """[(klo, khi, vlo, vhi, gens, gens_preset_att, mods)] del preset."""
        k = (banco, prog)
        if k in self._zonas:
            return self._zonas[k]
        i = self.presets.get(k)
        if i is None:
            i = self.presets.get((0, prog) if banco != 128 else (128, 0), self.presets.get((0, 0), 0))
        out = []
        for pg, pm in self._bolsas(self.pbag, self.pgen, self.pmod, int(self.phdr[i]["bag"]), int(self.phdr[i + 1]["bag"]), 41):
            j = pg[41]
            for ig, im in self._bolsas(self.ibag, self.igen, self.imod, int(self.inst[j]["bag"]), int(self.inst[j + 1]["bag"]), 53):
                ka, kb = pg.get(43, (0, 127)), ig.get(43, (0, 127))
                va, vb = pg.get(44, (0, 127)), ig.get(44, (0, 127))
                klo, khi, vlo, vhi = max(ka[0], kb[0]), min(ka[1], kb[1]), max(va[0], vb[0]), min(va[1], vb[1])
                if klo > khi or vlo > vhi:
                    continue
                g = {**_DEF, **ig}
                for kk, v in pg.items():
                    if kk not in (41, 43, 44) and kk not in _SOLO_INST:
                        g[kk] = g.get(kk, 0) + v
                out.append((klo, khi, vlo, vhi, g, (im, pm)))
        self._zonas[k] = out
        return out

    # ------------------------------------------------------------ muestras
    def _decodificar(self, i: int) -> np.ndarray:
        s = self.shdr[i]
        a, b = int(s["a"]), int(s["b"])
        if int(s["tp"]) & 0x10:
            crudo = self.d[self._smpl + a:self._smpl + b]
            try:
                import soundfile
                x, _ = soundfile.read(io.BytesIO(crudo), dtype="float32")
            except Exception:
                exe = dsp.ffmpeg()
                if not exe:
                    raise
                p = subprocess.run([exe, "-v", "error", "-i", "pipe:0", "-f", "f32le", "-ac", "1", "pipe:1"], input=crudo,
                                   capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                x = np.frombuffer(p.stdout, "<f4")
            return np.ascontiguousarray(x if x.ndim == 1 else x[:, 0], np.float32)
        return np.frombuffer(self.d, "<i2", b - a, self._smpl + 2 * a).astype(np.float32) / 32768.0

    def muestra(self, i: int) -> np.ndarray:
        x = self._mue.get(i)
        if x is None:
            x = self._mue[i] = self._decodificar(i)
        return x

    def precargar(self, ids) -> None:
        falta = [i for i in dict.fromkeys(ids) if i not in self._mue]
        if len(falta) < 3:
            for i in falta:
                self.muestra(i)
            return
        with ThreadPoolExecutor(6) as ex:
            for i, x in zip(falta, ex.map(self._decodificar, falta)):
                self._mue[i] = x

    # ------------------------------------------------------------ voces
    def voces(self, banco: int, prog: int, key: int, vel: int) -> list:
        """Voces (parámetros listos para tocar) de una nota. Se guardan: la misma nota se calcula una vez."""
        c = (banco, prog, key, vel)
        v = self._voces.get(c)
        if v is not None:
            return v
        zs = self.zonas(banco, prog)
        out = [self._voz(z, key, vel) for z in zs if z[0] <= key <= z[1] and z[2] <= vel <= z[3]]
        if not out and zs and banco != 128:      # fuera de rango: la zona más cercana
            z = min(zs, key=lambda z: max(z[0] - key, key - z[1], 0) * 4 + max(z[2] - vel, vel - z[3], 0))
            out = [self._voz(z, key, vel)]
        self._voces[c] = out
        return out

    def _voz(self, z, key: int, vel: int) -> dict:
        g = dict(z[4])
        im, pm = z[5]
        mods = {(0x0502, 48, 0): 960}
        mods.update(im)
        for k, a in pm.items():
            mods[k] = mods.get(k, 0) + a
        att = max(0.0, g.get(48, 0)) * 0.4       # como todos los reproductores: el generador va a 0.4 (convención EMU)
        for (src, dst, amt), a in mods.items():
            if amt:
                continue
            y = _curva_mod(src, vel, key)
            if y is None:
                continue
            if dst == 48:
                att += y * a
            else:
                g[dst] = g.get(dst, 0) + y * a
        sid = int(g[53])
        s = self.shdr[sid]
        raiz = g[58] if 0 <= g[58] <= 127 else int(s["key"])
        if raiz > 127:
            raiz = 60
        cents = (key - raiz) * g[56] + g.get(51, 0) * 100 + g.get(52, 0) + int(s["cor"])
        kd = 60 - key
        la, lb = int(s["la"]), int(s["lb"])
        if not int(s["tp"]) & 0x10:
            la, lb = la - int(s["a"]), lb - int(s["a"])
        return {"s": sid, "sr": int(s["sr"]), "cents": float(cents), "ini": int(max(0, g.get(0, 0) + g.get(4, 0) * 32768)),
                "modo": int(g.get(54, 0)) & 3, "la": int(la + g.get(2, 0) + g.get(45, 0) * 32768),
                "lb": int(lb + g.get(3, 0) + g.get(50, 0) * 32768), "att": max(0.0, att) / 10.0,
                "pan": max(-1.0, min(1.0, g.get(17, 0) / 500.0)),
                "env": (_tc(g[33]), _tc(g[34]), _tc(g[35] + g.get(39, 0) * kd), _tc(g[36] + g.get(40, 0) * kd),
                        max(0.0, g.get(37, 0)) / 10.0, _tc(g[38])),
                "menv": (_tc(g[25]), _tc(g[26]), _tc(g[27] + g.get(31, 0) * kd), _tc(g[28] + g.get(32, 0) * kd),
                         min(1.0, max(0.0, g.get(29, 0) / 1000.0)), _tc(g[30])),
                "fc": float(g[8]), "q": max(0.0, float(g.get(9, 0))) / 10.0, "mfc": float(g.get(11, 0)), "mpi": float(g.get(7, 0)),
                "vib": (_tc(g[23]), 8.176 * _tc(g.get(24, 0)), float(g.get(6, 0))),
                "lfo": (_tc(g[21]), 8.176 * _tc(g.get(22, 0)), float(g.get(5, 0)), float(g.get(10, 0)), float(g.get(13, 0)) / 10.0)}


@njit(cache=True, fastmath=True, nogil=True)
def _tocar(smp, out, i0, n_nota, sr_rel, cents, ini, modo, la, lb, gl, gr, e, me, fc0, q, mfc, mpi, vib, lfo, curva, expr, n_max, ahogo):
    """Suma una voz en `out` (n,2) desde la muestra i0. `curva`: cents por bloque; `expr`: ganancia por bloque (vacías = nada)."""
    B = 32
    N = out.shape[0]
    L = smp.shape[0]
    pos = float(ini)
    ic1 = 0.0
    ic2 = 0.0
    nc = curva.shape[0]
    ne = expr.shape[0]
    bl = lb - la
    bucle = (modo == 1 or modo == 3) and bl > 8 and lb <= L and la >= 0
    sr = 48000.0
    rel = e[5] if e[5] > 0.012 else 0.012
    if ahogo > 0.0 and ahogo < rel:
        rel = ahogo
    amp_prev = 0.0
    n = 0
    k = 0
    usa_f = fc0 < 13400.0 or mfc != 0.0 or lfo[3] != 0.0
    a1 = 1.0
    a2 = 0.0
    a3 = 0.0
    while n < n_max:
        t = (n + B) / sr
        t1 = t - e[0]
        if t1 <= 0:
            env = 0.0
        elif t1 < e[1]:
            env = t1 / e[1]
        elif t1 < e[1] + e[2]:
            env = 1.0
        else:
            dbd = 100.0 * (t1 - e[1] - e[2]) / e[3]
            if dbd > e[4]:
                dbd = e[4]
            env = 10.0 ** (-dbd / 20.0)
        if n >= n_nota:
            if (n - n_nota) / sr > rel * 0.8:
                env = 0.0
            else:
                env = env * 10.0 ** (-5.0 * ((n - n_nota) / sr) / rel)
        m = 0.0
        if mfc != 0.0 or mpi != 0.0:
            t2 = t - me[0]
            if t2 <= 0:
                m = 0.0
            elif t2 < me[1]:
                m = t2 / me[1]
            elif t2 < me[1] + me[2]:
                m = 1.0
            else:
                m = 1.0 - (t2 - me[1] - me[2]) / me[3]
                if m < 1.0 - me[4]:
                    m = 1.0 - me[4]
            if n >= n_nota:
                m *= max(0.0, 1.0 - ((n - n_nota) / sr) / me[5])
        c = cents + m * mpi
        l2 = 0.0
        if vib[2] != 0.0 and t > vib[0]:
            c += vib[2] * math.sin(6.283185307 * vib[1] * (t - vib[0]))
        if t > lfo[0] and (lfo[2] != 0.0 or lfo[3] != 0.0 or lfo[4] != 0.0):
            l2 = math.sin(6.283185307 * lfo[1] * (t - lfo[0]))
            c += lfo[2] * l2
        if nc > 0:
            c += curva[k if k < nc else nc - 1]
        paso = sr_rel * 2.0 ** (c / 1200.0)
        amp = env
        if ne > 0:
            amp *= expr[k if k < ne else ne - 1]
        if lfo[4] != 0.0:
            amp *= 10.0 ** (-lfo[4] * l2 / 20.0)
        if usa_f:
            f = 8.176 * 2.0 ** ((fc0 + m * mfc + lfo[3] * l2) / 1200.0)
            if f > 20000.0:
                f = 20000.0
            if f < 40.0:
                f = 40.0
            g = math.tan(math.pi * f / sr)
            a1 = 1.0 / (1.0 + g * (g + 1.4142 / (10.0 ** (q / 20.0))))
            a2 = g * a1
            a3 = g * a2
        da = (amp - amp_prev) / B
        a = amp_prev
        for j in range(B):
            en_bucle = bucle and (modo == 1 or n + j < n_nota)
            ip = int(pos)
            if en_bucle:
                while ip >= lb:
                    pos -= bl
                    ip -= bl
            if ip + 2 >= L:
                return
            fr = pos - ip
            x1 = smp[ip]
            i2 = ip + 1
            i3 = ip + 2
            if en_bucle:
                if i2 >= lb:
                    i2 -= bl
                if i3 >= lb:
                    i3 -= bl
            x2 = smp[i2]
            x3 = smp[i3]
            x0 = smp[ip - 1] if ip > 0 else 0.0
            c1 = 0.5 * (x2 - x0)
            c2 = x0 - 2.5 * x1 + 2.0 * x2 - 0.5 * x3
            c3 = 0.5 * (x3 - x0) + 1.5 * (x1 - x2)
            y = ((c3 * fr + c2) * fr + c1) * fr + x1
            pos += paso
            if usa_f:
                v3 = y - ic2
                v1 = a1 * ic1 + a2 * v3
                v2 = ic2 + a2 * ic1 + a3 * v3
                ic1 = 2.0 * v1 - ic1
                ic2 = 2.0 * v2 - ic2
                y = v2
            a += da
            o = i0 + n + j
            if o >= N:
                return
            if o >= 0:
                y *= a
                out[o, 0] += y * gl
                out[o, 1] += y * gr
        amp_prev = amp
        n += B
        k += 1
        if n > n_nota and env == 0.0:
            return


def _tocar_np(smp, out, i0, n_nota, sr_rel, cents, ini, modo, la, lb, gl, gr, e, me, fc0, q, mfc, mpi, vib, lfo, curva, expr, n_max, ahogo):
    """Respaldo sin numba: todo de una vez en numpy (el filtro es fijo)."""
    B = BLOQUE
    rel = min(ahogo, max(0.012, e[5])) if ahogo > 0 else max(0.012, e[5])
    n = int(min(n_max, n_nota + int(rel * 0.8 * SR), out.shape[0] - i0))
    if n <= 0:
        return
    nb = -(-n // B)
    t = (np.arange(nb) + 1) * B / SR
    t1 = t - e[0]
    db_ = np.minimum(e[4], 100.0 * np.maximum(0, t1 - e[1] - e[2]) / e[3])
    env = np.where(t1 <= 0, 0.0, np.where(t1 < e[1], t1 / e[1], 10.0 ** (-db_ / 20.0)))
    env = env * 10.0 ** (-5.0 * np.maximum(0.0, t - n_nota / SR) / rel)
    c = np.full(nb, float(cents))
    if vib[2]:
        c = c + vib[2] * np.sin(2 * np.pi * vib[1] * np.maximum(0, t - vib[0]))
    if curva.shape[0]:
        c = c + curva[np.minimum(np.arange(nb), curva.shape[0] - 1)]
    if expr.shape[0]:
        env = env * expr[np.minimum(np.arange(nb), expr.shape[0] - 1)]
    paso = np.repeat(sr_rel * 2.0 ** (c / 1200.0), B)[:n]
    pos = ini + np.concatenate([[0.0], np.cumsum(paso[:-1])])
    bl = lb - la
    bucle = modo in (1, 3) and bl > 8 and 0 <= la and lb <= smp.shape[0]
    if bucle:
        pos = np.where(pos >= lb, la + np.mod(pos - la, bl), pos)
    else:
        pos = pos[: int(np.searchsorted(pos, smp.shape[0] - 2))]
    if not pos.shape[0]:
        return
    ip = np.clip(pos.astype(np.int64), 0, smp.shape[0] - 2)
    fr = pos - ip
    y = (smp[ip] * (1 - fr) + smp[ip + 1] * fr) * np.interp(np.arange(pos.shape[0]), np.arange(nb) * B + B - 1, env)
    f = 8.176 * 2.0 ** (min(13500.0, fc0) / 1200.0)
    if f < 15000 and y.shape[0] > 64:
        y = dsp.filtrar(y, "lp", max(60.0, f))
    s = max(0, -i0)
    if s < y.shape[0]:
        out[i0 + s:i0 + y.shape[0], 0] += (y[s:] * gl).astype(out.dtype)
        out[i0 + s:i0 + y.shape[0], 1] += (y[s:] * gr).astype(out.dtype)


_VACIO = np.zeros(0)
_SF: dict = {}


def abrir(ruta: str) -> SoundFont:
    sf = _SF.get(ruta)
    if sf is None:
        sf = _SF[ruta] = SoundFont(ruta)
    return sf


def nota(sf: SoundFont, out: np.ndarray, t: float, banco: int, prog: int, key: float, vel: float, dur: float, *, gan: float = 1.0,
         pan: float = 0.0, cents: float = 0.0, brillo: float = 0.0, vfc: float = 2400.0, curva=None, expr=None, inicio: float = 0.0,
         ahogo: float = 0.0, ataque: float = 0.0, suelta: float = 0.0, largo_max: float = 12.0, abrir_pan: float = 1.0) -> None:
    """Toca una nota en `out`. key admite decimales (afinación). `brillo` en cents de filtro; `ataque`/`suelta` (s) mínimos;
    `ahogo`: suelta máxima (s); `inicio`: arranca ese segundo de la muestra (ronda); `curva`: cents por bloque de 32 muestras."""
    k = int(round(key))
    if not 0 <= k <= 127:
        return
    v = int(max(1, min(127, round(vel))))
    tocar = _tocar if (HAY_NUMBA and dsp.numba_activo()) else _tocar_np
    i0 = int(round(t * SR))
    for z in sf.voces(banco, prog, k, v):
        smp = sf.muestra(z["s"])
        g = gan * 10.0 ** (-z["att"] / 20.0)
        p = max(-1.0, min(1.0, pan + z["pan"] * abrir_pan))
        gl, gr = g * math.cos((p + 1) * math.pi / 4) * 1.41421, g * math.sin((p + 1) * math.pi / 4) * 1.41421
        e = list(z["env"])
        e[1] = max(e[1], ataque)
        e[5] = max(e[5], suelta)
        fc = min(13500.0, z["fc"]) + brillo - vfc * (1.0 - v / 127.0)
        tocar(smp, out, i0, max(1, int(dur * SR)), z["sr"] / SR, float(z["cents"] + cents + (key - k) * 100.0),
              z["ini"] + int(inicio * z["sr"]), z["modo"], z["la"], z["lb"], gl, gr, tuple(float(x) for x in e), z["menv"], float(fc),
              float(z["q"]), z["mfc"], z["mpi"], z["vib"], z["lfo"], _VACIO if curva is None else curva,
              _VACIO if expr is None else expr, int(largo_max * SR), float(ahogo))
