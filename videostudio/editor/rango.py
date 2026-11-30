# -*- coding: utf-8 -*-
"""Sub-plan de un rango [a, b) de la salida, para la vista previa rápida de solo una parte del video.

Recorta las tomas de los bordes (ajustando inicio/dur), desplaza textos, efectos globales, flashes, SFX, música
y voz en off, y quita la transición de entrada del primer grupo. El resultado es un plan normal que el motor
renderiza con --preview.
"""
from __future__ import annotations

import copy

from . import modelo as M
from .modelo import DUR_MIN, r3


def subplan(plan: dict, a: float, b: float) -> dict:
    tot = M.total(plan)
    a, b = max(0.0, float(a)), min(float(b), tot)
    if b - a < 0.2:
        raise ValueError("El rango es demasiado corto (mínimo 0.2 s)")
    p = copy.deepcopy(plan)
    timeline, t = [], 0.0
    for gi in range(len(plan.get("timeline") or [])):
        g = plan["timeline"][gi]
        tomas = []
        for _, _, tt in M.tomas_planas(plan, gi):
            d = M.dur_toma(tt, plan)
            t0, t1 = t, t + d
            t = t1
            if t1 <= a + 1e-6 or t0 >= b - 1e-6:
                continue
            x = copy.deepcopy(tt)
            corte_ini = max(0.0, a - t0)
            nd = min(t1, b) - max(t0, a)
            if nd < DUR_MIN:
                continue
            if corte_ini > 0:
                if not x.get("negro"):
                    x["inicio"] = r3(float(x.get("inicio", 0)) + M.consumo_fuente(tt, corte_ini))
                r = x.get("rampa")
                if r:
                    c = float(r["cambio"]) - corte_ini
                    if c <= 0:
                        x.pop("rampa")
                        x["velocidad"] = r["v2"]
                    else:
                        r["cambio"] = r3(c)
                x.pop("shake", None)
            x["dur"] = r3(nd)
            x.pop("beats", None)
            if x.get("oscurecer", 0) >= nd:
                x.pop("oscurecer")
            tomas.append(x)
        if tomas:
            ng = {k: copy.deepcopy(v) for k, v in g.items() if k != "tomas"}
            ng["tomas"] = tomas
            if not timeline:
                ng.pop("transicion", None)
            else:
                tr = M.transicion(ng)
                if tr and tr["dur"] >= min(sum(x["dur"] for x in tomas), sum(x["dur"] for x in timeline[-1]["tomas"])):
                    ng.pop("transicion", None)
            timeline.append(ng)
    p["timeline"] = timeline
    nd = r3(sum(x["dur"] for g in timeline for x in g["tomas"]))
    pr = p.setdefault("proyecto", {})
    if "duracion" in pr:
        pr["duracion"] = nd
    pr["fundido_entrada"] = min(pr.get("fundido_entrada", 0.3), 0.1)
    pr["fundido_salida"] = min(pr.get("fundido_salida", 1.3), 0.2)
    if isinstance(p.get("mezcla"), dict):
        p["mezcla"]["fundido_salida"] = min(p["mezcla"].get("fundido_salida", 2.5), 0.3)

    def dentro(x0, x1):
        return x1 > a + 1e-6 and x0 < b - 1e-6

    ovs = []
    for o in plan.get("overlays") or []:
        x0, x1 = float(o.get("t_in", 0)), M.t_out(o, tot)
        if dentro(x0, x1):
            o = copy.deepcopy(o)
            o["t_in"] = r3(max(0.0, x0 - a))
            o["t_out"] = r3(min(nd, x1 - a))
            if o["t_out"] - o["t_in"] >= DUR_MIN:
                ovs.append(o)
    if "overlays" in p:
        p["overlays"] = ovs
    wm = pr.get("marca_agua")
    if isinstance(wm, dict):
        x0 = float(wm.get("desde", 0))
        x1 = tot if wm.get("hasta", "fin") == "fin" else float(wm["hasta"])
        if dentro(x0, x1):
            wm["desde"] = r3(max(0.0, x0 - a))
            wm["hasta"] = r3(min(nd, x1 - a))
        else:
            pr.pop("marca_agua")
    efs = []
    for e in plan.get("efectos") or []:
        if not isinstance(e, dict):
            efs.append(e)
            continue
        e = copy.deepcopy(e)
        if "desde" in e or "hasta" in e:
            x0, x1 = float(e.get("desde", 0) or 0), float(e.get("hasta", tot) if e.get("hasta") is not None else tot)
            if not dentro(x0, x1):
                continue
            e["desde"], e["hasta"] = r3(max(0.0, x0 - a)), r3(min(nd, x1 - a))
        if "t" in e:
            if not a <= float(e["t"]) < b:
                if "desde" not in e:
                    continue
                e.pop("t")
            else:
                e["t"] = r3(float(e["t"]) - a)
        efs.append(e)
    if "efectos" in p:
        p["efectos"] = efs
    fl = []
    for f in plan.get("flashes") or []:
        f = copy.deepcopy(f)
        if "t" in f:
            if a <= f["t"] < b:
                f["t"] = r3(f["t"] - a)
                fl.append(f)
        elif dentro(f.get("desde", 0), f.get("hasta", tot)):
            # conserva la fase de la serie de flashes
            cada = float(f.get("cada", 1)) or 1
            x0 = float(f.get("desde", 0))
            while x0 < a - 1e-6:
                x0 += cada
            f["desde"], f["hasta"] = r3(x0 - a), r3(min(nd, float(f.get("hasta", tot)) - a))
            if f["hasta"] > f["desde"]:
                fl.append(f)
    if "flashes" in p:
        p["flashes"] = fl
    sf = []
    for s in plan.get("sfx") or []:
        dur = M.SFX_DUR.get(s.get("tipo"), 0.5)
        if a - dur < float(s.get("t", 0)) < b and float(s.get("t", 0)) >= a:
            s = copy.deepcopy(s)
            s["t"] = r3(float(s["t"]) - a)
            sf.append(s)
    if "sfx" in p:
        p["sfx"] = sf
    if p.get("musica"):
        trs = []
        for tv in M.tramos_musica(plan):
            if not dentro(tv["en"], tv["fin"]):
                continue
            orig = copy.deepcopy(plan["musica"]["tramos"][tv["i"]])
            for k in ("compas_desde", "compas_hasta", "en_compas"):
                orig.pop(k, None)
            x0 = max(tv["en"], a)
            x1 = min(tv["fin"], b)
            orig["desde"] = r3(tv["a"] + (x0 - tv["en"]))
            orig["hasta"] = r3(tv["a"] + (x1 - tv["en"]))
            orig["en"] = r3(x0 - a)
            if not trs:
                orig.pop("crossfade", None)
            trs.append(orig)
        p["musica"]["tramos"] = trs
        if not trs:
            p.pop("musica")
    if isinstance(p.get("voz"), dict) and p["voz"].get("continua"):
        cs = []
        for c in plan["voz"]["continua"]:
            en, d0, d1 = float(c.get("en", 0)), float(c.get("desde", 0)), float(c.get("hasta", 0))
            fin = en + d1 - d0
            if dentro(en, fin):
                c = copy.deepcopy(c)
                x0, x1 = max(en, a), min(fin, b)
                c["desde"], c["hasta"], c["en"] = r3(d0 + x0 - en), r3(d0 + x1 - en), r3(x0 - a)
                cs.append(c)
        p["voz"]["continua"] = cs
    if isinstance(p.get("ritmo"), dict) and p["ritmo"].get("beats"):
        p["ritmo"]["beats"] = [r3(x - a) for x in p["ritmo"]["beats"] if a <= x < b]
    p["titulo"] = f"{plan.get('titulo', 'plan')} [{a:.2f}-{b:.2f}]"
    return p
