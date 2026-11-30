# -*- coding: utf-8 -*-
"""Chat con la IA: UNA conversación persistente de Claude Code por proyecto (entrevista, plan, ajustes, dudas).

La conversación vive en <proyecto>/chat.json y en la sesión del CLI (id en chat.json["sesion"]). Ver
docs/uso-app.md §3.1.

    from videostudio.chat import Chat, registrar_evento
    registrar_evento(proyecto, "medio_actualizado", "A (video «gameplay.mp4»): rol fondo; nota «solo de fondo»")

`registrar_evento` NO llama a Claude: deja el evento pendiente y se antepone al siguiente mensaje del usuario
(se ve discreto en el chat, salvo oculto=True).
"""
from .conversacion import (ACCIONES, Chat, construir_prompt, formatear_plan, normalizar_brief,  # noqa: F401
                           resumir_edicion)

ICONOS = {"edicion": "✎", "medio_actualizado": "📎", "adjunto": "📎", "render": "✓", "exportar": "⇪",
          "deshacer": "↶"}


def registrar_evento(proyecto, tipo: str, texto: str, clave: str | None = None, oculto: bool = False) -> dict | None:
    """Registra un evento de la app en la conversación del proyecto (sin llamar a Claude).

    proyecto: pipeline.Proyecto o la ruta de su carpeta. tipo: "medio_actualizado", "adjunto", "edicion",
    "render", "exportar", "deshacer"... (cambia el ícono). clave: si ya hay un evento PENDIENTE con la misma clave
    se reemplaza en vez de acumularse (útil para cambios seguidos del mismo medio, p. ej. clave="medio:A").
    Nunca lanza excepciones: devuelve None si algo falla."""
    try:
        if isinstance(proyecto, str):
            from videostudio.pipeline.proyecto import Proyecto
            proyecto = Proyecto(proyecto)
        return Chat(proyecto).agregar_evento(texto, clave=clave, oculto=oculto, icono=ICONOS.get(tipo, "•"),
                                             tipo=tipo)
    except Exception:
        return None
