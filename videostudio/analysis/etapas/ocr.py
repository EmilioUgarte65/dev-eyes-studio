# -*- coding: utf-8 -*-
"""OCR local de texto en pantalla.

Motor por defecto: RapidOCR 3 (`pip install rapidocr`, Apache 2.0) con los modelos PP-OCR (v4-v6 según la versión)
de PaddleOCR (Apache 2.0) sobre torch en la GPU (~0.9 s por cuadro de 800 px en la RTX 3050; lee bien acentos y tipografías
pixel-art). Si no está, RapidOCR 1.x sobre onnxruntime en CPU (`rapidocr_onnxruntime`, mismos modelos, pero
2-5 s por cuadro en esta laptop). Alternativa: `DEVEYES_OCR=easyocr` (Apache 2.0, GPU, más rápido pero leyó peor los
HUD pixelados).
"""
from __future__ import annotations

import os
import threading

import numpy as np

_lock = threading.Lock()
_motor = None


def _hay(mod: str) -> bool:
    try:
        __import__(mod)
        return True
    except Exception:
        return False


def motor_efectivo(motor: str | None = None) -> str | None:
    motor = motor or os.environ.get("DEVEYES_OCR", "rapidocr")
    if motor == "easyocr":
        return "easyocr" if _hay("easyocr") else None
    if motor != "rapidocr_onnx" and _hay("rapidocr"):
        return "rapidocr"
    return "rapidocr_onnx" if _hay("rapidocr_onnxruntime") else None


def disponible(motor: str | None = None) -> bool:
    return motor_efectivo(motor) is not None


def _cargar(motor: str):
    global _motor
    with _lock:
        if _motor is None or _motor[0] != motor:
            if motor == "easyocr":
                import easyocr
                import torch
                _motor = (motor, easyocr.Reader(["es", "en"], gpu=torch.cuda.is_available(), verbose=False))
            elif motor == "rapidocr":
                import logging
                import torch
                from rapidocr import EngineType, RapidOCR
                logging.getLogger("RapidOCR").setLevel(logging.ERROR)   # "detection result is empty" por cuadro
                p = {"Global.use_cls": False}
                if torch.cuda.is_available():
                    p.update({"Det.engine_type": EngineType.TORCH, "Rec.engine_type": EngineType.TORCH,
                              "Cls.engine_type": EngineType.TORCH, "EngineConfig.torch.use_cuda": True})
                _motor = (motor, RapidOCR(params=p))
            else:
                from rapidocr_onnxruntime import RapidOCR
                _motor = (motor, RapidOCR())
        return _motor[1]


def liberar():
    global _motor
    with _lock:
        _motor = None


def leer(bgr: np.ndarray, motor: str = "rapidocr", conf_min: float = 0.6) -> list[list]:
    """[[texto, conf, alto_rel, cx_rel, cy_rel], ...] ordenado de arriba abajo."""
    motor = motor_efectivo(motor) or motor
    eng = _cargar(motor)
    h, w = bgr.shape[:2]
    if motor == "easyocr":
        res = [(b, t, c) for b, t, c in eng.readtext(bgr[..., ::-1], batch_size=16)]
    elif motor == "rapidocr":
        r = eng(bgr)
        res = list(zip(r.boxes if r.boxes is not None else [], r.txts or [], r.scores or []))
    else:
        r, _ = eng(bgr, use_cls=False)
        res = [(b, t, c) for b, t, c in (r or [])]
    out = []
    for caja, texto, conf in res:
        texto = str(texto).strip()
        conf = float(conf)
        if conf < conf_min or len(texto) < 2:
            continue
        caja = np.asarray(caja, dtype=np.float32)
        ys, xs = caja[:, 1], caja[:, 0]
        out.append([texto, round(conf, 2), round(float(ys.max() - ys.min()) / h, 3),
                    round(float(xs.min() + xs.max()) / 2 / w, 2), round(float(ys.min() + ys.max()) / 2 / h, 2)])
    out.sort(key=lambda x: x[4])
    return out
