# -*- coding: utf-8 -*-
"""Comercial de producto: etiquetas de producto (CLIP) + tomas estables y nítidas + logo (CLIP y OCR)."""
from .base import Etiqueta as E, Perfil

PERFIL = Perfil(
    id="producto", nombre="Producto", chip="Comercial de producto", plantilla="producto",
    etapas=("vision", "ocr"),
    descripcion="producto: prefiere producto en primer plano, uso real y logo, en tomas estables y nítidas",
    etiquetas=(
        E("producto en primer plano", ("a close-up product shot on a clean background",
                                       "a product photo in a commercial"), "clave", 1.35),
        E("persona usando el producto", ("a person using a product in a commercial",
                                         "hands holding and using a product"), "clave", 1.3),
        E("logo", ("a brand logo on screen", "a company logo"), "clave", 1.2),
        E("detalle o textura", ("a macro detail shot of a material texture",), "accion", 1.1),
        E("empaque", ("a product box packaging",), "accion", 1.1),
        E("tienda o exhibidor", ("store shelves with products", "a retail store aisle"), "neutra", 0.9),
        E("personas o lugar", ("people talking in a room", "a building exterior or landscape"), "neutra", 0.9),
        E("texto o precio", ("a screen with large text or a price tag",), "neutra", 0.9),
        E("pantalla vacía", ("a blank empty screen", "a blurry out of focus shot"), "evitar"),
    ),
    extras=("estables",),
)
