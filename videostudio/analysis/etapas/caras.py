# -*- coding: utf-8 -*-
"""Caras con OpenCV: YuNet (cv2.FaceDetectorYN, modelo ONNX de 230 KB del OpenCV Zoo, licencia MIT) y, si no se
puede bajar, el clasificador Haar que trae OpenCV (licencia BSD de Intel). Sin MediaPipe: menos dependencias."""
from __future__ import annotations

import os
import threading
import urllib.request

import numpy as np

URL_YUNET = ("https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/"
             "face_detection_yunet_2023mar.onnx")
_lock = threading.Lock()
_det = None


def _dir_modelos() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    d = os.path.join(base, "DevEyesStudio", "modelos")
    os.makedirs(d, exist_ok=True)
    return d


def _yunet_path() -> str | None:
    f = os.path.join(_dir_modelos(), "face_detection_yunet_2023mar.onnx")
    if os.path.isfile(f) and os.path.getsize(f) > 100_000:
        return f
    try:
        urllib.request.urlretrieve(URL_YUNET, f + ".tmp")
        os.replace(f + ".tmp", f)
        return f
    except Exception:
        return None


def _cargar():
    global _det
    with _lock:
        if _det is None:
            import cv2
            p = _yunet_path() if hasattr(cv2, "FaceDetectorYN") else None
            if p:
                _det = ("yunet", cv2.FaceDetectorYN.create(p, "", (320, 320), 0.7, 0.3, 50))
            else:
                _det = ("haar", cv2.CascadeClassifier(os.path.join(cv2.data.haarcascades,
                                                                   "haarcascade_frontalface_default.xml")))
        return _det


def metodo() -> str:
    return _cargar()[0]


def detectar(bgr: np.ndarray) -> list[list[float]]:
    """[[cx, cy, ancho, alto (relativos 0-1), score], ...] de mayor a menor."""
    import cv2
    tipo, det = _cargar()
    h, w = bgr.shape[:2]
    out = []
    if tipo == "yunet":
        det.setInputSize((w, h))
        _, caras = det.detect(bgr)
        for c in (caras if caras is not None else []):
            x, y, cw, ch, sc = float(c[0]), float(c[1]), float(c[2]), float(c[3]), float(c[-1])
            out.append([(x + cw / 2) / w, (y + ch / 2) / h, cw / w, ch / h, sc])
    else:
        g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        for x, y, cw, ch in det.detectMultiScale(g, 1.15, 6, minSize=(max(24, h // 20),) * 2):
            out.append([(x + cw / 2) / w, (y + ch / 2) / h, cw / w, ch / h, 0.8])
    out.sort(key=lambda c: -c[2] * c[3])
    return [[round(v, 3) for v in c] for c in out[:6]]
