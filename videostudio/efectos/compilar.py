# -*- coding: utf-8 -*-
"""Compilación de los efectos de UNA toma a una cadena de filtros de ffmpeg.

`Compilacion.filtro()` reproduce exactamente la cadena clásica de engine/video.py (recorte -> tiempo ->
scale 2x -> zoompan -> trim -> desenfoque -> oscurecer) e inserta los ganchos de los efectos. Si la
toma no tiene efectos, engine/video.py ni siquiera llega aquí (retrocompatibilidad total).
"""
from __future__ import annotations

import math
import os

from .nucleo import Ctx, Inst, n, par

from videostudio.engine.video import expr_keyframes


class Camara:
    """Acumula las modificaciones de cámara que los efectos piden sobre zoompan."""

    def __init__(self):
        self.zmul: list[str] = []        # factores multiplicativos del zoom (variable T)
        self.dx: list[str] = []          # desplazamientos en px de salida (variable T)
        self.dy: list[str] = []
        self.marg_x = 0.0                # px de salida que hay que reservar a cada lado
        self.marg_y = 0.0
        self.rot: list[str] = []         # ángulo en radianes (variable t, después del zoompan)
        self.rot_max = 0.0
        self.zoom_base: str | None = None      # reemplaza el zoom de la toma (variable T)
        self.pan_base: tuple | None = None     # (px_expr, py_expr) en -1..1 del margen (variable T)
        self.centro: tuple | None = None       # (cx, cy) normalizados 0..1 del cuadro (variable T)

    @property
    def activa(self) -> bool:
        return bool(self.zmul or self.dx or self.dy or self.rot or self.zoom_base or self.pan_base or self.centro)


class Compilacion:
    def __init__(self, ctx: Ctx, insts: list[Inst]):
        self.ctx = ctx
        self.insts = insts
        self.cam = Camara()
        self.fuente: list[str] = []      # segmentos sobre el video original (tras el recorte)
        self.tiempo: list[str] = []      # segmentos tras fps (cuadros de salida, antes de la cámara)
        self.fps_override: str | None = None  # reemplaza "fps=N," de la etapa de velocidad (p. ej. minterpolate)
        self.vel_override: float | None = None  # reemplaza la velocidad de la toma (cámara lenta suave)
        self.post: list[tuple] = []      # (orden, secuencia, segmento)
        self.entradas: list[list] = []   # argumentos -i extra
        self.ids_entradas: list = []
        self.preparar: list = []         # callables que generan archivos (capas, LUT...) antes del render
        self.claves: list = []
        self.factor_fuente = 1.0         # multiplica los segundos de fuente necesarios
        self.fuente_extra = 0.0          # segundos de fuente adicionales
        self.avisos: list[str] = []
        self._lab = 0
        self._seq = 0
        self._aplicado = False

    # ------------------------------------------------------------ API para los efectos
    def et(self, pref="f") -> str:
        self._lab += 1
        return f"{pref}{self._lab}"

    def add_post(self, orden: float, seg: str):
        """Agrega un segmento de filtros a la cadena abierta (sin coma inicial ni final)."""
        self._seq += 1
        self.post.append((orden, self._seq, seg))

    def add_tiempo(self, seg: str):
        self.tiempo.append(seg)

    def add_fuente(self, seg: str):
        self.fuente.append(seg)

    def entrada(self, args: list, ident=None) -> int:
        """Registra una entrada extra (-i ...) y devuelve su índice en el filtro."""
        self.entradas.append(list(args))
        self.ids_entradas.append(ident)
        return len(self.entradas)  # 0 es la fuente principal

    def entrada_video(self, ruta: str, desde: float = 0.0, dur: float | None = None) -> int:
        a = []
        if desde:
            a += ["-ss", f"{desde:.3f}"]
        if dur:
            a += ["-t", f"{dur:.3f}"]
        from videostudio.engine.cache import id_archivo
        return self.entrada(a + ["-i", ruta], ["video", id_archivo(ruta), desde, dur])

    def entrada_imagen(self, ruta: str, dur: float) -> int:
        from videostudio.engine.cache import id_archivo
        return self.entrada(["-loop", "1", "-framerate", str(self.ctx.fps), "-t", f"{dur:.3f}", "-i", ruta],
                            ["img", id_archivo(ruta), dur])

    def entrada_generada(self, ruta: str, generar, args_pre: list | None = None, ident=None) -> int:
        """Entrada que se genera antes del render si no existe (capas de partículas, texturas)."""
        if generar is not None:
            self.preparar.append((ruta, generar))
        return self.entrada((args_pre or []) + ["-i", ruta], ident or ["gen", os.path.basename(ruta)])

    def archivo_generado(self, ruta: str, generar):
        """Archivo auxiliar (LUT, máscara) que no es entrada de ffmpeg pero se referencia en un filtro."""
        self.preparar.append((ruta, generar))

    # ------------------------------------------------------------ aplicación
    def aplicar(self):
        if self._aplicado:
            return self
        self._aplicado = True
        for inst in self.insts:
            inst.ef.fn(inst, self.ctx, self)
        return self

    @property
    def vacio(self) -> bool:
        self.aplicar()
        return not (self.cam.activa or self.fuente or self.tiempo or self.post or self.fps_override
                    or self.vel_override)

    # ------------------------------------------------------------ cadena
    def _zoompan(self, sh, N: int, VW: int, VH: int, fps: int) -> tuple[str, int, int]:
        """Devuelve (zoompan, ancho, alto) con las modificaciones de cámara."""
        c = self.cam
        T = f"(on/{fps})"
        z0, z1 = sh.z
        z0, z1 = max(z0, 1.0), max(z1, 1.0)
        p0, p1 = sh.px
        q0, q1 = sh.py
        A = sh.sh * 2
        prog = f"(on/{max(N - 1, 1)})"
        if c.zoom_base:
            zb = c.zoom_base.replace("{T}", T)
        else:
            zb = f"{z0}+({z1}-{z0})*(1-pow(1-{prog},2))"
        kf = getattr(sh, "kf", None) or []
        if kf:   # keyframes de cámara del editor: mandan sobre la curva base; los efectos se aplican encima
            zb = expr_keyframes(kf, "zoom", fps, zb)
        zmin = max(1.0 + 2 * c.marg_x / VW, 1.0 + 2 * c.marg_y / VH)
        z = f"({zb})"
        for m in c.zmul:
            z += f"*({m.replace('{T}', T)})"
        if zmin > 1.0001:
            z += f"*{n(zmin)}"
        shx = f"+{A}*exp(-on/4)*sin(on*2.3)" if A else ""
        shy = f"+{A * 0.6}*exp(-on/4)*cos(on*1.7)" if A else ""
        ddx = "".join(f"+2*({d.replace('{T}', T)})" for d in c.dx)
        ddy = "".join(f"+2*({d.replace('{T}', T)})" for d in c.dy)
        if c.centro:
            cx, cy = (e.replace("{T}", T) for e in c.centro)
            x = f"({cx})*iw-iw/zoom/2{shx}{ddx}"
            y = f"({cy})*ih-ih/zoom/2{shy}{ddy}"
        else:
            if c.pan_base:
                pxe, pye = (e.replace("{T}", T) for e in c.pan_base)
            else:
                pxe = f"{p0}+({p1}-{p0})*{prog}"
                pye = f"{q0}+({q1}-{q0})*{prog}" if (q0 or q1) else None
            if kf:
                pxe = expr_keyframes(kf, "pan_x", fps, pxe)
                pye = expr_keyframes(kf, "pan_y", fps, pye or "0")
            x = f"(iw-iw/zoom)/2*(1+({pxe})){shx}{ddx}"
            y = f"(ih-ih/zoom)/2*(1+({pye})){shy}{ddy}" if pye else f"(ih-ih/zoom)/2{shy}{ddy}"
        W, H = VW, VH
        if c.rot:
            a = min(c.rot_max, 0.8)
            r = max(VW / VH, VH / VW)
            m = math.cos(a) + r * math.sin(a)
            W, H = par(VW * m), par(VH * m)
        return f"zoompan=z='{z}':x='{x}':y='{y}':d=1:s={W}x{H}:fps={fps}", W, H

    def filtro(self, sh, dur: float, VW: int, VH: int, fps: int) -> str:
        self.aplicar()
        N = int(round(dur * fps))
        post = "".join("," + seg for _, _, seg in sorted(self.post, key=lambda x: (x[0], x[1])))
        if sh.negro:
            return (f"color=black:s={VW}x{VH}:r={fps}:d={dur},format=yuv420p,trim=end_frame={N},"
                    f"setpts=PTS-STARTPTS{post},setsar=1,format=yuv420p[p0]")
        pre = "[0:v]"
        if sh.recorte:
            from videostudio.engine.recorte import filtro as filtro_recorte
            pre += filtro_recorte(sh.recorte) + ","
        for seg in self.fuente:
            pre += seg + ","
        if sh.freeze:
            pre += f"fps={fps},trim=end_frame=1,tpad=stop_mode=clone:stop_duration={dur + 1},"
        elif sh.ramp:
            v1, v2, tc = sh.ramp
            pre += (f"setpts='if(lt(T-STARTT,{v1 * tc}),(T-STARTT)/{v1},{tc}+((T-STARTT)-{v1 * tc})/{v2})/TB',"
                    f"{self.fps_override or f'fps={fps}'},")
        else:
            vel = sh.vel if self.vel_override is None else self.vel_override
            pre += f"setpts=(PTS-STARTPTS)/{vel},{self.fps_override or f'fps={fps}'},"
        for seg in self.tiempo:
            pre += seg + ","
        zp, W, H = self._zoompan(sh, N, VW, VH, fps)
        pre += (f"scale={VW * 2}:{VH * 2}:flags=lanczos,{zp},"
                f"trim=end_frame={N},setpts=PTS-STARTPTS")
        if self.cam.rot:
            ang = "+".join(f"({r})" for r in self.cam.rot)
            pre += f",rotate=a='{ang}':ow={VW}:oh={VH}:c=black"
        if sh.blur:
            pre += f",boxblur={sh.blur:g}:2,eq=brightness=-0.28:saturation=0.8"
        pre += post
        if sh.dark:
            pre += f",fade=out:st={dur - sh.dark:.3f}:d={sh.dark}"
        pre += ",setsar=1,format=yuv420p[p0]"
        return pre

    def segundos_fuente(self, sh, base: float) -> float:
        f = self.factor_fuente
        if self.vel_override is not None and not (sh.ramp or sh.freeze):
            f *= self.vel_override / (sh.vel or 1)
        return base * f + self.fuente_extra
