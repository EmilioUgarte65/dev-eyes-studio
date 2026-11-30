# -*- coding: utf-8 -*-
"""Voces guardadas del perfil (`<perfil>/voces/voces.json`) y cadenas de efectos propias.

Definición de una voz:
    {"id": "narrador_estudio", "nombre": "Narrador del estudio", "motor": "kokoro", "voz": "em_alex" | {"mezcla": {...}},
     "velocidad": 1.0, "tono": 0.0, "formantes": "preservar", "emocion": "neutral", "efectos": [...],
     "personaje": "M" | null, "origen": "predefinida" | "diseñada" | "clonada", "consentimiento": id | null,
     "descripcion": "...", "opciones": {...}}
Las predefinidas (narrador_estudio, m, n, narrador_mx, narrador_fish) existen siempre; si el usuario las edita, su versión se
guarda en el perfil.

Narrador predeterminado: `narrador_defecto()` -> "narrador_fish" (Fish Audio «09 Chica enérgica») cuando Fish tiene llave
y está activo; si no, "narrador_estudio" (Kokoro, local). `voces_del_perfil()` la marca con `predeterminada: True` y la pone
primero, con una descripción que la IA lee en «Recursos › Voces».
"""
from __future__ import annotations

import copy
import datetime as _dt
import os
import re

from .util import VocesError, dir_perfil_voces, escribir_json, leer_json
from videostudio import legado as _legado

PREDEFINIDAS: dict[str, dict] = {
    "narrador_estudio": {"nombre": "Narrador del estudio", "motor": "kokoro", "voz": "em_alex", "velocidad": 1.0, "tono": 0.0,
                    "emocion": "neutral", "efectos": [], "personaje": None,
                    "descripcion": "Narrador claro y cálido para videos de la empresa"},
    "m": {"nombre": "Voz de M", "motor": "kokoro", "voz": {"mezcla": {"em_santa": 0.6, "em_alex": 0.4}}, "velocidad": 1.05,
          "tono": -2.0, "emocion": "alegre", "efectos": [{"tipo": "8bit", "bits": 8, "reduccion": 2}], "personaje": "M",
          "descripcion": "M: grave y bonachón, con un toque retro"},
    "n": {"nombre": "Voz de N", "motor": "kokoro", "voz": "ef_dora", "velocidad": 1.1, "tono": 3.0,
          "emocion": "emocionado", "efectos": [{"tipo": "caricatura", "intensidad": 0.5}], "personaje": "N",
          "descripcion": "N: aguda, rápida y traviesa"},
    "narrador_mx": {"nombre": "Narrador México (Piper)", "motor": "piper", "voz": "es_MX-ald-medium", "velocidad": 1.0,
                    "tono": 0.0, "emocion": "neutral", "efectos": [], "personaje": None,
                    "descripcion": "Acento mexicano (Piper es_MX ald)"},
    "narrador_fish": {"nombre": "Chica enérgica (Fish)", "motor": "fish", "voz": "35929683c49c4ec0bf779dc07d22620b",
                      "velocidad": 1.1, "tono": 0.0, "emocion": "neutral", "efectos": [], "personaje": None,
                      "descripcion": "Voz oficial de las promos (Fish Audio «09 Chica enérgica»): locutora joven, natural y "
                                     "enérgica, español de México. Emoción POR FRASE con `emocion` o una etiqueta al inicio "
                                     "del texto: excited, shouting, curious, confident, proud, whispering (no se lee en voz "
                                     "alta); para dirección, más formal con confident. Usa la cuenta de Fish del usuario"},
}
NARRADOR_LOCAL = "narrador_estudio"
NARRADOR_FISH = "narrador_fish"
CAMPOS = ("nombre", "motor", "voz", "velocidad", "tono", "formantes", "emocion", "efectos", "personaje", "origen",
          "consentimiento", "descripcion", "opciones", "diseno", "muestra")


def _ruta() -> str:
    return os.path.join(dir_perfil_voces(), "voces.json")


def _datos() -> dict:
    d = leer_json(_ruta(), {}) or {}
    d.setdefault("voces", {})
    d.setdefault("cadenas", {})
    d.setdefault("borradas", [])
    # la voz predefinida se llamaba distinto antes del cambio de nombre: sus ajustes pasan a la nueva (legado.py)
    for viejo, nuevo in _legado.VOCES.items():
        if viejo in d["voces"] and nuevo not in d["voces"]:
            d["voces"][nuevo] = d["voces"].pop(viejo)
        d["borradas"] = [nuevo if x == viejo else x for x in d["borradas"]]
    return d


def _completa(vid: str, v: dict, predef: bool) -> dict:
    out = {"id": vid, "velocidad": 1.0, "tono": 0.0, "formantes": "preservar", "emocion": "neutral", "efectos": [],
           "personaje": None, "origen": "predefinida" if predef else "propia", "consentimiento": None, "opciones": {}}
    out.update(copy.deepcopy(v))
    out["predefinida"] = predef
    return out


def listar() -> list[dict]:
    d = _datos()
    out = {}
    for vid, v in PREDEFINIDAS.items():
        if vid not in d["borradas"]:
            out[vid] = _completa(vid, {**v, **d["voces"].get(vid, {})}, True)
    for vid, v in d["voces"].items():
        if vid not in PREDEFINIDAS:
            out[vid] = _completa(vid, v, False)
    return list(out.values())


def obtener(vid: str) -> dict:
    vid = _legado.voz(vid)
    for v in listar():
        if v["id"] == vid:
            return v
    raise VocesError(f"No existe la voz '{vid}' en el perfil")


def _motor_disponible(mid: str, cache: dict) -> bool:
    if mid not in cache:
        try:
            from . import motores
            cache[mid] = bool(motores.motor(mid).disponible().get("ok"))
        except Exception:  # noqa: BLE001 - un motor roto no debe tumbar la lista de voces
            cache[mid] = False
    return cache[mid]


def narrador_defecto() -> str:
    """Voz que narra cuando no se pide ninguna: la de Fish si está configurada (y no se borró del perfil), si no Kokoro."""
    d = _datos()
    if NARRADOR_FISH not in d["borradas"]:
        try:
            v = obtener(NARRADOR_FISH)
            if _motor_disponible(v.get("motor", "fish"), {}):
                return NARRADOR_FISH
        except VocesError:
            pass
    return NARRADOR_LOCAL


def voces_del_perfil() -> list[dict]:
    """Resumen para otros módulos (ficha de personaje, chat): id, nombre, personaje, motor, origen, descripción,
    disponible y predeterminada. La predeterminada (narrador_defecto) va primero."""
    cache: dict = {}
    pred = narrador_defecto()
    out = [{"id": v["id"], "nombre": v.get("nombre", v["id"]), "personaje": v.get("personaje"), "motor": v.get("motor"),
            "origen": v.get("origen"), "descripcion": v.get("descripcion", ""), "emocion": v.get("emocion"),
            "disponible": _motor_disponible(v.get("motor") or "kokoro", cache), "predeterminada": v["id"] == pred}
           for v in listar()]
    out.sort(key=lambda x: not x["predeterminada"])
    return out


def voz_de_personaje(personaje: str) -> dict | None:
    p = (personaje or "").strip().lower()
    for v in listar():
        if (v.get("personaje") or "").lower() == p:
            return v
    return None


def _slug(n: str) -> str:
    s = re.sub(r"[^a-z0-9_]+", "_", (n or "").lower()).strip("_")
    return s[:40] or "voz"


def guardar(voz: dict, vid: str | None = None) -> dict:
    """Crea o actualiza una voz del perfil. Las clonadas solo las crea clonacion.py (exigen consentimiento)."""
    from . import efectos, motores
    vid = vid or voz.get("id") or _slug(voz.get("nombre", "voz"))
    if not re.fullmatch(r"[a-z0-9_]{1,40}", vid):
        raise VocesError("id de voz inválido (minúsculas, números y _)")
    motores.motor(voz.get("motor", "kokoro"))
    v = {k: voz[k] for k in CAMPOS if k in voz}
    v["efectos"] = efectos.validar(v.get("efectos"))
    d = _datos()
    previa = d["voces"].get(vid, {})
    if (voz.get("origen") == "clonada" or previa.get("origen") == "clonada") and not voz.get("_desde_clonacion"):
        # editar parámetros sí; cambiar de dueño de la voz o el consentimiento, no
        v["origen"], v["consentimiento"] = previa.get("origen", "clonada"), previa.get("consentimiento")
        if not v["consentimiento"]:
            raise VocesError("Las voces clonadas se crean desde Voces › Clonar (con consentimiento)")
        v["voz"], v["muestra"] = previa.get("voz"), previa.get("muestra")
    lleva_muestra = bool(v.get("muestra")) or (isinstance(v.get("voz"), dict) and bool(v["voz"].get("muestra")))
    if lleva_muestra and not voz.get("_desde_clonacion") and previa.get("origen") != "clonada":
        raise VocesError("Una voz con muestra de una persona solo se crea desde Voces › Clonar (con consentimiento)")
    v.setdefault("origen", previa.get("origen", "propia"))
    v["actualizada"] = _dt.datetime.now().isoformat(timespec="seconds")
    d["voces"][vid] = {**previa, **v}
    if vid in d["borradas"]:
        d["borradas"].remove(vid)
    escribir_json(_ruta(), d)
    return obtener(vid)


def borrar(vid: str) -> None:
    d = _datos()
    d["voces"].pop(vid, None)
    if vid in PREDEFINIDAS and vid not in d["borradas"]:
        d["borradas"].append(vid)
    escribir_json(_ruta(), d)


def restaurar(vid: str) -> dict:
    """Vuelve una predefinida a sus valores de fábrica."""
    d = _datos()
    d["voces"].pop(vid, None)
    if vid in d["borradas"]:
        d["borradas"].remove(vid)
    escribir_json(_ruta(), d)
    return obtener(vid)


# ------------------------------------------------------------------ cadenas de efectos guardadas
def cadenas() -> dict:
    from .efectos import CADENAS
    return {**{k: {"efectos": v, "propia": False} for k, v in CADENAS.items()},
            **{k: {"efectos": v, "propia": True} for k, v in _datos()["cadenas"].items()}}


def guardar_cadena(nombre: str, cadena: list) -> dict:
    from .efectos import validar
    d = _datos()
    d["cadenas"][_slug(nombre)] = validar(cadena)
    escribir_json(_ruta(), d)
    return cadenas()


def borrar_cadena(nombre: str) -> dict:
    d = _datos()
    d["cadenas"].pop(nombre, None)
    escribir_json(_ruta(), d)
    return cadenas()


def resolver_cadena(c):
    """Nombre de cadena (propia o de fábrica) o lista -> lista de efectos."""
    if isinstance(c, str):
        todas = cadenas()
        if c not in todas:
            raise VocesError(f"No existe la cadena de efectos '{c}'")
        return todas[c]["efectos"]
    return c or []
