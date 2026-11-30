# -*- coding: utf-8 -*-
"""E) PARTÍCULAS Y OVERLAYS pixel art: chispas, polvo, confeti, estrellas, lluvia, humo, speed lines,
marco de impacto manga y ráfagas de luz. Cada uno genera una capa (cacheada) con movimiento real."""
from __future__ import annotations

from . import bloques as B
from . import capas
from .nucleo import Param, efecto

_PAL = tuple(capas.PALETAS)


def _capa(comp, ctx, i, spec, disparos=None, brillo=0.0, orden=B.O_CAPA):
    ruta, gen, pix = capas.capa_particulas(ctx, spec, i, disparos or [])
    idx = comp.entrada_generada(ruta, gen, ident=["capa", ruta.rsplit("\\", 1)[-1]])
    B.capa_rgba(comp, orden, idx, i.a, "neighbor", brillo=brillo, opacidad=spec.get("opacidad", 1.0))


@efecto("chispas", "particulas", "Chispas pixel art que estallan desde un punto con gravedad (al corte o al beat).",
        costo="medio", disparo=True,
        ejemplo={"efecto": "chispas", "x": 0.5, "y": 0.6, "paleta": "fuego"},
        x=Param(0.5, "Origen horizontal (0..1)"), y=Param(0.62, "Origen vertical (0..1)"),
        cantidad=Param(1.0, "Multiplicador de cantidad", minimo=0.1, maximo=5),
        velocidad=Param(1.0, "Multiplicador de velocidad", minimo=0.1, maximo=4),
        paleta=Param("fuego", "Colores", "enum", _PAL),
        brillo=Param(0.6, "Halo de luz alrededor", minimo=0, maximo=1),
        pixel=Param(4, "Tamaño del píxel de la partícula (referencia 1920)", "int", minimo=1, maximo=12))
def chispas(i, ctx, comp):
    ts = ctx.disparos(i)
    if not ts:
        return
    spec = dict(tipo="chispas", x=i["x"], y=i["y"], cantidad=i["cantidad"], velocidad=i["velocidad"],
                paleta=i["paleta"], pixel=i["pixel"])
    _capa(comp, ctx, i, spec, ts, brillo=i["brillo"])


@efecto("polvo", "particulas", "Motas de polvo flotando con brillo intermitente (ambiente).",
        costo="medio", ejemplo={"efecto": "polvo", "cantidad": 1.0},
        cantidad=Param(1.0, "Multiplicador de cantidad", minimo=0.1, maximo=5),
        velocidad=Param(1.0, "Deriva", minimo=0.1, maximo=5),
        color=Param("#FFE9C4", "Color", "color"),
        pixel=Param(4, "Tamaño del píxel", "int", minimo=1, maximo=12))
def polvo(i, ctx, comp):
    spec = dict(tipo="polvo", cantidad=i["cantidad"], velocidad=i["velocidad"], color=i["color"], pixel=i["pixel"])
    _capa(comp, ctx, i, spec, brillo=0.35)


@efecto("confeti", "particulas", "Confeti: cañones desde las esquinas inferiores o lluvia desde arriba, girando.",
        costo="bajo", disparo=True,
        ejemplo={"efecto": "confeti", "modo": "canones"},
        modo=Param("canones", "canones: desde abajo; lluvia: cae desde arriba", "enum", ("canones", "lluvia")),
        cantidad=Param(1.0, "Multiplicador de cantidad", minimo=0.1, maximo=5),
        pixel=Param(5, "Tamaño del píxel", "int", minimo=1, maximo=12))
def confeti(i, ctx, comp):
    ts = ctx.disparos(i)
    if not ts:
        return
    spec = dict(tipo="confeti", modo=i["modo"], cantidad=i["cantidad"], pixel=i["pixel"])
    _capa(comp, ctx, i, spec, ts)


@efecto("estrellas", "particulas", "Destellos de estrella pixel art que aparecen y desaparecen (más en cada beat).",
        costo="medio", disparo=True,
        ejemplo={"efecto": "estrellas", "al_beat": True},
        tasa=Param(5.0, "Estrellas por segundo (además de las del beat)", minimo=0, maximo=60),
        cantidad=Param(1.0, "Multiplicador", minimo=0.1, maximo=5),
        paleta=Param("oro", "Colores", "enum", _PAL),
        al_beat=Param(True, "Ráfaga en cada beat", "bool"),
        pixel=Param(5, "Tamaño del píxel", "int", minimo=1, maximo=12))
def estrellas(i, ctx, comp):
    spec = dict(tipo="estrellas", tasa=i["tasa"], cantidad=i["cantidad"], paleta=i["paleta"], pixel=i["pixel"])
    _capa(comp, ctx, i, spec, ctx.disparos(i), brillo=0.5)


@efecto("lluvia", "particulas", "Lluvia pixel art diagonal con salpicaduras en el suelo.",
        costo="bajo", ejemplo={"efecto": "lluvia", "cantidad": 1.2, "angulo": 15},
        cantidad=Param(1.0, "Multiplicador de gotas", minimo=0.1, maximo=5),
        angulo=Param(12.0, "Inclinación en grados", minimo=-60, maximo=60),
        velocidad=Param(1.0, "Velocidad", minimo=0.2, maximo=4),
        color=Param("#BFD9FF", "Color", "color"),
        suelo=Param(0.93, "Altura del suelo para las salpicaduras (0..1)", minimo=0, maximo=1),
        pixel=Param(3, "Tamaño del píxel", "int", minimo=1, maximo=12))
def lluvia(i, ctx, comp):
    spec = dict(tipo="lluvia", cantidad=i["cantidad"], angulo=i["angulo"], velocidad=i["velocidad"],
                color=i["color"], suelo=i["suelo"], pixel=i["pixel"])
    _capa(comp, ctx, i, spec)


@efecto("humo", "particulas", "Humo pixelado (tramado) que sube y se expande; continuo o en bocanadas al golpe.",
        costo="bajo", disparo=True,
        ejemplo={"efecto": "humo", "x": 0.5, "y": 0.95},
        x=Param(0.5, "Origen horizontal"), y=Param(0.95, "Origen vertical"),
        ancho=Param(0.12, "Dispersión horizontal del origen", minimo=0, maximo=1),
        tasa=Param(7.0, "Bocanadas por segundo (continuo)", minimo=0, maximo=40),
        viento=Param(8.0, "Viento lateral", minimo=-80, maximo=80),
        color=Param("#8C8C96", "Color", "color"),
        cantidad=Param(1.0, "Multiplicador", minimo=0.1, maximo=4),
        pixel=Param(6, "Tamaño del píxel", "int", minimo=1, maximo=16))
def humo(i, ctx, comp):
    ts = ctx.disparos(i) if (i.p.get("al_beat") or i.p.get("t") is not None) else []
    spec = dict(tipo="humo", x=i["x"], y=i["y"], ancho=i["ancho"], tasa=i["tasa"], viento=i["viento"],
                color=i["color"], cantidad=i["cantidad"], pixel=i["pixel"])
    _capa(comp, ctx, i, spec, ts)


@efecto("speed_lines", "particulas", "Líneas de velocidad estilo anime (radiales, parpadean).",
        costo="medio", alias=("lineas_velocidad",),
        ejemplo={"efecto": "speed_lines", "hueco": 0.45},
        hueco=Param(0.42, "Tamaño del hueco central (0..1)", minimo=0, maximo=0.95),
        cantidad=Param(1.0, "Densidad", minimo=0.2, maximo=4),
        color=Param("#FFFFFF", "Color", "color"),
        x=Param(0.5, "Centro horizontal"), y=Param(0.5, "Centro vertical"),
        opacidad=Param(0.85, "Opacidad", minimo=0, maximo=1))
def speed_lines(i, ctx, comp):
    spec = dict(tipo="speed_lines", hueco=i["hueco"], cantidad=i["cantidad"], color=i["color"], x=i["x"], y=i["y"],
                pixel=2, opacidad=i["opacidad"], cambio=2)
    _capa(comp, ctx, i, spec)


@efecto("marco_manga", "particulas", "Marco de impacto manga: líneas de enfoque negras y destello, unos cuadros.",
        disparo=True, alias=("impacto_manga",),
        ejemplo={"efecto": "marco_manga", "cuadros": 6},
        cuadros=Param(6, "Cuadros que dura", "int", minimo=1, maximo=30),
        x=Param(0.5, "Centro horizontal"), y=Param(0.5, "Centro vertical"))
def marco_manga(i, ctx, comp):
    ts = ctx.disparos(i)
    if not ts:
        return
    spec = dict(tipo="marco_manga", cuadros=i["cuadros"], x=i["x"], y=i["y"], pixel=2)
    _capa(comp, ctx, i, spec, ts, orden=B.O_GOLPE - 1)


@efecto("rafagas_luz", "particulas", "Ráfagas de luz (god rays) desde un punto, girando lento y latiendo al beat.",
        costo="medio", disparo=True, alias=("god_rays",),
        ejemplo={"efecto": "rafagas_luz", "x": 0.5, "y": -0.1, "al_beat": True},
        x=Param(0.5, "Fuente horizontal"), y=Param(-0.08, "Fuente vertical (negativo = arriba del cuadro)"),
        color=Param("#FFD99A", "Color", "color"),
        cantidad=Param(1.0, "Cantidad de rayos", minimo=0.2, maximo=4),
        opacidad=Param(0.55, "Opacidad", minimo=0, maximo=1))
def rafagas_luz(i, ctx, comp):
    ts = ctx.disparos(i) if (i.p.get("al_beat") or i.p.get("t") is not None) else []
    spec = dict(tipo="rafagas_luz", x=i["x"], y=i["y"], color=i["color"], cantidad=i["cantidad"])
    ruta, gen = capas.capa_rgb(ctx, spec, i, ts)
    idx = comp.entrada_generada(ruta, gen, ident=["capa", ruta.rsplit("\\", 1)[-1]])
    B.capa_luz(comp, B.O_LUZ + 4, idx, i.a, "screen", i["opacidad"])
