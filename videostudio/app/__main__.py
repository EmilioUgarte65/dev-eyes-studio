# -*- coding: utf-8 -*-
"""Arranca la interfaz web local: python -m videostudio.app [--puerto 8765] [--sin-navegador]"""
from __future__ import annotations

import argparse
import sys
import threading
import webbrowser


def main(argv=None) -> int:
    for f in (sys.stdout, sys.stderr):
        try:
            f.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(prog="python -m videostudio.app")
    ap.add_argument("--puerto", type=int, default=8765)
    ap.add_argument("--sin-navegador", action="store_true")
    a = ap.parse_args(argv)
    try:
        import uvicorn
    except ImportError:
        print("Falta instalar la interfaz: python -m pip install -r requirements-app.txt", file=sys.stderr)
        return 1
    url = f"http://127.0.0.1:{a.puerto}"
    print(f"Dev-eyes Studio en {url}  (Ctrl+C para cerrar)")
    if not a.sin_navegador:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    from videostudio.ajustes.lanzar import _iniciar_perfiles
    _iniciar_perfiles()
    uvicorn.run("videostudio.app.server:app", host="127.0.0.1", port=a.puerto, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
