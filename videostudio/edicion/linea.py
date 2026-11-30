# -*- coding: utf-8 -*-
"""Línea de SALIDA (deveyes-linea/1) derivada del `timeline` + las palabras de cada medio, y mapa fuente <-> salida.

    from videostudio.edicion import linea_salida, mapa
    ln = linea_salida(plan_raw, base_dir)           # Linea | None (sin timeline); escribe <proyecto>/ia/linea.json
    ln.palabra("A", 12)                              # {"k","p","t0","t1","medio","i","toma","hablante","clave"}
    mp = mapa(plan_raw)
    mp.a_salida("A", 12.3)                           # s de salida (None si ese instante quedó fuera del corte)
    mp.a_fuente(4.2)                                 # ("A", 12.3) | None (negro)

Reglas de tiempo (las de engine/plan.py y engine/video.py): cada toma empieza en la suma de las duraciones nominales
anteriores (las transiciones entre grupos alargan la toma anterior por debajo y no corren nada); una toma usa la fuente
de `inicio` a `inicio + dur·velocidad` (rampa: v1 hasta `cambio`, luego v2; congelar: un solo cuadro). Solo entran
palabras que se OYEN: tomas sin congelar, sin rampa, a velocidad 1 (o con `voz.velocidad = "atempo"`) y sin
`"voz": false`. Una palabra entra si su centro cae dentro de la toma; sus tiempos se recortan al borde de la toma.
"""
from __future__ import annotations

import bisect
import copy
import glob
import hashlib
import json
import os
from dataclasses import dataclass, field

from ._util import carpeta_ia, clave, escribir_json, id_archivo, leer_json, r3, ruta_fuente

FORMATO = "deveyes-linea/1"
TIPOS_CLAVE = {"golpe", "remate", "clave"}
SILENCIO_SALIDA = 0.25


@dataclass
class Linea:
    """Línea de salida (deveyes-linea/1): palabras en tiempo de SALIDA, cortes, tomas y silencios."""
    fps: int = 30
    dur: float = 0.0
    palabras: list = field(default_factory=list)   # [{"k","p","t0","t1","medio","i","toma","hablante","clave"}]
    cortes: list = field(default_factory=list)     # [t] de salida entre tomas
    tomas: list = field(default_factory=list)      # [{"ref","t0","t1","medio","ss","vel"}]
    silencios: list = field(default_factory=list)  # [[a, b]] de salida sin palabras (>= 0.25 s)
    avisos: list = field(default_factory=list)
    base_dir: str | None = None                    # (no se guarda) para resolver eventos de acción

    def a_dict(self) -> dict:
        return {"formato": FORMATO, "fps": self.fps, "dur": self.dur, "palabras": self.palabras,
                "cortes": self.cortes, "tomas": self.tomas, "silencios": self.silencios}

    @classmethod
    def desde_dict(cls, d: dict, base_dir: str | None = None) -> "Linea":
        return cls(fps=int(d.get("fps") or 30), dur=float(d.get("dur") or 0.0), palabras=list(d.get("palabras") or []),
                   cortes=list(d.get("cortes") or []), tomas=list(d.get("tomas") or []),
                   silencios=list(d.get("silencios") or []), base_dir=base_dir)

    def huella(self) -> str:
        s = json.dumps(self.a_dict(), sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]

    def palabra(self, medio: str, i: int) -> dict | None:
        """Primera aparición en la salida de la palabra `i` del medio (None si quedó fuera del corte)."""
        idx = self.__dict__.get("_idx")
        if idx is None:
            idx = {}
            for w in self.palabras:
                idx.setdefault((str(w.get("medio")), int(w.get("i", -1))), w)
                if w.get("medio_palabras"):      # el alias de ia/palabras, si el plan usa otro para el archivo
                    idx.setdefault((str(w["medio_palabras"]), int(w.get("i", -1))), w)
            self.__dict__["_idx"] = idx
        return idx.get((str(medio), int(i)))

    def en(self, t0: float, t1: float) -> list:
        """Palabras que se cruzan con [t0, t1] (s de salida)."""
        return [w for w in self.palabras if w["t1"] > t0 and w["t0"] < t1]

    def toma(self, ref: str) -> dict | None:
        for t in self.tomas:
            if t.get("ref") == ref:
                return t
        return None


# ---------------------------------------------------------------------------------------------- tomas del plan
def _tomas_grupo(g: dict) -> list:
    out = []
    for t in g.get("tomas") or []:
        if not isinstance(t, dict):
            continue
        if "serie" in t:
            comun = {k: v for k, v in t.items() if k != "serie"}
            for it in t.get("serie") or []:
                a, ini = (it[0], it[1]) if isinstance(it, list) else (it.get("fuente"), it.get("inicio"))
                out.append({**comun, "fuente": a, "inicio": ini})
        else:
            out.append(t)
    return out


def tomas_de_plan(plan_raw: dict) -> list:
    """Tomas en orden de salida: [{"ref","gi","ti","t0","t1","d","medio","ss","vel","rampa","congelar","negro",
    "voz"}]. `ref` = «<id del grupo>.t<k>» (id por defecto «g<n>», como engine/plan.py)."""
    bpm = ((plan_raw or {}).get("musica") or {}).get("bpm")
    sb = 60.0 / float(bpm) if bpm else None
    out, t = [], 0.0
    for gi, g in enumerate((plan_raw or {}).get("timeline") or []):
        if not isinstance(g, dict):
            continue
        gid = str(g.get("id") or f"g{gi}")
        for ti, tm in enumerate(_tomas_grupo(g)):
            if "dur" in tm:
                d = float(tm["dur"])
            elif "beats" in tm and sb:
                d = float(tm["beats"]) * sb
            else:
                continue
            if d <= 0:
                continue
            negro = bool(tm.get("negro")) or "fuente" not in tm
            r = tm.get("rampa")
            rampa = (float(r["v1"]), float(r["v2"]), float(r["cambio"])) if isinstance(r, dict) else None
            out.append({"ref": f"{gid}.t{ti}", "gi": gi, "ti": ti, "grupo": gid, "t0": t, "t1": t + d, "d": d,
                        "medio": None if negro else str(tm.get("fuente")), "ss": float(tm.get("inicio") or 0.0),
                        "vel": float(tm.get("velocidad", 1.0) or 1.0), "rampa": rampa,
                        "congelar": bool(tm.get("congelar")), "negro": negro, "voz": tm.get("voz", True)})
            t += d
    return out


def _avance(tm: dict, u: float) -> float:
    """Segundos de fuente avanzados a `u` s de salida dentro de la toma."""
    if tm["congelar"]:
        return 0.0
    if tm["rampa"]:
        v1, v2, c = tm["rampa"]
        return v1 * u if u < c else v1 * c + v2 * (u - c)
    return tm["vel"] * u


def _retroceso(tm: dict, s: float) -> float | None:
    """Inverso de _avance: s de fuente avanzados -> s de salida dentro de la toma."""
    if tm["congelar"]:
        return None
    if tm["rampa"]:
        v1, v2, c = tm["rampa"]
        if v1 <= 0 or v2 <= 0:
            return None
        return s / v1 if s < v1 * c else c + (s - v1 * c) / v2
    return s / tm["vel"] if tm["vel"] > 0 else None


class Mapa:
    """Fuente <-> salida de un plan (puro: no lee archivos salvo para comparar rutas si se da `base_dir`)."""

    def __init__(self, plan_raw: dict, base_dir: str | None = None):
        self.plan = plan_raw or {}
        self.base_dir = base_dir
        self.tomas = tomas_de_plan(self.plan)
        self._rutas: dict = {}

    def _ruta(self, alias):
        if alias not in self._rutas:
            r = ruta_fuente(self.plan, alias, self.base_dir) if alias else None
            self._rutas[alias] = os.path.normcase(r) if r else None
        return self._rutas[alias]

    def mismo_medio(self, a, b) -> bool:
        if a is None or b is None:
            return False
        if str(a) == str(b):
            return True
        ra, rb = self._ruta(str(a)), self._ruta(str(b))
        return bool(ra and rb and ra == rb)

    def a_salida(self, medio: str, t_fuente: float) -> float | None:
        """Primer instante de salida donde se ve/oye `t_fuente` del medio; None si quedó fuera del corte."""
        t = float(t_fuente)
        for tm in self.tomas:
            if tm["negro"] or not self.mismo_medio(tm["medio"], medio):
                continue
            if tm["congelar"]:
                if abs(t - tm["ss"]) < 1e-6:
                    return tm["t0"]
                continue
            usa = _avance(tm, tm["d"])
            if tm["ss"] - 1e-6 <= t <= tm["ss"] + usa + 1e-6:
                u = _retroceso(tm, max(0.0, t - tm["ss"]))
                if u is not None:
                    return round(tm["t0"] + min(u, tm["d"]), 6)
        return None

    def a_fuente(self, t_salida: float) -> tuple | None:
        """(medio, t de fuente) de un instante de salida; None si es negro o está fuera del video."""
        t = float(t_salida)
        for k, tm in enumerate(self.tomas):
            ultima = k == len(self.tomas) - 1
            if tm["t0"] - 1e-9 <= t < tm["t1"] or (ultima and abs(t - tm["t1"]) < 1e-6):
                if tm["negro"]:
                    return None
                return tm["medio"], round(tm["ss"] + _avance(tm, t - tm["t0"]), 6)
        return None


def mapa(plan_raw: dict, base_dir: str | None = None) -> Mapa:
    return Mapa(plan_raw, base_dir)


# ---------------------------------------------------------------------------------------------- palabras
def palabras_del_proyecto(base_dir: str) -> dict:
    """{alias: doc deveyes-palabras/1} de <proyecto>/ia/palabras/*.json (el alias es el `medio` del documento)."""
    out = {}
    d = os.path.join(carpeta_ia(base_dir), "palabras")
    for f in sorted(glob.glob(os.path.join(d, "*.json"))):
        doc = leer_json(f)
        if isinstance(doc, dict) and isinstance(doc.get("palabras"), list):
            out[str(doc.get("medio") or os.path.splitext(os.path.basename(f))[0])] = doc
    return out


def _doc_de(medio: str, docs: dict, plan_raw: dict, base_dir: str, proy: str):
    if medio in docs:
        return docs[medio], medio
    r = ruta_fuente(plan_raw, medio, base_dir)
    if not r:
        return None, None
    r = os.path.normcase(r)
    for alias, doc in docs.items():
        dr = doc.get("ruta")
        if not dr:
            continue
        dr = dr if os.path.isabs(dr) else os.path.join(proy, dr)
        if os.path.normcase(os.path.normpath(dr)) == r:
            return doc, alias
    return None, None


def _claves(plan_raw: dict) -> set:
    """(medio, i) marcados como palabra clave: `edicion.claves` + palabras ancla de cues golpe/remate/clave."""
    out = set()
    ed = plan_raw.get("edicion") if isinstance(plan_raw.get("edicion"), dict) else {}
    medio = ed.get("medio")
    for c in ed.get("claves") or []:
        if isinstance(c, int) and medio:
            out.add((str(medio), c))
        elif isinstance(c, dict) and "medio" in c and isinstance(c.get("i"), int):
            out.add((str(c["medio"]), c["i"]))
    for c in plan_raw.get("cues") or []:
        if isinstance(c, dict) and isinstance(c.get("palabra"), dict) and str(c.get("tipo")) in TIPOS_CLAVE:
            p = c["palabra"]
            if "medio" in p and isinstance(p.get("i"), int):
                out.add((str(p["medio"]), p["i"]))
    return out


def construir(plan_raw: dict, base_dir: str, docs: dict | None = None) -> Linea:
    """Linea sin caché ni archivos escritos (docs = {alias: deveyes-palabras/1}; None = los del proyecto)."""
    base_dir = os.path.abspath(base_dir or ".")
    proy = os.path.dirname(carpeta_ia(base_dir))
    docs = palabras_del_proyecto(base_dir) if docs is None else docs
    fps = int(((plan_raw.get("proyecto") or {}).get("fps")) or 30)
    atempo = ((plan_raw.get("voz") or {}).get("velocidad")) == "atempo"
    claves = _claves(plan_raw)
    tomas = tomas_de_plan(plan_raw)
    ln = Linea(fps=fps, base_dir=base_dir)
    ln.dur = r3(tomas[-1]["t1"]) if tomas else 0.0
    sin_doc = set()
    for tm in tomas:
        ln.tomas.append({"ref": tm["ref"], "t0": r3(tm["t0"]), "t1": r3(tm["t1"]), "medio": tm["medio"],
                         "ss": r3(tm["ss"]), "vel": tm["vel"], **({"negro": True} if tm["negro"] else {}),
                         **({"congelar": True} if tm["congelar"] else {}), **({"rampa": list(tm["rampa"])}
                                                                            if tm["rampa"] else {})})
        if tm["negro"] or tm["congelar"] or tm["voz"] is False or tm["rampa"]:
            continue
        if abs(tm["vel"] - 1.0) > 1e-6 and not atempo:
            continue
        doc, alias = _doc_de(tm["medio"], docs, plan_raw, base_dir, proy)
        if doc is None:
            sin_doc.add(tm["medio"])
            continue
        pal = doc.get("palabras") or []
        centros = [(w["a"] + w["b"]) / 2 for w in pal]
        fin = tm["ss"] + _avance(tm, tm["d"])
        j = bisect.bisect_left(centros, tm["ss"])
        while j < len(pal) and centros[j] < fin:
            w = pal[j]
            j += 1
            u0 = _retroceso(tm, max(w["a"], tm["ss"]) - tm["ss"])
            u1 = _retroceso(tm, min(w["b"], fin) - tm["ss"])
            if u0 is None or u1 is None:
                continue
            t0, t1 = tm["t0"] + u0, tm["t0"] + min(u1, tm["d"])
            ln.palabras.append({"k": len(ln.palabras), "p": w["p"], "t0": r3(t0), "t1": r3(max(t1, t0)),
                                "medio": tm["medio"], "i": int(w["i"]), "toma": tm["ref"],
                                "hablante": w.get("hablante", "h1"),
                                "clave": (tm["medio"], int(w["i"])) in claves or (alias, int(w["i"])) in claves,
                                **({"medio_palabras": alias} if alias != tm["medio"] else {})})
    ln.cortes = [r3(t["t1"]) for t in tomas[:-1]]
    ult = 0.0
    for w in ln.palabras:
        if w["t0"] - ult >= SILENCIO_SALIDA:
            ln.silencios.append([r3(ult), r3(w["t0"])])
        ult = max(ult, w["t1"])
    if ln.dur - ult >= SILENCIO_SALIDA:
        ln.silencios.append([r3(ult), r3(ln.dur)])
    for m in sorted(x for x in sin_doc if x):
        ln.avisos.append(f"el medio '{m}' no tiene palabras (ia/palabras/{m}.json): sus tomas no aportan palabras")
    return ln


_CACHE: dict = {}


def linea_salida(plan_raw: dict, base_dir: str, *, escribir: bool = True) -> Linea | None:
    """Linea de salida del plan (None si no hay timeline). Cacheada por hash del timeline, las fuentes, los cues y
    los archivos de palabras; escribe `<proyecto>/ia/linea.json` si cambió."""
    if not isinstance(plan_raw, dict) or not plan_raw.get("timeline"):
        return None
    base_dir = os.path.abspath(base_dir or ".")
    d = os.path.join(carpeta_ia(base_dir), "palabras")
    ids = [id_archivo(f) for f in sorted(glob.glob(os.path.join(d, "*.json")))]
    k = clave("linea", base_dir, plan_raw.get("timeline"), plan_raw.get("fuentes"), plan_raw.get("cues"),
              (plan_raw.get("edicion") or {}).get("claves") if isinstance(plan_raw.get("edicion"), dict) else None,
              (plan_raw.get("musica") or {}).get("bpm"), (plan_raw.get("voz") or {}).get("velocidad"),
              (plan_raw.get("proyecto") or {}).get("fps"), ids)
    ln = _CACHE.get(k)
    if ln is None:
        ln = construir(plan_raw, base_dir)
        if len(_CACHE) > 32:
            _CACHE.clear()
        _CACHE[k] = ln
    ln = copy.copy(ln)
    ln.palabras, ln.tomas, ln.avisos = list(ln.palabras), list(ln.tomas), list(ln.avisos)
    if escribir:
        ruta = os.path.join(carpeta_ia(base_dir), "linea.json")
        h = ln.huella()
        viejo = leer_json(ruta) or {}
        if viejo.get("huella") != h:
            try:
                escribir_json(ruta, {**ln.a_dict(), "huella": h})
            except OSError as e:   # sin permiso de escritura: la línea se usa igual
                ln.avisos.append(f"no se pudo escribir ia/linea.json: {e}")
    return ln
