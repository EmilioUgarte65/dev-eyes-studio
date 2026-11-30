"""Lip-sync en español: texto, palabras con tiempo (whisper), audio o blips de globos → [[t, visema], …].

Visemas (cada uno se mantiene hasta el siguiente; el último hasta que llega "X"):
    X    cerrada / reposo          A    a (abierta)          E    e, i (abierta ancha, dientes)
    O    o (redonda)               U    u (redonda chica)    MBP  m, b, v, p (labios juntos; en español la v es bilabial)
    FV   f (labio inferior bajo los dientes)                  C    resto de consonantes (semiabierta, dientes)
    S    sonrisa (no sale del habla: la usan las expresiones)

Reglas por letra con dígrafos (ch, ll, rr, qu, gu+e/i, h muda). Con tiempos de palabras (whisper) cada palabra se
reparte entre sus fonemas por peso (vocal 1, consonante 0.7, bilabial 0.8) y la energía del audio cierra la boca en
los silencios. Los blips usan el MISMO conteo que `sonidos.py` (tiempos_letras + suena) para que la boca y el sonido
coincidan al milisegundo.
"""
from __future__ import annotations

import unicodedata

VISEMAS = ("X", "A", "E", "O", "U", "MBP", "FV", "C", "S")
NOMBRES = {"X": "cerrada", "A": "A", "E": "E/I", "O": "O", "U": "U", "MBP": "M/B/P", "FV": "F/V", "C": "consonante",
           "S": "sonrisa"}
# forma de cada visema (la misma tabla está en app/static/anim/caras/visemas.js; la prueba compara ambas)
FORMAS = {
    "X":   {"abre": 0.0,  "ancho": 0.0,   "redondo": 0.0, "dientes": 0.0, "presion": 0.0, "labio_inf": 0.0, "curva": 0.0},
    "A":   {"abre": 1.0,  "ancho": 0.1,   "redondo": 0.0, "dientes": 0.3, "presion": 0.0, "labio_inf": 0.0, "curva": 0.0},
    "E":   {"abre": 0.5,  "ancho": 0.5,   "redondo": 0.0, "dientes": 1.0, "presion": 0.0, "labio_inf": 0.0, "curva": 0.1},
    "O":   {"abre": 0.75, "ancho": -0.35, "redondo": 1.0, "dientes": 0.0, "presion": 0.0, "labio_inf": 0.0, "curva": 0.0},
    "U":   {"abre": 0.35, "ancho": -0.6,  "redondo": 1.0, "dientes": 0.0, "presion": 0.0, "labio_inf": 0.0, "curva": 0.0},
    "MBP": {"abre": 0.0,  "ancho": -0.05, "redondo": 0.0, "dientes": 0.0, "presion": 1.0, "labio_inf": 0.0, "curva": 0.0},
    "FV":  {"abre": 0.15, "ancho": 0.15,  "redondo": 0.0, "dientes": 1.0, "presion": 0.0, "labio_inf": 1.0, "curva": 0.0},
    "C":   {"abre": 0.3,  "ancho": 0.2,   "redondo": 0.0, "dientes": 1.0, "presion": 0.0, "labio_inf": 0.0, "curva": 0.0},
    "S":   {"abre": 0.1,  "ancho": 0.7,   "redondo": 0.0, "dientes": 0.6, "presion": 0.0, "labio_inf": 0.0, "curva": 1.0},
}
PESO = {"A": 1.0, "E": 1.0, "O": 1.0, "U": 1.0, "C": 0.7, "MBP": 0.8, "FV": 0.8}
VOCAL = {"a": "A", "e": "E", "i": "E", "o": "O", "u": "U"}
MIN_DUR = 0.045     # s: fonemas más cortos se funden con el vecino (salvo cierres bilabiales)
HUECO_CIERRE = 0.09  # s: entre palabras con más hueco que esto la boca se cierra


def _sin_acentos(s: str) -> str:
    s = unicodedata.normalize("NFD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return s.replace("ñ", "n")  # (NFD ya separó la tilde de la ñ)


def fonemas_palabra(palabra: str) -> list[str]:
    """Visemas de una palabra por reglas del español (sin tiempos). Signos y dígitos se ignoran."""
    w = "".join(c for c in _sin_acentos(palabra) if c.isalpha())
    out: list[str] = []
    i, n = 0, len(w)
    while i < n:
        c, sig = w[i], (w[i + 1] if i + 1 < n else "")
        if c == "h":                          # muda (la "ch" se trata abajo)
            i += 1
            continue
        if c == "c" and sig == "h":
            out.append("C"); i += 2; continue
        if c == "l" and sig == "l":
            out.append("C"); i += 2; continue
        if c == "r" and sig == "r":
            out.append("C"); i += 2; continue
        if c in "qg" and sig == "u" and i + 2 < n and w[i + 2] in "ei":
            out.append("C"); i += 2; continue  # qu/gu + e/i: la u no suena
        if c == "y" and (i + 1 == n or sig not in "aeiou"):
            out.append("E"); i += 1; continue  # "y" final o conjunción suena i
        if c in VOCAL:
            out.append(VOCAL[c])
        elif c in "mbpv":
            out.append("MBP")
        elif c == "f":
            out.append("FV")
        elif c == "x":
            out += ["C", "C"]
        else:
            out.append("C")
        i += 1
    return out


def _fundir(seg: list[list]) -> list[list]:
    """seg = [[t0, t1, v]] contiguos → funde los muy cortos, quita repetidos."""
    if not seg:
        return []
    out = [list(seg[0])]
    for a, b, v in seg[1:]:
        p = out[-1]
        if v == p[2]:
            p[1] = b
            continue
        out.append([a, b, v])
    k = 0
    while k < len(out):
        a, b, v = out[k]
        if b - a < MIN_DUR and v not in ("MBP", "X") and len(out) > 1:
            j = k - 1 if k > 0 else k + 1     # se funde con el anterior (o el siguiente si es el primero)
            if j < k:
                out[j][1] = b
            else:
                out[j][0] = a
            out.pop(k)
            k = max(0, k - 1)
            continue
        k += 1
    # repetidos que quedaron juntos tras fundir
    lim = [out[0]]
    for s in out[1:]:
        if s[2] == lim[-1][2]:
            lim[-1][1] = s[1]
        else:
            lim.append(s)
    return lim


def _reparto(fon: list[str], t0: float, t1: float) -> list[list]:
    if not fon or t1 <= t0:
        return []
    pesos = [PESO.get(f, 0.8) for f in fon]
    tot = sum(pesos)
    seg, t = [], t0
    for f, w in zip(fon, pesos):
        d = (t1 - t0) * w / tot
        seg.append([t, t + d, f])
        t += d
    return seg


def _salida(seg: list[list], fin_cerrado: bool = True) -> list[list]:
    """Segmentos [[t0, t1, v]] (con huecos) → [[t, v]] con "X" en los huecos."""
    out: list[list] = []
    prev_fin = None
    for a, b, v in seg:
        if prev_fin is not None and a - prev_fin > 1e-6:
            out.append([round(prev_fin, 3), "X"])
        if not out or out[-1][1] != v:
            out.append([round(a, 3), v])
        prev_fin = b
    if fin_cerrado and prev_fin is not None:
        out.append([round(prev_fin, 3), "X"])
    # mismos t (por redondeo): gana el último
    lim: list[list] = []
    for t, v in out:
        if lim and abs(lim[-1][0] - t) < 1e-9:
            lim[-1][1] = v
        elif not lim or lim[-1][1] != v:
            lim.append([t, v])
    return lim


def visemas_palabras(palabras: list, hueco: float = HUECO_CIERRE) -> list[list]:
    """Palabras con tiempo [[t0, t1, palabra], …] (formato de voz/subtitulos.transcribir) → [[t, visema]]."""
    segs: list[list] = []
    pal = sorted(([float(a), float(b), str(w)] for a, b, w in palabras), key=lambda x: x[0])
    for k, (a, b, w) in enumerate(pal):
        s = _fundir(_reparto(fonemas_palabra(w), a, b))
        if not s:
            continue
        # palabras pegadas: se extiende la última hasta la siguiente para no cerrar la boca entre ellas
        if k + 1 < len(pal) and 0 < pal[k + 1][0] - b <= hueco:
            s[-1][1] = pal[k + 1][0]
        segs += s
    return _salida(segs)


def visemas_texto(texto: str, inicio: float = 0.0, dur: float | None = None, cps: float = 14.0) -> list[list]:
    """Texto sin tiempos: se reparte a `cps` letras por segundo (o en `dur` segundos), con pausas en la puntuación."""
    from ..sonidos import tiempos_letras   # misma regla de pausas que el typewriter
    ts = tiempos_letras(texto, cps, 0.0)
    if not ts:
        return []
    fin = ts[-1] + 1.0 / cps
    k = (dur / fin) if dur else 1.0
    pal, cur, t0 = [], "", None
    chars = list(texto)
    for i, c in enumerate(chars):
        if c.isalnum():
            if not cur:
                t0 = ts[i]
            cur += c
        elif cur:
            pal.append([inicio + t0 * k, inicio + ts[i] * k, cur]); cur = ""
    if cur:
        pal.append([inicio + t0 * k, inicio + fin * k, cur])
    return visemas_palabras(pal)


def visemas_blips(texto: str, cps: float = 16.0, inicio: float = 0.0, emocion: str | None = None,
                  dur_blip: float | None = None) -> list[list]:
    """Boca sincronizada con los BLIPS de un globo: un cambio por letra que suena, en el mismo t que el blip.

    Usa `sonidos.tiempos_letras` y `sonidos.suena` (el mismo conteo de letras que los blips). `cps` es el del globo
    (ya con la velocidad de la emoción). Las consonantes no bilabiales toman la vocal siguiente de la palabra
    (anticipación) y entre palabras la boca se cierra un instante si hay pausa."""
    from ..sonidos import suena, tiempos_letras
    chars = list(texto)
    ts = tiempos_letras(texto, cps, inicio)
    paso = 1.0 / max(1e-3, float(cps))
    dur_blip = dur_blip or paso * 0.9
    segs: list[list] = []
    for i, c in enumerate(chars):
        if not suena(c):
            continue
        b = _sin_acentos(c)
        if b in VOCAL:
            v = VOCAL[b]
        elif b in "mbpv":
            v = "MBP"
        elif b == "f":
            v = "FV"
        else:   # anticipa la vocal siguiente dentro de la palabra
            v = "C"
            for c2 in chars[i + 1:]:
                b2 = _sin_acentos(c2)
                if not c2.isalnum():
                    break
                if b2 in VOCAL:
                    v = VOCAL[b2] if b2 in "ou" else "C"
                    break
        a = ts[i]
        segs.append([a, a + dur_blip, v])
    # huecos cortos (dentro de la palabra) se rellenan; los largos (pausas) cierran
    for k in range(len(segs) - 1):
        if segs[k + 1][0] - segs[k][1] < paso * 1.2:
            segs[k][1] = segs[k + 1][0]
    return _salida(segs)   # (sin fundir: un cambio por blip; la misma regla en visemas.js)


# ------------------------------------------------------------------ audio
def _energia(x, sr: int, hop: float = 0.01):
    import numpy as np
    n = max(1, int(sr * hop))
    m = len(x) // n
    if m == 0:
        return np.zeros(0), np.zeros(0)
    fr = x[: m * n].reshape(m, n).astype(np.float64)
    rms = np.sqrt((fr ** 2).mean(axis=1) + 1e-12)
    db = 20 * np.log10(rms + 1e-9)
    # centroide espectral grueso (para el modo solo-energía): cruces por cero como sustituto barato
    zc = (np.abs(np.diff(np.sign(fr), axis=1)) > 0).mean(axis=1)
    k = 5
    ker = np.ones(k) / k
    return np.convolve(db, ker, mode="same"), np.convolve(zc, ker, mode="same")


def _umbral(db) -> float:
    import numpy as np
    if len(db) == 0:
        return -60.0
    p10, p95 = np.percentile(db, 10), np.percentile(db, 95)
    return float(p10 + 0.3 * (p95 - p10))


def tramos_voz(x, sr: int, hop: float = 0.01, min_sil: float = 0.08) -> list[list]:
    """Tramos [[t0, t1]] con voz según la energía (silencios de más de `min_sil` cierran la boca)."""
    db, _ = _energia(x, sr, hop)
    u = _umbral(db)
    on = db > u
    out, i, n = [], 0, len(on)
    while i < n:
        if on[i]:
            j = i
            while j < n and on[j]:
                j += 1
            out.append([i * hop, j * hop])
            i = j
        else:
            i += 1
    fus: list[list] = []
    for a, b in out:
        if fus and a - fus[-1][1] < min_sil:
            fus[-1][1] = b
        else:
            fus.append([a, b])
    return [[round(a, 3), round(b, 3)] for a, b in fus if b - a >= 0.05]


def _cerrar_silencios(vis: list[list], voz: list[list], tol: float = 0.03) -> list[list]:
    """Fuerza "X" donde la energía dice que no hay voz (respiraciones, pausas que whisper no marcó)."""
    if not voz or not vis:
        return vis
    seg = [[t, vis[k + 1][0] if k + 1 < len(vis) else t, v] for k, (t, v) in enumerate(vis)]
    out: list[list] = []
    for a, b, v in seg:
        if v == "X" or b <= a:
            out.append([a, "X"])
            continue
        partes = [[max(a, va - tol), min(b, vb + tol)] for va, vb in voz if vb + tol > a and va - tol < b]
        if not partes:
            out.append([a, "X"])
            continue
        if partes[0][0] > a:
            out.append([a, "X"])
        for pa, pb in partes:
            out.append([pa, v])
            if pb < b:
                out.append([pb, "X"])
    lim: list[list] = []
    for t, v in sorted(out, key=lambda x: x[0]):
        t = round(t, 3)
        if lim and abs(lim[-1][0] - t) < 1e-9:
            lim[-1][1] = v
        elif not lim or lim[-1][1] != v:
            lim.append([t, v])
    return lim


def visemas_audio(ruta: str, texto: str | None = None, palabras: list | None = None, whisper: bool = True,
                  modelo: str = "small", idioma: str = "es", inicio: float = 0.0) -> dict:
    """Audio de voz (wav/mp3/video) → {"visemas": [[t, v]], "palabras": [...], "voz": tramos, "metodo"}.

    - `palabras` [[t0, t1, palabra]] (de voz/subtitulos.transcribir): alineación por palabra + energía.
    - sin palabras y `whisper`: transcribe con faster-whisper (tiempos por palabra) y alinea.
    - con `texto` y sin whisper: reparte el texto en los tramos con voz (por letras).
    - sin nada: solo energía (abre más cuanto más fuerte; cruces por cero altos → E, bajos → O).
    `inicio` se suma a todos los tiempos (p. ej. el t del clip en la escena)."""
    import numpy as np
    from ...voz.util import decodificar
    sr = 16000
    x = decodificar(ruta, sr=sr)
    voz = tramos_voz(x, sr)
    metodo = "energia"
    if palabras is None and whisper and not texto:
        try:
            from ...voz.subtitulos import transcribir
            palabras = transcribir(ruta, modelo=modelo, idioma=idioma).get("palabras") or None
        except Exception:   # sin whisper: se sigue con energía
            palabras = None
    if palabras:
        palabras = [[round(float(a), 3), round(float(b), 3), str(w)] for a, b, w in palabras]
        vis = _cerrar_silencios(visemas_palabras(palabras), voz)
        metodo = "palabras"
    elif texto:
        letras = [w for w in texto.split() if any(c.isalnum() for c in w)]
        total = sum(b - a for a, b in voz) or 1.0
        nlet = sum(len(w) for w in letras) or 1
        pal, ti, k = [], 0, 0
        # cada tramo de voz recibe palabras en proporción a su duración
        for a, b in voz:
            cupo = (b - a) / total * nlet
            ws, cnt = [], 0
            while k < len(letras) and (cnt < cupo - 0.5 * len(letras[k]) or not ws):
                ws.append(letras[k]); cnt += len(letras[k]); k += 1
                if (b - a) < 0.25:
                    break
            if not ws:
                continue
            tt = a
            for w in ws:
                d = (b - a) * len(w) / max(1, cnt)
                pal.append([tt, tt + d, w]); tt += d
        if k < len(letras) and pal:
            pal[-1][2] += " " + " ".join(letras[k:])
        vis = _cerrar_silencios(visemas_palabras(pal), voz)
        metodo = "texto+energia"
    else:
        db, zc = _energia(x, sr)
        u = _umbral(db)
        top = float(np.percentile(db, 98)) if len(db) else u + 20
        segs = []
        for i in range(len(db)):
            if db[i] <= u:
                v = "X"
            else:
                a = (db[i] - u) / max(1e-6, top - u)
                v = "C" if a < 0.3 else ("E" if zc[i] > 0.18 else ("O" if a > 0.75 and zc[i] < 0.08 else "A"))
            segs.append([i * 0.01, (i + 1) * 0.01, v])
        vis = _salida([s for s in _fundir(segs) if s[2] != "X"])
    if inicio:
        vis = [[round(t + inicio, 3), v] for t, v in vis]
    return {"visemas": vis, "palabras": palabras or [], "voz": voz, "metodo": metodo}


def visemas(audio: str | None = None, texto: str | None = None, palabras: list | None = None,
            inicio: float = 0.0, dur: float | None = None, cps: float | None = None, blips: bool = False,
            **kw) -> list[list]:
    """API única: visemas(audio | texto+tiempos) → [[t, visema]].

    - `audio`: ruta de voz (ver visemas_audio; con `texto`/`palabras` se alinea mejor).
    - `palabras`: [[t0, t1, palabra]] (whisper).
    - `texto` + `blips=True` + `cps`: boca de un globo con blips (mismo t que cada blip).
    - `texto` solo: se reparte a `cps` (14) o en `dur` segundos desde `inicio`."""
    if audio:
        return visemas_audio(audio, texto=texto, palabras=palabras, inicio=inicio, **kw)["visemas"]
    if palabras:
        v = visemas_palabras(palabras)
        return [[round(t + inicio, 3), x] for t, x in v] if inicio else v
    if texto is None:
        return []
    if blips:
        return visemas_blips(texto, cps or 16.0, inicio)
    return visemas_texto(texto, inicio, dur, cps or 14.0)


def visema_en(lista: list, t: float) -> str:
    """Visema activo en t (el último con t_i <= t; "X" antes del primero)."""
    v = "X"
    for ti, x in lista:
        if ti <= t + 1e-9:
            v = x
        else:
            break
    return v


def mezclar_listas(*listas: list) -> list[list]:
    """Une listas de visemas de tramos distintos (diálogos sucesivos) en una sola, ordenada."""
    todo = sorted((p for l in listas for p in l), key=lambda p: p[0])
    out: list[list] = []
    for t, v in todo:
        if out and abs(out[-1][0] - t) < 1e-9:
            out[-1][1] = v
        elif not out or out[-1][1] != v:
            out.append([t, v])
    return out


def resumen(lista: list) -> str:
    """Texto corto para depurar: 'X@0.00 A@0.12 …'."""
    return " ".join(f"{v}@{t:.2f}" for t, v in lista)


__all__ = ["VISEMAS", "FORMAS", "fonemas_palabra", "visemas", "visemas_palabras", "visemas_texto", "visemas_blips",
           "visemas_audio", "visema_en", "tramos_voz", "mezclar_listas", "resumen"]
