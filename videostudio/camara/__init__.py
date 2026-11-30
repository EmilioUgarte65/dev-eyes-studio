# -*- coding: utf-8 -*-
"""Cámara virtual por cuadro de Dev-eyes Studio (paquete G, docs/camara.md).

La cámara decide, para cada cuadro de una toma, qué parte de la fuente se ve: sigue a la cara (o al cursor, a las
acciones de un recorrido de A2 o a «lo que se mueve»), encuadra por tercios con aire de cabeza y de mirada, reencuadra
de cualquier aspecto (16:9 → 9:16), y le suma el lenguaje de la entrevista de referencia: claves con curvas, golpes de
zoom en las palabras clave, asentamiento tras cada corte, deriva de mano, sacudidas, whip pans con desenfoque
direccional (solo durante el whip) y tilts con rebote. La ventana NUNCA sale de la fuente.

    from videostudio import camara
    errs = camara.validar(spec, "timeline[0].tomas[0].cuadro.camara")
    pis = camara.pista(ruta, ss=0.37, dur_src=8.0, fps=30, cache_dir=cache, sujeto="cara")   # deveyes-pista/1
    cam = camara.resolver(spec, ctx, pista=pis, toma=sh)     # ctx = cuadro.CtxToma; toma = engine.plan.Toma
    tr = cam.en(12)            # {"cx","cy","zoom","rot","mb":{"tipo","fuerza","angulo"},"caras":[[x,y,w,h]],"vel"}
    M = camara.matriz(tr, (1280, 720), (1080, 1920))         # cv2.warpAffine(fuente, M, (1080, 1920))

Coordenadas: `cx, cy` = centro de la ventana en la FUENTE (0..1); `zoom` relativo a «cubrir» (1.0 = la salida
cubre la fuente con el mínimo recorte); `rot` en grados (positivo = el contenido gira en sentido horario); `caras`
normalizadas en la SALIDA. `mb.fuerza`: px@1080 para `direccional` (ángulo 0 = horizontal, 90 = vertical) y fracción
de escala (0..0.08) para `zoom` (con `mb.centro` en la salida).
"""
from __future__ import annotations

from .geometria import cubre, matriz  # noqa: F401
from .resolver import FORMATO_CAMARA, VERSION_CAMARA, CamaraToma, resolver  # noqa: F401
from .seguimiento import FORMATO as FORMATO_PISTA  # noqa: F401
from .seguimiento import huella_pista, leer_eventos, pista  # noqa: F401
from .spec import desde_toma_clasica, validar  # noqa: F401


def mapa_tiempo(sh):
    """t local de salida (s) → t de fuente (s) de una `engine.plan.Toma` (velocidad, rampa, congelar), vectorizado."""
    from .resolver import _mapa_tiempo_toma
    return _mapa_tiempo_toma(sh)


__all__ = ["validar", "desde_toma_clasica", "pista", "resolver", "CamaraToma", "matriz", "cubre", "mapa_tiempo",
           "huella_pista", "leer_eventos", "FORMATO_PISTA", "FORMATO_CAMARA", "VERSION_CAMARA"]
