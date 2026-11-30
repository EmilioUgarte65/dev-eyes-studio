# -*- coding: utf-8 -*-
"""Compositor de música: cualquier género, compuesto como DATOS (partitura), con instrumentos reales, sin internet y amarrado a los cortes.

    from videostudio.compositor_musica import generar, resolver, validar, generos, prompt_para_ia, evaluar, previa, preparar
    r = generar("m.wav", duracion=15, genero="algo tropical para una taquería", golpes=[0, 3.2, {"t": 9.5, "tipo": "principal"}], voz_tramos=[(1, 3)])
    r["bpm"], r["beats"], r["golpes"], r["lufs"], r["beats_json"], r["avisos"]

La primera vez baja el banco de instrumentos (38 MB, licencia MIT) a la carpeta DevEyesStudio/sonidos de APPDATA con `preparar()`.
Ver docs/compositor-musica.md.
"""
from __future__ import annotations

from .recetas import GENEROS
from .resolver import resolver
from .sonidos import CREDITOS, disponible, preparar


def generos() -> list[dict]:
    """Catálogo: [{clave, nombre, desc, alias, bpm, compas, variantes}]."""
    return [{"clave": k, "nombre": g["nombre"], "desc": g["desc"], "alias": list(g["alias"]), "bpm": list(g["bpm"]), "compas": g["compas"],
             "variantes": len(g["variantes"]) + 1} for k, g in GENEROS.items()]


def validar(partitura) -> dict:
    """Cualquier cosa (dict, JSON en texto, nombre de género, basura) → partitura completa con `avisos`. Nunca truena."""
    from .partitura import validar as f
    return f(partitura)


def generar(salida_wav, *, duracion, genero=None, partitura=None, golpes=(), secciones=None, semilla=0, final="corto", voz_tramos=None,
            objetivo_lufs=-14.5, stems=None, bpm=None, pico_dbfs=-1.6, entrada=None, variante=None) -> dict:
    """Compone, toca y mezcla. Ver `motor.generar`."""
    from .motor import generar as f
    return f(salida_wav, duracion=duracion, genero=genero, partitura=partitura, golpes=golpes, secciones=secciones, semilla=semilla, final=final,
             voz_tramos=voz_tramos, objetivo_lufs=objetivo_lufs, stems=stems, bpm=bpm, pico_dbfs=pico_dbfs, entrada=entrada, variante=variante)


def generar_en_carpeta(carpeta, **k) -> dict:
    """Como `generar`, con nombre por hash y reutilizando lo ya hecho."""
    from .motor import generar_en_carpeta as f
    return f(carpeta, **k)


def previa(genero=None, partitura=None, *, salida_wav=None, duracion=8.0, semilla=0, variante=None) -> dict:
    """Muestra corta y rápida."""
    from .motor import previa as f
    return f(genero, partitura, salida_wav=salida_wav, duracion=duracion, semilla=semilla, variante=variante)


def calentar() -> float:
    """Compila y carga todo (para el instalador o al abrir el programa)."""
    from .motor import calentar as f
    return f()


def evaluar(wav, info=None) -> dict:
    """Crítico por medición → {puntaje, problemas, medidas}."""
    from .critico import evaluar as f
    return f(wav, info)


def prompt_para_ia() -> str:
    """Instrucciones para que una IA componga una partitura (≤ 1200 tokens)."""
    from .prompt import prompt_para_ia as f
    return f()


__all__ = ["generar", "generar_en_carpeta", "generos", "resolver", "validar", "prompt_para_ia", "previa", "evaluar", "preparar", "calentar", "disponible", "CREDITOS", "GENEROS"]
