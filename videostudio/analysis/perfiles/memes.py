# -*- coding: utf-8 -*-
"""Memes (texto arriba/abajo, reacción, zoom dramático, freeze frame, cortes cómicos): caras y reacciones + picos y
golpes de audio + voz (el remate) + momentos más fuertes."""
from .base import Etiqueta as E, Perfil

PERFIL = Perfil(
    id="memes", nombre="Memes", chip="Memes", plantilla="anuncio",
    etapas=("vision", "caras", "voz", "ambiente"),
    descripcion="memes: corto; busca la cara o el momento del remate para freeze frame o zoom dramático",
    preguntas=("cuál es el chiste (chiste)",
               "el formato de meme: texto arriba y abajo estilo Impact, reacción, «cuando…», zoom dramático o freeze "
               "frame (formato_meme)", "la referencia o meme conocido (referencias)"),
    etiquetas=(
        E("cara de reacción", ("a close-up of a face with an exaggerated expression", "a shocked or funny face"),
          "clave", 1.35),
        E("momento gracioso", ("a person falling or failing in a funny way", "something unexpected happening"),
          "clave", 1.3),
        E("animal", ("a funny animal",), "clave", 1.2),
        E("videojuego", ("a video game screenshot",), "accion", 1.05),
        E("texto en pantalla", ("a meme with big white text",), "neutra", 1.0),
        E("pantalla vacía", ("a blank black screen",), "evitar"),
    ),
    extras=("fuertes", "caras", "ambiente", "voz"),
    max_lineas=24,
)
