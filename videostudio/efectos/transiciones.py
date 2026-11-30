# -*- coding: utf-8 -*-
"""F) TRANSICIONES personalizadas (además de las de xfade).

Una transición del catálogo es: una mezcla xfade (nativa o `custom` con expresión por píxel) + efectos
que se aplican a la COLA de la toma saliente y a la CABEZA de la entrante durante la transición (zoom,
giro, barrido, desenfoque...). Se usan igual que las de xfade: `"transicion": {"tipo": "zoom_blur", "dur": 0.4}`.

Nota sobre xfade custom: P va de 1 (inicio, se ve A) a 0 (fin, se ve B); X/Y/W/H son del plano actual,
por eso las formas se escriben con coordenadas normalizadas (X/W, Y/H) y así coinciden en luma y croma.
"""
from __future__ import annotations

from . import bloques as B
from .nucleo import Param, efecto, ease, hash01, n, prog

T = "{T}"


# ---------------------------------------------------------------------------------------------- efectos internos
@efecto("_zoom_rampa", "camara", "(interno) zoom que acelera hacia dentro (sale) o frena desde lejos (entra).",
        fuerza=Param(0.35, ""), modo=Param("sale", "", "enum", ("sale", "entra")))
def _zoom_rampa(i, ctx, comp):
    p = prog(T, i.a, i.b)
    if i["modo"] == "sale":
        comp.cam.zmul.append(f"1+{n(i['fuerza'])}*{ease('ease_in', p)}")
    else:
        comp.cam.zmul.append(f"1+{n(i['fuerza'])}*(1-{ease('ease_out', p)})")


@efecto("_giro_rampa", "camara", "(interno) giro que acelera (sale) o frena (entra).",
        grados=Param(40.0, ""), modo=Param("sale", "", "enum", ("sale", "entra")))
def _giro_rampa(i, ctx, comp):
    import math
    g = math.radians(i["grados"])
    p = prog("t", i.a, i.b)
    if i["modo"] == "sale":
        comp.cam.rot.append(f"{n(g)}*{ease('ease_in', p)}")
    else:
        comp.cam.rot.append(f"{n(-g)}*(1-{ease('ease_out', p)})")
    comp.cam.rot_max = max(comp.cam.rot_max, abs(g))


@efecto("_blur_rampa", "camara", "(interno) desenfoque radial en toda la ventana.",
        fuerza=Param(0.12, ""))
def _blur_rampa(i, ctx, comp):
    B.zoom_radial(comp, B.O_OPT, fuerza=i["fuerza"], pasos=3, enable=f"between(t,{n(i.a)},{n(i.b)})")


# ---------------------------------------------------------------------------------------------- expresiones xfade
def _suave(k: str, borde: float = 0.02) -> str:
    return f"clip(({k})/{n(borde)},0,1)"


def _mezcla(k: str) -> str:
    """Salida = A·(1-k) + B·k (k=1 muestra B)."""
    return f"A*(1-{k})+B*{k}"


def xf_glitch() -> str:
    h = hash01("floor(X/W*24)+floor(Y/H*14)*97+floor(P*14)*13", 3)
    h2 = hash01("floor(Y/H*40)+floor(P*20)*7", 9)
    return f"custom:expr='if(gt({h}*0.8+{h2}*0.2,P),B,A)'"


def xf_diamante() -> str:
    d = "(abs(X/W-0.5)*W/H+abs(Y/H-0.5))"
    R = "(0.5*W/H+0.5)"
    k = _suave(f"(1-P)*{R}*1.02-{d}")
    return f"custom:expr='{_mezcla(k)}'"


def xf_estrella() -> str:
    ang = "atan2(Y/H-0.5,(X/W-0.5)*W/H)"
    r = "hypot((X/W-0.5)*W/H,Y/H-0.5)"
    tri = f"abs(({ang}/6.28318*5+10.25)-floor({ang}/6.28318*5+10.25)-0.5)*2"
    R = f"(1-P)*(0.62*W/H+0.3)*(0.45+0.55*{tri})*1.8"
    k = _suave(f"{R}-{r}", 0.015)
    return f"custom:expr='{_mezcla(k)}'"


def xf_pixel() -> str:
    h = hash01("floor(X/W*48)+floor(Y/H*20)*131", 5)
    return f"custom:expr='if(gt({h},P),B,A)'"


def xf_tinta() -> str:
    ang = "atan2(Y/H-1.05,(X/W+0.05)*W/H)"
    r = "hypot((X/W+0.05)*W/H,Y/H-1.05)"
    ruido = f"(0.06*sin({ang}*9+P*5)+0.035*sin({ang}*23-P*9)+0.02*sin({ang}*41))"
    R = f"(1-P)*(W/H+1.25)"
    d = f"({R}+{ruido}-{r})"
    return f"custom:expr='if(lt({d},0),A,if(lt({d},0.018),if(eq(PLANE,0),12,128),B))'"


def xf_destello(warm: bool = False) -> str:
    pico = "sin(PI*P)"
    if warm:
        return (f"custom:expr='if(eq(PLANE,0),min(255,A*P+B*(1-P)+150*{pico}),"
                f"if(eq(PLANE,1),A*P+B*(1-P)-26*{pico},A*P+B*(1-P)+34*{pico}))'")
    return f"custom:expr='if(eq(PLANE,0),min(255,A*P+B*(1-P)+210*pow({pico},2)),A*P+B*(1-P))'"


# ---------------------------------------------------------------------------------------------- catálogo
TRANSICIONES = {
    "glitch": dict(desc="Bloques y franjas de glitch mezclan una toma con otra",
                   xfade=xf_glitch, cola=[("glitch", {"continuo": True, "intensidad": 0.8}),
                                          ("rgb_split", {"fuerza": 16, "base": 1.0, "al_beat": False})],
                   cabeza=[("glitch", {"continuo": True, "intensidad": 0.6})]),
    "zoom_blur": dict(desc="Zoom con desenfoque radial hacia dentro y salida desde lejos",
                      xfade=lambda: "fade", cola=[("_zoom_rampa", {"fuerza": 0.45}), ("_blur_rampa", {"fuerza": 0.16})],
                      cabeza=[("_zoom_rampa", {"fuerza": 0.35, "modo": "entra"}), ("_blur_rampa", {"fuerza": 0.12})]),
    "spin": dict(desc="Giro rápido con zoom y desenfoque",
                 xfade=lambda: "fade", cola=[("_giro_rampa", {"grados": 40}), ("_zoom_rampa", {"fuerza": 0.3}),
                                             ("_blur_rampa", {"fuerza": 0.12}), ("motion_blur", {"cuadros": 3})],
                 cabeza=[("_giro_rampa", {"grados": 40, "modo": "entra"}), ("_zoom_rampa", {"fuerza": 0.25, "modo": "entra"}),
                         ("_blur_rampa", {"fuerza": 0.1}), ("motion_blur", {"cuadros": 3})]),
    "whip": dict(desc="Whip pan: barrido lateral con desenfoque de movimiento",
                 xfade=lambda: "fade", cola=[("whip_pan", {"modo": "salida", "direccion": "der", "dur": 10})],
                 cabeza=[("whip_pan", {"modo": "entrada", "direccion": "der", "dur": 10})]),
    "destello_cromatico": dict(desc="Destello blanco con separación RGB",
                               xfade=xf_destello, cola=[("rgb_split", {"fuerza": 22, "base": 1.0, "al_beat": False})],
                               cabeza=[("rgb_split", {"fuerza": 22, "base": 0.2, "t": 0.0, "al_beat": False, "caida": 5}),
                                       ("aberracion", {"fuerza": 1.2})]),
    "light_leak": dict(desc="Fuga de luz cálida que tapa el corte",
                       xfade=lambda: xf_destello(True), cola=[("light_leak", {"opacidad": 0.9, "velocidad": 3})],
                       cabeza=[("light_leak", {"opacidad": 0.9, "velocidad": 3})]),
    "diamante": dict(desc="Rombo que se abre desde el centro", xfade=xf_diamante, cola=[], cabeza=[]),
    "estrella": dict(desc="Estrella de 5 puntas que se abre desde el centro", xfade=xf_estrella, cola=[], cabeza=[]),
    "pixel_disolver": dict(desc="Disolución por bloques de píxel al azar", xfade=xf_pixel, cola=[],
                           cabeza=[("pixelar", {"tamano": 24, "dur": 0.3})]),
    "tinta": dict(desc="Mancha de tinta que se expande desde una esquina con borde oscuro", xfade=xf_tinta,
                  cola=[], cabeza=[]),
}


def resolver_transicion(tipo: str, dur: float) -> tuple[str, list, list]:
    """(cadena de transición para xfade, efectos de cola, efectos de cabeza)."""
    tr = TRANSICIONES[tipo]
    cola, cabeza = [], []
    for lista, dst in ((tr["cola"], cola), (tr["cabeza"], cabeza)):
        for nom, ps in lista:
            ps = dict(ps)
            if nom == "whip_pan":
                ps["dur"] = max(0.08, dur)
            dst.append((nom, ps))
    return tr["xfade"](), cola, cabeza
