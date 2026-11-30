# -*- coding: utf-8 -*-
"""Una sola decodificación (1 cuadro/s, 800 px de ancho, sin bordes negros) para las etapas visuales:
embeddings CLIP de cada cuadro, OCR solo cuando la pantalla cambia (y con tope por minuto) y caras cada 2 s."""
from __future__ import annotations

import time

import numpy as np

from .. import ffutil
from . import params_etapa, ruta_cache


def _tam(medio: dict, ancho: int) -> tuple[int, int, dict | None]:
    a = medio.get("analisis") or {}
    v = (medio.get("meta") or {}).get("video") or {}
    crop = a.get("crop")
    w, h = (crop["w"], crop["h"]) if crop else (v.get("w") or a.get("w") or 16, v.get("h") or a.get("h") or 9)
    ancho = min(ancho, int(w) // 2 * 2)
    return ancho, max(16, int(round(ancho * h / w / 2)) * 2), crop


def pasada_visual(medio: dict, etapas: list[str], carpeta: str, clave: str, vision_prev: dict | None = None,
                  log=print, progreso=None) -> dict:
    from . import vision as V
    pv, po, pc = params_etapa("vision"), params_etapa("ocr"), params_etapa("caras")
    fps = float(pv["fps"])
    dur = float(medio.get("dur") or 0)
    n_est = max(1, int(dur * fps) + 1)
    avisos = {}
    hacer_ocr = "ocr" in etapas
    hacer_caras = "caras" in etapas
    hacer_vis = "vision" in etapas
    embs_prev = None
    if vision_prev and not hacer_vis:
        try:
            embs_prev = np.load(vision_prev["emb"])
        except (OSError, ValueError, KeyError):
            embs_prev = None
    usar_clip = (hacer_vis or (hacer_ocr and embs_prev is None)) and V.disponible()
    if hacer_vis and not V.disponible():
        avisos["vision"] = "vision: falta open_clip_torch (pip install open_clip_torch); sin etiquetas visuales"
        hacer_vis = False
    if hacer_ocr:
        from . import ocr as O
        if not O.disponible(po["motor"]):
            avisos["ocr"] = f"ocr: falta el motor {po['motor']} (pip install rapidocr_onnxruntime)"
            hacer_ocr = False
    if hacer_caras:
        from . import caras as C
    if not (hacer_vis or hacer_ocr or hacer_caras):
        return {"avisos": avisos}

    ancho, alto, crop = _tam(medio, int(po["ancho"]))
    t0 = time.perf_counter()
    t_clip = t_ocr = t_caras = 0.0
    embs: list[np.ndarray] = []
    ocr_m, caras_m = [], []
    ult_emb, ult_t = None, -1e9
    bolsa = [float(po["rafaga"]), 0.0]      # [fichas, t de la última recarga]
    # 1 s después de cada corte de escena del análisis base (títulos de nivel, pantallas nuevas parecidas en CLIP)
    tras_corte = {int(c * fps) + 1 for c in ((medio.get("analisis") or {}).get("cortes") or [])} \
        if po.get("tras_corte") else set()
    ult_caras = -1e9
    # el OCR corre en otro hilo (GPU) mientras ffmpeg decodifica y CLIP embebe: se traslapan
    from concurrent.futures import ThreadPoolExecutor
    pool = ThreadPoolExecutor(max_workers=1) if hacer_ocr else None
    pend: list = []
    t_ocr_hilo = [0.0]

    def _leer(bgr):
        to = time.perf_counter()
        try:
            return O.leer(bgr, po["motor"], po["conf_min"])
        except Exception as ex:  # un cuadro raro no tumba la etapa
            avisos.setdefault("ocr_cuadro", str(ex)[:120])
            return []
        finally:
            t_ocr_hilo[0] += time.perf_counter() - to

    def _cosechar(p):
        ocr_m.append([p[0], p[1].result()])
    lote: list[tuple[int, np.ndarray]] = []
    if usar_clip:
        V.cargar(pv["modelo"], pv["pesos"])
        log(f"  contenido: CLIP en {V.cargar()[3]}")

    def procesar(lote):
        nonlocal t_clip, t_ocr, t_caras, ult_emb, ult_t, ult_caras
        if usar_clip:
            tc = time.perf_counter()
            e = V.embeber([V.a_cuadrado(np.ascontiguousarray(b[..., ::-1])) for _, b in lote])
            t_clip += time.perf_counter() - tc
            embs.extend(e)
        for k, (i, bgr) in enumerate(lote):
            t = i / fps
            if hacer_ocr:
                if usar_clip:
                    em = embs[i]
                elif embs_prev is not None and i < len(embs_prev):
                    em = embs_prev[i]
                else:   # sin CLIP: firma barata (miniatura gris normalizada) para detectar cambios de pantalla
                    import cv2
                    g = cv2.resize(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY), (32, 18), interpolation=cv2.INTER_AREA)
                    g = g.astype(np.float32).ravel()
                    g -= g.mean()
                    em = g / (np.linalg.norm(g) + 1e-6)
                sim = float(np.dot(em.astype(np.float32), ult_emb)) if (em is not None and ult_emb is not None) else 0.0
                # cubeta: hasta `rafaga` lecturas seguidas en cambios de pantalla, se rellena a por_min/60 por s;
                # además una lectura forzada si pasan cada_max s sin leer
                bolsa[0] = min(po["rafaga"], bolsa[0] + (t - bolsa[1]) * po["por_min"] / 60.0)
                bolsa[1] = t
                cambio = ((sim < po["sim"] or i in tras_corte) and t - ult_t >= po["cada_min"]
                          and bolsa[0] >= 1)
                if cambio or t - ult_t >= po["cada_max"]:
                    if cambio:
                        bolsa[0] -= 1
                    while len(pend) >= 6:   # no acumular cuadros en memoria
                        _cosechar(pend.pop(0))
                    pend.append((round(t, 1), pool.submit(_leer, bgr)))
                    ult_t = t
                    ult_emb = em.astype(np.float32) if em is not None else None
            if hacer_caras and t - ult_caras >= pc["cada"] - 1e-6:
                tf = time.perf_counter()
                f = pc["ancho"] / bgr.shape[1]
                import cv2
                peq = cv2.resize(bgr, (pc["ancho"], max(16, int(bgr.shape[0] * f)))) if f < 1 else bgr
                caras_m.append([round(t, 1), C.detectar(peq)])
                t_caras += time.perf_counter() - tf
                ult_caras = t

    n = 0
    for i, bgr in enumerate(ffutil.frames_bajos(medio["ruta"], ancho, fps, alto, crop)):
        lote.append((i, bgr.copy()))
        n = i + 1
        if len(lote) >= 32:
            procesar(lote)
            lote = []
            if progreso:
                progreso(min(0.99, n / n_est), f"{n}/{n_est} s")
            if n % 128 == 0:
                log(f"  contenido: {n}/{n_est} s ({time.perf_counter() - t0:.0f} s; OCR {len(ocr_m)} cuadros)")
    if lote:
        procesar(lote)
    te = time.perf_counter()
    for p in pend:
        _cosechar(p)
    ocr_m.sort(key=lambda x: x[0])
    if pool:
        pool.shutdown()
    t_espera = time.perf_counter() - te
    t_ocr = t_ocr_hilo[0]
    total = time.perf_counter() - t0
    t_dec = max(0.0, total - t_clip - t_caras - t_espera)   # el OCR va en paralelo (se reporta aparte)
    out = {"avisos": avisos}
    comun = {"fps": fps, "n": n, "decodificar_s": round(t_dec, 2), "pasada_s": round(total, 2)}
    if hacer_vis and usar_clip:
        f = ruta_cache(carpeta, clave, "vision", ".npy")
        arr = np.stack(embs).astype(np.float16) if embs else np.zeros((0, 512), np.float16)
        np.save(f, arr)
        out["vision"] = {**comun, "emb": f, "modelo": f"{pv['modelo']}/{pv['pesos']}",
                         "dispositivo": V.cargar()[3], "tiempo_s": round(t_clip, 2),
                         "s_por_min": round(t_clip / max(dur / 60, 1e-6), 2)}
    if hacer_ocr:
        out["ocr"] = {**comun, "motor": po["motor"], "muestras": ocr_m, "n_ocr": len(ocr_m),
                      "tiempo_s": round(t_ocr, 2), "s_por_min": round(t_ocr / max(dur / 60, 1e-6), 2)}
    if hacer_caras:
        out["caras"] = {**comun, "metodo": C.metodo(), "cada": pc["cada"], "muestras": caras_m,
                        "tiempo_s": round(t_caras, 2)}
    if usar_clip:
        V.liberar()
    if hacer_ocr:
        O.liberar()
    log(f"  contenido: {n} cuadros ({t_dec:.1f} s decodificar"
        + (f", CLIP {t_clip:.1f} s" if usar_clip else "") + (f", OCR {len(ocr_m)} cuadros {t_ocr:.1f} s" if hacer_ocr else "")
        + (f", caras {t_caras:.1f} s" if hacer_caras else "") + ")")
    return out
