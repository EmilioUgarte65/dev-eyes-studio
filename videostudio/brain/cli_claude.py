"""Wrapper de Claude Code en modo no interactivo (`claude -p --output-format json`).

No usa la API de Anthropic: usa la sesión (licencia) del usuario de Windows que corre la app.

Para que cada llamada sea barata:
  * `--system-prompt` REEMPLAZA el prompt de sistema de Claude Code (que pesa miles de tokens) por
    uno corto nuestro;
  * `--tools ""` quita todas las herramientas (o solo `Read` si hay imágenes adjuntas);
  * `--safe-mode` no carga CLAUDE.md, skills, plugins, hooks ni MCP del usuario;
  * `--strict-mcp-config` y `--no-session-persistence` (no guarda la sesión en disco);
  * el prompt va por stdin (evita el límite de ~32k caracteres de la línea de comandos de Windows).

Medido el 29-sep-2026 con Claude Code 2.1.283: una llamada mínima cuesta ~520 tokens de entrada.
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

try:
    import jsonschema  # type: ignore
except Exception:  # pragma: no cover
    jsonschema = None

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SISTEMA_POR_DEFECTO = ("Eres el planificador de edición de Dev-eyes Studio. Respondes SOLO con JSON válido, "
                       "sin texto antes ni después y sin bloques de código.")
MODELO_POR_DEFECTO = os.environ.get("DEVEYES_MODELO", "sonnet")


# ----------------------------------------------------------------------------- errores
class ErrorClaude(RuntimeError):
    """Error del cerebro con mensaje en español listo para mostrar al usuario."""
    reintentable = False


class ClaudeNoInstalado(ErrorClaude):
    pass


class ClaudeSinSesion(ErrorClaude):
    pass


class ClaudeLimiteUso(ErrorClaude):
    pass


class ClaudeTimeout(ErrorClaude):
    reintentable = True


class ClaudeSobrecarga(ErrorClaude):
    reintentable = True


class ClaudePresupuesto(ErrorClaude):
    pass


class ClaudeRespuestaInvalida(ErrorClaude):
    pass


_PATRONES = [
    (ClaudeSinSesion, r"not logged in|please run /login|/login|invalid api key|authenticat|"
                      r"oauth token|401|unauthorized|no credentials"),
    (ClaudeLimiteUso, r"usage limit|limit reached|rate.?limit|429|quota|credit balance|"
                      r"hour limit|weekly limit|limit will reset|out of extra usage"),
    (ClaudeSobrecarga, r"overloaded|529|500 internal|502|503|504|api error: 5\d\d|connection error|econnreset"),
]

_MENSAJES = {
    ClaudeSinSesion: ("Claude Code no tiene una sesión iniciada para este usuario de Windows. Abre una "
                      "terminal, ejecuta `claude` y usa /login con tu cuenta de la empresa; luego reintenta."),
    ClaudeLimiteUso: ("Se alcanzó el límite de uso de tu licencia de Claude. Espera a que se restablezca "
                      "(el CLI suele indicar la hora) o pide a sistemas más capacidad."),
    ClaudeSobrecarga: "El servicio de Claude está sobrecargado o falló la conexión. Reintenta en un momento.",
}


def _clasificar(texto: str) -> type[ErrorClaude] | None:
    t = (texto or "").lower()
    for clase, patron in _PATRONES:
        if re.search(patron, t):
            return clase
    return None


# ----------------------------------------------------------------------------- localizar el CLI
def _version_de(ruta: str) -> tuple:
    m = re.search(r"claude-code-(\d+)\.(\d+)\.(\d+)", ruta.replace("\\", "/"))
    return tuple(int(x) for x in m.groups()) if m else (0, 0, 0)


def localizar_claude() -> str:
    """Ruta del ejecutable `claude`. Orden: $DEVEYES_CLAUDE_CLI, ruta de Ajustes, PATH, instalación nativa,
    npm global y, por último, el binario que trae la extensión de VS Code."""
    env = os.environ.get("DEVEYES_CLAUDE_CLI")
    if env and os.path.isfile(env):
        return env
    try:  # ruta elegida en Ajustes (%APPDATA%\DevEyesStudio\config.json)
        from videostudio.ajustes.config import valor
        cfg = valor("claude_cli")
        if cfg and os.path.isfile(cfg):
            return cfg
    except Exception:
        pass
    for nombre in ("claude", "claude.exe", "claude.cmd"):
        r = shutil.which(nombre)
        if r:
            return r
    home = os.path.expanduser("~")
    candidatos = [os.path.join(home, ".local", "bin", "claude.exe"),
                  os.path.join(home, ".claude", "local", "claude.exe"),
                  os.path.join(os.environ.get("APPDATA", ""), "npm", "claude.cmd"),
                  os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Links", "claude.exe")]
    for c in candidatos:
        if os.path.isfile(c):
            return c
    ext = sorted(glob.glob(os.path.join(home, ".vscode*", "extensions", "anthropic.claude-code-*",
                                        "resources", "native-binary", "claude*.exe")),
                 key=_version_de, reverse=True)
    if ext:
        return ext[0]
    raise ClaudeNoInstalado(
        "No encontré Claude Code (el comando `claude`). Instálalo desde Ajustes > Claude Code, o en PowerShell "
        "con `irm https://claude.ai/install.ps1 | iex` (también `winget install Anthropic.ClaudeCode`), o elige "
        "la ruta de claude.exe en Ajustes.")


# ----------------------------------------------------------------------------- JSON
def extraer_json(texto: str):
    """Saca el primer objeto/arreglo JSON de un texto (tolera ```json ... ``` y texto alrededor)."""
    if texto is None:
        raise ValueError("respuesta vacía")
    t = texto.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", t, re.S)
    if m:
        t = m.group(1).strip()
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        pass
    dec = json.JSONDecoder()
    for i, ch in enumerate(t):
        if ch in "{[":
            try:
                obj, _ = dec.raw_decode(t[i:])
                return obj
            except json.JSONDecodeError:
                continue
    raise ValueError("la respuesta no contiene JSON válido")


def errores_schema(dato, schema: dict | None, max_errores: int = 5) -> list[str]:
    """Lista de errores de validación (vacía si es válido o si no hay jsonschema/schema)."""
    if not schema or jsonschema is None:
        return []
    cls = jsonschema.validators.validator_for(schema)
    val = cls(schema)
    errs = sorted(val.iter_errors(dato), key=lambda e: len(list(e.absolute_path)))
    out = []
    for e in errs[:max_errores]:
        ruta = "/" + "/".join(str(p) for p in e.absolute_path)
        out.append(f"{ruta}: {e.message[:240]}")
    return out


# ----------------------------------------------------------------------------- log
def ruta_log() -> str:
    base = os.environ.get("DEVEYES_LOG_DIR") or os.path.join(
        os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "DevEyesStudio", "logs")
    os.makedirs(base, exist_ok=True)
    return os.path.join(base, "claude_uso.jsonl")


def _registrar(evento: dict) -> None:
    try:
        with open(ruta_log(), "a", encoding="utf-8") as f:
            f.write(json.dumps(evento, ensure_ascii=False) + "\n")
    except OSError:
        pass


def _uso(d: dict) -> dict:
    u = d.get("usage") or {}
    det = u.get("output_tokens_details") or {}
    return {"entrada": u.get("input_tokens", 0), "salida": u.get("output_tokens", 0),
            "cache_lectura": u.get("cache_read_input_tokens", 0),
            "cache_escritura": u.get("cache_creation_input_tokens", 0),
            "razonamiento": det.get("thinking_tokens", 0)}


# ----------------------------------------------------------------------------- llamada
def _entorno() -> dict:
    """Entorno del subproceso. CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 evita una llamada auxiliar
    a Haiku (~900 tokens) que el CLI hace en cada ejecución y baja ~200 tokens el prompt base
    (medido: 739 -> 520 tokens de entrada en una llamada mínima)."""
    env = dict(os.environ)
    env.setdefault("CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC", "1")
    return env


MAX_ARG_SISTEMA = 12000   # Windows corta la línea de comando en 32 767 caracteres (WinError 206)


def args_sistema(sistema: str) -> list[str]:
    """`--system-prompt <texto>` o, si es largo (el del chat pasa de 30 k caracteres con las guías de la ronda 2),
    `--system-prompt-file <ruta>`: archivo por contenido en %TEMP%\\deveyes_sistema (se reusa; nunca se borra a media
    llamada)."""
    if len(sistema or "") <= MAX_ARG_SISTEMA:
        return ["--system-prompt", sistema]
    import hashlib
    import tempfile
    d = os.path.join(tempfile.gettempdir(), "deveyes_sistema")
    os.makedirs(d, exist_ok=True)
    ruta = os.path.join(d, hashlib.sha1(sistema.encode("utf-8")).hexdigest()[:20] + ".md")
    if not os.path.isfile(ruta):
        tmp = ruta + f".tmp{os.getpid()}"
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(sistema)
        os.replace(tmp, ruta)
    return ["--system-prompt-file", ruta]


def correr_cli(cmd, *, input=None, timeout=None, **kw) -> subprocess.CompletedProcess:
    """Como `subprocess.run(capture_output=True, ...)`. Dentro de una tarea de la app (hilo «tarea-<pid>»), el CLI
    queda REGISTRADO (engine.procesos): «Cancelar» lo mata (plan, director, autor del Taller, crítico)."""
    from videostudio.engine import procesos
    if procesos.actual() is None:
        return subprocess.run(cmd, input=input, capture_output=True, timeout=timeout, **kw)
    p = procesos.popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kw)
    try:
        out, err = p.communicate(input=input, timeout=timeout)
    except subprocess.TimeoutExpired:
        procesos.matar_arbol(p.pid)
        try:
            p.communicate(timeout=10)
        except Exception:  # noqa: BLE001
            pass
        raise
    finally:
        procesos.quitar(p)
    procesos.comprobar()          # cancelado mientras pensaba: la tarea se corta aquí
    return subprocess.CompletedProcess(p.args, p.returncode, out, err)


def _una_llamada(cli: str, prompt: str, sistema: str, modelo: str | None, herramientas: list[str],
                 dirs: list[str], schema_cli: dict | None, esfuerzo: str | None,
                 presupuesto_usd: float | None, timeout: float, cwd: str) -> dict:
    cmd = [cli, "-p", "--output-format", "json", *args_sistema(sistema),
           "--tools", ",".join(herramientas), "--safe-mode", "--strict-mcp-config",
           "--no-session-persistence", "--permission-prompts", "none"]
    if herramientas:
        cmd += ["--allowedTools", ",".join(herramientas)]
    for d in dirs:
        cmd += ["--add-dir", d]
    if modelo:
        cmd += ["--model", modelo]
    if esfuerzo:
        cmd += ["--effort", esfuerzo]
    if presupuesto_usd:
        cmd += ["--max-budget-usd", f"{presupuesto_usd:.2f}"]
    if schema_cli is not None:
        cmd += ["--json-schema", json.dumps(schema_cli, ensure_ascii=False, separators=(",", ":"))]
    t0 = time.perf_counter()
    try:
        p = correr_cli(cmd, input=prompt, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                       cwd=cwd, env=_entorno(), creationflags=_NO_WINDOW)
    except FileNotFoundError as e:
        raise ClaudeNoInstalado(f"No se pudo ejecutar Claude Code en '{cli}': {e}") from e
    except subprocess.TimeoutExpired as e:
        raise ClaudeTimeout(f"Claude no respondió en {timeout:.0f} s (se canceló la llamada). "
                            "Reintenta o sube el tiempo límite.") from e
    dur = time.perf_counter() - t0
    salida = (p.stdout or "").strip()
    try:
        d = json.loads(salida) if salida else None
    except json.JSONDecodeError:
        d = None
    if not isinstance(d, dict):
        texto = (p.stderr or "") + "\n" + salida
        clase = _clasificar(texto) or ErrorClaude
        msg = _MENSAJES.get(clase, "Claude Code terminó con error")
        raise clase(f"{msg}\nDetalle del CLI (código {p.returncode}): {texto.strip()[:400]}")
    d["_duracion_s"] = round(dur, 2)
    d["_stderr"] = (p.stderr or "")[:400]
    return d


def ejecutar_claude(prompt: str, archivos_adjuntos: list[str] | None = None, schema: dict | None = None,
                    modelo: str | None = None, *, sistema: str | None = None, schema_en_cli: bool = False,
                    esfuerzo: str | None = None, timeout: float = 300.0, reintentos_json: int = 1,
                    presupuesto_usd: float | None = None, etiqueta: str = "", esperar_json: bool = True,
                    _cli: str | None = None) -> dict:
    """Llama a `claude -p` y devuelve un dict:

        {"json": <objeto parseado o None>, "texto": str, "modelo": str, "costo_usd": float,
         "uso": {"entrada","salida","cache_lectura","cache_escritura","razonamiento"},
         "duracion_s": float, "intentos": int, "errores_validacion": [..]}

    - `archivos_adjuntos`: imágenes (p. ej. mosaicos) que Claude puede abrir con la herramienta Read
      (solo en ese caso se habilita Read; si no, cero herramientas).
    - `schema`: JSON Schema para validar localmente la respuesta. Si falla el parseo o la validación,
      se hace `reintentos_json` reintentos CORTOS (solo se reenvía la respuesta mala + errores).
    - `schema_en_cli=True`: además lo pasa con `--json-schema` (el CLI obliga la forma; ~700 tokens
      extra; úsalo con schemas pequeños y sin if/then).
    Lanza subclases de ErrorClaude con mensajes en español.
    """
    cli = _cli or localizar_claude()
    sistema = sistema or SISTEMA_POR_DEFECTO
    modelo = modelo or MODELO_POR_DEFECTO
    herramientas, dirs = [], []
    if archivos_adjuntos:
        faltan = [a for a in archivos_adjuntos if not os.path.isfile(a)]
        if faltan:
            raise FileNotFoundError(f"No existen los adjuntos: {faltan}")
        herramientas = ["Read"]
        dirs = sorted({os.path.dirname(os.path.abspath(a)) for a in archivos_adjuntos})
        lista = "\n".join(f"- {os.path.abspath(a)}" for a in archivos_adjuntos)
        prompt = (f"{prompt}\n\nImágenes de apoyo (ábrelas con Read solo si las necesitas):\n{lista}")
    cwd = os.path.join(tempfile.gettempdir(), "deveyes_claude")
    os.makedirs(cwd, exist_ok=True)

    total = {"entrada": 0, "salida": 0, "cache_lectura": 0, "cache_escritura": 0, "razonamiento": 0}
    costo, dur_total, intentos = 0.0, 0.0, 0
    prompt_actual = prompt
    ultimo_texto, errores = "", []
    modelo_real = modelo
    sobrecarga_reintentada = False
    while True:
        intentos += 1
        try:
            d = _una_llamada(cli, prompt_actual, sistema, modelo, herramientas, dirs,
                             schema if (schema_en_cli and schema) else None, esfuerzo,
                             presupuesto_usd, timeout, cwd)
        except ErrorClaude as e:
            _registrar({"ts": _dt.datetime.now().isoformat(timespec="seconds"), "etiqueta": etiqueta,
                        "modelo": modelo, "intento": intentos, "ok": False, "error": type(e).__name__,
                        "detalle": str(e)[:300]})
            if e.reintentable and not sobrecarga_reintentada:
                sobrecarga_reintentada = True
                time.sleep(5)
                continue
            raise
        uso = _uso(d)
        for k in total:
            total[k] += uso.get(k, 0) or 0
        costo += float(d.get("total_cost_usd") or 0.0)
        dur_total += d.get("_duracion_s", 0.0)
        mu = d.get("modelUsage") or {}
        # el CLI puede usar un modelo auxiliar (p. ej. haiku) además del pedido
        pedidos = [k for k in mu if modelo and modelo.lower() in k.lower()]
        modelo_real = (pedidos[0] if pedidos else
                       max(mu, key=lambda k: (mu[k] or {}).get("costUSD", 0)) if mu else modelo)
        detalle_modelos = {k: {"entrada": v.get("inputTokens"), "salida": v.get("outputTokens"),
                               "cache_lectura": v.get("cacheReadInputTokens"),
                               "cache_escritura": v.get("cacheCreationInputTokens"),
                               "costo_usd": v.get("costUSD")} for k, v in mu.items() if isinstance(v, dict)}
        evento = {"ts": _dt.datetime.now().isoformat(timespec="seconds"), "etiqueta": etiqueta,
                  "modelo": modelo_real, "intento": intentos, "costo_usd": d.get("total_cost_usd"),
                  "uso": uso, "duracion_s": d.get("_duracion_s"), "turnos": d.get("num_turns"),
                  "subtipo": d.get("subtype"), "ok": not d.get("is_error"), "por_modelo": detalle_modelos}
        if d.get("is_error") or d.get("subtype") not in (None, "success"):
            texto_err = f"{d.get('result')} {d.get('api_error_status')} {d.get('subtype')} {d.get('_stderr')}"
            evento["ok"] = False
            evento["detalle"] = texto_err[:300]
            _registrar(evento)
            if "budget" in str(d.get("subtype", "")):
                raise ClaudePresupuesto(f"La llamada superó el presupuesto de {presupuesto_usd} USD.")
            clase = _clasificar(texto_err) or ErrorClaude
            if clase.reintentable and not sobrecarga_reintentada:
                sobrecarga_reintentada = True
                time.sleep(5)
                continue
            raise clase(f"{_MENSAJES.get(clase, 'Claude devolvió un error')}\nDetalle: {texto_err[:400]}")
        _registrar(evento)

        ultimo_texto = d.get("result") or ""
        if not esperar_json:
            return {"json": None, "texto": ultimo_texto, "modelo": modelo_real, "costo_usd": round(costo, 6),
                    "uso": total, "duracion_s": round(dur_total, 2), "intentos": intentos,
                    "errores_validacion": []}
        try:
            dato = d["structured_output"] if d.get("structured_output") is not None else extraer_json(ultimo_texto)
            errores = errores_schema(dato, schema)
        except ValueError as e:
            dato, errores = None, [str(e)]
        if not errores:
            return {"json": dato, "texto": ultimo_texto, "modelo": modelo_real, "costo_usd": round(costo, 6),
                    "uso": total, "duracion_s": round(dur_total, 2), "intentos": intentos,
                    "errores_validacion": []}
        if intentos > reintentos_json:
            raise ClaudeRespuestaInvalida(
                "Claude respondió, pero el JSON no es válido después de reintentar:\n- " + "\n- ".join(errores))
        # reintento corto: solo la respuesta anterior + los errores (no se reenvía todo el contexto)
        prompt_actual = ("Tu respuesta anterior no es JSON válido o no cumple el esquema.\nErrores:\n- "
                         + "\n- ".join(errores)
                         + "\n\nRespuesta anterior:\n" + ultimo_texto[:60000]
                         + "\n\nDevuelve SOLO el JSON corregido completo, sin explicación.")
        if schema and not schema_en_cli:
            prompt_actual += "\n\nEsquema:\n" + json.dumps(schema, ensure_ascii=False, separators=(",", ":"))
