# -*- coding: utf-8 -*-
"""`plan.edicion` (rangos de palabras a conservar) -> `plan.timeline` (tomas con cortes finos).

    from videostudio.edicion import expandir, validar
    errores = validar(plan["edicion"], "plan.edicion")
    avisos = []
    plan2 = expandir(plan, base_dir, avisos=avisos)     # si hay `edicion` y no hay `timeline` (o viene vacío)

Formato de `edicion` (todo opcional salvo `medio` cuando `conservar` usa índices sueltos):
    {"medio": "A",                         alias de `fuentes` cuyas palabras están en ia/palabras/A.json
     "conservar": [[0, 41], [55, 120],     rangos de palabras (índices i, inclusivos), EN EL ORDEN de la salida
                   {"medio": "B", "i": [3, 20]}, {"medio": "C", "t": [2.0, 6.5]}],   otro medio / por tiempo
     "quitar": [[30, 33]],                 palabras a quitar aunque estén en `conservar`
     "quitar_muletillas": true,            «eh», «este…», «o sea» (las de ia/palabras/*.json)
     "silencio_max": 0.30,                 silencios más largos se recortan (quedan cola + cabeza)
     "mejores_tomas": "auto",              frase repetida -> se queda la de mejor prob media (y energía)
     "pegar_a_planos": true,               un corte a <= 0.12 s de un cambio de plano se pega a él
     "cola": 0.10, "cola_punto": 0.16, "cabeza": 0.07,   márgenes (s) alrededor de las palabras
     "claves": [12, 40],                   palabras clave (karaoke resaltado)
     "toma": {"cuadro": {...}},            plantilla que se copia a cada toma generada
     "grupo": "g0"}                        id del grupo del timeline generado

Reglas de corte (técnica de la entrevista, docs/aprendizajes/tecnica-trailer-entrevista.md §3.2):
  - un corte va SIEMPRE en el hueco entre dos palabras [b_k, a_k+1] (nunca dentro); dentro del hueco, cola/cabeza,
    se respeta la voz que siga sonando (energía), en un hueco angosto el mínimo de energía, y al final el cruce por
    cero más cercano (±5 ms);
  - un corte a <= 0.12 s de un cambio de plano (scdet) se pega al cambio si sigue en el hueco (sin astilla de plano);
  - astillas: ninguna toma ni hueco quitado < 0.12 s (se alarga en los huecos, se une o, si no hay remedio, se
    conserva la muletilla pegada y se avisa);
  - silencios > `silencio_max` se recortan solo si lo quitado es >= 0.15 s.
"""
from __future__ import annotations

import copy
import difflib
import os

from . import analisis as an
from ._util import r3, ruta_fuente, termina_frase

DEFECTOS = {"quitar_muletillas": True, "silencio_max": 0.30, "mejores_tomas": "auto", "pegar_a_planos": True,
            "cola": 0.10, "cola_punto": 0.16, "cabeza": 0.07}
ASTILLA = 0.12
MIN_QUITAR = 0.15
PEGAR = 0.12
CLAVES = {"medio", "conservar", "quitar", "quitar_muletillas", "silencio_max", "mejores_tomas", "pegar_a_planos",
          "cola", "cola_punto", "cabeza", "claves", "toma", "grupo", "resultado", "nota"}


# ---------------------------------------------------------------------------------------------- validar
def _es_num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _es_ent(x) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


def _validar_rango(it, donde: str, medio_def, err: list):
    if isinstance(it, list):
        if len(it) != 2 or not all(_es_ent(v) for v in it) or it[0] < 0 or it[1] < it[0]:
            err.append(f"{donde}: un rango de palabras es [i0, i1] con enteros 0 <= i0 <= i1 (tiene {it!r})")
        elif not medio_def:
            err.append(f"{donde}: un rango suelto necesita 'medio' en edicion (o usa {{\"medio\": ..., \"i\": [...]}})")
        return
    if not isinstance(it, dict):
        err.append(f"{donde}: debe ser [i0, i1] o {{\"medio\", \"i\": [i0, i1]}} o {{\"medio\", \"t\": [a, b]}}")
        return
    if not isinstance(it.get("medio", medio_def), str):
        err.append(f"{donde}.medio: falta el alias del medio")
    if ("i" in it) == ("t" in it):
        err.append(f"{donde}: usa 'i' (índices de palabra) o 't' (segundos de fuente), uno de los dos")
    elif "i" in it:
        v = it["i"]
        if not (isinstance(v, list) and len(v) == 2 and all(_es_ent(x) for x in v) and 0 <= v[0] <= v[1]):
            err.append(f"{donde}.i: debe ser [i0, i1] con enteros 0 <= i0 <= i1")
    else:
        v = it["t"]
        if not (isinstance(v, list) and len(v) == 2 and all(_es_num(x) for x in v) and 0 <= v[0] < v[1]):
            err.append(f"{donde}.t: debe ser [a, b] en segundos con 0 <= a < b")


def validar(spec, donde: str = "plan.edicion") -> list[str]:
    """Errores (en español) de un bloque `edicion`."""
    if spec is None:
        return []
    if not isinstance(spec, dict):
        return [f"{donde}: debe ser un objeto"]
    err = []
    for k in spec:
        if k not in CLAVES:
            sug = difflib.get_close_matches(k, sorted(CLAVES), n=1)
            err.append(f"{donde}.{k}: clave desconocida" + (f" (¿quisiste decir '{sug[0]}'?)" if sug else ""))
    medio = spec.get("medio")
    if medio is not None and not (isinstance(medio, str) and medio):
        err.append(f"{donde}.medio: debe ser el alias de una fuente (texto)")
    for lista in ("conservar", "quitar"):
        v = spec.get(lista)
        if v is None:
            continue
        if not isinstance(v, list):
            err.append(f"{donde}.{lista}: debe ser una lista de rangos")
            continue
        for j, it in enumerate(v):
            _validar_rango(it, f"{donde}.{lista}[{j}]", medio, err)
    if spec.get("conservar") is None and not medio:
        err.append(f"{donde}: falta 'medio' (o 'conservar' con el medio de cada rango)")
    for k in ("quitar_muletillas", "pegar_a_planos"):
        if k in spec and not isinstance(spec[k], bool):
            err.append(f"{donde}.{k}: debe ser true o false")
    if "mejores_tomas" in spec and spec["mejores_tomas"] not in ("auto", True, False):
        err.append(f"{donde}.mejores_tomas: debe ser \"auto\" o false")
    for k, (lo, hi) in {"silencio_max": (0.05, 10.0), "cola": (0.0, 1.0), "cola_punto": (0.0, 1.0),
                        "cabeza": (0.0, 1.0)}.items():
        if k in spec and (not _es_num(spec[k]) or not lo <= spec[k] <= hi):
            err.append(f"{donde}.{k}: debe ser un número entre {lo:g} y {hi:g} (s)")
    if "claves" in spec:
        c = spec["claves"]
        if not isinstance(c, list) or not all(_es_ent(x) or (isinstance(x, dict) and _es_ent(x.get("i"))) for x in c):
            err.append(f"{donde}.claves: lista de índices de palabra (o {{\"medio\", \"i\"}})")
    if "toma" in spec:
        if not isinstance(spec["toma"], dict):
            err.append(f"{donde}.toma: debe ser un objeto (plantilla de cada toma)")
        elif {"fuente", "inicio", "dur"} & set(spec["toma"]):
            err.append(f"{donde}.toma: no puede traer fuente/inicio/dur (los pone la edición)")
    if "grupo" in spec and not isinstance(spec["grupo"], str):
        err.append(f"{donde}.grupo: debe ser un texto (id del grupo)")
    return err


# ---------------------------------------------------------------------------------------------- medios
class _Medio:
    """Palabras + audio + planos de un medio (el audio y los planos se cargan solo si hacen falta)."""

    def __init__(self, alias: str, doc: dict | None, ruta: str | None, opciones: dict):
        self.alias, self.doc, self.ruta = alias, doc or {}, ruta
        # índices originales (los que usa el cerebro), tiempos ordenados y sin solapes
        self.pal = an.ordenar(self.doc.get("palabras") or [], renumerar=False) if doc else []
        self.pos = {w["i"]: k for k, w in enumerate(self.pal)}
        self.dur = float(self.doc.get("dur") or (self.pal[-1]["b"] + 1.0 if self.pal else 0.0))
        self.tramos = self.doc.get("tramos_voz") or []
        self.op = opciones
        self._x = self._db = None
        self._audio_ok = None
        self._planos = None

    def audio(self):
        """(x 16 kHz, energía dB) o (None, None) si no se puede leer."""
        if self._audio_ok is None:
            self._audio_ok = False
            if self.ruta and os.path.isfile(self.ruta) and self.op.get("audio", True):
                try:
                    from . import audio as au
                    self._x = au.audio_16k(self.ruta)
                    self._db = au.energia_db(self._x)
                    self._audio_ok = True
                except Exception:  # sin audio legible: cortes solo por palabras (siguen en los huecos)
                    self._x = self._db = None
        return self._x, self._db

    def planos(self) -> list:
        if self._planos is None:
            p = self.doc.get("planos")
            if p is None and self.ruta and os.path.isfile(self.ruta) and self.op.get("audio", True):
                try:
                    from . import audio as au
                    p = au.cambios_de_plano(self.ruta)
                except Exception:  # sin planos: no se pega a cambios de plano
                    p = []
            self._planos = sorted(float(t) for t in (p or []))
        return self._planos

    def limite_izq(self, k: int) -> float:
        return self.pal[k - 1]["b"] if k > 0 else 0.0

    def limite_der(self, k: int) -> float:
        return self.pal[k + 1]["a"] if k + 1 < len(self.pal) else max(self.dur, self.pal[k]["b"])

    def tramo_de(self, t: float):
        for a, b in self.tramos:
            if a - 1e-6 <= t <= b + 1e-6:
                return a, b
        return None


# ---------------------------------------------------------------------------------------------- bordes
def _pulir(m: _Medio, t: float, lo: float, hi: float, preferido: float) -> float:
    """Dentro del hueco [lo, hi]: en un hueco angosto, el mínimo de energía; luego cruce por cero ±5 ms."""
    x, db = m.audio()
    if hi - lo <= 1e-6:
        return lo
    t = min(hi, max(lo, t))
    if db is not None:
        from . import audio as au
        if hi - lo < 0.12:
            t = au.minimo_energia(db, lo, hi, preferido=preferido)
        t = au.cruce_cero(x, t, lim=(lo, hi))
    return min(hi, max(lo, t))


def _inicio(m: _Medio, k: int, cabeza: float, pegar: bool) -> float:
    w = m.pal[k]
    lo, hi = m.limite_izq(k), w["a"]
    t = w["a"] - cabeza
    tr = m.tramo_de(w["a"])
    if tr and tr[0] < t:                             # la voz ya sonaba antes del inicio de whisper
        t = min(t, max(tr[0] - 0.02, w["a"] - 0.25))
    t = _pulir(m, t, lo, hi, preferido=w["a"] - cabeza)
    if pegar:
        for p in m.planos():
            if t < p <= min(hi, t + PEGAR):          # quedaría una astilla del plano anterior
                t = p
                break
    return t


def _fin(m: _Medio, k: int, cola: float, cola_punto: float, pegar: bool) -> float:
    w = m.pal[k]
    lo, hi = w["b"], m.limite_der(k)
    c = cola_punto if termina_frase(w["p"]) else cola
    t = w["b"] + c
    tr = m.tramo_de(w["b"])
    if tr and tr[1] > t:                             # la voz sigue sonando después del fin de whisper
        t = max(t, min(tr[1] + 0.03, w["b"] + 0.35))
    t = _pulir(m, t, lo, hi, preferido=w["b"] + c)
    if pegar:
        for p in reversed(m.planos()):
            if max(lo, t - PEGAR) <= p < t:          # quedaría una astilla del plano siguiente
                t = p
                break
    return t


def _borde_tiempo(m: _Medio, t: float) -> float:
    """Un corte por tiempo que cae dentro de una palabra se mueve al hueco más cercano."""
    for k, w in enumerate(m.pal):
        if w["a"] < t < w["b"]:
            if t - w["a"] <= w["b"] - t:
                return _pulir(m, w["a"], m.limite_izq(k), w["a"], w["a"])
            return _pulir(m, w["b"], w["b"], m.limite_der(k), w["b"])
    return t


# ---------------------------------------------------------------------------------------------- expandir
def _secuencia(ed: dict, medios: dict, avisos: list) -> list:
    """[(medio, ("i", i0, i1) | ("t", a, b))] en el orden de la salida."""
    medio = ed.get("medio")
    cons = ed.get("conservar")
    out = []
    if cons is None:
        m = medios.get(medio)
        if m is None:
            return []
        if m.pal:
            out.append((medio, ("i", m.pal[0]["i"], m.pal[-1]["i"])))
        elif m.dur > 0:
            out.append((medio, ("t", 0.0, m.dur)))
        return out
    for it in cons:
        if isinstance(it, list):
            out.append((medio, ("i", int(it[0]), int(it[1]))))
        elif isinstance(it, dict):
            md = it.get("medio", medio)
            if "i" in it:
                out.append((md, ("i", int(it["i"][0]), int(it["i"][1]))))
            elif "t" in it:
                out.append((md, ("t", float(it["t"][0]), float(it["t"][1]))))
    return out


def _quitar_de(ed: dict, medios: dict) -> dict:
    """{medio: set(i)} de palabras que no van (explícitas + muletillas + tomas peores)."""
    out = {a: set() for a in medios}
    medio = ed.get("medio")
    for it in ed.get("quitar") or []:
        if isinstance(it, list) and medio in out:
            out[medio].update(range(int(it[0]), int(it[1]) + 1))
        elif isinstance(it, dict) and "i" in it and it.get("medio", medio) in out:
            out[it.get("medio", medio)].update(range(int(it["i"][0]), int(it["i"][1]) + 1))
    for a, m in medios.items():
        if ed.get("quitar_muletillas", DEFECTOS["quitar_muletillas"]):
            out[a].update(int(i) for i in (m.doc.get("muletillas") or []))
        if ed.get("mejores_tomas", DEFECTOS["mejores_tomas"]) not in (False, None):
            out[a].update(an.quitar_por_repeticiones(m.doc.get("repeticiones") or []))
    return out


def cortar(plan_raw: dict, base_dir: str, *, docs: dict | None = None, audio: bool = True) -> dict:
    """Calcula las tomas de `plan.edicion` (sin tocar el plan): {"tomas", "avisos", "resultado"}.
    `docs` = {alias: deveyes-palabras/1} (None = los de <proyecto>/ia/palabras); `audio=False` no lee audio ni planos
    (cortes solo por palabras: siguen en los huecos)."""
    from ._util import carpeta_ia
    from .linea import _doc_de, palabras_del_proyecto
    ed = plan_raw.get("edicion") or {}
    avisos: list = []
    op = {**DEFECTOS, **{k: v for k, v in ed.items() if k in DEFECTOS}, "audio": audio}
    docs = palabras_del_proyecto(base_dir) if docs is None else docs
    seq0 = _secuencia(ed, {}, avisos) if ed.get("conservar") is not None else []
    usados = {ed.get("medio")} | {md for md, _ in seq0}
    medios = {}
    proy = os.path.dirname(carpeta_ia(base_dir))
    for a in sorted(x for x in usados if x):
        doc = docs.get(a)
        if doc is None:                                # mismo archivo con otro alias en ia/palabras
            doc, _alias = _doc_de(a, docs, plan_raw, base_dir, proy)
        ruta = ruta_fuente(plan_raw, a, base_dir)
        if doc is None:
            avisos.append(f"edicion: el medio '{a}' no tiene ia/palabras/{a}.json (transcríbelo primero)")
        elif doc.get("ruta") and not (ruta and os.path.isfile(ruta)):
            r = doc["ruta"] if os.path.isabs(doc["ruta"]) else os.path.join(base_dir, doc["ruta"])
            ruta = r if os.path.isfile(r) else ruta
        medios[a] = _Medio(a, doc, ruta, op)
    seq = _secuencia(ed, medios, avisos)
    quitar = _quitar_de(ed, medios)
    piezas = []          # {"medio","a","b","k0","k1"} (k = posición en m.pal) en orden de salida
    n_mul = n_rep = 0
    for md, (tipo, x0, x1) in seq:
        m = medios.get(md)
        if m is None:
            continue
        if tipo == "t":
            a, b = max(0.0, x0), min(m.dur, x1) if m.dur else x1
            if m.pal:
                a, b = _borde_tiempo(m, a), _borde_tiempo(m, b)
            if b - a > 1e-3:
                piezas.append({"medio": md, "a": a, "b": b, "k0": None, "k1": None})
            continue
        if not m.pal:
            avisos.append(f"edicion: el medio '{md}' no tiene palabras; usa {{\"medio\": \"{md}\", \"t\": [a, b]}}")
            continue
        n = m.pal[-1]["i"]
        if x0 > n:
            avisos.append(f"edicion: el rango {md}#{x0}-{x1} pasa de la última palabra ({md}#{n}); se omite")
            continue
        if x1 > n:
            avisos.append(f"edicion: el rango {md}#{x0}-{x1} se recorta a {md}#{n}")
        ks = [m.pos[i] for i in range(x0, min(x1, n) + 1) if i in m.pos and i not in quitar[md]]
        mul = set(int(i) for i in (m.doc.get("muletillas") or []))
        n_mul += sum(1 for i in range(x0, min(x1, n) + 1) if i in mul and i in quitar[md])
        n_rep += sum(1 for i in range(x0, min(x1, n) + 1) if i in quitar[md] and i not in mul)
        corridas, cur = [], []
        for k in ks:
            if cur and k != cur[-1] + 1:
                corridas.append(cur)
                cur = []
            cur.append(k)
        if cur:
            corridas.append(cur)
        for cor in corridas:                          # dentro de una corrida, los silencios largos se recortan
            ini = cor[0]
            for k0, k1 in zip(cor, cor[1:]):
                u, v = m.pal[k0], m.pal[k1]
                if v["a"] - u["b"] > op["silencio_max"]:
                    e_u = _fin(m, k0, op["cola"], op["cola_punto"], False)
                    s_v = _inicio(m, k1, op["cabeza"], False)
                    if s_v - e_u >= MIN_QUITAR:
                        piezas.append(_pieza(m, ini, k0, op))
                        ini = k1
            piezas.append(_pieza(m, ini, cor[-1], op))
    piezas, n_astillas = _astillas(piezas, medios, avisos)
    plano_astillas = _astillas_de_plano(piezas, medios)
    for md, t in plano_astillas:
        avisos.append(f"edicion: astilla de plano en {md} {t:.2f} s (una palabra cruza el cambio de plano)")
    plantilla = ed.get("toma") if isinstance(ed.get("toma"), dict) else {}
    tomas = []
    for p in piezas:
        a, b = r3(p["a"]), r3(p["b"])
        if b - a <= 0:
            continue
        tomas.append({**copy.deepcopy(plantilla), "fuente": p["medio"], "inicio": a, "dur": r3(b - a)})
    dur_fuente = sum(m.dur for m in medios.values())
    salida = r3(sum(t["dur"] for t in tomas))
    res = {"tomas": len(tomas), "dur_salida": salida, "cortes": max(0, len(tomas) - 1),
           "muletillas_quitadas": n_mul, "palabras_por_repeticion": n_rep, "astillas_corregidas": n_astillas,
           "astillas_de_plano": len(plano_astillas)}
    if len(medios) == 1 and ed.get("conservar") is None:
        res["quitado_s"] = r3(max(0.0, dur_fuente - salida))
    return {"tomas": tomas, "avisos": avisos, "resultado": res}


def _pieza(m: _Medio, k0: int, k1: int, op: dict) -> dict:
    pegar = bool(op["pegar_a_planos"])
    return {"medio": m.alias, "a": _inicio(m, k0, op["cabeza"], pegar),
            "b": _fin(m, k1, op["cola"], op["cola_punto"], pegar), "k0": k0, "k1": k1}


def _astillas(piezas: list, medios: dict, avisos: list) -> tuple[list, int]:
    """Sin tomas < 0.12 s ni huecos quitados < 0.12 s entre piezas seguidas de la misma fuente."""
    arregladas = 0
    out = []
    for p in piezas:
        m = medios[p["medio"]]
        if p["b"] - p["a"] < ASTILLA and p["k0"] is not None:   # toma muy corta: se alarga en sus huecos
            falta = ASTILLA - (p["b"] - p["a"]) + 1e-4
            lo, hi = m.limite_izq(p["k0"]), m.limite_der(p["k1"])
            der = min(falta / 2, hi - p["b"])
            izq = min(falta - der, p["a"] - lo)
            der = min(falta - izq, hi - p["b"])
            p = {**p, "a": p["a"] - izq, "b": p["b"] + der}
            arregladas += 1
        if out and out[-1]["medio"] == p["medio"] and p["k0"] is not None and out[-1]["k1"] is not None \
                and p["k0"] > out[-1]["k1"]:
            q = out[-1]
            hueco = p["a"] - q["b"]
            if hueco < ASTILLA:
                if p["k0"] == q["k1"] + 1 or hueco <= 0:            # solo silencio entre ellas: se unen
                    out[-1] = {**q, "b": p["b"], "k1": p["k1"]}
                    arregladas += 1
                    continue
                lo, hi = m.pal[q["k1"]]["b"], m.pal[p["k0"]]["a"]   # hay palabras quitadas: se abre el hueco
                if hi - lo >= ASTILLA + 2e-4:
                    falta = ASTILLA - hueco + 1e-4
                    dq = min(falta / 2, q["b"] - lo)
                    dp = min(falta - dq, hi - p["a"])
                    dq = min(falta - dp, q["b"] - lo)
                    out[-1] = {**q, "b": q["b"] - dq}
                    p = {**p, "a": p["a"] + dp}
                    arregladas += 1
                else:                                                # muletilla pegada: se queda
                    quitadas = [m.pal[k]["i"] for k in range(q["k1"] + 1, p["k0"])]
                    avisos.append(f"edicion: {p['medio']}#{quitadas[0]}" +
                                  (f"-{quitadas[-1]}" if len(quitadas) > 1 else "") +
                                  " está muy pegada a sus vecinas para cortarla sin astilla; se conserva")
                    out[-1] = {**q, "b": p["b"], "k1": p["k1"]}
                    arregladas += 1
                    continue
        if p["b"] - p["a"] < ASTILLA:
            avisos.append(f"edicion: una toma de {p['medio']} ({p['a']:.2f} s) dura menos de {ASTILLA} s; se omite")
            arregladas += 1
            continue
        out.append(p)
    return out, arregladas


def _astillas_de_plano(piezas: list, medios: dict) -> list:
    """[(medio, t)] de cambios de plano a < 0.12 s del borde de una toma (no se pudieron pegar)."""
    out = []
    for p in piezas:
        m = medios[p["medio"]]
        for t in (m._planos if m._planos is not None else (m.doc.get("planos") or [])):
            if p["a"] + 1e-6 < t < p["b"] - 1e-6 and (t - p["a"] < ASTILLA or p["b"] - t < ASTILLA):
                out.append((p["medio"], t))
    return out


def expandir(plan_raw: dict, base_dir: str, *, avisos: list | None = None, docs: dict | None = None,
             audio: bool = True) -> dict:
    """Si hay `edicion` y no hay `timeline` (o viene vacío), genera el timeline (copia del plan). Si hay los dos,
    manda el `timeline` (se devuelve el mismo plan). Sin `voz` ni `audio_pro`, agrega `"voz": {"sincronizada":
    true}` para que se oiga la voz de cada toma. Los avisos se agregan a `avisos` si se da."""
    avisos = avisos if avisos is not None else []
    if not isinstance(plan_raw, dict) or not isinstance(plan_raw.get("edicion"), dict):
        return plan_raw
    if plan_raw.get("timeline"):
        return plan_raw
    errs = validar(plan_raw["edicion"])
    if errs:
        avisos.extend(errs)
        return plan_raw
    r = cortar(plan_raw, base_dir, docs=docs, audio=audio)
    avisos.extend(r["avisos"])
    if not r["tomas"]:
        avisos.append("edicion: no quedó ninguna toma; el timeline no se generó")
        return plan_raw
    out = copy.deepcopy(plan_raw)
    out["timeline"] = [{"id": str(out["edicion"].get("grupo") or "g0"), "tomas": r["tomas"]}]
    out["edicion"]["resultado"] = r["resultado"]
    if "voz" not in out and "audio_pro" not in out:
        out["voz"] = {"sincronizada": True}
    return out
