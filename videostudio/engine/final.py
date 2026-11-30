# -*- coding: utf-8 -*-
"""Pasada final: look de color + flashes + viñeta + letterbox + overlays animados + fundidos + audio."""
from __future__ import annotations

import os

from PIL import Image

from . import ffmpeg as ff
from .cache import Cache
from .plan import Plan

ANIMS_CLASICAS = ("fade", "punch", "slam", "slide")


def _n(x) -> str:
    """Número compacto para expresiones ffmpeg (6 -> '6', 0.5 -> '0.5')."""
    if isinstance(x, float) and x.is_integer():
        return str(int(x))
    return f"{x}"


def _x_linea(plan: Plan, pngs: list) -> dict:
    """Centros x de los overlays agrupados por 'linea' (una sola línea centrada)."""
    grupos = {}
    for i, ov in enumerate(plan.overlays):
        if ov.linea:
            grupos.setdefault(ov.linea, []).append(i)
    xs = {}
    for idx in grupos.values():
        ws = [Image.open(pngs[i]).width for i in idx]
        gap = max(plan.overlays[i].separacion for i in idx) if idx else 0
        total_w = sum(ws) + gap * (len(ws) - 1)
        izq = plan.W / 2 - total_w / 2
        for i, w in zip(idx, ws):
            xs[i] = izq + w / 2
            izq += w + gap
    return xs


def filtro_final(plan: Plan, pngs: list, desde: float | None = None) -> tuple[list, list]:
    """Devuelve (args_de_entradas_overlay, lineas_filtro). Entradas: 0=base, 1=audio, 2..=PNG.

    desde: segundo donde empieza el segmento que se va a renderizar (pasada final por segmentos). Los overlays que
    empezaron antes (PNG fijos y secuencias de escenas, keyframes o texto animado) se leen desde el cuadro que hace
    falta (-start_number en secuencias; -t más corto en PNG fijos) en vez de generar y tirar todo lo anterior; el
    resultado es el mismo (los fundidos y el reloj del overlay se desplazan igual)."""
    L = plan.look
    flash = "+".join(f"{_n(s)}*gte(t,{_n(T)})*max(0,1-(t-{_n(T)})/{_n(d)})" for T, s, d in plan.flashes)
    bright = f"'{_n(L['brillo'])}+{flash}'" if flash else f"{_n(L['brillo'])}"
    cad = f"[0:v]eq=contrast={_n(L['contraste'])}:saturation={_n(L['saturacion'])}:brightness={bright}:eval=frame"
    if L["vineta"] is not False:
        cad += f",vignette=angle={L['vineta']}"
    if plan.pad_y > 0 or plan.VH != plan.H:
        cad += f",pad={plan.W}:{plan.H}:0:{plan.pad_y}:black"
    cad += ",setsar=1[b0]"
    fc = [cad]
    args = []
    cur, idx = "b0", 2
    xl = _x_linea(plan, pngs)
    fps = plan.fps
    for n, ov in enumerate(plan.overlays):
        T0, T1, anim = ov.t_in, ov.t_out, ov.anim
        dur = T1 - T0
        salto = 0   # cuadros de la secuencia que no hace falta leer (segmento que empieza después de T0)
        if desde is not None and anim not in ("punch", "slam", "slide"):
            k = int((desde - T0) * fps) - 2
            fi = 0.35 if anim in ANIMS_CLASICAS else 0.0
            if k > 0 and k / fps > fi + 0.05 and k / fps < dur - 0.5:
                salto = k
        if salto:
            sec = "%" in os.path.basename(str(pngs[n]))
            args += ["-loop", "1", "-framerate", str(fps)] + (["-start_number", str(salto)] if sec else []) +                 ["-t", f"{dur - salto / fps:.3f}", "-i", pngs[n]]
        else:
            args += ["-loop", "1", "-framerate", str(fps), "-t", f"{dur:.3f}", "-i", pngs[n]]
        chain = f"[{idx}:v]format=rgba"
        if anim == "punch":
            chain += ",scale=w='iw*(1+0.45*pow(max(0,1-t/0.14),2))':h=-1:eval=frame"
        elif anim == "slam":
            chain += ",scale=w='iw*(1+1.1*pow(max(0,1-t/0.18),3))':h=-1:eval=frame"
        if anim != "ninguna":
            fin = 0.12 if anim != "fade" else 0.35
            desfase = 0.0
            if anim in ANIMS_CLASICAS and not salto:
                fi = 0.06 if anim in ("punch", "slam") else 0.35
                if anim in ("punch", "slam"):
                    # el fundido corto empezaba en t=0 y el primer cuadro salía con alfa 0 (el texto aparecía un
                    # cuadro tarde): se adelanta un cuadro el reloj del fundido (el zoom ya se calculó arriba).
                    desfase = 1.0 / fps
                    chain += f",setpts=PTS+1/({_n(fps)}*TB)"
                chain += f",fade=in:st=0:d={fi}:alpha=1"
            # las anims de texto animado (maquina, glitch_texto, contador...) traen su propia entrada: sin fundido
            chain += f",fade=out:st={max(0, dur - fin) + desfase - salto / fps:.3f}:d={fin}:alpha=1"
        t_ini = _n(T0) if not salto else _n(round(T0 + salto / fps, 6))
        chain += f",setpts=PTS-STARTPTS+{t_ini}/TB[o{n}]"
        fc.append(chain)
        if anim == "slide":
            x = f"(W-w)/2+{_n(round(700 * plan.W / 1920, 3))}*pow(max(0,1-(t-{_n(T0)})/0.25),3)"
        elif n in xl:
            x = f"{xl[n]:.1f}-w/2"
        elif ov.x is not None:
            x = f"{ov.x:.1f}-w/2"
        elif ov.alinear == "derecha":
            x = f"W-w-{_n(ov.margen)}"
        elif ov.alinear == "izquierda":
            x = f"{_n(ov.margen)}"
        else:
            x = "(W-w)/2"
        fc.append(f"[{cur}][o{n}]overlay=x='{x}':y='{_n(ov.y)}-h/2':eof_action=pass:eval=frame[c{n}]")
        cur, idx = f"c{n}", idx + 1
    fe, fs = plan.fundido_entrada, plan.fundido_salida
    fades = ""
    if fe > 0:
        fades += f"fade=in:st=0:d={_n(fe)},"
    if fs > 0:
        fades += f"fade=out:st={_n(round(plan.total - fs, 6))}:d={_n(fs)},"
    # salida entregable: rango tv + etiquetas bt709, nunca yuvj420p (engine/ffmpeg.py COLA_COLOR, docs/calidad.md)
    fc.append(f"[{cur}]{fades}{ff.COLA_COLOR}[v]")
    return args, fc


def entrada_base(base: str) -> list:
    """Argumentos de entrada de la base: un MP4 o una lista de concat (unión por racimos)."""
    # -reinit_filter 0: si una pieza trae otros metadatos de color (p. ej. una toma de imagen con color_range=tv),
    # ffmpeg 8 rehace el grafo a media pasada y, si un overlay ya terminó (PNG con -t corto), se queda colgado para
    # siempre. Todas las piezas tienen el mismo tamaño y formato, así que no hace falta rehacerlo.
    if base.lower().endswith(".txt"):
        return ["-reinit_filter", "0", "-f", "concat", "-safe", "0", "-i", base]
    return ["-reinit_filter", "0", "-i", base]


def render_final(plan: Plan, base: str, audio: str, pngs: list, cache: Cache, salida: str, key: str,
                 venc: list | None = None, codec: str | None = None, progreso=None):
    args, fc = filtro_final(plan, pngs)
    fcf = os.path.join(cache.raiz, "tmp", f"fc_final_{key}.txt")
    with open(fcf, "w", encoding="utf-8") as fh:
        fh.write(";\n".join(fc))
    if venc is None:
        codec = ff.resolver_codec(plan.cod["codec"])
        venc = ff.args_video(codec, plan.cod["calidad"], plan.cod["preset"], alto=plan.H)
    venc = ff.args_salida(venc)
    os.makedirs(os.path.dirname(os.path.abspath(salida)), exist_ok=True)
    tmp = Cache.tmp_de(salida)
    ff.run(entrada_base(base) + ["-i", audio] + args +
           ["-/filter_complex", fcf, "-map", "[v]", "-map", "1:a", "-t", _n(plan.total)] + venc +
           ["-r", str(plan.fps), "-c:a", "aac", "-b:a", f"{plan.cod['audio_kbps']}k", "-ar", "48000",
            "-movflags", "+faststart", tmp],
           desc="pasada final", total_s=plan.total, progreso=progreso)
    os.replace(tmp, salida)
    return codec or venc[1]
