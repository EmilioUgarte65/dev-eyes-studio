# -*- coding: utf-8 -*-
"""Tiempos de palabras y visemas de un audio generado (para lip-sync y subtítulos).

Formato común (segundos desde el inicio del WAV):
    palabras = [{"t0": 0.05, "t1": 0.33, "texto": "Hola,"}, ...]
    visemas  = [{"t0": 0.05, "t1": 0.12, "v": "O"}, ...]     # v en VISEMAS

Fuentes de tiempos, de mejor a peor:
  1. fonemas del motor (Kokoro y Piper dan la duración de cada fonema) -> palabras_desde_fonemas
  2. caracteres del proveedor (ElevenLabs /with-timestamps)          -> palabras_desde_caracteres
  3. whisper sobre el audio (opcional)                               -> refinar_whisper
  4. estimación por energía y longitud de las palabras                -> estimar
"""
from __future__ import annotations

import re
import unicodedata

import numpy as np

VISEMAS = ["X", "A", "E", "I", "O", "U", "MBP", "FV", "L", "S", "R", "CH"]   # X = boca cerrada / reposo
_PAL = re.compile(r"[^\s]+")
_LETRA = re.compile(r"\w", re.UNICODE)
_IGNORAR_FON = set("ˈˌːˑ^$_#-")


def palabras_texto(texto: str) -> list[str]:
    """Palabras visibles (con su puntuación pegada), descartando las que solo son símbolos."""
    return [w for w in _PAL.findall(texto or "") if _LETRA.search(w)]


def _peso(w: str) -> float:
    """Duración relativa estimada de una palabra escrita (los números se leen largos)."""
    letras = sum(1 for c in w if c.isalpha())
    digitos = sum(1 for c in w if c.isdigit())
    return max(1.0, letras + 3.5 * digitos)


def _asignar(textos: list[str], tramos: list[tuple[float, float, float]]) -> list[dict]:
    """Reparte palabras escritas sobre tramos hablados [(t0, t1, peso)].
    Mismo número -> uno a uno; si no, por proporción acumulada, monótono y ajustado a los bordes de los tramos."""
    if not textos:
        return []
    if not tramos:
        return []
    if len(textos) == len(tramos):
        return [{"t0": round(a, 3), "t1": round(b, 3), "texto": w} for w, (a, b, _) in zip(textos, tramos)]
    pesos_t = np.array([_peso(w) for w in textos], dtype=float)
    cum_t = np.concatenate([[0], np.cumsum(pesos_t)]) / pesos_t.sum()
    pesos_f = np.array([max(p, 1e-3) for _, _, p in tramos], dtype=float)
    cum_f = np.concatenate([[0], np.cumsum(pesos_f)]) / pesos_f.sum()
    # tiempo continuo a partir de la fracción acumulada de los tramos (interpolando dentro de cada uno)
    xs, ys = [0.0], [tramos[0][0]]
    for i, (a, b, _) in enumerate(tramos):
        xs += [cum_f[i] + 1e-9, cum_f[i + 1]]
        ys += [a, b]
    xs, ys = np.array(xs), np.array(ys)
    bordes = np.interp(cum_t, xs, ys)
    # ajusta cada borde interior al borde de tramo más cercano si está muy cerca (las pausas reales mandan)
    finales = [b for _, b, _ in tramos]
    out = []
    for i, w in enumerate(textos):
        t0, t1 = float(bordes[i]), float(bordes[i + 1])
        cerca = min(finales, key=lambda f: abs(f - t1))
        if i < len(textos) - 1 and abs(cerca - t1) < 0.12:
            t1 = cerca
            bordes[i + 1] = cerca
        out.append({"t0": round(t0, 3), "t1": round(max(t1, t0 + 0.02), 3), "texto": w})
    return out


def palabras_desde_fonemas(texto: str, fonemas: list[tuple[str, float, float]]) -> list[dict]:
    """fonemas = [(simbolo, t0, t1)] del motor; el espacio y la puntuación separan palabras."""
    grupos, cur = [], []
    for s, a, b in fonemas:
        if s.isspace() or (s and unicodedata.category(s[0]).startswith("P")):
            if cur:
                grupos.append(cur)
                cur = []
            continue
        if s in _IGNORAR_FON or not s:
            continue
        cur.append((a, b))
    if cur:
        grupos.append(cur)
    tramos = [(g[0][0], g[-1][1], float(len(g))) for g in grupos]
    textos = palabras_texto(texto)
    return _alinear_dp(textos, tramos) or _asignar(textos, tramos)


def _esperado(w: str) -> tuple[float, float]:
    """(fonemas, palabras habladas) esperados de una palabra escrita: "TV" -> te ve; "2026" -> dos mil veintiséis."""
    letras = [c for c in w if c.isalpha()]
    dig = [c for c in w if c.isdigit()]
    if dig:
        g = max(1, sum(1 for c in dig if c != "0"))
        return 5.0 * g + len(letras), float(g)
    if 2 <= len(letras) <= 5 and all(c.isupper() for c in letras) and not any(c in "AEIOUÁÉÍÓÚ" for c in letras[1:]):
        return 2.5 * len(letras), float(len(letras))      # sigla deletreada
    return float(max(1, len(letras))), 1.0


def _alinear_dp(textos: list[str], tramos: list) -> list[dict] | None:
    """Cada palabra escrita toma 1..6 palabras habladas consecutivas; minimiza el desajuste de longitud."""
    n, m = len(textos), len(tramos)
    if not n or m < n:
        return None
    if n == m:
        return _asignar(textos, tramos)
    esp = [_esperado(w) for w in textos]
    L = [p for _, _, p in tramos]
    INF = float("inf")
    dp = np.full((n + 1, m + 1), INF)
    bk = np.zeros((n + 1, m + 1), dtype=int)
    dp[0, 0] = 0.0
    for i in range(1, n + 1):
        el, eg = esp[i - 1]
        for j in range(i, m - (n - i) + 1):
            mejor, kk = INF, 0
            s = 0.0
            for k in range(1, min(6, j - i + 1) + 1):
                s += L[j - k]
                c = dp[i - 1, j - k] + abs(s - el) / max(el, 2.0) + 0.6 * abs(k - eg)
                if c < mejor:
                    mejor, kk = c, k
            dp[i, j], bk[i, j] = mejor, kk
    if not np.isfinite(dp[n, m]):
        return None
    out, j = [], m
    for i in range(n, 0, -1):
        k = int(bk[i, j])
        out.append({"t0": round(tramos[j - k][0], 3), "t1": round(tramos[j - 1][1], 3), "texto": textos[i - 1]})
        j -= k
    return out[::-1]


def palabras_desde_caracteres(texto: str, chars: list[str], t0s: list[float], t1s: list[float]) -> list[dict]:
    """Alineación por caracteres (ElevenLabs): agrupa por espacios."""
    out, cur, ini, fin = [], "", None, None
    for c, a, b in zip(chars, t0s, t1s):
        if c.isspace():
            if cur and _LETRA.search(cur):
                out.append({"t0": round(ini, 3), "t1": round(fin, 3), "texto": cur})
            cur, ini = "", None
            continue
        if ini is None:
            ini = a
        cur += c
        fin = b
    if cur and _LETRA.search(cur):
        out.append({"t0": round(ini, 3), "t1": round(fin, 3), "texto": cur})
    return out


def tramos_habla(x: np.ndarray, sr: int, umbral_db: float = -38.0, min_sil: float = 0.12) -> list[tuple[float, float]]:
    """Tramos con voz por energía (cuadros de 10 ms)."""
    hop = max(1, sr // 100)
    n = len(x) // hop
    if n == 0:
        return []
    e = np.sqrt(np.mean(x[: n * hop].reshape(n, hop) ** 2, axis=1) + 1e-12)
    ref = np.percentile(e, 95) + 1e-9
    on = 20 * np.log10(e / ref) > umbral_db
    tramos, i = [], 0
    while i < n:
        if on[i]:
            j = i
            while j < n and on[j]:
                j += 1
            tramos.append([i / 100, j / 100])
            i = j
        else:
            i += 1
    unidos = []
    for a, b in tramos:
        if unidos and a - unidos[-1][1] < min_sil:
            unidos[-1][1] = b
        else:
            unidos.append([a, b])
    return [(a, b) for a, b in unidos if b - a > 0.04]


def estimar(texto: str, x: np.ndarray, sr: int) -> list[dict]:
    """Sin tiempos del motor: reparte las palabras sobre los tramos con voz según su longitud."""
    habla = tramos_habla(x, sr) or [(0.0, len(x) / sr)]
    return _asignar(palabras_texto(texto), [(a, b, (b - a) * 10) for a, b in habla])


def refinar_whisper(texto: str, ruta_wav: str, palabras: list[dict], modelo: str = "base") -> list[dict]:
    """Usa faster-whisper (ya instalado para subtítulos) si reconoce el mismo número de palabras."""
    try:
        from videostudio.voz.subtitulos import transcribir
        tr = transcribir(ruta_wav, modelo=modelo)
    except Exception:
        return palabras
    ws = tr.get("palabras") or []
    textos = palabras_texto(texto)
    if len(ws) != len(textos):
        return palabras
    return [{"t0": round(a, 3), "t1": round(b, 3), "texto": t} for (a, b, _), t in zip(ws, textos)]


# ------------------------------------------------------------------ visemas (español, a partir de la ortografía)
_V = {"a": "A", "á": "A", "e": "E", "é": "E", "i": "I", "í": "I", "y": "I", "o": "O", "ó": "O", "u": "U", "ú": "U", "ü": "U",
      "m": "MBP", "b": "MBP", "p": "MBP", "v": "MBP", "f": "FV", "l": "L", "r": "R", "s": "S", "z": "S", "c": "S", "x": "S",
      "t": "L", "d": "L", "n": "L", "ñ": "L", "j": "E", "g": "E", "k": "E", "q": "E", "w": "U", "h": None}


def _visemas_palabra(w: str) -> list[str]:
    w = w.lower()
    out, i = [], 0
    while i < len(w):
        c = w[i]
        if w[i:i + 2] in ("ch", "ll"):
            out.append("CH")
            i += 2
            continue
        if c.isdigit():
            out += ["E", "S", "O"]          # aproximación: un número suena a varias sílabas
        elif c in _V and _V[c]:
            out.append(_V[c])
        i += 1
    return out


def visemas(palabras: list[dict]) -> list[dict]:
    """Visemas por palabra; las vocales pesan más que las consonantes. Entre palabras separadas: X (reposo)."""
    out = []
    ult = 0.0
    for p in palabras:
        if p["t0"] - ult > 0.08:
            out.append({"t0": round(ult, 3), "t1": round(p["t0"], 3), "v": "X"})
        vs = _visemas_palabra(p["texto"]) or ["X"]
        pesos = np.array([1.4 if v in "AEIOU" else 0.8 for v in vs])
        bordes = p["t0"] + np.concatenate([[0], np.cumsum(pesos)]) / pesos.sum() * (p["t1"] - p["t0"])
        for v, a, b in zip(vs, bordes[:-1], bordes[1:]):
            if out and out[-1]["v"] == v and abs(out[-1]["t1"] - a) < 1e-3:
                out[-1]["t1"] = round(float(b), 3)
            else:
                out.append({"t0": round(float(a), 3), "t1": round(float(b), 3), "v": v})
        ult = p["t1"]
    return out


def a_srt(palabras: list[dict], desplazamiento: float = 0.0, max_car: int = 42, max_dur: float = 3.5) -> tuple[list, str]:
    """Líneas de subtítulos [[t0,t1,texto]] y SRT, con las mismas reglas que videostudio/voz/subtitulos."""
    from videostudio.voz.subtitulos import a_srt as _srt, agrupar
    ws = [[p["t0"] + desplazamiento, p["t1"] + desplazamiento, p["texto"]] for p in palabras]
    cues = agrupar(ws, max_car=max_car, max_dur=max_dur)
    return cues, _srt(cues)


def escalar(palabras: list[dict], factor: float) -> list[dict]:
    """Tiempos tras cambiar la duración del audio (efecto de velocidad)."""
    return [{**p, "t0": round(p["t0"] * factor, 3), "t1": round(p["t1"] * factor, 3)} for p in palabras]
