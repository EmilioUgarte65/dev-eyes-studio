# -*- coding: utf-8 -*-
"""Pasos opcionales antes de capturar (entrar con una cuenta de DEMOSTRACIÓN, llegar a una pantalla):

    [{"clic": "Entrar"},                                  # selector CSS o texto visible del botón/liga
     {"escribir": {"en": "#usuario", "texto": "demo"}},   # selector, etiqueta o placeholder del campo
     {"tecla": "Enter"},
     {"esperar": 2},                                      # segundos (máx. 15)
     {"ir": "https://miapp.com/tablero"}]                 # misma validación que la liga principal

Lo escrito NUNCA se registra: en la ficha y en el log sale como «•••». Máximo 30 pasos. Si un paso falla, se
detiene ahí y se avisa (los siguientes casi siempre dependen de él).
"""
from __future__ import annotations

from .seguridad import texto_seguro, validar_url

MAX_PASOS = 30
TECLAS = {"Enter", "Tab", "Escape", "ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight", "PageDown", "PageUp", "Space"}


class AccionError(ValueError):
    pass


def normalizar(acciones) -> list[dict]:
    """Valida la forma de los pasos (lanza AccionError con un mensaje claro)."""
    if not acciones:
        return []
    if not isinstance(acciones, list):
        raise AccionError("«acciones» debe ser una lista de pasos.")
    out = []
    for i, p in enumerate(acciones[:MAX_PASOS], 1):
        if not isinstance(p, dict) or len(p) != 1:
            raise AccionError(f"El paso {i} debe tener una sola clave (clic, escribir, tecla, esperar o ir).")
        k, v = next(iter(p.items()))
        if k == "clic" and isinstance(v, str) and v.strip():
            out.append({"clic": v.strip()[:200]})
        elif k == "escribir" and isinstance(v, dict) and isinstance(v.get("en"), str) and isinstance(v.get("texto"), str):
            out.append({"escribir": {"en": v["en"].strip()[:200], "texto": v["texto"][:500]}})
        elif k == "tecla" and v in TECLAS:
            out.append({"tecla": "Space" if v == " " else v})
        elif k == "esperar" and isinstance(v, (int, float)) and not isinstance(v, bool):
            out.append({"esperar": max(0.0, min(15.0, float(v)))})
        elif k == "ir" and isinstance(v, str):
            out.append({"ir": v.strip()})
        else:
            raise AccionError(f"No entiendo el paso {i} ({texto_seguro(k, 20)}).")
    return out


def redactar(acciones: list[dict]) -> list[dict]:
    """Copia para guardar o mostrar: sin el texto escrito."""
    out = []
    for p in acciones or []:
        if "escribir" in p:
            out.append({"escribir": {"en": p["escribir"]["en"], "texto": "•••"}})
        else:
            out.append(dict(p))
    return out


def _visible(loc):
    try:
        n = loc.count()
    except Exception:  # noqa: BLE001  (selector CSS inválido: se intenta como texto)
        return None
    for i in range(min(n, 10)):
        try:
            if loc.nth(i).is_visible():
                return loc.nth(i)
        except Exception:  # noqa: BLE001
            continue
    return None


def localizar(page, sel: str, *, campo: bool = False):
    """Primero como selector CSS; si no, por rol y nombre, etiqueta, placeholder o texto visible."""
    pruebas = [lambda: page.locator(sel)]
    if campo:
        pruebas += [lambda: page.get_by_label(sel), lambda: page.get_by_placeholder(sel),
                    lambda: page.get_by_role("textbox", name=sel)]
    else:
        pruebas += [lambda: page.get_by_role("button", name=sel), lambda: page.get_by_role("link", name=sel),
                    lambda: page.get_by_text(sel, exact=True), lambda: page.get_by_text(sel)]
    for p in pruebas:
        try:
            loc = _visible(p())
        except Exception:  # noqa: BLE001
            loc = None
        if loc is not None:
            return loc
    return None


def ejecutar(page, acciones: list[dict], *, guardia, timeout_ms: int = 15000, log=None, cancelar=None) -> str | None:
    """Corre los pasos. Devuelve None si todo salió o el aviso del paso que falló."""
    from .capturas import esperar_carga
    log = log or (lambda m: None)
    for i, p in enumerate(acciones, 1):
        if cancelar and cancelar():
            from videostudio.engine import procesos
            raise procesos.Cancelado()
        k, v = next(iter(p.items()))
        try:
            if k == "clic":
                loc = localizar(page, v)
                if loc is None:
                    return f"Paso {i}: no encontré «{texto_seguro(v, 60)}» para darle clic."
                log(f"   paso {i}: clic en «{texto_seguro(v, 60)}»")
                loc.click(timeout=timeout_ms)
                esperar_carga(page, timeout_ms)
            elif k == "escribir":
                loc = localizar(page, v["en"], campo=True)
                if loc is None:
                    return f"Paso {i}: no encontré el campo «{texto_seguro(v['en'], 60)}»."
                log(f"   paso {i}: escribir en «{texto_seguro(v['en'], 60)}» (•••)")
                loc.fill(v["texto"], timeout=timeout_ms)
            elif k == "tecla":
                log(f"   paso {i}: tecla {v}")
                page.keyboard.press(v)
                esperar_carga(page, timeout_ms)
            elif k == "esperar":
                page.wait_for_timeout(int(v * 1000))
            elif k == "ir":
                url = validar_url(v, guardia=guardia)
                log(f"   paso {i}: ir a {texto_seguro(url, 120)}")
                page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                esperar_carga(page, timeout_ms)
        except Exception as e:  # noqa: BLE001  (se avisa sin el texto escrito)
            from videostudio.engine import procesos
            if isinstance(e, procesos.Cancelado):
                raise
            detalle = "" if k == "escribir" else ": " + ((str(e).splitlines() or [""])[0])
            return f"Paso {i} ({k}) no funcionó: {texto_seguro(type(e).__name__ + detalle, 140)}"
    return None
