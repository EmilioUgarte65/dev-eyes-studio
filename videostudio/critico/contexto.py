# -*- coding: utf-8 -*-
"""Lo que el crítico sabe del video ANTES de mirarlo: tiempos de las tomas, cajas de textos/logos/gráficos, sonidos,
voz, cues y objetivo de duración. Todo sale del plan crudo (y, si existen, de lo que exportan otros módulos).

    from videostudio.critico.contexto import Contexto
    ctx = Contexto.desde(carpeta_proyecto, plan_raw, salida_mp4, extra=None)
    ctx.cajas      # [{"t0","t1","caja":[x,y,w,h] (0..1 de la salida),"tipo":"texto|logo|imagen|grafico","ref","texto"?}]
    ctx.sonidos    # [{"t","nombre","ref"}]   (sfx clásicos, sonidos de graficos, eventos de audio_pro)
    ctx.voz        # [(t0, t1)] tramos con voz (línea de F, o locuciones del plan)
    ctx.tomas      # [{"ruta":"/timeline/0/tomas/1","t0","t1","dur","negro","serie"}]

Fuentes de las cajas, en orden: `ia/revision/cajas.json` (`deveyes-cajas/1`, si el compositor la escribe), overlays
clásicos normalizados con `engine.plan.cargar_plan` (mismas posiciones que el motor) y `graficos` por su `zona`.
Las caras (`caras_en(t)`) salen de `extra["caras"]`, de `ia/revision/caras.json` o de YuNet sobre la salida.
"""
from __future__ import annotations

import json
import os
import re
import tempfile

# cajas aproximadas de las zonas con nombre de `graficos` (0..1 de la salida), si el compositor no exporta las reales
ZONAS = {"arriba": [0.08, 0.12, 0.84, 0.22], "centro": [0.08, 0.39, 0.84, 0.22], "abajo": [0.08, 0.60, 0.84, 0.18]}
RE_LOGO = re.compile(r"logo", re.I)
RE_TEXTO_ELEMENTO = re.compile(r"texto|karaoke|titulo|título|subtit|frase|pregunta|contador|tercio", re.I)


def leer_json(ruta: str, defecto=None):
    try:
        with open(ruta, encoding="utf-8-sig") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return defecto


def _num(x, defecto=None):
    try:
        return float(x)
    except (TypeError, ValueError):
        return defecto


class Contexto:
    """Datos del plan y del proyecto que usan los chequeos, los parches y la crítica visual."""

    def __init__(self):
        self.carpeta: str | None = None
        self.salida: str | None = None
        self.plan: dict = {}
        self.W, self.H, self.fps = 1080, 1920, 30.0
        self.total: float | None = None           # duración según el plan
        self.dur_video: float | None = None       # duración medida del MP4
        self.plataforma: str | None = None
        self.tipo: str | None = None
        self.duracion_objetivo: float | None = None
        self.tomas: list[dict] = []
        self.cajas: list[dict] = []
        self.sonidos: list[dict] = []
        self.voz: list[tuple] = []
        self.voz_fuente: str | None = None        # "linea" | "plan" | None (no se sabe dónde hay voz)
        self.cues: list[dict] = []
        self.flashes: list[tuple] = []            # (t0, t1) de flashes/pulsos a propósito
        self.audio_pro: dict | None = None        # informe de audio_pro.verificar
        self.preview = True
        self.avisos: list[str] = []
        self.overlays_norm: list = []             # engine.plan.Overlay (si el plan carga)
        self._caras = None                        # [(t, [[x,y,w,h], ...])] ordenado
        self.extra: dict = {}

    # ------------------------------------------------------------------ construcción
    @classmethod
    def desde(cls, carpeta: str | None, plan_raw: dict | None, salida: str | None, *, extra: dict | None = None,
              dur_video: float | None = None) -> "Contexto":
        c = cls()
        c.carpeta = os.path.abspath(carpeta) if carpeta else None
        c.salida = os.path.abspath(salida) if salida else None
        c.plan = plan_raw or {}
        c.extra = dict(extra or {})
        c.dur_video = dur_video
        pr = c.plan.get("proyecto") or {}
        c.W, c.H = int(pr.get("ancho") or c.extra.get("W") or 1080), int(pr.get("alto") or c.extra.get("H") or 1920)
        c.fps = float(pr.get("fps") or 30)
        c.plataforma = pr.get("plataforma")
        c.preview = bool(c.extra.get("preview", True if not salida else "preview" in os.path.basename(salida).lower()))
        c._tomas()
        c._objetivos()
        c._overlays_clasicos()
        c._graficos_y_cues()
        c._cajas_exportadas()
        c._sonidos()
        c._voz()
        c._audio_pro()
        return c

    def _cuestionario(self) -> dict:
        if self.extra.get("cuestionario") is not None:
            return self.extra["cuestionario"] or {}
        if self.carpeta:
            return leer_json(os.path.join(self.carpeta, "cuestionario.json"), {}) or {}
        return {}

    def _objetivos(self):
        """Tipo de video y duración pedida: plan.critico > extra > cuestionario > tipo (teaser = 15 s)."""
        cr = self.plan.get("critico") or {}
        cu = self._cuestionario()
        tipo = cr.get("tipo") or self.extra.get("tipo")
        if not tipo:
            tipo = cu.get("tipo_video")
            if tipo == "app":
                try:
                    from videostudio.pipeline.gusto import es_teaser
                    if es_teaser(cu):
                        tipo = "teaser"
                except Exception:  # noqa: BLE001  (sin gusto: se queda «app»)
                    pass
        self.tipo = tipo
        obj = cr.get("duracion_objetivo", self.extra.get("duracion_objetivo"))
        if obj is None and cu.get("duracion_s") is not None:
            obj = cu.get("duracion_s")
        if obj is None:
            from videostudio.engine import qa
            obj = (qa.TIPOS.get((tipo or "").lower()) or {}).get("duracion_max")
        self.duracion_objetivo = _num(obj)

    def _tomas(self):
        """Inicio/fin de cada toma del timeline (las `serie` cuentan una vez por elemento)."""
        t = 0.0
        out = []
        for gi, g in enumerate(self.plan.get("timeline") or []):
            for ti, tm in enumerate((g or {}).get("tomas") or []):
                d = _num(tm.get("dur"), 0.0) or 0.0
                n = len(tm["serie"]) if isinstance(tm.get("serie"), list) else 1
                out.append({"ruta": f"/timeline/{gi}/tomas/{ti}", "t0": round(t, 4), "t1": round(t + d * n, 4),
                            "dur": d, "n": n, "negro": bool(tm.get("negro")), "grupo": (g or {}).get("id", f"g{gi}"),
                            "fuente": tm.get("fuente")})
                t += d * n
        self.tomas = out
        self.total = round(t, 4) if out else None

    def _plan_temporal(self) -> str | None:
        if not self.carpeta or not os.path.isdir(self.carpeta):
            return None
        fd, ruta = tempfile.mkstemp(prefix=".critico_", suffix=".json", dir=self.carpeta)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(self.plan, fh, ensure_ascii=False)
        return ruta

    def _overlays_clasicos(self):
        """Cajas de los overlays clásicos con las posiciones REALES del motor (cargar_plan)."""
        if not self.plan.get("overlays") or not self.plan.get("timeline"):
            return
        ruta = None
        try:
            ruta = self._plan_temporal()
            if not ruta:
                return
            from videostudio.engine.plan import cargar_plan
            plan, _ = cargar_plan(ruta)
            self.total = plan.total
            self.flashes += [(float(f[0]), float(f[0]) + float(f[2] if len(f) > 2 else 0.1) + 0.1)
                             for f in plan.flashes]
            self.overlays_norm = plan.overlays
            for ov in plan.overlays:
                caja = self._caja_overlay(ov)
                if caja:
                    self.cajas.append(caja)
        except Exception as e:  # noqa: BLE001  (plan que no carga: los chequeos que dependen de él se saltan)
            self.avisos.append(f"no se pudieron leer las posiciones de los overlays ({str(e)[:160]})")
        finally:
            if ruta:
                try:
                    os.remove(ruta)
                except OSError:
                    pass

    def _caja_overlay(self, ov) -> dict | None:
        from videostudio.engine import formatos as F
        if ov.tipo not in ("texto", "imagen"):
            return None
        idx = int(re.search(r"\[(\d+)\]", ov.ref).group(1)) if re.search(r"\[(\d+)\]", ov.ref or "") else None
        esc = float((ov.spec.get("tf") or {}).get("escala", 1.0))
        info = {}
        if ov.tipo == "texto":
            try:
                w, h = F.medir_texto(ov.spec)
            except Exception:  # noqa: BLE001
                return None
            tipo = "texto"
            info["texto"] = str(ov.spec.get("texto", ""))[:60]
            info["tamano"] = float(ov.spec.get("tamano", 0)) * esc
        else:
            try:
                from videostudio.engine.texto import medir
                from PIL import Image
                w, h = medir("imagen", ov.spec)
                with Image.open(ov.spec["imagen"]) as im:
                    info["nativo"] = list(im.size)
            except Exception:  # noqa: BLE001
                return None
            alias = ((self.plan.get("overlays") or [])[idx] or {}).get("imagen", "") if idx is not None else ""
            tipo = "logo" if RE_LOGO.search(str(alias)) or RE_LOGO.search(os.path.basename(ov.spec["imagen"])) else "imagen"
            info["mostrado"] = [round(w * esc, 1), round(h * esc, 1)]
        w, h = w * esc, h * esc
        if ov.x is not None:
            cx = ov.x
        elif ov.alinear == "izquierda":
            cx = ov.margen + w / 2
        elif ov.alinear == "derecha":
            cx = self.W - ov.margen - w / 2
        else:
            cx = self.W / 2
        caja = [(cx - w / 2) / self.W, (ov.y - h / 2) / self.H, w / self.W, h / self.H]
        return {"t0": float(ov.t_in), "t1": float(ov.t_out), "caja": [round(v, 4) for v in caja], "tipo": tipo,
                "ref": f"/overlays/{idx}" if idx is not None else None, "plano": "texto", "anim": ov.anim, **info}

    def _graficos_y_cues(self):
        """Cues resueltos (F, si está) y cajas aproximadas de `graficos` (N) por su zona."""
        linea = None
        cues = []
        try:
            from videostudio import edicion
            if self.carpeta and (self.plan.get("cues") or self.plan.get("graficos")):
                linea = edicion.linea_salida(self.plan, self.carpeta)
            r = edicion.resolver_cues(self.plan, linea) if self.plan.get("cues") else []
            cues = r[0] if isinstance(r, tuple) else r
        except Exception:  # noqa: BLE001  (F ausente o sin línea: solo cues con «t»)
            cues = [{"id": c.get("id"), "t": float(c["t"]) + float(c.get("desfase", 0) or 0), "tipo": c.get("tipo"),
                     "fuerza": c.get("fuerza", 1)} for c in self.plan.get("cues") or [] if isinstance(c, dict)
                    and _num(c.get("t")) is not None]
        self.cues = [c for c in (cues or []) if isinstance(c, dict) and _num(c.get("t")) is not None]
        self._linea = linea
        por_id = {c.get("id"): float(c["t"]) for c in self.cues}
        total = self.total or self.dur_video or 0.0
        for i, g in enumerate(self.plan.get("graficos") or []):
            if not isinstance(g, dict):
                continue
            t0 = _num(g.get("t_in"))
            if t0 is None and g.get("cue") in por_id:
                t0 = por_id[g["cue"]]
            if t0 is None:
                continue
            t1 = g.get("t_out")
            t1 = total if t1 == "fin" else _num(t1)
            if t1 is None:
                t1 = t0 + (_num(g.get("dur"), 2.0) or 2.0)
            zona = g.get("zona", "auto")
            caja = zona if isinstance(zona, list) and len(zona) == 4 else ZONAS.get(zona)
            plano = g.get("plano", "delante")
            ref = str(g.get("elemento", ""))
            tipo = "texto" if plano == "texto" or RE_TEXTO_ELEMENTO.search(ref) else (
                "logo" if RE_LOGO.search(ref) or any(RE_LOGO.search(str(v)) for v in (g.get("params") or {}).values()
                                                     if isinstance(v, str)) else "grafico")
            self.cajas.append({"t0": t0, "t1": t1, "caja": caja, "tipo": tipo, "ref": f"/graficos/{i}",
                               "plano": plano, "zona": zona, "elemento": ref, "aprox": True,
                               "escala": _num(g.get("escala"), 1.0), "evitar_caras": g.get("evitar_caras")})

    def _cajas_exportadas(self):
        """`ia/revision/cajas.json` (deveyes-cajas/1, del compositor): manda sobre las aproximadas de `graficos`."""
        d = self.extra.get("cajas")
        if d is None and self.carpeta:
            d = leer_json(os.path.join(self.carpeta, "ia", "revision", "cajas.json"))
        if isinstance(d, dict):
            d = d.get("cajas")
        if not isinstance(d, list) or not d:
            return
        refs = {c.get("ref") for c in d if isinstance(c, dict) and c.get("ref")}
        self.cajas = [c for c in self.cajas if not (c.get("aprox") and c.get("ref") in refs)]
        for c in d:
            if isinstance(c, dict) and isinstance(c.get("caja"), list) and len(c["caja"]) == 4:
                self.cajas.append({"t0": float(c.get("t0", 0)), "t1": float(c.get("t1", 0)), "caja": c["caja"],
                                   "tipo": c.get("tipo", "grafico"), "ref": c.get("ref"),
                                   "plano": c.get("plano", "delante"), **{k: c[k] for k in ("nativo", "mostrado",
                                                                                           "texto") if k in c}})

    def _sonidos(self):
        """Sonidos con nombre y tiempo: sfx clásicos, `sonido` de graficos, eventos de audio_pro y del Taller."""
        out = []
        for i, s in enumerate(self.plan.get("sfx") or []):
            if isinstance(s, dict) and _num(s.get("t")) is not None:
                nombre = s.get("tipo") or os.path.basename(str(s.get("archivo", "")))
                out.append({"t": float(s["t"]), "nombre": str(nombre), "ref": f"/sfx/{i}"})
        for i, g in enumerate(self.plan.get("graficos") or []):
            if not isinstance(g, dict):
                continue
            son = g.get("sonido")
            t0 = next((c["t0"] for c in self.cajas if c.get("ref") == f"/graficos/{i}"), _num(g.get("t_in")))
            if isinstance(son, str) and son not in ("auto", "") and t0 is not None:
                out.append({"t": t0, "nombre": son, "ref": f"/graficos/{i}/sonido"})
            elif son in (None, "auto") and t0 is not None and g.get("elemento"):
                for ev in self._eventos_sonido_elemento(g["elemento"]):
                    t = t0 + (_num(ev.get("t"), 0.0) or 0.0)
                    out.append({"t": t, "nombre": str(ev.get("sonido", "")), "ref": f"/graficos/{i}/sonido"})
        try:
            from videostudio import audio_pro
            if self.plan.get("audio_pro") and audio_pro.activo(self.plan):
                for ev in audio_pro.eventos_visuales(self.plan, {"base_dir": self.carpeta}) or []:
                    if isinstance(ev, dict) and _num(ev.get("t")) is not None:
                        out.append({"t": float(ev["t"]), "nombre": f"{ev.get('tipo', '')} {ev.get('sonido', '')}",
                                    "ref": "/audio_pro", "origen": ev.get("origen")})
        except Exception:  # noqa: BLE001  (M ausente)
            pass
        for e in (self.plan.get("luz") or {}).get("eventos") or []:
            if isinstance(e, dict) and e.get("efecto") in ("flash", "pulso", "quemado") and _num(e.get("t")) is not None:
                self.flashes.append((float(e["t"]), float(e["t"]) + (_num(e.get("dur"), 0.2) or 0.2) + 0.1))
        self.sonidos = sorted(out, key=lambda s: s["t"])

    def _eventos_sonido_elemento(self, ref: str) -> list:
        try:
            from videostudio import taller
            el = taller.resolver(ref, self.carpeta or "")
            man = getattr(el, "manifest", None) or (el.get("manifest") if isinstance(el, dict) else None) or {}
            return [e for e in man.get("eventos_sonido") or [] if isinstance(e, dict)]
        except Exception:  # noqa: BLE001  (Taller ausente o elemento sin manifiesto)
            return []

    def _voz(self):
        """Tramos con voz: línea de F (palabras en tiempo de salida) o locuciones/voz continua del plan."""
        lin = None
        if getattr(self, "_linea", None) is not None:
            lin = self._linea
            if not isinstance(lin, dict):
                lin = lin.a_dict() if hasattr(lin, "a_dict") else getattr(lin, "__dict__", None)
        if lin is None and self.carpeta:
            lin = leer_json(os.path.join(self.carpeta, "ia", "linea.json"))
        palabras = (lin or {}).get("palabras") if isinstance(lin, dict) else None
        if palabras:
            self.voz = [(float(p["t0"]), float(p["t1"])) for p in palabras if "t0" in p and "t1" in p]
            self.voz_fuente = "linea"
            return
        tramos = []
        for c in ((self.plan.get("voz") or {}).get("continua") or []):
            if isinstance(c, dict) and _num(c.get("en")) is not None:
                d = (_num(c.get("hasta"), 0) or 0) - (_num(c.get("desde"), 0) or 0)
                tramos.append((float(c["en"]), float(c["en"]) + max(0.0, d)))
        if tramos:
            self.voz = tramos
            self.voz_fuente = "plan"

    def _audio_pro(self):
        a = self.extra.get("audio_pro")
        if a is None and self.carpeta:
            a = leer_json(os.path.join(self.carpeta, "ia", "revision", "audio_pro.json"))
        self.audio_pro = a if isinstance(a, dict) else None

    # ------------------------------------------------------------------ caras
    def caras_en(self, t: float, tol: float = 0.6) -> list:
        """Cajas de cara [x,y,w,h] (0..1 de la salida) más cercanas a `t` (dentro de ±tol s)."""
        if self._caras is None:
            self._cargar_caras()
        mejor, dmin = [], tol + 1e-9
        for tc, cajas in self._caras:
            d = abs(tc - t)
            if d <= dmin and cajas:
                mejor, dmin = cajas, d
        return mejor

    def _cargar_caras(self):
        d = self.extra.get("caras")
        if d is None and self.carpeta:
            d = leer_json(os.path.join(self.carpeta, "ia", "revision", "caras.json"))
        if isinstance(d, dict):
            d = d.get("cuadros") or d.get("caras")
        if isinstance(d, list):
            self._caras = sorted(((float(x.get("t", 0)), [list(c)[:4] for c in x.get("cajas") or []])
                                  for x in d if isinstance(x, dict)), key=lambda p: p[0])
            return
        self._caras = []
        if self.salida and os.path.isfile(self.salida) and self.extra.get("detectar_caras", True):
            tiempos = self._tiempos_para_caras()
            if tiempos:
                self._caras = detectar_caras(self.salida, tiempos, detector=self.extra.get("detector_caras"))

    def _tiempos_para_caras(self) -> list[float]:
        """Muestras (3 por s) solo donde hay textos/gráficos que podrían tapar una cara (±0.6 s)."""
        ts = set()
        for c in self.cajas:
            if c.get("tipo") in ("texto", "logo", "imagen", "grafico") and c.get("plano") not in ("fondo", "post",
                                                                                                  "detras_persona"):
                a, b = max(0.0, c["t0"] - 0.6), c["t1"] + 0.6
                k = int(a * 3)
                while k / 3 <= b:
                    ts.add(round(k / 3, 3))
                    k += 1
        lim = self.dur_video or self.total or 1e9
        return sorted(t for t in ts if t < lim - 0.05)


def detectar_caras(ruta: str, tiempos: list[float], *, detector=None, ancho: int = 360) -> list:
    """YuNet (analysis.etapas.caras) sobre cuadros de la salida en `tiempos`. → [(t, [[x,y,w,h], ...])] con x,y
    de la esquina superior izquierda, normalizados a la salida."""
    import numpy as np
    from videostudio.engine import qa
    from videostudio.critico.medir import info_video
    if detector is None:
        from videostudio.analysis.etapas import caras as _c
        detector = _c.detectar
    inf = info_video(ruta)
    if not inf["W"]:
        return []
    w, h = qa._tam_mini(inf["W"], inf["H"], ancho)
    idx = sorted({int(round(t * inf["fps"])) for t in tiempos})
    out = []
    for i in range(0, len(idx), 120):        # en bloques: la expresión select no crece sin límite
        for n, rgb in qa._cuadros(ruta, idx[i:i + 120], w, h, fps=inf["fps"]):
            bgr = np.ascontiguousarray(rgb[..., ::-1])
            cajas = []
            for c in detector(bgr) or []:
                cx, cy, cw, ch = (float(v) for v in c[:4])
                if len(c) > 4 and float(c[4]) < 0.6:
                    continue
                cajas.append([round(cx - cw / 2, 4), round(cy - ch / 2, 4), round(cw, 4), round(ch, 4)])
            out.append((round(n / inf["fps"], 3), cajas))
    return out
