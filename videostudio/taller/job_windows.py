# -*- coding: utf-8 -*-
"""Job Object de Windows para el sandbox de Python del Taller: tope de memoria, 1 solo proceso, tope de CPU, sin
portapapeles ni escritorio, y se mata todo al cerrar el job (o si el padre muere).

    job = Job(memoria_mb=1536, cpu_s=330)
    job.asignar(popen)          # justo después de lanzar el hijo (antes de mandarle código)
    job.cerrar()                # mata al hijo si sigue vivo

En otros sistemas (o si la API falla) `Job.activo` es False y el sandbox sigue con los demás candados (proceso
aparte con `python -I`, audit hook, tiempos máximos)."""
from __future__ import annotations

import os

JOB_OBJECT_LIMIT_PROCESS_TIME = 0x00000002
JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 0x00000008
JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x00000100
JOB_OBJECT_LIMIT_JOB_MEMORY = 0x00000200
JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION = 0x00000400
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
UILIMIT_TODO = 0x000000FF       # handles, portapapeles, parámetros del sistema, átomos, pantalla, escritorio, salir


class Job:
    def __init__(self, memoria_mb: int = 1536, cpu_s: float = 330.0):
        self.activo = False
        self.error = None
        self._h = None
        if os.name != "nt":
            self.error = "solo Windows"
            return
        try:
            self._crear(memoria_mb, cpu_s)
            self.activo = True
        except Exception as e:  # noqa: BLE001  (sin Job el sandbox sigue con los otros candados; se registra)
            self.error = f"{type(e).__name__}: {e}"

    def _crear(self, memoria_mb: int, cpu_s: float) -> None:
        import ctypes
        from ctypes import wintypes

        class IO_COUNTERS(ctypes.Structure):
            _fields_ = [(n, ctypes.c_ulonglong) for n in ("ReadOperationCount", "WriteOperationCount",
                                                           "OtherOperationCount", "ReadTransferCount",
                                                           "WriteTransferCount", "OtherTransferCount")]

        class BASICA(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                        ("SchedulingClass", wintypes.DWORD)]

        class EXTENDIDA(ctypes.Structure):
            _fields_ = [("BasicLimitInformation", BASICA), ("IoInfo", IO_COUNTERS),
                        ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                        ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

        class UI(ctypes.Structure):
            _fields_ = [("UIRestrictionsClass", wintypes.DWORD)]

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        k32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        h = k32.CreateJobObjectW(None, None)
        if not h:
            raise OSError(ctypes.get_last_error(), "CreateJobObjectW")
        info = EXTENDIDA()
        b = info.BasicLimitInformation
        b.LimitFlags = (JOB_OBJECT_LIMIT_PROCESS_MEMORY | JOB_OBJECT_LIMIT_JOB_MEMORY | JOB_OBJECT_LIMIT_ACTIVE_PROCESS
                        | JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION
                        | JOB_OBJECT_LIMIT_PROCESS_TIME)
        b.ActiveProcessLimit = 1
        b.PerProcessUserTimeLimit = int(cpu_s * 10_000_000)          # unidades de 100 ns (CPU en modo usuario)
        info.ProcessMemoryLimit = int(memoria_mb) * 1024 * 1024
        info.JobMemoryLimit = int(memoria_mb) * 1024 * 1024
        if not k32.SetInformationJobObject(h, 9, ctypes.byref(info), ctypes.sizeof(info)):
            err = ctypes.get_last_error()
            k32.CloseHandle(h)
            raise OSError(err, "SetInformationJobObject")
        ui = UI(UILIMIT_TODO)
        k32.SetInformationJobObject(h, 4, ctypes.byref(ui), ctypes.sizeof(ui))      # opcional: si falla, sigue
        self._k32, self._h = k32, h

    def asignar(self, proc) -> bool:
        """Mete el proceso (subprocess.Popen) al job. False si no se pudo (el llamador decide)."""
        if not self.activo:
            return False
        import ctypes
        ok = bool(self._k32.AssignProcessToJobObject(self._h, int(proc._handle)))
        if not ok:
            self.error = f"AssignProcessToJobObject: {ctypes.get_last_error()}"
        return ok

    def matar(self) -> None:
        if self._h:
            self._k32.TerminateJobObject(self._h, 1)

    def cerrar(self) -> None:
        if self._h:
            try:
                self._k32.TerminateJobObject(self._h, 1)
            finally:
                self._k32.CloseHandle(self._h)
                self._h = None
