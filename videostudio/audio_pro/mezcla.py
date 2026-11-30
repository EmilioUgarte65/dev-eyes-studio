# -*- coding: utf-8 -*-
"""Mezcla de producción (`audio_pro.render`): voz + música + ambiente + efectos, con ducking por envolvente, hueco de
1–4 kHz bajo la voz, swells, silencios dramáticos, pasa-bajos en los freeze, corrección palabra por palabra (voz
≥ +10 dB sobre música+efectos en 300–4000 Hz), sonoridad exacta y limitador de pico verdadero. Escribe los stems.

Salida en `<caché>/audio_pro/<clave>/`:
    mezcla.wav (48 kHz estéreo float, dura plan.total) · voz.flac · musica.flac · sfx.flac · ambiente.flac
    palabras.json · eventos_sonido.json (deveyes-eventos-sonido/1) · informe.json
Los stems llevan la misma ganancia final (y la del limitador) que la mezcla: suman la mezcla.

    from videostudio.audio_pro.mezcla import render
    wav, hit = render(plan, cache, log=print)
"""
from __future__ import annotations

import functools
import json
import os
import time

import numpy as np

from . import esquema, eventos, musica, sfx, util, voz
from .util import SR

VERSION = "audio_pro-1"
FORMATO_INFORME = "deveyes-audio-informe/1"


@functools.lru_cache(maxsize=1)
def huella_codigo() -> str:
    """sha256 del código de `audio_pro` y `musica_original` (todos sus .py): entra a la clave de la mezcla y al nombre
    de la caché común, así un cambio de código nunca reutiliza un resultado viejo (aunque nadie suba VERSION)."""
    import hashlib
    h = hashlib.sha256()
    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for paquete in ("audio_pro", "musica_original"):
        carpeta = os.path.join(raiz, paquete)
        for nom in sorted(os.listdir(carpeta)):
            if nom.endswith(".py"):
                h.update(f"{paquete}/{nom}\0".encode("utf-8"))
                with open(os.path.join(carpeta, nom), "rb") as fh:
                    h.update(fh.read())
    return h.hexdigest()[:16]


def carpeta_comun(raiz_cache: str) -> str:
    """Caché compartida entre mezclas (bloques de voz procesados, beats, música original), por versión de código."""
    return os.path.join(raiz_cache, "audio_pro", f"_comun_{huella_codigo()[:10]}")


def _guardar_json(ruta: str, datos) -> None:
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(datos, fh, ensure_ascii=False, indent=1, default=float)
    os.replace(tmp, ruta)


def _huellas_taller(plan) -> list:
    out = []
    try:
        from .. import taller
    except Exception:  # noqa: BLE001
        return out
    for it in plan.raw.get("graficos") or []:
        if isinstance(it, dict) and it.get("elemento"):
            try:
                out.append([it["elemento"], taller.huella(it["elemento"])])
            except Exception:  # noqa: BLE001
                out.append([it["elemento"], None])
    return out


def clave_render(plan, spec: dict, evs: list, info: dict) -> str:
    from ..engine.cache import clave, id_archivo
    col = [[id_archivo(c["src"]) if c["src"] else None, c["ss"], c["t"], c["d"], c["vel"], c["voz"], c["negro"],
            c["congelar"], c["rampa"], c.get("cuadro")] for c in info["col"]]
    fu = {}
    for a in (plan.raw.get("fuentes") or {}):
        try:
            from ..engine.audio import _ruta_alias
            r = _ruta_alias(plan, a)
            if os.path.isfile(r):
                fu[a] = id_archivo(r)
        except Exception:  # noqa: BLE001
            continue
    pal = [[w["t0"], w["t1"], w.get("hablante"), w.get("medio"), w.get("i")] for w in info["palabras"]]
    raw = plan.raw
    return clave("audio_pro", VERSION, huella_codigo(), spec, round(plan.total, 6), plan.fps, plan.mezcla, col, fu,
                 [[c.get("id"), round(c["t"], 4), c.get("tipo"), c.get("fuerza"), c.get("nota")] for c in info["cues"]],
                 pal, raw.get("graficos"), raw.get("luz"), raw.get("voz"), info["acciones"],
                 [list(s) for s in plan.sfx], [t.__dict__ for t in plan.tramos], _huellas_taller(plan),
                 [[e["t"], e["tipo"], e["fuerza"], e["origen"]] for e in evs])


# ====================================================================== curvas
def _actividad(x_voz: np.ndarray, lufs_voz: float, du: dict) -> np.ndarray:
    """Actividad de voz 0..1 suavizada: sostiene 250 ms, anticipa `anticipacion_ms`, ataque/soltado asimétricos."""
    from scipy.ndimage import maximum_filter1d
    a = voz.envolvente(x_voz, lufs_voz)
    blk = 48
    nb = a.size // blk + 1
    ab = np.pad(a, (0, nb * blk - a.size), mode="edge").reshape(nb, blk).max(1)
    ab = maximum_filter1d(ab, size=int(0.25 * SR / blk) | 1, origin=0)
    db = util._seguidor(-ab, float(du.get("ataque_ms", 40)) / 1000, float(du.get("liberacion_ms", 320)) / 1000,
                        blk / SR)
    s = -db
    adel = int(float(du.get("anticipacion_ms", 30)) / 1000 * SR / blk)
    if adel > 0:
        s = np.concatenate([s[adel:], np.full(adel, s[-1])])
    return np.clip(np.interp(np.arange(a.size), np.arange(nb) * blk + blk / 2, s), 0.0, 1.0)


def _swells(spec: dict, cues: list, sil: list, total: float) -> list[dict]:
    sw = spec.get("swells", "auto")
    out = []
    if sw == "ninguno":
        return out
    if sw == "auto":
        rem = sorted(c["t"] for c in cues if int(c.get("fuerza", 2) or 2) >= 3 and str(c.get("tipo", "")).lower()
                     in ("golpe", "remate", "titulo", "slam", "logro", "monedas") and 1.0 < c["t"] < total - 2.0)
        for r in rem:
            if any(a - 0.05 <= r <= b + 0.05 for a, b in sil):
                continue
            if out and r - out[-1]["t"] < 1.6:
                continue
            out.append({"t": r, "tipo": "remate", "dur": 1.1, "db": 4.0})
        return out
    for x in sw:
        t = eventos.tiempo_ancla(x, cues)
        if t is not None:
            out.append({"t": t, "tipo": x.get("tipo", "remate"), "dur": float(x.get("dur", 1.1)),
                        "db": float(x.get("db", 4.0))})
    return out


def _curva_swells(sw: list, n: int) -> np.ndarray:
    t = np.arange(n) / SR
    c = np.zeros(n)
    for s in sw:
        r, d, g = s["t"], s["dur"], s["db"]
        if s["tipo"] == "subida":     # sube durante `dur` hasta el cue, sostiene 0.2 s y se suelta en 0.5 s
            w = np.clip((t - (r - d)) / d, 0, 1) * np.clip(1 - (t - (r + 0.2)) / 0.5, 0, 1)
        else:                         # remate: sube 0.12 s antes, sostiene 0.35 s, baja en `dur`
            w = np.clip((t - (r - 0.12)) / 0.12, 0, 1) * np.clip(1 - (t - (r + 0.35)) / d, 0, 1)
        c = np.maximum(c, g * w)
    return c


def _freezes(plan, cues: list, col: list) -> list[list[float]]:
    out = []
    for c in cues:
        if str(c.get("tipo", "")).lower() == "freeze":
            out.append([c["t"], c["t"] + float(c.get("dur") or 0.5)])
    for c in col:
        per = (c.get("cuadro") or {}).get("persona") if isinstance(c.get("cuadro"), dict) else None
        for f in (per or {}).get("freeze") or [] if isinstance(per, dict) else []:
            if isinstance(f, dict):
                t = eventos.tiempo_ancla(f, cues)
                if t is not None:
                    out.append([t, t + float(f.get("dur") or 0.5)])
    return util.fusionar(out)


def _ganancia_silencios(sil: list, n: int) -> np.ndarray:
    """La música cae en 60 ms al empezar el silencio y regresa en 10 ms que terminan 4 ms antes del golpe."""
    t = np.arange(n) / SR
    g = np.ones(n)
    for a, b in sil:
        fin = b - 0.004
        w = np.clip((t - a) / 0.06, 0, 1) * np.clip((fin - t) / 0.01, 0, 1)
        g = np.minimum(g, 1 - w * (1 - 10 ** (-60 / 20)))
    return g


# ====================================================================== voz sobre el resto, palabra por palabra
SOS_MED = None


def _banda_media(x: np.ndarray) -> np.ndarray:
    from scipy.signal import sosfiltfilt
    global SOS_MED
    if SOS_MED is None:
        SOS_MED = util.sos("bandpass", [300, 4000], 4)
    return sosfiltfilt(SOS_MED, x, axis=0)


def relacion_palabras(voz_m: np.ndarray, fondo: np.ndarray, palabras: list) -> list[dict]:
    """dB de voz sobre fondo (música + efectos + ambiente) en 300–4000 Hz, por palabra (peor canal del fondo)."""
    vb = _banda_media(voz_m)
    fb = _banda_media(fondo)
    out = []
    for w in palabras:
        a, b = int(w["t0"] * SR), int(w["t1"] * SR)
        if b - a < int(0.02 * SR):
            continue
        ev = float(np.mean(vb[a:b] ** 2)) + 1e-20
        ef = float(max(np.mean(fb[a:b, 0] ** 2), np.mean(fb[a:b, 1] ** 2))) + 1e-20
        out.append(dict(w, rel=round(10 * np.log10(ev / ef), 2)))
    return out


def corregir(voz_m: np.ndarray, buses: list[np.ndarray], palabras: list, meta: float,
             vueltas: int = 6) -> tuple[list[np.ndarray], np.ndarray, list]:
    """Donde una palabra no llega a `meta` dB, baja el fondo SOLO en 300–4000 Hz y solo ahí (hasta 6 vueltas)."""
    n = voz_m.size
    corr = np.zeros(n)
    bandas = [_banda_media(b) for b in buses]
    log = []
    actuales = buses
    for v in range(vueltas):
        g = 10 ** (util.suavizar_db(corr, 0.015, 0.06) / 20)
        actuales = [b - (1 - g)[:, None] * bb for b, bb in zip(buses, bandas)]
        r = relacion_palabras(voz_m, sum(actuales), palabras)
        malos = [x for x in r if x["rel"] < meta]
        log.append([v, len(malos), round(min((x["rel"] for x in r), default=99.0), 2)])
        if not malos:
            break
        for x in malos:
            d = meta - x["rel"] + 1.0
            a, b = max(0, int((x["t0"] - 0.03) * SR)), min(n, int((x["t1"] + 0.03) * SR))
            if b > a:
                corr[a:b] = np.minimum(corr[a:b], corr[a:b].min() - d)
        corr = np.maximum(corr, -30.0)
    g = 10 ** (util.suavizar_db(corr, 0.015, 0.06) / 20)
    finales = [b - (1 - g)[:, None] * bb for b, bb in zip(buses, bandas)]
    return finales, corr, log


# ====================================================================== ambiente
def _ambiente(plan, spec: dict, col: list, rutas_amb: list, n: int) -> np.ndarray | None:
    if not rutas_amb or spec["ambiente"].get("fuentes") == "ninguna":
        return None
    out = np.zeros((n + SR, 2))
    h = int(0.010 * SR)
    hubo = False
    for c in col:
        if c["src"] not in rutas_amb or c["negro"] or c["congelar"] or c["voz"] is False:
            continue
        largo = c["d"] * c["vel"]
        y = util.decodificar(c["src"], canales=2, inicio=max(0.0, c["ss"] - 0.01), dur=largo + 0.02)
        if y is None or y.shape[0] < 2 * h:
            continue
        y = y.astype(np.float64)
        if abs(c["vel"] - 1.0) > 1e-6:      # ambiente a otra velocidad: remuestreo simple (no es voz)
            m = int(round(y.shape[0] / c["vel"]))
            idx = np.linspace(0, y.shape[0] - 1, m)
            y = np.stack([np.interp(idx, np.arange(y.shape[0]), y[:, k]) for k in range(2)], 1)
        w = np.ones(y.shape[0])
        r = np.sin(np.linspace(0, np.pi / 2, 2 * h))
        w[: 2 * h] = r
        w[-2 * h:] = r[::-1]
        i0 = int(round(c["t"] * SR)) - h
        a = 0
        if i0 < 0:
            a, i0 = -i0, 0
        m = min(y.shape[0] - a, out.shape[0] - i0)
        if m > 0:
            out[i0:i0 + m] += y[a:a + m] * w[a:a + m, None]
            hubo = True
    return out[:n] if hubo else None


# ====================================================================== render
def render(plan, cache, *, log=print) -> tuple[str, bool]:
    from ..engine import procesos
    t0 = time.perf_counter()
    spec = esquema.normalizar(plan.raw.get("audio_pro"))
    evs, info = eventos.recolectar(plan)
    k = clave_render(plan, spec, evs, info)
    carpeta = os.path.join(cache.raiz, "audio_pro", k)
    wav = os.path.join(carpeta, "mezcla.wav")
    inf = os.path.join(carpeta, "informe.json")
    if os.path.isfile(wav) and os.path.isfile(inf):
        return wav, True
    comun = carpeta_comun(cache.raiz)
    os.makedirs(carpeta, exist_ok=True)
    os.makedirs(os.path.join(comun, "tmp"), exist_ok=True)
    n = int(round(plan.total * SR))
    avisos = list(info["avisos"])
    tiempos = {}
    marca = [time.perf_counter()]

    def _t(nombre):
        ahora = time.perf_counter()
        tiempos[nombre] = round(ahora - marca[0], 2)
        marca[0] = ahora

    # 1. voz
    vz = voz.construir(plan, spec, info, comun, log=log)
    avisos += vz["avisos"]
    x_voz = util.ajustar_largo(vz["x"], n)
    lufs_voz = float(spec["voz"]["lufs_voz"])
    hay_voz = bool(vz["piezas"]) and float(np.abs(x_voz).max()) > 1e-5
    tr_voz = voz.tramos_voz(x_voz, lufs_voz) if hay_voz else []
    info["voz_tramos"] = tr_voz
    palabras = [w for w in info["palabras"] if w["t1"] <= plan.total + 1e-6] if info["palabras"] else []
    origen_pal = "linea" if palabras else "energia"
    if hay_voz and not palabras:
        palabras = voz.pseudo_palabras(x_voz, lufs_voz)
    _t("voz")
    procesos.comprobar()

    # 2. música
    mu = musica.preparar(plan, spec, info, comun, log=log)
    if mu:
        avisos += mu.get("avisos") or []
    x_mus = mu["x"] if mu and mu.get("x") is not None else None
    _t("musica")
    procesos.comprobar()

    # 3. efectos
    sonidos, info = eventos.eventos_sonido(plan, spec, info=(evs, info))
    sil = info["silencios"]
    REF = lufs_voz if hay_voz else float(spec["musica"]["sin_voz_lufs"])
    db_sfx = float(spec["sfx"]["db"]) + (lufs_voz - (-16.0) if hay_voz else REF - (-16.0) + 2.0)
    x_fx, colocados, av_fx = sfx.render_bus(sonidos, n, plan.base_dir, db=db_sfx, log=log)
    avisos += av_fx
    _t("sfx")
    procesos.comprobar()

    # 4. ambiente
    x_amb = _ambiente(plan, spec, info["col"], vz["rutas_ambiente"], n)

    # 5. forma: niveles, ducking, hueco 1–4 kHz, swells, freeze, silencios
    du = spec["musica"]["ducking"]
    act = _actividad(x_voz, lufs_voz, du) if hay_voz and du.get("modo", "envolvente") != "ninguno" else np.zeros(n)
    if du.get("modo") == "tramos" and hay_voz:
        act = util.suavizar_db(-util.mascara(util.fusionar(tr_voz, 0.3), n, 0.1, 0.2), 0.08, 0.35) * -1
    g_sil = _ganancia_silencios(sil, n)
    medidas_mus = {}
    swells = []
    if x_mus is not None:
        Lm = util.lufs(x_mus)
        objetivo_m = (REF + float(spec["musica"]["nivel_db"])) if hay_voz else REF - 4.0
        g_m = (objetivo_m - Lm) if np.isfinite(Lm) else 0.0
        swells = _swells(spec, info["cues"], sil, plan.total)
        curva = g_m - float(du.get("profundidad_db", 12.0)) * act + _curva_swells(swells, n)
        x_mus = x_mus * (10 ** (curva / 20))[:, None]
        hueco = float(du.get("hueco_1_4k_db", 4.0))
        if hueco > 0 and hay_voz:
            band = util.cero_fase(x_mus, "bandpass", [1000, 4000], 2)
            x_mus = x_mus - (1 - 10 ** (-hueco * act / 20))[:, None] * band
            del band
        fz = _freezes(plan, info["cues"], info["col"]) if spec["musica"].get("freeze_pasabajos", True) else []
        if fz:
            lp = util.cero_fase(x_mus, "lowpass", 450, 4)
            t = np.arange(n) / SR
            mf = np.zeros(n)
            for a, b in fz:
                mf = np.maximum(mf, np.clip((t - a) / 0.05, 0, 1) * np.clip((b + 0.06 - t) / 0.06, 0, 1))
            x_mus = x_mus * (1 - mf)[:, None] + lp * (mf * 10 ** (-2 / 20))[:, None]
            del lp
        x_mus = x_mus * g_sil[:, None]
        medidas_mus = dict(mu.get("medidas") or {}, lufs_pista=round(Lm, 2) if np.isfinite(Lm) else None,
                           ganancia_db=round(g_m, 2), objetivo_lufs=round(objetivo_m, 2), freezes=fz)
    if x_amb is not None:
        La = util.lufs(x_amb)
        g_a = (REF + float(spec["ambiente"]["db"]) - La) if np.isfinite(La) else 0.0
        x_amb = x_amb * (10 ** ((g_a - float(du.get("profundidad_db", 12.0)) * act) / 20) * g_sil)[:, None]
    if hay_voz and float(np.abs(x_fx).max()) > 0:
        g_fx = 10 ** (-float(spec["sfx"]["ducking_db"]) * act / 20)
        band = util.cero_fase(x_fx, "bandpass", [1000, 4000], 2)
        x_fx = x_fx - (1 - 10 ** (-float(spec["sfx"]["hueco_1_4k_db"]) * act / 20))[:, None] * band
        x_fx = x_fx * g_fx[:, None]
        del band
    _t("forma")
    procesos.comprobar()

    # 6. voz ≥ +10 dB sobre el resto, palabra por palabra (corrige solo 300–4000 Hz del fondo, solo ahí)
    meta = float(spec["voz_sobre_resto_db"]) + 1.0
    buses = [b for b in (x_mus, x_amb, x_fx) if b is not None]
    corr_log = []
    if hay_voz and palabras and buses:
        r0 = relacion_palabras(x_voz, sum(buses), palabras)
        corregidos, corr, corr_log = corregir(x_voz, buses, palabras, meta)
        it = iter(corregidos)
        x_mus = next(it) if x_mus is not None else None
        x_amb = next(it) if x_amb is not None else None
        x_fx = next(it)
        peores_antes = sorted(r0, key=lambda w: w["rel"])[:5]
    else:
        peores_antes = []
    _t("correccion")
    procesos.comprobar()

    # 7. suma, sonoridad exacta y limitador de pico verdadero
    from ..engine.audio import techo_nivel
    from ..engine.qa import sonoridad
    objetivo = float(spec["lufs"]) if spec.get("lufs") is not None else float(plan.mezcla.get("lufs", -14))
    techo = techo_nivel(plan.mezcla)
    voz_st = np.stack([x_voz, x_voz], 1)
    partes = {"voz": voz_st, "musica": x_mus, "ambiente": x_amb, "sfx": x_fx}
    suma = sum(p for p in partes.values() if p is not None)
    L0 = util.lufs(suma)
    lim_db = 0.0
    if not np.isfinite(L0):
        ganancia = 0.0
        mez, gs = suma, np.ones(n)
        med_final = {"lufs_i": None, "tp": None}
    else:
        ganancia = objetivo - L0
        med_final = {}
        for _intento in range(3):
            mez, gs = util.limitador(suma * 10 ** (ganancia / 20), techo)
            lim_db = float(20 * np.log10(max(float(gs.min()), 1e-9)))
            k_f = min(n, int(0.05 * SR))
            rampa = np.cos(np.linspace(0, np.pi / 2, k_f)) ** 2
            mez[-k_f:] *= rampa[:, None]
            gs = gs.copy()
            gs[-k_f:] *= rampa
            util.escribir(wav, mez)
            med_final = sonoridad(wav)
            if med_final.get("lufs_i") is None or abs(med_final["lufs_i"] - objetivo) <= 0.25:
                break
            ganancia += max(-6.0, min(6.0, objetivo - med_final["lufs_i"]))
    if not os.path.isfile(wav):
        util.escribir(wav, mez)
    gl = (10 ** (ganancia / 20)) * gs
    rutas_stems = {}
    for nombre, x in partes.items():
        if x is None:
            continue
        y = x[:, 0] * gl if nombre == "voz" else x * gl[:, None]
        rutas_stems[nombre] = util.escribir(os.path.join(carpeta, f"{nombre}.flac"), y)
    _t("suma_nivel_stems")
    procesos.comprobar()

    # 8. informe
    from .medidas import clics, verificar as _verificar
    _guardar_json(os.path.join(carpeta, "palabras.json"), {"origen": origen_pal, "palabras": palabras})
    _guardar_json(os.path.join(carpeta, "eventos_sonido.json"),
                  {"formato": eventos.FORMATO, "eventos": [{k2: v for k2, v in s.items() if k2 != "semilla"}
                                                           for s in colocados]})
    ver = _verificar(carpeta, umbral=float(spec["voz_sobre_resto_db"]))
    ventana = float(spec["sfx"]["desamontonar"]["ventana_s"])
    ult = [s for s in colocados if s["t"] >= plan.total - float(spec["sfx"]["final_s"])]
    _t("verificar")
    t_fx = sfx.tonalidad(x_fx[-int(min(plan.total, float(spec["sfx"]["final_s"])) * SR):]) if x_fx is not None \
        else {"tonal_s": 0.0}
    rep = {
        "formato": FORMATO_INFORME, "version": VERSION, "clave": k, "dur_s": round(n / SR, 6),
        "objetivo_lufs": objetivo, "techo_dbtp": round(techo, 2), "ganancia_final_db": round(ganancia, 2),
        "limitador_max_db": round(lim_db, 2), "tiempos_s": tiempos,
        "lufs_i": med_final.get("lufs_i"), "tp": med_final.get("tp"), "lra": med_final.get("lra"),
        "voz": {"piezas": len(vz["piezas"]), "cortes": len(vz["cortes"]), "grupos": vz["grupos"],
                "nivelacion_db": vz["nivelacion_db"], "lufs_voz": vz["lufs"], "cadena_post": vz.get("cadena_post"),
                "clics_en_cortes": clics(x_voz, [c["t"] for c in vz["cortes"]]),
                "rutas_voz": [os.path.basename(r) for r in vz["rutas_voz"]],
                "rutas_ambiente": [os.path.basename(r) for r in vz["rutas_ambiente"]]},
        "musica": {"origen": (mu or {}).get("origen"), "entrada": (mu or {}).get("entrada"),
                   "final": (mu or {}).get("final"), "edicion": (mu or {}).get("edicion"), **medidas_mus,
                   "swells": swells, "silencios": sil},
        "sfx": {"n": len(colocados), "n_eventos_visuales": info.get("n_crudos", 0),
                "max_en_ventana": eventos.max_en_ventana([s["t"] for s in colocados], ventana),
                "ventana_s": ventana, "quitados": info.get("notas_desamontonar", []),
                "cambiados_al_final": info.get("notas_final", []),
                "prohibidos_al_final": [s["sonido"] for s in ult
                                        if eventos.es_prohibido(s, spec["sfx"]["prohibidos_al_final"])],
                "tonal_final_s": t_fx.get("tonal_s"), "db_bus": round(db_sfx, 2)},
        "voz_sobre_resto": ver, "palabras_origen": origen_pal, "correccion": corr_log, "peores_antes": peores_antes,
        "stems": {k2: os.path.basename(v) for k2, v in rutas_stems.items()}, "avisos": avisos,
        "tiempo_s": round(time.perf_counter() - t0, 2),
    }
    _guardar_json(inf, rep)
    v = ver
    log(f"   audio_pro: {rep['lufs_i']} LUFS, pico {rep['tp']} dBTP | voz {len(vz['piezas'])} piezas, "
        f"música {rep['musica']['origen'] or 'no'}, {len(colocados)} efectos | voz sobre el resto: mín "
        f"{v.get('voz_sobre_resto_db_min')} dB, p05 {v.get('p05')} dB, {len(v.get('palabras_bajo_umbral') or [])} "
        f"palabras bajo {spec['voz_sobre_resto_db']:g} dB ({rep['tiempo_s']:.1f} s)")
    for a in avisos:
        log(f"   aviso: {a}")
    return wav, False
