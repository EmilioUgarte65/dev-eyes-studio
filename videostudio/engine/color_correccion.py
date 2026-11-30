# -*- coding: utf-8 -*-
"""Corrección de color básica por toma y «color match» (bloque E del editor, 5-oct-2026). CONECTADA al motor
(5-oct-2026): la toma lleva `"color": {...}` en el plan (schema tomaBase.color) y `engine/video.py` agrega
`filtro(color)` al final de la cadena de la toma (también en tomas con efectos). Sin `color`, la toma y su clave de
caché no cambian. Color match: `igualar_tomas(ref, t_ref, obj, t_obj)` mide un cuadro de cada fuente y devuelve los
parámetros para `color` (exposición, ganancia por canal y contraste). LUT: `"lut": "C:/…/look.cube"` (p. ej. el
.cube del kit de marca) se aplica al final, con `lut_intensidad` < 1 mezclada en la caché.

    from videostudio.engine.color_correccion import filtro, igualar, estadisticas
    filtro({"exposicion": 0.3, "temperatura": -10, "contraste": 1.1, "saturacion": 1.2, "curva": "s_suave"})
        -> "eq=brightness=...:contrast=...:saturation=...,colortemperature=...,curves=..."   (cadena de ffmpeg)
    igualar(estadisticas(ref_rgb), estadisticas(obj_rgb)) -> params para `filtro` (color match por medias/desv.)

Parámetros (todos opcionales): exposicion (EV, -2..2), contraste (0.5..2), saturacion (0..3), temperatura
(-100 frío .. 100 cálido), tinte (-100 verde .. 100 magenta), gamma (0.5..2), curva ("s_suave" | "s_fuerte" |
"desvanecida" | lista de puntos [[x, y], …] 0-1), ganancia_rgb ([r, g, b] multiplicadores).
"""
from __future__ import annotations

import math

CURVAS = {"s_suave": "0/0 0.25/0.21 0.5/0.5 0.75/0.79 1/1", "s_fuerte": "0/0 0.25/0.16 0.5/0.5 0.75/0.84 1/1",
          "desvanecida": "0/0.08 0.5/0.5 1/0.94"}


def filtro(p: dict | None) -> str:
    """Cadena de filtros de ffmpeg para la corrección `p` ("" si no hay nada que hacer)."""
    p = p or {}
    partes = []
    exp = float(p.get("exposicion", 0) or 0)
    con = float(p.get("contraste", 1) or 1)
    sat = float(p.get("saturacion", 1) if p.get("saturacion") is not None else 1)
    gam = float(p.get("gamma", 1) or 1)
    if abs(exp) > 1e-3 or abs(con - 1) > 1e-3 or abs(sat - 1) > 1e-3 or abs(gam - 1) > 1e-3:
        # exposición en EV → ganancia lineal aproximada sobre el brillo de eq (−1..1)
        br = max(-1.0, min(1.0, (2 ** exp - 1) * 0.25))
        partes.append(f"eq=brightness={br:.4f}:contrast={con:.4f}:saturation={sat:.4f}:gamma={gam:.4f}")
    temp = float(p.get("temperatura", 0) or 0)
    if abs(temp) > 0.5:
        partes.append(f"colortemperature=temperature={int(6500 - temp * 35)}")
    tinte = float(p.get("tinte", 0) or 0)
    g = p.get("ganancia_rgb")
    if abs(tinte) > 0.5 or g:
        r, gg, b = (g or [1, 1, 1])
        gg = gg * (1 - tinte / 400)
        partes.append(f"colorchannelmixer=rr={r:.4f}:gg={gg:.4f}:bb={b:.4f}")
    c = p.get("curva")
    if c:
        pts = CURVAS.get(c) if isinstance(c, str) else " ".join(f"{x:.3f}/{y:.3f}" for x, y in c)
        if pts:
            partes.append(f"curves=all='{pts}'")
    lut = p.get("lut")
    if isinstance(lut, str) and lut.strip():
        import os
        from videostudio import legado
        r = os.path.normpath(legado.ruta_asset(os.path.expandvars(lut.strip())))
        if not os.path.isfile(r):
            raise ValueError(f"corrección de color: no encuentro el LUT {lut}")
        it = float(p.get("lut_intensidad", 1) if p.get("lut_intensidad") is not None else 1)
        if it < 0.999:
            r = _lut_mezclado(r, max(0.0, it))
        partes.append(f"format=gbrp,lut3d=file={_ruta_ff(r)}:interp=tetrahedral,format=yuv420p")
    return ",".join(partes)


def _ruta_ff(r: str) -> str:
    from videostudio.efectos.nucleo import ruta_ff   # misma forma de escapar rutas que los efectos
    return ruta_ff(r)


def _lut_mezclado(r0: str, it: float) -> str:
    """.cube mezclado con la identidad (intensidad < 1), cacheado junto a la caché del motor."""
    import hashlib
    import os

    import numpy as np
    from .cache import CACHE_DEFECTO
    st = os.stat(r0)
    k = hashlib.sha256(f"{r0}|{st.st_size}|{st.st_mtime_ns}|{it:.3f}".encode()).hexdigest()[:16]
    out = os.path.join(CACHE_DEFECTO, "luts", f"cc_{k}.cube")
    if os.path.isfile(out):
        return out
    from videostudio.exportar.medios import leer_cube
    c = leer_cube(r0)
    m = c.shape[0]
    v = np.linspace(0, 1, m)
    bb, gg, rr = np.meshgrid(v, v, v, indexing="ij")
    g = np.stack([rr, gg, bb], axis=-1)
    x = np.clip(g + (np.clip(c, 0, 1) - g) * it, 0, 1).reshape(-1, 3)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out + ".tmp", "w", encoding="ascii") as fh:
        fh.write(f"LUT_3D_SIZE {m}\n" + "\n".join(f"{a:.5f} {b:.5f} {c_:.5f}" for a, b, c_ in x) + "\n")
    os.replace(out + ".tmp", out)
    return out


def cuadro_rgb(ruta: str, t: float = 0.0, w: int = 96, h: int = 54):
    """Un cuadro (RGB, w x h) de un video o imagen, para medir el color."""
    import subprocess

    import numpy as np
    from . import ffmpeg as ff
    p = subprocess.run([ff.FFMPEG, "-v", "error", "-ss", f"{max(0.0, t):.3f}", "-i", ruta, "-frames:v", "1", "-vf",
                        f"scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if p.returncode != 0 or len(p.stdout) < w * h * 3:
        raise ValueError(f"no pude leer un cuadro de {ruta} en {t:.2f} s")
    return np.frombuffer(p.stdout[:w * h * 3], np.uint8).reshape(h, w, 3)


def igualar_tomas(ref: str, t_ref: float, obj: str, t_obj: float) -> dict:
    """Color match entre dos fuentes: parámetros para el `color` de la toma de `obj` que la acercan a `ref`."""
    return igualar(estadisticas(cuadro_rgb(ref, t_ref)), estadisticas(cuadro_rgb(obj, t_obj)))


def estadisticas(rgb) -> dict:
    """Medias y desviaciones por canal de una imagen (array HxWx3 en 0-255 o lista de píxeles)."""
    import numpy as np
    a = np.asarray(rgb, dtype=np.float64).reshape(-1, 3) / 255.0
    return {"media": a.mean(axis=0).tolist(), "desv": (a.std(axis=0) + 1e-6).tolist(),
            "luma": float((a @ [0.2126, 0.7152, 0.0722]).mean())}


def igualar(ref: dict, obj: dict) -> dict:
    """Parámetros para que `obj` se parezca a `ref` (color match simple: exposición por luma, ganancia por canal
    normalizada y contraste por desviación media)."""
    exp = math.log2(max(1e-3, ref["luma"]) / max(1e-3, obj["luma"]))
    gan = [max(0.5, min(1.8, (rm / max(1e-3, om)) / (2 ** exp))) for rm, om in zip(ref["media"], obj["media"])]
    con = max(0.6, min(1.6, sum(ref["desv"]) / max(1e-6, sum(obj["desv"]))))
    return {"exposicion": round(max(-2.0, min(2.0, exp)), 3), "ganancia_rgb": [round(x, 3) for x in gan],
            "contraste": round(con, 3)}
