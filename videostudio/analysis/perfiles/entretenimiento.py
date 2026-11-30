# -*- coding: utf-8 -*-
"""Entretenimiento (historias, sketches, compilaciones, reacciones): caras y reacciones + voz + picos de audio."""
from .base import Etiqueta as E, Perfil

PERFIL = Perfil(
    id="entretenimiento", nombre="Entretenimiento", chip="Entretenimiento (sketch, historia, reacción)",
    plantilla="reel", etapas=("vision", "caras", "voz", "ambiente"),
    descripcion="entretenimiento: sigue la historia; remates, reacciones y picos de energía mandan el ritmo",
    preguntas=("si es historia, sketch, compilación o reacción (tipo_detalle)",
               "de qué trata la historia o el chiste y cuál es el remate (chiste)",
               "si es compilación, qué tienen en común"),
    etiquetas=(
        E("reacción o risa", ("a person laughing out loud", "a surprised face reaction", "people laughing together"),
          "clave", 1.3),
        E("diálogo", ("two people talking to each other in a scene",), "accion", 1.1),
        E("persona a cámara", ("a person talking to the camera",), "accion", 1.1),
        E("acción física", ("people running, falling or doing something funny", "fast physical action"),
          "clave", 1.25),
        E("lugar o ambiente", ("a room interior", "a street or landscape"), "neutra", 0.95),
        E("texto en pantalla", ("a screen with big text",), "neutra", 0.9),
        E("pantalla vacía", ("a blank black screen", "a very blurry shot"), "evitar"),
    ),
    extras=("voz", "ambiente", "fuertes"),
)
