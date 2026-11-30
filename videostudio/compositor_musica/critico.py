# -*- coding: utf-8 -*-
"""Crítico por medición: no oye, mide. `evaluar(wav, info)` → {puntaje 0-100, problemas, medidas}.

Mira: golpes a tiempo, balance de graves/medios/agudos contra el perfil del género, arco de densidad, repetición, dinámica, notas fuera
del acorde y choques, lodo en los graves, silencios, saturación y señas de «MIDI barato» (velocidades iguales, todo a tiempo de máquina,
sin ambiente, estéreo plano). Un puntaje alto NO garantiza que guste: dice que no tiene defectos medibles.
"""
from __future__ import annotations

import json
import math
import os

import numpy as np

from videostudio.musica_original import dsp
from videostudio.musica_original.dsp import SR

from . import mezcla, medidor
from .recetas import PERFILES

HOP = 240


def flujo(x: np.ndarray) -> np.ndarray:
    """Envolvente de ataques (flujo espectral, 5 ms por cuadro)."""
    m = x.mean(1).astype(np.float32)
    N = 1024
    m = np.pad(m, (N // 2, N))
    k = np.lib.stride_tricks.sliding_window_view(m, N)[::HOP]
    S = np.log1p(60 * np.abs(np.fft.rfft(k * np.hanning(N).astype(np.float32), axis=1)))
    d = np.maximum(0, np.diff(S, axis=0)).sum(1)
    return np.concatenate([[d[0] if len(d) else 0.0], d])


def ataques(fl: np.ndarray) -> np.ndarray:
    """Tiempos (s) de los ataques."""
    if fl.size < 5:
        return np.zeros(0)
    med = np.median(fl) + 1e-9
    w = 11
    loc = np.convolve(np.pad(fl, w, "edge"), np.ones(2 * w + 1) / (2 * w + 1), "same")[w:-w]
    pk = (fl[1:-1] > fl[:-2]) & (fl[1:-1] >= fl[2:]) & (fl[1:-1] > loc[1:-1] * 1.35) & (fl[1:-1] > med * 1.15)
    return (np.flatnonzero(pk) + 1) * HOP / SR


def medidas(wav) -> dict:
    """Medidas del audio solo (sirve también para comparar con un video de referencia)."""
    x = wav if isinstance(wav, np.ndarray) else dsp.leer_audio(wav)
    x = dsp.estereo(x)
    n = x.shape[0]
    fl = flujo(x)
    at = ataques(fl)
    cur = medidor.sonoridad_corta(x)
    viva = cur[cur > -50]
    M, S = (x[:, 0] + x[:, 1]) / 2, (x[:, 0] - x[:, 1]) / 2
    em, es = float((M ** 2).mean()), float((S ** 2).mean())
    d = {"dur": n / SR, "lufs": medidor.lufs(x), "dbtp": medidor.pico_dbtp(x), "cresta_db": dsp.pico_dbfs(x) - dsp.rms_dbfs(x),
         "rango_db": float(np.percentile(viva, 92) - np.percentile(viva, 12)) if viva.size > 5 else 0.0, "ataques_s": len(at) / max(0.1, n / SR),
         "bandas": [round(float(v), 1) for v in mezcla.medir_bandas(x)], "estereo_db": 10 * math.log10((es + 1e-12) / (em + 1e-12)),
         "pegada": float(np.percentile(fl, 96) / (np.median(fl) + 1e-9)), "correlacion": float(np.corrcoef(x[:, 0], x[:, 1])[0, 1]) if em > 1e-10 else 1.0}
    return d | {"_flujo": fl, "_ataques": at, "_curva": cur, "_x": x}


def evaluar(wav, info: dict | None = None) -> dict:
    """`info` = lo que regresó `generar` (o None: solo audio; si existe el .beats.json se usa). → {puntaje, problemas, medidas, aprobado}."""
    prob: list[str] = []
    pena = 0.0

    def mal(puntos, txt):
        nonlocal pena
        pena += puntos
        prob.append(txt)
    m = medidas(wav)
    info = dict(info or {})
    if not info and isinstance(wav, str):
        bj = os.path.splitext(wav)[0] + ".beats.json"
        if os.path.isfile(bj):
            with open(bj, encoding="utf-8") as fh:
                info = json.load(fh)
    an = info.get("analisis") or {}
    x, cur = m["_x"], m["_curva"]
    dur = m["dur"]
    # 1) nivel y saturación
    if m["dbtp"] > -0.9:
        mal(15, f"pico real {m['dbtp']:.1f} dBTP (tope −1)")
    if abs(m["lufs"] + 14.5) > 1.2:
        mal(6, f"sonoridad {m['lufs']:.1f} LUFS (objetivo −14.5)")
    topes = int(np.sum(np.abs(x) > 0.985))
    if topes > 8:
        mal(10, f"{topes} muestras saturadas")
    # 2) silencios no pedidos
    sil_ok = [tuple(s) for s in an.get("silencios", [])]
    fin = info.get("final_t") or dur
    mudos = [i / 10 for i, v in enumerate(cur) if v < -46 and 0.3 < i / 10 < fin - 0.3 and not any(a - 0.4 < i / 10 < b + 0.4 for a, b in sil_ok)]
    if len(mudos) >= 4:
        mal(8, f"silencio cerca de {mudos[0]:.1f} s")
    # 3) golpes
    hits = [t for t in info.get("golpes", []) if 0.04 < t < dur - 0.05]
    errs = []
    completa = x.mean(1)
    senales = (completa, np.diff(completa, prepend=0.0))      # toda la banda y los agudos (a un 808 de 50 Hz lo delata el ataque)
    for t in hits:
        i = int(t * SR)
        mejor, saltos = [], []
        for mono in senales:
            tramo = mono[max(0, i - 12 * HOP): i + 14 * HOP]
            e = 10 * np.log10((tramo[: len(tramo) // HOP * HOP].reshape(-1, HOP) ** 2).mean(1) + 1e-12)
            if len(e) < 22:
                continue
            c = len(e) - 14                                   # cuadro del golpe
            sube = np.array([e[k] - e[max(0, k - 4):k].max() for k in range(c - 7, c + 8)])      # cuánto sube sobre lo de antes
            mejor.append(abs(int(np.argmax(sube >= 0.6 * sube.max())) - 7) * HOP / SR * 1000 if sube.max() > 1.5 else 99.0)
            saltos.append(float(e[c:c + 12].max() - np.median(e[:c - 1])))
        if not mejor:
            continue
        if min(mejor) < 99:
            errs.append(min(mejor))
        if max(saltos) < 2.5:
            mal(3, f"el golpe de {t:.2f} s no resalta ({max(saltos):+.1f} dB)")
    if errs and np.max(errs) > 16:
        mal(6, f"un golpe cae {max(errs):.0f} ms fuera")
    m["golpe_error_ms"] = round(float(np.max(errs)), 1) if errs else 0.0
    # 4) balance por género
    perf = an.get("perfil")
    if perf in PERFILES:
        obj = np.array(PERFILES[perf], float)
        d = np.array(m["bandas"]) - obj
        d -= d[1:8].mean()
        m["desbalance_db"] = [round(float(v), 1) for v in d]
        peor = float(np.abs(d[1:8]).max())
        prom = float(np.abs(d[1:8]).mean())
        if prom > 3.0:
            mal(min(12, (prom - 3) * 4), f"balance a {prom:.1f} dB del género (peor banda {int(np.argmax(np.abs(d[1:8])))+1}: {d[1:8][int(np.argmax(np.abs(d[1:8])))]:+.1f} dB)")
        elif peor > 7:
            mal(3, f"una banda a {peor:.1f} dB del género")
        pena += 0.9 * prom                               # fino: entre dos piezas sin defectos, gana la más cerca del perfil
        corr = an.get("balance_corregido_db")
        if corr:
            pena += 0.6 * float(np.abs(np.array(corr[1:8])).mean())
        if corr and float(np.abs(np.array(corr[1:8])).mean()) > 5.5:
            mal(3, "la mezcla necesitó mucha ecualización (arreglo desbalanceado)")
        if d[0] + d[1] < -12 and perf not in ("piano", "ambient", "acustico", "comedia", "chip"):
            mal(4, "sin graves")
    # 5) arco: la sonoridad y los ataques siguen la energía pedida
    secs = [s for s in info.get("secciones", []) if s["t1"] - s["t0"] > 1.0 and s["t0"] < fin - 0.5]
    if len(secs) >= 2:
        E, Lz = [], []
        for s in secs:
            a, b = int(s["t0"] * 10) + 2, int(min(s["t1"], fin) * 10) - 2
            if b - a >= 5:
                E.append(s["energia"])
                Lz.append(float(np.mean(cur[a:b])) + 2.0 * float(np.sum((m["_ataques"] > s["t0"]) & (m["_ataques"] < s["t1"]))) / (s["t1"] - s["t0"]) / 4)
        if len(E) >= 2 and max(E) - min(E) > 0.2:
            i, j = int(np.argmax(E)), int(np.argmin(E))
            m["arco_db"] = round(Lz[i] - Lz[j], 1)
            if Lz[i] - Lz[j] < 0.6:
                mal(7, f"no hay arco: la parte fuerte no sube sobre la suave ({Lz[i] - Lz[j]:+.1f} dB)")
            elif Lz[i] - Lz[j] > 19:
                mal(3, f"salto de {Lz[i] - Lz[j]:.0f} dB entre partes (lo suave casi no se oirá en un teléfono)")
    # 6) dinámica
    if m["cresta_db"] < 8.0:
        mal(6, f"aplastada (cresta {m['cresta_db']:.1f} dB)")
    if m["cresta_db"] > 21:
        mal(4, f"picos muy altos (cresta {m['cresta_db']:.1f} dB): suena chiquita a igual volumen")
    if info.get("reduccion_limitador_db", 0) > 9:
        mal(4, f"el limitador trabaja {info['reduccion_limitador_db']:.1f} dB")
    # 7) notas
    notas = an.get("notas") or {}
    if notas:
        _notas(an, notas, m, mal)
    bat = an.get("bateria") or []
    _midi_barato(an, notas, bat, m, mal)
    _repeticion(info, notas, bat, m, mal)
    if perf in ("pop", "tropical", "urbano", "electro", "rock", "regional", "epico") and bat and m["pegada"] < (1.4 if perf == "epico" else 1.5):
        mal(5, f"la percusión no se distingue (pegada {m['pegada']:.2f}; la referencia tiene 2.0)")
    if perf in ("pop", "tropical", "urbano", "electro", "rock", "regional", "epico") and bat:
        pena += 2.5 * max(0.0, 2.2 - m["pegada"])
    if "repeticion" in m:
        pena += 10 * max(0.0, m["repeticion"] - 0.72)
    # 8) final
    cola = cur[int(min(dur, fin + 0.25) * 10):]
    if info.get("final") == "corto" and cola.size > 4 and cola[-3] > -30:
        mal(4, "el final no se apaga")
    if m["ataques_s"] < 0.4 and perf not in ("ambient", "piano"):
        mal(5, "casi no pasa nada (muy pocos ataques)")
    pub = {k: (round(v, 2) if isinstance(v, float) else v) for k, v in m.items() if not k.startswith("_")}
    pts = max(0, int(round(100 - pena)))
    return {"puntaje": pts, "problemas": prob, "medidas": pub, "aprobado": pts >= 80}


def _notas(an, notas, m, mal):
    """Notas fuera del acorde, choques de semitono sostenidos y lodo (dos instrumentos graves a la vez)."""
    ac = an.get("acordes") or []
    esc = set(an.get("escala") or range(12))
    ini = np.array([a[0] for a in ac]) if ac else np.zeros(1)

    def pcs(t):
        return set(ac[max(0, int(np.searchsorted(ini, t + 0.02, "right")) - 1)][2]) if ac else set(range(12))
    tot = fuera = fuera_esc = 0.0
    for d in notas.values():
        for t, du, mi, v in d["eventos"]:
            w = min(du, 1.0)
            tot += w
            pc = int(round(mi)) % 12
            p = pcs(t)
            if pc not in p:
                if d["papel"] in ("acordes", "colchon", "arpegio") or du > 0.6:
                    fuera += w
                if pc not in esc:
                    fuera_esc += w * (0.5 if d["papel"] == "bajo" else 1.0)
    m["fuera_acorde"] = round(fuera / max(tot, 1e-6), 3)
    m["fuera_escala"] = round(fuera_esc / max(tot, 1e-6), 3)
    if m["fuera_acorde"] > 0.16:
        mal(6, f"{m['fuera_acorde'] * 100:.0f} % del tiempo con notas fuera del acorde")
    if m["fuera_escala"] > 0.12:
        mal(5, f"{m['fuera_escala'] * 100:.0f} % del tiempo con notas fuera de la escala")
    # choques: semitono directo entre melodía larga y acordes; y graves encimados
    mel = [e for d in notas.values() if d["papel"] in ("melodia", "riff") for e in d["eventos"] if e[1] > 0.35]
    arm = sorted(e for d in notas.values() if d["papel"] in ("acordes", "colchon") for e in d["eventos"] if e[1] > 0.25)
    cho = 0
    ta = np.array([e[0] for e in arm]) if arm else np.zeros(0)
    for t, du, mi, v in mel:
        k = int(np.searchsorted(ta, t + du))
        for e in arm[max(0, k - 24):k]:
            if e[0] + e[1] > t + 0.12 and abs(e[2] - mi) == 1:
                cho += 1
                break
    m["choques"] = cho
    if mel and cho > max(2, 0.16 * len(mel)):
        mal(5, f"{cho} notas largas de melodía chocan a semitono con los acordes")
    gr = sorted((e[0], e[0] + e[1], k) for k, d in notas.items() for e in d["eventos"] if e[2] < 46 and e[1] > 0.12)
    lodo = tot_g = 0.0
    for i, (a, b, k) in enumerate(gr):
        tot_g += b - a
        for a2, b2, k2 in gr[i + 1:i + 10]:
            if a2 >= b:
                break
            if k2 != k:
                lodo += min(b, b2) - a2
    m["lodo"] = round(lodo / max(tot_g, 1e-6), 2)
    if m["lodo"] > 0.75:
        mal(4, "graves encimados (dos o más instrumentos abajo a la vez)")


def _midi_barato(an, notas, bat, m, mal):
    """Velocidades iguales, todo clavado en la rejilla, sin ambiente o casi mono."""
    from . import instrumentos as I
    sint = all(I.INSTRUMENTOS.get(d["instrumento"], {}).get("sinte") for d in notas.values()) if notas else False
    plano = sint or (an.get("humano", 0.5) < 0.12)
    vel = [e[3] for d in notas.values() for e in d["eventos"]] + [b[2] for b in bat]
    if len(vel) > 30:
        m["velocidades_distintas"] = len(set(vel))
        m["velocidad_desv"] = round(float(np.std(vel)), 1)
        if np.std(vel) < (3.0 if plano else 6.0) or len(set(vel)) < 8:
            mal(7, "velocidades casi iguales (suena a MIDI barato)")
        rep = []
        for d in notas.values():
            v = [e[3] for e in d["eventos"]]
            if len(v) > 12:
                rep.append(np.mean(np.diff(v) == 0))
        if rep and np.mean(rep) > 0.4:
            mal(4, "demasiadas notas seguidas con la misma fuerza")
    # ametralladora: misma nota, misma velocidad, muy seguida
    am = 0
    for d in notas.values():
        e = d["eventos"]
        am += sum(1 for a, b in zip(e, e[1:]) if a[2] == b[2] and a[3] == b[3] and 0.02 < b[0] - a[0] < 0.16)
    m["ametralladora"] = am
    if am > 40 and not plano:
        mal(4, "efecto ametralladora (notas idénticas seguidas)")
    if m["estereo_db"] < -26 and an.get("perfil") not in ("chip",):
        mal(5, f"casi mono (lado {m['estereo_db']:.0f} dB)")
    if m["estereo_db"] > -2.5:
        mal(4, "estéreo exagerado: en un teléfono se cancela")
    if m["correlacion"] < 0.15:
        mal(5, "fase: se cancela en mono")


def _repeticion(info, notas, bat, m, mal):
    """Compases idénticos: cuánto se repite exactamente igual."""
    c = info.get("compases") or []
    if len(c) < 5 or not (notas or bat):
        return
    firmas = []
    for a, b in zip(c, c[1:]):
        L = max(0.1, b - a)
        f = set()
        for k, d in notas.items():
            f |= {(k, round((e[0] - a) / L * 16), round(e[2])) for e in d["eventos"] if a - 0.02 <= e[0] < b - 0.02}
        f |= {(p, round((t - a) / L * 16)) for t, p, v in bat if a - 0.02 <= t < b - 0.02}
        firmas.append(f)
    ig = []
    for i in range(1, len(firmas)):
        ig.append(max((len(firmas[i] & g) / max(1, len(firmas[i] | g)) for g in firmas[:i]), default=0.0))
    m["repeticion"] = round(float(np.mean(ig)), 2)
    if np.mean(ig) > 0.93:
        mal(6, "demasiado repetitiva: casi todos los compases son iguales")
    if np.mean(ig) < 0.12:
        mal(3, "nada se repite: no hay idea que recordar")
    mel = [e for d in notas.values() if d["papel"] in ("melodia", "riff") for e in d["eventos"]]
    m["notas_melodia"] = len(mel)


def comparar(wav, referencia) -> dict:
    """Medidas lado a lado contra un audio o video de referencia (mismas llaves)."""
    a, b = medidas(wav), medidas(referencia)
    return {k: [a[k], b[k]] for k in ("lufs", "cresta_db", "rango_db", "ataques_s", "bandas", "estereo_db")}


def espectrograma(wav, salida_png: str, info: dict | None = None, ancho: int = 1400, alto: int = 520) -> str:
    """PNG para MIRAR la pieza: espectrograma log (30 Hz–16 kHz) con golpes (líneas) y curva de sonoridad."""
    from PIL import Image, ImageDraw
    x = dsp.leer_audio(wav) if isinstance(wav, str) else wav
    m = x.mean(1).astype(np.float32)
    N = 4096
    paso = max(1, len(m) // ancho)
    k = np.lib.stride_tricks.sliding_window_view(np.pad(m, (N // 2, N)), N)[::paso][:ancho]
    S = 20 * np.log10(np.abs(np.fft.rfft(k * np.hanning(N).astype(np.float32), axis=1)) + 1e-4)
    f = 30 * (16000 / 30) ** (np.arange(alto)[::-1] / alto)
    idx = np.clip(np.round(f / SR * N).astype(int), 0, N // 2)
    G = S[:, idx].T
    G = np.clip((G - (G.max() - 72)) / 72, 0, 1)
    rgb = np.stack([np.clip(G * 2.2 - 0.6, 0, 1), np.clip(G * 1.8 - 0.75, 0, 1) ** 1.2, np.clip(0.25 * (G > 0) + G * 1.1 - 0.5 * (G > 0.75), 0, 1) * np.minimum(1, G * 3)], 2)
    im = Image.fromarray((rgb * 255).astype(np.uint8)).resize((ancho, alto))
    dr = ImageDraw.Draw(im)
    dur = len(m) / SR
    for t in (info or {}).get("golpes", []):
        dr.line([(t / dur * ancho, 0), (t / dur * ancho, alto)], fill=(0, 255, 120))
    for t in (info or {}).get("principales", []):
        dr.line([(t / dur * ancho, 0), (t / dur * ancho, alto)], fill=(255, 60, 60), width=2)
    c = medidor.sonoridad_corta(x)
    pts = [(i * 0.1 / dur * ancho, alto - 4 - max(0, min(alto, (v + 50) * alto / 55))) for i, v in enumerate(c)]
    dr.line(pts, fill=(255, 255, 255), width=2)
    im.save(salida_png)
    return salida_png
