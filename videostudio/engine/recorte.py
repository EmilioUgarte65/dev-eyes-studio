# -*- coding: utf-8 -*-
"""Recorte de una fuente de video (`fuentes.<alias>.recorte`).

Formas aceptadas en el plan (todas en px del video ORIGINAL):
  * entero N               -> quita N px de cada borde (forma clásica; filtro idéntico al de siempre)
  * [izq, arriba, der, abajo] -> recorte asimétrico por borde
  * "w:h:x:y"              -> recorte exacto (como `crop=w:h:x:y` de ffmpeg / `cropdetect`)

Forma normalizada (la que queda en `Toma.recorte`, `Ctx.recorte` y `PlanFx.fuentes`):
  * int  (0 = sin recorte). Una lista con los 4 bordes iguales se normaliza a int, así el filtro y la clave de
    caché son los mismos que con el entero.
  * tuple (izq, arriba, der, abajo)
  * str  "w:h:x:y"
Todas son "verdaderas" solo si recortan algo, así que `if rec:` sigue funcionando.
Quien necesite el filtro usa `filtro(rec)`; quien necesite el tamaño resultante, `tamano(W0, H0, rec)`.
"""
from __future__ import annotations

import re

_RE_EXACTO = re.compile(r"^\s*(\d+)\s*:\s*(\d+)\s*:\s*(\d+)\s*:\s*(\d+)\s*$")


def normalizar(v):
    """Valor del plan -> forma normalizada (int | tuple de 4 | str 'w:h:x:y'). Lanza ValueError si no es válido."""
    if v is None or v is False:
        return 0
    if isinstance(v, bool):
        raise ValueError("recorte: debe ser un entero, [izq, arriba, der, abajo] o \"w:h:x:y\"")
    if isinstance(v, (int, float)):
        if v < 0 or int(v) != v:
            raise ValueError(f"recorte: {v} debe ser un entero >= 0")
        return int(v)
    if isinstance(v, (list, tuple)):
        if len(v) != 4 or any(not isinstance(x, (int, float)) or isinstance(x, bool) or x < 0 for x in v):
            raise ValueError(f"recorte: la lista debe ser [izq, arriba, der, abajo] con enteros >= 0 (vale {v})")
        b = tuple(int(round(x)) for x in v)
        if b[0] == b[1] == b[2] == b[3]:
            return b[0]
        return b
    if isinstance(v, str):
        m = _RE_EXACTO.match(v)
        if not m:
            raise ValueError(f"recorte: \"{v}\" no tiene la forma \"w:h:x:y\" (p. ej. \"1490:600:4:4\")")
        w, h, x, y = (int(g) for g in m.groups())
        if w <= 0 or h <= 0:
            raise ValueError(f"recorte: \"{v}\" tiene ancho o alto 0")
        return f"{w}:{h}:{x}:{y}"
    raise ValueError(f"recorte: tipo no válido ({type(v).__name__})")


def filtro(rec) -> str:
    """Filtro crop de ffmpeg (sin coma final) o "" si no recorta."""
    if not rec:
        return ""
    if isinstance(rec, int):
        return f"crop=iw-{2 * rec}:ih-{2 * rec}:{rec}:{rec}"
    if isinstance(rec, tuple):
        l, t, r, b = rec
        return f"crop=iw-{l + r}:ih-{t + b}:{l}:{t}"
    return f"crop={rec}"


def tamano(W0: int, H0: int, rec) -> tuple[int, int]:
    """Tamaño del video tras el recorte."""
    if not rec:
        return W0, H0
    if isinstance(rec, int):
        return W0 - 2 * rec, H0 - 2 * rec
    if isinstance(rec, tuple):
        l, t, r, b = rec
        return W0 - l - r, H0 - t - b
    w, h, _, _ = (int(x) for x in rec.split(":"))
    return w, h


def bordes(rec, W0: int | None = None, H0: int | None = None) -> tuple[int, int, int, int]:
    """(izq, arriba, der, abajo). Con la forma "w:h:x:y" hacen falta W0 y H0 para der/abajo."""
    if not rec:
        return (0, 0, 0, 0)
    if isinstance(rec, int):
        return (rec, rec, rec, rec)
    if isinstance(rec, tuple):
        return rec
    w, h, x, y = (int(v) for v in rec.split(":"))
    if W0 is None or H0 is None:
        raise ValueError("bordes(): el recorte exacto necesita el tamaño del video")
    return (x, y, max(0, W0 - w - x), max(0, H0 - h - y))


def desde_crop(crop: dict | None, W0: int | None, H0: int | None, tolerancia: int = 2):
    """crop del análisis ({w, h, x, y}) -> valor para el plan: int si es simétrico (±tolerancia px, se usa el
    mayor), [izq, arriba, der, abajo] si no. 0 si no hay recorte."""
    if not crop or not W0 or not H0:
        return 0
    b = [int(crop["x"]), int(crop["y"]), int(W0 - crop["w"] - crop["x"]), int(H0 - crop["h"] - crop["y"])]
    b = [max(0, x) for x in b]
    if max(b) == 0:
        return 0
    if max(b) - min(b) <= tolerancia:
        return max(b)
    return b
