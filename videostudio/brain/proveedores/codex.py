# -*- coding: utf-8 -*-
"""ChatGPT con la suscripción de cada persona: **Codex CLI** de OpenAI (`codex exec`, modo no interactivo).

Comandos (verificados con `codex exec --help` de codex-cli 0.147.0 y la guía oficial «Non-interactive mode»,
learn.chatgpt.com/docs/non-interactive-mode, 5-oct-2026):
  * crear:      codex exec --json --skip-git-repo-check --ignore-user-config -s <sandbox> -C <cwd> [-m M] -
  * continuar:  codex exec resume --json ... -c sandbox_mode="<sandbox>" <SESSION_ID> -     (cwd del proceso)
  * el prompt va por stdin ("-"); --json imprime eventos JSONL: thread.started {thread_id}, item.completed
    {item: {type: agent_message|command_execution|file_change|reasoning, text}}, turn.completed {usage:
    {input_tokens, cached_input_tokens, output_tokens, reasoning_output_tokens}}, turn.failed {error}, error.
  * sandbox: read-only (entrevista, sin escribir) o workspace-write (puede escribir SOLO en -C/cwd; sin red). En
    Windows hace falta -c windows.sandbox="unelevated" (probado 5-oct: sin él, todo queda en solo lectura; con
    "elevated" sí escribió fuera de la carpeta, así que no se usa).
  * OJO: el `usage` de turn.completed es ACUMULADO de toda la sesión (probado: 23k, 47k, 71k en 3 turnos); el
    adaptador guarda el acumulado anterior en <cwd>/.codex_uso.json y devuelve solo la diferencia.
  * Peso: el prompt base de Codex son ~18-23k tokens por llamada (casi todo en caché).
  * sesión: el id lo pone Codex (thread_id); se guarda en ~/.codex/sessions. --ephemeral = sin guardar (para
    llamadas sueltas). Inicio de sesión: `codex login` (cuenta de ChatGPT) o `CODEX_API_KEY` para una ejecución.
  * --ignore-user-config: no carga ~/.codex/config.toml (plugins, notify, MCP del usuario); la sesión de ChatGPT
    sigue valiendo. Sin -m se usa el modelo por defecto de Codex para la cuenta (probado: el «model» del config.toml del
    usuario puede no estar permitido con cuenta de ChatGPT); Ajustes puede fijar otro.
Limitaciones frente a Claude: no hay --system-prompt (las instrucciones van al inicio del primer mensaje y quedan
en la sesión), ni --fork-session (un proyecto duplicado recrea la sesión con un resumen), y la lectura de archivos
no se puede limitar a la carpeta (el sandbox sí limita la ESCRITURA a <proyecto>/ia). El costo con suscripción es 0.
"""
from __future__ import annotations

import datetime as _dt
import glob
import json
import os
import re
import shutil
import subprocess
import tempfile
import time

from ..cli_claude import (ClaudeLimiteUso, ClaudeNoInstalado, ClaudeSinSesion, ClaudeSobrecarga, ClaudeTimeout,
                          ErrorClaude, _clasificar, _registrar)
from .base import Proveedor, validar_o_reintentar

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
NOTA_HERRAMIENTAS = ("\n\n[Nota de la app] No tienes herramientas llamadas Read/Write/Edit/Grep: usa las tuyas "
                     "equivalentes (leer, buscar, escribir o aplicar un parche a un archivo) SOLO dentro de tu carpeta "
                     "de trabajo actual. No ejecutes otros programas.")
_MENSAJES = {
    ClaudeSinSesion: ("ChatGPT (Codex) no tiene una sesión iniciada. En Ajustes > Cerebro usa «Iniciar sesión con "
                      "ChatGPT» (o en una terminal: codex login) y reintenta."),
    ClaudeLimiteUso: "Se alcanzó el límite de uso de tu cuenta de ChatGPT. Espera a que se restablezca y reintenta.",
    ClaudeSobrecarga: "El servicio de ChatGPT falló o está saturado. Reintenta en un momento.",
}


def localizar_codex() -> str:
    """$DEVEYES_CODEX_CLI, el binario nativo del paquete npm (evita pasar por codex.cmd) o `codex` del PATH."""
    env = os.environ.get("DEVEYES_CODEX_CLI")
    if env and os.path.isfile(env):
        return env
    raices = []
    w = shutil.which("codex") or shutil.which("codex.cmd")
    if w:
        raices.append(os.path.dirname(w))
    raices += [os.path.join(os.environ.get("APPDATA", ""), "npm"), r"C:\nvm4w\nodejs"]
    for r in raices:
        nat = glob.glob(os.path.join(r, "node_modules", "@openai", "codex", "node_modules", "@openai",
                                     "codex-win32-*", "vendor", "*", "bin", "codex.exe"))
        if nat:
            return nat[0]
    for nombre in ("codex.exe", "codex.cmd", "codex"):
        r = shutil.which(nombre)
        if r:
            return r
    raise ClaudeNoInstalado("No encontré Codex CLI (ChatGPT). Instálalo desde Ajustes > Cerebro, o en PowerShell "
                            "con `npm install -g @openai/codex`, y luego inicia sesión con `codex login`.")


def modelo_usuario() -> str | None:
    """El modelo del config.toml del usuario (no se carga el resto del config)."""
    ruta = os.path.join(os.environ.get("CODEX_HOME") or os.path.join(os.path.expanduser("~"), ".codex"), "config.toml")
    try:
        with open(ruta, encoding="utf-8") as fh:
            for ln in fh:
                if ln.startswith("["):
                    break
                m = re.match(r'\s*model\s*=\s*"([^"]+)"', ln)
                if m:
                    return m.group(1)
    except OSError:
        pass
    return None


def comando(cli: str, *, session_id: str | None, nueva: bool, cwd: str, modelo: str | None, esfuerzo: str | None,
            escribir: bool, efimera: bool = False, imagenes: list[str] | None = None) -> list[str]:
    sandbox = "workspace-write" if escribir else "read-only"
    cmd = [cli, "exec"] + ([] if nueva else ["resume"])
    cmd += ["--json", "--skip-git-repo-check", "--ignore-user-config", "-c", "project_doc_max_bytes=0"]
    if nueva:
        cmd += ["-s", sandbox, "-C", cwd]
    else:
        cmd += ["-c", f'sandbox_mode="{sandbox}"']
    if os.name == "nt":   # probado: "unelevated" deja escribir SOLO en cwd; "elevated" dejó escribir fuera
        cmd += ["-c", 'windows.sandbox="unelevated"']
    if efimera:
        cmd += ["--ephemeral"]
    if modelo:   # sin -m: el modelo por defecto de Codex para la cuenta (el del config.toml puede no valer)
        cmd += ["-m", modelo]
    if esfuerzo:
        cmd += ["-c", f'model_reasoning_effort="{esfuerzo}"']
    for im in imagenes or []:
        cmd += ["-i", im]
    if not nueva:
        cmd += [session_id]
    return cmd + ["-"]


def leer_eventos(salida: str) -> dict:
    """JSONL de `codex exec --json` -> {thread_id, texto, uso, items, error}."""
    out = {"thread_id": None, "texto": "", "uso": {}, "items": 0, "herramientas": 0, "error": None}
    mensajes = []
    for ln in (salida or "").splitlines():
        ln = ln.strip()
        if not ln.startswith("{"):
            continue
        try:
            e = json.loads(ln)
        except ValueError:
            continue
        t = e.get("type")
        if t == "thread.started":
            out["thread_id"] = e.get("thread_id")
        elif t == "item.completed":
            it = e.get("item") or {}
            out["items"] += 1
            if it.get("type") in ("agent_message", "assistant_message"):
                mensajes.append(it.get("text") or "")
            elif it.get("type") in ("command_execution", "file_change", "mcp_tool_call", "web_search"):
                out["herramientas"] += 1
        elif t == "turn.completed":
            u = e.get("usage") or {}
            for k, v in u.items():
                if isinstance(v, (int, float)):
                    out["uso"][k] = out["uso"].get(k, 0) + v
        elif t in ("turn.failed", "error"):
            err = e.get("error") if isinstance(e.get("error"), dict) else {}
            out["error"] = err.get("message") or e.get("message") or json.dumps(e)[:300]
    out["texto"] = mensajes[-1] if mensajes else ""
    return out


def uso_de(u: dict) -> dict:
    ent = int(u.get("input_tokens") or 0)
    cache = int(u.get("cached_input_tokens") or 0)
    return {"entrada": max(0, ent - cache), "salida": int(u.get("output_tokens") or 0), "cache_lectura": cache,
            "cache_escritura": 0, "razonamiento": int(u.get("reasoning_output_tokens") or 0)}


def _uso_previo(cwd: str, sid: str | None) -> dict:
    try:
        with open(os.path.join(cwd, ".codex_uso.json"), encoding="utf-8") as fh:
            return (json.load(fh) or {}).get(sid or "") or {}
    except (OSError, ValueError):
        return {}


def _guardar_uso(cwd: str, sid: str | None, acum: dict):
    ruta = os.path.join(cwd, ".codex_uso.json")
    try:
        with open(ruta, encoding="utf-8") as fh:
            d = json.load(fh) or {}
    except (OSError, ValueError):
        d = {}
    d.pop(sid or "", None)
    d[sid or ""] = acum
    try:
        with open(ruta, "w", encoding="utf-8") as fh:
            json.dump(dict(list(d.items())[-20:]), fh)
    except OSError:
        pass


class ProveedorCodex(Proveedor):
    id = "codex"

    def _correr(self, cmd: list[str], prompt: str, cwd: str, timeout: float, etiqueta: str,
                session_id: str | None, _run=None) -> tuple[dict, float]:
        os.makedirs(cwd, exist_ok=True)
        ts = _dt.datetime.now().isoformat(timespec="seconds")
        t0 = time.perf_counter()
        try:
            p = (_run or subprocess.run)(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8",
                                         errors="replace", timeout=timeout, cwd=cwd, creationflags=_NO_WINDOW)
        except FileNotFoundError as e:
            raise ClaudeNoInstalado(f"No se pudo ejecutar Codex en '{cmd[0]}': {e}") from e
        except subprocess.TimeoutExpired as e:
            _registrar({"ts": ts, "etiqueta": etiqueta, "proveedor": self.id, "ok": False, "error": "Timeout"})
            raise ClaudeTimeout(f"ChatGPT no respondió en {timeout:.0f} s (se canceló). Reintenta.") from e
        dur = round(time.perf_counter() - t0, 2)
        ev = leer_eventos(p.stdout)
        err_txt = f"{ev['error'] or ''}\n{p.stderr or ''}".strip()
        if ev["error"] or (p.returncode != 0 and not ev["texto"]):
            bajo = err_txt.lower()
            if session_id and ("no session" in bajo or "not found" in bajo or "no rollout" in bajo
                               or "could not find" in bajo):
                from ..sesion_claude import SesionPerdida
                _registrar({"ts": ts, "etiqueta": etiqueta, "proveedor": self.id, "ok": False,
                            "error": "SesionPerdida", "sesion": session_id})
                raise SesionPerdida(f"La conversación {session_id} ya no existe: {err_txt[:200]}")
            clase = _clasificar(err_txt) or ErrorClaude
            if "login" in bajo and clase is ErrorClaude:
                clase = ClaudeSinSesion
            _registrar({"ts": ts, "etiqueta": etiqueta, "proveedor": self.id, "ok": False, "error": clase.__name__,
                        "detalle": err_txt[:300]})
            raise clase(f"{_MENSAJES.get(clase, 'Codex (ChatGPT) terminó con error')}\n"
                        f"Detalle (código {p.returncode}): {err_txt[:400]}")
        return ev, dur

    def turno(self, prompt: str, *, session_id: str | None, nueva: bool, cwd: str, sistema: str | None = None,
              modelo: str | None = None, esfuerzo: str | None = None, herramientas: list[str] | None = None,
              bifurcar: bool = False, timeout: float = 300.0, etiqueta: str = "", costo_previo: float = 0.0,
              _cli: str | None = None, _run=None) -> dict:
        if bifurcar:   # Codex no copia sesiones: el chat la recrea con un resumen (igual que una sesión perdida)
            from ..sesion_claude import SesionPerdida
            raise SesionPerdida("Codex no puede copiar la conversación de un proyecto duplicado")
        herramientas = list(herramientas or [])
        escribir = bool({"Write", "Edit"} & set(herramientas))
        if nueva and sistema:
            prompt = "<instrucciones_de_sistema>\n" + sistema + NOTA_HERRAMIENTAS + "\n</instrucciones_de_sistema>\n\n" + prompt
        cmd = comando(_cli or localizar_codex(), session_id=session_id, nueva=nueva, cwd=cwd, modelo=modelo,
                      esfuerzo=esfuerzo, escribir=escribir)
        ev, dur = self._correr(cmd, prompt, cwd, timeout, etiqueta, None if nueva else session_id, _run)
        sid = ev["thread_id"] or session_id
        acum = {k: v for k, v in ev["uso"].items() if isinstance(v, (int, float))}
        previo = {} if nueva else _uso_previo(cwd, sid)
        delta = {k: max(0, v - (previo.get(k) or 0)) for k, v in acum.items()}
        if delta.get("input_tokens", 0) <= 0 < acum.get("input_tokens", 0):   # el CLI dejó de acumular
            delta = acum
        _guardar_uso(cwd, sid, acum)
        uso = uso_de(delta)
        total = int(delta.get("input_tokens") or 0)
        n = 1 + ev["herramientas"]
        contexto = int(total / n * (1 + (n - 1) * 0.15)) if n > 1 else total
        modelo_real = modelo or "codex (defecto)"
        _registrar({"ts": _dt.datetime.now().isoformat(timespec="seconds"), "etiqueta": etiqueta,
                    "proveedor": self.id, "modelo": modelo_real, "intento": 1, "costo_usd": 0.0, "uso": uso,
                    "duracion_s": dur, "turnos": n, "ok": True, "sesion": sid, "contexto": contexto})
        return {"texto": ev["texto"], "session_id": sid, "modelo": modelo_real, "uso": uso, "costo_usd": 0.0,
                "costo_sesion": 0.0, "duracion_s": dur, "turnos": n, "contexto": contexto, "denegados": [],
                "proveedor": self.id}

    def ejecutar(self, prompt: str, *, archivos_adjuntos: list[str] | None = None, schema: dict | None = None,
                 modelo: str | None = None, sistema: str | None = None, esfuerzo: str | None = None,
                 timeout: float = 300.0, reintentos_json: int = 1, etiqueta: str = "", esperar_json: bool = True,
                 schema_en_cli: bool = False, presupuesto_usd: float | None = None, _cli: str | None = None,
                 _run=None) -> dict:
        cwd = os.path.join(tempfile.gettempdir(), "deveyes_codex")
        cli = _cli or localizar_codex()
        imgs = [os.path.abspath(a) for a in archivos_adjuntos or []]
        cabeza = ("<instrucciones_de_sistema>\n" + sistema + "\n</instrucciones_de_sistema>\n\n") if sistema else ""
        if schema:
            cabeza += "Responde SOLO con JSON que cumpla este esquema:\n" + json.dumps(schema, ensure_ascii=False,
                                                                                    separators=(",", ":"))[:20000] + "\n\n"

        def llamar(p):
            cmd = comando(cli, session_id=None, nueva=True, cwd=cwd, modelo=modelo, esfuerzo=esfuerzo,
                          escribir=False, efimera=True, imagenes=imgs)
            ev, dur = self._correr(cmd, cabeza + p, cwd, timeout, etiqueta, None, _run)
            u = uso_de(ev["uso"])
            _registrar({"ts": _dt.datetime.now().isoformat(timespec="seconds"), "etiqueta": etiqueta,
                        "proveedor": self.id, "modelo": modelo or "codex (defecto)", "costo_usd": 0.0, "uso": u,
                        "duracion_s": dur, "ok": True})
            return {"texto": ev["texto"], "modelo": modelo or "codex (defecto)", "uso": u,
                    "costo_usd": 0.0, "duracion_s": dur}
        r = validar_o_reintentar(llamar, prompt, schema, esperar_json, reintentos_json)
        r["proveedor"] = self.id
        return r

    def estado(self) -> dict:
        ayuda = "npm install -g @openai/codex  y luego  codex login  (cuenta de ChatGPT)"
        try:
            cli = localizar_codex()
        except ErrorClaude as e:
            return {"instalado": False, "sesion": False, "detalle": str(e), "ayuda": ayuda,
                    "doc": "https://learn.chatgpt.com/docs/non-interactive-mode"}
        ver = ses = None
        try:
            p = subprocess.run([cli, "--version"], capture_output=True, text=True, timeout=20, creationflags=_NO_WINDOW)
            ver = (p.stdout or p.stderr).strip().split("\n")[0][:60]
            p = subprocess.run([cli, "login", "status"], capture_output=True, text=True, timeout=20,
                               creationflags=_NO_WINDOW)
            ses = (p.stdout + p.stderr).strip().split("\n")[0][:120]
        except (OSError, subprocess.TimeoutExpired) as e:
            return {"instalado": True, "sesion": False, "ruta": cli, "detalle": str(e)[:200], "ayuda": ayuda}
        con = bool(ses) and "logged in" in ses.lower() and "not" not in ses.lower()
        return {"instalado": True, "sesion": con, "version": ver, "ruta": cli, "detalle": ses or "",
                "modelo": modelo_usuario(), "ayuda": ayuda, "login": [cli, "login"],
                "doc": "https://learn.chatgpt.com/docs/non-interactive-mode"}
