# -*- coding: utf-8 -*-
"""Asistente de Claude Code CLI: detectar, versión, sesión, iniciar sesión y probar la conexión.

Comandos según la documentación oficial (consultada el 29-sep-2026):
  https://code.claude.com/docs/en/setup           instalación, `claude --version`, `claude doctor`
  https://code.claude.com/docs/en/authentication  `claude` + login en el navegador, `claude setup-token`
"""
from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
import time

from . import config, sistema


def _vscode() -> list[str]:
    home = os.path.expanduser("~")
    from videostudio.brain.cli_claude import _version_de
    return sorted(glob.glob(os.path.join(home, ".vscode*", "extensions", "anthropic.claude-code-*", "resources",
                                         "native-binary", "claude*.exe")), key=_version_de, reverse=True)


def candidatos() -> list[dict]:
    """Todas las instalaciones encontradas, en el orden en que la app las usaría."""
    home = os.path.expanduser("~")
    vistos, out = set(), []

    def add(ruta, fuente):
        if ruta and os.path.isfile(ruta) and ruta.lower() not in vistos:
            vistos.add(ruta.lower())
            out.append({"ruta": ruta, "fuente": fuente})

    add(config.valor("claude_cli"), "Ajustes (ruta elegida)")
    add(os.environ.get("DEVEYES_CLAUDE_CLI"), "variable DEVEYES_CLAUDE_CLI")
    for n in ("claude", "claude.exe", "claude.cmd"):
        add(shutil.which(n), "PATH")
    add(os.path.join(home, ".local", "bin", "claude.exe"), "instalador nativo (%USERPROFILE%\\.local\\bin)")
    add(os.path.join(home, ".claude", "local", "claude.exe"), "instalación local antigua")
    add(os.path.join(os.environ.get("APPDATA", ""), "npm", "claude.cmd"), "npm global (%APPDATA%\\npm)")
    add(os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Links", "claude.exe"), "WinGet")
    for r in _vscode():
        add(r, "extensión de VS Code")
    return out


def ruta_activa() -> str | None:
    try:
        from videostudio.brain.cli_claude import localizar_claude
        return localizar_claude()
    except Exception:
        return None


def version(ruta: str) -> str | None:
    cod, out = sistema.correr([ruta, "--version"], timeout=30)
    m = re.search(r"\d+\.\d+\.\d+", out or "")
    return m.group(0) if cod == 0 and m else None


def sesion() -> dict:
    """Pistas de sesión sin gastar tokens. La confirmación real es `probar()`."""
    cred = os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude"),
                        ".credentials.json")
    return {"credenciales": os.path.isfile(cred), "ruta_credenciales": cred,
            "token_entorno": bool(os.environ.get("CLAUDE_CODE_OAUTH_TOKEN")),
            "token_guardado": os.path.isfile(sistema._ruta_token()),
            "api_key": bool(os.environ.get("ANTHROPIC_API_KEY"))}


def estado() -> dict:
    cands = candidatos()
    activa = ruta_activa()
    ver = version(activa) if activa else None
    s = sesion()
    if not activa:
        semaforo, resumen = "falta", "Claude Code no está instalado (o no lo encuentro)."
    elif not ver:
        semaforo, resumen = "error", "Encontré Claude Code pero no responde a `claude --version`."
    elif not (s["credenciales"] or s["token_entorno"] or s["api_key"]):
        semaforo, resumen = "aviso", "Instalado, pero falta iniciar sesión."
    else:
        semaforo, resumen = "ok", "Instalado y con sesión guardada (usa «Probar conexión» para confirmarlo)."
    return {"semaforo": semaforo, "resumen": resumen, "ruta": activa, "version": ver, "candidatos": cands,
            "sesion": s, "git_bash": bool(shutil.which("git")),
            "doc": {"instalar": "https://code.claude.com/docs/en/setup",
                    "sesion": "https://code.claude.com/docs/en/authentication"}}


def abrir_terminal(modo: str = "login") -> list[str]:
    """Abre una consola visible para el login interactivo (`claude`) o `claude setup-token`."""
    cli = ruta_activa()
    if not cli:
        raise FileNotFoundError("Primero instala Claude Code.")
    if modo == "login":
        titulo = "Iniciar sesión en Claude Code"
        cmd = ["cmd.exe", "/k", "title", titulo, "&&", "echo", "Se abrira el navegador para iniciar sesion. "
               "Al terminar escribe /exit y cierra esta ventana.", "&&", cli]
    elif modo == "setup-token":
        cmd = ["cmd.exe", "/k", "title", "Token de Claude Code", "&&", cli, "setup-token"]
    else:
        raise ValueError("modo desconocido")
    subprocess.Popen(cmd, creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0), cwd=os.path.expanduser("~"))
    return cmd


def probar(ruta: str | None = None, modelo: str | None = None) -> dict:
    """Llamada mínima real (unos cientos de tokens). Devuelve ok, modelo, tiempo y tokens."""
    from videostudio.brain.cli_claude import ErrorClaude, ejecutar_claude
    ruta = ruta or ruta_activa()
    t0 = time.perf_counter()
    try:
        r = ejecutar_claude('Responde exactamente {"ok": true}', modelo=modelo or config.valor("modelo"),
                            esfuerzo="low", timeout=120, reintentos_json=0, etiqueta="probar_conexion", _cli=ruta)
    except ErrorClaude as e:
        return {"ok": False, "tipo": type(e).__name__, "error": str(e), "segundos": round(time.perf_counter() - t0, 1)}
    return {"ok": bool(r.get("json") is not None), "modelo": r.get("modelo"), "uso": r.get("uso"),
            "segundos": r.get("duracion_s") or round(time.perf_counter() - t0, 1), "respuesta": (r.get("texto") or "")[:200],
            "ruta": ruta}
