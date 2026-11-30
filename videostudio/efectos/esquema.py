# -*- coding: utf-8 -*-
"""Fragmento de JSON Schema para los efectos, generado desde el registro, como JSON Patch (RFC 6902) sobre
videostudio/schema/plan.schema.json. `python -m videostudio.efectos schema` reescribe schema_efectos.json.

El esquema solo valida la FORMA (nombres de efecto/preset y tipos de las claves comunes); los parámetros de
cada efecto los valida `efectos.validar_plan()` con mensajes en español y sugerencias (así el esquema que va
en el prompt del LLM sigue siendo corto)."""
from __future__ import annotations

import copy
import json
import os

from . import catalogo  # noqa: F401
from .nucleo import ALIAS, REGISTRO
from .presets import PRESETS
from .texto_fx import ANIMS_TEXTO
from .transiciones import TRANSICIONES

RUTA_FRAGMENTO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema_efectos.json")
ANIMS_BASE = ["fade", "punch", "slam", "slide", "ninguna"]


PATRON_PLUGIN = r"^[a-z0-9][a-z0-9_-]*\.[a-z0-9_.-]+(@[0-9]+\.[0-9]+\.[0-9]+)?$"


def fragmento() -> dict:
    nombres = sorted(k for k in REGISTRO if not k.startswith("_")) + sorted(ALIAS)
    presets = list(PRESETS)
    comunes = {
        "desde": {"type": "number", "description": "Inicio (s). Local a la toma; de SALIDA si el efecto va en la raíz."},
        "hasta": {"type": "number", "description": "Fin (s), misma referencia que 'desde'."},
        "t": {"type": "number", "description": "Instante del golpe (efectos ⏱). Por defecto, el corte."},
        "al_beat": {"type": "boolean", "description": "Repetir en cada beat (efectos ⏱)."},
        "cada": {"type": "number", "exclusiveMinimum": 0, "description": "Con al_beat: cada cuántos beats."},
    }
    efecto = {
        "description": "Un efecto del catálogo (docs/efectos.md): un nombre, {\"efecto\": nombre, ...parámetros} o "
                       "{\"preset\": nombre}. Los parámetros de cada efecto los valida el motor.",
        "oneOf": [
            {"type": "string", "enum": nombres + presets},
            {"type": "string", "pattern": PATRON_PLUGIN},   # plugins de usuario 'id@versión' (docs/plugins.md)
            {"type": "object", "required": ["efecto"], "not": {"required": ["preset"]},
             "properties": {"efecto": {"anyOf": [{"enum": nombres}, {"type": "string", "pattern": PATRON_PLUGIN}]},
                            **comunes},
             "additionalProperties": True},
            {"type": "object", "required": ["preset"], "additionalProperties": False, "patternProperties": {"^_": {}},
             "properties": {"preset": {"enum": presets}, **comunes,
                            "intensidad": {"type": "number", "minimum": 0,
                                           "description": "Escala la fuerza de todos los componentes."}}},
        ],
    }
    lista = {"type": "array", "items": {"$ref": "#/$defs/efecto"},
             "description": "Efectos de cámara, tiempo, estilo, color, distorsión y partículas (docs/efectos.md)."}
    ritmo = {"type": "object", "additionalProperties": False, "patternProperties": {"^_": {}},
             "description": "Rejilla de beats para los efectos al_beat. Por defecto sale de musica.bpm/primer_beat/"
                            "tramos; aquí se puede dar explícita (p. ej. del análisis) o desfasar.",
             "properties": {"beats": {"type": "array", "items": {"type": "number", "minimum": 0},
                                      "description": "Segundos de SALIDA de cada beat."},
                            "desfase": {"type": "number", "description": "Corrimiento (s) de la rejilla."}}}
    return {
        "descripcion": "JSON Patch (RFC 6902) para agregar los efectos a videostudio/schema/plan.schema.json. "
                       "Aplicar con efectos.esquema.fusionar(schema) o a mano: cada 'add' crea la clave indicada.",
        "transiciones_extra": {k: v["desc"] for k, v in TRANSICIONES.items()},
        "patch": [
            {"op": "add", "path": "/$defs/efecto", "value": efecto},
            {"op": "add", "path": "/$defs/listaEfectos", "value": lista},
            {"op": "add", "path": "/properties/efectos",
             "value": {"$ref": "#/$defs/listaEfectos",
                       "description": "Efectos GLOBALES: desde/hasta/t en segundos de salida (sin desde/hasta: todo el video)."}},
            {"op": "add", "path": "/properties/ritmo", "value": ritmo},
            {"op": "add", "path": "/$defs/tomaBase/properties/efectos",
             "value": {"$ref": "#/$defs/listaEfectos", "description": "Efectos de la toma (tiempos locales a la toma)."}},
            {"op": "add", "path": "/$defs/grupo/properties/efectos",
             "value": {"$ref": "#/$defs/listaEfectos",
                       "description": "Efectos que se aplican a CADA toma del grupo (tiempos locales a cada toma)."}},
            {"op": "replace", "path": "/$defs/overlay/properties/anim/enum", "value": ANIMS_BASE + list(ANIMS_TEXTO)},
            {"op": "replace", "path": "/$defs/grupo/properties/transicion/description",
             "value": "Transición DE ENTRADA desde el grupo anterior: null (corte), \"fade\" o {tipo, dur}. 'tipo' es "
                      "cualquier transición de xfade de ffmpeg o una del catálogo: " + ", ".join(TRANSICIONES) + "."},
        ],
    }


def _ptr(doc, path):
    partes = [p.replace("~1", "/").replace("~0", "~") for p in path.lstrip("/").split("/")]
    for p in partes[:-1]:
        doc = doc[p]
    return doc, partes[-1]


def fusionar(schema: dict, frag: dict | None = None) -> dict:
    """Devuelve una copia de `schema` con el fragmento aplicado."""
    s = copy.deepcopy(schema)
    for op in (frag or fragmento())["patch"]:
        padre, k = _ptr(s, op["path"])
        if op["op"] == "add" or op["op"] == "replace":
            padre[k] = copy.deepcopy(op["value"])
        else:
            raise ValueError(op["op"])
    return s


def escribir_fragmento(ruta: str = RUTA_FRAGMENTO):
    with open(ruta, "w", encoding="utf-8") as fh:
        json.dump(fragmento(), fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    return ruta


def volcar_json(obj, ancho: int = 118) -> str:
    """JSON legible: indentado, pero los objetos/listas cortos quedan en una línea (como el schema a mano)."""
    def enl(o):
        return json.dumps(o, ensure_ascii=False, separators=(", ", ": "))

    def rec(o, ind):
        plano = enl(o)
        if not isinstance(o, (dict, list)) or len(plano) + ind <= ancho or not o:
            return plano
        pad, pad2 = " " * ind, " " * (ind + 2)
        if isinstance(o, dict):
            items = [f"{pad2}{json.dumps(k, ensure_ascii=False)}: {rec(v, ind + 2)}" for k, v in o.items()]
            return "{\n" + ",\n".join(items) + "\n" + pad + "}"
        items = [pad2 + rec(v, ind + 2) for v in o]
        return "[\n" + ",\n".join(items) + "\n" + pad + "]"
    return rec(obj, 0) + "\n"


def fusionar_en_schema_real(ruta: str | None = None) -> str:
    """Fusiona (o actualiza) el fragmento de efectos dentro de videostudio/schema/plan.schema.json.
    Es idempotente: las operaciones 'add'/'replace' dejan el mismo resultado si ya estaba fusionado."""
    from videostudio.engine import plan as P
    ruta = ruta or getattr(P, "_SCHEMA_ORIGINAL", None) or P.SCHEMA_PATH
    with open(ruta, encoding="utf-8") as fh:
        base = json.load(fh)
    nuevo = fusionar(base)
    if nuevo != base:
        with open(ruta, "w", encoding="utf-8") as fh:
            fh.write(volcar_json(nuevo))
    return ruta


def esta_fusionado(schema: dict) -> bool:
    """True si `schema` ya contiene exactamente el fragmento actual del registro."""
    return fusionar(schema) == schema


def schema_fusionado_temporal(destino: str) -> str:
    """Escribe en `destino` plan.schema.json + fragmento (para pruebas sin tocar el schema real)."""
    from videostudio.engine import plan as P
    with open(P.SCHEMA_PATH, encoding="utf-8") as fh:
        base = json.load(fh)
    os.makedirs(os.path.dirname(os.path.abspath(destino)), exist_ok=True)
    with open(destino, "w", encoding="utf-8") as fh:
        json.dump(fusionar(base), fh, ensure_ascii=False, indent=1)
    return destino


def usar_schema_temporal(destino: str):
    """Hace que engine.plan valide con el schema fusionado (solo en este proceso)."""
    from videostudio.engine import plan as P
    if getattr(P, "_SCHEMA_ORIGINAL", None) is None:
        P._SCHEMA_ORIGINAL = P.SCHEMA_PATH
        base_path = P.SCHEMA_PATH
    else:
        base_path = P._SCHEMA_ORIGINAL
    with open(base_path, encoding="utf-8") as fh:
        base = json.load(fh)
    if "efecto" in base.get("$defs", {}):     # ya fusionado por el dueño del schema
        return base_path
    os.makedirs(os.path.dirname(os.path.abspath(destino)), exist_ok=True)
    with open(destino, "w", encoding="utf-8") as fh:
        json.dump(fusionar(base), fh, ensure_ascii=False, indent=1)
    P.SCHEMA_PATH = destino
    return destino
