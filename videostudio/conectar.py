# -*- coding: utf-8 -*-
"""Conecta Dev-eyes Studio con ChatGPT de escritorio y Antigravity (conector MCP local), con respaldo antes de tocar nada.

    python -m videostudio.conectar chatgpt            # ~/.codex/config.toml (la app de ChatGPT y Codex leen el mismo archivo)
    python -m videostudio.conectar antigravity        # ~/.gemini/config/mcp_config.json
    python -m videostudio.conectar antigravity --quitar

Claude se conecta con conectar-claude.bat. Solo se escribe la entrada de Dev-eyes Studio; lo demás queda tal cual.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time

NOMBRE = "dev-eyes-studio"
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _entrada() -> dict:
    return {"command": sys.executable, "args": ["-m", "videostudio.mcp_server"], "cwd": RAIZ,
            "env": {"PYTHONPATH": RAIZ, "PYTHONIOENCODING": "utf-8"}}


def ruta(app: str) -> str:
    casa = os.path.expanduser("~")
    if app == "chatgpt":
        return os.path.join(os.environ.get("CODEX_HOME") or os.path.join(casa, ".codex"), "config.toml")
    return os.path.join(casa, ".gemini", "config", "mcp_config.json")


def _leer(p: str) -> str:
    if not os.path.isfile(p):
        return ""
    with open(p, encoding="utf-8-sig", newline="") as f:
        return f.read()


def _escribir(p: str, txt: str) -> None:
    os.makedirs(os.path.dirname(p), exist_ok=True)
    if os.path.isfile(p):
        shutil.copy2(p, p + ".bak-" + time.strftime("%Y%m%d-%H%M%S"))
    with open(p + ".tmp", "w", encoding="utf-8", newline="") as f:
        f.write(txt)
    os.replace(p + ".tmp", p)


def _toml_sin(txt: str) -> str:
    """Quita solo las tablas de Dev-eyes Studio (y su .env), línea por línea."""
    fuera, out = False, []
    for ln in txt.splitlines(keepends=True):
        m = re.match(r"\s*\[+\s*([^\]]+?)\s*\]+", ln)
        if m:
            fuera = bool(re.match(rf'mcp_servers\.["\']?{re.escape(NOMBRE)}["\']?(\.|$)', m.group(1)))
        if not fuera:
            out.append(ln)
    return "".join(out)


def _toml(e: dict) -> str:
    q = lambda s: json.dumps(s, ensure_ascii=False)  # una cadena JSON es una cadena TOML válida
    env = "\n".join(f"{k} = {q(v)}" for k, v in e["env"].items())
    return (f"[mcp_servers.{NOMBRE}]\ncommand = {q(e['command'])}\nargs = [{', '.join(q(x) for x in e['args'])}]\ncwd = {q(e['cwd'])}\n"
            f"startup_timeout_sec = 60\ntool_timeout_sec = 120\n\n[mcp_servers.{NOMBRE}.env]\n{env}\n")


def conectar(app: str, quitar: bool = False) -> str:
    """Escribe (o quita) la entrada y devuelve la ruta del archivo."""
    if app not in ("chatgpt", "antigravity"):
        raise ValueError("app desconocida: usa chatgpt o antigravity")
    p = ruta(app)
    txt = _leer(p)
    if quitar and NOMBRE not in txt:     # nunca se conectó: nada que quitar
        return p
    if app == "chatgpt":
        import tomllib
        tomllib.loads(txt)               # si ya venía roto no se toca
        nuevo = _toml_sin(txt)
        if not quitar:
            nuevo = nuevo.rstrip() + ("\n\n" if nuevo.strip() else "") + _toml(_entrada())
        tomllib.loads(nuevo)
    else:
        d = json.loads(txt) if txt.strip() else {}
        s = d.setdefault("mcpServers", {})
        s.pop(NOMBRE, None)
        if not quitar:
            s[NOMBRE] = _entrada()
        nuevo = json.dumps(d, ensure_ascii=False, indent=2) + "\n"
    if nuevo != txt:
        _escribir(p, nuevo)
    return p


def main(argv: list[str]) -> int:
    app = next((x for x in argv if not x.startswith("-")), "")
    quitar = any(x.lower() in ("--quitar", "-quitar") for x in argv)
    nombre = {"chatgpt": "ChatGPT", "antigravity": "Antigravity"}.get(app, app)
    try:
        p = conectar(app, quitar)
    except Exception as e:  # se explica y no se cambia nada
        print(f"No pude conectar con {nombre}: {e}. No se cambió nada.")
        return 1
    print(f"{nombre}: {'conector quitado' if quitar else 'conectado'} ({p}).")
    print(f"Cierra y abre {nombre} para que lo vea.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
