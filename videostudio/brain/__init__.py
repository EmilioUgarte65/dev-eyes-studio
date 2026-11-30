"""Cerebro de Dev-eyes Studio: planes de edición con Claude Code CLI (licencia del usuario, sin API).

    from videostudio.brain import generar_plan, ajustar_plan, ejecutar_claude
"""
from .cli_claude import (ClaudeLimiteUso, ClaudeNoInstalado, ClaudePresupuesto, ClaudeRespuestaInvalida,
                         ClaudeSinSesion, ClaudeSobrecarga, ClaudeTimeout, ErrorClaude, ejecutar_claude,
                         extraer_json, localizar_claude, ruta_log)
from .planificador import (aplicar_patch, ajustar_plan, construir_prompt_ajuste, construir_prompt_plan,
                           generar_plan)

__all__ = ["ejecutar_claude", "generar_plan", "ajustar_plan", "aplicar_patch", "construir_prompt_plan",
           "construir_prompt_ajuste", "localizar_claude", "extraer_json", "ruta_log", "ErrorClaude",
           "ClaudeNoInstalado", "ClaudeSinSesion", "ClaudeLimiteUso", "ClaudeTimeout", "ClaudeSobrecarga",
           "ClaudePresupuesto", "ClaudeRespuestaInvalida"]
