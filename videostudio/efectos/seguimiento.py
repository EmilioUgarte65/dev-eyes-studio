# -*- coding: utf-8 -*-
"""Seguimiento aproximado del sujeto: centroide del movimiento por diferencia de cuadros (OpenCV/numpy).

Se decodifica el tramo de la fuente a baja resolución (192 px de ancho, gris), se calcula la diferencia
entre cuadros, se limpia (desenfoque + umbral + apertura morfológica para quitar lluvia y ruido fino) y
se toma el centroide ponderado de la energía de movimiento. Luego se agrega por ventanas de 0.25 s con
mediana ponderada, se rellena donde no hubo movimiento y se suaviza con un filtro gaussiano. El
resultado se cachea en JSON por (archivo, inicio, duración).
"""
from __future__ import annotations

import json
import os
import subprocess

import numpy as np

from .nucleo import sufijo_tmp, hash_corto

ANCHO = 192


def _probe_wh(src: str) -> tuple[int, int]:
    p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                        "-of", "csv=p=0", src], capture_output=True, text=True)
    w, h = p.stdout.strip().split("\n")[0].split(",")[:2]
    return int(w), int(h)


_WH = {}


def dimensiones(src: str) -> tuple[int, int]:
    if src not in _WH:
        _WH[src] = _probe_wh(src)
    return _WH[src]


def centroides(src: str, ss: float, dur_src: float, recorte: int, cache_dir: str,
               paso: float = 0.25, suavizado: float = 0.6, excluir_y: float = 0.0) -> dict:
    """Devuelve {'t': [...], 'x': [...], 'y': [...]} en segundos de FUENTE relativos a ss, x/y 0..1.
    `excluir_y`: fracción superior del cuadro que no cuenta (el HUD animado no debe arrastrar a la cámara)."""
    from videostudio.engine.cache import id_archivo
    extra = (round(excluir_y, 3),) if excluir_y else ()
    k = hash_corto("seg", id_archivo(src), round(ss, 3), round(dur_src, 3), recorte, paso, suavizado, *extra)
    d = os.path.join(cache_dir, "efectos", "seguimiento")
    os.makedirs(d, exist_ok=True)
    ruta = os.path.join(d, k + ".json")
    if os.path.exists(ruta):
        with open(ruta, encoding="utf-8") as fh:
            return json.load(fh)
    W0, H0 = dimensiones(src)
    from videostudio.engine.recorte import filtro as filtro_recorte, tamano as tamano_recorte
    W0, H0 = tamano_recorte(W0, H0, recorte)
    h = max(8, int(round(ANCHO * H0 / W0 / 2)) * 2)
    vf = (filtro_recorte(recorte) + "," if recorte else "") + \
        f"scale={ANCHO}:{h}:flags=area,format=gray"
    p = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{ss:.3f}", "-t", f"{dur_src:.3f}", "-i", src, "-vf", vf,
                        "-f", "rawvideo", "-"], capture_output=True)
    fr = np.frombuffer(p.stdout, np.uint8)
    nfr = fr.size // (ANCHO * h)
    if nfr == 0:   # una imagen fija (captura de pantalla): con -ss ffmpeg 8 no da ningún cuadro; sin -ss da uno
        p = subprocess.run(["ffmpeg", "-v", "error", "-i", src, "-frames:v", "1", "-vf", vf, "-f", "rawvideo", "-"],
                           capture_output=True)
        fr = np.frombuffer(p.stdout, np.uint8)
        nfr = fr.size // (ANCHO * h)
    fps_src = nfr / max(dur_src, 1e-3)
    fr = fr[:nfr * ANCHO * h].reshape(nfr, h, ANCHO).astype(np.float32)
    if excluir_y:
        fr = fr.copy()
        fr[:, :int(h * excluir_y)] = 0
    res = _calcular(fr, fps_src, paso, suavizado)
    tmp = ruta + sufijo_tmp()
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(res, fh)
    os.replace(tmp, ruta)
    return res


def _calcular(fr: np.ndarray, fps_src: float, paso: float, suavizado: float) -> dict:
    import cv2
    n, h, w = fr.shape
    ys, xs = np.mgrid[0:h, 0:w]
    pts = []  # (t, x, y, peso)
    ker = np.ones((3, 3), np.uint8)
    for i in range(1, n):
        d = np.abs(fr[i] - fr[i - 1])
        d = cv2.GaussianBlur(d, (0, 0), 1.5)
        m = (d > 12).astype(np.uint8)
        m = cv2.morphologyEx(m, cv2.MORPH_OPEN, ker)
        e = d * m
        s = float(e.sum())
        if s > 50:
            pts.append((i / fps_src, float((e * xs).sum() / s) / w, float((e * ys).sum() / s) / h, s))
    dur = n / fps_src if fps_src > 0 else 0.0     # sin cuadros (o uno solo): sin movimiento → encuadre al centro
    ts = np.arange(0, dur + paso, paso)
    cx, cy, ok = np.full(ts.size, np.nan), np.full(ts.size, np.nan), np.zeros(ts.size, bool)
    if pts:
        P = np.array(pts)
        for j, t in enumerate(ts):
            sel = P[np.abs(P[:, 0] - t) <= paso]
            if sel.size:
                wts = sel[:, 3]
                cx[j] = _mediana_pond(sel[:, 1], wts)
                cy[j] = _mediana_pond(sel[:, 2], wts)
                ok[j] = True
    if not ok.any():
        cx[:], cy[:] = 0.5, 0.5
    else:
        idx = np.arange(ts.size)
        cx = np.interp(idx, idx[ok], cx[ok])
        cy = np.interp(idx, idx[ok], cy[ok])
    sig = max(suavizado / paso, 0.5)
    cx, cy = _gauss(cx, sig), _gauss(cy, sig)
    return {"t": [round(float(t), 3) for t in ts], "x": [round(float(v), 4) for v in cx],
            "y": [round(float(v), 4) for v in cy]}


def _mediana_pond(v, w):
    o = np.argsort(v)
    v, w = v[o], w[o]
    c = np.cumsum(w)
    return float(v[np.searchsorted(c, c[-1] / 2)])


def _gauss(a: np.ndarray, sig: float) -> np.ndarray:
    r = int(3 * sig) + 1
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sig) ** 2)
    k /= k.sum()
    pad = np.pad(a, r, mode="edge")
    return np.convolve(pad, k, mode="valid")


def expr_lineal(ts: list, vs: list, var: str, maxpts: int = 24) -> str:
    """Expresión de ffmpeg lineal por tramos que pasa por (ts, vs). Submuestrea a `maxpts` puntos."""
    if len(ts) > maxpts:
        idx = np.linspace(0, len(ts) - 1, maxpts).round().astype(int)
        ts = [ts[i] for i in idx]
        vs = [vs[i] for i in idx]
    from .nucleo import n
    e = n(vs[0])
    for (t0, v0), (t1, v1) in zip(zip(ts, vs), zip(ts[1:], vs[1:])):
        dv = v1 - v0
        if abs(dv) < 1e-4:
            continue
        e += f"+{n(dv)}*clip(({var}-{n(t0)})/{n(max(t1 - t0, 1e-3))},0,1)"
    return e


# ====================================================================== reencuadre profesional (30-sep-2026)
def trayectoria(c: dict, cw: float, W0: float, vel_max: float = 0.35, anticipacion: float = 0.3,
                zona_muerta: float = 0.12) -> list[float]:
    """x (px de fuente) de la esquina izquierda de un recorte de ancho `cw` que sigue al sujeto como un camarógrafo:
    * anticipación: apunta a donde estará el sujeto dentro de `anticipacion` s;
    * zona muerta: no se mueve mientras el sujeto siga dentro del `zona_muerta` central del recorte (sin temblores);
    * límite de velocidad: nunca más de `vel_max` anchos de fuente por segundo (pasada hacia delante y hacia atrás,
      así los movimientos grandes empiezan antes en vez de dar tirones);
    * suavizado final corto."""
    ts = np.asarray(c["t"], float)
    xs = np.asarray(c["x"], float)
    if ts.size < 2:
        return [float(min(max(xs[0] * W0 - cw / 2, 0), W0 - cw))] * max(1, ts.size)
    xa = np.interp(ts + anticipacion, ts, xs)
    lim = max(W0 - cw, 0.0)
    tgt = np.clip(xa * W0 - cw / 2, 0, lim)
    dz = zona_muerta * cw
    pos = np.empty_like(tgt)
    pos[0] = tgt[0]
    for i in range(1, tgt.size):
        d = tgt[i] - pos[i - 1]
        pos[i] = pos[i - 1] + (d - np.sign(d) * dz if abs(d) > dz else 0.0)
    dt = np.diff(ts)
    vmax = vel_max * W0
    for i in range(1, pos.size):                       # hacia delante
        m = vmax * dt[i - 1]
        pos[i] = min(max(pos[i], pos[i - 1] - m), pos[i - 1] + m)
    for i in range(pos.size - 2, -1, -1):              # hacia atrás: anticipa los movimientos grandes
        m = vmax * dt[i]
        pos[i] = min(max(pos[i], pos[i + 1] - m), pos[i + 1] + m)
    pos = _gauss(pos, 1.0)
    return [float(v) for v in np.clip(pos, 0, lim)]


def dispersion(c: dict) -> tuple[float, float]:
    """(centro medio, rango p10-p90) de x del sujeto (0..1): acción centrada y compacta -> recorte seguro."""
    xs = np.asarray(c["x"], float)
    if xs.size == 0:
        return 0.5, 1.0
    return float(xs.mean()), float(np.percentile(xs, 90) - np.percentile(xs, 10))


def detectar_hud(src: str, recorte, cache_dir: str, n: int = 24) -> dict | None:
    """HUD del juego: píxeles con detalle que casi no cambian a lo largo de la grabación, en la franja superior
    (marcadores, monedas, combos). Devuelve {"caja": [x0, y0, x1, y1], "partes": [[x0, y0, x1, y1], ...]} (0..1 del
    cuadro recortado; partes de izquierda a derecha) o None si no hay uno claro. Se cachea por archivo."""
    from videostudio.engine.cache import id_archivo
    k = hash_corto("hud2", id_archivo(src), recorte, n)
    d = os.path.join(cache_dir, "efectos", "seguimiento")
    os.makedirs(d, exist_ok=True)
    ruta = os.path.join(d, k + ".json")
    if os.path.exists(ruta):
        with open(ruta, encoding="utf-8") as fh:
            return json.load(fh).get("hud")
    import cv2
    from videostudio.engine.recorte import filtro as filtro_recorte, tamano as tamano_recorte
    W0, H0 = dimensiones(src)
    W0, H0 = tamano_recorte(W0, H0, recorte)
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", src],
                               capture_output=True, text=True).stdout.strip() or 0)
    w = 384
    h = max(8, int(round(w * H0 / W0 / 2)) * 2)
    frames = []
    for i in range(n):
        t = dur * (i + 0.5) / n
        vf = (filtro_recorte(recorte) + "," if recorte else "") + f"scale={w}:{h}:flags=area,format=gray"
        p = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", src, "-frames:v", "1", "-vf", vf,
                            "-f", "rawvideo", "-"], capture_output=True)
        if len(p.stdout) == w * h:
            frames.append(np.frombuffer(p.stdout, np.uint8).reshape(h, w).astype(np.float32))
    hud = None
    if len(frames) >= 8:
        F = np.stack(frames)
        med = np.median(F, axis=0)
        estable = (np.abs(F - med) < 14).mean(axis=0) > 0.6        # igual en >60 % (hay menús y otras escenas)
        g = np.abs(cv2.Sobel(med, cv2.CV_32F, 1, 0)) + np.abs(cv2.Sobel(med, cv2.CV_32F, 0, 1))
        m = (estable & (g > 40)).astype(np.uint8)
        m[int(h * 0.3):] = 0                                       # HUD: franja superior
        m = cv2.dilate(m, np.ones((9, 15), np.uint8))
        nlab, lab, st, _ = cv2.connectedComponentsWithStats(m)
        cajas = sorted([st[i] for i in range(1, nlab) if st[i][4] > 0.004 * w * h], key=lambda b: b[0])
        if cajas:
            partes = [[round(b[0] / w, 3), round(b[1] / h, 3), round((b[0] + b[2]) / w, 3), round((b[1] + b[3]) / h, 3)]
                      for b in cajas]
            caja = [min(p[0] for p in partes), min(p[1] for p in partes), max(p[2] for p in partes),
                    max(p[3] for p in partes)]
            if caja[3] - caja[1] < 0.4:
                firmas = [_firma(med, p) for p in partes]
                hud = {"caja": caja, "partes": partes, "firmas": firmas}
    tmp = ruta + sufijo_tmp()
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"hud": hud}, fh)
    os.replace(tmp, ruta)
    return hud


def _firma(gris: np.ndarray, p) -> list:
    """Miniatura 16x8 (gris, 0..255) de la región p del cuadro: para saber si el HUD está en pantalla."""
    import cv2
    h, w = gris.shape
    x0, y0, x1, y1 = int(p[0] * w), int(p[1] * h), max(int(p[2] * w), int(p[0] * w) + 2), max(int(p[3] * h), int(p[1] * h) + 2)
    return [int(v) for v in cv2.resize(gris[y0:y1, x0:x1].astype(np.float32), (16, 8), interpolation=cv2.INTER_AREA).ravel()]


def hud_visible(src: str, t: float, recorte, parte, firma, umbral: float = 28.0) -> bool:
    """¿La parte del HUD está en pantalla en el segundo t? (menús, cinemáticas y videos no la tienen)."""
    from videostudio.engine.recorte import filtro as filtro_recorte, tamano as tamano_recorte
    W0, H0 = tamano_recorte(*dimensiones(src), recorte)
    w = 384
    h = max(8, int(round(w * H0 / W0 / 2)) * 2)
    vf = (filtro_recorte(recorte) + "," if recorte else "") + f"scale={w}:{h}:flags=area,format=gray"
    p = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, t):.2f}", "-i", src, "-frames:v", "1", "-vf", vf,
                        "-f", "rawvideo", "-"], capture_output=True)
    if len(p.stdout) != w * h:
        return False
    g = np.frombuffer(p.stdout, np.uint8).reshape(h, w).astype(np.float32)
    return float(np.abs(np.array(_firma(g, parte), np.float32) - np.array(firma, np.float32)).mean()) < umbral
