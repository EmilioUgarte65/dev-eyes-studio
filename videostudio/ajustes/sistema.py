# -*- coding: utf-8 -*-
"""Utilidades de sistema: ejecutar comandos cortos, refrescar el PATH tras instalar y guardar secretos con
DPAPI (cifrado ligado al usuario de Windows; nada en texto plano dentro del proyecto)."""
from __future__ import annotations

import base64
import os
import subprocess

from . import config

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def correr(cmd: list[str], timeout: float = 20.0) -> tuple[int, str]:
    """Ejecuta y devuelve (código, salida combinada). Nunca lanza: -1 si no existe o se pasa del tiempo."""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, creationflags=NO_WINDOW)
        return p.returncode, ((p.stdout or "") + (p.stderr or "")).strip()
    except (OSError, subprocess.TimeoutExpired, ValueError) as e:
        return -1, str(e)


def refrescar_path() -> list[str]:
    """Agrega al PATH del proceso las carpetas nuevas del PATH de usuario y de sistema (registro), para
    detectar lo recién instalado sin reiniciar la app. Devuelve las carpetas agregadas."""
    try:
        import winreg
    except ImportError:  # pragma: no cover
        return []
    nuevas = []
    actuales = {p.lower().rstrip("\\") for p in os.environ.get("PATH", "").split(os.pathsep) if p}
    claves = [(winreg.HKEY_CURRENT_USER, r"Environment"),
              (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")]
    for raiz, sub in claves:
        try:
            with winreg.OpenKey(raiz, sub) as k:
                val, _ = winreg.QueryValueEx(k, "Path")
        except OSError:
            continue
        for p in os.path.expandvars(val).split(os.pathsep):
            p = p.strip()
            if p and p.lower().rstrip("\\") not in actuales and os.path.isdir(p):
                nuevas.append(p)
                actuales.add(p.lower().rstrip("\\"))
    if nuevas:
        os.environ["PATH"] = os.environ.get("PATH", "") + os.pathsep + os.pathsep.join(nuevas)
    return nuevas


# ----------------------------------------------------------------------------- DPAPI
def _dpapi(datos: bytes, cifrar: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    buf = ctypes.create_string_buffer(datos, len(datos))
    entrada = BLOB(len(datos), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    salida = BLOB()
    crypt = ctypes.windll.crypt32
    f = crypt.CryptProtectData if cifrar else crypt.CryptUnprotectData
    ok = f(ctypes.byref(entrada), None, None, None, None, 0x01, ctypes.byref(salida))  # UI_FORBIDDEN
    if not ok:
        raise OSError("DPAPI no pudo procesar el secreto")
    try:
        return ctypes.string_at(salida.pbData, salida.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(salida.pbData)


def _ruta_token() -> str:
    return os.path.join(os.path.dirname(config.ruta()), "claude_token.dpapi")


def guardar_token(token: str) -> str:
    token = (token or "").strip()
    if len(token) < 20 or any(c.isspace() for c in token):
        raise ValueError("El token no parece válido: pega exactamente lo que imprimió `claude setup-token`.")
    os.makedirs(os.path.dirname(_ruta_token()), exist_ok=True)
    with open(_ruta_token(), "wb") as fh:
        fh.write(base64.b64encode(_dpapi(token.encode("utf-8"), True)))
    os.environ["CLAUDE_CODE_OAUTH_TOKEN"] = token
    return _ruta_token()


def leer_token() -> str | None:
    try:
        with open(_ruta_token(), "rb") as fh:
            return _dpapi(base64.b64decode(fh.read()), False).decode("utf-8")
    except (OSError, ValueError):
        return None


def borrar_token() -> bool:
    os.environ.pop("CLAUDE_CODE_OAUTH_TOKEN", None)
    try:
        os.remove(_ruta_token())
        return True
    except OSError:
        return False


def cargar_token_en_entorno() -> bool:
    """Si hay un token guardado y el usuario no definió uno propio, lo pasa a los subprocesos de claude."""
    if os.environ.get("CLAUDE_CODE_OAUTH_TOKEN"):
        return True
    t = leer_token()
    if t:
        os.environ["CLAUDE_CODE_OAUTH_TOKEN"] = t
    return bool(t)
