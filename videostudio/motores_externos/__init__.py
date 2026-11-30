# -*- coding: utf-8 -*-
"""Motores externos ligeros y bajo demanda para Dev-eyes Studio: HyperFrames (Apache 2.0) y Remotion.

- `estado()`: disponibilidad, hardware, límites de recursos y avisos de licencia.
- `renderizar_hyperframes(...)`: HTML/CSS/JS/Canvas/GSAP determinista a MP4 (cero instalación adicional en modo nativo).
- `renderizar_remotion(...)`: React/TSX programático a MP4 con runtime compartido bajo demanda en LOCALAPPDATA.
- `integrar_clip_en_proyecto(...)`: guarda el MP4 renderizado dentro de `<proyecto>/media/` y lo registra con su nota.
"""
from __future__ import annotations

import os
import shutil

from . import hyperframes, recursos, remotion, seguridad
from .hyperframes import HyperFramesError, plantilla_titulo_hf
from .hyperframes import renderizar as renderizar_hyperframes
from .recursos import LICENCIAS, PerfilRender, estado_hardware, perfil_render
from .remotion import RemotionError, plantilla_tsx
from .remotion import preparar_runtime as preparar_remotion
from .remotion import renderizar as renderizar_remotion


def estado() -> dict:
    """Resumen unificado de HyperFrames, Remotion y perfil de recursos de la PC."""
    return {
        "hyperframes": hyperframes.disponible(),
        "remotion": remotion.disponible(),
        "recursos": estado_hardware(),
        "licencias": LICENCIAS,
    }


def integrar_clip_en_proyecto(proy, ruta_mp4: str, *, nombre_archivo: str | None = None,
                              nota: str = "Composición programática generada") -> dict:
    """Copia o mueve el MP4 generado a `<proyecto>/media/` y lo registra como medio de video del proyecto."""
    origen = os.path.abspath(ruta_mp4)
    if not os.path.isfile(origen):
        raise FileNotFoundError(f"No existe el archivo renderizado: {ruta_mp4}")
    media_dir = proy.ruta("media")
    os.makedirs(media_dir, exist_ok=True)
    base_nom = os.path.basename(nombre_archivo or origen)
    if not base_nom.lower().endswith((".mp4", ".mkv", ".mov", ".webm")):
        base_nom += ".mp4"
    destino = os.path.join(media_dir, base_nom)
    if os.path.normcase(origen) != os.path.normcase(os.path.abspath(destino)):
        raiz, ext = os.path.splitext(base_nom)
        n = 2
        while os.path.exists(destino):
            destino = os.path.join(media_dir, f"{raiz}_{n}{ext}")
            n += 1
        shutil.copy2(origen, destino)
    medio = proy.agregar_medio(destino, rol="video", nota=nota)
    return {"ruta": destino, "medio": medio}


__all__ = [
    "HyperFramesError",
    "LICENCIAS",
    "PerfilRender",
    "RemotionError",
    "estado",
    "estado_hardware",
    "hyperframes",
    "integrar_clip_en_proyecto",
    "perfil_render",
    "plantilla_titulo_hf",
    "plantilla_tsx",
    "preparar_remotion",
    "recursos",
    "remotion",
    "renderizar_hyperframes",
    "renderizar_remotion",
    "seguridad",
]
