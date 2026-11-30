# -*- coding: utf-8 -*-
"""Voz: transcripción con faster-whisper (videostudio.voz.subtitulos.transcribir, GPU si hay, con caché propia),
muletillas, silencios largos y "mejores frases" (heurística local)."""
from __future__ import annotations

import re
import unicodedata

MULETILLAS = {"eh", "ehh", "em", "emm", "mm", "mmm", "ah", "este", "osea", "o sea", "pues", "bueno", "digamos",
              "tipo", "entonces", "verdad", "no?", "¿no?", "sabes", "vale", "okey", "ok"}
# muletillas "fuertes": casi nunca aportan significado (las demás solo cuentan si van sueltas entre pausas)
FUERTES = {"eh", "ehh", "em", "emm", "mm", "mmm", "ah", "este", "o sea", "osea"}


def _norm(w: str) -> str:
    w = unicodedata.normalize("NFD", w.lower())
    w = "".join(c for c in w if not unicodedata.combining(c))
    return re.sub(r"[^a-z?¿ ]", "", w).strip()


def muletillas(palabras: list) -> list:
    out = []
    saltar = False
    for k, (a, b, w) in enumerate(palabras):
        if saltar:
            saltar = False
            continue
        n = _norm(w).strip("?¿")
        if n == "o" and k + 1 < len(palabras) and _norm(palabras[k + 1][2]).strip("?¿") == "sea":   # "o sea"
            out.append([a, palabras[k + 1][1], f"{w} {palabras[k + 1][2]}"])
            saltar = True
        elif n in FUERTES:
            out.append([a, b, w])
        elif n in MULETILLAS:
            prev_gap = a - palabras[k - 1][1] if k else 1.0
            next_gap = palabras[k + 1][0] - b if k + 1 < len(palabras) else 1.0
            if prev_gap > 0.25 and next_gap > 0.25:   # suelta entre pausas: relleno
                out.append([a, b, w])
    return out


def silencios(palabras: list, dur: float, minimo: float) -> list:
    out = []
    ult = 0.0
    for a, b, _w in palabras:
        if a - ult >= minimo:
            out.append([round(ult, 2), round(a, 2)])
        ult = max(ult, b)
    if dur and dur - ult >= minimo:
        out.append([round(ult, 2), round(dur, 2)])
    return out


def mejores_frases(segmentos: list, palabras: list, n: int = 8) -> list:
    """[[t0, t1, texto, puntaje]]: frases completas de 2-12 s, sin muletillas, que terminan en punto."""
    mul = {(round(a, 2)) for a, _b, _w in muletillas(palabras)}
    cands = []
    for s in segmentos:
        txt = (s.get("texto") or "").strip()
        d = s["t1"] - s["t0"]
        nw = len(txt.split())
        if nw < 4 or d < 1.5:
            continue
        p = 1.0
        p -= 0.35 * abs(min(d, 12) - 6) / 6                     # 4-8 s ideal para una cita
        p += 0.15 if txt[-1:] in ".!?" else -0.2                 # frase completa
        p += 0.1 if txt[:1].isupper() else 0
        n_mul = sum(1 for a in mul if s["t0"] <= a <= s["t1"])
        p -= 0.2 * n_mul
        p -= 0.3 if d > 14 else 0
        if "..." in txt or "…" in txt:
            p -= 0.15
        cands.append([round(s["t0"], 2), round(s["t1"], 2), txt, round(p, 2)])
    cands.sort(key=lambda c: -c[3])
    return sorted(cands[:n], key=lambda c: c[0])


def analizar_voz(ruta: str, dur: float, params: dict, log=print, carpeta: str | None = None) -> dict:
    import inspect
    from videostudio.voz.subtitulos import transcribir
    from .. import vocabulario as V
    terms = V.cargar(carpeta)
    log(f"  contenido: transcribiendo voz (whisper {params['modelo']}; vocabulario: {len(terms)} términos)")
    kw = {}
    try:   # si voz.subtitulos acepta el vocabulario (initial_prompt / hotwords), se le pasa
        firma = inspect.signature(transcribir).parameters
        if "prompt_inicial" in firma:
            kw["prompt_inicial"] = V.prompt_inicial(terms)
        if "hotwords" in firma:
            kw["hotwords"] = V.hotwords(terms)
    except (TypeError, ValueError):
        pass
    tr = transcribir(ruta, modelo=params["modelo"], idioma=params["idioma"], **kw)
    tr = V.corregir_transcripcion(tr, terms)          # siempre: «grupo televisión» -> «la empresa»
    pal = [[round(a, 2), round(b, 2), w] for a, b, w in tr.get("palabras", [])]
    seg = tr.get("segmentos", [])
    hablado = sum(b - a for a, b, _ in pal)
    return {"idioma": tr.get("idioma"), "modelo": params["modelo"], "segmentos": seg, "palabras": pal,
            "muletillas": muletillas(pal), "silencios": silencios(pal, dur, params["silencio_min"]),
            "frases": mejores_frases(seg, pal), "voz_s": round(hablado, 1),
            "whisper_s": tr.get("tiempo_s"), "vocabulario_cambios": tr.get("vocabulario_cambios", 0),
            **({"aviso": tr["aviso"]} if tr.get("aviso") else {})}
