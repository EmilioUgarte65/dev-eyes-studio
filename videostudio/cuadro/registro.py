# -*- coding: utf-8 -*-
"""Tabla de validadores de las claves nuevas del plan (ronda 2). `engine/plan.py` la llama después de los efectos.

Cada clave la valida su módulo dueño; un módulo que todavía no existe (ImportError) se salta sin error, así el plan
valida aunque falte un paquete (stubs, contrato §10).

    from videostudio.cuadro import registro
    errores = registro.validar(plan_dict, base_dir)   # [] = sin errores

| Clave            | Valida                                                        |
|------------------|---------------------------------------------------------------|
| toma.cuadro      | N (cuadro.plan.validar_toma) → camara (G), persona (H)        |
| cuadro (raíz)    | N (cuadro.plan.validar_raiz)                                   |
| cues             | F (edicion.validar_cues)                                       |
| edicion          | F (edicion.validar)                                            |
| graficos         | N (claves comunes) + S2 (taller.validar_uso por ítem)          |
| luz              | N (cuadro.luz.validar)                                         |
| audio_pro        | M (audio_pro.validar)                                          |
| critico          | P (critico.validar)                                            |
"""
from __future__ import annotations

import importlib


def _llamar(modulo: str, funcion: str, *args) -> list[str]:
    try:
        m = importlib.import_module(modulo)
    except ImportError:
        return []
    fn = getattr(m, funcion, None)
    if fn is None:
        return []
    try:
        r = fn(*args)
    except ImportError:
        return []
    except Exception as e:  # noqa: BLE001
        return [f"{args[-1] if args and isinstance(args[-1], str) else modulo}: no se pudo validar ({e})"]
    if isinstance(r, tuple):
        r = r[0]
    return [str(x) for x in (r or [])]


def _tomas(data: dict):
    for gi, g in enumerate(data.get("timeline") or []):
        if not isinstance(g, dict):
            continue
        for ti, t in enumerate(g.get("tomas") or []):
            if isinstance(t, dict) and "cuadro" in t:
                yield f"plan.timeline[{gi}].tomas[{ti}].cuadro", t["cuadro"]


def validar(data: dict, base_dir: str) -> list[str]:
    """Errores de todas las claves nuevas presentes en `data` (lista vacía = válido)."""
    if not isinstance(data, dict):
        return []
    errs: list[str] = []
    for donde, spec in _tomas(data):
        errs += _llamar("videostudio.cuadro.plan", "validar_toma", spec, donde)
    if "cuadro" in data:
        errs += _llamar("videostudio.cuadro.plan", "validar_raiz", data["cuadro"], "plan.cuadro")
    if "cues" in data:
        errs += _llamar("videostudio.edicion", "validar_cues", data["cues"], "plan.cues")
    if "edicion" in data:
        errs += _llamar("videostudio.edicion", "validar", data["edicion"], "plan.edicion")
    if "graficos" in data:
        errs += _llamar("videostudio.cuadro.plan", "validar_graficos", data["graficos"], "plan.graficos")
        if isinstance(data["graficos"], list):
            for i, it in enumerate(data["graficos"]):
                if isinstance(it, dict) and isinstance(it.get("elemento"), str):
                    for e in _llamar("videostudio.taller", "validar_uso", it["elemento"], it.get("params") or {}):
                        errs.append(e if e.startswith("plan.") else f"plan.graficos[{i}]: {e}")
    if "luz" in data:
        errs += _llamar("videostudio.cuadro.luz", "validar", data["luz"], "plan.luz")
    if "audio_pro" in data:
        errs += _llamar("videostudio.audio_pro", "validar", data["audio_pro"], "plan.audio_pro")
    if "critico" in data:
        errs += _llamar("videostudio.critico", "validar", data["critico"], "plan.critico")
    out = []
    for e in errs:
        if e not in out:
            out.append(e)
    return out
