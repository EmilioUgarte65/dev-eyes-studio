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


HABILIDAD = """---
name: dev-eyes-studio
description: Hacer o editar videos con Dev-eyes Studio (anuncios, promos, videos animados con voz y musica, modelos 3D, o editar un video del usuario). Usar SIEMPRE que el usuario diga Dev-eyes Studio o pida un video con el. Se usa con las herramientas MCP dev-eyes-studio, nunca con control de escritorio.
---

# Dev-eyes Studio

No es un programa que se maneje con el raton: se usa con las herramientas del servidor MCP `dev-eyes-studio`. No uses control de escritorio, navegador ni terminal.

Video animado (en este orden, sin saltarte pasos):
1. `guia_de_guion` -> escribe el guion -> `revisar_guion` -> ensenaselo al usuario en una tabla. Si `revisar_guion` dice que no hay clave de Fish Audio, preguntale ahi mismo como conectarla: que te pegue su clave o que tu la crees con tu navegador (el pone contrasena, codigos y acepta terminos; tu tomas la clave y la mandas en `conectar_voz`). La voz la elige el: `elegir_voz` busca opciones con liga para oirlas y guarda la que diga. Ninguna viene puesta. Termina tu turno y espera.
2. `guia_de_lienzo` con `mockup: true` -> escribe `toma` -> `ver_mockup`. Mira la imagen, corrige los defectos medidos y lo que veas mal (2 o 3 vueltas). Cuando te convenza, llamalo con `ensenar: true` y pon LA IMAGEN en el chat. Termina tu turno y espera a que lo autorice.
3. `componer_musica` (sin partitura te ensena; con partitura la mide).
4. `guia_de_lienzo` con el guion -> escribe `cuadro` -> `ver_pelicula`. Corrige hasta que no haya defectos y cada cuadro parezca cartel. Con `ensenar: true` sale un video de muestra con voz y musica; entregaselo en el chat, termina tu turno y espera su visto bueno.
5. `crear_video` con el MISMO guion y codigo que se vio (si se niega, arregla el codigo y vuelve al paso 4; nunca cambies de camino) y, mientras conteste «en_curso», `resultado_trabajo`. Da la ruta del MP4.

Pasa en `archivos` todo lo que el usuario de o nombre por su ruta: fotos, SVG, modelos 3D, videos, letras o carpetas.
Editar un video del usuario: `iniciar_estudio` -> `crear_proyecto` -> `agregar_archivo` -> `pedir_al_agente` -> `avance_proyecto` -> `video_final`.
"""


def _habilidad(quitar: bool) -> None:
    """La habilidad de ChatGPT/Codex: sin ella cree que es un programa de escritorio e intenta manejarlo con el ratón."""
    d = os.path.join(os.path.dirname(ruta("chatgpt")), "skills", NOMBRE)
    f = os.path.join(d, "SKILL.md")
    if quitar:
        if os.path.isfile(f):
            os.remove(f)
            if not os.listdir(d):
                os.rmdir(d)
        return
    os.makedirs(d, exist_ok=True)
    with open(f, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(HABILIDAD)


def conectar(app: str, quitar: bool = False) -> str:
    """Escribe (o quita) la entrada y devuelve la ruta del archivo."""
    if app not in ("chatgpt", "antigravity"):
        raise ValueError("app desconocida: usa chatgpt o antigravity")
    p = ruta(app)
    txt = _leer(p)
    if app == "chatgpt" and quitar:
        _habilidad(True)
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
    if app == "chatgpt" and not quitar:
        _habilidad(False)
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
