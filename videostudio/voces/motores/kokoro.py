# -*- coding: utf-8 -*-
"""Kokoro-82M (Apache-2.0) vía kokoro-onnx (MIT), en CPU con onnxruntime.

- Español: ef_dora (mujer), em_alex y em_santa (hombres). No hay voces es-MX propias: el acento es neutro/ibérico
  suave según la voz; los fonemas salen de espeak-ng "es" (se pronuncia "TV" como "te ve").
- Mezcla de voces: el estilo de cada voz es un vector (510×1×256); una voz nueva = suma ponderada (diseño de voz).
- Tiempos: el modelo fp16 de model-files-v1.1 trae la salida "duration" -> fonemas con t0/t1.
- Rendimiento medido (i5-12450H): fp16 + 4 hilos ≈ 0.3 s por segundo de audio, ya cargado (la primera llamada
  tarda unos 10-30 s en compilar el grafo). El int8 resultó 10 veces más lento en esta CPU y no se usa.
"""
from __future__ import annotations

import threading

import numpy as np

from .. import modelos
from .base import Motor, Sintesis

_lock = threading.Lock()
_inst = {}

NOMBRES = {"ef_dora": "Dora (mujer, español)", "em_alex": "Álex (hombre, español)", "em_santa": "Santa (hombre grave, español)"}


def todas_las_voces() -> list[str]:
    """Nombres del archivo de voces (npz) sin cargar el modelo; [] si aún no se descargó."""
    if "nombres" not in _inst:
        if not modelos.instalado("kokoro"):
            return []
        with np.load(modelos.rutas("kokoro")["voices-v1.0.bin"]) as z:
            _inst["nombres"] = sorted(z.files)
    return _inst["nombres"]


def _genero(v: str) -> str:
    return "mujer" if len(v) > 1 and v[1] == "f" else "hombre"


class Kokoro(Motor):
    id = "kokoro"
    nombre = "Kokoro (local)"
    licencia = "Apache-2.0 (modelo) + MIT (kokoro-onnx)"
    capacidades = {"emocion": False, "mezcla": True, "clonacion": False, "diseno": True, "tiempos": True}

    def disponible(self) -> dict:
        try:
            import kokoro_onnx  # noqa: F401
        except ImportError:
            return {"ok": False, "motivo": "Falta el paquete: python -m pip install -r requirements-voces.txt"}
        if not modelos.instalado("kokoro"):
            return {"ok": True, "motivo": "El modelo (~190 MB) se descarga al primer uso", "falta_modelo": "kokoro"}
        return {"ok": True, "motivo": ""}

    def _k(self, progreso=None):
        with _lock:
            if "k" not in _inst:
                rutas = modelos.asegurar("kokoro", progreso)
                import onnxruntime as ort
                from kokoro_onnx import Kokoro as K
                ort.set_default_logger_severity(3)
                so = ort.SessionOptions()
                so.intra_op_num_threads = 4       # en el i5-12450H 4 hilos (P-cores) rinden más que 8
                so.log_severity_level = 3
                s = ort.InferenceSession(rutas["kokoro-v1.0.fp16.onnx"], so, providers=["CPUExecutionProvider"])
                _inst["k"] = K.from_session(s, rutas["voices-v1.0.bin"])
            return _inst["k"]

    def voces(self) -> list[dict]:
        es = [{"id": v, "nombre": n, "genero": _genero(v), "idioma": "es"} for v, n in NOMBRES.items()]
        # el resto solo sirve para mezclar (timbre); hablan con fonemas en español
        es += [{"id": v, "nombre": v, "genero": _genero(v), "idioma": v[0], "solo_mezcla": True}
               for v in todas_las_voces() if v not in NOMBRES]
        return es

    def voz_defecto(self) -> str:
        return "em_alex"

    def estilo(self, voz, progreso=None) -> np.ndarray:
        """Vector de estilo de una voz o de una mezcla {"mezcla": {"em_alex": 0.7, "ef_dora": 0.3}}."""
        k = self._k(progreso)
        if isinstance(voz, dict):
            mez = voz.get("mezcla") or {}
            tot = sum(max(0.0, float(w)) for w in mez.values())
            if not mez or tot <= 0:
                return k.get_voice_style(self.voz_defecto())
            return sum(k.get_voice_style(v) * (max(0.0, float(w)) / tot) for v, w in mez.items()).astype(np.float32)
        return k.get_voice_style(voz or self.voz_defecto())

    def sintetizar(self, texto, voz, velocidad=1.0, emocion=None, opciones=None, progreso=None) -> Sintesis:
        k = self._k(progreso)
        st = self.estilo(voz)
        op = opciones or {}
        vel = float(min(2.0, max(0.5, velocidad or 1.0)))
        with _lock:
            audio, sr, tm = k.create_timed(texto, st, vel, op.get("idioma", "es"),
                                           sentence_pause=float(op.get("pausa_frase", 0.3)),
                                           clause_pause=float(op.get("pausa_coma", 0.12)))
        fon = [(t.phoneme, float(t.start), float(t.end)) for t in tm] if tm else None
        return Sintesis(np.asarray(audio, dtype=np.float32), int(sr), fonemas=fon, info={"modelo": "kokoro-v1.0.fp16"})
