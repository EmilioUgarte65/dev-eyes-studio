# -*- coding: utf-8 -*-
"""API de EVENTOS CON TIEMPO para las reglas automáticas ("cada vez que diga X / pase Y, haz Z").

Contrato (estable; lo consume el motor de reglas, que es de otro agente):

    from videostudio.analysis.eventos import eventos, buscar, preparar, TIPOS
    evs = eventos(analisis)                                   # todos los eventos de todos los medios
    evs = eventos(analisis, tipos=("palabra", "golpe"), medio="A")
    hits = buscar(analisis, {"tipo": "palabra", "valor": "TV", "variantes": ["te ve"], "min_sep": 2.0})
    preparar("proyecto/analisis.json", ("voz", "ambiente"))  # corre (con caché) las etapas que falten

Cada evento es un dict:
    {"medio": "A", "tipo": <TIPOS>, "t0": s, "t1": s, "valor": str, "conf": 0-1, "fuente": etapa, ...extra}
Tiempos en segundos DEL ARCHIVO FUENTE (el motor los lleva a la salida con el mapeo de tomas del plan, igual que
los subtítulos: videostudio/voz/mapeo.py).

Tipos disponibles hoy (locales y ligeros):
    palabra    cada palabra de la transcripción (faster-whisper); "norm" = minúsculas sin acentos
    frase      cada segmento de la transcripción
    muletilla  eh, este, o sea... (etapas/voz.py)
    silencio   huecos >= 0.7 s entre palabras
    ocr        cada texto leído en pantalla (vale desde su lectura hasta la siguiente lectura, máx. 12 s)
    escena     tramos del mapa del perfil (etiqueta CLIP/OCR: "combo", "nivel completado", "anuncio"...)
    corte      cambios de escena del análisis base
    aplausos   tramos con aplausos probables (ruido ancho sostenido)
    golpe      transitorios fuertes del audio (20 ms)
    pico       picos de energía del audio
    persona    aparición de una cara (tramo con cara; extra "plano": primer plano/medio/abierto, "x")
    beat, downbeat   de cada música (M1...)
    gesto      levantar la mano, aplaudir, saltar, señalar (etapa "pose", RTMPose; preparar(..., ("pose",)))
    cursor     tramos con el cursor moviéndose; clic = clic probable (etapa "cursor", tutoriales)
    risa       risas: «jaja/jeje» en la transcripción + tramos «reacción o risa» del mapa + CLIP «persona riendo»
    objeto     aparición de una persona u objeto cualquiera descrito con texto («un perro», valor_en: "a dog"):
               CLIP sobre los embeddings ya guardados (1 por segundo; no vuelve a decodificar)
Pendiente: risa por audio con un clasificador (YAMNet/PANNs) y sinónimos por significado (embeddings de texto).
"""
from __future__ import annotations

import difflib
import json
import os
import re
import unicodedata

TIPOS = ("palabra", "frase", "muletilla", "silencio", "ocr", "escena", "corte", "aplausos", "golpe", "pico",
         "persona", "beat", "downbeat", "gesto", "cursor", "clic", "risa", "objeto")
PENDIENTES = ()
POR_CLIP = ("objeto", "risa")       # se calculan en buscar() con CLIP (no salen en eventos())
ETAPA_DE = {"palabra": "voz", "frase": "voz", "muletilla": "voz", "silencio": "voz", "ocr": "ocr", "persona": "caras",
            "aplausos": "ambiente", "golpe": "ambiente", "pico": "ambiente", "gesto": "pose", "cursor": "cursor",
            "clic": "cursor", "risa": "voz", "objeto": "vision", "escena": "vision"}
_RISA = re.compile(r"^(ja|je|ji|jo|ha|he){2,}$")


def norm(t: str) -> str:
    t = unicodedata.normalize("NFD", str(t).lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9ñ ]+", " ", t).strip()


def _ev(medio, tipo, t0, t1, valor, conf=1.0, fuente="", **extra):
    return {"medio": medio, "tipo": tipo, "t0": round(float(t0), 2), "t1": round(float(t1), 2), "valor": valor,
            "conf": round(float(conf), 2), "fuente": fuente or tipo, **extra}


def _de_medio(m: dict) -> list[dict]:
    mid = m.get("id")
    a = m.get("analisis") or {}
    et = (m.get("contenido") or {}).get("etapas") or {}
    out = []
    if m.get("tipo") == "audio":
        out += [_ev(mid, "beat", b, b, "beat", fuente="musica") for b in a.get("beats", [])]
        out += [_ev(mid, "downbeat", b, b, "downbeat", fuente="musica") for b in a.get("downbeats", [])]
        return out
    v = et.get("voz") or {}
    for t0, t1, w in v.get("palabras") or []:
        out.append(_ev(mid, "palabra", t0, t1, w, fuente="voz", norm=norm(w)))
    for s in v.get("segmentos") or []:
        out.append(_ev(mid, "frase", s["t0"], s["t1"], s.get("texto", ""), fuente="voz", norm=norm(s.get("texto", ""))))
    out += [_ev(mid, "muletilla", a0, b0, w, fuente="voz") for a0, b0, w in v.get("muletillas") or []]
    out += [_ev(mid, "silencio", a0, b0, "silencio", fuente="voz") for a0, b0 in v.get("silencios") or []]
    o = et.get("ocr") or {}
    ms = o.get("muestras") or []
    for k, (t, textos) in enumerate(ms):
        fin = min(ms[k + 1][0], t + 12) if k + 1 < len(ms) else t + 2
        for txt, c, h, cx, cy in textos:
            out.append(_ev(mid, "ocr", t, fin, txt, c, fuente="ocr", norm=norm(txt), alto=h, x=cx, y=cy))
    for r in (m.get("contenido") or {}).get("tramos") or []:
        out.append(_ev(mid, "escena", r["t0"], r["t1"], r["etq"], r.get("conf", 1), fuente=r.get("fuente", "clip"),
                       clase=r.get("clase")))
    out += [_ev(mid, "corte", c, c, "corte", fuente="escenas") for c in a.get("cortes", [])]
    am = et.get("ambiente") or {}
    out += [_ev(mid, "aplausos", a0, b0, "aplausos", 0.7, fuente="ambiente") for a0, b0 in am.get("aplausos") or []]
    out += [_ev(mid, "golpe", t, t + 0.1, "golpe", min(1, d / 30), fuente="ambiente", db=d) for t, d in am.get("golpes") or []]
    out += [_ev(mid, "pico", t, t, "pico", min(1, d / 20), fuente="ambiente", db=d) for t, d in am.get("picos") or []]
    for a0, b0, g, c in (et.get("pose") or {}).get("gestos") or []:
        out.append(_ev(mid, "gesto", a0, b0, g, c, fuente="pose"))
    cu = et.get("cursor") or {}
    for a0, b0, pts in cu.get("movimientos") or []:
        out.append(_ev(mid, "cursor", a0, b0, "cursor", 0.8, fuente="cursor", x=pts[-1][1], y=pts[-1][2]))
    for k in cu.get("clics") or []:
        out.append(_ev(mid, "clic", k["t"], k["t"] + 0.3, "clic", k.get("conf", 0.7), fuente="cursor", x=k["x"], y=k["y"]))
    for t0_, t1_, w in v.get("palabras") or []:
        if _RISA.match(norm(w).replace(" ", "")):
            out.append(_ev(mid, "risa", t0_, t1_, w, 0.8, fuente="voz"))
    for r in (m.get("contenido") or {}).get("tramos") or []:
        if "risa" in str(r.get("etq", "")):
            out.append(_ev(mid, "risa", r["t0"], r["t1"], r["etq"], r.get("conf", 0.6), fuente="clip"))
    ca = et.get("caras") or {}
    cada = float(ca.get("cada") or 2)
    run = None
    for t, caras in (ca.get("muestras") or []) + [[1e12, []]]:
        if caras and run is None:
            h = caras[0][3]
            run = [t, t + cada, "primer plano" if h >= 0.22 else "plano medio" if h >= 0.1 else "plano abierto",
                   caras[0][0], len(caras)]
        elif caras and run:
            run[1] = t + cada
            run[4] = max(run[4], len(caras))
        elif run:
            out.append(_ev(mid, "persona", run[0], run[1], "persona", fuente="caras", plano=run[2], x=run[3], n=run[4]))
            run = None
    return out


def eventos(analisis: dict, tipos: tuple | list | None = None, medio: str | None = None) -> list[dict]:
    """Eventos ordenados por (medio, t0). `tipos` filtra (ver TIPOS); `medio` = "A", "M1"..."""
    out = []
    for m in analisis.get("medios", []):
        if medio and m.get("id") != medio:
            continue
        out += [e for e in _de_medio(m) if not tipos or e["tipo"] in tipos]
    out.sort(key=lambda e: (e["medio"], e["t0"], e["tipo"]))
    return out


def _coincide_palabras(pals: list[dict], frase: str, umbral: float) -> list[tuple[int, int, float]]:
    obj = norm(frase).split()
    if not obj:
        return []
    n = len(obj)
    out = []
    for i in range(len(pals) - n + 1):
        cand = " ".join(p["norm"] for p in pals[i:i + n])
        r = 1.0 if cand == " ".join(obj) else difflib.SequenceMatcher(None, cand, " ".join(obj)).ratio()
        if r >= umbral:
            out.append((i, i + n - 1, r))
    return out


def buscar(analisis: dict, disparador: dict) -> list[dict]:
    """Coincidencias de un disparador:
        {"tipo": "palabra"|"frase"|"ocr"|"escena"|<otro de TIPOS>, "valor": "TV", "variantes": [...],
         "medio": None, "umbral": 0.85 (parecido para palabras), "min_sep": 1.0 (s entre disparos)}
    palabra/frase: busca la secuencia de palabras (multi-palabra, sin acentos, con parecido difuso) en la
    transcripción; ocr: el texto normalizado contiene el valor; escena: la etiqueta es igual o la contiene; los demás
    tipos solo filtran (valor opcional)."""
    tipo = disparador.get("tipo", "palabra")
    valores = [disparador.get("valor", "")] + list(disparador.get("variantes") or [])
    valores = [v for v in valores if v]
    umbral = float(disparador.get("umbral", 0.85))
    medio = disparador.get("medio")
    hits = []
    if tipo in ("palabra", "frase"):
        for mid in {e["medio"] for e in eventos(analisis, ("palabra",), medio)}:
            pals = eventos(analisis, ("palabra",), mid)
            for v in valores:
                for i, j, r in _coincide_palabras(pals, v, umbral):
                    hits.append(_ev(mid, tipo, pals[i]["t0"], pals[j]["t1"], " ".join(p["valor"] for p in pals[i:j + 1]),
                                    r, fuente="voz", disparador=v))
    elif tipo in POR_CLIP:
        hits = buscar_clip(analisis, disparador)
        if tipo == "risa":
            hits += eventos(analisis, ("risa",), medio)
    else:
        for e in eventos(analisis, (tipo,), medio):
            if not valores:
                hits.append(e)
            elif tipo == "ocr" and any(norm(v).replace(" ", "") in e["norm"].replace(" ", "") for v in valores):
                hits.append({**e, "disparador": next(v for v in valores if norm(v).replace(" ", "") in e["norm"].replace(" ", ""))})
            elif tipo != "ocr" and any(norm(v) in norm(e["valor"]) for v in valores):
                hits.append(e)
    hits.sort(key=lambda e: (e["medio"], e["t0"]))
    sep = float(disparador.get("min_sep", 1.0))
    out, ult = [], {}
    for h in hits:   # sin repetir disparos pegados (y sin duplicar lecturas OCR de la misma pantalla)
        if h["t0"] - ult.get(h["medio"], -1e9) >= sep:
            out.append(h)
            ult[h["medio"]] = h["t0"]
    return out


FRASES_CLIP = {"risa": ["a person laughing out loud", "people laughing together", "a laughing face"],
               "persona": ["a person", "a person in the frame"]}
NEGATIVOS = ["an empty room", "a screen with text", "a landscape", "an object on a table", "a blurry image",
             "a video game screenshot", "a person"]


def buscar_clip(analisis: dict, disparador: dict) -> list[dict]:
    """Aparición de algo descrito con texto, con los embeddings CLIP ya guardados (etapa vision, 1/s).
    disparador: {"tipo": "objeto"|"risa", "valor": "perro", "valor_en": "a dog" (mejor en inglés),
    "umbral": 0.5 (prob. contra frases neutras), "min_dur": 1.0}. [] si no hay CLIP o embeddings."""
    import numpy as np
    tipo = disparador.get("tipo")
    frases = disparador.get("valor_en") or disparador.get("valor")
    frases = FRASES_CLIP.get(tipo) or ([frases] if isinstance(frases, str) else list(frases or []))
    if tipo == "objeto" and (disparador.get("valor") or "").lower() in ("persona", "una persona", "alguien"):
        frases = FRASES_CLIP["persona"]
    if not frases:
        return []
    if not any(os.path.isfile((((m.get("contenido") or {}).get("etapas") or {}).get("vision") or {}).get("emb") or "")
               for m in analisis.get("medios", [])):
        return []          # sin embeddings guardados no se carga CLIP (torch tarda en importarse)
    try:
        from .etapas import vision as V
        if not V.disponible():
            return []
    except Exception:
        return []
    umbral = float(disparador.get("umbral", 0.5))
    min_dur = float(disparador.get("min_dur", 1.0))
    out = []
    for m in analisis.get("medios", []):
        if disparador.get("medio") and m.get("id") != disparador["medio"]:
            continue
        vis = ((m.get("contenido") or {}).get("etapas") or {}).get("vision") or {}
        if not vis.get("emb") or not os.path.isfile(vis["emb"]):
            continue
        try:
            emb = np.load(vis["emb"]).astype(np.float32)
            negs = [n for n in NEGATIVOS if not any(n in f for f in frases)]
            txt = V.embeber_textos([frases] + [[n] for n in negs])
        except Exception:
            continue
        p = V.probabilidades(emb, txt)[:, 0]
        fps = float(vis.get("fps") or 1.0)
        i, n = 0, len(p)
        while i < n:
            if p[i] >= umbral:
                j = i
                while j + 1 < n and p[j + 1] >= umbral * 0.8:
                    j += 1
                if (j - i + 1) / fps >= min_dur:
                    out.append(_ev(m.get("id"), tipo, i / fps, (j + 1) / fps, disparador.get("valor") or frases[0],
                                   float(p[i:j + 1].mean()), fuente="clip"))
                i = j + 1
            else:
                i += 1
    return out


def etapas_para(tipo: str) -> tuple:
    """Etapas de contenido que necesita un disparador (para preparar())."""
    e = ETAPA_DE.get(tipo)
    return (e,) if e else ()


def preparar(ruta_analisis: str, etapas: tuple = ("voz",), log=print) -> dict:
    """Corre (con caché por archivo y etapa) las etapas de contenido que falten en cada video y las guarda en
    analisis.json (medios[i].contenido.etapas). Sirve para reglas que piden, p. ej., palabras en un proyecto cuyo
    perfil no transcribe."""
    from .etapas import analizar_contenido
    with open(ruta_analisis, encoding="utf-8") as fh:
        an = json.load(fh)
    carpeta = os.path.dirname(os.path.abspath(ruta_analisis))
    for m in an.get("medios", []):
        if m.get("tipo") != "video":
            continue
        cont = m.setdefault("contenido", {})
        et = cont.setdefault("etapas", {})
        faltan = [e for e in etapas if e not in et]
        if faltan:
            c = analizar_contenido(m, faltan, carpeta, log=log)
            et.update(c["etapas"])
    with open(ruta_analisis, "w", encoding="utf-8") as fh:
        json.dump(an, fh, ensure_ascii=False, indent=1)
    return an
