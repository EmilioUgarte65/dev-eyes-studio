# -*- coding: utf-8 -*-
"""Máscaras de persona por cuadro para un tramo de video (calidad «video»): rápidas y estables en el tiempo.

Dos resoluciones: COMPLETA (la de la máscara, lado corto ≤ 720) y TRABAJO (¼ de la completa; ½ si la fuente es
chica). Por cuadro:
1. **Base** (trabajo): segmentador de selfie de MediaPipe (modelo de 256×256, ~14 ms en una máquina libre).
2. **Estabilidad 1** (trabajo): la probabilidad filtrada del cuadro anterior se trae al actual con flujo óptico DIS
   y se mezcla con la nueva. El peso del pasado baja donde el flujo falla (error fotométrico) y donde el modelo
   cambia MUCHO (tras un whip o una oclusión manda lo nuevo enseguida); en un corte de plano se olvida.
3. **Limpieza** (trabajo): islas lejanas fuera, hoyos chicos tapados.
4. **Borde**: guided filter rápido con guía a COLOR (He y Sun 2015): los coeficientes (A, b) se calculan en la
   rejilla de trabajo y se aplican al cuadro completo → el borde se pega a pelo, hombros y manos del cuadro actual.
5. **Estabilidad 2**: los coeficientes también se promedian con los del cuadro anterior traídos con el flujo (quita
   el temblor que mete el ruido de compresión). El contraste (estirar 0.2–0.8) y el velo < 3 % van plegados dentro
   de los coeficientes: a resolución completa solo quedan 3 multiplicaciones, 3 sumas y un recorte.

    from videostudio.recortes import video
    p = video.Procesador((720, 1280))
    a = p.paso(rgb_u8)                  # float32 H×W 0..1   (p.paso_u8 → uint8 0..255, lo que se guarda)
"""
from __future__ import annotations

import numpy as np

from . import refinar as rf

# Parámetros (medidos con el clip de prueba 720×1280; ver docs/recortes.md)
ALFA_1 = 0.8           # peso máximo del pasado en la probabilidad (zona quieta y bien alineada)
ALFA_2 = 0.72          # peso máximo del pasado en los coeficientes del guided filter
SIGMA_ERR = 9.0        # error fotométrico (niveles 0..255) con que el peso cae a ~37 %
SIGMA_CAMBIO = 0.45    # cambio de probabilidad con que el peso del pasado cae a ~37 % (recuperar tras un whip)
CORTE_ERR = 28.0       # error medio que se toma como corte de plano (se olvida el pasado)
GUIA_R, GUIA_EPS = 4, 4e-4      # radio en la rejilla de trabajo (efectivo ×4 en completa) y regularización
CONTRASTE = (0.2, 0.8)          # estiramiento lineal plegado en los coeficientes
HALO = 0.03


def tam_mascara(ancho: int, alto: int, lado_max: int = 720) -> tuple[int, int]:
    """(w, h) múltiplos de 4 con lado corto ≤ `lado_max`, misma proporción que la fuente."""
    esc = min(1.0, lado_max / float(min(ancho, alto)))
    w = max(8, int(round(ancho * esc / 4.0)) * 4)
    h = max(8, int(round(alto * esc / 4.0)) * 4)
    return w, h


def _factor_trabajo(W: int, H: int) -> int:
    lado = min(W, H)
    return 4 if lado >= 600 else (2 if lado >= 240 else 1)


class Procesador:
    """Estado del filtro temporal de un tramo. Determinista: la misma secuencia de cuadros da las mismas máscaras."""

    def __init__(self, wh: tuple[int, int], segmentador=None):
        import cv2
        self.W, self.H = int(wh[0]), int(wh[1])
        s = _factor_trabajo(self.W, self.H)
        self.w, self.h = max(4, self.W // s), max(4, self.H // s)
        if segmentador is None:
            from .modelos import Segmentador
            segmentador = Segmentador("selfie")
        self.seg = segmentador
        self.flujo = rf.Flujo("fast")
        self._g = self._p = self._C = None
        lo, hi = CONTRASTE
        k = 1.0 / ((hi - lo) * (1.0 - HALO))
        # a_u8 = 255·(k·(A·I/255 + b) − (lo/(hi−lo) + HALO)/(1−HALO)) + 0.5   (I en 0..255)
        self._esc = np.array([255.0 * k / 255.0] * 3 + [255.0 * k], np.float32)
        self._c0 = np.float32(255.0 * (-(lo / (hi - lo)) - HALO) / (1.0 - HALO))
        self._suma = np.ones((1, 3), np.float32)
        self._cv2 = cv2

    def reiniciar(self):
        """Olvida el pasado (después de un corte de plano)."""
        self._g = self._p = self._C = None

    def paso_u8(self, rgb) -> np.ndarray:
        """Máscara uint8 H×W (0..255) del cuadro `rgb` uint8 (se escala si no viene a W×H)."""
        cv2 = self._cv2
        if rgb.shape[1] != self.W or rgb.shape[0] != self.H:
            rgb = cv2.resize(rgb, (self.W, self.H), interpolation=cv2.INTER_AREA)
        chico = cv2.resize(rgb, (self.w, self.h), interpolation=cv2.INTER_AREA) if (self.w, self.h) != (
            self.W, self.H) else rgb
        g = cv2.cvtColor(chico, cv2.COLOR_RGB2GRAY)
        # 1. base
        p = self.seg.persona(chico)
        # 2. estabilidad en probabilidad
        f = alfa_base = None
        if self._g is not None:
            f = self.flujo.calc(g, self._g)
            gw = self.flujo.traer(self._g, f)
            err = cv2.GaussianBlur(cv2.absdiff(gw, g).astype(np.float32), (0, 0), 1.5)
            if float(err.mean()) > CORTE_ERR:
                f = None
                self._C = None
            else:
                alfa_base = np.exp(-(err * (1.0 / SIGMA_ERR)) ** 2)
                pw = self.flujo.traer(self._p, f)
                d = (p - pw) * (1.0 / SIGMA_CAMBIO)
                alfa_base *= np.exp(-d * d)
                p = p + (ALFA_1 * alfa_base) * (pw - p)
        self._g, self._p = g, p.astype(np.float32)
        # 3. limpieza
        pl = rf.limpiar(self._p)
        # 4. coeficientes del guided filter a color
        I = chico.astype(np.float32) * (1.0 / 255.0)
        C = cv2.merge(rf.coeficientes_guiado(I, pl, GUIA_R, GUIA_EPS))
        # 5. estabilidad en coeficientes
        if f is not None and self._C is not None:
            Cw = self.flujo.traer(self._C, f)
            C = C + (ALFA_2 * alfa_base)[..., None] * (Cw - C)
        self._C = C
        # aplicar a resolución completa (contraste, velo y escala 0..255 ya plegados). Todo con OpenCV (SIMD y
        # multihilo, sin temporales de numpy): medido 9-nov, la versión numpy se llevaba 2/3 del tiempo del cuadro.
        Cs = C * self._esc
        A3 = np.ascontiguousarray(Cs[..., :3])
        b1 = np.ascontiguousarray(Cs[..., 3]) + self._c0
        if (self.w, self.h) != (self.W, self.H):
            A3 = cv2.resize(A3, (self.W, self.H), interpolation=cv2.INTER_LINEAR)
            b1 = cv2.resize(b1, (self.W, self.H), interpolation=cv2.INTER_LINEAR)
        prod = cv2.multiply(A3, rgb, dtype=cv2.CV_32F)
        a = cv2.add(cv2.transform(prod, self._suma), b1)
        cv2.threshold(a, 0.0, 0.0, cv2.THRESH_TOZERO, dst=a)
        return cv2.convertScaleAbs(a)                  # satura a 0..255 y redondea

    def paso(self, rgb) -> np.ndarray:
        """Máscara float32 0..1."""
        return self.paso_u8(rgb).astype(np.float32) * (1.0 / 255.0)

    def cerrar(self):
        try:
            self.seg.cerrar()
        except AttributeError:
            self.seg = None
