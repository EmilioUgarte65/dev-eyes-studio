# -*- coding: utf-8 -*-
"""Bloques de filtros reutilizables por varios efectos (desenfoque radial, mapas de desplazamiento,
mezclas en RGB, capas con alfa). Cada función agrega un segmento a la compilación."""
from __future__ import annotations

from .nucleo import n, par

# Órdenes de la fase post (menor = antes en la cadena)
O_ROT = 5          # traslaciones de cámara (whip), después de la rotación del zoompan
O_DIST = 10        # distorsiones (displace, espejo)
O_OPT = 15         # óptica (rack focus, tilt-shift, desenfoque radial)
O_TIEMPO = 20      # eco, motion blur, frame skip
O_COLOR = 30       # LUT, duotono, posterizar
O_LUZ = 40         # bloom, halation, light leaks, flare
O_CAPA = 50        # partículas y overlays
O_TEXTURA = 60     # VHS, CRT, grano, glitch, aberración
O_GOLPE = 70       # flash, inversión, impact frame, strobe


def en(expr: str | None) -> str:
    return f":enable='{expr}'" if expr else ""


def zoom_radial(comp, orden: float, fuerza: float = 0.08, pasos: int = 3, enable: str | None = None,
                cx: float = 0.5, cy: float = 0.5):
    """Desenfoque radial (zoom blur) aproximado: copias escaladas mezcladas por pares (2^pasos muestras)."""
    VW, VH = comp.ctx.VW, comp.ctx.VH
    seg = []
    for i in range(pasos):
        f = fuerza / (2 ** (pasos - 1 - i))
        W2, H2 = par(VW * (1 + f)), par(VH * (1 + f))
        a, b, c = comp.et("zr"), comp.et("zr"), comp.et("zr")
        x, y = int((W2 - VW) * cx), int((H2 - VH) * cy)
        seg.append(f"split[{a}][{b}];[{b}]scale={W2}:{H2}:flags=bilinear,crop={VW}:{VH}:{x}:{y}[{c}];"
                   f"[{a}][{c}]blend=all_mode=average{en(enable)}")
    comp.add_post(orden, ",".join(seg))


def mapa(comp, expr: str, escala: int = 4, nombre="m", interp: str = "bicubic") -> tuple[str, str]:
    """Fuente de un mapa de desplazamiento a baja resolución. `expr` usa u=X/W, v=Y/H (0..1), T (s),
    y devuelve píxeles de desplazamiento a resolución completa. Devuelve (segmento, etiqueta)."""
    ctx = comp.ctx
    w, h = par(ctx.VW / escala), par(ctx.VH / escala)
    e = expr.replace("{u}", "(X/W)").replace("{v}", "(Y/H)")
    lab = comp.et(nombre)
    seg = (f"color=c=gray:s={w}x{h}:r={ctx.fps}:d={n(ctx.dur + 0.5)},format=gray,"
           f"geq=lum='clip(128+({e}),0,255)',scale={ctx.VW}:{ctx.VH}:flags={interp},format=gbrp[{lab}]")
    return seg, lab


def desplazar(comp, orden: float, ex: str, ey: str, enable: str | None = None, borde="mirror", escala=4,
              interp: str = "bicubic"):
    """displace con mapas generados por expresión (ver `mapa`). ex/ey = '0' para no mover ese eje."""
    s = comp.et("ds")
    partes = [f"format=gbrp[{s}]"]
    labs = []
    for e in (ex, ey):
        seg, lab = mapa(comp, e if e else "0", escala, interp=interp)
        partes.append(seg)
        labs.append(lab)
    partes.append(f"[{s}][{labs[0]}][{labs[1]}]displace=edge={borde}{en(enable)},format=yuv420p")
    comp.add_post(orden, ";".join(partes))


def mezclar_rgb(comp, orden: float, entrada_lab: str, modo: str = "screen", opacidad: float = 1.0,
                enable: str | None = None, prefijo_b: str = ""):
    """Mezcla la cadena actual con otra etiqueta en RGB (screen, addition, overlay, softlight...)."""
    a = comp.et("mx")
    b = comp.et("mx")
    seg = (f"format=gbrp[{a}];{prefijo_b}[{entrada_lab}]format=gbrp[{b}];"
           f"[{a}][{b}]blend=all_mode={modo}:all_opacity={n(opacidad)}{en(enable)},format=yuv420p")
    comp.add_post(orden, seg)


def capa_rgba(comp, orden: float, idx: int, t0: float = 0.0, escalado: str = "neighbor", brillo: float = 0.0,
              opacidad: float = 1.0):
    """Superpone la entrada `idx` (video con alfa, cualquier tamaño) escalada al cuadro, desde t0 local.
    `brillo` > 0 agrega un halo (copia desenfocada de la capa) debajo."""
    ctx = comp.ctx
    L, S, G, M, M2 = (comp.et("ly") for _ in range(5))
    pre = f"[{idx}:v]format=rgba,scale={ctx.VW}:{ctx.VH}:flags={escalado}"
    if opacidad < 1:
        pre += f",colorchannelmixer=aa={n(opacidad)}"
    pre += f",setpts=PTS-STARTPTS+{n(t0)}/TB"
    if brillo > 0:
        seg = (f"null[{M}];{pre},split[{L}][{S}];[{S}]gblur=sigma={n(max(2, 10 * ctx.s))},"
               f"colorchannelmixer=aa={n(min(1, brillo))}[{G}];[{M}][{G}]overlay=eof_action=pass:format=auto[{M2}];"
               f"[{M2}][{L}]overlay=eof_action=pass:format=auto")
    else:
        seg = f"null[{M}];{pre}[{L}];[{M}][{L}]overlay=eof_action=pass:format=auto"
    comp.add_post(orden, seg)


def capa_luz(comp, orden: float, idx: int, t0: float = 0.0, modo: str = "screen", opacidad: float = 1.0,
             escalado: str = "bicubic"):
    """Mezcla (screen/addition...) una entrada RGB de fondo negro, escalada al cuadro, desde t0 local."""
    ctx = comp.ctx
    fin = ctx.dur + 0.2
    a, b = comp.et("lz"), comp.et("lz")
    pre = (f"[{idx}:v]scale={ctx.VW}:{ctx.VH}:flags={escalado},fps={ctx.fps},setpts=PTS-STARTPTS,"
           f"tpad=start_duration={n(t0)}:stop_mode=add:stop_duration={n(fin)}:color=black,trim=duration={n(fin)},"
           f"format=gbrp[{b}]")
    seg = (f"format=gbrp[{a}];{pre};"
           f"[{a}][{b}]blend=all_mode={modo}:all_opacity={n(opacidad)}:shortest=0,format=yuv420p")
    comp.add_post(orden, seg)
