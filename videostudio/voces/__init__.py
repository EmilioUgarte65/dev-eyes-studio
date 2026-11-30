# -*- coding: utf-8 -*-
"""Voces sintéticas de Dev-eyes Studio: TTS local (Kokoro, Piper), voces del perfil, efectos, diseño de voces,
clonación con consentimiento (Chatterbox/ElevenLabs opcionales) y procedencia. Contrato: docs/voces.md.

API para otros módulos (caras/lip-sync, personajes, escenas, chat, editor):
    from videostudio.voces import voz, dialogo, voces_del_perfil, voz_de_personaje, agregar_a_plan
    r = voz("¡Hola!", "m")      -> {id, ruta, url, dur, palabras[{t0,t1,texto}], visemas[{t0,t1,v}], subtitulos, srt, ...}
"""
from .nucleo import dialogo, resolver_voz, resultado, voz
from .perfil import voces_del_perfil, voz_de_personaje
from .plan import agregar_a_plan, locuciones, quitar_de_plan
from .tiempos import VISEMAS
from .util import VocesError

__all__ = ["voz", "dialogo", "resolver_voz", "resultado", "voces_del_perfil", "voz_de_personaje", "agregar_a_plan",
           "quitar_de_plan", "locuciones", "VISEMAS", "VocesError"]
