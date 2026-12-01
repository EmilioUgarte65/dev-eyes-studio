# -*- coding: utf-8 -*-
"""Fish Audio (nube): la voz que elija cada usuario, con etiquetas de emoción por frase. Ninguna viene puesta.

    from videostudio.voces import voz
    r = voz("[excited] ¡Esto es Dev-eyes Studio!", "narrador_fish")      # voz del perfil (motor fish)
    r = voz("¡Aguas!", {"motor": "fish", "emocion": "shouting"})         # en línea: la voz elegida + [shouting]

    from videostudio.voces.motores import fish
    fish.config()                       # {configurada, activo, disponible, clave_de, modelo, velocidad, voz_defecto, voces}
    fish.config_guardar(clave="...")    # se guarda cifrada con DPAPI (Ajustes); nunca se devuelve
    fish.probar_clave()                 # {"ok": bool, "motivo": str}  (GET /model?self=true, no gasta créditos)

Llave (en este orden; la primera que exista gana):
  1. Ajustes de VideoStudio: `<carpeta de config>\\fish.key`, cifrada con DPAPI (`ajustes.sistema._dpapi`);
  2. variable de entorno `DEVEYES_FISH_KEY`;
  3. respaldo: el JSON que diga `DEVEYES_FISH_RESPALDO`, campo `fish_api_key` (sin esa variable no hay respaldo).
La llave nunca se imprime, no se guarda en el objeto del motor y no aparece en errores, registros ni respuestas.

Endpoints usados (verificados en docs.fish.audio el 9-nov-2026):
  POST /v1/tts      encabezados `Authorization: Bearer`, `model: s2.1-pro-free`; cuerpo {text, reference_id, format,
                    sample_rate, latency, chunk_length, normalize, prosody{speed 0.5–2.0, volume, normalize_loudness}}
  GET  /model       ?self=true&page_size=N -> {total, items[{_id, title, description, languages}]} (voces de tu cuenta)
Errores: 401 llave, 402 saldo, 403 permiso (no se reintentan); 429 y 5xx se reintentan con espera creciente (Fish no manda
Retry-After). Precio: s2.1-pro-free cuesta $0 (uso justo, para desarrollo); s2.1-pro y s2-pro, $15 por millón de bytes.
Fish no devuelve tiempos de palabras: el núcleo los estima o usa whisper; `voces.tomas` elige la mejor de varias tomas.
"""
from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import re
import time

import numpy as np

from ..util import SR, VocesError, dir_perfil_voces, escribir_json, leer_json, remuestrear
from .base import Motor, Sintesis

BASE = "https://api.fish.audio"
MODELO = "s2.1-pro-free"                   # el de TV: gratis (uso justo)
MODELOS = ("s2.1-pro-free", "s2.1-pro", "s2-pro", "s1", "drama-3")   # Fish manda lo desconocido a s2.1-pro (de pago)
VELOCIDAD = 1.0
_NO_SUGERIR = {"240b987161e4fbf8"}          # sha256 de voces que son de alguien: nunca se proponen
SR_PEDIDO = 44100                          # WAV de Fish: 8000–44100; se remuestrea a 48 kHz (util.SR)
# emociones del núcleo -> etiqueta de Fish S2 (entre corchetes, no se lee en voz alta)
ETIQUETA_DE_EMOCION = {"alegre": "happy", "emocionado": "excited", "triste": "sad", "enojado": "angry",
                       "calmado": "calm", "misterioso": "whispering"}
ETIQUETAS = ("excited", "shouting", "whispering", "curious", "proud", "confident", "happy", "sad", "angry", "calm",
             "surprised", "determined")
REINTENTOS = 3                             # además del primer intento (solo 429, 5xx y fallas de red)
_REINTENTABLES = {429, 500, 502, 503, 504}
_RE_ID = re.compile(r"[A-Za-z0-9_-]{8,64}")
_RE_ETIQUETA_INICIAL = re.compile(r"^\s*\[[^\]]+\]")

log = logging.getLogger(__name__)
_transporte = None    # pruebas: httpx.MockTransport
_dormir = time.sleep  # pruebas: sin esperas reales
_cache_cuenta: dict = {}


# ------------------------------------------------------------------ llave (nunca sale de este módulo)
def _ruta_clave() -> str:
    from videostudio.ajustes import config as _cfg
    return os.path.join(os.path.dirname(_cfg.ruta()), "fish.key")


def _ruta_respaldo() -> str | None:
    return os.environ.get("DEVEYES_FISH_RESPALDO") or None


def _leer_clave() -> tuple[str, str | None]:
    """(llave, de_donde) con de_donde en ajustes | entorno | respaldo | None."""
    try:
        with open(_ruta_clave(), "rb") as fh:
            datos = fh.read()
        if datos:
            if os.name == "nt":
                from videostudio.ajustes.sistema import _dpapi
                datos = _dpapi(datos, False)
            k = datos.decode("utf-8").strip()
            if k:
                return k, "ajustes"
    except FileNotFoundError:
        pass
    except Exception:  # noqa: BLE001 - archivo dañado o cifrado por otro usuario de Windows: se sigue con lo demás
        log.warning("Fish Audio: no se pudo descifrar la llave guardada en Ajustes; se ignora")
    k = (os.environ.get("DEVEYES_FISH_KEY") or "").strip()
    if k:
        return k, "entorno"
    ruta = _ruta_respaldo()
    if ruta:
        d = leer_json(ruta, {}) or {}
        k = str(d.get("fish_api_key") or "").strip() if isinstance(d, dict) else ""
        if k:
            return k, "respaldo"
    return "", None


def _guardar_clave(clave: str) -> None:
    clave = clave.strip()
    if len(clave) < 16 or any(c.isspace() for c in clave):
        raise VocesError("La llave de Fish Audio no parece válida (pega solo la llave, sin espacios)")
    if os.name == "nt":
        from videostudio.ajustes.sistema import _dpapi
        try:
            cifrada = _dpapi(clave.encode("utf-8"), True)
        except Exception:  # noqa: BLE001 - en Windows nunca se guarda en claro: se pide usar DEVEYES_FISH_KEY
            raise VocesError("No se pudo cifrar la llave en este equipo; usa la variable DEVEYES_FISH_KEY") from None
    else:                                    # Linux: archivo de la persona, solo ella lo lee (0600), fuera del proyecto
        cifrada = clave.encode("utf-8")
    ruta = _ruta_clave()
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    tmp = ruta + ".tmp"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as fh:
        fh.write(cifrada)
    os.replace(tmp, ruta)


def _borrar_clave() -> None:
    try:
        os.remove(_ruta_clave())
    except OSError:
        pass


def _ocultar(texto: str, clave: str) -> str:
    texto = str(texto or "")
    return texto.replace(clave, "***") if clave else texto


# ------------------------------------------------------------------ configuración (sin la llave)
def _ruta_cfg() -> str:
    return os.path.join(dir_perfil_voces(), "fish.json")


def _voces_cfg(c: dict) -> list[dict]:
    """Las que agregó el usuario."""
    propias = [v for v in (c.get("voces") or []) if isinstance(v, dict) and v.get("reference_id")]
    return [{**v, "de": "propia"} for v in propias]


def config() -> dict:
    """Estado público (nunca incluye la llave): configurada, activo, disponible, clave_de, modelo, velocidad, voces."""
    c = leer_json(_ruta_cfg(), {}) or {}
    k, de = _leer_clave()
    activo = bool(c.get("activo", True))
    return {"configurada": bool(k), "activo": activo, "disponible": bool(k) and activo, "clave_de": de,
            "modelo": c.get("modelo") or MODELO, "velocidad": float(c.get("velocidad") or VELOCIDAD),
            "voz_defecto": c.get("voz_defecto") or None, "voces": _voces_cfg(c), "modelos": list(MODELOS)}


def config_guardar(activo: bool | None = None, clave: str | None = None, modelo: str | None = None,
                   velocidad: float | None = None, voz_defecto: str | None = None, voces: list | None = None,
                   borrar_clave: bool = False) -> dict:
    """Guarda ajustes. `clave` va cifrada (DPAPI) a Ajustes; `clave=""` o `borrar_clave=True` la borra de Ajustes
    (el entorno y el respaldo siguen valiendo). `voces`: [{nombre, reference_id, descripcion}] propias."""
    c = leer_json(_ruta_cfg(), {}) or {}
    if modelo:
        if modelo not in MODELOS:
            raise VocesError(f"Modelo de Fish desconocido: {modelo} (usa uno de {', '.join(MODELOS)})")
        c["modelo"] = modelo
    if velocidad is not None:
        v = float(velocidad)
        if not 0.5 <= v <= 2.0:
            raise VocesError("La velocidad de Fish va de 0.5 a 2.0")
        c["velocidad"] = round(v, 3)
    if voz_defecto:
        if not _RE_ID.fullmatch(voz_defecto):
            raise VocesError("reference_id inválido")
        c["voz_defecto"] = voz_defecto
    if voces is not None:
        limpias = []
        for v in voces:
            rid = str((v or {}).get("reference_id") or "").strip()
            if not _RE_ID.fullmatch(rid):
                raise VocesError(f"reference_id inválido en la voz «{(v or {}).get('nombre', '')}»")
            limpias.append({"nombre": str(v.get("nombre") or rid)[:80], "reference_id": rid,
                            "descripcion": str(v.get("descripcion") or "")[:300]})
        c["voces"] = limpias
    if activo is not None:
        c["activo"] = bool(activo)
    if borrar_clave or clave == "":
        _borrar_clave()
    elif clave:
        _guardar_clave(clave)
    escribir_json(_ruta_cfg(), c)
    _cache_cuenta.clear()
    return config()


def usar_transporte(t) -> None:
    global _transporte
    _transporte = t
    _cache_cuenta.clear()


# ------------------------------------------------------------------ HTTP con reintentos
def _cliente(clave: str, modelo: str | None = None):
    import httpx
    h = {"Authorization": f"Bearer {clave}"}
    if modelo:
        h["model"] = modelo
    return httpx.Client(base_url=BASE, headers=h, transport=_transporte,
                        timeout=httpx.Timeout(connect=15.0, read=120.0, write=30.0, pool=15.0))


def _mensaje(r, clave: str) -> str:
    try:
        d = r.json()
        m = d.get("message") or d.get("detail") or d.get("reason") or ""
        m = m if isinstance(m, str) else json.dumps(m, ensure_ascii=False)
    except Exception:  # noqa: BLE001 - la respuesta de error no siempre es JSON
        m = r.text
    return _ocultar(m, clave)[:240]


def _pedir(metodo: str, ruta: str, *, clave: str, modelo: str | None = None, reintentos: int = REINTENTOS, **kw):
    """Hace la petición con reintentos en 429/5xx y fallas de red. Los errores nunca llevan la llave."""
    import httpx
    ultimo = ""
    for intento in range(reintentos + 1):
        try:
            with _cliente(clave, modelo) as cl:
                r = cl.request(metodo, ruta, **kw)
        except httpx.TransportError as e:
            ultimo = f"sin conexión ({type(e).__name__})"
            log.warning("Fish Audio %s %s: %s (intento %d)", metodo, ruta, ultimo, intento + 1)
        else:
            if r.status_code < 400:
                return r
            if r.status_code == 401:
                raise VocesError("Fish Audio rechazó la llave (401): revísala en Voces › Motores")
            if r.status_code == 402:
                raise VocesError("Fish Audio: sin saldo o créditos (402)")
            if r.status_code == 403:
                raise VocesError(f"Fish Audio: sin permiso para esa voz o modelo (403): {_mensaje(r, clave)}")
            ultimo = f"{r.status_code}: {_mensaje(r, clave)}"
            if r.status_code not in _REINTENTABLES:
                raise VocesError(f"Fish Audio {ultimo}")
            log.warning("Fish Audio %s %s: HTTP %d (intento %d)", metodo, ruta, r.status_code, intento + 1)
        if intento < reintentos:
            _dormir(min(30.0, 3.0 * (2 ** intento)))
    raise VocesError(f"Fish Audio no respondió bien tras {reintentos + 1} intento(s): {ultimo}")


def _decodificar(datos: bytes) -> tuple[np.ndarray, int]:
    """WAV o MP3 -> float32 mono. soundfile primero; si no puede (MP3 en libsndfile viejo), ffmpeg."""
    if not datos or len(datos) < 64:
        raise VocesError("Fish Audio devolvió un audio vacío")
    if datos[:1] in (b"{", b"[") or datos[:5].lower() in (b"<!doc", b"<html"):
        raise VocesError("Fish Audio devolvió texto en lugar de audio")
    try:
        import soundfile as sf
        x, sr = sf.read(io.BytesIO(datos), dtype="float32", always_2d=True)
        return x.mean(axis=1).astype(np.float32), int(sr)
    except Exception:  # noqa: BLE001 - formato que soundfile no lee: se intenta con ffmpeg
        pass
    import subprocess
    from ..util import FFMPEG
    p = subprocess.run([FFMPEG, "-hide_banner", "-nostdin", "-v", "error", "-i", "pipe:0", "-ac", "1", "-ar", str(SR),
                        "-f", "f32le", "pipe:1"], input=datos, capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if p.returncode != 0 or not p.stdout:
        raise VocesError("No pude leer el audio de Fish Audio")
    return np.frombuffer(p.stdout, dtype=np.float32).copy(), SR


def con_etiqueta(texto: str, emocion: str | None = None, etiqueta: str | None = None) -> str:
    """Pone la etiqueta de emoción al inicio si el texto no trae una. `etiqueta` manda sobre `emocion`;
    una emoción que no esté en ETIQUETA_DE_EMOCION y sea una palabra simple (p. ej. "shouting") se usa tal cual."""
    texto = (texto or "").strip()
    if _RE_ETIQUETA_INICIAL.match(texto):
        return texto
    e = (etiqueta or "").strip().strip("[]")
    if not e and emocion and emocion != "neutral":
        e = ETIQUETA_DE_EMOCION.get(emocion) or (emocion if re.fullmatch(r"[a-z][a-z ]{1,30}", emocion) else "")
    return f"[{e}] {texto}" if e else texto


def probar_clave() -> dict:
    """Comprueba la llave sin gastar créditos (lista 1 voz de tu cuenta)."""
    k, _ = _leer_clave()
    if not k:
        return {"ok": False, "motivo": "No hay llave de Fish Audio"}
    try:
        _pedir("GET", "/model", clave=k, reintentos=1, params={"self": "true", "page_size": 1})
        return {"ok": True, "motivo": "La llave funciona"}
    except VocesError as e:
        return {"ok": False, "motivo": _ocultar(str(e), k)}


def voces_de_la_cuenta(limite: int = 50) -> list[dict]:
    """Voces (modelos) de tu cuenta de Fish: GET /model?self=true. Se guardan 10 min en memoria."""
    if _cache_cuenta.get("t", 0) > time.time() - 600:
        return list(_cache_cuenta["v"])
    k, _ = _leer_clave()
    if not k:
        return []
    d = _pedir("GET", "/model", clave=k, reintentos=0,     # es solo una lista: sin esperas largas en la interfaz
               params={"self": "true", "page_size": max(1, min(100, int(limite)))}).json()
    out = [{"id": it["_id"], "nombre": it.get("title") or it["_id"], "descripcion": (it.get("description") or "")[:200],
            "idioma": ",".join(it.get("languages") or []) or None, "de": "cuenta"}
           for it in (d.get("items") or []) if isinstance(it, dict) and it.get("_id")]
    _cache_cuenta.update(t=time.time(), v=out)
    return list(out)


def conectar(clave: str) -> dict:
    """Prueba la clave y solo si funciona la guarda (una mala no borra la que ya servía). No gasta."""
    try:
        _pedir("GET", "/model", clave=str(clave).strip(), reintentos=1, params={"self": "true", "page_size": 1})
        config_guardar(clave=str(clave), activo=True)
    except VocesError as e:
        return {"ok": False, "motivo": str(e)}
    return {"ok": True, "motivo": ""}


def id_de(txt: str) -> str | None:
    """El id de una voz a partir del id, su liga (https://fish.audio/m/…) o un texto que la traiga."""
    m = re.search(r"\b[0-9a-f]{32}\b", str(txt or "").lower())
    return m.group(0) if m else None


def buscar_voces(texto: str = "", idioma: str = "es", n: int = 8) -> list[dict]:
    """Voces públicas de Fish para que el usuario escuche y elija: [{id, nombre, descripcion, usos, oir}]. No gasta."""
    k, _ = _leer_clave()
    if not k:
        raise VocesError("Primero hay que conectar la clave de Fish Audio")
    par = {"sort_by": "task_count", "page_size": "40", **({"title": texto.strip()} if texto.strip() else {}), **({"language": idioma} if idioma else {})}
    out = []
    for it in _pedir("GET", "/model", clave=k, reintentos=1, params=par).json().get("items") or []:
        i, t = str(it.get("_id") or ""), str(it.get("title") or "")
        if not i or it.get("type") != "tts" or it.get("state") != "trained" or it.get("dmca_taken_down") or "dexter" in t.lower() \
                or hashlib.sha256(i.encode()).hexdigest()[:16] in _NO_SUGERIR:
            continue
        out.append({"id": i, "nombre": t[:80], "descripcion": str(it.get("description") or "")[:140], "usos": it.get("task_count"), "oir": f"https://fish.audio/m/{i}/"})
        if len(out) >= n:
            break
    return out


class FishAudio(Motor):
    id = "fish"
    nombre = "Fish Audio (nube)"
    licencia = ("Servicio en la nube: s2.1-pro-free sin costo (uso justo, desarrollo); "
                "s2.1-pro de pago ($15 por millón de bytes)")
    local = False
    comercial = True
    # emocion=True: el núcleo le pasa la emoción y aquí se vuelve etiqueta [..] (no se procesa el audio con efectos)
    capacidades = {"emocion": True, "mezcla": False, "clonacion": False, "diseno": False, "tiempos": False}

    def __repr__(self) -> str:
        return "<FishAudio motor de voz>"

    def disponible(self) -> dict:
        c = config()
        if not c["configurada"]:
            return {"ok": False, "motivo": "Sin llave de Fish Audio: agrégala en Voces › Motores (o DEVEYES_FISH_KEY)"}
        if not c["activo"]:
            return {"ok": False, "motivo": "Hay llave, pero Fish Audio está desactivado"}
        return {"ok": True, "motivo": ""}

    def voces(self) -> list[dict]:
        c = config()
        out = [{"id": v["reference_id"], "nombre": v["nombre"], "descripcion": v.get("descripcion", ""), "idioma": "es",
                "de": v["de"]} for v in c["voces"]]
        if c["disponible"]:
            try:
                vistos = {v["id"] for v in out}
                out += [v for v in voces_de_la_cuenta() if v["id"] not in vistos]
            except VocesError as e:  # sin red o sin permiso: basta la lista manual
                log.info("Fish Audio: no se pudieron listar las voces de la cuenta (%s)", e)
        return out

    def voz_defecto(self) -> str | None:
        return config()["voz_defecto"]

    def sintetizar(self, texto, voz, velocidad=1.0, emocion=None, opciones=None, progreso=None) -> Sintesis:
        op = opciones or {}
        c = config()
        k, _ = _leer_clave()
        if not k or not c["activo"]:
            raise VocesError(self.disponible()["motivo"] or "Fish Audio no está disponible")
        rid = voz or c["voz_defecto"]
        if not isinstance(rid, str) or not _RE_ID.fullmatch(rid):
            raise VocesError("Falta elegir la voz de Fish Audio (reference_id)" if not rid else "Fish Audio necesita el reference_id de la voz (texto)")
        vel = float(min(2.0, max(0.5, velocidad if velocidad else c["velocidad"])))
        formato = op.get("formato", "wav")
        if formato not in ("wav", "mp3"):
            raise VocesError("Formato de Fish no soportado (wav o mp3)")
        modelo = op.get("modelo") or c["modelo"]
        if modelo not in MODELOS:
            raise VocesError(f"Modelo de Fish desconocido: {modelo}")
        texto_f = con_etiqueta(texto, emocion, op.get("etiqueta"))
        cuerpo = {"text": texto_f, "reference_id": rid, "format": formato, "sample_rate": SR_PEDIDO,
                  "latency": "normal", "chunk_length": 300, "normalize": True,
                  "prosody": {"speed": round(vel, 3), "volume": 0, "normalize_loudness": True}}
        if formato == "mp3":
            cuerpo["mp3_bitrate"] = 192
        for a, b in (("temperatura", "temperature"), ("top_p", "top_p")):
            if op.get(a) is not None:
                cuerpo[b] = float(op[a])
        if progreso:
            progreso(0, 1, "Pidiendo la voz a Fish Audio")
        r = _pedir("POST", "/v1/tts", clave=k, modelo=modelo, json=cuerpo)
        x, sr = _decodificar(r.content)
        x = remuestrear(x, sr, SR)
        return Sintesis(x, SR, info={"modelo": modelo, "voz": rid, "texto_motor": texto_f, "velocidad": round(vel, 3),
                                     "formato": formato, "sr_original": sr})
