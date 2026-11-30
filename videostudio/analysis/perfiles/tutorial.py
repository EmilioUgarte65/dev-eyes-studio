# -*- coding: utf-8 -*-
"""Tutorial o demo de software: OCR + cambios de pantalla + cursor y clics + pantallas fijas útiles + tramos lentos."""
from .base import Etiqueta as E, Perfil, ReglaOCR as R

PERFIL = Perfil(
    id="tutorial", nombre="Tutorial", chip="Tutorial o demo de software", plantilla="tutorial",
    etapas=("vision", "ocr", "cursor"), estatico_util=True,
    descripcion="tutorial: sigue los pasos por pantalla (texto OCR) y los clics (zoom ahí); acelera los tramos lentos",
    preguntas=("qué programa o proceso enseña y a qué nivel", "si quiere zoom a cada clic y pasos numerados"),
    etiquetas=(
        E("pantalla de software", ("a screenshot of a software application window", "a computer desktop screen"),
          "clave", 1.2),
        E("menú o diálogo", ("a software dialog box with buttons", "a dropdown menu in an application"),
          "clave", 1.15),
        E("código o terminal", ("source code in a code editor", "a command line terminal"), "clave", 1.1),
        E("página web", ("a website in a web browser",), "neutra", 1.0),
        E("persona a cámara", ("a person talking to the camera",), "neutra", 1.0),
        E("diapositiva", ("a presentation slide with a title and bullet points",), "neutra", 1.0),
        E("pantalla vacía", ("a blank empty screen",), "evitar"),
    ),
    reglas_ocr=(R("menú o diálogo", (r"^ACEPTAR$", r"^CANCELAR$", r"^GUARDAR", r"CONFIGURACION", r"^OK$", r"^CANCEL$"),
                  minimo=2),),
    extras=("lentos", "cursor"),
)
