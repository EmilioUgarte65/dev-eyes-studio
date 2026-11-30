# -*- coding: utf-8 -*-
"""Estimación de articulaciones 2D con rtmlib (Apache-2.0): RTMPose/ViTPose en ONNX Runtime, sin mmcv/mmpose.

- Humanoide: RTMPose-m body7 (COCO-17 puntos, ~48 MB, se baja la 1.ª vez a ~/.cache/rtmlib). ~1 s en CPU.
- Cuadrúpedo: ViTPose-s APT-36K (AP-10K, 17 puntos, ~100 MB). Experimental: solo si se pide tipo=cuadrupedo.
No usa detector: la caja sale de la máscara (la figura ya está recortada), así nos ahorramos YOLOX.
Si rtmlib/onnxruntime faltan, devuelve None y el rig cae al esqueleto por eje medial.
"""
from __future__ import annotations

import numpy as np

URL_HUMANO = ("https://download.openmmlab.com/mmpose/v1/projects/rtmposev1/onnx_sdk/"
              "rtmpose-m_simcc-body7_pt-body7_420e-256x192-e48f03d0_20230504.zip")
URL_ANIMAL = "https://huggingface.co/JunkyByte/easy_ViTPose/resolve/main/onnx/apt36k/vitpose-s-apt36k.onnx"

# COCO-17
COCO = ["nariz", "ojo_i", "ojo_d", "oreja_i", "oreja_d", "hombro_i", "hombro_d", "codo_i", "codo_d",
        "muneca_i", "muneca_d", "cadera_i", "cadera_d", "rodilla_i", "rodilla_d", "tobillo_i", "tobillo_d"]
# AP-10K
AP10K = ["ojo_i", "ojo_d", "nariz", "cuello", "base_cola", "hombro_i", "codo_i", "pata_del_i", "hombro_d",
         "codo_d", "pata_del_d", "cadera_i", "rodilla_i", "pata_tras_i", "cadera_d", "rodilla_d", "pata_tras_d"]

_MODELOS: dict = {}


def disponible() -> bool:
    try:
        import rtmlib  # noqa: F401
        import onnxruntime  # noqa: F401
        return True
    except Exception:
        return False


def _dispositivo() -> str:
    try:
        import onnxruntime as ort
        return "cuda" if "CUDAExecutionProvider" in ort.get_available_providers() else "cpu"
    except Exception:
        return "cpu"


def _modelo(tipo: str):
    m = _MODELOS.get(tipo)
    if m is None:
        from rtmlib import RTMPose, ViTPose
        if tipo == "humanoide":
            m = RTMPose(URL_HUMANO, model_input_size=(192, 256), backend="onnxruntime", device=_dispositivo())
        else:
            m = ViTPose(URL_ANIMAL, model_input_size=(192, 256), backend="onnxruntime", device=_dispositivo())
        _MODELOS[tipo] = m
    return m


def estimar(rgb: np.ndarray, caja: tuple, tipo: str = "humanoide"):
    """rgb HxWx3 (uint8, RGB) y caja (x0,y0,x1,y1). Devuelve (puntos 17x2, puntajes 17) o None."""
    if not disponible():
        return None
    try:
        import cv2
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        k, s = _modelo(tipo)(bgr, bboxes=[list(map(float, caja))])
        return np.asarray(k[0], np.float64), np.asarray(s[0], np.float64)
    except Exception:
        return None


def parece_humanoide(k: np.ndarray, s: np.ndarray, caja: tuple) -> bool:
    """Heurística: confianza media alta y orden vertical plausible (hombros > caderas > rodillas > tobillos)."""
    if k is None or float(np.mean(s)) < 0.5:
        return False
    y = lambda a, b: (k[a, 1] + k[b, 1]) / 2  # noqa: E731
    alto = caja[3] - caja[1]
    orden = y(5, 6) < y(11, 12) < y(13, 14) < y(15, 16)
    extension = (y(15, 16) - min(k[0, 1], y(5, 6))) > 0.45 * alto
    return bool(orden and extension)
