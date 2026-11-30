# -*- coding: utf-8 -*-
"""Errores amigables de las tareas: mensaje en español (qué pasó y qué hacer) + traza completa en un log.

    reg = registrar_error(exc, proyecto=..., tarea="generar", paso="validar")   # -> {"id", ...}
    texto = mensaje_amigable(exc)

Log: %LOCALAPPDATA%\\DevEyesStudio\\logs\\errores.jsonl (o $DEVEYES_LOG_DIR), una línea JSON por error.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import platform
import traceback
import uuid

PASOS_LEGIBLES = {"analisis": "el análisis de tus archivos", "plan": "el armado del plan", "validar": "la validación",
                  "ajuste": "el ajuste", "preview": "la vista previa", "final": "el render final",
                  "render": "el render", "gusto": "los toques finales", "preparar": "la preparación del plan"}


class TareaRecuperable(Exception):
    """Falló un paso POSTERIOR a la respuesta de la IA: el plan de la IA quedó guardado y se puede retomar sin
    volver a llamarla (ver pipeline/recuperar.py)."""

    def __init__(self, causa: BaseException, paso: str = "", tarea: str = ""):
        self.causa, self.paso, self.tarea = causa, paso, tarea
        donde = PASOS_LEGIBLES.get(paso, paso or "un paso de la app")
        super().__init__(f"La IA ya terminó su parte y su trabajo quedó guardado, pero falló {donde}: "
                         f"{mensaje_amigable(causa)} Usa «Reintentar sin volver a llamar a la IA» (no gasta tokens).")


def ruta_log_errores() -> str:
    base = os.environ.get("DEVEYES_LOG_DIR") or os.path.join(
        os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "DevEyesStudio", "logs")
    os.makedirs(base, exist_ok=True)
    return os.path.join(base, "errores.jsonl")


def _raiz(exc: BaseException) -> BaseException:
    return exc.causa if isinstance(exc, TareaRecuperable) else exc


def mensaje_amigable(exc: BaseException) -> str:
    """Qué pasó y qué hacer, en español, sin nombres internos («'tipo'», «NoneType»...)."""
    if isinstance(exc, TareaRecuperable):
        return str(exc)
    n = type(exc).__name__
    msg = str(exc).strip()
    if n == "TareaCancelada" or "Cancelado por el usuario" in msg:
        return "Cancelaste la tarea."
    if n.startswith("Claude") or n in ("ErrorClaude", "SesionOcupada"):
        return msg or "Hubo un problema al hablar con la IA. Inténtalo de nuevo en un momento."
    if n == "PlanError":
        errs = getattr(exc, "errores", None) or [msg]
        return "El plan tiene datos que el motor no acepta:\n- " + "\n- ".join(map(str, errs[:8]))
    if isinstance(exc, KeyError):
        dato = str(exc.args[0]) if exc.args else msg
        return (f"Al plan le faltaba un dato que la app esperaba (campo «{dato}»). Es un error de la app, no tuyo: "
                "copia los detalles para soporte.")
    if isinstance(exc, (TypeError, AttributeError, IndexError, ZeroDivisionError, UnboundLocalError)):
        return ("La app no supo procesar una parte del plan (error interno). No es tu culpa: copia los detalles para "
                "soporte.")
    if isinstance(exc, PermissionError):
        return (f"Windows no dejó usar un archivo ({getattr(exc, 'filename', '') or msg}). Ciérralo si está abierto en "
                "otro programa (reproductor, Premiere) e inténtalo de nuevo.")
    if isinstance(exc, FileNotFoundError):
        f = getattr(exc, "filename", None)
        if f:
            return f"No encontré el archivo «{f}». Revisa que siga en su lugar (o vuelve a agregarlo) e inténtalo de nuevo."
        return msg or "Falta un archivo. Revisa tus medios e inténtalo de nuevo."
    if isinstance(exc, MemoryError):
        return "La PC se quedó sin memoria. Cierra otros programas o baja la calidad de la vista previa en Ajustes."
    if n in ("CalledProcessError", "TimeoutExpired") or (isinstance(exc, RuntimeError) and "ffmpeg" in msg.lower()):
        return ("Falló ffmpeg al procesar el video. Revisa que tus archivos se reproduzcan bien y que haya espacio en "
                "disco; si sigue, copia los detalles para soporte.")
    if isinstance(exc, OSError):
        return f"Hubo un problema con el disco o un archivo: {msg}. Revisa el espacio libre e inténtalo de nuevo."
    if isinstance(exc, (ValueError, RuntimeError)) and len(msg) > 12 and " " in msg:
        return msg      # los ValueError de la app ya vienen en español y con contexto
    return (f"Algo falló dentro de la app ({n}). No es tu culpa: inténtalo de nuevo y, si se repite, copia los detalles "
            "para soporte.")


def registrar_error(exc: BaseException, *, proyecto: str | None = None, tarea: str | None = None,
                    paso: str | None = None, extra: dict | None = None) -> dict:
    """Guarda la traza completa en errores.jsonl. Devuelve el registro (con "id" corto para soporte)."""
    raiz = _raiz(exc)
    reg = {"id": uuid.uuid4().hex[:10], "fecha": _dt.datetime.now().isoformat(timespec="seconds"),
           "proyecto": proyecto, "tarea": tarea, "paso": paso or getattr(exc, "paso", None),
           "tipo": type(raiz).__name__, "mensaje": str(raiz)[:2000], "amigable": mensaje_amigable(exc),
           "recuperable": isinstance(exc, TareaRecuperable),
           "traza": "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))[-20000:],
           "python": platform.python_version(), "windows": platform.platform()}
    if extra:
        reg.update(extra)
    try:
        with open(ruta_log_errores(), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(reg, ensure_ascii=False) + "\n")
    except OSError:
        pass
    return reg


def detalle_soporte(estado: dict) -> str:
    """Texto para «Copiar detalles para soporte» a partir de estado.json de la tarea."""
    L = ["Dev-eyes Studio — detalles del error",
         f"Código: {estado.get('error_id') or '-'}",
         f"Tarea: {estado.get('tarea')} · inicio {estado.get('inicio')} · fin {estado.get('fin')}",
         f"Recuperable: {'sí' if estado.get('recuperable') else 'no'}",
         f"Mensaje: {estado.get('error')}",
         f"Técnico: {estado.get('error_tecnico') or '-'}",
         "Pasos: " + ", ".join(f"{p.get('id')}={p.get('estado')}" for p in estado.get("pasos") or []),
         f"Log completo: {ruta_log_errores()}", "", "Traza:", str(estado.get("traza") or "-"), "",
         "Últimas líneas del registro:"] + [str(x) for x in (estado.get("log") or [])[-25:]]
    return "\n".join(L)
