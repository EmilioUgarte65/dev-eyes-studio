# -*- coding: utf-8 -*-
"""Métricas (L, docs/perfiles.md §5): tiempo de edición ahorrado y tokens por proyecto y por perfil.

Tiempo ahorrado (ESTIMACIÓN, se muestra como tal):
    manual_min = 15 (preparar) + 40 × min de video + 0.75 × cortes + 1 × textos/efectos     (tope 16 h)
    real_min   = tiempo activo con el proyecto abierto (latidos de la interfaz) + espera de la IA (tareas)
    ahorrado   = max(0, manual − real)
Tokens: los del historial de versiones del proyecto (plan, ajustes, correcciones) + los turnos del chat
(log claude_uso.jsonl con etiqueta chat|<proyecto>), con la misma lectura que Ajustes › Uso.
"""
from __future__ import annotations

import os

from . import uso


def _plan_cifras(plan: dict | None) -> dict:
    if not plan:
        return {"dur": 0.0, "cortes": 0, "elementos": 0}
    dur = float((plan.get("proyecto") or {}).get("duracion") or 0)
    cortes = 0
    for g in plan.get("timeline") or []:
        for t in g.get("tomas") or []:
            cortes += len(t.get("serie") or [1])
    elem = len(plan.get("overlays") or []) + len(plan.get("efectos") or []) + len(plan.get("sfx") or [])
    return {"dur": dur, "cortes": cortes, "elementos": elem}


def estimar(plan: dict | None, tiempo_activo_s: float, espera_ia_s: float = 0.0) -> dict:
    c = _plan_cifras(plan)
    manual = 0.0
    if c["dur"] > 0:
        manual = min(960.0, 15 + 40 * c["dur"] / 60 + 0.75 * c["cortes"] + 1.0 * c["elementos"])
    real = (tiempo_activo_s + espera_ia_s) / 60
    return {"manual_min": round(manual, 1), "real_min": round(real, 1), "ahorrado_min": round(max(0.0, manual - real), 1),
            "dur_video_s": round(c["dur"], 1), "cortes": c["cortes"], "elementos": c["elementos"]}


def _espera_ia(hist: list[dict]) -> float:
    s = 0.0
    for v in hist or []:
        c = v.get("cerebro") or {}
        for l in [c] + list(c.get("llamadas") or []):
            try:
                s += float(l.get("t_s") or l.get("duracion_s") or 0)
            except (TypeError, ValueError):
                pass
    return s


def proyecto(proy, tokens: dict | None = None) -> dict:
    from videostudio.colab import recuperacion
    hist = proy.historial()
    m = recuperacion.metricas(proy)
    est = estimar(proy.plan(), float(m.get("tiempo_activo_s") or 0), _espera_ia(hist))
    return {"id": proy.id, "nombre": proy.meta.get("nombre") or proy.id, **est,
            "tiempo_activo_min": round(float(m.get("tiempo_activo_s") or 0) / 60, 1),
            "sesiones": int(m.get("sesiones") or 0), "versiones": len(hist), "funciono": m.get("funciono"),
            "tokens": tokens or {"llamadas": 0, **{c: 0 for c in uso.CAMPOS}}}


def tokens_por_proyecto(proys: list) -> dict:
    """{pid: {llamadas, entrada, salida, cache_lectura, cache_escritura}} sumando todos los días."""
    try:
        from videostudio.brain import ruta_log
        log = uso.leer_log(ruta_log())
    except Exception:
        log = []
    r = uso.resumen(log, [(p.id, p.meta.get("nombre") or p.id, p.historial()) for p in proys], dias=100000)
    out = {}
    for f in r["por_proyecto"]:
        d = out.setdefault(f["proyecto"], {"llamadas": 0, **{c: 0 for c in uso.CAMPOS}})
        d["llamadas"] += f["llamadas"]
        for c in uso.CAMPOS:
            d[c] += f[c]
    return out


def panel(raiz: str, todos_los_perfiles: bool = True) -> dict:
    """Panel de Ajustes › Métricas: proyectos del perfil activo y totales por perfil."""
    from videostudio import perfiles
    from videostudio.pipeline.proyecto import Proyecto

    def proyectos_en(carpeta):
        out = []
        for d in Proyecto.listar(carpeta) if os.path.isdir(carpeta) else []:
            try:
                out.append(Proyecto(d["carpeta"]))
            except Exception:
                pass
        return out
    proys = proyectos_en(raiz)
    tok = tokens_por_proyecto(proys)
    filas = [proyecto(p, tok.get(p.id)) for p in proys]
    filas.sort(key=lambda f: -f["ahorrado_min"])

    def total(fs):
        t = {"proyectos": len(fs), "ahorrado_min": round(sum(f["ahorrado_min"] for f in fs), 1),
             "tiempo_activo_min": round(sum(f["tiempo_activo_min"] for f in fs), 1),
             "funcionaron": sum(1 for f in fs if (f.get("funciono") or {}).get("valor"))}
        for c in ("llamadas", *uso.CAMPOS):
            t[c] = sum(f["tokens"].get(c, 0) for f in fs)
        return t
    por_perfil = []
    if todos_los_perfiles:
        for p in perfiles.listar():
            c = p["carpeta_proyectos_efectiva"]
            if os.path.normcase(os.path.abspath(c)) == os.path.normcase(os.path.abspath(raiz)):
                fs = filas
            else:
                ps = proyectos_en(c)
                tk = tokens_por_proyecto(ps)
                fs = [proyecto(x, tk.get(x.id)) for x in ps]
            por_perfil.append({"id": p["id"], "nombre": p["nombre"], "color": p["color"], "avatar": p["avatar"], **total(fs)})
    return {"proyectos": filas, "total": total(filas), "por_perfil": por_perfil,
            "formula": "Estimación: 15 min + 40 min por minuto de video + 0.75 min por corte + 1 min por texto o "
                       "efecto, menos el tiempo real con el proyecto abierto y la espera de la IA."}
