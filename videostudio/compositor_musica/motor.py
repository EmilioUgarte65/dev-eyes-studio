# -*- coding: utf-8 -*-
"""API principal: de un género o una partitura a un WAV amarrado a los cortes (mismo contrato que `musica_original.generar_musica`)."""
from __future__ import annotations

import hashlib
import json
import math
import os
import time

import numpy as np

from videostudio.musica_original import dsp
from videostudio.musica_original.dsp import SR
from videostudio.musica_original.musica import ruta_beats

from . import compositor, medidor, mezcla, sonidos
from .partitura import validar

VERSION = 1
FINALES = ("corto", "seco", "fundido")
DUR_MAX = 600.0


def _semilla(s) -> int:
    if isinstance(s, (int, np.integer)) and not isinstance(s, bool):
        return int(s) & 0x7FFFFFFF
    return int(hashlib.sha1(str(s).encode("utf-8")).hexdigest()[:7], 16)


def generar(salida_wav: str, *, duracion: float, genero: str | None = None, partitura=None, golpes=(), secciones=None, semilla=0, final: str = "corto",
            voz_tramos=None, objetivo_lufs: float | None = -14.5, stems: str | None = None, bpm: float | None = None, pico_dbfs: float = -1.6,
            entrada: float | None = None, variante: int | None = None, _rapida: bool = False) -> dict:
    """Compone, toca y mezcla la música y escribe `salida_wav` (48 kHz estéreo 16 bits, largo EXACTO) y su `.beats.json`.

    - `genero`: clave o texto libre en español («algo tropical para una taquería»). `partitura`: dict/JSON `deveyes-partitura/1` (manda sobre `genero`).
    - `golpes`: cortes en segundos o {t, tipo: corte|principal|final, fuerza}; impacto EXACTO en cada uno, subida hacia el principal.
    - `secciones`: None (automáticas) o [{t0, t1, tipo, energia}] / [[tipo, t0, t1, energia]].
    - `voz_tramos`: [(t0, t1)] donde alguien habla: ahí no hay melodía y el arreglo se adelgaza.
    - `final`: corto (golpe y caída natural) | seco | fundido. `semilla`: misma semilla, misma música (elige variante si no se da).
    - `entrada`: segundo en que arranca la música (antes, silencio).
    Regresa {ruta, beats_json, bpm, beats, compases, golpes, principales, final_t, final, secciones, risers, lufs, pico_dbtp, pico_dbfs, dur, estilo,
    genero, variante, semilla, error_rejilla_ms, reduccion_limitador_db, avisos, numba, banco, creditos, analisis, segundos} (+ stems)."""
    t_ini = time.perf_counter()
    if entrada:
        return _con_entrada(float(entrada), salida_wav, duracion=duracion, genero=genero, partitura=partitura, golpes=golpes, secciones=secciones, semilla=semilla,
                            final=final, voz_tramos=voz_tramos, objetivo_lufs=objetivo_lufs, stems=stems, bpm=bpm, pico_dbfs=pico_dbfs, variante=variante)
    duracion = float(duracion)
    if not math.isfinite(duracion) or duracion < 0.5:
        raise ValueError("la duración mínima es 0.5 s")
    if duracion > DUR_MAX:
        raise ValueError(f"la duración máxima es {DUR_MAX:.0f} s")
    if final not in FINALES:
        raise ValueError(f"final '{final}' desconocido (hay: {', '.join(FINALES)})")
    sem = _semilla(semilla)
    if partitura is None:
        from . import recetas as G
        from .resolver import resolver
        clave = genero if genero in G.GENEROS else resolver(genero or "pop")["genero"]
        n_v = G.receta(clave)["n_variantes"]
        partitura = {"genero": clave, "variante": sem % n_v if variante is None else variante}
    elif isinstance(partitura, dict) and genero and not partitura.get("genero") and not partitura.get("_lista"):
        partitura = {**partitura, "genero": genero}
    if not sonidos.disponible() and not os.environ.get("DEVEYES_SIN_DESCARGAS"):
        try:
            sonidos.preparar()
        except sonidos.SinBanco:
            pass
    part = validar(partitura)
    avisos = list(part["avisos"])
    gs = list(golpes or ()) or list(part["golpes"])
    if final == "corto" and part["final"]:
        final = part["final"]
    pl = compositor.planear(part, duracion, gs, secciones, final, voz_tramos, bpm)
    arr = compositor.Arreglo(pl, sem).componer()
    avisos += pl.avisos
    t_comp = time.perf_counter()
    partes = {} if stems else None
    x, med = mezcla.mezclar(arr, sem, objetivo_lufs=objetivo_lufs, pico_dbfs=pico_dbfs, final=final, partes=partes, rapida=_rapida)
    if not med["banco"]:
        avisos.append("sin el banco de instrumentos (no se pudo bajar): suena con sintetizadores")
    if med.get("aviso"):
        avisos.append(med["aviso"])
    n = int(round(duracion * SR))
    ruta = os.path.abspath(salida_wav)
    dsp.escribir_wav(ruta, x[:n])
    L = medidor.lufs(x)
    tp = medidor.pico_dbtp(x)
    b_fin = pl.mapa.beat(duracion)
    beats = [round(pl.mapa.t(k), 4) for k in range(0, int(math.ceil(b_fin - 1e-6)))]
    compases = [round(pl.mapa.t(b0), 4) for b0, _, _ in pl.compases]
    if pl.final_t is not None and (not compases or pl.final_t - compases[-1] > 0.05):
        compases.append(round(pl.final_t, 4))
    secs = [{"t0": round(s["t0"], 3), "t1": round(s["t1"], 3), "tipo": s["tipo"], "energia": round(s["energia"], 2)} for s in pl.secs]
    if pl.final_t is not None and duracion - pl.final_t > 1e-3:
        secs.append({"t0": round(pl.final_t, 3), "t1": round(duracion, 3), "tipo": "outro", "energia": 0.3})
    res = {"ruta": ruta, "dur": round(n / SR, 6), "estilo": part["genero"], "genero": part["genero"], "variante": part["variante"], "semilla": semilla, "bpm": round(pl.bpm, 3),
           "beats": beats, "compases": compases, "golpes": [round(t, 4) for t in pl.golpes_t], "principales": [round(t, 4) for t in pl.principales],
           "final_t": None if pl.final_t is None else round(pl.final_t, 4), "final": final, "secciones": secs, "risers": arr.risers, "lufs": round(L, 2), "pico_dbtp": round(tp, 2),
           "pico_dbfs": round(dsp.pico_dbfs(x), 2), "error_rejilla_ms": round(pl.error * 1000, 1), "reduccion_limitador_db": round(med["reduccion"], 2), "avisos": avisos,
           "numba": dsp.numba_activo(), "banco": med["banco"], "creditos": sonidos.CREDITOS if med["banco"] else "", "analisis": _analisis(arr, med),
           "segundos": {"componer": round(t_comp - t_ini, 2), "total": 0.0}}
    res["beats_json"] = _escribir_beats(ruta, res, pl, duracion)
    if partes:
        res.update(_stems(stems, partes, med["ganancia"], n))
    res["segundos"]["total"] = round(time.perf_counter() - t_ini, 2)
    return res


def _con_entrada(entrada: float, salida_wav: str, **k) -> dict:
    """La música arranca en `entrada`; antes, silencio."""
    dur = float(k["duracion"])
    if not 0.0 <= entrada < dur - 0.5:
        raise ValueError(f"entrada {entrada:.3f} s fuera de la duración ({dur:.3f} s)")

    def mover(g):
        if isinstance(g, dict):
            return {**g, "t": float(g.get("t", g.get("tiempo", 0))) - entrada}
        return [float(g[0]) - entrada, *g[1:]] if isinstance(g, (list, tuple)) else float(g) - entrada
    k["golpes"] = [g for g in map(mover, k["golpes"] or ()) if compositor.normalizar_golpes([g], dur)[0]]
    k["voz_tramos"] = [(float(v[0]) - entrada, float(v[1]) - entrada) for v in (k["voz_tramos"] or ()) if float(v[1]) > entrada]
    k["secciones"] = [{**s, "t0": max(0, s["t0"] - entrada), "t1": s["t1"] - entrada} if isinstance(s, dict) else [s[0], max(0, s[1] - entrada), s[2] - entrada, *s[3:]]
                      for s in k["secciones"]] if k["secciones"] else None
    k["duracion"] = dur - entrada
    r = generar(salida_wav, **k)
    ni = int(round(entrada * SR))
    total = int(round(dur * SR))

    def correr(ruta):
        x = dsp.leer_audio(ruta)
        dsp.escribir_wav(ruta, np.concatenate([np.zeros((ni, 2)), x])[:total])
    for w in [r["ruta"], *(r.get("stems") or {}).values()]:
        correr(w)

    def s_(v):
        return round(v + entrada, 4)
    for c in ("beats", "compases", "golpes", "principales"):
        r[c] = [s_(v) for v in r[c]]
    r["risers"] = [[s_(a), s_(b)] for a, b in r["risers"]]
    r["secciones"] = [{**s, "t0": s_(s["t0"]), "t1": s_(s["t1"])} for s in r["secciones"]]
    r["final_t"] = None if r["final_t"] is None else s_(r["final_t"])
    r["dur"], r["entrada"] = round(total / SR, 6), entrada
    with open(r["beats_json"], encoding="utf-8") as fh:
        d = json.load(fh)
    for c in ("beats", "downbeats", "golpes", "principales"):
        d[c] = [round(v + entrada, 3) for v in d[c]]
    d["secciones"], d["risers"], d["dur"], d["entrada"] = r["secciones"], r["risers"], round(dur, 3), entrada
    d["primer_beat"] = d["beat0"] = d["beats"][0] if d["beats"] else 0.0
    d["primer_downbeat"] = d["downbeat0"] = d["downbeats"][0] if d["downbeats"] else None
    d["silencios"], d["inicio_sonido"] = [[0.0, round(entrada, 3)]], round(entrada, 3)
    d["final"]["t"] = r["final_t"]
    _json(r["beats_json"], d)
    return r


def _analisis(arr, med: dict) -> dict:
    """Resumen de lo que se tocó (lo usa el crítico)."""
    pl = arr.pl
    notas = {}
    for pid, evs in arr.notas.items():
        notas[pid] = {"instrumento": mezcla.instrumento_de(arr, pid), "papel": next((p["papel"] for p in arr.p["pistas"] if p["id"] == pid), "melodia"),
                      "eventos": [[round(t, 4), round(d, 3), round(m, 1), v] for t, d, m, v, ex in evs if not ex.get("apagada")][:4000]}
    return {"notas": notas, "bateria": [[round(t, 4), p, v] for t, p, v in arr.bat][:6000], "acordes": [[round(pl.mapa.t(a), 3), round(pl.mapa.t(b), 3), list(c["pcs"]), c["nombre"]] for a, b, c in pl.acordes],
            "escala": sorted(pl.esc_pcs), "perfil": arr.p["perfil"], "kit": arr.p["kit"], "humano": arr.p["humano"], "espacio": arr.p["espacio"], "compas": arr.p["compas"],
            "silencios": [[round(arr.seg(a), 3), round(arr.seg(b), 3)] for a, b, _ in arr.silencios], "voz": [list(v) for v in pl.voz], "balance_corregido_db": med.get("balance_corregido_db"),
            "pulsos": pl.pulsos, "tipo_golpe": arr.p["tipo_golpe"]}


def _json(ruta: str, d: dict) -> None:
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, ruta)


def _escribir_beats(ruta: str, res: dict, pl, dur: float) -> str:
    """Mismo esquema que el análisis de audio de VideoStudio (la rejilla es exacta, no estimada)."""
    downs = res["compases"]
    ene = [round(next((s["energia"] for s in res["secciones"] if s["t0"] - 1e-6 <= c < s["t1"]), 0.3), 2) for c in downs]
    b = [round(t, 3) for t in res["beats"]]
    d = {"tipo": "audio", "origen": "compositor_musica", "version": VERSION, "dur": round(dur, 3), "bpm": round(pl.bpm, 3), "bpm_inicial": round(pl.bpm, 3), "calidad_rejilla": 1.0,
         "primer_beat": b[0] if b else 0.0, "inicio_sonido": 0.0, "beats_por_compas": pl.pulsos, "compas_s": round(pl.pulsos * 60 / pl.bpm, 4),
         "primer_downbeat": round(downs[0], 3) if downs else None, "secciones": res["secciones"], "golpes": [round(t, 3) for t in res["golpes"]], "silencios": [],
         "beats": b, "downbeats": [round(t, 3) for t in downs], "energia_compas": ene, "motor": "compositor", "beat0": b[0] if b else 0.0,
         "downbeat0": round(downs[0], 3) if downs else None, "estilo": res["estilo"], "genero": res["genero"], "variante": res["variante"], "semilla": res["semilla"],
         "principales": res["principales"], "final": {"t": res["final_t"], "tipo": res["final"]}, "risers": res["risers"], "lufs": res["lufs"], "pico_dbtp": res["pico_dbtp"]}
    destino = ruta_beats(ruta)
    _json(destino, d)
    return destino


def _stems(carpeta: str, partes: dict, ganancia: float, n: int) -> dict:
    os.makedirs(carpeta, exist_ok=True)
    pk = max(float(np.abs(x).max()) for x in partes.values()) * ganancia
    at = min(1.0, 10 ** (-1.0 / 20) / max(pk, 1e-12))
    rutas = {nom: dsp.escribir_wav(os.path.join(os.path.abspath(carpeta), f"{nom}.wav"), np.asarray(x[:n], np.float64) * (ganancia * at)) for nom, x in partes.items()}
    return {"stems": rutas, "stems_atenuacion_db": round(-20 * math.log10(at), 2)}


def generar_en_carpeta(carpeta: str, *, duracion: float, **k) -> dict:
    """Como `generar`, con nombre por hash de los parámetros; si ya existe se reutiliza (regresa lo del beats.json)."""
    h = hashlib.sha1(json.dumps(["cm", VERSION, round(float(duracion), 4), k], sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()[:14]
    ruta = os.path.join(carpeta, f"pieza_{h}.wav")
    bj = ruta_beats(ruta)
    if os.path.isfile(ruta) and os.path.isfile(bj):
        with open(bj, encoding="utf-8") as fh:
            d = json.load(fh)
        return {"ruta": os.path.abspath(ruta), "beats_json": bj, "desde_cache": True, "bpm": d["bpm"], "beats": d["beats"], "compases": d["downbeats"], "golpes": d["golpes"],
                "principales": d["principales"], "lufs": d["lufs"], "pico_dbtp": d["pico_dbtp"], "dur": d["dur"], "estilo": d["estilo"], "genero": d["genero"], "secciones": d["secciones"],
                "final_t": d["final"]["t"], "risers": d["risers"]}
    r = generar(ruta, duracion=duracion, **k)
    r["desde_cache"] = False
    return r


def calentar() -> float:
    """Compila (una vez por máquina, ~20 s) y carga todo para que la primera pieza no espere. Regresa los segundos que tardó."""
    import tempfile
    t = time.perf_counter()
    with tempfile.TemporaryDirectory() as d:
        generar(os.path.join(d, "c.wav"), duracion=2.0, genero="videojuego_pelea", golpes=[0, 1.0])
        generar(os.path.join(d, "d.wav"), duracion=1.5, genero="house")
    return round(time.perf_counter() - t, 1)


def previa(genero: str | None = None, partitura=None, *, salida_wav: str | None = None, duracion: float = 8.0, semilla=0, variante: int | None = None) -> dict:
    """Muestra corta y rápida (intro → drop → final) para elegir género o probar una partitura."""
    import tempfile
    if salida_wav is None:
        base = os.environ.get("DEVEYES_CACHE") or os.path.join(tempfile.gettempdir(), "deveyes_cache")
        h = hashlib.sha1(json.dumps([VERSION, genero, partitura, duracion, semilla, variante], sort_keys=True, default=str).encode()).hexdigest()[:14]
        salida_wav = os.path.join(base, "musica_previas", h + ".wav")
        if os.path.isfile(salida_wav) and os.path.isfile(ruta_beats(salida_wav)):
            return {"ruta": salida_wav, "beats_json": ruta_beats(salida_wav), "desde_cache": True}
    d = max(3.0, min(20.0, float(duracion)))
    r = generar(salida_wav, duracion=d, genero=genero, partitura=partitura, semilla=semilla, variante=variante, _rapida=True)
    r["desde_cache"] = False
    return r
