# -*- coding: utf-8 -*-
"""Catálogo para la biblioteca y el inspector del editor, generado del registro de efectos y del schema del plan
(así lo que agregue el dueño del schema o del registro aparece solo en la interfaz)."""
from __future__ import annotations

import json
import os

SCHEMA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "schema", "plan.schema.json")

XFADE = {
    "fade": "Fundido cruzado", "fadeblack": "Fundido a negro", "fadewhite": "Fundido a blanco",
    "dissolve": "Disolución con ruido", "pixelize": "Pixelado", "zoomin": "Zoom hacia dentro",
    "circleopen": "Círculo que se abre", "circleclose": "Círculo que se cierra", "radial": "Barrido radial",
    "wipeleft": "Cortinilla a la izquierda", "wiperight": "Cortinilla a la derecha", "wipeup": "Cortinilla arriba",
    "wipedown": "Cortinilla abajo", "slideleft": "Deslizar a la izquierda", "slideright": "Deslizar a la derecha",
    "slideup": "Deslizar arriba", "slidedown": "Deslizar abajo", "smoothleft": "Barrido suave izquierda",
    "smoothright": "Barrido suave derecha", "circlecrop": "Recorte circular", "rectcrop": "Recorte rectangular",
    "distance": "Distancia de color", "vertopen": "Apertura vertical", "horzopen": "Apertura horizontal",
    "diagtl": "Diagonal", "hlslice": "Rebanadas horizontales", "vuslice": "Rebanadas verticales",
    "hblur": "Desenfoque horizontal", "fadegrays": "Fundido en grises", "squeezeh": "Aplastar horizontal",
    "squeezev": "Aplastar vertical", "hlwind": "Viento", "coverleft": "Cubrir desde la derecha",
    "revealleft": "Revelar a la izquierda",
}


def _schema() -> dict:
    try:
        with open(SCHEMA, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def _props_schema(nodo: dict, defs: dict) -> dict:
    """Propiedades (simplificadas) de un nodo del schema: {k: {tipo, enum, default, min, max, desc}}."""
    out = {}
    for k, p in (nodo.get("properties") or {}).items():
        if "$ref" in p:
            ref = defs.get(p["$ref"].split("/")[-1], {})
            p = {**ref, **{x: y for x, y in p.items() if x != "$ref"}}
        tipo = p.get("type")
        if isinstance(tipo, list):
            tipo = "/".join(tipo)
        if "enum" in p:
            tipo = "enum"
        elif "oneOf" in p or "anyOf" in p:
            tipo = tipo or "mixto"
        out[k] = {k2: v for k2, v in dict(tipo=tipo, enum=p.get("enum"), default=p.get("default"),
                                           min=p.get("minimum"), max=p.get("maximum"),
                                           desc=p.get("description")).items() if v is not None}
    return out


def catalogo() -> dict:
    s = _schema()
    defs = s.get("$defs", {})
    out = {"efectos": [], "presets": [], "transiciones": [], "anims": [], "categorias": {}}
    try:
        from videostudio.efectos import PRESETS, REGISTRO, TRANSICIONES, ANIMS_TEXTO
        from videostudio.efectos.nucleo import CATEGORIAS, params_de
        out["categorias"] = dict(CATEGORIAS)
        for e in sorted(REGISTRO.values(), key=lambda x: (x.categoria, x.nombre)):
            if e.nombre.startswith("_"):
                continue
            ps = []
            for k, p in params_de(e).items():
                ps.append(dict(k=k, defecto=p.defecto, desc=p.desc, tipo=p.tipo, opciones=list(p.opciones),
                               min=p.minimo, max=p.maximo))
            out["efectos"].append(dict(nombre=e.nombre, categoria=e.categoria, desc=e.desc, costo=e.costo,
                                       disparo=e.disparo, alias=list(e.alias), params=ps))
        for k, p in PRESETS.items():
            out["presets"].append(dict(nombre=k, desc=p.get("desc", ""),
                                       componentes=[c[0] for c in p.get("efectos", [])]))
        for k, t in TRANSICIONES.items():
            out["transiciones"].append(dict(nombre=k, desc=t.get("desc", ""), origen="catálogo"))
        for k, d in ANIMS_TEXTO.items():
            out["anims"].append(dict(nombre=k, desc=d, letra=True))
    except Exception as e:  # sin registro de efectos: el editor sigue con lo básico
        out["error_efectos"] = str(e)
    ya = {t["nombre"] for t in out["transiciones"]}
    out["transiciones"] += [dict(nombre=k, desc=v, origen="xfade") for k, v in XFADE.items() if k not in ya]
    base = {"fade": "fundido de 0.35 s", "punch": "escala 1.45→1 en 0.14 s", "slam": "escala 2.1→1 en 0.18 s",
            "slide": "entra desde la derecha en 0.25 s", "ninguna": "sin animación"}
    anim_enum = (((defs.get("overlay") or {}).get("properties") or {}).get("anim") or {}).get("enum") or list(base)
    ya = {a["nombre"] for a in out["anims"]}
    out["anims"] = [dict(nombre=k, desc=base.get(k, ""), letra=False) for k in anim_enum if k in base] + \
        [a for a in out["anims"]] + [dict(nombre=k, desc="", letra=False) for k in anim_enum
                                      if k not in base and k not in ya]
    out["anims_schema"] = anim_enum
    out["movimientos"] = (defs.get("movimiento") or {}).get("enum") or ["fijo", "push", "pull", "pan_izq", "pan_der",
                                                                         "pan_arriba", "pan_abajo"]
    sfx = ((s.get("properties") or {}).get("sfx") or {}).get("items") or {}
    out["sfx_tipos"] = ((sfx.get("properties") or {}).get("tipo") or {}).get("enum") or \
        ["boom", "golpe", "hit", "riser", "whoosh"]
    try:
        from videostudio.engine.plan import COLORES_BASE, ESTILOS_BASE, TIPOGRAFIAS_BASE
        out["base"] = {"estilos": ESTILOS_BASE, "tipografias": TIPOGRAFIAS_BASE, "colores": COLORES_BASE}
    except ImportError:
        out["base"] = {"estilos": {}, "tipografias": {}, "colores": {}}
    out["schema"] = {
        "toma": _props_schema(defs.get("tomaBase", {}), defs),
        "grupo": _props_schema(defs.get("grupo", {}), defs),
        "overlay": _props_schema(defs.get("overlay", {}), defs),
        "estilo": _props_schema(defs.get("estilo", {}), defs),
        "sfx": _props_schema(sfx, defs),
        "musica": _props_schema(defs.get("musica", {}), defs),
    }
    return out
