# -*- coding: utf-8 -*-
"""Educativo (explicador con narrador, pasos, capítulos, diagramas, repaso): voz + OCR de títulos y pasos + pizarra,
diagramas y diapositivas (CLIP); las pantallas fijas son contenido; tramos lentos para acelerar."""
from .base import Etiqueta as E, Perfil, ReglaOCR as R

PERFIL = Perfil(
    id="educativo", nombre="Educativo", chip="Educativo (explicación, clase, pasos)", plantilla="explicativo",
    etapas=("vision", "ocr", "voz"), estatico_util=True,
    descripcion="educativo: arma capítulos por tema o paso (títulos «»), subtítulos y un repaso al final",
    preguntas=("nivel del público: principiante, intermedio o experto (nivel_publico)",
               "qué deben aprender o poder hacer al final (aprendizaje)",
               "si quiere pasos numerados, capítulos, subtítulos o un repaso/quiz al final"),
    etiquetas=(
        E("persona explicando", ("a teacher explaining to the camera", "a person presenting a lesson"), "clave", 1.2),
        E("pizarra o diagrama", ("a whiteboard with a diagram", "a hand-drawn diagram or chart"), "clave", 1.25),
        E("diapositiva", ("a presentation slide with a title and bullet points",), "clave", 1.15),
        E("demostración", ("hands demonstrating how to do something step by step", "a close-up of a practical demo"),
          "clave", 1.25),
        E("pantalla de software", ("a screenshot of a software application window",), "accion", 1.1),
        E("pantalla vacía", ("a blank empty screen",), "evitar"),
    ),
    reglas_ocr=(R("diapositiva", (r"^PASO\d", r"^STEP\d", r"^CAPITULO", r"^TEMA\d", r"^LECCION", r"^MODULO"),),),
    extras=("voz", "lentos"),
)
