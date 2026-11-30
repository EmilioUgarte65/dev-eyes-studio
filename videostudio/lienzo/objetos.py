# -*- coding: utf-8 -*-
"""Objetos que la IA inventó en una película (tornillo, llave, huella…): se guardan solos al aprobarla y se reusan después.

Un objeto es una función `nombre(U, X, Y, s, o)` precedida de `// objeto: qué es y qué hace`. Se guarda su código con las
funciones que usa, se vuelve a revisar (`lienzo.validar`) y se dibuja su miniatura: si no se dibuja sola, no se guarda. Para
reusarla, su código se le da a la IA como referencia y ella lo copia en la película nueva (que se revisa entera otra vez).
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re

MAX_OBJETO, MAX_REFERENCIA, PARECIDO = 9_000, 9_000, 0.5
_ID = re.compile(r"[a-z][a-z0-9_]{1,40}@\d{1,4}")


def carpeta() -> str:
    from videostudio.movimiento.elementos import almacen
    return os.path.join(os.path.dirname(almacen.carpeta_usuario()), "objetos")


def _bloque(src: str, i: int) -> int | None:
    """Fin (exclusivo) del bloque {…} que empieza en la primera llave desde i, saltando cadenas, plantillas y comentarios."""
    n, prof = len(src), 0
    i = src.find("{", i)
    while 0 <= i < n:
        c = src[i]
        if c in "'\"`":
            j = i + 1
            while j < n and src[j] != c:
                j += 2 if src[j] == "\\" else 1
            i = j
        elif src.startswith("//", i):
            i = src.find("\n", i)
            if i < 0:
                return None
        elif src.startswith("/*", i):
            i = src.find("*/", i) + 1
            if i <= 0:
                return None
        elif c == "{":
            prof += 1
        elif c == "}":
            prof -= 1
            if prof == 0:
                return i + 1
        i += 1
    return None


def _cuerpo(src: str, i: int) -> int | None:
    """Fin de la función cuyo `function nombre(` empieza en i (los parámetros pueden traer `o = {}`)."""
    j = src.find("(", i)
    prof = 0
    while 0 <= j < len(src):
        prof += {"(": 1, ")": -1}.get(src[j], 0)
        j += 1
        if prof == 0:
            return _bloque(src, j)
    return None


def _piezas(src: str) -> dict[str, str]:
    """Funciones y constantes de primer nivel: nombre → código."""
    out = {}
    for m in re.finditer(r"(?m)^function\s+(\w+)\s*\(", src):
        fin = _cuerpo(src, m.start())
        if fin:
            out[m.group(1)] = src[m.start():fin]
    for m in re.finditer(r"(?m)^(?:const|let)\s+(\w+)\s*=[^\n]*;[ \t]*$", src):
        out.setdefault(m.group(1), m.group(0))
    return out


def extraer(codigo: str) -> list[dict]:
    """[{nombre, descripcion, codigo}] de los objetos marcados, cada uno con lo que necesita para dibujarse."""
    src = codigo.replace("\r\n", "\n")
    piezas, out = _piezas(src), []
    for m in re.finditer(r"(?m)^//\s*objeto:\s*(.{4,200})\nfunction\s+(\w+)\s*\(\s*U\s*,", src):
        nombre = m.group(2)
        if nombre in ("cuadro", "sonidos") or nombre not in piezas:
            continue
        usa, pend = [], [nombre]
        while pend:
            k = pend.pop()
            if k in usa:
                continue
            usa.append(k)
            pend += [x for x in re.findall(r"\b[A-Za-z_]\w*\b", piezas[k]) if x in piezas and x not in usa]
        if "cuadro" in usa or "sonidos" in usa:
            continue
        cod = "\n".join(piezas[k] for k in reversed(usa))
        if len(cod) <= MAX_OBJETO:
            out.append({"nombre": nombre, "descripcion": m.group(1).strip(), "codigo": cod})
    return out[:12]


def _pieza(o: dict, paleta: list[str]) -> dict:
    from . import pieza_de
    g = {"concepto": o["descripcion"], "aspecto": "1:1", "musica": False, "voz": False, "direccion": {"paleta": paleta}, "escenas": [{"dur": 3.4}]}
    return pieza_de(g, o["codigo"] + f"\nfunction cuadro(x, T, U) {{ U.fondo(U.pal[0]); {o['nombre']}(U, U.cx, U.cy, 300, {{ T }}); }}")


def miniatura(o: dict, paleta: list[str]) -> bytes | None:
    """JPEG del objeto solo, o None si no se dibuja (falla o queda vacío)."""
    from videostudio import movimiento as mv
    from PIL import Image
    try:
        jpg = mv.previa_imagen(_pieza(o, paleta), 1, max_kb=120)
        im = Image.open(io.BytesIO(jpg)).convert("RGB")
    except Exception:  # un objeto que no corre solo no se guarda
        return None
    from PIL import ImageStat
    w, h = im.size
    im = im.crop((int(w * .14), int(h * .12), int(w * .88), int(h * .86)))      # sin el marco ni el segundo de la hoja
    if max(ImageStat.Stat(im).stddev) < 8:
        return None
    b = io.BytesIO()
    im.save(b, "JPEG", quality=88)
    return b.getvalue()


def guardar_de(codigo: str, guion: dict | None = None) -> list[str]:
    """Guarda los objetos de una película aprobada; devuelve sus refs (los repetidos no se duplican)."""
    from . import validar
    pal = [x for x in ((guion or {}).get("direccion") or {}).get("paleta") or [] if isinstance(x, str)] or ["#F4E7CF", "#FF5B2E", "#F5B83D", "#2B1437"]
    refs = []
    for o in extraer(codigo):
        if validar(o["codigo"] + "\nfunction cuadro(x,T,U){}"):
            continue
        h = hashlib.sha1(o["codigo"].encode("utf-8")).hexdigest()[:16]
        ya = next((x for x in lista() if x["huella"] == h), None)
        if ya:
            refs.append(ya["ref"])
            continue
        jpg = miniatura(o, pal)
        if not jpg:
            continue
        d = carpeta()
        os.makedirs(d, exist_ok=True)
        base = re.sub(r"[^a-z0-9_]", "", re.sub(r"(?<!^)(?=[A-Z])", "_", o["nombre"]).lower())[:40] or "objeto"
        if not base[0].isalpha() or len(base) < 2:
            base = "o_" + base
        v = 1 + max([int(x["ref"].rsplit("@", 1)[1]) for x in lista() if x["ref"].rsplit("@", 1)[0] == base], default=0)
        ruta = os.path.join(d, f"{base}@{v}")
        with open(ruta + ".jpg", "wb") as fh:
            fh.write(jpg)
        with open(ruta + ".json.tmp", "w", encoding="utf-8") as fh:
            json.dump({**o, "paleta": pal, "huella": h, "de": str((guion or {}).get("concepto") or "")[:160]}, fh, ensure_ascii=False, indent=1)
        os.replace(ruta + ".json.tmp", ruta + ".json")
        refs.append(f"{base}@{v}")
    return refs


def lista() -> list[dict]:
    d, out = carpeta(), []
    for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if f.endswith(".json") and _ID.fullmatch(f[:-5]):
            try:
                with open(os.path.join(d, f), encoding="utf-8") as fh:
                    o = json.load(fh)
                out.append({"ref": f[:-5], "descripcion": str(o["descripcion"]), "codigo": str(o["codigo"]), "huella": o.get("huella"), "de": o.get("de", "")})
            except (OSError, ValueError, KeyError):
                continue
    return out


def ruta_miniatura(ref: str) -> str | None:
    if not _ID.fullmatch(str(ref)):
        return None
    r = os.path.join(carpeta(), ref + ".jpg")
    return r if os.path.isfile(r) else None


def borrar(ref: str) -> bool:
    if not _ID.fullmatch(str(ref)):
        return False
    hecho = False
    for ext in (".json", ".jpg"):
        r = os.path.join(carpeta(), ref + ext)
        if os.path.isfile(r):
            os.remove(r)
            hecho = True
    return hecho


def buscar(texto: str, n: int = 3) -> list[dict]:
    from videostudio.movimiento.elementos import almacen
    c = [{**o, "parecido": round(almacen.parecido(texto, {"id": o["ref"].split("@")[0], "descripcion": o["descripcion"], "etiquetas": [], "estados": [], "params": {}}), 3)} for o in lista()]
    return sorted((x for x in c if x["parecido"] > 0.15), key=lambda x: -x["parecido"])[:n]


def referencia(guion: dict) -> str:
    """Los objetos ya hechos que le sirven a este guion, para que la IA los copie en vez de redibujarlos."""
    from videostudio.creador import guion as G
    from . import validar
    sel, total = {}, 0
    for e in G.elementos(guion):
        for o in buscar(e["que"], 1):
            if o["parecido"] >= PARECIDO and o["ref"] not in sel and total + len(o["codigo"]) <= MAX_REFERENCIA and not validar(o["codigo"] + "\nfunction cuadro(x,T,U){}"):
                sel[o["ref"]] = o
                total += len(o["codigo"])
    if not sel:
        return ""
    return ("\n\nOBJETOS QUE YA TIENES (cópialos tal cual y úsalos si le sirven al guion; cambia colores a U.pal):\n"
            + "\n".join(f"// objeto: {o['descripcion']}\n{o['codigo']}" for o in sel.values()))
