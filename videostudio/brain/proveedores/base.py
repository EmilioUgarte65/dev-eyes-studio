# -*- coding: utf-8 -*-
"""Interfaz común de los proveedores del cerebro y utilidades compartidas."""
from __future__ import annotations

import time

from ..cli_claude import (ClaudeRespuestaInvalida, ErrorClaude, _registrar, errores_schema,  # noqa: F401
                          extraer_json)


class ProveedorNoDisponible(ErrorClaude):
    """El proveedor elegido no está instalado o no tiene sesión/clave."""


class Proveedor:
    """Misma forma para todos:

    turno(prompt, *, session_id, nueva, cwd, sistema=None, modelo=None, esfuerzo=None, herramientas=None,
          bifurcar=False, timeout=300, etiqueta="", costo_previo=0.0) -> {"texto", "session_id", "modelo", "uso",
          "costo_usd", "costo_sesion", "duracion_s", "turnos", "contexto", "denegados", "proveedor"}
        Sesión PERSISTENTE (una conversación por proyecto). Si el proveedor no deja elegir el id, devuelve el suyo
        en "session_id" (el chat lo guarda). Herramientas (Read, Write, Edit, Grep) acotadas a `cwd`.
        Lanza SesionPerdida (de brain.sesion_claude) si la sesión ya no existe.
    ejecutar(prompt, *, archivos_adjuntos=None, schema=None, modelo=None, sistema=None, esfuerzo=None,
             timeout=300, reintentos_json=1, etiqueta="", esperar_json=True) -> como brain.ejecutar_claude
    estado() -> {"instalado", "sesion", "version", "ruta", "detalle", "ayuda"}
    probar(modelo=None) -> {"ok", "texto", "modelo", "uso", "duracion_s", "error"?}
    """
    id = "base"
    elige_id = False        # True si se puede fijar el id de la sesión al crearla (Claude)
    bifurca = False         # True si puede copiar una sesión (proyecto duplicado)

    def turno(self, prompt: str, **kw) -> dict:   # pragma: no cover - interfaz
        raise NotImplementedError

    def ejecutar(self, prompt: str, **kw) -> dict:   # pragma: no cover - interfaz
        raise NotImplementedError

    def estado(self) -> dict:   # pragma: no cover - interfaz
        raise NotImplementedError

    def probar(self, modelo: str | None = None) -> dict:
        t0 = time.perf_counter()
        try:
            r = self.ejecutar("Responde solo: OK", modelo=modelo, esperar_json=False, timeout=120,
                              etiqueta=f"probar|{self.id}", sistema="Responde exactamente lo que se te pide.")
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": str(e)[:400], "duracion_s": round(time.perf_counter() - t0, 2)}
        return {"ok": "ok" in (r.get("texto") or "").lower(), "texto": (r.get("texto") or "")[:200],
                "modelo": r.get("modelo"), "uso": r.get("uso"), "duracion_s": r.get("duracion_s")}


def validar_o_reintentar(llamar, prompt: str, schema: dict | None, esperar_json: bool, reintentos: int) -> dict:
    """Bucle común de ejecutar(): llama, extrae el JSON, valida con el schema y, si falla, 1 reintento CORTO (solo
    la respuesta mala y los errores). `llamar(prompt) -> {"texto", "modelo", "uso", "costo_usd", "duracion_s"}`."""
    tot = {"entrada": 0, "salida": 0, "cache_lectura": 0, "cache_escritura": 0, "razonamiento": 0}
    costo, dur, intentos = 0.0, 0.0, 0
    actual = prompt
    while True:
        intentos += 1
        r = llamar(actual)
        for k in tot:
            tot[k] += (r.get("uso") or {}).get(k, 0) or 0
        costo += float(r.get("costo_usd") or 0)
        dur += float(r.get("duracion_s") or 0)
        texto = r.get("texto") or ""
        base = {"texto": texto, "modelo": r.get("modelo"), "costo_usd": round(costo, 6), "uso": tot,
                "duracion_s": round(dur, 2), "intentos": intentos}
        if not esperar_json:
            return {"json": None, **base, "errores_validacion": []}
        try:
            dato = extraer_json(texto)
            errores = errores_schema(dato, schema)
        except ValueError as e:
            dato, errores = None, [str(e)]
        if not errores:
            return {"json": dato, **base, "errores_validacion": []}
        if intentos > reintentos:
            raise ClaudeRespuestaInvalida("La IA respondió, pero el JSON no es válido después de reintentar:\n- "
                                          + "\n- ".join(errores))
        actual = ("Tu respuesta anterior no es JSON válido o no cumple el esquema.\nErrores:\n- " + "\n- ".join(errores)
                  + "\n\nRespuesta anterior:\n" + texto[:60000] + "\n\nDevuelve SOLO el JSON corregido completo.")
