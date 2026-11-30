# -*- coding: utf-8 -*-
"""Puente entre el plan normalizado (engine.plan.Plan) y los efectos.

Lee los efectos del plan crudo (`plan.raw`) en tres niveles:
  * toma:   timeline[g].tomas[t].efectos      (tiempos locales a la toma)
  * grupo:  timeline[g].efectos               (se aplican a CADA toma del grupo, tiempos locales)
  * global: efectos (raíz del plan)           (desde/hasta/t en segundos de SALIDA)
Además resuelve las transiciones personalizadas (`transicion.tipo` = nombre del catálogo) y la rejilla
de beats de salida (musica.bpm + primer_beat + tramos, o `ritmo.beats` explícitos).
"""
from __future__ import annotations

import re

from . import catalogo  # noqa: F401  (registra todos los efectos)
from .compilar import Compilacion
from .nucleo import Ctx, EfectoError, Inst, buscar, resolver_params
from .presets import PRESETS
from .transiciones import TRANSICIONES, resolver_transicion

_REF = re.compile(r"timeline\[(\d+)\]\.tomas\[(\d+)\](?:\.serie\[(\d+)\])?")


# ====================================================================== lista de efectos -> (Efecto, params)
def expandir(lista, donde: str) -> list[tuple]:
    """Convierte la lista del plan en [(Efecto, params_dados, donde)], expandiendo presets."""
    out = []
    if lista is None:
        return out
    if not isinstance(lista, list):
        raise EfectoError(f"{donde}: 'efectos' debe ser una lista")
    for i, it in enumerate(lista):
        d = f"{donde}[{i}]"
        if isinstance(it, str):
            it = {"preset": it} if it in PRESETS else {"efecto": it}
        if not isinstance(it, dict):
            raise EfectoError(f"{d}: cada efecto es un nombre o un objeto {{\"efecto\": ...}}")
        if "preset" in it:
            nombre = it["preset"]
            if nombre not in PRESETS:
                import difflib
                sug = difflib.get_close_matches(nombre, list(PRESETS), n=1)
                raise EfectoError(f"{d}: preset '{nombre}' desconocido" + (f" (¿quisiste decir '{sug[0]}'?)" if sug else "")
                                  + f"; presets: {', '.join(PRESETS)}")
            comun = {k: v for k, v in it.items() if k in ("desde", "hasta", "t", "al_beat", "cada")}
            fuerza = it.get("intensidad", 1.0)
            extra = set(it) - {"preset", "desde", "hasta", "t", "al_beat", "cada", "intensidad"}
            extra = {k for k in extra if not k.startswith("_")}
            if extra:
                raise EfectoError(f"{d}: un preset solo acepta desde/hasta/t/al_beat/cada/intensidad (sobra {', '.join(sorted(extra))})")
            for j, (nom, ps) in enumerate(PRESETS[nombre]["efectos"]):
                ef = buscar(nom)
                ps = dict(ps)
                for k, v in comun.items():
                    if k in ("t", "al_beat", "cada") and not ef.disparo:
                        continue
                    if k in ("al_beat", "cada", "t") and "al_beat" in ps and k != "t":
                        continue  # el preset ya decide el ritmo de ese componente
                    ps[k] = v
                if fuerza != 1.0:
                    for k in ("fuerza", "intensidad", "cantidad", "opacidad"):
                        if k in ef.params and isinstance(ps.get(k, ef.params[k].defecto), (int, float)):
                            ps[k] = round(ps.get(k, ef.params[k].defecto) * fuerza, 4)
                out.append((ef, ps, f"{d}(preset {nombre}).{nom}"))
        else:
            if "efecto" not in it:
                raise EfectoError(f"{d}: falta 'efecto' (o 'preset')")
            ef = buscar(it["efecto"])
            out.append((ef, dict(it), d))
    return out


def validar_lista(lista, donde="efectos") -> list[str]:
    """Valida una lista de efectos sin renderizar. Devuelve mensajes de error."""
    errs = []
    try:
        for ef, ps, d in expandir(lista, donde):
            try:
                resolver_params(ef, ps, d)
            except EfectoError as e:
                errs.append(str(e))
    except EfectoError as e:
        errs.append(str(e))
    return errs


def validar_plan(data: dict) -> list[str]:
    """Valida todos los efectos y transiciones personalizadas de un plan crudo."""
    errs = validar_lista(data.get("efectos"), "plan.efectos")
    for gi, g in enumerate(data.get("timeline", [])):
        errs += validar_lista(g.get("efectos"), f"plan.timeline[{gi}].efectos")
        for ti, t in enumerate(g.get("tomas", [])):
            errs += validar_lista(t.get("efectos"), f"plan.timeline[{gi}].tomas[{ti}].efectos")
    return errs


# ====================================================================== rejilla de beats
def rejilla_beats(plan) -> tuple[list, float, int]:
    """[(t_salida, indice_de_beat)] ordenado, periodo del beat y beats por compás."""
    raw = plan.raw
    m = raw.get("musica") or {}
    bpc = int(m.get("beats_por_compas", 4))
    ritmo = raw.get("ritmo") or {}
    if ritmo.get("beats"):
        bs = sorted(float(b) + ritmo.get("desfase", 0.0) for b in ritmo["beats"])
        per = (bs[-1] - bs[0]) / max(1, len(bs) - 1) if len(bs) > 1 else 0.5
        return [(b, i) for i, b in enumerate(bs)], per, bpc
    bpm = m.get("bpm")
    if not bpm:
        return [], 0.5, bpc
    spb = 60.0 / bpm
    pb = float(m.get("primer_beat", 0.0)) + ritmo.get("desfase", 0.0)
    out = {}
    for tr in plan.tramos:
        k0 = int(max(0, (tr.a - pb) // spb))
        k = k0
        while True:
            tb = pb + k * spb
            if tb >= tr.b - 1e-6:
                break
            if tb >= tr.a - 1e-6:
                ts = round(tr.en + tb - tr.a, 4)
                if 0 <= ts <= plan.total + 1e-6:
                    out[round(ts, 2)] = (ts, k)
            k += 1
    if not out:   # sin tramos: rejilla desde 0
        t, k = 0.0, 0
        while t <= plan.total:
            out[round(t, 2)] = (round(t, 4), k)
            t += spb
            k += 1
    return sorted(out.values()), spb, bpc


# ====================================================================== plan -> efectos por toma
class PlanFx:
    def __init__(self, plan, cache_raiz: str):
        self.plan = plan
        self.raw = plan.raw
        self.cache_dir = cache_raiz
        self.beats, self.spb, self.bpc = rejilla_beats(plan)
        errs = validar_plan(self.raw)
        if errs:
            raise EfectoError("Efectos con errores:\n" + "\n".join(f"  - {e}" for e in errs))
        self.globales = expandir(self.raw.get("efectos"), "plan.efectos")
        self.trans_extra: dict = {}   # (gi, 'cola'|'cabeza') -> [(Efecto, params, donde)]
        self._resolver_transiciones()
        pr = self.raw.get("proyecto", {})
        ancho0, alto0 = pr.get("ancho", 1920), pr.get("alto", 1080)
        self.escala_preview = plan.W / ancho0 if ancho0 else 1.0
        self.s = max(plan.VW, plan.VH) / 1920.0
        self.fuentes = {}
        import os
        for k, v in (self.raw.get("fuentes") or {}).items():
            ruta, rec = (v, 0) if isinstance(v, str) else (v.get("ruta", ""), v.get("recorte", 0))
            try:
                from videostudio.engine.recorte import normalizar as normalizar_recorte
                rec = normalizar_recorte(rec)
            except ValueError:
                rec = 0
            ruta = os.path.expandvars(os.path.expanduser(ruta))
            if not os.path.isabs(ruta):
                ruta = os.path.join(plan.base_dir, ruta)
            self.fuentes[k] = (os.path.normpath(ruta), rec)

    def _resolver_transiciones(self):
        orig = getattr(self.plan, "_fx_trans_orig", None)
        if orig is None:
            orig = [g.transicion for g in self.plan.grupos]
            self.plan._fx_trans_orig = orig
        for gi, (g, tr) in enumerate(zip(self.plan.grupos, orig)):
            if not tr or tr[0] not in TRANSICIONES:
                continue
            xf, cola, cabeza = resolver_transicion(tr[0], tr[1])
            g.transicion = (xf, tr[1])
            self.trans_extra[(gi - 1, "cola")] = [(buscar(e), p, f"transicion '{tr[0]}'") for e, p in cola]
            self.trans_extra[(gi, "cabeza")] = [(buscar(e), p, f"transicion '{tr[0]}'") for e, p in cabeza]
            self.trans_extra[(gi, "dur")] = tr[1]

    @property
    def activo(self) -> bool:
        if self.globales or self.trans_extra:
            return True
        for g in self.raw.get("timeline", []):
            if g.get("efectos"):
                return True
            for t in g.get("tomas", []):
                if t.get("efectos"):
                    return True
        return False

    def contexto(self, sh, dur: float, t0: float) -> Ctx:
        bl = [(round(t - t0, 4), k) for t, k in self.beats if t0 - 1e-6 <= t < t0 + dur + 1e-6]
        return Ctx(VW=self.plan.VW, VH=self.plan.VH, fps=self.plan.fps, dur=dur, t0=t0, beats=bl, bpc=self.bpc,
                   periodo_beat=self.spb, s=self.s, ref=sh.ref, cache_dir=self.cache_dir, negro=sh.negro,
                   src=sh.src, ss=sh.ss, vel=sh.vel, recorte=sh.recorte, congelar=sh.freeze, rampa=sh.ramp,
                   fuentes=self.fuentes)

    def insts_toma(self, gi: int, k: int, n_tomas: int, sh, dur: float, t0: float) -> list[Inst]:
        """Instancias de efecto para la toma k (expandida) del grupo gi."""
        insts = []
        g_raw = self.raw["timeline"][gi]
        m = _REF.search(sh.ref or "")
        t_raw = g_raw["tomas"][int(m.group(2))] if m else {}
        base = t_raw.get("efectos")
        dg = f"plan.timeline[{gi}]"

        def local(lst, origen):
            for ef, ps, d in lst:
                p = resolver_params(ef, ps, d)
                a = p["desde"] if p["desde"] is not None else 0.0
                b = p["hasta"] if p["hasta"] is not None else dur
                a, b = max(0.0, a), min(dur, b)
                if b - a > 1e-3:
                    insts.append(Inst(ef, p, a, b, origen, d, t_global0=t0, ventana_global=(t0 + a, t0 + b)))
        local(expandir(g_raw.get("efectos"), dg + ".efectos"), "grupo")
        local(expandir(base, (m.group(0) if m else dg) + ".efectos"), "toma")
        # globales
        for ef, ps, d in self.globales:
            p = resolver_params(ef, ps, d)
            ga = p["desde"] if p["desde"] is not None else 0.0
            gb = p["hasta"] if p["hasta"] is not None else self.plan.total + 10
            a, b = max(0.0, ga - t0), min(dur, gb - t0)
            if b - a <= 1e-3:
                continue
            p = dict(p)
            if p.get("t") is not None:
                tl = p["t"] - t0
                if not (a - 1e-6 <= tl < b):
                    continue
                p["t"] = tl
            p["desde"], p["hasta"] = a, b
            insts.append(Inst(ef, p, a, b, "global", d, t_global0=t0, ventana_global=(ga, gb)))
        # transiciones personalizadas
        tr_dur = self.trans_extra.get((gi + 1, "dur"))
        if k == n_tomas - 1 and (gi, "cola") in self.trans_extra and tr_dur:
            for ef, ps, d in self.trans_extra[(gi, "cola")]:
                p = resolver_params(ef, ps, d)
                a = max(0.0, dur - tr_dur)
                p["desde"], p["hasta"] = a, dur
                insts.append(Inst(ef, p, a, dur, "transicion_cola", d, t_global0=t0))
        if k == 0 and (gi, "cabeza") in self.trans_extra:
            td = self.trans_extra[(gi, "dur")]
            for ef, ps, d in self.trans_extra[(gi, "cabeza")]:
                p = resolver_params(ef, ps, d)
                p["desde"], p["hasta"] = 0.0, min(td, dur)
                insts.append(Inst(ef, p, 0.0, min(td, dur), "transicion_cabeza", d, t_global0=t0))
        for i, it in enumerate(insts):
            it.idx = i
        return insts


def preparar_plan(plan, cache_raiz: str) -> PlanFx | None:
    """Devuelve PlanFx si el plan usa efectos o transiciones del catálogo; None si no (camino clásico)."""
    raw = plan.raw or {}
    usa = bool(raw.get("efectos"))
    for g in raw.get("timeline", []):
        tr = g.get("transicion")
        tipo = tr if isinstance(tr, str) else (tr or {}).get("tipo") if isinstance(tr, dict) else None
        if g.get("efectos") or (tipo and tipo in TRANSICIONES) or any(t.get("efectos") for t in g.get("tomas", [])):
            usa = True
    if not usa and getattr(plan, "_fx_trans_orig", None) is None:
        return None
    pf = PlanFx(plan, cache_raiz)
    return pf if pf.activo else None


def compilar_toma(pf: PlanFx, gi: int, k: int, n_tomas: int, sh, dur: float, t0: float) -> Compilacion | None:
    insts = pf.insts_toma(gi, k, n_tomas, sh, dur, t0)
    if not insts:
        return None
    comp = Compilacion(pf.contexto(sh, dur, t0), insts).aplicar()
    return None if comp.vacio else comp
