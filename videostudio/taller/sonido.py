# -*- coding: utf-8 -*-
"""Elementos `sonido` del Taller: una RECETA declarativa (cero código) que se sintetiza con `musica_original`
(SFX por capas) o, solo si lo pidió el usuario o el plan aprobado, con una voz (`voces`, cuesta dinero).

    receta.json (deveyes-receta-sonido/1):
      {"motor": "musica_original", "sfx": "whoosh", "params": {"dur": 0.45}, "semilla": 3}
      {"motor": "musica_original", "capas": [{"sfx": "clic_ui", "t": 0.0, "gan_db": -4},
                                              {"sfx": "cristal", "t": 0.03, "params": {"granos": 30}},
                                              {"sfx": "notificacion", "t": 0.06, "gan_db": -8}],
       "ancla": 0.03, "dur_max": 1.2}
      {"motor": "voz", "texto": "¡Listo!", "voz": "<id de voz>"}

    r = render("assets/plugins/de.sfx_whoosh/1.0.0", "cache/whoosh.wav", semilla=0)
    r["ruta"], r["dur"], r["ancla"], r["pico_dbfs"]

`ancla` = segundo del archivo que debe caer en el evento visual (por defecto el ancla de la primera capa)."""
from __future__ import annotations

import hashlib
import json
import os

FORMATO = "deveyes-receta-sonido/1"
MOTORES = ("musica_original", "voz")
MAX_CAPAS = 8
MAX_DUR = 6.0


def _sfx():
    from videostudio.musica_original import sfx
    return sfx


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _validar_capa(c: dict, d: str) -> list[str]:
    e = []
    if not isinstance(c, dict):
        return [f"{d}: debe ser un objeto"]
    nombre = c.get("sfx")
    try:
        S = _sfx()
    except ImportError:
        return [f"{d}: musica_original no está disponible"]
    k = S.nombre_sfx(nombre) if isinstance(nombre, str) else None
    if not k:
        return [f"{d}.sfx: {nombre!r} no existe (hay: {', '.join(S.SFX)})"]
    validos = S.params_sfx(k)
    for p, v in (c.get("params") or {}).items():
        if p not in validos:
            e.append(f"{d}.params: '{k}' no acepta '{p}' (sí: {', '.join(validos)})")
        elif not (_num(v) or isinstance(v, bool) or (isinstance(v, (list, tuple)) and len(v) <= 12 and
                                                       all(_num(x) for x in v))):
            e.append(f"{d}.params.{p}: número, bool o lista corta de números")
        elif p == "dur" and _num(v) and not 0.02 <= v <= MAX_DUR:
            e.append(f"{d}.params.dur: entre 0.02 y {MAX_DUR} s")
    for k2, (a, b) in (("t", (0.0, 3.0)), ("desfase", (0.0, 3.0)), ("gan_db", (-40.0, 6.0)), ("pan", (-1.0, 1.0))):
        if k2 in c and not (_num(c[k2]) and a <= c[k2] <= b):
            e.append(f"{d}.{k2}: número entre {a:g} y {b:g}")
    extra = set(c) - {"sfx", "params", "t", "desfase", "gan_db", "pan", "semilla"}
    if extra:
        e.append(f"{d}: claves desconocidas {', '.join(sorted(extra))}")
    return e


def validar_receta(r, manifest: dict | None = None) -> list[str]:
    """Errores de una receta de sonido (lista vacía = válida)."""
    if not isinstance(r, dict):
        return ["receta.json debe ser un objeto"]
    motor = r.get("motor")
    if motor not in MOTORES:
        return [f"receta.motor: {motor!r} (usa {' | '.join(MOTORES)})"]
    if motor == "voz":
        e = []
        t = r.get("texto")
        if not isinstance(t, str) or not 1 <= len(t) <= 200:
            e.append("receta.texto: 1-200 caracteres")
        if not isinstance(r.get("voz"), str) or len(r["voz"]) > 80:
            e.append("receta.voz: id de voz")
        return e
    e = []
    if "capas" in r:
        cs = r["capas"]
        if not isinstance(cs, list) or not 1 <= len(cs) <= MAX_CAPAS:
            return [f"receta.capas: lista de 1 a {MAX_CAPAS} capas"]
        for i, c in enumerate(cs):
            e += _validar_capa(c, f"capas[{i}]")
    elif "sfx" in r:
        e += _validar_capa({k: v for k, v in r.items() if k in ("sfx", "params", "gan_db", "pan", "semilla")},
                           "receta")
    else:
        return ["receta: falta 'sfx' o 'capas'"]
    for k, (a, b) in (("ancla", (0.0, MAX_DUR)), ("dur_max", (0.05, MAX_DUR)), ("gan_db", (-40.0, 6.0))):
        if k in r and not (_num(r[k]) and a <= r[k] <= b):
            e.append(f"receta.{k}: número entre {a:g} y {b:g}")
    if "semilla" in r and not isinstance(r["semilla"], (int, str)):
        e.append("receta.semilla: entero o texto")
    extra = set(r) - {"motor", "sfx", "params", "capas", "ancla", "dur_max", "gan_db", "pan", "semilla", "formato",
                      "nota"}
    if extra:
        e.append(f"receta: claves desconocidas {', '.join(sorted(extra))}")
    return e


def _receta_de(origen) -> tuple[dict, str]:
    """(receta, huella) desde una carpeta, un Elemento/Plugin o un dict."""
    if isinstance(origen, dict):
        return origen, hashlib.sha256(json.dumps(origen, sort_keys=True).encode()).hexdigest()[:16]
    carpeta = getattr(origen, "carpeta", origen)
    with open(os.path.join(carpeta, "receta.json"), encoding="utf-8") as fh:
        r = json.load(fh)
    return r, hashlib.sha256(json.dumps(r, sort_keys=True).encode()).hexdigest()[:16]


def sintetizar(origen, *, semilla=0, permitir_voz: bool = False):
    """(señal estéreo float32 N×2 a 48 kHz, ancla en s). Lanza ValueError."""
    import numpy as np
    r, _ = _receta_de(origen)
    errs = validar_receta(r)
    if errs:
        raise ValueError("receta inválida: " + "; ".join(errs[:4]))
    if r["motor"] == "voz":
        if not permitir_voz:
            raise ValueError("una receta de voz cuesta dinero: solo se renderiza si la pidió el usuario o el plan "
                             "aprobado (permitir_voz=True)")
        raise ValueError("la voz se genera con videostudio.voces desde el plan (no en el Taller)")
    S = _sfx()
    sr = 48000
    capas = r.get("capas") or [{k: v for k, v in r.items() if k in ("sfx", "params", "gan_db", "pan")}]
    sem = r.get("semilla", semilla)
    trozos, ancla0 = [], None
    for i, c in enumerate(capas):
        x, ancla = S.sintetizar_sfx(c["sfx"], semilla=f"{sem}:{i}:{c.get('semilla', 0)}", **dict(c.get("params") or {}))
        g = 10 ** (float(c.get("gan_db", 0.0)) / 20)
        pan = float(c.get("pan", 0.0))
        x = x.astype(np.float32) * g
        if pan:
            x[:, 0] *= min(1.0, 1.0 - pan)
            x[:, 1] *= min(1.0, 1.0 + pan)
        t = float(c.get("t", c.get("desfase", 0.0)))
        trozos.append((int(round(t * sr)), x))
        if ancla0 is None:
            ancla0 = t + float(ancla)
    n = max(a + x.shape[0] for a, x in trozos)
    if r.get("dur_max"):
        n = min(n, int(float(r["dur_max"]) * sr))
    y = np.zeros((n, 2), np.float32)
    for a, x in trozos:
        b = min(n, a + x.shape[0])
        if b > a:
            y[a:b] += x[: b - a]
    fade = min(n, int(0.006 * sr))
    if fade > 1:
        y[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)[:, None]
    pk = float(np.abs(y).max()) if n else 0.0
    if pk > 1e-9:
        y *= (10 ** (-1.0 / 20)) / pk                   # pico a −1 dBFS
        g = float(r.get("gan_db", 0.0))
        if g < 0:                                       # la receta puede pedir que quede más bajo, nunca más alto
            y *= 10 ** (g / 20)
    return y, float(r.get("ancla", ancla0 or 0.0))


def render(origen, salida_wav: str, *, semilla=0, permitir_voz: bool = False) -> dict:
    """Escribe el WAV (48 kHz estéreo 16 bits, pico −1 dBFS) → {ruta, dur, ancla, pico_dbfs, rms_dbfs}."""
    import numpy as np
    from videostudio.musica_original import dsp
    y, ancla = sintetizar(origen, semilla=semilla, permitir_voz=permitir_voz)
    os.makedirs(os.path.dirname(os.path.abspath(salida_wav)), exist_ok=True)
    tmp = salida_wav + ".tmp.wav"
    dsp.escribir_wav(tmp, y)
    os.replace(tmp, salida_wav)
    pk = float(np.abs(y).max()) if y.size else 0.0
    rms = float(np.sqrt(np.mean(y.astype(np.float64) ** 2))) if y.size else 0.0
    return {"ruta": os.path.abspath(salida_wav), "dur": round(y.shape[0] / 48000, 4), "ancla": round(ancla, 4),
            "pico_dbfs": round(float(20 * np.log10(max(pk, 1e-9))), 2),
            "rms_dbfs": round(float(20 * np.log10(max(rms, 1e-9))), 2)}


def en_carpeta(origen, carpeta: str, *, semilla=0) -> dict:
    """Como render() con nombre por hash (receta + semilla); reutiliza el WAV si ya existe (para M / audio_pro)."""
    r, h = _receta_de(origen)
    clave = hashlib.sha256(f"{h}:{semilla}".encode()).hexdigest()[:14]
    ruta = os.path.join(carpeta, f"taller_{clave}.wav")
    if os.path.isfile(ruta):
        import numpy as np
        from videostudio.musica_original import dsp
        y = dsp.leer_audio(ruta)
        _, ancla = sintetizar(origen, semilla=semilla) if r.get("ancla") is None else (None, float(r["ancla"]))
        return {"ruta": os.path.abspath(ruta), "dur": round(y.shape[0] / 48000, 4), "ancla": round(ancla, 4),
                "desde_cache": True, "pico_dbfs": round(float(20 * np.log10(max(float(np.abs(y).max()), 1e-9))), 2)}
    out = render(origen, ruta, semilla=semilla)
    out["desde_cache"] = False
    return out
