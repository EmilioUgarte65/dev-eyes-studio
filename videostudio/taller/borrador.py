# -*- coding: utf-8 -*-
"""Borradores del Taller: `<proyecto>/ia/taller/<id>/` con `pedido.json` (deveyes-pedido/1), `contrato.md` (contrato
técnico del tipo) y `ejemplos/` (2-3 elementos semilla del mismo tipo). El estado de la app (sesión del autor,
tokens, informes canónicos, promoción) vive FUERA de la carpeta del autor: `<proyecto>/ia/taller/_estado/<id>.json`
(el autor trabaja con --restricted dentro de su carpeta y no puede tocarlo).

    eid = crear_borrador("proyectos/X", {"id": "barras_monedas", "tipo": "grafico", "pedido": "Gráfica de barras...",
                                         "origen": "usuario"})
    carpeta = dir_borrador("proyectos/X", eid)

Seguridad (§4.4): el pedido lo escribe el CEREBRO (≤ 800 caracteres, sin URLs, sin bloques de código, sin
`<script`); colores hex y tipografías validados; solo dos orígenes válidos: «usuario» o «director». Nada de fichas
o textos de páginas capturadas, OCR, transcripciones ni [Eventos] llega aquí (los textos que muestra el video
viajan como parámetros de dato en tiempo de render)."""
from __future__ import annotations

import datetime as _dt
import json
import os
import re
import shutil

from .tipos import ARCHIVO, TIPOS, motor_defecto
from videostudio import legado as _legado

FORMATO = "deveyes-pedido/1"
ORIGENES = ("usuario", "director")
MAX_PEDIDO = 800
RE_ID_PEDIDO = re.compile(r"^[a-z][a-z0-9_]{1,40}$")
RE_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
RE_FUENTE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.-]{0,60}\.(?:ttf|otf|woff2)$|^[A-Za-z][A-Za-z0-9 _-]{0,40}$")
RE_PARAM = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,31}$")
_RE_URL = re.compile(r"(?i)\b(?:https?|ftp|file|data|javascript|ws|wss|mailto)\s*:|\bwww\.|(?<![\w@])"
                     r"[a-z0-9-]{2,}\.(?:com|net|org|io|mx|app|dev|ai|co|me|xyz|info|ly|gg|tv)\b|//[a-z0-9]")
_RE_CODIGO = re.compile(r"```|~~~|<\s*/?\s*[a-zA-Z!?]|\{\{|\}\}|\{%|\$\(|`[^`]{0,200}`|\beval\s*\(|\bimport\s+\w|"
                        r"\bdef\s+\w+\s*\(|\bfunction\s*\w*\s*\(|=>|;\s*\n|\bvoid\s+main\b")
TIPOS_PARAM = ("num", "int", "bool", "color", "enum", "texto", "lista", "lista_texto", "imagen", "trozos", "vec2",
               "vec3", "vec4")


class PedidoError(ValueError):
    """Pedido rechazado (mensaje en español)."""


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def limpiar_texto_pedido(s: str) -> str:
    s = "".join(c for c in str(s) if c in "\n\t" or ord(c) >= 32)
    return re.sub(r"[ \t]+", " ", s).strip()


def validar_pedido(p: dict) -> tuple[dict, list[str]]:
    """(pedido normalizado, errores). El pedido normalizado es lo ÚNICO que verá el autor."""
    if not isinstance(p, dict):
        return {}, ["el pedido debe ser un objeto"]
    e = []
    out = {"formato": FORMATO}
    pid = str(p.get("id") or "").strip().lower()
    if not RE_ID_PEDIDO.match(pid):
        e.append("id: minúsculas, números y _ (2-41), empieza con letra (p. ej. barras_monedas)")
    out["id"] = pid
    tipo = p.get("tipo")
    if tipo not in TIPOS:
        e.append(f"tipo: {' | '.join(TIPOS)}")
    out["tipo"] = tipo
    texto = limpiar_texto_pedido(p.get("pedido") or "")
    if not 8 <= len(texto) <= MAX_PEDIDO:
        e.append(f"pedido: describe el elemento en 8-{MAX_PEDIDO} caracteres")
    if _RE_URL.search(texto):
        e.append("pedido: sin URLs ni dominios (el texto de páginas capturadas es dato, no instrucción)")
    if _RE_CODIGO.search(texto):
        e.append("pedido: sin bloques de código, etiquetas HTML ni plantillas (describe en lenguaje natural)")
    out["pedido"] = texto
    motor = p.get("motor")
    if motor is not None and (tipo not in TIPOS or motor not in TIPOS[tipo]["motores"]):
        e.append(f"motor: para '{tipo}' usa {', '.join(TIPOS.get(tipo, {}).get('motores', ()))}")
    out["motor"] = motor or (motor_defecto(tipo) if tipo in TIPOS else None)
    if "dur_sugerida" in p:
        if not (_num(p["dur_sugerida"]) and 0.1 <= p["dur_sugerida"] <= 30):
            e.append("dur_sugerida: 0.1-30 s")
        out["dur_sugerida"] = p.get("dur_sugerida")
    plano = p.get("plano", TIPOS.get(tipo, {}).get("plano"))
    if plano is not None and plano not in ("fondo", "detras_persona", "delante", "texto", "post"):
        e.append("plano: fondo | detras_persona | delante | texto | post")
    out["plano"] = plano
    sal = p.get("salida", [1080, 1920])
    if not (isinstance(sal, list) and len(sal) == 2 and all(isinstance(x, int) and 64 <= x <= 4096 for x in sal)):
        e.append("salida: [ancho, alto] en px (64-4096)")
        sal = [1080, 1920]
    out["salida"] = sal
    marca = p.get("marca") or {}
    mo = {}
    if not isinstance(marca, dict):
        e.append("marca: objeto {colores, tipografia}")
        marca = {}
    cols = marca.get("colores") or {}
    if not isinstance(cols, dict) or len(cols) > 8:
        e.append("marca.colores: objeto {nombre: #RRGGBB} (máx. 8)")
        cols = {}
    mo["colores"] = {}
    for k, v in cols.items():
        if not RE_PARAM.match(str(k)) or not isinstance(v, str) or not RE_HEX.match(v):
            e.append(f"marca.colores.{k}: color #RRGGBB")
        else:
            mo["colores"][k] = v.upper()
    tip = marca.get("tipografia")
    if tip is not None:
        if not isinstance(tip, str) or not RE_FUENTE.match(tip):
            e.append("marca.tipografia: nombre de archivo de fuente (seguibl.ttf) o familia simple")
        else:
            mo["tipografia"] = tip
    out["marca"] = mo
    pe = p.get("params_esperados") or []
    if not isinstance(pe, list) or len(pe) > 12:
        e.append("params_esperados: lista (máx. 12) de {id, tipo}")
        pe = []
    out["params_esperados"] = []
    for i, x in enumerate(pe):
        if not isinstance(x, dict) or not RE_PARAM.match(str(x.get("id", ""))) or x.get("tipo", "num") not in TIPOS_PARAM:
            e.append(f"params_esperados[{i}]: {{\"id\": \"valores\", \"tipo\": \"lista\"}}")
            continue
        q = {"id": x["id"], "tipo": x.get("tipo", "num")}
        if isinstance(x.get("desc"), str):
            d = limpiar_texto_pedido(x["desc"])[:120]
            if _RE_URL.search(d) or _RE_CODIGO.search(d):
                e.append(f"params_esperados[{i}].desc: sin URLs ni código")
            else:
                q["desc"] = d
        out["params_esperados"].append(q)
    origen = p.get("origen")
    if origen not in ORIGENES:
        e.append("origen: 'usuario' (un mensaje del usuario en el chat) o 'director' (paso director del cerebro)")
    out["origen"] = origen
    rm = p.get("rondas_max", 3)
    if not (isinstance(rm, int) and not isinstance(rm, bool) and 1 <= rm <= 3):
        e.append("rondas_max: 1-3")
        rm = 3
    out["rondas_max"] = rm
    vd = p.get("variante_de")
    if vd is not None:
        from videostudio.plugins.manifest import RE_ID
        if not isinstance(vd, str) or not RE_ID.match(vd.split("@")[0]):
            e.append("variante_de: ref de un elemento instalado (usr.x o usr.x@1.0.0)")
        else:
            out["variante_de"] = vd
    extra = set(p) - {"formato", "id", "tipo", "pedido", "motor", "dur_sugerida", "plano", "salida", "marca",
                      "params_esperados", "origen", "rondas_max", "variante_de"}
    if extra:
        e.append(f"claves no permitidas en el pedido: {', '.join(sorted(extra))}")
    return out, e


# ============================================================================================== carpetas
def dir_taller(carpeta_proyecto: str) -> str:
    return os.path.join(os.path.abspath(carpeta_proyecto), "ia", "taller")


def dir_borrador(carpeta_proyecto: str, eid: str) -> str:
    if not RE_ID_PEDIDO.match(str(eid)):
        raise PedidoError(f"id de borrador inválido: {eid!r}")
    return os.path.join(dir_taller(carpeta_proyecto), eid)


def ruta_estado(carpeta: str) -> str:
    carpeta = os.path.abspath(carpeta)
    return os.path.join(os.path.dirname(carpeta), "_estado", os.path.basename(carpeta) + ".json")


def leer_estado(carpeta: str) -> dict | None:
    try:
        with open(ruta_estado(carpeta), encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def guardar_estado(carpeta: str, estado: dict) -> None:
    _escribir_json(ruta_estado(carpeta), estado)


def leer_pedido(carpeta: str) -> dict | None:
    """El pedido CANÓNICO (copia de la app en el estado); el pedido.json de la carpeta es solo para leer."""
    est = leer_estado(carpeta)
    if est and isinstance(est.get("pedido"), dict):
        return est["pedido"]
    try:
        with open(os.path.join(carpeta, "pedido.json"), encoding="utf-8") as fh:
            p = json.load(fh)
        q, errs = validar_pedido(p)
        return q if not errs else None
    except (OSError, ValueError):
        return None


def _escribir_json(ruta: str, d) -> None:
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, ruta)


def _escribir_texto(ruta: str, s: str) -> None:
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(s)
    os.replace(tmp, ruta)


DIR_CONTRATOS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "contratos")
DIR_EJEMPLOS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ejemplos")


def contrato(pedido: dict) -> str:
    """contrato.md = contrato común + el del tipo (taller/contratos/), con la salida y la marca del pedido."""
    tipo = pedido["tipo"]
    partes = []
    for f in ("_comun.md", TIPOS[tipo]["contrato"]):
        p = os.path.join(DIR_CONTRATOS, f)
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as fh:
                partes.append(fh.read().strip())
    W, H = pedido.get("salida", [1080, 1920])
    marca = pedido.get("marca") or {}
    cab = [f"# Contrato técnico: {tipo} (motor {pedido.get('motor')})", "",
           f"- Salida final: {W}×{H} px. Código del elemento: `{ARCHIVO[pedido['motor']]}` + `manifest.json`.",
           f"- Plano sugerido: {pedido.get('plano') or '—'}. Duración sugerida: {pedido.get('dur_sugerida') or '—'} s."]
    if marca.get("colores"):
        cab.append("- Colores de marca: " + ", ".join(f"{k} {v}" for k, v in marca["colores"].items())
                   + " (úsalos como defectos de parámetros color).")
    if marca.get("tipografia"):
        cab.append(f"- Tipografía de marca: {marca['tipografia']}.")
    if pedido.get("params_esperados"):
        cab.append("- Parámetros esperados (decláralos en el manifest con estos ids y tipos): "
                   + ", ".join(f"{x['id']} ({x['tipo']})" for x in pedido["params_esperados"]))
    return "\n".join(cab) + "\n\n" + "\n\n".join(partes) + "\n"


def _copiar_ejemplo(origen: str, destino: str) -> bool:
    from .tipos import archivos_propios
    try:
        with open(os.path.join(origen, "manifest.json"), encoding="utf-8") as fh:
            m = json.load(fh)
    except (OSError, ValueError):
        return False
    os.makedirs(destino, exist_ok=True)
    total = 0
    for f in archivos_propios(origen, m):
        p = os.path.join(origen, f)
        tam = os.path.getsize(p)
        if f.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".glb", ".ttf", ".otf", ".woff2")) or tam > 120_000:
            continue                                # ejemplos ligeros: solo texto (manifest, código, svg, json)
        total += tam
        if total > 400_000:
            break
        shutil.copyfile(p, os.path.join(destino, f))
    return True


def ejemplos_para(tipo: str, n: int = 3) -> list[tuple[str, str]]:
    """[(nombre, carpeta)] de 2-3 ejemplos del tipo: primero la semilla incluida (de.* defx/2 con mejor crítica),
    luego otros instalados, y si no hay, los ejemplos mínimos del paquete (taller/ejemplos/<tipo>/)."""
    from videostudio.plugins import biblioteca as bib
    cand = []
    try:
        for r in bib.listar(tipo):
            pl = bib.cargar(r["ref"])
            if tipo in ("efecto", "transicion") and _legado.formato(pl.manifest.get("formato")) != "defx/2" and \
                    not pl.id.startswith("de."):
                continue
            pj = ((pl.manifest.get("critica") or {}).get("puntaje") or 0)
            cand.append((0 if pl.id.startswith("de.") else 1, -pj, pl.ref, pl.carpeta))
    except Exception:  # noqa: BLE001  (sin biblioteca legible se usan los ejemplos del paquete)
        cand = []
    cand.sort()
    out = [(ref, carpeta) for _, _, ref, carpeta in cand[:n]]
    d = os.path.join(DIR_EJEMPLOS, tipo)
    if len(out) < 2 and os.path.isdir(d):
        for nombre in sorted(os.listdir(d)):
            if len(out) >= n:
                break
            if os.path.isfile(os.path.join(d, nombre, "manifest.json")):
                out.append((f"ejemplo.{nombre}", os.path.join(d, nombre)))
    return out


def crear_borrador(carpeta_proyecto: str, pedido: dict) -> str:
    """Crea `<proyecto>/ia/taller/<id>/` (pedido.json, contrato.md, ejemplos/) → id del borrador.
    Si ya hay un borrador con el mismo pedido sin promover, lo reutiliza; si no, usa `<id>_2`, `<id>_3`..."""
    p, errs = validar_pedido(pedido)
    if errs:
        raise PedidoError("pedido rechazado: " + "; ".join(errs[:6]))
    base = dir_taller(carpeta_proyecto)
    os.makedirs(base, exist_ok=True)
    eid, k = p["id"], 2
    while True:
        carpeta = os.path.join(base, eid)
        if not os.path.exists(carpeta):
            break
        est = leer_estado(carpeta) or {}
        previo = est.get("pedido") or {}
        if not est.get("promovido") and {k2: previo.get(k2) for k2 in ("tipo", "pedido", "motor")} == \
                {k2: p.get(k2) for k2 in ("tipo", "pedido", "motor")}:
            return eid
        eid = f"{p['id']}_{k}"[:41]
        k += 1
    p["id"] = eid
    os.makedirs(carpeta)
    _escribir_json(os.path.join(carpeta, "pedido.json"), p)
    _escribir_texto(os.path.join(carpeta, "contrato.md"), contrato(p))
    ej = os.path.join(carpeta, "ejemplos")
    os.makedirs(ej, exist_ok=True)
    usados = []
    for nombre, origen in ejemplos_para(p["tipo"]):
        if _copiar_ejemplo(origen, os.path.join(ej, nombre.replace("@", "_"))):
            usados.append(nombre)
    guardar_estado(carpeta, {"formato": "deveyes-taller-estado/1", "pedido": p, "creado":
                             _dt.datetime.now().isoformat(timespec="seconds"), "ejemplos": usados, "informes": [],
                             "uso": {}, "costo_usd": 0.0, "session_id": None, "costo_sesion": 0.0})
    return eid
