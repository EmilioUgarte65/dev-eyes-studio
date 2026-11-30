# -*- coding: utf-8 -*-
"""Plugins de efectos y transiciones de Dev-eyes Studio (formato `defx/1`, ver docs/plugins.md).

Un plugin es una carpeta con manifest.json + código en uno de tres motores (plantilla de filtros ffmpeg, shader
GLSL compatible con gl-transitions, o JS del runtime de animación). Se crean a mano, se importan (.defx,
gl-transitions) o con IA (videostudio.plugins.ia), y quedan guardados como CÓDIGO: se usan sin IA para siempre.

API principal:
    listar(tipo=None) / cargar("id@x.y.z") / guardar(manifest, codigo) / borrar / exportar / importar
    buscar_efecto(nombre)            punto de extensión del registro de efectos (efectos/nucleo.py::buscar)
    registro_extra()                 {ref: Efecto} de todos los plugins de efecto instalados
    fijar_transiciones / filtro_transicion   puntos de extensión de engine/video.py::unir_grupos
    fijar_versiones(plan)            'id' -> 'id@versión' en un plan crudo (al aceptar/guardar)
    catalogo_llm()                   líneas para el prompt del cerebro

Los elementos del Taller de creación (formato `defx/2`: fondo, filtro_py, grafico, sonido, pieza) viven en las
mismas bibliotecas; los maneja `videostudio.taller` (aquí no se registran como efectos ni salen en catalogo_llm).
"""
from .manifest import FORMATO, FORMATO_2, PluginError  # noqa: F401
from .biblioteca import (Plugin, borrar, cargar, es_ref_plugin, exportar, guardar, importar, listar,  # noqa: F401
                         raices, siguiente_version, versiones)
from .integracion import (TIPOS_EFECTO, buscar_efecto, filtro_transicion, fijar_transiciones,  # noqa: F401
                          fijar_versiones, refs_en_plan)


def registro_extra() -> dict:
    """{ref: Efecto} de la versión más nueva de cada plugin de efecto/texto/generador instalado."""
    out = {}
    for r in listar():
        if r["tipo"] in TIPOS_EFECTO:
            ef = buscar_efecto(r["ref"])
            if ef is not None:
                out[r["ref"]] = ef
    return out


def catalogo_llm(max_items: int = 60) -> str:
    """Texto compacto con los plugins instalados para el prompt del plan/ajuste (lo inyecta el cerebro).
    Solo efectos y transiciones; los elementos del Taller salen en `videostudio.taller.catalogo_llm()`."""
    efs, trs = [], []
    for r in [x for x in listar() if x["tipo"] in TIPOS_EFECTO + ("transicion",)][: max_items * 2]:
        ps = ",".join(p["id"] for p in r.get("parametros", [])[:3])
        item = f"{r['ref']}" + (f"({ps})" if ps else "") + f": {r.get('descripcion', '')[:70]}"
        (trs if r["tipo"] == "transicion" else efs).append(item)
    L = []
    if efs:
        L.append("Efectos de plugin (\"efecto\": \"id@versión\", mismos desde/hasta; parámetros animables con "
                 "{\"kf\": [[s, v], ...]} o {\"al_beat\": true, \"base\", \"pico\"}): " + "; ".join(efs[:max_items]))
    if trs:
        L.append("Transiciones de plugin (\"transicion\": {\"tipo\": \"id@versión\", \"dur\": 0.4-0.8}; parámetros "
                 "con ?k=v): " + "; ".join(trs[:max_items]))
    return "\n".join(L) + ("\n" if L else "")


def args_vulkan(filtro: str) -> list:
    """Argumentos globales de ffmpeg para que TODOS los libplacebo de un filtro compartan un solo dispositivo
    Vulkan (sin esto, más de ~5 instancias en un grafo fallan con VK_ERROR_INITIALIZATION_FAILED).
    El dispositivo es la GPU DEDICADA si hay una (ffmpeg elige la 0, que en esta laptop es la Intel UHD y no la
    RTX 3050): `DEVEYES_VULKAN_DISPOSITIVO` = índice o parte del nombre ("NVIDIA", "1") la fuerza; "0"/"defecto" deja
    la de ffmpeg."""
    if "libplacebo" not in (filtro or ""):
        return []
    d = dispositivo_vulkan()
    return ["-init_hw_device", f"vulkan=devk:{d}" if d else "vulkan=devk", "-filter_hw_device", "devk"]


_VK: dict = {}


def dispositivo_vulkan() -> str:
    """'' (el de ffmpeg) o el índice de la GPU dedicada (se detecta una vez por proceso)."""
    import os
    import re
    forzado = (os.environ.get("DEVEYES_VULKAN_DISPOSITIVO") or "").strip()
    if forzado:
        return "" if forzado.lower() in ("defecto", "default") else re.sub(r"[^A-Za-z0-9 _-]", "", forzado)[:40]
    if "d" in _VK:
        return _VK["d"]
    _VK["d"] = ""
    try:
        import subprocess
        from videostudio.engine.ffmpeg import FFMPEG
        r = subprocess.run([FFMPEG, "-hide_banner", "-v", "verbose", "-init_hw_device", "vulkan=devkp", "-f", "lavfi",
                            "-i", "nullsrc=s=16x16:d=0.04", "-f", "null", "-"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=30,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        for linea in r.stderr.splitlines():
            m = re.search(r"^\[Vulkan[^\]]*\]\s+(\d+):\s.*\(discrete\)", linea)
            if m:
                _VK["d"] = m.group(1)
                break
    except Exception:  # noqa: BLE001  (sin detección: el dispositivo por defecto de ffmpeg, como antes)
        _VK["d"] = ""
    return _VK["d"]
