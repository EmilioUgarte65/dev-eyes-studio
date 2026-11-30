# -*- coding: utf-8 -*-
"""Capturas fijas de un programa web: pantalla de celular (390x844 @3x = 1170x2532), escritorio (1440x900 @2x),
secciones al bajar, página completa (con tope de alto) y páginas internas del menú (mismo origen, sin ligas de
salir/borrar/pagar). Todas las imágenes quedan con medidas PARES (h264 y los reencuadres lo necesitan).

    from videostudio.programa import capturas
    capturas.recortar_par(img)                         # PIL.Image con ancho y alto pares
    capturas.filtrar_enlaces(ligas, "https://x.com/", maximo=6)
"""
from __future__ import annotations

import io
import os
import re
import urllib.parse

from .seguridad import mismo_origen

CALIDAD_JPG = 92
MAX_ALTO_CSS = {"movil": 4200, "escritorio": 5200}     # página completa: hasta aquí (archivos chicos)
# ligas que NUNCA se abren solas (salir, borrar, pagar, mandar…)
_RIESGO = re.compile(r"\b(log-?out|sign-?out|salir|cerrar-?sesi\w*|desconect\w*|delete\w*|borrar\w*|eliminar\w*|"
                     r"remove\w*|destroy\w*|unsubscribe\w*|dar(se)?-?de-?baja|pay\w*|pago\w*|pagar\w*|checkout\w*|"
                     r"cart|carrito\w*|cesta|buy\w*|comprar\w*|orders?|pedidos?|donat\w*|subscribe\w*|suscrib\w*|"
                     r"submit\w*|enviar\w*|confirm\w*|reset\w*|cancel\w*|admin\w*|wp-admin|log-?in|sign-?in|"
                     r"iniciar-?sesi\w*|registr\w*|sign-?up|account\w*|cuentas?|perfil\w*|profile\w*)\b", re.I)
_EXT_ARCHIVO = re.compile(r"\.(pdf|zip|rar|7z|exe|msi|dmg|apk|ipa|tar|gz|docx?|xlsx?|pptx?|csv|mp3|mp4|mov|"
                          r"avi|png|jpe?g|gif|webp|svg|ico)$", re.I)


# ====================================================================== imágenes
def recortar_par(img, modo: str = "recortar"):
    """Ancho y alto pares: «recortar» quita 1 px a la derecha/abajo; «rellenar» agrega 1 px con el color del
    borde."""
    w, h = img.size
    if w % 2 == 0 and h % 2 == 0:
        return img
    if modo == "rellenar":
        from PIL import Image
        nw, nh = w + (w % 2), h + (h % 2)
        lienzo = Image.new(img.mode, (nw, nh), img.getpixel((w - 1, h - 1)))
        lienzo.paste(img, (0, 0))
        return lienzo
    return img.crop((0, 0, w - (w % 2), h - (h % 2)))


def guardar_jpg(datos, ruta: str, calidad: int = CALIDAD_JPG, max_lado: int | None = None) -> tuple[int, int]:
    """Bytes (PNG/JPEG) o PIL.Image → JPEG 4:4:4 con medidas pares. Devuelve (ancho, alto)."""
    from PIL import Image
    img = datos if hasattr(datos, "size") else Image.open(io.BytesIO(datos))
    img = img.convert("RGB")
    if max_lado and max(img.size) > max_lado:
        f = max_lado / max(img.size)
        img = img.resize((max(2, round(img.size[0] * f)), max(2, round(img.size[1] * f))), Image.LANCZOS)
    img = recortar_par(img)
    os.makedirs(os.path.dirname(os.path.abspath(ruta)), exist_ok=True)
    tmp = ruta + ".tmp"
    img.save(tmp, "JPEG", quality=calidad, subsampling=0, optimize=True)
    os.replace(tmp, ruta)
    return img.size


# ====================================================================== página
_JS_LIMPIAR = r"""
() => {
  const re = /(cookie|consent|gdpr|onetrust|cookiebot|didomi|truste|osano|usercentrics|cmp-|cc-banner|cc-window|privacy-banner|aviso-?de-?privacidad)/i;
  let n = 0;
  for (const el of document.querySelectorAll('body *')) {
    const s = (el.id || '') + ' ' + (typeof el.className === 'string' ? el.className : '') + ' ' + (el.getAttribute('aria-label') || '');
    if (!re.test(s)) continue;
    const cs = getComputedStyle(el);
    if (cs.position === 'fixed' || cs.position === 'sticky' || el.getAttribute('role') === 'dialog' || el.getAttribute('aria-modal') === 'true') {
      el.style.setProperty('display', 'none', 'important'); n++;
    }
  }
  if (n) { for (const x of [document.documentElement, document.body]) { if (x && getComputedStyle(x).overflow === 'hidden') x.style.setProperty('overflow', 'auto', 'important'); } }
  return n;
}
"""

_JS_MEDIDAS = "() => ({alto: Math.max(document.documentElement.scrollHeight, document.body ? document.body.scrollHeight : 0), " \
              "vh: innerHeight, vw: innerWidth, y: scrollY, titulo: document.title})"


def esperar_carga(page, timeout_ms: int = 15000):
    """Espera `load`, un rato de red tranquila y las fuentes (lo que llegue primero; nunca falla)."""
    for estado, t in (("load", timeout_ms), ("networkidle", min(6000, timeout_ms))):
        try:
            page.wait_for_load_state(estado, timeout=t)
        except Exception:  # noqa: BLE001  (sitios con conexiones abiertas nunca quedan «idle»)
            pass
    try:
        page.evaluate("() => document.fonts ? document.fonts.ready.then(() => true) : true")
    except Exception:  # noqa: BLE001
        pass
    page.wait_for_timeout(350)


def limpiar(page) -> int:
    """Oculta avisos de cookies fijos (no da clic en nada). Devuelve cuántos ocultó."""
    try:
        return int(page.evaluate(_JS_LIMPIAR) or 0)
    except Exception:  # noqa: BLE001
        return 0


def medidas(page) -> dict:
    try:
        return page.evaluate(_JS_MEDIDAS)
    except Exception:  # noqa: BLE001
        return {"alto": 0, "vh": 0, "vw": 0, "y": 0, "titulo": ""}


def precalentar(page, max_css: int = 9000, cancelar=None):
    """Baja la página de pantalla en pantalla (tiempo real) para que carguen las imágenes «lazy» y vuelve arriba."""
    m = medidas(page)
    vh = max(300, int(m.get("vh") or 800))
    alto = min(int(m.get("alto") or 0), max_css)
    y = 0
    while y < alto - vh:
        if cancelar and cancelar():
            break
        y += int(vh * 0.85)
        try:
            page.evaluate(f"() => window.scrollTo({{top: {y}, behavior: 'instant'}})")
        except Exception:  # noqa: BLE001
            break
        page.wait_for_timeout(110)
    try:
        page.evaluate("() => window.scrollTo({top: 0, behavior: 'instant'})")
        page.wait_for_load_state("networkidle", timeout=3000)
    except Exception:  # noqa: BLE001
        pass
    page.wait_for_timeout(250)


def ir(page, url: str, timeout_ms: int):
    """Abre la liga; devuelve la respuesta (o None). Errores de red se propagan."""
    resp = page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
    esperar_carga(page, timeout_ms)
    return resp


def pantalla(page, ruta: str, y: int = 0) -> dict:
    """Captura lo que se ve con la página bajada a `y` (px CSS)."""
    try:
        page.evaluate(f"() => window.scrollTo({{top: {int(y)}, behavior: 'instant'}})")
        page.wait_for_timeout(180)
    except Exception:  # noqa: BLE001
        pass
    w, h = guardar_jpg(page.screenshot(type="png", animations="allow", caret="hide", timeout=20000), ruta)
    return {"ancho": w, "alto": h}


def pagina_completa(page, ruta: str, max_alto_css: int) -> dict:
    m = medidas(page)
    alto = max(1, min(int(m.get("alto") or 0), max_alto_css))
    vw = int(m.get("vw") or 0) or page.viewport_size["width"]
    datos = page.screenshot(type="png", full_page=True, clip={"x": 0, "y": 0, "width": vw, "height": alto},
                            caret="hide", timeout=30000)
    w, h = guardar_jpg(datos, ruta, calidad=88)
    return {"ancho": w, "alto": h, "recortada": int(m.get("alto") or 0) > max_alto_css}


# ====================================================================== páginas internas
def filtrar_enlaces(ligas: list[dict], url_base: str, maximo: int = 6) -> list[dict]:
    """Del menú y del contenido: mismo origen, sin ligas de riesgo, archivos ni repetidas; el menú primero."""
    if maximo <= 0:
        return []
    base = urllib.parse.urlsplit(url_base)
    vistos = {(base.path.rstrip("/") or "/") + ("?" + base.query if base.query else "")}
    out = []
    for l in ligas or []:
        href = (l.get("href") or "").strip()
        if not href or l.get("download") or href.lower().startswith(("javascript:", "mailto:", "tel:", "data:",
                                                                    "sms:", "file:", "blob:")):
            continue
        try:
            p = urllib.parse.urlsplit(href)
        except ValueError:
            continue
        if p.scheme not in ("http", "https") or not mismo_origen(href, url_base):
            continue
        ruta = p.path or "/"
        texto = (l.get("t") or "")
        if _RIESGO.search(ruta) or _RIESGO.search(p.query or "") or _RIESGO.search(texto.replace(" ", "-")):
            continue
        if _EXT_ARCHIVO.search(ruta):
            continue
        clave = (ruta.rstrip("/") or "/") + ("?" + p.query if p.query else "")
        if clave in vistos:
            continue
        vistos.add(clave)
        out.append({"url": urllib.parse.urlunsplit((p.scheme, p.netloc, ruta, p.query, "")), "texto": texto[:40]})
        if len(out) >= maximo:
            break
    return out
