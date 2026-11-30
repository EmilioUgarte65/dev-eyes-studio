# -*- coding: utf-8 -*-
"""Piper (piper-tts 1.8, OHF-Voice/piper1-gpl, GPL-3.0) con voces es_MX.

Licencia: el MOTOR es GPL-3.0 desde 2025 (el repo MIT de rhasspy quedó archivado). Usarlo dentro de la empresa no
es "distribuir"; el audio generado no queda bajo la GPL. Si algún día se distribuye la app a terceros con Piper
dentro, hay que cumplir la GPL o quitar este motor (ver docs/voces.md §2).
Tiempos: con el paquete `onnx` instalado, Piper parchea el modelo en memoria y da muestras por fonema.
"""
from __future__ import annotations

import threading

import numpy as np

from .. import modelos
from .base import Motor, Sintesis

_lock = threading.Lock()
_inst: dict = {}

VOCES = {"es_MX-ald-medium": "Ald (hombre, México)", "es_MX-claude-high": "Claude (hombre, México, alta calidad)"}


class Piper(Motor):
    id = "piper"
    nombre = "Piper es-MX (local)"
    licencia = "GPL-3.0 (motor piper-tts) · voces: ald = dominio público; claude = apache-2.0 (origen dudoso)"
    capacidades = {"emocion": False, "mezcla": False, "clonacion": False, "diseno": False, "tiempos": True}

    def disponible(self) -> dict:
        try:
            import piper  # noqa: F401
        except ImportError:
            return {"ok": False, "motivo": "Falta el paquete: python -m pip install -r requirements-voces.txt"}
        if not any(modelos.instalado("piper_" + v) for v in VOCES):
            return {"ok": True, "motivo": "La voz (~63 MB) se descarga al primer uso", "falta_modelo": "piper_es_MX-ald-medium"}
        return {"ok": True, "motivo": ""}

    def voces(self) -> list[dict]:
        return [{"id": v, "nombre": n, "genero": "hombre", "idioma": "es-MX", "instalada": modelos.instalado("piper_" + v)}
                for v, n in VOCES.items()]

    def voz_defecto(self) -> str:
        return "es_MX-ald-medium"

    def _voz(self, v: str, progreso=None):
        if v not in VOCES:
            v = self.voz_defecto()
        with _lock:
            if v not in _inst:
                rutas = modelos.asegurar("piper_" + v, progreso)
                from piper import PiperVoice
                onnx = rutas[f"{v}.onnx"]
                try:
                    _inst[v] = (PiperVoice.load(onnx, include_alignments=True), True)
                except Exception:   # sin el paquete onnx: sin tiempos por fonema (se estiman)
                    _inst[v] = (PiperVoice.load(onnx), False)
            return _inst[v]

    def sintetizar(self, texto, voz, velocidad=1.0, emocion=None, opciones=None, progreso=None) -> Sintesis:
        from piper import SynthesisConfig
        pv, alinea = self._voz(voz if isinstance(voz, str) else self.voz_defecto(), progreso)
        op = opciones or {}
        cfg = SynthesisConfig(length_scale=1.0 / float(min(2.0, max(0.5, velocidad or 1.0))),
                              noise_scale=op.get("variacion"), noise_w_scale=op.get("variacion_ritmo"))
        pausa = float(op.get("pausa_frase", 0.3))
        partes, fon, t = [], [], 0.0
        sr = pv.config.sample_rate
        with _lock:
            chunks = list(pv.synthesize(texto, syn_config=cfg, include_alignments=alinea))
        for i, ch in enumerate(chunks):
            a = ch.audio_float_array.astype(np.float32)
            if ch.phoneme_alignments:
                pos = 0
                for al in ch.phoneme_alignments:
                    n = int(al.num_samples)
                    fon.append((al.phoneme, t + pos / sr, t + (pos + n) / sr))
                    pos += n
            if i < len(chunks) - 1:
                fon.append((".", t + len(a) / sr, t + len(a) / sr + pausa))
                a = np.concatenate([a, np.zeros(int(pausa * sr), np.float32)])
            partes.append(a)
            t += len(a) / sr
        audio = np.concatenate(partes) if partes else np.zeros(1, np.float32)
        return Sintesis(audio, sr, fonemas=fon or None, info={"modelo": voz})
