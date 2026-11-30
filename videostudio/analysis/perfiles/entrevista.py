# -*- coding: utf-8 -*-
"""Entrevista o testimonio: voz (transcripción, muletillas, silencios, mejores frases) + caras + plano."""
from .base import Etiqueta as E, Perfil

PERFIL = Perfil(
    id="entrevista", nombre="Entrevista", chip="Entrevista o testimonio", plantilla="entrevista",
    etapas=("vision", "caras", "voz"),
    descripcion="entrevista: arma con las mejores frases completas; corta silencios largos y muletillas",
    etiquetas=(
        E("persona a cámara", ("a person talking to the camera in an interview", "a talking head interview shot"),
          "clave", 1.3),
        E("dos personas", ("two people talking in an interview",), "clave", 1.15),
        E("detalle o manos", ("close-up of hands gesturing",), "accion", 1.0),
        E("apoyo visual", ("a building exterior", "an office or workplace with people working",
                           "a product or object on a table"), "neutra", 1.0),
        E("pantalla o texto", ("a screen with text or a slide",), "neutra", 0.9),
        E("pantalla vacía", ("a blank black or empty screen",), "evitar"),
    ),
    extras=("voz", "caras"),
)
