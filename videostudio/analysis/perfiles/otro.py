# -*- coding: utf-8 -*-
"""Otro (el usuario lo describe): etiquetas genéricas + OCR + momentos fuertes."""
from .base import Etiqueta as E, Perfil

PERFIL = Perfil(
    id="otro", nombre="Otro", chip="Otro (lo describo)", plantilla="comercial",
    etapas=("vision", "ocr"),
    descripcion="genérico: usa la descripción del usuario (tipo_detalle) para elegir",
    etiquetas=(
        E("personas", ("people in a scene", "a person talking to the camera"), "clave", 1.15),
        E("acción o movimiento", ("fast action and movement",), "accion", 1.15),
        E("objeto o producto", ("a close-up of an object or product",), "accion", 1.1),
        E("pantalla o texto", ("a screen with text", "a computer screen"), "neutra", 1.0),
        E("videojuego", ("a video game screenshot",), "neutra", 1.0),
        E("lugar o paisaje", ("a landscape, a building or a place",), "neutra", 1.0),
        E("pantalla vacía", ("a blank black screen", "a loading screen"), "evitar"),
    ),
    extras=("fuertes",),
)
