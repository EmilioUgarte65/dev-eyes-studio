# -*- coding: utf-8 -*-
"""Clonación de voces reales SOLO con consentimiento registrado (mismo criterio que el reemplazo de cara/deepfake).

Flujo:
 1. registrar_consentimiento(...)  nombre de la persona, fecha, alcance (qué usos y en qué proyectos), quién registra,
    relación con la empresa, declaraciones obligatorias, muestra de voz y (opcional) autorización firmada y/o una
    grabación de la persona diciendo la frase de consentimiento (se verifica con whisper si está disponible).
 2. clonar_voz(consentimiento, nombre, motor)  -> voz del perfil con origen "clonada". Sin consentimiento vigente
    con alcance "clonar" no se activa. Motores: chatterbox (local, venv aparte) o elevenlabs (de pago, opcional).
 3. Cada uso pasa por verificar_uso(): consentimiento vigente, no vencido, proyecto dentro del alcance y texto sin
    contenido prohibido. Todo queda en la auditoría y el audio lleva marca inaudible + metadatos + ficha.
 4. revocar(id): las voces que dependen de él dejan de funcionar al instante.
Prohibido: figuras públicas, personas ajenas al equipo o la empresa, menores sin tutor, contenido sexual,
difamatorio o engañoso (suplantación, fraude).
"""
from __future__ import annotations

import datetime as _dt
import os
import re
import shutil
import unicodedata
import uuid

from . import perfil, procedencia
from .util import VocesError, dir_perfil_voces, escribir_json, leer_json, leer_wav, sha256_archivo

DECLARACIONES = {
    "es_del_equipo": "La persona es del equipo o de la empresa (no es figura pública ni ajena)",
    "mayor_de_edad": "Es mayor de edad (o firma su madre, padre o tutor)",
    "acepta_ia": "Sabe que su voz se reproducirá con IA y lo acepta para el alcance indicado",
    "puede_revocar": "Sabe que puede revocar el permiso en cualquier momento",
    "sin_uso_enganoso": "No se usará para contenido sexual, difamatorio o engañoso, ni para suplantarla",
}
USOS = ["clonar", "narracion", "personaje", "publicidad", "interno"]
FRASE = "Yo, {nombre}, autorizo a la empresa a crear y usar una versión sintética de mi voz para {alcance}."
_PROHIBIDO = ["porno", "sexual", "desnud", "erotic", "difam", "calumni", "fraude", "estafa", "suplant",
              "contraseña", "transferencia bancaria", "deposita", "soy el presidente", "soy la presidenta"]


def _dir() -> str:
    d = os.path.join(dir_perfil_voces(), "consentimientos")
    os.makedirs(d, exist_ok=True)
    return d


def _ruta(cid: str) -> str:
    if not re.fullmatch(r"c_[0-9a-f]{12}", cid or ""):
        raise VocesError("Consentimiento inválido")
    return os.path.join(_dir(), cid, "consentimiento.json")


def _norm(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", (s or "").lower()) if not unicodedata.combining(c))


def listar() -> list[dict]:
    out = []
    for cid in sorted(os.listdir(_dir())):
        c = leer_json(os.path.join(_dir(), cid, "consentimiento.json"))
        if c:
            out.append({**c, "vigente": vigente(c)[0], "motivo": vigente(c)[1]})
    return out


def obtener(cid: str) -> dict:
    c = leer_json(_ruta(cid))
    if not c:
        raise VocesError(f"No existe el consentimiento {cid}")
    return c


def vigente(c: dict, uso: str | None = None, proyecto: str | None = None) -> tuple[bool, str]:
    if c.get("revocado"):
        return False, f"revocado el {c['revocado']['fecha']}"
    hoy = _dt.date.today().isoformat()
    if c.get("vence") and c["vence"] < hoy:
        return False, f"vencido el {c['vence']}"
    if uso and uso not in c.get("usos", []):
        return False, f"el alcance no incluye «{uso}»"
    if proyecto and c.get("proyectos") not in (None, "todos", ["todos"]) and proyecto not in c.get("proyectos", []):
        return False, f"el alcance no incluye el proyecto «{proyecto}»"
    return True, ""


def registrar_consentimiento(nombre: str, fecha: str, alcance: str, registrado_por: str, relacion: str,
                             declaraciones: dict, muestra: str, usos: list[str] | None = None,
                             proyectos: list[str] | str = "todos", vence: str | None = None,
                             autorizacion: str | None = None, frase_grabada: str | None = None,
                             verificar_frase: bool = True) -> dict:
    nombre, alcance = (nombre or "").strip(), (alcance or "").strip()
    if len(nombre) < 3:
        raise VocesError("Falta el nombre completo de la persona")
    if len(alcance) < 5:
        raise VocesError("Describe el alcance (para qué y dónde se usará la voz)")
    if not (registrado_por or "").strip():
        raise VocesError("Falta quién registra el consentimiento")
    try:
        f = _dt.date.fromisoformat(fecha)
    except (TypeError, ValueError):
        raise VocesError("Fecha inválida (AAAA-MM-DD)")
    if f > _dt.date.today():
        raise VocesError("La fecha del consentimiento no puede ser futura")
    if vence:
        try:
            if _dt.date.fromisoformat(vence) <= f:
                raise VocesError("La fecha de vencimiento debe ser posterior a la del consentimiento")
        except ValueError:
            raise VocesError("Vencimiento inválido (AAAA-MM-DD)")
    faltan = [k for k in DECLARACIONES if not (declaraciones or {}).get(k)]
    if faltan:
        raise VocesError("Faltan declaraciones obligatorias: " + "; ".join(DECLARACIONES[k] for k in faltan))
    usos = [u for u in (usos or ["clonar", "narracion"]) if u in USOS]
    if "clonar" not in usos:
        usos.insert(0, "clonar")
    if not muestra or not os.path.isfile(muestra):
        raise VocesError("Falta la muestra de voz (WAV/MP3 de 10 s a 5 min)")
    try:
        x, sr = leer_wav(muestra)
        dur = len(x) / sr
    except Exception:
        from videostudio.voz.util import decodificar
        x, sr = decodificar(muestra, sr=24000, alinear=False), 24000
        dur = len(x) / sr
    if not (5 <= dur <= 300):
        raise VocesError(f"La muestra dura {dur:.1f} s: debe durar entre 5 s y 5 min (ideal 10-30 s, sin música)")

    cid = "c_" + uuid.uuid4().hex[:12]
    d = os.path.join(_dir(), cid)
    os.makedirs(d)
    ext = os.path.splitext(muestra)[1].lower() or ".wav"
    m_dest = os.path.join(d, "muestra" + ext)
    shutil.copy2(muestra, m_dest)
    reg = {"id": cid, "nombre": nombre, "fecha": fecha, "alcance": alcance, "usos": usos, "proyectos": proyectos,
           "vence": vence, "registrado_por": registrado_por.strip(), "relacion": relacion,
           "declaraciones": {k: True for k in DECLARACIONES}, "muestra": m_dest, "muestra_sha256": sha256_archivo(m_dest),
           "muestra_dur": round(dur, 2), "creado": _dt.datetime.now().isoformat(timespec="seconds"), "revocado": None,
           "frase": FRASE.format(nombre=nombre, alcance=alcance), "verificacion": "casilla"}
    if autorizacion:
        if not os.path.isfile(autorizacion):
            raise VocesError("No existe el archivo de autorización")
        a_dest = os.path.join(d, "autorizacion" + os.path.splitext(autorizacion)[1].lower())
        shutil.copy2(autorizacion, a_dest)
        reg["autorizacion"], reg["autorizacion_sha256"] = a_dest, sha256_archivo(a_dest)
        reg["verificacion"] = "documento"
    if frase_grabada:
        g_dest = os.path.join(d, "frase" + os.path.splitext(frase_grabada)[1].lower())
        shutil.copy2(frase_grabada, g_dest)
        reg["frase_grabada"] = g_dest
        if verificar_frase:
            reg["frase_verificada"] = _verificar_frase(g_dest, nombre)
            if reg["frase_verificada"].get("ok"):
                reg["verificacion"] = "voz" if reg["verificacion"] == "casilla" else reg["verificacion"] + "+voz"
    escribir_json(os.path.join(d, "consentimiento.json"), reg)
    procedencia.auditar("consentimiento_registrado", consentimiento=cid, persona=nombre, alcance=alcance, usos=usos,
                        registrado_por=reg["registrado_por"], verificacion=reg["verificacion"])
    return reg


def _verificar_frase(ruta: str, nombre: str) -> dict:
    """Transcribe la frase grabada y comprueba que diga «autorizo» y el nombre de la persona."""
    try:
        from videostudio.voz.subtitulos import transcribir
        t = " ".join(s["texto"] for s in transcribir(ruta).get("segmentos", []))
    except Exception as e:
        return {"ok": False, "motivo": f"sin whisper: {e}"[:200]}
    tn = _norm(t)
    pal = [p for p in _norm(nombre).split() if len(p) > 2]
    ok = "autoriz" in tn and any(p in tn for p in pal)
    return {"ok": ok, "transcripcion": t[:400], "motivo": "" if ok else "no se oyó «autorizo» y el nombre"}


def revocar(cid: str, motivo: str = "", por: str = "") -> dict:
    c = obtener(cid)
    c["revocado"] = {"fecha": _dt.date.today().isoformat(), "motivo": motivo, "por": por}
    escribir_json(_ruta(cid), c)
    procedencia.auditar("consentimiento_revocado", consentimiento=cid, persona=c["nombre"], motivo=motivo, por=por)
    return c


def clonar_voz(cid: str, nombre_voz: str, motor: str = "chatterbox", vid: str | None = None,
               opciones: dict | None = None) -> dict:
    from .motores import motor as _motor
    c = obtener(cid)
    ok, motivo = vigente(c, "clonar")
    if not ok:
        raise VocesError(f"Clonación bloqueada: consentimiento {motivo}")
    if motor not in ("chatterbox", "elevenlabs"):
        raise VocesError("La clonación solo está disponible con Chatterbox (local) o ElevenLabs (de pago)")
    m = _motor(motor)
    if not m.disponible()["ok"]:
        raise VocesError(f"{m.nombre}: {m.disponible()['motivo']}")
    if sha256_archivo(c["muestra"]) != c["muestra_sha256"]:
        raise VocesError("La muestra registrada cambió después del consentimiento: registra uno nuevo")
    if motor == "elevenlabs":
        voz_motor = m.clonar(nombre_voz, [c["muestra"]], f"Voz de {c['nombre']} con consentimiento {cid}",
                             {"consentimiento": cid, "origen": "Dev-eyes Studio"})
    else:
        voz_motor = {"muestra": c["muestra"]}
    v = perfil.guardar({"nombre": nombre_voz, "motor": motor, "voz": voz_motor, "origen": "clonada", "consentimiento": cid,
                        "descripcion": f"Voz clonada de {c['nombre']} (consentimiento {c['fecha']}: {c['alcance']})",
                        "opciones": opciones or {}, "_desde_clonacion": True}, vid)
    procedencia.auditar("voz_clonada", consentimiento=cid, persona=c["nombre"], voz=v["id"], motor=motor)
    return v


def verificar_uso(voz: dict, texto: str, proyecto: str | None = None) -> None:
    cid = voz.get("consentimiento")
    if not cid:
        raise VocesError("Voz clonada sin consentimiento registrado: no se puede usar")
    c = obtener(cid)
    ok, motivo = vigente(c, None, proyecto)
    if not ok:
        procedencia.auditar("uso_bloqueado", voz=voz.get("id"), consentimiento=cid, motivo=motivo, proyecto=proyecto)
        raise VocesError(f"Voz bloqueada: el consentimiento de {c['nombre']} está {motivo}")
    tn = _norm(texto)
    malo = next((p for p in _PROHIBIDO if _norm(p) in tn), None)
    if malo:
        procedencia.auditar("uso_bloqueado", voz=voz.get("id"), consentimiento=cid, motivo=f"contenido: {malo}", proyecto=proyecto)
        raise VocesError("Texto bloqueado para voces clonadas (contenido sexual, difamatorio, engañoso o de suplantación)")
