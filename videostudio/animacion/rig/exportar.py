# -*- coding: utf-8 -*-
"""Exportar un personaje animado: hoja de sprites (PNG + JSON con los cuadros) o video con alfa (.mov ProRes 4444
o .webm VP9). Usa el render de producción (videostudio/animacion/render.py: navegador headless en un puerto libre)
con el MISMO runtime que el editor: vida, pies, principios, 2.5D y contorno incluidos.

    python -m videostudio.animacion.rig.exportar assets/rigs/obrero/rig.json caminar salidas/obrero_caminar.png
    python -m videostudio.animacion.rig.exportar assets/rigs/obrero/rig.json saludar salidas/saludar.webm --alto 400
"""
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import tempfile

import numpy as np
from PIL import Image

from . import clips as C


def escena_personaje(rig_ruta: str, animacion, alto: int = 256, params: dict | None = None) -> tuple[dict, float]:
    """Escena transparente con el personaje centrado y los pies abajo. Devuelve (escena, duración sugerida)."""
    with open(rig_ruta, encoding="utf-8") as fh:
        rig = json.load(fh)
    k = alto / float(rig["alto"])
    W = int(math.ceil(rig["ancho"] * k * 1.7 / 2) * 2)
    H = int(math.ceil(alto * 1.25 / 2) * 2)
    dur = 2.0
    if isinstance(animacion, str):
        ruta = os.path.join(C.carpeta(), animacion + C.EXT)
        if os.path.isfile(ruta):
            with open(ruta, encoding="utf-8") as fh:
                dur = float(json.load(fh).get("duracion", 2.0))
    p = {"rig": os.path.abspath(rig_ruta).replace("\\", "/"), "alto": alto, "animacion": animacion, "usar_sprites": False,
         "polvo": False, **(params or {})}
    esc = {"formato": "deveyes/escena@1", "ancho": W, "alto": H, "semilla": 1, "fondo": None,
           "actores": [{"id": "personaje", "tipo": "rig2d", "params": p, "x": W / 2, "y": H - 0.08 * alto}]}
    return esc, dur


def hoja(carpeta_png: str, salida: str, fps: float, columnas: int | None = None) -> dict:
    """Une los cuadros en una hoja (recortados al recuadro común) y escribe <salida>.json con su posición."""
    fs = sorted(f for f in os.listdir(carpeta_png) if f.startswith("f_") and f.endswith(".png"))
    ims = [np.array(Image.open(os.path.join(carpeta_png, f)).convert("RGBA")) for f in fs]
    a = np.zeros(ims[0].shape[:2], bool)
    for im in ims:
        a |= im[..., 3] > 0
    ys, xs = np.nonzero(a)
    if not len(xs):
        raise ValueError("los cuadros están vacíos")
    x0, x1, y0, y1 = max(0, xs.min() - 2), xs.max() + 3, max(0, ys.min() - 2), ys.max() + 3
    w, h = x1 - x0, y1 - y0
    n = len(ims)
    cols = columnas or int(math.ceil(math.sqrt(n * h / max(1, w))))
    filas = int(math.ceil(n / cols))
    out = Image.new("RGBA", (cols * w, filas * h), (0, 0, 0, 0))
    cuadros = []
    for i, im in enumerate(ims):
        cx, cy = (i % cols) * w, (i // cols) * h
        out.paste(Image.fromarray(im[y0:y1, x0:x1]), (cx, cy))
        cuadros.append([int(cx), int(cy), int(w), int(h)])
    os.makedirs(os.path.dirname(os.path.abspath(salida)) or ".", exist_ok=True)
    out.save(salida, optimize=True)
    meta = {"formato": "de-hoja-sprites", "version": 1, "imagen": os.path.basename(salida), "fps": fps, "cuadros": cuadros,
            "ancho": int(w), "alto": int(h), "ancla": [int(out.width and (ims[0].shape[1] / 2 - x0)), int(ims[0].shape[0] - y0)]}
    with open(os.path.splitext(salida)[0] + ".json", "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=1)
    return meta


def exportar(rig_ruta: str, animacion, salida: str, *, fps: float = 12, alto: int = 256, dur: float | None = None,
             params: dict | None = None, columnas: int | None = None) -> dict:
    """salida .png → hoja de sprites (+ .json); .mov / .webm → video con alfa; carpeta → cuadros PNG."""
    from .. import render as RN
    esc, d0 = escena_personaje(rig_ruta, animacion, alto, params)
    dur = dur or d0
    tmp = tempfile.mkdtemp(prefix="deveyes_personaje_")
    try:
        info = RN.render_png(esc, tmp, fps=fps, dur=dur, trabajadores=1)
        ext = os.path.splitext(salida)[1].lower()
        if ext == ".png":
            meta = hoja(tmp, salida, fps, columnas)
            return {"salida": salida, "tipo": "hoja", "cuadros": len(meta["cuadros"]), "meta": os.path.splitext(salida)[0] + ".json", **info}
        if ext in (".mov", ".webm"):
            RN.codificar(tmp, salida, fps)
            return {"salida": salida, "tipo": "video", **info}
        os.makedirs(salida, exist_ok=True)
        for f in os.listdir(tmp):
            shutil.copy(os.path.join(tmp, f), os.path.join(salida, f))
        return {"salida": salida, "tipo": "cuadros", **info}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(prog="python -m videostudio.animacion.rig.exportar")
    ap.add_argument("rig")
    ap.add_argument("animacion")
    ap.add_argument("salida", help=".png (hoja de sprites), .mov / .webm (video con alfa) o carpeta")
    ap.add_argument("--fps", type=float, default=12)
    ap.add_argument("--alto", type=int, default=256)
    ap.add_argument("--dur", type=float)
    ap.add_argument("--columnas", type=int)
    ap.add_argument("--params", help="JSON con params extra del actor (personalidad, contorno, …)")
    a = ap.parse_args()
    print(json.dumps(exportar(a.rig, a.animacion, a.salida, fps=a.fps, alto=a.alto, dur=a.dur,
                              params=json.loads(a.params) if a.params else None, columnas=a.columnas), ensure_ascii=False))
