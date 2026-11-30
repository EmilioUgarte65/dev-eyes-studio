# -*- coding: utf-8 -*-
"""C) ESTILO Y GLITCH: glitch digital, RGB split animado, aberración cromática, datamosh simulado, VHS,
CRT/arcade, pixelado al beat, grano, bloom, halation, light leaks, lens flare, inversión y flash."""
from __future__ import annotations

import os

from . import bloques as B
from . import capas
from .nucleo import (Param, efecto, golpes, hash01, hex_rgb, n, par, ruta_ff, ventanas)


def _en(i, ctx, var="t"):
    if i.a <= 1e-3 and i.b >= ctx.dur - 1e-3:
        return None
    return f"between({var},{n(i.a)},{n(i.b)})"


def _rafagas(i, ctx, dur, var="t"):
    """Expresión de las ventanas de ráfaga: disparos + duración; o toda la ventana si continuo."""
    if i.p.get("continuo"):
        return _en(i, ctx, var) or "1"
    return ventanas(ctx.disparos(i), var, dur)


# ---------------------------------------------------------------------------------------------- glitch
@efecto("glitch", "estilo", "Glitch digital: franjas desplazadas, bloques intercambiados, RGB separado y ruido.",
        costo="medio", disparo=True,
        ejemplo={"efecto": "glitch", "intensidad": 0.7, "al_beat": True, "cada": 2},
        intensidad=Param(0.6, "0.2 sutil, 1 destructivo", minimo=0, maximo=1.5),
        dur=Param(0.22, "Duración de cada ráfaga (s)", minimo=0.03, maximo=3),
        continuo=Param(False, "Glitch continuo en toda la ventana (en vez de ráfagas)", "bool"))
def glitch(i, ctx, comp):
    ts = ctx.disparos(i)
    if not ts and not i["continuo"]:
        return
    k = i["intensidad"]
    en = _rafagas(i, ctx, i["dur"])
    enT = _rafagas(i, ctx, i["dur"], "T")
    sem = ctx.semilla("glitch", i.idx) % 997
    # 1) franjas horizontales desplazadas (mapa por filas, cambia 15 veces por segundo)
    fila = "floor({v}*28)"
    paso = "floor(T*15)"
    h1 = hash01(f"{fila}*7.1+{paso}*13.7", sem)
    h2 = hash01(f"{fila}*3.3+{paso}*5.9", sem + 11)
    A = min(127, ctx.px(160) * k)
    ex = f"({enT})*gt({h1},{n(0.8 - 0.15 * min(k, 1))})*(2*{h2}-1)*{n(A)}"
    B.desplazar(comp, B.O_TEXTURA, ex, "0", enable=en, borde="wrap", escala=4, interp="neighbor")
    # 2) bloques intercambiados
    VW, VH = ctx.VW, ctx.VH
    for j in range(3):
        bw, bh = par(VW * (0.12 + 0.08 * j)), par(VH * (0.05 + 0.03 * j))
        hx1 = hash01(f"n*{1.7 + j}+{j * 31}", sem + j)
        hy1 = hash01(f"n*{2.3 + j}+{j * 17}", sem + 2 * j)
        hx2 = hash01(f"n*{3.1 + j}+{j * 7}", sem + 3 * j)
        hy2 = hash01(f"n*{1.3 + j}+{j * 5}", sem + 4 * j)
        comp.add_post(B.O_TEXTURA + 0.1, f"swaprect=w={bw}:h={bh}:x1='floor({hx1}*{VW - bw})':y1='floor({hy1}*{VH - bh})':"
                      f"x2='floor({hx2}*{VW - bw})':y2='floor({hy2}*{VH - bh})':enable='({en})*lt(mod(n,{3 + j}),2)'")
    # 3) RGB separado y ruido digital
    s = max(2, int(ctx.px(14) * k))
    comp.add_post(B.O_TEXTURA + 0.2, f"rgbashift=rh={s}:bh=-{s}:rv=-{s // 3}:enable='({en})*lt(mod(n,4),2)',"
                  f"rgbashift=rh=-{s // 2}:gh={s // 2}:bv={s // 3}:enable='({en})*gte(mod(n,4),2)',"
                  f"noise=c0s={int(18 * k)}:c0f=t+u:enable='{en}'")


@efecto("rgb_split", "estilo", "Separación RGB animada (canales rojo y azul que se abren al beat).",
        disparo=True, alias=("split_rgb",),
        ejemplo={"efecto": "rgb_split", "fuerza": 14, "al_beat": True},
        fuerza=Param(12.0, "Separación máxima en px (referencia 1920)", minimo=0, maximo=80),
        base=Param(0.25, "Separación permanente (0..1 de la máxima)", minimo=0, maximo=1),
        caida=Param(7.0, "Rapidez con que se cierra tras el golpe", minimo=0.5),
        al_beat=Param(True, "Se abre en cada beat", "bool"),
        cada=Param(1, "Cada cuántos beats", minimo=0.25))
def rgb_split(i, ctx, comp):
    A = max(1.0, ctx.px(i["fuerza"]))
    M = int(A) + 2
    ts = ctx.disparos(i)
    env = golpes(ts, "t", i["caida"], ataque=0.02) if ts else "0"
    off = f"{n(A)}*({n(i['base'])}+{n(1 - i['base'])}*min(1,{env}))*(0.8+0.2*sin(t*9))"
    en = _en(i, ctx)
    if en:
        off = f"({off})*{en}"
    r, g, b, r2, b2 = (comp.et("rs") for _ in range(5))
    comp.add_post(B.O_TEXTURA, f"format=gbrp,extractplanes=r+g+b[{r}][{g}][{b}];"
                  f"[{r}]pad=iw+{2 * M}:ih:{M}:0,crop=iw-{2 * M}:ih:x='{M}+{off}':y=0[{r2}];"
                  f"[{b}]pad=iw+{2 * M}:ih:{M}:0,crop=iw-{2 * M}:ih:x='{M}-({off})':y=0[{b2}];"
                  f"[{g}][{b2}][{r2}]mergeplanes=0x001020:gbrp,format=yuv420p")


@efecto("aberracion", "estilo", "Aberración cromática radial (los bordes se separan en rojo/azul, como un lente).", costo="medio",
        alias=("aberracion_cromatica",),
        ejemplo={"efecto": "aberracion", "fuerza": 0.6},
        fuerza=Param(0.5, "0.2 sutil, 1 fuerte", minimo=0, maximo=3))
def aberracion(i, ctx, comp):
    VW, VH = ctx.VW, ctx.VH
    s = 0.006 * i["fuerza"]
    r, g, b, r2, g2 = (comp.et("ab") for _ in range(5))
    Wr, Hr = par(VW * (1 + 2 * s)), par(VH * (1 + 2 * s))
    Wg, Hg = par(VW * (1 + s)), par(VH * (1 + s))
    en = _en(i, ctx)
    seg = (f"format=gbrp,extractplanes=r+g+b[{r}][{g}][{b}];"
           f"[{r}]scale={Wr}:{Hr},crop={VW}:{VH},setsar=1[{r2}];[{g}]scale={Wg}:{Hg},crop={VW}:{VH},setsar=1[{g2}];"
           f"[{b}]setsar=1[{b}s];[{g2}][{b}s][{r2}]mergeplanes=0x001020:gbrp,format=yuv420p")
    if en:
        a0, a1, o = comp.et("ab"), comp.et("ab"), comp.et("ab")
        seg = f"split[{a0}][{a1}];[{a1}]{seg}[{o}];[{a0}][{o}]overlay=enable='{en}'"
    comp.add_post(B.O_TEXTURA + 0.3, seg)


@efecto("datamosh", "estilo", "Datamosh simulado: los píxeles se arrastran y derriten siguiendo la imagen (melt).",
        costo="medio", ejemplo={"efecto": "datamosh", "fuerza": 0.7},
        fuerza=Param(0.4, "Cuánto se derrite", minimo=0, maximo=1.5),
        arrastre=Param(4, "Cuadros que se arrastran (estela)", "int", minimo=1, maximo=10))
def datamosh(i, ctx, comp):
    VW, VH = ctx.VW, ctx.VH
    w, h = par(VW / 8), par(VH / 8)
    k = i["fuerza"]
    a, b, c, s, mx, my = (comp.et("dm") for _ in range(6))
    en = _en(i, ctx)
    arr = int(i["arrastre"])
    pesos = " ".join(str(arr - j) for j in range(arr))
    seg = (f"format=gbrp,split=3[{a}][{b}][{c}];[{a}]tmix=frames={arr}:weights='{pesos}'[{s}];"
           f"[{b}]scale={w}:{h},format=gray,gblur=sigma=1.5,lutyuv=y='clip(128+(val-128)*{n(1.6 * k)},0,255)',"
           f"scale={VW}:{VH}:flags=neighbor,format=gbrp[{mx}];"
           f"[{c}]scale={w}:{h},format=gray,gblur=sigma=2,lutyuv=y='clip(128+(val-110)*{n(1.1 * k)},0,255)',"
           f"scale={VW}:{VH}:flags=neighbor,format=gbrp[{my}];[{s}][{mx}][{my}]displace=edge=smear,format=yuv420p")
    a0, a1, o = comp.et("dm"), comp.et("dm"), comp.et("dm")
    seg = f"split[{a0}][{a1}];[{a1}]{seg}[{o}];[{a0}][{o}]overlay{('=enable=' + chr(39) + en + chr(39)) if en else ''}"
    comp.add_post(B.O_TEXTURA - 1, seg)


# ---------------------------------------------------------------------------------------------- analógico
@efecto("vhs", "estilo", "VHS: imagen suave, color sangrado, ruido, líneas de tracking, temblor y 'PLAY'.",
        costo="medio", ejemplo={"efecto": "vhs", "intensidad": 0.8},
        intensidad=Param(0.8, "0.3 sutil, 1 muy gastado", minimo=0, maximo=1.5),
        osd=Param(True, "Muestra 'PLAY ►' en la esquina", "bool"))
def vhs(i, ctx, comp):
    k = i["intensidad"]
    VW, VH = ctx.VW, ctx.VH
    en = _en(i, ctx)
    sem = ctx.semilla("vhs") % 997
    # temblor de líneas (tracking): algunas filas se corren, más una ondulación suave
    fila = "floor({v}*90)"
    h1 = hash01(f"{fila}*1.7+floor(T*24)*3.1", sem)
    ex = (f"{n(ctx.px(3) * k)}*sin(T*2.1+{{v}}*9)+{n(ctx.px(18) * k)}*gt({h1},0.965)*(2*{hash01(f'{fila}+floor(T*24)', sem + 5)}-1)"
          f"+{n(ctx.px(40) * k)}*gt({{v}},{n(1 - 0.04 * k)})*sin(T*40+{{v}}*300)")
    B.desplazar(comp, B.O_TEXTURA - 0.5, ex, "0", borde="mirror", escala=4)
    seg = (f"scale={par(VW / 2.4)}:{VH}:flags=bilinear,scale={VW}:{VH}:flags=bicubic,"
           f"chromashift=cbh={int(ctx.px(6) * k) + 1}:crh=-{int(ctx.px(4) * k) + 1},gblur=sigma={n(2.5 * k + 0.5)}:planes=6,"
           f"eq=saturation={n(1 - 0.25 * k)}:contrast={n(1 + 0.06 * k)}:brightness=0.02,"
           f"noise=c0s={int(14 * k)}:c0f=t+u,"
           f"drawbox=x=0:y='mod(t*{n(ctx.px(160))},ih+{int(ctx.px(80))})-{int(ctx.px(40))}':w=iw:h={int(ctx.px(26))}:"
           f"c=white@{n(0.07 * k)}:t=fill,"
           f"drawbox=x=0:y=ih-{int(ctx.px(14))}:w=iw:h={int(ctx.px(14))}:c=black@0.35:t=fill")
    if i["osd"]:
        fuente = ruta_ff(r"C:\Windows\Fonts\consolab.ttf" if os.path.exists(r"C:\Windows\Fonts\consolab.ttf")
                         else r"C:\Windows\Fonts\arial.ttf")
        seg += (f",drawtext=fontfile={fuente}:text='PLAY ►':x={int(ctx.px(60))}:y={int(ctx.px(40))}:"
                f"fontsize={int(ctx.px(46))}:fontcolor=white@0.85:shadowx=3:shadowy=3:shadowcolor=black@0.6:"
                f"enable='lt(mod(t,1.6),1.1)'")
    if en:
        a0, a1, o = comp.et("vh"), comp.et("vh"), comp.et("vh")
        seg = f"split[{a0}][{a1}];[{a1}]{seg}[{o}];[{a0}][{o}]overlay=enable='{en}'"
    comp.add_post(B.O_TEXTURA, seg)


@efecto("crt", "estilo", "CRT / arcade: scanlines, máscara RGB, curvatura de pantalla, brillo y parpadeo.",
        costo="medio", alias=("arcade",),
        ejemplo={"efecto": "crt", "curvatura": 0.12},
        curvatura=Param(0.5, "Curvatura del tubo (0 = plano, 1 = muy curvo)", minimo=0, maximo=2),
        scanlines=Param(0.4, "Intensidad de las líneas", minimo=0, maximo=1),
        brillo=Param(0.35, "Resplandor del fósforo", minimo=0, maximo=1))
def crt(i, ctx, comp):
    VW, VH = ctx.VW, ctx.VH
    tex = capas.textura_scanlines(ctx.cache_dir, VW, VH, i["scanlines"], max(2, round(3 * ctx.s * 1.4)))
    idx = comp.entrada_generada(tex[0], tex[1], ["-loop", "1", "-framerate", str(ctx.fps), "-t", n(ctx.dur + 0.5)],
                                ["tex", os.path.basename(tex[0])])
    en = _en(i, ctx)
    a, b, g, gl, sc, o = (comp.et("cr") for _ in range(6))
    u = 150
    seg = (f"eq=contrast=1.12:saturation=1.15:brightness='0.012*sin(t*50)':eval=frame,split[{a}][{b}];"
           f"[{b}]scale={par(VW / 4)}:{par(VH / 4)},format=gbrp,lutrgb=r='clip((val-{u})*2.4,0,255)':"
           f"g='clip((val-{u})*2.4,0,255)':b='clip((val-{u})*2.4,0,255)',gblur=sigma=3,scale={VW}:{VH},format=gbrp[{g}];"
           f"[{a}]format=gbrp[{gl}];[{gl}][{g}]blend=all_mode=screen:all_opacity={n(i['brillo'])},format=yuv420p[{o}];"
           f"[{idx}:v]format=rgba[{sc}];[{o}][{sc}]overlay=format=auto")
    if i["curvatura"] > 0:
        # lenscorrection normaliza por la diagonal: en cuadros anchos la curvatura se nota más en los lados
        asp = max(VW, VH) / min(VW, VH)
        k1 = 0.06 * i["curvatura"] / max(1.0, asp / 1.78) ** 2
        seg += f",lenscorrection=k1={n(k1)}:k2={n(k1 * 0.3)}:i=bilinear,vignette=angle=PI/5"
    if en:
        a0, a1, o2 = comp.et("cr"), comp.et("cr"), comp.et("cr")
        seg = f"split[{a0}][{a1}];[{a1}]{seg}[{o2}];[{a0}][{o2}]overlay=enable='{en}'"
    comp.add_post(B.O_TEXTURA + 1, seg)


@efecto("pixelar", "estilo", "Pixelado: bloques grandes en el golpe que se refinan (o constante).",
        disparo=True, alias=("pixelado",),
        ejemplo={"efecto": "pixelar", "tamano": 32, "al_beat": True, "cada": 2},
        tamano=Param(28.0, "Tamaño máximo del bloque en px (referencia 1920)", minimo=2, maximo=200),
        dur=Param(0.2, "Duración del pixelado en cada golpe (s)", minimo=0.03),
        continuo=Param(False, "Pixelado constante en toda la ventana", "bool"))
def pixelar(i, ctx, comp):
    t_ = max(2, int(ctx.px(i["tamano"])))
    if i["continuo"]:
        en = _en(i, ctx)
        comp.add_post(B.O_TEXTURA - 2, f"pixelize=w={t_}:h={t_}{B.en(en)}")
        return
    ts = ctx.disparos(i)
    if not ts:
        return
    d = i["dur"]
    # tres escalones: grande -> mediano -> chico
    for j, f in enumerate((1.0, 0.5, 0.25)):
        sz = max(2, int(t_ * f))
        en = "+".join(f"between(t,{n(t + d * j / 3)},{n(t + d * (j + 1) / 3 - 1e-4)})" for t in ts)
        comp.add_post(B.O_TEXTURA - 2, f"pixelize=w={sz}:h={sz}:enable='{en}'")


@efecto("grano", "estilo", "Grano de película (solo luminancia, fino para no ensuciar el pixel art).",
        alias=("film_grain",), ejemplo={"efecto": "grano", "fuerza": 10},
        fuerza=Param(9.0, "Intensidad del grano (4 sutil, 20 fuerte)", minimo=0, maximo=60))
def grano(i, ctx, comp):
    comp.add_post(B.O_TEXTURA + 2, f"noise=c0s={int(i['fuerza'])}:c0f=t+u{B.en(_en(i, ctx))}")


def _brillo(comp, ctx, i, umbral, radio, fuerza, tinte=None, orden=B.O_LUZ):
    VW, VH = ctx.VW, ctx.VH
    w, h = par(VW / 4), par(VH / 4)
    a, b, g, gl = (comp.et("bl") for _ in range(4))
    u = int(255 * umbral)
    cadena = (f"[{b}]scale={w}:{h},format=gbrp,lutrgb=r='clip((val-{u})*{n(255 / max(1, 255 - u))},0,255)':"
              f"g='clip((val-{u})*{n(255 / max(1, 255 - u))},0,255)':b='clip((val-{u})*{n(255 / max(1, 255 - u))},0,255)'")
    if tinte:
        r_, g_, b_ = (c / 255 for c in hex_rgb(tinte))
        cadena += f",colorchannelmixer=rr={n(r_)}:rg={n(r_ * 0.3)}:gg={n(g_)}:gr={n(g_ * 0.3)}:bb={n(b_)}:br={n(b_ * 0.3)}"
    ts = ctx.disparos(i) if i.ef.disparo and i.p.get("al_beat") else []
    if ts:
        env = golpes(ts, "T", 6, ataque=0.02)
        cadena += f",geq=r='r(X,Y)*(0.45+0.55*min(1,{env}))':g='g(X,Y)*(0.45+0.55*min(1,{env}))':b='b(X,Y)*(0.45+0.55*min(1,{env}))'"
    cadena += f",gblur=sigma={n(max(1, radio / 4 * ctx.s))},scale={VW}:{VH}:flags=bicubic[{g}]"
    en = _en(i, ctx)
    seg = (f"format=gbrp,split[{a}][{b}];{cadena};[{a}][{g}]blend=all_mode=screen:all_opacity={n(min(1, fuerza))}"
           f"{B.en(en)},format=yuv420p")
    comp.add_post(orden, seg)


@efecto("bloom", "estilo", "Bloom / glow: las luces irradian un halo suave (puede latir al beat).", costo="medio",
        disparo=True, alias=("glow",),
        ejemplo={"efecto": "bloom", "umbral": 0.6, "fuerza": 0.8},
        umbral=Param(0.62, "Desde qué brillo irradia (0..1)", minimo=0, maximo=0.98),
        radio=Param(40.0, "Tamaño del halo en px (referencia 1920)", minimo=4, maximo=200),
        fuerza=Param(0.7, "Opacidad del halo", minimo=0, maximo=1))
def bloom(i, ctx, comp):
    _brillo(comp, ctx, i, i["umbral"], i["radio"], i["fuerza"])


@efecto("halation", "estilo", "Halation: halo rojo-anaranjado alrededor de las luces (película).", costo="medio",
        ejemplo={"efecto": "halation", "fuerza": 0.6},
        umbral=Param(0.55, "Desde qué brillo", minimo=0, maximo=0.98),
        radio=Param(22.0, "Tamaño del halo", minimo=4, maximo=120),
        fuerza=Param(0.6, "Opacidad", minimo=0, maximo=1),
        color=Param("#FF5A1F", "Color del halo", "color"))
def halation(i, ctx, comp):
    _brillo(comp, ctx, i, i["umbral"], i["radio"], i["fuerza"], tinte=i["color"], orden=B.O_LUZ + 1)


@efecto("light_leak", "estilo", "Light leaks: manchas de luz cálida que cruzan el cuadro (capa generada).",
        costo="medio", alias=("fuga_luz",),
        ejemplo={"efecto": "light_leak", "opacidad": 0.7, "paleta": "calida"},
        opacidad=Param(0.65, "Opacidad", minimo=0, maximo=1),
        paleta=Param("calida", "calida, magenta, fria, arcoiris", "enum", ("calida", "magenta", "fria", "arcoiris")),
        velocidad=Param(1.0, "Velocidad de las manchas", minimo=0.1, maximo=5))
def light_leak(i, ctx, comp):
    spec = dict(tipo="light_leak", paleta=i["paleta"], velocidad=i["velocidad"])
    ruta, gen = capas.capa_rgb(ctx, spec, i)
    idx = comp.entrada_generada(ruta, gen, ident=["capa", os.path.basename(ruta)])
    B.capa_luz(comp, B.O_LUZ + 2, idx, i.a, "screen", i["opacidad"])


@efecto("lens_flare", "estilo", "Destello de lente anamórfico con fantasmas que cruza el cuadro.",
        costo="alto", alias=("flare",),
        ejemplo={"efecto": "lens_flare", "x_ini": 0.1, "x_fin": 0.8, "y": 0.25},
        x_ini=Param(0.15, "Posición horizontal inicial de la fuente de luz (0..1)"),
        x_fin=Param(0.75, "Posición final"),
        y=Param(0.28, "Altura de la fuente de luz (0..1)"),
        color=Param("#9FD8FF", "Color de la raya anamórfica", "color"),
        opacidad=Param(0.9, "Opacidad", minimo=0, maximo=1))
def lens_flare(i, ctx, comp):
    spec = dict(tipo="flare", x0=i["x_ini"], x1=i["x_fin"], y=i["y"], color=i["color"])
    ruta, gen = capas.capa_rgb(ctx, spec, i)
    idx = comp.entrada_generada(ruta, gen, ident=["capa", os.path.basename(ruta)])
    B.capa_luz(comp, B.O_LUZ + 3, idx, i.a, "screen", i["opacidad"])


# ---------------------------------------------------------------------------------------------- golpes
@efecto("invertir", "estilo", "Inversión de color en el golpe (unos cuadros en negativo).",
        disparo=True, ejemplo={"efecto": "invertir", "al_beat": True, "cada": 4},
        cuadros=Param(3, "Cuadros invertidos por golpe", "int", minimo=1, maximo=30))
def invertir(i, ctx, comp):
    ts = ctx.disparos(i)
    if ts:
        comp.add_post(B.O_GOLPE, f"negate=enable='{ventanas(ts, 't', i['cuadros'] / ctx.fps)}'")


@efecto("flash", "estilo", "Destello de color (blanco por defecto) que decae; sirve al corte o al beat.",
        disparo=True, alias=("destello",),
        ejemplo={"efecto": "flash", "color": "#FFFFFF", "intensidad": 0.8},
        intensidad=Param(0.8, "Opacidad del destello", minimo=0, maximo=1),
        caida=Param(0.18, "Segundos que tarda en desaparecer", minimo=0.02),
        color=Param("#FFFFFF", "Color", "color"))
def flash(i, ctx, comp):
    ts = ctx.disparos(i)
    if not ts:
        return
    env = golpes(ts, "T", 4.6 / i["caida"])
    r, g, b = hex_rgb(i["color"])
    c = comp.et("fl")
    seg = (f"null[{c}m];color=c=0x{r:02X}{g:02X}{b:02X}:s=32x32:r={ctx.fps}:d={n(ctx.dur + 0.3)},format=rgba,"
           f"geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='255*{n(i['intensidad'])}*min(1,{env})',"
           f"scale={ctx.VW}:{ctx.VH}[{c}];[{c}m][{c}]overlay=format=auto:shortest=1")
    comp.add_post(B.O_GOLPE + 1, seg)
