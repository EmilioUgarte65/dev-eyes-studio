# -*- coding: utf-8 -*-
"""Evento o expo: multitud y escenario (CLIP) + caras + aplausos y picos de energía del audio."""
from .base import Etiqueta as E, Perfil

PERFIL = Perfil(
    id="evento", nombre="Evento", chip="Evento o expo", plantilla="evento",
    etapas=("vision", "caras", "ambiente"),
    descripcion="evento: prefiere público, escenario y momentos con aplausos o energía alta",
    etiquetas=(
        E("multitud o público", ("a crowd of people at an event", "an audience applauding"), "clave", 1.3),
        E("escenario o presentador", ("a speaker on a stage with lights", "a presentation on stage"), "clave", 1.3),
        E("stand o exhibición", ("an exhibition booth at a trade show", "a product display at an expo"),
          "accion", 1.15),
        E("personas platicando", ("people talking and networking at an event",), "accion", 1.1),
        E("comida o convivio", ("food and drinks at a party",), "neutra", 1.0),
        E("lugar o exterior", ("the exterior of an event venue", "an empty hall"), "neutra", 0.9),
        E("pantalla vacía", ("a blank black screen", "a very blurry shot"), "evitar"),
    ),
    extras=("ambiente", "caras"),
)
