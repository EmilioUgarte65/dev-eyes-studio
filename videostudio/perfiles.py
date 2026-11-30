# -*- coding: utf-8 -*-
"""Perfiles de usuario (docs/perfiles.md): varios perfiles en la misma PC, como en Netflix o Chrome.

Cada perfil tiene su carpeta con lo PERSONAL y su propia carpeta de proyectos:

    %APPDATA%\\DevEyesStudio\\perfiles\\<id>\\
        perfil.json      nombre, color, avatar, PIN (hash), carpeta de proyectos y ajustes de IA del perfil
        prefs.json       espacio de trabajo, favoritos y recientes (lo que la interfaz quiera recordar)
        estilo.json      perfil de estilo (videostudio.estilo)
        plugins\\         plugins personales (videostudio.plugins)   · marca\\  kit de marca (videostudio.marca)
        plantillas\\      plantillas de proyecto propias              · plugins_ia.jsonl, fondos\\ …
    %APPDATA%\\DevEyesStudio\\empresa\\   biblioteca de EMPRESA compartida (kit de marca y plantillas); se puede
                                         apuntar a una carpeta de red (DEVEYES_EMPRESA_DIR o perfiles.json "empresa")

API central (la usan config, estilo, plugins, pipeline, marca y chat):

    from videostudio.perfiles import perfil_actual, carpeta_perfil, carpeta_proyectos
    perfil_actual()      -> {"id", "carpeta", "nombre", "color", "avatar", "carpeta_proyectos", "tiene_pin"}
    carpeta_perfil()     -> carpeta del perfil activo (se crea si falta)
    carpeta_proyectos()  -> carpeta de proyectos del perfil activo
    al_cambiar(fn)       -> fn(perfil) se llama al cambiar de perfil (para refrescar cachés propias)

El perfil activo es del PROCESO (la app es de escritorio): `activar()` pone DEVEYES_PERFIL (lo heredan los
subprocesos), DEVEYES_PROYECTOS y el resto de variables DEVEYES_* del perfil, y actualiza `PROYECTOS_DEFECTO` en los
módulos ya importados. Sin `activar()` (pruebas, línea de comandos) manda DEVEYES_PERFIL o "principal".

El perfil "principal" usa la carpeta de proyectos de siempre (Ajustes o `<app>\\proyectos`) y el config.json
global: la migración NO mueve proyectos. Los demás perfiles usan `<carpeta base>_<id>` (configurable).
Variables para pruebas: DEVEYES_PERFIL, DEVEYES_PERFILES_DIR, DEVEYES_EMPRESA_DIR, DEVEYES_PROYECTOS.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import re
import secrets
import shutil
import sys
import tempfile
import threading
import unicodedata
import zipfile

PERFIL_DEFECTO = "principal"
RAIZ_APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COLORES = ("#F5B82E", "#E8505B", "#4F8EF7", "#3DBE8B", "#A26BF5", "#F28C38", "#2EC4D6", "#E76AB8")
AVATARES = ("🎬", "🎮", "🎨", "🚀", "⭐", "🦊", "🐼", "🎧", "📣", "🏆", "💡", "🔥")
_LOCK = threading.RLock()
_migrado: set = set()
_oyentes: list = []
_estado = {"env_proyectos_orig": None, "capturado": False, "puesto": None}
_ID_RE = re.compile(r"[A-Za-z0-9_.-]{1,64}")


# ====================================================================== rutas
def dir_app() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "DevEyesStudio")


def dir_perfiles() -> str:
    return os.environ.get("DEVEYES_PERFILES_DIR") or os.path.join(dir_app(), "perfiles")


def _ruta_general() -> str:
    """perfiles.json: último perfil usado y carpeta de empresa (junto a la carpeta de perfiles)."""
    return os.path.join(os.path.dirname(dir_perfiles()), "perfiles.json")


def _leer_json(ruta: str, defecto=None):
    try:
        with open(ruta, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return defecto


def _escribir_json(ruta: str, d) -> None:
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(ruta), suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, ruta)


def general() -> dict:
    d = _leer_json(_ruta_general(), {})
    return d if isinstance(d, dict) else {}


def _guardar_general(cambios: dict) -> None:
    with _LOCK:
        d = general()
        d.update(cambios)
        _escribir_json(_ruta_general(), d)


def dir_empresa() -> str:
    """Biblioteca compartida por todos los perfiles (kit de marca y plantillas de empresa)."""
    d = (os.environ.get("DEVEYES_EMPRESA_DIR") or general().get("empresa")
         or os.path.join(os.path.dirname(dir_perfiles()), "empresa"))
    try:
        os.makedirs(d, exist_ok=True)
    except OSError:
        pass
    return d


def valido(pid: str | None) -> bool:
    return bool(pid) and bool(_ID_RE.fullmatch(pid)) and pid not in (".", "..")


def id_actual() -> str:
    pid = (os.environ.get("DEVEYES_PERFIL") or PERFIL_DEFECTO).strip()
    return pid if valido(pid) else PERFIL_DEFECTO


def carpeta_perfil(pid: str | None = None) -> str:
    pid = pid or id_actual()
    if not valido(pid):
        raise ValueError(f"Id de perfil no válido: {pid!r}")
    d = os.path.join(dir_perfiles(), pid)
    os.makedirs(d, exist_ok=True)
    if pid == PERFIL_DEFECTO and not os.environ.get("DEVEYES_PERFILES_DIR"):
        _migrar(d)
    return d


def _migrar(destino: str) -> None:
    """Mueve estilo.json y plugins\\ de la raíz de %APPDATA%\\DevEyesStudio al perfil principal (una vez)."""
    with _LOCK:
        if destino in _migrado:
            return
        _migrado.add(destino)
        raiz = dir_app()
        for nombre in ("estilo.json", "plugins"):
            viejo, nuevo = os.path.join(raiz, nombre), os.path.join(destino, nombre)
            if os.path.exists(viejo) and not os.path.exists(nuevo):
                try:
                    shutil.move(viejo, nuevo)
                except OSError:
                    pass


# ====================================================================== datos del perfil
def _ruta_meta(pid: str) -> str:
    return os.path.join(dir_perfiles(), pid, "perfil.json")


def existe(pid: str) -> bool:
    return valido(pid) and (pid == PERFIL_DEFECTO or os.path.isfile(_ruta_meta(pid)))


def leer(pid: str | None = None, privado: bool = False) -> dict:
    """Datos del perfil con defectos. privado=True incluye el hash del PIN."""
    pid = pid or id_actual()
    d = _leer_json(_ruta_meta(pid), {}) if valido(pid) else {}
    d = d if isinstance(d, dict) else {}
    out = {"id": pid, "nombre": d.get("nombre") or ("Principal" if pid == PERFIL_DEFECTO else pid),
           "color": d.get("color") or COLORES[0], "avatar": d.get("avatar") or "",
           "carpeta_proyectos": d.get("carpeta_proyectos") or "", "ajustes": d.get("ajustes") or {},
           "creado": d.get("creado"), "ultimo_uso": d.get("ultimo_uso"), "tiene_pin": bool(d.get("pin"))}
    if privado:
        out["pin"] = d.get("pin")
    return out


def _guardar_meta(pid: str, cambios: dict) -> dict:
    with _LOCK:
        d = _leer_json(_ruta_meta(pid), {}) or {}
        d.update(cambios)
        d.setdefault("creado", _ahora())
        d["id"] = pid
        _escribir_json(_ruta_meta(pid), d)
    return leer(pid)


def publico(p: dict) -> dict:
    q = {k: v for k, v in p.items() if k != "pin"}
    q["carpeta_proyectos_efectiva"] = carpeta_proyectos(p["id"], crear=False)
    q["activo"] = p["id"] == id_actual()
    return q


def listar() -> list[dict]:
    """Perfiles (sin datos privados). "principal" siempre existe y va primero."""
    ids = {PERFIL_DEFECTO}
    try:
        for n in os.listdir(dir_perfiles()):
            if valido(n) and os.path.isfile(_ruta_meta(n)):
                ids.add(n)
    except OSError:
        pass
    ps = [publico(leer(i)) for i in ids]
    ps.sort(key=lambda p: (p["id"] != PERFIL_DEFECTO, (p.get("creado") or ""), p["nombre"].lower()))
    return ps


def perfil_actual() -> dict:
    pid = id_actual()
    p = leer(pid)
    return {"id": pid, "carpeta": carpeta_perfil(pid), "nombre": p["nombre"], "color": p["color"],
            "avatar": p["avatar"], "carpeta_proyectos": carpeta_proyectos(pid, crear=False), "tiene_pin": p["tiene_pin"]}


def _ahora() -> str:
    return _dt.datetime.now().isoformat(timespec="seconds")


def _slug(nombre: str) -> str:
    s = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")[:40]
    return s or "perfil"


def _hash_pin(pin: str, sal: str | None = None) -> str:
    sal = sal or secrets.token_hex(8)
    h = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), sal.encode(), 120_000).hex()
    return f"pbkdf2${sal}${h}"


def _validar_pin(pin: str) -> str:
    pin = str(pin).strip()
    if not re.fullmatch(r"\d{4,8}", pin):
        raise ValueError("El PIN debe tener de 4 a 8 números")
    return pin


def verificar_pin(pid: str, pin: str | None) -> bool:
    guardado = leer(pid, privado=True).get("pin")
    if not guardado:
        return True
    try:
        _, sal, _h = guardado.split("$")
    except ValueError:
        return False
    return secrets.compare_digest(_hash_pin(str(pin or ""), sal), guardado)


def _normalizar(cambios: dict, pid: str | None) -> dict:
    out = {}
    if "nombre" in cambios:
        n = str(cambios["nombre"] or "").strip()[:40]
        if not n:
            raise ValueError("Escribe un nombre para el perfil")
        if any(p["id"] != pid and p["nombre"].lower() == n.lower() for p in listar()):
            raise ValueError(f"Ya hay un perfil llamado «{n}»")
        out["nombre"] = n
    if "color" in cambios:
        c = str(cambios["color"] or "")
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", c):
            raise ValueError("Color no válido (usa #RRGGBB)")
        out["color"] = c.upper()
    if "avatar" in cambios:
        a = str(cambios["avatar"] or "").strip()
        if len(a) > 8:
            raise ValueError("El avatar es un emoji o hasta 2 letras")
        out["avatar"] = a
    if "pin" in cambios:   # "" o None quita el PIN
        out["pin"] = _hash_pin(_validar_pin(cambios["pin"])) if cambios["pin"] else None
    if "carpeta_proyectos" in cambios:
        c = str(cambios["carpeta_proyectos"] or "").strip().strip('"')
        if c and not os.path.isabs(c):
            raise ValueError("La carpeta de proyectos debe ser una ruta completa")
        out["carpeta_proyectos"] = c
    return out


def crear(nombre: str, color: str | None = None, avatar: str | None = None, pin: str | None = None,
          carpeta_proyectos_: str | None = None) -> dict:
    with _LOCK:
        n = len(listar())
        datos = _normalizar({"nombre": nombre, "color": color or COLORES[n % len(COLORES)],
                             "avatar": avatar or "", **({"pin": pin} if pin else {}),
                             **({"carpeta_proyectos": carpeta_proyectos_} if carpeta_proyectos_ else {})}, None)
        base, pid, i = _slug(nombre), _slug(nombre), 2
        while pid == PERFIL_DEFECTO or os.path.exists(os.path.join(dir_perfiles(), pid)):
            pid, i = f"{base}_{i}", i + 1
        datos["creado"] = _ahora()
        p = _guardar_meta(pid, datos)
        os.makedirs(carpeta_proyectos(pid), exist_ok=True)
        return publico(p)


def editar(pid: str, cambios: dict, pin_actual: str | None = None) -> dict:
    if not existe(pid):
        raise KeyError(f"No existe el perfil {pid}")
    if "pin" in cambios and leer(pid)["tiene_pin"] and not verificar_pin(pid, pin_actual):
        raise PermissionError("PIN actual incorrecto")
    datos = _normalizar({k: v for k, v in cambios.items()
                         if k in ("nombre", "color", "avatar", "pin", "carpeta_proyectos")}, pid)
    p = _guardar_meta(pid, datos)
    if pid == id_actual() and "carpeta_proyectos" in datos:
        _propagar_proyectos()
    return publico(p)


def borrar(pid: str, conservar_proyectos: bool = True, pin: str | None = None) -> dict:
    """Nunca borra datos en silencio: la carpeta del perfil va a respaldos\\perfiles_borrados\\ y los proyectos se
    quedan donde están (conservar) o se mueven a una papelera junto a ellos (`.papelera_perfiles`)."""
    if pid == PERFIL_DEFECTO:
        raise ValueError("El perfil Principal no se puede borrar")
    if not existe(pid):
        raise KeyError(f"No existe el perfil {pid}")
    if not verificar_pin(pid, pin):
        raise PermissionError("PIN incorrecto")
    with _LOCK:
        proys = carpeta_proyectos(pid, crear=False)
        if pid == id_actual():
            activar(PERFIL_DEFECTO, forzar=True)
        sello = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        destino = os.path.join(dir_respaldos(), "perfiles_borrados", f"{pid}_{sello}")
        os.makedirs(os.path.dirname(destino), exist_ok=True)
        shutil.move(os.path.join(dir_perfiles(), pid), destino)
        info = {"ok": True, "perfil_respaldado_en": destino, "proyectos": proys, "proyectos_conservados": True}
        if not conservar_proyectos and os.path.isdir(proys) and os.listdir(proys):
            pap = os.path.join(os.path.dirname(proys), ".papelera_perfiles", f"{pid}_{sello}")
            os.makedirs(os.path.dirname(pap), exist_ok=True)
            shutil.move(proys, pap)
            info.update(proyectos_conservados=False, proyectos_en_papelera=pap)
        if general().get("ultimo") == pid:
            _guardar_general({"ultimo": PERFIL_DEFECTO})
        return info


# ====================================================================== ajustes de IA y preferencias
def ajustes(pid: str | None = None) -> dict:
    """Ajustes guardados en el perfil (modelo, esfuerzo, proveedor, idioma…): mandan sobre el config.json global."""
    return dict(leer(pid or id_actual()).get("ajustes") or {})


def guardar_ajustes(cambios: dict, pid: str | None = None) -> dict:
    pid = pid or id_actual()
    with _LOCK:
        aj = ajustes(pid)
        for k, v in cambios.items():
            if v in ("", None):
                aj.pop(k, None)
            else:
                aj[k] = v
        _guardar_meta(pid, {"ajustes": aj})
    return aj


def _ruta_prefs(pid: str) -> str:
    return os.path.join(dir_perfiles(), pid, "prefs.json")


def prefs(pid: str | None = None) -> dict:
    d = _leer_json(_ruta_prefs(pid or id_actual()), {})
    return d if isinstance(d, dict) else {}


def guardar_prefs(cambios: dict, pid: str | None = None) -> dict:
    """Mezcla claves de primer nivel (espacio, favoritos, ui…). Valor None borra la clave."""
    pid = pid or id_actual()
    with _LOCK:
        d = prefs(pid)
        for k, v in cambios.items():
            if v is None:
                d.pop(k, None)
            else:
                d[k] = v
        if len(json.dumps(d)) > 400_000:
            raise ValueError("Preferencias demasiado grandes")
        carpeta_perfil(pid)
        _escribir_json(_ruta_prefs(pid), d)
    return d


def registrar_reciente(tipo: str, valor: str, maximo: int = 20, pid: str | None = None) -> list:
    """Recientes por tipo ("proyectos", "plugins", "plantillas"…), el más nuevo primero."""
    pid = pid or id_actual()
    with _LOCK:
        rec = prefs(pid).get("recientes") or {}
        lst = [x for x in rec.get(tipo, []) if x.get("v") != valor]
        lst.insert(0, {"v": valor, "ts": _ahora()})
        rec[tipo] = lst[:maximo]
        guardar_prefs({"recientes": rec}, pid)
        return rec[tipo]


# ====================================================================== carpeta de proyectos
def _global_carpeta() -> str:
    try:
        from videostudio.ajustes import config
        return (config.guardados_globales().get("carpeta_proyectos") or "").strip()
    except Exception:
        return ""


def base_proyectos() -> str:
    """Carpeta de proyectos de siempre (la del perfil Principal)."""
    g = _global_carpeta()
    if g:
        return g
    e = os.environ.get("DEVEYES_PROYECTOS")
    if e and e != _estado["puesto"]:
        return e
    if _estado["capturado"] and _estado["env_proyectos_orig"]:
        return _estado["env_proyectos_orig"]
    return os.path.join(RAIZ_APP, "proyectos")


def carpeta_proyectos(pid: str | None = None, crear: bool = True) -> str:
    pid = pid or id_actual()
    propia = leer(pid).get("carpeta_proyectos") if pid != PERFIL_DEFECTO else ""
    if propia:
        d = propia
    elif pid == PERFIL_DEFECTO:
        d = base_proyectos()
    else:
        b = os.path.normpath(base_proyectos())
        d = os.path.join(os.path.dirname(b), f"{os.path.basename(b)}_{pid}")
    if crear:
        try:
            os.makedirs(d, exist_ok=True)
        except OSError:
            pass
    return os.path.abspath(d)


def _propagar_proyectos() -> str:
    """Pone la carpeta de proyectos del perfil activo en DEVEYES_PROYECTOS y en `PROYECTOS_DEFECTO` de los módulos
    de videostudio ya importados (server, editor_api, pipeline…), sin tocar su código."""
    if not _estado["capturado"]:
        _estado.update(capturado=True, env_proyectos_orig=os.environ.get("DEVEYES_PROYECTOS"))
    ruta = carpeta_proyectos()
    os.environ["DEVEYES_PROYECTOS"] = ruta
    _estado["puesto"] = ruta
    for nombre, mod in list(sys.modules.items()):
        if nombre.startswith("videostudio") and mod is not None and isinstance(getattr(mod, "PROYECTOS_DEFECTO", None), str):
            try:
                setattr(mod, "PROYECTOS_DEFECTO", ruta)
            except Exception:
                pass
    return ruta


# ====================================================================== activar / arrancar
def al_cambiar(fn) -> None:
    if fn not in _oyentes:
        _oyentes.append(fn)


def activar(pid: str, pin: str | None = None, forzar: bool = False) -> dict:
    """Cambia el perfil activo del proceso. PermissionError si el PIN no coincide."""
    if not existe(pid):
        raise KeyError(f"No existe el perfil {pid}")
    if not forzar and not verificar_pin(pid, pin):
        raise PermissionError("PIN incorrecto")
    with _LOCK:
        os.environ["DEVEYES_PERFIL"] = pid
        carpeta_perfil(pid)
        if pid != PERFIL_DEFECTO or os.path.isfile(_ruta_meta(pid)):
            _guardar_meta(pid, {"ultimo_uso": _ahora()})
        _guardar_general({"ultimo": pid})
        try:
            from videostudio.ajustes import config
            config.aplicar_entorno()
        except Exception:
            pass
        _propagar_proyectos()
    p = perfil_actual()
    for fn in list(_oyentes):
        try:
            fn(p)
        except Exception:
            pass
    return p


def dir_respaldos() -> str:
    return os.path.join(os.path.dirname(dir_perfiles()), "respaldos")


def respaldar(motivo: str = "respaldo", incluir_proyectos_json: bool = True) -> str:
    """Zip con %APPDATA%\\DevEyesStudio (sin respaldos ni cachés) y los JSON de cada proyecto (sin medios ni renders).
    Devuelve la ruta del zip."""
    raiz = os.path.dirname(dir_perfiles())
    sello = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    destino = os.path.join(dir_respaldos(), f"{_slug(motivo)}_{sello}.zip")
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
        for base, dirs, archivos in os.walk(raiz):
            dirs[:] = [d for d in dirs if d not in ("respaldos", "logs") and not d.startswith(".cache")]
            for a in archivos:
                r = os.path.join(base, a)
                if os.path.getsize(r) < 50 * 1024 * 1024:
                    z.write(r, os.path.join("appdata", os.path.relpath(r, raiz)))
        if incluir_proyectos_json:
            proys = base_proyectos()
            if os.path.isdir(proys):
                lista = []
                for n in sorted(os.listdir(proys)):
                    c = os.path.join(proys, n)
                    if not os.path.isfile(os.path.join(c, "proyecto.json")):
                        continue
                    lista.append(n)
                    for base, dirs, archivos in os.walk(c):
                        dirs[:] = [d for d in dirs if d not in ("media", "salidas", "mosaicos") and not d.startswith(".cache")]
                        for a in archivos:
                            if a.endswith(".json"):
                                r = os.path.join(base, a)
                                z.write(r, os.path.join("proyectos", os.path.relpath(r, proys)))
                z.writestr("proyectos/_lista.json", json.dumps({"carpeta": proys, "proyectos": lista},
                                                               ensure_ascii=False, indent=1))
    return destino


def migrar_a_principal() -> dict | None:
    """Primera vez con perfiles: respalda y crea el perfil "Principal" con lo que ya había (estilo, plugins,
    carpeta de proyectos y config.json global). No mueve ni borra proyectos. Devuelve info o None si ya estaba."""
    with _LOCK:
        if os.path.isfile(_ruta_meta(PERFIL_DEFECTO)):
            return None
        try:
            respaldo = respaldar("antes_de_perfiles")
        except Exception as e:  # el perfil igual se crea: la migración no mueve proyectos
            respaldo = f"ERROR: {e}"
        carpeta_perfil(PERFIL_DEFECTO)   # mueve estilo.json y plugins\ si seguían en la raíz (comportamiento previo)
        _guardar_meta(PERFIL_DEFECTO, {"nombre": "Principal", "color": COLORES[0], "avatar": "",
                                       "migrado": {"ts": _ahora(), "respaldo": respaldo,
                                                   "carpeta_proyectos": base_proyectos()}})
        return {"respaldo": respaldo, "carpeta_proyectos": base_proyectos()}


def iniciar() -> dict:
    """Arranque de la app (ajustes.lanzar / server): migra la primera vez y activa el último perfil usado si no
    tiene PIN (si lo tiene, arranca en el primero sin PIN; la interfaz pide elegir)."""
    info = migrar_a_principal()
    env = os.environ.get("DEVEYES_PERFIL")
    if env and existe(env):
        pid = env
    else:
        ult = general().get("ultimo") or PERFIL_DEFECTO
        candidatos = [ult] + [p["id"] for p in listar()]
        pid = next((c for c in candidatos if existe(c) and not leer(c)["tiene_pin"]), PERFIL_DEFECTO)
    activar(pid, forzar=True)
    return {"activo": pid, "migracion": info}


def estado_seleccion() -> dict:
    """Lo que necesita la pantalla de selección al abrir la app."""
    ps = listar()
    return {"perfiles": ps, "activo": id_actual(), "ultimo": general().get("ultimo") or PERFIL_DEFECTO,
            "requiere_seleccion": len(ps) > 1 or any(p["tiene_pin"] for p in ps),
            "colores": list(COLORES), "avatares": list(AVATARES), "empresa": dir_empresa()}
