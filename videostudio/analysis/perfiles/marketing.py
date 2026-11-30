# -*- coding: utf-8 -*-
"""Marketing (anuncio, lanzamiento, promoción, testimonios, antes/después, CTA): producto y uso (CLIP) + ofertas,
precios y CTA en pantalla (OCR) + voz (frases para testimonios) + tomas estables."""
from .base import Etiqueta as E, Perfil, ReglaOCR as R

PERFIL = Perfil(
    id="marketing", nombre="Marketing", chip="Marketing (anuncio, promoción, lanzamiento)", plantilla="comercial",
    etapas=("vision", "ocr", "voz"),
    descripcion="marketing: gancho en 3 s, producto y beneficio, prueba (testimonio o antes/después) y CTA al final",
    preguntas=("qué clase: anuncio, lanzamiento, promoción, testimonio o antes y después (tipo_detalle)",
               "qué producto u oferta se anuncia (oferta)",
               "el llamado a la acción (comprar, visitar, descargar) y hasta cuándo (cta)",
               "si hay testimonio o un antes y después"),
    etiquetas=(
        E("producto", ("a close-up product shot in an advertisement", "a product on display"), "clave", 1.3),
        E("persona usando el producto", ("a person using a product in a commercial",), "clave", 1.3),
        E("antes y después", ("a split screen before and after comparison",), "clave", 1.3),
        E("testimonio", ("a customer talking to the camera giving a testimonial",), "clave", 1.2),
        E("oferta o precio", ("a big price tag or discount sign", "a sale banner with percentages"), "clave", 1.25),
        E("logo", ("a brand logo on screen",), "clave", 1.15),
        E("tienda o lugar", ("a store interior", "a building exterior"), "neutra", 0.95),
        E("pantalla vacía", ("a blank empty screen", "a blurry out of focus shot"), "evitar"),
    ),
    reglas_ocr=(
        R("oferta o precio", (r"\d+%", r"DESCUENTO", r"OFERTA", r"PROMOCION", r"GRATIS", r"MESESSIN", r"2X1", r"REBAJA",
                              r"^\$?\d{2,}(\.\d\d)?$")),
        R("logo", (r"COMPRA(YA|AHORA)", r"VISITANOS", r"DESCARGA", r"WWW\.?", r"\.COM"),),
    ),
    extras=("voz", "estables"),
)
