# -*- coding: utf-8 -*-
"""Fondos como IMAGEN con proveedores de pago (opcional). Primero OpenAI Images; adaptador listo para otros
(p. ej. Higgsfield). Clave cifrada con DPAPI (igual que el token de Claude), estimación de costo antes de generar y
tope configurable. Sin clave, la opción aparece desactivada ("Configura tu clave de OpenAI").

OpenAI (verificado el 30-sep-2026 en developers.openai.com/api/docs/guides/image-generation y
/api/docs/models/gpt-image-2.5-flare): POST https://api.openai.com/v1/images/generations con
{"model": "gpt-image-2.5-flare" | "gpt-image-2.5-sunburst", "prompt", "size": "1024x1024" | "1536x1024" |
"1024x1536" | múltiplos de 16, "quality": low|medium|high|xhigh|max|auto, "n", "output_format": png|jpeg|webp,
"background"}; responde data[].b64_json. Precio por tokens: salida de imagen 30 USD por millón (flare).
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import urllib.request

from . import biblioteca as B

URL_OPENAI = "https://api.openai.com/v1/images/generations"
# tokens de salida APROXIMADOS por imagen (referencia de la guía de gpt-image; el costo real sale de `usage`)
TOKENS_APROX = {"low": 400, "medium": 1600, "high": 6200, "xhigh": 9000, "max": 12000, "auto": 1600}
PRECIO_SALIDA_M = {"gpt-image-2.5-flare": 30.0, "gpt-image-2.5-sunburst": 40.0}   # USD por millón (sunburst: estimado)


def _ruta_conf() -> str:
    return os.path.join(B.raiz(), "_proveedores.json")


def _ruta_clave(prov: str) -> str:
    return os.path.join(B.raiz(), f"_{prov}_clave.dpapi")


def config() -> dict:
    d = {"proveedor": "openai", "modelo": "gpt-image-2.5-flare", "calidad": "medium", "tope_usd": 0.5,
         "gastado_usd": 0.0}
    try:
        with open(_ruta_conf(), encoding="utf-8") as fh:
            d.update(json.load(fh))
    except (OSError, ValueError):
        pass
    return d


def guardar_config(cambios: dict) -> dict:
    d = config()
    for k in ("proveedor", "modelo", "calidad", "tope_usd"):
        if k in cambios:
            d[k] = cambios[k]
    with open(_ruta_conf(), "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1)
    return d


def guardar_clave(clave: str, prov: str = "openai") -> None:
    from videostudio.ajustes.sistema import _dpapi
    clave = (clave or "").strip()
    if len(clave) < 20 or any(c.isspace() for c in clave):
        raise ValueError("La clave no parece válida")
    with open(_ruta_clave(prov), "wb") as fh:
        fh.write(base64.b64encode(_dpapi(clave.encode("utf-8"), True)))


def leer_clave(prov: str = "openai") -> str | None:
    env = os.environ.get("OPENAI_API_KEY") if prov == "openai" else None
    if env:
        return env
    try:
        from videostudio.ajustes.sistema import _dpapi
        with open(_ruta_clave(prov), "rb") as fh:
            return _dpapi(base64.b64decode(fh.read()), False).decode("utf-8")
    except (OSError, ValueError):
        return None


def estado() -> dict:
    """Para la interfaz: si está disponible y por qué no."""
    c = config()
    hay = bool(leer_clave(c["proveedor"]))
    return {"disponible": hay, "motivo": None if hay else "Configura tu clave de OpenAI", **c}


def tamano(ancho: int, alto: int) -> str:
    return "1024x1536" if alto > ancho else ("1536x1024" if ancho > alto else "1024x1024")


def estimar(ancho: int = 1920, alto: int = 1080, calidad: str | None = None, modelo: str | None = None) -> dict:
    c = config()
    cal, mod = calidad or c["calidad"], modelo or c["modelo"]
    tok = TOKENS_APROX.get(cal, 1600) * (1.5 if tamano(ancho, alto) != "1024x1024" else 1.0)
    usd = round(tok * PRECIO_SALIDA_M.get(mod, 30.0) / 1e6 + 0.002, 4)
    return {"modelo": mod, "calidad": cal, "size": tamano(ancho, alto), "usd_estimado": usd,
            "tope_usd": c["tope_usd"], "gastado_usd": c["gastado_usd"],
            "cabe": c["gastado_usd"] + usd <= c["tope_usd"] + 1e-9}


class ProveedorOpenAI:
    nombre = "openai"

    def generar(self, prompt: str, size: str, calidad: str, modelo: str, clave: str, _abrir=None) -> tuple[bytes, dict]:
        cuerpo = json.dumps({"model": modelo, "prompt": prompt, "size": size, "quality": calidad, "n": 1,
                             "output_format": "png"}).encode("utf-8")
        req = urllib.request.Request(URL_OPENAI, data=cuerpo, method="POST",
                                     headers={"Authorization": f"Bearer {clave}", "Content-Type": "application/json"})
        with (_abrir or urllib.request.urlopen)(req, timeout=180) as r:
            d = json.loads(r.read().decode("utf-8"))
        return base64.b64decode(d["data"][0]["b64_json"]), d.get("usage") or {}


class ProveedorHiggsfield:   # adaptador pendiente: misma interfaz generar(...) -> (bytes, uso)
    nombre = "higgsfield"

    def generar(self, *a, **k):
        raise NotImplementedError("Higgsfield: adaptador pendiente (falta verificar su API oficial)")


PROVEEDORES = {"openai": ProveedorOpenAI, "higgsfield": ProveedorHiggsfield}


def capa_generativa():
    """GANCHO a la capa de proveedores de imagen/video del agente de personajes generativos (docs/fondos-ia.md §5).
    Si existe `videostudio.generativo.proveedores` con `generar_imagen(prompt, ancho, alto, calidad=None,
    confirmar=False, etiqueta=None) -> {"ok", "png" (bytes) | "ruta", "usd", "estimacion", "motivo", "proveedor",
    "modelo"}`, los fondos-imagen la usan (clave, costo, tope y registro de gasto quedan de su lado). Si no, se usa el
    adaptador local de este archivo (solo OpenAI, mismo comportamiento: sin clave o sin confirmar no gasta)."""
    try:
        from videostudio.generativo import proveedores as P  # type: ignore
    except Exception:  # noqa: BLE001
        return None
    return P if callable(getattr(P, "generar_imagen", None)) else None


def _guardar_png(descripcion: str, png: bytes, extra: dict) -> dict:
    fid = f"{B.slug(descripcion)}-img-{hashlib.sha1(png).hexdigest()[:6]}"
    d = os.path.join(B.raiz(), fid)
    os.makedirs(d, exist_ok=True)
    ruta_png = os.path.join(d, "imagen.png")
    with open(ruta_png, "wb") as fh:
        fh.write(png)
    meta = {"formato": "deveyes/fondo@1", "id": fid, "tipo": "imagen", "descripcion": descripcion,
            "nombre": descripcion[:40], "imagen": ruta_png.replace("\\", "/"), "suelo": 0.82, **extra}
    with open(os.path.join(d, "fondo.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=1)
    return meta


def generar(descripcion: str, ancho: int = 1920, alto: int = 1080, calidad: str | None = None,
            confirmar: bool = False, proveedor=None, _abrir=None) -> dict:
    """Genera un fondo-imagen y lo guarda en la biblioteca (tipo "svg" de una capa que envuelve la imagen no; se
    guarda como PNG + fondo.json tipo "imagen"). Sin confirmar=True solo devuelve la estimación."""
    prompt = (f"Fondo para un video (sin personajes ni texto, zona central libre, suelo visible abajo): {descripcion}")
    capa = capa_generativa() if proveedor is None and _abrir is None else None
    if capa is not None:
        r = capa.generar_imagen(prompt, ancho, alto, calidad=calidad, confirmar=confirmar, etiqueta="fondo")
        if not r.get("ok"):
            return {"ok": False, "motivo": r.get("motivo") or "no se generó", "estimacion": r.get("estimacion")}
        png = r.get("png")
        if png is None and r.get("ruta"):
            with open(r["ruta"], "rb") as fh:
                png = fh.read()
        meta = _guardar_png(descripcion, png, {"proveedor": r.get("proveedor"), "modelo": r.get("modelo"), "usd": r.get("usd")})
        return {"ok": True, "id": meta["id"], "imagen": meta["imagen"], "usd": r.get("usd"), "estimacion": r.get("estimacion")}
    c = config()
    est = estimar(ancho, alto, calidad)
    clave = leer_clave(c["proveedor"])
    if not clave:
        return {"ok": False, "motivo": "Configura tu clave de OpenAI", "estimacion": est}
    if not confirmar:
        return {"ok": False, "motivo": "confirmar", "estimacion": est}
    if not est["cabe"]:
        return {"ok": False, "motivo": f"Supera el tope de {c['tope_usd']} USD", "estimacion": est}
    prov = proveedor or PROVEEDORES[c["proveedor"]]()
    png, uso = prov.generar(prompt, est["size"], est["calidad"], est["modelo"], clave, _abrir=_abrir)
    salida_tok = (uso.get("output_tokens") or 0)
    usd = round(salida_tok * PRECIO_SALIDA_M.get(est["modelo"], 30.0) / 1e6, 4) if salida_tok else est["usd_estimado"]
    c["gastado_usd"] = round(c["gastado_usd"] + usd, 4)
    guardar_config(c)
    meta = _guardar_png(descripcion, png, {"proveedor": prov.nombre, "modelo": est["modelo"], "usd": usd, "uso": uso})
    fid = meta["id"]
    return {"ok": True, "id": fid, "imagen": meta["imagen"], "usd": usd, "estimacion": est}
