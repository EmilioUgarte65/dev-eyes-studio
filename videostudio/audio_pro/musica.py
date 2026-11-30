# -*- coding: utf-8 -*-
"""Música editada al beat: entra en un tiempo fuerte y termina en el golpe final de la pista.

Tres orígenes (en este orden):
1. `musica.original` → `musica_original.generar_musica(..., entrada=T_in, golpe_final=T_fin)`: la música se compone
   para el video y cae EXACTA (el tempo se ajusta a la muestra).
2. `musica.fuente` → una pista (con licencia o subida): se analizan beats/downbeats (o se leen del `.beats.json`), se
   busca su golpe final, se elige el tiempo fuerte de entrada (de preferencia en una parte con energía) y, si sobra o
   falta pista, se hace UN salto en un beat (de preferencia en compás y pegado a un corte de imagen, fuera de la voz)
   con un cruce de 30 ms que termina justo en el tiempo fuerte. Lo que queda (menos de medio beat) se absorbe estirando
   la pista ≤ 4 % con `rubberband` de ffmpeg (o `atempo`), sin mover el tono.
3. `musica.tramos` del plan clásico (ya editados por el cerebro): se arman igual que en el motor.

Antes de la entrada suena la pista que precede al tiempo fuerte (`entra.pre = "pista"`, a `pre_db`) o nada
(`"silencio"`); después del golpe final, su caída natural (y 0.12 s de fundido al final del video).

    from videostudio.audio_pro import musica
    r = musica.preparar(plan, spec, ctx, cache_dir, log=print)   # {"x": (n, 2), "entrada", "final", "medidas"...}
"""
from __future__ import annotations

import functools
import hashlib
import json
import os

import numpy as np

from .util import SR, ajustar_largo, decodificar, filtrar_ffmpeg, leer

XF = 0.030          # cruce en los saltos (termina justo en el tiempo fuerte del lado B)


# ====================================================================== medidas
def _energia_ataque(x: np.ndarray) -> np.ndarray:
    """Energía de la parte aguda (> 2 kHz: el «crack» del golpe), donde el ataque se ve sin la oscilación del sub."""
    from .util import cero_fase
    m = x.mean(axis=1) if x.ndim > 1 else x
    return cero_fase(np.asarray(m, dtype=np.float64), "highpass", 2000, 2) ** 2


def _razon(cs: np.ndarray, i: np.ndarray, pre: int, post: int) -> np.ndarray:
    return ((cs[i + post] - cs[i]) / post) / ((cs[i] - cs[i - pre]) / pre + 1e-14)


def arranque(x: np.ndarray, t: float, busca: float = 0.03, *, e: np.ndarray | None = None) -> float:
    """Segundo donde arranca el ataque más fuerte cerca de `t`: máximo de energía aguda (3 ms después) / (15 ms antes)."""
    e = _energia_ataque(x) if e is None else e
    cs = np.concatenate([[0.0], np.cumsum(e)])
    pre, post = int(0.015 * SR), int(0.003 * SR)
    i0, i1 = max(pre, int((t - busca) * SR)), min(len(e) - post, int((t + busca) * SR))
    if i1 <= i0:
        return t
    i = np.arange(i0, i1)
    return float(i[np.argmax(_razon(cs, i, pre, post))] / SR)


def refinar_tiempos(x: np.ndarray, ts, busca: float = 0.04, min_subida_db: float = 8.0) -> list[float]:
    """Pega cada tiempo del análisis (beat/downbeat) al ataque real más cercano (±`busca`) si hay uno claro
    (la energía aguda sube ≥ `min_subida_db`); si no, lo deja igual. El análisis suele quedar 5–15 ms tarde."""
    e = _energia_ataque(x)
    cs = np.concatenate([[0.0], np.cumsum(e)])
    pre, post = int(0.015 * SR), int(0.003 * SR)
    umbral = 10 ** (min_subida_db / 10)
    out = []
    for t in ts:
        i0, i1 = max(pre, int((t - busca) * SR)), min(len(e) - post, int((t + busca) * SR))
        if i1 <= i0:
            out.append(float(t))
            continue
        i = np.arange(i0, i1)
        r = _razon(cs, i, pre, post)
        j = int(np.argmax(r))
        out.append(float(i[j] / SR) if r[j] >= umbral else float(t))
    return out


def golpe_final_pista(y: np.ndarray, beats: list | None = None) -> tuple[float, bool]:
    """Golpe final de una pista: el último ataque fuerte después del cual ya no hay otro y el nivel solo cae.
    → (segundo, confiable). Si la pista termina en fundido (sin golpe), devuelve el último beat fuerte y False."""
    m = y.mean(axis=1) if y.ndim > 1 else y
    hop = int(0.005 * SR)
    nf = m.size // hop
    if nf < 40:
        return max(0.0, m.size / SR - 0.5), False
    e = (m[: nf * hop].reshape(nf, hop) ** 2).mean(1)
    edb = 10 * np.log10(e + 1e-14)
    mx = float(edb.max())
    sonando = np.nonzero(edb > mx - 45)[0]
    fin = int(sonando[-1]) if sonando.size else nf - 1
    from scipy.ndimage import maximum_filter1d
    pre = np.concatenate([[edb[0]], maximum_filter1d(edb, size=7, origin=3)[:-1]])   # máx. de los 35 ms previos
    onset = np.maximum(0.0, edb - pre)
    lo = max(0, fin - int(8.0 / 0.005))
    hi = max(lo + 1, fin - int(0.25 / 0.005))
    cand = [k for k in range(lo + 1, hi - 1) if onset[k] >= 6.0 and onset[k] >= onset[k - 1] and onset[k] >= onset[k + 1]]
    for k in reversed(cand):
        nivel = edb[k:k + 8].max()
        despues = edb[k + int(0.4 / 0.005):fin + 1]
        otros = onset[k + int(0.15 / 0.005):fin + 1]
        if despues.size and despues.max() < nivel - 3.0 and (otros.size == 0 or otros.max() < 0.5 * onset[k]) \
                and nivel > mx - 18:
            t = arranque(y, k * hop / SR, 0.02)
            return t, True
    bs = [b for b in (beats or []) if b < fin * hop / SR - 1.0]
    if bs:
        return float(bs[-1]), False
    return max(0.0, fin * hop / SR - 1.0), False


# ====================================================================== beats
def _beats_cache(ruta: str, cache_dir: str) -> dict:
    """Beats/downbeats/energía por compás: del `.beats.json` (música original o análisis previo) o del análisis."""
    from ..engine.cache import id_archivo
    from ..musica_original import ruta_beats
    bj = ruta_beats(ruta)
    if os.path.isfile(bj):
        try:
            with open(bj, encoding="utf-8") as fh:
                d = json.load(fh)
            if d.get("beats"):
                return d
        except (OSError, ValueError):
            pass
    k = hashlib.sha256(json.dumps(["beats", 1, id_archivo(ruta)], default=str).encode()).hexdigest()[:20]
    out = os.path.join(cache_dir, "beats", f"{k}.json")
    if os.path.isfile(out):
        with open(out, encoding="utf-8") as fh:
            return json.load(fh)
    from ..analysis.audio import analizar_audio
    d = analizar_audio(ruta, {}, log=lambda *a, **k: None)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False)
    os.replace(tmp, out)
    return d


# ====================================================================== estirar sin mover el tono
@functools.lru_cache(maxsize=1)
def hay_rubberband() -> bool:
    try:
        from ..engine import ffmpeg as ff
        import subprocess
        p = subprocess.run([ff.FFMPEG, "-hide_banner", "-filters"], capture_output=True, text=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=20)
        return " rubberband " in p.stdout
    except Exception:  # noqa: BLE001
        return False


def _env_ms(x: np.ndarray) -> np.ndarray:
    m = x.mean(axis=1) if x.ndim > 1 else x
    h = SR // 1000
    n = m.size // h
    return np.sqrt((m[: n * h].reshape(n, h) ** 2).mean(1))


def estirar(x: np.ndarray, s: float, n_salida: int, tmp_dir: str) -> tuple[np.ndarray, dict]:
    """Cambia el tempo por `s` (> 1 = más rápido) sin cambiar el tono. El retardo del filtro se mide contra un
    remuestreo exacto (correlación de envolventes a 1 ms) y se corrige, para que los tiempos fuertes queden en su lugar."""
    if abs(s - 1.0) < 1e-4:
        return ajustar_largo(x, n_salida), {"metodo": "ninguno", "s": 1.0}
    if hay_rubberband():
        filtro = (f"rubberband=tempo={s:.7f}:transients=crisp:detector=compound:window=standard:pitchq=quality:"
                  f"channels=together")
        metodo = "rubberband"
    else:
        filtro = f"atempo={s:.7f}"
        metodo = "atempo"
    y = filtrar_ffmpeg(x, filtro, tmp_dir, compensar=False, largo=n_salida + SR // 2)
    ea, eb = _env_ms(x), _env_ms(y)
    ref = np.interp(np.arange(eb.size) * s, np.arange(ea.size), ea, right=0.0)
    L = 120
    n = min(ref.size, eb.size) - 2 * L
    lag = 0
    if n > 200:
        c = [float(np.dot(ref[L:L + n], eb[L + k:L + k + n])) for k in range(-L, L + 1)]
        lag = int(np.argmax(c)) - L
    desfase = lag * (SR // 1000)
    if desfase > 0:
        y = y[desfase:]
    elif desfase < 0:
        y = np.concatenate([np.zeros((-desfase,) + y.shape[1:]), y])
    return ajustar_largo(y, n_salida), {"metodo": metodo, "s": round(s, 6), "retardo_ms": lag}


# ====================================================================== edición al beat
def _mejor_salto(a_ini: float, a_fin: float, beats: np.ndarray, downbeats: np.ndarray, en_compas: bool,
                 t_de, cortes: list, voz: list) -> float | None:
    """Beat del lado A donde se salta: pegado a un corte de imagen, fuera de la voz, de preferencia en compás."""
    cand = downbeats if en_compas else beats
    cand = cand[(cand >= a_ini) & (cand <= a_fin)]
    if cand.size == 0:
        cand = beats[(beats >= a_ini) & (beats <= a_fin)]
    if cand.size == 0:
        return None
    mejor, mc = None, None
    medio = (a_ini + a_fin) / 2
    for a in cand:
        t = t_de(a)
        c = 0.15 * abs(a - medio) / max(1e-6, a_fin - a_ini)
        if cortes:
            dc = min(abs(t - x) for x in cortes)
            c += min(dc, 1.0) * 1.5 - (0.8 if dc <= 0.15 else 0.0)
        if any(x - 0.05 <= t <= y + 0.05 for x, y in voz):
            c += 0.5
        if np.any(np.abs(downbeats - a) < 1e-3):
            c -= 0.2
        if mc is None or c < mc:
            mejor, mc = float(a), c
    return mejor


def plan_edicion(beats: list, downbeats: list, energia: list, F: float, T_in: float, T_fin: float, *,
                 cortes=(), voz=(), estirar_max: float = 0.04, desde: float | None = None,
                 seccion: str = "auto") -> dict:
    """Decide la edición: tiempo fuerte de entrada `d`, saltos y estiramiento `s` para que `d` caiga en `T_in` y el
    golpe final `F` en `T_fin`. → {d, F, s, saltos:[{a, b}], P, bpc}."""
    B = np.array(sorted(beats), dtype=np.float64)
    D = np.array(sorted(downbeats), dtype=np.float64)
    if B.size < 2:
        raise ValueError("la pista no tiene beats suficientes para editarla al compás")
    P = float(np.median(np.diff(B)))
    bpc = max(1, int(round(float(np.median(np.diff(D))) / P))) if D.size > 1 else 4
    if D.size == 0:
        D = B[::bpc]
    L = T_fin - T_in
    E = list(energia) + [0.5] * max(0, D.size - len(energia))
    mejor = None
    for j, d in enumerate(D):
        if d > F - 2 * P:
            break
        N0 = F - d
        R = N0 - L
        k_bar = int(round(R / (P * bpc))) * bpc
        k_beat = int(round(R / P))
        opciones = [(k_bar, 0.0), (k_beat, 0.3 if k_beat % bpc else 0.0)]
        e = float(E[j]) if j < len(E) else 0.5
        for k, castigo in opciones:
            s = (N0 - k * P) / L
            c = castigo + (abs(s - 1.0) * 25.0)
            if abs(s - 1.0) > estirar_max:
                c += 20.0
            if k != 0:
                c += 1.0 + 0.2 * (abs(k * P) > N0)       # repetir más de lo que hay: varios saltos
            if seccion == "auto":
                c += (1.0 - e) * 2.0
            elif seccion == "suave":
                c += e * 2.0
            if desde is not None:
                c += 0.15 * abs(d - desde)
            if d - T_in * s < 0:
                c += 0.3
            if mejor is None or c < mejor[0]:
                mejor = (c, float(d), int(k), float(s))
    if mejor is None:
        raise ValueError("la pista es demasiado corta antes de su golpe final")
    _, d, k, s = mejor
    if abs(s - 1.0) > estirar_max:     # no cabe estirando: el resto se va en el salto (tapado por el corte)
        s = 1.0
    S = (F - d) - L * s                # segundos de pista que sobran (> 0) o faltan (< 0), exactos
    en_compas = k % bpc == 0 and abs(S - k * P) < 1e-3
    saltos = []
    consumido = 0.0                    # pista ya saltada (adelante: +; repetida: −) antes del salto actual

    def t_de(a):                       # segundo de salida del lado A de un salto en el beat `a` de la pista
        return T_in + (a - d - consumido) / s

    if abs(S) > 1e-4:
        if S > 0:
            a_c = _mejor_salto(d + P * bpc, F - S - P * bpc, B, D, en_compas, t_de, list(cortes), list(voz))
            if a_c is None:
                a_c = _mejor_salto(d + P, F - S - P, B, D, False, t_de, list(cortes), list(voz))
            if a_c is None:
                a_c = d + max(0.0, (F - S - d) / 2)
            saltos.append({"a": a_c, "b": a_c + S, "t_salida": round(t_de(a_c), 4)})
        else:
            restante = -S
            pos = d
            max_h = max(P, np.floor(max(P, F - 2 * P * bpc) / (P * bpc)) * P * bpc)
            while restante > 1e-6 and len(saltos) < 64:
                hueco = restante if restante <= max_h else max_h
                a_min, a_max = max(pos + P, hueco), F - P * bpc
                if a_min > a_max:
                    a_min = a_max = max(hueco, min(F - P, pos + P))
                a_c = _mejor_salto(a_min, a_max, B, D, en_compas and abs(hueco / P - round(hueco / P)) < 1e-3,
                                   t_de, list(cortes), list(voz))
                if a_c is None:
                    a_c = a_min
                saltos.append({"a": a_c, "b": a_c - hueco, "t_salida": round(t_de(a_c), 4)})
                consumido -= hueco
                restante -= hueco
                pos = a_c - hueco
    return {"d": d, "F": F, "s": s, "saltos": saltos, "P": P, "bpc": bpc, "k": k, "salto_s": round(S, 4)}


def montar(y: np.ndarray, ed: dict, T_in: float, T_fin: float, total: float) -> np.ndarray:
    """Material de pista editado en «tiempo de pista estirada» u (u = t·s): pre-entrada + segmentos + caída final."""
    s = ed["s"]
    d, F = ed["d"], ed["F"]
    xf = int(XF * SR)
    U = int(np.ceil(total * s * SR)) + 4
    out = np.zeros((U, 2))
    # segmentos de pista [a, b] con su posición u de inicio
    segs = []
    a0 = d - T_in * s
    u = 0.0
    cur = a0
    for sj in ed["saltos"]:
        segs.append((cur, sj["a"], u))
        u += sj["a"] - cur
        cur = sj["b"]
    segs.append((cur, F + (total - T_fin) * s + 0.05, u))
    M = y.shape[0]
    for i, (a, b, u0) in enumerate(segs):
        ia, ib, iu = int(round(a * SR)), int(round(b * SR)), int(round(u0 * SR))
        con_xf_in = i > 0
        con_xf_out = i < len(segs) - 1
        if con_xf_in:
            ia -= xf
            iu -= xf
        s0, s1 = max(0, ia), min(M, ib)
        if s1 <= s0:
            continue
        seg = y[s0:s1].copy()
        w = np.ones(seg.shape[0])
        if con_xf_in:
            k = min(xf, w.size)
            w[:k] = np.sin(np.linspace(0, np.pi / 2, k))
        if con_xf_out:
            k = min(xf, w.size)
            w[-k:] = np.cos(np.linspace(0, np.pi / 2, k))
        if ia < 0 and not con_xf_in:          # la pista no alcanza antes de la entrada: arranque suave
            k = min(int(0.01 * SR), w.size)
            w[:k] *= np.linspace(0, 1, k)
        dst = iu + (s0 - ia)
        if dst < 0:
            seg, w = seg[-dst:], w[-dst:]
            dst = 0
        m = min(seg.shape[0], U - dst)
        if m > 0:
            out[dst:dst + m] += seg[:m] * w[:m, None]
    return out


def editar_pista(ruta: str, T_in: float, T_fin: float, total: float, cache_dir: str, *, cortes=(), voz=(),
                 estirar_max: float = 0.04, desde: float | None = None, seccion: str = "auto",
                 log=print) -> dict:
    """Pista editada a la duración del video. → {x (n, 2), entrada, final, edicion, info, medidas}."""
    y = decodificar(ruta, canales=2)
    if y is None:
        raise ValueError(f"la pista {os.path.basename(ruta)} no tiene audio")
    y = y.astype(np.float64)
    info = _beats_cache(ruta, cache_dir)
    beats = info.get("beats") or []
    downs = info.get("downbeats") or []
    if info.get("motor") != "sintetizada":     # análisis por energía: se pega cada tiempo a su ataque real
        downs = refinar_tiempos(y, downs)
        beats = refinar_tiempos(y, beats)
    fin_bj = (info.get("final") or {}).get("t") if isinstance(info.get("final"), dict) else None
    if fin_bj is not None:
        F, confiable = float(fin_bj), True
    else:
        F, confiable = golpe_final_pista(y, beats)
    ed = plan_edicion(beats, downs, info.get("energia_compas") or [], F, T_in, T_fin, cortes=cortes, voz=voz,
                      estirar_max=estirar_max, desde=desde, seccion=seccion)
    m = montar(y, ed, T_in, T_fin, total)
    n = int(round(total * SR))
    x, est = estirar(m, ed["s"], n, os.path.join(cache_dir, "tmp"))
    ed_out = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in ed.items() if k != "saltos"}
    ed_out["saltos"] = [{"a": round(sj["a"], 4), "b": round(sj["b"], 4), "t_salida": sj["t_salida"]}
                        for sj in ed["saltos"]]
    ed_out["estirado"] = est
    ed_out["golpe_final_detectado"] = confiable
    e = _energia_ataque(y)       # dónde ve el detector el ataque EN LA PISTA (su sesgo se descuenta al medir)
    sesgo = {"d": arranque(y, ed["d"], e=e) - ed["d"], "F": arranque(y, F, e=e) - F, "s": ed["s"]}
    return {"x": x, "edicion": ed_out, "info": {"bpm": info.get("bpm"), "dur": info.get("dur")}, "sesgo": sesgo}


# ====================================================================== música original y tramos clásicos
def generar_original(cfg: dict, total: float, T_in: float, T_fin: float, golpes: list, voz: list,
                     cache_dir: str, pre: str = "pista") -> dict:
    from ..musica_original import musica_en_carpeta
    cfg = cfg if isinstance(cfg, dict) else {}
    r = musica_en_carpeta(os.path.join(cache_dir, "musica_original"), duracion=round(total, 4),
                          estilo=cfg.get("estilo", "energetica"), semilla=cfg.get("semilla", 0), bpm=cfg.get("bpm"),
                          golpes=[round(g, 4) for g in golpes], voz_tramos=[[round(a, 3), round(b, 3)] for a, b in voz],
                          entrada=round(T_in, 4), golpe_final=round(T_fin, 4),
                          pre_entrada="silencio" if pre == "silencio" else "intro")
    x = leer(r["ruta"], canales=2)
    return {"x": ajustar_largo(x, int(round(total * SR))), "ruta": r["ruta"], "bpm": r.get("bpm"),
            "edicion": {"origen": "musica_original", "bpm": r.get("bpm"), "final_t": r.get("final_t"),
                        "desde_cache": r.get("desde_cache")}}


def tramos_clasicos(plan, cache_dir: str) -> np.ndarray | None:
    """`plan.musica.tramos` (ya editados): mismo armado que el motor (fundidos, volumen, posición)."""
    tr = getattr(plan, "tramos", None) or []
    if not tr:
        return None
    n = int(round(plan.total * SR))
    out = np.zeros((n, 2))
    pistas = {}
    for t in tr:
        if t.src not in pistas:
            pistas[t.src] = decodificar(t.src, canales=2)
        y = pistas[t.src]
        if y is None:
            continue
        a, b = int(round(t.a * SR)), int(round(t.b * SR))
        seg = y[max(0, a):min(y.shape[0], b)].astype(np.float64) * float(t.vol)
        L = seg.shape[0]
        if L < 2:
            continue
        fi, fo = min(int(t.fade_in * SR), L // 2), min(int(t.fade_out * SR), L // 2)
        if fi > 0:
            seg[:fi] *= np.linspace(0, 1, fi)[:, None]
        if fo > 0:
            seg[-fo:] *= np.linspace(1, 0, fo)[:, None]
        i0 = int(round(t.en * SR))
        m = min(L, n - i0)
        if m > 0:
            out[i0:i0 + m] += seg[:m]
    return out


# ====================================================================== orquestación
def tiempos(plan, ms: dict, cues: list, graficos_logo: list) -> tuple[float, float, list[str]]:
    """(T_entrada, T_golpe_final, avisos) en segundos de salida."""
    from .eventos import tiempo_ancla
    avisos = []
    total = float(plan.total)
    en = ms.get("entra") or {}
    T_in = tiempo_ancla(en, cues) if (en.get("t") is not None or en.get("cue")) else 0.0
    if T_in is None:
        avisos.append(f"audio_pro: musica.entra.cue '{en.get('cue')}' no se encontró; la música entra en 0")
        T_in = 0.0
    te = ms.get("termina") or {}
    g = te.get("golpe_final", "auto")
    cola = float(te.get("cola_s", 1.0))
    T_fin = None
    if isinstance(g, (int, float)) and not isinstance(g, bool):
        T_fin = float(g)
    elif isinstance(g, dict):
        T_fin = tiempo_ancla(g, cues)
        if T_fin is None:
            avisos.append(f"audio_pro: musica.termina.golpe_final.cue '{g.get('cue')}' no se encontró; uso el final")
    elif g in ("auto", "logo"):
        cands = [c["t"] for c in cues if str(c.get("tipo", "")).lower() in ("logo", "cierre")] + list(graficos_logo)
        cands = [t for t in cands if total - 4.5 <= t <= total - 0.3]
        if cands:
            T_fin = max(cands)
        elif g == "logo":
            avisos.append("audio_pro: no hay cue de logo; el golpe final cae al final del video")
    if T_fin is None:
        T_fin = total - cola
    T_fin = max(T_in + 1.0, min(T_fin, total - 0.15))
    if T_fin <= T_in:
        T_in = max(0.0, T_fin - 1.0)
    return float(T_in), float(T_fin), avisos


def preparar(plan, spec: dict, ctx: dict, cache_dir: str, log=print) -> dict | None:
    """Música lista para mezclar (sin ducking): {x (n, 2), origen, entrada, final, edicion, medidas, avisos} o None."""
    ms = spec["musica"]
    avisos: list[str] = []
    n = int(round(plan.total * SR))
    cues = ctx["cues"]
    logos = []
    for it in (plan.raw.get("graficos") or []):
        if isinstance(it, dict) and "logo" in str(it.get("elemento", "")).lower():
            from .eventos import _item_t0
            t = _item_t0(it, cues, ctx.get("palabras") or [], plan.total)
            if t is not None:
                logos.append(t)
    T_in, T_fin, av = tiempos(plan, ms, cues, logos)
    avisos += av
    cortes = [c["t"] for c in ctx["col"][1:]]
    voz = ctx.get("voz_tramos") or []
    res = None
    if ms.get("original"):
        golpes = sorted({round(c["t"], 3) for c in cues if int(c.get("fuerza", 2) or 2) >= 3
                         and T_in + 0.3 < c["t"] < T_fin - 0.3})
        r = generar_original(ms["original"], plan.total, T_in, T_fin, golpes, voz, cache_dir,
                             (ms.get("entra") or {}).get("pre", "pista"))
        res = {"x": r["x"], "origen": "original", "edicion": r["edicion"], "ruta": r["ruta"]}
    elif ms.get("fuente"):
        from ..engine.audio import _ruta_alias
        ruta = _ruta_alias(plan, ms["fuente"])
        if not os.path.isfile(ruta):
            avisos.append(f"audio_pro: no encuentro la música '{ms['fuente']}'")
        elif ms.get("al_beat", True):
            try:
                r = editar_pista(ruta, T_in, T_fin, plan.total, cache_dir, cortes=cortes, voz=voz,
                                 estirar_max=float(ms.get("estirar_max", 0.04)), desde=ms.get("desde"),
                                 seccion=ms.get("seccion", "auto"), log=log)
                res = {"x": r["x"], "origen": "pista", "edicion": r["edicion"], "ruta": ruta, "info": r["info"],
                       "sesgo": r["sesgo"]}
            except Exception as e:  # noqa: BLE001 - pista rara: corrida desde `desde`, con aviso
                avisos.append(f"audio_pro: no pude editar la música al beat ({e}); va corrida")
        if res is None and os.path.isfile(ruta):
            y = decodificar(ruta, canales=2, inicio=float(ms.get("desde") or 0.0), dur=plan.total)
            if y is not None:
                res = {"x": ajustar_largo(y.astype(np.float64), n), "origen": "pista_corrida", "edicion": {},
                       "ruta": ruta}
                T_in, T_fin = 0.0, plan.total
    else:
        x = tramos_clasicos(plan, cache_dir)
        if x is not None:
            res = {"x": x, "origen": "tramos", "edicion": {}}
            T_in, T_fin = 0.0, plan.total
    if res is None:
        return {"x": None, "avisos": avisos, "origen": None} if avisos else None
    x = res["x"]
    # medidas sobre la música SIN forma (antes de ducking): entrada en tiempo fuerte y golpe final
    # error = (ataque en la salida − T) − (ataque del mismo tiempo en la pista − su tiempo)/s: mide la EDICIÓN, sin el
    # sesgo del detector (un riser que termina en el golpe adelanta el ataque aparente). La música original cae
    # exacta por construcción (su rejilla arranca en T_in): ahí el sesgo es todo lo que mide el detector.
    med = {}
    if res["origen"] in ("original", "pista"):
        e = _energia_ataque(x)
        crudo_in = arranque(x, T_in, e=e) - T_in
        crudo_fin = arranque(x, T_fin, e=e) - T_fin
        sg = res.get("sesgo") or {"d": crudo_in, "F": crudo_fin, "s": 1.0}
        if T_in > 0.02:
            med["entrada_error_ms"] = round((crudo_in - sg["d"] / sg["s"]) * 1000, 1)
            med["entrada_detector_ms"] = round(crudo_in * 1000, 1)
        med["final_error_ms"] = round((crudo_fin - sg["F"] / sg["s"]) * 1000, 1)
        med["final_detector_ms"] = round(crudo_fin * 1000, 1)
    # antes de la entrada: la pista que precede al tiempo fuerte (más baja) o silencio
    en = ms.get("entra") or {}
    if T_in > 0.02 and res["origen"] in ("original", "pista"):
        t = np.arange(n) / SR
        if en.get("pre", "pista") == "silencio":
            g = np.clip((t - (T_in - 0.005)) / 0.005, 0, 1)
        else:
            pre_db = float(en.get("pre_db", -8.0))
            g = 10 ** (np.where(t < T_in - 0.03, pre_db, pre_db * np.clip((T_in - t) / 0.03, 0, 1)) / 20)
        x = x * g[:, None]
    k = min(n, int(0.12 * SR))     # fin del video sin clic (la caída natural ya pasó)
    x[-k:] *= (np.cos(np.linspace(0, np.pi / 2, k)) ** 2)[:, None]
    res.update(x=x, entrada=round(T_in, 4), final=round(T_fin, 4), medidas=med, avisos=avisos)
    return res
