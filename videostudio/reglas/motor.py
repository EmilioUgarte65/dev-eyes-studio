# -*- coding: utf-8 -*-
"""Coincidencias de una regla (analysis.eventos) -> tiempos de SALIDA (mapeo de tomas) -> cosas en el plan.

Todo lo que agrega una regla al plan lleva "_regla": "<regla>:<coincidencia>" (las claves con "_" las acepta el
schema), así re-aplicar = quitar lo de las reglas y volver a ponerlo con la edición actual. Cortar y acelerar
parten las tomas (marcadas "_regla_corte"); como el tramo cortado ya no está en la edición, re-aplicar no corta
dos veces.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re

from .modelo import ahora

MOTOR_SFX = ("boom", "golpe", "hit", "riser", "whoosh")
EFECTOS_GOLPE = ("bounce", "crash_zoom", "shake_impacto", "snap_zoom", "flash", "glitch", "zoom_radial", "rgb_split",
                 "chispas", "confeti", "estrellas", "impact_frame", "strobe", "stutter", "bloom", "invertir",
                 "pixelar", "onda_expansiva", "humo", "marco_manga", "rafagas_luz")
SECCIONES = ("overlays", "sfx", "efectos", "flashes", "marcadores", "_musica_volumen")


# ----------------------------------------------------------------------------- coincidencias (s de la fuente)
def _cid(rid: str, e: dict) -> str:
    return "c" + hashlib.sha1(f"{rid}|{e.get('medio')}|{round(float(e['t0']), 1)}|{e.get('tipo')}".encode()).hexdigest()[:8]


def eventos_regla(analisis: dict, regla: dict) -> list[dict]:
    from videostudio.analysis.eventos import buscar, eventos
    d = dict(regla["disparador"])
    d["min_sep"] = regla.get("min_sep", 1.5)
    if d.get("patron"):                         # p. ej. cifras: "^\\d+([.,]\\d+)?%?$"
        try:
            rx = re.compile(d["patron"], re.I)
        except re.error as e:
            raise ValueError(f"patrón inválido: {e}")
        hits = [e for e in eventos(analisis, (d.get("tipo") if d.get("tipo") != "frase" else "palabra",), d.get("medio"))
                if rx.search(str(e["valor"]).strip(".,;:¡!¿? "))]
        out, ult = [], {}
        for h in hits:
            if h["t0"] - ult.get(h["medio"], -1e9) >= d["min_sep"]:
                out.append(h)
                ult[h["medio"]] = h["t0"]
        hits = out
    else:
        hits = buscar(analisis, d)
    cmin = float(d.get("conf_min") or 0)
    return [h for h in hits if float(h.get("conf", 1)) >= cmin]


def etapas_faltantes(analisis: dict, regla: dict) -> list[str]:
    """Etapas de contenido que la regla necesita y no están en ningún video (hay que correr preparar())."""
    from videostudio.analysis.eventos import etapas_para
    req = etapas_para(regla["disparador"]["tipo"])
    if not req or regla["disparador"]["tipo"] in ("beat", "downbeat", "corte"):
        return []
    vids = [m for m in analisis.get("medios", []) if m.get("tipo") == "video"]
    falt = []
    for e in req:
        if vids and not any(e in ((m.get("contenido") or {}).get("etapas") or {}) for m in vids):
            falt.append(e)
    return falt


# ----------------------------------------------------------------------------- fuente -> salida
def _coloc_motor(plan: dict, carpeta: str) -> list[dict] | None:
    """Colocaciones exactas del motor (engine.cargar_plan + voz.mapeo.colocaciones) o None si no se puede."""
    import tempfile
    try:
        from videostudio.engine.plan import cargar_plan
        from videostudio.voz.mapeo import colocaciones
        fd, ruta = tempfile.mkstemp(prefix=".reglas_", suffix=".plan.json", dir=carpeta)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(plan, fh, ensure_ascii=False)
        try:
            pl, _av = cargar_plan(ruta)
            return colocaciones(pl)
        finally:
            os.remove(ruta)
    except Exception:
        return None


def _coloc_simple(plan: dict, carpeta: str) -> list[dict]:
    """Respaldo sin el motor: grupos uno tras otro, tomas con dur (o beats) e inicio/velocidad."""
    fu = plan.get("fuentes") or {}
    bpm = float((plan.get("musica") or {}).get("bpm") or 120)
    out, t = [], 0.0
    for g in plan.get("timeline") or []:
        tomas = []
        for tm in g.get("tomas") or []:
            tomas += [{**{k: v for k, v in tm.items() if k != "serie"}, **s} for s in tm["serie"]] if "serie" in tm else [tm]
        for tm in tomas:
            d = float(tm.get("dur") or (float(tm.get("beats") or 0) * 60 / bpm) or 0)
            src = fu.get(tm.get("fuente"))
            src = src.get("ruta") if isinstance(src, dict) else src
            if src and not os.path.isabs(src):
                src = os.path.join(carpeta, src)
            out.append({"src": os.path.normcase(os.path.abspath(src)) if src and not tm.get("negro") else None,
                        "ss": float(tm.get("inicio") or 0), "vel": float(tm.get("velocidad") or 1), "t": t, "d": d,
                        "negro": bool(tm.get("negro")), "congelar": bool(tm.get("congelar")), "rampa": False})
            t += d
    return out


def colocaciones(plan: dict, carpeta: str) -> list[dict]:
    return _coloc_motor(plan, carpeta) or _coloc_simple(plan, carpeta)


def a_salida(col: list[dict], ruta: str, t0: float, t1: float) -> list[list[float]]:
    from videostudio.voz.mapeo import fuente_a_salida
    t1 = max(t1, t0 + 0.05)
    return fuente_a_salida(col, ruta, [[t0, t1]])


def _musica_a_salida(plan: dict, t: float, medio: str | None = None) -> list[float]:
    """Segundo `t` de la pista `medio` -> segundos de salida, con la reedición de musica.tramos (en segundos o en
    compases: compás c de la pista = primer_beat + c*L; en_compas e = e*L de salida; L = beats_por_compas*60/bpm)."""
    mu = plan.get("musica") or {}
    if medio and mu.get("fuente") and mu.get("fuente") != medio and not any(
            x.get("fuente") == medio for x in mu.get("tramos") or []):
        return []
    tr = mu.get("tramos") or []
    if not tr:
        return [t]
    L = float(mu.get("beats_por_compas") or 4) * 60.0 / float(mu.get("bpm") or 120)
    pb = float(mu.get("primer_beat") or 0)
    out = []
    for x in tr:
        if medio and x.get("fuente", mu.get("fuente")) not in (None, medio):
            continue
        a = x["desde"] if x.get("desde") is not None else (pb + float(x["compas_desde"]) * L if x.get("compas_desde") is not None else None)
        b = x["hasta"] if x.get("hasta") is not None else (pb + float(x["compas_hasta"]) * L if x.get("compas_hasta") is not None else None)
        en = x["en"] if x.get("en") is not None else (float(x["en_compas"]) * L if x.get("en_compas") is not None else 0.0)
        if a is not None and b is not None and float(a) <= t < float(b):
            out.append(round(float(en) + (t - float(a)), 3))
    return out


def duracion_plan(plan: dict, col: list[dict]) -> float:
    return max([c["t"] + c["d"] for c in col] or [float((plan.get("proyecto") or {}).get("duracion") or 0)])


def calcular(regla: dict, analisis: dict, plan: dict | None, carpeta: str) -> list[dict]:
    """Coincidencias con sus tiempos de salida; conserva el estado (aprobada/descartada) de las ya vistas."""
    previas = {c["id"]: c for c in regla.get("coincidencias") or []}
    rutas = {m.get("id"): m.get("ruta") for m in analisis.get("medios", [])}
    tipos = {m.get("id"): m.get("tipo") for m in analisis.get("medios", [])}
    col = colocaciones(plan, carpeta) if plan else []
    total = duracion_plan(plan, col) if plan else 0
    out = []
    for e in eventos_regla(analisis, regla):
        cid = _cid(regla["id"], e)
        prev = previas.get(cid) or {}
        if tipos.get(e["medio"]) == "audio" and plan:      # beats de la música: posición en la pista
            sal = [[round(max(0.0, x), 3), round(max(0.0, x) + max(0.05, e["t1"] - e["t0"]), 3)]
                   for x in _musica_a_salida(plan, e["t0"], e["medio"]) if -0.1 <= x <= total]
        elif plan and rutas.get(e["medio"]):
            sal = a_salida(col, rutas[e["medio"]], e["t0"], e["t1"])
        else:
            sal = []
        c = {"id": cid, "medio": e["medio"], "tipo": e["tipo"], "t0": e["t0"], "t1": e["t1"],
             "valor": str(e.get("valor"))[:120], "conf": e.get("conf", 1),
             "estado": prev.get("estado") or ("pendiente" if regla.get("revisar") else "aprobada"),
             "salida": sal, "en_edicion": bool(sal)}
        for k in ("x", "y", "plano"):
            if k in e:
                c[k] = e[k]
        if prev.get("ajuste"):
            c["ajuste"] = prev["ajuste"]          # desfase/duración propios de esa coincidencia
        out.append(c)
    if regla.get("max"):
        out = out[: regla["max"]]
    return out


# ----------------------------------------------------------------------------- aplicar al plan
def quitar_de_reglas(plan: dict, rid: str | None = None) -> int:
    n = 0
    for sec in SECCIONES:
        lst = plan.get(sec)
        if not isinstance(lst, list):
            continue
        quedan = [x for x in lst if not (isinstance(x, dict) and x.get("_regla")
                                         and (rid is None or str(x["_regla"]).split(":")[0] == rid))]
        n += len(lst) - len(quedan)
        plan[sec] = quedan
    return n


def _sfx(a: dict, carpeta: str) -> tuple[dict | None, str]:
    son = str(a.get("sonido") or "").strip()
    if a.get("archivo") or (son and os.path.splitext(son)[1].lower() in (".wav", ".mp3", ".ogg", ".m4a")):
        ruta = a.get("archivo") or son
        ruta = ruta if os.path.isabs(ruta) else os.path.join(carpeta, ruta)
        return ({"archivo": ruta}, "") if os.path.isfile(ruta) else (None, f"no encontré el audio «{ruta}»")
    s = son.lower()
    if s in MOTOR_SFX:
        return {"tipo": s}, ""
    try:
        from videostudio.animacion.sonidos import nombre_sfx, wav_sfx
        n = nombre_sfx(s)
        if n:
            ruta, _d = wav_sfx(n, os.path.join(carpeta, "sonidos"))
            return {"archivo": ruta}, ""
    except Exception as e:  # noqa: BLE001
        return None, f"no pude sintetizar «{s}»: {e}"
    return None, f"no tengo el sonido «{son}»: súbelo como archivo de audio y dime su nombre"


def _texto(a: dict, c: dict) -> str:
    t = str(a.get("texto") or "{valor}")
    return t.replace("{valor}", str(c.get("valor") or "")).strip()[:120]


def items_de(a: dict, c: dict, t: float, dur: float, carpeta: str, etq: str) -> tuple[list[tuple[str, dict]], str]:
    """[(sección, item)] para una acción en el tiempo de salida t (o ([], motivo) si no se puede)."""
    tipo = a["tipo"]
    if tipo == "sfx":
        it, nota = _sfx(a, carpeta)
        if not it:
            return [], nota
        it.update(t=round(t, 3), _regla=etq)
        if "volumen" in a:
            it["volumen"] = a["volumen"]
        return [("sfx", it)], ""
    if tipo in ("efecto", "camara"):
        nombre = a.get("efecto") or a.get("preset") or ("zoom_punto" if tipo == "camara" and "x" in c else
                                                      "crash_zoom" if tipo == "camara" else None)
        if not nombre:
            return [], "falta el nombre del efecto"
        params = dict(a.get("params") or {})
        if nombre == "zoom_punto" and "x" in c:
            params.setdefault("x", c["x"])
            params.setdefault("y", c.get("y", 0.5))
            params.setdefault("zoom", 1.6)
        it = ({"preset": nombre} if a.get("preset") else {"efecto": nombre}) | params
        it.update(desde=round(t, 3), hasta=round(t + dur, 3), _regla=etq)
        return [("efectos", it)], ""
    if tipo == "flash":
        return [("flashes", {"t": round(t, 3), "intensidad": float(a.get("intensidad", 0.6)),
                             "dur": float(a.get("dur", 0.13)), "_regla": etq})], ""
    if tipo == "texto":
        it = {"texto": _texto(a, c), "t_in": round(t, 3), "t_out": round(t + dur, 3), "pos": a.get("pos", "centro"),
              "_regla": etq}
        for k in ("estilo", "anim", "tamano", "color", "tipografia", "dy", "resaltar"):
            if k in a:
                it[k] = a[k]
        return [("overlays", it)], ""
    if tipo == "sticker":
        img = a.get("imagen") or a.get("sticker") or a.get("emoji")
        if not img:
            return [], "falta qué imagen o emoji poner"
        es_emoji = bool(a.get("emoji")) or (len(str(img)) <= 4 and not str(img).isascii())
        it = ({"texto": str(img)} if es_emoji else {"imagen": img}) | {
            "t_in": round(t, 3), "t_out": round(t + dur, 3), "pos": a.get("pos", "arriba_der" if not es_emoji else "centro"),
            "_regla": etq}
        for k in ("anim", "ancho", "escala", "tamano", "dy", "dx"):
            if k in a:
                it[k] = a[k]
        return [("overlays", it)], ""
    if tipo == "escena":
        if not isinstance(a.get("guion"), dict):
            return [], "falta el guion de la escena"
        return [("overlays", {"guion": copy.deepcopy(a["guion"]), "t_in": round(t, 3), "t_out": round(t + dur, 3),
                              "pista": a.get("pista", 2), "_regla": etq})], ""
    if tipo == "marcador":
        return [("marcadores", {"t": round(t, 3), "nombre": a.get("nombre") or c.get("valor") or "regla",
                                "_regla": etq})], ""
    if tipo == "musica":
        # subir o bajar la música por tramos: el motor (engine/audio.py) lo aplica con rampas sobre la pista de música
        db = a.get("db")
        if db is None:
            v = str(a.get("cambio") or a.get("modo") or "bajar").lower()
            db = 6.0 if v.startswith("sub") else (-60.0 if v.startswith(("silen", "quit", "mute")) else -10.0)
        return [("_musica_volumen", {"desde": round(t, 3), "hasta": round(t + dur, 3), "db": float(db),
                                     "rampa": float(a.get("rampa", 0.3)), "_regla": etq})], ""
    return [], ""


def cortar_tramos(plan: dict, col: list[dict], rangos: list[tuple[str, float, float, str, float]]) -> int:
    """Quita (factor 0) o acelera (factor > 1) los rangos de FUENTE [(ruta, a, b, etq, factor)] partiendo las tomas
    del plan crudo que los muestran a velocidad 1. Devuelve cuántas tomas se partieron."""
    fu = plan.get("fuentes") or {}

    def ruta_de(alias):
        v = fu.get(alias)
        v = v.get("ruta") if isinstance(v, dict) else v
        return os.path.normcase(os.path.abspath(v)) if isinstance(v, str) else None
    n = 0
    for g in plan.get("timeline") or []:
        nuevas = []
        for tm in g.get("tomas") or []:
            if "serie" in tm or tm.get("negro") or float(tm.get("velocidad") or 1) != 1 or not tm.get("dur"):
                nuevas.append(tm)
                continue
            src, a0, d = ruta_de(tm.get("fuente")), float(tm.get("inicio") or 0), float(tm["dur"])
            cortes = sorted((max(a, a0), min(b, a0 + d), etq, f) for r, a, b, etq, f in rangos
                            if os.path.normcase(os.path.abspath(r)) == src and min(b, a0 + d) - max(a, a0) > 0.05)
            if not cortes:
                nuevas.append(tm)
                continue
            n += 1
            pos = a0
            for a, b, etq, f in cortes:
                if a - pos > 0.05:
                    nuevas.append({**tm, "inicio": round(pos, 3), "dur": round(a - pos, 3), "_regla_corte": etq})
                if f and f > 1:
                    nuevas.append({**tm, "inicio": round(a, 3), "dur": round((b - a) / f, 3), "velocidad": f,
                                   "_regla_corte": etq})
                pos = max(pos, b)
            if a0 + d - pos > 0.05:
                nuevas.append({**tm, "inicio": round(pos, 3), "dur": round(a0 + d - pos, 3), "_regla_corte": "fin"})
        if nuevas or g.get("tomas"):
            g["tomas"] = nuevas
    return n


def aplicar(plan: dict, reglas: list[dict], analisis: dict, carpeta: str) -> tuple[dict, dict]:
    """Quita lo puesto antes por reglas y aplica las coincidencias APROBADAS de las reglas activas: primero los cortes
    y aceleraciones (cambian la línea de tiempo) y después, con el mapeo ya cortado, sonidos, efectos, textos...
    Devuelve (plan_nuevo, resumen {reglas: {rid: {puestas, omitidas, notas}}, cortes})."""
    plan = copy.deepcopy(plan)
    quitar_de_reglas(plan)
    rutas = {m.get("id"): m.get("ruta") for m in analisis.get("medios", [])}
    tipos = {m.get("id"): m.get("tipo") for m in analisis.get("medios", [])}
    res = {"reglas": {}, "cortes": 0, "aplicado": ahora()}
    activas = [r for r in reglas if r.get("activa", True)]
    for r in reglas:
        res["reglas"][r["id"]] = {"puestas": 0, "omitidas": 0, "notas": []}
    aprobadas = [(r, c) for r in activas for c in r.get("coincidencias") or [] if c.get("estado") == "aprobada"]
    rangos = [(rutas[c["medio"]], float(c["t0"]), float(c["t1"]), f"{r['id']}:{c['id']}",
               a.get("factor") if a["tipo"] == "acelerar" else 0)
              for r, c in aprobadas for a in r["acciones"] if a["tipo"] in ("cortar", "acelerar") and rutas.get(c["medio"])]
    if rangos:
        res["cortes"] = cortar_tramos(plan, None, rangos)
    col = colocaciones(plan, carpeta)
    total = duracion_plan(plan, col)
    for r, c in aprobadas:
        info = res["reglas"][r["id"]]
        acc = [a for a in r["acciones"] if a["tipo"] not in ("cortar", "acelerar")]
        if not acc:
            continue
        if tipos.get(c["medio"]) == "audio":
            sal = [[max(0.0, x), max(0.0, x)] for x in _musica_a_salida(plan, float(c["t0"]), c["medio"]) if -0.1 <= x <= total]
        else:
            sal = a_salida(col, rutas.get(c["medio"]) or "", float(c["t0"]), float(c["t1"])) if rutas.get(c["medio"]) else []
        if not sal:
            info["omitidas"] += 1
            continue
        aj = c.get("ajuste") or {}
        desf = float(aj.get("desfase", r.get("desfase", 0)))
        dur = float(aj.get("duracion", r.get("duracion", 1)))
        etq = f"{r['id']}:{c['id']}"
        for a in acc:
            for s0, _s1 in sal[:3]:
                items, nota = items_de(a, c, max(0.0, s0 + desf), dur, carpeta, etq)
                if nota and nota not in info["notas"]:
                    info["notas"].append(nota)
                for sec, it in items:
                    plan.setdefault(sec, []).append(it)
                    info["puestas"] += 1
    for sec in ("sfx", "flashes", "marcadores"):
        if isinstance(plan.get(sec), list):
            plan[sec].sort(key=lambda x: x.get("t", 0) if isinstance(x, dict) else 0)
    return plan, res
