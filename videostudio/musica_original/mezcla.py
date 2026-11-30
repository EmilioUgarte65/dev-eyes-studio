# -*- coding: utf-8 -*-
"""Pre-mezcla de música + efectos (+ voz opcional) con la receta de la persecución v3 de los videos de referencia.

    from videostudio.musica_original import mezclar
    r = mezclar(["musica.wav", {"ruta": "check.wav", "t": 13.57, "bus": "fx"}], "cama.wav",
                voz=[{"ruta": "vo/gancho.wav", "t": 0.06}])
    r["lufs"], r["pico_dbtp"], r["agache_max_db"]

1. Buses `voz`, `musica`, `fx`. Cada pista: {ruta|audio, t (s), bus, vol_db, pan}. Un texto suelto = música en t=0.
2. Voz: pasaaltos 90 Hz + un poco de presencia (2.5–5 kHz) para que corte sobre la música.
3. **Agacharse por bandas bajo la voz:** envolvente RMS de 20 ms de la voz → 0..1 entre −42 y −24 dB; anticipación de
   30 ms, ataque 15 ms y salida 220 ms (bloques de 1 ms). La música se parte en 3 bandas complementarias (220 Hz y
   5.5 kHz): **medios −11 dB, graves y agudos −4.5 dB**. Los efectos bajan −6 dB mientras habla. Se entiende la voz sin
   que la música "desaparezca".
4. **Niveles por sonoridad medida** (LUFS, BS.1770): voz −16, música −23, efectos −24; la suma se lleva al objetivo
   (−14.5 LUFS) y un **limitador con anticipación** (techo −1.6 dBFS de muestra y −1.4 dBTP) deja el pico real < −1 dBTP.
5. Fundido final de 0.12 s.

El motor de Dev-eyes Studio hace su propia mezcla final (engine/audio.py); esto sirve para preparar una "cama" de música
+ efectos en un solo WAV (entra al plan como una sola pista) o para flujos propios.
"""
from __future__ import annotations

import math
import os

import numpy as np

from . import dsp
from .dsp import SR

NIVELES = {"voz": -16.0, "musica": -23.0, "fx": -24.0}
AGACHE = {"medios_db": -11.0, "extremos_db": -4.5, "fx_db": -6.0, "anticipacion": 0.03, "ataque": 0.015,
          "salida": 0.22, "umbral_db": (-42.0, -24.0), "cortes": (220.0, 5500.0)}
BUSES = ("voz", "musica", "fx")


def _cargar(p) -> np.ndarray:
    if isinstance(p, np.ndarray):
        return dsp.estereo(p)
    return dsp.leer_audio(str(p))


def _normalizar_pistas(pistas, voz) -> list[dict]:
    out = []
    for i, p in enumerate(pistas or []):
        if isinstance(p, (str, os.PathLike)):
            out.append({"fuente": str(p), "t": 0.0, "bus": "musica", "vol_db": 0.0, "pan": None})
            continue
        if isinstance(p, np.ndarray):
            out.append({"fuente": p, "t": 0.0, "bus": "musica" if i == 0 else "fx", "vol_db": 0.0, "pan": None})
            continue
        fuente = p.get("audio") if p.get("audio") is not None else p.get("ruta")
        if fuente is None:
            raise ValueError(f"pista {i}: falta 'ruta' o 'audio'")
        bus = p.get("bus", "fx")
        if bus not in BUSES:
            raise ValueError(f"pista {i}: bus '{bus}' desconocido (hay: {', '.join(BUSES)})")
        out.append({"fuente": fuente, "t": float(p.get("t", 0.0)), "bus": bus, "vol_db": float(p.get("vol_db", 0.0)),
                    "pan": p.get("pan")})
    if voz is not None:
        lista = voz if isinstance(voz, (list, tuple)) else [voz]
        for v in lista:
            if isinstance(v, (str, os.PathLike, np.ndarray)):
                out.append({"fuente": v if isinstance(v, np.ndarray) else str(v), "t": 0.0, "bus": "voz", "vol_db": 0.0,
                            "pan": None})
            else:
                fuente = v.get("audio") if v.get("audio") is not None else v.get("ruta")
                out.append({"fuente": fuente, "t": float(v.get("t", 0.0)), "bus": "voz",
                            "vol_db": float(v.get("vol_db", 0.0)), "pan": None})
    return out


def _poner(dst: np.ndarray, x: np.ndarray, t: float, vol: float, pan):
    if pan is not None:
        x = dsp.pan(x.mean(axis=1), float(pan))
    i0 = int(round(t * SR))
    if i0 < 0:
        x = x[-i0:]
        i0 = 0
    m = min(x.shape[0], dst.shape[0] - i0)
    if m > 0:
        dst[i0:i0 + m] += x[:m] * vol


def curva_agache(voz_mono: np.ndarray, *, anticipacion: float = 0.03, ataque: float = 0.015, salida: float = 0.22,
                 umbral_db=(-42.0, -24.0), **_ignorar) -> np.ndarray:
    """0..1 por muestra: cuánto se agacha la música (1 = del todo). La voz debe venir ya a su nivel (≈ −16 LUFS)."""
    n = voz_mono.shape[0]
    w = max(1, int(0.02 * SR))
    env = np.sqrt(np.maximum(np.convolve(voz_mono ** 2, np.ones(w) / w, "same"), 0.0))
    db = 20 * np.log10(env + 1e-9)
    lo, hi = umbral_db
    g = np.clip((db - lo) / (hi - lo), 0.0, 1.0)
    a = int(anticipacion * SR)
    if a > 0:
        g = np.concatenate([g[a:], np.zeros(min(a, n))])[:n]
    B = 48
    nb = -(-n // B)
    gb = np.concatenate([g, np.zeros(nb * B - n)]).reshape(nb, B).max(axis=1)
    a_at, a_re = math.exp(-B / (ataque * SR)), math.exp(-B / (salida * SR))
    sm = np.empty(nb)
    y = 0.0
    for i in range(nb):
        v = gb[i]
        y = v + (y - v) * (a_at if v > y else a_re)
        sm[i] = y
    # interpolación lineal entre bloques para que no haya escalones
    xs = np.arange(nb) * B + B / 2
    return np.interp(np.arange(n), xs, sm)


def agachar(musica: np.ndarray, curva: np.ndarray, *, medios_db: float = -11.0, extremos_db: float = -4.5,
            cortes=(220.0, 5500.0), **_ignorar) -> np.ndarray:
    """Agacha la música por bandas según `curva` (0..1): medios `medios_db`, graves y agudos `extremos_db`."""
    graves, medios, agudos = dsp.bandas3(musica, cortes[0], cortes[1])
    gm = 10 ** (medios_db * curva / 20)
    ge = 10 ** (extremos_db * curva / 20)
    return medios * gm[:, None] + (graves + agudos) * ge[:, None]


def mezclar(pistas, salida_wav: str, *, voz=None, objetivo_lufs: float = -14.5, pico_dbfs: float = -1.6,
            duracion: float | None = None, niveles: dict | None = None, agache: dict | None = None,
            realzar_voz: bool = True, fundido_final: float = 0.12) -> dict:
    """Mezcla pistas (música, efectos, voz) y escribe `salida_wav` (48 kHz estéreo 16 bits). Ver docstring del módulo.

    Regresa {ruta, dur, lufs, pico_dbfs, pico_dbtp, buses: {bus: {lufs_medido, ganancia_db}}, agache_max_db,
    reduccion_limitador_db, avisos}."""
    niv = {**NIVELES, **(niveles or {})}
    ag = {**AGACHE, **(agache or {})}
    lista = _normalizar_pistas(pistas, voz)
    if not lista:
        raise ValueError("no hay pistas que mezclar")
    cargadas = [(p, _cargar(p["fuente"])) for p in lista]
    if duracion is None:
        fin = max(p["t"] + x.shape[0] / SR for p, x in cargadas)
    else:
        fin = float(duracion)
    n = int(round(fin * SR))
    buses = {b: np.zeros((n, 2)) for b in BUSES}
    avisos = []
    for p, x in cargadas:
        if p["t"] * SR >= n:
            avisos.append(f"pista en {p['t']:.2f} s empieza después del final; se ignora")
            continue
        _poner(buses[p["bus"]], x, p["t"], 10 ** (p["vol_db"] / 20), p["pan"])

    medidas = {}
    # voz: limpieza, presencia y nivel ANTES de calcular el agache (umbrales absolutos)
    v = buses["voz"].mean(axis=1)
    hay_voz = bool(np.any(v))
    if hay_voz:
        if realzar_voz:
            v = dsp.filtrar(v, "hp", 90)
            v = v + dsp.filtrar(v, "bp", (2500, 5000)) * 0.18
        L = dsp.lufs(v)
        gv = 10 ** ((niv["voz"] - L) / 20) if math.isfinite(L) else 1.0
        v = v * gv
        medidas["voz"] = {"lufs_medido": round(L, 2), "ganancia_db": round(20 * math.log10(gv), 2)}
        curva = curva_agache(v, **ag)
    else:
        curva = np.zeros(n)
    mus = dsp.filtrar(buses["musica"], "hp", 32) if np.any(buses["musica"]) else buses["musica"]
    fx = buses["fx"]
    salida = np.stack([v, v], 1) if hay_voz else np.zeros((n, 2))
    for nombre, x in (("musica", mus), ("fx", fx)):
        if not np.any(x):
            continue
        L = dsp.lufs(x)
        g = 10 ** ((niv[nombre] - L) / 20) if math.isfinite(L) else 1.0
        medidas[nombre] = {"lufs_medido": round(L, 2), "ganancia_db": round(20 * math.log10(g), 2)}
        if hay_voz:
            x = agachar(x, curva, **ag) if nombre == "musica" else x * (10 ** (ag["fx_db"] * curva / 20))[:, None]
        salida += x * g
    L = dsp.lufs(salida)
    if math.isfinite(L) and objetivo_lufs is not None:
        salida *= 10 ** ((objetivo_lufs - L) / 20)
    salida, red = dsp.limitar(salida, pico_dbfs, pico_dbfs + 0.2)
    if fundido_final and n > 0:
        f = min(n, int(fundido_final * SR))
        salida[-f:] *= (np.linspace(1, 0, f) ** 2)[:, None]
    ruta = os.path.abspath(salida_wav)
    dsp.escribir_wav(ruta, salida)
    return {"ruta": ruta, "dur": round(n / SR, 6), "lufs": round(dsp.lufs(salida), 2),
            "pico_dbfs": round(dsp.pico_dbfs(salida), 2), "pico_dbtp": round(dsp.pico_dbtp(salida), 2),
            "buses": medidas, "agache_max_db": round(ag["medios_db"] * float(curva.max()), 2) if hay_voz else 0.0,
            "reduccion_limitador_db": round(red, 2), "avisos": avisos}
