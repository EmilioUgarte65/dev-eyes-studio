# -*- coding: utf-8 -*-
"""Compatibilidad con datos guardados por una versión anterior de la app que usaba otros nombres internos.

El código no conoce esos nombres: salen de una tabla local, `%APPDATA%\\DevEyesStudio\\legado.json` (o la ruta de
DEVEYES_LEGADO), que solo existe en las PC que vienen de esa versión. Sin tabla, todo se devuelve igual.
Tabla de campos en docs/compatibilidad.md.

    legado.al_importar()            # lo llama videostudio/__init__.py: variables de entorno + carpetas de datos
    legado.formato(v)               # nombre de formato actual (planes, escenas, rigs, caras, plugins, informes…)
    legado.es_formato(v, NUEVO)     # True si v es NUEVO o su nombre anterior
    legado.id_plugin(ref) / legado.ids_plugin("de.flash") / legado.semilla(n) / legado.voz(v)
    legado.ruta_asset(ruta)         # rutas a assets renombrados y a la carpeta anterior del programa
    legado.glsl(codigo) / legado.manifest(m)
"""
from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import sys

# ------------------------------------------------------------------------------------------- tabla local
NUEVO_APP = "DevEyesStudio"
NUEVO_ENV = "DEVEYES_"
EXT_PROYECTO, EXT_PLUGIN = ".deproj", ".defx"


def _cargar_tabla() -> dict:
    ruta = os.environ.get("DEVEYES_LEGADO") or os.path.join(os.environ.get("APPDATA") or "", NUEVO_APP, "legado.json")
    try:
        with open(ruta, encoding="utf-8") as fh:
            t = json.load(fh)
        return t if isinstance(t, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        print(f"[Dev-eyes Studio] no se pudo leer {ruta}: {e}", file=sys.stderr)
        return {}


def usar_tabla(t: dict) -> None:
    """Pone la tabla de nombres anteriores (al importar; las pruebas usan una inventada)."""
    global TABLA, VIEJO_APP, VIEJO_ENV, VIEJO_REPO, EXT_PROYECTO_VIEJA, EXT_PLUGIN_VIEJA, MANIFIESTO_PROYECTO_VIEJO
    global PREFIJOS_FORMATO, SEMILLAS, VOCES, ASSETS, ATAJOS, PREFIJO_PLUGIN, _PRE_GLSL, _RE_GLSL
    TABLA = dict(t or {})
    VIEJO_APP, VIEJO_ENV = TABLA.get("app") or "", TABLA.get("env") or ""
    VIEJO_REPO = TABLA.get("carpeta_programa") or ""
    # sin tabla, los nombres anteriores coinciden con los actuales (comparar contra ellos no cambia nada)
    EXT_PROYECTO_VIEJA = TABLA.get("ext_proyecto") or EXT_PROYECTO
    EXT_PLUGIN_VIEJA = TABLA.get("ext_plugin") or EXT_PLUGIN
    MANIFIESTO_PROYECTO_VIEJO = TABLA.get("manifiesto_proyecto") or "deproj.json"
    PREFIJOS_FORMATO = tuple((a, b) for a, b in TABLA.get("formatos") or ())
    SEMILLAS, VOCES = dict(TABLA.get("semillas") or {}), dict(TABLA.get("voces") or {})
    ASSETS = tuple((a, b) for a, b in TABLA.get("assets") or ())
    ATAJOS = dict(TABLA.get("atajos") or {})
    PREFIJO_PLUGIN = TABLA.get("prefijo_plugin") or ""
    _PRE_GLSL = TABLA.get("prefijo_glsl") or ""
    _RE_GLSL = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(_PRE_GLSL) + r"(from|to|src|t|tex|tiempo)(?![A-Za-z0-9_])")


usar_tabla(_cargar_tabla())


def formato(v):
    """Nombre de formato actual de `v` (lo que no es texto o no es viejo se devuelve igual)."""
    if isinstance(v, str):
        for viejo, nuevo in PREFIJOS_FORMATO:
            if v.startswith(viejo):
                return nuevo + v[len(viejo):]
    return v


def formatos_en(obj):
    """Cambia en su lugar todos los "formato" (y "v" de fichas/guiones) de un documento anidado. Devuelve obj."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("formato", "v") and isinstance(v, str):
                obj[k] = formato(v)
            else:
                formatos_en(v)
    elif isinstance(obj, list):
        for x in obj:
            formatos_en(x)
    return obj


def es_formato(v, esperado: str) -> bool:
    return formato(v) == esperado


def id_plugin(ref):
    """Ref con el prefijo anterior (con versión o con «taller:») -> con el prefijo 'de.'."""
    if isinstance(ref, str) and PREFIJO_PLUGIN:
        pre = "taller:" if ref.startswith("taller:") else ""
        r = ref[len(pre):]
        if r.startswith(PREFIJO_PLUGIN):
            return pre + "de." + r[len(PREFIJO_PLUGIN):]
    return ref


def ids_plugin(pid: str) -> list[str]:
    """Carpetas posibles de un id en la biblioteca: el nuevo primero y luego el viejo (copias que ya tenía el
    usuario)."""
    nuevo = id_plugin(pid)
    out = [nuevo]
    if PREFIJO_PLUGIN and isinstance(nuevo, str) and nuevo.startswith("de."):
        out.append(PREFIJO_PLUGIN + nuevo[3:])
    return out


def semilla(nombre):
    return SEMILLAS.get(nombre, nombre) if isinstance(nombre, str) else nombre


def voz(vid):
    return VOCES.get(vid, vid) if isinstance(vid, str) else vid


def atajos(preset):
    return ATAJOS.get(preset, preset)


def glsl(codigo):
    return _RE_GLSL.sub(r"de_\1", codigo) if isinstance(codigo, str) and _PRE_GLSL and _PRE_GLSL in codigo else codigo


def manifest(m):
    """Manifest de plugin/elemento con el formato y el id nuevos (no toca el archivo)."""
    if not isinstance(m, dict):
        return m
    if "formato" in m:
        m["formato"] = formato(m["formato"])
    if isinstance(m.get("id"), str):
        m["id"] = id_plugin(m["id"])
    if isinstance(m.get("requiere"), list):
        m["requiere"] = [id_plugin(x) for x in m["requiere"]]
    return m


def ruta_asset(ruta):
    """Ruta guardada antes del cambio -> ruta actual, solo si la vieja ya no existe. Cubre los assets renombrados
    (LUT, rig del logo de ejemplo, plugins incluidos) y las rutas absolutas a la carpeta vieja del programa."""
    if not isinstance(ruta, str) or not ruta or os.path.exists(ruta):
        return ruta
    nueva = ruta.replace("\\", "/")
    for viejo, nuevo in ASSETS:
        nueva = nueva.replace(viejo, nuevo)
    marca = "/" + VIEJO_REPO + "/"
    if VIEJO_REPO and marca in nueva:
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__))).replace("\\", "/")
        nueva = raiz + "/" + nueva.split(marca, 1)[1]
    if nueva == ruta.replace("\\", "/"):
        return ruta
    return nueva if os.path.exists(nueva) or not os.path.isabs(nueva) else ruta


# --------------------------------------------------------------------------------------- variables de entorno
def entorno(env=None) -> list[str]:
    """Copia las variables con el prefijo anterior a DEVEYES_X cuando solo existe la anterior. Devuelve las que copió."""
    env = os.environ if env is None else env
    if not VIEJO_ENV:
        return []
    copiadas = []
    for k in list(env.keys()):
        if k.upper().startswith(VIEJO_ENV):
            nuevo = NUEVO_ENV + k[len(VIEJO_ENV):]
            if nuevo not in env:
                env[nuevo] = env[k]
                copiadas.append(nuevo)
    return copiadas


# ------------------------------------------------------------------------------------------ carpetas de datos
def _bases(env) -> list[tuple[str, str]]:
    out = []
    for var, modo in (("APPDATA", "copiar"), ("LOCALAPPDATA", "mover")):
        b = env.get(var)
        if b:
            out.append((b, modo))
    return out


def _actualizar_rutas_json(carpeta: str, viejo: str, nuevo: str) -> int:
    """Rutas absolutas a la carpeta vieja dentro de los .json/.jsonl copiados -> la carpeta nueva."""
    pares = []
    for a, b in ((viejo, nuevo), (viejo.replace("\\", "/"), nuevo.replace("\\", "/"))):
        pares.append((a, b))
        pares.append((a.replace("\\", "\\\\"), b.replace("\\", "\\\\")))
    n = 0
    for d, _, fs in os.walk(carpeta):
        for f in fs:
            if not f.lower().endswith((".json", ".jsonl")):
                continue
            p = os.path.join(d, f)
            try:
                with open(p, encoding="utf-8") as fh:
                    t = fh.read()
            except (OSError, UnicodeDecodeError):
                continue
            t2 = t
            for a, b in pares:
                t2 = t2.replace(a, b)
            if t2 != t:
                with open(p, "w", encoding="utf-8") as fh:
                    fh.write(t2)
                n += 1
    return n


def migrar_carpeta(base: str, modo: str = "copiar") -> str | None:
    """Pasa la carpeta anterior a <base>\\DevEyesStudio si la nueva no existe. Devuelve la acción hecha o None.
    Nunca borra la vieja en modo «copiar»; si algo falla deja todo como estaba (la app usa la nueva vacía)."""
    if not VIEJO_APP:
        return None
    viejo, nuevo = os.path.join(base, VIEJO_APP), os.path.join(base, NUEVO_APP)
    if not os.path.isdir(viejo) or os.path.exists(nuevo):
        return None
    if modo == "mover":
        try:
            os.rename(viejo, nuevo)
            return "movida"
        except OSError:
            modo = "copiar"          # en uso (otro proceso con archivos abiertos): se copia
    tmp = nuevo + f".migrando-{os.getpid()}"
    try:
        shutil.copytree(viejo, tmp, ignore=shutil.ignore_patterns("*.migrando-*"))
        _actualizar_rutas_json(tmp, viejo, nuevo)
        os.rename(tmp, nuevo)        # atómico: o queda completa o no queda
    except OSError:
        shutil.rmtree(tmp, ignore_errors=True)
        return None
    try:
        with open(os.path.join(viejo, "MIGRADO_A_" + NUEVO_APP + ".txt"), "w", encoding="utf-8") as fh:
            fh.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S}: esta carpeta se copió a {nuevo}.\n"
                     "Dev-eyes Studio ya usa la nueva; esta se queda como respaldo y se puede borrar cuando "
                     "confirmes que todo está bien.\n")
    except OSError as e:
        print(f"[Dev-eyes Studio] no se pudo dejar el aviso en {viejo}: {e}", file=sys.stderr)
    return "copiada"


def migrar_carpetas(env=None) -> dict:
    env = os.environ if env is None else env
    return {base: migrar_carpeta(base, modo) for base, modo in _bases(env)}


_HECHO = {"listo": False}


def al_importar() -> None:
    """Una vez por proceso: variables de entorno y carpetas de datos (nunca lanza)."""
    if _HECHO["listo"]:
        return
    _HECHO["listo"] = True
    try:
        entorno()
    except Exception as e:  # noqa: BLE001  (el entorno raro no debe impedir arrancar)
        print(f"[Dev-eyes Studio] no se pudieron copiar las variables viejas: {e}", file=sys.stderr)
    if os.environ.get(NUEVO_ENV + "SIN_MIGRAR") == "1":
        return
    try:
        hechas = {b: a for b, a in migrar_carpetas().items() if a}
        for b, a in hechas.items():
            print(f"[Dev-eyes Studio] datos de {os.path.join(b, VIEJO_APP)} {a} a {os.path.join(b, NUEVO_APP)}",
                  file=sys.stderr)
    except Exception as e:  # noqa: BLE001  (si no se puede migrar, la app arranca con la carpeta nueva)
        print(f"[Dev-eyes Studio] no se pudo migrar la carpeta de datos: {e}", file=sys.stderr)
