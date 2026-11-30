# -*- coding: utf-8 -*-
"""Arranque para iniciar.bat: python -m videostudio.ajustes.lanzar [--puerto N] [--sin-navegador]

- Si faltan los paquetes de la interfaz, los instala (requirements-app.txt) con permiso del usuario.
- Usa el puerto de Ajustes; si ya hay una Dev-eyes Studio ahí, solo abre el navegador; si otro programa lo
  ocupa, prueba los siguientes.
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import threading
import urllib.request
import webbrowser

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _libre(puerto: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", puerto)) != 0


def _es_nuestra(puerto: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{puerto}/api/ajustes", timeout=2) as r:
            return "config" in json.loads(r.read().decode("utf-8"))
    except Exception:
        return False


def _iniciar_perfiles() -> None:
    """Perfiles (docs/perfiles.md): la primera vez respalda y crea «Principal»; luego activa el último perfil."""
    try:
        from videostudio import perfiles
        r = perfiles.iniciar()
        if r.get("migracion"):
            print(f"Perfiles listos: tu trabajo quedó en el perfil «Principal» (respaldo: {r['migracion']['respaldo']}).")
    except Exception as e:  # nunca impide abrir la app
        print(f"[perfiles] no se pudieron preparar: {e}")


def main(argv=None) -> int:
    for f in (sys.stdout, sys.stderr):
        try:
            f.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(prog="iniciar.bat")
    ap.add_argument("--puerto", type=int)
    ap.add_argument("--sin-navegador", action="store_true")
    a = ap.parse_args(argv)
    if sys.version_info < (3, 11):
        print(f"[ERROR] Dev-eyes Studio necesita Python 3.11 o posterior (tienes {sys.version.split()[0]}).")
        return 2
    try:
        import fastapi  # noqa: F401
        import multipart  # noqa: F401
        import uvicorn  # noqa: F401
    except ImportError:
        print("Faltan los paquetes de la interfaz. Instalándolos (requirements.txt, -analisis y -app)…")
        reqs = [x for f in ("requirements.txt", "requirements-analisis.txt", "requirements-app.txt")
                for x in ("-r", os.path.join(RAIZ, f))]
        if subprocess.call([sys.executable, "-m", "pip", "install", *reqs]) != 0:
            print("[ERROR] No se pudieron instalar. Revisa tu conexión a internet y vuelve a intentar.")
            return 3
    from videostudio.ajustes import config
    puerto = a.puerto or int(config.valor("puerto") or 8765)
    if not _libre(puerto) and _es_nuestra(puerto):
        url = f"http://127.0.0.1:{puerto}"
        print(f"Dev-eyes Studio ya está abierta en {url}; abro el navegador.")
        if not a.sin_navegador:
            webbrowser.open(url)
        return 0
    for p in range(puerto, puerto + 20):
        if _libre(p):
            if p != puerto:
                print(f"El puerto {puerto} está ocupado por otro programa; uso el {p}.")
            puerto = p
            break
    else:
        print(f"[ERROR] No hay puertos libres entre {puerto} y {puerto + 19}.")
        return 4
    import uvicorn
    url = f"http://127.0.0.1:{puerto}"
    print(f"Dev-eyes Studio en {url}   (deja esta ventana abierta; Ctrl+C para cerrar)")
    if not a.sin_navegador:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    _iniciar_perfiles()
    uvicorn.run("videostudio.app.server:app", host="127.0.0.1", port=puerto, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
