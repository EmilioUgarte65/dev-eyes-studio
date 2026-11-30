"""Análisis local de medios (sin LLM) para Dev-eyes Studio.

Uso principal:
    from videostudio.analysis import analizar
    res = analizar([r"clip.mp4", r"musica.wav"], "proyecto/analisis.json")

Escribe `analisis.json` (completo, para el motor: incluye beats y downbeats) y
`analisis.llm.json` (compacto, para Claude). Cachea por (ruta, tamaño, mtime, versión, parámetros).
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import re
import string
import time

from . import ffutil
from .audio import PARAMS_AUDIO, analizar_audio
from .compacto import a_texto, compactar, tokens_aprox
from .mosaicos import generar_mosaicos
from .video import PARAMS_VIDEO, analizar_video, nivel_audio_por_segmento

VERSION = "de-analisis/1.0"
EXT_IMAGEN = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff"}
EXT_AUDIO = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wma", ".aif", ".aiff"}

__all__ = ["analizar", "analizar_medio", "compactar", "a_texto", "tokens_aprox", "VERSION"]


def _clave_cache(ruta: str, params: dict) -> str:
    st = os.stat(ruta)
    base = f"{os.path.abspath(ruta).lower()}|{st.st_size}|{st.st_mtime_ns}|{VERSION}|" \
           f"{json.dumps(params, sort_keys=True)}"
    return hashlib.sha1(base.encode("utf-8")).hexdigest()


def _slug(nombre: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "_", os.path.splitext(nombre)[0]).strip("_")
    return (s or "medio")[:32]


def _tipo(ruta: str, meta: dict) -> str:
    ext = os.path.splitext(ruta)[1].lower()
    if ext in EXT_IMAGEN:
        return "imagen"
    if ext in EXT_AUDIO or not meta.get("video"):
        return "audio" if meta.get("audio") else "desconocido"
    return "video"


def analizar_medio(ruta: str, id_medio: str, carpeta_salida: str, params_video: dict | None = None,
                   params_audio: dict | None = None, usar_cache: bool = True, log=print) -> dict:
    """Analiza un archivo (video, audio o imagen) y devuelve su entrada para `medios[]`."""
    ruta = os.path.abspath(ruta)
    if not os.path.isfile(ruta):
        raise FileNotFoundError(f"No existe el archivo: {ruta}")
    meta = ffutil.ffprobe(ruta)
    tipo = _tipo(ruta, meta)
    params = {"video": dict(PARAMS_VIDEO, **(params_video or {})),
              "audio": dict(PARAMS_AUDIO, **(params_audio or {})), "id": id_medio}
    clave = _clave_cache(ruta, params)
    dir_cache = os.path.join(carpeta_salida, ".cache_analisis")
    arch_cache = os.path.join(dir_cache, f"{clave}.json")
    if usar_cache and os.path.isfile(arch_cache):
        with open(arch_cache, encoding="utf-8") as f:
            entrada = json.load(f)
        mos = (entrada.get("analisis") or {}).get("mosaicos") or []
        if all(os.path.isfile(p) for p in mos):
            entrada["desde_cache"] = True
            log(f"[{id_medio}] {os.path.basename(ruta)}: desde caché")
            return entrada

    t0 = time.perf_counter()
    log(f"[{id_medio}] {os.path.basename(ruta)} ({tipo}, {meta['dur']:.1f} s)")
    entrada = {"id": id_medio, "ruta": ruta, "nombre": os.path.basename(ruta), "tipo": tipo,
               "dur": meta["dur"], "bytes": meta["bytes"], "meta": meta}
    if tipo == "video":
        res, minis = analizar_video(ruta, meta, params["video"], id_medio, log=log)
        if meta.get("audio"):
            try:
                nivel_audio_por_segmento(ruta, res["segmentos"])
            except ffutil.ErrorFFmpeg as e:
                log(f"  aviso: sin nivel de audio ({e})")
        t_m = time.perf_counter()
        prefijo = f"{id_medio}_{_slug(entrada['nombre'])}_{clave[:6]}"
        res["mosaicos"] = generar_mosaicos(res["segmentos"], minis,
                                           os.path.join(carpeta_salida, "mosaicos"), prefijo)
        res["tiempos_s"]["mosaicos"] = round(time.perf_counter() - t_m, 2)
        entrada["analisis"] = res
    elif tipo == "audio":
        # música original de VideoStudio (videostudio/musica_original): trae su rejilla EXACTA en
        # <pista>.beats.json (mismo esquema que analizar_audio + beat0/downbeat0); el análisis automático acierta el
        # bpm de esas pistas pero no la fase del compás. Misma regla que musica_original.ruta_beats (sin importar el
        # sintetizador aquí).
        base, ext = os.path.splitext(ruta)
        bj = (base if ext.lower() == ".wav" else ruta) + ".beats.json"
        rejilla = None
        if os.path.isfile(bj):
            try:
                with open(bj, encoding="utf-8") as f:
                    rejilla = json.load(f)
            except (OSError, ValueError) as e:
                log(f"  aviso: {os.path.basename(bj)} ilegible ({e}); se analiza el audio")
        if isinstance(rejilla, dict) and rejilla.get("beats"):
            entrada["analisis"] = rejilla
            log(f"  audio: rejilla exacta de {os.path.basename(bj)}")
        else:
            entrada["analisis"] = analizar_audio(ruta, meta, params["audio"], log=log)
    elif tipo == "imagen":
        v = meta.get("video") or {}
        entrada.update({"w": v.get("w"), "h": v.get("h")})
    entrada["tiempo_analisis_s"] = round(time.perf_counter() - t0, 2)
    entrada["clave_cache"] = clave
    os.makedirs(dir_cache, exist_ok=True)
    with open(arch_cache, "w", encoding="utf-8") as f:
        json.dump(entrada, f, ensure_ascii=False)
    return entrada


def _ids(rutas: list[str]) -> list[str]:
    """Videos: A, B, C...; audio: M1, M2...; imágenes: I1, I2..."""
    letras = iter(string.ascii_uppercase)
    n_m = n_i = 0
    out = []
    for r in rutas:
        ext = os.path.splitext(r)[1].lower()
        if ext in EXT_AUDIO:
            n_m += 1; out.append(f"M{n_m}")
        elif ext in EXT_IMAGEN:
            n_i += 1; out.append(f"I{n_i}")
        else:
            out.append(next(letras))
    return out


def _conservar_voz(salida: str, medios: list[dict]):
    """La voz (`medios[i].voz`, de `python -m videostudio.voz analisis`) no la calcula este análisis: si el
    analisis.json anterior la tenía para el MISMO archivo (ruta + bytes + clave de caché), se conserva."""
    if not os.path.isfile(salida):
        return
    try:
        with open(salida, encoding="utf-8") as f:
            previo = json.load(f)
    except (OSError, ValueError):
        return
    viejos = {os.path.normcase(m.get("ruta", "")): m for m in previo.get("medios", []) if m.get("voz")}
    for m in medios:
        v = viejos.get(os.path.normcase(m.get("ruta", "")))
        if v and not m.get("voz") and v.get("bytes") == m.get("bytes") and v.get("clave_cache") == m.get("clave_cache"):
            m["voz"] = v["voz"]


def analizar(rutas: list[str], salida: str, params_video: dict | None = None,
             params_audio: dict | None = None, usar_cache: bool = True, log=print,
             perfil: str | None = None, progreso=None) -> dict:
    """Analiza varios archivos y escribe `salida` (completo) y `<salida>.llm.json` (compacto).

    `perfil` (videojuego, producto, entrevista, tutorial, evento, ejecutiva, redes, otro; o el tipo_video viejo)
    agrega el análisis de CONTENIDO de ese perfil (analysis/perfiles) y su mapa para la IA. `progreso(frac,
    detalle)` recibe el avance (0-1)."""
    from .perfiles import perfil_de
    salida = os.path.abspath(salida)
    carpeta = os.path.dirname(salida)
    os.makedirs(carpeta, exist_ok=True)
    t0 = time.perf_counter()
    p = perfil_de(perfil)
    peso_base = 0.3 if p else 1.0
    medios = []
    for k, (r, i) in enumerate(zip(rutas, _ids(rutas))):
        if progreso:
            progreso(peso_base * k / max(1, len(rutas)), f"{i}: escenas y audio")
        medios.append(analizar_medio(r, i, carpeta, params_video, params_audio, usar_cache, log))
    _conservar_voz(salida, medios)
    res = {"version": VERSION, "generado": _dt.datetime.now().isoformat(timespec="seconds"),
           "carpeta_salida": carpeta, "medios": medios}
    if p:
        from .perfiles import aplicar_perfil
        aplicar_perfil(res, p, carpeta, log=log, usar_cache=usar_cache,
                       progreso=(lambda f, d: progreso(peso_base + (1 - peso_base) * f, d)) if progreso else None)
        from .describir import activo, describir_dudosos
        if activo():   # opcional y apagado por defecto: la IA describe mosaicos de los tramos dudosos (con tope)
            try:
                describir_dudosos(res, carpeta, log=log)
            except Exception as e:  # noqa: BLE001  (sin IA o sin tokens: el mapa queda como estaba)
                log(f"  aviso: no se pudieron describir los tramos dudosos: {str(e)[:160]}")
    res["tiempo_total_s"] = round(time.perf_counter() - t0, 2)
    with open(salida, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    comp = compactar(res)
    texto = a_texto(comp)
    ruta_llm = os.path.splitext(salida)[0] + ".llm.json"
    with open(ruta_llm, "w", encoding="utf-8") as f:
        f.write(texto)
    res["_salida_llm"] = ruta_llm
    res["_tokens_llm_aprox"] = tokens_aprox(texto)
    return res
