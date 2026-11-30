# -*- coding: utf-8 -*-
"""Colaboración, revisión y recuperación (docs/colaboracion.md).

    from videostudio.colab import historial, revision, deproj, recuperacion
    historial.registrar(carpeta, "accion", "detalle")     # quién cambió qué (con el perfil activo)
    revision.crear_enlace(proy) / comentar() / aprobar()   # enlace de revisión en la red local
    deproj.exportar(proy, destino) / importar(zip, raiz)   # proyecto completo entre PCs
    recuperacion.latido(proy, sesion) / pendientes(proys)  # autoguardado y recuperación tras un cierre inesperado
"""
from . import historial, deproj, recuperacion, revision  # noqa: F401
