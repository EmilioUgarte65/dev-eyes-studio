# -*- coding: utf-8 -*-
"""VOCABULARIO PROPIO para la transcripción (nombres de la empresa, productos, personas): editable por perfil de
usuario y por proyecto.

Whisper escribe lo que «oye»: "Dev-eyes Studio" sale "dev ais studio". Dos mecanismos:
  1. `prompt_inicial()` / `hotwords()`: texto para faster-whisper (initial_prompt / hotwords) si
     voz.subtitulos.transcribir los acepta (se pasan solo si su firma los tiene);
  2. `corregir_palabras()` / `corregir_texto()`: corrección local SIEMPRE, después de transcribir: cada variante
     («dev ais studio», «devais studio») se reemplaza por el término («Dev-eyes Studio»), sin acentos ni
     mayúsculas, con parecido difuso (>= 0.88).

Archivos: <carpeta del perfil>/vocabulario.json y <proyecto>/vocabulario.json (se suman; manda el del proyecto).
    {"terminos": [{"termino": "Dev-eyes Studio", "variantes": ["dev ais studio", "devais studio"]}, ...]}
"""
from __future__ import annotations

import difflib
import hashlib
import json
import os

from .eventos import norm

DEFECTO = [
    {"termino": "Dev-eyes Studio", "variantes": ["dev ais studio", "devais studio", "dev eyes estudio", "dev ais estudio"]},
]
UMBRAL = 0.88


def _ruta_perfil() -> str | None:
    if os.environ.get("DEVEYES_VOCABULARIO"):
        return os.environ["DEVEYES_VOCABULARIO"]
    try:
        from videostudio.perfiles import carpeta_perfil
        return os.path.join(carpeta_perfil(), "vocabulario.json")
    except Exception:
        return None


def _leer(ruta: str | None) -> list[dict] | None:
    if not ruta or not os.path.isfile(ruta):
        return None
    try:
        with open(ruta, encoding="utf-8") as fh:
            d = json.load(fh)
        return [x for x in (d.get("terminos") if isinstance(d, dict) else d) or [] if isinstance(x, dict) and x.get("termino")]
    except (OSError, ValueError):
        return None


def normalizar(terminos: list) -> list[dict]:
    out, vistos = [], set()
    for x in terminos or []:
        if isinstance(x, str):
            x = {"termino": x}
        t = str(x.get("termino") or "").strip()[:80]
        if not t or t.lower() in vistos:
            continue
        vistos.add(t.lower())
        var = [str(v).strip()[:80] for v in (x.get("variantes") or []) if str(v).strip()][:12]
        out.append({"termino": t, "variantes": var})
    return out[:200]


def cargar(carpeta_proyecto: str | None = None) -> list[dict]:
    """Términos efectivos: perfil (o los de fábrica si no hay archivo) + proyecto."""
    base = _leer(_ruta_perfil())
    terms = list(DEFECTO if base is None else base)
    if carpeta_proyecto:
        extra = _leer(os.path.join(carpeta_proyecto, "vocabulario.json")) or []
        nombres = {e["termino"].lower() for e in extra}
        terms = [t for t in terms if t["termino"].lower() not in nombres] + extra
    return normalizar(terms)


def guardar(terminos: list, carpeta_proyecto: str | None = None) -> str:
    ruta = os.path.join(carpeta_proyecto, "vocabulario.json") if carpeta_proyecto else _ruta_perfil()
    if not ruta:
        raise ValueError("No hay carpeta de perfil para guardar el vocabulario")
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as fh:
        json.dump({"terminos": normalizar(terminos)}, fh, ensure_ascii=False, indent=1)
    return ruta


def huella(terminos: list | None = None) -> str:
    t = cargar() if terminos is None else terminos
    return hashlib.sha1(json.dumps(t, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:8]


def prompt_inicial(terminos: list | None = None, maximo: int = 220) -> str:
    """Texto corto para initial_prompt de whisper (sesga hacia la ortografía correcta)."""
    t = cargar() if terminos is None else terminos
    s = ", ".join(x["termino"] for x in t)
    return ("Vocabulario: " + s + ".")[:maximo] if s else ""


def hotwords(terminos: list | None = None) -> str:
    t = cargar() if terminos is None else terminos
    return " ".join(x["termino"] for x in t)[:200]


def _patrones(terminos: list) -> list[tuple[list[str], str]]:
    pats = []
    for x in terminos:
        for v in [x["termino"]] + x["variantes"]:
            n = norm(v).split()
            if n:
                pats.append((n, x["termino"]))
    pats.sort(key=lambda p: -len(p[0]))            # primero las más largas («dev ais studio» antes que «studio»)
    return pats


def corregir_palabras(palabras: list, terminos: list | None = None) -> tuple[list, int]:
    """[[t0, t1, palabra]] -> (nuevas, n_cambios). Una variante de varias palabras se junta en UNA entrada con el
    término (t0 de la primera, t1 de la última); los signos pegados a la última palabra se conservan."""
    t = cargar() if terminos is None else terminos
    if not palabras or not t:
        return list(palabras or []), 0
    pats = _patrones(t)
    ns = [norm(w[2]) for w in palabras]
    out, i, cambios = [], 0, 0
    while i < len(palabras):
        hecho = False
        for pat, term in pats:
            k = len(pat)
            if i + k > len(palabras):
                continue
            cand = " ".join(ns[i:i + k])
            obj = " ".join(pat)
            if cand == obj or (len(obj) >= 6 and difflib.SequenceMatcher(None, cand, obj).ratio() >= UMBRAL):
                orig = " ".join(w[2] for w in palabras[i:i + k])
                cola = "".join(c for c in palabras[i + k - 1][2][-1:] if c in ".,;:!?")
                nuevo = term + cola
                if norm(orig) != norm(term) or orig.strip(".,;:!? ") != term:
                    cambios += 1
                out.append([palabras[i][0], palabras[i + k - 1][1], nuevo])
                i += k
                hecho = True
                break
        if not hecho:
            out.append(list(palabras[i]))
            i += 1
    return out, cambios


def corregir_texto(texto: str, terminos: list | None = None) -> str:
    pals = [[0, 0, w] for w in (texto or "").split()]
    nuevas, n = corregir_palabras(pals, terminos)
    return " ".join(w[2] for w in nuevas) if n else texto


def corregir_transcripcion(tr: dict, terminos: list | None = None) -> dict:
    """Aplica el vocabulario a {segmentos: [{t0,t1,texto}], palabras: [[t0,t1,w]]} (copia)."""
    t = cargar() if terminos is None else terminos
    pal, n = corregir_palabras(tr.get("palabras") or [], t)
    segs = [{**s, "texto": corregir_texto(s.get("texto", ""), t)} for s in tr.get("segmentos") or []]
    return {**tr, "palabras": pal, "segmentos": segs, "vocabulario_cambios": n}
