# -*- coding: utf-8 -*-
"""Ícono de Dev-eyes Studio: abre la app sin ventana negra (o la cierra con --cerrar). El registro queda en
%LOCALAPPDATA%\\DevEyesStudio\\logs\\lanzador.log."""
import os
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(RAIZ)
sys.path.insert(0, RAIZ)
d = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "DevEyesStudio", "logs")
os.makedirs(d, exist_ok=True)
# pythonw no trae salida: se manda al registro para que nada truene al imprimir
sys.stdout = sys.stderr = open(os.path.join(d, "lanzador.log"), "a", encoding="utf-8", errors="replace", buffering=1)


def aviso(texto: str) -> None:
    import ctypes
    ctypes.windll.user32.MessageBoxW(0, texto, "Dev-eyes Studio", 0x40)


def cerrar() -> None:
    import psutil
    n = 0
    yo = {os.getpid()} | {x.pid for x in psutil.Process().parents()}     # el Python del venv son dos procesos
    for p in psutil.process_iter(["pid", "cmdline", "exe"]):
        c = p.info["cmdline"] or []
        if p.info["pid"] not in yo and (p.info["exe"] or "").lower().startswith(os.path.join(RAIZ, "motor").lower()) \
                and not any("mcp_server" in x for x in c) and any("lanzador" in x or "ajustes.lanzar" in x for x in c):
            for h in p.children(recursive=True):
                h.kill()
            p.kill()
            n += 1
    if "--silencio" not in sys.argv:
        aviso("Dev-eyes Studio se cerró." if n else "Dev-eyes Studio no estaba abierto.")


try:
    if "--cerrar" in sys.argv:
        cerrar()
    else:
        from videostudio.ajustes import lanzar
        r = lanzar.main([a for a in sys.argv[1:] if a.startswith("--")])
        if r:
            aviso("No se pudo abrir Dev-eyes Studio.\nUsa «Reparar Dev-eyes Studio» en el menú Inicio.")
except Exception:
    import traceback
    traceback.print_exc()
    if "--silencio" not in sys.argv:      # al desinstalar no se abre nada: detendria la desinstalacion
        aviso("No se pudo abrir Dev-eyes Studio.\nUsa «Reparar Dev-eyes Studio» en el menú Inicio.")
