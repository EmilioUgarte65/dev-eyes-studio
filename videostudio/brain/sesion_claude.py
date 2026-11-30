"""Una conversación PERSISTENTE de Claude Code por proyecto (`claude -p --session-id` / `--resume`).

A diferencia de `ejecutar_claude` (llamadas sueltas con --no-session-persistence), aquí cada mensaje va a la
MISMA sesión del CLI: Claude recuerda la entrevista, el plan que escribió y cada ajuste.

Flags (verificadas con Claude Code 2.1.285, 30-sep-2026):
  * crear:     --session-id <uuid> --system-prompt <texto>
  * continuar: --resume <uuid>  (el CLI reutiliza el prompt de sistema grabado: --system-prompt-snapshot on)
  * copiar:    --resume <uuid> --fork-session  (proyecto duplicado: nueva sesión con la misma memoria)
  * herramientas: --tools Read,Write,Edit,Grep (o "" en la entrevista) + --allowedTools igual,
    --restricted (limita las herramientas de archivos a la carpeta de trabajo = <proyecto>\\ia),
    --permission-mode acceptEdits y --permission-prompts none (nada queda esperando a una persona)
  * --safe-mode y --strict-mcp-config (sin CLAUDE.md, skills, hooks ni MCP del usuario), --model y --effort
    por turno (se puede cambiar de modelo al reanudar).
El CLI guarda la sesión en %USERPROFILE%\\.claude\\projects\\<carpeta>\\<uuid>.jsonl. `--resume` de un id que no
existe termina con código 1 y «No conversation found with session ID» -> SesionPerdida.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import subprocess
import threading
import time

from .cli_claude import (ErrorClaude, ClaudeNoInstalado, ClaudeTimeout, _MENSAJES, _NO_WINDOW, _clasificar,
                         _entorno, _registrar, _uso, localizar_claude)

HERRAMIENTAS = ["Read", "Write", "Edit", "Grep"]
_locks: dict[str, threading.Lock] = {}
_locks_lock = threading.Lock()


class SesionPerdida(ErrorClaude):
    """La sesión guardada ya no existe o no se pudo reanudar (se recrea con un resumen)."""


class SesionOcupada(ErrorClaude):
    """Otro mensaje o tarea está usando la conversación de este proyecto."""


def candado(clave: str) -> threading.Lock:
    """Un candado por proyecto: dos procesos `claude --resume` sobre la misma sesión la corrompen."""
    with _locks_lock:
        return _locks.setdefault(os.path.normcase(os.path.abspath(clave)), threading.Lock())


def comando(cli: str, *, session_id: str, nueva: bool, sistema: str | None, modelo: str | None,
            esfuerzo: str | None, herramientas: list[str], bifurcar: bool = False) -> list[str]:
    cmd = [cli, "-p", "--output-format", "json", "--safe-mode", "--strict-mcp-config", "--restricted",
           "--permission-mode", "acceptEdits", "--permission-prompts", "none",
           "--tools", ",".join(herramientas)]
    if herramientas:
        cmd += ["--allowedTools", ",".join(herramientas)]
    if nueva:
        cmd += ["--session-id", session_id]
    else:
        cmd += ["--resume", session_id]
        if bifurcar:
            cmd += ["--fork-session"]
    if sistema and (nueva or bifurcar):
        from .cli_claude import args_sistema
        cmd += args_sistema(sistema)       # largo → --system-prompt-file (límite de 32 k de Windows)
    if modelo:
        cmd += ["--model", modelo]
    if esfuerzo:
        cmd += ["--effort", esfuerzo]
    return cmd


def contexto_de(d: dict) -> int:
    """Tokens de contexto aproximados de la ÚLTIMA llamada del turno (la de mayor contexto).
    El CLI suma el uso de todas las llamadas del turno; con varias idas y vueltas de herramientas se divide."""
    u = d.get("usage") or {}
    total = (u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0) + \
            (u.get("cache_creation_input_tokens") or 0)
    its = u.get("iterations") or []
    if its and isinstance(its[-1], dict):
        x = its[-1]
        return (x.get("input_tokens") or 0) + (x.get("cache_read_input_tokens") or 0) + \
               (x.get("cache_creation_input_tokens") or 0)
    n = max(1, int(d.get("num_turns") or 1))
    # la última llamada es la más grande: estimación conservadora (promedio + la mitad de lo que crece)
    return int(total / n * (1 + (n - 1) * 0.15)) if n > 1 else total


def _run_registrado(cmd, *, input=None, timeout=None, **kw):
    """`cli_claude.correr_cli`: dentro de una tarea el CLI queda registrado y «Cancelar» lo mata (paso director,
    autor del Taller, plan en la conversación). Fuera de una tarea, igual que subprocess.run."""
    from .cli_claude import correr_cli
    kw.pop("capture_output", None)
    return correr_cli(cmd, input=input, timeout=timeout, **kw)


def turno_sesion(prompt: str, *, session_id: str, nueva: bool, cwd: str, sistema: str | None = None,
                 modelo: str | None = None, esfuerzo: str | None = None, herramientas: list[str] | None = None,
                 bifurcar: bool = False, timeout: float = 300.0, etiqueta: str = "", costo_previo: float = 0.0,
                 _cli: str | None = None, _run=None) -> dict:
    """Manda `prompt` a la sesión y devuelve
    {"texto", "session_id", "modelo", "uso", "costo_usd", "duracion_s", "turnos", "contexto"}.
    Lanza SesionPerdida si el id no existe, o ErrorClaude (y subclases) con mensajes en español.
    OJO: en una sesión reanudada `total_cost_usd` del CLI es ACUMULADO de toda la sesión; con `costo_previo` (el
    acumulado anterior) se registra y devuelve solo el costo de este turno ("costo_sesion" = acumulado)."""
    cli = _cli or localizar_claude()
    herramientas = list(HERRAMIENTAS if herramientas is None else herramientas)
    cmd = comando(cli, session_id=session_id, nueva=nueva, sistema=sistema, modelo=modelo, esfuerzo=esfuerzo,
                  herramientas=herramientas, bifurcar=bifurcar)
    os.makedirs(cwd, exist_ok=True)
    run = _run or _run_registrado
    ts = _dt.datetime.now().isoformat(timespec="seconds")
    t0 = time.perf_counter()
    try:
        p = run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=timeout, cwd=cwd, env=_entorno(), creationflags=_NO_WINDOW)
    except FileNotFoundError as e:
        raise ClaudeNoInstalado(f"No se pudo ejecutar Claude Code en '{cli}': {e}") from e
    except subprocess.TimeoutExpired as e:
        _registrar({"ts": ts, "etiqueta": etiqueta, "ok": False, "error": "ClaudeTimeout", "sesion": session_id})
        raise ClaudeTimeout(f"Claude no respondió en {timeout:.0f} s (se canceló). Reintenta.") from e
    dur = round(time.perf_counter() - t0, 2)
    salida = (p.stdout or "").strip()
    try:
        d = json.loads(salida) if salida else None
    except json.JSONDecodeError:
        d = None
    texto_err = f"{p.stderr or ''}\n{salida}"
    if not isinstance(d, dict):
        if "no conversation found" in texto_err.lower() or ("session" in texto_err.lower() and
                                                              "not found" in texto_err.lower()):
            _registrar({"ts": ts, "etiqueta": etiqueta, "ok": False, "error": "SesionPerdida", "sesion": session_id})
            raise SesionPerdida(f"La conversación {session_id} ya no existe: {texto_err.strip()[:200]}")
        clase = _clasificar(texto_err) or ErrorClaude
        _registrar({"ts": ts, "etiqueta": etiqueta, "ok": False, "error": clase.__name__,
                    "detalle": texto_err.strip()[:300], "sesion": session_id})
        raise clase(f"{_MENSAJES.get(clase, 'Claude Code terminó con error')}\n"
                    f"Detalle del CLI (código {p.returncode}): {texto_err.strip()[:400]}")
    uso = _uso(d)
    mu = d.get("modelUsage") or {}
    pedidos = [k for k in mu if modelo and modelo.lower() in k.lower()]
    modelo_real = pedidos[0] if pedidos else (max(mu, key=lambda k: (mu[k] or {}).get("costUSD", 0)) if mu else modelo)
    acumulado = float(d.get("total_cost_usd") or 0.0)
    costo = round(acumulado - costo_previo, 6) if acumulado >= costo_previo else acumulado
    evento = {"ts": ts, "etiqueta": etiqueta, "modelo": modelo_real, "intento": 1, "costo_usd": costo,
              "uso": uso, "duracion_s": dur, "turnos": d.get("num_turns"), "subtipo": d.get("subtype"),
              "ok": not d.get("is_error"), "sesion": d.get("session_id") or session_id,
              "contexto": contexto_de(d)}
    if d.get("is_error") or d.get("subtype") not in (None, "success"):
        det = f"{d.get('result')} {d.get('api_error_status')} {d.get('subtype')}"
        evento.update(ok=False, detalle=det[:300])
        _registrar(evento)
        if "no conversation" in det.lower():
            raise SesionPerdida(det[:300])
        clase = _clasificar(det) or ErrorClaude
        raise clase(f"{_MENSAJES.get(clase, 'Claude devolvió un error')}\nDetalle: {det[:400]}")
    _registrar(evento)
    return {"texto": d.get("result") or "", "session_id": d.get("session_id") or session_id,
            "modelo": modelo_real, "uso": uso, "costo_usd": costo, "costo_sesion": acumulado, "duracion_s": dur,
            "turnos": d.get("num_turns"), "contexto": evento["contexto"],
            "denegados": [x.get("tool_name") for x in (d.get("permission_denials") or [])]}
