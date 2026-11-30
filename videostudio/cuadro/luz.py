# -*- coding: utf-8 -*-
"""Luz con zonas protegidas (porte de la capa de luz de la entrevista v2, generalizada a cualquier tamaño).

Efectos procedurales (numpy + OpenCV): flash, leak (fuga de luz cálida), flare (anamórfico), rgb (aberración
cromática / split + glitch), pulso (exposición al ritmo), quemado (quemado de película que tapa un corte), vineta
(dinámica), rayos (god rays), bloom (resplandor de las luces altas) y subida (resplandor de un riser). En caras y
textos la luz se limita a ~35 % (rodilla suave; el flash de 2 cuadros y el pico del quemado no se limitan).

    from videostudio.cuadro import luz, zonas
    ev = [{"t": 1.2, "efecto": "flash", "fuerza": 3}, {"t": 2.0, "efecto": "leak", "fuerza": 2, "dur": 0.8}]
    z = zonas.Zonas(caras=[[0.35, 0.2, 0.3, 0.2]])
    out = luz.aplicar(img_u8, 1.23, ev, z)          # pura de (img, t, eventos, zonas); sin efecto → el MISMO arreglo

Eventos `deveyes-luz/1`: {"t", "efecto", "fuerza": 1-3, "dur", "x"?, "y"?, "x1"?, "y1"?, "color"?, "pre"?, "amp"?,
"ang"?, "semilla"?, "cue"?}. x/y normalizados (0..1 del cuadro); por compatibilidad con la v2, valores > 1.5 se leen
como px de un cuadro de 1080 de ancho. Tamaños en px@1080 (se escalan por lado corto / 1080).

Sin estado: el resultado depende solo de (img, t, eventos, zonas). Las texturas de ruido se cachean por semilla.
Costo (1080×1920, cv2 1–2 hilos): ~15–45 ms en cuadros con efecto, ~0 sin efecto. Nunca modifica `img`.
"""
from __future__ import annotations

import functools
import hashlib
import json
import math

EFECTOS = ("flash", "leak", "flare", "rgb", "pulso", "quemado", "vineta", "rayos", "bloom", "subida")
CAP = 0.35

_C = {
    "BLANCO_FLASH": (1.0, 0.985, 0.95), "AMBAR": (1.0, 0.60, 0.20), "NARANJA": (1.0, 0.38, 0.09),
    "MAGENTA": (0.95, 0.26, 0.55), "CALIDO": (1.0, 0.86, 0.62), "AZUL": (0.30, 0.58, 1.0), "CIAN": (0.35, 0.85, 1.0),
    "AMBAR_S": (1.0, 0.56, 0.08), "ROJO_NAR": (1.0, 0.28, 0.04), "MAGENTA_S": (0.88, 0.12, 0.42),
    "HOT": (1.0, 0.80, 0.45), "TINTE": (0.0, 0.30, 0.62),
}


def _np():
    import numpy as np
    return np


def _col(nombre):
    return _np().array(_C[nombre], _np().float32)


def _hex(c, defecto):
    np = _np()
    if isinstance(c, str) and len(c) == 7 and c.startswith("#"):
        try:
            return np.array([int(c[i:i + 2], 16) / 255.0 for i in (1, 3, 5)], np.float32)
        except ValueError:
            pass
    if isinstance(c, (list, tuple)) and len(c) == 3:
        v = np.array(c, np.float32)
        return v / 255.0 if v.max() > 1.0 else v
    return defecto


# ====================================================================== geometría por tamaño
class _Geo:
    def __init__(self, W: int, H: int, fps: float):
        np = _np()
        self.W, self.H, self.fps = int(W), int(H), float(fps)
        self.s = min(W, H) / 1080.0
        self.F = max(3, int(round(6 * self.s)))
        self.w, self.h = max(8, W // self.F), max(8, H // self.F)
        self.RX = self.w
        self.XS = ((np.arange(self.w) + 0.5) * W / self.w - 0.5).astype(np.float32)
        self.YS = ((np.arange(self.h) + 0.5) * H / self.h - 0.5).astype(np.float32)
        self.XF = np.arange(W, dtype=np.float32)
        X, Y = np.meshgrid(self.XS, self.YS)
        r = np.sqrt(((X - W / 2) / (W * 0.518)) ** 2 + ((Y - H * 0.448) / (H * 0.51)) ** 2)
        self.VSHAPE = _sm((r - 0.42) / 0.78).astype(np.float32)

    def k(self, t):
        return int(round(t * self.fps))

    def k0(self, t0):
        return int(math.ceil(t0 * self.fps - 1e-6))


@functools.lru_cache(maxsize=8)
def _geo(W, H, fps) -> _Geo:
    return _Geo(W, H, fps)


def _sm(x):
    np = _np()
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


def _sms(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3.0 - 2.0 * x)


def _g1(c, s, v):
    return _np().exp(-0.5 * ((v - c) / s) ** 2).astype(_np().float32)


def _max3(A):
    np = _np()
    return np.maximum(np.maximum(A[..., 0], A[..., 1]), A[..., 2])


def _screen(a, b):
    return a + b - a * b


def _u8(a):
    np = _np()
    return (np.clip(a, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)


@functools.lru_cache(maxsize=32)
def _ruido(seed: int, w: int, h: int, RX: int):
    """ruido fractal suave (h+RX, w+RX) 0..1, determinista por semilla."""
    import cv2
    np = _np()
    rng = np.random.default_rng(int(seed))
    hh, ww = h + RX, w + RX
    acc = np.zeros((hh, ww), np.float32)
    for gh, gw, a in ((5, 3, 1.0), (10, 6, 0.55), (20, 12, 0.3), (40, 24, 0.15)):
        gh2, gw2 = int(gh * hh / h) + 2, int(gw * ww / w) + 2
        acc += a * cv2.resize(rng.random((gh2, gw2)).astype(np.float32), (ww, hh), interpolation=cv2.INTER_CUBIC)
    acc -= acc.min()
    acc /= max(float(acc.max()), 1e-6)
    return acc


def _ventana(N, oy, ox, g: _Geo):
    RX = g.RX
    oy, ox = int(oy) % (2 * RX), int(ox) % (2 * RX)
    oy = oy if oy <= RX else 2 * RX - oy
    ox = ox if ox <= RX else 2 * RX - ox
    return N[oy:oy + g.h, ox:ox + g.w]


def _pos(v, total, defecto):
    """normalizado (0..1) o px de un cuadro de 1080 de ancho (v2) → px de este cuadro."""
    if v is None:
        return defecto
    v = float(v)
    if abs(v) <= 1.5:
        return v * total
    return v * total / (1080.0 if total < 1500 else 1920.0) if total else v


# ====================================================================== contexto de un cuadro
class _Ctx:
    def __init__(self, t, g: _Geo, P, cap, img):
        np = _np()
        self.t, self.g, self._P, self.cap, self.img = t, g, P, cap, img
        self.A = None
        self.libre = None
        self.bandas = []
        self.M = None
        self.flash = np.zeros(3, np.float32)
        self.pulso = 0.0
        self.oscuro = 1.0
        self.rgb_k = 0.0
        self.rgb_d = np.zeros(2, np.float32)
        self.glitch = None
        self.tin = None
        self._baja = None

    def P(self):
        return self._P

    def baja(self):
        """cuadro a la resolución de la rejilla (float32 0..1), para el bloom."""
        if self._baja is None:
            import cv2
            self._baja = cv2.resize(self.img, (self.g.w, self.g.h), interpolation=cv2.INTER_AREA).astype(
                _np().float32) / 255.0
        return self._baja

    def luz(self, L):
        self.A = L if self.A is None else _screen(self.A, L)

    def luz_libre(self, L):
        self.libre = L if self.libre is None else _screen(self.libre, L)

    def mul(self, m):
        if m.ndim == 2:
            m = m[..., None]
        self.M = m if self.M is None else self.M * m

    def tinte(self, k, libre=False):
        np = _np()
        self.tin = (k, libre) if self.tin is None else (np.maximum(self.tin[0], k), self.tin[1] or libre)


# ====================================================================== efectos
class _Ev:
    def __init__(self, d, g: _Geo):
        self.d, self.g = d, g
        self.t = float(d.get("t", 0.0))
        self.f = max(1, min(3, int(d.get("fuerza", 2))))
        self.dur = float(d.get("dur", 0.5) or 0.5)
        self.pre = float(d.get("pre", 0.0) or 0.0)
        self.amp = float(d.get("amp", 1.0) if d.get("amp") is not None else 1.0)
        self.t0, self.t1 = self.t - self.pre, self.t + self.dur

    def activo(self, t):
        return self.t0 - 0.5 / self.g.fps <= t < self.t1


class Flash(_Ev):
    """flash blanco de 2–3 cuadros con caída exponencial (pico en el primer cuadro en o después de t)."""

    def __init__(self, d, g):
        super().__init__(d, g)
        self.A = {1: 0.28, 2: 0.55, 3: 0.80}[self.f] * self.amp
        self.k = g.k0(self.t)
        self.antes = 1 if self.f >= 3 and self.t > 0.05 else 0
        self.t0, self.t1 = (self.k - self.antes - 0.5) / g.fps, (self.k + 3.5) / g.fps
        self.color = _hex(d.get("color"), _col("BLANCO_FLASH"))

    def activo(self, t):
        return self.t0 <= t < self.t1

    def pintar(self, t, c):
        n = self.g.k(t) - self.k
        a = 0.28 if n < 0 else 0.40 ** n
        c.flash = _screen(c.flash, self.A * a * self.color)


class Leak(_Ev):
    """fuga de luz cálida y saturada que barre el cuadro desde un borde (no pasa por el centro)."""

    def __init__(self, d, g):
        super().__init__(d, g)
        self.I = {1: 0.40, 2: 0.60, 3: 0.80}[self.f] * self.amp
        a = math.radians(float(d.get("ang", 180.0)))
        self.dx, self.dy = math.cos(a), math.sin(a)
        self.seed = int(d.get("semilla", 1))
        self.lado = float(d.get("desvio", 260.0)) * g.s
        self.color = _hex(d.get("color"), None)

    def pintar(self, t, c):
        np, g = _np(), self.g
        u = (t - self.t0) / max(self.t1 - self.t0, 1e-3)
        env = _sms(u / 0.16) * (1.0 - _sms((u - 0.30) / 0.70)) ** 1.25
        if env < 0.004:
            return
        s = g.s
        dx, dy = self.dx, self.dy
        px, py = -dy, dx
        ccx, ccy = g.W / 2 + px * self.lado, g.H * 0.47 + py * self.lado
        largo = max(g.W, g.H) / 1920.0 * 1.0
        d0 = (-1150 + 2150 * (0.12 + 1.0 * (u ** 0.8))) * max(s, largo)
        horiz = abs(dx) > abs(dy)
        GY, GX, COL = [], [], []
        cols = (_col("AMBAR_S"), _col("MAGENTA_S"), _col("HOT"), _col("ROJO_NAR"))
        if self.color is not None:
            cols = (self.color, self.color * 0.75 + _col("MAGENTA_S") * 0.25, _col("HOT"), self.color * 0.8)
        for (off, perp, sa_, sb_, k), col in zip(((0, 0, 230, 560, 1.0), (-300, 200, 300, 600, 0.75),
                                                  (120, -100, 110, 260, 0.55), (-150, -350, 260, 420, 0.65)), cols):
            bx = ccx + dx * (d0 + off * s) + px * perp * s
            by = ccy + dy * (d0 + off * s) + py * perp * s
            sx, sy = (sa_ * s, sb_ * s) if horiz else (sb_ * s, sa_ * s)
            GY.append(_g1(by, sy, g.YS) * k)
            GX.append(_g1(bx, sx, g.XS))
            COL.append(col)
        GY, GX, COL = np.stack(GY, 1), np.stack(GX, 1), np.stack(COL, 0)
        L = np.stack([(GY * COL[:, ch]) @ GX.T for ch in range(3)], axis=2).astype(np.float32)
        ex2 = (g.W - g.XS) if dx < -0.3 else g.XS if dx > 0.3 else np.full_like(g.XS, 1e4)
        ey2 = (g.H - g.YS) if dy < -0.3 else g.YS if dy > 0.3 else np.full_like(g.YS, 1e4)
        borde = np.maximum(np.exp(-ey2 / (220.0 * s))[:, None], np.exp(-ex2 / (220.0 * s))[None, :]) * (
            1.0 - _sms(u * 1.4))
        L += borde[..., None] * _col("ROJO_NAR") * 0.7
        N = 0.45 + 1.1 * _ruido(self.seed, g.w, g.h, g.RX)
        tex = _ventana(N, g.RX / 2 - d0 * dy / g.F * 0.06, g.RX / 2 - d0 * dx / g.F * 0.06, g)
        L *= (tex * (self.I * env))[..., None]
        L = np.clip(L, 0, 1)
        c.luz(L)
        c.tinte(_max3(L) * 0.55)


class Flare(_Ev):
    """flare anamórfico: raya horizontal azul con núcleo blanco/ámbar, halos y fantasmas; puede barrer en x."""

    def __init__(self, d, g):
        super().__init__(d, g)
        self.I = {1: 0.5, 2: 0.75, 3: 1.0}[self.f] * self.amp
        self.x0 = _pos(d.get("x"), g.W, g.W * 0.5)
        self.y0 = _pos(d.get("y"), g.H, g.H * 0.208)
        self.x1 = _pos(d.get("x1"), g.W, self.x0)
        self.y1 = _pos(d.get("y1"), g.H, self.y0)
        self.largo = float(d.get("largo", 1.0))
        self.latidos = [float(b) for b in d.get("latidos", [])]
        self.azul = _hex(d.get("color"), _col("AZUL"))

    def pintar(self, t, c):
        np, g = _np(), self.g
        s = g.s
        dt = t - self.t
        if dt < -0.5 / g.fps:
            return
        dt = max(dt, 0.0)
        u = dt / max(self.dur, 1e-3)
        env = 0.5 * math.exp(-dt / 0.07) + 0.5 * (1.0 - _sms(u)) ** 1.2
        for b in self.latidos:
            if t >= b - 0.5 / g.fps:
                env *= 1.0 + 0.45 * math.exp(-max(t - b, 0) / 0.11)
        if env < 0.01:
            return
        I = self.I * env
        e = 1.0 - (1.0 - min(u, 1.0)) ** 2.2
        cx = self.x0 + (self.x1 - self.x0) * e
        cy = self.y0 + (self.y1 - self.y0) * e
        B = int(72 * s) + 2
        y0, y1 = max(0, int(cy) - B), min(g.H, int(cy) + B + 1)
        if y1 > y0:
            yy = np.arange(y0, y1, dtype=np.float32) - cy
            v = (0.95 * np.exp(-0.5 * (yy / (2.6 * s)) ** 2) + 0.38 * np.exp(-0.5 * (yy / (9.0 * s)) ** 2)
                 + 0.12 * np.exp(-0.5 * (yy / (30.0 * s)) ** 2)) * _sm((B - np.abs(yy)) / (25.0 * s))
            ax = np.abs(g.XF - cx)
            Lx = (300.0 + 420.0 * self.largo) * s * (0.85 + 0.25 * min(u * 3, 1))
            hx = np.exp(-ax / Lx) * 0.8 + 0.2 * np.exp(-ax / (Lx * 3.0))
            mezcla = np.exp(-ax / (140.0 * s))[:, None]
            col = mezcla * np.array([1.0, 0.96, 0.9], np.float32) + (1.0 - mezcla) * self.azul
            fila = (hx[:, None] * col * (I * 0.9)).astype(np.float32)
            c.bandas.append((y0, y1, np.minimum(v.astype(np.float32)[:, None, None] * fila[None, :, :], 1.0)))
        cxm, cym = g.W / 2.0, g.H / 2.0
        GY, GX, COL = [], [], []
        for bx, by, sx, sy, col in ((cx, cy, 16, 16, np.array([1.0, 0.97, 0.9], np.float32)),
                                    (cx, cy, 70, 60, _col("AMBAR") * 0.45), (cx, cy, 260, 200, _col("NARANJA") * 0.16),
                                    (cx + (cxm - cx) * 0.55, cy + (cym - cy) * 0.55, 34, 34, _col("CIAN") * 0.09),
                                    (cx + (cxm - cx) * 1.7, cy + (cym - cy) * 1.7, 24, 24, _col("AMBAR") * 0.10)):
            GY.append(_g1(by, sy * s, g.YS))
            GX.append(_g1(bx, sx * s, g.XS))
            COL.append(col)
        GY, GX, COL = np.stack(GY, 1), np.stack(GX, 1), np.stack(COL, 0)
        L = np.stack([(GY * COL[:, ch]) @ GX.T for ch in range(3)], axis=2).astype(np.float32)
        for m, rad, col, a in ((1.25, 130, _col("MAGENTA"), 0.05), (2.1, 95, _col("AZUL"), 0.045)):
            rad = rad * s
            gx, gy = cx + (cxm - cx) * m, cy + (cym - cy) * m
            R = rad * 1.4
            a0, a1 = max(0, int(gx - R) * g.w // g.W), min(g.w, int(gx + R) * g.w // g.W + 2)
            b0, b1 = max(0, int(gy - R) * g.h // g.H), min(g.h, int(gy + R) * g.h // g.H + 2)
            if a1 <= a0 or b1 <= b0:
                continue
            r = np.sqrt((g.XS[None, a0:a1] - gx) ** 2 + (g.YS[b0:b1, None] - gy) ** 2)
            gg = np.exp(-0.5 * ((r - rad) / (rad * 0.12)) ** 2) + 0.25 * np.exp(-0.5 * (r / rad) ** 2)
            L[b0:b1, a0:a1] += gg[..., None].astype(np.float32) * (col * a)
        L *= I
        c.luz(np.minimum(L, 1.0))


class RGB(_Ev):
    """aberración cromática radial + desplazamiento direccional que decae en 3–6 cuadros (opcional: glitch)."""

    def __init__(self, d, g):
        super().__init__(d, g)
        np = _np()
        self.K = {1: 0.0045, 2: 0.0085, 3: 0.0135}[self.f] * self.amp
        self.D = np.array(d.get("dir", [0, 0]), np.float32) * {1: 5.0, 2: 9.0, 3: 14.0}[self.f] * g.s
        self.k = g.k0(self.t)
        self.kr = g.k0(self.t0) if self.pre > 0 else self.k
        self.glitch = bool(d.get("glitch", False))
        self.t0, self.t1 = (self.kr - 0.5) / g.fps, (self.k + 7.5) / g.fps

    def activo(self, t):
        return self.t0 <= t < self.t1

    def pintar(self, t, c):
        n = self.g.k(t) - self.k
        if n < 0:
            m = self.k - self.kr
            a = 0.35 + 0.65 * (1 - (-n) / max(m, 1)) if m > 0 else 0
        else:
            a = 0.62 ** n
        c.rgb_k += self.K * a
        c.rgb_d += self.D * a
        if self.glitch and -2 <= n <= 2:
            c.glitch = (self.k * 7 + n, self.f * (1.0 if n <= 0 else 0.6))


class Pulso(_Ev):
    """pulso de exposición al tiempo de la música (curva con hombro: no quema blancos)."""

    def __init__(self, d, g):
        super().__init__(d, g)
        self.P = {1: 0.13, 2: 0.24, 3: 0.32}[self.f] * self.amp
        self.k = g.k0(self.t)
        self.t0, self.t1 = (self.k - 1.5) / g.fps, (self.k + 7.5) / g.fps

    def activo(self, t):
        return self.t0 <= t < self.t1

    def pintar(self, t, c):
        n = self.g.k(t) - self.k
        c.pulso += self.P * (0.35 if n < 0 else 0.58 ** n)


class Quemado(_Ev):
    """quemado de película: mancha orgánica caliente que crece desde un borde, tapa el corte y se retira."""

    def __init__(self, d, g):
        super().__init__(d, g)
        self.I = {1: 0.7, 2: 0.88, 3: 1.0}[self.f]
        self.seed = int(d.get("semilla", 7))
        o = d.get("origen", [1180 / 1080.0, 700 / 1920.0])
        self.o = (_pos(o[0], g.W, g.W * 1.09), _pos(o[1], g.H, g.H * 0.36))
        self.k = g.k0(self.t)
        self._c = None

    def _campos(self):
        np, g = _np(), self.g
        if self._c is None:
            ox, oy = self.o
            D = np.sqrt((g.XS[None, :] - ox) ** 2 + (g.YS[:, None] - oy) ** 2)
            D = (D - D.min()) / max(float(D.max() - D.min()), 1e-6)
            self._c = (D.astype(np.float32), _ruido(self.seed, g.w, g.h, g.RX), _ruido(self.seed + 101, g.w, g.h, g.RX))
        return self._c

    def pintar(self, t, c):
        np, g = _np(), self.g
        D, N1, N2 = self._campos()
        fr = g.k(t)
        n = fr - self.k
        if n < 0:
            p = 0.05 + 0.78 * _sms((t - self.t0) / max(self.pre, 1e-3)) ** 1.2
        else:
            p = 1.0 * (1.0 - _sms((t - self.t) / max(self.dur, 1e-3))) ** 1.5
        if n in (-1, 0):
            p = max(p, 1.0) + 0.25 * (n + 1)
        if p < 0.02:
            return
        m = n + 12
        N = 0.6 * _ventana(N1, 2 * m, 3 * m, g) + 0.4 * _ventana(N2, g.RX - 2 * m, g.RX - 3 * m, g)
        Fld = p * 1.25 - D - 0.6 * (N - 0.5)
        Bm = _sm(Fld / 0.65)
        r = np.clip(Bm * 1.9, 0, 1)
        gg = np.clip((Bm - 0.22) * 1.25, 0, 1) * 0.72
        b = np.clip((Bm - 0.72) * 2.4, 0, 1) * 0.45
        fl = 1.0 + 0.10 * math.sin(fr * 2.7) * math.sin(fr * 1.3 + 0.4)
        L = np.clip(np.stack([r, gg, b], axis=2) * (self.I * fl), 0, 1).astype(np.float32)
        cal = math.exp(-abs(n) / 3.0) * self.I
        tin = np.clip(_sm(Fld / 0.9) * 0.8 + 0.35 * cal, 0, 1).astype(np.float32)
        if n in (-1, 0):
            c.luz_libre(L)
            c.tinte(tin, libre=True)
        else:
            c.luz(L)
            c.tinte(tin)


class Vineta(_Ev):
    """viñeta dinámica: se cierra en el remate y se abre después."""

    def __init__(self, d, g):
        super().__init__(d, g)
        self.a = {1: 0.16, 2: 0.26, 3: 0.36}[self.f] * self.amp
        self.hold = float(d.get("hold", 0.25))
        self.abre = float(d.get("abre", 0.6))
        self.osc = float(d.get("oscuro", 0.0))
        self.t1 = self.t + self.hold + self.abre
        self.pre = max(self.pre, 1.0 / g.fps)
        self.t0 = self.t - self.pre

    def pintar(self, t, c):
        if t < self.t:
            env = _sms((t - self.t0) / self.pre)
        elif t < self.t + self.hold:
            env = 1.0
        else:
            env = 1.0 - _sms((t - self.t - self.hold) / self.abre)
        if env < 0.003:
            return
        c.mul(1.0 - self.a * env * self.g.VSHAPE * (1.0 - 0.6 * c.P()))
        if self.osc > 0:
            c.oscuro *= 1.0 - self.osc * env


class Rayos(_Ev):
    """rayos de luz suaves (god rays) que salen de detrás de un remate: luz en los haces y sombra entre ellos."""

    def __init__(self, d, g):
        super().__init__(d, g)
        self.I = {1: 0.16, 2: 0.24, 3: 0.32}[self.f] * self.amp
        self.x = _pos(d.get("x"), g.W, g.W * 0.5)
        self.y = _pos(d.get("y"), g.H, g.H * 0.156)
        self.seed = int(d.get("semilla", 3))
        self.color = _hex(d.get("color"), _col("CALIDO"))
        self._c = None

    def _campos(self):
        np, g = _np(), self.g
        if self._c is None:
            X, Y = g.XS[None, :] - self.x, g.YS[:, None] - self.y
            th = np.arctan2(Y, X).astype(np.float32)
            r = np.sqrt(X ** 2 + Y ** 2).astype(np.float32)
            rad = (_sm(r / (160.0 * g.s)) * np.exp(-r / (1300.0 * g.s))).astype(np.float32)
            rng = np.random.default_rng(self.seed)
            self._c = (th, rad, rng.uniform(0, 6.283, 3), rng.choice([-1, 1], 3))
        return self._c

    def pintar(self, t, c):
        np = _np()
        th, rad, fase, sg = self._campos()
        u = (t - self.t0) / max(self.t1 - self.t0, 1e-3)
        env = _sms(u / 0.12) * (1.0 - _sms((u - 0.35) / 0.65)) ** 1.1
        if env < 0.01:
            return
        tt = t - self.t
        pat = np.zeros_like(th)
        for (n, p, a, wv), ph, sgn in zip(((7, 6.0, 0.6, 0.35), (12, 9.0, 0.45, 0.22), (19, 12.0, 0.3, 0.5)), fase, sg):
            pat += a * (0.5 + 0.5 * np.cos(n * th + ph + sgn * wv * tt)) ** p
        pat = np.clip(pat, 0, 1)
        L = (pat * rad)[..., None] * self.color
        c.luz(np.clip(L * (self.I * env), 0, 1))
        c.mul(1.0 - 0.16 * env * (1.0 - pat) * rad)


class Bloom(_Ev):
    """resplandor de las luces altas del cuadro (umbral suave + desenfoque a baja resolución)."""

    def __init__(self, d, g):
        super().__init__(d, g)
        self.I = {1: 0.35, 2: 0.55, 3: 0.8}[self.f] * self.amp
        self.umbral = float(d.get("umbral", 0.62))
        self.color = _hex(d.get("color"), None)

    def pintar(self, t, c):
        import cv2
        np = _np()
        u = (t - self.t0) / max(self.t1 - self.t0, 1e-3)
        env = _sms(u / 0.15) * (1.0 - _sms((u - 0.55) / 0.45)) if self.dur < 30 else 1.0
        if env < 0.01:
            return
        b = c.baja()
        br = np.clip((b.max(axis=2, keepdims=True) - self.umbral) / max(1.0 - self.umbral, 1e-3), 0, 1)
        v = b * br
        if self.color is not None:
            v = v * 0.5 + br * self.color * 0.5
        gl = cv2.GaussianBlur(v, (0, 0), max(1.5, 3.0 * 6.0 / self.g.F))
        c.luz(np.clip(gl * (self.I * env), 0, 1).astype(np.float32))


class Subida(_Ev):
    """resplandor cálido que crece desde los bordes durante un riser y se corta en el golpe."""

    def __init__(self, d, g):
        super().__init__(d, g)
        self.I = {1: 0.14, 2: 0.22, 3: 0.32}[self.f]
        self.fin = float(d.get("fin", self.t + self.dur))
        self.t0, self.t1 = self.t, self.fin + 0.06

    def pintar(self, t, c):
        np = _np()
        if t >= self.fin:
            env = max(0.0, 1.0 - (t - self.fin) / 0.06)
        else:
            env = ((t - self.t) / max(self.fin - self.t, 1e-3)) ** 2.0
        if env < 0.01:
            return
        L = (self.g.VSHAPE ** 1.3)[..., None] * (_col("AMBAR") * 0.8 + _col("NARANJA") * 0.2)
        c.luz(np.clip(L * (self.I * env), 0, 1))
        c.pulso += 0.05 * env


CLASES = {"flash": Flash, "leak": Leak, "flare": Flare, "rgb": RGB, "pulso": Pulso, "quemado": Quemado,
          "vineta": Vineta, "rayos": Rayos, "bloom": Bloom, "subida": Subida}


# ====================================================================== composición
def _limitar(A, P, cap):
    """en zonas protegidas (P=1) la luz baja en proporción y pasa por una rodilla suave que nunca deja pasar de cap."""
    np = _np()
    A = A * (1.0 - 0.6 * P)[..., None]
    m = _max3(A)
    s = cap * np.tanh(m / cap) / np.maximum(m, 1e-6)
    s = 1.0 - P * (1.0 - s)
    return A * s[..., None]


def _rgb_split(img, k, d, wp8, g: _Geo):
    import cv2
    np = _np()
    r, gg, b = cv2.split(img)
    cx, cy = g.W / 2.0, g.H * 0.47

    def wa(ch, s, tx, ty):
        M = np.float32([[s, 0, (1 - s) * cx + tx], [0, s, (1 - s) * cy + ty]])
        return cv2.warpAffine(ch, M, (g.W, g.H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)

    inv = cv2.bitwise_not(wp8)

    def mezcla(nuevo, viejo):
        return cv2.add(cv2.multiply(nuevo, wp8, scale=1.0 / 255.0), cv2.multiply(viejo, inv, scale=1.0 / 255.0))
    r = mezcla(wa(r, 1.0 + k, d[0], d[1]), r)
    b = mezcla(wa(b, 1.0 - k, -d[0], -d[1]), b)
    return cv2.merge([r, gg, b])


def _glitch(img, semilla, f, g: _Geo, evitar):
    np = _np()
    rng = np.random.default_rng(int(semilla) % (2 ** 31))
    out = img.copy()
    lim = int(g.H * 0.68)
    for _ in range(int(3 + 2 * f)):
        y0 = int(rng.integers(0, max(2, lim - 20)))
        hh = int(rng.integers(max(2, int(14 * g.s)), max(3, int(90 * g.s))))
        y1 = min(y0 + hh, lim)
        sh = int(rng.integers(-1, 2) * rng.integers(max(1, int(10 * g.s)), max(2, int((26 + 10 * f) * g.s))))
        if sh == 0 or y1 <= y0 or any(a < y1 and y0 < b for a, b in evitar):
            continue
        out[y0:y1] = np.roll(img[y0:y1], sh, axis=1)
        out[y0:y1, :, 0] = np.roll(img[y0:y1, :, 0], sh + int(6 * f * g.s), axis=1)
    return out


class Luz:
    """Eventos de luz compilados para un tamaño de cuadro (crear una vez por tramo y llamar `aplicar` por cuadro)."""

    def __init__(self, eventos, W: int, H: int, fps: float = 30, *, cap_caras: float = CAP,
                 cap_texto: float = CAP):
        self.g = _geo(int(W), int(H), float(fps))
        self.cap_caras, self.cap_texto = float(cap_caras), float(cap_texto)
        self.evs = []
        for d in eventos or []:
            cls = CLASES.get(str(d.get("efecto", "")).lower())
            if cls is not None and d.get("t") is not None:
                self.evs.append(cls(d, self.g))

    def activos(self, t) -> list:
        return [e for e in self.evs if e.activo(t)]

    def _proteccion(self, zonas):
        np = _np()
        g = self.g
        if zonas is None or zonas.vacia():
            return np.zeros((g.h, g.w), np.float32), self.cap_caras
        from .zonas import Zonas, mascara
        Pc = mascara(Zonas(caras=zonas.caras), g.w, g.h)
        Pt = mascara(Zonas(cajas_texto=zonas.cajas_texto), g.w, g.h)
        P = np.maximum(Pc, Pt)
        cc = getattr(zonas, "cap_caras", self.cap_caras)
        ct = getattr(zonas, "cap_texto", self.cap_texto)
        cap = np.where(Pc >= Pt, cc, ct).astype(np.float32)[..., None] if cc != ct else min(cc, ct)
        return P, cap

    def aplicar(self, img, t: float, zonas=None):
        """img uint8 H×W×3 RGB → uint8 (el MISMO arreglo si en t no hay efecto). No modifica img."""
        import cv2
        np = _np()
        act = self.activos(t)
        if not act:
            return img
        g = self.g
        P, cap = self._proteccion(zonas)
        c = _Ctx(t, g, P, cap, img)
        for e in act:
            e.pintar(t, c)
        out = img
        if c.rgb_k * 1000.0 + float(np.abs(c.rgb_d).max()) >= 0.75 * g.s:
            k = min(c.rgb_k, 0.02)
            d = c.rgb_d * min(1.0, 22.0 * g.s / max(float(np.abs(c.rgb_d).max()), 1e-6))
            wp8 = cv2.resize(_u8(1.0 - 0.65 * P), (g.W, g.H), interpolation=cv2.INTER_LINEAR)
            out = _rgb_split(out, k, d, wp8, g)
        if c.glitch is not None:
            evitar = []
            for x, y, w, h in (zonas.cajas_texto if zonas is not None else []):
                evitar.append((int(y * g.H) - 4, int((y + h) * g.H) + 4))
            out = _glitch(out, c.glitch[0], c.glitch[1], g, evitar)
        if c.pulso > 1e-3 or c.oscuro < 0.999:
            ga = 1.0 + min(c.pulso, 0.45)
            lx = np.arange(256, dtype=np.float32) / 255.0
            out = cv2.LUT(out, _u8((1.0 - (1.0 - lx) ** ga) * c.oscuro))
        if c.tin is not None:
            k, libre = c.tin
            if not libre:
                k = k * (1.0 - 0.6 * P)
            c.mul(1.0 - k[..., None] * _col("TINTE")[None, None, :])
        A = None
        if c.A is not None:
            A = _limitar(c.A, P, cap)
        if c.libre is not None:
            A = c.libre if A is None else _screen(A, c.libre)
        fl = c.flash
        hay_fl = float(fl.max()) > 1e-3
        if A is not None and hay_fl:
            A = _screen(A, fl[None, None, :])
            hay_fl = False
        if c.M is not None:
            M = np.clip(c.M, 0.45, 1.0)
            if M.shape[2] == 1:
                M = np.repeat(M, 3, axis=2)
            out = cv2.multiply(out, cv2.resize(_u8(M), (g.W, g.H), interpolation=cv2.INTER_LINEAR), scale=1.0 / 255.0)
        if A is not None:
            Af = cv2.resize(_u8(A), (g.W, g.H), interpolation=cv2.INTER_LINEAR)
            out = cv2.add(out, cv2.multiply(cv2.bitwise_not(out), Af, scale=1.0 / 255.0))
        if c.bandas:
            if out is img:
                out = img.copy()
            capb = cap if not hasattr(cap, "shape") else float(np.min(cap))
            for y0, y1, band in c.bandas:
                r0, r1 = max(0, y0 * g.h // g.H - 1), min(g.h, (y1 - 1) * g.h // g.H + 2)
                Pr = cv2.resize(P[r0:r1], (g.W, max(1, int(round((r1 - r0) * g.H / g.h)))),
                                interpolation=cv2.INTER_LINEAR)
                o = y0 - int(round(r0 * g.H / g.h))
                Pb = Pr[o:o + (y1 - y0)]
                if Pb.shape[0] < y1 - y0:
                    Pb = np.pad(Pb, ((0, y1 - y0 - Pb.shape[0]), (0, 0)), mode="edge")
                bb = _limitar(band, Pb, capb * 0.6)
                xs = out[y0:y1].astype(np.float32) * (1.0 / 255.0)
                xs += bb * (1.0 - xs)
                out[y0:y1] = _u8(xs)
        if hay_fl:
            lx = np.arange(256, dtype=np.float32) / 255.0
            lut = np.stack([lx * (1 - fl[i]) + fl[i] for i in range(3)], axis=1)
            out = cv2.LUT(out, _u8(lut).reshape(256, 1, 3))
        return out


@functools.lru_cache(maxsize=16)
def _luz_cache(clave: str, W: int, H: int, fps: float):
    return Luz(json.loads(clave), W, H, fps)


def aplicar(img_u8, t: float, eventos, zonas=None, *, escala: float = 1.0, fps: float = 30):
    """Aplica los `eventos` de luz activos en `t` (s) a img uint8 RGB. Pura; no edita img; sin efecto → el MISMO
    arreglo. `zonas` = cuadro.zonas.Zonas (caras y textos protegidos) o None. `escala` no hace falta (los tamaños
    se escalan solos por el lado corto); se acepta por compatibilidad."""
    if not eventos:
        return img_u8
    H, W = img_u8.shape[:2]
    k = json.dumps(eventos, sort_keys=True, default=str)
    return _luz_cache(k, W, H, float(fps)).aplicar(img_u8, t, zonas)


def luz_agregada(antes, despues, caja=None) -> float:
    """Fracción de luz agregada en una caja normalizada [x, y, w, h] (o todo el cuadro): media de
    (después − antes) / (255 − antes), solo donde sube. La usa la prueba «caras protegidas ≤ 35 %»."""
    np = _np()
    H, W = antes.shape[:2]
    if caja:
        x, y, w, h = caja
        a = antes[int(y * H):int((y + h) * H), int(x * W):int((x + w) * W)].astype(np.float32)
        d = despues[int(y * H):int((y + h) * H), int(x * W):int((x + w) * W)].astype(np.float32)
    else:
        a, d = antes.astype(np.float32), despues.astype(np.float32)
    sube = np.clip(d - a, 0, None) / np.maximum(255.0 - a, 1.0)
    return float(sube.mean())


# ====================================================================== plan: validación y eventos
def validar(spec, donde: str) -> list[str]:
    """Errores del bloque raíz `luz` ({auto_desde_cues, proteger, eventos, intensidad})."""
    if spec is None:
        return []
    if not isinstance(spec, dict):
        return [f"{donde}: 'luz' debe ser un objeto {{\"eventos\": [...], \"proteger\": {{...}}}}"]
    errs = []
    for k in spec:
        if k not in ("auto_desde_cues", "proteger", "eventos", "intensidad"):
            errs.append(f"{donde}: campo no reconocido '{k}' (usa auto_desde_cues/proteger/eventos/intensidad)")
    pr = spec.get("proteger")
    if pr is not None:
        if not isinstance(pr, dict):
            errs.append(f"{donde}.proteger: debe ser un objeto {{\"caras\": 0.35, \"texto\": 0.35}}")
        else:
            for k, v in pr.items():
                if k not in ("caras", "texto"):
                    errs.append(f"{donde}.proteger: campo no reconocido '{k}' (usa caras/texto)")
                elif not isinstance(v, (int, float)) or isinstance(v, bool) or not 0 <= v <= 1:
                    errs.append(f"{donde}.proteger.{k}: debe estar entre 0 y 1 (vale {v!r})")
    it = spec.get("intensidad")
    if it is not None and (not isinstance(it, (int, float)) or not 0 <= it <= 2):
        errs.append(f"{donde}.intensidad: debe estar entre 0 y 2")
    evs = spec.get("eventos")
    if evs is not None and not isinstance(evs, list):
        errs.append(f"{donde}.eventos: debe ser una lista")
        evs = []
    for i, e in enumerate(evs or []):
        errs += validar_evento(e, f"{donde}.eventos[{i}]")
    return errs


def validar_evento(e, donde: str) -> list[str]:
    if not isinstance(e, dict):
        return [f"{donde}: cada evento de luz es un objeto {{\"t\" o \"cue\", \"efecto\", \"fuerza\"}}"]
    errs = []
    ef = e.get("efecto")
    if ef not in EFECTOS:
        import difflib
        sug = difflib.get_close_matches(str(ef), EFECTOS, n=1)
        errs.append(f"{donde}.efecto: '{ef}' no existe" + (f" (¿quisiste decir '{sug[0]}'?)" if sug else "")
                    + f"; opciones: {', '.join(EFECTOS)}")
    if "t" not in e and "cue" not in e:
        errs.append(f"{donde}: falta 't' (segundos de salida) o 'cue' (id de un cue)")
    if "t" in e and (not isinstance(e["t"], (int, float)) or e["t"] < 0):
        errs.append(f"{donde}.t: debe ser un número ≥ 0")
    f = e.get("fuerza", 2)
    if not isinstance(f, (int, float)) or not 1 <= f <= 3:
        errs.append(f"{donde}.fuerza: va de 1 a 3 (vale {f!r})")
    d = e.get("dur")
    if d is not None and (not isinstance(d, (int, float)) or d <= 0):
        errs.append(f"{donde}.dur: debe ser > 0")
    for k in ("x", "y", "x1", "y1"):
        v = e.get(k)
        if v is not None and not isinstance(v, (int, float)):
            errs.append(f"{donde}.{k}: debe ser un número (normalizado 0..1)")
    return errs


# tipo de cue → eventos de luz (auto_desde_cues): [(efecto, fuerza_relativa, dur, extra)]
_AUTO = {
    "golpe": [("flash", 0, 0.1, {}), ("pulso", 0, 0.25, {})],
    "remate": [("leak", 0, 0.8, {}), ("vineta", -1, 0.6, {})],
    "titulo": [("flare", 0, 0.75, {"y": 0.21})],
    "pregunta": [("flare", 0, 0.75, {"y": 0.21}), ("pulso", -1, 0.25, {})],
    "whip": [("rgb", 0, 0.2, {"dir": [1, 0], "pre": 0.08})],
    "logo": [("flare", 1, 0.9, {"y": 0.45}), ("rayos", 0, 1.2, {"y": 0.45})],
    "click": [("pulso", -1, 0.2, {})],
    "corte": [("flash", -1, 0.1, {})],
}


def desde_cues(cues: list) -> list[dict]:
    """Eventos de luz automáticos a partir de cues resueltos [{id, t, tipo, fuerza}] (`luz.auto_desde_cues`)."""
    out = []
    for c in cues or []:
        if c.get("t") is None:
            continue
        receta = _AUTO.get(str(c.get("tipo", "")).lower())
        if not receta:
            continue
        f0 = int(c.get("fuerza", 2) or 2)
        for ef, df, dur, extra in receta:
            out.append({"t": round(float(c["t"]), 4), "efecto": ef, "fuerza": max(1, min(3, f0 + df)), "dur": dur,
                        "cue": c.get("id"), **extra})
    return out


def resolver_eventos(spec: dict | None, cues: list | None, avisos: list | None = None) -> list[dict]:
    """Eventos del plan con `t` absoluto: los de `luz.eventos` (los anclados a `cue` toman su t) + los automáticos."""
    spec = spec or {}
    por_id = {c.get("id"): c for c in (cues or []) if c.get("id") is not None}
    out = []
    amp = float(spec.get("intensidad", 1.0) if spec.get("intensidad") is not None else 1.0)
    for i, e in enumerate(spec.get("eventos") or []):
        if not isinstance(e, dict):
            continue
        d = dict(e)
        if d.get("t") is None and d.get("cue") is not None:
            c = por_id.get(d["cue"])
            if not c or c.get("t") is None:
                if avisos is not None:
                    avisos.append(f"plan.luz.eventos[{i}]: el cue '{d['cue']}' no se pudo resolver; se omite")
                continue
            d["t"] = round(float(c["t"]) + float(d.get("desfase", 0.0) or 0.0), 4)
        if d.get("t") is None:
            continue
        if amp != 1.0:
            d["amp"] = float(d.get("amp", 1.0)) * amp
        out.append(d)
    if spec.get("auto_desde_cues"):
        auto = desde_cues(cues)
        if amp != 1.0:
            for d in auto:
                d["amp"] = amp
        out += auto
    out.sort(key=lambda d: (d["t"], str(d.get("efecto"))))
    return out


def ventana(eventos: list, a: float, b: float) -> list[dict]:
    """Eventos que pueden tocar [a, b] (con márgenes de pre y dur)."""
    out = []
    for e in eventos or []:
        t = float(e.get("t", 0))
        pre = float(e.get("pre", 0) or 0) + 0.2
        dur = float(e.get("dur", 0.5) or 0.5) + float(e.get("hold", 0) or 0) + float(e.get("abre", 0) or 0) + 0.4
        if e.get("fin") is not None:
            dur = max(dur, float(e["fin"]) - t + 0.1)
        if t - pre <= b and t + dur >= a:
            out.append(e)
    return out


def huella(eventos: list) -> str:
    return hashlib.sha256(json.dumps(eventos, sort_keys=True, default=str).encode()).hexdigest()[:16]
