# -*- coding: utf-8 -*-
"""Bus de efectos: carga o sintetiza cada sonido de la lista `deveyes-eventos-sonido/1`, lo deja a la misma sonoridad
activa (−24 dB con ponderación K, pico ≤ −3 dBFS, como la paleta de la entrevista v2) y lo coloca en su ancla.

Referencias de sonido:
- `musica_original:<nombre>` (whoosh, swish, golpe, impacto, boom, riser, caida, platillo_reves, pop, clic_ui,
  notificacion, exito, check, glitch, cristal, confeti), con `params` opcionales; variantes en rueda (semilla).
- `taller:<ref>` (elemento `sonido` del Taller: `receta.json` con motor musica_original o un WAV propio; el motor
  `voz` NO se llama aquí: cuesta dinero),
- `archivo:<ruta>` (relativa a la carpeta del plan), con `ancla` opcional (defecto 0).

    from videostudio.audio_pro import sfx
    bus = sfx.render_bus(sonidos, n_muestras, base_dir)            # (n, 2) float64
    sfx.tonalidad(bus[-3 * 48000:])                                 # ¿algo que suene a campanita?
"""
from __future__ import annotations

import json
import os

import numpy as np

from .util import SR, _k, leer, pan_potencia

REF_DB = -24.0
PICO_MAX = 10 ** (-3 / 20)
VARIANTES = 4


def _normalizar(x: np.ndarray) -> np.ndarray:
    """Misma sonoridad activa para todos (ponderación K sobre la parte que suena), pico ≤ −3 dBFS."""
    x = np.asarray(x, dtype=np.float64)
    if x.ndim == 1:
        x = np.stack([x, x], 1)
    m = x.mean(1)
    pk = float(np.abs(m).max())
    if pk < 1e-9:
        return x
    k = _k(m)
    act = np.abs(m) > pk * 0.05
    r = float(np.sqrt(np.mean(k[act] ** 2))) if act.any() else pk
    x = x * (10 ** (REF_DB / 20) / max(r, 1e-9))
    p2 = float(np.abs(x).max())
    if p2 > PICO_MAX:
        x *= PICO_MAX / p2
    return x


class Banco:
    """Sonidos cargados en memoria durante un render (variantes en rueda por nombre)."""

    def __init__(self, base_dir: str, log=print):
        self.base_dir = base_dir
        self.log = log
        self._mem: dict = {}
        self._rueda: dict = {}
        self.avisos: list[str] = []

    def _mo(self, nombre: str, params: dict, semilla: int):
        from ..musica_original import sfx as mo
        k = mo.nombre_sfx(nombre)
        if not k:
            raise ValueError(f"sonido '{nombre}' no existe en musica_original")
        validos = mo.params_sfx(k)
        p = {a: b for a, b in (params or {}).items() if a in validos}
        x, ancla = mo.sintetizar_sfx(k, semilla=semilla, **p)
        return _normalizar(x), float(ancla)

    def _capas(self, capas: list, ancla: float, semilla: int):
        """Receta en capas del Taller (`receta.json` de S3): cada capa empieza en su `t` (s del archivo) con su
        `gan_db`; `ancla` = segundo del archivo que cae en el evento."""
        from ..musica_original import sfx as mo
        partes = []
        for j, c in enumerate(capas):
            if not isinstance(c, dict) or not c.get("sfx"):
                continue
            k = mo.nombre_sfx(c["sfx"])
            if not k:
                raise ValueError(f"capa '{c['sfx']}' no existe en musica_original")
            validos = mo.params_sfx(k)
            p = {a: b for a, b in (c.get("params") or {}).items() if a in validos}
            x, _a = mo.sintetizar_sfx(k, semilla=semilla + j, **p)
            i0 = int(round(max(0.0, float(c.get("t", 0.0))) * SR))
            partes.append((i0, x * 10 ** (float(c.get("gan_db", 0)) / 20)))
        if not partes:
            raise ValueError("receta en capas sin capas válidas")
        n = max(i + x.shape[0] for i, x in partes)
        out = np.zeros((n, 2))
        for i, x in partes:
            out[i:i + x.shape[0]] += x
        return _normalizar(out), ancla

    def _archivo(self, ruta: str, ancla: float):
        r = ruta if os.path.isabs(ruta) else os.path.join(self.base_dir, ruta)
        if not os.path.isfile(r):
            raise FileNotFoundError(f"no existe el sonido {ruta}")
        return _normalizar(leer(r, canales=2)), float(ancla or 0.0)

    def _taller(self, ref: str, params: dict, semilla: int):
        from .. import taller
        el = taller.resolver(ref, self.base_dir)
        carpeta = getattr(el, "carpeta", None) or ""
        rec_p = os.path.join(carpeta, "receta.json")
        if os.path.isfile(rec_p):
            with open(rec_p, encoding="utf-8") as fh:
                rec = json.load(fh)
            sem = int(rec.get("semilla", semilla) or 0)
            if rec.get("motor") == "musica_original" and isinstance(rec.get("capas"), list):
                return self._capas(rec["capas"], float(rec.get("ancla", 0.0)), sem)
            if rec.get("motor") == "musica_original" and rec.get("sfx"):
                x, a = self._mo(rec["sfx"], {**(rec.get("params") or {}), **(params or {})}, sem)
                return x, float(rec["ancla"]) if rec.get("ancla") is not None else a
            if rec.get("motor") == "voz":
                for nom in ("voz.wav", "sonido.wav"):
                    if os.path.isfile(os.path.join(carpeta, nom)):
                        return self._archivo(os.path.join(carpeta, nom), float(rec.get("ancla", 0.0)))
                raise ValueError(f"{ref}: es una voz sin WAV generado (la voz de pago no se sintetiza en el render)")
        for nom in sorted(os.listdir(carpeta)) if os.path.isdir(carpeta) else []:
            if nom.lower().endswith((".wav", ".flac")):
                man = getattr(el, "manifest", {}) or {}
                return self._archivo(os.path.join(carpeta, nom), float(man.get("ancla", 0.0)))
        raise ValueError(f"{ref}: el elemento no trae receta ni WAV")

    def sonido(self, s: dict) -> tuple[np.ndarray, float]:
        """(señal estéreo normalizada, ancla en s) de una entrada de la lista de eventos."""
        ref = str(s.get("sonido") or "")
        motor, _, nombre = ref.partition(":") if ":" in ref else ("musica_original", "", ref)
        params = dict(s.get("params") or {})
        if motor == "musica_original":
            clave_r = (nombre, json.dumps(params, sort_keys=True))
            semilla = int(s["semilla"]) if isinstance(s.get("semilla"), int) else \
                self._rueda.get(clave_r, 0) % VARIANTES
            self._rueda[clave_r] = self._rueda.get(clave_r, 0) + 1
            k = ("mo", nombre, clave_r[1], semilla)
            if k not in self._mem:
                self._mem[k] = self._mo(nombre, params, semilla)
        elif motor == "archivo":
            k = ("archivo", nombre, s.get("ancla"))
            if k not in self._mem:
                self._mem[k] = self._archivo(nombre, s.get("ancla") or 0.0)
        elif motor == "taller":
            k = ("taller", nombre, json.dumps(params, sort_keys=True))
            if k not in self._mem:
                self._mem[k] = self._taller(nombre, params, 0)
        else:
            raise ValueError(f"motor de sonido desconocido '{motor}' en '{ref}'")
        x, ancla = self._mem[k]
        if s.get("ancla") is not None and motor != "archivo":
            ancla = float(s["ancla"])
        return x, ancla


def render_bus(sonidos: list[dict], n: int, base_dir: str, *, db: float = 0.0, log=print,
               banco: Banco | None = None) -> tuple[np.ndarray, list[dict], list[str]]:
    """Coloca cada sonido en `t − ancla`. → (bus (n, 2), colocados [{..., inicio, dur, ancla}], avisos)."""
    bus = np.zeros((n, 2))
    banco = banco or Banco(base_dir, log)
    colocados, avisos = [], []
    for s in sonidos:
        try:
            x, ancla = banco.sonido(s)
        except Exception as e:  # noqa: BLE001 - un sonido que falla no tumba la mezcla
            avisos.append(f"audio_pro: sonido '{s.get('sonido')}' de {s.get('origen')}: {e}")
            continue
        g = 10 ** ((float(s.get("gan_db", 0.0)) + db) / 20)
        y = pan_potencia(x, float(s.get("pan", 0.0))) if abs(float(s.get("pan", 0.0))) > 1e-6 else x
        i0 = int(round((float(s["t"]) - ancla) * SR))
        a = 0
        if i0 < 0:
            a, i0 = -i0, 0
        m = min(y.shape[0] - a, n - i0)
        if m <= 0:
            continue
        bus[i0:i0 + m] += y[a:a + m] * g
        colocados.append(dict(s, inicio=round(i0 / SR, 4), dur=round(m / SR, 4), ancla=round(ancla, 4)))
    return bus, colocados, avisos + banco.avisos


def tonalidad(x: np.ndarray, *, f_lo: float = 400.0, f_hi: float = 9000.0, umbral: float = 0.55) -> dict:
    """¿Hay algo que suene a campanita (tono puro sostenido)? Mide, cuadro a cuadro, qué parte de la energía de
    400 Hz–9 kHz cae en los 3 picos más altos (±1 bin). → {tonal_s (racha más larga), max_picudez}."""
    from scipy.signal import stft
    m = x.mean(1) if np.asarray(x).ndim > 1 else np.asarray(x)
    if m.size < 4096 or float(np.abs(m).max()) < 1e-6:
        return {"tonal_s": 0.0, "max_picudez": 0.0}
    f, _t, Z = stft(m, SR, nperseg=4096, noverlap=3072)
    P = np.abs(Z) ** 2
    banda = (f >= f_lo) & (f <= f_hi)
    Pb = P[banda]
    tot = Pb.sum(0)
    ref = tot.max() + 1e-20
    hop = 1024 / SR
    racha = mejor = 0
    mx = 0.0
    for j in range(Pb.shape[1]):
        if tot[j] < ref * 1e-4:       # −40 dB: silencio, no cuenta
            racha = 0
            continue
        col = Pb[:, j]
        idx = np.argsort(col)[-3:]
        pico = 0.0
        usados = set()
        for i in idx:
            for d in (-1, 0, 1):
                if 0 <= i + d < col.size and (i + d) not in usados:
                    usados.add(i + d)
                    pico += col[i + d]
        p = float(pico / (tot[j] + 1e-20))
        mx = max(mx, p)
        if p >= umbral:
            racha += 1
            mejor = max(mejor, racha)
        else:
            racha = 0
    return {"tonal_s": round(mejor * hop, 3), "max_picudez": round(mx, 3)}
