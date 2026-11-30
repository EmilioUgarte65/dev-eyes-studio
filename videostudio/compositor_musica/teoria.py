# -*- coding: utf-8 -*-
"""Teoría: cifrado, escalas, voicings (teclado con conducción de voces y digitación real de guitarra), motivos y melodías.

La melodía nunca se copia de ningún lado: se compone con las celdas rítmicas del género, se generan varias candidatas y se elige la
mejor por reglas (contorno con un solo clímax, grados conjuntos, notas del acorde en los tiempos fuertes, ritmo que se repite y varía).
"""
from __future__ import annotations

import re

import numpy as np

NOTAS = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11, "do": 0, "re": 2, "mi": 4, "fa": 5, "sol": 7, "la": 9, "si": 11}
CALIDADES = {
    "": (0, 4, 7), "maj": (0, 4, 7), "m": (0, 3, 7), "min": (0, 3, 7), "-": (0, 3, 7), "7": (0, 4, 7, 10), "maj7": (0, 4, 7, 11), "m7": (0, 3, 7, 10),
    "min7": (0, 3, 7, 10), "-7": (0, 3, 7, 10), "mmaj7": (0, 3, 7, 11), "6": (0, 4, 7, 9), "m6": (0, 3, 7, 9), "69": (0, 4, 7, 9, 14), "6/9": (0, 4, 7, 9, 14),
    "9": (0, 4, 7, 10, 14), "m9": (0, 3, 7, 10, 14), "maj9": (0, 4, 7, 11, 14), "add9": (0, 4, 7, 14), "madd9": (0, 3, 7, 14), "11": (0, 4, 7, 10, 14, 17),
    "m11": (0, 3, 7, 10, 14, 17), "13": (0, 4, 10, 14, 21), "7b9": (0, 4, 7, 10, 13), "7#9": (0, 4, 7, 10, 15), "7b5": (0, 4, 6, 10), "7#5": (0, 4, 8, 10),
    "7b13": (0, 4, 10, 20), "7alt": (0, 4, 10, 13, 20), "maj7#11": (0, 4, 7, 11, 18), "dim": (0, 3, 6), "o": (0, 3, 6), "dim7": (0, 3, 6, 9), "o7": (0, 3, 6, 9),
    "m7b5": (0, 3, 6, 10), "aug": (0, 4, 8), "+": (0, 4, 8), "sus2": (0, 2, 7), "sus4": (0, 5, 7), "sus": (0, 5, 7), "7sus4": (0, 5, 7, 10), "9sus4": (0, 5, 10, 14),
    "5": (0, 7), "m(maj7)": (0, 3, 7, 11), "maj6": (0, 4, 7, 9), "sus2sus4": (0, 2, 5, 7), "mb6": (0, 3, 7, 8),
}
ESCALAS = {
    "mayor": (0, 2, 4, 5, 7, 9, 11), "menor": (0, 2, 3, 5, 7, 8, 10), "menor_armonica": (0, 2, 3, 5, 7, 8, 11), "menor_melodica": (0, 2, 3, 5, 7, 9, 11),
    "dorica": (0, 2, 3, 5, 7, 9, 10), "frigia": (0, 1, 3, 5, 7, 8, 10), "frigia_mayor": (0, 1, 4, 5, 7, 8, 10), "lidia": (0, 2, 4, 6, 7, 9, 11),
    "mixolidia": (0, 2, 4, 5, 7, 9, 10), "locria": (0, 1, 3, 5, 6, 8, 10), "pentatonica": (0, 2, 4, 7, 9), "pentatonica_menor": (0, 3, 5, 7, 10),
    "blues": (0, 3, 5, 6, 7, 10), "blues_mayor": (0, 2, 3, 4, 7, 9), "disminuida": (0, 2, 3, 5, 6, 8, 9, 11), "tonos": (0, 2, 4, 6, 8, 10),
}
ALIAS_ESCALA = {"major": "mayor", "minor": "menor", "ionian": "mayor", "jonica": "mayor", "eolica": "menor", "aeolian": "menor", "dorian": "dorica",
                "phrygian": "frigia", "lydian": "lidia", "mixolydian": "mixolidia", "armonica": "menor_armonica", "harmonic minor": "menor_armonica",
                "menor armonica": "menor_armonica", "menor melodica": "menor_melodica", "pentatonica menor": "pentatonica_menor",
                "pentatonica mayor": "pentatonica", "andaluza": "frigia_mayor", "flamenca": "frigia_mayor", "frigia mayor": "frigia_mayor",
                "frigio": "frigia", "dorico": "dorica", "lidio": "lidia", "mixolidio": "mixolidia"}


def escala(nombre, defecto="mayor") -> str:
    n = str(nombre or "").strip().lower().replace("ó", "o").replace("é", "e").replace("í", "i")
    n = ALIAS_ESCALA.get(n, n.replace(" ", "_"))
    return n if n in ESCALAS else defecto


_RE = re.compile(r"^([A-Ga-g])([#b♯♭]?)(.*)$")
_RE_ES = re.compile(r"^(Do|Re|Mi|Fa|Sol|La|Si|DO|RE|MI|FA|SOL|LA|SI)([#b♯♭]?)(.*)$")


def clase(txt: str):
    """(clase 0-11, resto) de 'F#m7', 'Solm', 'Bb'… None si no es nota."""
    s = str(txt).strip()
    m = _RE_ES.match(s) or _RE.match(s)
    if not m:
        return None
    n = NOTAS[m.group(1).lower()]
    n += {"#": 1, "♯": 1, "b": -1, "♭": -1}.get(m.group(2), 0)
    return n % 12, m.group(3)


_CACHE: dict = {}


def acorde(nombre: str) -> dict:
    """'Dm7', 'Bb/D', 'F#m7b5', 'Solm'… → {raiz, iv, bajo, pcs}. ValueError si no se entiende."""
    s = str(nombre).strip()
    if s in _CACHE:
        return _CACHE[s]
    cuerpo, _, bajo = s.partition("/")
    if bajo and bajo[0].isdigit():       # 6/9
        cuerpo, bajo = s, ""
    r = clase(cuerpo)
    if r is None:
        raise ValueError(f"acorde desconocido: {nombre}")
    raiz, cal = r
    cal = cal.strip().replace("Δ", "maj7").replace("M7", "maj7").replace("ø", "m7b5").replace("°", "dim").replace("º", "dim").replace("(", "").replace(")", "")
    cal = cal.replace("menor", "m").replace("mayor", "")
    if cal not in CALIDADES:
        cal = cal.lower()
        while cal and cal not in CALIDADES:
            cal = cal[:-1]
    iv = CALIDADES[cal]
    b = raiz
    if bajo:
        cb = clase(bajo)
        if cb:
            b = cb[0]
    out = _CACHE[s] = {"nombre": s, "raiz": raiz, "iv": iv, "bajo": b, "pcs": tuple(sorted({(raiz + i) % 12 for i in iv})), "menor": 3 in iv and 4 not in iv}
    return out


def transponer_nombre(nombre: str, k: int) -> str:
    if not k:
        return nombre
    N = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]

    def uno(s):
        r = clase(s)
        return s if r is None else N[(r[0] + k) % 12] + r[1]
    c, sep, b = nombre.partition("/")
    if b and b[0].isdigit():
        return uno(nombre)
    return uno(c) + (sep + uno(b) if b else "")


def progresion(txt, k: int = 0) -> list:
    """'Am | F G | C' → [[('Am')], ['F','G'], ['C']] (por compás). Sin barras: un acorde por compás. Ignora lo que no entienda."""
    if isinstance(txt, (list, tuple)):
        txt = " | ".join(str(x) if not isinstance(x, (list, tuple)) else " ".join(map(str, x)) for x in txt)
    txt = str(txt or "").replace(",", " ").replace("–", " ").replace("—", " ")
    barras = txt.split("|") if "|" in txt else txt.split()
    out, ant = [], None
    for b in barras:
        fila = []
        for a in b.split():
            if a in ("%", ".") and ant:
                fila.append(ant)
                continue
            try:
                acorde(a)
                fila.append(transponer_nombre(a, k))
            except ValueError:
                continue
        if fila:
            ant = fila[-1]
            out.append(fila[:4])
    return out[:64]


# ====================================================================== voicings
def voicing(ac: dict, centro: float = 62, n: int = 4, previo=None, sin_raiz: bool = False, abierto: bool = False) -> list:
    """Voces del acorde cerca de `centro` con el menor movimiento desde `previo`."""
    iv = list(ac["iv"])
    if sin_raiz and len(iv) >= 4:
        iv = iv[1:]
    if len(iv) > n and len(iv) >= 5:     # fuera la quinta (y la raíz) antes que las tensiones
        iv = [i for i in iv if i != 7][: n + 1]
        if len(iv) > n:
            iv = iv[1:]
    iv = iv[:n]
    pcs = [(ac["raiz"] + i) % 12 for i in iv]
    cand = []
    for k in range(len(pcs)):
        rot = pcs[k:] + pcs[:k]
        for base in range(int(centro) - 14, int(centro) + 7):
            if base % 12 != rot[0]:
                continue
            v, m = [base], base
            for pc in rot[1:]:
                m += (pc - m) % 12 or 12
                v.append(m)
            while len(v) < n:
                v.append(v[len(v) - len(pcs)] + 12)
            if abierto and len(v) >= 4:
                v[1] += 12
                v.sort()
            c = abs(sum(v) / len(v) - centro) * 0.8
            if previo:
                c += sum(min(abs(a - b) for b in previo) for a in v) * 0.9 + abs(v[-1] - previo[-1]) * 0.6
            if len(v) > 1 and v[0] < 52 and v[1] - v[0] < 4:
                c += 6          # nada de terceras cerradas en el grave
            cand.append((c, v))
    return min(cand)[1]


_AFIN = {"guitarra": (40, 45, 50, 55, 59, 64), "alta": (55, 60, 64, 67, 71, 76)}


def digitacion(ac: dict, traste: int = 0, cuerdas: int = 6) -> list:
    """Notas que de verdad caben en la guitarra: por cuerda, la nota del acorde más cercana al traste (None = cuerda muda)."""
    mejor = None
    for tr in (traste, traste + 2, traste + 3, traste + 5):
        notas, usados = [], set()
        for s, base in enumerate(_AFIN["guitarra"]):
            op = [f for f in range(tr, tr + 4) if (base + f) % 12 in ac["pcs"]]
            if tr <= 2 and base % 12 in ac["pcs"]:
                op.append(0)
            if not op:
                notas.append(None)
                continue
            f = min(op, key=lambda f: (((base + f) % 12) in usados, f))
            notas.append(base + f)
            usados.add((base + f) % 12)
        while notas and any(n is not None for n in notas):   # la nota más grave es el bajo del acorde
            i = next(i for i, n in enumerate(notas) if n is not None)
            if notas[i] % 12 == ac["bajo"] or i >= 3:
                break
            notas[i] = None
        val = [n for n in notas if n is not None]
        falta = len(set(ac["pcs"]) - {n % 12 for n in val})
        c = falta * 10 + (6 - len(val)) * 2 + tr * 0.3
        if mejor is None or c < mejor[0]:
            mejor = (c, notas)
    notas = [n for n in mejor[1] if n is not None]
    return notas[-cuerdas:] if notas else voicing(ac, 58, 4)


def raiz_grave(pc: int, lo: int = 28, hi: int = 43) -> int:
    m = lo + ((pc - lo) % 12)
    return m if m <= hi else m - 12


def nota_grado(g: int, tono: int, esc: tuple, base: int = 60, alt: int = 0) -> int:
    """Grado (1 = tónica; 8 = octava) → MIDI, con la tónica más cercana a `base`."""
    t = base + ((tono - base) % 12)
    if t - base > 6:
        t -= 12
    i = g - 1
    n = len(esc)
    return t + 12 * (i // n) + esc[i % n] + alt


# ====================================================================== motivos
_TOK = re.compile(r"^(?P<alt>[b#]*)(?P<g>\d{1,2}|[A-G][#b]?-?\d|[-r0xX.])(?P<oct>[',]*)(?::(?P<d>[\d./]+))?(?P<ext>[!^~*<>]*)$")


def leer_motivo(txt, maximo: int = 256) -> list:
    """'5:1 3:.5 1:.5 -:1 8:2' → [(dur_beats, nota)] con nota = None (silencio) | ('g', grado, alt, oct, marcas) | ('m', midi, 0, 0, marcas).

    También acepta listas [[grado, dur], …] o [{"grado"|"nota", "dur"}]. Lo que no se entienda se ignora."""
    out = []
    if isinstance(txt, dict):
        txt = txt.get("notas", "")
    if isinstance(txt, (list, tuple)):
        partes = []
        for x in list(txt)[:maximo]:
            if isinstance(x, dict):
                partes.append(f"{x.get('grado', x.get('nota', '-'))}:{x.get('dur', x.get('tiempos', 0.5))}")
            elif isinstance(x, (list, tuple)) and x:
                partes.append(f"{x[0]}:{x[1] if len(x) > 1 else 0.5}")
            else:
                partes.append(str(x))
        txt = " ".join(partes)
    ult = 0.5
    for tok in str(txt or "").replace(",", " ").replace("|", " ").split()[:maximo]:
        m = _TOK.match(tok)
        if not m:
            continue
        d = m.group("d")
        try:
            dur = ult if not d else (float(d.split("/")[0]) / float(d.split("/")[1]) if "/" in d else float(d))
        except (ValueError, ZeroDivisionError, IndexError):
            dur = ult
        dur = ult = min(16.0, max(0.0625, dur))
        g = m.group("g")
        marcas = m.group("ext") or ""
        if g in "-r0xX.":
            out.append((dur, None))
        elif g[0].isdigit():
            alt = m.group("alt").count("#") - m.group("alt").count("b")
            o = m.group("oct")
            out.append((dur, ("g", max(1, min(21, int(g))), alt, o.count("'") - o.count(","), marcas)))
        else:
            c = clase(g[:-1].rstrip("-"))
            if c:
                midi = 12 * (int(g[-1]) + 1) + c[0]
                out.append((dur, ("m", max(24, min(108, midi)), 0, 0, marcas)))
    return out


def celda(txt: str) -> list:
    """'1 .5 .5 -1 1' → [(dur, suena)]; con guion = silencio; '!' acento."""
    out = []
    for t in str(txt).split():
        s = not t.startswith("-")
        try:
            out.append((max(0.0625, float(t.lstrip("-").rstrip("!"))), s))
        except ValueError:
            continue
    return out


def _puntua(notas, pulsos_fuertes, tonica_pc, pcs_de):
    """Qué tan buena es una melodía [(t, d, midi)]. Más alto = mejor."""
    m = np.array([n[2] for n in notas], float)
    if len(m) < 3:
        return -9
    iv = np.diff(m)
    a = np.abs(iv)
    s = 0.0
    paso = np.mean(a <= 2)
    s -= abs(paso - 0.62) * 4
    s -= np.mean(a == 0) * 4.0
    s -= 1.2 * float(np.sum((a[1:] == 0) & (a[:-1] == 0)))
    s -= np.sum(a > 9) * 1.2 + np.sum(a == 6) * 0.8
    amb = m.max() - m.min()
    s -= max(0, 6 - amb) * 0.5 + max(0, amb - 14) * 0.5
    cima = np.flatnonzero(m == m.max())
    s += 0.9 if len(cima) == 1 else -0.35 * len(cima)
    s -= abs(cima[0] / len(m) - 0.62) * 1.2
    for i in range(len(iv) - 1):           # un salto se compensa por grado contrario
        if a[i] >= 5:
            s += 0.35 if iv[i] * iv[i + 1] < 0 and a[i + 1] <= 4 else -0.35
    cambios = np.sum(np.sign(iv[1:]) != np.sign(iv[:-1])) / max(1, len(iv) - 1)
    s -= abs(cambios - 0.5) * 1.5
    for (t, d, n) in notas:
        dentro = n % 12 in pcs_de(t)
        if pulsos_fuertes(t) or d >= 0.95:
            s += 0.22 if dentro else -0.5
    s += 0.5 if notas[-1][2] % 12 in pcs_de(notas[-1][0]) else -0.6
    s += 0.35 if notas[-1][2] % 12 == tonica_pc else 0
    return s


def componer_motivo(rng, celdas, beats_compas: float, compases: int, tono: int, esc: tuple, pcs_de, centro: int = 69, saltos: float = 0.35,
                    candidatas: int = 64, bajar: bool = False) -> list:
    """Motivo de `compases` compases: [(t_beats, dur, grado_abs)] en grados absolutos de la escala (índice entero, 0 = tónica en `centro`).

    `pcs_de(t)` → clases del acorde en el beat t."""
    n = len(esc)
    base = nota_grado(1, tono, esc, centro)

    def midi(i):
        return base + 12 * (i // n) + esc[i % n]
    mejor = None
    largo = beats_compas * compases
    for _ in range(candidatas):
        ritmo, t = [], 0.0
        usadas = [celdas[int(rng.integers(len(celdas)))] for _ in range(2)]
        j = 0
        while t < largo - 1e-6:
            for d, s in celda(usadas[(0, 0, 1, 0)[j % 4] if compases > 2 else j % 2]):
                if t >= largo - 1e-6:
                    break
                d = min(d, largo - t)
                ritmo.append((t, d, s))
                t += d
            j += 1
            if j > 64:
                break
        notas, i = [], int(rng.choice([0, 2, 4])) if n >= 7 else int(rng.integers(0, n))
        i += int(rng.integers(-1, 2)) * 0
        direc = 1
        for (t, d, s) in ritmo:
            if not s:
                continue
            pcs = pcs_de(t)
            fuerte = abs(t % 1.0) < 1e-6 and (t % beats_compas < 1e-6 or d >= 0.95 or rng.random() < 0.45)
            avance = t / largo
            direc = 1 if rng.random() < (0.66 if (avance < 0.55) != bajar else 0.3) else -1
            if not notas:
                pass
            elif rng.random() < saltos:
                i += direc * int(rng.choice([2, 2, 3, 4]))
            else:
                i += direc * int(rng.choice([1, 1, 1, 0]))
            i = max(-4, min(n + 3, i))
            if fuerte or not notas:
                prev = notas[-1][2] if notas else None
                orden = (0, 1, -1, 2, -2, 3) if direc > 0 else (0, -1, 1, -2, 2, -3)
                ops = [i + k for k in orden if midi(i + k) % 12 in pcs]
                if prev is not None and len(ops) > 1 and ops[0] == prev and rng.random() < 0.75:
                    ops = ops[1:]
                if ops:
                    i = ops[0]
            notas.append((t, d, i))
        if not notas:
            continue
        p = _puntua([(t, d, midi(i)) for t, d, i in notas], lambda t: t % beats_compas < 1e-6, tono, pcs_de) + rng.normal(0, 0.25)
        if mejor is None or p > mejor[0]:
            mejor = (p, notas)
    return mejor[1] if mejor else [(0.0, 1.0, 0)]


def ajustar_al_acorde(m: int, pcs, escala_pcs) -> int:
    """Nota larga o fuerte fuera del acorde → la del acorde más cercana (a ≤ 2 semitonos); si no, queda."""
    if m % 12 in pcs:
        return m
    for d in (-1, 1, -2, 2):
        if (m + d) % 12 in pcs:
            return m + d
    return m


def armonizar(m: int, modo: str, esc_pcs, pcs) -> list:
    """Notas extra por debajo de la melodía: 'terceras', 'sextas', 'octavas', 'bloque'."""
    if modo == "octavas":
        return [m - 12]
    if modo in ("terceras", "sextas"):
        lo, hi = (3, 4) if modo == "terceras" else (8, 9)
        ops = [m - k for k in range(lo, hi + 1) if (m - k) % 12 in pcs] or [m - k for k in range(lo, hi + 1) if (m - k) % 12 in esc_pcs]
        return [ops[0]] if ops else [m - lo - 1]
    if modo == "bloque":
        out, k = [], m - 3
        while len(out) < 2 and k > m - 12:
            if k % 12 in pcs and (not out or out[-1] - k >= 3):
                out.append(k)
            k -= 1
        return out
    return []
