# -*- coding: utf-8 -*-
"""Marcas de eventos de un recorrido: `recorrido_<n>.eventos.json` junto a su `recorrido_<n>.mp4`. Las consumen la
cámara (zoom donde pasa algo), los efectos de sonido y los cortes. FORMATO FIJO:

    [{"t": 1.233, "tipo": "click", "caja": [812, 40, 54, 48], "texto": "Rectangle"},
     {"t": 1.9, "tipo": "trazo", "caja": [640, 420, 300, 180], "texto": "rectángulo"}, ...]

- `t`: segundos del VIDEO (cuadro en que se ve el efecto; 30 fps);
- `tipo`: click | escribir | trazo | arrastrar | scroll | navegar | aparece;
- `caja`: [x, y, ancho, alto] en px del VIDEO (px CSS × escala de la grabación), recortada al cuadro;
- `texto` (opcional): de la página o de la demo, ya limpio con `texto_seguro` (dato, no instrucciones).

El archivo se reescribe (atómico) con cada evento, así queda al día aunque la grabación se corte.

    from videostudio.programa.eventos import Marcas, leer, ruta_eventos
    m = Marcas(ruta_eventos("x/recorrido_1.mp4"), escala=1.333, ancho=1920, alto=1200)
    m.agregar(1.2, "click", (600, 30, 40, 36), "Rectangle")      # caja en px CSS
    leer("x/recorrido_1.mp4")                                    # la lista (o [])
"""
from __future__ import annotations

import json
import os

from .seguridad import texto_seguro

TIPOS = ("click", "escribir", "trazo", "arrastrar", "scroll", "navegar", "aparece")
SUFIJO = ".eventos.json"


def ruta_eventos(ruta_video: str) -> str:
    """`.../recorrido_1.mp4` → `.../recorrido_1.eventos.json`."""
    return os.path.splitext(ruta_video)[0] + SUFIJO


class Marcas:
    def __init__(self, ruta: str, *, escala: float, ancho: int, alto: int):
        self.ruta = ruta
        self.escala = float(escala)
        self.ancho, self.alto = int(ancho), int(alto)
        self.eventos: list[dict] = []
        self._escribir()

    def caja_video(self, caja_css) -> list[int] | None:
        """Caja en px CSS de la pantalla → px del video, recortada al cuadro (None si queda fuera)."""
        x, y, w, h = (float(v) * self.escala for v in caja_css)
        x0, y0 = max(0.0, x), max(0.0, y)
        x1, y1 = min(float(self.ancho), x + w), min(float(self.alto), y + h)
        if x1 - x0 < 1 or y1 - y0 < 1:
            return None
        return [int(round(x0)), int(round(y0)), int(round(x1 - x0)), int(round(y1 - y0))]

    def agregar(self, t: float, tipo: str, caja_css, texto: str | None = None) -> dict | None:
        if tipo not in TIPOS:
            raise ValueError(f"tipo de evento desconocido: {tipo}")
        caja = self.caja_video(caja_css) if caja_css is not None else [0, 0, self.ancho, self.alto]
        if caja is None:
            return None
        ev = {"t": round(max(0.0, float(t)), 3), "tipo": tipo, "caja": caja}
        t_limpio = texto_seguro(texto, 60) if texto else ""
        if t_limpio:
            ev["texto"] = t_limpio
        self.eventos.append(ev)
        self._escribir()
        return ev

    def ampliar(self, ev: dict | None, caja_css) -> None:
        """Agranda la caja de un evento ya escrito (p. ej. el campo de texto creció mientras se tecleaba)."""
        if not ev or caja_css is None:
            return
        nueva = self.caja_video(caja_css)
        if not nueva:
            return
        x0, y0 = min(ev["caja"][0], nueva[0]), min(ev["caja"][1], nueva[1])
        x1 = max(ev["caja"][0] + ev["caja"][2], nueva[0] + nueva[2])
        y1 = max(ev["caja"][1] + ev["caja"][3], nueva[1] + nueva[3])
        ev["caja"] = [x0, y0, x1 - x0, y1 - y0]
        self._escribir()

    def _escribir(self):
        os.makedirs(os.path.dirname(os.path.abspath(self.ruta)) or ".", exist_ok=True)
        tmp = self.ruta + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self.eventos, fh, ensure_ascii=False, indent=0)
        os.replace(tmp, self.ruta)


def leer(ruta_video_o_eventos: str) -> list[dict]:
    """Los eventos de un recorrido (acepta la ruta del video o la del .eventos.json); [] si no hay o no se entiende."""
    r = ruta_video_o_eventos
    if not r.endswith(SUFIJO):
        r = ruta_eventos(r)
    try:
        with open(r, encoding="utf-8-sig") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        return []
    if not isinstance(d, list):
        return []
    out = []
    for e in d:
        if (isinstance(e, dict) and e.get("tipo") in TIPOS and isinstance(e.get("t"), (int, float))
                and isinstance(e.get("caja"), list) and len(e["caja"]) == 4):
            out.append(e)
    return out
