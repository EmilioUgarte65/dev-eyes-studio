# -*- coding: utf-8 -*-
"""Interfaz común de los motores de voz (TTS)."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass
class Sintesis:
    audio: np.ndarray                    # float32 mono
    sr: int
    fonemas: list | None = None          # [(simbolo, t0, t1)] si el motor da duraciones por fonema
    caracteres: tuple | None = None      # (chars, t0s, t1s) si el proveedor alinea por caracteres
    info: dict = field(default_factory=dict)


class Motor:
    id = "base"
    nombre = "Motor"
    licencia = ""
    local = True
    comercial = True
    # qué permite el motor de forma nativa (lo demás se aproxima con efectos: ver nucleo.ESTILOS)
    capacidades = {"emocion": False, "mezcla": False, "clonacion": False, "diseno": False, "tiempos": False}

    def disponible(self) -> dict:
        """{"ok": bool, "motivo": str, "falta_modelo": id|None}"""
        return {"ok": True, "motivo": ""}

    def voces(self) -> list[dict]:
        return []

    def voz_defecto(self) -> str | None:
        v = self.voces()
        return v[0]["id"] if v else None

    def sintetizar(self, texto: str, voz, velocidad: float = 1.0, emocion: str | None = None,
                   opciones: dict | None = None, progreso=None) -> Sintesis:
        raise NotImplementedError

    def describir(self) -> dict:
        d = self.disponible()
        return {"id": self.id, "nombre": self.nombre, "licencia": self.licencia, "local": self.local,
                "comercial": self.comercial, "capacidades": dict(self.capacidades), "disponible": d.get("ok", False),
                "motivo": d.get("motivo", ""), "falta_modelo": d.get("falta_modelo")}
