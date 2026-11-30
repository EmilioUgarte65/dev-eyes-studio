# -*- coding: utf-8 -*-
"""Biblioteca del Taller: los elementos viven en las MISMAS bibliotecas versionadas de `videostudio.plugins`
(personal / empresa / incluida, cada versión inmutable). Aquí: resolver refs, huella sha256 para cachés, búsqueda
por necesidad, catálogo para el cerebro, validación de uso en `graficos` y promoción de borradores.

    el = resolver("de.texto_slam@1.0.0")              # Elemento (tipo, motor, carpeta, manifest, huella)
    huella("de.texto_slam@1.0.0")                     # sha256 (manifest + código + archivos propios)
    buscar("título que golpea", tipo="grafico")       # [{"ref", "tipo", "nombre", "puntaje", ...}]
    catalogo_llm()                                    # texto compacto para el prompt
    validar_uso("de.texto_slam@1.0.0", {"texto": "HOLA"})   # [] si está bien
    ref = promover("proyectos/X/ia/taller/barras")    # 'usr.barras@1.0.0'
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import re
import threading
import unicodedata

from videostudio.plugins import biblioteca as _bib
from videostudio.plugins.manifest import PluginError, VOLATILES

from .tipos import archivos_propios
from videostudio import legado as _legado

PUNTAJE_MIN = 7.5
TIPOS_GRAFICOS = ("grafico", "fondo", "efecto", "filtro_py", "pieza", "sonido")
_HUELLAS: dict = {}
_LOCK = threading.Lock()


class TallerError(ValueError):
    """Error del Taller (mensaje en español, listo para mostrar)."""


def _elemento_cls():
    from . import Elemento
    return Elemento


# ============================================================================================== huella / resolver
def huella_carpeta(carpeta: str) -> str:
    """sha256 de manifest (sin metadatos volátiles) + código + archivos propios (nombre + sha256 de cada uno)."""
    mp = os.path.join(carpeta, "manifest.json")
    try:
        st = os.stat(mp).st_mtime_ns
    except OSError:
        st = None
    clave = os.path.normcase(os.path.abspath(carpeta))
    c = _HUELLAS.get(clave)
    if c and c[0] == st and st is not None:
        return c[1]
    with open(mp, encoding="utf-8") as fh:
        m = json.load(fh)
    base = {k: v for k, v in m.items() if k not in VOLATILES}
    h = hashlib.sha256()
    h.update(b"deveyes-taller/1\n")
    h.update(json.dumps(base, sort_keys=True, ensure_ascii=False).encode("utf-8"))
    for f in archivos_propios(carpeta, m):
        if f == "manifest.json":
            continue
        with open(os.path.join(carpeta, f), "rb") as fh:
            datos = fh.read()
        if f.lower().endswith((".glsl", ".js", ".py", ".json", ".txt", ".html", ".css", ".svg")):
            datos = datos.replace(b"\r\n", b"\n")          # mismo texto con fin de línea Windows o Unix
        h.update(f"\n{f}\n".encode("utf-8"))
        h.update(hashlib.sha256(datos).digest())
    out = h.hexdigest()
    if st is not None:
        _HUELLAS[clave] = (st, out)
    return out


def _a_elemento(pl, avisos=None):
    E = _elemento_cls()
    return E(ref=pl.ref, id=pl.id, version=pl.version, tipo=pl.tipo, motor=pl.motor, manifest=pl.manifest,
             carpeta=pl.carpeta, origen=pl.origen, huella=huella_carpeta(pl.carpeta), codigo=pl.codigo,
             avisos=list(avisos or []))


def resolver(ref: str, base_dir: str | None = None):
    """Elemento instalado por ref ('id' = la versión más nueva, o 'id@x.y.z' exacta). Acepta el prefijo
    'taller:' (como en deveyes-eventos-sonido/1). Los borradores NUNCA se resuelven aquí (no van a un render final).
    Lanza TallerError («no instalado»)."""
    if not isinstance(ref, str) or not ref.strip():
        raise TallerError("ref de elemento vacía")
    r = ref.strip()
    if r.startswith("taller:"):
        r = r[7:]
    try:
        pl = _bib.cargar(r)
    except PluginError as e:
        raise TallerError(f"elemento '{ref}' no instalado: {e}") from e
    return _a_elemento(pl)


def huella(ref: str) -> str:
    """sha256 del elemento instalado (para la clave de caché de la toma/capa). '' si no está instalado."""
    try:
        return resolver(ref).huella
    except TallerError:
        return ""


def validar_uso(ref: str, params: dict | None) -> list[str]:
    """Errores de usar `ref` con `params` en un ítem de `graficos` (lista vacía = bien)."""
    try:
        el = resolver(ref)
    except TallerError as e:
        sug = buscar(str(ref).split("@")[0].split(".")[-1].replace("_", " "), n=1)
        return [str(e) + (f" (¿quisiste decir '{sug[0]['ref']}'?)" if sug else "")]
    if el.tipo == "transicion":
        return [f"'{el.ref}' es una transición: va en timeline[].transicion, no en graficos"]
    if el.tipo in ("texto", "generador"):
        return [f"'{el.ref}' es un plugin {el.tipo} (defx/1): úsalo en 'efectos' de una toma"]
    from videostudio.plugins import params as P
    try:
        P.resolver(el.manifest, params or {}, f"graficos {el.ref}")
    except PluginError as e:
        return [str(e)]
    return []


# ============================================================================================== búsqueda / catálogo
_SINONIMOS = {
    "brillo": ("destello", "glow", "resplandor", "bloom", "luz", "chispa", "brilla", "brillante"),
    "texto": ("titulo", "letras", "tipografia", "frase", "palabra", "rotulo", "letrero"),
    "titulo": ("texto", "encabezado", "rotulo", "letrero"),
    "glitch": ("falla", "error", "distorsion", "interferencia", "rgb", "digital"),
    "fondo": ("background", "textura", "patron", "rayos"),
    "particulas": ("confeti", "chispas", "destellos", "polvo", "estrellas"),
    "moneda": ("monedas", "dinero", "pesos", "coin", "ventas"),
    "grafica": ("barras", "chart", "infografia", "datos", "estadistica", "pastel"),
    "logo": ("marca", "isotipo", "logotipo"),
    "telefono": ("celular", "movil", "app", "pantalla", "maqueta"),
    "golpe": ("impacto", "slam", "beat", "remate", "pum"),
    "whoosh": ("soplo", "zum", "barrido", "swish"),
    "karaoke": ("subtitulos", "palabras", "captions"),
    "zoom": ("acercamiento", "acercar"),
    "desenfoque": ("blur", "borroso", "movimiento"),
    "arcoiris": ("rainbow", "colores", "multicolor", "iridiscente"),
    "notificacion": ("aviso", "alerta", "mensaje", "ping"),
    "contador": ("numero", "cifra", "cuenta", "conteo"),
}


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or "").lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def _tokens(s: str) -> list[str]:
    out = []
    for w in re.findall(r"[a-z0-9]+", _norm(s)):
        if len(w) < 3:
            continue
        for suf in ("es", "s"):
            if len(w) > 4 and w.endswith(suf):
                w = w[: -len(suf)]
                break
        out.append(w)
    return out


def _expandir(ts: list[str]) -> set:
    out = set(ts)
    for t in ts:
        for k, vs in _SINONIMOS.items():
            raices = {k.rstrip("s")} | {v.rstrip("s") for v in vs}
            if t in raices or any(t.startswith(r) or r.startswith(t) for r in raices if len(r) >= 4 and len(t) >= 4):
                out |= raices
    return out


def _resumenes(tipo: str | None = None) -> list[dict]:
    return [r for r in _bib.listar() if tipo is None or r["tipo"] == tipo]


def buscar(necesidad: str, tipo: str | None = None, n: int = 8) -> list[dict]:
    """Elementos instalados que encajan con una necesidad en lenguaje natural (léxico + sinónimos, sin red ni IA).
    → [{"ref", "id", "tipo", "motor", "nombre", "descripcion", "plano", "params", "puntaje", "critica", "origen"}]"""
    exactas = set(_tokens(necesidad))
    q = _expandir(list(exactas))
    if not q:
        return []
    sinonimos = q - exactas
    out = []
    for r in _resumenes(tipo):
        campos = {"id": 3.0, "nombre": 3.0, "categoria": 1.5, "descripcion": 2.0}
        s, todas = 0.0, set()
        for c, peso in campos.items():
            ts = set(_tokens(str(r.get(c) or "").replace("_", " ").replace(".", " ")))
            s += peso * (len(exactas & ts) + 0.5 * len(sinonimos & ts))      # la palabra exacta pesa el doble
            todas |= exactas & ts
        for e in r.get("ejemplos") or []:
            s += 0.5 * len(q & set(_tokens(str(e.get("desc", "")))))
        if s <= 0:
            continue
        if len(exactas) > 1 and todas == exactas:
            s += 2.0                                                          # están todas las palabras pedidas
        cr = (r.get("critica") or {}).get("puntaje")
        if isinstance(cr, (int, float)):
            s += 0.15 * (cr - 7.0)
        if _legado.formato(r.get("formato")) == "defx/2":
            s += 0.2
        out.append({"ref": r["ref"], "id": r["id"], "tipo": r["tipo"], "motor": r["motor"], "nombre": r.get("nombre"),
                    "descripcion": r.get("descripcion"), "plano": r.get("plano"),
                    "params": [p.get("id") for p in r.get("parametros", [])], "puntaje": round(s, 2),
                    "critica": cr, "origen": r.get("origen")})
    out.sort(key=lambda x: (-x["puntaje"], x["ref"]))
    return out[: max(1, int(n))]


_ORDEN_CAT = ("grafico", "fondo", "efecto", "filtro_py", "pieza", "sonido")
_TITULO_CAT = {"grafico": "Gráficos HTML", "fondo": "Fondos", "efecto": "Efectos (plano post)",
               "filtro_py": "Filtros Python (plano post)", "pieza": "Piezas (combinan varios)",
               "sonido": "Sonidos (en \"sonido\" de un gráfico o en audio_pro.sfx)"}


def catalogo_llm(max_items: int = 60) -> str:
    """Texto compacto (≤ ~4500 caracteres con 60 elementos) con los elementos del Taller para el prompt del plan.
    Incluye todos los defx/2 y los tipos nuevos; los plugins defx/1 salen en plugins.catalogo_llm()."""
    grupos = {k: [] for k in _ORDEN_CAT}
    for r in _bib.listar():
        if _legado.formato(r.get("formato")) != "defx/2" or r["tipo"] not in grupos:
            continue
        ps = []
        for p in r.get("parametros", [])[:4]:
            ps.append(p["id"] + ("" if p.get("tipo", "num") in ("num", "int") else f":{p.get('tipo')}"))
        cr = (r.get("critica") or {}).get("puntaje")
        txt = (f"{r['ref']}" + (f"({','.join(ps)})" if ps else "") + (f" [{r['plano']}]" if r.get("plano") else "")
               + f": {str(r.get('descripcion') or '')[:80]}" + (f" ({cr:.1f})" if isinstance(cr, (int, float)) else ""))
        grupos[r["tipo"]].append(txt)
    total = sum(len(v) for v in grupos.values())
    if not total:
        return ""
    L = ["Elementos del Taller (en \"graficos\": {\"id\", \"elemento\": \"id@x.y.z\", \"params\": {...}, "
         "\"t_in\"+\"dur\" | \"cue\"+\"dur\", \"plano\", \"zona\"}; textos visibles van como params de texto):"]
    usados = 0
    for k in _ORDEN_CAT:
        xs = grupos[k][: max(0, max_items - usados)]
        if xs:
            L.append(f"- {_TITULO_CAT[k]}: " + "; ".join(xs))
            usados += len(xs)
    L.append("Si el video necesita algo que no está aquí, pídelo al Taller (necesidades.json \"crear\" o acción crear).")
    return "\n".join(L) + "\n"


# ============================================================================================== promoción
def _log(evento: dict) -> None:
    try:
        from videostudio.perfiles import carpeta_perfil
        with open(os.path.join(carpeta_perfil(), "plugins_ia.jsonl"), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(evento, ensure_ascii=False) + "\n")
    except OSError:
        pass


def _id_destino(pid_pedido: str, variante_de: str | None, huella_nueva: str) -> tuple[str, str]:
    """(id, versión) en la biblioteca: usr.<id>@1.0.0; si ya existe con otro código → id nuevo con sufijo, salvo que
    el pedido diga variante_de (entonces la siguiente versión del mismo id)."""
    from videostudio.plugins.manifest import RE_ID
    base = "usr." + re.sub(r"[^a-z0-9_]", "_", _norm(pid_pedido))[:48].strip("_")
    if variante_de:
        vid = variante_de.split("@")[0]
        if RE_ID.match(vid) and _bib.versiones(vid):
            return vid, _bib.siguiente_version(vid)
    pid, k = base, 2
    while True:
        vs = _bib.versiones(pid)
        if not vs:
            return pid, "1.0.0"
        if any(huella_carpeta(v.carpeta) == huella_nueva for v in vs):
            v = next(v for v in vs if huella_carpeta(v.carpeta) == huella_nueva)
            return pid, v.version
        pid = f"{base}_{k}"
        k += 1


def promover(carpeta: str, origen: str = "personal", *, forzar: bool = False, informe: dict | None = None) -> str:
    """Guarda el borrador de `carpeta` en la biblioteca (`plugins.guardar`, inmutable) → ref 'usr.<id>@x.y.z'.
    Exige validación estática limpia y un informe con decisión 'promover' (puntaje ≥ 7.5 sin graves), salvo
    `forzar=True`. Copia manifest + código + archivos propios + preview.mp4/miniatura.png de la prueba."""
    from .validar import validar
    from .borrador import leer_estado, leer_pedido, guardar_estado
    errs = validar(carpeta)
    if errs:
        raise TallerError("no se puede promover: " + "; ".join(errs[:5]))
    if informe is None:
        try:
            with open(os.path.join(carpeta, "informe.json"), encoding="utf-8") as fh:
                informe = json.load(fh)
        except (OSError, ValueError):
            informe = None
    estado = leer_estado(carpeta) or {}
    canon = (estado.get("informes") or [None])[-1]
    if canon:                               # el informe canónico es el de la app (el autor podría editar el suyo)
        informe = canon
    if not forzar:
        if not informe or informe.get("decision") != "promover":
            raise TallerError("no se puede promover sin un informe con decisión 'promover' (puntaje ≥ 7.5)")
        pj = (informe.get("critica") or {}).get("puntaje")
        if not isinstance(pj, (int, float)) or pj < PUNTAJE_MIN:
            raise TallerError(f"puntaje {pj} < {PUNTAJE_MIN}: no se promueve")
    with open(os.path.join(carpeta, "manifest.json"), encoding="utf-8") as fh:
        m = json.load(fh)
    from videostudio.plugins.manifest import normalizar
    m = normalizar(m)
    pedido = leer_pedido(carpeta) or {}
    h = huella_carpeta(carpeta)
    pid, ver = _id_destino(pedido.get("id") or m["id"].split(".")[-1], pedido.get("variante_de"), h)
    m["id"], m["version"], m["formato"] = pid, ver, "defx/2"
    m.setdefault("autor", "IA (Claude) · Taller")
    if m.get("autor") in (None, "", "desconocido"):
        m["autor"] = "IA (Claude) · Taller"
    if informe:
        cr = informe.get("critica") or {}
        m["critica"] = {"puntaje": cr.get("puntaje"), "ronda": informe.get("ronda"),
                        "fecha": _dt.date.today().isoformat(), "fuente": cr.get("fuente", "critico")}
        med = informe.get("medidas") or {}
        if isinstance(med.get("ms_cuadro_p95"), (int, float)):
            m["costo"] = {"ms_cuadro_1080x1920": round(float(med.get("ms_cuadro_p50") or med["ms_cuadro_p95"]), 2),
                          "ms_cuadro_p95": round(float(med["ms_cuadro_p95"]), 2)}
    if estado.get("uso") or estado.get("costo_usd"):
        m["creado_con_ia"] = {"fecha": _dt.datetime.now().isoformat(timespec="seconds"),
                              "pedido": str(pedido.get("pedido", ""))[:200], "origen": pedido.get("origen"),
                              "modelo": estado.get("modelo"), "tokens": estado.get("uso") or {},
                              "tokens_total": sum(v for v in (estado.get("uso") or {}).values()
                                                  if isinstance(v, (int, float))),
                              "costo_usd": round(float(estado.get("costo_usd") or 0), 5),
                              "rondas": len(estado.get("informes") or []), "intentos": len(estado.get("informes") or [])}
    if m["tipo"] == "pieza":
        from .pieza import refs
        with open(os.path.join(carpeta, m["codigo"]), encoding="utf-8") as fh:
            m["requiere"] = sorted(set(refs(json.load(fh))))
    with open(os.path.join(carpeta, m["codigo"]), encoding="utf-8") as fh:
        codigo = fh.read()
    extras = {}
    for f in archivos_propios(carpeta, m):
        if f not in ("manifest.json", m["codigo"]):
            with open(os.path.join(carpeta, f), "rb") as fh:
                extras[f] = fh.read()
    for f in ("preview.mp4", "miniatura.png"):
        p = os.path.join(carpeta, "_prueba", f)
        if os.path.isfile(p):
            with open(p, "rb") as fh:
                extras[f] = fh.read()
    try:
        pl = _bib.guardar(m, codigo, origen, extras=extras, probar=False)
    except PluginError as e:
        raise TallerError(f"no se pudo guardar en la biblioteca: {e}") from e
    estado["promovido"] = {"ref": pl.ref, "fecha": _dt.datetime.now().isoformat(timespec="seconds"),
                           "origen": origen, "huella": huella_carpeta(pl.carpeta)}
    guardar_estado(carpeta, estado)
    _log({"fecha": estado["promovido"]["fecha"], "evento": "taller_promovido", "ref": pl.ref, "tipo": pl.tipo,
          "puntaje": (m.get("critica") or {}).get("puntaje"), "costo_usd": (m.get("creado_con_ia") or {}).get("costo_usd"),
          "tokens_total": (m.get("creado_con_ia") or {}).get("tokens_total")})
    try:
        from videostudio import estilo
        estilo.registrar("plugin_aceptado", {"id": pl.id, "ref": pl.ref, "tipo": pl.tipo, "taller": True})
    except Exception:  # noqa: BLE001  (el registro de estilo es opcional)
        pass
    return pl.ref
