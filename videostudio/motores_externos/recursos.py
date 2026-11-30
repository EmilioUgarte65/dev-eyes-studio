# -*- coding: utf-8 -*-
"""Perfil de recursos y límites amigables con la PC («que la compu no batalle»).

Diseñado para laptops y equipos de trabajo (p. ej. i5-12450H, 32 GB RAM, RTX 3050 4 GB VRAM y disco con poco espacio):
- Subprocesos de render (FFmpeg, Node, navegadores headless) corren en `BELOW_NORMAL_PRIORITY_CLASS` en Windows.
- Concurrencia acotada (`DEVEYES_MAX_CONCURRENCIA`, defecto 2 trabajadores máximo).
- Node acotado a `--max-old-space-size=2048` (2 GB) para que Remotion/CLI nunca acaparen la RAM.
- Modo `ligero` (vista previa rápida a 540p, 24/30 fps, 1 trabajador) frente a `final` (1080p, hasta 2 trabajadores).
- Guardián de espacio en disco antes de instalar runtimes bajo demanda en `%LOCALAPPDATA%\\DevEyesStudio\\runtimes`.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass

from videostudio.engine.procesos import flags_proceso

MIN_DISCO_LIBRE_MB = 1500  # mínimo libre (1.5 GB) antes de descargar paquetes npm bajo demanda
MAX_HEAP_NODE_MB = 2048

LICENCIAS = {
    "hyperframes": {
        "nombre": "HyperFrames (heygen-com/hyperframes)",
        "licencia": "Apache-2.0",
        "resumen": "Software libre (Apache License 2.0): uso personal y comercial gratuito sin límite de empleados.",
        "requiere_pago_empresa": False,
    },
    "remotion": {
        "nombre": "Remotion",
        "licencia": "Remotion License",
        "resumen": (
            "Gratuita para personas físicas, proyectos sin fines de lucro y empresas de hasta 3 empleados. "
            "Empresas de 4 o más empleados requieren Remotion Company License."
        ),
        "requiere_pago_empresa": True,
        "url": "https://www.remotion.dev/license",
    },
}


@dataclass(frozen=True)
class PerfilRender:
    modo: str               # "ligero" | "final"
    ancho: int
    alto: int
    fps: int
    escala: float
    concurrencia: int
    hilos_ffmpeg: int
    preset_x264: str
    crf_x264: int
    cq_nvenc: int
    node_max_mb: int
    creationflags: int


def dir_runtimes() -> str:
    """Carpeta compartida bajo demanda en LOCALAPPDATA (nunca duplica node_modules por proyecto)."""
    base = (os.environ.get("DEVEYES_RUNTIMES")
            or os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "DevEyesStudio", "runtimes"))
    return os.path.abspath(base)


def max_concurrencia(pedido: int | None = None, *, ligero: bool = False) -> int:
    """Tope duro de trabajadores en paralelo para cuidar CPU y los 4 GB de VRAM."""
    try:
        tope_env = max(1, min(4, int(os.environ.get("DEVEYES_MAX_CONCURRENCIA") or 2)))
    except ValueError:
        tope_env = 2
    if ligero:
        return 1
    if pedido is None:
        return tope_env
    return max(1, min(tope_env, int(pedido)))


def _par(n: float) -> int:
    return max(2, int(round(n / 2.0)) * 2)


def perfil_render(modo: str = "ligero", *, ancho: int = 1080, alto: int = 1920, fps: int = 30,
                  concurrencia: int | None = None) -> PerfilRender:
    """Calcula dimensiones, FPS y límites de CPU/RAM según `modo` ('ligero' = 540p rápido; 'final' = 1080p)."""
    es_ligero = str(modo or "ligero").strip().lower() in ("ligero", "preview", "vista_previa", "borrador", "draft")
    ancho_base = max(64, int(ancho or 1080))
    alto_base = max(64, int(alto or 1920))
    fps_base = max(12, min(60, int(fps or (24 if es_ligero else 30))))

    if es_ligero:
        lado_corto = min(ancho_base, alto_base)
        escala = min(1.0, 540.0 / lado_corto) if lado_corto > 540 else 1.0
        w, h = _par(ancho_base * escala), _par(alto_base * escala)
        fps_ef = min(fps_base, 30)
        return PerfilRender(
            modo="ligero",
            ancho=w,
            alto=h,
            fps=fps_ef,
            escala=round(escala, 4),
            concurrencia=max_concurrencia(concurrencia, ligero=True),
            hilos_ffmpeg=2,
            preset_x264="veryfast",
            crf_x264=23,
            cq_nvenc=25,
            node_max_mb=MAX_HEAP_NODE_MB,
            creationflags=flags_proceso(),
        )

    return PerfilRender(
        modo="final",
        ancho=_par(ancho_base),
        alto=_par(alto_base),
        fps=fps_base,
        escala=1.0,
        concurrencia=max_concurrencia(concurrencia, ligero=False),
        hilos_ffmpeg=4,
        preset_x264="medium",
        crf_x264=18,
        cq_nvenc=19,
        node_max_mb=MAX_HEAP_NODE_MB,
        creationflags=flags_proceso(),
    )


def entorno_node(env_base: dict | None = None, *, max_mb: int = MAX_HEAP_NODE_MB) -> dict:
    """Variables de entorno para Node/npm/npx con tope de memoria RAM y sin telemetría."""
    env = dict(os.environ if env_base is None else env_base)
    actual = env.get("NODE_OPTIONS", "").strip()
    flag = f"--max-old-space-size={int(max_mb)}"
    if "--max-old-space-size=" not in actual:
        env["NODE_OPTIONS"] = f"{actual} {flag}".strip()
    env.setdefault("REMOTION_DISABLE_UPDATE_CHECK", "true")
    env.setdefault("ADBLOCK", "1")
    env.setdefault("NO_UPDATE_NOTIFIER", "1")
    return env


def espacio_libre_mb(ruta: str | None = None) -> int:
    """MB libres en la unidad donde vive `ruta` (o `dir_runtimes()`)."""
    objetivo = os.path.abspath(ruta or dir_runtimes())
    unidad = os.path.splitdrive(objetivo)[0]
    probe = (unidad + os.sep) if unidad else (objetivo if os.path.exists(objetivo) else os.path.expanduser("~"))
    try:
        uso = shutil.disk_usage(probe)
        return int(uso.free // (1024 * 1024))
    except OSError:
        return 0


def verificar_espacio_instalacion(ruta: str | None = None, minimo_mb: int = MIN_DISCO_LIBRE_MB) -> None:
    """Impide llenar el disco C: antes de instalar un runtime npm bajo demanda."""
    libre = espacio_libre_mb(ruta)
    if libre and libre < minimo_mb:
        raise RuntimeError(
            f"Espacio insuficiente en disco ({libre} MB libres; se recomiendan al menos {minimo_mb} MB) para "
            "instalar el runtime bajo demanda sin hacer lenta la PC. Libera espacio o usa DEVEYES_RUNTIMES en otra unidad."
        )


def bajar_prioridad_actual() -> bool:
    """Pone un proceso hijo de Python en prioridad baja si `psutil` está disponible."""
    if os.name != "nt":
        return False
    try:
        import psutil
        psutil.Process(os.getpid()).nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
        return True
    except Exception:
        return False


def estado_hardware() -> dict:
    """Diagnóstico rápido de CPU, RAM, disco, Node, FFmpeg y navegador para Ajustes y MCP."""
    from videostudio.engine.ffmpeg import FFMPEG
    from videostudio.escenas.navegador import buscar_navegador, hay_playwright

    ram_gb = None
    try:
        import psutil
        ram_gb = round(psutil.virtual_memory().total / (1024 ** 3), 1)
    except Exception:
        pass

    node_bin = shutil.which("node")
    npm_bin = shutil.which("npm")
    npx_bin = shutil.which("npx")
    node_ver = None
    if node_bin:
        try:
            r = subprocess.run([node_bin, "--version"], capture_output=True, text=True, timeout=5,
                               creationflags=flags_proceso())
            if r.returncode == 0:
                node_ver = r.stdout.strip()
        except Exception:
            pass

    nav = buscar_navegador()
    rt = dir_runtimes()
    return {
        "cpus_logicos": os.cpu_count() or 2,
        "ram_gb": ram_gb,
        "disco_libre_mb": espacio_libre_mb(rt),
        "dir_runtimes": rt,
        "concurrencia_max": max_concurrencia(),
        "prioridad_baja_activa": os.name == "nt" and os.environ.get("DEVEYES_PRIORIDAD_BAJA", "1") != "0",
        "node_max_mb": MAX_HEAP_NODE_MB,
        "herramientas": {
            "ffmpeg": shutil.which(FFMPEG) or FFMPEG,
            "navegador": nav,
            "playwright": hay_playwright(),
            "node": node_bin,
            "node_version": node_ver,
            "npm": npm_bin,
            "npx": npx_bin,
        },
        "licencias": LICENCIAS,
    }
