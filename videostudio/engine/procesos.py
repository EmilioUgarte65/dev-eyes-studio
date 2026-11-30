# -*- coding: utf-8 -*-
"""Procesos hijos por tarea (ffmpeg, navegadores headless, libplacebo/Vulkan) para poder CANCELAR un render.

Cada tarea del servidor (hilo «tarea-<pid>», «rango-<pid>», «exportar-<pid>») tiene un registro: todo proceso que
lancen el motor, la animación o la exportación con `lanzar()` / `registrar()` queda anotado. `cancelar(pid)` marca
la tarea, mata el árbol de cada proceso anotado (taskkill /T /F) y, desde ese momento, cualquier intento de lanzar
otro proceso en esa tarea lanza `Cancelado` (los hilos de trabajo dejan de arrancar ffmpeg nuevos).

La tarea se hereda a los hilos de trabajo si se usa `Ejecutor` (ThreadPoolExecutor que propaga la tarea actual).

    from videostudio.engine import procesos
    with procesos.tarea("mi_proyecto"):          # o el nombre del hilo «tarea-mi_proyecto»
        ...  ff.run(...)                        # se registra solo
    procesos.cancelar("mi_proyecto")            # desde otro hilo
"""
from __future__ import annotations

import contextlib
import contextvars
import os
import re
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_BELOW_NORMAL = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
_RE_HILO = re.compile(r"^(?:tarea|rango|exportar|espera|cola)-(.+)$")


def flags_proceso(extra: int = 0) -> int:
    """Flags de Windows para subprocesos de render: sin ventana de consola y con prioridad BELOW_NORMAL por defecto
    (DEVEYES_PRIORIDAD_BAJA=0 la deja en prioridad normal) para que la PC nunca se trabe mientras renderiza."""
    base = _NO_WINDOW | extra
    if os.name == "nt" and os.environ.get("DEVEYES_PRIORIDAD_BAJA", "1") != "0":
        base |= _BELOW_NORMAL
    return base


class Cancelado(RuntimeError):
    """La tarea se canceló («Cancelado por el usuario»: el servidor lo reconoce como cancelación)."""

    def __init__(self, msg: str = "Cancelado por el usuario"):
        super().__init__(msg)


class _Tarea:
    def __init__(self, tid: str):
        self.id = tid
        self.cancelada = threading.Event()
        self.procs: set = set()
        self.lock = threading.Lock()


_actual: contextvars.ContextVar = contextvars.ContextVar("deveyes_tarea", default=None)
_tareas: dict[str, _Tarea] = {}
_lock = threading.Lock()


def _obtener(tid: str, crear: bool = True) -> _Tarea | None:
    with _lock:
        t = _tareas.get(tid)
        if t is None and crear:
            t = _tareas[tid] = _Tarea(tid)
        return t


def actual() -> _Tarea | None:
    """Tarea del hilo actual: la del contexto o, si no hay, la que dice el nombre del hilo («tarea-<pid>»)."""
    t = _actual.get()
    if t is not None:
        return t
    m = _RE_HILO.match(threading.current_thread().name or "")
    return _obtener(m.group(1)) if m else None


def iniciar(tid: str) -> _Tarea:
    """Empieza una tarea nueva (limpia una cancelación anterior con el mismo id) y la fija en este contexto."""
    with _lock:
        t = _tareas[tid] = _Tarea(tid)
    _actual.set(t)
    return t


@contextlib.contextmanager
def tarea(tid: str):
    t = _obtener(tid)
    tok = _actual.set(t)
    try:
        yield t
    finally:
        _actual.reset(tok)


def cancelada(tid: str | None = None) -> bool:
    t = _obtener(tid, crear=False) if tid else actual()
    return bool(t and t.cancelada.is_set())


def comprobar():
    """Lanza Cancelado si la tarea actual se canceló (llámalo entre pasos)."""
    t = actual()
    if t is not None and t.cancelada.is_set():
        raise Cancelado()


def matar_arbol(pid: int):
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=10,
                           creationflags=_NO_WINDOW)
        else:
            os.kill(pid, 9)
    except (OSError, subprocess.SubprocessError):
        pass


def registrar(proc) -> None:
    """Anota un Popen en la tarea actual. Si la tarea ya está cancelada, lo mata y lanza Cancelado."""
    t = actual()
    if t is None:
        return
    with t.lock:
        t.procs.add(proc)
    if t.cancelada.is_set():
        matar_arbol(proc.pid)
        raise Cancelado()


def quitar(proc) -> None:
    t = actual()
    if t is not None:
        with t.lock:
            t.procs.discard(proc)


def popen(cmd, **kw) -> subprocess.Popen:
    """subprocess.Popen registrado en la tarea actual (comprueba la cancelación antes de lanzar)."""
    comprobar()
    if os.name == "nt":
        kw["creationflags"] = flags_proceso(int(kw.get("creationflags") or 0))
    p = subprocess.Popen(cmd, **kw)
    registrar(p)
    return p


def correr(cmd, timeout: float | None = None, **kw) -> subprocess.CompletedProcess:
    """Como subprocess.run(capture_output=True, ...) pero registrado y cancelable."""
    kw.setdefault("stdout", subprocess.PIPE)
    kw.setdefault("stderr", subprocess.PIPE)
    kw.setdefault("creationflags", _NO_WINDOW)
    p = popen(cmd, **kw)
    try:
        out, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        matar_arbol(p.pid)
        p.communicate()
        raise
    finally:
        quitar(p)
    comprobar()
    return subprocess.CompletedProcess(p.args, p.returncode, out, err)


def cancelar(tid: str) -> int:
    """Marca la tarea `tid` como cancelada y mata el árbol de sus procesos vivos. Devuelve cuántos mató."""
    t = _obtener(tid)
    t.cancelada.set()
    with t.lock:
        vivos = [p for p in t.procs if p.poll() is None]
    for p in vivos:
        matar_arbol(p.pid)
    return len(vivos)


def terminar(tid: str):
    """Olvida la tarea (al terminar el hilo)."""
    with _lock:
        _tareas.pop(tid, None)


class Ejecutor(ThreadPoolExecutor):
    """ThreadPoolExecutor que hereda la tarea actual a sus hilos (cancelación y registro de procesos)."""

    def submit(self, fn, /, *args, **kwargs):
        t = actual()
        comprobar()

        def envuelto():
            tok = _actual.set(t)
            try:
                if t is not None and t.cancelada.is_set():
                    raise Cancelado()
                return fn(*args, **kwargs)
            finally:
                _actual.reset(tok)
        return super().submit(envuelto)
