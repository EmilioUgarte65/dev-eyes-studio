# -*- coding: utf-8 -*-
"""Registro de motores de voz. Todos cumplen motores.base.Motor."""
from __future__ import annotations

import os

import numpy as np

from .base import Motor, Sintesis
from .chatterbox import Chatterbox
from .elevenlabs import ElevenLabs
from .fish import FishAudio
from .kokoro import Kokoro
from .piper import Piper


class Prueba(Motor):
    """Motor sintético determinista (tonos por sílaba) para pruebas sin modelos. Oculto salvo DEVEYES_VOCES_PRUEBA=1."""
    id = "prueba"
    nombre = "Prueba (tonos)"
    licencia = "propio"
    capacidades = {"emocion": False, "mezcla": False, "clonacion": False, "diseno": False, "tiempos": True}

    def voces(self):
        return [{"id": "grave", "nombre": "Grave"}, {"id": "aguda", "nombre": "Aguda"}]

    def sintetizar(self, texto, voz, velocidad=1.0, emocion=None, opciones=None, progreso=None) -> Sintesis:
        sr, f0 = 24000, (220.0 if voz == "aguda" else 120.0)
        partes, fon, t = [], [], 0.04
        partes.append(np.zeros(int(0.04 * sr), np.float32))
        for w in texto.split():
            for c in w:
                if not c.isalnum():
                    continue
                d = 0.07 / max(0.5, velocidad)
                n = np.arange(int(d * sr)) / sr
                vocal = c.lower() in "aeiouáéíóú"
                s = (0.5 * np.sin(2 * np.pi * f0 * n) + 0.25 * np.sin(2 * np.pi * 2 * f0 * n)) if vocal else \
                    0.15 * np.sin(2 * np.pi * 3 * f0 * n)
                s *= np.hanning(len(s)) ** 0.3
                partes.append(s.astype(np.float32))
                fon.append((c, t, t + d))
                t += d
            pausa = 0.25 if w[-1] in ".,;:!?" else 0.06
            partes.append(np.zeros(int(pausa * sr), np.float32))
            fon.append((" ", t, t + pausa))
            t += pausa
        return Sintesis(np.concatenate(partes), sr, fonemas=fon)


MOTORES: dict[str, Motor] = {m.id: m for m in (Kokoro(), Piper(), Chatterbox(), ElevenLabs(), FishAudio(), Prueba())}


def motor(mid: str) -> Motor:
    from ..util import VocesError
    if mid not in MOTORES:
        raise VocesError(f"Motor de voz desconocido: {mid}")
    return MOTORES[mid]


def listar(incluir_prueba: bool | None = None) -> list[dict]:
    if incluir_prueba is None:
        incluir_prueba = os.environ.get("DEVEYES_VOCES_PRUEBA") == "1"
    return [m.describir() for mid, m in MOTORES.items() if mid != "prueba" or incluir_prueba]


__all__ = ["Motor", "Sintesis", "MOTORES", "motor", "listar"]
