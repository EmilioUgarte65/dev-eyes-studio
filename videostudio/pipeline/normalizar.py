# -*- coding: utf-8 -*-
"""Normalización TEMPRANA y tolerante del plan que escribe la IA (o un ajuste): un solo paso antes de usarlo.

    plan, avisos = normalizar_plan(plan_crudo, analisis)

Nunca lanza por datos raros: corrige lo que se puede (con un aviso en español) y descarta lo que no tiene arreglo.
Solo lanza ValueError si lo recibido ni siquiera es un objeto JSON (texto, lista, None…).

Forma garantizada después (el resto del código puede confiar en ella):
  * plan es dict con "formato", "proyecto" (dict), "fuentes" (dict) y "timeline" (lista, puede quedar vacía).
  * timeline: grupos dict con "tomas" (lista no vacía de dicts). Cada toma tiene "dur" > 0 o "beats" > 0, o una
    "serie" no vacía de [alias, inicio]; inicio/dur/beats/velocidad son números. "transicion" es None, texto o
    {"tipo", "dur"?}.
  * overlays: lista de dicts con "t_in" (número >= 0) y "t_out" (número > t_in o "fin"); con texto (str), imagen,
    resplandor, escena o guion (dict). Dentro del guion: personajes, dialogos, acciones, efectos y sonidos son listas
    de elementos con la forma que espera el compositor.
  * sfx: lista de dicts con "t" (número >= 0) y "tipo" válido o "archivo" (str no vacío).
  * flashes: lista de {t} o {desde, hasta, cada > 0} numéricos.
  * efectos (globales, de grupo y de toma): lista de nombres (str) o dicts con "efecto" o "preset".
  * clips: lista de dicts con pista >= 1, en >= 0, dur > 0, tipo válido y fuente/secuencia cuando corresponde.
  * musica: dict (o ausente) con bpm > 0 o sin bpm; tramos numéricos.
  * los tiempos "beat:N", "compas:N" y "m:ss" se resuelven a segundos; las claves que el formato no conoce se
    guardan con prefijo "_" (el schema las ignora) en vez de romper la validación.
Idempotente: normalizar un plan ya normalizado no cambia nada.
"""
from __future__ import annotations

import copy
import json
import os
import re
from videostudio import legado as _legado

TIPOS_SFX = ("boom", "golpe", "hit", "riser", "whoosh")
ALIAS_SFX = {"explosion": "boom", "explosión": "boom", "bum": "boom", "impacto": "hit", "golpe_seco": "golpe",
             "swoosh": "whoosh", "swish": "whoosh", "zumbido": "whoosh", "subida": "riser", "tension": "riser",
             "tensión": "riser", "sube": "riser", "hit_fuerte": "hit", "punch": "golpe", "thud": "golpe"}
TIPOS_CLIP = ("video", "imagen", "audio", "ajuste", "secuencia")
FUSIONES = ("normal", "multiplicar", "pantalla", "superponer", "agregar", "aclarar", "oscurecer", "diferencia",
            "luz_suave", "luz_fuerte", "exclusion", "sobreexponer", "subexponer")
_RE_BEAT = re.compile(r"^\s*(beat|b|compas|compás|c)\s*[:=]?\s*(-?\d+(?:\.\d+)?)\s*$", re.I)
_RE_MMSS = re.compile(r"^\s*(\d+):(\d+(?:\.\d+)?)\s*$")
_SCHEMA_PROPS: dict | None = None


def _props() -> dict:
    """Claves conocidas por el schema (para guardar las desconocidas con "_")."""
    global _SCHEMA_PROPS
    if _SCHEMA_PROPS is None:
        try:
            ruta = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "schema", "plan.schema.json")
            with open(ruta, encoding="utf-8") as fh:
                s = json.load(fh)
            d = s.get("$defs") or {}
            p = lambda o: set((o or {}).get("properties") or {})  # noqa: E731
            sfx = s["properties"]["sfx"]["items"]
            fl = s["properties"]["flashes"]["items"]
            _SCHEMA_PROPS = {"plan": p(s), "overlay": p(d.get("overlay")), "grupo": p(d.get("grupo")),
                             "toma": p(d.get("tomaBase")) | {"serie"}, "clip": p(d.get("clip")), "sfx": p(sfx),
                             "flash": p(fl.get("then")) | p(fl.get("else")), "proyecto": p(d.get("proyecto")),
                             "musica": p(d.get("musica"))}
        except Exception:  # noqa: BLE001  (sin schema no se renombra nada)
            _SCHEMA_PROPS = {}
    return _SCHEMA_PROPS


class _N:
    def __init__(self, plan: dict, analisis: dict | None):
        self.avisos: list[str] = []
        mus = plan.get("musica") if isinstance(plan.get("musica"), dict) else {}
        a = {}
        for m in (analisis or {}).get("medios") or []:
            if isinstance(m, dict) and m.get("id") == mus.get("fuente"):
                a = m.get("analisis") or {}
        bpm = self.num(mus.get("bpm")) or self.num(a.get("bpm"))
        pb = self.num(mus.get("primer_beat"))
        if pb is None:
            pb = self.num(a.get("primer_downbeat")) if a.get("primer_downbeat") is not None else self.num(a.get("primer_beat"))
        self.spb = 60.0 / bpm if bpm and bpm > 0 else None
        self.pb = pb or 0.0
        self.bpc = int(self.num(mus.get("beats_por_compas")) or self.num(a.get("beats_por_compas")) or 4)

    def aviso(self, txt: str):
        if txt not in self.avisos:
            self.avisos.append(txt)

    # ------------------------------------------------------------------ valores
    @staticmethod
    def num(v):
        """Número o None. Acepta "1.5", "1,5", "2s"."""
        if isinstance(v, bool):
            return None
        if isinstance(v, (int, float)):
            return float(v) if v == v and abs(v) != float("inf") else None
        if isinstance(v, str):
            s = v.strip().lower().rstrip("s").replace(",", ".").strip()
            try:
                return float(s)
            except ValueError:
                return None
        return None

    def tiempo(self, v, donde: str):
        """Segundos desde número, "1.5", "m:ss", "beat:N" o "compas:N". None si no se entiende."""
        x = self.num(v)
        if x is not None:
            return x
        if isinstance(v, str):
            m = _RE_MMSS.match(v)
            if m:
                return int(m.group(1)) * 60 + float(m.group(2))
            m = _RE_BEAT.match(v)
            if m:
                n = float(m.group(2))
                spb = self.spb
                if spb is None:
                    spb = 0.5
                    self.aviso(f"{donde}: «{v}» sin BPM de la música; supuse 120 BPM")
                es_compas = m.group(1).lower().startswith("c")
                return round(self.pb + n * spb * (self.bpc if es_compas else 1), 4)
        return None

    def campo_num(self, d: dict, k: str, donde: str, minimo=None, entero=False, tiempo=False, estricto_min=False):
        """Convierte d[k] a número (si existe). Si no se puede, lo quita. Devuelve el valor o None."""
        if k not in d:
            return None
        v = d[k]
        x = self.tiempo(v, f"{donde}.{k}") if tiempo else self.num(v)
        if x is None:
            if v is not None:
                self.aviso(f"{donde}.{k}: «{str(v)[:40]}» no es un número; se quitó")
            d.pop(k)
            return None
        if minimo is not None and (x < minimo or (estricto_min and x <= minimo)):
            if estricto_min:
                self.aviso(f"{donde}.{k}: {x} no es válido (debe ser > {minimo}); se quitó")
                d.pop(k)
                return None
            x = minimo
        if entero:
            x = int(round(x))
        elif isinstance(v, int) and not isinstance(v, bool) and x == v:
            x = v
        d[k] = x
        return x

    def lista(self, v, donde: str) -> list:
        if v is None:
            return []
        if isinstance(v, list):
            return v
        if isinstance(v, (dict, str)):
            self.aviso(f"{donde}: debía ser una lista; se tomó como un solo elemento")
            return [v]
        self.aviso(f"{donde}: «{str(v)[:40]}» no es una lista; se ignoró")
        return []

    def desconocidas(self, d: dict, tipo: str, donde: str):
        conocidas = _props().get(tipo)
        if not conocidas:
            return
        for k in [k for k in list(d) if not k.startswith("_") and k not in conocidas]:
            nuevo = "_" + k
            while nuevo in d:
                nuevo = "_" + nuevo
            d[nuevo] = d.pop(k)
            self.aviso(f"{donde}: la clave «{k}» no existe en el formato; se guardó como «{nuevo}»")

    # ------------------------------------------------------------------ piezas
    def efectos(self, v, donde: str) -> list:
        out = []
        for i, e in enumerate(self.lista(v, donde)):
            d = f"{donde}[{i}]"
            if isinstance(e, str) and e.strip():
                out.append(e.strip())
                continue
            if not isinstance(e, dict):
                if e is not None:
                    self.aviso(f"{d}: efecto «{str(e)[:40]}» sin forma válida; se quitó")
                continue
            e = dict(e)
            if not e.get("efecto") and not e.get("preset"):
                if isinstance(e.get("tipo"), str) and e["tipo"].strip():
                    e["efecto"] = e.pop("tipo").strip()
                elif isinstance(e.get("nombre"), str) and e["nombre"].strip():
                    e["efecto"] = e.pop("nombre").strip()
                else:
                    self.aviso(f"{d}: efecto sin nombre («efecto» o «preset»); se quitó")
                    continue
            for k in ("desde", "hasta", "t"):
                self.campo_num(e, k, d, minimo=0.0, tiempo=True)
            for k in ("intensidad", "cada", "fuerza"):
                if k in e and not isinstance(e[k], (int, float)):
                    self.campo_num(e, k, d, minimo=0.0)
            out.append(e)
        return out

    def toma(self, t, donde: str):
        if not isinstance(t, dict):
            if t is not None:
                self.aviso(f"{donde}: toma «{str(t)[:40]}» sin forma válida; se quitó")
            return None
        t = dict(t)
        for k in ("inicio", "oscurecer", "shake", "intensidad"):
            self.campo_num(t, k, donde, minimo=0.0, tiempo=(k == "inicio"))
        self.campo_num(t, "velocidad", donde, minimo=0.0, estricto_min=True)
        dur = self.campo_num(t, "dur", donde)
        beats = self.campo_num(t, "beats", donde)
        if dur is not None and dur <= 0:
            t.pop("dur")
            dur = None
        if beats is not None and beats <= 0:
            t.pop("beats")
            beats = None
        if dur is None and beats is None:
            self.aviso(f"{donde}: toma sin duración válida (dur/beats > 0); se quitó")
            return None
        if "serie" in t:
            serie = []
            for j, it in enumerate(self.lista(t["serie"], f"{donde}.serie")):
                if isinstance(it, (list, tuple)) and len(it) >= 2 and isinstance(it[0], str):
                    ini = self.tiempo(it[1], f"{donde}.serie[{j}]")
                    if ini is not None:
                        serie.append([it[0], max(0.0, ini)])
                        continue
                elif isinstance(it, dict) and isinstance(it.get("fuente"), str):
                    ini = self.tiempo(it.get("inicio", 0), f"{donde}.serie[{j}]")
                    serie.append({**it, "inicio": max(0.0, ini if ini is not None else 0.0)})
                    continue
                self.aviso(f"{donde}.serie[{j}]: elemento sin [fuente, inicio]; se quitó")
            if not serie:
                self.aviso(f"{donde}: serie vacía; se quitó la toma")
                return None
            t["serie"] = serie
        elif not t.get("negro") and not isinstance(t.get("fuente"), str):
            if "fuente" in t:
                self.aviso(f"{donde}: fuente «{t.get('fuente')}» no válida; la toma queda en negro")
            else:
                self.aviso(f"{donde}: toma sin fuente; queda en negro")
            t.pop("fuente", None)
            t["negro"] = True
        if "efectos" in t:
            t["efectos"] = self.efectos(t["efectos"], f"{donde}.efectos")
            if not t["efectos"]:
                t.pop("efectos")
        self.desconocidas(t, "toma", donde)
        return t

    def grupos(self, tl, donde: str = "timeline") -> list:
        out = []
        if isinstance(tl, dict):
            tl = [tl]
        for i, g in enumerate(self.lista(tl, donde)):
            d = f"{donde}[{i}]"
            if isinstance(g, list):   # lista de tomas suelta
                g = {"tomas": g}
            if not isinstance(g, dict):
                if g is not None:
                    self.aviso(f"{d}: grupo «{str(g)[:40]}» sin forma válida; se quitó")
                continue
            g = dict(g)
            if "tomas" not in g and ("fuente" in g or "negro" in g):   # una toma sin grupo
                g = {"tomas": [g]}
            tomas = [x for j, t in enumerate(self.lista(g.get("tomas"), f"{d}.tomas"))
                     if (x := self.toma(t, f"{d}.tomas[{j}]")) is not None]
            if not tomas:
                self.aviso(f"{d}: grupo sin tomas válidas; se quitó")
                continue
            g["tomas"] = tomas
            tr = g.get("transicion")
            if isinstance(tr, dict):
                tr = dict(tr)
                if not isinstance(tr.get("tipo"), str) or not tr["tipo"].strip():
                    tr["tipo"] = "fade"
                    self.aviso(f"{d}.transicion: sin tipo; se usa fade")
                self.campo_num(tr, "dur", f"{d}.transicion", minimo=0.0)
                for k in [k for k in tr if k not in ("tipo", "dur")]:
                    tr.pop(k)
                g["transicion"] = tr
            elif tr is not None and not isinstance(tr, str):
                self.aviso(f"{d}.transicion: «{str(tr)[:40]}» no válida; se usa corte")
                g.pop("transicion")
            if "efectos" in g:
                g["efectos"] = self.efectos(g["efectos"], f"{d}.efectos")
                if not g["efectos"]:
                    g.pop("efectos")
            if "id" in g and not isinstance(g["id"], str):
                g["id"] = str(g["id"])
            self.desconocidas(g, "grupo", d)
            out.append(g)
        return out

    def t_escena(self, d: dict, k: str, donde: str):
        """Tiempo DENTRO de una escena: número >= 0 o "beat:N" (lo resuelve el compositor con la música del plan)."""
        if k not in d:
            return
        v = d[k]
        if isinstance(v, str) and _RE_BEAT.match(v) and v.strip().lower().startswith(("beat", "b")):
            d[k] = "beat:" + _RE_BEAT.match(v).group(2)
            return
        self.campo_num(d, k, donde, minimo=0.0)

    def guion(self, g, donde: str) -> dict:
        from videostudio.animacion.compositor import PRESETS
        if isinstance(g, list):
            g = next((x for x in g if isinstance(x, dict)), None) or {}
            self.aviso(f"{donde}: el guion era una lista; se usó el primer objeto")
        if isinstance(g, str):
            pr = next((p for p in PRESETS if p in g.lower()), "dialogo")
            self.aviso(f"{donde}: el guion era texto («{g[:40]}»); se usa el preset «{pr}»")
            g = {"preset": pr, "_descripcion": g}
        if not isinstance(g, dict):
            self.aviso(f"{donde}: guion sin forma válida; se usa una escena vacía")
            g = {}
        g = dict(g)
        if g.get("preset") is not None and g.get("preset") not in PRESETS:
            self.aviso(f"{donde}.preset: «{g['preset']}» no existe; se usa «dialogo»")
            g["preset"] = "dialogo"
        pjs = []
        for p in self.lista(g.get("personajes"), f"{donde}.personajes"):
            if isinstance(p, dict):
                p = dict(p)
                if "id" in p and not isinstance(p["id"], str):
                    p["id"] = str(p["id"])
                pjs.append(p)
            elif isinstance(p, (str, int, float)) and not isinstance(p, bool) and str(p).strip():
                pjs.append({"id": str(p).strip()})
        if "personajes" in g:
            g["personajes"] = pjs
        dlg = []
        for j, d in enumerate(self.lista(g.get("dialogos"), f"{donde}.dialogos")):
            if isinstance(d, (list, tuple)) and len(d) >= 2 and d[1] is not None and str(d[1]).strip():
                dlg.append([str(d[0])] + [str(d[1])] + ([str(d[2])] if len(d) > 2 and d[2] else []))
            elif isinstance(d, dict) and d.get("texto") is not None and str(d.get("texto")).strip():
                d = dict(d, texto=str(d["texto"]))
                if "quien" in d and not isinstance(d["quien"], str):
                    d["quien"] = str(d["quien"])
                self.t_escena(d, "t", f"{donde}.dialogos[{j}]")
                dlg.append(d)
            else:
                self.aviso(f"{donde}.dialogos[{j}]: diálogo sin quién y texto; se quitó")
        if "dialogos" in g:
            g["dialogos"] = dlg
        acc = []
        for j, a in enumerate(self.lista(g.get("acciones"), f"{donde}.acciones")):
            if isinstance(a, dict) and a.get("quien") is not None and str(a.get("quien")).strip():
                a = dict(a, quien=str(a["quien"]))
                self.campo_num(a, "dur", f"{donde}.acciones[{j}]", minimo=0.05)
                self.t_escena(a, "t", f"{donde}.acciones[{j}]")
                for k in ("escala", "rota"):
                    if k in a:
                        self.campo_num(a, k, f"{donde}.acciones[{j}]")
                acc.append(a)
            else:
                self.aviso(f"{donde}.acciones[{j}]: acción sin «quien»; se quitó")
        if "acciones" in g:
            g["acciones"] = acc
        efs = []
        for j, e in enumerate(self.lista(g.get("efectos"), f"{donde}.efectos")):
            if isinstance(e, str) and e.strip():
                efs.append(e.strip())
            elif isinstance(e, dict):
                e = dict(e)
                if not e.get("tipo") and isinstance(e.get("efecto"), str):
                    e["tipo"] = e.pop("efecto")
                if not isinstance(e.get("tipo"), str) or not e["tipo"].strip():
                    self.aviso(f"{donde}.efectos[{j}]: efecto sin «tipo»; se quitó")
                    continue
                for k in ("t", "hasta"):
                    self.t_escena(e, k, f"{donde}.efectos[{j}]")
                for k in ("ancho", "x", "y", "dur"):
                    if k in e:
                        self.campo_num(e, k, f"{donde}.efectos[{j}]")
                efs.append(e)
        if "efectos" in g:
            g["efectos"] = efs
        sons = []
        for j, s in enumerate(self.lista(g.get("sonidos"), f"{donde}.sonidos")):
            if isinstance(s, str) and s.strip():
                s = {"tipo": s.strip()}
            if isinstance(s, dict) and isinstance(s.get("tipo"), str):
                s = dict(s)
                self.t_escena(s, "t", f"{donde}.sonidos[{j}]")
                self.campo_num(s, "volumen", f"{donde}.sonidos[{j}]", minimo=0.0)
                sons.append(s)
        if "sonidos" in g:
            g["sonidos"] = sons
        cam = g.get("camara")
        if cam is not None and not isinstance(cam, str):
            if isinstance(cam, list):
                g["camara"] = [dict(k) for k in cam if isinstance(k, dict)]
                for k in g["camara"]:
                    for c in ("t", "zoom", "x", "y"):
                        if c == "t":
                            self.t_escena(k, c, f"{donde}.camara")
                        else:
                            self.campo_num(k, c, f"{donde}.camara")
                    if isinstance(k.get("a"), (int, float)) and not isinstance(k.get("a"), bool):
                        k["a"] = str(k["a"])
            else:
                self.aviso(f"{donde}.camara: «{str(cam)[:40]}» no válida; se usa fija")
                g["camara"] = "fija"
        for k in ("musica", "fondo", "estilo"):
            if k in g and g[k] is not None and not isinstance(g[k], str):
                self.aviso(f"{donde}.{k}: «{str(g[k])[:40]}» no es texto; se quitó")
                g.pop(k)
        t = g.get("titulo")
        if t is not None and not isinstance(t, (str, dict)):
            g["titulo"] = str(t)
        if isinstance(g.get("titulo"), dict) and "texto" in g["titulo"]:
            g["titulo"] = dict(g["titulo"], texto=str(g["titulo"]["texto"]))
        for k in ("dur", "inicio_dialogos", "desenfoque", "foco_x"):
            if k in g:
                self.campo_num(g, k, donde, minimo=0.0)
        return g

    def overlays(self, v, donde: str = "overlays") -> list:
        out = []
        for i, o in enumerate(self.lista(v, donde)):
            d = f"{donde}[{i}]"
            if not isinstance(o, dict):
                if o is not None:
                    self.aviso(f"{d}: overlay «{str(o)[:40]}» sin forma válida; se quitó")
                continue
            o = dict(o)
            if "texto" in o and not isinstance(o["texto"], str):
                if o["texto"] is None:
                    o.pop("texto")
                else:
                    o["texto"] = str(o["texto"])
            if "guion" in o:
                o["guion"] = self.guion(o["guion"], f"{d}.guion")
            if not any(k in o for k in ("texto", "imagen", "resplandor", "escena", "guion")):
                self.aviso(f"{d}: overlay sin texto, imagen, escena ni guion; se quitó")
                continue
            if isinstance(o.get("imagen"), (int, float)):
                o["imagen"] = str(o["imagen"])
            t_in = self.campo_num(o, "t_in", d, minimo=0.0, tiempo=True)
            if t_in is None:
                t_in = 0.0
                o["t_in"] = 0.0
                self.aviso(f"{d}: sin t_in; empieza en 0")
            to = o.get("t_out")
            if to is not None and to != "fin":
                x = self.tiempo(to, f"{d}.t_out")
                if x is None:
                    self.aviso(f"{d}.t_out: «{str(to)[:40]}» no se entiende; se usa t_in + 3 s")
                    x = t_in + 3.0
                if x <= t_in:
                    self.aviso(f"{d}.t_out ({x}) no es mayor que t_in ({t_in}); se usa t_in + 2 s")
                    x = t_in + 2.0
                o["t_out"] = x
            elif "t_out" not in o and "dur" in o:
                dd = self.num(o.get("dur"))
                o["t_out"] = t_in + (dd if dd and dd > 0 else 3.0)
            elif to is None and "t_out" in o:
                o.pop("t_out")
            for k, ent in (("tamano", True), ("ancho", True), ("pista", True)):
                self.campo_num(o, k, d, minimo=1 if k == "pista" else 1.0, entero=ent)
            for k in ("dy", "dx", "x", "margen", "separacion", "escala", "opacidad", "rotacion"):
                if k in o and not isinstance(o[k], (int, float)):
                    self.campo_num(o, k, d)
            if "id" in o and not isinstance(o["id"], str):
                o["id"] = str(o["id"])
            self.desconocidas(o, "overlay", d)
            out.append(o)
        return out

    def sfx(self, v, donde: str = "sfx") -> list:
        out = []
        for i, s in enumerate(self.lista(v, donde)):
            d = f"{donde}[{i}]"
            if isinstance(s, str):
                self.aviso(f"{d}: sonido «{s[:40]}» sin tiempo; se quitó")
                continue
            if not isinstance(s, dict):
                if s is not None:
                    self.aviso(f"{d}: sonido sin forma válida; se quitó")
                continue
            s = dict(s)
            t = self.campo_num(s, "t", d, minimo=0.0, tiempo=True)
            if t is None:
                self.aviso(f"{d}: sonido sin «t»; se quitó")
                continue
            arch = s.get("archivo")
            if not (isinstance(arch, str) and arch.strip()):
                s.pop("archivo", None)
                arch = None
            elif os.path.isabs(os.path.expandvars(arch)) and not os.path.isfile(os.path.expandvars(arch)):
                self.aviso(f"{d}: no existe el sonido «{arch}»; se quitó" + (" (queda su «tipo»)" if s.get("tipo") else ""))
                s.pop("archivo", None)
                arch = None
            tipo = s.get("tipo")
            if tipo is not None:
                tn = str(tipo).strip().lower()
                tn = ALIAS_SFX.get(tn, tn)
                if tn not in TIPOS_SFX:
                    if arch:
                        s.pop("tipo")
                    else:
                        self.aviso(f"{d}: tipo «{tipo}» no existe (hay {', '.join(TIPOS_SFX)}); se usa «hit»")
                        tn = "hit"
                if tn in TIPOS_SFX and ("tipo" in s):
                    s["tipo"] = tn
            if not arch and not s.get("tipo"):
                self.aviso(f"{d}: sonido sin «tipo» ni «archivo»; se quitó")
                continue
            self.campo_num(s, "volumen", d, minimo=0.0)
            self.desconocidas(s, "sfx", d)
            out.append(s)
        return out

    def flashes(self, v, donde: str = "flashes") -> list:
        out = []
        for i, f in enumerate(self.lista(v, donde)):
            d = f"{donde}[{i}]"
            if not isinstance(f, dict):
                if f is not None:
                    self.aviso(f"{d}: flash sin forma válida; se quitó")
                continue
            f = dict(f)
            if "t" in f:
                if self.campo_num(f, "t", d, minimo=0.0, tiempo=True) is None:
                    continue
                for k in ("desde", "hasta", "cada"):
                    f.pop(k, None)
            else:
                ok = all(self.campo_num(f, k, d, minimo=0.0, tiempo=(k != "cada")) is not None
                         for k in ("desde", "hasta", "cada"))
                if not ok or f["cada"] <= 0 or f["hasta"] < f["desde"]:
                    self.aviso(f"{d}: serie de flashes sin desde/hasta/cada válidos; se quitó")
                    continue
            self.campo_num(f, "intensidad", d, minimo=0.0)
            if "intensidad" in f:
                f["intensidad"] = min(2.0, f["intensidad"])
            self.campo_num(f, "dur", d, minimo=0.0, estricto_min=True)
            self.desconocidas(f, "flash", d)
            out.append(f)
        return out

    def clips(self, v, donde: str = "clips") -> list:
        out = []
        for i, c in enumerate(self.lista(v, donde)):
            d = f"{donde}[{i}]"
            if not isinstance(c, dict):
                if c is not None:
                    self.aviso(f"{d}: clip sin forma válida; se quitó")
                continue
            c = dict(c)
            tipo = c.get("tipo", "video")
            if tipo not in TIPOS_CLIP:
                self.aviso(f"{d}.tipo: «{tipo}» no existe; se usa video")
                c["tipo"] = tipo = "video"
            self.campo_num(c, "pista", d, minimo=1, entero=True)
            c.setdefault("pista", 1)
            en = self.campo_num(c, "en", d, minimo=0.0, tiempo=True)
            if en is None:
                c["en"] = 0.0
            self.campo_num(c, "inicio", d, minimo=0.0, tiempo=True)
            dur = self.campo_num(c, "dur", d)
            if dur is None or dur <= 0:
                self.aviso(f"{d}: clip sin duración válida; se quitó")
                continue
            self.campo_num(c, "velocidad", d, minimo=0.0, estricto_min=True)
            self.campo_num(c, "escala", d, minimo=0.0, estricto_min=True)
            for k in ("x", "y", "rotacion", "fade_in", "fade_out", "volumen"):
                if k in c and not isinstance(c[k], (int, float)):
                    self.campo_num(c, k, d)
            if "opacidad" in c:
                op = self.campo_num(c, "opacidad", d, minimo=0.0)
                if op is not None:
                    c["opacidad"] = min(1.0, op)
            if tipo == "secuencia" and not isinstance(c.get("secuencia"), str):
                self.aviso(f"{d}: clip de secuencia sin «secuencia»; se quitó")
                continue
            if tipo not in ("ajuste", "secuencia") and not isinstance(c.get("fuente"), str):
                self.aviso(f"{d}: clip sin «fuente»; se quitó")
                continue
            if "fusion" in c and c["fusion"] not in FUSIONES:
                self.aviso(f"{d}.fusion: «{c['fusion']}» no existe; se usa normal")
                c.pop("fusion")
            if "mascaras" in c:
                ms = []
                for m in self.lista(c["mascaras"], f"{d}.mascaras"):
                    if not isinstance(m, dict):
                        continue
                    m = dict(m)
                    if m.get("tipo") not in ("rect", "elipse", "pluma"):
                        m["tipo"] = "rect"
                    if m["tipo"] == "pluma":
                        pts = [p for p in (m.get("puntos") or []) if isinstance(p, (list, tuple)) and len(p) == 2
                               and all(self.num(x) is not None for x in p)]
                        if len(pts) < 3:
                            self.aviso(f"{d}.mascaras: pluma con menos de 3 puntos; se quitó")
                            continue
                        m["puntos"] = [[self.num(p[0]), self.num(p[1])] for p in pts]
                    else:
                        for k, dv in (("x", 0.0), ("y", 0.0), ("w", 1.0), ("h", 1.0)):
                            x = self.num(m.get(k))
                            m[k] = dv if x is None else x
                    ms.append(m)
                c["mascaras"] = ms
                if not ms:
                    c.pop("mascaras")
            if "id" in c and not isinstance(c["id"], str):
                c["id"] = str(c["id"])
            self.desconocidas(c, "clip", d)
            out.append(c)
        return out

    def musica(self, m, donde: str = "musica"):
        if not isinstance(m, dict):
            if m is not None:
                self.aviso(f"{donde}: sin forma válida; se quitó")
            return None
        m = dict(m)
        self.campo_num(m, "bpm", donde, minimo=0.0, estricto_min=True)
        self.campo_num(m, "primer_beat", donde, minimo=0.0)
        self.campo_num(m, "beats_por_compas", donde, minimo=1, entero=True)
        self.campo_num(m, "volumen", donde, minimo=0.0)
        if "tramos" in m:
            trs = []
            for j, tr in enumerate(self.lista(m["tramos"], f"{donde}.tramos")):
                if not isinstance(tr, dict):
                    continue
                tr = dict(tr)
                for k in ("desde", "hasta", "compas_desde", "compas_hasta", "en", "en_compas", "crossfade",
                          "fade_in", "fade_out"):
                    self.campo_num(tr, k, f"{donde}.tramos[{j}]", minimo=0.0)
                trs.append(tr)
            m["tramos"] = trs
        self.desconocidas(m, "musica", donde)
        return m


def normalizar_plan(plan, analisis: dict | None = None) -> tuple[dict, list[str]]:
    """Devuelve (plan_normalizado, avisos). No modifica el original."""
    if isinstance(plan, str):
        try:
            plan = json.loads(plan)
        except ValueError:
            raise ValueError("La IA no entregó un plan válido: se esperaba un objeto JSON y llegó texto. "
                             "Pide el video de nuevo.") from None
    if isinstance(plan, list) and len(plan) == 1 and isinstance(plan[0], dict):
        plan = plan[0]
    if not isinstance(plan, dict):
        raise ValueError("La IA no entregó un plan válido (se esperaba un objeto JSON con «timeline»). "
                         "Pide el video de nuevo.")
    plan = copy.deepcopy(plan)
    n = _N(plan, analisis)
    if isinstance(plan.get("formato"), str):
        plan["formato"] = _legado.formato(plan["formato"])          # planes guardados con el nombre de antes
    if plan.get("formato") != "deveyes/plan@1":
        if "formato" in plan and plan["formato"] not in (None, ""):
            n.aviso(f"formato «{plan['formato']}» corregido a deveyes/plan@1")
        plan["formato"] = "deveyes/plan@1"
    pr = plan.get("proyecto")
    if not isinstance(pr, dict):
        if pr is not None:
            n.aviso("proyecto: sin forma válida; se usan los valores por defecto")
        pr = {}
    for k in ("ancho", "alto", "fps"):
        n.campo_num(pr, k, "proyecto", minimo=16 if k != "fps" else 1, entero=True)
    n.campo_num(pr, "duracion", "proyecto", minimo=0.0, estricto_min=True)
    for k in ("fundido_entrada", "fundido_salida"):
        n.campo_num(pr, k, "proyecto", minimo=0.0)
    for k in ("letterbox", "marca_agua", "look", "codificacion", "posiciones"):
        if k in pr and pr[k] is not None and not isinstance(pr[k], dict):
            n.aviso(f"proyecto.{k}: sin forma válida; se quitó")
            pr.pop(k)
    n.desconocidas(pr, "proyecto", "proyecto")
    plan["proyecto"] = pr
    fu = plan.get("fuentes")
    if not isinstance(fu, dict):
        if fu is not None:
            n.aviso("fuentes: sin forma válida; se completan desde los medios del proyecto")
        fu = {}
    plan["fuentes"] = {str(k): v for k, v in fu.items() if isinstance(v, (str, dict))}
    for k in ("colores", "tipografias", "estilos", "voz", "mezcla", "ritmo", "secuencia", "area_trabajo"):
        if k in plan and not isinstance(plan[k], dict):
            if plan[k] is not None:
                n.aviso(f"{k}: sin forma válida; se quitó")
            plan.pop(k)
    if "musica" in plan:
        m = n.musica(plan["musica"])
        if m is None:
            plan.pop("musica")
        else:
            plan["musica"] = m
    if "timeline" not in plan:
        n.aviso("el plan no traía «timeline»")
    plan["timeline"] = n.grupos(plan.get("timeline"))
    for k, fn in (("overlays", n.overlays), ("sfx", n.sfx), ("flashes", n.flashes), ("clips", n.clips)):
        if k in plan:
            v = fn(plan[k])
            if v or plan[k] not in (None, []):
                plan[k] = v
            else:
                plan.pop(k)
    if "efectos" in plan:
        plan["efectos"] = n.efectos(plan["efectos"], "efectos")
        if not plan["efectos"]:
            plan.pop("efectos")
    if "marcadores" in plan:
        plan["marcadores"] = [m for m in n.lista(plan["marcadores"], "marcadores")
                              if isinstance(m, dict) and n.campo_num(m, "t", "marcadores", minimo=0.0) is not None]
    if "secuencias" in plan:
        secs = []
        for j, s in enumerate(n.lista(plan["secuencias"], "secuencias")):
            if not isinstance(s, dict) or not s.get("id"):
                n.aviso(f"secuencias[{j}]: sin «id»; se quitó")
                continue
            s = dict(s, id=str(s["id"]))
            if "timeline" in s:
                s["timeline"] = n.grupos(s["timeline"], f"secuencias[{j}].timeline")
            for k, fn in (("overlays", n.overlays), ("clips", n.clips), ("sfx", n.sfx)):
                if k in s:
                    s[k] = fn(s[k], f"secuencias[{j}].{k}")
            secs.append(s)
        plan["secuencias"] = secs
    if "titulo" in plan and not isinstance(plan["titulo"], str):
        plan["titulo"] = str(plan["titulo"]) if plan["titulo"] is not None else ""
    n.desconocidas(plan, "plan", "plan")
    return plan, n.avisos
