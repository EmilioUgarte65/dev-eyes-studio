# -*- coding: utf-8 -*-
"""Música original sintetizada en la rejilla del montaje (la música sigue al video, no al revés).

    from videostudio.musica_original import generar_musica
    r = generar_musica("audio/musica.wav", duracion=14.5, estilo="juego", golpes=[0, 3.2, 7.5, 12])
    r["bpm"], r["beats"], r["compases"], r["golpes"], r["lufs"], r["pico_dbtp"], r["beats_json"]

Qué hace:
1. **Rejilla:** si no le das `bpm`, prueba los tempos del rango del estilo (pasos de 0.05) y elige el que deja los
   golpes sobre la rejilla de octavos (o de 16avos con castigo), lo más cerca del tempo natural del estilo.
2. **Golpes:** en cada tiempo de `golpes` (cortes) pone un impacto del estilo (acorde + bombo + sub + platillo…)
   EXACTO en la muestra. La batería del groove se calla ±60 ms alrededor (sin flams).
3. **Subidas:** el/los golpe(s) principal(es) llevan un riser que termina EXACTO en el golpe (y redoble si el estilo lo
   usa). Los cortes con hueco largo llevan un platillo al revés corto.
4. **Secciones:** salen de los golpes (gancho, medio, build antes del principal, drop después, firma, cierre) o de
   `secciones`. La energía de cada sección decide qué instrumentos suenan. Música de principio a fin, sin huecos.
5. **Final:** golpe final corto y caída natural a silencio. Nunca campanas, coros, fanfarrias ni latidos.
6. **Mezcla interna:** reverb sintética, bombeo ligero desde el bombo, pegamento suave, LUFS al objetivo y
   limitador con anticipación (pico real < −1 dBTP).
Escribe `<salida>.beats.json` (mismo esquema que el análisis de música de VideoStudio) para cortar sobre ella.
"""
from __future__ import annotations

import hashlib
import json
import math
import os

import numpy as np

from . import dsp
from . import estilos as E
from .dsp import SR
from .instrumentos import Sinte, acorde

VERSION = 1
ENERGIA = {"intro": 0.55, "build": 0.72, "drop": 1.0, "break": 0.42, "medio": 0.78, "outro": 0.6}
TIPOS_SECCION = tuple(ENERGIA)
FINALES = ("corto", "seco", "fundido")


# ====================================================================== rejilla
class Rejilla:
    """Rejilla musical: `fase` es un tiempo fuerte (inicio de compás); índices negativos = antes de `fase`."""

    def __init__(self, bpm: float, fase: float = 0.0, bpc: int = 4):
        self.bpm = float(bpm)
        self.spb = 60.0 / self.bpm
        self.fase = float(fase)
        self.bpc = int(bpc)
        self.compas = self.spb * self.bpc

    def pasos(self, t0: float, t1: float, div: int = 4) -> list[tuple[float, int]]:
        """[(t, i)] puntos a 1/div de tiempo en [t0, t1); i = índice absoluto (i % (4*div) = posición en el compás)."""
        paso = self.spb / div
        k0 = math.ceil((t0 - self.fase) / paso - 1e-7)
        k1 = math.ceil((t1 - self.fase) / paso - 1e-7)
        return [(self.fase + k * paso, k) for k in range(k0, k1)]

    def beats(self, dur: float) -> list[float]:
        return [t for t, _ in self.pasos(0.0, dur, 1)]

    def compases(self, dur: float) -> list[float]:
        return [t for t, k in self.pasos(0.0, dur, 1) if k % self.bpc == 0]

    def a_beats(self, seg: float) -> float:
        return seg / self.spb


def elegir_rejilla(golpes_t, rango: tuple, bpm: float | None = None, paso: float = 0.05, *,
                   fase: float | None = None, exactos=()) -> tuple[Rejilla, float]:
    """Elige tempo y fase para que los golpes caigan en la rejilla. Regresa (rejilla, error máximo en s).

    `fase` (aditivo, ronda 2): fija un tiempo fuerte (inicio de compás) en ese segundo (la entrada de la música).
    `exactos`: segundos que deben caer EXACTO en un tiempo (no en un octavo), p. ej. el golpe final; con `fase` y un
    solo exacto el tempo se ajusta para que caiga a la muestra. Sin estos dos, el resultado es el de siempre."""
    lo, hi, pref = rango
    G = np.array(sorted(float(g) for g in golpes_t), dtype=np.float64)
    if fase is not None or len(exactos):
        return _rejilla_anclada(G, rango, bpm, paso, fase, [float(x) for x in exactos])
    if bpm:
        cands = np.array([float(bpm)])
    else:
        cands = np.arange(lo, hi + 1e-9, paso)
    if G.size == 0 or (G.size == 1 and G[0] < 0.05):
        b = float(bpm or pref)
        return Rejilla(b, 0.0), 0.0
    spb = 60.0 / cands
    fases = [("cero", np.zeros_like(cands))]
    pos = G[G > 0.05]
    if pos.size and not np.any(G < 0.05):
        fases.append(("primer", np.mod(pos[0], spb * 4)))
    mejor = None
    for nombre, fase in fases:
        rel = G[None, :] - fase[:, None]
        e8 = np.abs(rel - np.round(rel / (spb[:, None] / 2)) * (spb[:, None] / 2))
        e16 = np.abs(rel - np.round(rel / (spb[:, None] / 4)) * (spb[:, None] / 4)) + 0.003
        err = np.minimum(e8, e16).max(axis=1)
        costo = err + 0.0004 * np.abs(cands - pref) + (0.002 if nombre == "primer" else 0.0)
        j = int(np.argmin(costo))
        if mejor is None or costo[j] < mejor[0]:
            mejor = (float(costo[j]), float(cands[j]), float(fase[j]), float(err[j]))
    _, b, f, e = mejor
    return Rejilla(round(b, 3), f), e


def _rejilla_anclada(G: np.ndarray, rango: tuple, bpm: float | None, paso: float, fase: float | None,
                     exactos: list[float]) -> tuple[Rejilla, float]:
    """Rejilla con un tiempo fuerte fijo (`fase`) y tiempos que deben caer exacto en un beat (`exactos`)."""
    lo, hi, pref = rango
    f0 = float(fase) if fase is not None else 0.0
    cands = np.array([float(bpm)]) if bpm else np.arange(lo, hi + 1e-9, paso)
    spb = 60.0 / cands
    X = np.array(exactos, dtype=np.float64)
    otros = np.array([g for g in G if not np.any(np.abs(X - g) < 1e-6) and abs(g - f0) > 1e-6], dtype=np.float64)
    costo = 0.0004 * np.abs(cands - pref)
    if X.size:
        rel = (X[None, :] - f0) / spb[:, None]
        ex = np.abs(rel - np.round(rel)) * spb[:, None]
        costo = costo + 4.0 * ex.max(axis=1)
        # mejor si el golpe final cae en un tiempo fuerte (compases enteros desde la entrada)
        costo = costo + 0.002 * (np.mod(np.round(rel[:, -1]), 4) != 0)
    if otros.size:
        rel = otros[None, :] - f0
        e8 = np.abs(rel - np.round(rel / (spb[:, None] / 2)) * (spb[:, None] / 2))
        e16 = np.abs(rel - np.round(rel / (spb[:, None] / 4)) * (spb[:, None] / 4)) + 0.003
        costo = costo + np.minimum(e8, e16).max(axis=1)
    j = int(np.argmin(costo))
    b = float(cands[j])
    if X.size == 1 and not bpm and X[0] - f0 > 0.2:
        n = max(1, int(round((X[0] - f0) / (60.0 / b))))
        b_exacto = 60.0 * n / (X[0] - f0)
        if lo - 0.5 <= b_exacto <= hi + 0.5:
            b = b_exacto
    rej = Rejilla(b, f0)
    todos = np.concatenate([X, otros])
    e = 0.0
    if todos.size:
        rel = todos - f0
        e = float(np.max(np.minimum(np.abs(rel - np.round(rel / (rej.spb / 2)) * (rej.spb / 2)),
                                    np.abs(rel - np.round(rel / (rej.spb / 4)) * (rej.spb / 4)))))
    return rej, e


# ====================================================================== buses y arreglo
class Bus:
    def __init__(self, n: int):
        self.n = n
        self.x = np.zeros((n, 2))

    def poner(self, t: float, s: np.ndarray, vol: float = 1.0, pan: float = 0.0, i0: int | None = None):
        if s is None or vol == 0:
            return
        if s.ndim == 1:
            s = dsp.pan(s, pan)
        elif pan:
            s = s * np.array([min(1.0, 1.0 - pan), min(1.0, 1.0 + pan)])
        i0 = int(round(t * SR)) if i0 is None else i0
        if i0 < 0:
            s = s[-i0:]
            i0 = 0
        m = min(s.shape[0], self.n - i0)
        if m > 0:
            self.x[i0:i0 + m] += s[:m] * vol


class Arreglo:
    """Estado del arreglo: rejilla, buses, golpes y ayudantes que usan los estilos (`estilos.py`)."""

    def __init__(self, dur: float, estilo: dict, rej: Rejilla, rng: np.random.Generator, golpes: list,
                 voz_tramos=None):
        self.dur = dur
        self.N = int(round(dur * SR))
        self.st = estilo
        self.rej = rej
        self.rng = rng
        self.s = Sinte(rng)
        self.golpes = golpes
        self.golpes_t = [g["t"] for g in golpes]
        self.voz = [(float(a), float(b)) for a, b in (voz_tramos or [])]
        self.bat, self.mus, self.rev, self.sub, self.sube, self.imp = (Bus(self.N) for _ in range(6))
        self.bombos: list[tuple[float, float]] = []
        self.risers: list[list[float]] = []
        self._var: dict = {}
        self.final_t: float | None = None
        self.redobles: list[tuple[float, float]] = []
        self._motivo = None
        self._acido = None

    # ------------------------------------------------------------ utilidades
    def var(self, clave: str, fabrica, n: int = 4) -> np.ndarray:
        """Una de `n` variantes pre-renderizadas (para que no suene a ametralladora), elegida con la semilla."""
        if clave not in self._var:
            self._var[clave] = [fabrica() for _ in range(n)]
        lista = self._var[clave]
        return lista[int(self.rng.integers(len(lista)))]

    def flam(self, t: float, margen: float = 0.045) -> bool:
        """¿Hay un golpe CERCA pero no encima de `t`? (una nota ahí sonaría a flam: se omite)."""
        return any(0.001 < abs(t - g) < margen for g in self.golpes_t)

    def libre(self, t: float, margen: float = 0.06) -> bool:
        return all(abs(t - g) > margen for g in self.golpes_t) and (self.final_t is None or t < self.final_t - 0.03)

    def sin_voz(self, t0: float, t1: float, margen: float = 0.12) -> bool:
        return all(t1 <= a - margen or t0 >= b + margen for a, b in self.voz)

    def acorde_en(self, t: float) -> str:
        if self.final_t is not None and t >= self.final_t - 1e-6:
            return self.st["final"]
        prog = self.st["progresion"]
        largo = self.st["beats_por_acorde"] * self.rej.spb
        k = math.floor((t - self.rej.fase) / largo + 1e-7)
        return prog[k % len(prog)]

    def tramos_acorde(self, t0: float, t1: float) -> list[tuple[float, float, str]]:
        largo = self.st["beats_por_acorde"] * self.rej.spb
        out, t = [], t0
        while t < t1 - 1e-6:
            k = math.floor((t - self.rej.fase) / largo + 1e-7)
            fin = min(t1, self.rej.fase + (k + 1) * largo)
            out.append((t, fin, self.acorde_en(t)))
            t = fin
        return out

    # ------------------------------------------------------------ batería
    def golpe_bateria(self, inst: str, t: float, v: float):
        s = self.s
        tipo = self.st.get("bombo", "juego")
        if inst in ("bombo", "tarola", "tarola_grande", "palmas", "taiko", "taiko_agudo", "taiko_medio", "tom") \
                and not self.libre(t):
            return
        if self.final_t is not None and t >= self.final_t - 0.03:
            return
        if inst in ("tarola", "tarola_grande", "palmas") and any(a - 0.02 <= t < b for a, b in self.redobles):
            return
        if self.flam(t):   # charles/shaker/aro pegados a un golpe lo emborronan
            return
        if inst == "bombo":
            self.bat.poner(t, self.var("bombo_" + tipo, lambda: s.bombo(tipo)), v)
            self.bombos.append((t, v))
        elif inst == "tarola":
            x = self.var("tarola", s.tarola)
            self.bat.poner(t, x, v)
            self.rev.poner(t, x, v * 0.25)
        elif inst == "tarola_grande":
            x = self.var("tarola_g", lambda: s.tarola(True))
            self.bat.poner(t, x, v)
            self.rev.poner(t, x, v * 0.45)
        elif inst == "palmas":
            x = self.var("palmas", s.palmas)
            self.bat.poner(t, x, v, pan=0.05)
            self.rev.poner(t, x, v * 0.3)
        elif inst == "charles":
            self.bat.poner(t, self.var("charles", s.charles, 6), v, pan=0.35)
        elif inst == "charles_abierto":
            self.bat.poner(t, self.var("charles_a", lambda: s.charles(True)), v, pan=-0.2)
        elif inst == "shaker":
            self.bat.poner(t, self.var("shaker", s.shaker, 6), v, pan=-0.35)
        elif inst == "aro":
            x = self.var("aro", s.aro)
            self.bat.poner(t, x, v, pan=0.15)
            self.rev.poner(t, x, v * 0.25)
        elif inst in ("taiko", "taiko_agudo", "taiko_medio", "tom"):
            f0, largo, p = {"taiko": (72, 0.9, 0.0), "taiko_agudo": (118, 0.4, -0.25), "taiko_medio": (96, 0.4, 0.25),
                            "tom": (140, 0.35, 0.3)}[inst]
            x = self.var(inst, lambda: s.taiko(f0, largo))
            self.bat.poner(t, x, v, pan=p)
            self.rev.poner(t, x, v * 0.2)
        else:  # pragma: no cover - error de programación en un estilo
            raise ValueError(inst)

    def bateria(self, patron: dict, t0: float, t1: float, vol: float = 1.0):
        """`patron` = {instrumento: (pasos de 16avo en el compás, volumen)} o con volumen por paso {paso: v}."""
        for t, k in self.rej.pasos(t0, t1, 4):
            p = k % 16
            for inst, (pasos, v) in patron.items():
                if isinstance(pasos, dict):
                    if p in pasos:
                        self.golpe_bateria(inst, t, pasos[p] * v * vol)
                elif p in pasos:
                    self.golpe_bateria(inst, t, v * vol)

    def redoble(self, t0: float, t1: float, v: float = 1.0, inst: str = "tarola"):
        t = t0
        total = max(1e-6, t1 - t0)
        while t < t1 - 1e-4:
            kk = (t - t0) / total
            paso = self.rej.spb / 4 if kk < 0.5 else self.rej.spb / 8
            if self.libre(t, 0.03):
                x = self.var("tarola", self.s.tarola) if inst == "tarola" else self.var("palmas", self.s.palmas)
                self.bat.poner(t, x, (0.25 + 0.55 * kk) * v, pan=-0.1)
            t += paso

    # ------------------------------------------------------------ armonía
    def bajo(self, patron: str, t0: float, t1: float, vol: float = 1.0):
        st = self.st
        tipo = st.get("tipo_bajo", "sierra")
        for a, b, nombre in self.tramos_acorde(t0, t1):
            ac = acorde(nombre)
            raiz = ac["bajo"]
            if patron == "sub":
                self.mus.poner(a, self.s.bajo(raiz, max(0.05, b - a - 0.03), "sub"), 0.42 * vol)
                continue
            if patron == "acido":
                pat = self._patron_acido()
                for t, k in self.rej.pasos(a, b, 4):
                    toca, acc, octv = pat[k % 16]
                    if toca and self.libre(t, 0.02):
                        d = self.rej.spb / 4 * 0.8
                        x = self.var(f"acido_{raiz}_{octv}_{acc}",
                                     lambda: self.s.bajo(raiz + 12 * octv, d, "acido", acento=acc), 2)
                        self.mus.poner(t, x, 0.3 * vol * (0.8 + 0.3 * acc))
                continue
            for t, k in self.rej.pasos(a, b, 2):
                if self.flam(t):
                    continue
                p8 = k % 8
                if patron == "ocho":
                    m = raiz + (12 if p8 % 2 == 1 else 0)
                    self.mus.poner(t, self._nota_bajo(m, self.rej.spb / 2 + 0.05, tipo), 0.34 * vol)
                elif patron == "largo":
                    self.mus.poner(t, self._nota_bajo(raiz, self.rej.spb / 2 + 0.05, tipo, 0.6), 0.36 * vol)
                elif patron == "offbeat":
                    if p8 % 2 == 1:
                        self.mus.poner(t, self._nota_bajo(raiz, self.rej.spb / 2 * 0.8, tipo), 0.4 * vol)
                elif patron == "raiz_quinta":
                    if p8 % 2 == 0:
                        m = raiz if p8 in (0, 4) else (ac["quinta"] if p8 == 2 else raiz + 12)
                        self.mus.poner(t, self._nota_bajo(m, self.rej.spb * 0.85, "pluck"), 0.42 * vol)
                    elif p8 == 7:
                        self.mus.poner(t, self._nota_bajo(raiz + 12, self.rej.spb * 0.4, "pluck"), 0.3 * vol)

    def _nota_bajo(self, m: int, dur: float, tipo: str, acento: float = 1.0) -> np.ndarray:
        return self.var(f"bajo_{m}_{dur:.4f}_{tipo}_{acento}", lambda: self.s.bajo(m, dur, tipo, acento=acento), 2)

    def _patron_acido(self):
        if self._acido is None:
            r = self.rng
            pat = []
            for i in range(16):
                toca = i % 4 == 0 or r.random() < 0.6
                pat.append((toca, float(r.random() < 0.3) if i % 4 else 1.0, int(r.random() < 0.18)))
            self._acido = pat
        return self._acido

    def ostinato(self, t0: float, t1: float, v: float = 1.0, oct: int = 0):
        patron = (0, 0, 2, 0, 3, 0, 2, 1, 0, 0, 2, 0, 3, 2, 1, 2)
        paso = self.rej.spb / 4
        for t, k in self.rej.pasos(t0, t1, 4):
            if self.final_t is not None and t >= self.final_t - 0.01:
                break
            if self.flam(t):
                continue
            notas = acorde(self.acorde_en(t))["ostinato"]
            m = notas[patron[k % 16]] + 12 * oct
            acento = 1.0 if k % 4 == 0 else 0.72
            x = self.var(f"ost_{m}_{acento}_{paso:.4f}", lambda: self.s.supersierra(
                m, paso * 0.55, voces=5, det=0.1, fc=2200 + 900 * acento, q=0.7, a=0.003, d=0.05, s=0.45, r=0.03), 3)
            self.mus.poner(t, x, 0.085 * v * acento)
            self.rev.poner(t, x, 0.05 * v)

    def metal_acorde(self, t: float, dur: float, v: float = 1.0, grande: bool = False, nombre: str | None = None):
        nombre = nombre or self.acorde_en(t)
        x = self.var(f"metal_{nombre}_{dur:.4f}_{grande}",
                     lambda: self.s.metal(acorde(nombre)["metal"], dur, grande=grande), 1)
        self.mus.poner(t, x, 0.16 * v)
        self.rev.poner(t, x, 0.09 * v)

    def arpegio(self, t0: float, t1: float, v: float = 1.0, div: int = 4, inst: str = "pluck",
                figura=(0, 1, 2, 3, 2, 1, 0, 1), oct: int = 0):
        paso = self.rej.spb / div
        for t, k in self.rej.pasos(t0, t1, div):
            if self.flam(t):
                continue
            ac = acorde(self.acorde_en(t))
            notas = ac["ostinato"]
            m = notas[figura[k % len(figura)] % len(notas)] + 12 * oct
            if inst == "pluck":
                x = self.var(f"pluck_{m}_{paso:.4f}", lambda: self.s.pluck(m, paso * 0.9, brillo=0.9, caida=0.12), 2)
                vol = 0.16
            elif inst == "chip":
                x = self.var(f"chip_{m}_{paso:.4f}", lambda: self.s.chip(m + 12, paso * 0.7), 1)
                vol = 0.05
            else:  # marimba
                x = self.var(f"marimba_{m}_{paso:.4f}", lambda: self.s.marimba(m + 12, paso * 0.95), 2)
                vol = 0.16
            acento = 1.0 if k % div == 0 else 0.78
            p = 0.3 * math.sin(k * 0.9)
            self.mus.poner(t, x, vol * v * acento, pan=p)
            self.rev.poner(t, x, vol * v * 0.5, pan=p)

    def pad(self, t0: float, t1: float, v: float = 1.0, fc: float = 1500):
        for a, b, nombre in self.tramos_acorde(t0, t1):
            x = self.s.pad(acorde(nombre)["voces"], max(0.1, b - a - 0.05), fc=fc)
            self.mus.poner(a, x, 0.06 * v)
            self.rev.poner(a, x, 0.05 * v)

    def acordes_ritmicos(self, t0: float, t1: float, pasos16, v: float = 1.0, inst: str = "pluck", dur16: float = 1.0):
        for t, k in self.rej.pasos(t0, t1, 4):
            if k % 16 not in pasos16 or not self.libre(t, 0.02):
                continue
            nombre = self.acorde_en(t)
            notas = acorde(nombre)["voces"]
            dur = self.rej.spb / 4 * dur16
            clave = f"{inst}_{nombre}_{dur:.4f}"
            if inst == "pluck":
                x = self.var(clave, lambda: sum(self.s.pluck(m + 12, dur, brillo=0.7, caida=0.09) for m in notas), 2)
                self.mus.poner(t, x, 0.1 * v, pan=-0.2)
                self.rev.poner(t, x, 0.06 * v)
            elif inst == "teclas":
                x = self.var(clave, lambda: sum(self.s.teclas(m, dur) for m in notas), 2)
                self.mus.poner(t, x, 0.1 * v, pan=0.15)
                self.rev.poner(t, x, 0.08 * v)
            else:  # stab
                x = self.var(clave, lambda: self.s.stab(notas, min(dur, 0.2), brillo=0.8), 2)
                self.mus.poner(t, x, 0.085 * v)
                self.rev.poner(t, x, 0.07 * v)

    # ------------------------------------------------------------ melodía (solo donde no hay voz)
    def _motivo_2c(self):
        if self._motivo is None:
            plantillas = [
                [(0, 2), (2, 1), (3, 1), (4, 2), (6, 2), (8, 2), (10, 1), (11, 1), (12, 4)],
                [(0, 1), (1, 1), (2, 2), (4, 1), (5, 1), (6, 2), (8, 3), (11, 1), (12, 2), (14, 2)],
                [(0, 3), (3, 1), (4, 2), (6, 2), (8, 3), (11, 1), (12, 4)],
                [(0, 2), (2, 2), (4, 1), (5, 1), (6, 2), (8, 2), (10, 2), (12, 2), (14, 2)],
            ]
            ritmo = plantillas[int(self.rng.integers(len(plantillas)))]
            g, grados = 2, []
            for _ in ritmo:
                grados.append(g)
                g = int(np.clip(g + self.rng.choice([-1, -1, 1, 1, 2, -2, 0]), 0, 4))
            grados[-1] = 0 if self.rng.random() < 0.6 else 2
            self._motivo = list(zip([p for p, _ in ritmo], [d for _, d in ritmo], grados))
        return self._motivo

    def melodia(self, t0: float, t1: float, inst: str = "lead_sierra", v: float = 1.0, octava: int = 72):
        ocho = self.rej.spb / 2
        largo = 2 * self.rej.compas
        k0 = math.floor((t0 - self.rej.fase) / largo)
        k1 = math.ceil((t1 - self.rej.fase) / largo)
        for kb in range(k0, k1):
            base = self.rej.fase + kb * largo
            for p, d, gr in self._motivo_2c():
                t = base + p * ocho
                dur = d * ocho * 0.9
                if t < t0 - 1e-6 or t + dur > t1 or not self.sin_voz(t, t + dur) or not self.libre(t, 0.04):
                    continue
                ac = acorde(self.acorde_en(t))
                tonos = sorted({(ac["raiz"] + i) % 12 for i in ac["intervalos"][:3]})
                escala = []
                for o in (0, 12):
                    escala += [octava - (octava % 12) + o + c for c in tonos]
                m = escala[min(gr, len(escala) - 1)]
                if inst == "lead_metal":
                    x = self.s.lead_metal(m, dur)
                    vol = 0.2
                elif inst == "marimba":
                    x = self.s.marimba(m + 12, dur)
                    vol = 0.2
                elif inst == "pluck":
                    x = self.s.pluck(m, dur, brillo=0.6, caida=0.25)
                    vol = 0.14
                else:
                    x = self.s.lead_sierra(m, dur)
                    vol = 0.07
                self.mus.poner(t, x, vol * v)
                self.rev.poner(t, x, vol * v * 0.6)

    # ------------------------------------------------------------ subidas e impactos genéricos
    def subida(self, t_golpe: float, dur: float, v: float = 1.0, f0: float = 300, f1: float = 7000, tono: bool = True):
        """Riser cuyo ÚLTIMO sample cae justo antes de la muestra del golpe."""
        i_fin = int(round(t_golpe * SR))
        n = int(round(dur * SR))
        if n < SR // 10:
            return
        x = self.s.subida(n / SR, f0, f1, tono)[:n]
        self.sube.poner(0, x, 0.55 * v, i0=i_fin - x.shape[0])
        self.risers.append([round((i_fin - x.shape[0]) / SR, 3), round(t_golpe, 3)])

    def platillo_reves(self, t_golpe: float, dur: float, v: float = 1.0):
        i_fin = int(round(t_golpe * SR))
        x = self.s.platillo_al_reves(dur)
        self.sube.poner(0, x, 0.5 * v, i0=i_fin - x.shape[0])

    def boom(self, t: float, v: float = 1.0, largo: float = 1.2):
        self.sub.poner(t, self.var(f"boom_{largo}", lambda: self.s.boom(largo), 1), 0.85 * v)

    def bombo_golpe(self, t: float, v: float = 1.0):
        tipo = self.st.get("bombo", "juego")
        self.bat.poner(t, self.var("bombo_" + tipo, lambda: self.s.bombo(tipo)), v)
        self.bombos.append((t, v))

    def platillo(self, t: float, v: float = 1.0, largo: float = 1.5, oscuro: bool = False):
        x = self.var(f"platillo_{largo}_{oscuro}", lambda: self.s.platillo(largo, oscuro), 2)
        self.bat.poner(t, x, 0.8 * v)
        self.rev.poner(t, x, 0.3 * v)


# ====================================================================== golpes, final y secciones
def _normalizar_golpes(golpes, dur: float) -> tuple[list[dict], list[str]]:
    out, avisos = [], []
    for g in golpes or ():
        if isinstance(g, dict):
            t = float(g.get("t", g.get("tiempo")))
            d = {"t": t, "tipo": str(g.get("tipo", "corte")), "fuerza": float(g.get("fuerza", 1.0))}
        elif isinstance(g, (list, tuple)):
            d = {"t": float(g[0]), "tipo": "corte", "fuerza": float(g[1]) if len(g) > 1 else 1.0}
        else:
            d = {"t": float(g), "tipo": "corte", "fuerza": 1.0}
        if not (0.0 <= d["t"] < dur - 0.05):
            avisos.append(f"golpe en {d['t']:.3f} s fuera de la duración; se ignora")
            continue
        if d["tipo"] not in ("corte", "principal", "final"):
            avisos.append(f"golpe en {d['t']:.3f} s con tipo '{d['tipo']}' desconocido; se toma como corte")
            d["tipo"] = "corte"
        out.append(d)
    out.sort(key=lambda d: d["t"])
    limpios = []
    for d in out:
        if limpios and d["t"] - limpios[-1]["t"] < 0.01:
            limpios[-1]["fuerza"] = max(limpios[-1]["fuerza"], d["fuerza"])
            if d["tipo"] != "corte":
                limpios[-1]["tipo"] = d["tipo"]
            continue
        limpios.append(d)
    return limpios, avisos


def _elegir_final(golpes: list[dict], dur: float, rej: Rejilla, modo: str) -> tuple[float | None, dict | None]:
    """Golpe final: el último golpe pedido si queda cerca del final; si no, el último tiempo de la rejilla que deje
    una caída de ~0.8-1.5 s (de preferencia un tiempo fuerte)."""
    if modo == "fundido":
        return None, None
    marcado = [g for g in golpes if g["tipo"] == "final"]
    if marcado:
        return marcado[-1]["t"], marcado[-1]
    cola_min = 0.8 if modo == "corto" else 0.35
    if golpes:
        u = golpes[-1]
        if 0.3 <= dur - u["t"] <= 1.4 and u["t"] > 0.05:
            return u["t"], u
    ultimo = golpes[-1]["t"] if golpes else -1.0
    beats = [t for t, _ in rej.pasos(0.0, dur, 1)]
    cands = [t for t in beats if t <= dur - cola_min and t > ultimo + 0.35]
    if not cands:
        t = max(0.0, dur - cola_min)
        if t <= ultimo + 0.1:
            return None, None
        return t, None
    fuertes = [t for t in cands if abs(((t - rej.fase) / rej.spb) % rej.bpc) < 1e-3 and dur - t <= 1.45]
    return (fuertes[-1] if fuertes else cands[-1]), None


def _elegir_principales(golpes: list[dict], dur: float, final_t: float | None) -> list[float]:
    marcados = [g["t"] for g in golpes if g["tipo"] == "principal"]
    if marcados:
        return marcados
    cand = []
    prev = 0.0
    for g in golpes:
        t = g["t"]
        if t > 0.9 and (final_t is None or t < final_t - 1e-6) and t < dur - 0.8:
            cand.append(((t - prev) * (1 + 0.3 * t / dur), t))
        prev = t
    if not cand:
        return []
    cuantos = 1 if dur < 24 else max(1, int(round(dur / 14)))
    cand.sort(reverse=True)
    return sorted(t for _, t in cand[:cuantos])


def _secciones_auto(golpes: list[dict], dur: float, final_t: float | None, rej: Rejilla,
                    principales: list[float]) -> tuple[list[dict], list[float]]:
    """Secciones desde los golpes; si no hay golpes, una forma de frases de 4 compases con drops."""
    fin = final_t if final_t is not None else dur
    extra_principales: list[float] = []
    if not golpes:
        c = rej.compas
        if dur <= 8.5 or fin <= 2 * c:
            return [{"t0": 0.0, "t1": fin, "tipo": "drop", "energia": 0.88}], []
        if fin <= 26:
            t_drop = rej.fase + round((fin * 0.55 - rej.fase) / c) * c
            t_drop = min(max(t_drop, c), fin - c * 0.5)
            intro = min(2 * c, t_drop * 0.4)
            secs = [{"t0": 0.0, "t1": intro, "tipo": "intro", "energia": 0.6},
                    {"t0": intro, "t1": t_drop, "tipo": "build", "energia": 0.72},
                    {"t0": t_drop, "t1": fin, "tipo": "drop", "energia": 1.0}]
            return secs, [t_drop]
        forma = ["intro", "medio", "medio", "build", "drop", "drop", "break", "build", "drop", "drop"]
        frase = 4 * c
        secs, t, i = [], 0.0, 0
        while t < fin - 1e-6:
            tipo = forma[i] if i < len(forma) else forma[4 + (i - 4) % 6]
            t1 = min(fin, t + frase)
            if fin - t1 < frase * 0.5:
                t1 = fin
            if tipo == "drop" and secs and secs[-1]["tipo"] != "drop":
                extra_principales.append(t)
            secs.append({"t0": t, "t1": t1, "tipo": tipo, "energia": ENERGIA[tipo]})
            t, i = t1, i + 1
        if final_t is not None and secs[-1]["tipo"] == "build":
            extra_principales.append(final_t)   # el último build remata en el golpe final (con subida)
        return secs, extra_principales
    pts = [0.0] + [g["t"] for g in golpes if 0.05 < g["t"] < fin - 1e-6] + [fin]
    hay0 = any(g["t"] < 0.05 for g in golpes)
    secs = []
    for i in range(len(pts) - 1):
        a, b = pts[i], pts[i + 1]
        if b - a < 1e-3:
            continue
        if any(abs(a - p) < 1e-6 for p in principales):
            tipo, e = "drop", 1.0
        elif any(abs(b - p) < 1e-6 for p in principales):
            tipo, e = "build", 0.72
        elif i == 0:
            tipo, e = ("drop", 0.9) if hay0 else ("intro", 0.62)
        elif i == len(pts) - 2 and final_t is not None and len(pts) > 3:
            tipo, e = "outro", 0.62
        else:
            tipo, e = "medio", (0.74 if i % 2 else 0.84)
        secs.append({"t0": a, "t1": b, "tipo": tipo, "energia": e})
    return secs, []


def _secciones_usuario(secciones, dur: float, fin: float) -> list[dict]:
    out = []
    for s in secciones:
        if isinstance(s, dict):
            tipo = str(s.get("tipo", "medio"))
            t0, t1 = float(s["t0"]), float(s["t1"])
            e = s.get("energia")
        else:
            tipo, t0, t1 = str(s[0]), float(s[1]), float(s[2])
            e = s[3] if len(s) > 3 else None
        if tipo not in ENERGIA:
            raise ValueError(f"sección de tipo '{tipo}' desconocida (usa: {', '.join(TIPOS_SECCION)})")
        t0, t1 = max(0.0, t0), min(fin, t1)
        if t1 - t0 > 1e-3:
            out.append({"t0": t0, "t1": t1, "tipo": tipo, "energia": float(e) if e is not None else ENERGIA[tipo]})
    out.sort(key=lambda s: s["t0"])
    # sin huecos: cada sección llega hasta la siguiente; la primera empieza en 0 y la última llega al final
    if not out:
        return [{"t0": 0.0, "t1": fin, "tipo": "medio", "energia": ENERGIA["medio"]}]
    out[0]["t0"] = 0.0
    for a, b in zip(out, out[1:]):
        a["t1"] = b["t0"]
    out[-1]["t1"] = fin
    return [s for s in out if s["t1"] - s["t0"] > 1e-3]


# ====================================================================== render
def _bombeo(arr: Arreglo, profundidad: float) -> np.ndarray:
    env = np.zeros(arr.N)
    if profundidad <= 0 or not arr.bombos:
        return np.ones(arr.N)
    L = dsp.muestras(arr.rej.spb * 0.9)
    t = dsp.tiempo(L)
    forma = (1.0 - np.exp(-t / 0.003)) * np.exp(-t / (arr.rej.spb * 0.3))
    for tb, v in arr.bombos:
        i0 = int(round(tb * SR))
        m = min(L, arr.N - i0)
        if m > 0 and i0 >= 0:
            np.maximum(env[i0:i0 + m], forma[:m] * min(1.0, v), out=env[i0:i0 + m])
    return 1.0 - profundidad * np.clip(env, 0.0, 1.0)


def _eq(x: np.ndarray, eq: dict) -> np.ndarray:
    gg, ga = 10 ** (eq.get("graves_db", 0.0) / 20), 10 ** (eq.get("agudos_db", 0.0) / 20)

    def H(fr):   # pasaaltos de 28 Hz + repisas suaves (graves < 150 Hz, agudos > 5 kHz), fase cero
        with np.errstate(divide="ignore"):
            hp = 1.0 / np.sqrt(1.0 + (28.0 / np.maximum(fr, 1e-9)) ** 4)
        hp[fr <= 0] = 0.0
        rg = 1.0 / (1.0 + (fr / 150.0) ** 2)
        ra = 1.0 / (1.0 + (5000.0 / np.maximum(fr, 1e-9)) ** 2)
        return hp * (1.0 + (gg - 1.0) * rg) * (1.0 + (ga - 1.0) * ra)
    return dsp.aplicar_respuesta(x, H)


def _hueco_previo(arr: Arreglo) -> np.ndarray:
    """Ganancia del groove: se abre un huequito justo antes de cada golpe (así el golpe pega). Principal: −14 dB en
    90 ms; corte: −6 dB en 50 ms. Vuelve a 1 en la muestra del golpe (el impacto la tapa)."""
    g = np.ones(arr.N)
    for t in arr.golpes_t:
        if t < 0.06:
            continue
        principal = any(abs(t - p) < 1e-6 for p in getattr(arr, "principales", []))
        d, prof = (0.09, -14.0) if principal else (0.05, -6.0)
        i1 = int(round(t * SR))
        i0 = max(0, i1 - int(d * SR))
        if i1 <= i0:
            continue
        k = np.linspace(0.0, 1.0, i1 - i0) ** 1.5
        np.minimum(g[i0:i1], 10 ** (prof * k / 20), out=g[i0:i1])
    return g


def _mezcla_interna(arr: Arreglo, rng_sala: np.random.Generator, partes: dict | None = None) -> np.ndarray:
    """groove (batería + música + reverb, con bombeo, huecos previos y pegamento) + impactos + subidas.
    Si `partes` es un dict, ahí deja cada parte ya ecualizada (groove, impactos, subidas: suman el total)."""
    st = arr.st
    ir = dsp.respuesta_sala(rng_sala, rt=st["rt"])
    wet = dsp.convolucion(arr.rev.x, ir) * st["envio"]
    bomba = _bombeo(arr, st["bombeo"])
    g = {k: 10 ** (v / 20) for k, v in {"bat": 0.0, "mus": 0.0, "sub": 0.0, "sube": 0.0, "imp": 0.0,
                                        **st.get("mezcla", {})}.items()}
    groove = (arr.bat.x * (0.9 * g["bat"]) + (arr.mus.x + wet) * (bomba[:, None] * g["mus"])
              + arr.sub.x * (0.8 * g["sub"]))
    groove *= _hueco_previo(arr)[:, None]
    escala, groove = _pegamento(groove)
    imp = arr.imp.x * (0.5 * g["imp"] * escala * 1.2)
    sube = arr.sube.x * (0.75 * g["sube"] * escala * 1.2)
    eq = st.get("eq", {})
    if partes is not None:
        partes.update(groove=_eq(groove, eq), impactos=_eq(imp, eq), subidas=_eq(sube, eq))
        return partes["groove"] + partes["impactos"] + partes["subidas"]
    return _eq(groove + imp + sube, eq)


def _pegamento(x: np.ndarray) -> tuple[float, np.ndarray]:
    """Compresión suave + saturación (tanh). Regresa (escala aplicada antes del tanh, señal)."""
    pk = float(np.abs(x).max())
    if pk <= 1e-9:
        return 1.0, x
    escala = 0.9 / pk
    x = x * escala
    nivel = dsp.suavizar(np.abs(x).max(axis=1), 8.0)
    p90 = float(np.percentile(nivel, 90)) + 1e-9
    gr = 1.0 / (1.0 + np.maximum(0.0, nivel / p90 - 1.0) * 0.5)
    return escala, np.tanh(x * gr[:, None] * 1.2)


def _cierre(x: np.ndarray, modo: str, final_t: float | None, rej: Rejilla) -> np.ndarray:
    n = x.shape[0]
    t = dsp.tiempo(n)
    if modo == "seco" and final_t is not None:
        corte = final_t + 0.15
        g = np.clip((corte - t) / 0.025, 0.0, 1.0)
        x = x * g[:, None]
    elif modo == "fundido":
        f = max(2 * rej.spb, 1.2)
        g = np.clip((t[-1] - t) / f, 0.0, 1.0) ** 2
        x = x * g[:, None]
    f = min(0.25, n / SR / 4)
    g = np.clip((t[-1] - t) / f, 0.0, 1.0) ** 2
    return x * g[:, None]


def _semilla_int(semilla) -> int:
    if isinstance(semilla, (int, np.integer)):
        return int(semilla)
    return int(hashlib.sha1(str(semilla).encode("utf-8")).hexdigest()[:8], 16)


def _t_golpe(g) -> float:
    """Segundo de un golpe en cualquiera de sus formas (número, [t, fuerza] o {t})."""
    try:
        if isinstance(g, dict):
            return float(g.get("t", g.get("tiempo")))
        if isinstance(g, (list, tuple)):
            return float(g[0])
        return float(g)
    except (TypeError, ValueError):
        return float("nan")


def generar_musica(salida_wav: str, *, duracion: float, bpm: float | None = None, estilo: str = "energetica",
                   golpes=(), secciones=None, semilla=0, final: str = "corto", voz_tramos=None,
                   objetivo_lufs: float | None = -14.5, pico_dbfs: float = -1.6, stems: str | None = None,
                   entrada: float | None = None, golpe_final: float | None = None,
                   pre_entrada: str = "intro") -> dict:
    """Sintetiza la música original y escribe `salida_wav` (48 kHz estéreo, 16 bits, largo EXACTO) y
    `<salida sin .wav>.beats.json`.

    - `entrada` (ronda 2, aditivo): segundo donde ENTRA la música: ahí cae un tiempo fuerte EXACTO (la fase de la
      rejilla) con su impacto (y subida, si hay espacio). Antes suena el arranque (`pre_entrada="intro"`) o nada
      (`"silencio"`, sin subida).
    - `golpe_final` (ronda 2, aditivo): segundo EXACTO del golpe final; el tempo se ajusta para que caiga en un tiempo
      (de preferencia fuerte) y después viene la caída natural. Con `final="fundido"` se usa "corto".
    Sin `entrada` ni `golpe_final`, el resultado es idéntico al de antes.

    - `duracion`: segundos (el WAV dura exactamente round(duracion·48000) muestras).
    - `bpm`: tempo; None = el natural del estilo, ajustado para que los `golpes` caigan en la rejilla.
    - `estilo`: energetica | epica | juego | alegre | suave | tecno.
    - `golpes`: tiempos de corte (s) o dicts {t, tipo: corte|principal|final, fuerza}. Impacto EXACTO en cada uno.
    - `secciones`: None (automáticas) o [{t0, t1, tipo, energia?}] / [[tipo, t0, t1, energia?]] con
      tipo ∈ intro|build|drop|break|medio|outro.
    - `final`: 'corto' (golpe y caída natural, por defecto) | 'seco' (corte en seco tras el golpe) | 'fundido'.
    - `voz_tramos`: [(t0, t1)] donde habla la voz: la melodía no se pone ahí.
    - `stems`: carpeta opcional donde se escriben `groove.wav`, `impactos.wav` y `subidas.wav` (antes del limitador,
      con la misma ganancia que la mezcla menos `stems_atenuacion_db` para que ninguno sature; suman la mezcla).
    Regresa {ruta, beats_json, bpm, beats, compases, golpes, principales, final_t, secciones, risers, lufs,
    pico_dbtp, pico_dbfs, dur, estilo, semilla, avisos, error_rejilla_ms, reduccion_limitador_db, numba}
    (+ stems {groove, impactos, subidas} y stems_atenuacion_db si se pidió `stems`).
    """
    if estilo not in E.ESTILOS:
        alias = E.ALIAS.get(str(estilo).lower())
        if not alias:
            raise ValueError(f"estilo '{estilo}' desconocido (hay: {', '.join(E.ESTILOS)})")
        estilo = alias
    if final not in FINALES:
        raise ValueError(f"final '{final}' desconocido (hay: {', '.join(FINALES)})")
    duracion = float(duracion)
    if duracion < 0.5:
        raise ValueError("la duración mínima es 0.5 s")
    st = E.ESTILOS[estilo]
    semilla_i = _semilla_int(semilla)
    raiz = np.random.SeedSequence([semilla_i, 1109, list(E.ESTILOS).index(estilo)])
    rng_arr, rng_sala = (np.random.default_rng(s) for s in raiz.spawn(2))

    anclada = entrada is not None or golpe_final is not None
    if anclada:
        if pre_entrada not in ("intro", "silencio"):
            raise ValueError("pre_entrada: usa 'intro' o 'silencio'")
        golpes = list(golpes or ())
        if entrada is not None:
            entrada = float(entrada)
            if not 0.0 <= entrada < duracion - 0.5:
                raise ValueError(f"entrada {entrada:.3f} s fuera de la duración ({duracion:.3f} s)")
            golpes = [g for g in golpes if abs(_t_golpe(g) - entrada) > 0.01]
            tipo_e = "principal" if entrada >= 0.9 and pre_entrada == "intro" else "corte"
            golpes.append({"t": entrada, "tipo": tipo_e, "fuerza": 1.1})
        if golpe_final is not None:
            golpe_final = float(golpe_final)
            if not (entrada or 0.0) + 0.3 < golpe_final < duracion - 0.05:
                raise ValueError(f"golpe_final {golpe_final:.3f} s debe ir después de la entrada y antes del final")
            golpes = [g for g in golpes if abs(_t_golpe(g) - golpe_final) > 0.01 and _t_golpe(g) < golpe_final]
            golpes.append({"t": golpe_final, "tipo": "final", "fuerza": 1.15})
            if final == "fundido":
                final = "corto"
    gs, avisos = _normalizar_golpes(golpes, duracion)
    if anclada:
        rej, err = elegir_rejilla([g["t"] for g in gs], st["bpm"], bpm, fase=entrada,
                                  exactos=[golpe_final] if golpe_final is not None else ())
    else:
        rej, err = elegir_rejilla([g["t"] for g in gs], st["bpm"], bpm)
    final_t, g_final = _elegir_final(gs, duracion, rej, final)
    principales = _elegir_principales(gs, duracion, final_t)
    fin = final_t if final_t is not None else duracion
    if secciones:
        secs = _secciones_usuario(secciones, duracion, fin)
        if not principales:
            principales = [s["t0"] for s in secs if s["tipo"] == "drop" and s["t0"] > 0.5]
        extra = []
    else:
        secs, extra = _secciones_auto(gs, duracion, final_t, rej, principales)
    principales = sorted(set(principales) | set(extra))

    arr = Arreglo(duracion, st, rej, rng_arr, gs, voz_tramos)
    arr.golpes_t = sorted(set(arr.golpes_t) | set(principales) | ({final_t} if final_t is not None else set()))
    arr.final_t = final_t

    # 1) secciones (groove, armonía, melodía). Un build largo sube de energía en su segunda mitad.
    for s in secs:
        if s["tipo"] == "build" and st.get("redoble") and any(abs(s["t1"] - p) < 1e-6 for p in principales):
            r0 = max(s["t0"], s["t1"] - min(rej.compas, max(rej.spb, (s["t1"] - s["t0"]) * 0.5)))
            arr.redobles.append((r0, s["t1"]))
    for s in secs:
        largo = s["t1"] - s["t0"]
        if s["tipo"] == "build" and largo >= 2 * rej.compas:
            mitad = rej.fase + round((s["t0"] + largo / 2 - rej.fase) / rej.compas) * rej.compas
            if not (s["t0"] + rej.spb < mitad < s["t1"] - rej.spb):
                mitad = s["t0"] + largo / 2
            st["tocar"](arr, {**s, "t1": mitad})
            st["tocar"](arr, {**s, "t0": mitad, "energia": min(0.9, s["energia"] + 0.16)})
        else:
            st["tocar"](arr, s)
    for r0, r1 in arr.redobles:
        arr.redoble(r0, r1, 0.8, st.get("redoble_inst", "tarola"))
    # 2) subidas que terminan EXACTO en los golpes principales; platillo al revés antes de cortes con aire
    tiempos = sorted(set(arr.golpes_t))
    for i, t in enumerate(tiempos):
        prev = tiempos[i - 1] if i > 0 else 0.0
        hueco = t - prev
        if t < 0.3:
            continue
        if any(abs(t - p) < 1e-6 for p in principales):
            beats = max(1, min(2 * rej.bpc, int(round(rej.a_beats(hueco * 0.6)))))
            d = min(beats * rej.spb, hueco - 0.05)
            if d >= 0.2:
                st["riser"](arr, t, d)
        elif hueco >= 1.5 and st.get("reves", True) and t != final_t:
            arr.platillo_reves(t, min(rej.spb, 0.5), 0.35)
    # 3) impactos (cada corte) y golpe final, en su propio bus (no pasan por el pegamento: pegan encima del groove)
    fuerzas = {g["t"]: g["fuerza"] for g in gs}
    buses = (arr.bat, arr.mus, arr.sub)
    arr.bat = arr.mus = arr.sub = arr.imp
    for t in tiempos:
        es_final = final_t is not None and abs(t - final_t) < 1e-6
        es_principal = any(abs(t - p) < 1e-6 for p in principales)
        f = fuerzas.get(t, 1.0) * (1.15 if es_principal else (1.0 if t < 0.05 or es_final else 0.85))
        st["impacto"](arr, t, f, es_final)
        suave = st.get("chasquido", 0.5) < 0.4
        arr.imp.poner(t, arr.var(f"chasquido_{suave}", lambda: arr.s.chasquido(suave), 3), st.get("chasquido", 0.5) * f)
    arr.bat, arr.mus, arr.sub = buses
    arr.principales = principales

    partes = {} if stems else None
    total = _mezcla_interna(arr, rng_sala, partes)
    reduccion = 0.0
    ganancia = 1.0
    if objetivo_lufs is not None:
        L = dsp.lufs(total)
        if math.isfinite(L):
            ganancia = 10 ** ((objetivo_lufs - L) / 20)
            total = total * ganancia
    total, reduccion = dsp.limitar(total, pico_dbfs, pico_dbfs + 0.2)
    if reduccion > 6.0:   # demasiado apretado: se baja el nivel en vez de aplastar los golpes
        total = total * 10 ** (-(reduccion - 6.0) / 20)
        total, r2 = dsp.limitar(total, pico_dbfs, pico_dbfs + 0.2)
        avisos.append(f"el limitador iba a reducir {reduccion:.1f} dB; se bajó el nivel {reduccion - 6.0:.1f} dB")
        reduccion = 6.0 + r2
    total = _cierre(total, final, final_t, rej)
    total = total[: arr.N]
    if total.shape[0] < arr.N:
        total = np.concatenate([total, np.zeros((arr.N - total.shape[0], 2))])
    if anclada and entrada is not None and pre_entrada == "silencio" and entrada > 0.006:
        i_e = int(round(entrada * SR))   # nada antes de la entrada; 5 ms de rampa que termina justo en el golpe
        r = min(i_e, int(0.005 * SR))
        total[: i_e - r] = 0.0
        total[i_e - r:i_e] *= np.linspace(0.0, 1.0, r)[:, None]

    ruta = os.path.abspath(salida_wav)
    dsp.escribir_wav(ruta, total)
    L = dsp.lufs(total)
    tp = dsp.pico_dbtp(total)
    pk = dsp.pico_dbfs(total)

    todos_golpes = sorted(set(round(t, 4) for t in arr.golpes_t))
    beats = [round(t, 4) for t in rej.beats(duracion)]
    compases = [round(t, 4) for t in rej.compases(duracion)]
    secs_out = [{"t0": round(s["t0"], 3), "t1": round(s["t1"], 3), "tipo": s["tipo"], "energia": round(s["energia"], 2)}
                for s in secs]
    if final_t is not None and duracion - final_t > 1e-3:
        secs_out.append({"t0": round(final_t, 3), "t1": round(duracion, 3), "tipo": "outro", "energia": 0.3})
    res = {
        "ruta": ruta, "dur": round(arr.N / SR, 6), "estilo": estilo, "semilla": semilla, "bpm": rej.bpm,
        "beats": beats, "compases": compases, "golpes": todos_golpes,
        "principales": [round(p, 4) for p in principales], "final_t": None if final_t is None else round(final_t, 4),
        "final": final, "secciones": secs_out, "risers": arr.risers,
        "lufs": round(L, 2), "pico_dbtp": round(tp, 2), "pico_dbfs": round(pk, 2),
        "error_rejilla_ms": round(err * 1000, 1), "reduccion_limitador_db": round(reduccion, 2), "avisos": avisos,
        "numba": dsp.numba_activo(),
    }
    if anclada:
        res["entrada"] = None if entrada is None else round(entrada, 4)
        res["pre_entrada"] = pre_entrada
    res["beats_json"] = _escribir_beats(ruta, res, rej, duracion)
    if partes:
        res.update(_escribir_stems(stems, partes, ganancia, arr.N))
    return res


def _escribir_stems(carpeta: str, partes: dict, ganancia: float, n: int) -> dict:
    os.makedirs(carpeta, exist_ok=True)
    pk = max(float(np.abs(x).max()) for x in partes.values()) * ganancia
    aten = min(1.0, 10 ** (-1.0 / 20) / max(pk, 1e-12))
    rutas = {}
    for nombre, x in partes.items():
        y = x[:n] * (ganancia * aten)
        if y.shape[0] < n:
            y = np.concatenate([y, np.zeros((n - y.shape[0], 2))])
        rutas[nombre] = dsp.escribir_wav(os.path.join(os.path.abspath(carpeta), f"{nombre}.wav"), y)
    return {"stems": rutas, "stems_atenuacion_db": round(-20 * math.log10(aten), 2)}


def ruta_beats(ruta_wav: str) -> str:
    base, ext = os.path.splitext(ruta_wav)
    return (base if ext.lower() == ".wav" else ruta_wav) + ".beats.json"


def _escribir_beats(ruta: str, res: dict, rej: Rejilla, dur: float) -> str:
    """Mismo esquema que `videostudio.analysis.audio.analizar_audio` (+ alias compactos beat0/downbeat0)."""
    beats = res["beats"]
    downs = res["compases"]
    energia = []
    for c in downs:
        e = next((s["energia"] for s in res["secciones"] if s["t0"] - 1e-6 <= c < s["t1"]), 0.3)
        energia.append(round(e, 2))
    datos = {
        "tipo": "audio", "origen": "musica_original", "version": VERSION, "dur": round(dur, 3),
        "bpm": round(rej.bpm, 3), "bpm_inicial": round(rej.bpm, 3), "calidad_rejilla": 1.0,
        "primer_beat": round(beats[0], 3) if beats else 0.0, "inicio_sonido": 0.0,
        "beats_por_compas": rej.bpc, "compas_s": round(rej.compas, 4),
        "primer_downbeat": round(downs[0], 3) if downs else None,
        "secciones": res["secciones"], "golpes": [round(t, 3) for t in res["golpes"]], "silencios": [],
        "beats": [round(t, 3) for t in beats], "downbeats": [round(t, 3) for t in downs], "energia_compas": energia,
        "motor": "sintetizada",
        "beat0": round(beats[0], 3) if beats else 0.0, "downbeat0": round(downs[0], 3) if downs else None,
        "estilo": res["estilo"], "semilla": res["semilla"], "principales": res["principales"],
        "final": {"t": res["final_t"], "tipo": res["final"]}, "risers": res["risers"],
        "lufs": res["lufs"], "pico_dbtp": res["pico_dbtp"],
    }
    if "entrada" in res:   # música anclada (ronda 2): dónde entra y con qué arranque
        datos["entrada"] = res["entrada"]
        datos["pre_entrada"] = res.get("pre_entrada")
    destino = ruta_beats(ruta)
    tmp = destino + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(datos, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, destino)
    return destino


def clave_musica(**kw) -> str:
    return hashlib.sha1(json.dumps(["mus", VERSION, kw], sort_keys=True, ensure_ascii=False, default=str)
                        .encode("utf-8")).hexdigest()[:12]


def musica_en_carpeta(carpeta: str, *, duracion: float, estilo: str = "energetica", **kw) -> dict:
    """Como `generar_musica`, pero el nombre del WAV sale de un hash de los parámetros y si ya existe se reutiliza."""
    k = clave_musica(duracion=round(float(duracion), 4), estilo=estilo, **kw)
    ruta = os.path.join(carpeta, f"musica_{estilo}_{k}.wav")
    bj = ruta_beats(ruta)
    if os.path.isfile(ruta) and os.path.isfile(bj):
        with open(bj, encoding="utf-8") as fh:
            d = json.load(fh)
        return {"ruta": os.path.abspath(ruta), "beats_json": bj, "desde_cache": True, "bpm": d["bpm"],
                "beats": d["beats"], "compases": d["downbeats"], "golpes": d["golpes"], "lufs": d.get("lufs"),
                "pico_dbtp": d.get("pico_dbtp"), "dur": d["dur"], "estilo": d.get("estilo"), "secciones": d["secciones"],
                "final_t": (d.get("final") or {}).get("t"), "entrada": d.get("entrada")}
    r = generar_musica(ruta, duracion=duracion, estilo=estilo, **kw)
    r["desde_cache"] = False
    return r
