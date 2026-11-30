# -*- coding: utf-8 -*-
"""Edición rápida (bloque A, 5-oct-2026): edición por texto, silencios y muletillas, cortes al detectar escenas,
cortes al beat, multicámara por audio.

Operaciones nuevas (se registran en operaciones.OPS):
    tramos_quitar   {tramos: [[a, b], ...]}           quita esos segundos de SALIDA de la pista principal (V1) y
                                                      recorre lo que viene después (ripple). Base de la edición por
                                                      texto y de «quitar silencios y muletillas».
    cortes_en       {tiempos: [t, ...]}               divide V1 en esos segundos (escenas detectadas, beats).
    cortes_beat     {a, b, cada: 1}                   divide V1 en cada beat (o cada N) de [a, b].
    multicam_angulo {a, b, fuente, desfases: {alias: s}}  cambia el ángulo en [a, b] a `fuente`, con el reloj
                                                      sincronizado por audio (desfase = segundo de la referencia
                                                      donde empieza esa fuente).

Funciones de análisis (sin tocar el plan):
    palabras_salida(plan, carpeta)       palabras de la voz en segundos de SALIDA (faster-whisper, con caché).
    propuesta_limpieza(palabras, total)  silencios largos y muletillas como tramos para quitar.
    escenas_fuente(ruta)                 cambios de escena (ffmpeg scene) en segundos de la fuente, con caché.
    sincronizar_multicam(rutas)          desfases por correlación del audio (voz.sincro).
"""
from __future__ import annotations

import json
import os
import re
import subprocess

from . import modelo as M
from .modelo import DUR_MIN, r3

_NO_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)
EPS = 1e-3


def _O():
    from . import operaciones
    return operaciones


def _err(msg):
    return _O().OpError(msg)


# ====================================================================== cortes en la pista principal
def _dividir_en(plan, t: float) -> float:
    """Divide V1 en el segundo de salida `t`. Si cae a menos de 1.5 cuadros de un borde, devuelve ese borde."""
    for x in M.mapa_tiempo(plan):
        if x["t0"] - EPS <= t <= x["t1"] + EPS:
            if t - x["t0"] < DUR_MIN * 1.5:
                return x["t0"]
            if x["t1"] - t < DUR_MIN * 1.5:
                return x["t1"]
            _O().op_toma_dividir(plan, {"t": t}, {}, {"avisos": []})
            return t
    return t


def _quitar_entre(plan, a: float, b: float) -> float:
    """Borra las tomas que quedan completas dentro de [a, b] (ya divididas). Devuelve los segundos quitados."""
    O = _O()
    mapa = [x for x in M.mapa_tiempo(plan) if x["t0"] >= a - EPS and x["t1"] <= b + EPS]
    if len(mapa) >= len(M.mapa_tiempo(plan)):
        raise _err("No se puede quitar todo el video")
    quitado = 0.0
    for x in sorted(mapa, key=lambda m: (m["g"], m["k"]), reverse=True):
        t = O._toma_mut(plan, x["g"], x["k"])
        tomas = O._grupo(plan, x["g"])["tomas"]
        tomas.pop(next(i for i, y in enumerate(tomas) if y is t))
        quitado += x["t1"] - x["t0"]
    O._limpiar_grupos(plan)
    return quitado


def unir_tramos(tramos, total: float | None = None, min_d: float = 0.04) -> list:
    out = []
    for a, b in sorted((float(a), float(b)) for a, b in tramos or [] if b is not None):
        a = max(0.0, a)
        if total is not None:
            b = min(b, total)
        if b - a < min_d:
            continue
        if out and a <= out[-1][1] + 0.02:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def op_tramos_quitar(plan, op, ctx, info):
    O = _O()
    tot = M.total(plan)
    tramos = unir_tramos(op.get("tramos"), tot)
    if not tramos:
        raise _err("No hay tramos para quitar")
    if sum(b - a for a, b in tramos) >= tot - DUR_MIN:
        raise _err("No se puede quitar todo el video")
    total_q = 0.0
    for a, b in reversed(tramos):       # de atrás hacia adelante: los tiempos anteriores no se mueven
        b2 = _dividir_en(plan, b)
        a2 = _dividir_en(plan, a)
        if b2 - a2 < DUR_MIN:
            continue
        q = _quitar_entre(plan, a2, b2)
        if q > 0:
            # lo que empezaba dentro del tramo quitado se queda en su inicio; lo de después se recorre
            for nombre in O.RIPPLE_LISTAS:
                for it in O._lista(plan, nombre):
                    if not isinstance(it, dict):
                        continue
                    if nombre == "efectos" and not any(k in it for k in ("desde", "hasta", "t")):
                        continue
                    x0, _ = O._intervalo(nombre, it, tot)
                    if a2 - EPS <= x0 < b2 - EPS:
                        O._desplazar(nombre, it, a2 - x0, tot)
            O._ripple(plan, b2, -q)
            total_q += q
    if total_q <= 0:
        raise _err("Los tramos no tocan ninguna toma del video")
    info["sel"] = None
    info["desc"] = op.get("desc") or f"quitar {len(tramos)} tramo(s) ({total_q:.1f} s)"
    info["quitado_s"] = r3(total_q)


def op_cortes_en(plan, op, ctx, info):
    n0 = len(M.mapa_tiempo(plan))
    for t in sorted({round(float(x), 3) for x in op.get("tiempos") or []}):
        if 0 < t < M.total(plan):
            _dividir_en(plan, t)
    n = len(M.mapa_tiempo(plan)) - n0
    if not n:
        raise _err("No hubo dónde cortar (los puntos caen en bordes de clips)")
    info["sel"] = None
    info["desc"] = op.get("desc") or f"{n} corte(s)"
    info["cortes"] = n


def op_cortes_beat(plan, op, ctx, info):
    a, b = float(op.get("a", 0)), float(op.get("b", M.total(plan)))
    cada = max(1, int(op.get("cada", 1) or 1))
    bs, _spb, _bpc = M.beats(plan, M.total(plan))
    ts = [t for t, _c in bs if a + DUR_MIN < t < b - DUR_MIN][::cada]
    if not ts:
        raise _err("No hay beats en ese tramo: el proyecto necesita música con ritmo (BPM)")
    op_cortes_en(plan, {"tiempos": ts, "desc": f"cortes al beat ({len(ts)})"}, ctx, info)


def op_multicam_angulo(plan, op, ctx, info):
    O = _O()
    fu = op["fuente"]
    des = {k: float(v) for k, v in (op.get("desfases") or {}).items()}
    if fu not in (plan.get("fuentes") or {}):
        raise _err(f"No existe la fuente {fu}")
    if fu not in des:
        raise _err("Esa toma no está sincronizada: sincroniza la multicámara primero")
    a, b = float(op["a"]), float(op["b"])
    b = _dividir_en(plan, b)
    a = _dividir_en(plan, a)
    n = 0
    for x in M.mapa_tiempo(plan):
        if x["t0"] >= a - EPS and x["t1"] <= b + EPS:
            t = O._toma_mut(plan, x["g"], x["k"])
            src = t.get("fuente")
            if t.get("negro") or src not in des or src == fu:
                continue
            nuevo = float(t.get("inicio", 0)) + des[src] - des[fu]
            if nuevo < 0:
                continue
            t["fuente"], t["inicio"] = fu, r3(nuevo)
            n += 1
    if not n:
        raise _err("No hay tomas sincronizadas en ese tramo")
    info["desc"] = f"multicámara: ángulo {fu}"


OPS = {"tramos_quitar": op_tramos_quitar, "cortes_en": op_cortes_en, "cortes_beat": op_cortes_beat,
       "multicam_angulo": op_multicam_angulo}


# ====================================================================== transcripción en la línea de tiempo
def _es_video(ruta: str) -> bool:
    return os.path.splitext(ruta or "")[1].lower() in (".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".wav",
                                                        ".mp3", ".m4a")


def fuentes_con_voz(plan: dict, carpeta: str) -> dict:
    """{alias: ruta} de las fuentes usadas en V1 que tienen audio."""
    from . import medios
    usados = {x["toma"].get("fuente") for x in M.mapa_tiempo(plan) if not x["toma"].get("negro")}
    out = {}
    for a in sorted(x for x in usados if x):
        ruta, _ = medios.resolver_fuente(plan, a, carpeta)
        if ruta and _es_video(ruta):
            out[a] = ruta
    return out


def transcribir_fuentes(rutas: dict, modelo: str = "small", idioma: str = "es", log=None) -> dict:
    """{alias: {palabras, segmentos}} (faster-whisper con la misma caché que el análisis)."""
    from videostudio.voz.subtitulos import transcribir
    out = {}
    for a, ruta in rutas.items():
        if log:
            log(a)
        out[a] = transcribir(ruta, modelo=modelo, idioma=idioma)
    return out


def palabras_salida(plan: dict, trans: dict) -> list:
    """[{t0, t1, w, fuente, s0}] palabras de cada toma de V1 en segundos de SALIDA (tomas sin rampa ni congelado)."""
    out = []
    for x in M.mapa_tiempo(plan):
        t = x["toma"]
        tr = trans.get(t.get("fuente"))
        if not tr or t.get("negro") or t.get("congelar") or t.get("rampa"):
            continue
        vel = float(t.get("velocidad", 1.0) or 1.0)
        s0 = float(t.get("inicio", 0))
        s1 = s0 + (x["t1"] - x["t0"]) * vel
        for a, b, w in tr.get("palabras") or []:
            c = (a + b) / 2
            if s0 <= c < s1:
                out.append({"t0": r3(x["t0"] + (max(a, s0) - s0) / vel), "t1": r3(x["t0"] + (min(b, s1) - s0) / vel),
                            "w": w, "fuente": t.get("fuente"), "s0": a})
    out.sort(key=lambda p: p["t0"])
    return out


MULETILLAS = {"eh", "ehh", "em", "emm", "mm", "mmm", "ah", "este", "osea", "pues", "bueno", "digamos", "tipo"}
FUERTES = {"eh", "ehh", "em", "emm", "mm", "mmm", "ah", "este"}


def _norm(w: str) -> str:
    import unicodedata
    w = unicodedata.normalize("NFD", (w or "").lower())
    return re.sub(r"[^a-zñ ]", "", "".join(ch for ch in w if not unicodedata.combining(ch))).strip()


def propuesta_limpieza(palabras: list, total: float, silencio_min: float = 0.7, margen: float = 0.12,
                       muletillas: bool = True) -> dict:
    """Tramos para quitar: silencios ≥ `silencio_min` (dejando `margen` de aire a cada lado) y muletillas fuertes
    (o débiles si van sueltas entre pausas). {silencios: [[a,b]], muletillas: [[a,b,palabra]], total_s}."""
    sil, mul = [], []
    ult = 0.0
    for i, p in enumerate(palabras):
        if p["t0"] - ult >= silencio_min:
            a, b = (ult + margen if ult > 0 else ult), p["t0"] - margen
            if b - a >= 0.2:
                sil.append([r3(a), r3(b)])
        ult = max(ult, p["t1"])
    if palabras and total - ult >= silencio_min:
        sil.append([r3(ult + margen), r3(total)])
    if muletillas:
        for i, p in enumerate(palabras):
            n = _norm(p["w"])
            prev_gap = p["t0"] - (palabras[i - 1]["t1"] if i else 0)
            next_gap = (palabras[i + 1]["t0"] if i + 1 < len(palabras) else total) - p["t1"]
            if n in FUERTES or (n in MULETILLAS and prev_gap > 0.25 and next_gap > 0.25):
                mul.append([r3(p["t0"]), r3(p["t1"]), p["w"]])
    tot = sum(b - a for a, b in unir_tramos([*sil, *[m[:2] for m in mul]]))
    return {"silencios": sil, "muletillas": mul, "total_s": r3(tot)}


# ====================================================================== escenas al importar
def _cache_dir(sub: str) -> str:
    d = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "DevEyesStudio", "cache", sub)
    os.makedirs(d, exist_ok=True)
    return d


def escenas_fuente(ruta: str, umbral: float = 0.32, min_s: float = 1.0) -> list:
    """Segundos de la FUENTE donde cambia la escena (filtro `scene` de ffmpeg a 320 px), con caché por archivo."""
    st = os.stat(ruta)
    k = re.sub(r"[^\w]", "_", f"{os.path.basename(ruta)}_{st.st_size}_{int(st.st_mtime)}_{umbral}")
    f = os.path.join(_cache_dir("escenas"), k + ".json")
    if os.path.isfile(f):
        with open(f, encoding="utf-8") as fh:
            return json.load(fh)
    p = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", ruta, "-an", "-sn", "-vf",
                        f"scale=320:-2,select='gt(scene,{umbral})',showinfo", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=_NO_VENTANA,
                       timeout=1800)
    ts = []
    for m in re.finditer(r"pts_time:([\d.]+)", p.stderr):
        t = float(m.group(1))
        if not ts or t - ts[-1] >= min_s:
            ts.append(round(t, 3))
    with open(f, "w", encoding="utf-8") as fh:
        json.dump(ts, fh)
    return ts


def cortes_de_escena_salida(plan: dict, alias: str, cortes_fuente: list, g: int | None = None,
                            k: int | None = None) -> list:
    """Lleva los cambios de escena de la fuente a segundos de salida (de la toma g,k o de todas las de `alias`)."""
    out = []
    for x in M.mapa_tiempo(plan):
        t = x["toma"]
        if t.get("fuente") != alias or t.get("negro") or t.get("congelar") or t.get("rampa"):
            continue
        if g is not None and (x["g"], x["k"]) != (g, k):
            continue
        vel = float(t.get("velocidad", 1.0) or 1.0)
        s0 = float(t.get("inicio", 0))
        for c in cortes_fuente:
            ts = x["t0"] + (c - s0) / vel
            if x["t0"] + 0.3 < ts < x["t1"] - 0.3:
                out.append(r3(ts))
    return sorted(set(out))


# ====================================================================== multicámara
def sincronizar_multicam(rutas: dict, ref: str | None = None) -> dict:
    """{desfases: {alias: s}, confianza: {alias: c}, ref}: desfase = segundo de la referencia donde empieza cada
    fuente (la referencia vale 0)."""
    from videostudio.voz.sincro import sincronizar
    alias = list(rutas)
    if len(alias) < 2:
        raise ValueError("Elige al menos dos videos para sincronizar")
    ref = ref if ref in rutas else alias[0]
    des, conf = {ref: 0.0}, {ref: 1.0}
    for a in alias:
        if a == ref:
            continue
        r = sincronizar(rutas[ref], rutas[a])
        des[a] = round(float(r.get("desfase_s", 0.0)), 3)
        conf[a] = round(float(r.get("confianza", 0.0) or 0.0), 2)
    return {"ref": ref, "desfases": des, "confianza": conf}
