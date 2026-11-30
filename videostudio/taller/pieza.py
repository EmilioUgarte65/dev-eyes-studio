# -*- coding: utf-8 -*-
"""Elementos `pieza` del Taller: una RECETA declarativa que combina elementos instalados + luz + sonidos (cero
código). Un ítem de `graficos` con una pieza se expande con `expandir_pieza` en ítems normales.

    pieza.json (deveyes-pieza/1):
      {"elementos": [{"ref": "de.texto_slam@1.0.0", "plano": "detras_persona", "desfase": 0.0, "dur": 2.2,
                      "zona": "arriba", "params": {"texto": "$texto"}}],
       "luz": [{"efecto": "flash", "fuerza": 3, "dur": 0.1, "desfase": 0.0}],
       "sonidos": [{"sonido": "de.sfx_golpe@1.0.0", "desfase": 0.0, "gan_db": -3, "tipo": "golpe"}],
       "expone": ["texto"]}

  * "$<id>" en params toma el valor del parámetro `<id>` de la pieza (debe estar en `expone` y en los
    `parametros` del manifest). Sin piezas dentro de piezas (no hay ciclos).
  * `requiere` del manifest = las refs de `elementos` y `sonidos` (la promoción lo llena sola).

    out = expandir_pieza({"id": "p1", "elemento": "de.pieza_golpe_titulo@1.0.0", "cue": "c_gancho",
                          "params": {"texto": "¿YA VISTE LO NUEVO?"}}, ctx)
    out["graficos"], out["luz"], out["sonidos"]
"""
from __future__ import annotations

import json
import re

FORMATO = "deveyes-pieza/1"
EFECTOS_LUZ = ("flash", "leak", "flare", "rgb", "pulso", "quemado", "vineta", "rayos", "bloom")
TIPOS_DENTRO = ("grafico", "fondo", "efecto", "filtro_py")
PLANOS = ("fondo", "detras_persona", "delante", "texto", "post")
MAX_PARTES = 12
RE_VAR = re.compile(r"^\$([A-Za-z_][A-Za-z0-9_]{0,31})$")


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _cargar(ref: str):
    from videostudio.plugins.biblioteca import cargar
    return cargar(ref)


def refs(p: dict) -> list[str]:
    """Refs (con versión) que usa una pieza."""
    out = [e.get("ref") for e in p.get("elementos", []) if isinstance(e, dict)]
    out += [s.get("sonido") for s in p.get("sonidos", []) if isinstance(s, dict) and "@" in str(s.get("sonido"))]
    return [r.split(":", 1)[-1] for r in out if isinstance(r, str)]


def validar_pieza(p, manifest: dict | None = None, *, instalados: bool = True) -> list[str]:
    """Errores de una pieza (lista vacía = válida). `instalados`: comprueba que cada ref exista."""
    from videostudio.plugins.manifest import PluginError, RE_REF
    if not isinstance(p, dict):
        return ["pieza.json debe ser un objeto"]
    e = []
    extra = set(p) - {"elementos", "luz", "sonidos", "expone", "formato", "nota"}
    if extra:
        e.append(f"pieza: claves desconocidas {', '.join(sorted(extra))}")
    els = p.get("elementos", [])
    luz = p.get("luz", [])
    sons = p.get("sonidos", [])
    if not isinstance(els, list) or not isinstance(luz, list) or not isinstance(sons, list):
        return ["pieza: elementos, luz y sonidos son listas"]
    if not els and not luz and not sons:
        e.append("pieza vacía")
    if len(els) + len(luz) + len(sons) > MAX_PARTES:
        e.append(f"pieza con más de {MAX_PARTES} partes")
    params_m = {q.get("id"): q for q in (manifest or {}).get("parametros", []) if isinstance(q, dict)}
    expone = p.get("expone", [])
    if not isinstance(expone, list) or not all(isinstance(x, str) for x in expone):
        e.append("pieza.expone: lista de ids de parámetro")
        expone = []
    for x in expone:
        if manifest is not None and x not in params_m:
            e.append(f"pieza.expone: '{x}' no está en los parametros del manifest")

    def ver_params(d, vals):
        if not isinstance(vals, dict):
            e.append(f"{d}.params: objeto")
            return
        for k, v in vals.items():
            if isinstance(v, str) and v.startswith("$"):
                mm = RE_VAR.match(v)
                if not mm or mm.group(1) not in expone:
                    e.append(f"{d}.params.{k}: '{v}' debe ser '$<id>' de un parámetro en 'expone'")

    def ver_tiempo(d, x):
        if "desfase" in x and not (_num(x["desfase"]) and -2.0 <= x["desfase"] <= 10.0):
            e.append(f"{d}.desfase: entre -2 y 10 s")
        if "dur" in x and not (_num(x["dur"]) and 0.04 <= x["dur"] <= 30.0):
            e.append(f"{d}.dur: entre 0.04 y 30 s")

    for i, x in enumerate(els):
        d = f"elementos[{i}]"
        if not isinstance(x, dict):
            e.append(f"{d}: objeto")
            continue
        r = x.get("ref")
        if not isinstance(r, str) or not RE_REF.match(r):
            e.append(f"{d}.ref: ref con versión (de.texto_slam@1.0.0)")
        elif instalados:
            try:
                pl = _cargar(r)
                if pl.tipo not in TIPOS_DENTRO:
                    e.append(f"{d}.ref: '{r}' es un {pl.tipo} (en una pieza van {', '.join(TIPOS_DENTRO)})")
                else:
                    from videostudio.plugins import params as P
                    fijos = {k: v for k, v in (x.get("params") or {}).items()
                             if not (isinstance(v, str) and v.startswith("$"))}
                    try:
                        P.resolver(pl.manifest, fijos, f"pieza {d}")
                    except PluginError as ex:
                        e.append(str(ex))
            except PluginError as ex:
                e.append(f"{d}.ref: {ex}")
        if "plano" in x and x["plano"] not in PLANOS:
            e.append(f"{d}.plano: {' | '.join(PLANOS)}")
        ver_params(d, x.get("params", {}))
        ver_tiempo(d, x)
        extra = set(x) - {"ref", "plano", "desfase", "dur", "zona", "params", "escala", "opacidad", "modo", "id"}
        if extra:
            e.append(f"{d}: claves desconocidas {', '.join(sorted(extra))}")
    for i, x in enumerate(luz):
        d = f"luz[{i}]"
        if not isinstance(x, dict):
            e.append(f"{d}: objeto")
            continue
        if x.get("efecto") not in EFECTOS_LUZ:
            e.append(f"{d}.efecto: {' | '.join(EFECTOS_LUZ)}")
        if "fuerza" in x and not (_num(x["fuerza"]) and 1 <= x["fuerza"] <= 3):
            e.append(f"{d}.fuerza: 1-3")
        ver_tiempo(d, x)
    for i, x in enumerate(sons):
        d = f"sonidos[{i}]"
        if not isinstance(x, dict):
            e.append(f"{d}: objeto")
            continue
        s = x.get("sonido")
        if not isinstance(s, str):
            e.append(f"{d}.sonido: 'de.sfx_golpe@1.0.0' o 'musica_original:golpe'")
        elif s.startswith("musica_original:"):
            from videostudio.musica_original.sfx import nombre_sfx
            if not nombre_sfx(s.split(":", 1)[1]):
                e.append(f"{d}.sonido: '{s}' no existe en musica_original")
        elif not RE_REF.match(s.split(":", 1)[-1]):
            e.append(f"{d}.sonido: ref con versión o musica_original:<sfx>")
        elif instalados:
            try:
                if _cargar(s.split(":", 1)[-1]).tipo != "sonido":
                    e.append(f"{d}.sonido: '{s}' no es un sonido")
            except PluginError as ex:
                e.append(f"{d}.sonido: {ex}")
        if "gan_db" in x and not (_num(x["gan_db"]) and -40 <= x["gan_db"] <= 6):
            e.append(f"{d}.gan_db: entre -40 y 6")
        ver_tiempo(d, x)
    rq = (manifest or {}).get("requiere")
    if manifest is not None and rq is not None:
        faltan = sorted(set(refs(p)) - set(rq))
        if faltan:
            e.append(f"manifest.requiere: faltan {', '.join(faltan)}")
    return e


def _cue_t(ctx, cid):
    cues = getattr(ctx, "cues", None)
    if cues is None and isinstance(ctx, dict):
        cues = ctx.get("cues")
    for c in cues or []:
        if isinstance(c, dict) and c.get("id") == cid and _num(c.get("t")):
            return float(c["t"])
    return None


def _sustituir(vals: dict, pieza_vals: dict) -> dict:
    out = {}
    for k, v in (vals or {}).items():
        mm = RE_VAR.match(v) if isinstance(v, str) else None
        out[k] = pieza_vals.get(mm.group(1)) if mm else v
    return out


def expandir_pieza(item: dict, ctx=None) -> dict:
    """Ítem de `graficos` cuyo elemento es una pieza → {"graficos": [...], "luz": [...], "sonidos": [...]}.

    Tiempo base: `t_in` numérico del ítem; o el `t` del cue (si `ctx.cues` trae los cues resueltos de F) + el
    `desfase` del ítem. Si no se puede resolver, los ítems salen con el MISMO ancla del ítem (`cue`,
    `desde_palabra`…) y un `desfase` sumado (el compositor lo resuelve). Sonidos en formato deveyes-eventos-sonido/1."""
    from videostudio.plugins import params as P
    from .biblioteca import resolver
    el = resolver(item["elemento"])
    if el.tipo != "pieza":
        raise ValueError(f"'{item['elemento']}' es un {el.tipo}, no una pieza")
    p = json.loads(el.codigo)
    vals = P.resolver(el.manifest, item.get("params") or {}, f"graficos {item.get('id', '')}")
    return _expandir(el.manifest, p, vals, item, ctx)


def _expandir(manifest: dict, p: dict, vals: dict, item: dict, ctx) -> dict:
    iid = str(item.get("id") or manifest.get("id"))
    base = None
    if _num(item.get("t_in")):
        base = float(item["t_in"]) + float(item.get("desfase", 0.0) or 0.0)
    elif isinstance(item.get("cue"), str):
        tc = _cue_t(ctx, item["cue"])
        if tc is not None:
            base = tc + float(item.get("desfase", 0.0) or 0.0)
    ancla = {k: item[k] for k in ("cue", "desde_palabra", "hasta_palabra", "t_in") if k in item}

    def tiempo(desfase: float) -> dict:
        if base is not None:
            return {"t_in": round(base + desfase, 6)}
        out = dict(ancla)
        out["desfase"] = round(float(item.get("desfase", 0.0) or 0.0) + desfase, 6)
        return out

    con_sonidos = bool(p.get("sonidos"))
    graficos = []
    for k, x in enumerate(p.get("elementos", [])):
        g = {"id": f"{iid}.{k}", "elemento": x["ref"], "origen": f"pieza:{iid}"}
        g.update(tiempo(float(x.get("desfase", 0.0))))
        dur = x.get("dur", item.get("dur"))
        if dur is not None:
            g["dur"] = dur
        elif "t_out" in item:
            g["t_out"] = item["t_out"]
        for c in ("plano", "zona", "escala", "opacidad", "modo"):
            if c in x:
                g[c] = x[c]
            elif c in item and c != "plano":
                g[c] = item[c]
        if "plano" not in g and item.get("plano"):
            g["plano"] = item["plano"]
        g["params"] = _sustituir(x.get("params", {}), vals)
        if con_sonidos or item.get("sonido") is False:
            g["sonido"] = False
        graficos.append(g)
    luz = []
    for x in p.get("luz", []):
        ev = {"efecto": x["efecto"], "fuerza": x.get("fuerza", 2), "dur": x.get("dur", 0.2), "origen": f"pieza:{iid}"}
        tt = tiempo(float(x.get("desfase", 0.0)))
        if "t_in" in tt and len(tt) == 1:
            ev["t"] = tt["t_in"]
        else:
            ev.update({k: v for k, v in tt.items() if k != "t_in"})
            if "t_in" in tt:
                ev["t"] = tt["t_in"]
        for c in ("x", "y", "x1", "color"):
            if c in x:
                ev[c] = x[c]
        luz.append(ev)
    sonidos = []
    if item.get("sonido") is not False:
        for x in p.get("sonidos", []):
            s = x["sonido"]
            ref = s if s.startswith(("musica_original:", "taller:", "archivo:")) else f"taller:{s}"
            ev = {"tipo": x.get("tipo", "golpe"), "fuerza": x.get("fuerza", 2), "origen": f"graficos:{iid}",
                  "sonido": ref, "gan_db": x.get("gan_db", 0.0), "pan": x.get("pan", 0.0),
                  "prioridad": x.get("prioridad", 2)}
            tt = tiempo(float(x.get("desfase", 0.0)))
            if "t_in" in tt and len(tt) == 1:
                ev["t"] = tt["t_in"]
            else:
                ev.update({k: v for k, v in tt.items() if k != "t_in"})
                if "t_in" in tt:
                    ev["t"] = tt["t_in"]
            sonidos.append(ev)
    return {"graficos": graficos, "luz": luz, "sonidos": sonidos}
