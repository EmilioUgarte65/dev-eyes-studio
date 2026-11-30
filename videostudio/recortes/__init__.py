# -*- coding: utf-8 -*-
"""Recortes de persona en video (paquete H): máscaras por cuadro para «texto detrás», freeze tipo sticker y PiP.

API fija del contrato (§3 H):
    validar(spec, donde) -> list[str]                                      # toma.cuadro.persona
    preparar(ruta, ss, dur_src, fps, cache_dir, *, calidad="video") -> dict  # índice deveyes-mascaras/1 (cacheado)
    mascara(indice, t_fuente) -> np.ndarray                                # float32 H×W 0..1, coordenadas de FUENTE
    sticker(img_u8, mascara, estilo) -> np.ndarray                         # RGBA premultiplicado (contorno, sombra, giro)
Extras: `mascara_cuadro`, `huella`, `freeze`, `componer_freeze`, `fondo_freeze`, `recorte`, `ocultar_tras_persona`,
`pip`, `disponible`.

    from videostudio import recortes
    idx = recortes.preparar("media/entrevista.mp4", ss=0.37, dur_src=8.0, fps=30, cache_dir=cache.raiz)
    m = recortes.mascara(idx, 2.5)                          # float32 (alto × ancho de la máscara), 0..1
    capa_detras = recortes.ocultar_tras_persona(capa, m_salida)          # m_salida = m proyectada con la cámara
    fz = recortes.freeze("media/entrevista.mp4", 5.03, cache.raiz)       # máscara en alta de UN cuadro
    cuadro = recortes.componer_freeze(img_u8, recortes.mascara(fz, 5.03), {"contorno": 10, "giro": -4}, t_local=0.1)

`deveyes-mascaras/1`: carpeta `<caché>/recortes/<clave>/` con `m_%06d.png` (gris 8 bits; lado corto ≤ 720 en «video»,
≤ 1080 en «alta») + `indice.json` `{"formato","ruta","ss","dur","fps","n","ancho","alto","metodo","calidad",
"cuadros":{"<j>":"m_000123.png"},"fuente":[W,H],"j0","j1","paso","clave","medidas","avisos"}`. `j` = número de
cuadro DECODIFICADO de la fuente (base 0, pts = j/fps). t → j = floor(t·fps + 0.001) (el cuadro que se ve en t).

Sin modelo (sin red, sin mediapipe) o sin archivo: índice vacío (`n = 0`, `metodo = "ninguno"`) con aviso; `mascara`
da ceros (nadie delante: `detras_persona` se ve como `delante`) y `sticker(img, None)` el cuadro opaco.
"""
from __future__ import annotations

import bisect
import functools
import json
import math
import os
import shutil
import threading
import time

import numpy as np

from .esquema import validar
from .sticker import componer_freeze, fondo_freeze, ocultar_tras_persona, pip, recorte, sticker
from videostudio import legado as _legado

FORMATO_INDICE = "deveyes-mascaras/1"
VERSION_RECORTES = "h1.1"
MARGEN = 3              # cuadros extra a cada lado del tramo (mapeos ±1 y filtros)
CALENTAR = 4            # cuadros previos que alimentan el filtro temporal y se tiran
MAX_ALTA = 12           # cuadros máximos en calidad «alta» (es ~1–3 s por cuadro)
METODO_VIDEO = "mediapipe-selfie + flujo DIS (2 etapas) + guided filter a color + subida guiada"
METODO_ALTA = "mediapipe-multiclase (cuerpo + cabeza ampliada) + guided filter a color + limpieza"

__all__ = ["validar", "preparar", "mascara", "mascara_cuadro", "sticker", "huella", "freeze", "componer_freeze",
           "fondo_freeze", "recorte", "ocultar_tras_persona", "pip", "disponible", "FORMATO_INDICE",
           "VERSION_RECORTES"]


def disponible() -> bool:
    """¿Hay mediapipe y modelo de selfie (o se puede bajar)?"""
    from . import modelos
    return modelos.disponible("selfie")


def _vacio(ruta, ss, dur, fps, calidad, aviso) -> dict:
    return {"formato": FORMATO_INDICE, "version": VERSION_RECORTES, "ruta": ruta, "ss": float(ss),
            "dur": float(dur), "fps": float(fps or 0), "n": 0, "ancho": 0, "alto": 0, "metodo": "ninguno",
            "calidad": calidad, "cuadros": {}, "carpeta": None, "clave": None, "avisos": [aviso]}


def _comprobar():
    try:
        from videostudio.engine import procesos
        procesos.comprobar()
    except ImportError:  # pragma: no cover
        return


def _escribir_json(ruta: str, d: dict):
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, ruta)


def _leer_indice(carpeta: str) -> dict | None:
    p = os.path.join(carpeta, "indice.json")
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    if _legado.formato(d.get("formato")) != FORMATO_INDICE:
        return None
    d["carpeta"] = carpeta
    return d


def _candado(carpeta: str, espera_max: float = 1800.0):
    """Candado entre procesos (archivo O_EXCL). Devuelve el índice si otro proceso lo terminó mientras se esperaba,
    o la ruta del candado (lo tenemos nosotros)."""
    lock = carpeta + ".lock"
    t0 = time.time()
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            return lock
        except FileExistsError:
            idx = _leer_indice(carpeta)
            if idx:
                return idx
            try:
                viejo = time.time() - os.path.getmtime(lock) > espera_max
            except OSError:
                viejo = False
            if viejo or time.time() - t0 > espera_max:
                try:
                    os.remove(lock)
                except OSError:
                    time.sleep(0.2)
                continue
            _comprobar()
            time.sleep(0.25)


def _rango(info: dict, ss: float, dur: float, calidad: str) -> tuple[int, int]:
    fps = info["fps"]
    n = max(1, int(info.get("n_cuadros") or 0)) if info.get("n_cuadros") else 10 ** 9
    ja = int(math.floor(max(0.0, ss) * fps + 1e-3))
    jb = int(math.floor(max(0.0, ss + max(0.0, dur)) * fps + 1e-3))
    if calidad == "video":
        ja, jb = ja - MARGEN, jb + MARGEN
    ja = max(0, min(ja, n - 1))
    jb = max(ja, min(jb, n - 1))
    return ja, jb


def preparar(ruta: str, ss: float, dur_src: float, fps: float, cache_dir: str, *, calidad: str = "video",
             progreso=None) -> dict:
    """Máscaras de la persona en [ss, ss+dur_src] de la fuente (s de FUENTE), cacheadas por contenido.
    `fps` = fps de salida: si la fuente tiene ≥ 1.5× más (60 → 30) se calcula 1 de cada `paso` cuadros y `mascara`
    mezcla vecinos. `calidad`: «video» (rápida y estable) o «alta» (matting por cuadro, ≤ 12 cuadros: freeze).
    `progreso(frac, texto)` opcional. Llamar UNA vez por toma en el proceso padre y pasar el índice a los
    trabajadores (dos procesos con la misma clave se esperan con un candado; no se calcula dos veces)."""
    from videostudio.engine.cache import clave as _clave, id_archivo
    from . import lector, modelos, video
    if calidad not in ("video", "alta"):
        raise ValueError("calidad: «video» o «alta»")
    if not ruta or not os.path.isfile(ruta):
        return _vacio(ruta, ss, dur_src, fps, calidad, f"recortes: no existe la fuente {ruta!r}")
    if not modelos.disponible("selfie"):
        return _vacio(ruta, ss, dur_src, fps, calidad,
                      "recortes: sin mediapipe o sin modelo de selfie (sin red): detras_persona → delante; "
                      "freeze sin recorte")
    info = lector.sondear(ruta)
    j0, j1 = _rango(info, float(ss), float(dur_src), calidad)
    paso = 1
    if calidad == "video" and fps and info["fps"] >= 1.5 * float(fps):
        paso = max(1, int(round(info["fps"] / float(fps))))
    avisos = []
    if calidad == "alta" and j1 - j0 + 1 > MAX_ALTA:
        avisos.append(f"recortes: calidad «alta» es para ≤ {MAX_ALTA} cuadros (freeze); el tramo de "
                      f"{j1 - j0 + 1} cuadros va en «video»")
        calidad = "video"
        j0, j1 = _rango(info, float(ss), float(dur_src), calidad)
    wh = video.tam_mascara(info["ancho"], info["alto"], 720 if calidad == "video" else 1080)
    k = _clave("recortes", VERSION_RECORTES, id_archivo(ruta), j0, j1, paso, calidad, list(wh),
               round(info["fps"], 6))
    raiz = os.path.join(os.path.abspath(cache_dir), "recortes")
    os.makedirs(raiz, exist_ok=True)
    carpeta = os.path.join(raiz, k)
    idx = _leer_indice(carpeta)
    if idx:
        return idx
    lock = _candado(carpeta)
    if isinstance(lock, dict):
        return lock
    tmp = carpeta + f".tmp{os.getpid()}"
    try:
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp)
        if calidad == "video":
            cuadros, medidas = _calcular_video(ruta, info, j0, j1, paso, wh, tmp, progreso)
            metodo = METODO_VIDEO
        else:
            cuadros, medidas = _calcular_alta(ruta, info, j0, j1, wh, tmp, cache_dir, progreso)
            metodo = METODO_ALTA
        d = {"formato": FORMATO_INDICE, "version": VERSION_RECORTES, "ruta": os.path.abspath(ruta),
             "ss": float(ss), "dur": float(dur_src), "fps": float(info["fps"]), "fps_salida": float(fps or 0),
             "n": len(cuadros), "ancho": wh[0], "alto": wh[1], "fuente": [info["ancho"], info["alto"]],
             "j0": j0, "j1": j1, "paso": paso, "metodo": metodo, "calidad": calidad, "clave": k,
             "cuadros": cuadros, "medidas": medidas, "avisos": avisos}
        _escribir_json(os.path.join(tmp, "indice.json"), d)
        try:
            os.replace(tmp, carpeta)
        except OSError:                       # otro proceso lo publicó primero: vale el suyo
            shutil.rmtree(tmp, ignore_errors=True)
        return _leer_indice(carpeta) or dict(d, carpeta=carpeta)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        try:
            os.remove(lock)
        except OSError:
            lock = None


def _calcular_video(ruta, info, j0, j1, paso, wh, carpeta, progreso):
    import cv2
    from concurrent.futures import ThreadPoolExecutor
    from . import lector, video
    proc = video.Procesador(wh)
    cuadros: dict[str, str] = {}
    futs = []
    tiempos = []
    dif, prev = [], None
    total = max(1, j1 - j0 + 1)
    inicio = max(0, j0 - CALENTAR * paso)
    t_ini = time.perf_counter()
    try:
        with ThreadPoolExecutor(max_workers=2) as ex:
            for j, rgb in lector.leer(ruta, inicio, j1, info["fps"], wh):
                if (j - inicio) % 12 == 0:
                    _comprobar()
                    if progreso and j >= j0:
                        progreso(min(1.0, (j - j0) / total), f"recortes {j - j0}/{total}")
                if (j - j0) % paso:
                    continue
                t = time.perf_counter()
                u8 = proc.paso_u8(rgb)
                tiempos.append(time.perf_counter() - t)
                if j < j0:
                    continue
                chico = u8[::4, ::4].astype(np.float32)
                if prev is not None:
                    dif.append(float(np.abs(chico - prev).mean()) / 255.0)
                prev = chico
                nombre = f"m_{j:06d}.png"
                cuadros[str(j)] = nombre
                futs.append(ex.submit(cv2.imwrite, os.path.join(carpeta, nombre), u8,
                                      [cv2.IMWRITE_PNG_COMPRESSION, 1]))
            for f in futs:
                if not f.result():
                    raise RuntimeError("recortes: no se pudo escribir una máscara (¿disco lleno?)")
    finally:
        proc.cerrar()
    ms = np.array(tiempos[2:] or tiempos or [0.0]) * 1000
    medidas = {"ms_cuadro_p50": round(float(np.median(ms)), 1), "ms_cuadro_p95": round(float(np.percentile(ms, 95)), 1),
               "cs_total": round(len(cuadros) / max(1e-6, time.perf_counter() - t_ini), 1),
               "parpadeo_cuadro_media": round(float(np.mean(dif)), 5) if dif else 0.0}
    return cuadros, medidas


def _calcular_alta(ruta, info, j0, j1, wh, carpeta, cache_dir, progreso):
    import cv2
    from . import lector, matting
    from .modelos import Segmentador
    cuadros, medidas = {}, {"cuadros": {}}
    with Segmentador("selfie") as selfie:
        try:
            multi = Segmentador("multiclase")
        except RuntimeError:
            multi = None
        try:
            for j, rgb in lector.leer(ruta, j0, j1, info["fps"], wh):
                _comprobar()
                if progreso:
                    progreso((j - j0) / max(1, j1 - j0 + 1), f"recorte en alta {j}")
                inf: dict = {}
                a = matting.mascara_alta(rgb, selfie=selfie, multiclase=multi, cache_dir=cache_dir, info=inf)
                nombre = f"m_{j:06d}.png"
                if not cv2.imwrite(os.path.join(carpeta, nombre), np.clip(a * 255 + 0.5, 0, 255).astype(np.uint8),
                                   [cv2.IMWRITE_PNG_COMPRESSION, 3]):
                    raise RuntimeError("recortes: no se pudo escribir la máscara en alta (¿disco lleno?)")
                cuadros[str(j)] = nombre
                medidas["cuadros"][str(j)] = inf
        finally:
            if multi:
                multi.cerrar()
    return cuadros, medidas


# --------------------------------------------------------------------------------------------- lectura
_lru_lock = threading.Lock()


@functools.lru_cache(maxsize=24)
def _leer_png(ruta: str) -> np.ndarray | None:
    import cv2
    m = cv2.imread(ruta, cv2.IMREAD_GRAYSCALE)
    if m is not None:
        m.setflags(write=False)
    return m


def _llaves(indice: dict) -> list[int]:
    ks = indice.get("_ks")
    if ks is None or len(ks) != len(indice.get("cuadros") or {}):
        ks = sorted(int(x) for x in (indice.get("cuadros") or {}))
        indice["_ks"] = ks
    return ks


def _ceros(indice: dict, tam) -> np.ndarray | None:
    if tam:
        return np.zeros((int(tam[1]), int(tam[0])), np.float32)
    if indice and indice.get("ancho") and indice.get("alto"):
        return np.zeros((int(indice["alto"]), int(indice["ancho"])), np.float32)
    return None


def _cargar(indice: dict, j: int) -> np.ndarray | None:
    nombre = indice["cuadros"].get(str(j))
    if not nombre or not indice.get("carpeta"):
        return None
    with _lru_lock:
        return _leer_png(os.path.join(indice["carpeta"], nombre))


def mascara_cuadro(indice: dict, j: int, *, tam=None) -> np.ndarray | None:
    """Máscara del cuadro de fuente `j` (float32 0..1). Si ese cuadro no se calculó, mezcla lineal de los vecinos
    calculados; fuera del tramo, la del extremo. `tam` = (ancho, alto) para escalarla."""
    import cv2
    ks = _llaves(indice) if indice else []
    if not ks:
        return _ceros(indice, tam)
    j = int(j)
    i = bisect.bisect_left(ks, j)
    if i < len(ks) and ks[i] == j:
        u8 = _cargar(indice, j)
        m = u8.astype(np.float32) * (1.0 / 255.0) if u8 is not None else None
    elif i == 0 or i >= len(ks):
        u8 = _cargar(indice, ks[0] if i == 0 else ks[-1])
        m = u8.astype(np.float32) * (1.0 / 255.0) if u8 is not None else None
    else:
        a, b = ks[i - 1], ks[i]
        ua, ub = _cargar(indice, a), _cargar(indice, b)
        if ua is None or ub is None:
            m = None
        else:
            w = (j - a) / float(b - a)
            m = (ua.astype(np.float32) * (1 - w) + ub.astype(np.float32) * w) * (1.0 / 255.0)
    if m is None:
        return _ceros(indice, tam)
    if tam and (m.shape[1], m.shape[0]) != (int(tam[0]), int(tam[1])):
        m = cv2.resize(m, (int(tam[0]), int(tam[1])), interpolation=cv2.INTER_LINEAR)
    return m


def mascara(indice: dict, t_fuente: float, *, tam=None) -> np.ndarray | None:
    """Máscara float32 (alto × ancho del índice, o `tam`) 0..1 en coordenadas de FUENTE para el tiempo de fuente
    `t_fuente` (s). Índice vacío → ceros (o None si no se sabe el tamaño)."""
    if not indice or not indice.get("cuadros"):
        return _ceros(indice, tam)
    j = int(math.floor(float(t_fuente) * float(indice["fps"]) + 1e-3))
    return mascara_cuadro(indice, j, tam=tam)


def huella(indice: dict) -> list:
    """Lo que identifica al índice para la clave de caché de la toma."""
    if not indice:
        return [FORMATO_INDICE, VERSION_RECORTES, None]
    return [FORMATO_INDICE, VERSION_RECORTES, indice.get("metodo"), indice.get("clave")]


def freeze(ruta: str, t_fuente: float, cache_dir: str, *, progreso=None) -> dict:
    """Índice con la máscara en ALTA del cuadro que se ve en `t_fuente` (para un freeze)."""
    return preparar(ruta, float(t_fuente), 0.0, 0.0, cache_dir, calidad="alta", progreso=progreso)
