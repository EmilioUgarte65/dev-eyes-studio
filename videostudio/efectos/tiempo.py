# -*- coding: utf-8 -*-
"""B) Efectos de TIEMPO: reversa, boomerang, stutter al beat, eco/estela, strobe, frame skip,
motion blur y cámara lenta suave (interpolada)."""
from __future__ import annotations

import math

from . import bloques as B
from .nucleo import Param, efecto, n, ventanas


def _ven(i, ctx, var="t"):
    if i.a <= 1e-3 and i.b >= ctx.dur - 1e-3:
        return None
    return f"between({var},{n(i.a)},{n(i.b)})"


@efecto("reversa", "tiempo", "La toma corre hacia atrás.", alias=("reverse",),
        ejemplo={"efecto": "reversa"})
def reversa(i, ctx, comp):
    if ctx.congelar or ctx.negro:
        return
    comp.add_tiempo(f"trim=end_frame={ctx.N + 1},reverse")


@efecto("boomerang", "tiempo", "Ida y vuelta (adelante y atrás), una o varias veces.",
        ejemplo={"efecto": "boomerang", "ciclos": 1},
        ciclos=Param(1, "Idas y vueltas en la toma", "int", minimo=1, maximo=6))
def boomerang(i, ctx, comp):
    if ctx.congelar or ctx.negro:
        return
    c = int(i["ciclos"])
    seg = max(2, math.ceil(ctx.N / (2 * c)) + 1)
    a, b, r = comp.et("bm"), comp.et("bm"), comp.et("bm")
    s = (f"trim=end_frame={seg},setpts=PTS-STARTPTS,split[{a}][{b}];[{b}]reverse,trim=start_frame=1,"
         f"setpts=PTS-STARTPTS[{r}];[{a}][{r}]concat=n=2:v=1:a=0,setpts=N/{ctx.fps}/TB")
    if c > 1:
        s += f",loop=loop={c - 1}:size={2 * seg - 1}:start=0,setpts=N/{ctx.fps}/TB"
    comp.add_tiempo(s)
    comp.factor_fuente *= 1.0 / (2 * c) + 0.05


@efecto("stutter", "tiempo", "Stutter: repite un fragmento de pocos cuadros en cada beat (tartamudeo / freeze al beat).",
        disparo=True, alias=("repetir",),
        ejemplo={"efecto": "stutter", "cuadros": 3, "repeticiones": 2, "cada": 1},
        cuadros=Param(3, "Cuadros del fragmento (1 = freeze)", "int", minimo=1, maximo=15),
        repeticiones=Param(2, "Veces que se repite", "int", minimo=1, maximo=10),
        al_beat=Param(True, "En cada beat", "bool"),
        cada=Param(1, "Cada cuántos beats", minimo=0.25))
def stutter(i, ctx, comp):
    if ctx.congelar or ctx.negro:
        return
    k, r = int(i["cuadros"]), int(i["repeticiones"])
    ts = ctx.disparos(i)
    usados = -1
    for t in ts:
        F = int(round(t * ctx.fps))
        if F <= usados or F >= ctx.N - 1:
            continue
        comp.add_tiempo(f"loop=loop={r}:size={k}:start={F}")
        usados = F + k * (r + 1)
    if ts:
        comp.add_tiempo(f"setpts=N/{ctx.fps}/TB")


@efecto("eco", "tiempo", "Eco / estela: rastro de luz (lagfun) o imágenes fantasma (tmix).",
        alias=("estela", "echo"),
        ejemplo={"efecto": "eco", "modo": "luz", "decaimiento": 0.94},
        modo=Param("luz", "luz: estela de brillos (lagfun); fantasma: copias semitransparentes (tmix)", "enum",
                   ("luz", "fantasma")),
        decaimiento=Param(0.93, "Con luz: persistencia (0.8 corta, 0.98 larga)", minimo=0.5, maximo=0.995),
        cuadros=Param(6, "Con fantasma: cuadros mezclados", "int", minimo=2, maximo=16))
def eco(i, ctx, comp):
    en = _ven(i, ctx)
    if i["modo"] == "luz":
        comp.add_post(B.O_TIEMPO, f"lagfun=decay={n(i['decaimiento'])}{B.en(en)}")
    else:
        k = int(i["cuadros"])
        w = " ".join(str(k - j) for j in range(k))
        comp.add_post(B.O_TIEMPO, f"tmix=frames={k}:weights='{w}'{B.en(en)}")


@efecto("motion_blur", "tiempo", "Desenfoque de movimiento real (mezcla ponderada de cuadros consecutivos).",
        ejemplo={"efecto": "motion_blur", "cuadros": 3},
        cuadros=Param(3, "Cuadros mezclados (2-7)", "int", minimo=2, maximo=7))
def motion_blur(i, ctx, comp):
    k = int(i["cuadros"])
    mid = (k - 1) / 2
    w = " ".join(n(round(1 + (mid - abs(j - mid)), 2)) for j in range(k))
    comp.add_post(B.O_TIEMPO, f"tmix=frames={k}:weights='{w}'{B.en(_ven(i, ctx))}")


@efecto("strobe", "tiempo", "Estroboscopio: cuadros en negro o blanco al ritmo.",
        disparo=True, alias=("estrobo",),
        ejemplo={"efecto": "strobe", "color": "negro", "cada": 0.5},
        color=Param("negro", "negro o blanco", "enum", ("negro", "blanco")),
        cuadros=Param(2, "Cuadros apagados por golpe", "int", minimo=1, maximo=10),
        opacidad=Param(0.85, "Opacidad del apagón", minimo=0.05, maximo=1),
        al_beat=Param(True, "Al beat", "bool"),
        cada=Param(0.5, "Cada cuántos beats (0.5 = corcheas)", minimo=0.125))
def strobe(i, ctx, comp):
    ts = ctx.disparos(i)
    if not ts:
        return
    c = "black" if i["color"] == "negro" else "white"
    comp.add_post(B.O_GOLPE, f"drawbox=x=0:y=0:w=iw:h=ih:c={c}@{n(i['opacidad'])}:t=fill:"
                  f"enable='{ventanas(ts, 't', i['cuadros'] / ctx.fps)}'")


@efecto("frame_skip", "tiempo", "Salto de cuadros (animación 'en dos' o 'en tres'): movimiento entrecortado.",
        alias=("en_dos",), ejemplo={"efecto": "frame_skip", "paso": 3},
        paso=Param(2, "Mantiene cada cuadro N veces", "int", minimo=2, maximo=8))
def frame_skip(i, ctx, comp):
    k = int(i["paso"])
    en = _ven(i, ctx)
    if not en:
        comp.add_post(B.O_TIEMPO, f"fps={n(ctx.fps / k)},fps={ctx.fps}")
        return
    a, b, c = comp.et("fs"), comp.et("fs"), comp.et("fs")
    comp.add_post(B.O_TIEMPO, f"split[{a}][{b}];[{b}]fps={n(ctx.fps / k)},fps={ctx.fps}[{c}];"
                  f"[{a}][{c}]overlay=enable='{en}'")


@efecto("slowmo_suave", "tiempo", "Cámara lenta suave: interpola cuadros (mezcla barata o flujo óptico mci, muy lento).",
        costo="bajo", alias=("slowmo",),
        ejemplo={"efecto": "slowmo_suave", "velocidad": 0.4},
        velocidad=Param(0.4, "Velocidad (si la toma ya tiene velocidad < 1, se usa la de la toma)", minimo=0.05,
                        maximo=1),
        modo=Param("mezcla", "mezcla: fundido entre cuadros (rápido); mci: interpolación por movimiento "
                   "(~25x más lento, deforma el pixel art)", "enum", ("mezcla", "mci")))
def slowmo_suave(i, ctx, comp):
    if ctx.congelar or ctx.negro or ctx.rampa:
        return
    if (ctx.vel or 1) >= 0.999:
        comp.vel_override = i["velocidad"]
    if i["modo"] == "mci":
        comp.fps_override = f"minterpolate=fps={ctx.fps}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1"
    else:
        comp.fps_override = f"minterpolate=fps={ctx.fps}:mi_mode=blend"
