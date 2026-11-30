# -*- coding: utf-8 -*-
"""Captura de movimiento desde un VIDEO de referencia → clip de-anim del humanoide estándar.

1. `estimar_video`: RTMPose (rtmlib, ONNX Runtime; mismo modelo que el auto-rig) cuadro a cuadro. Sin detector: la
   caja del cuadro 0 es todo el cuadro y luego sigue a la persona (caja de los puntos confiables del cuadro
   anterior, agrandada); si se pierde, vuelve a todo el cuadro.
2. `a_clip`: filtro de confianza (puntos < umbral → huecos interpolados en el tiempo), suavizado gaussiano
   (puntos y ángulos), orientación (si mira a la izquierda se refleja y se intercambian lados), ángulos en el
   mundo por segmento → rotaciones LOCALES respecto del reposo canónico (brazos y piernas colgando), pies planos,
   raíz estabilizada (dy por la altura de la cadera sobre el piso estimado, normalizada por la estatura; dx solo
   con raiz="libre"), recorte a límites articulares y reducción de keyframes.

    python -m videostudio.animacion.rig.mocap video.mp4 --id mi_salto [--raiz libre] [--desde 1 --hasta 4]
"""
from __future__ import annotations

import argparse
import math
import os
import shutil
import subprocess
import tempfile

import numpy as np

from . import clips as C
from . import pose as P

# COCO-17
NARIZ, OJO_I, OJO_D, OREJA_I, OREJA_D = 0, 1, 2, 3, 4
HOM = {"_i": 5, "_d": 6}
CODO = {"_i": 7, "_d": 8}
MUN = {"_i": 9, "_d": 10}
CAD = {"_i": 11, "_d": 12}
ROD = {"_i": 13, "_d": 14}
TOB = {"_i": 15, "_d": 16}
ESPEJO_COCO = [0, 2, 1, 4, 3, 6, 5, 8, 7, 10, 9, 12, 11, 14, 13, 16, 15]


def _abrir(ruta: str):
    import cv2
    cap = cv2.VideoCapture(ruta)
    if cap.isOpened() and cap.get(cv2.CAP_PROP_FRAME_COUNT) > 0:
        return cap, None
    cap.release()
    ff = shutil.which("ffmpeg")
    if not ff:
        raise ValueError("No se pudo abrir el video (y no hay ffmpeg para convertirlo)")
    tmp = tempfile.mkdtemp(prefix="deveyes_mocap_")
    salida = os.path.join(tmp, "v.mp4")
    r = subprocess.run([ff, "-v", "error", "-y", "-i", ruta, "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-vf", "scale='min(1280,iw)':-2", salida], capture_output=True, text=True)
    if r.returncode:
        raise ValueError("No se pudo leer el video: " + r.stderr[-300:])
    cap = cv2.VideoCapture(salida)
    return cap, tmp


def estimar_video(ruta: str, fps_objetivo: float = 30, desde: float = 0.0, hasta: float | None = None,
                  progreso=None, max_lado: int = 960) -> dict:
    """{fps, n, puntos (N,17,2), puntajes (N,17), ancho, alto}. progreso(fraccion, mensaje)."""
    import cv2
    if not P.disponible():
        raise RuntimeError("rtmlib/onnxruntime no están instalados")
    cap, tmp = _abrir(ruta)
    try:
        fps = cap.get(cv2.CAP_PROP_FPS) or 30
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        i0 = int(desde * fps)
        i1 = min(total, int(hasta * fps)) if hasta else total
        paso = max(1, int(round(fps / fps_objetivo)))
        modelo = P._modelo("humanoide")
        cap.set(cv2.CAP_PROP_POS_FRAMES, i0)
        pts, sc = [], []
        caja = None
        W = H = 0
        i = i0
        while i < i1:
            ok, bgr = cap.read()
            if not ok:
                break
            if (i - i0) % paso == 0:
                h, w = bgr.shape[:2]
                k = min(1.0, max_lado / max(h, w))
                if k < 1:
                    bgr = cv2.resize(bgr, (int(w * k), int(h * k)), interpolation=cv2.INTER_AREA)
                H, W = bgr.shape[:2]
                if caja is None:
                    caja = [0, 0, W, H]
                kp, s = modelo(bgr, bboxes=[caja])
                kp, s = np.asarray(kp[0], float), np.asarray(s[0], float)
                pts.append(kp)
                sc.append(s)
                caja = _siguiente_caja(kp, s, W, H)
                if progreso and len(pts) % 5 == 0:
                    progreso(min(0.95, (i - i0) / max(1, i1 - i0)), f"Pose en el cuadro {len(pts)}")
            i += 1
    finally:
        cap.release()
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
    if len(pts) < 3:
        raise ValueError("El video es demasiado corto (menos de 3 cuadros)")
    return {"fps": fps / paso, "n": len(pts), "puntos": np.stack(pts), "puntajes": np.stack(sc), "ancho": W, "alto": H}


def _siguiente_caja(kp, s, W, H, umbral=0.35):
    ok = s > umbral
    if ok.sum() < 6 or float(np.mean(s)) < 0.25:
        return [0, 0, W, H]
    x0, y0 = kp[ok].min(0)
    x1, y1 = kp[ok].max(0)
    alto = y1 - y0
    cx = (x0 + x1) / 2
    ancho = max(x1 - x0, alto * 0.6)
    return [max(0, cx - ancho * 0.8), max(0, y0 - alto * 0.3), min(W, cx + ancho * 0.8), min(H, y1 + alto * 0.2)]


# ------------------------------------------------------------------ puntos → clip
def _rellenar(serie: np.ndarray, validos: np.ndarray) -> np.ndarray:
    """Interpola en el tiempo los cuadros no válidos (por columna)."""
    out = serie.copy()
    n = len(serie)
    x = np.arange(n)
    for j in range(serie.shape[1]):
        v = validos[:, j] if validos.ndim == 2 else validos
        if v.sum() == 0:
            out[:, j] = np.nan
        elif v.sum() < n:
            out[:, j] = np.interp(x, x[v], serie[v, j])
    return out


def _suavizar(a: np.ndarray, sigma: float) -> np.ndarray:
    if sigma <= 0 or len(a) < 3:
        return a
    from scipy.ndimage import gaussian_filter1d
    return gaussian_filter1d(a, sigma, axis=0, mode="nearest")


def _ang(a, b):
    return np.degrees(np.arctan2(b[:, 1] - a[:, 1], b[:, 0] - a[:, 0]))


def a_clip(puntos: np.ndarray, puntajes: np.ndarray, fps: float, cid: str = "mocap", nombre: str = "Captura",
           umbral: float = 0.3, suavizado: float = 1.5, raiz: str = "fija", bucle: bool = False,
           pies_planos: bool = True, tolerancia: float = 0.8) -> tuple[dict, dict]:
    """(clip, informe). puntos (N,17,2) en px de imagen (y hacia abajo), puntajes (N,17)."""
    X = np.asarray(puntos, float).copy()
    S = np.asarray(puntajes, float)
    n = len(X)
    validos = S >= umbral
    info = {"cuadros": n, "fps": fps, "confianza_media": round(float(S.mean()), 3),
            "puntos_descartados": round(float(1 - validos.mean()), 3)}
    for j in range(17):
        X[:, j, 0] = _rellenar(X[:, j, 0:1], validos[:, j:j + 1])[:, 0]
        X[:, j, 1] = _rellenar(X[:, j, 1:2], validos[:, j:j + 1])[:, 0]
    faltan = [j for j in range(5, 17) if np.isnan(X[:, j, 0]).all()]
    if len(faltan) > 2:
        raise ValueError("No se ve el cuerpo completo en el video (faltan hombros/caderas/rodillas/tobillos)")
    X = _suavizar(X, suavizado)
    # orientación: la nariz queda adelante de las orejas/hombros
    oreja = np.nanmean(X[:, [OREJA_I, OREJA_D], 0], axis=1)
    hom = (X[:, 5, 0] + X[:, 6, 0]) / 2
    ref = np.where(np.isnan(oreja), hom, oreja)
    frente = 1 if np.nanmedian(X[:, NARIZ, 0] - ref) >= 0 else -1
    if frente < 0:  # reflejar: queda mirando a la derecha y el lado izquierdo pasa a ser el derecho
        X[:, :, 0] = -X[:, :, 0]
        X = X[:, ESPEJO_COCO]
    info["mira_a"] = "derecha" if frente > 0 else "izquierda (reflejado)"
    mid = lambda a, b: (X[:, a] + X[:, b]) / 2  # noqa: E731
    cad, hom = mid(11, 12), mid(5, 6)
    cabeza_pt = np.where(np.isnan(X[:, [OREJA_I, OREJA_D]]).any(axis=(1, 2))[:, None], X[:, NARIZ],
                         (X[:, NARIZ] + mid(OREJA_I, OREJA_D)) / 2)
    Wm = {"torso": _ang(cad, hom), "cabeza": _ang(hom, cabeza_pt)}
    for s in ("_i", "_d"):
        Wm["brazo" + s] = _ang(X[:, HOM[s]], X[:, CODO[s]])
        Wm["antebrazo" + s] = _ang(X[:, CODO[s]], X[:, MUN[s]])
        Wm["muslo" + s] = _ang(X[:, CAD[s]], X[:, ROD[s]])
        Wm["pierna" + s] = _ang(X[:, ROD[s]], X[:, TOB[s]])
    # ángulos continuos en el tiempo
    for k in Wm:
        Wm[k] = np.degrees(np.unwrap(np.radians(np.nan_to_num(Wm[k], nan=C.REPOSO[C.base_de(k)]))))
    W0 = lambda h: C.REPOSO[C.base_de(h)]  # noqa: E731
    mund = {"pelvis": np.full(n, -90.0), **Wm}
    for s in ("_i", "_d"):
        mund["mano" + s] = Wm["antebrazo" + s]
        if pies_planos:
            mund["pie" + s] = np.zeros(n)
    rot = {}
    for h in C.HUESOS_HUMANOIDE:
        if h not in mund:
            continue
        p = C.PADRES[h]
        d = (mund[h] - W0(h)) - ((mund[p] - W0(p)) if p else 0)
        d = (d + 180) % 360 - 180
        d = np.degrees(np.unwrap(np.radians(d)))
        lim = C.limite(h)
        if lim:  # misma pose, otra vuelta: se elige la que cae dentro del rango articular (brazo arriba = -180, no +180)
            centro = (lim[0] + lim[1]) / 2
            d = d + 360 * np.round((centro - np.median(d)) / 360)
        rot[h] = d
    # la cabeza: sin puntos de la coronilla, el cero es su postura media
    rot["cabeza"] = rot["cabeza"] - np.median(rot["cabeza"])
    # raíz: estatura robusta y piso estimado
    torso_l = np.linalg.norm(hom - cad, axis=1)
    pierna_l = (np.linalg.norm(X[:, 11] - X[:, 13], axis=1) + np.linalg.norm(X[:, 13] - X[:, 15], axis=1)
                + np.linalg.norm(X[:, 12] - X[:, 14], axis=1) + np.linalg.norm(X[:, 14] - X[:, 16], axis=1)) / 2
    estatura = float(np.nanmedian(torso_l + pierna_l)) / 0.75
    piso = float(np.nanpercentile(np.maximum(X[:, 15, 1], X[:, 16, 1]), 90)) + 0.035 * estatura
    dy = (cad[:, 1] - (piso - 0.5 * estatura)) / estatura
    dy = _suavizar(dy - min(0.0, float(np.median(dy))) * 0, suavizado * 1.5)
    muestras = {h: _suavizar(v, suavizado * 0.5) for h, v in rot.items()}
    muestras["dy"] = dy
    if raiz == "libre":
        muestras["dx"] = _suavizar((cad[:, 0] - cad[0, 0]) / estatura, suavizado * 1.5)
    info["estatura_px"] = round(estatura, 1)
    # recorte a límites
    recortes = {}
    for h in list(muestras):
        lim = C.limite(h) if h in C.PADRES else C.LIMITES_RAIZ.get(h)
        if lim:
            fuera = (muestras[h] < lim[0]) | (muestras[h] > lim[1])
            if fuera.any():
                recortes[h] = round(float(fuera.mean()), 3)
            muestras[h] = np.clip(muestras[h], *lim)
    info["recortado"] = recortes
    # a 30 fps
    dur = (n - 1) / fps
    m = max(2, int(round(dur * 30)) + 1)
    tt = np.linspace(0, dur, m)
    t0 = np.arange(n) / fps
    muestras = {k: np.interp(tt, t0, v) for k, v in muestras.items()}
    pistas, rz = C.hornear(muestras, 30, tol_rot=tolerancia, tol_raiz=0.004, bucle=bucle)
    clip = C.nuevo_clip(cid, nombre, (m - 1) / 30, pistas, rz, bucle=bucle, origen="video", easing="curva",
                        etiquetas=["captura"], reposo={h: C.REPOSO[C.base_de(h)] for h in C.HUESOS_HUMANOIDE
                                                       if C.base_de(h) in ("torso", "brazo", "antebrazo", "muslo", "pierna")},
                        ajuste_reposo=0, mocap=info)
    info["keyframes"] = sum(len(k) for k in pistas.values()) + sum(len(k) for k in rz.values())
    return clip, info


def puntos_sinteticos(clip: dict, fps: float = 30, ruido: float = 0.0, caidas: float = 0.0, semilla: int = 1,
                      espejo: bool = False, escala: float = 0.4) -> tuple[np.ndarray, np.ndarray]:
    """Puntos COCO-17 como los daría RTMPose para el maniquí canónico animado con `clip` (para pruebas)."""
    rng = np.random.default_rng(semilla)
    rig = C.rig_canonico()
    n = int(round(clip["duracion"] * fps)) + 1
    X = np.zeros((n, 17, 2))
    S = np.full((n, 17), 0.9)
    for i in range(n):
        p = C.aplicar_a_rig(clip, rig, i / fps)
        J = C.articulaciones(rig, p["rot"], p["dx"], p["dy"], p["giro"])
        cab_a, cab_b = J["cabeza"]
        X[i, NARIZ] = cab_a + (cab_b - cab_a) * 0.55 + np.array([45, 0])
        X[i, OREJA_I] = X[i, OREJA_D] = cab_a + (cab_b - cab_a) * 0.55 - np.array([5, 0])
        X[i, OJO_I] = X[i, OJO_D] = cab_a + (cab_b - cab_a) * 0.62 + np.array([30, 0])
        for s in ("_i", "_d"):
            X[i, HOM[s]] = J["brazo" + s][0]
            X[i, CODO[s]] = J["antebrazo" + s][0]
            X[i, MUN[s]] = J["mano" + s][0]
            X[i, CAD[s]] = J["muslo" + s][0]
            X[i, ROD[s]] = J["pierna" + s][0]
            X[i, TOB[s]] = J["pie" + s][0]
    X = X * escala + np.array([300, 60])
    if ruido:
        X += rng.normal(0, ruido, X.shape)
    if caidas:
        malos = rng.random(S.shape) < caidas
        S[malos] = 0.1
        X[malos] += rng.normal(0, 40, (int(malos.sum()), 2))
    if espejo:
        X[:, :, 0] = 800 - X[:, :, 0]
        X = X[:, ESPEJO_COCO]
        S = S[:, ESPEJO_COCO]
    return X, S


def capturar(ruta: str, cid: str, nombre: str | None = None, progreso=None, **op) -> tuple[dict, dict]:
    est = estimar_video(ruta, fps_objetivo=op.pop("fps_objetivo", 30), desde=op.pop("desde", 0.0) or 0.0,
                        hasta=op.pop("hasta", None), progreso=progreso)
    if progreso:
        progreso(0.96, "Convirtiendo a huesos")
    clip, info = a_clip(est["puntos"], est["puntajes"], est["fps"], cid, nombre or cid, **op)
    info["video"] = os.path.basename(ruta)
    return clip, info


if __name__ == "__main__":
    ap = argparse.ArgumentParser(prog="python -m videostudio.animacion.rig.mocap")
    ap.add_argument("video")
    ap.add_argument("--id", default="captura")
    ap.add_argument("--raiz", default="fija")
    ap.add_argument("--desde", type=float, default=0)
    ap.add_argument("--hasta", type=float)
    ap.add_argument("--bucle", action="store_true")
    ap.add_argument("--proyecto")
    a = ap.parse_args()
    clip, info = capturar(a.video, a.id, raiz=a.raiz, desde=a.desde, hasta=a.hasta, bucle=a.bucle,
                          progreso=lambda f, m: print(f"{f:4.0%} {m}"))
    c, avisos = C.guardar(clip, a.proyecto)
    print(info, avisos, C.ruta_clip(c["id"], a.proyecto))
