# -*- coding: utf-8 -*-
"""Formato de un plugin de Dev-eyes Studio (`defx/1`) y de un elemento del Taller (`defx/2`, superconjunto).

    <biblioteca>/<id>/<version>/
        manifest.json
        shader.glsl | filtro.txt | codigo.js      (defx/1, según el motor; el manifest puede nombrarlo en "codigo")
        filtro.py | escena.js | receta.json | pieza.json   (defx/2: filtro_py, grafico html, sonido, pieza)
        preview.mp4 / miniatura.png                (opcional; los genera la prueba automática)

`defx/1` sigue válido tal cual. `defx/2` agrega los tipos fondo, filtro_py, grafico, sonido y pieza; los campos
plano, zonas, eventos_sonido, costo, requiere, ejemplos y critica; y los tipos de parámetro texto, lista,
lista_texto, imagen y trozos (docs/taller.md).

    errs = validar_manifest({"formato": "defx/2", "id": "usr.barras", "tipo": "grafico", "motor": "html", ...})

Ver docs/plugins.md (formato completo, ejemplos y motores)."""
from __future__ import annotations

import hashlib
import json
import os
import re
from videostudio import legado as _legado

FORMATO = "defx/1"
FORMATO_2 = "defx/2"
FORMATOS = (FORMATO, FORMATO_2)
TIPOS_1 = ("efecto", "transicion", "texto", "generador")
TIPOS_TALLER = ("fondo", "filtro_py", "grafico", "sonido", "pieza")       # solo con "formato": "defx/2"
TIPOS = TIPOS_1 + TIPOS_TALLER
MOTORES = ("ffmpeg", "glsl", "js", "py", "html", "audio", "pieza")
# qué motores admite cada tipo
MOTORES_POR_TIPO = {"efecto": ("ffmpeg", "glsl", "js"), "transicion": ("glsl", "ffmpeg"),
                    "texto": ("js",), "generador": ("js", "glsl"),
                    "fondo": ("glsl",), "filtro_py": ("py",), "grafico": ("html",), "sonido": ("audio",),
                    "pieza": ("pieza",)}
ARCHIVO_CODIGO = {"ffmpeg": "filtro.txt", "glsl": "shader.glsl", "js": "codigo.js", "py": "filtro.py",
                  "html": "escena.js", "audio": "receta.json", "pieza": "pieza.json"}
TIPOS_PARAM_1 = ("num", "int", "bool", "color", "enum", "str", "vec2", "vec3", "vec4")
TIPOS_PARAM_2 = ("texto", "lista", "lista_texto", "imagen", "trozos")    # solo defx/2
TIPOS_PARAM = TIPOS_PARAM_1 + TIPOS_PARAM_2
# nombres que ya usa el motor (ventana y golpes) y no pueden ser parámetros
RESERVADOS = {"desde", "hasta", "t", "al_beat", "cada", "efecto", "preset", "tipo", "dur", "id"}
# defx/2: claves de un ítem de `graficos` (las usa el compositor; no pueden ser parámetros de un elemento)
RESERVADOS_2 = {"elemento", "t_in", "t_out", "cue", "plano", "zona", "escala", "opacidad", "modo", "evitar_caras",
                "fuente_texto", "sonido", "params", "desfase", "desde_palabra", "hasta_palabra"}
PLANOS = ("fondo", "detras_persona", "delante", "texto", "post")
LIMITE_TEXTO = 200
LIMITE_LISTA = 50
LIMITE_LISTA_TEXTO = (20, 80)
RE_ID = re.compile(r"^[a-z0-9][a-z0-9_.-]{1,63}$")
RE_VERSION = re.compile(r"^\d+\.\d+\.\d+$")
RE_PARAM = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,31}$")
RE_REF = re.compile(r"^[a-z0-9][a-z0-9_.-]{1,63}@\d+\.\d+\.\d+$")
RE_SONIDO = re.compile(r"^[a-z0-9_.:@-]{1,80}$")
MAX_CODIGO = 64 * 1024
# metadatos que no cambian lo que se dibuja: fuera de la huella
VOLATILES = ("sha256", "creado", "creado_con_ia", "prueba", "miniatura", "preview", "origen_ruta", "critica",
             "costo", "huella_taller")


class PluginError(ValueError):
    """Error de un plugin (mensaje en español, listo para mostrar)."""


def version_tupla(v: str) -> tuple:
    try:
        return tuple(int(x) for x in v.split("."))
    except (ValueError, AttributeError):
        return (0, 0, 0)


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def es_v2(m: dict) -> bool:
    return isinstance(m, dict) and _legado.formato(m.get("formato")) == FORMATO_2


def validar_param(p: dict, i: int, formato: str = FORMATO) -> list[str]:
    e = []
    d = f"parametros[{i}]"
    if not isinstance(p, dict):
        return [f"{d}: debe ser un objeto"]
    pid = p.get("id")
    v2 = formato == FORMATO_2
    tipo = p.get("tipo", "num")
    if not isinstance(pid, str) or not RE_PARAM.match(pid):
        e.append(f"{d}.id: {pid!r} inválido (letras, números y _; empieza con letra)")
    elif pid in RESERVADOS or (v2 and pid in RESERVADOS_2):
        e.append(f"{d}.id: '{pid}' está reservado por el motor")
    validos = TIPOS_PARAM if v2 else TIPOS_PARAM_1
    if tipo not in validos:
        extra = (" (texto, lista, lista_texto, imagen y trozos piden \"formato\": \"defx/2\")"
                 if tipo in TIPOS_PARAM_2 else "")
        return e + [f"{d}.tipo: {tipo!r} no válido ({', '.join(validos)}){extra}"]
    dv = p.get("defecto")
    if tipo in TIPOS_PARAM_2:
        return e + _validar_param_2(p, d, tipo, dv)
    if v2 and pid == "trozos":
        e.append(f"{d}.id: 'trozos' está reservado para el karaoke (tipo trozos)")
    if tipo in ("num", "int"):
        if not _num(dv):
            e.append(f"{d}.defecto: debe ser un número")
        for k in ("min", "max"):
            if k in p and p[k] is not None and not _num(p[k]):
                e.append(f"{d}.{k}: debe ser un número")
        if _num(p.get("min")) and _num(p.get("max")) and p["min"] > p["max"]:
            e.append(f"{d}: min > max")
        if _num(dv) and _num(p.get("min")) and dv < p["min"] or _num(dv) and _num(p.get("max")) and dv > p["max"]:
            e.append(f"{d}.defecto fuera de rango")
    elif tipo == "bool" and not isinstance(dv, bool):
        e.append(f"{d}.defecto: debe ser true o false")
    elif tipo == "color" and not (isinstance(dv, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", dv)):
        e.append(f"{d}.defecto: color #RRGGBB")
    elif tipo == "enum":
        ops = p.get("opciones")
        if not isinstance(ops, list) or not ops or dv not in ops:
            e.append(f"{d}: enum necesita 'opciones' (lista) y un defecto que esté en ella")
    elif tipo == "str" and not isinstance(dv, str):
        e.append(f"{d}.defecto: debe ser texto")
    elif tipo.startswith("vec"):
        n = int(tipo[3])
        if not (isinstance(dv, list) and len(dv) == n and all(_num(x) for x in dv)):
            e.append(f"{d}.defecto: lista de {n} números")
    return e


def _validar_param_2(p: dict, d: str, tipo: str, dv) -> list[str]:
    """Tipos nuevos de defx/2: son DATOS de render (nunca entran al código; se dibujan con fillText/textContent)."""
    e = []
    if tipo == "texto":
        if not isinstance(dv, str) or len(dv) > LIMITE_TEXTO:
            e.append(f"{d}.defecto: texto de hasta {LIMITE_TEXTO} caracteres")
    elif tipo == "lista":
        if not (isinstance(dv, list) and len(dv) <= LIMITE_LISTA and all(_num(x) for x in dv)):
            e.append(f"{d}.defecto: lista de hasta {LIMITE_LISTA} números")
    elif tipo == "lista_texto":
        n, c = LIMITE_LISTA_TEXTO
        if not (isinstance(dv, list) and len(dv) <= n and all(isinstance(x, str) and len(x) <= c for x in dv)):
            e.append(f"{d}.defecto: lista de hasta {n} textos de {c} caracteres")
    elif tipo == "imagen":
        if dv not in (None, "") and not (isinstance(dv, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", dv)):
            e.append(f"{d}.defecto: nombre de un archivo propio (sin carpetas) o null")
    elif tipo == "trozos":
        if p.get("id") != "trozos":
            e.append(f"{d}: el tipo trozos solo puede llamarse 'trozos' (lo llena el compositor)")
        if dv not in (None, []):
            e.append(f"{d}.defecto: debe ser [] o null (lo llena el compositor)")
    if p.get("animable"):
        e.append(f"{d}: los parámetros {tipo} no son animables")
    return e


def _validar_extras_2(m: dict) -> list[str]:
    """Campos nuevos de defx/2."""
    e = []
    if "plano" in m and m["plano"] not in PLANOS:
        e.append(f"plano {m['plano']!r} no válido ({', '.join(PLANOS)})")
    z = m.get("zonas")
    if z is not None and not (isinstance(z, dict) and all(k in ("respeta_caras", "respeta_texto") and
                                                          isinstance(v, bool) for k, v in z.items())):
        e.append("zonas: {\"respeta_caras\": true|false, \"respeta_texto\": true|false}")
    evs = m.get("eventos_sonido")
    if evs is not None:
        if not isinstance(evs, list) or len(evs) > 32:
            e.append("eventos_sonido: lista (máx. 32)")
        else:
            for i, ev in enumerate(evs):
                if not isinstance(ev, dict) or ev.get("en") not in ("golpe", "aparece", "t", "evento"):
                    e.append(f"eventos_sonido[{i}].en: golpe | aparece | t | evento")
                    continue
                if ev["en"] == "t" and not _num(ev.get("t")):
                    e.append(f"eventos_sonido[{i}].t: segundos desde el inicio del elemento")
                if not isinstance(ev.get("sonido"), str) or not RE_SONIDO.match(ev["sonido"]):
                    e.append(f"eventos_sonido[{i}].sonido: ref de sonido (de.sfx_whoosh@1.0.0 o musica_original:pop)")
                if "gan_db" in ev and not (_num(ev["gan_db"]) and -40 <= ev["gan_db"] <= 6):
                    e.append(f"eventos_sonido[{i}].gan_db: número entre -40 y 6")
    c = m.get("costo")
    if c is not None and not (isinstance(c, dict) and all(_num(v) and v >= 0 for v in c.values())):
        e.append("costo: {\"ms_cuadro_1080x1920\": número}")
    rq = m.get("requiere")
    if rq is not None and not (isinstance(rq, list) and len(rq) <= 16 and
                               all(isinstance(r, str) and RE_REF.match(r) for r in rq)):
        e.append("requiere: lista de refs con versión (de.x@1.0.0)")
    ej = m.get("ejemplos")
    if ej is not None and not (isinstance(ej, list) and len(ej) <= 8 and
                               all(isinstance(x, dict) and isinstance(x.get("params", {}), dict) for x in ej)):
        e.append("ejemplos: lista (máx. 8) de {\"params\": {...}, \"desc\": \"...\"}")
    cr = m.get("critica")
    if cr is not None and not (isinstance(cr, dict) and (cr.get("puntaje") is None or _num(cr.get("puntaje")))):
        e.append("critica: {\"puntaje\", \"ronda\", \"fecha\"}")
    return e


def validar_manifest(m: dict) -> list[str]:
    """Errores de forma del manifest (lista vacía = válido). Acepta defx/1 y defx/2."""
    if not isinstance(m, dict):
        return ["el manifest debe ser un objeto JSON"]
    e = []
    formato = _legado.formato(m.get("formato", FORMATO))
    if formato not in FORMATOS:
        e.append(f"formato {m.get('formato')!r} no soportado (se espera {FORMATO} o {FORMATO_2})")
    if not isinstance(m.get("id"), str) or not RE_ID.match(m["id"]):
        e.append(f"id {m.get('id')!r} inválido (minúsculas, números, punto, guion y _; 2-64)")
    if not isinstance(m.get("version"), str) or not RE_VERSION.match(m["version"]):
        e.append(f"version {m.get('version')!r} inválida (usa x.y.z)")
    for k in ("nombre", "descripcion"):
        if not isinstance(m.get(k), str) or not m[k].strip():
            e.append(f"falta '{k}'")
    tipo, motor = m.get("tipo"), m.get("motor")
    if tipo not in TIPOS:
        e.append(f"tipo {tipo!r} no válido ({', '.join(TIPOS)})")
    elif tipo in TIPOS_TALLER and formato != FORMATO_2:
        e.append(f"el tipo '{tipo}' requiere \"formato\": \"{FORMATO_2}\"")
    elif motor not in MOTORES_POR_TIPO[tipo]:
        e.append(f"motor {motor!r} no válido para '{tipo}' ({', '.join(MOTORES_POR_TIPO[tipo])})")
    ps = m.get("parametros", [])
    if not isinstance(ps, list):
        e.append("'parametros' debe ser una lista")
        ps = []
    vistos = set()
    for i, p in enumerate(ps):
        e += validar_param(p, i, formato)
        if isinstance(p, dict):
            if p.get("id") in vistos:
                e.append(f"parámetro repetido: {p.get('id')}")
            vistos.add(p.get("id"))
    cod = m.get("codigo")
    if cod is not None and (not isinstance(cod, str) or os.path.basename(cod) != cod or cod.startswith(".")):
        e.append("'codigo' debe ser un nombre de archivo simple (sin carpetas)")
    if "duracion_sugerida" in m and not _num(m["duracion_sugerida"]):
        e.append("duracion_sugerida debe ser un número (s)")
    if formato == FORMATO_2:
        e += _validar_extras_2(m)
    return e


def normalizar(m: dict) -> dict:
    """Copia con defaults (categoria, autor, licencia, codigo, parámetros completos)."""
    m = dict(m)
    m.setdefault("formato", FORMATO)
    m.setdefault("categoria", "General")
    m.setdefault("autor", "desconocido")
    m.setdefault("licencia", "propia")
    m.setdefault("codigo", ARCHIVO_CODIGO.get(m.get("motor"), "codigo.txt"))
    ps = []
    for p in m.get("parametros", []) or []:
        p = dict(p)
        p.setdefault("tipo", "num")
        p.setdefault("nombre", p.get("id"))
        p.setdefault("animable", p["tipo"] in ("num", "int"))
        ps.append(p)
    m["parametros"] = ps
    return m


def hash_codigo(manifest: dict, codigo: str) -> str:
    """Huella del plugin (manifest sin metadatos volátiles + código): va en la clave de caché."""
    base = {k: v for k, v in manifest.items() if k not in VOLATILES}
    s = json.dumps(base, sort_keys=True, ensure_ascii=False) + "\n" + codigo
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]


def leer_carpeta(carpeta: str) -> tuple[dict, str]:
    """(manifest normalizado, código) de una carpeta de plugin. Lanza PluginError."""
    mp = os.path.join(carpeta, "manifest.json")
    try:
        with open(mp, encoding="utf-8") as fh:
            m = _legado.manifest(json.load(fh))      # plugins guardados con el formato y el prefijo de antes
    except (OSError, ValueError) as ex:
        raise PluginError(f"manifest ilegible en {carpeta}: {ex}")
    errs = validar_manifest(m)
    if errs:
        raise PluginError("manifest inválido: " + "; ".join(errs))
    m = normalizar(m)
    cp = os.path.join(carpeta, m["codigo"])
    try:
        with open(cp, encoding="utf-8") as fh:
            codigo = _legado.glsl(fh.read())
    except OSError as ex:
        raise PluginError(f"falta el código {m['codigo']}: {ex}")
    if len(codigo) > MAX_CODIGO:
        raise PluginError(f"el código pesa más de {MAX_CODIGO // 1024} KB")
    return m, codigo
