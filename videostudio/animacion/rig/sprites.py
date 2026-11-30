# -*- coding: utf-8 -*-
"""Cuadros REALES de hojas de sprites para un rig: cuando el personaje ya tiene dibujada una acción (correr, saltar,
martillo…), el actor rig2d muestra esos cuadros en lugar de deformar la imagen de reposo. Los huesos quedan para
lo que no existe como sprite y para retoques suaves (respirar, mirar, saludar…).

    python -m videostudio.animacion.rig.sprites assets/rigs/obrero correr=run.png:6 saltar=jump.png:3 ...

Se guarda `sprites.png` (atlas de cuadros ya escalados a px del rig) y en rig.json:
  "sprites": {"textura": "sprites.png", "clips": {"correr": {"duracion": 0.667, "bucle": true, "raiz": true,
              "cuadros": [[sx, sy, sw, sh, dx, dy], ...]}}}
(sx..sh: recorte en el atlas; dx, dy: esquina superior izquierda del cuadro en px del rig, alineado con el ancla).
Las hojas deben ser del mismo personaje, a la misma escala y con celdas iguales (como la del rig).
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np
from PIL import Image

from . import clips as C
from . import mascara


def _cuadros(ruta: str, n: int | None) -> tuple[np.ndarray, list, float]:
    """(rgba, cajas por cuadro, ancho de celda)."""
    rgba = np.array(Image.open(ruta).convert("RGBA"))
    W = rgba.shape[1]
    cajas = mascara.celdas(rgba[..., 3])
    n = n or len(cajas)
    return rgba, cajas[:n], W / n


def agregar(carpeta: str, hojas: dict, referencia: str | None = None) -> dict:
    """hojas: {clip_id: (ruta, n_cuadros | None, {"raiz": bool, "duracion": s})}. Devuelve rig["sprites"].

    Escala: largo del torso (hombros-caderas, RTMPose en cada cuadro) igual al del rig. Posición: la cadera sobre la
    del rig y el piso de la hoja (el cuadro más bajo) sobre el ancla; los saltos conservan su altura."""
    from . import pose
    rig_p = os.path.join(carpeta, "rig.json")
    rig = json.load(open(rig_p, encoding="utf-8"))
    por = {b["nombre"]: b for b in rig["huesos"]}
    torso_rig = float(np.linalg.norm(np.subtract(por["torso"]["fin"], por["torso"]["inicio"])))
    cadera_x = float(por["torso"]["inicio"][0])
    piso = float(rig["ancla"][1])
    piezas, clips_ = [], {}
    for cid, (ruta, n, op) in hojas.items():
        rgba, cajas, _ = _cuadros(ruta, n)
        largos, caderas = [], []
        for (a, b, c, d) in cajas:
            r = pose.estimar(mascara.sobre_blanco(rgba), (a, b, c, d), "humanoide")
            if r is None:
                largos.append(np.nan)
                caderas.append((a + c) / 2)
                continue
            k, sc = r
            cad, hom = (k[11] + k[12]) / 2, (k[5] + k[6]) / 2
            largos.append(float(np.linalg.norm(hom - cad)) if min(sc[5], sc[6], sc[11], sc[12]) > 0.3 else np.nan)
            caderas.append(float(cad[0]) if min(sc[11], sc[12]) > 0.3 else (a + c) / 2)
        med = float(np.nanmedian(largos)) if np.isfinite(largos).any() else None
        s = torso_rig / med if med else float(rig["fuente"]["escala"])
        G = max(d for _, _, _, d in cajas)  # piso de la hoja
        cuadros = []
        for (a, b, c, d), hx in zip(cajas, caderas):
            im = Image.fromarray(rgba[b:d, a:c]).resize((max(1, round((c - a) * s)), max(1, round((d - b) * s))), Image.LANCZOS)
            dx = cadera_x - (hx - a) * s
            dy = piso - (G - b) * s
            piezas.append(im)
            cuadros.append([None, None, im.width, im.height, round(dx, 2), round(dy, 2)])
        try:
            clip, _, _ = C.leer(cid)
            dur, bucle = clip["duracion"], clip.get("bucle", True)
        except Exception:
            dur, bucle = len(cuadros) / 10, True
        clips_[cid] = {"duracion": op.get("duracion", dur), "bucle": op.get("bucle", bucle), "raiz": op.get("raiz", False),
                       "hoja": os.path.basename(ruta), "escala": round(s, 5), "cuadros": cuadros}
    # atlas simple por filas
    ancho = max(1024, max(p.width for p in piezas))
    x = y = fila = 0
    pos = []
    for p in piezas:
        if x + p.width > ancho:
            x, y, fila = 0, y + fila + 2, 0
        pos.append((x, y))
        x += p.width + 2
        fila = max(fila, p.height)
    atlas = Image.new("RGBA", (ancho, y + fila))
    k = 0
    for cid in clips_:
        for q in clips_[cid]["cuadros"]:
            atlas.paste(piezas[k], pos[k])
            q[0], q[1] = pos[k]
            k += 1
    atlas.save(os.path.join(carpeta, "sprites.png"), optimize=True)
    rig["sprites"] = {"textura": "sprites.png", "clips": clips_}
    json.dump(rig, open(rig_p, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    return rig["sprites"]


if __name__ == "__main__":
    carpeta = sys.argv[1]
    hojas = {}
    for a in sys.argv[2:]:
        cid, resto = a.split("=", 1)
        ruta, _, n = resto.rpartition(":") if resto.rsplit(":", 1)[-1].isdigit() else (resto, "", "")
        hojas[cid] = (ruta, int(n) if n else None, {})
    print(json.dumps({k: len(v["cuadros"]) for k, v in agregar(carpeta, hojas)["clips"].items()}))
