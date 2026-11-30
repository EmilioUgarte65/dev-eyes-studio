# -*- coding: utf-8 -*-
"""Modelo neutro de la línea de tiempo exportada (independiente del formato de salida).

Todos los tiempos de la línea de tiempo están en CUADROS de la secuencia (enteros, a `Linea.fps`).
Un clip guarda su rango VISIBLE [inicio, fin) y el segundo del medio que se ve en `inicio` (`fuente_s`).
Las transiciones se guardan aparte con su punto de corte; cada escritor calcula los "handles" (media extra
antes o después del rango visible) con `bordes()`.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field


@dataclass(eq=False)
class Medio:
    ruta: str                     # ruta absoluta
    tipo: str                     # video | audio | imagen
    nombre: str = ""
    ancho: int = 0
    alto: int = 0
    fps: float = 0.0
    dur_s: float = 0.0            # 0 en imágenes fijas
    tiene_video: bool = False
    tiene_audio: bool = False
    canales: int = 0
    sr: int = 0
    alfa: bool = False

    def __post_init__(self):
        if not self.nombre:
            self.nombre = os.path.basename(self.ruta)


@dataclass(eq=False)
class Clip:
    nombre: str
    medio: Medio
    inicio: int                   # cuadro de la secuencia donde empieza a verse
    fin: int                      # cuadro (exclusivo) donde deja de verse
    fuente_s: float = 0.0         # segundo del medio que se ve en `inicio`
    vel: float = 1.0              # velocidad constante (1 = normal)
    activo: bool = True
    escala: float = 100.0         # escala uniforme en % (Premiere, Movimiento > Escala) sobre el tamaño nativo
    escala_fit: float = 1.0       # factor sobre el ajuste "fit" (FCPXML / Resolve)
    nivel_db: float = 0.0         # audio
    rol: str = ""                 # horneada | cruda | referencia | overlay | capa | musica | sfx | voz | original
    notas: str = ""

    @property
    def dur(self) -> int:
        return self.fin - self.inicio

    def fuente_en(self, cuadro: float, fps: int) -> float:
        """Segundo del medio que corresponde al cuadro `cuadro` de la secuencia (incluye handles)."""
        return self.fuente_s + (cuadro - self.inicio) / fps * self.vel


@dataclass
class Transicion:
    inicio: int                   # primer cuadro de la transición
    dur: int                      # cuadros
    corte: int                    # punto de edición (fin del clip saliente = inicio del entrante)
    tipo: str                     # disolver | negro | blanco | audio
    alineacion: str = "center"    # center | start-black | end-black
    nombre: str = ""              # nombre original en el plan

    @property
    def fin(self) -> int:
        return self.inicio + self.dur


@dataclass
class Pista:
    nombre: str
    tipo: str                     # video | audio
    clips: list = field(default_factory=list)
    transiciones: list = field(default_factory=list)
    canales: int = 2              # audio: 1 o 2
    nota: str = ""

    def ordenar(self):
        self.clips.sort(key=lambda c: c.inicio)
        self.transiciones.sort(key=lambda t: t.corte)


@dataclass
class Marcador:
    cuadro: int
    nombre: str
    comentario: str = ""
    tipo: str = ""                # compas | beat | seccion | grupo | transicion | aviso


@dataclass
class Linea:
    nombre: str
    W: int
    H: int
    fps: int
    total: int                    # cuadros
    video: list = field(default_factory=list)     # de abajo hacia arriba (V1 primero)
    audio: list = field(default_factory=list)     # A1 primero
    marcadores: list = field(default_factory=list)
    textos: list = field(default_factory=list)    # dicts para textos.csv / .srt
    notas: list = field(default_factory=list)     # avisos para el LEEME
    info: dict = field(default_factory=dict)

    def pistas(self):
        return list(self.video) + list(self.audio)


def bordes(pista: Pista) -> dict:
    """{id(clip): (handle_izq, handle_der, trans_cabeza, trans_cola)} en cuadros, según las transiciones."""
    out = {id(c): [0, 0, None, None] for c in pista.clips}
    por_fin = {}
    por_ini = {}
    for c in pista.clips:
        por_fin.setdefault(c.fin, c)
        por_ini.setdefault(c.inicio, c)
    for t in pista.transiciones:
        sal = por_fin.get(t.corte) if t.alineacion != "start-black" else None
        ent = por_ini.get(t.corte) if t.alineacion != "end-black" else None
        if sal is not None:
            out[id(sal)][1] = max(0, t.fin - t.corte)
            out[id(sal)][3] = t
        if ent is not None:
            out[id(ent)][0] = max(0, t.corte - t.inicio)
            out[id(ent)][2] = t
    return {k: tuple(v) for k, v in out.items()}


def elementos_ordenados(pista: Pista) -> list:
    """Clips y transiciones intercalados en orden de tiempo (la transición va entre sus dos clips)."""
    items = [(c.inicio, 1, c) for c in pista.clips]
    for t in pista.transiciones:
        # entre el saliente (fin == corte) y el entrante (inicio == corte): clave (corte, 0)
        items.append((t.corte, 0, t))
    items.sort(key=lambda x: (x[0], x[1]))
    return [x[2] for x in items]
