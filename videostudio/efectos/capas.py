# -*- coding: utf-8 -*-
"""Capas generadas con numpy/Pillow: partículas pixel art (RGBA, .mov qtrle), luz (RGB, .mp4) y texturas.

Todas las partículas se calculan en FORMA CERRADA a partir del tiempo (posición = f(t) con gravedad y
arrastre), sin estado de simulación: así un efecto global que abarca varias tomas es continuo aunque
cada toma genere su propio tramo de capa. Se dibujan en un lienzo de baja resolución (1 píxel de capa =
`pix` píxeles de salida, 4 por defecto a 1920) y se escalan con vecino más cercano: se ven como pixel art.
"""
from __future__ import annotations

import math
import os
import subprocess

import numpy as np

from .nucleo import sufijo_tmp, hash_corto, hex_rgb, par

PALETAS = {
    "fuego": [(255, 255, 240), (255, 236, 120), (255, 176, 40), (240, 90, 20), (170, 30, 20)],
    "oro": [(255, 255, 230), (255, 230, 110), (255, 200, 40), (220, 150, 20), (150, 90, 10)],
    "azul": [(240, 255, 255), (150, 230, 255), (60, 170, 255), (30, 90, 230), (20, 40, 150)],
    "verde": [(240, 255, 240), (170, 255, 120), (80, 230, 60), (30, 160, 40), (10, 90, 30)],
    "rosa": [(255, 240, 255), (255, 170, 230), (255, 90, 200), (200, 40, 150), (120, 20, 90)],
}
CONFETI = [(255, 210, 63), (255, 64, 96), (64, 160, 255), (80, 220, 110), (255, 120, 220), (255, 255, 255),
           (255, 150, 40)]


# ====================================================================== codificación
def _ffmpeg_pipe(ruta: str, w: int, h: int, fps: int, rgba: bool, frames):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    tmp = ruta.replace(".mov", sufijo_tmp() + ".mov").replace(".mp4", sufijo_tmp() + ".mp4")
    if rgba:
        enc = ["-c:v", "qtrle", "-pix_fmt", "argb"]
    else:
        enc = ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "14", "-pix_fmt", "yuv444p"]
    cmd = ["ffmpeg", "-hide_banner", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba" if rgba else "rgb24",
           "-s", f"{w}x{h}", "-r", str(fps), "-i", "-"] + enc + [tmp]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        for fr in frames:
            p.stdin.write(np.ascontiguousarray(fr, dtype=np.uint8).tobytes())
        p.stdin.close()
        err = p.stderr.read().decode("utf-8", "replace")
        p.wait()
    except Exception:
        p.kill()
        raise
    if p.returncode != 0:
        raise RuntimeError(f"no se pudo codificar la capa {os.path.basename(ruta)}: {err[-400:]}")
    os.replace(tmp, ruta)


def _ruta(ctx, spec: dict, ext: str) -> str:
    return os.path.join(ctx.cache_dir, "efectos", "capas", hash_corto(spec) + ext)


def _tiempos(ctx, inst):
    """(t_sim de cada cuadro de la capa, t_local0). t_sim es el tiempo desde el inicio GLOBAL del efecto."""
    nf = int(math.ceil((inst.b - inst.a) * ctx.fps)) + 2
    g0 = (inst.ventana_global or (ctx.t0 + inst.a, 0))[0]
    base = ctx.t0 + inst.a - g0
    return base + np.arange(nf) / ctx.fps


# ====================================================================== dibujo en lienzo pequeño
def _pintar(can: np.ndarray, xs, ys, col, alfa=None):
    """Pinta puntos (x, y enteros) con color (N,3) o (3,) y alfa (N,) 0..1 sobre un lienzo RGBA."""
    h, w = can.shape[:2]
    xs = np.asarray(xs).astype(int)
    ys = np.asarray(ys).astype(int)
    ok = (xs >= 0) & (xs < w) & (ys >= 0) & (ys < h)
    if not ok.any():
        return
    xs, ys = xs[ok], ys[ok]
    col = np.asarray(col, dtype=np.float32)
    col = col[ok] if col.ndim == 2 else np.broadcast_to(col, (xs.size, 3))
    a = np.ones(xs.size, np.float32) if alfa is None else np.asarray(alfa, np.float32)[ok] if np.ndim(alfa) else \
        np.full(xs.size, float(alfa), np.float32)
    a8 = np.clip(a * 255, 0, 255)
    prev = can[ys, xs, 3].astype(np.float32)
    mejor = a8 >= prev
    can[ys[mejor], xs[mejor], :3] = col[mejor]
    can[ys[mejor], xs[mejor], 3] = a8[mejor]


def _rng(sem):
    return np.random.default_rng(sem & 0xFFFFFFFF)


# ====================================================================== partículas
def _gen_particulas(spec: dict, w: int, h: int, fps: int, tsim: np.ndarray, disparos: list, sem: int):
    """Generador de cuadros RGBA (h, w, 4) de un sistema de partículas. Unidades: píxeles de lienzo."""
    tipo = spec["tipo"]
    k = spec.get("cantidad", 1.0)
    esc = w / 480.0            # velocidades pensadas para un lienzo de 480 px de ancho
    rng = _rng(sem)

    if tipo == "chispas":
        pal = np.array(PALETAS.get(spec.get("paleta", "fuego"), PALETAS["fuego"]), np.float32)
        N = int(60 * k)
        rafagas = []
        for j, td in enumerate(disparos):
            r = _rng(sem + 7919 * (j + 1))
            ang = r.uniform(-math.pi, 0, N) if spec.get("hacia_arriba", True) else r.uniform(-math.pi, math.pi, N)
            ang = ang * 0.8 + (-math.pi / 2) * 0.2
            v = r.uniform(60, 260, N) * esc * spec.get("velocidad", 1.0)
            vida = r.uniform(0.35, 0.95, N)
            ox = spec["x"] * w + r.normal(0, 2 * esc, N)
            oy = spec["y"] * h + r.normal(0, 2 * esc, N)
            rafagas.append((td, ox, oy, np.cos(ang) * v, np.sin(ang) * v, vida))
        g = 220 * esc * spec.get("gravedad", 1.0)
        kd = 2.2

        def pos(tau, ox, oy, vx, vy):
            f = (1 - np.exp(-kd * tau)) / kd
            return ox + vx * f, oy + vy * f + 0.5 * g * tau * tau

        for t in tsim:
            can = np.zeros((h, w, 4), np.uint8)
            for td, ox, oy, vx, vy, vida in rafagas:
                tau = t - td
                if tau < 0 or tau > 1.2:
                    continue
                viva = tau < vida
                if not viva.any():
                    continue
                fr = np.clip(tau / vida, 0, 1)
                ci = np.minimum((fr * (len(pal) - 1)).astype(int), len(pal) - 1)
                col = pal[ci]
                al = np.where(viva, 1.0 - np.maximum(0, fr - 0.7) / 0.3, 0)
                for s, am in ((1.0 / fps * 1.5, 0.35), (1.0 / fps, 0.5), (1.0 / fps * 0.5, 0.75), (0.0, 1.0)):
                    x, y = pos(np.maximum(tau - s, 0), ox, oy, vx, vy)
                    _pintar(can, np.round(x), np.round(y), col * (0.75 + 0.25 * am), al * am)
                gr = viva & (fr < 0.45)
                x, y = pos(tau, ox[gr], oy[gr], vx[gr], vy[gr])
                for dx, dy in ((1, 0), (0, 1), (1, 1)):
                    _pintar(can, np.round(x) + dx, np.round(y) + dy, col[gr], al[gr] * 0.9)
            yield can

    elif tipo == "polvo":
        N = int(110 * k)
        x0, y0 = rng.uniform(0, w, N), rng.uniform(0, h, N)
        vx = rng.uniform(4, 16, N) * esc * spec.get("velocidad", 1.0) * rng.choice([-1, 1], N)
        vy = rng.uniform(-6, 2, N) * esc * spec.get("velocidad", 1.0)
        fase, om = rng.uniform(0, 6.28, N), rng.uniform(1.0, 3.5, N)
        grande = rng.random(N) < 0.35
        col = np.array(hex_rgb(spec.get("color", "#FFE9C4")), np.float32)
        for t in tsim:
            can = np.zeros((h, w, 4), np.uint8)
            x = (x0 + vx * t + 3 * esc * np.sin(t * 0.7 + fase)) % w
            y = (y0 + vy * t + 2 * esc * np.cos(t * 0.9 + fase)) % h
            al = 0.35 + 0.6 * (0.5 + 0.5 * np.sin(om * t + fase))
            _pintar(can, np.round(x), np.round(y), col, al)
            gx, gy = np.round(x[grande]), np.round(y[grande])
            for dx, dy in ((1, 0), (0, 1), (1, 1)):
                _pintar(can, gx + dx, gy + dy, col, al[grande] * 0.8)
            yield can

    elif tipo == "confeti":
        N = int(140 * k)
        pz = []
        modo = spec.get("modo", "canones")
        for j, td in enumerate(disparos):
            r = _rng(sem + 104729 * (j + 1))
            if modo == "canones":
                lado = r.choice([-1, 1], N)
                ox = np.where(lado < 0, 0.04 * w, 0.96 * w) + r.normal(0, 3, N)
                oy = np.full(N, h * 1.02)
                ang = np.where(lado < 0, r.uniform(-1.35, -0.95, N), r.uniform(-2.2, -1.8, N))
                v = r.uniform(380, 640, N) * esc
            else:
                ox = r.uniform(0, w, N)
                oy = r.uniform(-0.4 * h, 0, N)
                ang = r.uniform(1.4, 1.75, N)
                v = r.uniform(10, 40, N) * esc
            pz.append((td, ox, oy, np.cos(ang) * v, np.sin(ang) * v, r.integers(0, len(CONFETI), N),
                       r.uniform(0, 6.28, N), r.uniform(5, 11, N)))
        g, kd, vt = 260 * esc, 2.6, 38 * esc
        pal = np.array(CONFETI, np.float32)
        for t in tsim:
            can = np.zeros((h, w, 4), np.uint8)
            for td, ox, oy, vx, vy, ci, fa, om in pz:
                tau = t - td
                if tau < 0 or tau > 6:
                    continue
                f = (1 - np.exp(-kd * tau)) / kd
                x = ox + vx * f + 6 * esc * np.sin(tau * 2.3 + fa) * np.minimum(1, tau)
                # caída: balística con arrastre que tiende a velocidad terminal vt
                y = oy + vy * f + vt * tau + 0.5 * g * f * f * 0.9
                giro = np.sin(om * tau + fa)
                col = pal[ci] * (0.65 + 0.35 * np.abs(giro))[:, None]
                xr, yr = np.round(x), np.round(y)
                ancho = np.abs(giro) > 0.5
                for dx, dy in ((0, 0), (1, 0), (0, 1), (1, 1)):
                    _pintar(can, xr + dx, yr + dy, col, 1.0)
                _pintar(can, xr[ancho] + 2, yr[ancho], col[ancho], 1.0)
                _pintar(can, xr[ancho] + 2, yr[ancho] + 1, col[ancho], 1.0)
                _pintar(can, xr[~ancho], yr[~ancho] + 2, col[~ancho], 1.0)
                _pintar(can, xr[~ancho] + 1, yr[~ancho] + 2, col[~ancho], 1.0)
            yield can

    elif tipo == "estrellas":
        tasa = spec.get("tasa", 6.0) * k
        dur = tsim[-1] - tsim[0] + 1 if len(tsim) else 1
        n_c = int(tasa * (dur + 1))
        nac = list(rng.uniform(tsim[0] - 0.5 if len(tsim) else 0, (tsim[-1] if len(tsim) else 1), n_c))
        for j, td in enumerate(disparos):
            nac += list(td + _rng(sem + 31 * j).uniform(0, 0.08, int(6 * k)))
        nac = np.array(nac)
        M = nac.size
        r2 = _rng(sem + 3)
        xs = r2.uniform(0.04, 0.96, M) * w
        ys = r2.uniform(0.06, 0.94, M) * h * spec.get("alto", 1.0)
        tam = r2.integers(2, 6, M)
        vida = 0.55
        pal = np.array(PALETAS.get(spec.get("paleta", "oro"), PALETAS["oro"]), np.float32)
        for t in tsim:
            can = np.zeros((h, w, 4), np.uint8)
            tau = t - nac
            viva = (tau >= 0) & (tau < vida)
            if viva.any():
                fr = tau[viva] / vida
                s = np.sin(np.pi * fr)
                L = np.round(s * tam[viva] * 1.4).astype(int)
                x, y = np.round(xs[viva]), np.round(ys[viva])
                _pintar(can, x, y, pal[0], 1.0)
                for d in range(1, 5):
                    m = L >= d
                    c = pal[min(d, len(pal) - 1)]
                    a = 1.0 - 0.18 * d
                    for dx, dy in ((d, 0), (-d, 0), (0, d), (0, -d)):
                        _pintar(can, x[m] + dx, y[m] + dy, c, a)
                m = L >= 2
                for dx, dy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
                    _pintar(can, x[m] + dx, y[m] + dy, pal[1], 0.8)
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    _pintar(can, x[m] + dx, y[m] + dy, pal[0], 1.0)
            yield can

    elif tipo == "lluvia":
        N = int(170 * k)
        ang = math.radians(spec.get("angulo", 12))
        v = 520 * esc * spec.get("velocidad", 1.0)
        x0, y0 = rng.uniform(0, w * 1.3, N), rng.uniform(0, h, N)
        largo = rng.integers(3, 8, N)
        velo = rng.uniform(0.75, 1.25, N)
        col = np.array(hex_rgb(spec.get("color", "#BFD9FF")), np.float32)
        suelo = spec.get("suelo", 0.93) * h
        for t in tsim:
            can = np.zeros((h, w, 4), np.uint8)
            dy = v * velo * t
            y = (y0 + dy) % (h + 10) - 5
            x = (x0 - dy * math.tan(ang)) % (w * 1.3) - 0.15 * w
            for j in range(8):
                m = largo > j
                _pintar(can, np.round(x[m] + j * math.sin(ang)), np.round(y[m] - j * math.cos(ang)), col,
                        0.75 - 0.07 * j)
            # salpicaduras en el suelo
            nfr = int(t * fps)
            rs = _rng(sem + nfr)
            sx = rs.uniform(0, w, int(10 * k))
            for dx, dy2, a in ((0, 0, 0.8), (-1, -1, 0.6), (1, -1, 0.6), (-2, 0, 0.4), (2, 0, 0.4)):
                _pintar(can, np.round(sx + dx), np.full(sx.size, round(suelo + dy2)), col, a)
            yield can

    elif tipo == "humo":
        tasa = spec.get("tasa", 5.0) * k
        dur = (tsim[-1] - tsim[0] + 4) if len(tsim) else 4
        n_c = int(tasa * dur)
        t_ini = (tsim[0] - 3.5) if len(tsim) else 0
        nac = list(rng.uniform(t_ini, t_ini + dur, n_c))
        for j, td in enumerate(disparos):
            nac += list(td + _rng(sem + 17 * j).uniform(0, 0.15, int(10 * k)))
        nac = np.array(nac)
        M = nac.size
        r2 = _rng(sem + 5)
        ox = spec["x"] * w + r2.normal(0, spec.get("ancho", 0.08) * w, M)
        oy = spec["y"] * h + r2.normal(0, 3 * esc, M)
        vx = r2.normal(spec.get("viento", 8.0), 6, M) * esc
        vy = -r2.uniform(14, 30, M) * esc
        r0, r1 = r2.uniform(6, 10, M) * esc, r2.uniform(22, 42, M) * esc
        vida = r2.uniform(1.8, 3.2, M)
        base = np.array(hex_rgb(spec.get("color", "#8C8C96")), np.float32)
        bayer = (np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]) + 0.5) / 16
        B_ = np.tile(bayer, (h // 4 + 1, w // 4 + 1))[:h, :w]
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        for t in tsim:
            can = np.zeros((h, w, 4), np.uint8)
            dens = np.zeros((h, w), np.float32)
            luz = np.zeros((h, w), np.float32)
            tau = t - nac
            viva = np.where((tau >= 0) & (tau < vida))[0]
            for j in viva:
                fr = tau[j] / vida[j]
                cx = ox[j] + vx[j] * tau[j]
                cy = oy[j] + vy[j] * tau[j]
                r = r0[j] + (r1[j] - r0[j]) * math.sqrt(fr)
                x0_, x1_ = int(max(0, cx - r - 1)), int(min(w, cx + r + 2))
                y0_, y1_ = int(max(0, cy - r - 1)), int(min(h, cy + r + 2))
                if x1_ <= x0_ or y1_ <= y0_:
                    continue
                d = ((xx[y0_:y1_, x0_:x1_] - cx) ** 2 + (yy[y0_:y1_, x0_:x1_] - cy) ** 2) / (r * r)
                a = np.clip(1.25 - d, 0, 1) * (1 - fr) ** 1.1
                dens[y0_:y1_, x0_:x1_] = np.maximum(dens[y0_:y1_, x0_:x1_], a)
                sh = np.clip(1 - (((xx[y0_:y1_, x0_:x1_] - cx + 0.35 * r) ** 2 +
                                   (yy[y0_:y1_, x0_:x1_] - cy + 0.35 * r) ** 2) / (r * r * 0.5)), 0, 1)
                luz[y0_:y1_, x0_:x1_] = np.maximum(luz[y0_:y1_, x0_:x1_], sh * a)
            on = dens > B_ * 0.75
            col = base[None, None, :] * (0.8 + 0.45 * (luz > 0.25)[..., None])
            can[..., :3] = np.clip(col, 0, 255).astype(np.uint8)
            can[..., 3] = np.where(on, np.clip(120 + 120 * dens, 0, 230), 0).astype(np.uint8)
            yield can

    else:
        raise ValueError(f"tipo de partículas desconocido: {tipo}")


def _gen_vectorial(spec: dict, w: int, h: int, fps: int, tsim: np.ndarray, disparos: list, sem: int):
    """Speed lines, marco de impacto manga y ráfagas de luz (polígonos con Pillow)."""
    from PIL import Image, ImageDraw, ImageFilter
    tipo = spec["tipo"]
    rng = _rng(sem)
    cx, cy = spec.get("x", 0.5) * w, spec.get("y", 0.5) * h
    R = math.hypot(w, h)
    if tipo == "speed_lines":
        col = hex_rgb(spec.get("color", "#FFFFFF"))
        hueco = spec.get("hueco", 0.42)
        dens = int(90 * spec.get("cantidad", 1.0))
        for fi, t in enumerate(tsim):
            r = _rng(sem + int(t * fps) // max(1, spec.get("cambio", 2)))
            im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            dr = ImageDraw.Draw(im)
            angs = r.uniform(0, 2 * math.pi, dens)
            for a in angs:
                r0 = hueco * (0.8 + 0.4 * r.random()) * math.hypot(w * math.cos(a), h * math.sin(a)) / 2
                ancho = r.uniform(0.002, 0.012)
                p = [(cx + math.cos(a) * r0, cy + math.sin(a) * r0),
                     (cx + math.cos(a - ancho) * R, cy + math.sin(a - ancho) * R),
                     (cx + math.cos(a + ancho) * R, cy + math.sin(a + ancho) * R)]
                dr.polygon(p, fill=col + (int(255 * r.uniform(0.5, 0.95)),))
            yield np.asarray(im)
    elif tipo == "marco_manga":
        dur_c = spec.get("cuadros", 6) / fps
        for t in tsim:
            im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            activo = [td for td in disparos if 0 <= t - td < dur_c]
            if activo:
                fr = (t - activo[-1]) / dur_c
                r = _rng(sem + int(t * fps) // 2)
                dr = ImageDraw.Draw(im)
                # destello blanco radial en el centro (se apaga)
                if fr < 0.5:
                    dr.ellipse((cx - w * 0.6, cy - h * 0.6, cx + w * 0.6, cy + h * 0.6),
                               fill=(255, 255, 255, int(150 * (1 - fr * 2))))
                for a in r.uniform(0, 2 * math.pi, 150):
                    rr = math.hypot(w * math.cos(a), h * math.sin(a)) / 2 * r.uniform(0.45, 0.8)
                    an = r.uniform(0.006, 0.025)
                    dr.polygon([(cx + math.cos(a) * rr, cy + math.sin(a) * rr),
                                (cx + math.cos(a - an) * R, cy + math.sin(a - an) * R),
                                (cx + math.cos(a + an) * R, cy + math.sin(a + an) * R)], fill=(8, 8, 12, 255))
                g = int(min(w, h) * 0.035)
                dr.rectangle((0, 0, w, h), outline=(8, 8, 12, 255), width=g)
            yield np.asarray(im)
    else:
        raise ValueError(tipo)


def _gen_rafagas(spec, w, h, fps, tsim, disparos, sem):
    from PIL import Image, ImageDraw, ImageFilter
    rng = _rng(sem)
    cx, cy = spec.get("x", 0.5) * w, spec.get("y", -0.08) * h
    K = int(14 * spec.get("cantidad", 1.0))
    base = rng.uniform(0, 2 * math.pi, K)
    anchos = rng.uniform(0.03, 0.09, K)
    vel = rng.uniform(-0.08, 0.08, K)
    fases = rng.uniform(0, 6.28, K)
    col = hex_rgb(spec.get("color", "#FFD99A"))
    R = math.hypot(w, h) * 1.2
    for t in tsim:
        im = Image.new("L", (w, h), 0)
        dr = ImageDraw.Draw(im)
        pulso = 1.0
        if disparos:
            dts = [t - d for d in disparos if t >= d]
            if dts:
                pulso = 0.55 + 0.45 * math.exp(-min(dts) * 4)
            else:
                pulso = 0.55
        for a0, an, v, f in zip(base, anchos, vel, fases):
            a = a0 + v * t + 0.03 * math.sin(t * 0.8 + f)
            inten = int(255 * (0.35 + 0.35 * math.sin(t * 1.3 + f) ** 2) * pulso)
            dr.polygon([(cx, cy), (cx + math.cos(a - an) * R, cy + math.sin(a - an) * R),
                        (cx + math.cos(a + an) * R, cy + math.sin(a + an) * R)], fill=inten)
        im = im.filter(ImageFilter.GaussianBlur(max(2, w / 160)))
        L = np.asarray(im, np.float32) / 255
        yy = np.linspace(0, 1, h)[:, None]
        L = L * np.clip(1.15 - yy * 0.9, 0.1, 1)
        yield (L[..., None] * np.array(col, np.float32)).clip(0, 255).astype(np.uint8)


def _gen_leak(spec, w, h, fps, tsim, sem):
    rng = _rng(sem)
    pals = {"calida": [(255, 140, 40), (255, 80, 30), (255, 200, 120)],
            "magenta": [(255, 60, 160), (180, 40, 255), (255, 140, 90)],
            "fria": [(60, 160, 255), (120, 255, 230), (160, 120, 255)],
            "arcoiris": [(255, 80, 60), (255, 220, 60), (60, 200, 255), (200, 80, 255)]}
    pal = np.array(pals.get(spec.get("paleta", "calida")), np.float32)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    xx, yy = xx / w, yy / h
    nb = 4
    ph = rng.uniform(0, 6.28, (nb, 4))
    fr = rng.uniform(0.15, 0.45, (nb, 2)) * spec.get("velocidad", 1.0)
    rad = rng.uniform(0.18, 0.4, nb)
    for t in tsim:
        img = np.zeros((h, w, 3), np.float32)
        for j in range(nb):
            bx = 0.5 + 0.75 * math.sin(fr[j, 0] * t * 2 + ph[j, 0])
            by = 0.5 + 0.6 * math.sin(fr[j, 1] * t * 2 + ph[j, 1])
            d = ((xx - bx) ** 2 * 0.45 + (yy - by) ** 2) / (rad[j] ** 2)
            it = (0.55 + 0.45 * math.sin(t * 0.9 + ph[j, 2])) * np.exp(-d)
            img += it[..., None] * pal[j % len(pal)]
        borde = np.clip(1 - xx / 0.25, 0, 1) ** 2 * (0.5 + 0.5 * math.sin(t * 0.6 + ph[0, 3]))
        img += borde[..., None] * pal[0] * 0.9
        yield np.clip(img, 0, 255).astype(np.uint8)


def _gen_flare(spec, w, h, fps, tsim, t_total):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cxm, cym = w / 2, h / 2
    streak = np.array(hex_rgb(spec.get("color", "#9FD8FF")), np.float32)
    ghosts = [(0.35, 0.03, (120, 255, 170)), (0.6, 0.02, (255, 170, 90)), (0.8, 0.05, (140, 170, 255)),
              (1.0, 0.03, (255, 120, 200)), (1.3, 0.08, (110, 200, 255))]
    for t in tsim:
        p = min(max(t / max(t_total, 1e-3), 0), 1)
        p = p * p * (3 - 2 * p)
        sx = (spec["x0"] + (spec["x1"] - spec["x0"]) * p) * w
        sy = spec["y"] * h
        img = np.zeros((h, w, 3), np.float32)
        d2 = (xx - sx) ** 2 + (yy - sy) ** 2
        img += np.exp(-d2 / (2 * (0.02 * w) ** 2))[..., None] * np.array([255, 250, 235])
        img += np.exp(-d2 / (2 * (0.07 * w) ** 2))[..., None] * np.array([150, 130, 100]) * 0.6
        img += (np.exp(-((yy - sy) ** 2) / (2 * (0.004 * h + 0.7) ** 2)) *
                np.exp(-((xx - sx) ** 2) / (2 * (0.45 * w) ** 2)))[..., None] * streak * 0.9
        vx, vy = cxm - sx, cym - sy
        for k, r, c in ghosts:
            gx, gy = sx + 2 * vx * k, sy + 2 * vy * k      # a lo largo del eje fuente-centro
            dd = np.sqrt((xx - gx) ** 2 + (yy - gy) ** 2) / (r * w)
            anillo = np.exp(-((dd - 1) ** 2) / 0.02) * 0.5 + np.exp(-dd * dd * 1.5) * 0.35
            img += anillo[..., None] * np.array(c, np.float32) * 0.45
        yield np.clip(img, 0, 255).astype(np.uint8)


# ====================================================================== API
def capa_particulas(ctx, spec: dict, inst, disparos_locales: list) -> tuple[str, callable, int]:
    """(ruta .mov RGBA, generador, pix). Los disparos se pasan en segundos LOCALES de la toma."""
    pix = max(1, int(round(spec.get("pixel", 4) * ctx.s)))
    w, h = par(ctx.VW / pix), par(ctx.VH / pix)
    tsim = _tiempos(ctx, inst)
    desf = tsim[0] - inst.a if len(tsim) else 0     # t_sim = t_local + desf
    disp = [t + desf for t in disparos_locales]
    sem = int(hash_corto(spec, inst.ventana_global if inst.origen == "global" else (ctx.ref, inst.idx))[:8], 16)
    full = dict(spec, w=w, h=h, fps=ctx.fps, t=[round(float(tsim[0]), 4), len(tsim)], disp=[round(d, 4) for d in disp],
                sem=sem)
    ruta = _ruta(ctx, full, ".mov")
    vect = spec["tipo"] in ("speed_lines", "marco_manga")

    def gen(ruta=ruta):
        g = (_gen_vectorial if vect else _gen_particulas)(spec, w, h, ctx.fps, tsim, disp, sem)
        _ffmpeg_pipe(ruta, w, h, ctx.fps, True, g)
    return ruta, gen, pix


def capa_rgb(ctx, spec: dict, inst, disparos_locales: list | None = None) -> tuple[str, callable]:
    """Capas de luz RGB (fondo negro) para mezclar en screen: light_leak, flare, rafagas_luz."""
    tipo = spec["tipo"]
    div = {"light_leak": 12, "flare": 4, "rafagas_luz": 4}[tipo]
    w, h = par(ctx.VW / div), par(ctx.VH / div)
    tsim = _tiempos(ctx, inst)
    desf = tsim[0] - inst.a if len(tsim) else 0
    disp = [t + desf for t in (disparos_locales or [])]
    sem = int(hash_corto(spec, inst.ventana_global if inst.origen == "global" else (ctx.ref, inst.idx))[:8], 16)
    total = (inst.ventana_global[1] - inst.ventana_global[0]) if inst.ventana_global else (inst.b - inst.a)
    full = dict(spec, w=w, h=h, fps=ctx.fps, t=[round(float(tsim[0]), 4), len(tsim)], disp=disp, sem=sem,
                total=round(total, 3))
    ruta = _ruta(ctx, full, ".mp4")

    def gen(ruta=ruta):
        if tipo == "light_leak":
            g = _gen_leak(spec, w, h, ctx.fps, tsim, sem)
        elif tipo == "flare":
            g = _gen_flare(spec, w, h, ctx.fps, tsim, total)
        else:
            g = _gen_rafagas(spec, w, h, ctx.fps, tsim, disp, sem)
        _ffmpeg_pipe(ruta, w, h, ctx.fps, False, g)
    return ruta, gen


def textura_scanlines(cache_dir: str, W: int, H: int, intensidad: float, periodo: int) -> tuple[str, callable]:
    ruta = os.path.join(cache_dir, "efectos", "texturas", f"scan_{W}x{H}_{int(intensidad * 100)}_{periodo}.png")

    def gen(ruta=ruta):
        from PIL import Image
        a = np.zeros((H, W, 4), np.uint8)
        y = np.arange(H)
        fila = (y % periodo) >= periodo - max(1, periodo // 3)
        a[fila, :, 3] = int(200 * intensidad)
        # máscara de apertura RGB (columnas tenues)
        x = np.arange(W)
        for c in range(3):
            col = (x % 3) == c
            a[:, col, c] = 255
            a[:, col, 3] = np.maximum(a[:, col, 3], int(28 * intensidad))
        os.makedirs(os.path.dirname(ruta), exist_ok=True)
        tmp = ruta + sufijo_tmp() + ".png"
        Image.fromarray(a, "RGBA").save(tmp)
        os.replace(tmp, ruta)
    return ruta, gen
