# -*- coding: utf-8 -*-
"""Biblioteca de elementos: los de fábrica (`biblioteca/*.json`), los del usuario (versionados, inmutables) y los del proyecto."""
from __future__ import annotations

import base64
import difflib
import functools
import hashlib
import json
import os
import re
import unicodedata

from . import ElementoError, formato

FABRICA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "biblioteca")
_REF = re.compile(r"^(?:(usr|lib|proy)\.)?([a-z][a-z0-9_]{1,40})(?:@(\d+))?$")
_VACIAS = {"de", "la", "el", "los", "las", "un", "una", "con", "que", "para", "en", "y", "del", "al", "se", "su", "por", "a", "unos", "unas", "tipo", "estilo", "como"}


def carpeta_usuario() -> str:
    d = os.environ.get("DEVEYES_ELEMENTOS")
    if not d:
        d = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "DevEyesStudio", "elementos")
    os.makedirs(d, exist_ok=True)
    return d


def _dirs(carpeta_proyecto=None):
    out = []
    if carpeta_proyecto:
        out.append(("proy", os.path.join(carpeta_proyecto, "elementos")))
    out += [("usr", carpeta_usuario()), ("lib", FABRICA)]
    return out


def _versiones(d: str, id_: str) -> list[int]:
    if not os.path.isdir(d):
        return []
    return sorted(int(m.group(1)) for f in os.listdir(d) if (m := re.match(re.escape(id_) + r"@(\d+)\.json$", f)))


def guardar(dibujo, *, carpeta_proyecto: str | None = None, biblioteca: bool = True) -> str:
    """Guarda una versión nueva (o devuelve la que ya es idéntica). Nunca sobrescribe."""
    d = formato.normalizar(dibujo)
    d.pop("ref", None)
    huella = hashlib.sha1(json.dumps(d, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    donde = []
    if biblioteca or not carpeta_proyecto:
        donde.append(("usr", carpeta_usuario()))
    if carpeta_proyecto:
        donde.append(("proy", os.path.join(carpeta_proyecto, "elementos")))
    ref = None
    for pre, dr in donde:
        os.makedirs(dr, exist_ok=True)
        vs = _versiones(dr, d["id"])
        v = None
        for x in vs:
            with open(os.path.join(dr, f"{d['id']}@{x}.json"), encoding="utf-8") as fh:
                if json.load(fh).get("_huella") == huella:
                    v = x
        if v is None:
            v = (vs[-1] if vs else 0) + 1
            ruta = os.path.join(dr, f"{d['id']}@{v}.json")
            tmp = ruta + f".{os.getpid()}"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump({**d, "_huella": huella}, fh, ensure_ascii=False, indent=1)
            os.replace(tmp, ruta)
            try:
                from . import vista
                with open(ruta[:-5] + ".jpg", "wb") as fh:
                    fh.write(vista.imagen(d, n=6))
            except Exception:
                pass                                   # sin navegador: se guarda igual, sin miniatura
        ref = ref or f"{pre}.{d['id']}@{v}"
    return ref


def cargar(ref: str, *, carpeta_proyecto: str | None = None) -> dict:
    m = _REF.match(str(ref or "").strip())
    if not m:
        raise ElementoError(f"«{ref}» no es una referencia de elemento (son como «usr.pinata@1»).")
    pre, id_, v = m.group(1), m.group(2), m.group(3)
    for p, d in _dirs(carpeta_proyecto):
        if pre and p != pre:
            continue
        vs = _versiones(d, id_)
        if not vs:
            continue
        x = int(v) if v else vs[-1]
        if x in vs:
            with open(os.path.join(d, f"{id_}@{x}.json"), encoding="utf-8") as fh:
                o = json.load(fh)
            o.pop("_huella", None)
            return {**o, "ref": f"{p}.{id_}@{x}"}
    raise ElementoError(f"No encontré el elemento «{ref}».")


def _ficha(p, d, id_, v, o) -> dict:
    mini = os.path.join(d, f"{id_}@{v}.jpg")
    return {"ref": f"{p}.{id_}@{v}", "id": id_, "descripcion": o.get("descripcion", ""), "etiquetas": o.get("etiquetas") or [],
            "miniatura": mini if os.path.isfile(mini) else None, "params": formato.parametros(o), "estados": list((o.get("estados") or {}).keys()), "de": p}


def lista(*, carpeta_proyecto: str | None = None) -> list[dict]:
    out, vistos = [], set()
    for p, d in _dirs(carpeta_proyecto):
        if not os.path.isdir(d):
            continue
        for id_ in sorted({f.split("@")[0] for f in os.listdir(d) if re.match(r"[a-z]\w*@\d+\.json$", f)}):
            if id_ in vistos:
                continue
            vistos.add(id_)
            v = _versiones(d, id_)[-1]
            try:
                o = _leer(os.path.join(d, f"{id_}@{v}.json"), os.path.getmtime(os.path.join(d, f"{id_}@{v}.json")))
            except (OSError, ValueError):
                continue
            out.append(_ficha(p, d, id_, v, o))
    return out


@functools.lru_cache(maxsize=512)
def _leer(ruta, mt):
    with open(ruta, encoding="utf-8") as fh:
        return json.load(fh)


def palabras(s: str) -> list[str]:
    t = "".join(c for c in unicodedata.normalize("NFKD", str(s).lower().replace("ñ", "ñ")) if not unicodedata.combining(c))
    out = []
    for w in re.findall(r"[a-z0-9]+", t):
        if w in _VACIAS:
            continue
        for suf in ("citos", "citas", "cito", "cita", "es", "s"):
            if len(w) > 4 and w.endswith(suf) and not (suf == "es" and w[-3] not in "lrndszj"):
                w = w[:-len(suf)]
                break
        out.append(w)
    return out


def _igual(a: str, b: str) -> float:
    if a == b:
        return 1.0
    if len(a) > 3 and len(b) > 3:
        if a.startswith(b) or b.startswith(a):
            return 0.9
        r = difflib.SequenceMatcher(None, a, b).ratio()
        return r if r >= 0.86 else 0.0
    return 0.0


def parecido(pedido: str, ficha: dict) -> float:
    """0–1. Estricto: cada palabra del pedido que el elemento no cubre lo baja (material, acción y sujeto cuentan)."""
    q = palabras(pedido)
    if not q:
        return 0.0
    nom, des, eti = palabras(ficha["id"].replace("_", " ")), palabras(ficha["descripcion"]), [w for e in ficha["etiquetas"] for w in palabras(e)]
    acc = [w for s in ficha["estados"] if s.startswith("accion:") for w in palabras(s[7:])]
    todo = set(nom + des + eti + acc)
    cub = [max((_igual(w, x) for x in todo), default=0.0) for w in q]
    cab = max((_igual(q[0], x) for x in set(nom + eti) | ({des[0]} if des else set())), default=0.0)   # el sujeto manda
    c = sum(cub) / len(q)
    s = 0.55 * c + 0.45 * cab if cab else 0.45 * c
    if c < 0.999:                                       # algo del pedido no está: no es «lo mismo»
        s = min(s, 0.8)
    sobra = len([w for w in nom if max((_igual(w, x) for x in q), default=0) < 0.86])
    return round(max(0.0, min(1.0, s - 0.08 * sobra)), 3)


def buscar(texto: str, n: int = 6, *, carpeta_proyecto: str | None = None) -> list[dict]:
    fs = [{**f, "parecido": parecido(texto, f)} for f in lista(carpeta_proyecto=carpeta_proyecto)]
    fs = [f for f in fs if f["parecido"] > 0.12]
    return sorted(fs, key=lambda f: (-f["parecido"], f["id"]))[:n]


def miniatura_b64(ref: str) -> str | None:
    f = next((x for x in lista() if x["ref"] == ref), None)
    if f and f["miniatura"]:
        with open(f["miniatura"], "rb") as fh:
            return base64.b64encode(fh.read()).decode("ascii")
    return None
