# -*- coding: utf-8 -*-
"""De la partitura al arreglo: tempo que cae en los cortes, secciones, armonía, patrones, melodía, rellenos, golpes y final → eventos.

Tempo: se elige dentro del rango del género para que los cortes caigan en la rejilla y el sobrante (≤ 3.5 %) se reparte con un mapa de
tempo por tramos, como hace un compositor de cine: cada corte queda EXACTO en un pulso (o medio pulso) sin que se note el cambio.
El golpe principal y el final reinician el compás (caen en tiempo fuerte aunque el compás de antes quede corto).
"""
from __future__ import annotations

import math

import numpy as np

from . import instrumentos as I
from . import recetas as G
from . import patrones as P
from . import teoria as T
from .partitura import COMPASES, _seccion

ESTIRA = 0.035      # cuánto se puede estirar el tempo de un tramo sin que se note
V = {"X": 114, "x": 92, "o": 58, "r": 84, "t": 80, "f": 100, "u": 80, "d": 94, "m": 46, "n": 92}


# ====================================================================== tempo
class Mapa:
    """Pulsos ↔ segundos, lineal por tramos."""

    def __init__(self, spb: float, anclas):
        self.spb = spb
        a = sorted(anclas)
        self.b = np.array([x[0] for x in a])
        self.s = np.array([x[1] for x in a])

    def t(self, b: float) -> float:
        i = int(np.searchsorted(self.b, b, "right")) - 1
        if i < 0:
            return float(self.s[0] + (b - self.b[0]) * self.spb)
        if i >= len(self.b) - 1:
            return float(self.s[-1] + (b - self.b[-1]) * self.spb)
        return float(self.s[i] + (b - self.b[i]) * (self.s[i + 1] - self.s[i]) / (self.b[i + 1] - self.b[i]))

    def beat(self, t: float) -> float:
        i = int(np.searchsorted(self.s, t, "right")) - 1
        if i < 0:
            return float(self.b[0] + (t - self.s[0]) / self.spb)
        if i >= len(self.s) - 1:
            return float(self.b[-1] + (t - self.s[-1]) / self.spb)
        return float(self.b[i] + (t - self.s[i]) * (self.b[i + 1] - self.b[i]) / (self.s[i + 1] - self.s[i]))


def elegir_tempo(tiempos, rango, pulsos: int, fuertes=()) -> tuple:
    """(bpm, anclas [(pulso, seg)], error máximo s). `fuertes`: golpes que deben caer en pulso entero."""
    lo, pref, hi = rango
    G_ = [t for t in tiempos if t > 0.05]
    if not G_:
        return pref, [(0.0, 0.0)], 0.0
    mejor = None
    for bpm in np.arange(lo, hi + 1e-9, 0.1):
        spb = 60.0 / bpm
        anclas, err, costo = [(0.0, 0.0)], 0.0, abs(bpm - pref) / pref * 2.2
        for t in G_:
            b0, t0 = anclas[-1]
            x = (t - t0) / spb
            paso = 1.0 if any(abs(t - f) < 1e-6 for f in fuertes) else 0.5
            n = max(paso, round(x / paso) * paso)
            if paso == 1.0:
                n = max(1.0, round(x + b0) - b0)     # pulso entero contado desde el inicio
            r = abs(n - x) / max(x, 1e-6)
            if r > ESTIRA and paso == 0.5:
                n2 = max(0.25, round(x * 4) / 4)
                if abs(n2 - x) / max(x, 1e-6) <= ESTIRA:
                    n, r = n2, abs(n2 - x) / max(x, 1e-6)
                    costo += 0.06
            if r > ESTIRA:
                e = abs(n - x) * spb
                costo += 0.35 + e * 3 + (0.6 if paso == 1.0 else 0)
                if paso == 1.0 or r <= 0.055:      # el principal siempre se ancla; un corte, si el ajuste todavía pasa
                    anclas.append((b0 + n, t))
                else:
                    err = max(err, e)
                continue
            costo += r * 4
            if paso == 1.0 and (b0 + n) % pulsos:
                costo += 0.05
            anclas.append((b0 + n, t))
        if mejor is None or costo < mejor[0]:
            mejor = (costo, float(bpm), anclas, err)
    return mejor[1], mejor[2], mejor[3]


# ====================================================================== golpes
def normalizar_golpes(golpes, dur: float) -> tuple:
    out, avisos = [], []
    for g in golpes or ():
        try:
            if isinstance(g, dict):
                t, tipo, f = float(g.get("t", g.get("tiempo"))), str(g.get("tipo", "corte")), float(g.get("fuerza", 1.0))
            elif isinstance(g, (list, tuple)):
                t, tipo, f = float(g[0]), "corte", float(g[1]) if len(g) > 1 else 1.0
            else:
                t, tipo, f = float(g), "corte", 1.0
        except (TypeError, ValueError, IndexError):
            avisos.append("un golpe no se entendió; se ignora")
            continue
        if not (math.isfinite(t) and 0.0 <= t < dur - 0.05):
            avisos.append(f"golpe en {t:.3f} s fuera de la duración; se ignora")
            continue
        if tipo not in ("corte", "principal", "final"):
            tipo = "corte"
        f = f if math.isfinite(f) else 1.0
        out.append({"t": t, "tipo": tipo, "fuerza": min(1.6, max(0.2, f))})
    out.sort(key=lambda d: d["t"])
    limpio = []
    for d in out[:200]:
        if limpio and d["t"] - limpio[-1]["t"] < 0.01:
            limpio[-1]["fuerza"] = max(limpio[-1]["fuerza"], d["fuerza"])
            if d["tipo"] != "corte":
                limpio[-1]["tipo"] = d["tipo"]
            continue
        limpio.append(d)
    return limpio, avisos


def elegir_principales(golpes, dur, final_t) -> list:
    m = [g["t"] for g in golpes if g["tipo"] == "principal" and g["t"] > 0.3]
    if m:
        return m
    cand, prev = [], 0.0
    for g in golpes:
        t = g["t"]
        if t > 0.9 and (final_t is None or t < final_t - 1e-6) and t < dur - 0.8:
            cand.append(((t - prev) * (1 + 0.3 * t / dur), t))
        prev = t
    cand.sort(reverse=True)
    return sorted(t for _, t in cand[: 1 if dur < 24 else max(1, int(round(dur / 14)))])


# ====================================================================== plan
class Plan:
    pass


def planear(part: dict, dur: float, golpes=(), secciones=None, final: str = "corto", voz=None, bpm=None) -> Plan:
    pl = Plan()
    pl.part, pl.dur = part, dur
    pl.pulsos, pl.ternario = COMPASES[part["compas"]]
    pl.unidad = pl.pulsos / 3.0 if part["compas"] == "6/8" else 1.0      # celdas en negras → pulsos
    gs, pl.avisos = normalizar_golpes(golpes, dur)
    pl.voz = []
    for v in voz or ():
        try:
            a, b = float(v[0]), float(v[1])
            if b > a:
                pl.voz.append((a, b))
        except (TypeError, ValueError, IndexError, KeyError):
            continue
    rango = [bpm * 0.999, bpm, bpm * 1.001] if bpm else part["rango_bpm"]
    secs_u = [s for s in (_seccion(x, pl.avisos) for x in list(secciones)[:24]) if s] if secciones else part["secciones"]
    # 1) golpe final
    final_t = None
    if final != "fundido":
        marc = [g["t"] for g in gs if g["tipo"] == "final"]
        if marc:
            final_t = marc[-1]
        elif gs and 0.3 <= dur - gs[-1]["t"] <= 1.4 and gs[-1]["t"] > 0.05:
            final_t = gs[-1]["t"]
    gs = [g for g in gs if final_t is None or g["t"] <= final_t + 1e-6]
    pl.principales = elegir_principales(gs, dur, final_t)
    tiempos_sec = []
    if secs_u:
        for s in secs_u:
            if s.get("t0") and s["tipo"] in ("drop", "estribillo") and not pl.principales and s["t0"] < dur - 1:
                tiempos_sec.append(float(s["t0"]))
    anclar = sorted({g["t"] for g in gs} | set(tiempos_sec) | ({final_t} if final_t else set()))
    fuertes = list(pl.principales) + tiempos_sec
    sin_anclas = not [t for t in anclar if t > 0.05]
    pulsos = pl.pulsos
    if sin_anclas and not bpm:      # nada que sincronizar: el tempo hace que quepan compases enteros y el final caiga en tiempo fuerte
        lo, pref, hi = rango
        obj = dur - (1.15 if final == "corto" else 0.5 if final == "seco" else 0.0)
        cands = []
        for k in range(1, 400):
            b = 60.0 * pulsos * k / obj
            if lo - 0.4 <= b <= hi + 0.4:
                cands.append((abs(b - pref) / pref + (0.015 if k % 2 else 0) + (0.01 if k % 4 else 0), b))
        pl.bpm = min(cands)[1] if cands else pref
        if final != "fundido":
            n = max(1, round(obj * pl.bpm / 60.0 / (pulsos if cands else 1)) * (pulsos if cands else 1))
            final_t = n * 60.0 / pl.bpm
            if not 0.4 < final_t < dur - 0.25:
                final_t = max(0.3, min(dur - 0.3, obj))
            pl.mapa = Mapa(60.0 / pl.bpm, [(0.0, 0.0), (float(n), final_t)])
        else:
            pl.mapa = Mapa(60.0 / pl.bpm, [(0.0, 0.0)])
        pl.error = 0.0
    else:
        pl.bpm, anclas, pl.error = elegir_tempo(anclar, rango, pulsos, fuertes)
        pl.mapa = Mapa(60.0 / pl.bpm, anclas)
        if final_t is None and final != "fundido":
            cola = 0.8 if final == "corto" else 0.35
            b = pl.mapa.beat(dur - cola)
            fb = math.floor(b + 1e-6)
            ult = pl.mapa.beat(gs[-1]["t"]) if gs else -1
            ini = max([pl.mapa.beat(p) for p in pl.principales] or [0.0])
            c = [x for x in (fb, fb - 1) if abs((x - ini) % pulsos) < 1e-6 and x > ult + 0.5 and dur - pl.mapa.t(x) <= 1.5]
            fb = c[0] if c else fb
            if fb > ult + 0.5 and pl.mapa.t(fb) > 0.3:
                final_t = pl.mapa.t(fb)
    pl.final_t = final_t
    pl.fin = final_t if final_t is not None else dur
    pl.golpes = gs
    pl.golpes_t = sorted({g["t"] for g in gs} | set(pl.principales) | ({final_t} if final_t is not None else set()))
    _secciones(pl, secs_u)
    _compases(pl)
    _armonia(pl)
    return pl


def _secciones(pl: Plan, secs_u) -> None:
    m, fin = pl.mapa, pl.fin
    compas_s = pl.pulsos * 60.0 / pl.bpm
    out = []
    if secs_u:
        lista = secs_u[:24]
        t, total_c = 0.0, sum(s.get("compases", 0) for s in lista) + sum(s.get("dur", 0) / compas_s for s in lista)
        esc = fin / (total_c * compas_s) if total_c and not any("t0" in s for s in lista) else 1.0
        for s in lista:
            s = dict(s)
            if "t0" in s:
                t = s["t0"]
            t0 = t
            if "t1" in s:
                t = max(t0, s["t1"])
            else:
                l = s["compases"] * compas_s if "compases" in s else s.get("dur", fin / max(1, len(lista)))
                t = t0 + l * esc
                t = m.t(round(m.beat(t))) if t < fin - 0.3 else fin
            s["t0"], s["t1"] = min(t0, fin), min(t, fin)
            if s["t1"] - s["t0"] > 0.02:
                out.append(s)
        out.sort(key=lambda s: s["t0"])
        if out:
            out[0]["t0"] = 0.0
            for a, b in zip(out, out[1:]):
                a["t1"] = b["t0"]
            out[-1]["t1"] = fin
            out = [s for s in out if s["t1"] - s["t0"] > 0.02]
        if out and not pl.principales:
            pl.principales = [s["t0"] for i, s in enumerate(out) if s["tipo"] in ("drop", "estribillo") and s["t0"] > 0.8
                              and s["energia"] > out[i - 1]["energia"]][:6]
    if not out:
        pts = [0.0] + [g for g in pl.golpes_t if 0.05 < g < fin - 1e-6] + [fin]
        if len(pts) == 2:                         # sin cortes: forma musical por compases
            nb = max(1, int(round(m.beat(fin) / pl.pulsos)))
            T_ = lambda c: m.t(c * pl.pulsos)     # noqa: E731
            if nb <= 2:
                out = [{"tipo": "drop", "t0": 0.0, "t1": fin, "energia": 0.85}]
            else:
                k = [0, max(1, round(nb * 0.2)), max(2, round(nb * 0.6)), nb]
                if nb > 24:
                    forma = [("intro", 0.4, 4), ("verso", 0.58, 8), ("build", 0.72, 4), ("drop", 1.0, 8), ("break", 0.35, 4), ("verso", 0.62, 8), ("build", 0.75, 4), ("drop", 1.0, 8)]
                    c, i = 0, 0
                    while c < nb:
                        tp, e, l = forma[i % len(forma)] if i < len(forma) else forma[1 + (i - 1) % (len(forma) - 1)]
                        c2 = min(nb, c + l)
                        c2 = nb if nb - c2 < 3 else c2
                        out.append({"tipo": tp, "energia": e, "t0": T_(c), "t1": T_(c2) if c2 < nb else fin})
                        c, i = c2, i + 1
                else:
                    out = [{"tipo": "intro", "energia": 0.45, "t0": 0.0, "t1": T_(k[1])}, {"tipo": "verso", "energia": 0.66, "t0": T_(k[1]), "t1": T_(k[2])},
                           {"tipo": "drop", "energia": 1.0, "t0": T_(k[2]), "t1": fin}]
                    if k[2] - k[1] >= 3:
                        mid = k[2] - max(1, (k[2] - k[1]) // 3)
                        out[1]["t1"] = T_(mid)
                        out.insert(2, {"tipo": "build", "energia": 0.76, "t0": T_(mid), "t1": T_(k[2])})
                pl.principales = [s["t0"] for s in out if s["tipo"] == "drop" and s["t0"] > 0.5]
                pl.golpes_t = sorted(set(pl.golpes_t) | set(pl.principales))
        else:
            hay0 = any(g["t"] < 0.05 for g in pl.golpes)
            n = len(pts) - 1
            pos_p = [i for i in range(n) if any(abs(pts[i] - p) < 1e-6 for p in pl.principales)]
            for i in range(n):
                a, b = pts[i], pts[i + 1]
                if b - a < 1e-3:
                    continue
                if i in pos_p:
                    tp, e = "drop", 1.0
                elif (i + 1) in pos_p:
                    tp, e = "build", 0.74
                elif pos_p and i > pos_p[-1] and i == n - 1 and n - 1 - pos_p[-1] >= 1:
                    tp, e = "outro", 0.82
                elif i == 0:
                    tp, e = ("estribillo", 0.84) if hay0 and n > 2 else ("intro", 0.5)
                else:
                    tp = "medio"
                    e = 0.58 + 0.16 * (i / max(1, n - 1)) + (0.05 if i % 2 else -0.03)
                out.append({"tipo": tp, "energia": e, "t0": a, "t1": b})
            if hay0 and out and out[0]["t1"] - out[0]["t0"] > 4.5 * compas_s / 2 and n <= 2:
                out[0]["energia"] = 0.7
    for s in out:
        s["b0"], s["b1"] = m.beat(s["t0"]), m.beat(s["t1"])
    pl.secs = out


def _compases(pl: Plan) -> None:
    """Compases [(b0, n_pulsos, índice desde el reinicio)] con reinicio en los golpes principales y el final."""
    m = pl.mapa
    fb = m.beat(pl.fin)
    rein = sorted({0.0} | {round(m.beat(p), 4) for p in pl.principales if 0.3 < p < pl.fin - 0.2})
    out = []
    for i, a in enumerate(rein):
        b = rein[i + 1] if i + 1 < len(rein) else fb
        x, k = a, 0
        while x < b - 1e-4:
            n = min(float(pl.pulsos), b - x)
            if n < pl.pulsos and n < 0.9 and out and out[-1][0] >= a:      # sobra casi nada: se lo queda el compás anterior
                out[-1] = (out[-1][0], out[-1][1] + n, out[-1][2])
            else:
                out.append((x, n, k))
            x += n
            k += 1
    pl.compases = out or [(0.0, float(pl.pulsos), 0)]
    pl.reinicios = rein


def _armonia(pl: Plan) -> None:
    """Línea de acordes [(b0, b1, acorde)]."""
    part = pl.part
    out = []
    n_c = len(pl.compases)
    cache: dict = {}

    def prog(nom):
        if nom not in cache:
            cache[nom] = part["acordes"].get(nom) or part["acordes"].get(str(nom).upper()) or (T.progresion(nom) if nom else None) or next(iter(part["acordes"].values()))
        return cache[nom]
    nombres = list(part["acordes"])
    ini_sec: dict = {}
    for ci, (b0, n, k) in enumerate(pl.compases):
        s = seccion_en(pl, b0 + 1e-3)
        sid = pl.secs.index(s)
        fijo = s.get("acordes")
        usa = fijo or (nombres[1] if len(nombres) > 1 and s["tipo"] in ("estribillo", "puente") and not part.get("acordes_propios") and sid else nombres[0])
        pr = prog(usa)
        if fijo:
            ini_sec.setdefault(sid, ci)
            idx = ci - ini_sec[sid]
        else:
            idx = k
        fila = pr[idx % len(pr)]
        ultimo = ci + 1 < n_c and pl.compases[ci + 1][2] == 0        # el compás antes de un reinicio: la vuelta de la progresión
        if ultimo and k >= 2 and not fijo:
            fila = pr[-1]
        if ci == n_c - 1 and n_c > 2 and pl.final_t is not None and part["cadencia"]:
            fila = [_dominante(part)] if len(fila) == 1 else [fila[0], _dominante(part)]
        for j, nom in enumerate(fila):
            out.append((b0 + n * j / len(fila), b0 + n * (j + 1) / len(fila), T.acorde(nom)))
    pl.acordes = out
    pl.esc = T.ESCALAS[part["escala"]]
    pl.esc_pcs = {(part["tono"] + i) % 12 for i in pl.esc}
    fin = part["acorde_final"]
    if not fin:
        prim = next(iter(part["acordes"].values()))[0][0]
        a0 = T.acorde(prim)
        menor = 3 in pl.esc and 4 not in pl.esc
        fin = prim if a0["raiz"] == part["tono"] else T.transponer_nombre("Cm" if menor else "C", part["tono"])
    pl.ac_final = T.acorde(fin)


def _dominante(part) -> str:
    return T.transponer_nombre("G7", part["tono"])


def seccion_en(pl: Plan, b: float) -> dict:
    r = pl.secs[0]
    for s in pl.secs:
        if s["b0"] <= b + 1e-6:
            r = s
    return r


def acorde_en(pl: Plan, b: float) -> dict:
    lo, hi = 0, len(pl.acordes) - 1
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if pl.acordes[mid][0] <= b + 1e-6:
            lo = mid
        else:
            hi = mid - 1
    return pl.acordes[lo][2]


def siguiente_acorde(pl: Plan, b: float) -> dict:
    for a, _, ac in pl.acordes:
        if a > b + 1e-6:
            return ac
    return pl.ac_final


def fin_acorde(pl: Plan, b: float) -> float:
    for a, c, _ in pl.acordes:
        if a - 1e-6 <= b < c - 1e-6:
            return c
    return b + pl.pulsos


# ====================================================================== arreglo
class Arreglo:
    """Escribe los eventos. notas[pista] = [(t, dur, midi, vel, extra)], bat = [(t, pieza, vel)], golpes aparte."""

    def __init__(self, pl: Plan, semilla: int):
        self.pl = pl
        self.p = pl.part
        self.rng = np.random.default_rng([semilla, 77])
        self.notas: dict = {}
        self.meta: dict = {}
        self.bat: list = []
        self.gbat: list = []
        self.gnotas: dict = {}
        self.risers: list = []
        self.subidas: list = []
        self.bombos: list = []
        self.tarolas: list = []
        self.silencios: list = []
        self.energias_c: dict = {}
        self._rellenos: list = []
        self._feel = {}

    # ------------------------------------------------------------ utilidades
    def energia(self, b: float) -> float:
        s = seccion_en(self.pl, b)
        e = s["energia"]
        if s["tipo"] == "build" and s["b1"] - s["b0"] >= 2:
            e += 0.14 * (b - s["b0"]) / (s["b1"] - s["b0"])
        return min(1.0, e)

    def en_voz(self, t0: float, t1: float, margen: float = 0.1) -> bool:
        return any(t0 < b + margen and t1 > a - margen for a, b in self.pl.voz)

    def callado(self, b: float, total: bool = False) -> bool:
        return any(a - 1e-4 <= b < c - 1e-4 and (tot or not total) for a, c, tot in self.silencios)

    def swing(self, b: float) -> float:
        s = self.p["swing"]
        if s <= 0 or self.pl.ternario:
            return b
        base = math.floor(b + 1e-6)
        f = b - base
        w = 0.5 + 0.25 * min(1.0, s / 0.66 if s >= 0.5 else s)
        if s >= 0.5:
            f = f * (w / 0.5) if f < 0.5 else w + (f - 0.5) * (1 - w) / 0.5
            return base + f
        h = math.floor(f / 0.5 + 1e-6) * 0.5
        g = (f - h) / 0.5
        g = g * (w / 0.5) if g < 0.5 else w + (g - 0.5) * (1 - w) / 0.5
        return base + h + g * 0.5

    def seg(self, b: float) -> float:
        return self.pl.mapa.t(b)

    def cuando(self, b: float, sigma_ms: float, sesgo_ms: float = 0.0, recto: bool = False) -> float:
        """Segundo en que suena un evento del pulso `b` (swing + humanización; exacto si cae en un golpe)."""
        t = self.seg(b if recto else self.swing(b))
        for g in self.pl.golpes_t:
            if abs(t - g) < 0.012:
                return g
        h = self.p["humano"]
        if h > 0:
            t += (float(self.rng.normal(0, sigma_ms)) * 1.3 * h + sesgo_ms * h) / 1000.0
        return max(0.0, t)

    def cerca_golpe(self, t: float, margen: float = 0.05) -> bool:
        return any(0.0005 < abs(t - g) < margen for g in self.pl.golpes_t)

    def acento(self, b: float) -> float:
        """Peso métrico del pulso dentro de su compás."""
        for b0, n, _ in reversed(self.pl.compases):
            if b >= b0 - 1e-6:
                x = b - b0
                break
        else:
            x = b
        if x < 1e-3:
            return 1.06
        if abs(x - round(x)) < 1e-3:
            return 1.02 if self.pl.pulsos == 4 and round(x) == 2 else 0.98
        return 0.93 if abs(x * 2 - round(x * 2)) < 1e-3 else 0.88

    def vel(self, base: float, b: float, e: float, k: float = 1.0) -> int:
        h = self.p["humano"]
        v = base * k * self.acento(b) * (0.74 + 0.3 * e)
        v += float(self.rng.normal(0, 2.2 + 5.5 * h))
        return int(max(8, min(126, v)))

    def poner(self, pid: str, t: float, dur: float, midi: float, vel: float, **extra):
        if t >= self.pl.fin - 0.012 or t < 0:
            return
        if self.cerca_golpe(t):
            return
        self.notas.setdefault(pid, []).append((t, max(0.03, min(dur, self.pl.fin - t + 0.05)), float(midi), int(vel), extra))

    # ------------------------------------------------------------ compases
    def pasos_de(self, rejilla: str):
        """[(b, paso, largo_paso, fila, ci)] de toda la pieza para una rejilla de uno o varios compases."""
        filas = P.pasos(rejilla)
        if not filas:
            return
        for ci, (b0, n, k) in enumerate(self.pl.compases):
            fila = filas[k % len(filas)]
            lp = self.pl.pulsos / len(fila)
            reps = int(math.ceil(n / self.pl.pulsos - 1e-6))
            for r in range(reps):
                for j in range(len(fila)):
                    x = r * self.pl.pulsos + j * lp
                    if x >= n - 1e-6:
                        break
                    yield b0 + x, j, lp, fila, b0 + n

    # ------------------------------------------------------------ batería
    def rellenar(self):
        """Elige dónde van los rellenos (últimos 1-2 tiempos antes de un cambio hacia arriba)."""
        op = P.RELLENOS.get(self.p["relleno"]) or []
        if not op or not self.p["bateria"]:
            return
        lim = []
        for s0, s1 in zip(self.pl.secs, self.pl.secs[1:]):
            if s1["energia"] >= s0["energia"] - 0.02 and s0["energia"] >= 0.42 and s0["b1"] - s0["b0"] >= 3:
                lim.append(s1["b0"])
        if self.pl.final_t is not None and len(self.pl.compases) > 2 and not self.p["remate"]:
            lim.append(self.pl.mapa.beat(self.pl.fin))
        for ci, (b0, n, k) in enumerate(self.pl.compases):      # y uno chico cada 4 compases
            if k and k % 4 == 0 and self.energia(b0) >= 0.6 and all(abs(b0 - x) > self.pl.pulsos for x in lim):
                lim.append(b0)
        for x in lim:
            tiempos = 2.0 if self.pl.pulsos >= 3 and self.energia(x - 0.5) > 0.55 else 1.0
            if any(a < x and c > x - tiempos for a, c, _ in self.silencios):
                tiempos = min(tiempos, 1.0)
                x = min(a for a, c, _ in self.silencios if a < x and c > x - 2.5) if any(a < x and c > x - 2.5 for a, c, _ in self.silencios) else x
            self._rellenos.append((x - tiempos, x, op[int(self.rng.integers(len(op)))]))

    def bateria(self):
        rej = self.p["bateria"]
        if not rej:
            return
        for nombre, txt in rej.items():
            pieza, _, en = nombre.partition("@")
            emin, emax = 0.0, 1.01
            if en:
                a, _, b = en.partition("-")
                try:
                    emin, emax = float(a), float(b) if b else 1.01
                except ValueError:
                    pass
            for b, j, lp, fila, fb in self.pasos_de(txt):
                ch = fila[j]
                if ch in ".-":
                    continue
                e = self.energia(b)
                if not emin - 1e-6 <= e < emax:
                    continue
                if e < 0.4 and pieza in ("bombo", "tarola") and not en and e < 0.36:
                    continue
                if any(a - 1e-4 <= b < c - 1e-4 for a, c, _ in self._rellenos) and pieza not in ("charles_pie", "maracas", "shaker", "guira"):
                    if pieza not in ("bombo",) or self.energia(b) < 0.7:
                        continue
                if self.callado(b):
                    continue
                voz = self.en_voz(self.seg(b), self.seg(b) + 0.05)
                self.golpe_bat(pieza, b, ch, lp, e, 0.86 if voz else 1.0)
        for a, c, pat in self._rellenos:
            for pieza, txt in pat.items():
                f = [ch for ch in txt if not ch.isspace()]
                n = int(round((c - a) * 4))
                f = f[-n:] if n < len(f) else f
                for i, ch in enumerate(f):
                    b = c - (len(f) - i) * 0.25
                    if ch not in ".-" and not self.callado(b, True):
                        self.golpe_bat(pieza, b, ch, 0.25, self.energia(b), 0.82 + 0.2 * i / max(1, len(f)))
        # platillo al entrar a una sección fuerte
        for s0, s1 in zip(self.pl.secs, self.pl.secs[1:]):
            if s1["energia"] >= 0.7 and s1["energia"] > s0["energia"] and self.p["relleno"] not in ("ninguno", "comedia", "flamenco", "bossa"):
                t = self.seg(s1["b0"])
                if not any(abs(t - g) < 0.05 for g in self.pl.golpes_t):
                    self.bat.append((t, "platillo", 88))

    def golpe_bat(self, pieza, b, ch, lp, e, k=1.0):
        fuerte = pieza in ("bombo", "tarola", "palmas")
        sig = 2.2 if fuerte else 4.0
        sesgo = {"charles": -2.0, "shaker": -3.0, "tarola": 2.5, "palmas": 2.0}.get(pieza, 0.0)
        ses_ = 1 if self.p["humano"] > 0.2 else 0
        base = V.get(ch, 92)
        reps = {"r": 2, "t": 3}.get(ch, 1)
        for r in range(reps):
            t = self.cuando(b + lp * r / reps, sig, sesgo * ses_)
            if t >= self.pl.fin - 0.02 or self.cerca_golpe(t, 0.055):
                continue
            if any(abs(t - g) < 0.0005 for g in self.pl.golpes_t) and pieza in ("bombo", "tarola", "platillo", "palmas", "taiko"):
                continue       # ahí pega el golpe
            v = self.vel(base * (1.0 if fuerte else 0.95), b, e, k * (1 - 0.14 * r))
            if ch == "f":
                self.bat.append((max(0, t - 0.022), pieza, int(v * 0.45)))
            self.bat.append((t, pieza, v))
            if pieza in ("bombo", "bombo2", "tamborazo") and ch in "Xx":
                self.bombos.append((t, v / 127))
            elif pieza in ("tarola", "palmas") and ch == "X":
                self.tarolas.append((t, 0.8 * v / 127))

    # ------------------------------------------------------------ pistas
    def activa(self, ps, b) -> bool:
        a, c = ps.get("energia", (0.0, 1.0))
        e = self.energia(b)
        if not a - 1e-6 <= e <= c + 1e-6:
            return False
        s = seccion_en(self.pl, b)
        nom = (I.normal(ps["id"]), I.normal(ps["instrumento"]), ps["papel"])
        if s.get("solo") and not any(n in s["solo"] for n in nom):
            return False
        if s.get("sin") and any(n in s["sin"] for n in nom):
            return False
        return True

    def pistas(self):
        for i, ps in enumerate(self.p["pistas"]):
            self._feel[ps["id"]] = float(self.rng.normal(0, 2.0)) + (2.5 if ps["papel"] == "bajo" else 0.0)
            if ps["papel"] == "bajo":
                self.bajo(ps)
            elif ps["papel"] in ("melodia", "riff", "adorno"):
                self.melodia(ps)
            else:
                self.acompanar(ps)

    def bajo(self, ps):
        f = I.ficha(ps["instrumento"])
        lo, hi = f["rango"]
        oct_ = 12 * int(ps.get("oct", 0))
        lo_r = max(lo, 28) if hi <= 58 else lo
        pat = P.BAJOS.get(ps["patron"], ps["patron"])
        if pat == "walking":
            return self._walking(ps, lo_r + oct_, f)
        base_lo = lo_r

        def raiz(pc):
            return T.raiz_grave(pc, base_lo, base_lo + 15 if base_lo + 15 < 45 else 43) + oct_
        gate = ps.get("dur", 0.92)
        pas = list(self.pasos_de(pat))
        for i, (b, j, lp, fila, fb) in enumerate(pas):
            ch = fila[j]
            if ch in ".-":
                continue
            if not self.activa(ps, b) or self.callado(b):
                continue
            n = 1
            while i + n < len(pas) and pas[i + n][3][pas[i + n][1]] == "-" and pas[i + n][0] < fb + self.pl.pulsos * 1.01:
                n += 1
            fin = b + lp * n
            cortes = [(b, min(fin, fin_acorde(self.pl, b)) if ch != "N" else fin)]
            if ch != "N" and n > 1:           # el acorde cambia a media nota larga: se retoca la raíz
                while cortes[-1][1] < fin - 0.24:
                    x = cortes[-1][1]
                    cortes.append((x, min(fin, fin_acorde(self.pl, x))))
            for q, (x0, x1) in enumerate(cortes):
                ac = siguiente_acorde(self.pl, x0) if ch == "N" else acorde_en(self.pl, x0)
                r = raiz(ac["bajo"] if ch in "RrN" or q else ac["raiz"])
                iv = ac["iv"]
                ter = 3 if ac["menor"] else (4 if 4 in iv else 7)
                qui = next((x for x in iv if x in (6, 7, 8)), 7)
                sep = 10 if (10 in iv or ac["menor"] or 11 not in iv) else 11
                d = {"R": 0, "r": 0, "N": 0, "5": qui, "3": ter, "8": 12, "7": sep, "4": 5, "6": 9, "2": 2, "1": 0}.get(ch if not q else "R", 0)
                m = r + d
                if ch == "a":
                    sig = raiz(siguiente_acorde(self.pl, x0)["bajo"])
                    m = sig + (-1 if self.rng.random() < 0.6 else (2 if (sig + 2) % 12 in self.pl.esc_pcs else 1))
                elif ch == "5" and m > base_lo + oct_ + 14:
                    m -= 12
                m = self._en_rango(m, lo + oct_ if oct_ < 0 else lo, hi + oct_ if oct_ > 0 else hi)
                e = self.energia(x0)
                v = self.vel(72 if ch == "r" else 98 if j == 0 else 92, x0, e, ps.get("vel", 1.0))
                t = self.cuando(x0, f["humano"] * 0.7, self._feel[ps["id"]])
                dur = (self.seg(x1) - self.seg(x0)) * (gate if n == 1 else 0.97)
                ex = {}
                if f["sinte"] in ("808", "808 larga") and ch in "8537" and self.rng.random() < 0.6:
                    ex["desliza"] = float(r - m) or -3.0
                    ex["desliza_s"] = 0.09
                self.poner(ps["id"], t, dur, m, v, **ex)

    @staticmethod
    def _en_rango(m, lo, hi):
        while m < lo:
            m += 12
        while m > hi:
            m -= 12
        return m

    def _walking(self, ps, lo, f):
        n_tot = int(round(self.pl.mapa.beat(self.pl.fin)))
        prev = None
        for b in range(n_tot):
            if not self.activa(ps, b) or self.callado(b):
                prev = None
                continue
            ac = acorde_en(self.pl, b)
            nuevo = b == 0 or acorde_en(self.pl, b - 0.5) is not ac
            sig = acorde_en(self.pl, b + 1) if b + 1 < n_tot else self.pl.ac_final
            if nuevo or prev is None:
                m = T.raiz_grave(ac["bajo"], lo, lo + 15)
                if prev is not None:
                    m = min((m + k for k in (-12, 0, 12) if lo <= m + k <= lo + 19), key=lambda x: abs(x - prev) + 0.5 * abs(x - lo - 8))
            elif sig is not ac:
                meta = T.raiz_grave(sig["bajo"], lo, lo + 15)
                meta = min((meta + k for k in (-12, 0, 12)), key=lambda x: abs(x - prev) + 0.5 * abs(x - lo - 8))
                m = meta + int(self.rng.choice([-1, 1, -2, 2], p=[0.4, 0.25, 0.2, 0.15]))
            else:
                cand = [x for x in range(prev - 5, prev + 6) if x != prev and lo <= x <= lo + 21 and (x % 12 in ac["pcs"] or x % 12 in self.pl.esc_pcs)]
                w = np.array([(2.2 if x % 12 in ac["pcs"] else 1.0) / (1 + 0.25 * abs(x - prev)) / (1 + 0.02 * (x - lo - 8) ** 2) for x in cand])
                m = int(self.rng.choice(cand, p=w / w.sum())) if cand else prev
            prev = m
            e = self.energia(b)
            t = self.cuando(b, f["humano"] * 0.7, self._feel[ps["id"]])
            self.poner(ps["id"], t, 60.0 / self.pl.bpm * 0.94, m, self.vel(96, b, e))
            if self.rng.random() < 0.14 and e > 0.5:
                self.poner(ps["id"], self.cuando(b + 0.5, 4), 0.09, m, self.vel(52, b, e))

    def acompanar(self, ps):
        f = I.ficha(ps["instrumento"])
        pat = P.ACORDES.get(ps["patron"], ps["patron"])
        fam = f["familia"]
        guit = fam in ("guitarra", "electrica") and ps["papel"] in ("acordes", "arpegio") and "centro" not in ps
        lo, hi = f["rango"]
        oct_ = 12 * int(ps.get("oct", 0))
        nv = int(ps.get("n", {"colchon": 4, "contra": 3}.get(ps["papel"], 4)))
        if fam in ("cuerda_solo", "madera", "lead") and "n" not in ps:
            nv = 1
        if fam == "bajo":
            nv = 1
        centro = ps.get("centro")
        if centro is None:
            centro = {"colchon": 60, "contra": 66, "arpegio": 64}.get(ps["papel"], 62)
            centro = min(max(centro, lo + 8), hi - 8)
        potencia = f["amp"] >= 1.8
        previo = None
        cache: dict = {}

        def voces(ac):
            nonlocal previo
            k = ac["nombre"]
            if k in cache and ps["papel"] != "colchon":
                return cache[k]
            if guit:
                if potencia:
                    r = 40 + (ac["raiz"] - 4) % 12
                    v = [r, r + 7, r + 12]
                else:
                    v = T.digitacion(ac, int(ps.get("tras", 0)))
                    if "n" in ps:
                        v = v[-nv:]
            elif ps["papel"] == "arpegio":
                v = T.voicing(ac, centro - 4, min(4, max(3, len(ac["iv"]))), previo)
            else:
                v = T.voicing(ac, centro, nv, previo, sin_raiz=nv >= 4, abierto=ps["papel"] == "colchon" and nv >= 4)
            v = [x + oct_ for x in v]
            previo = [x - oct_ for x in v]
            cache[k] = v
            return v
        gate = ps.get("dur", 0.9)
        resuena = fam in ("piano", "arpa", "perc_afinada", "guitarra", "tecla") and ps["papel"] == "arpegio" or (fam == "piano" and ps["patron"] in ("piano emotivo", "piano emotivo 2", "bolero arpegio", "piano vals"))
        pas = list(self.pasos_de(pat))
        for i, (b, j, lp, fila, fb) in enumerate(pas):
            ch = fila[j]
            if ch in ".-":
                continue
            if not self.activa(ps, b) or self.callado(b):
                continue
            t_voz = self.en_voz(self.seg(b), self.seg(b) + 0.1)
            if t_voz and (ps["papel"] == "contra" or (ps["papel"] == "arpegio" and self.energia(b) < 0.95 and fam in ("lead", "madera", "metal"))):
                continue
            n = 1
            while i + n < len(pas) and pas[i + n][3][pas[i + n][1]] == "-" and pas[i + n][0] < fb - 1e-6:
                n += 1
            fin = b + lp * n
            tramos = [(b, min(fin, fin_acorde(self.pl, b)))]
            if n > 1 and ch not in "n":
                while tramos[-1][1] < fin - 0.24:
                    x = tramos[-1][1]
                    tramos.append((x, min(fin, fin_acorde(self.pl, x))))
            elif ch == "n":
                tramos = [(b, fin)]
            # un acorde largo sigue sonando hasta el siguiente ataque si el patrón es de puras redondas
            for x0, x1 in tramos:
                ac = siguiente_acorde(self.pl, x0) if ch == "n" else acorde_en(self.pl, x0)
                vs = voces(ac)
                e = self.energia(x0)
                kv = ps.get("vel", 1.0) * (0.86 if t_voz else 1.0)
                base = V.get(ch, 88) * (0.8 if ps["papel"] == "colchon" else 0.92)
                t = self.cuando(x0, f["humano"], self._feel[ps["id"]])
                largo = self.seg(x1) - self.seg(x0)
                dur = largo * (gate if n == 1 else 0.985)
                if ch.isdigit():
                    ext = sorted(vs) + [x + 12 for x in sorted(vs)] + [x + 24 for x in sorted(vs)]
                    m = ext[min(int(ch) - 1, len(ext) - 1)]
                    m = self._en_rango(m, lo, hi)
                    if resuena:
                        dur = max(dur, min(2.2, self.seg(fin_acorde(self.pl, x0)) - self.seg(x0)))
                    ac_v = 92 if j % max(1, len(fila) // self.pl.pulsos) == 0 else 80
                    self.poner(ps["id"], t, dur, m, self.vel(ac_v, x0, e, kv))
                    if ps["patron"] in ("montuno", "montuno 2", "jaleo") and fam == "piano":     # montuno en octavas
                        self.poner(ps["id"], t + 0.002, dur, self._en_rango(m + 12, lo, hi), self.vel(ac_v - 6, x0, e, kv))
                        self.poner(ps["id"], t + 0.003, dur, self._en_rango(m - 12, lo, hi), self.vel(ac_v - 16, x0, e, kv))
                    continue
                if ch in "bq":
                    m = (T.raiz_grave(ac["bajo"], 40, 51) if guit else T.raiz_grave(ac["bajo"], max(lo, 36), max(lo, 36) + 11)) + (oct_ if guit else 0)
                    if ch == "q":
                        m = m - 5 if m - 5 >= max(lo, 40 if guit else 36) else m + 7
                    self.poner(ps["id"], t, max(dur, largo * 1.6) if not f["ahogo"] else dur, m, self.vel(92, x0, e, kv))
                    continue
                if ch == "m":
                    if guit or fam in ("tecla",):
                        for q, m in enumerate(vs[-4:]):
                            self.poner(ps["id"], t + q * 0.004, 0.035, m, self.vel(46, x0, e, kv), ahogo=0.02, apagada=True)
                    continue
                if guit and len(vs) > 1:
                    arriba = ch == "u" or (ch in "xo" and abs((b * 2) % 1.0) > 0.1)
                    orden = list(reversed(vs))[:4] if arriba else list(vs)
                    paso = (0.006 if arriba else 0.009) * (1.5 - 0.7 * e) * (0.4 if potencia else 1.0) * (1 + 0.3 * float(self.rng.normal(0, 1)))
                    paso = min(0.022, max(0.002, paso))
                    for q, m in enumerate(orden):
                        self.poner(ps["id"], t + q * paso, dur - q * paso, m, self.vel(base - (3 * q if not arriba else 2 * q), x0, e, kv), golpe=q == 0)
                    continue
                ex = {}
                if ps["papel"] == "colchon" or (fam in ("cuerda", "coro", "metal", "organo", "acordeon") and dur > 0.6):
                    ex["cres"] = (0.7, 1.0, 0.85) if ps["papel"] == "colchon" else (0.85, 1.0, 0.9)
                if fam == "metal" and ps["papel"] == "contra" and ch == "X" and dur > 0.15 and self.rng.random() < 0.28 and e > 0.8:
                    ex["caida"] = True
                    dur = max(dur, 0.34)
                for q, m in enumerate(vs):
                    m2 = self._en_rango(m, lo, hi)
                    d_t = float(self.rng.uniform(0, 0.006)) * self.p["humano"] * 2 if fam in ("piano", "tecla", "arpa") else float(self.rng.uniform(0, 0.004))
                    if fam == "arpa" and ps["papel"] == "acordes":
                        d_t = q * 0.03
                    self.poner(ps["id"], t + d_t, dur, m2, self.vel(base + (4 if q == len(vs) - 1 else 0), x0, e, kv), **ex)

    # ------------------------------------------------------------ melodía
    def _motivos(self, celdas_k: str, f) -> dict:
        pl, p = self.pl, self.p
        celdas = G.CELDAS.get(celdas_k) or G.CELDAS["pop"]
        if pl.unidad != 1.0:
            celdas = [" ".join(("-" if x.startswith("-") else "") + f"{float(x.lstrip('-')) * pl.unidad:.4f}" for x in c.split()) for c in celdas]
        lo, hi = f["rango"]
        centro = min(max(69, lo + 9), hi - 10)
        self._centro = centro
        # celda de 3 en compás de 4 (o al revés): se adapta sola porque el motivo se recorta al compás
        base = [b0 for b0, n, _ in pl.compases if n >= pl.pulsos - 1e-6][:8] or [0.0]

        def pcs(off):
            def fn(t):
                k = int(t // pl.pulsos)
                b0 = base[min(len(base) - 1, off + k)] if off + k < len(base) else base[(off + k) % len(base)]
                return acorde_en(pl, b0 + t % pl.pulsos)["pcs"]
            return fn
        fav = self.rng.permutation(len(celdas))
        out = {}
        esc = pl.esc if len(pl.esc) >= 5 else T.ESCALAS["menor"]
        pick = [celdas[fav[0]], celdas[fav[1 % len(fav)]]]
        out["A"] = T.componer_motivo(self.rng, pick, pl.pulsos, 2, p["tono"], esc, pcs(0), centro, p["saltos"])
        pick2 = [celdas[fav[2 % len(fav)]], celdas[fav[0]]]
        out["B"] = T.componer_motivo(self.rng, pick2, pl.pulsos, 2, p["tono"], esc, pcs(2), centro + 2, p["saltos"], bajar=True)
        return out

    def _notas_motivo(self, nombre: str, mots: dict, b0: float, largo: float, vuelta: int):
        """[(b, dur, midi, marcas)] del motivo en el pulso b0, adaptado a los acordes. `A'` varía el final."""
        pl = self.pl
        letra, primas = nombre.rstrip("'0123456789") or "A", nombre.count("'")
        esc = pl.esc
        out = []
        if letra in self.p["motivos"]:
            t = 0.0
            m = self.p["motivos"][letra]
            total = sum(d for d, _ in m)
            while t < largo - 1e-6:
                for d, n in m:
                    if t >= largo - 1e-6:
                        break
                    if n is not None:
                        if n[0] == "g":
                            midi = T.nota_grado(n[1], self.p["tono"], esc, self._centro, n[2]) + 12 * n[3]
                        else:
                            midi = n[1]
                        out.append([b0 + t, min(d, largo - t), midi, n[4], True])
                    t += d
                if total >= largo - 1e-6 or total <= 0:
                    break
                t = math.ceil(t / pl.pulsos - 1e-6) * pl.pulsos
        else:
            base = T.nota_grado(1, self.p["tono"], esc, self._centro)
            n_e = len(esc)
            src = mots.get(letra) or mots["A"]
            for (t, d, i) in src:
                if t >= largo - 1e-6:
                    continue
                out.append([b0 + t, min(d, largo - t), base + 12 * (i // n_e) + esc[i % n_e], "", False])
        # secuencia: si el acorde cambió respecto al original, las notas fuertes se acomodan al acorde
        for q, n in enumerate(out):
            pcs = acorde_en(pl, n[0])["pcs"]
            fuerte = abs(n[0] - round(n[0])) < 1e-3
            if (fuerte and n[1] >= 0.45 or n[1] >= 0.95) and not (n[4] and n[1] < 0.95):
                m0 = n[2]
                n[2] = T.ajustar_al_acorde(m0, pcs, pl.esc_pcs)
                if n[2] != m0 and q and out[q - 1][2] == n[2] and not n[4]:     # el ajuste no debe repetir la nota de antes
                    d = 1 if m0 >= n[2] else -1
                    for k in range(2, 6):
                        if (n[2] + d * k) % 12 in pcs:
                            n[2] += d * k
                            break
        for n in out:       # la tónica larga encima de un acorde con séptima mayor choca a semitono: se va a la séptima
            ac = acorde_en(pl, n[0])
            if n[1] >= 0.45 and not n[4] and n[2] % 12 == ac["raiz"] and (ac["raiz"] + 11) % 12 in ac["pcs"]:
                n[2] -= 1
        if primas and len(out) >= 4 and not out[0][4]:
            # variación: el final sube o baja hacia una nota del acorde y se alarga
            k = out[-1]
            obj = [m for m in range(k[2] - 5, k[2] + 6) if m % 12 in acorde_en(pl, k[0])["pcs"] and m != k[2]]
            if obj:
                k[2] = int(obj[int(self.rng.integers(len(obj)))])
            if vuelta % 2 and len(out) >= 6:
                q = len(out) // 2
                out[q][2] = out[q][2] + (2 if (out[q][2] + 2) % 12 in pl.esc_pcs else 1 if (out[q][2] + 1) % 12 in pl.esc_pcs else 0)
        return out

    def melodia(self, ps):
        pl, p = self.pl, self.p
        f = I.ficha(ps["instrumento"])
        lo, hi = f["rango"]
        mots = self._motivos(ps.get("patron") or "pop", f)
        oct_ = 12 * int(ps.get("oct", 0))
        forma = p["forma"] or ["A"]
        frases = []       # unidades de 2 compases desde cada reinicio
        i = 0
        while i < len(pl.compases):
            b0, n, k = pl.compases[i]
            largo = n
            if i + 1 < len(pl.compases) and pl.compases[i + 1][2] == k + 1:
                largo += pl.compases[i + 1][1]
                i += 1
            i += 1
            frases.append((b0, largo, k // 2))
        linea = []
        for q, (b0, largo, v) in enumerate(frases):
            s = seccion_en(pl, b0 + 1e-3)
            nom = s.get("motivo") or forma[q % len(forma)]
            linea += self._notas_motivo(nom, mots, b0, largo, q)
        # el motivo se oye temprano (memorable): en la intro suena A aunque sea con poca energía si nadie habla
        emin = ps.get("energia", (0.0, 1.0))[0]
        vivos = []
        for n in linea:
            b, d = n[0], n[1]
            t0, t1 = self.seg(b), self.seg(b + d)
            s = seccion_en(pl, b)
            if s.get("melodia") is False or not self.activa(ps, b) or t0 >= pl.fin - 0.05:
                continue
            if self.energia(b) < max(emin, 0.2) or self.callado(b) or self.en_voz(t0, t1, 0.12):
                continue
            vivos.append(n)
        # fuera los pedacitos sueltos (menos de 3 notas seguidas)
        grupos, act = [], []
        for n in vivos:
            if act and n[0] - (act[-1][0] + act[-1][1]) > 1.6:
                grupos.append(act)
                act = []
            act.append(n)
        if act:
            grupos.append(act)
        vivos = [n for g in grupos if len(g) >= 3 or sum(x[1] for x in g) >= 2.0 for n in g]
        dob = ps.get("doblar")
        fd = I.ficha(dob) if dob else None
        pid_d = ps["id"] + " doble"
        fam = f["familia"]
        ult = None
        for q, (b, d, m, marcas, _fijo) in enumerate(vivos):
            e = self.energia(b)
            mm = self._en_rango(m + oct_, lo, hi)
            sig_b = vivos[q + 1][0] if q + 1 < len(vivos) else b + d + 2
            liga = f["legato"] and abs(sig_b - (b + d)) < 0.02
            t = self.cuando(b, f["humano"], self._feel[ps["id"]])
            largo = self.seg(b + d) - self.seg(b)
            dur = largo * (1.0 if liga else 0.93 if fam in ("madera", "metal", "cuerda_solo", "lead", "acordeon") else 0.97)
            if fam in ("perc_afinada", "piano", "arpa") and largo > 0.3:
                dur = max(dur, largo * 1.1)
            frase = 0.94 + 0.1 * math.sin(math.pi * min(1.0, (b % (4 * pl.pulsos)) / (4 * pl.pulsos)))
            v = self.vel(100 if "!" in marcas or abs(b - round(b)) < 1e-3 else 92, b, e, frase * ps.get("vel", 1.0))
            ex = {}
            if dur > 0.32 and f["vibrato"]:
                ex["vib"] = f["vibrato"]
            if dur > 0.5 and fam in ("madera", "metal", "cuerda_solo", "cuerda", "acordeon", "lead", "coro"):
                ex["cres"] = (0.82, 1.0, 0.9)
            r = float(self.rng.random())
            if liga and ult and abs(ult - mm) <= 7 and r < 0.35 and fam in ("cuerda_solo", "electrica", "guitarra", "lead", "metal"):
                ex["desliza"] = float(ult - mm) if abs(ult - mm) <= 3 else math.copysign(2.0, ult - mm)
                ex["desliza_s"] = 0.05
            elif fam == "electrica" and dur > 0.4 and r < 0.45:
                ex["desliza"], ex["desliza_s"] = -2.0, 0.09
            elif fam in ("acordeon", "madera", "guitarra", "cuerda_solo") and r > 0.8 and dur > 0.2 and t > 0.1:
                gn = mm + (1 if (mm + 1) % 12 in pl.esc_pcs else 2)
                self.poner(ps["id"], t - 0.045, 0.045, gn, int(v * 0.7), ahogo=0.02)
            elif fam == "metal" and dur > 0.4 and q + 1 < len(vivos) and sig_b - (b + d) > 0.4 and r < 0.5 and e > 0.7:
                ex["caida"] = True
            if "<" in marcas:
                ex["desliza"], ex["desliza_s"] = -2.0, 0.1
            if ">" in marcas:
                ex["caida"] = True
            self.poner(ps["id"], t, dur, mm, v, melodia=True, **ex)
            if ps.get("arm"):
                for h in T.armonizar(mm, ps["arm"], pl.esc_pcs, acorde_en(pl, b)["pcs"]):
                    if h >= lo - 2:
                        self.poner(ps["id"], t + float(self.rng.uniform(0.001, 0.007)), dur, h, int(v * 0.84), **{k: x for k, x in ex.items() if k != "caida"})
            if fd and e >= 0.88:
                md = self._en_rango(mm, fd["rango"][0], fd["rango"][1])
                self.poner(pid_d, self.cuando(b, fd["humano"], 3), dur, md, int(v * 0.9), **({"vib": fd["vibrato"]} if fd["vibrato"] and dur > 0.32 else {}))
            ult = mm
        self.meta[ps["id"]] = {"motivo": [[round(x[0], 3), round(x[1], 3), int(x[2])] for x in linea[:24]]}
        if fd:
            self.meta[pid_d] = {"instrumento": dob, "papel": "melodia", "vol": ps.get("vol", 0.0) - 3.0}

    # ------------------------------------------------------------ silencios, golpes y final
    def preparar_silencios(self):
        pl = self.pl
        s = self.p["silencio_previo"]
        for p in pl.principales:
            b = pl.mapa.beat(p)
            ant = max([x for x in [0.0] + [pl.mapa.beat(g) for g in pl.golpes_t] if x < b - 0.05] or [0.0])
            q = min(s, (b - ant) * 0.3)
            if q >= 0.2:
                self.silencios.append((b - q, b, s >= 0.9))
        for x in pl.secs:
            if x.get("silencio_final"):
                self.silencios.append((x["b1"] - min(x["silencio_final"], (x["b1"] - x["b0"]) * 0.8), x["b1"], True))
        if pl.final_t is not None and self.p["remate"] and len(pl.compases) >= 2:
            r = [c for c in self.p["remate"] if not c.isspace()]
            if "X" in r:
                r = r[: r.index("X") + 1]
            k = (len(r) - 1) * 0.25
            fb = pl.mapa.beat(pl.final_t)
            ant = max([x for x in [0.0] + [pl.mapa.beat(g) for g in pl.golpes_t] if x < fb - 0.05] or [0.0])
            if pl.ternario:
                k = 0
            if 0 < k <= min(2.0, (fb - ant) * 0.5) and seccion_en(pl, fb - 0.5)["energia"] >= 0.55 and not self.en_voz(self.seg(fb - k), pl.final_t):
                self.silencios.append((fb - k, fb, True))
                self._remate = [(fb - (len(r) - 1 - i) * 0.25) for i, c in enumerate(r[:-1]) if c in "xX"]
                return
        self._remate = []

    def tutti(self, t: float, b: float, ac: dict, fuerza: float, largo: float, es_fin: bool = False):
        """Acorde de todos los que acompañan (lo que suena en la pieza), corto y al unísono. En el final: ni campanitas, ni coros, ni
        fanfarria sostenida (gusto del usuario)."""
        e = min(1.0, fuerza)
        usados = 0
        for ps in self.p["pistas"]:
            f = I.ficha(ps["instrumento"])
            lo, hi = f["rango"]
            if es_fin and (f["familia"] in ("coro", "perc_afinada") or "coro" in ps["instrumento"] or "voz" in ps["instrumento"]) and ps["instrumento"] not in ("marimba", "xilofono", "marimba chiapaneca"):
                continue
            if ps["papel"] == "bajo":
                m = T.raiz_grave(ac["bajo"], max(lo, 28), 43) + 12 * int(ps.get("oct", 0))
                self._g(ps["instrumento"], t, min(largo, 1.4), self._en_rango(m, lo, hi), 92 + 20 * e, ps)
            elif ps["papel"] in ("acordes", "colchon", "contra") and usados < 5:
                if f["familia"] in ("guitarra", "electrica"):
                    vs = [40 + (ac["raiz"] - 4) % 12 + k for k in (0, 7, 12)] if f["amp"] >= 1.8 else T.digitacion(ac, int(ps.get("tras", 0)))
                else:
                    vs = T.voicing(ac, min(max(64, lo + 8), hi - 8), 4)
                l2 = min(largo, 0.7) if es_fin and f["familia"] == "metal" else largo if ps["papel"] != "colchon" or es_fin else max(largo, 0.5)
                for q, m in enumerate(vs):
                    self._g(ps["instrumento"], t + (q * 0.004 if f["familia"] == "guitarra" else 0.0), l2, self._en_rango(m, lo, hi), 78 + 30 * e, ps)
                usados += 1
            elif ps["papel"] == "melodia" and fuerza >= 0.9 and f["familia"] in ("metal", "cuerda", "cuerda_solo", "acordeon", "lead", "madera", "perc_afinada", "guitarra"):
                m = self._en_rango(T.ajustar_al_acorde(72 + (ac["raiz"] - 0) % 12, ac["pcs"], self.pl.esc_pcs), lo, hi)
                self._g(ps["instrumento"], t, min(largo, 0.7) if es_fin else largo, m, 82 + 28 * e, ps)

    def _g(self, inst, t, dur, midi, vel, ps):
        self.gnotas.setdefault((inst, float(ps.get("vol", 0.0)), float(ps.get("pan", 0.0)), ps["papel"]), []).append(
            (t, max(0.05, dur), float(midi), int(max(10, min(127, vel))), {"exacta": True}))

    def golpes(self):
        pl, p = self.pl, self.p
        tipo = p["tipo_golpe"]
        fz = {g["t"]: g["fuerza"] for g in pl.golpes}
        for t in pl.golpes_t:
            es_fin = pl.final_t is not None and abs(t - pl.final_t) < 1e-6
            es_pri = any(abs(t - x) < 1e-6 for x in pl.principales)
            b = pl.mapa.beat(t)
            ac = pl.ac_final if es_fin else acorde_en(pl, b + 1e-3)
            f = fz.get(t, 1.0) * (1.1 if es_pri else 1.0 if es_fin else 0.9 if t < 0.05 else 0.8)
            if self.en_voz(t, t + 0.2, 0.0) and not es_pri and not es_fin:
                f *= 0.8
            largo = min(0.95, pl.dur - t - 0.05) if es_fin else (0.55 if es_pri else 0.3)
            if tipo in ("comedia", "chip", "flamenco", "funk", "salsa", "tango") and not es_pri:
                largo = min(largo, 0.28 if not es_fin else 0.7)
            self.tutti(t, b, ac, f, max(0.08, largo), es_fin)
            for pieza, v, cond in GOLPES.get(tipo, GOLPES["pop"]):
                if cond == "p" and not (es_pri or es_fin):
                    continue
                if cond == "P" and not es_pri:
                    continue
                if cond == "c" and (es_pri or es_fin):
                    continue
                self.gbat.append((t, pieza, int(min(127, v * min(1.1, 0.55 + 0.5 * f)))))
        for i, x in enumerate(self._remate):
            t = self.seg(x)
            self.tutti(t, x, acorde_en(pl, x), 0.8, 0.11)
            for pieza, v, cond in GOLPES.get(tipo, GOLPES["pop"])[:2]:
                if pieza not in ("boom", "platillo", "platillos_orq", "impacto"):
                    self.gbat.append((t, pieza, int(v * 0.85)))
        # subidas hacia los principales y platillo al revés antes de cortes con aire
        fam = SUBIDA.get(tipo, "acustica")
        prev = 0.0
        for t in pl.golpes_t:
            hueco = t - prev
            if any(abs(t - x) < 1e-6 for x in pl.principales) and hueco > 0.35:
                d = min(hueco - 0.05, 2 * pl.pulsos * 60 / pl.bpm, 3.2 if fam != "acustica" else 1.8, max(0.35, hueco * 0.6))
                self.risers.append([round(t - d, 4), round(t, 4)])
                self.subidas.append((t, d, fam))
            elif hueco >= 1.5 and t != pl.final_t and not self.en_voz(t - 0.4, t):
                self.subidas.append((t, min(0.5, hueco * 0.3), "reves"))
            prev = t

    def componer(self):
        self.preparar_silencios()
        self.rellenar()
        self.bateria()
        self.pistas()
        self.golpes()
        return self


GOLPES = {   # pieza, velocidad, condición ('' siempre, p principal o final, P solo principal, c solo cortes)
    "banda": [("tamborazo", 118, ""), ("platillo_banda", 112, ""), ("tarola_banda", 104, "")],
    "tropical": [("bombo", 112, ""), ("timbal", 108, ""), ("platillo", 104, ""), ("boom", 60, "p")],
    "salsa": [("bombo", 112, ""), ("timbal", 112, ""), ("platillo", 106, ""), ("cencerro", 80, "c"), ("boom", 56, "p")],
    "norteno": [("bombo", 116, ""), ("tarola", 110, ""), ("platillo", 106, ""), ("boom", 50, "p")],
    "mariachi": [("tambora", 88, ""), ("platillo", 70, "p"), ("boom", 56, "p")],
    "tumbado": [("cajon", 108, ""), ("boom", 70, ""), ("platillo", 60, "p")],
    "suave": [("boom", 46, "P"), ("platillo", 50, "p")],
    "urbano": [("bombo", 120, ""), ("boom", 104, ""), ("palmas", 92, ""), ("platillo", 92, "p")],
    "pop": [("bombo", 118, ""), ("palmas", 98, ""), ("platillo", 108, ""), ("boom", 80, "p")],
    "rock": [("bombo", 122, ""), ("tarola", 108, ""), ("platillo", 116, ""), ("platillo2", 100, "p"), ("boom", 76, "p")],
    "funk": [("bombo", 118, ""), ("tarola", 106, ""), ("platillo", 104, ""), ("boom", 50, "p")],
    "electro": [("bombo", 122, ""), ("boom", 112, ""), ("platillo", 106, ""), ("palmas", 84, "")],
    "suave_electro": [("bombo", 106, ""), ("boom", 84, ""), ("platillo", 72, "p"), ("aro", 80, "c")],
    "ochentas": [("bombo", 120, ""), ("tarola", 110, ""), ("platillo", 106, ""), ("tom3", 96, ""), ("boom", 84, "p")],
    "jazz": [("bombo", 100, ""), ("tarola", 90, ""), ("platillo", 100, ""), ("boom", 44, "p")],
    "flamenco": [("cajon", 116, ""), ("palma_flamenca", 112, ""), ("palma_sorda", 100, ""), ("boom", 56, "p")],
    "tango": [("bombo_orq", 84, ""), ("platillo", 50, "p")],
    "epico": [("taiko", 122, ""), ("bombo_orq", 118, ""), ("boom", 112, ""), ("platillos_orq", 104, "p"), ("platillo", 84, "c"), ("tarola", 84, "")],
    "terror": [("bombo_orq", 118, ""), ("boom", 116, ""), ("platillos_orq", 96, "p"), ("vibraslap", 70, "c")],
    "comedia": [("woodblock", 112, ""), ("bombo", 92, ""), ("platillo", 78, "p"), ("triangulo", 76, "c"), ("boom", 36, "p")],
    "orquesta": [("bombo_orq", 112, ""), ("platillos_orq", 104, "p"), ("tarola", 86, ""), ("triangulo", 70, "c"), ("boom", 60, "p")],
    "chip": [("bombo", 120, ""), ("tarola", 114, ""), ("platillo", 100, "p")],
    "pelea": [("bombo", 122, ""), ("taiko", 118, ""), ("tarola", 110, ""), ("platillo", 110, ""), ("boom", 108, "")],
}
SUBIDA = {"electro": "electro", "urbano": "electro", "pop": "electro_suave", "suave_electro": "electro_suave", "ochentas": "electro", "pelea": "electro", "rock": "reves_redoble",
          "chip": "chip", "epico": "orquesta", "terror": "orquesta", "orquesta": "orquesta", "comedia": "comedia", "suave": "suave", "tango": "suave", "jazz": "reves_redoble",
          "funk": "reves_redoble", "flamenco": "reves_redoble", "mariachi": "acustica", "banda": "reves_redoble", "norteno": "reves_redoble", "tropical": "reves_redoble", "salsa": "reves_redoble"}
