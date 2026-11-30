# -*- coding: utf-8 -*-
"""Resolver de la cámara virtual de una toma: de (spec, contexto, pista, eventos) a una `CamaraToma` con el estado de
cada cuadro precalculado (`en(n)` es una búsqueda, < 0.1 ms).

Orden por cuadro (todo vectorizado y PURO: el mismo plan da los mismos números en cualquier proceso o tramo):
 1. sujeto: la pista (cara/cursor/movimiento) muestreada en el tiempo de FUENTE de cada cuadro, partida por planos
    (cortes de la fuente) y seguida «con pereza»: zona muerta + suavizado de fase cero; un plano quieto queda fijo
    (como la entrevista, que fijaba la cara de cada plano);
 2. encuadre: tercios (ojos en el tercio superior), aire de cabeza y de mirada; zoom «auto» por tamaño de cara;
 3. claves con curvas (corte / resorte / suave / rápido / …), golpes de zoom con ataque-sostén-suelta (pico en el
    cue), asentamiento tras corte, zoom de acciones (llega `anticipo` s antes de cada evento de A2);
 4. giro: tilts con rebote, deriva de mano, giro de las sacudidas;
 5. desplazamientos en px de salida: deriva de mano, sacudidas, whip (contenido que sale acelerando y entra
    frenando);
 6. cobertura: el zoom sube lo mínimo para que el giro no descubra bordes y el centro se limita para que la ventana
    nunca salga de la fuente;
 7. desenfoque: direccional SOLO dentro de [a, b] de cada whip; de zoom en golpes con `desenfoque` y cortes.

    from videostudio.camara import resolver
    cam = resolver(spec, ctx, pista=p)          # ctx: W, H, fps, t0_salida, dur, n_cuadros, cues, plan_raw, semilla
    cam.en(10)                                  # {"cx","cy","zoom","rot","mb":{...},"caras":[...],"vel"}
"""
from __future__ import annotations

import hashlib
import json
import math
import os

import numpy as np

from . import curvas as cv
from . import geometria as geo
from .spec import (AMP_GOLPE, AMP_TILT, DEF_ACCIONES, DEF_ENCUADRE, DEF_GOLPE, DEF_SACUDIDA_DUR, DEF_SEGUIR,
                   DEF_TILT_DUR, DEF_WHIP_DUR, DIRS, FUERZA_SACUDIDA, PX_SACUDIDA)

FORMATO_CAMARA = "deveyes-camara/1"
VERSION_CAMARA = "g1.0"
MB_TIPOS = ("ninguno", "direccional", "zoom")
MB_WHIP_MAX = 320.0          # px@1080, como camara_v2.py


# ---------------------------------------------------------------------------------------------- CamaraToma
class CamaraToma:
    """Cámara resuelta de una toma. `en(n)` (n entero o fraccionario para subcuadros) devuelve el estado del cuadro n:
    `{"cx","cy","zoom","rot","mb":{"tipo","fuerza","angulo","centro"},"caras":[[x,y,w,h]],"vel"}`."""

    def __init__(self, *, fps: float, salida, fuente, t0_salida: float, cx, cy, zoom, rot, mb_tipo, mb_fuerza,
                 mb_angulo, mb_centro, vel, caras, whips, eventos, avisos, info=None):
        self.fps = float(fps)
        self.salida = (int(salida[0]), int(salida[1]))
        self.fuente = (int(fuente[0]), int(fuente[1]))
        self.t0_salida = float(t0_salida)
        self._cx = np.asarray(cx, np.float64)
        self._cy = np.asarray(cy, np.float64)
        self._z = np.asarray(zoom, np.float64)
        self._r = np.asarray(rot, np.float64)
        self._mbt = np.asarray(mb_tipo, np.int8)
        self._mbf = np.asarray(mb_fuerza, np.float64)
        self._mba = np.asarray(mb_angulo, np.float64)
        self._mbc = np.asarray(mb_centro, np.float64).reshape(-1, 2) if len(cx) else np.zeros((0, 2))
        self._vel = np.asarray(vel, np.float64)
        self._caras = list(caras)
        self.whips = list(whips)
        self._eventos = list(eventos)
        self.avisos = list(avisos)
        self.info = dict(info or {})
        # listas de Python para que en(n) sea barato
        self._l = (self._cx.tolist(), self._cy.tolist(), self._z.tolist(), self._r.tolist(), self._mbt.tolist(),
                   self._mbf.tolist(), self._mba.tolist(), self._mbc.tolist(), self._vel.tolist())
        self._huella = None

    @property
    def n_cuadros(self) -> int:
        return len(self._cx)

    def en(self, n) -> dict:
        N = len(self._l[0])
        if N == 0:
            return {"cx": 0.5, "cy": 0.5, "zoom": 1.0, "rot": 0.0,
                    "mb": {"tipo": "ninguno", "fuerza": 0.0, "angulo": 0.0}, "caras": [], "vel": 0.0}
        cx, cy, z, r, mbt, mbf, mba, mbc, vel = self._l
        if isinstance(n, (int, np.integer)) or float(n).is_integer():
            i = min(max(int(n), 0), N - 1)
            c, y, zz, rr = cx[i], cy[i], z[i], r[i]
        else:                                    # subcuadro: interpolación lineal (desenfoque por subcuadros de N)
            f = min(max(float(n), 0.0), N - 1.0)
            i0 = int(math.floor(f))
            i1 = min(N - 1, i0 + 1)
            u = f - i0
            c = cx[i0] + (cx[i1] - cx[i0]) * u
            y = cy[i0] + (cy[i1] - cy[i0]) * u
            zz = z[i0] + (z[i1] - z[i0]) * u
            rr = r[i0] + (r[i1] - r[i0]) * u
            i = i0 if u < 0.5 else i1
        mb = {"tipo": MB_TIPOS[mbt[i]], "fuerza": mbf[i], "angulo": mba[i]}
        if mbt[i] == 2:
            mb["centro"] = mbc[i]
        return {"cx": c, "cy": y, "zoom": zz, "rot": rr, "mb": mb, "caras": [list(b) for b in self._caras[i]],
                "vel": vel[i]}

    def caras(self, n: int) -> list:
        """Cajas de cara [[x, y, w, h]] normalizadas en la SALIDA (para `CtxToma._caras`)."""
        if not self._caras:
            return []
        return [list(b) for b in self._caras[min(max(int(n), 0), len(self._caras) - 1)]]

    def matriz(self, n, src_wh=None, out_wh=None) -> np.ndarray:
        return geo.matriz(self.en(n), src_wh or self.fuente, out_wh or self.salida)

    def huella(self) -> list:
        """[versión, sha256] de la trayectoria completa (cambia si cambia cualquier cuadro o caja de cara)."""
        if self._huella is None:
            h = hashlib.sha256()
            h.update(json.dumps([VERSION_CAMARA, self.salida, self.fuente, self.fps, self.n_cuadros]).encode())
            for a in (self._cx, self._cy, self._z, self._r, self._mbf, self._mba, self._vel):
                h.update(np.round(a, 7).tobytes())
            h.update(self._mbt.tobytes())
            h.update(json.dumps(self._caras, separators=(",", ":")).encode())
            self._huella = [VERSION_CAMARA, h.hexdigest()[:24]]
        return list(self._huella)

    def eventos(self) -> list[dict]:
        """Eventos visuales de la cámara en tiempo ABSOLUTO de salida (para el bus de SFX de M y para P):
        `[{"t","tipo": "whip"|"golpe"|"sacudida"|"tilt","fuerza", ...}]`."""
        return [dict(e) for e in self._eventos]

    def a_dict(self) -> dict:
        return {"formato": FORMATO_CAMARA, "version": VERSION_CAMARA, "fps": self.fps,
                "fuente": {"ancho": self.fuente[0], "alto": self.fuente[1]}, "salida": list(self.salida),
                "t0_salida": self.t0_salida, "cuadros": [self._redondear(self.en(n)) for n in range(self.n_cuadros)],
                "whips": [{"a": w["a"], "b": w["b"], "m": w["m"], "dir": w["dir"]} for w in self.whips],
                "eventos": self.eventos(), "avisos": list(self.avisos), "info": self.info}

    @staticmethod
    def _redondear(d: dict) -> dict:
        d = dict(d)
        for k, nd in (("cx", 5), ("cy", 5), ("zoom", 5), ("rot", 4), ("vel", 2)):
            d[k] = round(float(d[k]), nd)
        d["mb"] = {k: (round(float(v), 4) if isinstance(v, float) else v) for k, v in d["mb"].items()}
        return d

    def guardar(self, ruta: str) -> None:
        """Escribe `deveyes-camara/1` (depuración/QA) de forma atómica."""
        os.makedirs(os.path.dirname(os.path.abspath(ruta)) or ".", exist_ok=True)
        tmp = f"{ruta}.tmp{os.getpid()}"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self.a_dict(), fh, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, ruta)


# ---------------------------------------------------------------------------------------------- utilidades
def _g(ctx, k, defecto=None):
    if isinstance(ctx, dict):
        return ctx.get(k, defecto)
    return getattr(ctx, k, defecto)


def _fase(semilla: int, k: int) -> float:
    h = hashlib.sha256(f"{semilla}:{k}".encode()).digest()
    return int.from_bytes(h[:4], "little") / 2 ** 32 * 2 * math.pi


def _mapa_tiempo_toma(sh):
    """t local de salida (s) → t de fuente (s), igual que `engine/video.py` (velocidad, rampa, congelar)."""
    ss = float(getattr(sh, "ss", 0.0) or 0.0)
    if getattr(sh, "freeze", False):
        return lambda t: np.full(np.shape(t), ss, dtype=np.float64)
    ramp = getattr(sh, "ramp", None)
    if ramp:
        v1, v2, tc = (float(x) for x in ramp)
        return lambda t: ss + np.where(np.asarray(t) < tc, np.asarray(t) * v1, v1 * tc + (np.asarray(t) - tc) * v2)
    vel = float(getattr(sh, "vel", 1.0) or 1.0)
    return lambda t: ss + np.asarray(t, dtype=np.float64) * vel


class NS_:
    def __init__(self, **kw):
        self.__dict__.update(kw)


def _rect_recorte(rec, W0: int, H0: int):
    """(x0, y0, w, h) en px del recorte normalizado de `engine/recorte.py` (None si no recorta)."""
    if not rec:
        return None
    try:
        from videostudio.engine import recorte as _rec
        l, t, r, b = _rec.bordes(rec, W0, H0)
        if isinstance(rec, str):
            w, h, x, y = (int(v) for v in rec.split(":"))
            return (x, y, w, h)
        return (l, t, W0 - l - r, H0 - t - b)
    except Exception:  # noqa: BLE001
        return None


def _perezoso(x: np.ndarray, dz: float) -> np.ndarray:
    """Seguimiento con zona muerta: la cámara solo se mueve cuando el sujeto sale de ±dz (sigue el borde)."""
    out = np.empty_like(x)
    c = float(x[0])
    for i, v in enumerate(x):
        d = v - c
        if d > dz:
            c = v - dz
        elif d < -dz:
            c = v + dz
        out[i] = c
    return out


def _seguir(x: np.ndarray, dz: float, sigma: float) -> np.ndarray:
    """Trayectoria de cámara para un plano: fija (mediana) si el sujeto no sale de la zona muerta; si no, zona muerta
    hacia adelante y hacia atrás promediadas (sin retraso) y suavizado gaussiano de fase cero."""
    if len(x) == 0:
        return x
    lo, hi = np.percentile(x, [5, 95])
    if hi - lo <= 2 * dz:
        return np.full(x.shape, float(np.median(x)))
    ida = _perezoso(x, dz)
    vuelta = _perezoso(x[::-1], dz)[::-1]
    return cv.gauss_1d(0.5 * (ida + vuelta), sigma)


# ---------------------------------------------------------------------------------------------- resolver
def resolver(spec, ctx, *, pista=None, eventos_accion=None, toma=None, src_wh=None, t_fuente=None,
             recorte_px=None) -> CamaraToma:
    """Cámara de una toma. Ver docstring del módulo y docs/camara.md.

    Además de lo fijo del contrato acepta (opcionales, para N):
    - `toma`: la `engine.plan.Toma` (da el mapa de tiempo velocidad/rampa/congelar y el recorte);
    - `src_wh`: (ancho, alto) del cuadro de fuente que N decodifica (tras recorte/rotación/ingesta);
    - `t_fuente`: función VECTORIZADA t_local_salida (s, arreglo) → t_fuente (s), si no hay `toma`; sin ninguno de
      los dos se usa `ctx.fuente` (ss, vel, rampa, congelar) de N y, si tampoco, ss de la pista + t;
    - `recorte_px`: (x, y, w, h) del recorte en px de la fuente completa (para llevar la pista al cuadro recortado)."""
    sp = dict(spec or {})
    avisos: list[str] = []
    W, H = int(_g(ctx, "W", 1080)), int(_g(ctx, "H", 1920))
    fps = float(_g(ctx, "fps", 30) or 30)
    N = int(_g(ctx, "n_cuadros", 0) or 0)
    t0 = float(_g(ctx, "t0_salida", 0.0) or 0.0)
    dur = float(_g(ctx, "dur", N / fps) or N / fps)
    semilla = int(sp.get("semilla", _g(ctx, "semilla", 0) or 0))
    out_wh = (W, H)
    px1080 = min(W, H) / 1080.0                  # px reales por px@1080
    cues = {}
    for c in _g(ctx, "cues", None) or []:
        if isinstance(c, dict) and c.get("id") is not None and c.get("t") is not None:
            cues[str(c["id"])] = c

    # -------- fuente, recorte y mapa de tiempo
    pw = int(pista.get("ancho") or 0) if pista else 0
    ph = int(pista.get("alto") or 0) if pista else 0
    fu = _g(ctx, "fuente", None)                     # descriptor de la fuente de N (ss, vel, rampa, congelar, ancho…)
    fu = fu if isinstance(fu, dict) else {}
    if recorte_px is None and toma is not None and pw and ph:
        recorte_px = _rect_recorte(getattr(toma, "recorte", 0), pw, ph)
    if src_wh is None and fu.get("ancho") and fu.get("alto"):
        src_wh = (int(fu["ancho"]), int(fu["alto"]))  # tamaño tras el recorte (el aspecto es lo que importa)
    otro_aspecto = bool(src_wh and pw and ph and abs(src_wh[0] / src_wh[1] - pw / ph) > 0.01)
    if recorte_px is None and otro_aspecto and (int(src_wh[0]), int(src_wh[1])) != (pw, ph):
        wc, hc = min(pw, int(src_wh[0])), min(ph, int(src_wh[1]))
        if (wc, hc) == (int(src_wh[0]), int(src_wh[1])):   # recorte sin posición: se supone centrado
            recorte_px = ((pw - wc) / 2.0, (ph - hc) / 2.0, wc, hc)
            avisos.append("camara: la fuente viene recortada y no llegó la posición del recorte; se supone centrado "
                          "(pasa toma= o recorte_px= a camara.resolver)")
    if src_wh is None:
        if recorte_px:
            src_wh = (int(recorte_px[2]), int(recorte_px[3]))
        elif pw and ph:
            src_wh = (pw, ph)
        else:
            src_wh = (W, H)
    Ws, Hs = int(src_wh[0]), int(src_wh[1])
    if t_fuente is None and toma is not None:
        t_fuente = _mapa_tiempo_toma(toma)
    if t_fuente is None and fu.get("tipo") in ("video", None) and ("ss" in fu or "vel" in fu):
        t_fuente = _mapa_tiempo_toma(NS_(ss=fu.get("ss", 0.0), vel=fu.get("vel", 1.0), ramp=fu.get("rampa"),
                                         freeze=fu.get("congelar", False)))
    if t_fuente is None:
        ss_p = float(pista.get("ss", 0.0)) if pista else 0.0
        t_fuente = (lambda t: ss_p + np.asarray(t, dtype=np.float64))
    t_loc = np.arange(N, dtype=np.float64) / fps
    t_abs = t0 + t_loc
    t_src = np.asarray(t_fuente(t_loc), dtype=np.float64).reshape(-1) if N else np.zeros(0)
    if t_src.shape != t_loc.shape:
        t_src = np.full(t_loc.shape, float(t_src.reshape(-1)[0]) if t_src.size else 0.0)

    def _norm_caja(c):
        """caja [x,y,w,h] normalizada en la fuente COMPLETA → en el cuadro recortado."""
        if not recorte_px or not pw:
            return c
        x0, y0, wc, hc = recorte_px
        return [(c[0] * pw - x0) / wc, (c[1] * ph - y0) / hc, c[2] * pw / wc, c[3] * ph / hc]

    def _t_de(item, k=None) -> float | None:
        """Tiempo LOCAL (s desde el inicio de la toma) de un elemento con 't' o 'cue' (+ 'desfase')."""
        if "cue" in item:
            c = cues.get(str(item["cue"]))
            if c is None:
                avisos.append(f"camara: el cue '{item['cue']}' no está resuelto; se omite ({k or 'elemento'})")
                return None
            return float(c["t"]) - t0 + float(item.get("desfase", 0.0) or 0.0)
        if "t" in item:
            return float(item["t"]) + float(item.get("desfase", 0.0) or 0.0)
        return None

    modo = sp.get("modo") or ("sujeto" if sp.get("sujeto") else "fijo")
    sujeto = sp.get("sujeto") or ("cara" if modo == "sujeto" else None)
    enc = dict(DEF_ENCUADRE, **(sp.get("encuadre") or {}))
    seguir = dict(DEF_SEGUIR, **(sp.get("seguir") or {}))
    sc = geo.escala_cubrir((Ws, Hs), out_wh)
    camarografo = modo == "sujeto" and sujeto in ("cara", "auto", "movimiento")   # metraje con «camarógrafo»
    deriva_f = float(sp.get("deriva_mano", 1.0 if camarografo else 0.0) or 0.0)       # pantallas: sin mano
    ast = sp.get("asentar_tras_corte", 0.35 if camarografo else 0.0)
    if isinstance(ast, dict):
        ast_dur, ast_amp = float(ast.get("dur", 0.35)), float(ast.get("zoom", 0.022))
    elif ast is True:
        ast_dur, ast_amp = 0.35, 0.022
    else:
        ast_dur, ast_amp = float(ast or 0.0), 0.022
    zoom_max = float(sp.get("zoom_max", 4.0))

    # -------- 1. sujeto por cuadro (muestreo de la pista)
    tiene_pista = bool(pista and pista.get("cuadros"))
    usa_perfil = bool(tiene_pista and modo == "sujeto" and pista.get("metodo") == "movimiento" and not recorte_px)
    perf = None
    S = np.full((N, 2), 0.5)
    caja_suj = [None] * N
    otras = [[] for _ in range(N)]
    mira = np.zeros(N)
    seg = np.zeros(N, dtype=np.int64)
    valido = np.zeros(N, dtype=bool)
    if tiene_pista and N:
        pf = float(pista.get("fps") or fps)
        pss = float(pista.get("ss") or 0.0)
        cuadros_p = pista["cuadros"]
        idx = np.round((t_src - pss) * pf).astype(np.int64)
        dentro = (idx >= 0) & (idx < len(cuadros_p))
        idx = np.clip(idx, 0, len(cuadros_p) - 1)
        cortes_p = sorted(int(c) for c in pista.get("cortes") or [])
        seg = np.searchsorted(np.asarray(cortes_p, dtype=np.int64), idx, side="right") if cortes_p else seg
        for i in range(N):
            if not dentro[i]:
                continue
            c = cuadros_p[int(idx[i])]
            if c.get("caja"):
                b = _norm_caja([float(v) for v in c["caja"]])
                caja_suj[i] = b
                S[i] = (b[0] + b[2] / 2, b[1] + b[3] / 2)
                valido[i] = True
                mira[i] = float(c.get("mira", 0.0) or 0.0)
                otras[i] = [_norm_caja([float(v) for v in o]) for o in c.get("otras") or []]
        if usa_perfil and N:
            perf = [cuadros_p[int(idx[i])].get("perfil") if dentro[i] else None for i in range(N)]
        if not valido.any() and modo == "sujeto" and sujeto in ("cara", "auto", "movimiento", "cursor"):
            avisos.append("camara: la pista no encontró al sujeto en esta toma; cámara centrada")
    elif modo == "sujeto" and sujeto in ("cara", "auto", "movimiento", "cursor"):
        avisos.append("camara: modo sujeto sin pista; cámara centrada")

    # tramos (planos) dentro de la toma
    tramos = []
    if N:
        lim = [0] + [i for i in range(1, N) if seg[i] != seg[i - 1]] + [N]
        tramos = list(zip(lim, lim[1:]))
    inicios_plano = [a for a, _b in tramos if a > 0]

    # -------- 2. encuadre y zoom base por tramo
    es_cara = sujeto in ("cara", "auto") and (pista or {}).get("metodo", "").startswith(("yunet", "haar", "inyect"))
    zb_spec = sp.get("zoom_base", "auto")
    zoom_b = np.ones(N)
    P = np.full((N, 2), 0.5)
    S_cam = S.copy()
    vertical = W / float(H) < 0.8
    for a, b in tramos:
        v = valido[a:b]
        if modo == "sujeto" and v.any():
            idx_v = np.flatnonzero(v)
            # huecos: el más cercano válido
            near = idx_v[np.clip(np.searchsorted(idx_v, np.arange(b - a)), 0, len(idx_v) - 1)]
            near_prev = idx_v[np.clip(np.searchsorted(idx_v, np.arange(b - a)) - 1, 0, len(idx_v) - 1)]
            usa = np.where(np.abs(near - np.arange(b - a)) <= np.abs(near_prev - np.arange(b - a)), near, near_prev)
            Sx = S[a:b, 0][usa]
            Sy = S[a:b, 1][usa]
            fh = float(np.median([caja_suj[a + k][3] for k in idx_v]))
            fw = float(np.median([caja_suj[a + k][2] for k in idx_v]))
        else:
            Sx = np.full(b - a, 0.5)
            Sy = np.full(b - a, 0.5)
            fh = fw = 0.0
        # zoom base del tramo
        if isinstance(zb_spec, (int, float)) and not isinstance(zb_spec, bool):
            z = float(zb_spec)
        elif modo == "sujeto" and es_cara and fh > 0:
            fh_out = fh * Hs * sc / H                       # alto de cara en la salida con zoom 1
            z_auto_max = min(1.5, max(1.08, 2.0 / sc))      # no ampliar más de 2× la fuente
            z = float(np.clip(float(enc["tam_cara"]) / max(1e-6, fh_out), 1.0, z_auto_max))
        elif modo == "sujeto" and sujeto == "cursor":
            z = 1.35
        elif modo == "sujeto" and sujeto in ("movimiento", "auto") and v.any():
            ww0, wh0 = geo.ventana(1.0, (Ws, Hs), out_wh)
            z = 1.0 if min(ww0, wh0) < 0.97 else 1.15
        else:
            z = 1.0
        if deriva_f > 0:   # margen para la deriva de mano (giro y desplazamiento) sin chocar con el borde
            z = max(z, float(geo.zoom_minimo(0.6 * deriva_f, (Ws, Hs), out_wh)) * (1 + 2 * 3.4 * deriva_f / 1080.0))
        zoom_b[a:b] = min(z, zoom_max)
        # punto de encuadre del tramo
        if modo == "sujeto" and es_cara and fh > 0:
            fh_out = fh * Hs * sc * z / H
            if "y" in (sp.get("encuadre") or {}):
                py = float(enc["y"])
            elif enc.get("tercios", True):
                py = 1 / 3 + 0.12 * fh_out                  # ojos (~38 % de la caja) sobre el tercio superior
                py = max(py, float(enc["aire_cabeza"]) + 0.85 * fh_out)   # aire de cabeza
                py = min(py, 0.6)
            else:
                py = 0.42
            m = float(np.median(mira[a:b][v])) if v.any() else 0.0
            am = float(enc["aire_mirada"])
            if "x" in (sp.get("encuadre") or {}):
                pxx = float(enc["x"])
            elif not vertical and enc.get("tercios", True) and abs(m) > 0.15:
                pxx = 2 / 3 if m < 0 else 1 / 3
            else:
                pxx = 0.5 - math.copysign(am * min(1.0, abs(m) / 0.3), m) if abs(m) > 0.15 else 0.5
            P[a:b] = (pxx, py)
        else:
            P[a:b] = (float(enc.get("x", 0.5)), float(enc.get("y", 0.5)))
        # seguimiento perezoso del sujeto, en unidades de salida
        if modo == "sujeto" and perf is not None:   # «lo que se mueve»: la ventana que contiene más interés
            ww, wh = geo.ventana(z, (Ws, Hs), out_wh)
            bx = [_mejor_centro(perf[k][0], ww) if perf[k] else np.nan for k in range(a, b)]
            by = [_mejor_centro(perf[k][1], wh) if perf[k] else np.nan for k in range(a, b)]
            Sx = _rellenar_nan(np.array(bx, np.float64), 0.5)
            Sy = _rellenar_nan(np.array(by, np.float64), 0.5)
        if modo == "sujeto":
            ww, wh = geo.ventana(z, (Ws, Hs), out_wh)
            dz = float(seguir["zona_muerta"])
            sig = float(seguir["suavizado"]) * fps
            if sujeto == "cursor":
                dz = max(dz, 0.12)
            elif perf is not None:
                dz = max(dz, 0.08)
            S_cam[a:b, 0] = _seguir(Sx, dz * ww, sig)
            S_cam[a:b, 1] = _seguir(Sy, dz * wh, sig)
        else:
            S_cam[a:b] = np.column_stack([Sx, Sy])

    # -------- 3. claves, golpes, asentamiento, acciones
    def _lista_claves(prop):
        out = []
        for i, k in enumerate(sp.get("claves") or []):
            if isinstance(k, dict) and k.get(prop) is not None:
                tk = _t_de(k, f"claves[{i}]")
                if tk is not None:
                    out.append((tk, float(k[prop]), k.get("ease", "suave")))
        return out

    kz = _lista_claves("zoom")
    zoom = cv.claves(t_loc, kz, float(zoom_b[0]) if N else 1.0) if kz else zoom_b.copy()
    kr = _lista_claves("rot")
    rot = cv.claves(t_loc, kr, 0.0) if kr else np.zeros(N)
    for prop, col in (("sujeto_x", 0), ("sujeto_y", 1)):
        kk = _lista_claves(prop)
        if kk and N:
            P[:, col] = cv.claves(t_loc, kk, float(P[0, col]))
    cx_f = cy_f = None                               # centro en modo fijo
    kx, ky = _lista_claves("x"), _lista_claves("y")
    kpx, kpy = _lista_claves("pan_x"), _lista_claves("pan_y")
    centro = sp.get("centro") or [0.5, 0.5]

    # acciones (A2) o clics del cursor → claves de zoom/centro
    evs = []
    if sujeto in ("acciones", "cursor") or sp.get("acciones") is not None:
        crudos = None
        if eventos_accion:
            dims = (pw, ph) if pw else (Ws, Hs)
            from .seguimiento import normalizar_eventos
            crudos = [dict(e, t_src=float(e["t"])) for e in normalizar_eventos(eventos_accion, dims[0], dims[1])]
        elif pista and pista.get("acciones"):
            pss = float(pista.get("ss") or 0.0)
            crudos = [dict(e, t_src=pss + float(e["t"])) for e in pista["acciones"]]
        if crudos and N:
            for e in crudos:
                if t_src[0] - 1e-6 <= e["t_src"] <= t_src[-1] + 1.0 / fps and t_src[-1] > t_src[0]:
                    tl = float(np.interp(e["t_src"], t_src, t_loc))
                    evs.append({"t": tl, "tipo": e.get("tipo", ""), "caja": _norm_caja(e["caja"])})
            evs.sort(key=lambda e: e["t"])
        elif sujeto == "acciones":
            avisos.append("camara: sujeto 'acciones' sin eventos de A2 (<video>.eventos.json); plano abierto")
    acc_ev = []
    if evs:
        ka = _claves_acciones(evs, dict(DEF_ACCIONES, **(sp.get("acciones") or {})), float(zoom_b[0]),
                              (Ws, Hs), out_wh, centro, dur)
        acc_ev = [{"t": round(t0 + e["t"], 4), "tipo": "accion", "accion": e.get("tipo", "")} for e in evs]
        if modo == "sujeto" and sujeto == "cursor":
            zoom = cv.claves(t_loc, ka["zoom"] + kz, float(zoom_b[0]))
        else:
            zoom = cv.claves(t_loc, ka["zoom"] + kz, float(zoom_b[0]))
            kx = ka["x"] + kx
            ky = ka["y"] + ky
            modo = "fijo"

    golpes_ev = []
    golpes = list(sp.get("golpes") or [])
    usados = {str(g.get("cue")) for g in golpes if g.get("cue")}
    if sp.get("auto_cues"):
        for cid, c in cues.items():
            if c.get("tipo") in ("golpe", "remate") and cid not in usados:
                golpes.append({"cue": cid, "fuerza": int(min(3, max(1, int(c.get("fuerza", 2) or 2))))})
    zoom_golpes = np.zeros(N)
    zb_mb = np.zeros(N)                                  # desenfoque de zoom pedido por golpes
    for i, g in enumerate(golpes):
        tg = _t_de(g, f"golpes[{i}]")
        if tg is None:
            continue
        cue = cues.get(str(g.get("cue"))) if g.get("cue") else None
        fz = int(g.get("fuerza") or (cue or {}).get("fuerza") or 2)
        amp = float(g["zoom"]) if g.get("zoom") is not None else AMP_GOLPE.get(min(3, max(1, fz)), 0.08)
        at = float(g.get("ataque", DEF_GOLPE["ataque"]))
        mt = float(g.get("mantener", DEF_GOLPE["mantener"]))
        so = float(g.get("soltar", DEF_GOLPE["soltar"]))
        if tg + mt + so < -0.05 or tg - at > dur + 0.05:
            continue
        reb = bool(g.get("rebote", True))
        if g.get("doble"):   # dos golpes distintos (snap_zoom de camara_v2): el segundo a +0.22 s al 60 %
            so = min(so, 0.2)
            env = cv.golpe(t_loc - tg, at, mt, so, reb) + 0.6 * cv.golpe(t_loc - tg - 0.22, at, mt, so, reb)
        else:
            env = cv.golpe(t_loc - tg, at, mt, so, reb)
        zoom_golpes += amp * env
        if g.get("desenfoque"):
            zb_mb = np.maximum(zb_mb, np.where((t_loc >= tg - at) & (t_loc <= tg + 1e-9), 1.0, 0.0))
        golpes_ev.append({"t": round(t0 + tg, 4), "tipo": "golpe", "fuerza": fz, "zoom": round(amp, 4)})

    zoom_ast = np.zeros(N)
    if ast_dur > 0 and ast_amp > 0 and N:
        for tc in [0] + inicios_plano:
            zoom_ast += ast_amp * cv.asentar(t_loc - tc / fps, ast_dur)

    # -------- 4. giro: tilts
    tilts_ev = []
    tl_items = []
    for i, w in enumerate(sp.get("tilt") or []):
        tt = _t_de(w, f"tilt[{i}]")
        if tt is not None:
            tl_items.append((tt, w))
    tl_items.sort(key=lambda x: x[0])
    for k, (tt, w) in enumerate(tl_items):
        if w.get("grados") is not None:
            gr = float(w["grados"])
        else:
            # camara_v2 alternaba el lado y su impulso llegaba al 79 % de AMP_TILT: mismo giro real
            gr = (1 if k % 2 == 0 else -1) * 0.79 * AMP_TILT.get(int(w.get("fuerza") or 2), 3.8)
        rot += gr * cv.impulso(t_loc - tt, float(w.get("dur", DEF_TILT_DUR)))
        tilts_ev.append({"t": round(t0 + tt, 4), "tipo": "tilt", "grados": gr})

    # -------- 5. desplazamientos: deriva, sacudidas, whips
    dx = np.zeros(N)
    dy = np.zeros(N)
    fase = _fase(semilla, 0)
    ddx, ddy, drot = cv.deriva(t_abs, deriva_f, fase)
    dx += ddx * px1080
    dy += ddy * px1080
    rot += drot
    sac_ev = []
    zoom_sac = np.zeros(N)
    sacs = list(sp.get("sacudidas") or [])
    usados_s = {str(s.get("cue")) for s in sacs if s.get("cue")}
    if sp.get("auto_cues"):
        for cid, c in cues.items():
            if c.get("tipo") in ("golpe", "remate") and int(c.get("fuerza", 1) or 1) >= 2 and cid not in usados_s:
                sacs.append({"cue": cid, "fuerza": FUERZA_SACUDIDA.get(int(c.get("fuerza", 2)), 0.55)})
    for i, s in enumerate(sacs):
        ts = _t_de(s, f"sacudidas[{i}]")
        if ts is None:
            continue
        pxs = float(s["px"]) if s.get("px") is not None else PX_SACUDIDA * float(s.get("fuerza", 0.5))
        dd = float(s.get("dur", DEF_SACUDIDA_DUR))
        if s.get("estilo") == "clasica":
            sx, sy = cv.sacudida_clasica(t_loc - ts, pxs, fps)
            sr = np.zeros(N)
        else:
            sx, sy, sr = cv.sacudida(t_loc - ts, pxs, dd, _fase(semilla, 100 + i))
            if s.get("giro") is False:
                sr = np.zeros(N)
        dx += sx * px1080
        dy += sy * px1080
        rot += sr
        env = np.where((t_loc >= ts) & (t_loc < ts + dd), pxs * np.exp(-np.maximum(t_loc - ts, 0) * 8.0), 0.0)
        zoom_sac += 2.0 * env / 1080.0                   # margen para que la sacudida no choque con el borde
        sac_ev.append({"t": round(t0 + ts, 4), "tipo": "sacudida", "px": round(pxs, 2)})

    whips = _whips(sp, ctx, cues, t0, dur, fps, inicios_plano, avisos)
    wx = np.zeros(N)
    wy = np.zeros(N)
    mb_t = np.zeros(N, dtype=np.int8)
    mb_f = np.zeros(N)
    mb_a = np.zeros(N)
    zoom_whip = np.ones(N)
    whip_ev = []
    for w in whips:
        dxw, dyw = DIRS[w["dir"]]
        L = W if dxw else H
        off = cv.whip_desplazamiento(t_abs, w["a"], w["m"], w["b"], L)
        off2 = cv.whip_desplazamiento(t_abs + 1.0 / fps, w["a"], w["m"], w["b"], L)
        dentro = (t_abs >= w["a"] - 1e-9) & (t_abs <= w["b"] + 1e-9)
        wx += dxw * off
        wy += dyw * off
        vel = np.abs(off2 - off) / px1080
        f = np.minimum(MB_WHIP_MAX, 0.9 * vel)
        mejor = dentro & (f > mb_f)
        mb_t = np.where(mejor & (f > 0.5), 1, mb_t).astype(np.int8)
        mb_f = np.where(mejor & (f > 0.5), f, mb_f)
        mb_a = np.where(mejor & (f > 0.5), 0.0 if dxw else 90.0, mb_a)
        zoom_whip *= 1 + (0.06 + 0.04 * w["fuerza"]) * cv.campana(t_abs, w["a"], w["b"])
        whip_ev.append({"t": round(w["a"], 4), "tipo": "whip", "fuerza": w["fuerza"], "a": round(w["a"], 4),
                        "b": round(w["b"], 4), "m": round(w["m"], 4), "dir": w["dir"]})

    # -------- zoom total
    zoom = (zoom + zoom_golpes + zoom_ast + zoom_sac) * zoom_whip
    zoom = np.maximum(zoom, 1.0)

    # -------- centro de la ventana
    if modo == "sujeto":
        cx, cy = geo.centro_para_sujeto(S_cam[:, 0], S_cam[:, 1], P[:, 0], P[:, 1], zoom, rot, (Ws, Hs), out_wh)
    else:
        if kx:
            cx_f = cv.claves(t_loc, kx, float(centro[0]))
        elif kpx:
            pan = cv.claves(t_loc, kpx, 0.0)
            ww, _wh = geo.ventana(zoom, (Ws, Hs), out_wh)
            cx_f = 0.5 + (1 - ww) / 2 * pan
        if ky:
            cy_f = cv.claves(t_loc, ky, float(centro[1]))
        elif kpy:
            pan = cv.claves(t_loc, kpy, 0.0)
            _ww, wh = geo.ventana(zoom, (Ws, Hs), out_wh)
            cy_f = 0.5 + (1 - wh) / 2 * pan
        cx = cx_f if cx_f is not None else np.full(N, float(centro[0]))
        cy = cy_f if cy_f is not None else np.full(N, float(centro[1]))
    cx_obj, cy_obj = np.array(cx, dtype=np.float64), np.array(cy, dtype=np.float64)
    cx, cy = geo.desplazar_centro(cx_obj, cy_obj, dx + wx, dy + wy, zoom, rot, (Ws, Hs), out_wh)

    # -------- 6. cobertura
    zmin = geo.zoom_minimo(rot, (Ws, Hs), out_wh)
    subio = zmin - zoom
    zoom = np.where(zoom < zmin, zmin * (1 + 1e-9), zoom)
    xmin, xmax, ymin, ymax = geo.limites_centro(zoom, rot, (Ws, Hs), out_wh)
    xmid, ymid = (xmin + xmax) / 2, (ymin + ymax) / 2
    xmin, xmax = np.minimum(xmin, xmid), np.maximum(xmax, xmid)
    ymin, ymax = np.minimum(ymin, ymid), np.maximum(ymax, ymid)
    cx2 = np.clip(cx, xmin, xmax)
    cy2 = np.clip(cy, ymin, ymax)
    especiales = np.zeros(N, dtype=bool)
    for w in whips:
        especiales |= (t_abs >= w["a"] - 0.05) & (t_abs <= w["b"] + 0.05)
    for e in sac_ev:
        especiales |= (t_abs >= e["t"]) & (t_abs <= e["t"] + 0.6)
    for e in tilts_ev:
        especiales |= (t_abs >= e["t"] - 0.3) & (t_abs <= e["t"] + 1.0)
    n_zoom = int(((subio > 0.01) & ~especiales).sum())
    if n_zoom:
        avisos.append(f"camara: cobertura: el zoom subió hasta +{float(subio.max()):.3f} en {n_zoom} cuadros para "
                      "no mostrar bordes (giro)")
    if modo == "sujeto" and es_cara and N:
        desv = np.hypot((cx2 - cx) * Ws * sc * zoom / W, (cy2 - cy) * Hs * sc * zoom / H)
        malos = (desv > 0.08) & ~especiales & valido
        n_borde = int(malos.sum())
        if n_borde:
            avisos.append(f"camara: cobertura: en {n_borde} cuadros la cara quedó hasta "
                          f"{100 * float(desv[malos].max()):.0f} % del cuadro lejos de su encuadre (está pegada al "
                          "borde de la fuente; sube zoom_base o mueve encuadre.y)")
    cx, cy = cx2, cy2

    # -------- 7. desenfoques de zoom (golpes con desenfoque, cortes)
    mb_c = np.tile(np.array([0.5, 0.5]), (N, 1))
    if modo == "sujeto":
        mb_c = P.copy()
    if N > 1:
        dz_rel = np.abs(np.diff(zoom, append=zoom[-1])) / zoom
        zf = np.where(zb_mb > 0, np.minimum(0.08, dz_rel), 0.0)
        k_cortes = float(sp.get("desenfoque_cortes", 0.0) or 0.0)
        if k_cortes > 0:
            for tc in [0] + inicios_plano + [N]:
                dd = np.arange(N) - tc
                ramp = np.where((dd >= -3) & (dd < 0), (dd + 3) / 3.0, np.where((dd >= 0) & (dd < 4), 1 - dd / 4.0, 0))
                zf = np.maximum(zf, 0.075 * k_cortes * ramp)
        usar = (mb_t == 0) & (zf > 0.004)
        mb_t = np.where(usar, 2, mb_t).astype(np.int8)
        mb_f = np.where(usar, zf, mb_f)

    # -------- velocidad (px@1080 por cuadro) y caras en la salida
    vel = _velocidad(cx, cy, zoom, rot, (Ws, Hs), out_wh) / px1080
    caras_out = []
    for i in range(N):
        lst = []
        for b in ([caja_suj[i]] if caja_suj[i] else []) + otras[i]:
            r = geo.caja_a_salida(b, float(cx[i]), float(cy[i]), float(zoom[i]), float(rot[i]), (Ws, Hs), out_wh)
            if r:
                lst.append(r)
        caras_out.append(lst)

    eventos = sorted(golpes_ev + tilts_ev + sac_ev + whip_ev + acc_ev, key=lambda e: e["t"])
    eventos = [e for e in eventos if t0 - 1.0 <= e["t"] <= t0 + dur + 1.0]
    info = {"modo": modo, "sujeto": sujeto, "zoom_base": [round(float(v), 4) for v in
                                                           sorted(set(np.round(zoom_b, 4).tolist()))],
            "planos": len(tramos), "metodo_pista": (pista or {}).get("metodo")}
    return CamaraToma(fps=fps, salida=out_wh, fuente=(Ws, Hs), t0_salida=t0, cx=cx, cy=cy, zoom=zoom, rot=rot,
                      mb_tipo=mb_t, mb_fuerza=mb_f, mb_angulo=mb_a, mb_centro=mb_c, vel=vel, caras=caras_out,
                      whips=whips, eventos=eventos, avisos=_unicos(avisos), info=info)


def _mejor_centro(perfil, ancho: float) -> float:
    """Centro (0..1) de la ventana de `ancho` (fracción) que encierra más masa del perfil; empate → lo más centrado."""
    if not perfil or ancho >= 0.999:
        return 0.5
    v = np.asarray(perfil, dtype=np.float64)
    if v.sum() <= 0:
        return 0.5
    n = len(v)
    acum = np.concatenate([[0.0], np.cumsum(v)])
    xs = np.linspace(0, 1, n + 1)
    cs = np.linspace(ancho / 2, 1 - ancho / 2, 101)
    masa = np.interp(cs + ancho / 2, xs, acum) - np.interp(cs - ancho / 2, xs, acum)
    mejor = masa.max()
    ok = np.flatnonzero(masa >= mejor * 0.995)
    return float(cs[ok[np.argmin(np.abs(cs[ok] - 0.5))]])


def _rellenar_nan(x: np.ndarray, defecto: float) -> np.ndarray:
    ok = np.isfinite(x)
    if not ok.any():
        return np.full(x.shape, defecto)
    idx = np.arange(len(x))
    return np.interp(idx, idx[ok], x[ok])


def _unicos(xs: list[str]) -> list[str]:
    vistos, out = set(), []
    for x in xs:
        if x not in vistos:
            vistos.add(x)
            out.append(x)
    return out


def _velocidad(cx, cy, zoom, rot, src_wh, out_wh) -> np.ndarray:
    """Máximo desplazamiento por cuadro (px de salida) de las esquinas y el centro de la imagen."""
    N = len(cx)
    if N < 2:
        return np.zeros(N)
    W, H = float(out_wh[0]), float(out_wh[1])
    Ws, Hs = float(src_wh[0]), float(src_wh[1])
    s = geo.escala_cubrir(src_wh, out_wh) * zoom
    th = np.radians(rot)
    c, si = np.cos(th), np.sin(th)
    pts = np.array([[0, 0], [W, 0], [0, H], [W, H], [W / 2, H / 2]], np.float64) - np.array([W / 2, H / 2])
    # salida → fuente en el cuadro n
    sxs = (c[:, None] * pts[None, :, 0] + si[:, None] * pts[None, :, 1]) / s[:, None] + (cx * Ws)[:, None]
    sys_ = (-si[:, None] * pts[None, :, 0] + c[:, None] * pts[None, :, 1]) / s[:, None] + (cy * Hs)[:, None]
    # fuente → salida en el cuadro n+1
    c1, s1, z1 = c[1:], si[1:], s[1:]
    ddx = sxs[:-1] - (cx[1:] * Ws)[:, None]
    ddy = sys_[:-1] - (cy[1:] * Hs)[:, None]
    ox = z1[:, None] * (c1[:, None] * ddx - s1[:, None] * ddy)
    oy = z1[:, None] * (s1[:, None] * ddx + c1[:, None] * ddy)
    v = np.hypot(ox - pts[None, :, 0], oy - pts[None, :, 1]).max(axis=1)
    return np.append(v, v[-1])


def _whips(sp: dict, ctx, cues: dict, t0: float, dur: float, fps: float, inicios_plano: list, avisos: list) -> list:
    """Whips que tocan esta toma, en tiempo ABSOLUTO: los propios (t local o cue), los de OTRAS tomas anclados a un cue
    (así la toma siguiente pinta la mitad de entrada) y, con `auto_cues`, los cues de tipo whip."""
    crudos = []
    for i, w in enumerate(sp.get("whip") or []):
        if "cue" in w:
            c = cues.get(str(w["cue"]))
            if c is None:
                avisos.append(f"camara: el cue '{w['cue']}' no está resuelto; se omite (whip[{i}])")
                continue
            tw = float(c["t"]) + float(w.get("desfase", 0.0) or 0.0)
        elif "t" in w:
            tw = t0 + float(w["t"]) + float(w.get("desfase", 0.0) or 0.0)
        else:
            continue
        if "fuerza" not in w and "cue" in w:
            w = dict(w, fuerza=int(cues[str(w["cue"])].get("fuerza", 2) or 2))
        crudos.append((tw, w, str(w.get("cue", f"t{tw:.3f}"))))
    vistos = {k for _t, _w, k in crudos}
    plan_raw = _g(ctx, "plan_raw", None) or {}
    for g in plan_raw.get("timeline") or [] if isinstance(plan_raw, dict) else []:
        for tm in (g.get("tomas") or []) if isinstance(g, dict) else []:
            cam = ((tm.get("cuadro") or {}).get("camara") or {}) if isinstance(tm, dict) else {}
            for w in cam.get("whip") or [] if isinstance(cam, dict) else []:
                if isinstance(w, dict) and "cue" in w and str(w["cue"]) not in vistos and str(w["cue"]) in cues:
                    tw = float(cues[str(w["cue"])]["t"]) + float(w.get("desfase", 0.0) or 0.0)
                    crudos.append((tw, w, str(w["cue"])))
                    vistos.add(str(w["cue"]))
    if sp.get("auto_cues"):
        for cid, c in cues.items():
            if c.get("tipo") == "whip" and cid not in vistos:
                crudos.append((float(c["t"]), {"fuerza": int(c.get("fuerza", 2) or 2)}, cid))
    out = []
    t1 = t0 + dur
    for tw, w, k in crudos:
        D = float(w.get("dur", DEF_WHIP_DUR))
        a, b = tw - 0.364 * D, tw + 0.636 * D
        if b < t0 - 1.0 / fps or a > t1 + 1.0 / fps:
            continue
        if a < t0 - 1e-9 < b:
            m = t0                                    # mitad de entrada: el corte es el inicio de esta toma
        elif a < t1 - 1e-9 < b:
            m = t1                                    # mitad de salida: el corte es el final de esta toma
        else:
            m = next((t0 + c / fps for c in inicios_plano if a < t0 + c / fps < b), (a + b) / 2)
        out.append({"a": a, "b": b, "m": m, "dir": w.get("dir", "derecha") if w.get("dir") in DIRS else "derecha",
                    "fuerza": int(w.get("fuerza") or 2), "id": k})
    return sorted(out, key=lambda w: w["a"])


def _claves_acciones(evs: list, prm: dict, zoom_base: float, src_wh, out_wh, centro, dur: float) -> dict:
    """Claves de zoom y centro para encuadrar cada evento de A2: llega `anticipo` s ANTES del evento (en `ir` s con
    curva suave), se queda mientras sigan llegando eventos (`agrupar`), y vuelve al plano abierto `mantener` s después
    del último (en `soltar` s)."""
    Ws, Hs = float(src_wh[0]), float(src_wh[1])
    W, H = float(out_wh[0]), float(out_wh[1])
    sc = geo.escala_cubrir(src_wh, out_wh)
    ant, ir, mant, solt = (float(prm[k]) for k in ("anticipo", "ir", "mantener", "soltar"))
    llenar, zmax, agrupar = float(prm["llenar"]), float(prm["zoom_max"]), float(prm["agrupar"])
    abierto = (zoom_base, float(centro[0]), float(centro[1]))
    kz, kx, ky = [], [], []

    def objetivo(e):
        x, y, w, h = e["caja"]
        bw = max(1e-3, w) * Ws * sc / W
        bh = max(1e-3, h) * Hs * sc / H
        z_lim = max(zoom_base, min(zmax, 4.0 / sc))      # no ampliar la fuente más de 4× (se vería borroso)
        z = float(np.clip(llenar / max(bw, bh), zoom_base, z_lim))
        return (z, x + w / 2, y + h / 2)

    def poner(t, v, ease):
        kz.append((t, v[0], ease))
        kx.append((t, v[1], ease))
        ky.append((t, v[2], ease))

    actual = abierto
    ult = 0.0                                         # hasta cuándo la cámara está ocupada (llegó o soltó)
    t_prev = -1e9                                     # el evento anterior: no se sale antes de verlo pasar
    for k, e in enumerate(evs):
        obj = objetivo(e)
        llega = e["t"] - ant
        sale = llega - ir
        if k == 0 and sale <= 0.0:
            poner(0.0, obj, "corte")                  # el primer evento está pegado al inicio: ya empieza encuadrado
            actual, ult = obj, max(0.0, llega)
        else:
            sale = max(sale, ult, t_prev + 0.08)      # eventos juntos: el viaje se acorta (mín. 0.15 s)
            if llega - sale < 0.15:
                sale = max(ult, llega - 0.15)
            if llega <= sale:
                llega = sale + 0.15
            poner(sale, actual, "lineal")
            poner(llega, obj, "suave")
            actual, ult = obj, llega
        t_prev = e["t"]
        sig = evs[k + 1]["t"] if k + 1 < len(evs) else None
        if sig is None or sig - e["t"] > agrupar:
            ini = e["t"] + mant
            fin = ini + solt
            if (sig is None or sig - ant - ir > fin + 0.1) and fin < dur + 5:
                poner(ini, actual, "lineal")
                poner(fin, abierto, "suave")
                actual, ult = abierto, fin
    return {"zoom": kz, "x": kx, "y": ky}
