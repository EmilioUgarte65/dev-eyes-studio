# -*- coding: utf-8 -*-
"""Fondos y ambientes creados por IA (o a mano) COMO CÓDIGO, con biblioteca del perfil. Ver docs/fondos-ia.md.

    from videostudio.animacion import fondos
    r = fondos.crear("atardecer en una obra en construcción, pixel art", tipo="pixel", ancho=1080, alto=1920)
    fondos.variante(r["id"], "hazlo de noche")
    fondos.actor(r["id"], 1080, 1920)      # actor "fondo_codigo" listo para una escena
"""
from __future__ import annotations

from .biblioteca import borrar, buscar, cargar, listar, raiz, ruta  # noqa: F401
from .ia import crear, variante, vista_previa  # noqa: F401
from .validar import TIPOS, FondoError, validar  # noqa: F401


def actor(fid: str, ancho: int, alto: int, id_: str = "fondo", parallax: float = 1.0) -> dict:
    """Actor de escena para un fondo de la biblioteca (código → fondo_codigo; imagen → imagen que cubre)."""
    f = cargar(fid)
    if f.get("tipo") == "imagen":
        from PIL import Image
        with Image.open(f["imagen"]) as im:
            k = max(ancho * 1.12 / im.width, alto * 1.12 / im.height)
        return {"id": id_, "tipo": "imagen", "z": -100, "x": ancho / 2, "y": alto / 2,
                "params": {"src": f["imagen"], "ancho": round(im.width * k)}}
    return {"id": id_, "tipo": "fondo_codigo", "z": -100, "x": ancho / 2, "y": alto / 2,
            "params": {"fondo": ruta(fid).replace("\\", "/"), "parallax": parallax}}
