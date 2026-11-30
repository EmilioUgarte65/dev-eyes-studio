# -*- coding: utf-8 -*-
"""Perfiles de análisis por TIPO DE VIDEO (brief.tipo_video).

    from videostudio.analysis.perfiles import perfil_de, plantilla_de, familia_de, CHIPS
    analizar(rutas, salida, perfil="videojuego")      # videostudio.analysis.analizar
    familia_de({"tipo_video": "entrevista"})           # -> "entrevista" (brain/prompts/plan_entrevista.md)
    familia_de({"tipo_video": "marketing"}, {"medios": []})   # sin metraje y sin duración -> "teaser"

Cada perfil (<perfil>.py) define PERFIL = base.Perfil(...): etapas, etiquetas con pesos y qué entrega al mapa.
Los tipos viejos del cuestionario (epico/comercial/ejecutivo) siguen valiendo: se traducen a un perfil.
Cada perfil apunta a una FAMILIA de plantilla del plan (`plantilla=`, 9-nov-2026, ronda 2): videojuego → epico,
marketing y otro → comercial, app → app, producto → producto, entrevista → entrevista, tutorial → tutorial,
educativo → explicativo, evento → evento, ejecutiva → ejecutivo, entretenimiento y redes → reel, memes → anuncio.
`familia_de(brief, analisis)` decide la plantilla final: brief.familia (si la IA la fijó) > «desde cero» (sin videos ni
fotos: teaser si es corto, explicativo si es largo) > la del perfil. La usan brain/planificador.py y pipeline/gusto.py.
"""
from __future__ import annotations

import time

from . import (app, educativo, ejecutiva, entretenimiento, entrevista, evento, marketing, memes, otro, producto,
               redes, tutorial, videojuego)
from .base import Etiqueta, Perfil, ReglaOCR

PERFILES: dict[str, Perfil] = {m.PERFIL.id: m.PERFIL for m in
                               (videojuego, marketing, app, producto, entrevista, tutorial, educativo, evento,
                                ejecutiva, entretenimiento, memes, redes, otro)}
LEGADO = {"epico": "videojuego", "comercial": "producto", "ejecutivo": "ejecutiva"}
CHIPS = [(p.id, p.chip) for p in PERFILES.values()]      # orden de los chips en la conversación

# familias de plantilla del plan (brain/prompts/plan_<familia>.md, vía brain.planificador.PLANTILLAS)
FAMILIAS = ("epico", "comercial", "ejecutivo", "app", "entrevista", "tutorial", "evento", "producto", "reel", "teaser",
            "explicativo", "anuncio")
# familias que necesitan metraje: sin videos ni fotos caen en una que compone desde cero (teaser o explicativo)
_CON_METRAJE = ("comercial", "producto", "anuncio", "reel", "evento", "entrevista", "tutorial")
TOPE_CORTO = 15.5   # s: hasta aquí, «desde cero» es un teaser; más largo, un explicativo

__all__ = ["PERFILES", "CHIPS", "LEGADO", "FAMILIAS", "Perfil", "Etiqueta", "ReglaOCR", "perfil_de", "plantilla_de",
           "familia_de", "hay_metraje", "aplicar_perfil"]


def perfil_de(tipo_video: str | None) -> Perfil | None:
    if not tipo_video:
        return None
    t = str(tipo_video).strip().lower()
    return PERFILES.get(LEGADO.get(t, t))


def plantilla_de(tipo_video: str | None) -> str:
    """Plantilla del plan (epico | comercial | ejecutivo | app) para un tipo de video nuevo o viejo."""
    t = str(tipo_video or "epico").strip().lower()
    if t in LEGADO:
        return t
    p = PERFILES.get(t)
    return p.plantilla if p else "epico"


def _ruta_norm(x) -> str:
    import os
    return os.path.normcase(os.path.abspath(str(x))) if x else ""


def hay_metraje(analisis: dict | None, cuestionario: dict | None = None) -> bool:
    """¿El análisis trae algún video o alguna imagen que no sea el logo? Acepta el análisis completo («medios») o el
    compacto para el LLM («videos», «imagenes»). Sin análisis (None) se supone que sí (no se cambia la familia)."""
    if not isinstance(analisis, dict):
        return True
    if analisis.get("videos"):
        return True
    logo = _ruta_norm((cuestionario or {}).get("logo"))
    for m in list(analisis.get("medios") or []) + list(analisis.get("imagenes") or []):
        if not isinstance(m, dict):
            continue
        tipo = m.get("tipo", "imagen")
        if tipo == "video":
            return True
        if tipo == "imagen" and m.get("id") != "logo" and m.get("rol") != "logo" and                 not (logo and _ruta_norm(m.get("ruta")) == logo):
            return True
    return False


def familia_de(cuestionario: dict | None, analisis: dict | None = None) -> str:
    """Familia de plantilla del plan para un brief (una de FAMILIAS). En orden: `brief.familia` si es válida (la fija
    la IA en la conversación cuando el tipo de video no basta, p. ej. un teaser de marketing); si el perfil necesita
    metraje y el análisis no trae videos ni fotos, «desde cero»: `teaser` (≤ 15.5 s o sin duración) o `explicativo`;
    si no, la del perfil (`plantilla_de`)."""
    c = cuestionario or {}
    f = str(c.get("familia") or "").strip().lower()
    if f in FAMILIAS:
        return f
    base = plantilla_de(c.get("tipo_video"))
    if base in _CON_METRAJE and analisis is not None and not hay_metraje(analisis, c):
        try:
            dur = float(c.get("duracion_s"))
        except (TypeError, ValueError):
            dur = None
        return "teaser" if dur is None or dur <= TOPE_CORTO else "explicativo"
    return base


def aplicar_perfil(res: dict, perfil: str | Perfil, carpeta: str, log=print, progreso=None,
                   usar_cache: bool = True) -> dict:
    """Corre las etapas del perfil sobre cada video de `res` (salida de analysis.analizar) y deja en cada medio
    `contenido` = {perfil, lineas, tramos, resumen, etapas, tiempos_s, avisos}. Anota los segmentos."""
    from videostudio.analysis.etapas import analizar_contenido
    p = perfil if isinstance(perfil, Perfil) else perfil_de(perfil)
    if p is None:
        return res
    vids = [m for m in res.get("medios", []) if m.get("tipo") == "video"]
    t0 = time.perf_counter()
    for k, m in enumerate(vids):
        def prog(f, det="", k=k, m=m):
            if progreso:
                progreso((k + f) / max(1, len(vids)), f"{m['id']}: {det}")
        log(f"[{m['id']}] contenido ({p.nombre}): {', '.join(p.etapas)}")
        c = analizar_contenido(m, p.etapas, carpeta, log=log, progreso=prog, usar_cache=usar_cache)
        r = p.aplicar(m, c)
        et = {}
        for nombre, d in c["etapas"].items():   # sin los arreglos grandes que ya están en caché
            if nombre == "voz":
                et[nombre] = {x: d.get(x) for x in ("idioma", "modelo", "segmentos", "palabras", "muletillas",
                                                     "silencios", "frases", "voz_s", "whisper_s", "tiempo_s")}
            elif nombre == "ocr":
                et[nombre] = {x: d.get(x) for x in ("motor", "fps", "n_ocr", "muestras", "tiempo_s", "s_por_min")}
            else:
                et[nombre] = {x: v for x, v in d.items() if x != "muestras" or nombre == "caras"}
        m["contenido"] = {"perfil": p.id, "lineas": r["lineas"], "tramos": r["tramos"], "resumen": r["resumen"],
                          "etapas": et, "tiempos_s": c["tiempos_s"], "desde_cache": c["desde_cache"],
                          "avisos": c["avisos"]}
        for a in c["avisos"]:
            log(f"  aviso: {a}")
    res["perfil"] = p.id
    res.setdefault("tiempos_contenido_s", {})["total"] = round(time.perf_counter() - t0, 2)
    return res
