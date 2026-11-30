# -*- coding: utf-8 -*-
"""Elementos ilustrados y animados: los de la biblioteca, los del usuario y los que la IA inventa (`dibujo`).

    from videostudio.movimiento import elementos
    elementos.prompt_dibujo()            # enseña a una IA a dibujar y animar lo que sea
    elementos.validar(dibujo)            # [] = bien; si no, qué corregir (español)
    elementos.previa_imagen(dibujo)      # hoja JPEG para VERLO
    ref = elementos.guardar(dibujo)      # "usr.pinata@1": se usa en piezas con {"ref": ref}
"""
from __future__ import annotations


class ElementoError(ValueError):
    """El elemento no sirve; `errores` trae la lista en español."""

    def __init__(self, errores):
        self.errores = [errores] if isinstance(errores, str) else list(errores)
        super().__init__("El elemento tiene detalles por corregir:\n- " + "\n- ".join(self.errores))


def prompt_dibujo(estilo: str | None = None) -> str:
    from . import guia
    return guia.prompt(estilo)


def validar(dibujo) -> list[str]:
    from . import formato
    return formato.validar(dibujo)


def normalizar(dibujo, *, base_dir: str | None = None) -> dict:
    from . import formato
    return formato.normalizar(dibujo, base_dir=base_dir)


def previa_imagen(dibujo, *, fondo: str = "auto", marca: dict | None = None, n: int = 6, estilo: str | None = None) -> bytes:
    from . import vista
    return vista.imagen(dibujo, fondo=fondo, marca=marca, n=n, estilo=estilo)


def previa_html(dibujo, *, marca: dict | None = None, estilo: str | None = None) -> str:
    from . import vista
    return vista.html(dibujo, marca=marca, estilo=estilo)


def medir(dibujo, *, marca: dict | None = None) -> dict:
    from . import vista
    return vista.medir(dibujo, marca=marca)


def guardar(dibujo, *, carpeta_proyecto: str | None = None, biblioteca: bool = True) -> str:
    from . import almacen
    return almacen.guardar(dibujo, carpeta_proyecto=carpeta_proyecto, biblioteca=biblioteca)


def buscar(texto: str, n: int = 6, *, carpeta_proyecto: str | None = None) -> list[dict]:
    from . import almacen
    return almacen.buscar(texto, n, carpeta_proyecto=carpeta_proyecto)


def lista(*, carpeta_proyecto: str | None = None) -> list[dict]:
    from . import almacen
    return almacen.lista(carpeta_proyecto=carpeta_proyecto)


def cargar(ref: str, *, carpeta_proyecto: str | None = None) -> dict:
    from . import almacen
    return almacen.cargar(ref, carpeta_proyecto=carpeta_proyecto)


def variante(dibujo_o_ref, cambios: dict) -> dict:
    from . import formato
    return formato.variante(dibujo_o_ref, cambios)


__all__ = ["ElementoError", "prompt_dibujo", "validar", "normalizar", "previa_imagen", "previa_html", "medir", "guardar", "buscar", "lista",
           "cargar", "variante"]
