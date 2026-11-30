# -*- coding: utf-8 -*-
"""OpenAI API con clave (Responses API, POST https://api.openai.com/v1/responses), sin dependencias (urllib).

Sesión persistente = cadena de respuestas: cada turno manda `previous_response_id` (la API guarda el historial con
store=true, 30 días; las `instructions` NO se heredan, se mandan en cada llamada). El id de la sesión que guarda el
chat es el id de la última respuesta. Herramientas como funciones propias (read_file, write_file, edit_file, grep)
que la app ejecuta SOLO dentro de `cwd` (<proyecto>/ia): una ruta fuera se rechaza.

Clave: $OPENAI_API_KEY o la guardada con guardar_clave() (cifrada con DPAPI del usuario de Windows en
%APPDATA%/DevEyesStudio/openai.key). Modelo: Ajustes (cerebro.json "modelos.openai"), $DEVEYES_MODELO_OPENAI o "gpt-5".
Costo: si cerebro.json trae "precios": {"<modelo>": [entrada, entrada_cache, salida]} (USD por millón) se calcula;
si no, 0 (se registran los tokens).
"""
from __future__ import annotations

import base64
import datetime as _dt
import json
import mimetypes
import os
import re
import time
import urllib.error
import urllib.request

from ..cli_claude import (ClaudeLimiteUso, ClaudeNoInstalado, ClaudeSinSesion, ClaudeSobrecarga, ClaudeTimeout,
                          ErrorClaude, _registrar)
from .base import Proveedor, validar_o_reintentar

URL = os.environ.get("DEVEYES_OPENAI_URL", "https://api.openai.com/v1/responses")
MAX_VUELTAS = 14
MODELO_DEFECTO = "gpt-5"

HERR = {
    "Read": {"type": "function", "name": "read_file", "description": "Lee un archivo de texto de la carpeta de trabajo "
             "(con offset y limit en líneas, opcionales).",
             "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "offset": {"type": "integer"},
                                                             "limit": {"type": "integer"}}, "required": ["path"]}},
    "Write": {"type": "function", "name": "write_file", "description": "Escribe (o reemplaza) un archivo de la carpeta "
              "de trabajo.", "parameters": {"type": "object", "properties": {"path": {"type": "string"},
                                                                             "content": {"type": "string"}},
                                            "required": ["path", "content"]}},
    "Edit": {"type": "function", "name": "edit_file", "description": "Reemplaza un texto exacto (único) por otro en "
             "un archivo de la carpeta de trabajo.",
             "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "old": {"type": "string"},
                                                             "new": {"type": "string"}},
                            "required": ["path", "old", "new"]}},
    "Grep": {"type": "function", "name": "grep", "description": "Busca una expresión regular en los archivos de la "
             "carpeta de trabajo; devuelve archivo:línea:texto.",
             "parameters": {"type": "object", "properties": {"pattern": {"type": "string"}, "path": {"type": "string"}},
                            "required": ["pattern"]}},
}


# ----------------------------------------------------------------------------- clave
def _ruta_clave() -> str:
    from videostudio.ajustes.config import dir_config
    return os.path.join(dir_config(), "openai.key")


def guardar_clave(clave: str) -> str:
    from videostudio.ajustes.sistema import _dpapi
    os.makedirs(os.path.dirname(_ruta_clave()), exist_ok=True)
    with open(_ruta_clave(), "wb") as fh:
        fh.write(_dpapi(clave.strip().encode("utf-8"), True))
    return _ruta_clave()


def borrar_clave() -> bool:
    try:
        os.remove(_ruta_clave())
        return True
    except OSError:
        return False


def leer_clave() -> str | None:
    if os.environ.get("OPENAI_API_KEY"):
        return os.environ["OPENAI_API_KEY"]
    try:
        from videostudio.ajustes.sistema import _dpapi
        with open(_ruta_clave(), "rb") as fh:
            return _dpapi(fh.read(), False).decode("utf-8")
    except Exception:
        return None


# ----------------------------------------------------------------------------- herramientas acotadas a cwd
def _dentro(cwd: str, ruta: str) -> str:
    base = os.path.realpath(cwd)
    p = os.path.realpath(os.path.join(base, ruta))
    if os.path.commonpath([base, p]) != base:
        raise PermissionError(f"ruta fuera de la carpeta de trabajo: {ruta}")
    return p


def ejecutar_herramienta(cwd: str, nombre: str, args: dict, permitidas: set) -> str:
    inv = {v["name"]: k for k, v in HERR.items()}
    if inv.get(nombre) not in permitidas:
        return f"ERROR: la herramienta {nombre} no está permitida en este turno"
    try:
        if nombre == "read_file":
            with open(_dentro(cwd, args["path"]), encoding="utf-8") as fh:
                lineas = fh.read().splitlines()
            o = max(0, int(args.get("offset") or 1) - 1)
            n = int(args.get("limit") or 2000)
            return "\n".join(f"{i + 1}\t{t}" for i, t in enumerate(lineas[o:o + n], start=o))[:120000]
        if nombre == "write_file":
            p = _dentro(cwd, args["path"])
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(args.get("content") or "")
            return "ok"
        if nombre == "edit_file":
            p = _dentro(cwd, args["path"])
            with open(p, encoding="utf-8") as fh:
                t = fh.read()
            n = t.count(args["old"])
            if n != 1:
                return f"ERROR: el texto a reemplazar aparece {n} veces (debe ser 1)"
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(t.replace(args["old"], args.get("new", ""), 1))
            return "ok"
        if nombre == "grep":
            rx = re.compile(args["pattern"])
            raiz = _dentro(cwd, args.get("path") or ".")
            archivos = [raiz] if os.path.isfile(raiz) else [os.path.join(d, f) for d, _s, fs in os.walk(raiz) for f in fs]
            out = []
            for f in archivos:
                try:
                    with open(f, encoding="utf-8") as fh:
                        for i, ln in enumerate(fh, 1):
                            if rx.search(ln):
                                out.append(f"{os.path.relpath(f, cwd)}:{i}:{ln.rstrip()[:400]}")
                except (OSError, UnicodeDecodeError):
                    continue
                if len(out) > 200:
                    break
            return "\n".join(out) or "(sin coincidencias)"
    except PermissionError as e:
        return f"ERROR: {e}"
    except (OSError, KeyError, re.error, ValueError) as e:
        return f"ERROR: {e}"
    return "ERROR: herramienta desconocida"


# ----------------------------------------------------------------------------- HTTP
def _post(cuerpo: dict, clave: str, timeout: float, _http=None) -> dict:
    if _http is not None:
        return _http(cuerpo)
    req = urllib.request.Request(URL, data=json.dumps(cuerpo).encode("utf-8"), method="POST",
                                 headers={"Authorization": f"Bearer {clave}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        det = e.read().decode("utf-8", "replace")[:500]
        if e.code == 401:
            raise ClaudeSinSesion(f"La clave de OpenAI no es válida o venció. Revísala en Ajustes > Cerebro. {det}")
        if e.code == 429:
            raise ClaudeLimiteUso(f"Se alcanzó el límite o el saldo de tu cuenta de OpenAI. {det}")
        if e.code >= 500:
            raise ClaudeSobrecarga(f"El servicio de OpenAI falló ({e.code}). Reintenta. {det}")
        if e.code in (400, 404) and "previous_response" in det:
            from ..sesion_claude import SesionPerdida
            raise SesionPerdida(f"La conversación de OpenAI ya no existe: {det[:200]}")
        raise ErrorClaude(f"OpenAI devolvió un error {e.code}: {det}")
    except TimeoutError as e:
        raise ClaudeTimeout(f"OpenAI no respondió en {timeout:.0f} s.") from e
    except urllib.error.URLError as e:
        raise ClaudeSobrecarga(f"No hay conexión con OpenAI: {e}") from e


def _texto(resp: dict) -> str:
    if resp.get("output_text"):
        return resp["output_text"]
    partes = []
    for it in resp.get("output") or []:
        if it.get("type") == "message":
            partes += [c.get("text") or "" for c in it.get("content") or [] if c.get("type") in ("output_text", "text")]
    return "".join(partes)


def _llamadas(resp: dict) -> list[dict]:
    return [it for it in resp.get("output") or [] if it.get("type") == "function_call"]


def _precio(modelo: str, u: dict) -> float:
    try:
        from . import _leer, ruta_global
        pr = (_leer(ruta_global()).get("precios") or {}).get(modelo)
        if not pr:
            return 0.0
        return round((u["entrada"] * pr[0] + u["cache_lectura"] * pr[1] + u["salida"] * pr[2]) / 1e6, 6)
    except Exception:
        return 0.0


class ProveedorOpenAI(Proveedor):
    id = "openai"

    def _modelo(self, modelo):
        from . import config_global
        return modelo or config_global()["modelos"].get("openai") or os.environ.get("DEVEYES_MODELO_OPENAI") or MODELO_DEFECTO

    def _clave(self) -> str:
        k = leer_clave()
        if not k:
            raise ClaudeNoInstalado("Falta la clave de la API de OpenAI. Agrégala en Ajustes > Cerebro.")
        return k

    def _bucle(self, cuerpo: dict, cwd: str | None, permitidas: set, timeout: float, _http=None) -> tuple[dict, dict, int]:
        clave = "" if _http else self._clave()
        uso = {"entrada": 0, "salida": 0, "cache_lectura": 0, "cache_escritura": 0, "razonamiento": 0}
        ultimo_ctx = 0
        resp = None
        for vuelta in range(MAX_VUELTAS):
            resp = _post(cuerpo, clave, timeout, _http)
            u = resp.get("usage") or {}
            cache = int((u.get("input_tokens_details") or {}).get("cached_tokens") or 0)
            uso["entrada"] += max(0, int(u.get("input_tokens") or 0) - cache)
            uso["cache_lectura"] += cache
            uso["salida"] += int(u.get("output_tokens") or 0)
            uso["razonamiento"] += int((u.get("output_tokens_details") or {}).get("reasoning_tokens") or 0)
            ultimo_ctx = int(u.get("input_tokens") or 0)
            calls = _llamadas(resp)
            if not calls or cwd is None:
                return resp, {**uso, "_ctx": ultimo_ctx}, vuelta + 1
            salidas = []
            for c in calls:
                try:
                    args = json.loads(c.get("arguments") or "{}")
                except ValueError:
                    args = {}
                salidas.append({"type": "function_call_output", "call_id": c.get("call_id"),
                                "output": ejecutar_herramienta(cwd, c.get("name"), args, permitidas)})
            cuerpo = {**{k: v for k, v in cuerpo.items() if k != "input"}, "previous_response_id": resp.get("id"),
                      "input": salidas}
        return resp, {**uso, "_ctx": ultimo_ctx}, MAX_VUELTAS

    def turno(self, prompt: str, *, session_id: str | None, nueva: bool, cwd: str, sistema: str | None = None,
              modelo: str | None = None, esfuerzo: str | None = None, herramientas: list[str] | None = None,
              bifurcar: bool = False, timeout: float = 300.0, etiqueta: str = "", costo_previo: float = 0.0,
              _http=None) -> dict:
        os.makedirs(cwd, exist_ok=True)
        modelo = self._modelo(modelo)
        permitidas = set(herramientas or [])
        cuerpo = {"model": modelo, "input": prompt, "store": True,
                  "instructions": (sistema or "") + ("\n\nTus herramientas de archivos se llaman read_file, "
                                                     "write_file, edit_file y grep (equivalen a Read, Write, Edit y "
                                                     "Grep) y solo ven tu carpeta de trabajo." if permitidas else "")}
        if permitidas:
            cuerpo["tools"] = [HERR[h] for h in ("Read", "Write", "Edit", "Grep") if h in permitidas]
        if esfuerzo:
            cuerpo["reasoning"] = {"effort": esfuerzo}
        if not nueva and session_id:   # bifurcar también funciona: encadenar al mismo id crea otra rama
            cuerpo["previous_response_id"] = session_id
        t0 = time.perf_counter()
        resp, uso, vueltas = self._bucle(cuerpo, cwd, permitidas, timeout, _http)
        ctx = uso.pop("_ctx")
        dur = round(time.perf_counter() - t0, 2)
        costo = _precio(modelo, uso)
        _registrar({"ts": _dt.datetime.now().isoformat(timespec="seconds"), "etiqueta": etiqueta, "proveedor": self.id,
                    "modelo": resp.get("model") or modelo, "costo_usd": costo, "uso": uso, "duracion_s": dur,
                    "turnos": vueltas, "ok": True, "sesion": resp.get("id"), "contexto": ctx})
        return {"texto": _texto(resp), "session_id": resp.get("id"), "modelo": resp.get("model") or modelo, "uso": uso,
                "costo_usd": costo, "costo_sesion": round(costo_previo + costo, 6), "duracion_s": dur,
                "turnos": vueltas, "contexto": ctx, "denegados": [], "proveedor": self.id}

    def ejecutar(self, prompt: str, *, archivos_adjuntos: list[str] | None = None, schema: dict | None = None,
                 modelo: str | None = None, sistema: str | None = None, esfuerzo: str | None = None,
                 timeout: float = 300.0, reintentos_json: int = 1, etiqueta: str = "", esperar_json: bool = True,
                 schema_en_cli: bool = False, presupuesto_usd: float | None = None, _http=None) -> dict:
        modelo = self._modelo(modelo)
        imgs = []
        for a in archivos_adjuntos or []:
            mt = mimetypes.guess_type(a)[0] or "image/png"
            with open(a, "rb") as fh:
                imgs.append({"type": "input_image", "image_url": f"data:{mt};base64,"
                                                                 + base64.b64encode(fh.read()).decode()})
        instr = (sistema or "") + (("\nResponde SOLO con JSON que cumpla este esquema:\n"
                                    + json.dumps(schema, ensure_ascii=False, separators=(",", ":"))[:20000]) if schema else "")

        def llamar(p):
            entrada = [{"role": "user", "content": [{"type": "input_text", "text": p}] + imgs}] if imgs else p
            cuerpo = {"model": modelo, "input": entrada, "instructions": instr, "store": False}
            if esfuerzo:
                cuerpo["reasoning"] = {"effort": esfuerzo}
            t0 = time.perf_counter()
            resp, uso, _v = self._bucle(cuerpo, None, set(), timeout, _http)
            uso.pop("_ctx", None)
            dur = round(time.perf_counter() - t0, 2)
            costo = _precio(modelo, uso)
            _registrar({"ts": _dt.datetime.now().isoformat(timespec="seconds"), "etiqueta": etiqueta,
                        "proveedor": self.id, "modelo": modelo, "costo_usd": costo, "uso": uso, "duracion_s": dur,
                        "ok": True})
            return {"texto": _texto(resp), "modelo": resp.get("model") or modelo, "uso": uso, "costo_usd": costo,
                    "duracion_s": dur}
        r = validar_o_reintentar(llamar, prompt, schema, esperar_json, reintentos_json)
        r["proveedor"] = self.id
        return r

    def estado(self) -> dict:
        k = leer_clave()
        return {"instalado": True, "sesion": bool(k), "version": None, "ruta": URL,
                "detalle": ("Clave configurada" + (" (variable OPENAI_API_KEY)" if os.environ.get("OPENAI_API_KEY") else ""))
                if k else "Falta la clave de la API de OpenAI", "modelo": self._modelo(None),
                "ayuda": "Crea una clave en platform.openai.com > API keys y pégala en Ajustes > Cerebro (se cobra por uso).",
                "doc": "https://developers.openai.com/api/docs/guides/conversation-state"}
