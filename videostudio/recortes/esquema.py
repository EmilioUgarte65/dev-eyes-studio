# -*- coding: utf-8 -*-
"""Validación de `toma.cuadro.persona` (la llama N desde `cuadro.plan.validar_toma`).

    "persona": {"recorte": true,                       # máscaras por cuadro (gráficos con plano detras_persona)
                "calidad": "video",                    # video (defecto) | alta (solo tramos cortos)
                "freeze": [{"cue": "c_no", "dur": 0.5, "estilo": "sticker", "contorno": 10, "giro": -4}],
                "pip": [{"t": 3.0, "dur": 2.0, "zona": "arriba", "forma": "redondeada", "escala": 0.35}]}

Ancla de tiempo de un freeze o PiP (exactamente una): `cue` (id de `plan.cues`), `t` (s de SALIDA) o `en` (s desde
el inicio de la toma). Medidas en px@1080 (px para un lado corto de 1080).

    from videostudio.recortes import esquema
    errores = esquema.validar({"recorte": True}, "timeline[0].tomas[0].cuadro.persona")
"""
from __future__ import annotations

import re

CLAVES = {"recorte", "calidad", "freeze", "pip"}
ESTILOS_FREEZE = ("sticker", "recorte", "sin_recorte")
FORMAS_PIP = ("redondeada", "circulo", "persona")
ZONAS = ("arriba", "centro", "abajo", "auto", "izquierda", "derecha")
_HEX = re.compile(r"^#?[0-9A-Fa-f]{6}$|^#?[0-9A-Fa-f]{3}$")

# clave -> (mínimo, máximo) para números
NUM_FREEZE = {"dur": (0.04, 6.0), "contorno": (0.0, 40.0), "giro": (-30.0, 30.0), "escala": (0.5, 2.0),
              "sombra": (0.0, 1.0), "sombra_desenfoque": (0.0, 80.0), "suavizado": (0.0, 1.5),
              "oscurecer": (0.0, 1.0), "desaturar": (0.0, 1.0), "tinte_fuerza": (0.0, 1.0),
              "desenfoque_fondo": (0.0, 30.0), "pop": (0.0, 1.5), "desfase": (-2.0, 2.0)}
TEXTO_FREEZE = {"cue", "estilo", "color_contorno", "tinte", "nota", "id"}
LISTA_FREEZE = {"sombra_desfase"}
NUM_PIP = {"dur": (0.1, 60.0), "escala": (0.1, 1.0), "borde": (0.0, 30.0), "radio": (0.0, 400.0),
           "sombra": (0.0, 1.0), "desfase": (-2.0, 2.0), "inicio": (0.0, 1e6), "velocidad": (0.1, 4.0)}
TEXTO_PIP = {"cue", "forma", "color_borde", "fuente", "nota", "id"}
LISTA_PIP = {"caja"}
TIEMPO = {"t": (0.0, 1e6), "en": (0.0, 1e6)}


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _ancla(it: dict, donde: str, errs: list):
    anclas = [k for k in ("cue", "t", "en") if k in it]
    if len(anclas) != 1:
        errs.append(f"{donde}: necesita exactamente un ancla de tiempo: cue (id de plan.cues), t (s de salida) o en "
                    f"(s desde el inicio de la toma); tiene {anclas or 'ninguna'}")
    for k, (lo, hi) in TIEMPO.items():
        if k in it and (not _num(it[k]) or not lo <= it[k] <= hi):
            errs.append(f"{donde}.{k}: debe ser un número ≥ 0")
    if "cue" in it and (not isinstance(it["cue"], str) or not it["cue"].strip()):
        errs.append(f"{donde}.cue: debe ser el id (texto) de un cue de plan.cues")


def _revisar_item(it, donde: str, num: dict, texto: set, listas: set, errs: list):
    if not isinstance(it, dict):
        errs.append(f"{donde}: debe ser un objeto")
        return
    _ancla(it, donde, errs)
    for k, v in it.items():
        if k in TIEMPO or k == "cue":
            continue
        if k in num:
            lo, hi = num[k]
            if not _num(v) or not lo <= float(v) <= hi:
                errs.append(f"{donde}.{k}: número entre {lo:g} y {hi:g}")
        elif k in texto:
            if not isinstance(v, str):
                errs.append(f"{donde}.{k}: debe ser texto")
        elif k in listas:
            n = 2 if k == "sombra_desfase" else 4
            if not (isinstance(v, list) and len(v) == n and all(_num(x) for x in v)):
                errs.append(f"{donde}.{k}: lista de {n} números")
        elif k == "zona":
            if not (v in ZONAS or (isinstance(v, list) and len(v) == 4 and all(_num(x) for x in v))):
                errs.append(f"{donde}.zona: {', '.join(ZONAS)} o [x, y, w, h] normalizado")
        else:
            errs.append(f"{donde}: clave desconocida «{k}»")


def validar(spec, donde: str = "persona") -> list[str]:
    """Lista de errores (vacía = válido)."""
    if spec is None:
        return []
    if not isinstance(spec, dict):
        return [f"{donde}: debe ser un objeto, p. ej. {{\"recorte\": true}}"]
    errs: list[str] = []
    for k in spec:
        if k not in CLAVES:
            errs.append(f"{donde}: clave desconocida «{k}» (válidas: {', '.join(sorted(CLAVES))})")
    if "recorte" in spec and not isinstance(spec["recorte"], bool):
        errs.append(f"{donde}.recorte: true o false")
    if "calidad" in spec and spec["calidad"] not in ("video", "alta"):
        errs.append(f"{donde}.calidad: «video» o «alta»")
    fr = spec.get("freeze", [])
    if not isinstance(fr, list):
        errs.append(f"{donde}.freeze: debe ser una lista")
        fr = []
    for i, it in enumerate(fr):
        d = f"{donde}.freeze[{i}]"
        _revisar_item(it, d, NUM_FREEZE, TEXTO_FREEZE, LISTA_FREEZE, errs)
        if isinstance(it, dict):
            if "dur" not in it:
                errs.append(f"{d}: falta dur (s que dura el freeze)")
            if it.get("estilo", "sticker") not in ESTILOS_FREEZE:
                errs.append(f"{d}.estilo: {', '.join(ESTILOS_FREEZE)}")
            for k in ("color_contorno", "tinte"):
                if k in it and isinstance(it[k], str) and not _HEX.match(it[k]):
                    errs.append(f"{d}.{k}: color hex #RRGGBB")
    pp = spec.get("pip", [])
    if not isinstance(pp, list):
        errs.append(f"{donde}.pip: debe ser una lista")
        pp = []
    for i, it in enumerate(pp):
        d = f"{donde}.pip[{i}]"
        _revisar_item(it, d, NUM_PIP, TEXTO_PIP, LISTA_PIP, errs)
        if isinstance(it, dict):
            if "dur" not in it:
                errs.append(f"{d}: falta dur")
            if it.get("forma", "redondeada") not in FORMAS_PIP:
                errs.append(f"{d}.forma: {', '.join(FORMAS_PIP)}")
            if "color_borde" in it and isinstance(it["color_borde"], str) and not _HEX.match(it["color_borde"]):
                errs.append(f"{d}.color_borde: color hex #RRGGBB")
    return errs


def avisos(spec) -> list[str]:
    """Consejos no bloqueantes (p. ej. contorno fuera del rango que se ve bien)."""
    out = []
    if isinstance(spec, dict):
        for i, it in enumerate(spec.get("freeze") or []):
            if isinstance(it, dict) and _num(it.get("contorno")) and not 6 <= it["contorno"] <= 14:
                out.append(f"persona.freeze[{i}].contorno={it['contorno']}: lo que se ve bien es 6–14 px@1080")
    return out
