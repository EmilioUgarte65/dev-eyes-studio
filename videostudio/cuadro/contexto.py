# -*- coding: utf-8 -*-
"""Contexto de PLAN del compositor (uno por plan, compartido por todas sus tomas): cues resueltos (F), línea de
salida (F), eventos de luz con tiempo absoluto, ítems de `graficos` normalizados (piezas expandidas, tiempos
absolutos) y trozos de karaoke.

    from videostudio.cuadro import contexto
    pc = contexto.de_plan(plan, avisos)          # se guarda en plan._cuadro_pc
    pc.graficos      # [{"id", "elemento", "t_in", "t_out", "plano", "zona", ...}] (tiempos de salida)
    pc.luz_eventos   # [{"t", "efecto", "fuerza", ...}]
    pc.en_ventana(a, b)   # lo que cae en [a, b] (para la clave de la toma)

Si F (edicion) no está, solo se resuelven los cues con `t` explícito; los anclados a palabra quedan fuera con aviso.
"""
from __future__ import annotations

import copy


def _resolver_cues(raw: dict, base_dir: str, avisos: list):
    cues = [c for c in (raw.get("cues") or []) if isinstance(c, dict)]
    linea = None
    try:
        from videostudio import edicion
        try:
            linea = edicion.linea_salida(raw, base_dir)
        except Exception as e:  # noqa: BLE001
            avisos.append(f"cuadro: no se pudo armar la línea de salida ({e})")
            linea = None
        if cues:
            r = edicion.resolver_cues(raw, linea, base_dir=base_dir, avisos=avisos)
            if isinstance(r, tuple):
                r, av = r[0], (r[1] if len(r) > 1 else [])
                avisos += [str(a) for a in (av or [])]
            return [dict(c) for c in (r or []) if isinstance(c, dict)], linea
        return [], linea
    except ImportError:
        pass
    out = []
    for c in cues:
        if isinstance(c.get("t"), (int, float)):
            d = dict(c)
            d["t"] = float(c["t"]) + float(c.get("desfase", 0.0) or 0.0)
            out.append(d)
        else:
            avisos.append(f"plan.cues '{c.get('id')}': anclado a palabra/toma/acción y la edición por palabra no "
                          "está instalada; se omite")
    return out, linea


class PlanCuadro:
    """Todo lo del plan que el compositor necesita y no depende de una toma."""

    def __init__(self, plan, avisos: list | None = None):
        av = avisos if avisos is not None else []
        self.avisos = av
        raw = plan.raw or {}
        self.raw = raw
        self.base_dir = plan.base_dir
        self.total = float(plan.total)
        self.cues, self.linea = _resolver_cues(raw, plan.base_dir, av)
        self.cues_por_id = {c.get("id"): c for c in self.cues if c.get("id") is not None}
        luz = raw.get("luz") if isinstance(raw.get("luz"), dict) else {}
        self.luz_spec = luz
        from .luz import resolver_eventos
        self.luz_eventos = resolver_eventos(luz, self.cues, av)
        self.luz_todas = False
        self.proteger = {"caras": 0.35, "texto": 0.35, **(luz.get("proteger") or {})}
        self.graficos = []
        self.sonidos_pieza = []
        self._normalizar_graficos(raw.get("graficos") or [], av)
        self.trozos = None
        self._trozos_por: dict = {}          # (palabras_min, palabras_max) -> trozos (cada karaoke con los suyos)
        if any(it.get("fuente_texto") == "linea" for it in self.graficos):
            self.trozos = self._trozos(av)

    # ------------------------------------------------------------ graficos
    def _mapa_palabra(self):
        if self.linea is None:
            return None
        palabras = getattr(self.linea, "palabras", None)
        if palabras is None and hasattr(self.linea, "a_dict"):
            palabras = self.linea.a_dict().get("palabras")
        if palabras is None and isinstance(self.linea, dict):
            palabras = self.linea.get("palabras")
        idx = {(p.get("medio"), p.get("i")): p for p in (palabras or [])}

        def f(ref, lado):
            p = idx.get((ref.get("medio"), ref.get("i")))
            if not p:
                return None
            return float(p["t0"] if lado == "inicio" else p["t1"])
        return f

    def _normalizar_graficos(self, items, av):
        from .plan import tiempos_grafico
        mapa = self._mapa_palabra()
        expandidos = []
        for i, it in enumerate(items):
            if not isinstance(it, dict) or not it.get("elemento"):
                continue
            it = copy.deepcopy(it)
            it.setdefault("id", f"g{i}")
            it["_i"] = i
            expandidos.append(it)
        out = []
        for it in expandidos:
            tt = tiempos_grafico(it, self.total, self.cues_por_id, mapa)
            if tt is None:
                av.append(f"plan.graficos '{it['id']}': no se pudo ubicar en el tiempo (cue o palabra fuera del "
                          "corte); se omite")
                continue
            it["t_in"], it["t_out"] = round(tt[0], 6), round(tt[1], 6)
            el = _resolver_elemento(it["elemento"], self.base_dir)
            if el is not None and str(getattr(el, "tipo", "")) == "pieza":
                out += self._expandir_pieza(it, av)
                continue
            if el is not None and it.get("plano") is None:
                it["plano"] = (getattr(el, "manifest", None) or {}).get("plano") or "delante"
            it.setdefault("plano", "delante")
            it.setdefault("evitar_caras", it["plano"] == "texto")
            it["_huella"] = _huella_elemento(it["elemento"])
            out.append(it)
        self.graficos = out

    def _expandir_pieza(self, it, av):
        try:
            from videostudio import taller
            r = taller.expandir_pieza(it, self) or {}
        except Exception as e:  # noqa: BLE001
            av.append(f"plan.graficos '{it['id']}': la pieza no se pudo expandir ({e})")
            return []
        out = []
        for j, sub in enumerate(r.get("graficos") or []):
            s = copy.deepcopy(sub)
            s.setdefault("id", f"{it['id']}.{j}")
            if "t_in" not in s:
                s["t_in"] = it["t_in"] + float(s.pop("desfase", 0.0) or 0.0)
            s["t_in"] = float(s["t_in"])
            fin = s.get("t_out")
            if not isinstance(fin, (int, float)) or isinstance(fin, bool):   # sin fin (o "fin"): su duración o la de la pieza
                fin = self.total if fin == "fin" else s["t_in"] + float(s.get("dur") or (it["t_out"] - it["t_in"]))
            s["t_out"] = round(min(self.total, float(fin)), 6)
            if s["t_out"] <= s["t_in"]:
                av.append(f"plan.graficos '{s['id']}': queda fuera del video; se omite")
                continue
            s.setdefault("plano", "delante")
            if it.get("zona") is not None:          # la zona que pidió el plan es de toda la pieza
                s.setdefault("zona", it["zona"])
            s.setdefault("evitar_caras", s["plano"] == "texto")
            s["_huella"] = _huella_elemento(s.get("elemento", ""))
            out.append(s)
        for e in r.get("luz") or []:
            d = dict(e)
            if d.get("t") is None:
                d["t"] = it["t_in"] + float(d.pop("desfase", 0.0) or 0.0)
            self.luz_eventos.append(d)
        self.luz_eventos.sort(key=lambda d: (d["t"], str(d.get("efecto"))))
        self.sonidos_pieza += list(r.get("sonidos") or [])
        return out

    @staticmethod
    def _min_max(params: dict | None) -> tuple[int, int]:
        p = params or {}
        try:
            a = max(1, min(8, int(p.get("palabras_min", 2) or 2)))
            b = max(a, min(10, int(p.get("palabras_max", 4) or 4)))
        except (TypeError, ValueError):
            a, b = 2, 4
        return a, b

    def _trozos(self, av, params: dict | None = None):
        if self.linea is None:
            av.append("graficos con fuente_texto \"linea\": no hay línea de palabras (edición por palabra); el "
                      "karaoke sale vacío")
            return []
        mm = self._min_max(params)
        if mm in self._trozos_por:
            return self._trozos_por[mm]
        try:
            from videostudio import edicion
            r = list(edicion.trozos_karaoke(self.linea, min_p=mm[0], max_p=mm[1]) or [])
        except Exception as e:  # noqa: BLE001
            av.append(f"karaoke: no se pudieron armar los trozos ({e})")
            r = []
        self._trozos_por[mm] = r
        return r

    # ------------------------------------------------------------ ventana
    def graficos_en(self, a: float, b: float) -> list[dict]:
        return [it for it in self.graficos if it["t_in"] < b - 1e-6 and it["t_out"] > a + 1e-6]

    def trozos_de(self, it: dict) -> list[dict]:
        """Trozos de karaoke dentro del ítem (con sus `palabras_min/max`), con tiempos LOCALES al ítem (0 = su t_in)."""
        if not self.trozos:
            return []
        trozos = self._trozos(self.avisos, it.get("params")) if self.linea is not None else self.trozos
        a, b = it["t_in"], it["t_out"]
        out = []
        for tr in trozos:
            t0, t1 = float(tr.get("t0", 0)), float(tr.get("t1", 0))
            if t1 <= a or t0 >= b:
                continue
            d = copy.deepcopy(tr)
            d["t0"], d["t1"] = round(t0 - a, 4), round(t1 - a, 4)
            for p in d.get("palabras") or []:
                if "t0" in p:
                    p["t0"] = round(float(p["t0"]) - a, 4)
                if "t1" in p:
                    p["t1"] = round(float(p["t1"]) - a, 4)
            out.append(d)
        return out

    def cues_en(self, a: float, b: float) -> list[dict]:
        return [c for c in self.cues if c.get("t") is not None and a - 1.0 <= float(c["t"]) <= b + 1.0]


def _resolver_elemento(ref: str, base_dir: str):
    try:
        from videostudio import taller
        return taller.resolver(ref, base_dir)
    except Exception:  # noqa: BLE001  (Taller ausente o elemento no instalado: lo avisa la toma)
        return None


def _huella_elemento(ref: str) -> str:
    try:
        from videostudio import taller
        return str(taller.huella(ref) or "")
    except Exception:  # noqa: BLE001
        return ""


def de_plan(plan, avisos: list | None = None) -> PlanCuadro:
    """PlanCuadro del plan (se calcula una vez y se guarda en el objeto Plan)."""
    pc = getattr(plan, "_cuadro_pc", None)
    if pc is None or pc.total != float(plan.total):
        pc = PlanCuadro(plan, avisos)
        try:
            plan._cuadro_pc = pc
        except Exception:  # noqa: BLE001
            pass
    elif avisos is not None and pc.avisos is not avisos:
        for a in pc.avisos:
            if a not in avisos:
                avisos.append(a)
    return pc
