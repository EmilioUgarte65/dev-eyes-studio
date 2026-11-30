# -*- coding: utf-8 -*-
"""Etapas de análisis de CONTENIDO (locales y con caché por medio y etapa), usadas por los perfiles.

    vision    embeddings CLIP de 1 cuadro por segundo (se guardan en .npy; las etiquetas de cada perfil se
              calculan después sin volver a decodificar, así cambiar de perfil no re-analiza)
    ocr       texto en pantalla (RapidOCR) en cuadros espaciados y sin repetir pantallas iguales
    caras     caras y su tamaño (YuNet de OpenCV; respaldo Haar)
    voz       transcripción con faster-whisper (palabras y tiempos), muletillas, silencios y mejores frases
    ambiente  picos de energía y aplausos probables (energía y planitud espectral del audio)
    cursor    cursor y clics en grabaciones de pantalla (tutoriales), 5 cuadros/s en gris
    pose      gestos con RTMPose (levantar la mano, aplaudir, saltar, señalar); solo si una regla lo pide

Las tres primeras comparten UNA decodificación (ffmpeg a 1 cuadro/s). Cada etapa se cachea en
<carpeta>/.cache_analisis/cont_<clave>_<etapa>_<params>.json; la clave es ruta+tamaño+mtime (no depende del
perfil ni del id A/B), así que un cambio de tipo de video solo calcula las etapas que falten.
"""
from __future__ import annotations

import hashlib
import json
import os
import time

VISUALES = ("vision", "ocr", "caras")
TODAS = VISUALES + ("voz", "ambiente", "cursor", "pose")

PARAMS = {
    "vision": {"v": 1, "fps": 1.0, "modelo": "ViT-B-32", "pesos": "laion2b_s34b_b79k"},
    "ocr": {"v": 1, "fps": 1.0, "ancho": 800, "cada_min": 1.0, "cada_max": 15.0, "sim": 0.9, "por_min": 8, "rafaga": 4, "tras_corte": True,
            "conf_min": 0.6},
    "caras": {"v": 1, "cada": 2.0, "ancho": 640},
    "voz": {"v": 2, "modelo": "small", "idioma": "es", "silencio_min": 0.7},
    "ambiente": {"v": 2, "hop": 0.25},
    "cursor": {"v": 1, "fps": 5.0, "ancho": 640},
    "pose": {"v": 1, "fps": 5.0, "max_lado": 640},
}


def params_etapa(etapa: str, carpeta: str | None = None) -> dict:
    p = dict(PARAMS[etapa])
    if etapa == "ocr":
        from .ocr import motor_efectivo
        p["motor"] = motor_efectivo() or "ninguno"
    if etapa == "voz":
        p["modelo"] = os.environ.get("DEVEYES_WHISPER_MODELO", p["modelo"])
        from .. import vocabulario   # cambiar el vocabulario recalcula la etapa (whisper sigue en su caché)
        p["vocabulario"] = vocabulario.huella(vocabulario.cargar(carpeta))
    return p


def clave_archivo(ruta: str) -> str:
    st = os.stat(ruta)
    return hashlib.sha1(f"{os.path.abspath(ruta).lower()}|{st.st_size}|{st.st_mtime_ns}".encode("utf-8")).hexdigest()


def ruta_cache(carpeta: str, clave: str, etapa: str, ext: str = ".json") -> str:
    h = hashlib.sha1(json.dumps(params_etapa(etapa, carpeta), sort_keys=True).encode()).hexdigest()[:8]
    return os.path.join(carpeta, ".cache_analisis", f"cont_{clave[:16]}_{etapa}_{h}{ext}")


def _leer_cache(carpeta: str, clave: str, etapa: str) -> dict | None:
    f = ruta_cache(carpeta, clave, etapa)
    if not os.path.isfile(f):
        return None
    try:
        with open(f, encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        return None
    if etapa == "vision" and not os.path.isfile(d.get("emb") or ""):
        return None
    return d


def _guardar_cache(carpeta: str, clave: str, etapa: str, d: dict):
    f = ruta_cache(carpeta, clave, etapa)
    os.makedirs(os.path.dirname(f), exist_ok=True)
    with open(f + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False)
    os.replace(f + ".tmp", f)


def analizar_contenido(medio: dict, etapas: list[str] | tuple, carpeta: str, log=print,
                       progreso=None, usar_cache: bool = True) -> dict:
    """Corre (o lee de caché) las `etapas` para un video del análisis base. Devuelve
    {"etapas": {nombre: resultado}, "tiempos_s": {...}, "desde_cache": [...], "avisos": [...]}."""
    ruta = medio["ruta"]
    clave = clave_archivo(ruta)
    out, tiempos, cache, avisos = {}, {}, [], []
    faltan = []
    for e in etapas:
        d = _leer_cache(carpeta, clave, e) if usar_cache else None
        if d is not None:
            out[e] = d
            cache.append(e)
        else:
            faltan.append(e)
    vis = [e for e in faltan if e in VISUALES]
    if vis:
        from .pasada_visual import pasada_visual
        emb_previo = out.get("vision")
        r = pasada_visual(medio, vis, carpeta, clave, emb_previo, log=log, progreso=progreso)
        for e in vis:
            if e in r:
                out[e] = r[e]
                tiempos[e] = r[e].get("tiempo_s")
                _guardar_cache(carpeta, clave, e, r[e])
            elif r.get("avisos", {}).get(e):
                avisos.append(r["avisos"][e])
    if "voz" in faltan:
        t0 = time.perf_counter()
        try:
            from .voz import analizar_voz
            out["voz"] = analizar_voz(ruta, medio.get("dur") or 0, params_etapa("voz", carpeta), log=log,
                                      carpeta=carpeta)
            out["voz"]["tiempo_s"] = tiempos["voz"] = round(time.perf_counter() - t0, 2)
            _guardar_cache(carpeta, clave, "voz", out["voz"])
        except Exception as ex:  # sin whisper o sin audio: el perfil sigue con lo demás
            avisos.append(f"voz: {str(ex)[:160]}")
    if "ambiente" in faltan:
        t0 = time.perf_counter()
        try:
            from .ambiente import analizar_ambiente
            out["ambiente"] = analizar_ambiente(ruta, params_etapa("ambiente"))
            out["ambiente"]["tiempo_s"] = tiempos["ambiente"] = round(time.perf_counter() - t0, 2)
            _guardar_cache(carpeta, clave, "ambiente", out["ambiente"])
        except Exception as ex:
            avisos.append(f"ambiente: {str(ex)[:160]}")
    for nombre, modulo, fn in (("cursor", "cursor", "analizar_cursor"), ("pose", "pose", "analizar_pose")):
        if nombre not in faltan:
            continue
        t0 = time.perf_counter()
        try:
            import importlib
            f = getattr(importlib.import_module(f".{modulo}", __name__), fn)
            out[nombre] = f(medio, params_etapa(nombre), log=log)
            tiempos[nombre] = round(time.perf_counter() - t0, 2)
            _guardar_cache(carpeta, clave, nombre, out[nombre])
        except Exception as ex:  # noqa: BLE001  (sin rtmlib, sin ffmpeg...): el perfil sigue con lo demás
            avisos.append(f"{nombre}: {str(ex)[:160]}")
    return {"etapas": out, "tiempos_s": tiempos, "desde_cache": cache, "avisos": avisos}
