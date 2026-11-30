# -*- coding: utf-8 -*-
"""Instalaciones con salida en vivo. Solo se ejecutan comandos del catálogo (`acciones()`): el navegador
elige un id, nunca manda un comando. La interfaz consulta /api/ajustes/tareas/{id}?desde=N."""
from __future__ import annotations

import itertools
import os
import subprocess
import sys
import threading
import time

from . import sistema

WINGET_ACEPTAR = ["--accept-source-agreements", "--accept-package-agreements", "--disable-interactivity"]
DOC_SETUP = "https://code.claude.com/docs/en/setup"
DOC_AUTH = "https://code.claude.com/docs/en/authentication"


def _cli_o_nombre() -> str:
    from .claude_cli import ruta_activa
    return ruta_activa() or "claude"


def acciones() -> dict:
    """id -> {titulo, argv, mostrar, nota}. argv se arma aquí (servidor)."""
    from .dependencias import paquetes_faltantes
    py = sys.executable
    base = [p["requisito"] for p in paquetes_faltantes("base")]
    voz = [p["requisito"] for p in paquetes_faltantes("voz")]
    caras = [p["requisito"] for p in paquetes_faltantes("caras")]
    a = {
        "ffmpeg": {"titulo": "Instalar ffmpeg y ffprobe (winget)",
                   "argv": ["winget", "install", "--id", "Gyan.FFmpeg", "-e", *WINGET_ACEPTAR],
                   "mostrar": "winget install Gyan.FFmpeg"},
        "pip_base": {"titulo": "Instalar paquetes de Python que faltan",
                     "argv": [py, "-m", "pip", "install", *base] if base else None,
                     "mostrar": "python -m pip install " + " ".join(base)},
        "pip_caras": {"titulo": "Instalar MediaPipe para las caras (opcional)",
                      "argv": [py, "-m", "pip", "install", "--no-deps", *caras] if caras else None,
                      "mostrar": "python -m pip install --no-deps " + " ".join(caras),
                      "nota": "Con --no-deps para no instalar opencv-contrib-python encima de opencv-python."},
        "pip_voz": {"titulo": "Instalar paquetes de voz (opcional, descarga grande)",
                    "argv": [py, "-m", "pip", "install", *voz] if voz else None,
                    "mostrar": "python -m pip install " + " ".join(voz)},
        "torch_cuda": {"titulo": "Instalar PyTorch con CUDA (GPU NVIDIA, ~2.5 GB)",
                       "argv": [py, "-m", "pip", "install", "torch==2.13.0", "--index-url",
                                "https://download.pytorch.org/whl/cu130"],
                       "mostrar": "python -m pip install torch==2.13.0 --index-url https://download.pytorch.org/whl/cu130"},
        "git": {"titulo": "Instalar Git for Windows (recomendado por Claude Code)",
                "argv": ["winget", "install", "--id", "Git.Git", "-e", "--source", "winget", *WINGET_ACEPTAR],
                "mostrar": "winget install --id Git.Git -e --source winget"},
        "node": {"titulo": "Instalar Node.js LTS (solo para instalar Claude con npm)",
                 "argv": ["winget", "install", "--id", "OpenJS.NodeJS.LTS", "-e", *WINGET_ACEPTAR],
                 "mostrar": "winget install OpenJS.NodeJS.LTS"},
        # --- Claude Code: métodos de la documentación oficial (DOC_SETUP)
        "claude_nativo": {"titulo": "Instalar Claude Code (instalador nativo, recomendado)",
                          "argv": ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
                                   "irm https://claude.ai/install.ps1 | iex"],
                          "mostrar": "irm https://claude.ai/install.ps1 | iex   (PowerShell)",
                          "nota": "Se actualiza solo en segundo plano. No requiere administrador."},
        "claude_winget": {"titulo": "Instalar Claude Code con WinGet",
                          "argv": ["winget", "install", "--id", "Anthropic.ClaudeCode", "-e", *WINGET_ACEPTAR],
                          "mostrar": "winget install Anthropic.ClaudeCode",
                          "nota": "No se actualiza solo: usa winget upgrade Anthropic.ClaudeCode."},
        "claude_npm": {"titulo": "Instalar Claude Code con npm",
                       "argv": ["cmd.exe", "/c", "npm", "install", "-g", "@anthropic-ai/claude-code"],
                       "mostrar": "npm install -g @anthropic-ai/claude-code",
                       "nota": "Requiere Node.js 22 o posterior."},
        "claude_update": {"titulo": "Actualizar Claude Code", "argv": [_cli_o_nombre(), "update"],
                          "mostrar": "claude update"},
        "claude_doctor": {"titulo": "Diagnóstico de Claude Code", "argv": [_cli_o_nombre(), "doctor"],
                          "mostrar": "claude doctor", "nota": "Solo lee; no cambia nada."},
    }
    return a


class Trabajo:
    _ids = itertools.count(1)

    def __init__(self, accion: str, titulo: str, argv: list[str], mostrar: str):
        self.id = str(next(self._ids))
        self.accion, self.titulo, self.argv, self.mostrar = accion, titulo, argv, mostrar
        self.lineas: list[str] = [f"> {mostrar}"]
        self.estado = "corriendo"  # corriendo | ok | error | cancelado
        self.codigo: int | None = None
        self.inicio, self.fin = time.time(), None
        self.proc: subprocess.Popen | None = None
        self._cancelar = False

    def _agregar(self, texto: str):
        for parte in texto.replace("\r\n", "\n").split("\n"):
            parte = parte.rstrip()
            # winget/pip dibujan barras con \r: solo queda el último estado de la línea
            if "\r" in parte:
                parte = [x for x in parte.split("\r") if x.strip()][-1:] or [""]
                parte = parte[0].rstrip()
            if parte.strip():
                self.lineas.append(parte)
        del self.lineas[:-3000]

    def correr(self, popen=subprocess.Popen):
        try:
            self.proc = popen(self.argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                              creationflags=sistema.NO_WINDOW, cwd=os.path.expanduser("~"),
                              env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        except OSError as e:
            self.lineas.append(f"No se pudo ejecutar: {e}")
            self.estado, self.codigo, self.fin = "error", -1, time.time()
            return
        pendiente = b""
        while True:
            trozo = self.proc.stdout.read1(4096) if hasattr(self.proc.stdout, "read1") else self.proc.stdout.readline()
            if not trozo:
                break
            pendiente += trozo
            if b"\n" in pendiente:
                completo, pendiente = pendiente.rsplit(b"\n", 1)
                self._agregar(_decodificar(completo))
        if pendiente:
            self._agregar(_decodificar(pendiente))
        self.codigo = self.proc.wait()
        self.fin = time.time()
        self.estado = "cancelado" if self._cancelar else ("ok" if self.codigo == 0 else "error")
        nuevas = sistema.refrescar_path()
        self.lineas.append(f"— Terminó con código {self.codigo} en {self.fin - self.inicio:.0f} s"
                           + (f"; PATH actualizado con {len(nuevas)} carpeta(s)" if nuevas else ""))

    def cancelar(self):
        self._cancelar = True
        if self.proc and self.proc.poll() is None:
            sistema.correr(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"], timeout=15)

    def vista(self, desde: int = 0) -> dict:
        return {"id": self.id, "accion": self.accion, "titulo": self.titulo, "comando": self.mostrar,
                "estado": self.estado, "codigo": self.codigo, "total": len(self.lineas),
                "lineas": self.lineas[desde:], "segundos": round((self.fin or time.time()) - self.inicio, 1)}


def _decodificar(b: bytes) -> str:
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        return b.decode("cp850", errors="replace")


_trabajos: dict[str, Trabajo] = {}


def iniciar(accion: str) -> Trabajo:
    cat = acciones()
    if accion not in cat:
        raise KeyError(f"Acción desconocida: {accion}")
    a = cat[accion]
    if not a.get("argv"):
        raise ValueError("No hay nada que instalar para esa acción.")
    if any(t.estado == "corriendo" for t in _trabajos.values()):
        raise RuntimeError("Ya hay una instalación en curso; espera a que termine.")
    t = Trabajo(accion, a["titulo"], a["argv"], a["mostrar"])
    _trabajos[t.id] = t
    threading.Thread(target=t.correr, name=f"instalar-{accion}", daemon=True).start()
    return t


def obtener(tid: str) -> Trabajo:
    return _trabajos[tid]
