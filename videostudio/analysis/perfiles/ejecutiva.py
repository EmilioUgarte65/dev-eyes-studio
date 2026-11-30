# -*- coding: utf-8 -*-
"""Presentación ejecutiva: voz + diapositivas y gráficas (CLIP) con su título (OCR); pantallas fijas útiles."""
from .base import Etiqueta as E, Perfil

PERFIL = Perfil(
    id="ejecutiva", nombre="Presentación ejecutiva", chip="Presentación ejecutiva", plantilla="ejecutivo",
    etapas=("vision", "ocr", "voz"), estatico_util=True,
    descripcion="ejecutiva: ordena por diapositivas y gráficas (su título va entre «»); usa las frases clave",
    etiquetas=(
        E("gráfica o tabla", ("a business chart or graph", "a table with numbers in a presentation"), "clave", 1.3),
        E("diapositiva", ("a presentation slide with a title and bullet points",), "clave", 1.2),
        E("persona a cámara", ("a person presenting to the camera", "a speaker in a business meeting"),
          "accion", 1.1),
        E("videollamada", ("a video call with several participants",), "neutra", 1.0),
        E("oficina o instalaciones", ("an office building", "a factory or warehouse"), "neutra", 1.0),
        E("pantalla vacía", ("a blank empty screen",), "evitar"),
    ),
    extras=("voz",),
)
