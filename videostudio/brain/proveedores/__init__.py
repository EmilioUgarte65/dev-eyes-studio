# -*- coding: utf-8 -*-
"""PROVEEDORES DEL CEREBRO intercambiables: Claude Code CLI (el de siempre), Codex CLI (inicio de sesión de
ChatGPT) y la API de OpenAI con clave.

Todos tienen la MISMA interfaz (ver base.Proveedor):

    from videostudio.brain import proveedores as pv
    p = pv.elegir("plan", proyecto)                 # por tarea > por proyecto > global (Ajustes) > "claude"
    r = p.turno(prompt, session_id=..., nueva=True, cwd=<proyecto>/ia, sistema=..., herramientas=["Read"])
    r = p.ejecutar(prompt, schema=..., sistema=...)  # llamada suelta (como brain.ejecutar_claude)
    pv.detectar()                                   # [{id, nombre, instalado, sesion, version, detalle, ayuda}]
    pv.probar("codex")                              # prueba de conexión corta (gasta ~1 llamada mínima)

Elección (`elegir(tarea, proyecto)`), de más a menos específica:
  1. $DEVEYES_CEREBRO_<TAREA> (pruebas) o proyecto: <proyecto>/cerebro.json {"tareas": {"plan": "codex"}};
  2. proyecto: <proyecto>/cerebro.json {"proveedor": "openai"};
  3. global por tarea y global: %APPDATA%/DevEyesStudio/cerebro.json {"proveedor", "tareas", "modelos"}
     (o la clave "cerebro"/"cerebro_tareas" de config.json de Ajustes, o $DEVEYES_CEREBRO);
  4. "claude".
Tareas: chat (entrevista, ajustes y dudas en la conversación), plan (generar), corregir, ajuste (ajuste suelto sin
chat), animacion (animaciones por texto), plugins (crear efectos), describir (mosaicos dudosos), reglas.
"""
from __future__ import annotations

import json
import os
import re

from .base import Proveedor, ProveedorNoDisponible  # noqa: F401

PROVEEDORES = ("claude", "codex", "openai")
NOMBRES = {"claude": "Claude Code (licencia de Claude)", "codex": "ChatGPT (Codex CLI, tu cuenta de ChatGPT)",
           "openai": "OpenAI API (con clave)"}
TAREAS = ("chat", "plan", "corregir", "ajuste", "animacion", "plugins", "describir", "reglas")
ARCHIVO = "cerebro.json"
_inst: dict[str, Proveedor] = {}


# ----------------------------------------------------------------------------- configuración
def ruta_global() -> str:
    if os.environ.get("DEVEYES_CEREBRO_CONFIG"):
        return os.environ["DEVEYES_CEREBRO_CONFIG"]
    from videostudio.ajustes.config import dir_config
    return os.path.join(dir_config(), ARCHIVO)


def _leer(ruta: str) -> dict:
    try:
        with open(ruta, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def config_global() -> dict:
    d = _leer(ruta_global())
    try:   # si el agente de Ajustes agrega las claves a config.json, también valen
        from videostudio.ajustes.config import ruta as ruta_cfg
        cfg = _leer(ruta_cfg())
        if cfg.get("cerebro") and not d.get("proveedor"):
            d["proveedor"] = cfg["cerebro"]
        if isinstance(cfg.get("cerebro_tareas"), dict):
            d["tareas"] = {**cfg["cerebro_tareas"], **(d.get("tareas") or {})}
    except Exception:
        pass
    return {"proveedor": d.get("proveedor") or "claude", "tareas": dict(d.get("tareas") or {}),
            "modelos": dict(d.get("modelos") or {})}


def _validar(d: dict) -> dict:
    out = {}
    if "proveedor" in d:
        if d["proveedor"] not in PROVEEDORES and d["proveedor"] not in ("", None):
            raise ValueError(f"Proveedor desconocido: {d['proveedor']} (opciones: {', '.join(PROVEEDORES)})")
        out["proveedor"] = d["proveedor"] or None
    if "tareas" in d:
        t = {}
        for k, v in (d["tareas"] or {}).items():
            if k not in TAREAS:
                raise ValueError(f"Tarea desconocida: {k} (opciones: {', '.join(TAREAS)})")
            if v not in PROVEEDORES and v not in ("", None):
                raise ValueError(f"Proveedor desconocido para {k}: {v}")
            if v:
                t[k] = v
        out["tareas"] = t
    if "modelos" in d:
        out["modelos"] = {k: str(v) for k, v in (d["modelos"] or {}).items() if k in PROVEEDORES and v}
    return out


def guardar_global(cambios: dict) -> dict:
    d = _leer(ruta_global())
    d.update(_validar(cambios))
    os.makedirs(os.path.dirname(ruta_global()), exist_ok=True)
    with open(ruta_global() + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=1)
    os.replace(ruta_global() + ".tmp", ruta_global())
    return config_global()


def _carpeta(proyecto) -> str | None:
    if proyecto is None:
        return None
    return proyecto if isinstance(proyecto, str) else getattr(proyecto, "carpeta", None)


def config_proyecto(proyecto) -> dict:
    c = _carpeta(proyecto)
    return _leer(os.path.join(c, ARCHIVO)) if c else {}


def guardar_proyecto(proyecto, cambios: dict) -> dict:
    c = _carpeta(proyecto)
    d = config_proyecto(proyecto)
    d.update(_validar(cambios))
    with open(os.path.join(c, ARCHIVO), "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=1)
    return d


def proveedor_de(tarea: str = "chat", proyecto=None) -> str:
    """Id del proveedor para `tarea` (ver el orden en el docstring del módulo)."""
    env = os.environ.get(f"DEVEYES_CEREBRO_{tarea.upper()}")
    if env in PROVEEDORES:
        return env
    cp = config_proyecto(proyecto)
    for v in ((cp.get("tareas") or {}).get(tarea), cp.get("proveedor")):
        if v in PROVEEDORES:
            return v
    g = config_global()
    for v in (g["tareas"].get(tarea), os.environ.get("DEVEYES_CEREBRO"), g["proveedor"]):
        if v in PROVEEDORES:
            return v
    return "claude"


def obtener(pid: str) -> Proveedor:
    if pid not in PROVEEDORES:
        raise ValueError(f"Proveedor desconocido: {pid}")
    if pid not in _inst:
        if pid == "claude":
            from .claude import ProveedorClaude as C
        elif pid == "codex":
            from .codex import ProveedorCodex as C
        else:
            from .openai_api import ProveedorOpenAI as C
        _inst[pid] = C()
    return _inst[pid]


def elegir(tarea: str = "chat", proyecto=None) -> Proveedor:
    return obtener(proveedor_de(tarea, proyecto))


def modelo_para(pid: str, modelo: str | None) -> str | None:
    """Los nombres de Claude (sonnet, opus, haiku, claude-*) no valen en otro proveedor: ahí se usa el modelo de
    Ajustes de ese proveedor (cerebro.json "modelos") o su defecto."""
    if pid == "claude":
        return modelo
    if modelo and not re.match(r"^(sonnet|opus|haiku|fable|claude)", str(modelo), re.I):
        return modelo
    return config_global()["modelos"].get(pid) or os.environ.get(f"DEVEYES_MODELO_{pid.upper()}") or None


# ----------------------------------------------------------------------------- atajos
def ejecutar(prompt: str, *, tarea: str = "ajuste", proyecto=None, **kw) -> dict:
    """Llamada suelta con el proveedor de la tarea (misma firma y retorno que brain.ejecutar_claude)."""
    p = elegir(tarea, proyecto)
    kw["modelo"] = modelo_para(p.id, kw.get("modelo"))
    return p.ejecutar(prompt, **kw)


def detectar() -> list[dict]:
    """Estado de cada proveedor para Ajustes (instalado, sesión iniciada, versión, ayuda para instalarlo)."""
    out = []
    for pid in PROVEEDORES:
        try:
            e = obtener(pid).estado()
        except Exception as ex:  # noqa: BLE001
            e = {"instalado": False, "sesion": False, "detalle": str(ex)[:200]}
        out.append({"id": pid, "nombre": NOMBRES[pid], **e})
    return out


def probar(pid: str, modelo: str | None = None) -> dict:
    """Prueba de conexión: una llamada mínima que debe responder «OK». No lanza: {ok, texto, error, ...}."""
    try:
        return obtener(pid).probar(modelo_para(pid, modelo))
    except Exception as ex:  # noqa: BLE001
        return {"ok": False, "error": str(ex)[:400]}
