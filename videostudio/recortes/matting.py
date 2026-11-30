# -*- coding: utf-8 -*-
"""Máscara de UN cuadro en alta calidad (para el freeze tipo sticker).

Receta (la de la entrevista v2, con modelos ligeros y locales):
1. Caja de la persona con el segmentador de selfie (rápido).
2. Selfie MULTICLASE (fondo/pelo/piel/ropa/otros, 16 MB) sobre dos recortes: el CUERPO (cuadrado alrededor de la caja)
   y la CABEZA AMPLIADA (cuadrado de la parte de arriba): el pelo se resuelve con ~2× más píxeles. Se mezclan con un
   peso suave (manda la cabeza arriba).
3. Limpieza + interior grueso opaco (manos movidas, palmas).
4. Borde con guided filter a color a resolución completa, solo en la banda del contorno.
5. Opcional (`DEVEYES_RECORTES_MATTING=1`): **matting de forma cerrada** (Levin; pymatting) por mosaicos solo donde hay
   zona desconocida, con confianza (donde el modelo estaba seguro y el matting discrepa mucho manda el modelo).
   Medido el 9-nov: casi sin diferencia visible y 23–256 s por cuadro (numba compila la primera vez) → apagado.
6. Velo < 2 % fuera.

    from videostudio.recortes import matting
    a = matting.mascara_alta(rgb_u8)          # float32 H×W 0..1
"""
from __future__ import annotations

import os

import numpy as np

from . import refinar as rf

MOSAICO, SOLAPE = 192, 32
# Closed-form: medido el 9-nov casi sin diferencia visible frente al guided filter a color y cuesta 23–256 s por cuadro
# (numba compila la primera vez): queda opcional con DEVEYES_RECORTES_MATTING=1.
USAR_MATTING = os.environ.get("DEVEYES_RECORTES_MATTING") == "1"


def _preparar_numba(cache_dir: str | None):
    """pymatting compila con numba y guarda caché: que sea en NUESTRA caché, no junto al paquete instalado."""
    if cache_dir and not os.environ.get("NUMBA_CACHE_DIR"):
        d = os.path.join(cache_dir, "numba")
        os.makedirs(d, exist_ok=True)
        os.environ["NUMBA_CACHE_DIR"] = d


def _cuadrado(x0, y0, x1, y1, W, H, extra=1.10, minimo=0):
    lado = int(max(x1 - x0, y1 - y0, minimo) * extra)
    lado = max(16, min(lado, max(W, H)))
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    X0 = int(np.clip(cx - lado // 2, 0, max(0, W - lado)))
    Y0 = int(np.clip(cy - lado // 2, 0, max(0, H - lado)))
    return X0, Y0, min(W, X0 + lado), min(H, Y0 + lado)


def _inferir(seg, rgb, caja) -> np.ndarray:
    """Persona en la caja (resto 0), a la resolución del cuadro."""
    import cv2
    H, W = rgb.shape[:2]
    X0, Y0, X1, Y1 = caja
    rec = rgb[Y0:Y1, X0:X1]
    lado = 512                                     # el modelo es de 256: 512 basta y ahorra memoria
    esc = min(1.0, lado / float(max(rec.shape[:2])))
    chico = cv2.resize(rec, (max(8, int(rec.shape[1] * esc)), max(8, int(rec.shape[0] * esc))),
                       interpolation=cv2.INTER_AREA) if esc < 1 else rec
    p = seg.persona(chico)
    a = np.zeros((H, W), np.float32)
    a[Y0:Y1, X0:X1] = cv2.resize(p, (X1 - X0, Y1 - Y0), interpolation=cv2.INTER_LINEAR)
    return a


def _cf_mosaico(I, tri, maxiter=1200):
    """Closed-form por mosaicos que tocan zona desconocida (NaN donde no hay de dónde aprender)."""
    from pymatting import estimate_alpha_cf
    h, w = tri.shape
    m = tri.copy()
    desc = (tri > 0) & (tri < 1)
    paso = MOSAICO - 2 * SOLAPE
    for y in range(0, h, paso):
        for x in range(0, w, paso):
            ya, yb = max(0, y - SOLAPE), min(h, y + paso + SOLAPE)
            xa, xb = max(0, x - SOLAPE), min(w, x + paso + SOLAPE)
            iy0, iy1, ix0, ix1 = y, min(h, y + paso), x, min(w, x + paso)
            if not desc[iy0:iy1, ix0:ix1].any():
                continue
            t = tri[ya:yb, xa:xb]
            if not ((t == 1).any() and (t == 0).any()):
                m[iy0:iy1, ix0:ix1] = np.where(desc[iy0:iy1, ix0:ix1], np.nan, m[iy0:iy1, ix0:ix1])
                continue
            r = estimate_alpha_cf(I[ya:yb, xa:xb], t, laplacian_kwargs=dict(epsilon=1e-6, radius=1),
                                  cg_kwargs=dict(maxiter=maxiter))
            m[iy0:iy1, ix0:ix1] = r[iy0 - ya:iy1 - ya, ix0 - xa:ix1 - xa]
    return m


def refinar_matting(rgb, a, *, banda_fg=7, banda_bg=9):
    """Trimapa desde el alfa del modelo, closed-form en la banda y confianza (la del modelo manda donde discrepa
    mucho estando seguro). Devuelve (alfa final, alfa del matting, trimapa)."""
    import cv2
    H, W = a.shape
    caja = rf.caja_persona(a, 0.02)
    if caja is None:
        return a, a, a
    x0, y0, x1, y1 = caja
    x0, y0, x1, y1 = max(0, x0 - 24), max(0, y0 - 24), min(W, x1 + 25), min(H, y1 + 25)
    I = rgb[y0:y1, x0:x1].astype(np.float64) / 255.0
    aa = a[y0:y1, x0:x1].astype(np.float64)
    fg = cv2.erode((aa > 0.95).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (banda_fg, banda_fg)))
    bg = cv2.erode((aa < 0.03).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (banda_bg, banda_bg)))
    tri = np.full(aa.shape, 0.5)
    tri[fg > 0] = 1.0
    tri[bg > 0] = 0.0
    m = _cf_mosaico(I, tri)
    m = np.where(np.isnan(m), aa, m).clip(0, 1)
    desacuerdo = np.abs(m - aa)
    seguro = (aa < 0.08) | (aa > 0.92)
    w = np.where(seguro & (desacuerdo > 0.35), 0.0, 1.0).astype(np.float32)
    w = cv2.GaussianBlur(w, (0, 0), 1.5)
    out = a.copy()
    out[y0:y1, x0:x1] = (w * m + (1 - w) * aa).astype(np.float32)
    tri_full = np.zeros_like(a)
    tri_full[y0:y1, x0:x1] = tri
    return out, m.astype(np.float32), tri_full


def refinar_guiado(rgb, a, r: int = 3, eps: float = 2e-4) -> np.ndarray:
    """Borde pegado a los bordes reales del cuadro (guided filter a color a resolución completa), solo en la banda
    del contorno (lo de la v2 para «texto detrás», aquí para el freeze)."""
    q = rf.guiado_rapido(rgb, a, r=r, eps=eps, s=1)
    m = rf.banda(a, 6)
    out = a.copy()
    out[m] = q[m]
    return out


def mascara_alta(rgb, *, selfie=None, multiclase=None, cache_dir: str | None = None, matting: bool = True,
                 info: dict | None = None) -> np.ndarray:
    """Máscara de alta calidad de un cuadro RGB uint8 (cualquier tamaño; recomendado lado corto ≤ 1080)."""
    import cv2
    import time
    from .modelos import Segmentador
    t0 = time.perf_counter()
    H, W = rgb.shape[:2]
    cerrar = []
    if selfie is None:
        selfie = Segmentador("selfie")
        cerrar.append(selfie)
    try:
        if multiclase is None:
            try:
                multiclase = Segmentador("multiclase")
                cerrar.append(multiclase)
            except RuntimeError:
                multiclase = selfie            # sin multiclase (sin red): el de selfie hace todo
        base = _inferir(selfie, rgb, (0, 0, W, H))
        caja = rf.caja_persona(base, 0.4)
        if caja is None:
            return np.zeros((H, W), np.float32)
        x0, y0, x1, y1 = caja
        cuerpo = _cuadrado(x0, y0 - int(0.03 * H), x1, y1 + int(0.01 * H), W, H)
        a_c = _inferir(multiclase, rgb, cuerpo)
        b = a_c > 0.5
        if b.any():
            ys = np.where(b.any(1))[0]
            top = int(ys.min())
            filas = b[top:top + int(0.22 * max(H, W))]
            xs = np.where(filas.any(0))[0]
            cab = _cuadrado(int(xs.min()), top - int(0.015 * H), int(xs.max()), top + int(0.27 * max(H, W)), W, H,
                            extra=1.08, minimo=int(0.5 * min(W, H)))
            a_h = _inferir(multiclase, rgb, cab)
            X0, Y0, X1, Y1 = cab
            wgt = np.zeros((H, W), np.float32)
            wgt[Y0:Y1, X0:X1] = 1.0
            caida = max(8, int(0.25 * (Y1 - Y0)))
            wgt[Y1 - caida:Y1, X0:X1] *= np.linspace(1, 0, caida, dtype=np.float32)[:, None]
            wgt = cv2.GaussianBlur(wgt, (0, 0), max(2.0, 0.006 * max(W, H))) * (wgt > 0)
            a = wgt * a_h + (1 - wgt) * a_c
        else:
            a = a_c
        # el multiclase deja un velo de «persona» ~0.05–0.1 en todo el fondo: fuera
        a = rf.recortar_halo(a, 0.12)
        a = rf.solidificar(rf.limpiar(a), radio=max(3, int(0.006 * max(W, H))))
        t1 = time.perf_counter()
        a = refinar_guiado(rgb, a)
        if matting and USAR_MATTING:
            _preparar_numba(cache_dir)
            a, _, _ = refinar_matting(rgb, a)
            a = rf.limpiar(a)
        a = rf.recortar_halo(a, 0.02)
        if info is not None:
            info.update({"ms_modelos": round((t1 - t0) * 1000), "ms_matting": round((time.perf_counter() - t1) * 1000),
                         "cajas": {"cuerpo": list(cuerpo), "cabeza": list(cab) if b.any() else None}})
        return a.astype(np.float32)
    finally:
        for s in cerrar:
            s.cerrar()
