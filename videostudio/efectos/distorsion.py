# -*- coding: utf-8 -*-
"""D) DISTORSIÓN: onda expansiva, ripple, calor, zoom radial, espejo, caleidoscopio, pantalla dividida y
picture-in-picture animado. Las distorsiones usan displace con mapas generados a 1/4 de resolución."""
from __future__ import annotations

from . import bloques as B
from .nucleo import EfectoError, Param, efecto, ease, n, par, prog


def _en(i, ctx, var="t"):
    if i.a <= 1e-3 and i.b >= ctx.dur - 1e-3:
        return None
    return f"between({var},{n(i.a)},{n(i.b)})"


def _r(ctx, cx, cy):
    return f"hypot(({{u}}-{n(cx)})*{n(ctx.VW)},({{v}}-{n(cy)})*{n(ctx.VH)})"


@efecto("onda_expansiva", "distorsion", "Onda expansiva: un anillo que deforma la imagen y se expande desde el golpe.",
        costo="alto", disparo=True, alias=("shockwave",),
        ejemplo={"efecto": "onda_expansiva", "x": 0.5, "y": 0.55, "fuerza": 40},
        x=Param(0.5, "Centro horizontal"), y=Param(0.5, "Centro vertical"),
        fuerza=Param(40.0, "Desplazamiento máximo en px (referencia 1920)", minimo=0, maximo=120),
        velocidad=Param(1700.0, "Velocidad del anillo en px/s (referencia 1920)", minimo=100),
        ancho=Param(70.0, "Grosor del anillo en px", minimo=5),
        dur=Param(0.8, "Segundos que dura cada onda", minimo=0.1))
def onda_expansiva(i, ctx, comp):
    ts = ctx.disparos(i)
    if not ts:
        return
    cx, cy = i["x"], i["y"]
    A = min(ctx.px(i["fuerza"]), 120)
    v, w, d = ctx.px(i["velocidad"]), ctx.px(i["ancho"]), i["dur"]
    r = _r(ctx, cx, cy)
    ondas = []
    for t in ts:
        tau = f"(T-{n(t)})"
        R = f"({n(v)}*{tau})"
        z = f"(({r}-{R})/{n(w)})"
        env = f"between(T,{n(t)},{n(t + d)})*(1-{tau}/{n(d)})"
        ondas.append(f"{env}*{z}*exp(-{z}*{z})*2.33")
    s = "+".join(ondas)
    ex = f"-{n(A)}*({s})*({{u}}-{n(cx)})*{n(ctx.VW)}/max(1,{r})"
    ey = f"-{n(A)}*({s})*({{v}}-{n(cy)})*{n(ctx.VH)}/max(1,{r})"
    en = "+".join(f"between(t,{n(t)},{n(t + d)})" for t in ts)
    B.desplazar(comp, B.O_DIST, ex, ey, enable=en, escala=3)


@efecto("ripple", "distorsion", "Ondas de agua concéntricas continuas.", costo="medio",
        ejemplo={"efecto": "ripple", "fuerza": 8},
        x=Param(0.5, "Centro horizontal"), y=Param(0.5, "Centro vertical"),
        fuerza=Param(7.0, "Amplitud en px (referencia 1920)", minimo=0, maximo=60),
        longitud=Param(90.0, "Distancia entre ondas en px", minimo=10),
        velocidad=Param(4.0, "Velocidad de las ondas", minimo=0))
def ripple(i, ctx, comp):
    A, L = ctx.px(i["fuerza"]), ctx.px(i["longitud"])
    r = _r(ctx, i["x"], i["y"])
    ond = f"sin({r}/{n(L)}*6.2832-T*{n(i['velocidad'])}*6.2832)*exp(-{r}/{n(ctx.VW * 0.6)})"
    ex = f"{n(A)}*{ond}*({{u}}-{n(i['x'])})*{n(ctx.VW)}/max(1,{r})"
    ey = f"{n(A)}*{ond}*({{v}}-{n(i['y'])})*{n(ctx.VH)}/max(1,{r})"
    B.desplazar(comp, B.O_DIST, ex, ey, enable=_en(i, ctx))


@efecto("calor", "distorsion", "Heat haze: la imagen ondula como aire caliente (más fuerte abajo).",
        costo="medio", alias=("heat_haze",),
        ejemplo={"efecto": "calor", "fuerza": 4},
        fuerza=Param(4.0, "Amplitud en px (referencia 1920)", minimo=0, maximo=30),
        zona=Param("abajo", "abajo: crece hacia el suelo; todo: uniforme", "enum", ("abajo", "todo")))
def calor(i, ctx, comp):
    A = ctx.px(i["fuerza"])
    m = "pow({v},1.5)*1.4" if i["zona"] == "abajo" else "1"
    ex = f"{n(A)}*{m}*sin({{v}}*70+T*7)*sin({{u}}*23+T*3.1)"
    ey = f"{n(A * 1.3)}*{m}*sin({{u}}*55-T*5.3)*sin({{v}}*31+T*9)"
    B.desplazar(comp, B.O_DIST, ex, ey, enable=_en(i, ctx), escala=4)


@efecto("zoom_radial", "distorsion", "Desenfoque radial (zoom blur): sensación de velocidad hacia el centro.",
        disparo=True, alias=("zoom_blur", "radial_blur"),
        ejemplo={"efecto": "zoom_radial", "fuerza": 0.1},
        fuerza=Param(0.08, "Longitud del desenfoque (0.03 sutil, 0.2 extremo)", minimo=0.005, maximo=0.4),
        x=Param(0.5, "Centro horizontal"), y=Param(0.5, "Centro vertical"),
        dur=Param(0.25, "Con t/al_beat: duración de cada golpe", minimo=0.03),
        continuo=Param(True, "En toda la ventana (si no, solo en los golpes)", "bool"))
def zoom_radial(i, ctx, comp):
    if i["continuo"] and not i.p.get("al_beat") and i.p.get("t") is None:
        en = _en(i, ctx)
    else:
        en = "+".join(f"between(t,{n(t)},{n(t + i['dur'])})" for t in ctx.disparos(i)) or "0"
    B.zoom_radial(comp, B.O_OPT, fuerza=i["fuerza"], pasos=3, enable=en, cx=i["x"], cy=i["y"])


@efecto("espejo", "distorsion", "Espejo: la mitad del cuadro reflejada (horizontal, vertical o cuádruple).",
        ejemplo={"efecto": "espejo", "modo": "horizontal"},
        modo=Param("horizontal", "horizontal (izquierda->derecha), vertical (arriba->abajo), cuadruple", "enum",
                   ("horizontal", "vertical", "cuadruple")))
def espejo(i, ctx, comp):
    VW, VH = ctx.VW, ctx.VH
    w2, h2 = par(VW / 2), par(VH / 2)
    a, b, c, d = (comp.et("es") for _ in range(4))
    if i["modo"] == "horizontal":
        seg = f"crop={w2}:{VH}:0:0,split[{a}][{b}];[{b}]hflip[{c}];[{a}][{c}]hstack,scale={VW}:{VH}"
    elif i["modo"] == "vertical":
        seg = f"crop={VW}:{h2}:0:0,split[{a}][{b}];[{b}]vflip[{c}];[{a}][{c}]vstack,scale={VW}:{VH}"
    else:
        seg = (f"crop={w2}:{h2}:{(VW - w2) // 2}:{(VH - h2) // 2},split[{a}][{b}];[{b}]hflip[{c}];[{a}][{c}]hstack,"
               f"split[{a}x][{d}];[{d}]vflip[{d}y];[{a}x][{d}y]vstack,scale={VW}:{VH}")
    en = _en(i, ctx)
    if en:
        s0, s1, o = comp.et("es"), comp.et("es"), comp.et("es")
        seg = f"split[{s0}][{s1}];[{s1}]{seg}[{o}];[{s0}][{o}]overlay=enable='{en}'"
    comp.add_post(B.O_DIST + 1, seg)


@efecto("caleidoscopio", "distorsion", "Caleidoscopio: cuadrante central girando, reflejado 4 veces.",
        costo="bajo", alias=("kaleido",),
        ejemplo={"efecto": "caleidoscopio", "giro": 25},
        giro=Param(25.0, "Grados por segundo", minimo=-360, maximo=360),
        zoom=Param(1.0, "Zoom del cuadrante", minimo=0.5, maximo=4))
def caleidoscopio(i, ctx, comp):
    VW, VH = ctx.VW, ctx.VH
    w2, h2 = par(VW / 2), par(VH / 2)
    S = max(w2, h2)
    a, b, c, d = (comp.et("ka") for _ in range(4))
    Z = 1.45 * i["zoom"]
    seg = (f"scale={par(VW * Z)}:{par(VH * Z)},rotate=a='t*{n(i['giro'] * 3.14159 / 180)}':c=black,"
           f"crop={S}:{S},scale={w2}:{h2},split[{a}][{b}];[{b}]hflip[{c}];[{a}][{c}]hstack,"
           f"split[{a}x][{d}];[{d}]vflip[{d}y];[{a}x][{d}y]vstack,scale={VW}:{VH}")
    en = _en(i, ctx)
    if en:
        s0, s1, o = comp.et("ka"), comp.et("ka"), comp.et("ka")
        seg = f"split[{s0}][{s1}];[{s1}]{seg}[{o}];[{s0}][{o}]overlay=enable='{en}'"
    comp.add_post(B.O_DIST + 1, seg)


def _fuente_extra(ctx, comp, alias, inicio, dur):
    """Agrega una entrada de video (alias o misma fuente) y devuelve (idx, prefiltro)."""
    if alias:
        if alias not in ctx.fuentes:
            raise EfectoError(f"pantalla dividida/pip: la fuente '{alias}' no está en 'fuentes'")
        ruta, rec = ctx.fuentes[alias]
    else:
        ruta, rec = ctx.src, ctx.recorte
    idx = comp.entrada_video(ruta, max(0.0, inicio), dur + 0.6)
    from videostudio.engine.recorte import filtro as filtro_recorte
    pre = f"[{idx}:v]" + (filtro_recorte(rec) + "," if rec else "")
    pre += f"setpts=PTS-STARTPTS,fps={ctx.fps}"
    return idx, pre


@efecto("pantalla_dividida", "distorsion", "Pantalla dividida en 2, 3 o 4 paneles que entran deslizándose.",
        costo="bajo", alias=("split_screen",),
        ejemplo={"efecto": "pantalla_dividida", "paneles": 3, "inicios": [40, 120]},
        paneles=Param(2, "2, 3 (columnas) o 4 (2x2)", "int", minimo=2, maximo=4),
        fuentes=Param(None, "Alias de las otras fuentes (por defecto, la misma de la toma)", "lista"),
        inicios=Param(None, "Segundos de fuente de los otros paneles (por defecto, +8 s, +16 s...)", "lista"),
        borde=Param(8.0, "Grosor de la separación en px", minimo=0, maximo=60),
        color_borde=Param("#0A0A14", "Color de la separación", "color"),
        entrada=Param(0.35, "Segundos de la animación de entrada (0 = sin animación)", minimo=0, maximo=3))
def pantalla_dividida(i, ctx, comp):
    if ctx.negro:
        return
    VW, VH = ctx.VW, ctx.VH
    k = int(i["paneles"])
    bd = int(ctx.px(i["borde"]))
    if k == 4:
        cajas = [(0, 0), (1, 0), (0, 1), (1, 1)]
        pw, ph = par((VW - bd) / 2), par((VH - bd) / 2)
    else:
        cajas = [(j, 0) for j in range(k)]
        pw, ph = par((VW - bd * (k - 1)) / k), VH
    dur = i.b - i.a
    als = i["fuentes"] or []
    ins = i["inicios"] or []
    base = comp.et("sp")
    col = i["color_borde"].replace("#", "0x")
    partes = [f"scale={pw}:{ph}:force_original_aspect_ratio=increase,crop={pw}:{ph}[{base}0]",
              f"color=c={col}:s={VW}x{VH}:r={ctx.fps}:d={n(ctx.dur + 0.5)}[{base}c]"]
    for j in range(1, k):
        alias = als[j - 1] if j - 1 < len(als) else None
        ini = ins[j - 1] if j - 1 < len(ins) else ctx.ss + 8.0 * j
        _, pre = _fuente_extra(ctx, comp, alias, ini + i.a * (ctx.vel or 1), dur)
        partes.append(f"{pre},scale={pw}:{ph}:force_original_aspect_ratio=increase,crop={pw}:{ph},"
                      f"setpts=PTS+{n(i.a)}/TB[{base}{j}]")
    cur = f"{base}c"
    ent = i["entrada"]
    for j, (cx, cy) in enumerate(cajas):
        x, y = cx * (pw + bd), cy * (ph + bd)
        if ent > 0:
            t0 = i.a + j * 0.08
            e = ease("ease_out", prog("t", t0, t0 + ent))
            dxs = -VW if j % 2 == 0 else VW
            if k == 4:
                xe, ye = f"{x}+({dxs})*(1-{e})", f"{y}"
            else:
                xe, ye = f"{x}", f"{y}+({VH if j % 2 else -VH})*(1-{e})"
        else:
            xe, ye = str(x), str(y)
        nx = comp.et("sp")
        partes.append(f"[{cur}][{base}{j}]overlay=x='{xe}':y='{ye}':eof_action=pass[{nx}]")
        cur = nx
    s0, s1 = comp.et("sp"), comp.et("sp")
    seg = f"split[{s0}][{s1}];[{s1}]" + ";".join(partes) + f";[{s0}][{cur}]overlay=enable='between(t,{n(i.a)},{n(i.b)})'"
    comp.add_post(B.O_DIST + 2, seg)


@efecto("pip", "distorsion", "Picture-in-picture animado: una segunda toma en una esquina con borde y sombra.",
        costo="bajo", alias=("picture_in_picture",),
        ejemplo={"efecto": "pip", "fuente": "A", "inicio": 30, "esquina": "arriba_der"},
        fuente=Param(None, "Alias de la fuente (por defecto, la misma de la toma)", "str"),
        inicio=Param(None, "Segundo de la fuente (por defecto, +10 s)", "num"),
        escala=Param(0.34, "Ancho del recuadro (0..1 del cuadro)", minimo=0.1, maximo=0.8),
        esquina=Param("arriba_der", "Esquina", "enum", ("arriba_izq", "arriba_der", "abajo_izq", "abajo_der")),
        borde=Param(6.0, "Grosor del borde en px", minimo=0, maximo=40),
        color_borde=Param("#FFD23F", "Color del borde", "color"),
        anim=Param("pop", "pop (escala con rebote) o slide (entra desde el costado)", "enum", ("pop", "slide")))
def pip(i, ctx, comp):
    if ctx.negro:
        return
    VW, VH = ctx.VW, ctx.VH
    pw = par(VW * i["escala"])
    ph = par(pw * VH / VW)
    bd = int(ctx.px(i["borde"]))
    ini = i["inicio"] if i["inicio"] is not None else ctx.ss + 10.0
    _, pre = _fuente_extra(ctx, comp, i["fuente"], ini, i.b - i.a)
    m = int(ctx.px(40))
    der = i["esquina"].endswith("der")
    abajo = i["esquina"].startswith("abajo")
    x = f"W-w-{m}" if der else f"{m}"
    y = f"H-h-{m}" if abajo else f"{m}"
    p, s = comp.et("pp"), comp.et("pp")
    col = i["color_borde"].replace("#", "0x")
    cad = (f"{pre},scale={pw}:{ph}:force_original_aspect_ratio=increase,crop={pw}:{ph},"
           f"pad={pw + 2 * bd}:{ph + 2 * bd}:{bd}:{bd}:color={col},setpts=PTS+{n(i.a)}/TB")
    if i["anim"] == "pop":
        e = ease("back", prog("t", i.a, i.a + 0.35))
        cad += f",scale=w='max(8,trunc(iw*{e}/2)*2)':h='max(8,trunc(ih*{e}/2)*2)':eval=frame"
        xe = f"({x})+(w0-w)/2".replace("w0", str(pw + 2 * bd))
        ye = f"({y})+(h0-h)/2".replace("h0", str(ph + 2 * bd))
    else:
        e = ease("ease_out", prog("t", i.a, i.a + 0.35))
        xe = f"({x})+({(1 if der else -1) * (pw + m + 2 * bd)})*(1-{e})"
        ye = y
    seg = (f"null[{s}];{cad}[{p}];[{s}][{p}]overlay=x='{xe}':y='{ye}':eof_action=pass:eval=frame:"
           f"enable='between(t,{n(i.a)},{n(i.b)})'")
    comp.add_post(B.O_CAPA - 1, seg)
