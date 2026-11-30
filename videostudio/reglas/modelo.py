# -*- coding: utf-8 -*-
"""Formato de las reglas «cada vez que… haz…» (deveyes-reglas/1) y su persistencia.

<proyecto>/reglas.json = {"formato": "deveyes-reglas/1", "reglas": [regla, ...]}
regla = {
  "id": "r1", "nombre": "Ding con TV", "texto": "cada vez que diga TV pon un ding y el logo", "activa": true,
  "disparador": {"tipo": <analysis.eventos.TIPOS>, "valor": "TV", "variantes": ["te ve"], "valor_en": "a dog",
                 "medio": null, "umbral": 0.85, "conf_min": 0},
  "acciones": [{"tipo": <ACCIONES>, ...}],
  "min_sep": 1.5, "desfase": 0.0, "duracion": 1.0, "max": null, "revisar": false,
  "coincidencias": [{"id", "medio", "t0", "t1", "valor", "conf", "estado": aprobada|pendiente|descartada,
                     "salida": [[t0, t1], ...], "nota"}],
  "creada", "actualizada", "origen": "chat"|"panel"|"plantilla"
}
Plantillas: <carpeta del perfil>/reglas_plantillas.json (reglas sin coincidencias).
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import threading

FORMATO = "deveyes-reglas/1"
ACCIONES = ("sfx", "efecto", "flash", "texto", "sticker", "escena", "cortar", "acelerar", "camara", "musica",
            "marcador")
ESTADOS = ("aprobada", "pendiente", "descartada")
SIN_VALOR = ("beat", "downbeat", "corte", "aplausos", "golpe", "pico", "silencio", "cursor", "clic", "risa")
_lock = threading.Lock()


def ahora() -> str:
    return _dt.datetime.now().isoformat(timespec="seconds")


def _num(v, defecto, lo=None, hi=None):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return defecto
    if lo is not None:
        v = max(lo, v)
    if hi is not None:
        v = min(hi, v)
    return v


def normalizar_accion(a: dict) -> dict:
    if isinstance(a, str):
        a = {"tipo": "sfx", "sonido": a}
    if not isinstance(a, dict):
        raise ValueError("cada acción debe ser un objeto con «tipo»")
    t = str(a.get("tipo") or "").lower().strip()
    sinon = {"sonido": "sfx", "efecto_sonido": "sfx", "preset": "efecto", "zoom": "camara", "destello": "flash",
             "imagen": "sticker", "emoji": "sticker", "logo": "sticker", "animacion": "escena", "subtitulo": "texto",
             "cortar_muletilla": "cortar", "quitar": "cortar", "velocidad": "acelerar", "marca": "marcador"}
    t = sinon.get(t, t)
    if t not in ACCIONES:
        raise ValueError(f"acción desconocida «{a.get('tipo')}» (opciones: {', '.join(ACCIONES)})")
    out = {k: v for k, v in a.items() if k != "tipo" and not str(k).startswith("_")}
    out["tipo"] = t
    if t == "sfx" and not (out.get("sonido") or out.get("archivo")):
        out["sonido"] = out.pop("nombre", None) or "ding"
    if t == "acelerar":
        out["factor"] = _num(out.get("factor"), 2.0, 1.1, 8.0)
    if "volumen" in out:
        out["volumen"] = _num(out["volumen"], 1.0, 0.0, 2.0)
    return out


def normalizar(r: dict, rid: str | None = None) -> dict:
    """Valida y completa una regla (lanza ValueError con un mensaje en español)."""
    from videostudio.analysis.eventos import TIPOS
    if not isinstance(r, dict):
        raise ValueError("la regla debe ser un objeto")
    d = dict(r.get("disparador") or {})
    if isinstance(r.get("disparador"), str):
        d = {"tipo": "palabra", "valor": r["disparador"]}
    tipo = str(d.get("tipo") or "palabra").lower()
    tipo = {"palabras": "palabra", "dice": "palabra", "texto": "ocr", "pantalla": "ocr", "aplauso": "aplausos",
            "beats": "beat", "risas": "risa", "accion": "gesto", "gestos": "gesto", "aparicion": "objeto",
            "clics": "clic", "muletillas": "muletilla", "cifra": "palabra"}.get(tipo, tipo)
    if tipo not in TIPOS:
        raise ValueError(f"disparador desconocido «{tipo}» (opciones: {', '.join(TIPOS)})")
    d["tipo"] = tipo
    if tipo in SIN_VALOR:          # la IA a veces describe el disparador («compás fuerte»): aquí no filtra nada
        d.pop("valor", None)
        d.pop("variantes", None)
    if isinstance(d.get("variantes"), str):
        d["variantes"] = [d["variantes"]]
    d["variantes"] = [str(v) for v in d.get("variantes") or [] if str(v).strip()][:20]
    if tipo in ("palabra", "frase", "ocr", "objeto") and not (d.get("valor") or d.get("variantes")) \
            and not d.get("patron"):
        raise ValueError("falta qué palabra, texto u objeto dispara la regla («valor»)")
    acciones = [normalizar_accion(a) for a in (r.get("acciones") or ([r["accion"]] if r.get("accion") else []))]
    if not acciones:
        raise ValueError("la regla no dice qué hacer («acciones»)")
    out = {"id": rid or r.get("id") or "", "nombre": str(r.get("nombre") or "").strip()[:80],
           "texto": str(r.get("texto") or "").strip()[:300], "activa": r.get("activa", True) is not False,
           "disparador": d, "acciones": acciones,
           "min_sep": _num(r.get("min_sep"), 1.5, 0.0, 600.0), "desfase": _num(r.get("desfase"), 0.0, -10.0, 10.0),
           "duracion": _num(r.get("duracion"), 1.0, 0.1, 30.0),
           "max": int(r["max"]) if isinstance(r.get("max"), (int, float)) and r["max"] > 0 else None,
           "revisar": bool(r.get("revisar")), "origen": r.get("origen") or "panel",
           "coincidencias": list(r.get("coincidencias") or []),
           "creada": r.get("creada") or ahora(), "actualizada": ahora()}
    if not out["nombre"]:
        v = d.get("valor") or tipo
        out["nombre"] = f"{tipo} «{v}» → " + ", ".join(a["tipo"] for a in acciones)
    return out


# ----------------------------------------------------------------------------- archivo del proyecto
def _ruta(proy) -> str:
    return proy.ruta("reglas.json")


def cargar(proy) -> dict:
    try:
        with open(_ruta(proy), encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        d = {}
    d.setdefault("formato", FORMATO)
    d.setdefault("reglas", [])
    return d


def guardar(proy, d: dict):
    tmp = _ruta(proy) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, _ruta(proy))


def modificar(proy, fn):
    with _lock:
        d = cargar(proy)
        r = fn(d)
        guardar(proy, d)
        return r


def nuevo_id(d: dict) -> str:
    n = 1 + max([int(r["id"][1:]) for r in d["reglas"] if str(r.get("id", "")).startswith("r")
                 and str(r["id"])[1:].isdigit()] or [0])
    return f"r{n}"


# ----------------------------------------------------------------------------- plantillas (por perfil)
def _ruta_plantillas() -> str:
    if os.environ.get("DEVEYES_REGLAS_PLANTILLAS"):
        return os.environ["DEVEYES_REGLAS_PLANTILLAS"]
    from videostudio.perfiles import carpeta_perfil
    return os.path.join(carpeta_perfil(), "reglas_plantillas.json")


def plantillas() -> list[dict]:
    try:
        with open(_ruta_plantillas(), encoding="utf-8") as fh:
            return json.load(fh).get("plantillas") or []
    except (OSError, ValueError):
        return []


def guardar_plantillas(lista: list[dict]):
    os.makedirs(os.path.dirname(_ruta_plantillas()), exist_ok=True)
    with open(_ruta_plantillas(), "w", encoding="utf-8") as fh:
        json.dump({"formato": FORMATO, "plantillas": lista}, fh, ensure_ascii=False, indent=1)
