# -*- coding: utf-8 -*-
"""Motor de escenas HTML/three.js (paquete S1): renderiza un elemento `html` del Taller a una capa con alfa.

Un elemento es una carpeta con `escena.js` (módulo ES con `iniciar/dibujar(t)/rapidos/eventos/cajas`, ver
docs/escenas.md) y, opcionales, `manifest.json`, `escena.html` y archivos propios (PNG, SVG, TTF, GLB). El render
abre la escena en Edge headless (Playwright, perfil temporal, red bloqueada), dibuja cada cuadro a 2× en la página,
lo baja premultiplicado a 1× en un shader y lo sube en binario a un servidor local; ffmpeg lo guarda como FFV1
`bgra` (alfa recto) en `.mkv` junto con el manifiesto `deveyes-capa/1` (cajas, eventos, huella).

    from videostudio import escenas
    errores = escenas.validar_elemento("assets/plugins/de.texto_slam/1.0.0")
    capa = escenas.render("assets/plugins/de.texto_slam/1.0.0", {"texto": "HOLA"}, W=1080, H=1920, fps=30,
                          dur=2.0, salida="cache/escenas/slam_ab12")
    capa["archivo"], capa["n"], capa["eventos"]
"""
from __future__ import annotations

FORMATO_CAPA = "deveyes-capa/1"


class EscenaError(RuntimeError):
    """Error del motor de escenas (mensaje en español, listo para mostrar)."""


def disponible() -> bool:
    """True si hay navegador (Edge/Chrome) y Playwright para renderizar escenas."""
    from .navegador import disponible as _d
    return _d()


def validar_elemento(carpeta: str) -> list[str]:
    """Chequeo estático de la carpeta de un elemento `html` (§4.4 del contrato). Lista vacía = válido."""
    from .seguridad import validar_elemento as _v
    return _v(carpeta)


def render(carpeta: str, params: dict | None, *, W: int, H: int, fps: float, dur: float, desde: float = 0.0,
           salida: str, supermuestreo: int = 2, trabajadores: int | None = None, progreso=None, **opciones) -> dict:
    """Renderiza el elemento a `salida` (carpeta con `capa.mkv` + `capa.json`, o ruta `.mkv`). → `deveyes-capa/1`.

    Cuadro n = t local `desde + n/fps`; el elemento siempre ve `ctx.dur = dur`. Opciones extra (`**opciones`):
    `hasta` (fin de la ventana, s; por defecto `dur`), `semilla`, `vista_previa` (supermuestreo 1× y sin subcuadros),
    `recursos` ({nombre: ruta}), `base_dir` (rutas relativas de parámetros `imagen`), `gpu` ("auto"|"gpu"|
    "swiftshader"), `desenfoque` (False = sin subcuadros), `obturador` (fracción de cuadro, 0.8), `timeout` (s),
    `cache` (False = rehacer aunque la huella coincida), `puerto`, `modo` ("lienzo"|"dom", si no se declara)."""
    from .motor import render as _r
    return _r(carpeta, params, W=W, H=H, fps=fps, dur=dur, desde=desde, salida=salida, supermuestreo=supermuestreo,
              trabajadores=trabajadores, progreso=progreso, **opciones)


def eventos(carpeta: str, params: dict | None, *, W: int, H: int, dur: float, **opciones) -> list[dict]:
    """Eventos del elemento (`[{t, tipo, fuerza, caja?}]`, t local en s) sin dibujar cuadros: para SFX y luz."""
    from .motor import eventos as _e
    return _e(carpeta, params, W=W, H=H, dur=dur, **opciones)


def huella(carpeta: str, params: dict | None, *, W: int, H: int, fps: float, dur: float, desde: float = 0.0,
           supermuestreo: int = 2, **opciones) -> str:
    """sha256 de todo lo que define los píxeles de la capa (código del elemento, motor, parámetros, recursos, medidas,
    ventana, supermuestreo, desenfoque, semilla), sin abrir el navegador: para claves de caché (N). Es la misma
    `huella` que trae el manifiesto que devuelve `render` con los mismos argumentos."""
    from .motor import huella as _h
    return _h(carpeta, params, W=W, H=H, fps=fps, dur=dur, desde=desde, supermuestreo=supermuestreo, **opciones)


__all__ = ["FORMATO_CAPA", "EscenaError", "disponible", "validar_elemento", "render", "eventos", "huella"]
