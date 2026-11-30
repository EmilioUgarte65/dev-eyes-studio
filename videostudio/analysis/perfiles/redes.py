# -*- coding: utf-8 -*-
"""Redes sociales (reel corto): base + momentos más fuertes + caras (posición x para el reencuadre vertical)."""
from .base import Etiqueta as E, Perfil

PERFIL = Perfil(
    id="redes", nombre="Redes sociales", chip="Redes sociales (reel corto)", plantilla="reel",
    etapas=("vision", "caras"),
    descripcion="reel: solo lo más fuerte y rápido; las caras llevan x (0-1) para reencuadrar en vertical",
    etiquetas=(
        E("persona a cámara", ("a person talking to the camera",), "clave", 1.2),
        E("acción o movimiento", ("fast action and movement", "people dancing or doing sports",
                                  "a video game action scene"), "clave", 1.25),
        E("producto", ("a product close-up",), "clave", 1.2),
        E("texto en pantalla", ("a screen with big text",), "neutra", 0.9),
        E("paisaje o lugar", ("a landscape or a place",), "neutra", 1.0),
        E("pantalla vacía", ("a blank black screen", "a loading screen"), "evitar"),
    ),
    extras=("fuertes", "caras"),
)
