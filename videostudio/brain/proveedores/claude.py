# -*- coding: utf-8 -*-
"""Claude Code CLI (licencia del usuario): envuelve brain.sesion_claude.turno_sesion y brain.ejecutar_claude."""
from __future__ import annotations

from .base import Proveedor


class ProveedorClaude(Proveedor):
    id = "claude"
    elige_id = True
    bifurca = True

    def turno(self, prompt: str, **kw) -> dict:
        from ..sesion_claude import turno_sesion
        r = turno_sesion(prompt, **kw)
        r["proveedor"] = self.id
        return r

    def ejecutar(self, prompt: str, **kw) -> dict:
        from ..cli_claude import ejecutar_claude
        r = ejecutar_claude(prompt, **kw)
        r["proveedor"] = self.id
        return r

    def estado(self) -> dict:
        try:
            from videostudio.ajustes.claude_cli import estado
            e = estado()
            s = e.get("sesion") or {}
            return {"instalado": bool(e.get("ruta") and e.get("version")),
                    "sesion": bool(s.get("credenciales") or s.get("token_entorno") or s.get("api_key")),
                    "version": e.get("version"), "ruta": e.get("ruta"), "detalle": e.get("resumen", ""),
                    "semaforo": e.get("semaforo"), "ayuda": "Ajustes > Claude Code"}
        except Exception:
            from ..cli_claude import localizar_claude
            try:
                return {"instalado": True, "sesion": None, "ruta": localizar_claude(), "detalle": "",
                        "ayuda": "Ajustes > Claude Code"}
            except Exception as e:  # noqa: BLE001
                return {"instalado": False, "sesion": False, "detalle": str(e)[:300], "ayuda": "Ajustes > Claude Code"}
