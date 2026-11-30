# -*- coding: utf-8 -*-
"""Instrumentos sintetizados (nada descargado): batería, bajos, cuerdas/metales de supersierra, plucks, pads, subidas.

Las recetas vienen de la música de la persecución v3 de los videos de referencia (aprobada) y se generalizaron por estilo. Cada función
regresa un arreglo (mono (n,) o estéreo (n,2)) a 48 kHz que empieza en su ataque; quien lo coloca es `Bus.poner`.

Reglas del usuario respetadas aquí: nada de campanas ni colas largas brillantes (los tonos agudos decaen en < 0.2 s),
sin coros ni fanfarrias sostenidas, sin pulsos tipo latido.
"""
from __future__ import annotations

import numpy as np

from .dsp import (SR, adsr, filtrar, mtof, muestras, pan, pulso, seno, seno_barrido, sierra, svf, tiempo,
                  triangulo)

# ------------------------------------------------------------------ acordes
_NOTAS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_CALIDAD = {"": (0, 4, 7), "m": (0, 3, 7), "7": (0, 4, 7, 10), "maj7": (0, 4, 7, 11), "m7": (0, 3, 7, 10),
            "sus4": (0, 5, 7), "sus2": (0, 2, 7), "add9": (0, 4, 7, 14), "m9": (0, 3, 7, 10, 14), "5": (0, 7)}


def acorde(nombre: str) -> dict:
    """'Dm', 'Bb', 'Fmaj7', 'Em7', 'F#m'… → {raiz (clase 0-11), intervalos, bajo (MIDI 33-44), voces (MIDI ~55-74)}."""
    s = nombre.strip()
    raiz = _NOTAS[s[0].upper()]
    resto = s[1:]
    if resto[:1] in ("#", "b"):
        raiz = (raiz + (1 if resto[0] == "#" else -1)) % 12
        resto = resto[1:]
    if resto not in _CALIDAD:
        raise ValueError(f"acorde desconocido: {nombre}")
    iv = _CALIDAD[resto]
    bajo = 33 + ((raiz - 9) % 12)                       # la1 (33) .. sol#2 (44)
    base = 55 + ((raiz - 7) % 12)                       # sol3 (55) .. fa#4 (66)
    voces = sorted(base + i for i in iv)
    # ostinato: 4 notas cerradas alrededor de re4-mi5 (como la persecución)
    ost = sorted({(base + i) + (12 if base + i < 60 else 0) for i in iv})
    while len(ost) < 4:
        ost.append(ost[len(ost) % max(1, len(iv))] + 12)
    raiz4 = base + iv[0]
    return {"nombre": nombre, "raiz": raiz, "intervalos": iv, "bajo": bajo, "voces": voces, "ostinato": ost[:4],
            "quinta": bajo + 7, "metal": sorted(set([raiz4 - 5] + voces + [raiz4 + 12]))}


# ------------------------------------------------------------------ sintetizador con su propio azar
class Sinte:
    """Fábrica de sonidos con un generador de azar con semilla (determinista)."""

    def __init__(self, rng: np.random.Generator):
        self.rng = rng

    def ruido(self, n: int) -> np.ndarray:
        return self.rng.standard_normal(n)

    def fase(self) -> float:
        return float(self.rng.random())

    # ------------------------------------------------------------ batería
    def bombo(self, tipo: str = "juego") -> np.ndarray:
        p = {  # f_fin, f_ini_extra, caída de tono, cuerpo, clic, saturación, largo
            "juego": (46, 120, 0.032, 0.30, 0.35, 1.4, 0.55),
            "electro": (50, 135, 0.040, 0.30, 0.30, 1.8, 0.50),
            "tecno": (47, 150, 0.026, 0.36, 0.40, 2.4, 0.55),
            "pop": (54, 110, 0.034, 0.24, 0.28, 1.5, 0.45),
            "suave": (52, 70, 0.040, 0.20, 0.10, 1.1, 0.40),
            "trailer": (42, 95, 0.045, 0.42, 0.25, 1.6, 0.80),
        }[tipo]
        f_fin, f_ex, tau_f, tau_c, clic, sat, largo = p
        n = muestras(largo)
        t = tiempo(n)
        cuerpo = seno_barrido(f_fin + f_ex * np.exp(-t / tau_f)) * np.exp(-t / tau_c)
        c = filtrar(self.ruido(n), "hp", 1800 if tipo != "suave" else 900) * np.exp(-t / 0.004) * clic
        x = np.tanh((cuerpo + c) * sat) / np.tanh(sat)
        return x * np.minimum(1.0, (largo - t) / 0.03)

    def tarola(self, grande: bool = False) -> np.ndarray:
        n = muestras(0.7 if grande else 0.45)
        t = tiempo(n)
        cuerpo = (np.sin(2 * np.pi * 188 * t) * np.exp(-t / 0.06) * 0.7
                  + np.sin(2 * np.pi * 330 * t) * np.exp(-t / 0.035) * 0.3)
        r = filtrar(self.ruido(n), "bp", (1500, 9000)) * np.exp(-t / (0.22 if grande else 0.13))
        return (cuerpo + r * 0.9) * 0.8

    def palmas(self) -> np.ndarray:
        n = muestras(0.35)
        t = tiempo(n)
        x = np.zeros(n)
        nz = self.ruido(n)
        for d in (0.0, 0.0095, 0.0185, 0.027):
            m = t >= d
            x[m] += nz[m] * np.exp(-(t[m] - d) / 0.0045)
        cola = t >= 0.027
        x[cola] += nz[cola] * np.exp(-(t[cola] - 0.027) / 0.075) * 0.55
        return filtrar(x, "bp", (850, 3600)) * 0.9

    def charles(self, abierto: bool = False) -> np.ndarray:
        n = muestras(0.25 if abierto else 0.06)
        t = tiempo(n)
        return filtrar(self.ruido(n), "hp", 7500) * np.exp(-t / (0.08 if abierto else 0.018))

    def shaker(self) -> np.ndarray:
        n = muestras(0.09)
        t = tiempo(n)
        e = np.minimum(1.0, t / 0.008) * np.exp(-np.maximum(0.0, t - 0.008) / 0.03)
        return filtrar(self.ruido(n), "bp", (3500, 11000)) * e * 0.8

    def aro(self) -> np.ndarray:
        """Golpe de aro (rim): clic seco y cortito."""
        n = muestras(0.08)
        t = tiempo(n)
        return (filtrar(self.ruido(n), "bp", (1500, 5000)) * np.exp(-t / 0.004)
                + np.sin(2 * np.pi * 1700 * t) * np.exp(-t / 0.01) * 0.45
                + np.sin(2 * np.pi * 480 * t) * np.exp(-t / 0.015) * 0.3)

    def platillo(self, largo: float = 1.4, oscuro: bool = False) -> np.ndarray:
        n = muestras(largo)
        t = tiempo(n)
        est = np.stack([filtrar(self.ruido(n), "hp", 4200) for _ in range(2)], 1)
        est += np.stack([filtrar(self.ruido(n), "bp", (2500, 6000)) * 0.4 for _ in range(2)], 1)
        if oscuro:
            est = filtrar(est, "lp", 8000)
        e = np.exp(-t / (largo * 0.28)) * np.minimum(1.0, t / 0.002)
        return est * e[:, None] * 0.5

    def platillo_al_reves(self, dur: float) -> np.ndarray:
        p = self.platillo(dur * 1.6)[: muestras(dur)][::-1]
        n = p.shape[0]
        p[-muestras(0.004):] *= np.linspace(1, 0, muestras(0.004))[:, None]
        return p[:n]

    def chasquido(self, suave: bool = False) -> np.ndarray:
        """Transitorio corto de ataque (crack de ruido) que marca la muestra exacta de un golpe."""
        n = muestras(0.06)
        t = tiempo(n)
        x = filtrar(self.ruido(n), "bp", (700, 4000 if suave else 9000)) * np.exp(-t / (0.004 if suave else 0.006))
        return np.stack([x, np.roll(x, 7)], 1)

    def taiko(self, f0: float = 72, largo: float = 0.9) -> np.ndarray:
        n = muestras(largo)
        t = tiempo(n)
        cuerpo = seno_barrido(f0 * (0.68 + 0.32 * np.exp(-t / 0.06))) * np.exp(-t / (largo * 0.35))
        piel = filtrar(self.ruido(n), "lp", 900) * np.exp(-t / 0.03) * 0.6
        return np.tanh((cuerpo + piel) * 1.3)

    def boom(self, largo: float = 1.3, f0: float = 30.0) -> np.ndarray:
        n = muestras(largo)
        t = tiempo(n)
        return seno_barrido(f0 + 32 * np.exp(-t / 0.18)) * np.exp(-t / (largo * 0.3)) * np.minimum(1.0, t / 0.004)

    def subida(self, dur: float, f0: float = 300.0, f1: float = 7000.0, tono: bool = True) -> np.ndarray:
        """Riser: ruido por un SVF que barre f0→f1 + sierra que sube; crece hasta el final (que va EXACTO en el golpe)."""
        n = muestras(dur)
        t = tiempo(n)
        k = t / dur
        fc = f0 * (f1 / f0) ** (k ** 1.6)
        r = svf(self.ruido(n), fc, 2.5) - svf(self.ruido(n), fc * 0.4, 0.7) * 0.5
        s = svf(sierra(110 * 2 ** (k * 2.0), n, 0.0), fc * 0.6, 0.9) * 0.15 if tono else 0.0
        e = k ** 2.2
        est = np.stack([r * 0.9 + s, np.roll(r, 37) * 0.9 + s], 1) * e[:, None]
        est[-muestras(0.006):] *= np.linspace(1, 0, muestras(0.006))[:, None]
        return est

    def caida(self, dur: float = 0.8) -> np.ndarray:
        """Downlifter corto después de un golpe: ruido que baja de 6 kHz a 300 Hz y se apaga."""
        n = muestras(dur)
        t = tiempo(n)
        k = t / dur
        fc = 6000 * (300 / 6000) ** (k ** 0.7)
        r = svf(self.ruido(n), fc, 1.2)
        e = np.exp(-k * 3.5) * np.minimum(1.0, t / 0.01) * (1 - k) ** 0.5
        return np.stack([r, np.roll(r, 53)], 1) * e[:, None] * 0.6

    # ------------------------------------------------------------ tonales
    def capa_sierras(self, midi: float, n: int, voces: int = 5, det: float = 0.12, abrir: float = 0.7) -> np.ndarray:
        """Supersierra cruda (sin filtro ni envolvente): `voces` sierras desafinadas ±det semitonos, en estéreo."""
        f = mtof(midi)
        acc = np.zeros((n, 2))
        for i in range(voces):
            u = (i - (voces - 1) / 2) / max(1, (voces - 1) / 2)
            w = sierra(f * 2 ** (u * det / 12), n, self.fase())
            p = u * abrir
            acc[:, 0] += w * np.cos((p + 1) * np.pi / 4)
            acc[:, 1] += w * np.sin((p + 1) * np.pi / 4)
        return acc / voces ** 0.6

    def _filtro_env(self, acc: np.ndarray, dur: float, fc, q, a, d, s, r, fc_env) -> np.ndarray:
        n = acc.shape[0]
        fcs = np.full(n, float(fc)) if fc_env is None else fc_env(tiempo(n))
        for c in range(2):
            acc[:, c] = svf(acc[:, c], fcs, q)
        return acc * adsr(n, a, d, s, r, dur)[:, None]

    def supersierra(self, midi: float, dur: float, voces: int = 5, det: float = 0.12, fc: float = 2600, q: float = 0.8,
                    a: float = 0.004, d: float = 0.08, s: float = 0.55, r: float = 0.05, fc_env=None,
                    abrir: float = 0.7) -> np.ndarray:
        n = muestras(dur + r * 4)
        return self._filtro_env(self.capa_sierras(midi, n, voces, det, abrir), dur, fc, q, a, d, s, r, fc_env)

    def acorde_sierras(self, notas, dur: float, voces: int = 5, det: float = 0.12, fc: float = 2600, q: float = 0.8,
                       a: float = 0.004, d: float = 0.08, s: float = 0.55, r: float = 0.05, fc_env=None,
                       abrir: float = 0.7) -> np.ndarray:
        """Varias notas con el MISMO filtro y envolvente: se suman crudas y se filtra una vez (es lineal: igual
        resultado, mucho menos CPU)."""
        n = muestras(dur + r * 4)
        acc = np.zeros((n, 2))
        for m in notas:
            acc += self.capa_sierras(m, n, voces, det, abrir)
        return self._filtro_env(acc, dur, fc, q, a, d, s, r, fc_env)

    def metal(self, notas, dur: float, grande: bool = False) -> np.ndarray:
        """Acorde de metales (supersierra con filtro de envolvente) + soplo de ataque."""
        if grande:
            def fe(t):
                return 420 + 6200 * np.exp(-t / 0.12) + 1600 * np.exp(-t / 0.9)
        else:
            def fe(t):
                return 380 + 4200 * np.exp(-t / 0.09) + 1100 * np.exp(-t / 0.6)
        out = self.acorde_sierras(notas, dur, voces=7, det=0.16, q=1.1, a=0.006, d=0.5 if grande else 0.18, s=0.5,
                                  r=0.22 if grande else 0.09, fc_env=fe)
        n = muestras(0.05)
        tt = tiempo(n)
        soplo = filtrar(self.ruido(n), "bp", (800, 5000)) * np.exp(-tt / 0.012) * 0.25 / 0.16
        out[:n] += soplo[:, None]
        return out

    def braam(self, raiz_bajo: int, dur: float = 0.9) -> np.ndarray:
        """Metal grave de tráiler (raíz y quinta en octavas bajas), corto y con caída: nada sostenido."""
        def fe(t):
            return 180 + 2600 * np.exp(-t / 0.18) + 500 * np.exp(-t / 0.7)
        out = self.acorde_sierras((raiz_bajo, raiz_bajo + 12, raiz_bajo + 19), dur, voces=7, det=0.2, q=1.3, a=0.01,
                                  d=0.35, s=0.35, r=0.2, fc_env=fe, abrir=0.8)
        return np.tanh(out * 1.6) / 1.6

    def lead_metal(self, m: float, dur: float, glide_de: float | None = None) -> np.ndarray:
        n = muestras(dur + 0.15)
        t = tiempo(n)
        f = np.full(n, mtof(m))
        if glide_de is not None:
            f = mtof(glide_de) + (mtof(m) - mtof(glide_de)) * np.minimum(1, t / 0.04)
        vib = 1 + 0.006 * np.sin(2 * np.pi * 5.6 * t) * np.clip((t - 0.12) / 0.15, 0, 1)
        acc = np.zeros((n, 2))
        for dd, p in ((-0.07, -0.4), (0.0, 0.0), (0.08, 0.4)):
            acc += pan(sierra(f * vib * 2 ** (dd / 12), n, self.fase()), p) / 1.41421356
        fc = 600 + 3800 * np.exp(-t / 0.08) + 1800 * np.minimum(1, t / 0.2)
        for c in range(2):
            acc[:, c] = svf(acc[:, c], fc, 1.2)
        return acc * adsr(n, 0.012, 0.15, 0.75, 0.06, dur)[:, None] / 2

    def lead_sierra(self, m: float, dur: float) -> np.ndarray:
        """Lead de supersierra brillante y cortito (pop/electro)."""
        def fe(t):
            return 900 + 5200 * np.exp(-t / 0.12)
        return self.supersierra(m, dur, voces=5, det=0.14, q=0.9, a=0.004, d=0.12, s=0.6, r=0.06, fc_env=fe, abrir=0.5)

    def pluck(self, midi: float, dur: float, brillo: float = 1.0, caida: float = 0.18) -> np.ndarray:
        n = muestras(dur + 0.08)
        t = tiempo(n)
        f = mtof(midi)
        w = sierra(f, n, self.fase()) * 0.5 + sierra(f * 1.006, n, self.fase()) * 0.5
        fc = 350 + 4600 * brillo * np.exp(-t / 0.07)
        y = svf(w, fc, 0.9)
        e = np.minimum(1.0, t / 0.002) * np.exp(-t / caida)
        e = np.where(t > dur, e * np.exp(-(t - dur) / 0.03), e)
        return y * e

    def marimba(self, midi: float, dur: float) -> np.ndarray:
        """Mazo de madera: fundamental + 4.º armónico muy corto + golpecito; caída < 0.2 s (no es campana)."""
        n = muestras(min(dur, 0.5) + 0.06)
        t = tiempo(n)
        f = mtof(midi)
        x = np.sin(2 * np.pi * f * t) * np.exp(-t / 0.16) + 0.22 * np.sin(2 * np.pi * 4 * f * t) * np.exp(-t / 0.018)
        x += filtrar(self.ruido(n), "bp", (1200, 5000)) * np.exp(-t / 0.002) * 0.12
        return x * np.minimum(1.0, t / 0.001) * np.where(t > dur, np.exp(-(t - dur) / 0.03), 1.0)

    def teclas(self, midi: float, dur: float) -> np.ndarray:
        """Teclado tibio (suave): armónicos 1-2-3 con filtro bajo; registro medio."""
        n = muestras(dur + 0.15)
        t = tiempo(n)
        f = mtof(midi)
        x = np.sin(2 * np.pi * f * t) + 0.35 * np.sin(2 * np.pi * 2 * f * t) * np.exp(-t / 0.25) \
            + 0.12 * np.sin(2 * np.pi * 3 * f * t) * np.exp(-t / 0.12)
        x *= (1 + 0.06 * np.sin(2 * np.pi * 4.5 * t))
        e = np.minimum(1.0, t / 0.004) * np.exp(-t / 0.9)
        e = np.where(t > dur, e * np.exp(-(t - dur) / 0.06), e)
        return filtrar(x * e, "lp", 2400)

    def pad(self, notas, dur: float, fc: float = 1500) -> np.ndarray:
        return self.acorde_sierras(notas, dur, voces=4, det=0.1, fc=fc, q=0.6, a=0.18, d=0.4, s=0.85, r=0.2, abrir=0.9)

    def stab(self, notas, dur: float = 0.18, brillo: float = 1.0) -> np.ndarray:
        def fe(t):
            return 300 + 5000 * brillo * np.exp(-t / 0.05)
        return self.acorde_sierras(notas, dur, voces=5, det=0.15, q=1.2, a=0.002, d=0.08, s=0.3, r=0.05, fc_env=fe)

    def chip(self, midi: float, dur: float, ancho: float = 0.25) -> np.ndarray:
        """Pulso estilo arcade, cortito (sabor de videojuego)."""
        n = muestras(dur + 0.03)
        t = tiempo(n)
        x = pulso(mtof(midi), n, ancho, 0.0)
        e = np.minimum(1.0, t / 0.002) * np.exp(-t / 0.09)
        return filtrar(x * e, "lp", 7000)

    def bajo(self, midi: float, dur: float, tipo: str = "sierra", acento: float = 1.0) -> np.ndarray:
        n = muestras(dur + 0.05)
        t = tiempo(n)
        f = mtof(midi)
        if tipo == "sub":
            x = np.sin(2 * np.pi * f * t) + 0.12 * np.sin(4 * np.pi * f * t)
            return x * adsr(n, 0.012, 0.4, 0.8, 0.06, dur)
        if tipo == "acido":
            w = sierra(f, n, 0.0)
            fc = 180 + (900 + 2600 * acento) * np.exp(-t / 0.07)
            return np.tanh(svf(w, fc, 5.0) * 1.8) * adsr(n, 0.002, 0.15, 0.55, 0.02, dur) * 0.8
        if tipo == "pluck":
            w = sierra(f, n, 0.0) * 0.5 + np.sin(2 * np.pi * f * t) * 0.8
            return svf(w, 200 + 1200 * np.exp(-t / 0.04), 0.9) * np.minimum(1, t / 0.002) * np.exp(-t / 0.25) \
                * np.where(t > dur, np.exp(-(t - dur) / 0.02), 1.0)
        # sierra (persecución): sierra + seno de la raíz con filtro de envolvente
        w = sierra(f, n, 0.0) * 0.6 + np.sin(2 * np.pi * f * t) * 0.7
        w = svf(w, 250 + 1400 * acento * np.exp(-t / 0.05), 1.0)
        return w * adsr(n, 0.003, 0.12, 0.6, 0.02, dur * 0.85)

    def nota_simple(self, midi: float, dur: float, onda: str = "triangulo", caida: float = 0.08) -> np.ndarray:
        n = muestras(dur + 0.03)
        t = tiempo(n)
        f = mtof(midi)
        x = triangulo(f, n) if onda == "triangulo" else seno(f, n)
        return x * np.minimum(1.0, t / 0.003) * np.exp(-t / caida)


__all__ = ["Sinte", "acorde", "SR"]
