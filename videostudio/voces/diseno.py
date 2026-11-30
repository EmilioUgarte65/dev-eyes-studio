# -*- coding: utf-8 -*-
"""Diseño de voces nuevas sintéticas a partir de una descripción simple.

    disenar({"tono": "grave", "ritmo": "lento", "energia": "alta", "edad": "mayor"})   o
    disenar("voz grave, lenta y con mucha energía, de señor mayor")
-> definición de voz Kokoro: mezcla ponderada de vectores de estilo (voces en español + un toque de timbre de otra voz
   elegido de forma determinista por la descripción), velocidad, tono, formantes y emoción. Se guarda en el perfil
   como voz "diseñada" (no imita a ninguna persona real).
Con ElevenLabs activo (de pago): `disenar_elevenlabs(descripcion)` usa su voice design por API.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata

from .util import VocesError

OPCIONES = {"tono": ["grave", "medio", "agudo"], "ritmo": ["lento", "normal", "rapido"],
            "energia": ["baja", "media", "alta"], "edad": ["nino", "joven", "adulto", "mayor"],
            "genero": ["hombre", "mujer", "neutro"]}
_CLAVES = {
    "tono": {"grave": "grave", "profunda": "grave", "gruesa": "grave", "baja": None, "aguda": "agudo", "agudo": "agudo",
             "fina": "agudo", "chillona": "agudo", "media": "medio"},
    "ritmo": {"lenta": "lento", "lento": "lento", "pausada": "lento", "rapida": "rapido", "rapido": "rapido", "veloz": "rapido"},
    "energia": {"energia": "alta", "energica": "alta", "animada": "alta", "emocionada": "alta", "tranquila": "baja",
                "suave": "baja", "calmada": "baja", "relajada": "baja"},
    "edad": {"nino": "nino", "nina": "nino", "infantil": "nino", "joven": "joven", "adolescente": "joven",
             "adulto": "adulto", "adulta": "adulto", "mayor": "mayor", "anciano": "mayor", "anciana": "mayor", "abuelo": "mayor",
             "abuela": "mayor", "viejo": "mayor", "senor": "mayor"},
    "genero": {"hombre": "hombre", "masculina": "hombre", "masculino": "hombre", "senor": "hombre", "abuelo": "hombre",
               "mujer": "mujer", "femenina": "mujer", "femenino": "mujer", "senora": "mujer", "abuela": "mujer", "nina": "mujer"},
}


def _sin_acentos(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if not unicodedata.combining(c))


def interpretar(descripcion: str) -> dict:
    """Texto libre -> {tono, ritmo, energia, edad, genero} (lo que no se menciona queda por defecto)."""
    t = _sin_acentos(descripcion or "")
    out = {}
    for campo, mapa in _CLAVES.items():
        for palabra in re.findall(r"[a-z]+", t):
            if palabra in mapa and mapa[palabra] and campo not in out:
                out[campo] = mapa[palabra]
    if "mucha energia" in t or "con energia" in t:
        out["energia"] = "alta"
    if "poca energia" in t:
        out["energia"] = "baja"
    return out


def _elige(seed: str, opciones: list[str]) -> str:
    h = int(hashlib.sha256(seed.encode()).hexdigest(), 16)
    return opciones[h % len(opciones)]


def disenar(desc, nombre: str | None = None, semilla: str = "") -> dict:
    """Devuelve la definición de voz (sin guardarla). `desc` = dict de OPCIONES o texto libre."""
    texto = desc if isinstance(desc, str) else ""
    p = interpretar(desc) if isinstance(desc, str) else dict(desc or {})
    for k, v in p.items():
        if k in OPCIONES and v not in OPCIONES[k]:
            raise VocesError(f"{k}: usa uno de {OPCIONES[k]}")
    tono = p.get("tono", "medio")
    genero = p.get("genero") or {"grave": "hombre", "agudo": "mujer"}.get(tono, "neutro")
    edad = p.get("edad", "adulto")
    # base en español
    if genero == "hombre":
        mez = {"em_santa": 0.6, "em_alex": 0.4} if tono == "grave" else {"em_alex": 0.75, "em_santa": 0.25}
    elif genero == "mujer":
        mez = {"ef_dora": 1.0}
    else:
        mez = {"ef_dora": 0.5, "em_alex": 0.5}
    # toque de timbre de otra voz del modelo (determinista según la descripción) -> voces distintas entre sí
    from .motores.kokoro import Kokoro
    try:
        todas = [v["id"] for v in Kokoro().voces() if v.get("solo_mezcla")]
    except Exception:
        todas = []
    pref = {"hombre": "m", "mujer": "f"}.get(genero)
    cands = [v for v in todas if len(v) > 1 and (pref is None or v[1] == pref) and v[0] in "abefhipz"] or []
    if cands:
        extra = _elige(f"{texto}|{p}|{semilla}", cands)
        mez = {k: round(w * 0.7, 3) for k, w in mez.items()}
        mez[extra] = 0.3
    semis = {"grave": -2.0, "medio": 0.0, "agudo": 2.0}[tono]
    formantes = "preservar"
    vel = {"lento": 0.88, "normal": 1.0, "rapido": 1.15}[p.get("ritmo", "normal")]
    if edad == "nino":
        semis += 4.0
        formantes = "desplazar"
        vel *= 1.05
    elif edad == "joven":
        semis += 1.0
    elif edad == "mayor":
        semis -= 1.0
        vel *= 0.92
    emocion = {"baja": "calmado", "media": "neutral", "alta": "emocionado"}[p.get("energia", "media")]
    efectos = []
    if edad == "mayor":
        efectos.append({"tipo": "sala", "tamano": 0.4})
    partes = [genero if genero != "neutro" else "", tono, p.get("ritmo", ""), f"energía {p.get('energia', 'media')}", edad]
    return {"nombre": nombre or ("Voz " + " ".join(x for x in partes if x)).strip(), "motor": "kokoro",
            "voz": {"mezcla": mez}, "velocidad": round(vel, 3), "tono": round(semis, 2), "formantes": formantes,
            "emocion": emocion, "efectos": efectos, "origen": "diseñada",
            "descripcion": texto or ", ".join(f"{k}: {v}" for k, v in p.items()),
            "diseno": {"parametros": {"tono": tono, "genero": genero, "edad": edad, "ritmo": p.get("ritmo", "normal"),
                                      "energia": p.get("energia", "media")}, "semilla": semilla}}


def disenar_elevenlabs(descripcion: str, texto_muestra: str | None = None) -> list[dict]:
    """Previews de ElevenLabs Voice Design (de pago; requiere clave y activarlo)."""
    from .motores import motor
    from .procedencia import auditar
    prev = motor("elevenlabs").disenar(descripcion, texto_muestra)
    auditar("diseno_elevenlabs", descripcion=descripcion[:200], previews=len(prev))
    return prev
