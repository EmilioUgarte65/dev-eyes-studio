# -*- coding: utf-8 -*-
"""Movimiento: motor propio de código a video, con vista previa instantánea.

    from videostudio import movimiento as mov
    pieza = mov.sugerir("Lanzamos Luma, la app que ordena tu día. Agenda, pagos y recordatorios")
    mov.validar(pieza)                       # [] = todo bien
    html = mov.previa_html(pieza)            # una sola página, sin red: se reproduce al instante
    jpg = mov.previa_imagen(pieza)           # guion gráfico con tiempos
    mov.renderizar(pieza, "video.mp4")       # MP4 final con música y efectos originales
"""
from __future__ import annotations

from .catalogo import CATALOGO, TRANSICIONES, estilos
from .pieza import ASPECTOS, FORMATO, PiezaError, duracion, normalizar, sugerir, validar

VERSION = "1.0.0"


def previa_html(pieza: dict | None, base_dir: str | None = None) -> str:
    """Página HTML única que reproduce la pieza en vivo (sin red, sin eval, sin almacenamiento).

    Con `pieza=None` devuelve la plantilla para MCP Apps: se presenta con `ui/initialize` y dibuja la pieza que llegue en
    `ui/notifications/tool-result` (`structuredContent.pieza` o `_meta.pieza`, ya pasada por `normalizar`)."""
    from . import paquete
    return paquete.html_previa(normalizar(pieza, base_dir) if pieza is not None else None)


def previa_imagen(pieza: dict, n: int = 8, *, base_dir: str | None = None, max_kb: int = 200) -> bytes:
    """Guion gráfico en JPEG (n momentos con su tiempo)."""
    from . import salida
    return salida.hoja(pieza, base_dir=base_dir, n=max(1, min(24, int(n))), max_kb=max_kb)


def previa_video(pieza: dict, salida: str | None = None, *, base_dir: str | None = None, progreso=None, sonido: bool = False) -> str:
    """MP4 de borrador a 360p (ruta)."""
    from . import salida as s
    return s.video_previo(pieza, salida, base_dir=base_dir, progreso=progreso, sonido=sonido)


def renderizar(pieza: dict, salida: str, modo: str = "alta", progreso=None, **op) -> dict:
    """MP4 final con música y efectos. Ver `salida.renderizar`."""
    from . import salida as s
    return s.renderizar(pieza, salida, modo, progreso, **op)


def calentar() -> None:
    from . import salida
    salida.calentar()


def cerrar() -> None:
    from . import salida
    salida.cerrar()


def prompt_para_ia() -> str:
    """Instrucciones cortas (≤ 900 tokens) para que una IA escriba buenas piezas."""
    est = "\n".join(f"- {k}: {v['cuando']}" for k, v in CATALOGO.items())
    return f"""Escribe videos como JSON «{FORMATO}». Ejemplo completo:
{{"aspecto":"9:16","estilo":"producto","marca":{{"nombre":"Luma","color":"#6C4DFF","color2":"#FF7AB6"}},"escenas":[
{{"titulo":"Tu día, *en orden*","sub":"Sin mensajes perdidos"}},
{{"tipo":"imagen","titulo":"Todo en una pantalla","imagen":"captura.png"}},
{{"titulo":"Así de fácil","items":["Agenda","Cobra","Recuerda"]}},
{{"valor":87,"sufijo":"%","etiqueta":"menos citas perdidas"}},
{{"tipo":"cierre","titulo":"Empieza hoy","cta":"luma.app"}}]}}

Escenas (el tipo se deduce): titulo · lista (items 1-6) · numero (valor, prefijo, sufijo, etiqueta) · grafica (datos [["Ene",12],…] 2-12; grafica barras|linea) · imagen (ruta) · cita (cita, autor) · cierre (titulo, cta, logo de marca). Opcionales: antetitulo, sub, dur, estilo, transicion, acento "#hex", energia 0-1.5. Aspecto: 9:16, 1:1, 16:9, 4:5. Música y efectos se hacen solos.

Estilos:
{est}
Transiciones (cada estilo ya trae): {', '.join(TRANSICIONES)}.

Reglas:
1. La primera escena es gancho y portada: 2-6 palabras, *una* con asteriscos (acento).
2. Una idea por escena; títulos ≤ 8 palabras, renglones ≤ 4; concreto, sin relleno.
3. 8-15 s para redes, ≤ 30 s para explicar. Deja «dur» vacío: se calcula por lectura.
4. 4-7 escenas: gancho, promesa, prueba (número, gráfica o captura), cierre.
5. Un estilo por pieza; cambia en una escena solo para un golpe dramático.
6. Colores y capturas reales. Nunca inventes cifras, clientes ni testimonios.
7. Termina en cierre: marca + acción de 1-3 palabras. Español correcto, con acentos y ¿¡.
8. Enseña la vista previa antes de renderizar."""


__all__ = ["estilos", "validar", "normalizar", "previa_html", "previa_imagen", "previa_video", "renderizar", "sugerir", "prompt_para_ia",
           "calentar", "cerrar", "duracion", "PiezaError", "FORMATO", "ASPECTOS", "VERSION"]
