# -*- coding: utf-8 -*-
"""Render de shaders del Taller con libplacebo de ffmpeg a cuadros crudos (numpy), para la prueba y para capas.

El mismo envoltorio que usa el render final (`plugins.motores.glsl_libplacebo_*`), pero con entrada/salida RGB
cruda por tuberías (`format=rgba` alrededor de libplacebo: ida y vuelta exacta, medido) y, en pruebas, el
centinela de NaN/Inf (magenta puro) para contarlos.

    for img, t_llegada in correr(ruta_shader, W, H, fps, n, entradas=lista_de_cuadros):   # efecto
        ...
    for img, _ in correr(ruta_shader, W, H, fps, n):                                     # fondo (sobre negro)
        ...
    capa = render_capa(el, params, W=1080, H=1920, fps=30, dur=4.0, salida="cache/fondo.mp4")  # fondo -> MP4

moderngl (medido el 9-nov-2026 en esta laptop): 27-35 c/s a 1080×1920 subiendo y leyendo cada cuadro (el contexto
sin ventana cae en la Intel UHD, no en la RTX), por debajo de los 60 c/s pedidos: se queda libplacebo (§1.6)."""
from __future__ import annotations

import os
import subprocess
import threading
import time

import numpy as np

_BASE: dict = {}


def _ff():
    from videostudio.engine.ffmpeg import FFMPEG
    return FFMPEG


def disponible() -> bool:
    from videostudio.plugins.motores import libplacebo_disponible
    return libplacebo_disponible()


def filtro(ruta_shader: str, W: int, H: int) -> str:
    from videostudio.plugins.motores import _ruta_ff
    return (f"format=rgba,libplacebo=w={W}:h={H}:custom_shader_path={_ruta_ff(ruta_shader)}:dithering=none:"
            f"format=rgba,format=rgb24")


def correr(ruta_shader: str, W: int, H: int, fps: int, n: int, *, entradas=None, entrada_wh=None,
           timeout: float = 240.0):
    """Generador de (cuadro uint8 H×W×3, instante de llegada). `entradas`: iterable de cuadros uint8 (tamaño
    `entrada_wh` o W×H) o None para un fondo sobre `color=black`. Proceso registrado (Cancelar lo mata)."""
    from videostudio.engine import procesos
    from videostudio.plugins import args_vulkan
    vf = filtro(ruta_shader, W, H)
    if entradas is None:
        ent = ["-f", "lavfi", "-i", f"color=c=black:s={W}x{H}:r={fps}:d={n / fps + 1:.3f}"]
    else:
        ew, eh = entrada_wh or (W, H)
        ent = ["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{ew}x{eh}", "-r", str(fps), "-i", "-"]
    cmd = [_ff(), "-hide_banner", "-v", "error"] + args_vulkan(vf) + ent + ["-vf", vf, "-frames:v", str(n),
                                                                             "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    p = procesos.popen(cmd, stdin=subprocess.PIPE if entradas is not None else subprocess.DEVNULL,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    err = []
    threading.Thread(target=lambda: err.append(p.stderr.read()), daemon=True).start()
    fallo = []

    def escribir():
        try:
            for img in entradas:
                p.stdin.write(np.ascontiguousarray(img, dtype=np.uint8).tobytes())
        except (OSError, ValueError) as ex:
            fallo.append(ex)
        finally:
            try:
                p.stdin.close()
            except OSError:
                pass
    if entradas is not None:
        threading.Thread(target=escribir, daemon=True).start()
    tam = W * H * 3
    t_lim = time.time() + timeout
    leidos = 0
    try:
        while leidos < n:
            if time.time() > t_lim:
                raise RuntimeError(f"libplacebo tardó más de {timeout:.0f} s")
            b = p.stdout.read(tam)
            if not b or len(b) < tam:
                break
            leidos += 1
            yield np.frombuffer(b, np.uint8).reshape(H, W, 3), time.perf_counter()
    finally:
        try:
            if p.poll() is None:
                p.kill()
        except OSError:
            pass
        p.wait()
        procesos.quitar(p)
    if leidos < n:
        txt = (err[0] if err else b"").decode("utf-8", "replace").strip()[-700:]
        raise RuntimeError(f"el shader no renderizó ({leidos}/{n} cuadros): {txt or 'sin detalle'}")


def medir(ruta_shader: str, W: int, H: int, fps: int, entradas: list | None, n: int = 30) -> tuple[float, float]:
    """(p50, p95) en ms por cuadro de la tubería con ESTE shader, leyendo y descartando (sin procesar nada en
    Python: si se procesa mientras se lee, la tubería se frena y el tiempo medido es el del procesamiento)."""
    ent = None
    if entradas is not None:
        ent = [entradas[i % len(entradas)] for i in range(n)]
    ts = [t for _, t in correr(ruta_shader, W, H, fps, n, entradas=ent)]
    d = np.diff(ts[2:]) * 1000 if len(ts) > 4 else np.array([0.0])
    return float(np.percentile(d, 50)), float(np.percentile(d, 95))


def costo_base(W: int, H: int, fps: int = 30, n: int = 30) -> float:
    """ms por cuadro (p50) de la misma tubería con un shader identidad: se resta para estimar lo que cuesta el
    shader. Se mide una vez por proceso y tamaño."""
    k = (W, H)
    if k in _BASE:
        return _BASE[k]
    from videostudio.plugins import motores
    m = {"id": "de.identidad", "tipo": "efecto", "motor": "glsl", "parametros": []}
    sh = motores.glsl_libplacebo_efecto(m, "vec4 efecto(vec2 uv){ return getColor(uv); }\n", {}, fps=fps,
                                        ratio=W / H, VW=W, VH=H, a=0.0, b=1e6, golpes=[], beats_por_param={})
    ruta = motores.ruta_shader(_cache(), sh)
    _BASE[k] = medir(ruta, W, H, fps, [np.zeros((H, W, 3), np.uint8)], n)[0]
    return _BASE[k]


def _cache() -> str:
    d = os.environ.get("DEVEYES_CACHE") or os.path.join(os.path.expanduser("~"), ".deveyes_cache")
    os.makedirs(d, exist_ok=True)
    return d


def shader_de(el_o_manifest, codigo: str | None, vals: dict, *, W: int, H: int, fps: int, a: float = 0.0,
              b: float = 1e6, golpes=(), centinela_nan: bool = False) -> str:
    """Ruta del shader de libplacebo (caché por hash) para un efecto o fondo del Taller."""
    from videostudio.plugins import motores
    m = getattr(el_o_manifest, "manifest", el_o_manifest)
    cod = codigo if codigo is not None else el_o_manifest.codigo
    kw = dict(fps=fps, ratio=W / H, VW=W, VH=H, a=a, b=b, golpes=list(golpes), beats_por_param={},
              centinela_nan=centinela_nan)
    sh = (motores.glsl_libplacebo_fondo(m, cod, vals, **kw) if m["tipo"] == "fondo"
          else motores.glsl_libplacebo_efecto(m, cod, vals, **kw))
    return motores.ruta_shader(_cache(), sh)


def render_capa(el, params: dict | None, *, W: int, H: int, fps: int, dur: float, salida: str,
                golpes=(), venc: list | None = None) -> dict:
    """Renderiza un FONDO del Taller (GLSL) a un MP4 opaco (capa de plano `fondo`). `golpes` en s locales.
    → {"archivo", "W", "H", "fps", "n", "dur", "huella"}. Lo puede usar el compositor (N) para el plano fondo."""
    from videostudio.engine import ffmpeg as ff
    from videostudio.plugins import args_vulkan
    from videostudio.plugins import params as P
    from videostudio.plugins.motores import _ruta_ff
    m = el.manifest
    if m["tipo"] != "fondo":
        raise ValueError(f"render_capa es para fondos (es un {m['tipo']})")
    vals = P.resolver(m, params or {}, f"fondo {el.ref}")
    n = max(1, int(round(dur * fps)))
    ruta = shader_de(el, None, vals, W=W, H=H, fps=fps, golpes=golpes)
    vf = (f"format=rgba,libplacebo=w={W}:h={H}:custom_shader_path={_ruta_ff(ruta)}:dithering=none,"
          "format=yuv420p,setsar=1")
    enc = venc or ["-c:v", "libx264", "-preset", "medium", "-crf", "14", "-pix_fmt", "yuv420p"]
    os.makedirs(os.path.dirname(os.path.abspath(salida)), exist_ok=True)
    tmp = salida + ".tmp.mp4"
    ff.run(args_vulkan(vf) + ["-f", "lavfi", "-i", f"color=c=black:s={W}x{H}:r={fps}:d={dur + 1:.3f}", "-vf", vf,
                              "-frames:v", str(n)] + enc + ["-r", str(fps), "-an", tmp], desc=f"fondo {el.ref}")
    os.replace(tmp, salida)
    return {"archivo": os.path.abspath(salida), "W": W, "H": H, "fps": fps, "n": n, "dur": n / fps,
            "huella": getattr(el, "huella", "")}
