# -*- coding: utf-8 -*-
"""Grano de película determinista: función pura de (t, semilla), sin estado entre cuadros (se puede componer por
tramos en varios procesos y da los mismos bytes).

    from videostudio.cuadro import grano
    out = grano.aplicar(img_u8, t=3.4, spec=0.25, semilla=7)
    out = grano.aplicar(img_u8, 3.4, {"fuerza": 0.25, "tamano": 1.5, "color": 0.2}, 7)

`spec`: número 0..1 (fuerza) o {"fuerza": 0..1, "tamano": 1..3 (px del grano a 1080; 1.5), "color": 0..1 (0 = grano
de luminancia)}. Fuerza 0.25 ≈ desviación de 4 niveles (de 255) en los medios tonos. Costo: ~4–6 ms por cuadro a
1080×1920 (texturas pre-generadas, una ventana distinta por cuadro y `cv2.addWeighted`).
"""
from __future__ import annotations

import functools
import hashlib

_N_TEX = 6
_MARGEN = 48


def normalizar(spec) -> dict | None:
    """{fuerza, tamano, color} o None si no hay grano."""
    if spec is None or spec is False:
        return None
    if isinstance(spec, (int, float)) and not isinstance(spec, bool):
        spec = {"fuerza": float(spec)}
    if not isinstance(spec, dict):
        return None
    f = float(spec.get("fuerza", 0.25) or 0.0)
    if f <= 0:
        return None
    return {"fuerza": min(1.0, f), "tamano": max(1.0, min(3.0, float(spec.get("tamano", 1.5) or 1.5))),
            "color": max(0.0, min(1.0, float(spec.get("color", 0.0) or 0.0)))}


def validar(spec, donde: str) -> list[str]:
    if spec is None or spec is False:
        return []
    if isinstance(spec, bool):
        return [f"{donde}: usa un número 0..1 o {{\"fuerza\": ...}}"]
    if isinstance(spec, (int, float)):
        return [] if 0 <= spec <= 1 else [f"{donde}: la fuerza del grano va de 0 a 1 (vale {spec})"]
    if not isinstance(spec, dict):
        return [f"{donde}: usa un número 0..1 o {{\"fuerza\", \"tamano\", \"color\"}}"]
    errs = []
    for k, v in spec.items():
        if k not in ("fuerza", "tamano", "color"):
            errs.append(f"{donde}: campo no reconocido '{k}' (usa fuerza/tamano/color)")
        elif not isinstance(v, (int, float)) or isinstance(v, bool):
            errs.append(f"{donde}.{k}: debe ser un número")
    return errs


@functools.lru_cache(maxsize=4)
def _texturas(W: int, H: int, tamano: float, color: float, semilla: int):
    """_N_TEX texturas uint8 (H+M, W+M, 3) centradas en 128 con desviación ~32 (se generan a baja resolución y se
    suben con interpolación bilineal: grano orgánico y ~0.1 s por textura a 1080×1920)."""
    import cv2
    import numpy as np
    rng = np.random.default_rng(int(semilla) & 0x7FFFFFFF)
    Wt, Ht = W + _MARGEN, H + _MARGEN
    w0, h0 = max(8, int(Wt / tamano)), max(8, int(Ht / tamano))
    out = []
    for _ in range(_N_TEX):
        y = rng.standard_normal((h0, w0), dtype=np.float32)
        y = cv2.resize(y, (Wt, Ht), interpolation=cv2.INTER_LINEAR)
        k = 1.0 / max(float(y[::7, ::7].std()), 1e-6)
        if color > 0:
            c = rng.standard_normal((h0, w0, 3), dtype=np.float32)
            c = cv2.resize(c, (Wt, Ht), interpolation=cv2.INTER_LINEAR)
            kc = 1.0 / max(float(c[::7, ::7].std()), 1e-6)
            n = cv2.merge([y * (k * (1 - color))] * 3) + c * (kc * color)
            out.append(np.clip(n * 32.0 + 128.0, 0, 255).astype(np.uint8))
        else:
            m = np.clip(y * (32.0 * k) + 128.0, 0, 255).astype(np.uint8)
            out.append(cv2.merge([m, m, m]))
    return out


def _sorteo(t: float, semilla: int) -> tuple[int, int, int]:
    h = hashlib.blake2b(f"{int(round(t * 1000))}:{int(semilla)}".encode(), digest_size=8).digest()
    return h[0] % _N_TEX, int.from_bytes(h[1:3], "little") % _MARGEN, int.from_bytes(h[3:5], "little") % _MARGEN


def aplicar(img_u8, t: float, spec, semilla: int = 0):
    """Grano sobre un cuadro uint8 RGB. Sin grano → el MISMO arreglo. Pura de (img, t, spec, semilla)."""
    s = normalizar(spec)
    if s is None:
        return img_u8
    import cv2
    H, W = img_u8.shape[:2]
    tex = _texturas(W, H, round(s["tamano"], 3), round(s["color"], 3), int(semilla))
    k, dx, dy = _sorteo(t, semilla)
    n = tex[k][dy:dy + H, dx:dx + W]
    a = 4.0 / 32.0 * (s["fuerza"] / 0.25)   # fuerza 0.25 → desviación de 4 niveles
    return cv2.addWeighted(img_u8, 1.0, n, a, -128.0 * a)
