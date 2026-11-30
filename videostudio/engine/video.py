# -*- coding: utf-8 -*-
"""Tomas -> grupos -> base. Traducción directa de render_v2_1.py (shot_filter / render_grupo / unir_grupos),
pero con caché por TOMA y render en paralelo.

Efectos (videostudio/efectos): si el plan usa "efectos" o transiciones del catálogo, cada toma con efectos se
compila con `efectos.Compilacion` (misma cadena base + ganchos). Las tomas sin efectos, y los planes que no usan
efectos, siguen exactamente el camino clásico (mismo filtro y misma clave de caché)."""
from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor, as_completed

from . import ffmpeg as ff
from .cache import Cache, clave, id_archivo
from .plan import EASE_DEFECTO, Plan, Toma, cuadro
from .recorte import filtro as filtro_recorte


def _f(n, fps):  # frames exactos
    return int(round(n * fps))


def cuadros_transicion(dur: float, fps: int) -> int:
    """Cuadros que dura una transición xfade (y que se alarga la última toma del grupo anterior)."""
    return max(1, cuadro(dur, fps))


# ---------------------------------------------------------------------- keyframes de cámara
_EASE_EXPR = {
    "lineal": "{p}",
    "entrada": "({p})*({p})",
    "salida": "(1-(1-{p})*(1-{p}))",
    "suave": "({p})*({p})*(3-2*({p}))",
    "mantener": "0",
}


def _num(x: float) -> str:
    return f"{x:.6g}"


def expr_keyframes(kf: list, prop: str, fps: int, defecto: str) -> str:
    """Expresión ffmpeg (variable `on` = cuadro de salida) de `prop` por tramos, igual que plan.interpolar."""
    ks = sorted((k for k in kf if k.get(prop) is not None), key=lambda k: k["t"])
    if not ks:
        return defecto
    out = _num(ks[-1][prop])
    for a, b in reversed(list(zip(ks, ks[1:]))):
        na, nb = a["t"] * fps, b["t"] * fps
        va, vb = float(a[prop]), float(b[prop])
        if nb - na <= 1e-9 or va == vb:
            tramo = _num(va)
        else:
            p = f"((on-{_num(na)})/{_num(nb - na)})"
            e = _EASE_EXPR.get(a.get("ease") or EASE_DEFECTO, _EASE_EXPR[EASE_DEFECTO]).format(p=p)
            tramo = f"{_num(va)}+({_num(vb - va)})*{e}"
        out = f"if(lt(on,{_num(nb)}),{tramo},{out})"
    return f"if(lt(on,{_num(ks[0]['t'] * fps)}),{_num(ks[0][prop])},{out})"


EXT_IMAGEN = (".png", ".jpg", ".jpeg", ".webp", ".bmp")


def es_imagen(ruta) -> bool:
    """True si la fuente de una toma es una imagen fija (toma de imagen / Ken Burns)."""
    return bool(ruta) and os.path.splitext(str(ruta))[1].lower() in EXT_IMAGEN


def filtro_toma(sh: Toma, dur: float, VW: int, VH: int, fps: int, fx=None) -> str:
    """Cadena de filtros de una toma (entrada [0:v], salida [p0]). `fx`: compilación de efectos o None."""
    if fx is not None:
        return fx.filtro(sh, dur, VW, VH, fps)
    N = _f(dur, fps)
    if sh.negro:
        return f"color=black:s={VW}x{VH}:r={fps}:d={dur},format=yuv420p,trim=end_frame={N},setpts=PTS-STARTPTS[p0]"
    pre = "[0:v]"
    img = es_imagen(sh.src)
    if sh.recorte:
        pre += filtro_recorte(sh.recorte) + ","
    if sh.freeze:
        pre += f"fps={fps},trim=end_frame=1,tpad=stop_mode=clone:stop_duration={dur + 1},"
    elif sh.ramp:
        v1, v2, tc = sh.ramp
        pre += (f"setpts='if(lt(T-STARTT,{v1 * tc}),(T-STARTT)/{v1},{tc}+((T-STARTT)-{v1 * tc})/{v2})/TB',"
                f"fps={fps},")
    else:
        pre += f"setpts=(PTS-STARTPTS)/{sh.vel},fps={fps},"
    if getattr(sh, "rellenar", False) and not sh.freeze:   # la fuente se acaba antes: repite el último cuadro
        pre += f"tpad=stop_mode=clone:stop_duration={dur + 1:g},"
    z0, z1 = sh.z
    z0, z1 = max(z0, 1.0), max(z1, 1.0)
    p0, p1 = sh.px
    q0, q1 = sh.py
    A = sh.sh * 2  # px en la imagen 2x
    prog = f"(on/{max(N - 1, 1)})"
    ease = f"(1-pow(1-{prog},2))"   # ease-out
    zexpr = f"{z0}+({z1}-{z0})*{ease}"
    shx = f"+{A}*exp(-on/4)*sin(on*2.3)" if A else ""
    shy = f"+{A * 0.6}*exp(-on/4)*cos(on*1.7)" if A else ""
    if sh.kf:   # keyframes: zoom/pan por tramos (lo que no definen sigue la curva normal)
        zexpr = expr_keyframes(sh.kf, "zoom", fps, zexpr)
        pxe = expr_keyframes(sh.kf, "pan_x", fps, f"{p0}+({p1}-{p0})*{prog}")
        pye = expr_keyframes(sh.kf, "pan_y", fps, f"{q0}+({q1}-{q0})*{prog}")
        xexpr = f"(iw-iw/zoom)/2*(1+({pxe})){shx}"
        yexpr = f"(ih-ih/zoom)/2*(1+({pye})){shy}"
    else:
        xexpr = f"(iw-iw/zoom)/2*(1+({p0}+({p1}-{p0})*{prog})){shx}"
        if q0 or q1:
            yexpr = f"(ih-ih/zoom)/2*(1+({q0}+({q1}-{q0})*{prog})){shy}"
        else:
            yexpr = f"(ih-ih/zoom)/2{shy}"
    if img:   # imagen fija: se recorta a cubrir el cuadro (conserva proporción) antes del Ken Burns
        pre += (f"format=rgb24,scale={VW * 2}:{VH * 2}:force_original_aspect_ratio=increase:flags=lanczos,"
                f"crop={VW * 2}:{VH * 2},")
    pre += (f"scale={VW * 2}:{VH * 2}:flags=lanczos,"
            f"zoompan=z='{zexpr}':x='{xexpr}':y='{yexpr}':d=1:s={VW}x{VH}:fps={fps},"
            f"trim=end_frame={N},setpts=PTS-STARTPTS")
    if sh.blur:
        pre += f",boxblur={sh.blur:g}:2,eq=brightness=-0.28:saturation=0.8"
    if sh.dark:
        pre += f",fade=out:st={dur - sh.dark:.3f}:d={sh.dark}"
    pre += ",setsar=1,format=yuv420p[p0]"
    return pre


def src_len(sh: Toma, dur: float, fx=None) -> float:
    if sh.ramp:
        v1, v2, tc = sh.ramp
        base = v1 * tc + v2 * max(0, dur - tc) + 0.5
    elif sh.freeze:
        base = 0.5
    else:
        base = dur * sh.vel + 0.5
    return fx.segundos_fuente(sh, base) if fx is not None else base


def _hwaccel(src: str) -> list:
    """Decodificación por GPU (NVDEC) solo para fuentes grandes (>= 1440p): en 1080p o menos la CPU decodifica igual
    de rápido y cada contexto CUDA extra gasta VRAM (4 GB en la RTX 3050). DEVEYES_HWACCEL=no la apaga, =si la fuerza."""
    pref = (os.environ.get("DEVEYES_HWACCEL") or "auto").lower()
    if pref in ("no", "0", "cpu") or ff.preferencia_encoder() == "cpu":
        return []
    try:
        if pref not in ("si", "sí", "1", "cuda"):
            st = [s for s in ff.probe_cache(src).get("streams", []) if s.get("codec_type") == "video"]
            if not st or int(st[0].get("height") or 0) < 1440:
                return []
        return ["-hwaccel", "cuda"] if ff.nvenc_disponible() else []
    except Exception:  # noqa: BLE001
        return []


class TomaTrabajo:
    """Una toma concreta a renderizar (con su duración real, que incluye la cola de la transición)."""

    def __init__(self, plan: Plan, sh: Toma, dur: float, venc: list, cache: Cache, fx=None):
        self.sh, self.dur = sh, dur
        self.fx = fx
        self.fc = filtro_toma(sh, dur, plan.VW, plan.VH, plan.fps, fx)
        if getattr(sh, "color", None) and self.fc.rstrip().endswith("[p0]"):   # corrección de color de la toma
            from .color_correccion import filtro as filtro_color
            fcol = filtro_color(sh.color)
            if fcol:
                self.fc = self.fc.rstrip()[:-4] + "," + fcol + ",format=yuv420p[p0]"
        if sh.negro:
            self.inp = ["-f", "lavfi", "-i", "anullsrc"]
        elif es_imagen(sh.src):   # toma de imagen fija: se repite el cuadro (sin -ss)
            self.inp = ["-loop", "1", "-framerate", str(plan.fps), "-t", f"{src_len(sh, dur, fx):.3f}", "-i", sh.src]
        else:
            self.inp = _hwaccel(sh.src) + ["-ss", f"{sh.ss}", "-t", f"{src_len(sh, dur, fx):.3f}", "-i", sh.src]
        self.inp_extra = [a for e in fx.entradas for a in e] if fx is not None else []
        self.venc = venc
        self.fps = plan.fps
        self.frames = _f(dur, plan.fps)
        if fx is None:
            self.key = clave("toma", self.fc, self.inp[:-1], None if sh.negro else id_archivo(sh.src), venc, plan.fps)
        else:
            from videostudio.efectos import VERSION
            self.key = clave("toma", self.fc, self.inp[:-1], None if sh.negro else id_archivo(sh.src), venc, plan.fps,
                             "efectos", VERSION, fx.ids_entradas, fx.claves)
        self.out = cache.ruta("tomas", self.key, ".mp4")

    def render(self):
        if self.fx is not None:
            from videostudio.efectos.nucleo import preparar_archivo
            for ruta, generar in self.fx.preparar:   # capas de partículas, LUT, texturas (con caché propia)
                preparar_archivo(ruta, generar)
        tmp = Cache.tmp_de(self.out)
        if self.fx is not None and len(self.fc) > 6000:
            fcf = tmp + ".fc.txt"
            with open(fcf, "w", encoding="utf-8") as fh:
                fh.write(self.fc)
            fca = ["-/filter_complex", fcf]
        else:
            fcf, fca = None, ["-filter_complex", self.fc]
        try:
            from videostudio.plugins import args_vulkan   # plugins GLSL (docs/plugins.md)
            ff.run(args_vulkan(self.fc) + self.inp + self.inp_extra + fca + ["-map", "[p0]", "-an"] + self.venc +
                   ["-r", str(self.fps)] + (["-frames:v", str(self.frames)] if self.fx is not None else []) + [tmp],
                   desc=self.sh.ref)
        finally:
            if fcf and os.path.exists(fcf):
                os.remove(fcf)
        Cache.publicar(tmp, self.out)


def preparar_tomas(plan: Plan, cache: Cache, venc: list) -> list:
    """Lista de grupos, cada uno con su lista de TomaTrabajo."""
    from videostudio.efectos import integracion as fxi
    pf = fxi.preparar_plan(plan, cache.raiz)   # None si el plan no usa efectos: camino clásico intacto
    TomaCuadro = None
    if any(getattr(sh, "cuadro", None) is not None for g in plan.grupos for sh in g.tomas):
        try:   # tomas con `cuadro` (docs/cuadro.md): mismo contrato que TomaTrabajo
            from videostudio.cuadro.toma import TomaCuadro
        except ImportError:
            print("   aviso: el compositor por cuadro no está instalado; las tomas con 'cuadro' van por el camino "
                  "clásico")
    fps = plan.fps
    grupos = []
    for i, g in enumerate(plan.grupos):
        nxt = plan.grupos[i + 1].transicion if i + 1 < len(plan.grupos) else None
        extra = nxt[1] if nxt else 0
        n_tr = cuadros_transicion(extra, fps) if nxt else 0
        n = len(g.tomas)
        lst, t0 = [], g.inicio
        for k, sh in enumerate(g.tomas):
            ultima = k == n - 1
            d = sh.d + (extra if ultima else 0)
            # cuadros sobre el tiempo ACUMULADO (sin deriva con duraciones fraccionarias, p. ej. 0.25 s a 30 fps);
            # la duración solo cambia si el número de cuadros difiere (planes en la rejilla: filtros idénticos)
            nf = max(1, cuadro(t0 + sh.d, fps) - cuadro(t0, fps) + (n_tr if ultima else 0))
            if nf != _f(d, fps):
                d = nf / fps
            fx = fxi.compilar_toma(pf, i, k, n, sh, d, t0) if pf is not None else None
            if getattr(sh, "cuadro", None) is not None and TomaCuadro is not None:   # compositor por cuadro
                lst.append(TomaCuadro(plan, sh, d, venc, cache, fx, t0_salida=t0, gi=i, k=k, n_tomas=n, pf=pf))
            else:
                lst.append(TomaTrabajo(plan, sh, d, venc, cache, fx))
            t0 += sh.d
        grupos.append(lst)
    return grupos


def render_tomas(grupos: list, jobs: int, progreso=None) -> tuple[int, int]:
    """Renderiza en paralelo las tomas que no estén en caché. Devuelve (hechas, reusadas)."""
    unicas = {}
    for g in grupos:
        for t in g:
            unicas.setdefault(t.key, t)
    faltan = [t for t in unicas.values() if not os.path.exists(t.out)]
    reusadas = len(unicas) - len(faltan)
    if faltan:
        from .procesos import Ejecutor   # hereda la tarea (cancelación) a los hilos
        faltan.sort(key=lambda t: -t.frames)   # las largas primero: menos cola al final
        with Ejecutor(max_workers=max(1, jobs)) as ex:
            futs = {ex.submit(t.render): t for t in faltan}
            for k, fu in enumerate(as_completed(futs), 1):
                fu.result()
                if progreso:
                    progreso(k, len(faltan), futs[fu])
    return len(faltan), reusadas


def unir_grupos(plan: Plan, grupos: list, cache: Cache, venc: list) -> tuple[str, bool]:
    """Une las tomas de cada grupo (concat sin recodificar) y los grupos con xfade -> base.mp4."""
    trans = [g.transicion for g in plan.grupos]
    from videostudio.plugins import filtro_transicion, fijar_transiciones   # plugins 'id@versión' (docs/plugins.md)
    trans = fijar_transiciones(trans)
    key = clave("base", [[t.key for t in g] for g in grupos], trans, [g.inicio for g in plan.grupos], venc, plan.fps)
    out = cache.ruta("base", key, ".mp4")
    if os.path.exists(out):
        return out, True
    args, fc = [], []
    for i, g in enumerate(grupos):
        if len(g) == 1:
            args += ["-i", g[0].out]
        else:
            lst = os.path.join(cache.raiz, "tmp", f"concat_{key}_{i:02d}.txt")
            with open(lst, "w", encoding="utf-8") as fh:
                for t in g:
                    p = t.out.replace("\\", "/").replace("'", "'\\''")
                    fh.write(f"file '{p}'\n")
            args += ["-f", "concat", "-safe", "0", "-i", lst]
    cur = "0:v"
    for i in range(1, len(grupos)):
        tr = trans[i]
        T = plan.grupos[i].inicio
        if tr:
            fc.append(filtro_transicion(cur, f"{i}:v", tr, T, plan.fps, plan.VW, plan.VH, f"x{i}", cache.raiz)
                      or f"[{cur}][{i}:v]xfade=transition={tr[0]}:duration={tr[1]}:offset={T:.3f}[x{i}]")
        else:
            fc.append(f"[{cur}][{i}:v]concat=n=2:v=1:a=0[x{i}]")
        cur = f"x{i}"
    if not fc:
        fc.append("[0:v]null[x0]")
        cur = "x0"
    fcf = os.path.join(cache.raiz, "tmp", f"fc_base_{key}.txt")
    with open(fcf, "w", encoding="utf-8") as fh:
        fh.write(";\n".join(fc))
    tmp = Cache.tmp_de(out)
    from videostudio.plugins import args_vulkan   # plugins GLSL: un solo dispositivo Vulkan (docs/plugins.md)
    ff.run(args_vulkan(";".join(fc)) + args + ["-/filter_complex", fcf, "-map", f"[{cur}]", "-an"] + venc + ["-r", str(plan.fps), tmp],
           desc="unión de grupos")
    Cache.publicar(tmp, out)
    return out, False
