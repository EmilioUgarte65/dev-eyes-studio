# -*- coding: utf-8 -*-
"""Chatterbox Multilingual (Resemble AI, MIT): emoción (exaggeration) y clonación zero-shot. OPCIONAL.

No se instala en el Python de la app: chatterbox-tts 0.1.7 fija torch==2.6, numpy 1.26 y transformers 5.2, lo que
rompería Demucs/torch 2.13+cu130 de la voz. Se usa desde un entorno virtual aparte, por subproceso:

    python -m venv C:\\deveyes_chatterbox
    C:\\deveyes_chatterbox\\Scripts\\python -m pip install chatterbox-tts
    set DEVEYES_CHATTERBOX_PY=C:\\deveyes_chatterbox\\Scripts\\python.exe     (o voces/chatterbox.json {"python": ...})

Memoria: el modelo base (~0.5 B parámetros) pide ~4-6 GB de VRAM y el multilingüe ~7 GB: en la RTX 3050 de 4 GB
no cabe con holgura -> CPU (lento: decenas de segundos por frase). Todo audio de Chatterbox lleva la marca de agua
neuronal PerTh de Resemble además de la marca propia de Dev-eyes Studio.
La clonación solo se invoca desde clonacion.py con un consentimiento vigente.
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile

from ..util import VocesError, dir_perfil_voces, leer_json, leer_wav
from .base import Motor, Sintesis

WORKER = os.path.join(os.path.dirname(__file__), "_chatterbox_worker.py")
EMOCION = {"neutral": 0.5, "alegre": 0.7, "emocionado": 0.9, "enojado": 0.85, "triste": 0.35, "calmado": 0.3}


def python_venv() -> str | None:
    p = os.environ.get("DEVEYES_CHATTERBOX_PY") or (leer_json(os.path.join(dir_perfil_voces(), "chatterbox.json"), {}) or {}).get("python")
    return p if p and os.path.isfile(p) else None


class Chatterbox(Motor):
    id = "chatterbox"
    nombre = "Chatterbox multilingüe (local, opcional)"
    licencia = "MIT (Resemble AI) · incluye marca de agua PerTh"
    capacidades = {"emocion": True, "mezcla": False, "clonacion": True, "diseno": False, "tiempos": False}

    def disponible(self) -> dict:
        if not python_venv():
            return {"ok": False, "motivo": "No instalado: requiere un entorno virtual aparte (ver docs/voces.md §2.3)"}
        return {"ok": True, "motivo": "CPU o GPU con >= 7 GB; en 4 GB va por CPU (lento)"}

    def voces(self) -> list[dict]:
        return [{"id": "defecto", "nombre": "Voz por defecto del modelo", "idioma": "es"}]

    def sintetizar(self, texto, voz, velocidad=1.0, emocion=None, opciones=None, progreso=None) -> Sintesis:
        py = python_venv()
        if not py:
            raise VocesError(self.disponible()["motivo"])
        op = opciones or {}
        muestra = None
        if isinstance(voz, dict) and voz.get("muestra"):
            muestra = voz["muestra"]        # voz clonada: clonacion.py valida el consentimiento antes de llegar aquí
        with tempfile.TemporaryDirectory(prefix="deveyes_cb_") as d:
            salida = os.path.join(d, "o.wav")
            pedido = {"texto": texto, "idioma": "es", "salida": salida, "muestra": muestra,
                      "exaggeration": float(op.get("exageracion", EMOCION.get(emocion or "neutral", 0.5))),
                      "cfg_weight": float(op.get("cfg", 0.5)), "dispositivo": op.get("dispositivo", "auto")}
            r = subprocess.run([py, WORKER], input=json.dumps(pedido), capture_output=True, text=True, timeout=1800,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if r.returncode != 0 or not os.path.isfile(salida):
                raise VocesError(f"Chatterbox falló: {(r.stderr or r.stdout).strip()[-400:]}")
            x, sr = leer_wav(salida)
        return Sintesis(x, sr, info={"modelo": "chatterbox-multilingual", "marca_perth": True})
