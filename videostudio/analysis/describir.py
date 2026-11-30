# -*- coding: utf-8 -*-
"""OPCIONAL (apagado por defecto): la IA describe un mosaico pequeño de cada tramo DUDOSO del mapa ("?", confianza
baja de CLIP), con tope de mosaicos y de tokens por análisis.

    $DEVEYES_DESCRIBIR_MOSAICOS = 1      lo enciende (o describir_dudosos(...) a mano)
    $DEVEYES_DESCRIBIR_MAX = 4           máximo de mosaicos por análisis
    $DEVEYES_DESCRIBIR_TOKENS = 6000     tope de tokens (entrada + salida) por análisis
Mosaico: 2x2 cuadros del tramo a 320 px (~45 KB, del orden de 500-700 tokens de imagen). Proveedor: el de la tarea
"describir" (brain.proveedores). Resultado en el tramo: "desc" y, si la IA reconoce una etiqueta del perfil o dice
que hay que evitarlo, "etq"/"clase"; la línea del mapa queda «… = descripción» sin el "?".
"""
from __future__ import annotations

import os
import subprocess

ESQUEMA = {"type": "object", "required": ["desc"], "properties": {
    "desc": {"type": "string", "maxLength": 120}, "etiqueta": {"type": ["string", "null"]},
    "evitar": {"type": "boolean"}}}
SISTEMA = ("Describes cuadros de video para un editor. Responde SOLO JSON: {\"desc\": \"qué se ve en <= 12 palabras, "
           "español\", \"etiqueta\": una de la lista o null, \"evitar\": true si es anuncio, pantalla de carga, "
           "negro, borroso o sin contenido}.")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def activo() -> bool:
    return (os.environ.get("DEVEYES_DESCRIBIR_MOSAICOS") or "").strip() in ("1", "si", "sí", "true")


def mosaico(ruta: str, t0: float, t1: float, salida: str, lado: int = 320) -> str:
    """2x2 cuadros repartidos en [t0, t1] (ffmpeg con búsqueda rápida) -> JPG."""
    import io

    from PIL import Image
    from .ffutil import _exe
    celdas = []
    for k in range(4):
        t = t0 + (t1 - t0) * (k + 0.5) / 4
        p = subprocess.run([_exe("ffmpeg"), "-v", "error", "-nostdin", "-ss", f"{t:.2f}", "-i", ruta, "-frames:v", "1",
                            "-vf", f"scale={lado}:-2", "-f", "image2pipe", "-vcodec", "png", "-"],
                           capture_output=True, creationflags=_NO_WINDOW)
        if p.returncode == 0 and p.stdout:
            celdas.append(Image.open(io.BytesIO(p.stdout)).convert("RGB"))
    if not celdas:
        raise ValueError("no se pudieron leer cuadros del tramo")
    w, h = celdas[0].size
    hoja = Image.new("RGB", (w * 2, h * 2), (16, 16, 16))
    for k, c in enumerate(celdas):
        hoja.paste(c.resize((w, h)), ((k % 2) * w, (k // 2) * h))
    os.makedirs(os.path.dirname(salida), exist_ok=True)
    hoja.save(salida, "JPEG", quality=70, optimize=True)
    return salida


def describir_dudosos(res: dict, carpeta: str, maximo: int | None = None, max_tokens: int | None = None,
                      llamar=None, log=print) -> dict:
    """Describe hasta `maximo` tramos dudosos de `res` (salida de analysis.analizar con perfil). Devuelve
    {"descritos", "tokens", "omitidos"} y lo deja en res["describir"]. `llamar(prompt, imagen) -> {json, uso}`
    sirve para pruebas; por defecto usa brain.proveedores.ejecutar(tarea="describir")."""
    from .perfiles import perfil_de
    p = perfil_de(res.get("perfil"))
    if p is None:
        return {"descritos": 0, "tokens": 0, "omitidos": 0}
    maximo = int(os.environ.get("DEVEYES_DESCRIBIR_MAX") or 4) if maximo is None else maximo
    max_tokens = int(os.environ.get("DEVEYES_DESCRIBIR_TOKENS") or 6000) if max_tokens is None else max_tokens
    etiquetas = [e.id for e in p.etiquetas]
    dudosos = []
    for m in res.get("medios", []):
        c = m.get("contenido") or {}
        for r in c.get("tramos") or []:
            if r.get("conf", 1) < p.conf_dudosa and r.get("fuente") == "clip" and r.get("clase") != "evitar":
                dudosos.append((r["t1"] - r["t0"], m, r))
    dudosos.sort(key=lambda x: -x[0])     # primero los más largos (los que más pesan en el video)
    tokens, hechos = 0, 0
    for _d, m, r in dudosos:
        if hechos >= maximo or tokens >= max_tokens:
            break
        img = os.path.join(carpeta, "mosaicos", f"dudoso_{m['id']}_{int(r['t0'])}.jpg")
        try:
            mosaico(m["ruta"], r["t0"], r["t1"], img)
        except Exception as e:  # noqa: BLE001
            log(f"  aviso: mosaico {m['id']} {r['t0']:.0f}: {e}")
            continue
        prompt = (f"Tipo de video: {p.nombre}. Etiquetas posibles: {', '.join(etiquetas)}. Cuatro cuadros del tramo "
                  f"{r['t0']:.0f}-{r['t1']:.0f} s (la detección automática dudó: «{r['etq']}»).")
        if llamar is not None:
            out = llamar(prompt, img)
        else:
            from videostudio.brain import proveedores
            out = proveedores.ejecutar(prompt, tarea="describir", proyecto=carpeta, archivos_adjuntos=[img],
                                       schema=ESQUEMA, sistema=SISTEMA, esfuerzo="low", timeout=180,
                                       etiqueta="describir_mosaico")
        u = out.get("uso") or {}
        tokens += sum(int(u.get(k) or 0) for k in ("entrada", "salida", "cache_lectura", "cache_escritura"))
        j = out.get("json") or {}
        if not j.get("desc"):
            continue
        hechos += 1
        viejo = f"{r['t0']:.0f}-{r['t1']:.0f} {r['etq']}"
        r["desc"] = str(j["desc"])[:120]
        if j.get("etiqueta") in etiquetas:
            r["etq"], r["clase"] = j["etiqueta"], p.clase(j["etiqueta"])
        if j.get("evitar"):
            r["clase"] = "evitar"
        lineas = (m.get("contenido") or {}).get("lineas") or []
        for k, ln in enumerate(lineas):
            if ln.startswith(viejo):
                base = ln[:-2] if ln.endswith(" ?") else ln
                base = base.replace(viejo, f"{r['t0']:.0f}-{r['t1']:.0f} {r['etq']}", 1)
                lineas[k] = base + f" = «{r['desc']}»" + (" EVITAR" if r["clase"] == "evitar" and "EVITAR" not in base else "")
                break
    info = {"descritos": hechos, "tokens": tokens, "omitidos": max(0, len(dudosos) - hechos), "max": maximo,
            "max_tokens": max_tokens}
    res["describir"] = info
    log(f"  tramos dudosos descritos por la IA: {hechos} ({tokens} tokens)")
    return info
