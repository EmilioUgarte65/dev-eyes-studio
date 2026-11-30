# -*- coding: utf-8 -*-
"""Prueba automática y vistas previas: renderiza un plugin sobre los clips de muestra (assets/plugins/_muestras)
con el MISMO código que usa el motor (fase post de efectos.Compilacion para efectos; xfade o la unión GLSL para
transiciones)."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time

from .biblioteca import MUESTRAS, Plugin
from .manifest import PluginError, hash_codigo, leer_carpeta, normalizar


def _cache_dir() -> str:
    d = os.environ.get("DEVEYES_CACHE") or os.path.join(tempfile.gettempdir(), "deveyes_plugins_cache")
    os.makedirs(d, exist_ok=True)
    return d


def _muestra(nombre: str) -> str:
    p = os.path.join(MUESTRAS, nombre)
    if os.path.isfile(p):
        return p
    # respaldo sin archivos: patrón de prueba generado
    d = os.path.join(_cache_dir(), "muestras")
    os.makedirs(d, exist_ok=True)
    q = os.path.join(d, nombre)
    if not os.path.isfile(q):
        from videostudio.engine import ffmpeg as ff
        src = "testsrc2=s=640x360:r=30:d=4" if nombre == "a.mp4" else "mandelbrot=s=640x360:r=30"
        ff.run(["-f", "lavfi", "-i", src, "-t", "4", "-pix_fmt", "yuv420p", "-c:v", "libx264", "-crf", "24", q],
               desc="muestra")
    return q


def render_muestra(m: dict, codigo: str, salida: str, vals: dict | None = None, dur: float | None = None,
                   W: int = 640, H: int = 360, fps: int = 30, al_beat: bool = True, bpm: float = 120.0) -> dict:
    """Renderiza la muestra a `salida` (.mp4). Efecto: `dur` s (1 por defecto) del clip A con beats a `bpm`.
    Transición: A -> B con la duración sugerida (≈1.2 s en total). Lanza PluginError con el error de ffmpeg."""
    from videostudio.engine import ffmpeg as ff
    from videostudio.engine.ffmpeg import FFmpegError
    from . import args_vulkan
    m = normalizar(m)
    vals = dict(vals or {})
    pl = Plugin(m, codigo, "", "borrador", hash_codigo(m, codigo))
    t0 = time.time()
    enc = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-pix_fmt", "yuv420p", "-an"]
    os.makedirs(os.path.dirname(os.path.abspath(salida)), exist_ok=True)
    try:
        if m["tipo"] == "transicion":
            from . import integracion as I
            from . import motores
            d = float(dur or m.get("duracion_sugerida") or 0.6)
            d = min(max(d, 0.2), 1.5)
            la = 0.3 + d
            na, nb = int(round(la * fps)), int(round(la * fps))
            base = (f"[0:v]fps={fps},scale={W}:{H},setsar=1,format=yuv420p,trim=end_frame={na},setpts=PTS-STARTPTS[a];"
                    f"[1:v]fps={fps},scale={W}:{H},setsar=1,format=yuv420p,trim=end_frame={nb},setpts=PTS-STARTPTS[b];")
            T = la - d
            if m["motor"] == "ffmpeg":
                from . import params as P
                v = P.resolver(m, vals, "muestra")
                xf = motores.expr_transicion_ffmpeg(m, codigo, v)
                fc = base + f"[a][b]xfade=transition={xf}:duration={d}:offset={T:.3f}[o]"
            else:
                from . import params as P
                v = P.resolver(m, vals, "muestra")
                if not motores.libplacebo_disponible():
                    raise PluginError("este equipo no tiene libplacebo/Vulkan para probar shaders")
                nd = max(1, int(round(d * fps)))
                sh = motores.glsl_libplacebo_transicion(m, codigo, v, nd, fps, W / H)
                ruta = motores.ruta_shader(_cache_dir(), sh)
                fc = base + motores.filtro_union_glsl(ruta, "a", "b", T, d, fps, W, H, "o", "u")
            ff.run(args_vulkan(fc) + ["-i", _muestra("a.mp4"), "-i", _muestra("b.mp4"), "-filter_complex", fc, "-map", "[o]"] + enc
                   + ["-r", str(fps), salida], desc=f"muestra {m['id']}")
            total = 2 * la - d
            medio = T + d / 2
        else:
            from videostudio.efectos.compilar import Compilacion
            from videostudio.efectos.nucleo import Ctx, Inst, preparar_archivo, resolver_params
            from .integracion import efecto_desde_plugin
            d = float(dur or 1.0)
            ef = efecto_desde_plugin(pl)
            dados = dict(vals)
            if ef.disparo and al_beat:
                dados.setdefault("al_beat", True)
            p = resolver_params(ef, dados, "muestra")
            spb = 60.0 / bpm
            beats = [(round(i * spb, 4), i) for i in range(int(d / spb) + 2)]
            ctx = Ctx(VW=W, VH=H, fps=fps, dur=d, beats=beats, periodo_beat=spb, s=max(W, H) / 1920.0,
                      ref="muestra", cache_dir=_cache_dir())
            comp = Compilacion(ctx, [Inst(ef, p, 0.0, d, "toma", "muestra")]).aplicar()
            for ruta, gen in comp.preparar:
                preparar_archivo(ruta, gen)
            N = int(round(d * fps))
            post = "".join("," + seg for _, _, seg in sorted(comp.post, key=lambda x: (x[0], x[1])))
            fc = (f"[0:v]fps={fps},scale={W}:{H},setsar=1,format=yuv420p,trim=end_frame={N},setpts=PTS-STARTPTS"
                  f"{post},setsar=1,format=yuv420p[o]")
            extra = [a for e in comp.entradas for a in e]
            ff.run(args_vulkan(fc) + ["-i", _muestra("a.mp4")] + extra + ["-filter_complex", fc, "-map", "[o]", "-frames:v", str(N)]
                   + enc + ["-r", str(fps), salida], desc=f"muestra {m['id']}")
            total, medio = d, d / 2
    except FFmpegError as e:
        raise PluginError("no compila/renderiza: " + str(e)[-900:])
    if not os.path.isfile(salida) or os.path.getsize(salida) < 1000:
        raise PluginError("la muestra salió vacía")
    return {"salida": salida, "dur": round(total, 3), "medio": round(medio, 3), "segundos": round(time.time() - t0, 2)}


def miniatura(video: str, t: float, salida: str, ancho: int = 320) -> str:
    from videostudio.engine import ffmpeg as ff
    ff.run(["-ss", f"{t:.3f}", "-i", video, "-frames:v", "1", "-vf", f"scale={ancho}:-2", salida], desc="miniatura")
    return salida


def probar_carpeta(carpeta: str) -> dict:
    """Prueba de instalación: 1 s de muestra -> carpeta/preview.mp4 + miniatura.png. Lanza PluginError.
    Los tipos del Taller (defx/2: fondo, filtro_py, grafico, sonido, pieza) se prueban con videostudio.taller."""
    m, codigo = leer_carpeta(carpeta)
    if m["tipo"] not in ("efecto", "transicion", "texto", "generador"):
        from videostudio.taller.prueba import probar_instalacion
        return probar_instalacion(carpeta)
    out = os.path.join(carpeta, "preview.mp4")
    info = render_muestra(m, codigo, out, W=480, H=270)
    miniatura(out, info["medio"], os.path.join(carpeta, "miniatura.png"))
    return info


def diferencia_media(a: str, b: str) -> float:
    """Diferencia media (0..255) entre dos videos del mismo tamaño (para saber si un efecto hace algo)."""
    from videostudio.engine.ffmpeg import FFMPEG
    r = subprocess.run([FFMPEG, "-hide_banner", "-i", a, "-i", b, "-lavfi", "[0:v][1:v]scale2ref[x][y];[x][y]blend=all_mode=difference,signalstats,metadata=print:key=lavfi.signalstats.YAVG", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    vals = [float(x.split("=")[1]) for x in r.stderr.splitlines() if "YAVG=" in x]
    return sum(vals) / len(vals) if vals else 0.0
