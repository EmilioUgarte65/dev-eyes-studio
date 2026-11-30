# -*- coding: utf-8 -*-
"""CLIP zero-shot local (OpenCLIP ViT-B/32, pesos LAION-2B; código y pesos con licencia MIT).

~320 MB de VRAM en fp16 y ~1000 imágenes/s en una RTX 3050; en CPU unas 20-30/s. El modelo se baja una vez
de Hugging Face (~600 MB) y queda en su caché. Las etiquetas se escriben en inglés (CLIP entiende mejor) y
se muestran en español.
"""
from __future__ import annotations

import threading

import numpy as np

_lock = threading.Lock()
_modelo = None      # (modelo, preprocess, tokenizer, dispositivo, nombre)
_textos: dict = {}  # caché de embeddings de texto por (nombre_modelo, prompt)


def disponible() -> bool:
    try:
        import open_clip  # noqa: F401
        import torch  # noqa: F401
        return True
    except Exception:
        return False


def cargar(modelo: str = "ViT-B-32", pesos: str = "laion2b_s34b_b79k"):
    global _modelo
    with _lock:
        if _modelo is None or _modelo[4] != f"{modelo}/{pesos}":
            import logging
            import warnings
            logging.getLogger("huggingface_hub").setLevel(logging.ERROR)   # "unauthenticated requests" en cada carga
            warnings.filterwarnings("ignore", message=".*unauthenticated.*")
            import open_clip
            import torch
            disp = "cuda" if torch.cuda.is_available() else "cpu"
            m, _, pre = open_clip.create_model_and_transforms(modelo, pretrained=pesos, device=disp)
            m.eval()
            if disp == "cuda":
                m = m.half()
            _modelo = (m, pre, open_clip.get_tokenizer(modelo), disp, f"{modelo}/{pesos}")
        return _modelo


def liberar():
    """Suelta el modelo y la VRAM (la usan también whisper, Demucs y el render)."""
    global _modelo
    with _lock:
        _modelo = None
    try:
        import torch
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass


def a_cuadrado(rgb: np.ndarray, lado: int = 224) -> np.ndarray:
    """Escala el lado largo a `lado` y rellena con negro (sin recortar: las grabaciones anchas pierden los HUD
    laterales con el recorte central de CLIP)."""
    import cv2
    h, w = rgb.shape[:2]
    f = lado / max(h, w)
    im = cv2.resize(rgb, (max(1, int(round(w * f))), max(1, int(round(h * f)))), interpolation=cv2.INTER_AREA)
    out = np.zeros((lado, lado, 3), np.uint8)
    y, x = (lado - im.shape[0]) // 2, (lado - im.shape[1]) // 2
    out[y:y + im.shape[0], x:x + im.shape[1]] = im
    return out


_MEDIA = np.array([0.48145466, 0.4578275, 0.40821073], np.float32)
_STD = np.array([0.26862954, 0.26130258, 0.27577711], np.float32)


def embeber(cuadros_rgb224: list[np.ndarray]) -> np.ndarray:
    """[N,224,224,3] uint8 RGB -> embeddings normalizados [N,D] float16."""
    import torch
    m, _pre, _tok, disp, _n = cargar()
    x = (np.stack(cuadros_rgb224).astype(np.float32) / 255.0 - _MEDIA) / _STD
    t = torch.from_numpy(x.transpose(0, 3, 1, 2).copy()).to(disp)
    if disp == "cuda":
        t = t.half()
    with torch.no_grad():
        e = m.encode_image(t)
        e = e / e.norm(dim=-1, keepdim=True)
    return e.float().cpu().numpy().astype(np.float16)


def embeber_textos(grupos: list[list[str]]) -> np.ndarray:
    """Un embedding por grupo de frases (promedio normalizado: 'prompt ensembling')."""
    import torch
    m, _pre, tok, disp, nombre = cargar()
    out = []
    with torch.no_grad():
        for frases in grupos:
            clave = (nombre, tuple(frases))
            if clave not in _textos:
                e = m.encode_text(tok(list(frases)).to(disp)).float()
                e = e / e.norm(dim=-1, keepdim=True)
                e = e.mean(0)
                _textos[clave] = (e / e.norm()).cpu().numpy()
            out.append(_textos[clave])
    return np.stack(out).astype(np.float32)


def probabilidades(emb: np.ndarray, textos: np.ndarray, escala: float = 100.0) -> np.ndarray:
    """Softmax de CLIP (escala 100) de cada cuadro contra las etiquetas: [N,L]."""
    z = escala * (emb.astype(np.float32) @ textos.T)
    z -= z.max(axis=1, keepdims=True)
    p = np.exp(z)
    return p / p.sum(axis=1, keepdims=True)
