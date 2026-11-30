# -*- coding: utf-8 -*-
"""ElevenLabs (opcional, de pago). DESACTIVADO hasta que haya clave Y se active a propósito.

Clave: variable ELEVENLABS_API_KEY o guardada con config_guardar(clave=...) en el perfil (voces/elevenlabs.json,
nunca se devuelve por la API). Activación: config_guardar(activo=True). Sin ambas cosas no se hace ninguna llamada.
Pruebas: `transporte` acepta un httpx.MockTransport (no gasta créditos).

Endpoints usados (API v1):
  POST /v1/text-to-speech/{voice_id}/with-timestamps   audio + alineación por caracteres
  POST /v1/text-to-voice/design                         diseño de voz por descripción (previews)
  POST /v1/text-to-voice                                guardar una preview como voz
  POST /v1/voices/add                                   clonación instantánea (solo con consentimiento: clonacion.py)
  GET  /v1/voices                                       voces de la cuenta
Licencia: comercial solo en planes de pago (el plan gratis exige atribución y no permite uso comercial).
"""
from __future__ import annotations

import base64
import os

import numpy as np

from ..util import VocesError, dir_perfil_voces, escribir_json, leer_json
from .base import Motor, Sintesis

BASE = "https://api.elevenlabs.io"
MODELO_TTS = "eleven_multilingual_v2"
MODELO_DISENO = "eleven_multilingual_ttv_v2"
_transporte = None    # pruebas: httpx.MockTransport


def _ruta_cfg() -> str:
    return os.path.join(dir_perfil_voces(), "elevenlabs.json")


def config() -> dict:
    c = leer_json(_ruta_cfg(), {}) or {}
    clave = os.environ.get("ELEVENLABS_API_KEY") or c.get("clave") or ""
    return {"activo": bool(c.get("activo")), "tiene_clave": bool(clave), "clave_de": "entorno" if os.environ.get("ELEVENLABS_API_KEY") else ("perfil" if c.get("clave") else None),
            "modelo": c.get("modelo", MODELO_TTS), "_clave": clave}


def config_guardar(activo: bool | None = None, clave: str | None = None, modelo: str | None = None) -> dict:
    c = leer_json(_ruta_cfg(), {}) or {}
    if activo is not None:
        c["activo"] = bool(activo)
    if clave is not None:
        c["clave"] = clave.strip()
    if modelo:
        c["modelo"] = modelo
    escribir_json(_ruta_cfg(), c)
    return {k: v for k, v in config().items() if not k.startswith("_")}


def usar_transporte(t) -> None:
    global _transporte
    _transporte = t


def _cliente():
    c = config()
    if not c["activo"] or not c["_clave"]:
        raise VocesError("ElevenLabs está desactivado: agrega la clave y actívalo en Voces › Motores (es de pago)")
    import httpx
    return httpx.Client(base_url=BASE, headers={"xi-api-key": c["_clave"]}, timeout=120, transport=_transporte)


def _err(r):
    if r.status_code >= 400:
        raise VocesError(f"ElevenLabs {r.status_code}: {r.text[:300]}")
    return r


class ElevenLabs(Motor):
    id = "elevenlabs"
    nombre = "ElevenLabs (nube, de pago)"
    licencia = "Servicio de pago: uso comercial según el plan contratado"
    local = False
    capacidades = {"emocion": True, "mezcla": False, "clonacion": True, "diseno": True, "tiempos": True}

    def disponible(self) -> dict:
        c = config()
        if not c["tiene_clave"]:
            return {"ok": False, "motivo": "Opcional y de pago: sin clave de API (desactivado)"}
        if not c["activo"]:
            return {"ok": False, "motivo": "Hay clave, pero está desactivado"}
        return {"ok": True, "motivo": ""}

    def voces(self) -> list[dict]:
        if not self.disponible()["ok"]:
            return []
        with _cliente() as cl:
            d = _err(cl.get("/v1/voices")).json()
        return [{"id": v["voice_id"], "nombre": v.get("name", v["voice_id"]), "idioma": "multi",
                 "categoria": v.get("category")} for v in d.get("voices", [])]

    def sintetizar(self, texto, voz, velocidad=1.0, emocion=None, opciones=None, progreso=None) -> Sintesis:
        op = opciones or {}
        ajustes = {"stability": op.get("estabilidad", 0.5), "similarity_boost": op.get("similitud", 0.75),
                   "style": op.get("estilo", {"alegre": 0.6, "enojado": 0.7, "triste": 0.5, "emocionado": 0.8}.get(emocion, 0.0)),
                   "speed": float(min(1.2, max(0.7, velocidad or 1.0)))}
        cuerpo = {"text": texto, "model_id": config()["modelo"], "voice_settings": ajustes, "language_code": "es"}
        with _cliente() as cl:
            d = _err(cl.post(f"/v1/text-to-speech/{voz}/with-timestamps", params={"output_format": "pcm_24000"},
                             json=cuerpo)).json()
        pcm = base64.b64decode(d["audio_base64"])
        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        al = d.get("alignment") or {}
        car = (al.get("characters", []), al.get("character_start_times_seconds", []), al.get("character_end_times_seconds", [])) if al else None
        return Sintesis(audio, 24000, caracteres=car, info={"modelo": cuerpo["model_id"], "voz": voz})

    # ------------------------------------------------------------ diseño y clonación (de pago)
    def disenar(self, descripcion: str, texto: str | None = None) -> list[dict]:
        cuerpo = {"voice_description": descripcion, "model_id": MODELO_DISENO}
        if texto:
            cuerpo["text"] = texto
        with _cliente() as cl:
            d = _err(cl.post("/v1/text-to-voice/design", json=cuerpo)).json()
        return [{"generated_voice_id": p["generated_voice_id"], "audio_base64": p.get("audio_base_64", "")}
                for p in d.get("previews", [])]

    def guardar_diseno(self, nombre: str, descripcion: str, generated_voice_id: str) -> str:
        with _cliente() as cl:
            d = _err(cl.post("/v1/text-to-voice", json={"voice_name": nombre, "voice_description": descripcion,
                                                        "generated_voice_id": generated_voice_id})).json()
        return d["voice_id"]

    def clonar(self, nombre: str, muestras: list[str], descripcion: str = "", etiquetas: dict | None = None) -> str:
        """Solo se llama desde clonacion.clonar_voz (que exige consentimiento vigente)."""
        import json as _j
        archivos = [("files", (os.path.basename(m), open(m, "rb"), "audio/wav")) for m in muestras]
        try:
            with _cliente() as cl:
                d = _err(cl.post("/v1/voices/add", data={"name": nombre, "description": descripcion,
                                                        "labels": _j.dumps(etiquetas or {})}, files=archivos)).json()
        finally:
            for _, (_, f, _) in archivos:
                f.close()
        return d["voice_id"]
