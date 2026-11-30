# -*- coding: utf-8 -*-
"""A) Efectos de CÁMARA. Casi todos modifican las expresiones de zoompan (variable {T} = segundos de la
toma) o agregan una rotación/traslación justo después del encuadre. No cuestan casi nada extra: el
zoompan a 2x ya se hacía en todas las tomas."""
from __future__ import annotations

import math

from . import bloques as B
from .nucleo import (EASINGS, Param, clip01, ease, efecto, golpes, n, par, prog, rad, ruido_suave,
                     ventanas)

T = "{T}"


def _env_ataque(t: float, ataque: float, v: str = T, curva="expo") -> str:
    """0 antes de t; sube con easing hasta 1 en `ataque` s; se queda en 1."""
    return ease(curva, prog(v, t, t + max(ataque, 1e-3)))


# ---------------------------------------------------------------------------------------------- zoom
@efecto("crash_zoom", "camara", "Zoom de golpe hacia el centro (o un punto) con desenfoque radial en el ataque.",
        costo="bajo", disparo=True, alias=("zoom_golpe",),
        ejemplo={"efecto": "crash_zoom", "fuerza": 0.35, "t": 0.0},
        fuerza=Param(0.35, "Zoom extra (0.35 = +35 %)", minimo=0, maximo=3),
        ataque=Param(0.09, "Segundos que tarda en llegar", minimo=0.01),
        retorno=Param(False, "Vuelve al encuadre original después", "bool"),
        mantener=Param(0.25, "Con retorno: segundos que se sostiene"),
        soltar=Param(0.35, "Con retorno: segundos que tarda en volver"),
        blur=Param(True, "Desenfoque radial durante el ataque", "bool"),
        x=Param(0.5, "Centro horizontal del zoom (0..1)", minimo=0, maximo=1),
        y=Param(0.5, "Centro vertical del zoom (0..1)", minimo=0, maximo=1))
def crash_zoom(i, ctx, comp):
    f = i["fuerza"]
    envs = []
    for t in ctx.disparos(i):
        e = _env_ataque(t, i["ataque"])
        if i["retorno"]:
            t2 = t + i["ataque"] + i["mantener"]
            e = f"{e}*(1-{ease('ease_in_out', prog(T, t2, t2 + i['soltar']))})"
        envs.append(e)
        if i["blur"]:
            B.zoom_radial(comp, B.O_OPT, fuerza=min(0.18, 0.25 * f + 0.03), pasos=3,
                          enable=f"between(t,{n(t)},{n(t + i['ataque'] + 0.05)})", cx=i["x"], cy=i["y"])
    if not envs:
        return
    comp.cam.zmul.append(f"1+{n(f)}*({'+'.join(envs)})")
    if (i["x"], i["y"]) != (0.5, 0.5):
        comp.cam.dx.append(f"{n((i['x'] - 0.5) * ctx.VW * 0.5)}*min(1,{'+'.join(envs)})")
        comp.cam.dy.append(f"{n((i['y'] - 0.5) * ctx.VH * 0.5)}*min(1,{'+'.join(envs)})")


@efecto("snap_zoom", "camara", "Zoom por escalones secos al beat (1x, 1.15x, 1.3x...) y vuelve a empezar.",
        disparo=True, ejemplo={"efecto": "snap_zoom", "paso": 0.12, "niveles": 3},
        paso=Param(0.12, "Zoom que suma cada escalón", minimo=0.01, maximo=1),
        niveles=Param(3, "Escalones antes de volver a 1x", "int", minimo=1, maximo=8),
        al_beat=Param(True, "Un escalón por beat", "bool"),
        cada=Param(1, "Cada cuántos beats", minimo=0.25))
def snap_zoom(i, ctx, comp):
    ts = ctx.disparos(i)
    if not ts:
        return
    k = int(i["niveles"])
    pasos = "+".join(f"gte({T},{n(t)})" for t in ts)
    comp.cam.zmul.append(f"1+{n(i['paso'])}*mod({pasos},{k + 1})")


@efecto("bounce", "camara", "Zoom pulsado al beat: pequeño golpe de zoom en cada beat que decae.",
        disparo=True, alias=("zoom_beat", "pulso"),
        ejemplo={"efecto": "bounce", "fuerza": 0.06, "cada": 1},
        fuerza=Param(0.06, "Zoom extra en el golpe", minimo=0, maximo=1),
        caida=Param(9.0, "Rapidez de la caída (1/s)", minimo=0.5),
        al_beat=Param(True, "En cada beat", "bool"),
        cada=Param(1, "Cada cuántos beats", minimo=0.25))
def bounce(i, ctx, comp):
    ts = ctx.disparos(i)
    if ts:
        comp.cam.zmul.append(f"1+{n(i['fuerza'])}*{golpes(ts, T, i['caida'], ataque=0.035)}")


@efecto("dolly_zoom", "camara", "Efecto vértigo: el centro conserva su tamaño mientras el fondo se estira "
        "(zoom + distorsión de lente animada).", costo="medio", alias=("vertigo",),
        ejemplo={"efecto": "dolly_zoom", "fuerza": 0.5},
        fuerza=Param(0.5, "Intensidad (0.2 sutil, 1 extremo)", minimo=0, maximo=1.5),
        sentido=Param("entra", "entra: el fondo se acerca; sale: se aleja", "enum", ("entra", "sale")),
        curva=Param("ease_in_out", "Curva", "enum", EASINGS))
def dolly_zoom(i, ctx, comp):
    a, b = i.a, i.b
    e = ease(i["curva"], prog(T, a, b))
    f = i["fuerza"]
    if i["sentido"] == "sale":
        e = f"(1-{e})"
    # el zoom crece; la distorsión de barril "devuelve" el centro a su tamaño y estira los bordes
    comp.cam.zmul.append(f"1+{n(0.30 * f)}*{e}")
    et = ease(i["curva"], prog("T", a, b))
    if i["sentido"] == "sale":
        et = f"(1-{et})"
    # el centro se "aleja" (compensa el zoom) y los bordes no: d = +(x-c)·k·(1 - r) con r normalizado (0 centro, 1 borde)
    k = 0.26 * f
    R = max(ctx.VW, ctx.VH) / 2
    r = f"min(1,hypot(({{u}}-0.5)*{n(ctx.VW / R)},({{v}}-0.5)*{n(ctx.VH / R)}))"
    ex = f"({{u}}-0.5)*{n(ctx.VW * k)}*{et}*(1-{r})"
    ey = f"({{v}}-0.5)*{n(ctx.VH * k)}*{et}*(1-{r})"
    B.desplazar(comp, B.O_DIST, ex, ey, enable=f"between(t,{n(a)},{n(b + 1)})")


@efecto("zoom_punto", "camara", "Zoom suave hacia un punto del cuadro (x, y de 0 a 1).",
        ejemplo={"efecto": "zoom_punto", "x": 0.3, "y": 0.6, "zoom": 1.7},
        x=Param(0.5, "Punto horizontal (0 = izquierda)", minimo=0, maximo=1),
        y=Param(0.5, "Punto vertical (0 = arriba)", minimo=0, maximo=1),
        zoom=Param(1.6, "Zoom final", minimo=1, maximo=6),
        zoom_ini=Param(1.0, "Zoom inicial", minimo=1, maximo=6),
        curva=Param("ease_in_out", "Curva", "enum", EASINGS))
def zoom_punto(i, ctx, comp):
    e = ease(i["curva"], prog(T, i.a, i.b))
    comp.cam.zoom_base = f"{n(i['zoom_ini'])}+({n(i['zoom'] - i['zoom_ini'])})*{e}"
    comp.cam.centro = (f"0.5+({n(i['x'] - 0.5)})*{e}", f"0.5+({n(i['y'] - 0.5)})*{e}")


@efecto("ken_burns", "camara", "Paneo + zoom lento con curva de easing (ease, back, elástico, rebote).",
        ejemplo={"efecto": "ken_burns", "zoom_ini": 1.0, "zoom_fin": 1.25, "x_ini": -0.6, "x_fin": 0.6,
                 "curva": "ease_in_out"},
        zoom_ini=Param(1.05, "Zoom inicial", minimo=1, maximo=6),
        zoom_fin=Param(1.25, "Zoom final", minimo=1, maximo=6),
        x_ini=Param(-0.5, "Posición horizontal inicial (-1..1 del margen)", minimo=-1, maximo=1),
        x_fin=Param(0.5, "Posición horizontal final", minimo=-1, maximo=1),
        y_ini=Param(0.0, "Posición vertical inicial", minimo=-1, maximo=1),
        y_fin=Param(0.0, "Posición vertical final", minimo=-1, maximo=1),
        curva=Param("ease_in_out", "Curva", "enum", EASINGS))
def ken_burns(i, ctx, comp):
    e = ease(i["curva"], prog(T, i.a, i.b))
    comp.cam.zoom_base = f"{n(i['zoom_ini'])}+({n(i['zoom_fin'] - i['zoom_ini'])})*{e}"
    comp.cam.pan_base = (f"{n(i['x_ini'])}+({n(i['x_fin'] - i['x_ini'])})*{e}",
                         f"{n(i['y_ini'])}+({n(i['y_fin'] - i['y_ini'])})*{e}")


@efecto("seguir", "camara", "Sigue al sujeto: encuadra el centroide del movimiento (OpenCV), suavizado.",
        costo="bajo", alias=("seguimiento",),
        ejemplo={"efecto": "seguir", "zoom": 1.5},
        zoom=Param(1.45, "Zoom del encuadre", minimo=1, maximo=4),
        suavizado=Param(0.6, "Segundos de suavizado de la trayectoria", minimo=0.1),
        fuerza=Param(0.85, "Cuánto sigue al sujeto (0 = centro fijo, 1 = total)", minimo=0, maximo=1))
def seguir(i, ctx, comp):
    if ctx.negro or not ctx.src:
        return
    from .seguimiento import centroides, expr_lineal
    dur_src = ctx.dur * (ctx.vel or 1) + 0.3
    c = centroides(ctx.src, ctx.ss, dur_src, ctx.recorte, ctx.cache_dir, suavizado=i["suavizado"])
    # tiempo de fuente -> tiempo de toma
    v = ctx.vel or 1
    ts = [t / v for t in c["t"]]
    f = i["fuerza"]
    xs = [0.5 + (x - 0.5) * f for x in c["x"]]
    ys = [0.5 + (y - 0.5) * f for y in c["y"]]
    comp.cam.zoom_base = n(i["zoom"])
    comp.cam.centro = (expr_lineal(ts, xs, T), expr_lineal(ts, ys, T))


# ---------------------------------------------------------------------------------------------- movimiento
@efecto("camara_mano", "camara", "Cámara en mano orgánica (ruido suave tipo perlin en x, y y giro).",
        alias=("handheld",), ejemplo={"efecto": "camara_mano", "fuerza": 10},
        fuerza=Param(10.0, "Amplitud en px (referencia 1920)", minimo=0, maximo=80),
        velocidad=Param(1.0, "Rapidez del movimiento", minimo=0.1, maximo=6),
        giro=Param(0.4, "Giro máximo en grados (0 = sin rotación)", minimo=0, maximo=5))
def camara_mano(i, ctx, comp):
    A = ctx.px(i["fuerza"])
    sem = ctx.semilla("mano", i.idx)
    v = i["velocidad"]
    win = f"between({T},{n(i.a)},{n(i.b)})" if (i.a > 0 or i.b < ctx.dur - 1e-3) else "1"
    comp.cam.dx.append(f"{n(A)}*{ruido_suave(T, sem, v)}*{win}")
    comp.cam.dy.append(f"{n(A * 0.7)}*{ruido_suave(T, sem // 7 + 13, v * 0.9)}*{win}")
    comp.cam.marg_x = max(comp.cam.marg_x, A * 1.05)
    comp.cam.marg_y = max(comp.cam.marg_y, A * 0.75)
    if i["giro"] > 0:
        g = rad(i["giro"])
        wt = f"between(t,{n(i.a)},{n(i.b)})" if win != "1" else "1"
        comp.cam.rot.append(f"{n(g)}*{ruido_suave('t', sem // 3 + 5, v * 0.7)}*{wt}")
        comp.cam.rot_max = max(comp.cam.rot_max, g)


@efecto("shake_impacto", "camara", "Sacudón direccional por impacto con decaimiento (ángulo, fuerza, frecuencia).",
        disparo=True, alias=("shake_dir",),
        ejemplo={"efecto": "shake_impacto", "fuerza": 30, "angulo": 90, "al_beat": True, "cada": 4},
        fuerza=Param(28.0, "Amplitud en px (referencia 1920)", minimo=0, maximo=200),
        angulo=Param(20.0, "Dirección en grados (0 = horizontal, 90 = vertical)"),
        caida=Param(7.0, "Rapidez del decaimiento (1/s)", minimo=0.5),
        frecuencia=Param(14.0, "Oscilaciones por segundo", minimo=1, maximo=40))
def shake_impacto(i, ctx, comp):
    ts = ctx.disparos(i)
    if not ts:
        return
    A = ctx.px(i["fuerza"])
    a = rad(i["angulo"])
    w = 2 * math.pi * i["frecuencia"]
    osc = "+".join(f"gte({T},{n(t)})*exp(-({T}-{n(t)})*{n(i['caida'])})*sin(({T}-{n(t)})*{n(w)})" for t in ts)
    osc2 = "+".join(f"gte({T},{n(t)})*exp(-({T}-{n(t)})*{n(i['caida'])})*sin(({T}-{n(t)})*{n(w * 1.37)}+1.3)"
                    for t in ts)
    cx, cy = math.cos(a), math.sin(a)
    comp.cam.dx.append(f"{n(A * cx)}*({osc})+{n(A * 0.18 * -cy)}*({osc2})")
    comp.cam.dy.append(f"{n(A * cy)}*({osc})+{n(A * 0.18 * cx)}*({osc2})")
    comp.cam.marg_x = max(comp.cam.marg_x, A * (abs(cx) + 0.2))
    comp.cam.marg_y = max(comp.cam.marg_y, A * (abs(cy) + 0.2))


@efecto("roll", "camara", "Rotación de cámara (roll) animada: ida, vuelta u oscilación.",
        costo="bajo", alias=("rotacion",),
        ejemplo={"efecto": "roll", "grados": 8, "modo": "oscilar"},
        grados=Param(8.0, "Ángulo máximo en grados", minimo=-45, maximo=45),
        modo=Param("ida", "ida: 0→grados; vuelta: grados→0; oscilar: ±grados", "enum", ("ida", "vuelta", "oscilar")),
        ciclos=Param(1.0, "Con oscilar: ciclos completos en la ventana", minimo=0.25),
        curva=Param("ease_in_out", "Curva", "enum", EASINGS))
def roll(i, ctx, comp):
    g = rad(i["grados"])
    p = prog("t", i.a, i.b)
    if i["modo"] == "ida":
        e = ease(i["curva"], p)
    elif i["modo"] == "vuelta":
        e = f"(1-{ease(i['curva'], p)})"
    else:
        e = f"sin(2*PI*{n(i['ciclos'])}*{p})"
    comp.cam.rot.append(f"{n(g)}*{e}")
    comp.cam.rot_max = max(comp.cam.rot_max, abs(g))


@efecto("dutch", "camara", "Dutch tilt: la cámara se inclina y se queda inclinada con una deriva lenta.",
        costo="bajo", alias=("dutch_tilt",),
        ejemplo={"efecto": "dutch", "grados": -7},
        grados=Param(-6.0, "Inclinación en grados", minimo=-30, maximo=30),
        entrada=Param(0.5, "Segundos que tarda en inclinarse", minimo=0),
        deriva=Param(1.0, "Deriva lenta en grados", minimo=0, maximo=10))
def dutch(i, ctx, comp):
    g = rad(i["grados"])
    e = ease("ease_out", prog("t", i.a, i.a + max(i["entrada"], 1e-3)))
    d = rad(i["deriva"])
    comp.cam.rot.append(f"{n(g)}*{e}+{n(d)}*sin((t-{n(i.a)})*0.9)*{e}")
    comp.cam.rot_max = max(comp.cam.rot_max, abs(g) + d)


@efecto("whip_pan", "camara", "Whip pan: barrido rápido con desenfoque de movimiento direccional (salida, entrada o ambos).",
        costo="bajo", alias=("latigazo",),
        ejemplo={"efecto": "whip_pan", "modo": "salida", "direccion": "izq", "dur": 0.3},
        modo=Param("salida", "salida: al final de la ventana; entrada: al inicio; ambos", "enum",
                   ("salida", "entrada", "ambos")),
        direccion=Param("izq", "Hacia dónde gira la cámara", "enum", ("izq", "der", "arriba", "abajo")),
        dur=Param(0.3, "Duración del barrido (s)", minimo=0.08, maximo=2),
        blur=Param(60.0, "Desenfoque máximo en px (referencia 1920)", minimo=0, maximo=200))
def whip_pan(i, ctx, comp):
    VW, VH = ctx.VW, ctx.VH
    d = min(i["dur"], i.b - i.a)
    horiz = i["direccion"] in ("izq", "der")
    L = VW if horiz else VH
    sg = 1 if i["direccion"] in ("der", "abajo") else -1
    partes, zonas = [], []
    if i["modo"] in ("salida", "ambos"):
        a = i.b - d
        partes.append(f"between(t,{n(a)},{n(i.b)})*{n(sg * L)}*{ease('ease_in', prog('t', a, i.b))}")
        zonas.append((a, i.b, "in"))
    if i["modo"] in ("entrada", "ambos"):
        b = i.a + d
        partes.append(f"between(t,{n(i.a)},{n(b)})*{n(-sg * L)}*(1-{ease('ease_out', prog('t', i.a, b))})")
        zonas.append((i.a, b, "out"))
    off = "+".join(partes)
    x1, x2, x3 = comp.et("wp"), comp.et("wp"), comp.et("wp")
    if horiz:
        seg = (f"split=3[{x1}][{x2}][{x3}];[{x1}]hflip[{x1}f];[{x3}]hflip[{x3}f];"
               f"[{x1}f][{x2}][{x3}f]hstack=3,crop={VW}:{VH}:x='{VW}+({off})':y=0")
    else:
        seg = (f"split=3[{x1}][{x2}][{x3}];[{x1}]vflip[{x1}f];[{x3}]vflip[{x3}f];"
               f"[{x1}f][{x2}][{x3}f]vstack=3,crop={VW}:{VH}:x=0:y='{VH}+({off})'")
    comp.add_post(B.O_ROT, seg)
    R = ctx.px(i["blur"])
    if R >= 1:
        ang = 0 if horiz else 90
        for a, b, _ in zonas:
            m = (a + b) / 2
            comp.add_post(B.O_ROT + 0.5, f"dblur=angle={ang}:radius={n(max(2, R * 0.35))}:enable='between(t,{n(a)},{n(b)})'")
            comp.add_post(B.O_ROT + 0.6, f"dblur=angle={ang}:radius={n(R)}:enable='between(t,{n(m - d * 0.25)},{n(m + d * 0.25)})'")


# ---------------------------------------------------------------------------------------------- óptica
@efecto("rack_focus", "camara", "Rack focus: el desenfoque entra o sale (con respiración de foco).",
        ejemplo={"efecto": "rack_focus", "modo": "entra", "dur": 0.8},
        modo=Param("entra", "entra: de borroso a nítido; sale: de nítido a borroso", "enum", ("entra", "sale")),
        radio=Param(14.0, "Desenfoque máximo (sigma, referencia 1920)", minimo=1, maximo=60),
        dur=Param(0.8, "Segundos del cambio de foco", minimo=0.05))
def rack_focus(i, ctx, comp):
    a = i.a if i["modo"] == "entra" else max(i.a, i.b - i["dur"])
    d = min(i["dur"], i.b - i.a)
    s1, s2, bl = comp.et("rf"), comp.et("rf"), comp.et("rf")
    fade = "out" if i["modo"] == "entra" else "in"
    seg = (f"split[{s1}][{s2}];[{s2}]gblur=sigma={n(ctx.px(i['radio']))},format=yuva420p,"
           f"fade={fade}:st={n(a)}:d={n(d)}:alpha=1[{bl}];[{s1}][{bl}]overlay=format=auto")
    comp.add_post(B.O_OPT, seg)
    e = ease("ease_in_out", prog(T, a, a + d))
    comp.cam.zmul.append(f"1+0.025*{e if i['modo'] == 'entra' else f'(1-{e})'}")


@efecto("tilt_shift", "camara", "Tilt-shift (maqueta): franja nítida y el resto desenfocado, color más vivo.",
        costo="bajo", ejemplo={"efecto": "tilt_shift", "centro": 0.6, "ancho": 0.3},
        centro=Param(0.58, "Centro vertical de la franja nítida (0..1)", minimo=0, maximo=1),
        ancho=Param(0.28, "Alto de la franja nítida (0..1)", minimo=0.02, maximo=1),
        radio=Param(9.0, "Desenfoque fuera de la franja", minimo=1, maximo=40),
        saturacion=Param(1.3, "Saturación extra", minimo=0, maximo=3))
def tilt_shift(i, ctx, comp):
    w, h = 64, max(8, int(64 * ctx.VH / ctx.VW))
    c, an = i["centro"], i["ancho"]
    s1, s2, m, bl = comp.et("ts"), comp.et("ts"), comp.et("ts"), comp.et("ts")
    en = B.en(f"between(t,{n(i.a)},{n(i.b)})") if (i.a > 0 or i.b < ctx.dur - 1e-3) else ""
    seg = (f"eq=saturation={n(i['saturacion'])}:contrast=1.06{en},split[{s1}][{s2}];"
           f"color=c=black:s={w}x{h}:r={ctx.fps}:d={n(ctx.dur + 0.5)},format=gray,"
           f"geq=lum='255*clip((abs(Y/H-{n(c)})-{n(an / 2)})/{n(max(an * 0.8, 0.05))},0,1)',"
           f"scale={ctx.VW}:{ctx.VH}:flags=bicubic[{m}];"
           f"[{s2}]gblur=sigma={n(ctx.px(i['radio']))}[{bl}0];[{bl}0][{m}]alphamerge[{bl}];"
           f"[{s1}][{bl}]overlay=format=auto{en}")
    comp.add_post(B.O_OPT, seg)


@efecto("parallax", "camara", "Parallax falso 2.5D / órbita: el suelo se mueve más que el cielo (desplazamiento por altura).",
        costo="medio", alias=("orbita",),
        ejemplo={"efecto": "parallax", "fuerza": 40, "modo": "orbita"},
        fuerza=Param(36.0, "Desplazamiento máximo del primer plano en px (referencia 1920)", minimo=0, maximo=120),
        modo=Param("orbita", "orbita: vaivén lateral; barrido: un solo recorrido", "enum", ("orbita", "barrido")),
        ciclos=Param(0.5, "Con orbita: vaivenes en la ventana", minimo=0.1),
        profundidad=Param(1.6, "Curva de profundidad (más = más diferencia suelo/cielo)", minimo=0.5, maximo=4),
        desenfoque_fondo=Param(0.0, "Desenfoque del fondo (sigma) para separar capas", minimo=0, maximo=20))
def parallax(i, ctx, comp):
    A = min(ctx.px(i["fuerza"]), 120)
    p = prog("T", i.a, i.b)
    mov = f"sin(2*PI*{n(i['ciclos'])}*{p}-PI/2*{n(i['ciclos'] > 0)})" if i["modo"] == "orbita" else f"(2*{p}-1)"
    k = i["profundidad"]
    ex = f"{n(A)}*(pow({{v}},{n(k)})-0.35)*{mov}"
    B.desplazar(comp, B.O_DIST, ex, "0", borde="mirror")
    comp.cam.zmul.append("1.03")
    if i["desenfoque_fondo"] > 0:
        w, h = 64, max(8, int(64 * ctx.VH / ctx.VW))
        s1, s2, m, bl = comp.et("px"), comp.et("px"), comp.et("px"), comp.et("px")
        seg = (f"split[{s1}][{s2}];color=c=black:s={w}x{h}:r={ctx.fps}:d={n(ctx.dur + 0.5)},format=gray,"
               f"geq=lum='255*clip(1-Y/H/0.55,0,1)',scale={ctx.VW}:{ctx.VH}:flags=bicubic[{m}];"
               f"[{s2}]gblur=sigma={n(ctx.px(i['desenfoque_fondo']))}[{bl}0];[{bl}0][{m}]alphamerge[{bl}];"
               f"[{s1}][{bl}]overlay=format=auto")
        comp.add_post(B.O_OPT, seg)


@efecto("impact_frame", "camara", "Impact frame: 1-3 cuadros invertidos o en alto contraste en el golpe (estilo anime).",
        disparo=True, alias=("cuadro_impacto",),
        ejemplo={"efecto": "impact_frame", "modo": "bn", "cuadros": 2},
        modo=Param("bn", "bn: blanco y negro duro; invertir: negativo; rojo: rojo y negro", "enum",
                   ("bn", "invertir", "rojo")),
        cuadros=Param(2, "Cuadros de duración", "int", minimo=1, maximo=8),
        umbral=Param(0.45, "Con bn/rojo: umbral de luz", minimo=0.05, maximo=0.95))
def impact_frame(i, ctx, comp):
    ts = ctx.disparos(i)
    if not ts:
        return
    d = i["cuadros"] / ctx.fps
    en = ventanas(ts, "t", d)
    u = int(255 * i["umbral"])
    if i["modo"] == "invertir":
        comp.add_post(B.O_GOLPE, f"lutyuv=y=negval:u=negval:v=negval:enable='{en}'")
    elif i["modo"] == "bn":
        comp.add_post(B.O_GOLPE, f"lutyuv=y='if(gt(val,{u}),235,16)':u=128:v=128:enable='{en}'")
    else:
        comp.add_post(B.O_GOLPE, f"lutyuv=y='if(gt(val,{u}),82,16)':u='if(gt(val,0),90,90)':v=240:enable='{en}'")
    comp.cam.zmul.append(f"1+0.04*{golpes(ts, T, 30)}")


@efecto("reencuadre", "camara", "Reencuadre profesional horizontal -> vertical o cuadrado: auto (elige por toma), pila "
        "(gameplay completo arriba + acción ampliada abajo), fondo (cuadro completo sobre fondo desenfocado, con "
        "zoom del HUD), seguir (recorte que sigue al sujeto sin tirones), mixto o centro.", costo="bajo",
        alias=("reencuadre_9x16",),
        ejemplo={"efecto": "reencuadre", "modo": "auto"},
        modo=Param("seguir", "auto: elige por toma (pila o fondo si el recorte perdería mucho; seguir solo con acción "
                   "centrada); pila: gameplay a lo ancho arriba + recorte ampliado que sigue la acción abajo; fondo: "
                   "cuadro completo + fondo desenfocado; seguir: recorte que sigue al sujeto; mixto: recorte amplio + "
                   "fondo; centro: recorte fijo al centro", "enum",
                   ("seguir", "fondo", "mixto", "centro", "pila", "auto")),
        suavizado=Param(1.0, "Segundos de suavizado del seguimiento", minimo=0.1),
        amplitud=Param(1.8, "Con mixto: cuánto más ancho que 9:16 es el recorte", minimo=1, maximo=4),
        velocidad_max=Param(0.35, "Velocidad máxima de la cámara que sigue (anchos de fuente por segundo)",
                            minimo=0.05, maximo=3),
        anticipacion=Param(0.3, "Segundos que la cámara se adelanta al sujeto", minimo=0, maximo=2),
        posicion=Param("centro", "Con fondo: franja del gameplay al centro o arriba (deja abajo un panel para "
                       "títulos)", "enum", ("centro", "arriba")),
        zoom_pila=Param(1.3, "Con pila: acercamiento del panel de acción de abajo", minimo=1, maximo=4),
        hud=Param("auto", "Inserto ampliado del HUD del juego (con fondo): auto (el panel de la derecha si se detecta), "
                  "derecha, centro, izquierda o no", "enum", ("auto", "derecha", "centro", "izquierda", "no")))
def reencuadre(i, ctx, comp):
    if ctx.negro or not ctx.src:
        return
    from .seguimiento import centroides, detectar_hud, dimensiones, dispersion, expr_lineal, trayectoria
    W0, H0 = dimensiones(ctx.src)
    from videostudio.engine.recorte import tamano as tamano_recorte
    W0, H0 = tamano_recorte(W0, H0, ctx.recorte)
    VW, VH = ctx.VW, ctx.VH
    ar_out, ar_src = VW / VH, W0 / H0
    if abs(ar_out / ar_src - 1) < 0.08:
        return
    modo = i["modo"]
    cache = {}

    def hud_info():
        if "hud" not in cache:
            try:
                cache["hud"] = detectar_hud(ctx.src, ctx.recorte, ctx.cache_dir)
            except Exception:
                cache["hud"] = None
        return cache["hud"]

    def seg():
        if "c" not in cache:
            dur_src = ctx.dur * (ctx.vel or 1) + 0.3
            ex = 0.0
            if modo != "seguir" or i["hud"] != "no":      # el HUD animado (combos, monedas) no guía a la cámara
                h = hud_info()
                ex = min(0.35, h["caja"][3]) if h else 0.0
            cache["c"] = centroides(ctx.src, ctx.ss, dur_src, ctx.recorte, ctx.cache_dir, suavizado=i["suavizado"],
                                    excluir_y=ex)
        return cache["c"]

    def expr_x(cw):
        c = seg()
        return expr_lineal(c["t"], trayectoria(c, cw, W0, i["velocidad_max"], i["anticipacion"]), "t")

    def en_juego():
        """Con HUD detectado, la toma debe mostrarlo (gameplay): en menús y cinemáticas no se recorta."""
        h = hud_info()
        if not h or not h.get("firmas"):
            return True
        from .seguimiento import hud_visible
        return any(hud_visible(ctx.src, ctx.ss + 0.1, ctx.recorte, p, f) for p, f in zip(h["partes"], h["firmas"])
                   if p[2] - p[0] > 0.08)

    if modo == "auto":
        r = ar_src / ar_out
        frac = 1 / r
        media, rango = dispersion(seg())
        if r <= 1.9:
            modo = "seguir" if rango < frac * 0.8 else "fondo"
        elif r <= 3.3 and rango < frac * 0.5 and abs(media - 0.5) < 0.2 and ctx.dur <= 2.0 and en_juego():
            # (16:9 -> 9:16 a lo mucho; con 2.39-2.46:1 el recorte pierde demasiado y los menús dan falsos
            # positivos: ahí siempre pila o fondo)
            modo = "seguir"                        # acción centrada y compacta: recorte a pantalla completa
        elif ar_src > ar_out and ctx.dur >= 1.0:
            modo = "pila"
        else:
            modo = "fondo"
    if modo in ("seguir", "centro", "mixto"):
        ancho = ar_out * H0 * (i["amplitud"] if modo == "mixto" else 1.0)
        ancho = min(W0, ancho)
        cw, ch = par(ancho), par(min(H0, ancho / ar_out if modo != "mixto" else H0))
        xe = n((W0 - cw) / 2) if modo == "centro" else expr_x(cw)
        base = f"setpts=PTS-STARTPTS,crop={cw}:{ch}:x='{xe}':y={n((H0 - ch) / 2)}"
        if modo != "mixto":
            comp.add_fuente(base)
            return
        # mixto: recorte amplio encajado en el ancho, fondo desenfocado arriba y abajo
        a, b2, f = comp.et("rq"), comp.et("rq"), comp.et("rq")
        comp.add_fuente(f"{base},split[{a}][{b2}];[{b2}]scale={VW // 4}:{VH // 4},boxblur=8:2,"
                        f"eq=brightness=-0.18:saturation=0.8,scale={VW}:{VH}[{f}];"
                        f"[{a}]scale={VW}:-2[{a}s];[{f}][{a}s]overlay=0:(H-h)/2")
        return
    fondo_blur = (f"scale={VW // 4}:{VH // 4}:force_original_aspect_ratio=increase,crop={VW // 4}:{VH // 4},"
                  f"boxblur=10:2,eq=brightness=-0.22:saturation=0.85,scale={VW}:{VH}")
    if modo == "pila" and ar_src > ar_out:
        # arriba: el gameplay completo a lo ancho (HUD incluido); abajo: la acción ampliada, siguiendo al sujeto
        hb = par(VW * H0 / W0)
        y0 = par(VH * (0.12 if VH > VW * 1.3 else 0.03))
        gap = par(max(4, VH * 0.006))
        hz = par(VH - y0 - hb - gap)
        if hz < VH * 0.2:
            modo = "fondo"
        else:
            ch = H0 / i["zoom_pila"]
            cw = ch * VW / hz
            if cw > W0:
                cw = W0
                ch = cw * hz / VW
            cw, ch = par(cw), par(min(ch, H0))
            c = seg()
            ys = trayectoria({"t": c["t"], "x": c["y"]}, ch, H0, i["velocidad_max"], i["anticipacion"])
            ye = expr_lineal(c["t"], ys, "t") if ch < H0 - 2 else "0"
            a, b2, z, f = comp.et("rq"), comp.et("rq"), comp.et("rq"), comp.et("rq")
            comp.add_fuente(
                f"setpts=PTS-STARTPTS,split=3[{a}][{b2}][{z}];[{b2}]{fondo_blur}[{f}];"
                f"[{z}]crop={cw}:{ch}:x='{expr_x(cw)}':y='{ye}',scale={VW}:{hz}:flags=lanczos[{z}s];"
                f"[{a}]scale={VW}:{hb}:flags=lanczos[{a}s];[{f}][{a}s]overlay=0:{y0}[{f}2];"
                f"[{f}2][{z}s]overlay=0:{y0 + hb + gap}")
            return
    # fondo: cuadro completo (al centro o arriba) + el mismo cuadro ampliado y desenfocado detrás + inserto del HUD
    a, b2, f = comp.et("rq"), comp.et("rq"), comp.et("rq")
    ancho_completo = ar_src > ar_out
    fit = f"scale={VW}:-2" if ancho_completo else f"scale=-2:{VH}"
    hb = par(VW * H0 / W0) if ancho_completo else VH
    yb = (VH - hb) / 2 if i["posicion"] == "centro" else VH * 0.14
    yb = par(max(0, yb))
    hud = None
    lado = i["hud"]
    libre = yb - VH * 0.12                     # alto libre sobre la franja (debajo de la interfaz de arriba)
    if lado != "no" and ancho_completo and libre > VH * 0.08:
        info = hud_info()
        if info and info.get("partes"):
            firmas = info.get("firmas") or [None] * len(info["partes"])
            ps = [(p, fi) for p, fi in zip(info["partes"], firmas) if (p[2] - p[0]) > 0.08]
            if ps:
                if lado in ("auto", "derecha"):
                    hud, fi = max(ps, key=lambda q: (q[0][0] + q[0][2]))
                elif lado == "izquierda":
                    hud, fi = min(ps, key=lambda q: q[0][0])
                else:
                    hud, fi = min(ps, key=lambda q: abs((q[0][0] + q[0][2]) / 2 - 0.5))
                # solo si ESTA toma muestra el HUD (no en menús, cinemáticas ni otros videos)
                from .seguimiento import hud_visible
                if fi is not None and not hud_visible(ctx.src, ctx.ss + 0.1, ctx.recorte, hud, fi):
                    hud = None
    if hud is None:
        comp.add_fuente(f"setpts=PTS-STARTPTS,split[{a}][{b2}];[{b2}]{fondo_blur}[{f}];[{a}]{fit}[{a}s];"
                        f"[{f}][{a}s]overlay=(W-w)/2:{yb if ancho_completo else '(H-h)/2'}")
        return
    hx0, hy0, hx1, hy1 = hud
    cw, ch = par((hx1 - hx0) * W0), par((hy1 - hy0) * H0)
    wi = par(min(VW * 0.62, cw * min(2.5, libre * 0.8 / max(ch, 1))))
    hi = par(wi * ch / cw)
    yi = par(yb - hi - VH * 0.025)
    h_ = comp.et("rq")
    comp.add_fuente(f"setpts=PTS-STARTPTS,split=3[{a}][{b2}][{h_}];[{b2}]{fondo_blur}[{f}];[{a}]{fit}[{a}s];"
                    f"[{h_}]crop={cw}:{ch}:{par(hx0 * W0)}:{par(hy0 * H0)},scale={wi}:{hi}:flags=lanczos[{h_}s];"
                    f"[{f}][{a}s]overlay=(W-w)/2:{yb}[{f}2];[{f}2][{h_}s]overlay=(W-w)/2:{yi}")
