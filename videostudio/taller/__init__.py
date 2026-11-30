# -*- coding: utf-8 -*-
"""Taller de creación de Dev-eyes Studio (paquete S2, ronda 2): el cerebro crea CUALQUIER elemento que el video
necesite (efecto, transición, fondo, filtro Python, gráfico HTML, sonido o pieza) y queda en la biblioteca como
código, versionado e inmutable. Extiende `videostudio.plugins` (formato `defx/2`, superconjunto de `defx/1`).

Ciclo (docs/taller.md): borrador en `<proyecto>/ia/taller/<id>/` → autor (sesión Claude aparte, solo esa carpeta)
→ validar (estático) → probar (tira sobre cuadros de referencia con medidas) → criticar (P) → informe → otra ronda
(≤ 3, misma sesión) → promover a la biblioteca personal si puntaje ≥ 7.5 sin problemas graves.

    from videostudio import taller
    eid = taller.crear_borrador("proyectos/X", {"id": "barras_monedas", "tipo": "grafico", "origen": "usuario",
                                                "pedido": "Gráfica de barras de ventas que crecen con monedas"})
    r = taller.autor("proyectos/X", eid)                  # {"ok", "ref": "usr.barras_monedas@1.0.0", ...}
    el = taller.resolver("usr.barras_monedas@1.0.0", "proyectos/X")
    el.tipo, el.carpeta, taller.huella(el.ref)            # 'grafico', '...\\1.0.0', 'sha256...'
    taller.catalogo_llm()                                 # texto para el prompt del plan
    taller.expandir_pieza({"id": "p", "elemento": "de.pieza_golpe_titulo@1.0.0", "t_in": 2.0,
                           "params": {"texto": "¡YA!"}}, ctx)   # {"graficos", "luz", "sonidos"}

Seguridad (§4.4): el autor solo recibe pedido.json (texto del cerebro, validado), el contrato y los ejemplos; el
texto que muestra el video viaja como parámetros de dato; Python con lista blanca de AST + proceso `python -I` en
Job Object + audit hook + tiempos máximos (`taller.sandbox_py`); GLSL sin directivas ni texturas y bucles ≤ 64;
HTML con chequeo estático propio + el de S1; sonido y pieza solo JSON declarativo.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

FORMATO = "defx/2"
VERSION = "1.0"
PUNTAJE_MIN = 7.5


@dataclass
class Elemento:
    """Un elemento INSTALADO (los borradores no se resuelven: nunca van a un render final)."""
    ref: str
    id: str
    version: str
    tipo: str
    motor: str
    manifest: dict
    carpeta: str
    origen: str = "personal"
    huella: str = ""
    codigo: str | None = None
    avisos: list = field(default_factory=list)

    @property
    def plano(self) -> str | None:
        return self.manifest.get("plano")

    @property
    def eventos_sonido(self) -> list:
        return list(self.manifest.get("eventos_sonido") or [])

    @property
    def parametros(self) -> list:
        return list(self.manifest.get("parametros") or [])

    def archivo(self, nombre: str) -> str:
        """Ruta de un archivo propio (sin carpetas)."""
        if os.path.basename(nombre) != nombre:
            raise ValueError("nombre de archivo sin carpetas")
        return os.path.join(self.carpeta, nombre)

    def json(self) -> dict | None:
        """Contenido de receta.json (sonido) o pieza.json (pieza)."""
        if self.motor in ("audio", "pieza") and self.codigo:
            return json.loads(self.codigo)
        return None

    def params(self, dados: dict | None = None, donde: str = "") -> dict:
        """Parámetros resueltos con defectos (lanza PluginError con mensaje claro)."""
        from videostudio.plugins import params as P
        return P.resolver(self.manifest, dados or {}, donde or self.ref)


from .biblioteca import TallerError, buscar, catalogo_llm, huella, promover, resolver, validar_uso  # noqa: E402
from .borrador import PedidoError, crear_borrador, dir_borrador, validar_pedido  # noqa: E402,F401
from .pieza import expandir_pieza  # noqa: E402
from .prueba import probar  # noqa: E402
from .validar import validar  # noqa: E402
from . import sandbox_py  # noqa: E402,F401


def autor(carpeta_proyecto: str, id: str, *, rondas: int = 3, llamar=None, progreso=None, **kw) -> dict:
    """Bucle autor → validar → probar → criticar (≤ rondas) → promover. Detalle y parámetros en taller/bucle.py
    (llamar=autor falso, criticar=crítico falso, llamar_critico, modelo, esfuerzo, timeout, prueba_kw...)."""
    from .bucle import autor as _autor
    return _autor(carpeta_proyecto, id, rondas=rondas, llamar=llamar, progreso=progreso, **kw)


def render_capa(ref_o_elemento, params: dict | None, *, W: int, H: int, fps: int, dur: float, salida: str,
                golpes=(), **kw) -> dict:
    """Capa de un elemento instalado: `fondo` (GLSL → MP4 opaco) o `grafico` (S1 → deveyes-capa/1 FFV1 con alfa)."""
    el = resolver(ref_o_elemento) if isinstance(ref_o_elemento, str) else ref_o_elemento
    if el.tipo == "fondo":
        from .glsl import render_capa as _rc
        return _rc(el, params, W=W, H=H, fps=fps, dur=dur, salida=salida, golpes=golpes)
    if el.tipo == "grafico":
        from videostudio import escenas
        return escenas.render(el.carpeta, el.params(params), W=W, H=H, fps=fps, dur=dur, salida=salida, **kw)
    raise TallerError(f"'{el.ref}' es un {el.tipo}: no se renderiza como capa")


def sonido_wav(ref_o_elemento, carpeta: str, *, semilla=0) -> dict:
    """WAV de un elemento `sonido` instalado (cacheado por receta + semilla) → {ruta, dur, ancla, ...} (para M)."""
    from .sonido import en_carpeta
    el = resolver(ref_o_elemento) if isinstance(ref_o_elemento, str) else ref_o_elemento
    if el.tipo != "sonido":
        raise TallerError(f"'{el.ref}' es un {el.tipo}, no un sonido")
    return en_carpeta(el, carpeta, semilla=semilla)


__all__ = ["FORMATO", "PUNTAJE_MIN", "Elemento", "TallerError", "PedidoError", "crear_borrador", "autor", "validar",
           "probar", "promover", "buscar", "catalogo_llm", "resolver", "huella", "validar_uso", "expandir_pieza",
           "sandbox_py", "render_capa", "sonido_wav", "dir_borrador", "validar_pedido"]
