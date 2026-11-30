# -*- coding: utf-8 -*-
"""Operaciones de edición sobre el plan crudo (dict). Funciones puras: `aplicar(plan, op)` devuelve una copia
editada y un dict de información (avisos, selección nueva, descripción). No escriben archivos ni validan con el
motor (eso lo hace `guardado`).

Una operación es un dict {"op": nombre, ...}. Direccionamiento de tomas por (g, k): grupo y posición plana
(las series cuentan un elemento por toma). Las listas con tiempo se nombran así:

    overlays -> plan.overlays          efectos -> plan.efectos (globales)     sfx -> plan.sfx
    flashes  -> plan.flashes           musica  -> plan.musica.tramos          voz -> plan.voz.continua

Reglas que mantiene: tras cualquier cambio del timeline, `proyecto.duracion` se recalcula (si existe) para que
cuadre con la suma de los grupos; los grupos vacíos se eliminan; al tocar una toma de una serie, la serie se
"separa" en tomas sueltas (sin pérdida) salvo que se pida `toda_serie`.
"""
from __future__ import annotations

import copy
import os
import re

from . import modelo as M
from .modelo import DUR_MIN, r3


class OpError(ValueError):
    """Operación imposible (mensaje en español para la interfaz)."""


LISTAS = {"overlays": ("overlays",), "efectos": ("efectos",), "sfx": ("sfx",), "flashes": ("flashes",),
          "musica": ("musica", "tramos"), "voz": ("voz", "continua"), "clips": ("clips",),
          "marcadores": ("marcadores",)}
NOMBRES_LISTA = {"overlays": "texto", "efectos": "efecto", "sfx": "SFX", "flashes": "flash",
                 "musica": "tramo de música", "voz": "tramo de voz", "clips": "clip", "marcadores": "marcador"}


# ====================================================================== utilidades
def _set_props(d: dict, props: dict):
    for k, v in (props or {}).items():
        if v is None:
            d.pop(k, None)
        else:
            d[k] = copy.deepcopy(v)
    # pares excluyentes
    if "dur" in (props or {}) and props["dur"] is not None:
        d.pop("beats", None)
    if "beats" in (props or {}) and props["beats"] is not None:
        d.pop("dur", None)
    if "velocidad" in (props or {}) and props["velocidad"] is not None:
        d.pop("rampa", None)
    if "rampa" in (props or {}) and props["rampa"] is not None:
        d.pop("velocidad", None)


def _grupo(plan, g) -> dict:
    tl = plan.get("timeline") or []
    if not 0 <= g < len(tl):
        raise OpError(f"No existe el grupo {g}")
    return tl[g]


def _expandir_serie(plan, g: int, ti: int):
    grp = _grupo(plan, g)
    t = grp["tomas"][ti]
    if "serie" not in t:
        return
    nuevas = [M.elemento_serie(t, si) for si in range(len(t["serie"]))]
    grp["tomas"][ti:ti + 1] = nuevas


def _toma_mut(plan, g: int, k: int) -> dict:
    """Devuelve la toma (g, k) como dict editable propio (separa su serie si hace falta)."""
    ti, si = M.localizar(plan, g, k)
    if si is not None:
        _expandir_serie(plan, g, ti)
        ti, si = M.localizar(plan, g, k)
    return _grupo(plan, g)["tomas"][ti]


def _fijar_dur(t: dict, d: float):
    t["dur"] = r3(max(DUR_MIN, d))
    t.pop("beats", None)


def _limpiar_grupos(plan):
    tl = plan.get("timeline") or []
    plan["timeline"] = [g for g in tl if g.get("tomas")]
    if plan["timeline"] and M.transicion(plan["timeline"][0]):
        plan["timeline"][0].pop("transicion", None)


def _pos_de(plan, obj) -> tuple[int, int] | None:
    """(g, k) de un dict de toma por identidad."""
    for gi, g in enumerate(plan.get("timeline") or []):
        k = 0
        for t in g["tomas"]:
            if t is obj:
                return gi, k
            k += len(t["serie"]) if "serie" in t else 1
    return None


def _ancla(plan, g: int, k: int):
    """Objeto de toma ANTES del cual se inserta en la posición plana k del grupo g (None = al final)."""
    planas = M.tomas_planas(plan, g)
    if k >= len(planas):
        return None
    ti, si, _ = planas[k]
    if si not in (None, 0):
        _expandir_serie(plan, g, ti)
        ti, _ = M.localizar(plan, g, k)
    return _grupo(plan, g)["tomas"][ti]


def _insertar_antes(plan, g: int, ancla, obj):
    tomas = _grupo(plan, g)["tomas"]
    if ancla is None:
        tomas.append(obj)
    else:
        idx = next(i for i, t in enumerate(tomas) if t is ancla)
        tomas.insert(idx, obj)


def _estilos_base() -> dict:
    try:
        from videostudio.engine.plan import ESTILOS_BASE
        return ESTILOS_BASE
    except ImportError:
        return {}


def _id_unico(existentes: set, base: str) -> str:
    # una copia hecha a mano de un overlay automático del pipeline ("auto_*") ya no es automática
    base = re.sub(r"_\d+$", "", re.sub(r"^auto_", "", base)) or "x"
    n = 2
    while f"{base}_{n}" in existentes:
        n += 1
    return f"{base}_{n}"


def _es_preset(nombre: str) -> bool:
    try:
        from videostudio.efectos import PRESETS
        return nombre in PRESETS
    except Exception:
        return False


def _efecto_dict(e) -> dict:
    if isinstance(e, dict):
        return e
    return {"preset": e} if _es_preset(e) else {"efecto": e}


def _dur_fuente(ctx, alias) -> float | None:
    return (ctx.get("duraciones") or {}).get(alias)


# ====================================================================== tomas
def op_toma_props(plan, op, ctx, info):
    g, k = op["g"], op["k"]
    props = dict(op.get("props") or {})
    ti, si = M.localizar(plan, g, k)
    grp = _grupo(plan, g)
    if si is not None:
        t = grp["tomas"][ti]
        item = {k2: props.pop(k2) for k2 in ("fuente", "inicio") if k2 in props}
        if item:
            it = t["serie"][si]
            a, ini = (it[0], it[1]) if isinstance(it, list) else (it["fuente"], it["inicio"])
            a, ini = item.get("fuente", a), item.get("inicio", ini)
            t["serie"][si] = [a, r3(ini)] if isinstance(it, list) else {"fuente": a, "inicio": r3(ini)}
        if props:
            if op.get("toda_serie"):
                _set_props(t, props)
            else:
                _set_props(_toma_mut(plan, g, k), props)
    else:
        _set_props(grp["tomas"][ti], props)
    info["desc"] = "propiedades de la toma"


def op_toma_velocidad(plan, op, ctx, info):
    t = _toma_mut(plan, op["g"], op["k"]) if not op.get("toda_serie") else None
    if t is None:
        ti, _ = M.localizar(plan, op["g"], op["k"])
        t = _grupo(plan, op["g"])["tomas"][ti]
    v = float(op["velocidad"])
    if v <= 0:
        raise OpError("La velocidad debe ser mayor que 0")
    consumo = M.consumo_fuente(t, None, plan)
    t.pop("rampa", None)
    if abs(v - 1.0) < 1e-9:
        t.pop("velocidad", None)
    else:
        t["velocidad"] = r3(v)
    if op.get("mantener_fuente") and consumo > 0:
        _fijar_dur(t, consumo / v)
    info["desc"] = f"velocidad {v}x"


def op_toma_recortar(plan, op, ctx, info):
    """lado 'inicio' con delta>0 quita del principio (la toma empieza más tarde en la fuente);
    lado 'fin' con delta>0 alarga el final. Los deltas son segundos de SALIDA."""
    g, k, lado, delta = op["g"], op["k"], op["lado"], float(op["delta"])
    t = _toma_mut(plan, g, k)
    d = M.dur_toma(t, plan)
    negro = t.get("negro")
    if lado == "inicio":
        nd = max(DUR_MIN, d - delta)
        de = d - nd                      # recorte efectivo (negativo = se alarga hacia atrás)
        if not negro:
            if de >= 0:
                t["inicio"] = r3(float(t.get("inicio", 0)) + M.consumo_fuente(t, de))
            else:
                r = t.get("rampa")
                v = float(r["v1"]) if r else float(t.get("velocidad", 1.0))
                if t.get("congelar"):
                    v = 0.0
                atras = -de * v
                ini = float(t.get("inicio", 0))
                if atras > ini:
                    info["avisos"].append("la toma ya empieza en el segundo 0 de la fuente")
                    nd = d + (ini / v if v else -de)
                    atras = ini
                t["inicio"] = r3(ini - atras)
            r = t.get("rampa")
            if r:
                c = float(r["cambio"]) - (d - nd)
                if c <= 0:
                    t.pop("rampa")
                    t["velocidad"] = r["v2"]
                else:
                    r["cambio"] = r3(c)
        _fijar_dur(t, nd)
    elif lado == "fin":
        nd = max(DUR_MIN, d + delta)
        df = _dur_fuente(ctx, t.get("fuente"))
        if df and not negro and not t.get("congelar"):
            disponible = df - 0.05 - float(t.get("inicio", 0))
            if M.consumo_fuente(t, nd) > disponible:
                lo, hi = 0.0, nd
                for _ in range(40):
                    mid = (lo + hi) / 2
                    lo, hi = (mid, hi) if M.consumo_fuente(t, mid) <= disponible else (lo, mid)
                nd = max(DUR_MIN, lo)
                info["avisos"].append("la toma llegó al final de su video fuente")
        _fijar_dur(t, nd)
        if t.get("oscurecer", 0) >= nd:
            t["oscurecer"] = r3(nd / 2)
    else:
        raise OpError("lado debe ser 'inicio' o 'fin'")
    info["sel"] = {"tipo": "toma", "g": g, "k": k}
    info["desc"] = "recorte de toma"


def op_toma_dividir(plan, op, ctx, info):
    """Divide la toma que está en el segundo de salida `t` (o la toma g,k en su segundo local `en`)."""
    if "t" in op:
        x = M.toma_en(plan, float(op["t"]))
        if not x:
            raise OpError("No hay toma en ese punto")
        g, k, dt = x["g"], x["k"], float(op["t"]) - x["t0"]
    else:
        g, k, dt = op["g"], op["k"], float(op["en"])
    t = _toma_mut(plan, g, k)
    d = M.dur_toma(t, plan)
    if dt < DUR_MIN or d - dt < DUR_MIN:
        raise OpError("El punto de corte está justo en un borde de la toma")
    a, b = copy.deepcopy(t), copy.deepcopy(t)
    _fijar_dur(a, dt)
    _fijar_dur(b, d - dt)
    if not t.get("negro"):
        b["inicio"] = r3(float(t.get("inicio", 0)) + M.consumo_fuente(t, dt))
    r = t.get("rampa")
    if r:
        c = float(r["cambio"])
        if c <= dt:
            b.pop("rampa")
            b["velocidad"] = r["v2"]
        else:
            a.pop("rampa")
            a["velocidad"] = r["v1"]
            b["rampa"]["cambio"] = r3(c - dt)
    a.pop("oscurecer", None)
    b.pop("shake", None)
    if "zoom" in t and isinstance(t["zoom"], list) and len(t["zoom"]) == 2:
        z0, z1 = t["zoom"]
        zm = r3(z0 + (z1 - z0) * dt / d)
        a["zoom"], b["zoom"] = [z0, zm], [zm, z1]
    tomas = _grupo(plan, g)["tomas"]
    idx = next(i for i, x in enumerate(tomas) if x is t)
    tomas[idx:idx + 1] = [a, b]
    info["sel"] = {"tipo": "toma", "g": g, "k": k + 1}
    info["desc"] = "dividir toma"


def op_toma_duplicar(plan, op, ctx, info):
    t = _toma_mut(plan, op["g"], op["k"])
    tomas = _grupo(plan, op["g"])["tomas"]
    idx = next(i for i, x in enumerate(tomas) if x is t)
    tomas.insert(idx + 1, copy.deepcopy(t))
    info["sel"] = {"tipo": "toma", "g": op["g"], "k": op["k"] + 1}
    info["desc"] = "duplicar toma"


def op_toma_borrar(plan, op, ctx, info):
    if sum(len(M.tomas_planas(plan, gi)) for gi in range(len(plan["timeline"]))) <= 1:
        raise OpError("No se puede borrar la única toma del video")
    t = _toma_mut(plan, op["g"], op["k"])
    tomas = _grupo(plan, op["g"])["tomas"]
    tomas.pop(next(i for i, x in enumerate(tomas) if x is t))
    _limpiar_grupos(plan)
    info["sel"] = None
    info["desc"] = "borrar toma"


def op_toma_mover(plan, op, ctx, info):
    """Mueve la toma (g, k) antes de la posición plana a_k del grupo a_g (a_k = n para ponerla al final)."""
    g, k, ag, ak = op["g"], op["k"], op["a_g"], op["a_k"]
    t = _toma_mut(plan, g, k)
    ancla = _ancla(plan, ag, ak)
    if ancla is t:
        info["desc"] = "mover toma (sin cambio)"
        return
    tomas = _grupo(plan, g)["tomas"]
    tomas.pop(next(i for i, x in enumerate(tomas) if x is t))
    _insertar_antes(plan, ag, ancla, t)
    _limpiar_grupos(plan)
    p = _pos_de(plan, t)
    info["sel"] = {"tipo": "toma", "g": p[0], "k": p[1]} if p else None
    info["desc"] = "mover toma"


def _alias_para(plan, ruta: str, rol: str) -> str:
    fu = plan.setdefault("fuentes", {})
    nr = os.path.normcase(os.path.abspath(ruta))
    for a, v in fu.items():
        r = v if isinstance(v, str) else v.get("ruta", "")
        if os.path.normcase(os.path.abspath(os.path.expandvars(r))) == nr:
            return a
    if rol == "video":
        cands = [chr(c) for c in range(ord("A"), ord("Z") + 1)] + [f"V{n}" for n in range(1, 100)]
    elif rol in ("musica", "voz", "efecto"):
        cands = [f"M{n}" for n in range(1, 100)]
    elif rol == "logo":   # solo el medio con rol logo toma el alias "logo" (lo usan el gusto y la marca de agua)
        cands = ["logo"] + [f"img{n}" for n in range(1, 100)]
    else:                 # imagen, fondo, personaje, marca_agua...
        cands = [f"img{n}" for n in range(1, 100)]
    alias = next(c for c in cands if c not in fu)
    fu[alias] = ruta.replace("\\", "/")
    return alias


def op_fuente_agregar(plan, op, ctx, info):
    alias = _alias_para(plan, op["ruta"], op.get("rol", "video"))
    info["alias"] = alias
    info["desc"] = f"fuente {alias}"


def op_toma_insertar(plan, op, ctx, info):
    """Inserta una toma nueva en (g, k). `toma` = dict; o `ruta` de un video (se agrega a fuentes)."""
    toma = copy.deepcopy(op.get("toma") or {})
    if op.get("ruta"):
        toma["fuente"] = _alias_para(plan, op["ruta"], "video")
    toma.setdefault("inicio", 0.0)
    if "dur" not in toma and "beats" not in toma:
        toma["dur"] = 2.0
    if not toma.get("negro") and "fuente" not in toma:
        raise OpError("La toma nueva necesita una fuente")
    if toma.get("negro"):
        toma.pop("fuente", None)
        toma.pop("inicio", None)
    tl = plan.setdefault("timeline", [])
    if not tl:
        tl.append({"id": "g1", "tomas": [toma]})
        info["sel"] = {"tipo": "toma", "g": 0, "k": 0}
    else:
        g = min(max(0, op.get("g", len(tl) - 1)), len(tl) - 1)
        k = op.get("k", len(M.tomas_planas(plan, g)))
        _insertar_antes(plan, g, _ancla(plan, g, k), toma)
        p = _pos_de(plan, toma)
        info["sel"] = {"tipo": "toma", "g": p[0], "k": p[1]}
    info["desc"] = "insertar toma"


# ====================================================================== grupos
def op_grupo_props(plan, op, ctx, info):
    grp = _grupo(plan, op["g"])
    props = dict(op.get("props") or {})
    if "tomas" in props:
        raise OpError("Usa las operaciones de toma para cambiar las tomas")
    _set_props(grp, props)
    info["desc"] = "propiedades del grupo"


def op_grupo_mover(plan, op, ctx, info):
    tl = plan["timeline"]
    g, a = op["g"], op["a"]
    grp = _grupo(plan, g)
    ancla = tl[a] if a < len(tl) else None
    if ancla is grp:
        return
    tl.remove(grp)
    if ancla is None:
        tl.append(grp)
    else:
        tl.insert(tl.index(ancla), grp)
    _limpiar_grupos(plan)
    info["sel"] = {"tipo": "grupo", "g": tl.index(grp)}
    info["desc"] = "mover grupo"


def _bajar_efectos_grupo(grp: dict):
    efs = grp.pop("efectos", None)
    if efs:
        for t in grp["tomas"]:
            t["efectos"] = copy.deepcopy(efs) + list(t.get("efectos") or [])


def op_grupo_dividir(plan, op, ctx, info):
    """Parte el grupo g antes de la toma plana k (k > 0): lo que sigue pasa a un grupo nuevo."""
    g, k = op["g"], op["k"]
    grp = _grupo(plan, g)
    if k <= 0 or k >= len(M.tomas_planas(plan, g)):
        raise OpError("Elige una toma intermedia del grupo para partirlo")
    ancla = _ancla(plan, g, k)
    idx = next(i for i, x in enumerate(grp["tomas"]) if x is ancla)
    ids = {x.get("id") for x in plan["timeline"]}
    nuevo = {"id": _id_unico(ids, grp.get("id", f"g{g}")), "tomas": grp["tomas"][idx:]}
    if grp.get("etiqueta"):
        nuevo["etiqueta"] = grp["etiqueta"] + " (2)"
    if grp.get("efectos"):
        nuevo["efectos"] = copy.deepcopy(grp["efectos"])
    grp["tomas"] = grp["tomas"][:idx]
    plan["timeline"].insert(g + 1, nuevo)
    info["sel"] = {"tipo": "grupo", "g": g + 1}
    info["desc"] = "partir grupo"


def op_grupo_unir(plan, op, ctx, info):
    """Une el grupo g con el anterior (se pierde la transición de entrada de g)."""
    g = op["g"]
    if g <= 0:
        raise OpError("El primer grupo no tiene grupo anterior")
    a, b = _grupo(plan, g - 1), _grupo(plan, g)
    if (a.get("efectos") or b.get("efectos")) and a.get("efectos") != b.get("efectos"):
        _bajar_efectos_grupo(a)
        _bajar_efectos_grupo(b)
    a["tomas"] += b["tomas"]
    plan["timeline"].pop(g)
    info["sel"] = {"tipo": "grupo", "g": g - 1}
    info["desc"] = "unir grupos"


# ====================================================================== efectos de toma / grupo
def _cont_efectos(plan, op) -> dict:
    if op.get("donde") == "grupo":
        return _grupo(plan, op["g"])
    if op.get("toda_serie"):
        ti, _ = M.localizar(plan, op["g"], op["k"])
        return _grupo(plan, op["g"])["tomas"][ti]
    return _toma_mut(plan, op["g"], op["k"])


def op_efecto_agregar(plan, op, ctx, info):
    cont = _cont_efectos(plan, op)
    e = op["efecto"]
    e = copy.deepcopy(_efecto_dict(e) if isinstance(e, str) else e)
    cont.setdefault("efectos", []).append(e)
    info["desc"] = f"efecto {M.nombre_efecto(e)}"


def op_efecto_props(plan, op, ctx, info):
    cont = _cont_efectos(plan, op)
    efs = cont.get("efectos") or []
    j = op["j"]
    if not 0 <= j < len(efs):
        raise OpError("No existe ese efecto")
    e = _efecto_dict(efs[j])
    _set_props(e, op.get("props") or {})
    efs[j] = e
    info["desc"] = f"parámetros de {M.nombre_efecto(e)}"


def op_efecto_borrar(plan, op, ctx, info):
    cont = _cont_efectos(plan, op)
    efs = cont.get("efectos") or []
    j = op["j"]
    if not 0 <= j < len(efs):
        raise OpError("No existe ese efecto")
    efs.pop(j)
    if not efs:
        cont.pop("efectos", None)
    info["desc"] = "quitar efecto"


# ====================================================================== listas con tiempo
def _enlazados(plan, i: int) -> list[int]:
    """Índices de los clips enlazados con el clip i (mismo `enlace`), sin incluirlo."""
    ls = plan.get("clips") or []
    e = ls[i].get("enlace") if 0 <= i < len(ls) and isinstance(ls[i], dict) else None
    if not e:
        return []
    return [j for j, c in enumerate(ls) if j != i and isinstance(c, dict) and c.get("enlace") == e]


def _lista(plan, nombre: str, crear=False) -> list:
    if nombre not in LISTAS:
        raise OpError(f"Lista desconocida: {nombre}")
    d = plan
    ruta = LISTAS[nombre]
    for p in ruta[:-1]:
        if p not in d or d[p] is None:
            if not crear:
                return []
            d[p] = {}
        d = d[p]
    if ruta[-1] not in d or d[ruta[-1]] is None:
        if not crear:
            return []
        d[ruta[-1]] = []
    return d[ruta[-1]]


def _item(plan, nombre, i) -> dict:
    ls = _lista(plan, nombre)
    if not 0 <= i < len(ls):
        raise OpError(f"No existe el {NOMBRES_LISTA.get(nombre, nombre)} {i}")
    if nombre == "efectos" and not isinstance(ls[i], dict):
        ls[i] = _efecto_dict(ls[i])
    if nombre == "musica":
        _tramo_segundos(plan, i)
    return ls[i]


def _tramo_segundos(plan, i):
    """Convierte un tramo definido en compases a segundos (para editarlo libremente)."""
    t = plan["musica"]["tramos"][i]
    if not any(k in t for k in ("compas_desde", "compas_hasta", "en_compas")):
        return
    tv = M.tramos_musica(plan)[i]
    for k in ("compas_desde", "compas_hasta", "en_compas"):
        t.pop(k, None)
    t["desde"], t["hasta"], t["en"] = tv["a"], tv["b"], tv["en"]


def _intervalo(nombre, it, tot) -> tuple[float, float | None]:
    if nombre == "overlays":
        return float(it.get("t_in", 0)), M.t_out(it, tot)
    if nombre == "efectos":
        if "desde" in it or "hasta" in it:
            return float(it.get("desde", 0) or 0), float(it.get("hasta", tot) if it.get("hasta") is not None else tot)
        if "t" in it:
            return float(it["t"]), None
        return 0.0, tot
    if nombre == "sfx":
        return float(it.get("t", 0)), None
    if nombre == "flashes":
        if "t" in it:
            return float(it["t"]), None
        return float(it.get("desde", 0)), float(it.get("hasta", tot))
    if nombre in ("musica", "voz"):
        en = float(it.get("en", 0))
        return en, en + float(it.get("hasta", 0)) - float(it.get("desde", 0))
    if nombre == "clips":
        en = float(it.get("en", 0))
        return en, en + float(it.get("dur", 0))
    if nombre == "marcadores":
        t = float(it.get("t", 0))
        return t, (t + float(it["dur"])) if it.get("dur") else None
    raise OpError(nombre)


def _desplazar(nombre, it, d, tot):
    def mover(k, minimo=0.0):
        if k in it and isinstance(it[k], (int, float)):
            it[k] = r3(max(minimo, float(it[k]) + d))
    if nombre == "overlays":
        a, b = _intervalo(nombre, it, tot)
        d = max(d, -a)
        it["t_in"], it["t_out"] = r3(a + d), r3(b + d)
    elif nombre == "efectos":
        if not any(k in it for k in ("desde", "hasta", "t")):
            it["desde"], it["hasta"] = 0.0, tot
        mover("desde"), mover("hasta"), mover("t")
    elif nombre in ("sfx",):
        mover("t")
    elif nombre == "flashes":
        mover("t"), mover("desde"), mover("hasta")
    elif nombre in ("musica", "voz", "clips"):
        mover("en")
    elif nombre == "marcadores":
        mover("t")


def _mover_kf(it: dict, d: float):
    """Corre los keyframes locales de un clip `d` segundos (al recortar su inicio) y quita los que quedan antes."""
    for k in ("volumen_kf", "opacidad_kf"):
        if it.get(k):
            nuevos = [{**q, "t": r3(float(q["t"]) + d)} for q in it[k] if float(q["t"]) + d >= -1e-6]
            if nuevos:
                it[k] = nuevos
            else:
                it.pop(k)


def _poner_borde(nombre, it, lado, t, tot):
    a, b = _intervalo(nombre, it, tot)
    t = r3(max(0.0, t))
    if b is None:
        raise OpError("Este elemento no tiene duración que recortar")
    if lado == "inicio":
        t = min(t, b - DUR_MIN)
    else:
        t = max(t, a + DUR_MIN)
    if nombre == "overlays":
        it["t_in" if lado == "inicio" else "t_out"] = t
    elif nombre in ("efectos", "flashes"):
        if nombre == "efectos" and not any(k in it for k in ("desde", "hasta")):
            it["desde"], it["hasta"] = r3(a), r3(b)
            it.pop("t", None)
        it["desde" if lado == "inicio" else "hasta"] = t
    elif nombre == "clips":
        vel = float(it.get("velocidad", 1.0) or 1.0)
        con_fuente = (it.get("tipo") or "video") not in ("imagen", "ajuste")
        if lado == "inicio":
            ini = float(it.get("inicio", 0) or 0) + (t - a) * vel
            if ini < 0 and con_fuente:
                t, ini = a - float(it.get("inicio", 0) or 0) / vel, 0.0
            if con_fuente:
                it["inicio"] = r3(max(0.0, ini))
            it["en"], it["dur"] = r3(t), r3(b - t)
            _mover_kf(it, -(t - a))
        else:
            it["dur"] = r3(t - a)
    elif nombre == "marcadores":
        if lado == "fin":
            it["dur"] = r3(t - a)
        else:
            it["t"] = t
    elif nombre in ("musica", "voz"):
        if lado == "inicio":
            nd = float(it.get("desde", 0)) + (t - a)
            if nd < 0:
                t, nd = a - float(it.get("desde", 0)), 0.0
            it["desde"], it["en"] = r3(nd), r3(t)
        else:
            it["hasta"] = r3(float(it.get("desde", 0)) + (t - a))


def op_lista_props(plan, op, ctx, info):
    it = _item(plan, op["lista"], op["i"])
    _set_props(it, op.get("props") or {})
    info["sel"] = {"tipo": op["lista"], "i": op["i"]}
    info["desc"] = f"propiedades de {NOMBRES_LISTA.get(op['lista'])}"


def op_lista_nuevo(plan, op, ctx, info):
    ls = _lista(plan, op["lista"], crear=True)
    it = copy.deepcopy(op["item"])
    if op["lista"] == "efectos" and isinstance(it, str):
        it = _efecto_dict(it)
    if op["lista"] == "overlays" and "id" not in it and ("texto" in it or "escena" in it):
        base = "texto" if "texto" in it else "escena"
        ids = {o.get("id") for o in ls}
        it["id"] = base if base not in ids else _id_unico(ids, base)
    if op["lista"] == "clips" and isinstance(it, dict) and "id" not in it:
        it["id"] = _id_unico({o.get("id") for o in ls if isinstance(o, dict)}, it.get("tipo") or "clip")
    pos = op.get("pos")
    if pos is None:
        ls.append(it)
        i = len(ls) - 1
    else:
        ls.insert(pos, it)
        i = pos
    info["sel"] = {"tipo": op["lista"], "i": i}
    info["desc"] = f"nuevo {NOMBRES_LISTA.get(op['lista'])}"


def op_lista_borrar(plan, op, ctx, info):
    ls = _lista(plan, op["lista"])
    if not 0 <= op["i"] < len(ls):
        raise OpError("No existe ese elemento")
    if op["lista"] == "clips" and not op.get("solo"):      # los clips enlazados (video + audio) se borran juntos
        for j in sorted(_enlazados(plan, op["i"]) + [op["i"]], reverse=True):
            ls.pop(j)
        info["sel"] = None
        info["desc"] = "borrar clip"
        return
    ls.pop(op["i"])
    info["sel"] = None
    info["desc"] = f"borrar {NOMBRES_LISTA.get(op['lista'])}"


def op_lista_duplicar(plan, op, ctx, info):
    ls = _lista(plan, op["lista"])
    it = copy.deepcopy(_item(plan, op["lista"], op["i"]))
    if "id" in it:
        it["id"] = _id_unico({o.get("id") for o in ls if isinstance(o, dict)}, str(it["id"]))
    if op.get("delta"):
        _desplazar(op["lista"], it, float(op["delta"]), M.total(plan))
    ls.insert(op["i"] + 1, it)
    info["sel"] = {"tipo": op["lista"], "i": op["i"] + 1}
    info["desc"] = f"duplicar {NOMBRES_LISTA.get(op['lista'])}"


def op_lista_mover(plan, op, ctx, info):
    it = _item(plan, op["lista"], op["i"])
    tot = M.total(plan)
    a0, _ = _intervalo(op["lista"], it, tot)
    if "a" in op:     # poner el inicio en un segundo absoluto
        a, _ = _intervalo(op["lista"], it, tot)
        _desplazar(op["lista"], it, float(op["a"]) - a, tot)
    else:
        _desplazar(op["lista"], it, float(op["delta"]), tot)
    if op["lista"] == "clips":
        if op.get("pista") is not None:
            it["pista"] = max(1, int(op["pista"]))
        if not op.get("solo"):
            d = _intervalo("clips", it, tot)[0] - a0
            for j in _enlazados(plan, op["i"]):
                _desplazar("clips", plan["clips"][j], d, tot)
    info["sel"] = {"tipo": op["lista"], "i": op["i"]}
    info["desc"] = f"mover {NOMBRES_LISTA.get(op['lista'])}"


def op_lista_recortar(plan, op, ctx, info):
    it = _item(plan, op["lista"], op["i"])
    tot = M.total(plan)
    antes = _intervalo(op["lista"], it, tot)
    _poner_borde(op["lista"], it, op["lado"], float(op["t"]), tot)
    if op["lista"] == "clips" and not op.get("solo"):     # recorte enlazado: mismo borde en los socios
        lado = 0 if op["lado"] == "inicio" else 1
        for j in _enlazados(plan, op["i"]):
            o = plan["clips"][j]
            if abs(_intervalo("clips", o, tot)[lado] - antes[lado]) < 1e-3:
                _poner_borde("clips", o, op["lado"], float(op["t"]), tot)
    info["sel"] = {"tipo": op["lista"], "i": op["i"]}
    info["desc"] = f"recortar {NOMBRES_LISTA.get(op['lista'])}"


def op_lista_dividir(plan, op, ctx, info):
    nombre, i, t = op["lista"], op["i"], float(op["t"])
    it = _item(plan, nombre, i)
    tot = M.total(plan)
    a, b = _intervalo(nombre, it, tot)
    if b is None or not (a + DUR_MIN <= t <= b - DUR_MIN):
        raise OpError("El playhead no está dentro del elemento")
    ls = _lista(plan, nombre)
    it2 = copy.deepcopy(it)
    if "id" in it2:
        it2["id"] = _id_unico({o.get("id") for o in ls if isinstance(o, dict)}, str(it2["id"]))
    _poner_borde(nombre, it, "fin", t, tot)
    _poner_borde(nombre, it2, "inicio", t, tot)
    it2.pop("crossfade", None)
    if nombre == "clips":
        it2["id"] = _id_unico({o.get("id") for o in ls if isinstance(o, dict)}, str(it.get("id") or "clip"))
    if nombre == "clips" and it.get("enlace") and not op.get("solo"):   # se dividen también los enlazados
        socios = [ls[j] for j in _enlazados(plan, i)]
        nuevo_enlace = _id_unico({o.get("enlace") for o in ls if isinstance(o, dict)}, str(it["enlace"]))
        it2["enlace"] = nuevo_enlace
        for o in socios:
            a2, b2 = _intervalo("clips", o, tot)
            if a2 + DUR_MIN <= t <= b2 - DUR_MIN:
                o2 = copy.deepcopy(o)
                o2["id"] = _id_unico({x.get("id") for x in ls if isinstance(x, dict)}, str(o.get("id") or "clip"))
                _poner_borde("clips", o, "fin", t, tot)
                _poner_borde("clips", o2, "inicio", t, tot)
                o2["enlace"] = nuevo_enlace
                ls.insert(next(k for k, x in enumerate(ls) if x is o) + 1, o2)
        i = next(k for k, x in enumerate(ls) if x is it)
    ls.insert(i + 1, it2)
    info["sel"] = {"tipo": nombre, "i": i + 1}
    info["desc"] = f"dividir {NOMBRES_LISTA.get(nombre)}"


def op_lista_orden(plan, op, ctx, info):
    ls = _lista(plan, op["lista"])
    i, a = op["i"], max(0, min(op["a"], len(ls) - 1))
    it = ls.pop(i)
    ls.insert(a, it)
    info["sel"] = {"tipo": op["lista"], "i": a}
    info["desc"] = "orden de capas"


def op_lista_pegar(plan, op, ctx, info):
    """Pega elementos copiados: {lista, items: [...], dt} (dt = desplazamiento en s a sumar a sus tiempos)."""
    ls = _lista(plan, op["lista"], crear=True)
    tot = M.total(plan)
    ids = {o.get("id") for o in ls if isinstance(o, dict)}
    nuevos = []
    for it in op.get("items") or []:
        it = copy.deepcopy(it)
        if op["lista"] == "efectos" and isinstance(it, str):
            it = _efecto_dict(it)
        if isinstance(it, dict) and "id" in it:
            it["id"] = _id_unico(ids, str(it["id"]).replace("auto_", "") or "texto")
            ids.add(it["id"])
        if op.get("dt"):
            _desplazar(op["lista"], it, float(op["dt"]), tot)
        ls.append(it)
        nuevos.append(len(ls) - 1)
    info["sel"] = {"tipo": op["lista"], "i": nuevos[-1]} if nuevos else None
    info["nuevos"] = {"lista": op["lista"], "i": nuevos}
    info["desc"] = f"pegar {len(nuevos)} elemento(s)"


# ====================================================================== ripple
RIPPLE_LISTAS = ("overlays", "efectos", "sfx", "flashes", "clips")   # clips: pistas sincronizadas con V1


def _pivote_ripple(plan, op) -> float | None:
    """Segundo (en el plan ANTES del cambio) a partir del cual se recorren los elementos."""
    nombre = op.get("op")
    mapa = M.mapa_tiempo(plan)
    if nombre in ("toma_recortar", "toma_props", "toma_velocidad", "toma_borrar", "toma_duplicar"):
        x = next((m for m in mapa if m["g"] == op.get("g") and m["k"] == op.get("k")), None)
        return x["t1"] if x else None
    if nombre == "toma_insertar":
        x = next((m for m in mapa if m["g"] == op.get("g") and m["k"] == op.get("k")), None)
        return x["t0"] if x else M.total(plan)
    return None


def _ripple(nuevo, pivote: float, delta: float) -> int:
    """Recorre textos, efectos globales, SFX y flashes que empiezan en o después de `pivote`."""
    if abs(delta) < 1e-6:
        return 0
    tot = M.total(nuevo)
    n = 0
    for nombre in RIPPLE_LISTAS:
        for it in _lista(nuevo, nombre):
            if not isinstance(it, dict):
                continue
            if nombre == "efectos" and not any(k in it for k in ("desde", "hasta", "t")):
                continue
            a, _ = _intervalo(nombre, it, tot + max(0.0, -delta))
            if a >= pivote - 1e-6:
                if nombre == "overlays" and it.get("t_out") == "fin":
                    it["t_in"] = r3(max(0.0, float(it.get("t_in", 0)) + delta))
                else:
                    _desplazar(nombre, it, delta, tot)
                n += 1
    return n


# ====================================================================== secciones
def op_seccion_props(plan, op, ctx, info):
    """Propiedades de una sección de la raíz: musica, voz, proyecto, mezcla, estilos.<nombre>, colores..."""
    ruta = op["seccion"].split(".")
    if ruta[0] not in ("musica", "voz", "proyecto", "mezcla", "estilos", "colores", "tipografias", "fuentes",
                       "ritmo"):
        raise OpError(f"Sección no editable: {op['seccion']}")
    if ruta[0] == "estilos" and len(ruta) == 2 and ruta[1] not in (plan.get("estilos") or {}):
        # editar un estilo predefinido del motor: se copia completo al plan (el del plan lo reemplaza)
        plan.setdefault("estilos", {})[ruta[1]] = copy.deepcopy(_estilos_base().get(ruta[1], {}))
    d = plan
    for p in ruta:
        if not isinstance(d.get(p), dict):
            d[p] = {}
        d = d[p]
    _set_props(d, op.get("props") or {})
    if op["seccion"] == "voz" and op.get("quitar"):
        plan.pop("voz", None)
    info["desc"] = f"propiedades de {op['seccion']}"


def op_estilo_propio(plan, op, ctx, info):
    """Crea (o actualiza) un estilo propio para el overlay i copiando el actual y aplicando `props`."""
    ov = _item(plan, "overlays", op["i"])
    estilos = plan.setdefault("estilos", {})
    base = ov.get("estilo")
    nombre = op.get("nombre") or f"propio_{ov.get('id') or op['i']}"
    if base != nombre:
        nuevo = copy.deepcopy(estilos.get(base, _estilos_base().get(base, {}))) if base else {}
        for k in ("tamano", "color", "tipografia"):
            if k in ov:
                nuevo[k] = ov.pop(k)
        estilos[nombre] = nuevo
        ov["estilo"] = nombre
    _set_props(estilos[nombre], op.get("props") or {})
    info["sel"] = {"tipo": "overlays", "i": op["i"]}
    info["desc"] = f"estilo {nombre}"


# ====================================================================== despacho
OPS = {k[3:]: v for k, v in globals().items() if k.startswith("op_") and callable(v)}
from . import pistas as _pistas  # noqa: E402  (pistas libres, herramientas pro y secuencias)
OPS.update(_pistas.OPS)
from . import rapida as _rapida, director as _director  # noqa: E402  (edición rápida e IA en el editor, 5-oct)
OPS.update(_rapida.OPS)
OPS.update(_director.OPS)
TOCA_TIMELINE = {"toma_props", "toma_velocidad", "toma_recortar", "toma_dividir", "toma_duplicar", "toma_borrar",
                 "toma_mover", "toma_insertar", "grupo_props", "grupo_mover", "grupo_dividir", "grupo_unir",
                 "seccion_props"}


def aplicar(plan: dict, op: dict, ctx: dict | None = None) -> tuple[dict, dict]:
    """Aplica `op` a una copia de `plan`. Devuelve (plan_nuevo, info{desc, avisos, sel}). Lanza OpError."""
    nombre = op.get("op")
    if nombre == "lote":
        nuevo, info = copy.deepcopy(plan), {"avisos": [], "sel": None, "desc": op.get("desc", "varios cambios")}
        for sub in op.get("ops") or []:
            nuevo, i2 = aplicar(nuevo, sub, ctx)
            info["avisos"] += i2["avisos"]
            info["sel"] = i2.get("sel", info["sel"])
        return nuevo, info
    fn = OPS.get(nombre)
    if not fn:
        raise OpError(f"Operación desconocida: {nombre}")
    nuevo = copy.deepcopy(plan)
    info = {"avisos": [], "sel": op.get("sel"), "desc": nombre}
    antes = M.total(plan)
    pivote = _pivote_ripple(plan, op) if op.get("ripple") else None
    try:
        fn(nuevo, op, ctx or {}, info)
    except (KeyError, IndexError, TypeError) as e:
        raise OpError(f"Operación '{nombre}' inválida: {e}")
    if not nuevo.get("timeline"):
        raise OpError("El video debe tener al menos una toma")
    tot = M.total(nuevo)
    if pivote is not None:
        n = _ripple(nuevo, pivote, tot - antes)
        if n:
            info["avisos"].append(f"ripple: {n} elemento(s) recorridos {tot - antes:+.2f} s")
    pr = nuevo.setdefault("proyecto", {})
    if "duracion" in pr and abs(float(pr["duracion"]) - tot) > 1e-3:
        info["avisos"].append(f"duración total: {pr['duracion']} → {tot} s")
        pr["duracion"] = tot if tot != int(tot) else int(tot)
    elif abs(antes - tot) > 1e-3:
        info["avisos"].append(f"duración total: {antes} → {tot} s")
    fuera = [o for o in nuevo.get("overlays") or []
             if isinstance(o.get("t_in"), (int, float)) and o["t_in"] >= tot - 1e-6]
    if fuera and abs(antes - tot) > 1e-3:
        info["avisos"].append(f"{len(fuera)} texto(s) quedan después del final del video")
    return nuevo, info
