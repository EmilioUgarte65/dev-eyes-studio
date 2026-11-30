# -*- coding: utf-8 -*-
"""voz(texto, voz) -> WAV 48 kHz con tiempos de palabras y visemas (caché por hash).

    from videostudio.voces import voz
    r = voz("¡Hola, soy M!", "m")                 # id de una voz del perfil o una definición en línea
    r["ruta"], r["dur"], r["palabras"], r["visemas"], r["subtitulos"], r["srt"]
"""
from __future__ import annotations

import copy
import os
import threading

import numpy as np

from . import efectos as E
from . import motores, perfil, procedencia, tiempos
from .util import SR, VocesError, clave, dir_cache, escribir_wav, leer_json, escribir_json, normalizar_pico, remuestrear

_locks: dict[str, threading.Lock] = {}
_lk = threading.Lock()


def _lock(k):
    with _lk:
        return _locks.setdefault(k, threading.Lock())


def resolver_voz(voz) -> dict:
    """id del perfil, nombre de personaje o definición en línea -> definición completa."""
    if voz is None or voz == "":   # la narradora predeterminada (Fish si está configurado; si no, Kokoro)
        return perfil.obtener(perfil.narrador_defecto())
    if isinstance(voz, str):
        try:
            return perfil.obtener(voz)
        except VocesError:
            v = perfil.voz_de_personaje(voz)
            if v:
                return v
            raise
    d = copy.deepcopy(voz)
    if d.get("id") and not d.get("motor"):
        base = perfil.obtener(d["id"])
        return {**base, **d}
    if d.get("origen") == "clonada" or d.get("muestra") or (isinstance(d.get("voz"), dict) and d["voz"].get("muestra")):
        raise VocesError("Una voz clonada se usa por su id del perfil (no en línea)")
    d.setdefault("motor", "kokoro")
    d.setdefault("id", None)
    d.setdefault("origen", "en_linea")
    return d


def _ruta_audio(k: str) -> str:
    return os.path.join(dir_cache("tts"), f"{k}.wav")


def ruta_de(k: str) -> str | None:
    if not k or not all(c in "0123456789abcdef" for c in k):
        return None
    p = _ruta_audio(k)
    return p if os.path.isfile(p) else None


def resultado(k: str) -> dict | None:
    return leer_json(_ruta_audio(k) + ".json")


def voz(texto: str, voz=None, velocidad: float | None = None, tono: float | None = None, emocion: str | None = None,
        efectos=None, alinear: str = "auto", proyecto: str | None = None, marca: bool = True, progreso=None) -> dict:
    """Genera (o toma de la caché) la locución. `efectos` se SUMA a los de la voz (lista o nombre de cadena).
    alinear: "auto" (tiempos del motor o estimados) | "whisper" (refina con faster-whisper si coincide)."""
    texto = " ".join((texto or "").split())
    if not texto:
        raise VocesError("Texto vacío")
    if len(texto) > 5000:
        raise VocesError("Texto demasiado largo (máx. 5000 caracteres por locución)")
    d = resolver_voz(voz)
    from .tomas import limpiar_etiquetas
    texto_vis = limpiar_etiquetas(texto) or texto      # lo que se ve y se subtitula (sin [etiquetas] de emoción)
    m = motores.motor(d.get("motor", "kokoro"))
    disp = m.disponible()
    if not disp.get("ok"):
        raise VocesError(f"{m.nombre}: {disp.get('motivo')}")
    if d.get("origen") == "clonada":
        from .clonacion import verificar_uso
        verificar_uso(d, texto, proyecto)

    vel = float(velocidad if velocidad is not None else d.get("velocidad", 1.0))
    st = float(tono if tono is not None else d.get("tono", 0.0))
    emo = emocion or d.get("emocion") or "neutral"
    cadena = E.validar(perfil.resolver_cadena(d.get("efectos")) or []) + E.validar(perfil.resolver_cadena(efectos) or [])
    emo_motor = None
    if m.capacidades.get("emocion"):
        emo_motor = emo
    elif emo in E.ESTILOS:
        es = E.ESTILOS[emo]
        vel *= es["velocidad"]
        st += es["semitonos"]
        cadena = [dict(x) for x in es["efectos"]] + cadena
    if abs(st) > 1e-3:
        cadena = [{"tipo": "tono", "semitonos": round(st, 2), "formantes": d.get("formantes", "preservar")}] + cadena
    vel_motor = float(min(2.0, max(0.5, vel)))

    voz_motor = d.get("voz") or m.voz_defecto()
    k = clave("tts", m.id, voz_motor, texto, round(vel_motor, 3), emo_motor, cadena, d.get("opciones") or {}, alinear, marca)
    ruta = _ruta_audio(k)
    with _lock(k):
        r = resultado(k)
        if r and os.path.isfile(ruta):
            return {**r, "desde_cache": True}
        if progreso:
            progreso(0, 1, f"Generando voz con {m.nombre}")
        # las [etiquetas] de emoción solo las entiende Fish; a los demás motores (que las leerían en voz alta y
        # desalinearían los tiempos) les llega el texto limpio
        texto_motor = texto if m.id == "fish" else texto_vis
        s = m.sintetizar(texto_motor, voz_motor, velocidad=vel_motor, emocion=emo_motor, opciones=d.get("opciones"),
                         progreso=progreso)
        x = np.asarray(s.audio, dtype=np.float32).reshape(-1)
        if s.fonemas:
            pal, fuente_t = tiempos.palabras_desde_fonemas(texto_vis, s.fonemas), "fonemas"
        elif s.caracteres:
            pal, fuente_t = tiempos.palabras_desde_caracteres(texto_vis, *s.caracteres), "caracteres"
        else:
            pal, fuente_t = tiempos.estimar(texto_vis, x, s.sr), "estimados"
        if not pal:
            pal, fuente_t = tiempos.estimar(texto_vis, x, s.sr), "estimados"
        x = remuestrear(x, s.sr, SR)
        y, factor = E.aplicar(x, SR, cadena)
        if abs(factor - 1) > 1e-6:
            pal = tiempos.escalar(pal, factor)
        y = normalizar_pico(y, -1.0)
        if marca:
            y = procedencia.marcar(y, SR)
        escribir_wav(ruta, y, SR)
        if alinear == "whisper":
            p2 = tiempos.refinar_whisper(texto_vis, ruta, pal)
            if p2 is not pal:
                pal, fuente_t = p2, "whisper"
        dur = round(len(y) / SR, 3)
        cues, srt = tiempos.a_srt(pal)
        info_voz = {"id": d.get("id"), "nombre": d.get("nombre"), "motor": m.id, "voz": voz_motor,
                    "personaje": d.get("personaje"), "origen": d.get("origen", "predefinida")}
        procedencia.registrar(ruta, {"texto": texto, "motor": m.id, "voz": voz_motor if isinstance(voz_motor, str) else "mezcla",
                                     "voz_id": d.get("id"), "origen": d.get("origen", "predefinida"),
                                     "consentimiento": d.get("consentimiento"), "efectos": cadena, "marca_agua": marca,
                                     "motor_marca": s.info.get("marca_perth", False)})
        r = {"id": k, "ruta": ruta, "url": f"/api/voces/audio/{k}.wav", "texto": texto_vis, "texto_motor": texto,
             "dur": dur, "sr": SR,
             "palabras": pal, "visemas": tiempos.visemas(pal), "subtitulos": cues, "srt": srt, "tiempos": fuente_t,
             "voz": info_voz, "velocidad": round(vel_motor, 3), "emocion": emo, "efectos": cadena,
             "sintetica": True, "clonada": d.get("origen") == "clonada", "consentimiento": d.get("consentimiento")}
        escribir_json(ruta + ".json", r)
        if d.get("origen") == "clonada":
            procedencia.auditar("generar_clonada", voz=d.get("id"), consentimiento=d.get("consentimiento"),
                                proyecto=proyecto, texto=texto[:200], audio=k)
        return {**r, "desde_cache": False}


def dialogo(lineas: list[dict], pausa: float = 0.35, **kw) -> dict:
    """Varias líneas [{"voz": "m", "texto": "..."}, ...] -> lista de resultados con su `en` relativo (para un plan)."""
    out, t = [], 0.0
    for ln in lineas:
        r = voz(ln["texto"], ln.get("voz"), emocion=ln.get("emocion"), efectos=ln.get("efectos"), **kw)
        out.append({**r, "en": round(t, 3)})
        t += r["dur"] + float(ln.get("pausa", pausa))
    return {"lineas": out, "dur": round(t - pausa if out else 0, 3)}
