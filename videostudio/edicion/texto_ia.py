# -*- coding: utf-8 -*-
"""Transcripción compacta para el cerebro (DATOS del planificador): índices de palabra, muletillas, repeticiones y
silencios, en <= `max_chars` caracteres (~2.5–4.5 mil por 2 min de habla).

    from videostudio.edicion import texto_para_ia
    txt = texto_para_ia(r"C:\\...\\proyectos\\X")

Ejemplo de salida (medio A):
    == A · media/entrevista.mp4 · 20.0 s · 54 palabras · es · hablantes: 1 · planos en 5.96 9.63
    A#0 0.43: Hoy les cuento que ·4 dicen que los botes ·8 de pintura…
    ‖0.7‖ A#14 6.68: y miren con quién vengo.
    Repetidas: A#30–35 ≈ A#38–43 (mejor A#38–43)
`·N` = la palabra que sigue es la N; `(eh·23)` = muletilla N.º 23; `~` = whisper dudó (prob < 0.5); `‖s‖` = silencio
largo antes de la frase. El cerebro edita con `edicion.conservar: [[i0, i1], ...]` y ancla cues con
`{"palabra": {"medio": "A", "i": N}}`; para todo el detalle lee `ia/palabras/<medio>.json` e `ia/linea.json`.
"""
from __future__ import annotations

import os

from ._util import carpeta_ia, leer_json, norm

CABECERA = ("[Palabras] X#i = palabra i del medio X (para edicion.conservar/quitar y cues {\"palabra\": {\"medio\", "
            "\"i\"}}); tiempos en s de FUENTE; ·N = la palabra que sigue es la N; (eh·N) = muletilla; ~ = dudosa; "
            "‖s‖ = silencio largo. Detalle: ia/palabras/<medio>.json, ia/linea.json.")


def _medio(doc: dict, alias: str, cada: int, max_palabras: int | None) -> tuple[list, int]:
    pal = doc.get("palabras") or []
    mul = set(doc.get("muletillas") or [])
    pos = {w["i"]: k for k, w in enumerate(pal)}
    hs = doc.get("hablantes") or {}
    planos = doc.get("planos") or []
    cab = (f"== {alias} · {doc.get('ruta', '')} · {float(doc.get('dur') or 0):.1f} s · {len(pal)} palabras · "
           f"{doc.get('idioma') or '?'} · hablantes: {hs.get('n', 1)}")
    if planos:
        cab += " · planos en " + " ".join(f"{t:.2f}" for t in planos[:12]) + (" …" if len(planos) > 12 else "")
    lineas = [cab]
    if not pal:
        lineas.append(f"{alias}: sin voz" + (" (sin audio)" if doc.get("modelo") is None else ""))
        return lineas, 0
    frases = doc.get("frases") or [{"i0": pal[0]["i"], "i1": pal[-1]["i"], "a": pal[0]["a"], "b": pal[-1]["b"]}]
    usadas, ult_b, h_ant = 0, None, None
    for f in frases:
        if max_palabras is not None and usadas >= max_palabras:
            break
        ws = [pal[pos[i]] for i in range(f["i0"], f["i1"] + 1) if i in pos]
        if not ws:
            continue
        pre = ""
        if ult_b is not None and ws[0]["a"] - ult_b >= 0.7:
            pre = f"‖{ws[0]['a'] - ult_b:.1f}‖ "
        h = ws[0].get("hablante")
        hab = f" {h}" if hs.get("n", 1) > 1 and h != h_ant else ""
        h_ant = h
        partes = []
        for j, w in enumerate(ws):
            p = w["p"] + ("~" if (w.get("prob", 1.0) or 0) < 0.5 else "")
            if w["i"] in mul:
                partes.append(f"({p}·{w['i']})")
            elif j and (w["i"] % cada == 0):
                partes.append(f"·{w['i']} {p}")
            else:
                partes.append(p)
            usadas += 1
            if max_palabras is not None and usadas >= max_palabras:
                break
        lineas.append(f"{pre}{alias}#{ws[0]['i']} {ws[0]['a']:.2f}{hab}: " + " ".join(partes))
        ult_b = ws[-1]["b"]
    resto = len(pal) - usadas
    if resto > 0:
        lineas.append(f"… (+{resto} palabras: lee ia/palabras/{alias}.json)")
    reps = doc.get("repeticiones") or []
    grupos: dict = {}
    for r in reps:
        grupos.setdefault(r.get("grupo"), {})[r.get("toma")] = r
    txt = []
    for g in grupos.values():
        a, b = g.get(1), g.get(2)
        if a and b:
            m = b if b.get("mejor") else a
            txt.append(f"{alias}#{a['i0']}–{a['i1']} ≈ {alias}#{b['i0']}–{b['i1']} (mejor {alias}#{m['i0']}–{m['i1']})")
    if txt:
        lineas.append("Repetidas: " + "; ".join(txt))
    return lineas, usadas


def _documentos(carpeta_proyecto: str) -> list:
    import glob
    d = os.path.join(carpeta_ia(carpeta_proyecto), "palabras")
    out = []
    for f in sorted(glob.glob(os.path.join(d, "*.json"))):
        doc = leer_json(f)
        if isinstance(doc, dict) and isinstance(doc.get("palabras"), list):
            out.append((str(doc.get("medio") or os.path.splitext(os.path.basename(f))[0]), doc))
    return out


def texto_para_ia(carpeta_proyecto: str, *, max_chars: int = 6000) -> str:
    """Texto compacto de todas las transcripciones del proyecto ("" si no hay ninguna)."""
    docs = _documentos(carpeta_proyecto)
    if not docs:
        return ""
    ln = leer_json(os.path.join(carpeta_ia(carpeta_proyecto), "linea.json")) or {}
    pie = (f"Línea de salida actual: {float(ln.get('dur') or 0):.1f} s, {len(ln.get('tomas') or [])} tomas, "
           f"{len(ln.get('palabras') or [])} palabras (ia/linea.json)") if ln.get("tomas") else ""
    total = sum(len(d.get("palabras") or []) for _a, d in docs) or 1
    for cada, recorte in ((5, None), (10, None), (20, None), (20, 1.0)):
        partes = [CABECERA]
        presup = max_chars - len(CABECERA) - len(pie) - 200
        for alias, doc in docs:
            n = len(doc.get("palabras") or [])
            maxp = None
            if recorte is not None:
                # ~7 caracteres por palabra con marcas: cada medio se lleva su parte del presupuesto
                maxp = max(10, int(presup * (n / total) / 7.2))
            lineas, _ = _medio(doc, alias, cada, maxp)
            partes += lineas
        if pie:
            partes.append(pie)
        txt = "\n".join(partes)
        if len(txt) <= max_chars:
            return txt
    return txt[:max_chars - 1] + "…"


def contar(texto: str) -> dict:
    """{"caracteres", "palabras"} de un texto (para medir el presupuesto)."""
    return {"caracteres": len(texto), "palabras": len([w for w in texto.split() if norm(w)])}
