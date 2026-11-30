# -*- coding: utf-8 -*-
"""Modelos de segmentación de MediaPipe (Tasks, `ImageSegmenter`) para los recortes.

- `selfie`: segmentador de selfie (float16, 244 KB, 256×256, una salida «persona»). ~13–15 ms por llamada en CPU:
  es el de video.
- `multiclase`: selfie multiclase 256×256 (float32, 16 MB; clases fondo, pelo, piel del cuerpo, piel de la cara,
  ropa, otros). ~210 ms por llamada: solo para el freeze en alta (un cuadro).

Se bajan una sola vez de la URL VERSIONADA de Google (`.../1/...`) a `%LOCALAPPDATA%\\DevEyesStudio\\modelos` y se
comprueba su sha256 (un modelo es datos, no código, pero no se usa uno que no sea el esperado). Sin red y sin modelo,
`disponible()` da False y `preparar` cae a un índice vacío con aviso (stub neutro del contrato).

    from videostudio.recortes import modelos
    seg = modelos.Segmentador("selfie")
    prob = seg.persona(rgb_u8)          # float32 h×w (resolución del modelo, 256×256) 0..1
"""
from __future__ import annotations

import hashlib
import os
import threading

MODELOS = {
    "selfie": {
        "archivo": "selfie_segmenter.tflite",
        "url": "https://storage.googleapis.com/mediapipe-models/image_segmenter/selfie_segmenter/float16/1/"
               "selfie_segmenter.tflite",
        "sha256": "191ac9529ae506ee0beefa6b2c945a172dab9d07d1e802a290a4e4038226658b",
    },
    "multiclase": {
        "archivo": "selfie_multiclass_256x256.tflite",
        "url": "https://storage.googleapis.com/mediapipe-models/image_segmenter/selfie_multiclass_256x256/float32/1/"
               "selfie_multiclass_256x256.tflite",
        "sha256": "c6748b1253a99067ef71f7e26ca71096cd449baefa8f101900ea23016507e0e0",
    },
}
_lock = threading.Lock()
_hash_ok: dict[str, bool] = {}


def dir_modelos() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    d = os.path.join(base, "DevEyesStudio", "modelos")
    os.makedirs(d, exist_ok=True)
    return d


def _sha256(ruta: str) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def ruta_modelo(nombre: str, *, bajar: bool = True) -> str | None:
    """Ruta local del modelo verificado; lo baja si falta (y `bajar`). None si no se puede."""
    m = MODELOS[nombre]
    f = os.path.join(dir_modelos(), m["archivo"])
    with _lock:
        if os.path.isfile(f):
            if f not in _hash_ok:
                _hash_ok[f] = _sha256(f) == m["sha256"]
            if _hash_ok[f]:
                return f
            return None             # existe pero no es el esperado: no se usa ni se pisa a ciegas
        if not bajar or os.environ.get("DEVEYES_SIN_RED") == "1":
            return None
        try:
            import urllib.request
            tmp = f + ".tmp"
            urllib.request.urlretrieve(m["url"], tmp)
            if _sha256(tmp) != m["sha256"]:
                os.remove(tmp)
                return None
            os.replace(tmp, f)
            _hash_ok[f] = True
            return f
        except OSError:
            return None


def disponible(nombre: str = "selfie") -> bool:
    try:
        import mediapipe  # noqa: F401
    except ImportError:
        return False
    return ruta_modelo(nombre) is not None


class Segmentador:
    """Envoltura del `ImageSegmenter` de MediaPipe (modo imagen: sin estado entre cuadros, determinista)."""

    def __init__(self, nombre: str = "selfie"):
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision
        ruta = ruta_modelo(nombre)
        if not ruta:
            raise RuntimeError(f"recortes: no hay modelo «{nombre}» (sin red o sha256 distinto)")
        self.nombre = nombre
        self._mp = mp
        opts = vision.ImageSegmenterOptions(base_options=BaseOptions(model_asset_path=ruta),
                                            running_mode=vision.RunningMode.IMAGE, output_confidence_masks=True,
                                            output_category_mask=False)
        self._seg = vision.ImageSegmenter.create_from_options(opts)

    def _correr(self, rgb):
        import numpy as np
        img = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb[..., :3]))
        return self._seg.segment(img).confidence_masks

    def persona(self, rgb) -> "np.ndarray":  # noqa: F821
        """Probabilidad de persona float32 con el tamaño de `rgb` (pásale la imagen ya chica: el modelo es de 256)."""
        import numpy as np
        cm = self._correr(rgb)
        if len(cm) == 1:
            a = cm[0].numpy_view()
        else:                        # multiclase: persona = 1 - fondo
            a = 1.0 - cm[0].numpy_view()
        return np.ascontiguousarray(np.asarray(a, np.float32).reshape(rgb.shape[:2])).clip(0, 1)

    def clases(self, rgb) -> list:
        """Multiclase: [fondo, pelo, piel_cuerpo, piel_cara, ropa, otros] float32 (solo el modelo multiclase)."""
        import numpy as np
        return [np.asarray(m.numpy_view(), np.float32).reshape(rgb.shape[:2]) for m in self._correr(rgb)]

    def cerrar(self):
        try:
            self._seg.close()
        except Exception:  # noqa: BLE001 - cerrar dos veces o un intérprete que ya se apaga
            self._seg = None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.cerrar()
