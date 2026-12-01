# -*- coding: utf-8 -*-
"""Voz primero: sintetiza cada escena, mide cuándo cae cada palabra y de ahí salen las duraciones y los golpes visuales.

`rapida` = una toma por escena (vista previa); `final` = tres tomas y se elige con whisper (render). Las tomas se guardan por contenido:
la de la vista previa es la primera del render, no se paga dos veces. Sin llave o sin internet la pieza sigue, con tiempos estimados y aviso.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from videostudio.engine import procesos

PRE, COLA, PRIMERA = 0.22, 0.42, 0.12          # aire antes y después de la voz en cada escena (s)
RITMO = 2.45                                   # palabras/s para estimar
FPS_ENV = 30
_RE_ET = re.compile(r"\[([^\]]*)\]")
_lock_w = threading.Lock()
MAX_TOMAS_FINAL = 3


def limpio(t: str) -> str:
    return " ".join(_RE_ET.sub(" ", str(t or "")).split())


def palabras_de(t: str) -> list[str]:
    return [w for w in limpio(t).split() if re.search(r"\w", w)]


def _peso(w: str) -> float:
    s = len(re.findall(r"[aeiouáéíóúü]+", w.lower())) or 1
    return 0.35 + s + (0.9 if re.search(r"[.…!?;:]$", w) else 0.45 if w.endswith(",") else 0)


def estimar(texto: str) -> dict:
    """Tiempos estimados por sílabas y pausas (sin audio)."""
    ws = palabras_de(texto)
    if not ws:
        return {"dur": 0.0, "palabras": []}
    extra = sum(0.25 for m in _RE_ET.findall(texto) if m.strip().lower() in ("laughing", "sighing", "break", "pause", "chuckling", "gasp"))
    ps = [_peso(w) for w in ws]
    k = len(ws) / RITMO / sum(ps)
    t, out = 0.04, []
    for w, p in zip(ws, ps):
        fin = 0.9 if re.search(r"[.…!?;:]$", w) else 0.45 if w.endswith(",") else 0
        d = (p - fin) * k
        out.append([re.sub(r"[^\wáéíóúüñÁÉÍÓÚÜÑ]+", "", w), round(t, 3), round(t + d, 3)])
        t += p * k
    return {"dur": round(t + extra, 3), "palabras": out}


def _cache(*p) -> str:
    return os.path.join(os.environ.get("DEVEYES_CACHE") or os.path.join(tempfile.gettempdir(), "deveyes_cache"), "movimiento_voz", *p)


def voz_de(pieza: dict):
    """Voz elegida en la pieza: False (sin voz) | id/definición | None (narrador por defecto)."""
    v = pieza.get("voz", True)
    if v is False:
        return False
    if isinstance(v, dict):
        return False if v.get("activa") is False else (v.get("voz") or v.get("id"))
    return v if isinstance(v, str) else None


def disponible(pieza: dict | None = None) -> tuple[bool, str]:
    try:
        from videostudio.voces import tomas
        tomas.generador(voz_de(pieza or {}) or None)
        return True, ""
    except Exception as ex:
        return False, str(ex)[:200]


def _clave(texto: str, ident: str, fon) -> str:
    return hashlib.sha1(json.dumps(["v2", texto, ident, fon], ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:20]


def _ident(pieza) -> str:
    """Identidad de la voz (sin red) para la caché."""
    try:
        from videostudio.voces import tomas
        return str(tomas.generador(voz_de(pieza) or None).clave)
    except Exception:
        return "sin_voz"


def _leer(k: str) -> dict | None:
    p = _cache(k + ".json")
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if os.path.isfile(d["ruta"]) else None
    except (OSError, ValueError, KeyError):
        return None


def _envolvente(ruta: str) -> list[float]:
    from videostudio.voces.util import leer_wav
    x, sr = leer_wav(ruta)
    x = np.asarray(x, np.float32).reshape(-1)
    n = max(1, int(sr / FPS_ENV))
    m = len(x) // n + 1
    e = np.array([np.sqrt(np.mean(x[i * n:(i + 1) * n] ** 2) + 1e-12) if len(x[i * n:(i + 1) * n]) else 0 for i in range(m)])
    p = np.percentile(e, 95) or 1
    return [round(float(v), 2) for v in np.clip((e / p - 0.12) / 0.8, 0, 1)]


def _fonetica(pieza) -> dict:
    v = pieza.get("voz")
    return dict(v.get("fonetica") or {}) if isinstance(v, dict) else {}


def _una(texto: str, pieza: dict, calidad: str, gen, n: int) -> dict:
    from videostudio.voces import tomas
    fon = _fonetica(pieza)
    k = _clave(texto, str(gen.clave), fon) + ("_f" if calidad == "final" else "_r")
    previo = _leer(k)
    if previo:
        return {**previo, "desde_cache": True}
    procesos.comprobar()
    oir = None
    if calidad == "final":
        base = tomas.transcriptor_whisper(os.environ.get("DEVEYES_TOMAS_WHISPER") or "small")
        if base:
            def oir(x, palabras=False):
                with _lock_w:
                    procesos.comprobar()
                    return base(x, palabras)
            oir.nombre = getattr(base, "nombre", "whisper")
    os.makedirs(_cache(), exist_ok=True)
    salida = _cache(k + ".wav")
    r = tomas.mejores_tomas(texto, gen, n=n, marca_fonetica=fon or None, velocidades=(float(gen.voz.get("velocidad") or 1.0),), transcriptor=oir, salida=salida, tono=calidad == "final")
    d = {"ruta": salida, "dur": r["dur"], "palabras": [[re.sub(r"[^\wáéíóúüñÁÉÍÓÚÜÑ]+", "", str(w)), round(a, 3), round(b, 3)] for w, a, b in r["palabras_guion"]],
         "env": _envolvente(salida), "fps_env": FPS_ENV, "tomas": r["total"], "validas": r["validas"], "lufs": r["lufs"], "aviso": r["aviso"], "calidad": calidad, "tiempos": r["tiempos"]}
    with open(_cache(k + ".json"), "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False)
    return {**d, "desde_cache": False}


def buscar(pieza: dict) -> dict[int, dict]:
    """Voces ya sintetizadas (la final manda sobre la rápida). No gasta ni usa red."""
    if voz_de(pieza) is False or not any(s.get("voz") for s in pieza.get("escenas", []) if isinstance(s, dict)):
        return {}
    ident, fon, out = _ident(pieza), _fonetica(pieza), {}
    for i, s in enumerate(pieza["escenas"]):
        t = _texto(s)
        if t:
            k = _clave(t, ident, fon)
            d = _leer(k + "_f") or _leer(k + "_r")
            if d:
                out[i] = d
    return out


def _texto(s: dict) -> str:
    v = s.get("voz")
    return " ".join(str(v).split()) if isinstance(v, str) else ""


def preparar(pieza: dict, *, calidad: str = "rapida", progreso=None) -> dict:
    """Sintetiza lo que falte. → {"ok", "tomas" (nuevas), "voces": {i: …}, "aviso"}"""
    lineas = [(i, _texto(s)) for i, s in enumerate(pieza.get("escenas", [])) if isinstance(s, dict) and _texto(s)]
    if voz_de(pieza) is False or not lineas:
        return {"ok": True, "tomas": 0, "voces": {}, "aviso": None}
    try:
        from videostudio.voces import tomas
        gen = tomas.generador(voz_de(pieza) or None)
        if voz_de(pieza) is None and gen.motor != "fish" and os.environ.get("DEVEYES_VOZ_LOCAL") != "1":
            raise RuntimeError("falta conectar Fish Audio (tu clave)")
    except Exception as ex:
        return {"ok": False, "tomas": 0, "voces": buscar(pieza), "aviso": f"Sin voz: {str(ex)[:160]}. El video usa tiempos estimados."}
    n = MAX_TOMAS_FINAL if calidad == "final" else 1
    tarea = procesos.actual()
    hechas, errores, voces = [0], [], {}

    def corre(par):
        i, t = par
        if tarea is not None:
            procesos._actual.set(tarea)
        try:
            d = _una(t, pieza, calidad, gen, n)
        except procesos.Cancelado:
            raise
        except Exception as ex:
            errores.append(str(ex)[:160])
            return
        voces[i] = d
        hechas[0] += 1
        if progreso:
            progreso(hechas[0] / len(lineas), f"Voz {hechas[0]} de {len(lineas)}")
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(corre, lineas))
    procesos.comprobar()
    nuevas = sum(v.get("tomas", 0) for v in voces.values() if not v.get("desde_cache"))
    av = None
    if errores:
        av = f"{len(errores)} frase(s) sin voz: {errores[0]}. Ahí se usan tiempos estimados."
        voces = {**buscar(pieza), **voces}
    return {"ok": not errores, "tomas": nuevas, "voces": voces, "aviso": av}


def aplicar(escena: dict, real: dict | None, primera: bool, ultima: bool) -> None:
    """Deja `voz` como dato para el dibujo y ajusta `dur`: la voz manda."""
    t = _texto(escena)
    if not t:
        escena.pop("voz", None)
        return
    e = real or estimar(t)
    t0 = PRIMERA if primera else PRE
    escena["voz"] = {"texto": limpio(t), "t0": t0, "dur": e["dur"], "palabras": e["palabras"], "estimada": real is None,
                     **({"env": e["env"], "fps_env": e.get("fps_env", FPS_ENV), "ruta": e["ruta"]} if real else {})}
    cola = COLA + float(escena.get("pausa") or 0) + (1.3 if ultima else 0)
    escena["dur"] = round(max(float(escena.get("dur") or 0) if escena.get("_dur_fija") else 0, t0 + e["dur"] + cola), 3)
    escena.pop("_dur_fija", None)


def pistas(p: dict) -> list[dict]:
    t, out = 0.0, []
    for s in p["escenas"]:
        v = s.get("voz")
        if isinstance(v, dict) and v.get("ruta") and os.path.isfile(v["ruta"]):
            out.append({"ruta": v["ruta"], "t": t + v["t0"], "dur": float(v.get("dur") or 0)})
        t += float(s["dur"])
    return out


def pista_b64(p: dict) -> str | None:
    """Narración completa en Opus (data URI chica) para la vista previa."""
    ps = pistas(p)
    if not ps:
        return None
    from videostudio.escenas.capa import ffmpeg_exe
    from videostudio.voces.util import leer_wav, SR
    dur = sum(float(s["dur"]) for s in p["escenas"])
    k = hashlib.sha1(json.dumps([[x["ruta"], round(x["t"], 3), os.path.getmtime(x["ruta"])] for x in ps] + [round(dur, 3)]).encode()).hexdigest()[:20]
    f = _cache(k + ".ogg")
    if not os.path.isfile(f):
        y = np.zeros(int(dur * SR) + 1, np.float32)
        for x in ps:
            a, sr = leer_wav(x["ruta"])
            a = np.asarray(a, np.float32).reshape(-1)
            i = int(x["t"] * SR)
            m = min(len(a), len(y) - i)
            if m > 0:
                y[i:i + m] += a[:m]
        import subprocess
        pr = procesos.popen([ffmpeg_exe(), "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-", "-c:a", "libopus", "-b:a", "40k", "-f", "ogg", f + ".tmp"],
                            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        pr.communicate(y.tobytes(), timeout=60)
        procesos.quitar(pr)
        if pr.returncode != 0:
            return None
        os.replace(f + ".tmp", f)
    with open(f, "rb") as fh:
        return base64.b64encode(fh.read()).decode("ascii")

