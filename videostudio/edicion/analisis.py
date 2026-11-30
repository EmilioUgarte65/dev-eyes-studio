# -*- coding: utf-8 -*-
"""Análisis de una lista de palabras con tiempo (funciones puras, sin modelo): orden y huecos limpios, frases,
silencios, muletillas y frases repetidas (mejor toma).

Una palabra es un dict `{"i", "p", "a", "b", "prob", "hablante"?}` (tiempos de FUENTE en s).

    from videostudio.edicion import analisis as an
    pal = an.ordenar(pal)                       # monótonas y sin solapes (a_k <= b_k <= a_{k+1})
    mul = an.muletillas(pal)                    # [i] de «eh», «este…», «o sea»...
    rep = an.repeticiones(pal, muletillas=mul)  # [{"i0","i1","mejor","grupo",...}] tomas repetidas
    fr = an.frases(pal)                         # [{"i0","i1","a","b","texto"}]
"""
from __future__ import annotations

from ._util import norm, r3, termina_frase

# muletillas que casi nunca aportan significado
FUERTES = {"eh", "ehh", "ehm", "em", "emm", "mm", "mmm", "mhm", "ah", "ahh", "um", "umm", "uh", "uhm", "eeh", "eee"}
# solo cuentan si van sueltas entre pausas
DEBILES = {"pues", "bueno", "digamos", "tipo", "entonces", "verdad", "no", "sabes", "vale", "okey", "ok", "mira",
           "osea", "like", "so", "well"}
# repetidas a propósito («no, no, no»): una repetición de una sola palabra de estas no es tartamudeo
ENFATICAS = {"no", "si", "muy", "mas", "ya", "bien", "nunca", "siempre", "todo", "nada", "claro", "mucho"}
PAUSA_SUELTA = 0.25


def ordenar(palabras: list, renumerar: bool = True) -> list:
    """Copia ordenada por inicio, duración mínima de 20 ms y sin solapes (el punto de contacto queda a la mitad).
    Así un corte en [b_k, a_{k+1}] nunca cae dentro de una palabra. `renumerar`: `i` consecutivo desde 0 (si no, se
    conserva el `i` de cada palabra)."""
    ws = sorted((dict(w) for w in palabras if str(w.get("p", "")).strip()), key=lambda w: (w["a"], w["b"]))
    for w in ws:
        w["a"], w["b"] = float(w["a"]), max(float(w["b"]), float(w["a"]) + 0.02)
    for k in range(len(ws) - 1):
        u, v = ws[k], ws[k + 1]
        if u["b"] > v["a"]:
            m = (u["b"] + v["a"]) / 2
            m = min(max(m, u["a"] + 0.02), max(v["b"] - 0.02, u["a"] + 0.02))
            u["b"] = m
            v["a"] = max(v["a"], m)
            if v["b"] < v["a"] + 0.02:
                v["b"] = v["a"] + 0.02
    for k, w in enumerate(ws):
        w["i"] = k if renumerar or "i" not in w else int(w["i"])
        w["a"], w["b"] = r3(w["a"]), r3(w["b"])
        if k and w["a"] < ws[k - 1]["b"]:
            w["a"] = ws[k - 1]["b"]
        if w["b"] <= w["a"]:
            w["b"] = r3(w["a"] + 0.02)
        w["p"] = str(w["p"]).strip()
    return ws


def _hueco_antes(pal: list, k: int) -> float:
    return pal[k]["a"] - pal[k - 1]["b"] if k > 0 else 9.9


def _hueco_despues(pal: list, k: int) -> float:
    return pal[k + 1]["a"] - pal[k]["b"] if k + 1 < len(pal) else 9.9


def muletillas(palabras: list) -> list:
    """Índices de muletillas: las fuertes siempre; «este» de relleno (alargado, con «…», seguido de pausa o de otro
    «este/esta»); «o sea»; las débiles solo sueltas entre pausas."""
    out = []
    n = len(palabras)
    for k, w in enumerate(palabras):
        p = str(w.get("p", ""))
        t = norm(p)
        if not t:
            continue
        sig = norm(palabras[k + 1]["p"]) if k + 1 < n else ""
        if t in FUERTES:
            out.append(k)
        elif t == "este":
            alargado = (w["b"] - w["a"]) >= 0.45
            if alargado or "…" in p or "..." in p or _hueco_despues(palabras, k) >= PAUSA_SUELTA or \
                    sig in ("este", "esta", "estos", "estas"):
                out.append(k)
        elif t == "o" and sig == "sea":
            out += [k, k + 1]
        elif t in DEBILES and _hueco_antes(palabras, k) >= PAUSA_SUELTA and _hueco_despues(palabras, k) >= PAUSA_SUELTA:
            out.append(k)
    return sorted(set(out))


def silencios(palabras: list, dur: float | None = None, tramos: list | None = None, minimo: float = 0.25) -> list:
    """Silencios [[a, b]] >= `minimo` s: entre tramos de voz (energía) si se dan, si no, entre palabras."""
    out = []
    if tramos:
        ult = 0.0
        for a, b in tramos:
            if a - ult >= minimo:
                out.append([r3(ult), r3(a)])
            ult = max(ult, b)
    else:
        ult = 0.0
        for w in palabras:
            if w["a"] - ult >= minimo:
                out.append([r3(ult), r3(w["a"])])
            ult = max(ult, w["b"])
    if dur and dur - ult >= minimo:
        out.append([r3(ult), r3(dur)])
    return out


def frases(palabras: list, max_palabras: int = 28, pausa: float = 0.6) -> list:
    """Frases: cortan en punto/interrogación, en una pausa >= `pausa` s, en cambio de hablante o a las
    `max_palabras` (en la última coma si hay)."""
    out, cur = [], []

    def cerrar():
        if cur:
            out.append({"i0": cur[0]["i"], "i1": cur[-1]["i"], "a": cur[0]["a"], "b": cur[-1]["b"],
                        "texto": " ".join(w["p"] for w in cur)})

    for k, w in enumerate(palabras):
        if cur:
            nuevo_h = w.get("hablante") and cur[-1].get("hablante") and w.get("hablante") != cur[-1].get("hablante")
            if termina_frase(cur[-1]["p"]) or w["a"] - cur[-1]["b"] >= pausa or nuevo_h:
                cerrar()
                cur = []
            elif len(cur) >= max_palabras:
                comas = [j for j, x in enumerate(cur[:-1]) if x["p"].endswith((",", ";", ":"))]
                if comas and comas[-1] >= 4:
                    j = comas[-1] + 1
                    resto = cur[j:]
                    cur = cur[:j]
                    cerrar()
                    cur = resto
                else:
                    cerrar()
                    cur = []
        cur.append(w)
    cerrar()
    return out


def _media(xs: list) -> float:
    return sum(xs) / len(xs) if xs else 0.0


def repeticiones(palabras: list, *, muletillas: list | None = None, db=None, paso: float = 0.01,
                 ventana: float = 8.0) -> list:
    """Frases repetidas (tomas): el orador empieza, se traba o abandona, y vuelve a decirlo.

    Patrones (sin contar muletillas): repetición exacta «a pintar | a pintar la pared» (>= 2 palabras con pausa o
    titubeo entre las dos; 1 palabra solo si no es enfática: «a | a pintar»), y abandono «para pintar la pared ro- |
    para pintar la pared roja hoy» (>= 2 palabras comunes, cola abandonada de 1-3 palabras, pausa
    >= 0.2 s antes de volver a empezar). Las repeticiones retóricas («es un bote de pintura…, porque eso es un
    bote de pintura…») no cuentan: no hay pausa ni titubeo antes de la segunda.

    Devuelve dos entradas por grupo: `{"grupo", "toma": 1|2, "i0", "i1", "mejor", "prob", "db"?}` (+ `"comun_i1"` en
    la toma 1). Mejor = mayor `prob` media; si difieren < 0.03, la de más energía; si no, la segunda."""
    mul = set(muletillas or [])
    idx = [w["i"] for w in palabras if w["i"] not in mul and norm(w["p"])]
    pos = {w["i"]: k for k, w in enumerate(palabras)}
    tok = [norm(palabras[pos[i]]["p"]) for i in idx]
    W = lambda q: palabras[pos[idx[q]]]          # noqa: E731  (palabra del token q)
    out, g, q = [], 0, 0
    nq = len(idx)

    def energia(i0, i1):
        if db is None:
            return None
        import numpy as np
        a, b = palabras[pos[i0]]["a"], palabras[pos[i1]]["b"]
        s = np.asarray(db[int(a / paso):max(int(a / paso) + 1, int(b / paso))], dtype=np.float64)
        return float(np.mean(s)) if s.size else None

    while q < nq:
        hallado = None
        for L in range(min(8, (nq - q) // 2), 0, -1):          # 1) repetición exacta contigua, la más larga
            a_, b_ = tok[q:q + L], tok[q + L:q + 2 * L]
            if a_ != b_:
                continue
            hueco = W(q + L)["a"] - W(q + L - 1)["b"]
            titubeo = hueco >= 0.12 or W(q + L - 1).get("prob", 1.0) < 0.6
            if L == 1 and (a_[0] in ENFATICAS or hueco < 0.10):
                continue
            if L >= 2 and not titubeo:
                continue
            if W(q + L)["a"] - W(q)["a"] > ventana:
                continue
            hallado = (L, q + L, L)                           # (comunes, inicio de la toma 2, largo de toma 1)
            break
        if hallado is None:                                    # 2) abandono con cola de 1-3 palabras
            for cola in (1, 2, 3):
                for L in range(min(8, nq - q - cola), 1, -1):
                    j = q + L + cola
                    if j + L > nq or tok[q:q + L] != tok[j:j + L]:
                        continue
                    if W(j)["a"] - W(q)["a"] > ventana or W(j)["a"] - W(j - 1)["b"] < 0.20:
                        continue
                    ult = W(j - 1)
                    sig = tok[j + L:j + L + 3]
                    abandonada = (ult.get("prob", 1.0) < 0.7 or (ult["b"] - ult["a"]) < 0.15 or cola == 1 or
                                  any(len(tok[j - 1]) >= 2 and s.startswith(tok[j - 1]) and s != tok[j - 1]
                                      for s in sig))
                    if not abandonada or tok[q + L:j] == tok[j + L:j + L + cola]:
                        continue
                    hallado = (L, j, L + cola)
                    break
                if hallado:
                    break
        if hallado is None:
            q += 1
            continue
        L, j, l1 = hallado
        t1 = (idx[q], idx[q + l1 - 1], idx[q + L - 1])
        t2 = (idx[j], idx[j + L - 1])
        p1 = _media([W(x).get("prob", 1.0) for x in range(q, q + L)])
        p2 = _media([W(x).get("prob", 1.0) for x in range(j, j + L)])
        e1, e2 = energia(t1[0], t1[2]), energia(t2[0], t2[1])
        if abs(p1 - p2) >= 0.03:
            mejor1 = p1 > p2
        elif e1 is not None and e2 is not None and abs(e1 - e2) >= 1.0:
            mejor1 = e1 > e2
        else:
            mejor1 = False
        r1 = {"grupo": g, "toma": 1, "i0": t1[0], "i1": t1[1], "comun_i1": t1[2], "mejor": mejor1, "prob": round(p1, 3)}
        r2 = {"grupo": g, "toma": 2, "i0": t2[0], "i1": t2[1], "mejor": not mejor1, "prob": round(p2, 3)}
        if e1 is not None:
            r1["db"], r2["db"] = round(e1, 1), round(e2, 1)
        out += [r1, r2]
        g += 1
        q = j                                                  # la toma 2 puede ser la toma 1 de otra repetición
    return out


def quitar_por_repeticiones(repeticiones: list) -> set:
    """Índices a quitar para quedarse con la mejor toma de cada grupo: si gana la 2.ª, se quita toda la 1.ª
    (con su cola); si gana la 1.ª, se quita su cola y las palabras comunes de la 2.ª (sigue lo que dijo después)."""
    fuera = set()
    grupos: dict = {}
    for r in repeticiones or []:
        grupos.setdefault(r.get("grupo"), {})[r.get("toma")] = r
    for g in grupos.values():
        t1, t2 = g.get(1), g.get(2)
        if not t1 or not t2:
            continue
        if t2.get("mejor"):
            fuera.update(range(int(t1["i0"]), int(t1["i1"]) + 1))
        else:
            fuera.update(range(int(t1.get("comun_i1", t1["i1"])) + 1, int(t2["i1"]) + 1))
    return fuera
