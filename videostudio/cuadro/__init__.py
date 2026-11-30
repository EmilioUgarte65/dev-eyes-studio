# -*- coding: utf-8 -*-
"""Compositor por cuadro de Dev-eyes Studio (paquete N, docs/cuadro.md).

Una toma con `cuadro` (o tocada por `graficos`/`luz`) se resuelve aquí en vez de con el zoompan de ffmpeg: se
decodifica la fuente, se pasa por la cámara virtual (G), las capas (Taller/escenas), la persona (H), los gráficos, el
look (LUT, curva S, balance, viñeta), la luz con zonas protegidas y el grano, y se codifica con el mismo códec que una
toma clásica. El resultado es `cache/tomas/<clave>.mp4`, así que racimos, transiciones, overlays y QA no cambian.

    from videostudio import cuadro
    if cuadro.necesita(plan):        # el plan usa cuadro / graficos / luz
        ...

Convención de imágenes entre módulos (en memoria): `np.float32` H×W×4, RGB premultiplicado por alfa, 0..1, gamma
bt709/sRGB. Cuadros de fuente/base: `np.uint8` H×W×3 RGB. En disco, las capas con alfa van con alfa recto.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

VERSION_CUADRO = "c1.4"   # súbelo si cambia la forma de componer (invalida las tomas por cuadro)


def _claves_toma(plan_raw: dict):
    for g in (plan_raw or {}).get("timeline") or []:
        if not isinstance(g, dict):
            continue
        for t in g.get("tomas") or []:
            if isinstance(t, dict):
                yield t


def necesita(plan) -> bool:
    """True si el plan usa el compositor por cuadro: `cuadro` en la raíz o en alguna toma, `graficos` o `luz`.
    Acepta un `Plan` (usa `.raw`) o el dict crudo."""
    raw = getattr(plan, "raw", plan) or {}
    if not isinstance(raw, dict):
        return False
    if raw.get("graficos") or raw.get("luz"):
        return True
    c = raw.get("cuadro")
    if isinstance(c, dict) and c.get("todas"):
        return True
    for t in _claves_toma(raw):
        if isinstance(t.get("cuadro"), dict):
            return True
    for g in getattr(plan, "grupos", None) or []:
        for sh in getattr(g, "tomas", None) or []:
            if getattr(sh, "cuadro", None) is not None:
                return True
    return False


@dataclass
class CtxToma:
    """Contexto que N da a todo proveedor de una toma (cámara, capas, persona, gráficos, luz). Funciones puras de
    `(n, t)`: `n` = cuadro dentro de la toma (0..n_cuadros-1), `t` = segundos de SALIDA (t0_salida + n/fps)."""
    W: int
    H: int
    fps: int
    t0_salida: float
    dur: float
    n_cuadros: int
    escala: float = 1.0                  # vista previa: min(W,H)/lado corto final (1.0 = final)
    preview: bool = False
    proyecto_dir: str = ""
    cache_dir: str = ""
    plan_raw: dict = field(default_factory=dict, repr=False)
    linea: Any = None                    # edicion.Linea | None (F)
    cues: list = field(default_factory=list)
    semilla: int = 0
    _caras: Callable | None = field(default=None, repr=False)
    _cajas_texto: Callable | None = field(default=None, repr=False)

    def t(self, n: int) -> float:
        """Tiempo de salida (s) del cuadro n de la toma."""
        return self.t0_salida + n / float(self.fps)

    def caras(self, n: int) -> list:
        """Cajas de cara [[x, y, w, h]] normalizadas en la SALIDA para el cuadro n (de la cámara de G; [] sin G)."""
        if self._caras is None:
            return []
        try:
            return list(self._caras(n) or [])
        except Exception:  # noqa: BLE001  (un proveedor ajeno nunca tumba el cuadro)
            return []

    def cajas_texto(self, n: int) -> list:
        """Cajas de texto/logo [[x, y, w, h]] normalizadas que dibujan las capas en el cuadro n."""
        if self._cajas_texto is None:
            return []
        try:
            return list(self._cajas_texto(n) or [])
        except Exception:  # noqa: BLE001
            return []

    def px(self, v: float) -> float:
        """px@1080 → px reales de este cuadro (lado corto de 1080 = 1.0)."""
        return float(v) * min(self.W, self.H) / 1080.0


__all__ = ["VERSION_CUADRO", "necesita", "CtxToma"]
