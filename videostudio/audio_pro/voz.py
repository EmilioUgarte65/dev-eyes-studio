# -*- coding: utf-8 -*-
"""Voz de producción: cadena (pasa-altos, reducción de ruido ligera, ecualizador, de-esser, compresor), cortes con
microfundidos de igual potencia (8–15 ms) en cada corte, nivelación por hablante y sonoridad fija (−16 LUFS).

Cómo se arma (lo que hizo el agente de sonido de la entrevista, `audio.py`):
1. Por fuente: se decodifica SOLO lo que usan las tomas (bloques con 0.5 s de margen), a mono 48 kHz, y pasa por la
   parte de la cadena que necesita continuidad (pasa-altos + `afftdn`, con su retardo de ~25 ms compensado).
2. Cada toma pone su pedazo en la salida con rampas seno/coseno centradas en el corte: dos tomas seguidas se cruzan
   con igual potencia, sin clic.
3. Nivelación por hablante (palabras de F con `hablante`) o por fuente: RMS de cada grupo → ganancia hacia el grupo
   que más habla (±10 dB), suavizada 40 ms y con los cambios en los silencios.
4. Ecualizador + de-esser + compresor sobre la voz ya armada, y ganancia lineal a `lufs_voz`.

    from videostudio.audio_pro import voz
    r = voz.construir(plan, spec, info, cache_dir, log=print)   # {"x": (n,), "piezas", "grupos", "lufs", ...}
"""
from __future__ import annotations

import hashlib
import json
import os

import numpy as np

from .util import SR, ajustar_largo, decodificar, env_rms_db, escribir, filtrar_ffmpeg, fusionar, leer, lufs

CADENAS = {
    "entrevista": {"hpf": 75, "denoise": 10, "eq": [[280, -2.0, 1.1], [3200, 2.2, 1.0]], "agudos": [9000, 1.0],
                   "deesser": 0.35, "comp": {"threshold": -22, "ratio": 2.6, "attack": 6, "release": 140, "knee": 6,
                                             "makeup": 2}},
    "locucion": {"hpf": 80, "denoise": 0, "eq": [[250, -1.5, 1.0], [3500, 1.5, 1.0]], "agudos": [10000, 1.0],
                 "deesser": 0.3, "comp": {"threshold": -20, "ratio": 2.0, "attack": 8, "release": 160, "knee": 6,
                                          "makeup": 1}},
    "celular": {"hpf": 95, "denoise": 14, "eq": [[300, -3.0, 1.0], [3500, 3.0, 1.0]], "agudos": [8000, 0.5],
                "deesser": 0.4, "comp": {"threshold": -24, "ratio": 3.0, "attack": 5, "release": 120, "knee": 6,
                                         "makeup": 2}},
    "limpia": {"hpf": 70, "denoise": 0, "eq": [], "agudos": None, "deesser": 0.0,
               "comp": {"threshold": -18, "ratio": 1.8, "attack": 10, "release": 200, "knee": 6, "makeup": 0}},
    "ninguna": {"hpf": 0, "denoise": 0, "eq": [], "agudos": None, "deesser": 0.0, "comp": None},
}
LIMITE_NIVELAR_DB = 10.0


def cadena(spec_voz: dict, *, ya_limpia: bool = False) -> dict:
    """Cadena efectiva: preset (`cadena` texto) o un objeto propio {base, hpf, denoise, eq, agudos, deesser, comp}."""
    c = spec_voz.get("cadena", "entrevista")
    if isinstance(c, dict):
        base = dict(CADENAS.get(c.get("base", "entrevista"), CADENAS["entrevista"]))
        base.update({k: v for k, v in c.items() if k != "base"})
    else:
        base = dict(CADENAS.get(c, CADENAS["entrevista"]))
    if spec_voz.get("denoise") is not None:
        base["denoise"] = float(spec_voz["denoise"] or 0)
    if ya_limpia:      # la fuente ya pasó por voz/limpiar.py (afftdn + -16 LUFS): no se limpia dos veces
        base["denoise"] = 0
    return base


def filtro_pre(c: dict) -> str:
    """Parte de la cadena que va sobre la fuente continua (antes de cortar)."""
    f = []
    if c.get("hpf"):
        f.append(f"highpass=f={float(c['hpf']):g}:poles=2")
    if c.get("denoise"):
        nr = max(1.0, min(30.0, float(c["denoise"])))
        f.append(f"afftdn=nr={nr:g}:nf=-50:tn=1")
    return ",".join(f)


def filtro_post(c: dict) -> str:
    """Ecualizador, agudos, de-esser y compresor (sobre la voz ya armada)."""
    f = []
    for e in c.get("eq") or []:
        fr, g, q = float(e[0]), float(e[1]), float(e[2]) if len(e) > 2 else 1.0
        if abs(g) > 1e-3:
            f.append(f"equalizer=f={fr:g}:t=q:w={q:g}:g={g:g}")
    ag = c.get("agudos")
    if ag:
        f.append(f"highshelf=f={float(ag[0]):g}:g={float(ag[1]):g}")
    if c.get("deesser"):
        f.append(f"deesser=i={max(0.0, min(1.0, float(c['deesser']))):g}:m=0.5:f=0.5:s=o")
    cp = c.get("comp")
    if cp:
        f.append(f"acompressor=threshold={float(cp.get('threshold', -22)):g}dB:ratio={float(cp.get('ratio', 2.5)):g}:"
                 f"attack={float(cp.get('attack', 6)):g}:release={float(cp.get('release', 140)):g}:"
                 f"knee={float(cp.get('knee', 6)):g}:makeup={float(cp.get('makeup', 0)):g}")
    return ",".join(f)


# ====================================================================== qué suena como voz
def _alias_de(plan) -> dict:
    from .eventos import _alias_de_ruta
    return _alias_de_ruta(plan)


def _ratio_habla(ruta: str, tramos_fuente: list) -> float:
    """Fracción de los tramos usados de `ruta` que el VAD marca como habla (para decidir voz o ambiente)."""
    from ..voz.vad import detectar_voz
    tot = hab = 0.0
    for a, b in tramos_fuente[:6]:
        d = min(b - a, 20.0)
        x = decodificar(ruta, sr=16000, canales=1, inicio=a, dur=d)
        if x is None or x.size < 1600:
            continue
        try:
            tr = detectar_voz(x, 16000, metodo="webrtc")
        except Exception:  # noqa: BLE001 - sin webrtcvad: por energía
            tr = detectar_voz(x, 16000, metodo="energia")
        tot += d
        hab += sum(y - z for z, y in tr)
    return hab / tot if tot > 0 else 0.0


def clasificar_fuentes(plan, spec: dict, col: list, palabras: list) -> tuple[set, set, list[str]]:
    """(rutas con voz, rutas de ambiente, avisos). `voz.fuentes`: 'auto' o lista de alias."""
    from .util import info_audio
    alias = _alias_de(plan)
    usadas = {}
    for c in col:
        if c["src"] and not c["negro"]:
            usadas.setdefault(c["src"], []).append([c["ss"], c["ss"] + c["d"] * c["vel"]])
    con_audio = {r for r in usadas if info_audio(r).get("pistas", 0) > 0}
    avisos = [f"audio_pro: {os.path.basename(r)} no tiene audio (la toma queda sin voz ni ambiente)"
              for r in usadas if r not in con_audio]
    fu = spec["voz"].get("fuentes", "auto")
    if isinstance(fu, list):
        voz_r = {r for r in con_audio if alias.get(r) in fu}
        return voz_r, con_audio - voz_r, avisos
    medios = {w.get("medio") for w in palabras if w.get("medio")}
    ed = (plan.raw.get("edicion") or {}).get("medio") if isinstance(plan.raw.get("edicion"), dict) else None
    if ed:
        medios.add(ed)
    vz = plan.raw.get("voz") if isinstance(plan.raw.get("voz"), dict) else None
    if vz and isinstance(vz.get("fuentes"), dict):
        medios |= set(vz["fuentes"])
    if medios:
        voz_r = {r for r in con_audio if alias.get(r) in medios}
        return voz_r, con_audio - voz_r, avisos
    voz_r = set()
    for r in con_audio:
        if _ratio_habla(r, fusionar(usadas[r], 1.0)) >= 0.25:
            voz_r.add(r)
    return voz_r, con_audio - voz_r, avisos


# ====================================================================== piezas
def piezas_plan(plan, spec: dict, col: list, rutas_voz: set, log=print) -> tuple[list[dict], list[str]]:
    """[{ruta, ss, t, d, vel, medio, ref, vol, ya_limpia}] de la voz, en orden de salida."""
    avisos = []
    alias = _alias_de(plan)
    sv = spec["voz"]
    piezas = []
    vz = plan.raw.get("voz") if isinstance(plan.raw.get("voz"), dict) else None
    if vz is not None and vz.get("activa") is not False:
        # el plan trae la sección clásica `voz` (micro externo, separación, voz continua): se respeta tal cual
        from ..engine.audio import _tramos_voz_plan
        tv = _tramos_voz_plan(plan, log=log)
        if tv:
            for src, ss, t, d, vel in tv["piezas_voz"]:
                piezas.append(dict(ruta=tv["prep"][src]["voz"], ss=ss, t=t, d=d, vel=vel, medio=alias.get(src),
                                   ref="voz", vol=float(vz.get("volumen", 1.0)), ya_limpia=True))
            for c in tv["continua"]:
                piezas.append(dict(ruta=tv["prep"][c["src"]]["voz"], ss=c["a"], t=c["t"], d=c["b"] - c["a"], vel=1.0,
                                   medio=alias.get(c["src"]), ref="voz.continua", vol=c["vol"], ya_limpia=True))
    else:
        for c in col:
            if c["src"] not in rutas_voz or c["negro"] or c["voz"] is False:
                continue
            if c["congelar"] or c["rampa"]:
                continue
            if abs(c["vel"] - 1.0) > 1e-6 and sv.get("velocidad", "silenciar") == "silenciar":
                avisos.append(f"audio_pro: la toma {c['id']} va a {c['vel']:g}x: su voz se calla "
                              f"(voz.velocidad = 'atempo' la estira)")
                continue
            piezas.append(dict(ruta=c["src"], ss=c["ss"], t=c["t"], d=c["d"], vel=c["vel"], medio=alias.get(c["src"]),
                               ref=c["id"], vol=1.0, ya_limpia=False))
    for i, p in enumerate(sv.get("pistas") or []):
        a = p.get("fuente")
        try:
            from ..engine.audio import _ruta_alias
            ruta = _ruta_alias(plan, a)
        except Exception:  # noqa: BLE001
            ruta = None
        if not ruta or not os.path.isfile(ruta):
            avisos.append(f"audio_pro: voz.pistas[{i}]: no encuentro la fuente '{a}'")
            continue
        from .util import info_audio
        dur_f = info_audio(ruta).get("dur") or 0.0
        desde = float(p.get("desde") or 0.0)
        hasta = float(p["hasta"]) if p.get("hasta") is not None else dur_f
        en = float(p.get("en") or 0.0)
        d = min(hasta - desde, plan.total - en)
        if d <= 0.02:
            continue
        piezas.append(dict(ruta=ruta, ss=desde, t=en, d=d, vel=1.0, medio=a, ref=f"pista:{a}",
                           vol=10 ** (float(p.get("volumen_db", 0.0)) / 20), ya_limpia=False,
                           hablante=p.get("hablante")))
    piezas.sort(key=lambda p: p["t"])
    return piezas, avisos


# ====================================================================== fuentes procesadas (por bloques)
def _bloques(piezas: list) -> dict:
    """{ruta: [[a, b], ...]} rangos de FUENTE a decodificar (unidos si están a < 2 s), con 0.5 s de margen."""
    por = {}
    for p in piezas:
        por.setdefault(p["ruta"], []).append([max(0.0, p["ss"] - 0.5), p["ss"] + p["d"] * p["vel"] + 0.5])
    return {r: fusionar(tr, 2.0) for r, tr in por.items()}


def preparar_bloque(ruta: str, a: float, b: float, filtro: str, cache_dir: str) -> np.ndarray:
    """Mono 48 kHz de la fuente en [a, b] con la cadena «pre» aplicada (cacheado en disco por contenido)."""
    from ..engine.cache import id_archivo
    k = hashlib.sha256(json.dumps(["voz_bloque", 2, id_archivo(ruta), round(a, 4), round(b, 4), filtro],
                                  default=str).encode("utf-8")).hexdigest()[:20]
    out = os.path.join(cache_dir, "fuentes", f"{k}.wav")
    if os.path.isfile(out):
        return leer(out, canales=1).astype(np.float32)
    x = decodificar(ruta, canales=1, inicio=a, dur=b - a)
    if x is None:
        return np.zeros(int((b - a) * SR), np.float32)
    if a > 0:   # ffmpeg -ss en audio es exacto a la muestra; se asegura el largo
        x = ajustar_largo(x, int(round((b - a) * SR)))
    if filtro:
        x = filtrar_ffmpeg(x, filtro, os.path.join(cache_dir, "tmp"))
    escribir(out, x)
    return x.astype(np.float32)


def ensamblar(piezas: list, n: int, cache_dir: str, filtros_pre: dict, fade_ms: float = 12.0,
              vel_modo: str = "silenciar") -> tuple[np.ndarray, list[dict]]:
    """Voz en la línea de salida con rampas de igual potencia de `fade_ms` centradas en cada corte.
    → (voz (n,), cortes [{t, ref_a, ref_b}])."""
    out = np.zeros(n + SR, np.float64)
    h = max(1, int(round(fade_ms / 2000 * SR)))     # medio fundido a cada lado del corte
    bloques = _bloques(piezas)
    datos = {}
    for ruta, lista in bloques.items():
        for a, b in lista:
            datos[(ruta, a)] = (a, preparar_bloque(ruta, a, b, filtros_pre.get(ruta, ""), cache_dir))
    r = np.sin(np.linspace(0, np.pi / 2, 2 * h))
    cortes = []
    prev_fin = None
    for j, p in enumerate(piezas):
        a0 = next(((a, x) for (rr, aa), (a, x) in datos.items() if rr == p["ruta"] and a <= p["ss"] + 1e-6
                   and a + x.size / SR >= p["ss"] + p["d"] * p["vel"] - 1e-6), None)
        if a0 is None:
            continue
        a_blk, x = a0
        largo_src = p["d"] * p["vel"]
        ia = int(round((p["ss"] - a_blk) * SR))
        ib = int(round((p["ss"] + largo_src - a_blk) * SR))
        s0, s1 = max(0, ia - h), min(x.size, ib + h)
        seg = x[s0:s1].astype(np.float64) * float(p.get("vol", 1.0))
        if abs(p["vel"] - 1.0) > 1e-6 and vel_modo == "atempo":
            from ..engine.audio import _atempo
            seg = filtrar_ffmpeg(seg, _atempo(p["vel"]), os.path.join(cache_dir, "tmp"), compensar=False)
            nn = int(round(seg.size / p["vel"]))
            seg = ajustar_largo(seg, nn)
            ia_rel, ib_rel = int(round((ia - s0) / p["vel"])), int(round((ib - s0) / p["vel"]))
        else:
            ia_rel, ib_rel = ia - s0, ib - s0
        w = np.ones(seg.size)
        ip = int(round(p["t"] * SR))
        if ia_rel >= h and w.size >= 2 * h:
            w[: 2 * h] = r
        else:              # la fuente empieza justo ahí: rampa corta para no dar clic
            k = min(w.size, int(0.004 * SR))
            w[:k] *= np.linspace(0, 1, k)
        if seg.size - ib_rel >= h and w.size >= 2 * h:
            w[-2 * h:] = r[::-1][-min(2 * h, w.size):]
        else:
            k = min(w.size, 2 * h)
            w[-k:] *= np.cos(np.linspace(0, np.pi / 2, k))
        d0 = ip - ia_rel
        if d0 < 0:
            seg, w = seg[-d0:], w[-d0:]
            d0 = 0
        m = min(seg.size, out.size - d0)
        if m > 0:
            out[d0:d0 + m] += seg[:m] * w[:m]
        if prev_fin is not None and abs(prev_fin - p["t"]) < 0.002:
            cortes.append({"t": round(p["t"], 4), "ref_b": p["ref"], "ref_a": piezas[j - 1]["ref"]})
        prev_fin = p["t"] + p["d"]
    out = out[:n]
    k = min(out.size, int(0.004 * SR))   # arranque del video sin clic
    out[:k] *= np.linspace(0, 1, k)
    return out, cortes


# ====================================================================== nivelación y cadena
def nivelar(x: np.ndarray, grupos: dict, modo: str) -> tuple[np.ndarray, dict]:
    """grupos = {nombre: [[a, b], ...] en segundos de salida}. Lleva cada grupo al nivel del que más habla."""
    if modo == "ninguno" or len(grupos) < 2:
        return x, {}
    niveles = {}
    for g, tr in grupos.items():
        partes = [x[int(a * SR):int(b * SR)] for a, b in tr if b - a > 0.05]
        partes = [p for p in partes if p.size]
        if not partes:
            continue
        s = np.concatenate(partes)
        e = env_rms_db(s, 0.05)
        act = s[e > (np.percentile(e, 95) - 25)] if s.size else s
        niveles[g] = (10 * np.log10(np.mean(act ** 2) + 1e-20), sum(b - a for a, b in tr))
    if len(niveles) < 2:
        return x, {}
    ref_g = max(niveles, key=lambda g: niveles[g][1])
    ref = niveles[ref_g][0]
    g_db = np.zeros(x.size)
    info = {}
    for g, (lv, _dur) in niveles.items():
        dif = float(np.clip(ref - lv, -LIMITE_NIVELAR_DB, LIMITE_NIVELAR_DB))
        info[g] = round(dif, 2)
        if abs(dif) < 0.3 or g == ref_g:
            continue
        for a, b in grupos[g]:
            i0, i1 = max(0, int((a - 0.12) * SR)), min(x.size, int((b + 0.15) * SR))
            g_db[i0:i1] = dif
    from scipy.signal import fftconvolve
    k = int(0.04 * SR)
    ker = np.hanning(k)
    ker /= ker.sum()
    g_db = fftconvolve(g_db, ker, mode="same")
    return x * 10 ** (g_db / 20), info


def grupos_hablante(piezas: list, palabras: list, modo: str) -> dict:
    if modo == "hablante" and any(w.get("hablante") for w in palabras):
        gr = {}
        for w in palabras:
            if w.get("hablante"):
                gr.setdefault(str(w["hablante"]), []).append([w["t0"], w["t1"]])
        return {g: fusionar(v, 0.3) for g, v in gr.items()}
    gr = {}
    for p in piezas:
        clave = p.get("hablante") or (p["ref"] if modo == "toma" else (p.get("medio") or p["ruta"]))
        gr.setdefault(str(clave), []).append([p["t"], p["t"] + p["d"]])
    return gr


def envolvente(x: np.ndarray, lufs_voz: float) -> np.ndarray:
    """Actividad de voz 0..1 por muestra: RMS de 20 ms entre (L − 26) y (L − 8) dB (L = sonoridad de la voz)."""
    e = env_rms_db(x, 0.02)
    lo, hi = lufs_voz - 26.0, lufs_voz - 8.0
    return np.clip((e - lo) / (hi - lo), 0.0, 1.0)


def tramos_voz(x: np.ndarray, lufs_voz: float, hueco: float = 0.25, min_dur: float = 0.08) -> list:
    """Tramos de salida con voz (para la música original y el informe)."""
    e = env_rms_db(x, 0.03)
    act = e > (lufs_voz - 22.0)
    if not act.any():
        return []
    d = np.diff(np.concatenate([[0], act.astype(np.int8), [0]]))
    a, b = np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]
    tr = [[i / SR, j / SR] for i, j in zip(a, b)]
    return [t for t in fusionar(tr, hueco) if t[1] - t[0] >= min_dur]


def pseudo_palabras(x: np.ndarray, lufs_voz: float) -> list[dict]:
    """Sin línea de F: «palabras» de 0.12–0.5 s sacadas de la energía de la voz (para el chequeo +10 dB)."""
    out = []
    for a, b in tramos_voz(x, lufs_voz, hueco=0.06, min_dur=0.06):
        n = max(1, int(np.ceil((b - a) / 0.45)))
        paso = (b - a) / n
        for k in range(n):
            out.append({"k": len(out), "p": "", "t0": round(a + k * paso, 4), "t1": round(a + (k + 1) * paso, 4),
                        "origen": "energia"})
    return out


def construir(plan, spec: dict, info: dict, cache_dir: str, log=print) -> dict:
    """Voz completa en la salida. → {x (n,), piezas, cortes, grupos, nivelacion_db, lufs, ganancia_db, avisos,
    rutas_voz, rutas_ambiente}."""
    n = int(round(plan.total * SR))
    sv = spec["voz"]
    rutas_voz, rutas_amb, avisos = clasificar_fuentes(plan, spec, info["col"], info["palabras"])
    piezas, av2 = piezas_plan(plan, spec, info["col"], rutas_voz, log=log)
    avisos += av2
    res = {"x": np.zeros(n), "piezas": piezas, "cortes": [], "grupos": {}, "nivelacion_db": {}, "lufs": None,
           "ganancia_db": 0.0, "avisos": avisos, "rutas_voz": sorted(rutas_voz), "rutas_ambiente": sorted(rutas_amb)}
    if not piezas:
        return res
    filtros = {}
    for p in piezas:
        filtros[p["ruta"]] = filtro_pre(cadena(sv, ya_limpia=p.get("ya_limpia", False)))
    x, cortes = ensamblar(piezas, n, cache_dir, filtros, float(sv.get("microfundido_ms", 12.0)),
                          sv.get("velocidad", "silenciar"))
    grupos = grupos_hablante(piezas, info["palabras"], sv.get("nivelar_por", "hablante"))
    x, niv = nivelar(x, grupos, sv.get("nivelar_por", "hablante"))
    post = filtro_post(cadena(sv))
    if post and np.abs(x).max() > 1e-6:
        x = filtrar_ffmpeg(x, post, os.path.join(cache_dir, "tmp"))
    L = lufs(np.stack([x, x], 1))
    objetivo = float(sv.get("lufs_voz", -16.0))
    g = 0.0
    if np.isfinite(L):
        g = objetivo - L
        x = x * 10 ** (g / 20)
    res.update(x=x, cortes=cortes, grupos={k: len(v) for k, v in grupos.items()}, nivelacion_db=niv,
               lufs=objetivo if np.isfinite(L) else None, ganancia_db=round(g, 2), cadena_pre=filtros,
               cadena_post=post)
    return res
