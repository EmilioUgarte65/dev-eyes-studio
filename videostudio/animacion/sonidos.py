# -*- coding: utf-8 -*-
"""Sonidos 8-bit / chiptune sintetizados por código (numpy), para las escenas compuestas.

- Blips de voz por letra (estilo Animal Crossing / Undertale), sincronizados EXACTAMENTE con el typewriter del
  actor `globo` (misma función de tiempos que `anim/actores/globo.js`: `tiempos_letras`).
- SFX retro: salto, moneda, powerup, corazon (amor), golpe, pasos, sobre (abrir sobre), victoria.
- Música chiptune de fondo (romantica, alegre, epica, tutorial) para cuando el proyecto no trae música.

Todo sale a WAV 48 kHz mono 16 bits con caché por contenido (el nombre es un hash de los parámetros), así que
generar dos veces lo mismo no cuesta nada. Determinista: el ruido usa semilla fija.

    from videostudio.animacion import sonidos as S
    ruta, onsets = S.wav_blips("¡Hola, N!", cps=16, timbre=S.timbre("M"), carpeta=...)
    S.wav_sfx("moneda", carpeta)
"""
from __future__ import annotations

import hashlib
import json
import os
import unicodedata
import wave

import numpy as np

SR = 48000
VERSION = "snd1"

# ------------------------------------------------------------------ tiempos del typewriter (¡igual que globo.js!)
PAUSA_CORTA = ",;:"
PAUSA_LARGA = ".!?…"
T_CORTA = 0.16
T_LARGA = 0.36
T_LINEA = 0.2


def tiempos_letras(texto: str, cps: float = 16.0, inicio: float = 0.0) -> list[float]:
    """Segundo (de la escena) en que aparece cada carácter (por code point) de `texto`.

    Regla (idéntica en `globo.js`): cada carácter tarda 1/cps; después de , ; : se suma 0.16 s y después de
    . ! ? … 0.36 s (solo al final de un grupo: "..." o "?!" pausan una vez); un salto de línea suma 0.2 s."""
    chars = list(texto)
    paso = 1.0 / max(1e-3, float(cps))
    t = float(inicio)
    out = []
    for i, c in enumerate(chars):
        out.append(t)
        t += paso
        sig = chars[i + 1] if i + 1 < len(chars) else ""
        if c in PAUSA_LARGA and sig not in PAUSA_LARGA:
            t += T_LARGA
        elif c in PAUSA_CORTA:
            t += T_CORTA
        elif c == "\n":
            t += T_LINEA
    return out


def fin_texto(texto: str, cps: float = 16.0, inicio: float = 0.0) -> float:
    """Segundo en que termina de escribirse el texto (último carácter + su paso)."""
    ts = tiempos_letras(texto, cps, inicio)
    return (ts[-1] + 1.0 / max(1e-3, float(cps))) if ts else float(inicio)


def suena(c: str) -> bool:
    """¿El carácter lleva blip? Letras y dígitos (no espacios, puntuación ni emojis)."""
    return c.isalnum()


# ------------------------------------------------------------------ timbres de voz
TIMBRES = {
    "grave":   {"base": 140.0, "onda": "cuadrada", "variacion": 0.8, "dur": 0.055, "vol": 0.55},
    "media":   {"base": 210.0, "onda": "pulso", "duty": 0.25, "variacion": 1.0, "dur": 0.05, "vol": 0.5},
    "aguda":   {"base": 330.0, "onda": "triangular", "variacion": 1.2, "dur": 0.048, "vol": 0.6},
    "dulce":   {"base": 392.0, "onda": "pulso", "duty": 0.125, "variacion": 0.9, "dur": 0.045, "vol": 0.45},
    "robot":   {"base": 180.0, "onda": "cuadrada", "variacion": 0.0, "dur": 0.04, "vol": 0.45},
    "narrador": {"base": 165.0, "onda": "triangular", "variacion": 0.6, "dur": 0.06, "vol": 0.55},
}
ONDAS = ("cuadrada", "triangular", "pulso")


def timbre(nombre: str = "", voz: str | dict | None = None) -> dict:
    """Timbre de un personaje: preset por nombre (`voz`), dict propio, o uno estable derivado del nombre."""
    if isinstance(voz, dict):
        return {**TIMBRES["media"], **voz}
    if isinstance(voz, str) and voz in TIMBRES:
        return dict(TIMBRES[voz])
    h = int(hashlib.sha1((nombre or "x").encode("utf-8")).hexdigest()[:8], 16)
    base = 150.0 * 2 ** ((h % 13) / 12.0)          # 150-283 Hz según el nombre
    onda = ONDAS[(h >> 4) % 3]
    return {"base": round(base, 2), "onda": onda, "duty": 0.25, "variacion": 0.9, "dur": 0.05, "vol": 0.5}


# ------------------------------------------------------------------ osciladores
def _fase(freq, n):
    f = np.broadcast_to(np.asarray(freq, dtype=np.float64), (n,))
    return np.cumsum(f) / SR


def _onda(tipo: str, fase: np.ndarray, duty: float = 0.25) -> np.ndarray:
    x = fase % 1.0
    if tipo == "cuadrada":
        return np.where(x < 0.5, 1.0, -1.0)
    if tipo == "pulso":
        return np.where(x < duty, 1.0, -1.0)
    if tipo == "triangular":
        return 2.0 * np.abs(2.0 * x - 1.0) - 1.0
    if tipo == "seno":
        return np.sin(2 * np.pi * x)
    raise ValueError(f"onda desconocida: {tipo}")


def _ruido(n: int, semilla: int = 7, paso: int = 1) -> np.ndarray:
    r = np.random.default_rng(semilla).choice([-1.0, 1.0], size=(n + paso - 1) // paso)
    return np.repeat(r, paso)[:n]


def _env(n: int, ataque: float = 0.003, caida: float = 8.0, sostener: float = 0.0) -> np.ndarray:
    t = np.arange(n) / SR
    a = np.clip(t / max(ataque, 1e-4), 0, 1)
    d = np.exp(-caida * np.clip(t - sostener, 0, None))
    fin = np.clip((n - np.arange(n)) / (0.004 * SR), 0, 1)    # sin clic al final
    return a * d * fin


def _nota(f: float, dur: float, onda: str = "cuadrada", vol: float = 0.5, caida: float = 6.0, duty: float = 0.25,
          vibrato: float = 0.0, deslizar: float = 0.0) -> np.ndarray:
    n = max(1, int(round(dur * SR)))
    t = np.arange(n) / SR
    fr = f * (2 ** (deslizar * t / max(dur, 1e-6) / 12.0))
    if vibrato:
        fr = fr * (1 + 0.012 * vibrato * np.sin(2 * np.pi * 6.0 * t))
    return vol * _onda(onda, _fase(fr, n), duty) * _env(n, caida=caida)


def _mezclar(dst: np.ndarray, src: np.ndarray, i0: int):
    if i0 >= len(dst):
        return
    i1 = min(len(dst), i0 + len(src))
    dst[i0:i1] += src[: i1 - i0]


def nota_hz(nombre: str) -> float:
    """'A4' -> 440; admite sostenidos ('C#5')."""
    idx = {"C": -9, "D": -7, "E": -5, "F": -4, "G": -2, "A": 0, "B": 2}
    n = nombre.strip()
    semi = idx[n[0].upper()] + (1 if "#" in n else 0) - (1 if n[1:2] == "b" else 0)
    octava = int(n[-1])
    return 440.0 * 2 ** ((semi + 12 * (octava - 4)) / 12.0)


# ------------------------------------------------------------------ blips de voz
VOCALES = {"a": 0, "e": 3, "i": 7, "o": -2, "u": -5}


def _base_letra(c: str) -> str:
    return unicodedata.normalize("NFD", c.lower())[0]


def semitonos_letra(c: str, variacion: float) -> float:
    b = _base_letra(c)
    if b in VOCALES:
        return VOCALES[b] * variacion
    if b.isdigit():
        return (int(b) % 5 - 2) * variacion
    return ((ord(b) * 7) % 5 - 2) * variacion * 0.6


EMOCION_VOZ = {   # (semitonos extra, volumen, onda forzada, vibrato, mezcla de ruido, velocidad del typewriter)
    "normal": (0, 1.0, None, 0.0, 0.0, 1.0),
    "amor": (2, 0.8, "triangular", 1.0, 0.0, 0.8),
    "grito": (5, 1.35, "cuadrada", 0.0, 0.1, 1.25),
    "susurro": (-2, 0.45, None, 0.0, 0.55, 0.75),
    "pensamiento": (0, 0.7, "triangular", 0.0, 0.0, 0.9),
}


def velocidad_emocion(emocion: str | None) -> float:
    return EMOCION_VOZ.get(emocion or "normal", EMOCION_VOZ["normal"])[5]


def blip(c: str, tb: dict, emocion: str = "normal", cps: float = 16.0) -> np.ndarray:
    semi, vol, onda_f, vib, ruido, _ = EMOCION_VOZ.get(emocion or "normal", EMOCION_VOZ["normal"])
    f = float(tb.get("base", 200)) * 2 ** ((semitonos_letra(c, float(tb.get("variacion", 1))) + semi) / 12.0)
    if c.isupper():
        f *= 2 ** (1 / 12)
    dur = min(float(tb.get("dur", 0.05)), 0.85 / max(cps, 1))
    onda = onda_f or tb.get("onda", "cuadrada")
    x = _nota(f, dur, onda, vol=float(tb.get("vol", 0.5)) * vol, caida=18.0, duty=float(tb.get("duty", 0.25)),
              vibrato=vib)
    if ruido:
        n = len(x)
        x = x * (1 - ruido) + ruido * float(tb.get("vol", 0.5)) * vol * _ruido(n, ord(c) % 97, 3) * _env(n, caida=22)
    return x


def sintetizar_blips(texto: str, cps: float, tb: dict, emocion: str = "normal") -> tuple[np.ndarray, list[tuple[int, str]]]:
    """Audio de un diálogo (t=0 = empieza a escribirse) + [(ms del blip, carácter)]."""
    ts = tiempos_letras(texto, cps, 0.0)
    total = (ts[-1] if ts else 0) + 0.25
    out = np.zeros(int(total * SR) + 1, dtype=np.float64)
    onsets = []
    for c, t in zip(texto, ts):
        if not suena(c):
            continue
        i0 = int(round(t * SR))
        _mezclar(out, blip(c, tb, emocion, cps), i0)
        onsets.append((int(round(t * 1000)), c))
    return out, onsets


# ------------------------------------------------------------------ SFX retro
def _sfx_salto():
    return _nota(260, 0.28, "cuadrada", 0.45, caida=5, deslizar=14)


def _sfx_moneda():
    a = _nota(nota_hz("B5"), 0.07, "cuadrada", 0.4, caida=2)
    b = _nota(nota_hz("E6"), 0.42, "cuadrada", 0.4, caida=7)
    return np.concatenate([a, b])


def _sfx_powerup():
    notas = ["C5", "E5", "G5", "C6", "D5", "F#5", "A5", "D6", "E5", "G#5", "B5", "E6"]
    return np.concatenate([_nota(nota_hz(n), 0.055, "pulso", 0.4, caida=3, duty=0.25) for n in notas])


def _sfx_corazon():
    notas = [("E5", 0.12), ("G#5", 0.12), ("B5", 0.12), ("E6", 0.5)]
    return np.concatenate([_nota(nota_hz(n), d, "triangular", 0.55, caida=3 if d > 0.2 else 6, vibrato=1.2)
                           for n, d in notas])


def _sfx_golpe():
    n = int(0.25 * SR)
    ruido = 0.6 * _ruido(n, 3, 4) * _env(n, caida=18)
    return ruido + _nota(90, 0.25, "cuadrada", 0.5, caida=14, deslizar=-10)


def _sfx_pasos():
    out = np.zeros(int(1.0 * SR))
    for k in range(4):
        n = int(0.05 * SR)
        _mezclar(out, 0.35 * _ruido(n, 11 + k, 6) * _env(n, caida=60) + _nota(110 + 20 * (k % 2), 0.05, "triangular", 0.25, 40),
                 int(k * 0.25 * SR))
    return out


def _sfx_sobre():
    n = int(0.45 * SR)
    t = np.arange(n) / SR
    swish = 0.35 * _ruido(n, 5, 2) * np.sin(np.pi * t / 0.45) ** 2
    out = np.zeros(int(1.1 * SR))
    _mezclar(out, swish, 0)
    for j, nm in enumerate(["C6", "E6", "G6"]):
        _mezclar(out, _nota(nota_hz(nm), 0.45, "triangular", 0.35, caida=5), int((0.4 + 0.07 * j) * SR))
    return out


def _sfx_victoria():
    notas = [("G4", 0.12), ("C5", 0.12), ("E5", 0.12), ("G5", 0.24), ("E5", 0.12), ("G5", 0.6)]
    lead = np.concatenate([_nota(nota_hz(n), d, "pulso", 0.4, caida=2 if d > 0.3 else 4, duty=0.25) for n, d in notas])
    bajo = np.concatenate([_nota(nota_hz(n), d, "triangular", 0.4, caida=2)
                           for n, d in [("C3", 0.36), ("G3", 0.36), ("C4", 0.6)]])
    out = np.zeros(max(len(lead), len(bajo)))
    _mezclar(out, lead, 0)
    _mezclar(out, bajo, 0)
    return out


SFX = {"salto": _sfx_salto, "moneda": _sfx_moneda, "powerup": _sfx_powerup, "corazon": _sfx_corazon,
       "golpe": _sfx_golpe, "pasos": _sfx_pasos, "sobre": _sfx_sobre, "victoria": _sfx_victoria,
       "sello": lambda: _sfx_sello(), "escaner": lambda: _sfx_escaner(), "glitch": lambda: _sfx_glitch(),
       "papel": lambda: _sfx_papel(), "puf": lambda: _sfx_puf(), "palmada": lambda: _sfx_palmada(), "ding": lambda: _sfx_ding()}
ALIAS_SFX = {"amor": "corazon", "power-up": "powerup", "power_up": "powerup", "abrir_sobre": "sobre", "brinco": "salto",
             "impacto": "golpe", "pasos_retro": "pasos", "coin": "moneda", "jump": "salto", "exito": "victoria",
             "aplauso": "palmada", "choque": "palmada", "clap": "palmada", "campana": "ding", "bell": "ding"}


def nombre_sfx(tipo: str) -> str | None:
    t = (tipo or "").lower().strip()
    t = ALIAS_SFX.get(t, t)
    return t if t in SFX else None


# ------------------------------------------------------------------ sonidos de trazo (firma, pizarrón, pincel)
TRAZOS = {   # (paso-alto Hz, paso-bajo Hz, grano (Hz de modulación), volumen)
    "pluma": (2500, 7000, 38, 0.35),
    "lapiz": (900, 4500, 55, 0.4),
    "marcador": (700, 3000, 12, 0.3),
    "gis": (1200, 5000, 70, 0.45),
    "brocha": (200, 1800, 6, 0.3),
}


def sintetizar_trazo(tipo: str, tramos: list, dur: float | None = None, semilla: int = 3) -> np.ndarray:
    """Roce de pluma/lápiz/gis/brocha solo en los tramos [(t0, t1)] en que se dibuja (s desde 0)."""
    from scipy.signal import butter, lfilter
    hp, lp, grano, vol = TRAZOS.get(tipo, TRAZOS["pluma"])
    total = dur if dur else (max((b for _, b in tramos), default=0) + 0.2)
    n = int(total * SR) + 1
    r = np.random.default_rng(semilla).standard_normal(n)
    b, a = butter(2, [hp / (SR / 2), min(0.99, lp / (SR / 2))], btype="band")
    x = lfilter(b, a, r)
    x /= (np.max(np.abs(x)) or 1)
    t = np.arange(n) / SR
    mod = 0.55 + 0.45 * np.abs(np.sin(2 * np.pi * grano * t + 3 * np.sin(2 * np.pi * 1.3 * t)))
    env = np.zeros(n)
    for t0, t1 in tramos:
        i0, i1 = int(max(0, t0) * SR), int(min(total, t1) * SR)
        if i1 <= i0:
            continue
        m = i1 - i0
        f = min(int(0.02 * SR), m // 2)
        e = np.ones(m)
        if f:
            e[:f] = np.linspace(0, 1, f)
            e[-f:] = np.linspace(1, 0, f)
        env[i0:i1] = np.maximum(env[i0:i1], e)
    return vol * x * mod * env


def wav_trazo(tipo: str, tramos: list, carpeta: str, dur: float | None = None) -> str:
    tr = [[round(a, 3), round(b, 3)] for a, b in tramos]
    ruta = os.path.join(carpeta, f"trazo_{tipo}_{_clave('trazo', tipo, tr, dur)}.wav")
    if not os.path.isfile(ruta):
        guardar_wav(sintetizar_trazo(tipo, tr, dur), ruta)
    return ruta


def _sfx_sello():
    n = int(0.35 * SR)
    return 0.7 * _ruido(n, 21, 2) * _env(n, caida=30) + _nota(70, 0.35, "seno", 0.8, caida=12, deslizar=-8)


def _sfx_escaner():
    return _nota(900, 0.9, "pulso", 0.18, caida=0.8, duty=0.5, deslizar=12) * 0.8


def _sfx_glitch():
    out = np.zeros(int(0.5 * SR))
    for k in range(7):
        _mezclar(out, _nota(200 + 173 * ((k * 5) % 7), 0.04, "cuadrada", 0.3, caida=5), int(k * 0.06 * SR))
    return out


def _sfx_papel():
    n = int(0.3 * SR)
    t = np.arange(n) / SR
    return 0.4 * _ruido(n, 31, 1) * np.sin(np.pi * t / 0.3) ** 3


def _sfx_palmada():   # chocar las manos / aplauso corto
    n = int(0.16 * SR)
    out = 0.75 * _ruido(n, 21, 1) * _env(n, ataque=0.001, caida=34)
    _mezclar(out, _nota(1400, 0.05, "triangular", 0.12, caida=40), 0)
    return out


def _sfx_ding():   # campanita (reacciones: "cuando cae la moneda… ding")
    out = _nota(nota_hz("A6"), 0.6, "triangular", 0.4, caida=5)
    _mezclar(out, _nota(nota_hz("E7"), 0.6, "triangular", 0.12, caida=7), 0)
    return out


def _sfx_puf():   # partículas que se juntan / aparecen
    return _nota(300, 0.5, "triangular", 0.35, caida=4, deslizar=18)


# ------------------------------------------------------------------ música chiptune
ESTILOS_MUSICA = {
    #            bpm  acordes (raíz, tipo)                                          onda lead   vol
    "romantica": (84, [("F", "M"), ("G", "M"), ("E", "m"), ("A", "m")], "triangular", 0.22),
    "alegre":    (128, [("C", "M"), ("G", "M"), ("A", "m"), ("F", "M")], "pulso", 0.2),
    "epica":     (140, [("A", "m"), ("F", "M"), ("C", "M"), ("G", "M")], "cuadrada", 0.2),
    "tutorial":  (100, [("C", "M"), ("F", "M"), ("G", "M"), ("C", "M")], "triangular", 0.16),
}


def _acorde(raiz: str, tipo: str, octava: int) -> list[float]:
    f0 = nota_hz(f"{raiz}{octava}")
    tercera = 4 if tipo == "M" else 3
    return [f0, f0 * 2 ** (tercera / 12), f0 * 2 ** (7 / 12)]


def sintetizar_musica(dur: float, estilo: str = "romantica", semilla: int = 1) -> np.ndarray:
    bpm, acordes, onda_lead, vol = ESTILOS_MUSICA.get(estilo, ESTILOS_MUSICA["alegre"])
    spb = 60.0 / bpm
    n = int(dur * SR) + 1
    out = np.zeros(n)
    rng = np.random.default_rng(semilla)
    compas = 4 * spb
    k = 0
    while k * compas < dur:
        raiz, tipo = acordes[k % len(acordes)]
        t0 = k * compas
        bajo = _acorde(raiz, tipo, 2)[0]
        for b in range(8):   # bajo en corcheas (triangular)
            f = bajo * (2 if b % 2 else 1) if estilo != "romantica" else bajo
            _mezclar(out, _nota(f, spb * 0.48, "triangular", vol * 1.2, caida=3), int((t0 + b * spb / 2) * SR))
        arp = _acorde(raiz, tipo, 4)
        for s in range(16):   # arpegio en semicorcheas (pulso fino, bajito)
            f = arp[[0, 1, 2, 1][s % 4]] * (2 if s >= 8 and estilo == "alegre" else 1)
            _mezclar(out, _nota(f, spb / 4 * 0.9, "pulso", vol * 0.35, caida=10, duty=0.125), int((t0 + s * spb / 4) * SR))
        mel = _acorde(raiz, tipo, 5)
        for b in range(4):    # melodía: notas del acorde, larga al final del compás
            if rng.random() < 0.2 and b != 0:
                continue
            f = mel[int(rng.integers(0, 3))]
            d = spb * (2 if b == 2 else 1) * 0.95
            _mezclar(out, _nota(f, d, onda_lead, vol * 0.9, caida=1.5, vibrato=0.8 if estilo == "romantica" else 0),
                     int((t0 + b * spb) * SR))
            if b == 2:
                break
        if estilo in ("alegre", "epica"):
            for b in range(8):   # hi-hat de ruido
                m = int(0.03 * SR)
                _mezclar(out, vol * 0.3 * _ruido(m, 100 + b, 1) * _env(m, caida=80), int((t0 + b * spb / 2) * SR))
        k += 1
    fade = min(1.5, dur / 4)
    t = np.arange(n) / SR
    out *= np.clip(t / 0.8, 0, 1) * np.clip((dur - t) / fade, 0, 1)
    return out


# ------------------------------------------------------------------ WAV + caché
def guardar_wav(x: np.ndarray, ruta: str) -> str:
    os.makedirs(os.path.dirname(ruta) or ".", exist_ok=True)
    pico = float(np.max(np.abs(x))) if len(x) else 0.0
    if pico > 0.98:
        x = x * (0.98 / pico)
    datos = (np.clip(x, -1, 1) * 32767).astype("<i2").tobytes()
    tmp = ruta + ".tmp"
    with wave.open(tmp, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(datos)
    os.replace(tmp, ruta)
    return ruta


def leer_wav(ruta: str) -> np.ndarray:
    with wave.open(ruta, "rb") as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float64) / 32767.0


def _clave(*partes) -> str:
    return hashlib.sha1(json.dumps([VERSION, *partes], sort_keys=True, ensure_ascii=False,
                                   default=str).encode("utf-8")).hexdigest()[:12]


def wav_blips(texto: str, cps: float, tb: dict, carpeta: str, emocion: str = "normal",
              prefijo: str = "voz") -> tuple[str, list[tuple[int, str]]]:
    """WAV del diálogo (t=0 = empieza a escribirse) y los onsets [(ms, letra)]. Con caché."""
    ruta = os.path.join(carpeta, f"{prefijo}_{_clave('blips', texto, cps, tb, emocion)}.wav")
    if os.path.isfile(ruta):
        ts = tiempos_letras(texto, cps, 0.0)
        return ruta, [(int(round(t * 1000)), c) for c, t in zip(texto, ts) if suena(c)]
    x, onsets = sintetizar_blips(texto, cps, tb, emocion)
    return guardar_wav(x, ruta), onsets


def wav_sfx(tipo: str, carpeta: str) -> tuple[str, float]:
    t = nombre_sfx(tipo)
    if not t:
        raise ValueError(f"sfx desconocido '{tipo}' (hay: {', '.join(SFX)})")
    ruta = os.path.join(carpeta, f"sfx_{t}_{_clave('sfx', t)}.wav")
    if not os.path.isfile(ruta):
        guardar_wav(SFX[t](), ruta)
    with wave.open(ruta, "rb") as w:
        return ruta, w.getnframes() / SR


def wav_musica(dur: float, carpeta: str, estilo: str = "romantica", semilla: int = 1) -> str:
    ruta = os.path.join(carpeta, f"musica_{estilo}_{_clave('mus', round(dur, 2), estilo, semilla)}.wav")
    if not os.path.isfile(ruta):
        guardar_wav(sintetizar_musica(dur, estilo, semilla), ruta)
    return ruta
