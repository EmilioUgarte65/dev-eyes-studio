# -*- coding: utf-8 -*-
"""Kit de marca (F1, docs/marca.md): logos, colores, tipografías, intro y outro, marca de agua, música y LUTs.

Dos ámbitos: el del PERFIL (`<perfil>\\marca\\`) y el de la EMPRESA (`<empresa>\\marca\\`, compartido por todos los
perfiles). Cada uno es `kit.json` + `archivos\\` (el kit es autocontenido: los archivos se copian dentro).
`kit_actual()` elige según la preferencia del perfil `marca_origen` (auto = el del perfil si tiene algo, si no
el de la empresa) y devuelve las rutas ya absolutas.
"""
from __future__ import annotations

import copy
import datetime as _dt
import json
import os
import re
import shutil
import tempfile
import threading

FORMATO = "deveyes-marca/1"
AMBITOS = ("perfil", "empresa")
ORIGENES = ("auto", "perfil", "empresa", "ninguno")
TIPOS = {   # tipo de archivo -> extensiones aceptadas
    "logo": (".png", ".jpg", ".jpeg", ".webp"),
    "musica": (".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac"),
    "lut": (".cube",),
    "intro": (".mp4", ".mov", ".webm", ".mkv", ".png", ".jpg", ".jpeg"),
    "outro": (".mp4", ".mov", ".webm", ".mkv", ".png", ".jpg", ".jpeg"),
    "tipografia": (".ttf", ".otf"),
}
MAX_BYTES = 400 * 1024 * 1024
POSICIONES_MARCA_AGUA = ("esquina_sup_der", "esquina_sup_izq", "esquina_inf_der", "esquina_inf_izq", "barra_superior")
_LOCK = threading.RLock()


def vacio() -> dict:
    return {"formato": FORMATO, "nombre": "", "actualizado": None, "usar_en_nuevos": True,
            "logos": [], "colores": {"primario": "", "secundario": "", "acento": "", "texto": "#FFFFFF", "fondo": "#000000"},
            "tipografias": {"titulos": "", "texto": ""}, "intro": None, "outro": None,
            "marca_agua": {"activa": True, "pos": "esquina_sup_der", "ancho": 190, "opacidad": 0.85},
            "musica": [], "luts": [], "textos": {"cierre": "", "cta": "", "eslogan": ""}}


def carpeta(ambito: str) -> str:
    from videostudio import perfiles
    if ambito not in AMBITOS:
        raise ValueError(f"Ámbito no válido: {ambito}")
    base = perfiles.carpeta_perfil() if ambito == "perfil" else perfiles.dir_empresa()
    d = os.path.join(base, "marca")
    os.makedirs(os.path.join(d, "archivos"), exist_ok=True)
    return d


def _ruta(ambito: str) -> str:
    return os.path.join(carpeta(ambito), "kit.json")


def leer(ambito: str) -> dict:
    k = vacio()
    try:
        with open(_ruta(ambito), encoding="utf-8") as fh:
            d = json.load(fh)
        if isinstance(d, dict):
            for key, v in d.items():
                if isinstance(k.get(key), dict) and isinstance(v, dict):
                    k[key].update(v)
                else:
                    k[key] = v
    except (OSError, ValueError):
        pass
    return k


def _guardar(ambito: str, k: dict) -> dict:
    k["formato"] = FORMATO
    k["actualizado"] = _dt.datetime.now().isoformat(timespec="seconds")
    r = _ruta(ambito)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(r), suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(k, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, r)
    return k


def tiene_contenido(k: dict) -> bool:
    return bool(k.get("logos") or any((k.get("colores") or {}).get(c) for c in ("primario", "secundario", "acento"))
                or k.get("musica") or k.get("luts") or k.get("intro") or k.get("outro")
                or any((k.get("tipografias") or {}).values()) or k.get("nombre"))


def _hex(v) -> str:
    v = str(v or "").strip()
    if v and not re.fullmatch(r"#[0-9A-Fa-f]{6}", v):
        raise ValueError(f"Color no válido: {v} (usa #RRGGBB)")
    return v.upper()


def editar(ambito: str, cambios: dict) -> dict:
    """Cambia nombre, colores, tipografías (nombre de sistema o archivo del kit), marca de agua, textos,
    usar_en_nuevos y qué música/LUT/logo es el principal o por defecto."""
    with _LOCK:
        k = leer(ambito)
        if "nombre" in cambios:
            k["nombre"] = str(cambios["nombre"] or "")[:60]
        if "usar_en_nuevos" in cambios:
            k["usar_en_nuevos"] = bool(cambios["usar_en_nuevos"])
        for c, v in (cambios.get("colores") or {}).items():
            if c in k["colores"]:
                k["colores"][c] = _hex(v)
        for c, v in (cambios.get("tipografias") or {}).items():
            if c in k["tipografias"]:
                k["tipografias"][c] = str(v or "")[:120]
        for c, v in (cambios.get("textos") or {}).items():
            if c in k["textos"]:
                k["textos"][c] = str(v or "")[:120]
        ma = cambios.get("marca_agua")
        if isinstance(ma, dict):
            if "activa" in ma:
                k["marca_agua"]["activa"] = bool(ma["activa"])
            if ma.get("pos") in POSICIONES_MARCA_AGUA:
                k["marca_agua"]["pos"] = ma["pos"]
            if "ancho" in ma:
                k["marca_agua"]["ancho"] = max(40, min(800, int(ma["ancho"])))
            if "opacidad" in ma:
                k["marca_agua"]["opacidad"] = max(0.1, min(1.0, float(ma["opacidad"])))
        for lista, campo in (("logos", "principal"), ("musica", "por_defecto"), ("luts", "por_defecto")):
            elegido = cambios.get(f"{lista}_{campo}")
            if elegido is not None:
                for x in k[lista]:
                    x[campo] = x["archivo"] == elegido
        for cual in ("intro", "outro"):
            if isinstance(cambios.get(f"{cual}_dur"), (int, float)) and k.get(cual):
                k[cual]["dur"] = max(0.5, min(15.0, float(cambios[f"{cual}_dur"])))
        return _guardar(ambito, k)


def _nombre_libre(dirn: str, nombre: str) -> str:
    base, ext = os.path.splitext(re.sub(r"[^\w.\- ]+", "_", os.path.basename(nombre)).strip() or "archivo")
    n, i = base + ext, 2
    while os.path.exists(os.path.join(dirn, n)):
        n, i = f"{base}_{i}{ext}", i + 1
    return n


def agregar_archivo(ambito: str, tipo: str, origen: str, nombre: str | None = None) -> dict:
    """Copia `origen` dentro del kit y lo registra. Devuelve el kit."""
    if tipo not in TIPOS:
        raise ValueError(f"Tipo no válido: {tipo}")
    ext = os.path.splitext(nombre or origen)[1].lower()
    if ext not in TIPOS[tipo]:
        raise ValueError(f"Para {tipo} se aceptan: {', '.join(TIPOS[tipo])}")
    if not os.path.isfile(origen):
        raise FileNotFoundError(f"No existe {origen}")
    if os.path.getsize(origen) > MAX_BYTES:
        raise ValueError("El archivo es demasiado grande para el kit (máx. 400 MB)")
    with _LOCK:
        dirn = os.path.join(carpeta(ambito), "archivos")
        if tipo in ("logo", "musica", "lut"):   # el mismo archivo dos veces no se duplica
            import filecmp
            k0 = leer(ambito)
            for x in k0[{"logo": "logos", "musica": "musica", "lut": "luts"}[tipo]]:
                r = os.path.join(dirn, x["archivo"])
                if os.path.isfile(r) and os.path.getsize(r) == os.path.getsize(origen) and filecmp.cmp(r, origen, shallow=False):
                    return k0
        arch = _nombre_libre(dirn, nombre or origen)
        shutil.copy2(origen, os.path.join(dirn, arch))
        k = leer(ambito)
        etiqueta = os.path.splitext(os.path.basename(nombre or origen))[0][:60]
        if tipo == "logo":
            k["logos"].append({"archivo": arch, "nombre": etiqueta, "principal": not k["logos"]})
        elif tipo == "musica":
            k["musica"].append({"archivo": arch, "nombre": etiqueta, "por_defecto": not k["musica"]})
        elif tipo == "lut":
            k["luts"].append({"archivo": arch, "nombre": etiqueta, "por_defecto": not k["luts"]})
        elif tipo in ("intro", "outro"):
            _quitar_fisico(ambito, (k.get(tipo) or {}).get("archivo"))
            k[tipo] = {"archivo": arch, "nombre": etiqueta, "dur": 2.5 if ext in (".png", ".jpg", ".jpeg") else None}
        elif tipo == "tipografia":
            campo = "titulos" if not k["tipografias"].get("titulos") else "texto"
            k["tipografias"][campo] = arch
        return _guardar(ambito, k)


def _quitar_fisico(ambito: str, archivo: str | None) -> None:
    if not archivo:
        return
    r = os.path.join(carpeta(ambito), "archivos", os.path.basename(archivo))
    if os.path.isfile(r):
        os.remove(r)


def quitar_archivo(ambito: str, tipo: str, archivo: str) -> dict:
    with _LOCK:
        k = leer(ambito)
        archivo = os.path.basename(archivo)
        lista = {"logo": "logos", "musica": "musica", "lut": "luts"}.get(tipo)
        if lista:
            antes = len(k[lista])
            k[lista] = [x for x in k[lista] if x["archivo"] != archivo]
            if len(k[lista]) == antes:
                raise KeyError(archivo)
            campo = "principal" if lista == "logos" else "por_defecto"
            if k[lista] and not any(x.get(campo) for x in k[lista]):
                k[lista][0][campo] = True
        elif tipo in ("intro", "outro"):
            k[tipo] = None
        elif tipo == "tipografia":
            for c, v in k["tipografias"].items():
                if v == archivo:
                    k["tipografias"][c] = ""
        else:
            raise ValueError(f"Tipo no válido: {tipo}")
        _quitar_fisico(ambito, archivo)
        return _guardar(ambito, k)


def ruta_archivo(ambito: str, archivo: str) -> str:
    r = os.path.join(carpeta(ambito), "archivos", os.path.basename(archivo))
    if not os.path.isfile(r):
        raise FileNotFoundError(archivo)
    return r


def origen_preferido() -> str:
    from videostudio import perfiles
    o = perfiles.prefs().get("marca_origen") or "auto"
    return o if o in ORIGENES else "auto"


def poner_origen(origen: str) -> str:
    from videostudio import perfiles
    if origen not in ORIGENES:
        raise ValueError(f"Origen no válido: {origen}")
    perfiles.guardar_prefs({"marca_origen": origen})
    return origen


def resolver(k: dict, ambito: str) -> dict:
    """Copia del kit con rutas absolutas (`ruta`) en cada archivo y `origen`."""
    k = copy.deepcopy(k)
    base = os.path.join(carpeta(ambito), "archivos")

    def abs_(a):
        return os.path.join(base, a) if a else ""
    for lista in ("logos", "musica", "luts"):
        for x in k.get(lista) or []:
            x["ruta"] = abs_(x["archivo"])
    for cual in ("intro", "outro"):
        if k.get(cual):
            k[cual]["ruta"] = abs_(k[cual]["archivo"])
    k["tipografias_rutas"] = {c: (abs_(v) if v and os.path.splitext(v)[1].lower() in TIPOS["tipografia"] else "")
                              for c, v in (k.get("tipografias") or {}).items()}
    k["origen"] = ambito
    k["logo"] = next((x for x in k.get("logos") or [] if x.get("principal")), (k.get("logos") or [None])[0])
    k["musica_defecto"] = next((x for x in k.get("musica") or [] if x.get("por_defecto")), None)
    k["lut_defecto"] = next((x for x in k.get("luts") or [] if x.get("por_defecto")), None)
    return k


def kit_actual() -> dict | None:
    """Kit de marca que usan los videos nuevos del perfil activo (rutas absolutas) o None.
    Para pipeline/gusto y la IA: ver docs/marca.md §4."""
    o = origen_preferido()
    if o == "ninguno":
        return None
    for amb in (("perfil", "empresa") if o == "auto" else (o,)):
        k = leer(amb)
        if tiene_contenido(k):
            return resolver(k, amb)
    return None


def kit_proyecto(carpeta_proyecto: str) -> dict | None:
    """Kit con el que se creó el proyecto (`<proyecto>\\marca.json`), o None."""
    try:
        with open(os.path.join(carpeta_proyecto, "marca.json"), encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def resumen_para_ia(k: dict | None = None, maximo: int = 700) -> str:
    """Texto corto para la sesión de Claude ('' si no hay kit)."""
    k = k if k is not None else kit_actual()
    if not k:
        return ""
    p = []
    col = {c: v for c, v in (k.get("colores") or {}).items() if v}
    if col:
        p.append("colores " + ", ".join(f"{c} {v}" for c, v in col.items()))
    tip = {c: os.path.splitext(v)[0] for c, v in (k.get("tipografias") or {}).items() if v}
    if tip:
        p.append("tipografías " + ", ".join(f"{c}: {v}" for c, v in tip.items()))
    if k.get("logo"):
        p.append("logo «logo» (ya está en los archivos del proyecto)")
    ma = k.get("marca_agua") or {}
    if ma.get("activa") and k.get("logo"):
        p.append(f"marca de agua del logo ({ma.get('pos', 'esquina_sup_der').replace('_', ' ')})")
    if k.get("intro"):
        p.append("intro de marca al inicio")
    if k.get("outro"):
        p.append("outro de marca al final")
    if k.get("musica_defecto"):
        p.append(f"música de marca «{k['musica_defecto']['nombre']}»")
    if k.get("lut_defecto"):
        p.append(f"LUT de marca «{k['lut_defecto']['nombre']}»")
    tx = {c: v for c, v in (k.get("textos") or {}).items() if v}
    if tx:
        p.append("textos: " + ", ".join(f"{c} \"{v}\"" for c, v in tx.items()))
    if not p:
        return ""
    s = f"Kit de marca{(' «' + k['nombre'] + '»') if k.get('nombre') else ''} (respétalo en todo el video): " + "; ".join(p) + "."
    return s if len(s) <= maximo else s[: maximo - 1] + "…"


def _norm_fuente(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


# lo que el navegador pone cuando la página NO eligió letra: no es la tipografía de la marca
_FUENTES_GENERICAS = {"sansserif", "serif", "monospace", "cursive", "fantasy", "systemui", "uisansserif", "uiserif",
                      "applesystem", "blinkmacsystemfont", "inherit", "initial", "timesnewroman", "times"}


def fuente_instalada(familia: str, titulos: bool = False) -> str:
    """Archivo .ttf/.otf instalado en Windows para una familia («Source Sans Pro», «Segoe UI»…) o "". Busca por el
    nombre del archivo en %WINDIR%\\Fonts y en las fuentes del usuario; para títulos prefiere Bold/Black. Las
    familias genéricas o por defecto del navegador (serif, system-ui, Times New Roman…) no cuentan."""
    objetivo = _norm_fuente(familia)
    if len(objetivo) < 3 or objetivo in _FUENTES_GENERICAS:
        return ""
    dirs = [os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"),
            os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows", "Fonts")]
    candidatos = []
    for d in dirs:
        try:
            nombres = os.listdir(d)
        except OSError:
            continue
        for n in nombres:
            base, ext = os.path.splitext(n)
            if ext.lower() in TIPOS["tipografia"] and _norm_fuente(base).startswith(objetivo):
                candidatos.append(os.path.join(d, n))
    if not candidatos:
        return ""

    def puntos(r):
        b = _norm_fuente(os.path.splitext(os.path.basename(r))[0])[len(objetivo):]
        if "italic" in b or b.endswith("i") and len(b) <= 2:
            return 9
        if titulos:
            return 0 if b in ("bold", "b", "bd", "black", "heavy", "extrabold") else (1 if "bold" in b else 3)
        return 0 if b in ("", "regular", "r") else 2
    return sorted(candidatos, key=lambda r: (puntos(r), len(r)))[0]


def _sin_fondo_blanco(ruta: str) -> str | None:
    """Si el logo es OPACO sobre un fondo casi blanco (el borde es blanco en ≥ 90 %), una copia `<logo>_sin_fondo.png`
    con el blanco hecho transparente («color a alfa»: los bordes suavizados quedan bien) y recortada a lo que tiene
    tinta. None si ya era transparente o el fondo no es blanco."""
    import numpy as np
    from PIL import Image
    try:
        im = Image.open(ruta).convert("RGBA")
    except OSError:
        return None
    a = np.asarray(im).astype(np.float32) / 255.0
    if min(a.shape[:2]) < 8:
        return None
    borde = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]])
    if ((borde[:, 3] > 0.98) & (borde[:, :3].min(axis=1) > 0.92)).mean() < 0.9:
        return None
    rgb, alfa0 = a[..., :3], a[..., 3]
    lejos = (1.0 - rgb).max(axis=2)                        # cuánto se aleja del blanco (0 = blanco puro)
    # mate suave: casi blanco → transparente; un color ya claramente de tinta (≥ 0.25 del blanco) queda OPACO y con su
    # color exacto (un «color a alfa» puro volvía translúcidos los colores claros de la marca); el borde suavizado
    # se des-mezcla con el blanco
    alfa = np.clip((lejos - 0.04) / 0.21, 0.0, 1.0)
    color = np.where(alfa[..., None] > 1e-3, (rgb - (1.0 - alfa[..., None])) / np.maximum(alfa[..., None], 1e-3), 0)
    color = np.where(alfa[..., None] >= 1.0, rgb, color)
    out = np.dstack([np.clip(color, 0, 1), alfa * alfa0])
    res = Image.fromarray((out * 255 + 0.5).astype("uint8"), "RGBA")
    caja = res.getchannel("A").point(lambda v: 255 if v > 10 else 0).getbbox()
    if not caja:
        return None
    m = max(2, round(0.04 * max(caja[2] - caja[0], caja[3] - caja[1])))
    res = res.crop((max(0, caja[0] - m), max(0, caja[1] - m), min(res.width, caja[2] + m), min(res.height, caja[3] + m)))
    destino = os.path.splitext(ruta)[0] + "_sin_fondo.png"
    res.save(destino, "PNG")
    return destino


def _color_de_logo(ruta: str) -> str:
    """Color de marca más presente en el logo (píxeles opacos, saturados y con luz: sirve de acento sobre video)
    como #RRGGBB, o ""."""
    import colorsys
    from collections import Counter

    from PIL import Image
    try:
        im = Image.open(ruta).convert("RGBA")
    except OSError:
        return ""
    im.thumbnail((160, 160))
    cuenta = Counter()
    for r, g, b, al in im.getdata():
        if al < 200:
            continue
        _h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        if s > 0.3 and v > 0.45:
            cuenta[(r // 16, g // 16, b // 16)] += 1
    if not cuenta or sum(cuenta.values()) < 30:
        return ""
    r, g, b = cuenta.most_common(1)[0][0]
    return f"#{r * 16 + 8:02X}{g * 16 + 8:02X}{b * 16 + 8:02X}"


def _logo_compuesto(logos: list[dict], carpeta: str) -> dict | None:
    """El «lockup» que muestra la propia página: ícono cuadrado + logotipo ancho (los dos detectados en la página o en
    el manifest, nunca la imagen para redes), lado a lado y a la altura del logotipo (el ícono solo se reduce)."""
    from PIL import Image

    def medida(x):
        try:
            with Image.open(x["ruta"]) as im:
                return im.size
        except OSError:
            return (0, 0)
    utiles = [x for x in logos[:4] if "og" not in str(x.get("nombre") or "").lower()
              and "redes" not in str(x.get("nombre") or "").lower()]
    iconos = [x for x in utiles if medida(x)[1] and 0.75 <= medida(x)[0] / medida(x)[1] <= 1.33]
    palabras = [x for x in utiles if medida(x)[1] and medida(x)[0] / medida(x)[1] >= 3 and medida(x)[0] >= 250]
    if not iconos or not palabras:
        return None
    ic, pa = iconos[0], palabras[0]
    if ic is pa:
        return None
    try:
        im_i = Image.open(ic["ruta"]).convert("RGBA")
        im_p = Image.open(pa["ruta"]).convert("RGBA")
    except OSError:
        return None
    alto = min(im_i.height, round(im_p.height * 1.3))
    im_i = im_i.resize((max(1, round(im_i.width * alto / im_i.height)), alto), Image.LANCZOS)
    hueco = round(im_p.height * 0.3)
    lienzo = Image.new("RGBA", (im_i.width + hueco + im_p.width, max(alto, im_p.height)), (0, 0, 0, 0))
    lienzo.alpha_composite(im_i, (0, (lienzo.height - im_i.height) // 2))
    lienzo.alpha_composite(im_p, (im_i.width + hueco, (lienzo.height - im_p.height) // 2))
    destino = os.path.join(carpeta, "programa", "logos", "logo_compuesto.png")
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    lienzo.save(destino, "PNG")
    return {"archivo": os.path.basename(destino), "ruta": destino, "nombre": "ícono + logotipo de la página",
            "principal": True}


def desde_programa(carpeta_proyecto: str, proy=None, *, logo_principal: bool = True) -> dict | None:
    """Kit de marca del PROGRAMA capturado (`<proyecto>\\programa\\marca_detectada.json`, deveyes-marca/1 de
    videostudio/programa) escrito como `<proyecto>\\marca.json` (lo que lee pipeline/gusto.py), SIN tocar el kit
    global del usuario. Encima del kit con que se creó el proyecto: colores detectados (hex válidos), logo detectado
    como principal, tipografías solo si están instaladas en Windows (las webfonts no se bajan) y textos.
    Con `proy` (pipeline.Proyecto): el logo del programa queda como el logo del proyecto (el otro logo pasa a imagen)
    y el color principal del cuestionario se llena si estaba vacío. Devuelve el kit escrito o None."""
    try:
        with open(os.path.join(carpeta_proyecto, "programa", "marca_detectada.json"), encoding="utf-8-sig") as fh:
            det = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(det, dict):
        return None
    base = kit_proyecto(carpeta_proyecto) or {}
    k = vacio()
    for key, v in base.items():   # el kit del proyecto (el del usuario, si se creó con uno) como punto de partida
        if isinstance(k.get(key), dict) and isinstance(v, dict):
            k[key].update(v)
        else:
            k[key] = copy.deepcopy(v)
    k["nombre"] = str(det.get("nombre") or k.get("nombre") or "")[:60]
    for c, v in (det.get("colores") or {}).items():
        if c in k["colores"] and v:
            try:
                k["colores"][c] = _hex(v)
            except ValueError:
                pass
    tip = det.get("tipografias") or {}
    rutas = dict(k.get("tipografias_rutas") or {})
    for c in ("titulos", "texto"):
        fam = str(tip.get(c) or "").split(",")[0].strip().strip("'\"")
        archivo = fuente_instalada(fam, titulos=c == "titulos") if fam else ""
        if archivo:
            k["tipografias"][c] = fam[:120]
            rutas[c] = archivo
    k["tipografias_rutas"] = rutas
    logos = [dict(x) for x in det.get("logos") or [] if isinstance(x, dict) and os.path.isfile(str(x.get("ruta") or ""))]
    for x in logos:   # logo opaco sobre blanco: en el video va sobre fondos oscuros o desenfocados → sin el recuadro
        sf = _sin_fondo_blanco(x["ruta"])
        if sf:
            x.update(ruta=sf, archivo=os.path.basename(sf), sin_fondo=True)
    if logos:
        comp = _logo_compuesto(logos, carpeta_proyecto)
        if comp:
            logos.insert(0, comp)
        for i, x in enumerate(logos):
            x["principal"] = i == 0
        det_col = det.get("colores") or {}
        if not any(re.fullmatch(r"#[0-9A-Fa-f]{6}", str(det_col.get(c) or "")) for c in ("primario", "acento")):
            # la página casi blanca no dio color: el de SU logo (manda sobre el del kit del usuario; primero el
            # ícono, que suele llevar el color de marca)
            for x in logos:
                c = _color_de_logo(x["ruta"])
                if c:
                    k["colores"]["primario"] = k["colores"]["acento"] = c
                    break
        previos = [dict(x, principal=False) for x in k.get("logos") or []
                   if isinstance(x, dict) and x.get("ruta") not in {y["ruta"] for y in logos}]
        k["logos"] = logos + previos
        k["logo"] = logos[0]
    tx = det.get("textos") or {}
    for c in ("cta", "eslogan", "cierre"):
        if tx.get(c) and not (k["textos"].get(c)):
            k["textos"][c] = str(tx[c])[:120]
    k.update(formato=FORMATO, origen="programa", url=str(det.get("url") or "")[:300],
             actualizado=_dt.datetime.now().isoformat(timespec="seconds"), kit_previo=base.get("origen"))
    destino = os.path.join(carpeta_proyecto, "marca.json")
    tmp = destino + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(k, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, destino)
    if proy is not None:
        _programa_en_proyecto(proy, k, logo_principal)
    return k


def _programa_en_proyecto(proy, k: dict, logo_principal: bool) -> None:
    """El logo del programa como logo del proyecto y su color en el cuestionario (si estaba vacío)."""
    lg = (k.get("logo") or {}).get("ruta")
    if logo_principal and lg and os.path.isfile(lg):
        norm = os.path.normcase(os.path.abspath(lg))
        de_captura = os.path.normcase(os.path.abspath(os.path.join(proy.carpeta, "programa", "logos"))) + os.sep
        try:
            for m in proy.medios():
                r = os.path.normcase(os.path.abspath(m.get("ruta", "")))
                es = r == norm
                if m.get("rol") == "logo" and not es:
                    if r.startswith(de_captura):
                        proy.quitar_medio(m["ruta"])           # el mismo logo de la captura, sin arreglar: sobra
                    else:
                        proy.actualizar_medio(m["ruta"], rol="imagen")   # el logo del kit del usuario: queda de imagen
                elif es and m.get("rol") != "logo":
                    proy.actualizar_medio(m["ruta"], rol="logo")
            if not any(os.path.normcase(os.path.abspath(m.get("ruta", ""))) == norm for m in proy.medios()):
                proy.agregar_medio(lg, rol="logo", nota="Logo del programa (detectado en su página)")
        except Exception:  # noqa: BLE001  (un medio raro no impide usar la marca)
            pass
    cu = dict(proy.cuestionario() or {})
    col = k.get("colores") or {}
    if not cu.get("color_principal") and (col.get("acento") or col.get("primario")):
        cu["color_principal"] = col.get("acento") or col.get("primario")
        proy.guardar_cuestionario(cu)


def aplicar_a_proyecto(proy, k: dict | None = None) -> list[str]:
    """Lo que hace "todo video nuevo usa el kit": agrega logo, música, intro y outro como medios del proyecto (por
    ruta, sin copiar), pone color, tipografía y textos en el cuestionario si estaban vacíos y deja
    `<proyecto>\\marca.json` con el kit usado. Devuelve la lista de cambios (vacía si no hay kit)."""
    k = k if k is not None else kit_actual()
    if not k or not k.get("usar_en_nuevos", True):
        return []
    cambios = []
    rutas = {m.get("ruta") for m in proy.medios()}

    def medio(ruta, rol, nota, desc):
        if ruta and os.path.isfile(ruta) and ruta not in rutas:
            try:
                proy.agregar_medio(ruta, rol=rol, nota=nota)
                rutas.add(ruta)
                cambios.append(desc)
            except Exception:
                pass
    if k.get("logo"):
        medio(k["logo"]["ruta"], "logo", "Logo del kit de marca" + (
            "; úsalo también como marca de agua" if (k.get("marca_agua") or {}).get("activa") else ""), "logo")
    if k.get("intro"):
        rol = "video" if os.path.splitext(k["intro"]["ruta"])[1].lower() not in (".png", ".jpg", ".jpeg") else "imagen"
        medio(k["intro"]["ruta"], rol, "Intro de la marca: va al inicio del video", "intro")
    if k.get("outro"):
        rol = "video" if os.path.splitext(k["outro"]["ruta"])[1].lower() not in (".png", ".jpg", ".jpeg") else "imagen"
        medio(k["outro"]["ruta"], rol, "Outro de la marca: va al final del video", "outro")
    if k.get("musica_defecto"):
        medio(k["musica_defecto"]["ruta"], "musica", "Música de la marca (cámbiala si quieres otra)", "música")
    cu = dict(proy.cuestionario() or {})
    antes = dict(cu)
    col = k.get("colores") or {}
    if not cu.get("color_principal") and (col.get("acento") or col.get("primario")):
        cu["color_principal"] = col.get("acento") or col.get("primario")
    t = (k.get("tipografias_rutas") or {}).get("titulos")
    if not cu.get("tipografia") and t and os.path.isfile(t):
        cu["tipografia"] = t
    tx = k.get("textos") or {}
    if not cu.get("texto_cierre") and tx.get("cierre"):
        cu["texto_cierre"] = tx["cierre"]
    if not cu.get("cta") and tx.get("cta"):
        cu["cta"] = tx["cta"]
    if cu != antes:
        proy.guardar_cuestionario(cu)
        cambios.append("colores y textos de la marca en el cuestionario")
    with open(proy.ruta("marca.json"), "w", encoding="utf-8") as fh:
        json.dump(k, fh, ensure_ascii=False, indent=2)
    return cambios
