# -*- coding: utf-8 -*-
"""Zonas protegidas (caras, textos, área segura) y colocación de gráficos lejos de las caras.

    from videostudio.cuadro import zonas
    z = zonas.Zonas(caras=[[0.35, 0.18, 0.3, 0.2]], cajas_texto=[[0.1, 0.8, 0.8, 0.08]], segura=(0.06, 0.1, 0.94, 0.82))
    x, y = zonas.colocar((0.7, 0.12), "arriba", z, 1080, 1920)   # esquina superior izquierda (normalizada)
    P = zonas.mascara(z, 180, 320)                                 # float32 (h, w) 0..1, 1 = protegido

Todas las cajas van normalizadas `[x, y, w, h]` (0..1 del cuadro de salida). `segura` = (x0, y0, x1, y1) del área
segura de la plataforma (engine/formatos.py); None = todo el cuadro con un margen de 4 %.
"""
from __future__ import annotations

ZONAS_NOMBRE = ("arriba", "centro", "abajo", "auto")


def _caja(c):
    try:
        x, y, w, h = (float(v) for v in c[:4])
        return (x, y, max(0.0, w), max(0.0, h))
    except (TypeError, ValueError):
        return None


class Zonas:
    """Lo que la luz y los gráficos deben respetar en un cuadro."""

    def __init__(self, caras=None, cajas_texto=None, segura=None, cap_caras: float = 0.35, cap_texto: float = 0.35):
        self.caras = [c for c in (_caja(x) for x in (caras or [])) if c]
        self.cajas_texto = [c for c in (_caja(x) for x in (cajas_texto or [])) if c]
        self.segura = tuple(segura) if segura else (0.04, 0.04, 0.96, 0.96)
        self.cap_caras = float(cap_caras)
        self.cap_texto = float(cap_texto)

    def vacia(self) -> bool:
        return not (self.caras or self.cajas_texto)

    def huella(self) -> list:
        return [[round(v, 4) for v in c] for c in self.caras] + [["t"] + [round(v, 4) for v in c]
                                                                  for c in self.cajas_texto]


def segura_de(W: int, H: int, plataforma: str | None = None) -> tuple:
    """Área segura normalizada (x0, y0, x1, y1) de la plataforma (engine.formatos), o márgenes de 5 %."""
    try:
        from videostudio.engine import formatos as F
        for nombre in ("area_segura", "zona_segura"):
            fn = getattr(F, nombre, None)
            if fn is None:
                continue
            r = fn(W, H, plataforma)
            if isinstance(r, dict):
                x0, y0 = r.get("x0", r.get("izq", 0)), r.get("y0", r.get("arriba", 0))
                x1, y1 = r.get("x1", W - r.get("der", 0)), r.get("y1", H - r.get("abajo", 0))
            else:
                x0, y0, x1, y1 = r[:4]
            if x1 > 1.5 or y1 > 1.5:
                return (x0 / W, y0 / H, x1 / W, y1 / H)
            return (float(x0), float(y0), float(x1), float(y1))
    except Exception:  # noqa: BLE001
        pass
    return (0.05, 0.05, 0.95, 0.95)


def _inter(a, b) -> float:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    w = min(ax + aw, bx + bw) - max(ax, bx)
    h = min(ay + ah, by + bh) - max(ay, by)
    return max(0.0, w) * max(0.0, h)


def _banda(preferida) -> tuple[float, float]:
    return {"arriba": (0.0, 0.36), "centro": (0.30, 0.70), "abajo": (0.62, 1.0)}.get(preferida, (0.0, 1.0))


def colocar(wh, preferida, zonas: Zonas, W: int, H: int, *, margen_cara: float = 0.03) -> tuple[float, float]:
    """Esquina superior izquierda (x, y normalizados) para una caja de tamaño `wh` (normalizado) en la zona
    `preferida` ("arriba" | "centro" | "abajo" | "auto" | [x, y, w, h]) que no tape caras ni otros textos y quede
    dentro del área segura. Con [x, y, w, h] explícito se centra ahí (se respeta aunque toque una cara)."""
    w, h = float(wh[0]), float(wh[1])
    z = zonas or Zonas()
    x0, y0, x1, y1 = z.segura
    if isinstance(preferida, (list, tuple)) and len(preferida) == 4:
        px, py, pw, ph = (float(v) for v in preferida)
        return (px + (pw - w) / 2.0, py + (ph - h) / 2.0)
    pref = preferida if preferida in ZONAS_NOMBRE else "auto"
    b0, b1 = _banda(pref)
    caras = [(c[0] - margen_cara, c[1] - margen_cara, c[2] + 2 * margen_cara, c[3] + 2 * margen_cara) for c in z.caras]
    mejor, mejor_costo = None, None
    xs = [x0 + (x1 - x0 - w) * i / 8.0 for i in range(9)] if x1 - x0 > w else [(1.0 - w) / 2.0]
    ys = [y0 + (y1 - y0 - h) * j / 24.0 for j in range(25)] if y1 - y0 > h else [(1.0 - h) / 2.0]
    cx_pref = 0.5
    for y in ys:
        cy = y + h / 2.0
        fuera_banda = 0.0 if b0 <= cy <= b1 else min(abs(cy - b0), abs(cy - b1))
        for x in xs:
            caja = (x, y, w, h)
            area = max(w * h, 1e-6)
            # la peor, no la suma: `caras` trae la misma cara en cada cuadro
            sobre_cara = max((_inter(caja, c) for c in caras), default=0.0) / area
            sobre_texto = max((_inter(caja, c) for c in z.cajas_texto), default=0.0) / area
            costo = 40.0 * sobre_cara + 45.0 * sobre_texto + 6.0 * fuera_banda + 0.6 * abs(x + w / 2 - cx_pref)
            if pref == "arriba":
                costo += 0.25 * y
            elif pref == "abajo":
                costo += 0.25 * (1 - y - h)
            elif pref == "centro":
                costo += 0.5 * abs(cy - 0.5)
            if mejor_costo is None or costo < mejor_costo - 1e-9:
                mejor, mejor_costo = (x, y), costo
    return mejor if mejor else ((1.0 - w) / 2.0, (1.0 - h) / 2.0)


def sobre_caras(caja, caras) -> float:
    """Fracción de `caja` que cae sobre alguna cara (0..1)."""
    c = _caja(caja)
    if not c:
        return 0.0
    return min(1.0, max((_inter(c, f) for f in (_caja(x) for x in caras) if f), default=0.0) / max(c[2] * c[3], 1e-9))


def mascara(z: Zonas, w: int, h: int, *, pluma: float = 0.04):
    """Máscara de protección (h, w) float32 0..1 a baja resolución: elipses suaves en las caras (un poco más grandes
    que la caja, con la frente y el cuello) y rectángulos con borde suave en los textos. Pura de (z, w, h)."""
    import numpy as np
    P = np.zeros((h, w), np.float32)
    if z is None or z.vacia():
        return P
    xs = (np.arange(w, dtype=np.float32) + 0.5) / w
    ys = (np.arange(h, dtype=np.float32) + 0.5) / h
    asp = h / max(w, 1)
    for x, y, cw, ch in z.caras:
        cx, cy = x + cw / 2.0, y + ch * 0.48
        rx, ry = max(cw * 0.78, 0.02), max(ch * 0.80, 0.02 / asp)
        e = np.sqrt(((ys[:, None] - cy) / ry) ** 2 + ((xs[None, :] - cx) / rx) ** 2)
        t = np.clip((1.4 - e) / 0.6, 0, 1)
        P = np.maximum(P, t * t * (3 - 2 * t))
    for x, y, cw, ch in z.cajas_texto:
        px, py = pluma, pluma / asp
        ax = np.clip(np.minimum(xs - (x - px), (x + cw + px) - xs) / (2 * px), 0, 1)
        ay = np.clip(np.minimum(ys - (y - py), (y + ch + py) - ys) / (2 * py), 0, 1)
        r = ay[:, None] * ax[None, :]
        P = np.maximum(P, r * r * (3 - 2 * r))
    return P
