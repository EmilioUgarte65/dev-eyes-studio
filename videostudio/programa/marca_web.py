# -*- coding: utf-8 -*-
"""Marca de un programa web: nombre, eslogan, colores, tipografías, logo, titulares, botones (CTA), menú, idioma,
si es PWA y si pide iniciar sesión.

Fuentes, de más a menos confiable:
- DOM vivo (`extraer_dom(page)`): estilos calculados de body/encabezado/h1/botón principal, `document.fonts`,
  `meta[name=theme-color]`, manifest, íconos, imágenes y SVG con «logo» en sus atributos, h1/h2, CTAs, menú,
  campo de contraseña visible;
- HTML sin navegador (`extraer_html(html, url)`, lxml): los mismos meta, íconos y títulos (respaldo y pruebas);
- k-means sobre las capturas (`colores_dominantes`).

Los logos se bajan (con la Guardia), se validan con PIL (SVG: se rasteriza en el navegador), se recortan, se
puntúan y se guardan como PNG en `<proyecto>\\programa\\logos\\`.

    from videostudio.programa import marca_web as M
    dom = M.extraer_dom(page)
    marca = M.armar(dom, manifest, dominantes)
"""
from __future__ import annotations

import base64
import colorsys
import io
import json
import os
import re
import urllib.parse

from .seguridad import texto_seguro

GENERICAS = {"serif", "sans-serif", "monospace", "cursive", "fantasy", "system-ui", "ui-sans-serif", "ui-serif",
             "ui-monospace", "ui-rounded", "-apple-system", "blinkmacsystemfont", "emoji", "math", "fangsong",
             "inherit", "initial", "apple color emoji", "segoe ui emoji", "segoe ui symbol", "noto color emoji"}
COLORES_CSS = {"white": (255, 255, 255), "black": (0, 0, 0), "red": (255, 0, 0), "blue": (0, 0, 255),
               "green": (0, 128, 0), "orange": (255, 165, 0), "purple": (128, 0, 128), "gray": (128, 128, 128),
               "grey": (128, 128, 128), "yellow": (255, 255, 0), "navy": (0, 0, 128), "teal": (0, 128, 128)}
MAX_LOGOS = 5
_SALTAR = re.compile(r"^\s*(skip|saltar|ir|pasar)\s+(to|al|a)\b", re.I)   # «Skip to content» no es menú
PAGINAS_GENERICAS = {"inicio", "home", "bienvenido", "bienvenida", "welcome", "página principal", "pagina principal",
                     "home page", "homepage", "principal", "index"}

# ====================================================================== DOM vivo
JS_DOM = r"""
() => {
  const txt = (s, n) => (s || '').replace(/\s+/g, ' ').trim().slice(0, n);
  const meta = (sel) => { const m = document.querySelector(sel); return m ? (m.getAttribute('content') || '').trim() : ''; };
  const abs = (u) => { try { return u ? new URL(u, document.baseURI).href : ''; } catch (e) { return ''; } };
  const visible = (el) => { if (!el || !el.getBoundingClientRect) return false; const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el); return r.width > 2 && r.height > 2 && cs.visibility !== 'hidden' && cs.display !== 'none' && parseFloat(cs.opacity || '1') > 0.05; };
  const estilo = (el) => { if (!el) return null; const cs = getComputedStyle(el);
    return {bg: cs.backgroundColor, color: cs.color, font: cs.fontFamily, peso: cs.fontWeight, tam: cs.fontSize, radio: cs.borderTopLeftRadius}; };
  const enHeader = (el) => !!el.closest('header, nav, [role=banner], [class*=header i], [id*=header i], [class*=navbar i], [class*=topbar i]');
  const clase = (el) => ((typeof el.className === 'string' ? el.className : (el.className && el.className.baseVal) || '') + ' ' + (el.id || '')).toLowerCase();
  const h1 = [...document.querySelectorAll('h1')].filter(visible).map(e => txt(e.innerText, 160)).filter(Boolean).slice(0, 6);
  const h2 = [...document.querySelectorAll('h2')].filter(visible).map(e => txt(e.innerText, 160)).filter(Boolean).slice(0, 10);
  const cands = [];
  for (const el of document.querySelectorAll('a, button, [role=button], input[type=submit], input[type=button]')) {
    if (cands.length > 400) break;
    if (!visible(el)) continue;
    const cs = getComputedStyle(el); const r = el.getBoundingClientRect();
    const t = txt(el.innerText || el.value || el.getAttribute('aria-label') || '', 60);
    if (!t || t.length < 2 || r.width > innerWidth * 0.9 || r.height > 140) continue;
    const bg = cs.backgroundColor; const conFondo = !/rgba\(0, 0, 0, 0\)|transparent/.test(bg);
    const borde = parseFloat(cs.borderTopWidth) >= 1 && !/rgba\(0, 0, 0, 0\)/.test(cs.borderTopColor);
    const c = clase(el);
    const parece = el.tagName === 'BUTTON' || el.tagName === 'INPUT' || el.getAttribute('role') === 'button' || /btn|button|cta|boton/.test(c) || ((conFondo || borde) && parseFloat(cs.paddingLeft) >= 8);
    if (!parece) continue;
    const y = r.top + scrollY;
    const p = (conFondo ? 3 : borde ? 1 : 0) + (y < innerHeight ? 2 : 0) + (enHeader(el) ? -0.5 : 0) + Math.min(r.width * r.height / 8000, 2) + (/cta|primary|principal/.test(c) ? 1.5 : 0);
    cands.push({el, t, bg, color: cs.color, conFondo, y, x: r.left + scrollX, w: r.width, h: r.height, p});
  }
  cands.sort((a, b) => b.p - a.p);
  const ctas = [];
  for (const c of cands) { if (!ctas.some(x => x.t.toLowerCase() === c.t.toLowerCase())) ctas.push(c); if (ctas.length >= 8) break; }
  ctas.forEach((c, i) => c.el.setAttribute('data-deveyes-cta', String(i)));
  const nav = [];
  for (const a of document.querySelectorAll('nav a, header a, [role=navigation] a')) {
    if (!visible(a)) continue; const t = txt(a.innerText || a.getAttribute('aria-label'), 40);
    if (t && !nav.some(n => n.t === t)) nav.push({t, href: abs(a.getAttribute('href'))}); if (nav.length >= 16) break; }
  const ligas = [];
  for (const a of document.querySelectorAll('nav a[href], header a[href], [role=navigation] a[href], main a[href], footer a[href], a[href]')) {
    if (ligas.length >= 120) break;
    ligas.push({href: abs(a.getAttribute('href')), t: txt(a.innerText || a.getAttribute('aria-label'), 40), download: a.hasAttribute('download')}); }
  const mejorSrcset = (img) => {   // el archivo más grande que ofrece la página (srcset del <img> y de su <picture>)
    const fuentes = [img.getAttribute('srcset') || ''];
    const pic = img.closest('picture'); if (pic) for (const s of pic.querySelectorAll('source[srcset]')) fuentes.push(s.getAttribute('srcset'));
    let mejor = null;
    for (const f of fuentes) for (const parte of f.split(/,\s+/)) {
      const [u, d] = parte.trim().split(/\s+/); if (!u) continue;
      const v = d ? parseFloat(d) * (/w$/i.test(d) ? 1 : 1000) : 1000;
      if (!mejor || v > mejor.v) mejor = {u: abs(u), v}; }
    return mejor ? mejor.u : ''; };
  const logos = []; let n = 0;
  for (const el of document.querySelectorAll('img, svg, [role=img]')) {
    if (n >= 6) break;
    if (el.tagName.toLowerCase() === 'svg' && el.parentElement && el.parentElement.closest('svg')) continue;
    const attrs = (clase(el) + ' ' + (el.getAttribute('alt') || '') + ' ' + (el.getAttribute('src') || '') + ' ' + (el.getAttribute('aria-label') || '') + ' ' + (el.getAttribute('title') || '') + ' ' + ((el.closest('a') && clase(el.closest('a'))) || '')).toLowerCase();
    const conLogo = /logo|brand|marca|isotipo|logotipo/.test(attrs);
    const r = el.getBoundingClientRect(); const arriba = r.top + scrollY < 260;
    const link = el.closest('a'); let inicio = false;
    if (link) { try { const u = new URL(link.getAttribute('href') || '', document.baseURI); inicio = u.origin === location.origin && (u.pathname === '/' || u.pathname === '') ; } catch (e) {} }
    if (!(conLogo || (enHeader(el) && arriba && inicio))) continue;
    if (!visible(el) || r.width < 16 || r.height < 12 || r.width > 720 || r.height > 400) continue;
    el.setAttribute('data-deveyes-logo', String(n));
    const tag = el.tagName.toLowerCase(); const src = tag === 'img' ? abs(el.currentSrc || el.getAttribute('src')) : '';
    logos.push({i: n++, tag, src, alt: txt(el.getAttribute('alt') || el.getAttribute('aria-label') || '', 80), w: r.width, h: r.height,
                con_logo: conLogo, header: enHeader(el), inicio, arriba,
                vector: tag === 'svg' || /\.svg(\?|#|$)/i.test(src) || /^data:image\/svg/i.test(src),
                svg_texto: tag === 'svg' ? el.querySelectorAll('text, foreignObject, image').length > 0 : false,
                srcset: tag === 'img' ? mejorSrcset(el) : '', natural: tag === 'img' ? [el.naturalWidth, el.naturalHeight] : null});
  }
  const iconos = [...document.querySelectorAll('link[rel]')].filter(l => /icon/i.test(l.getAttribute('rel') || ''))
    .map(l => ({rel: (l.getAttribute('rel') || '').toLowerCase(), href: abs(l.getAttribute('href')), sizes: l.getAttribute('sizes') || '', type: l.getAttribute('type') || ''})).slice(0, 16);
  const man = document.querySelector('link[rel=manifest]');
  const familias = []; try { for (const f of document.fonts) { const fam = (f.family || '').replace(/["']/g, '').trim(); if (f.status === 'loaded' && fam && !familias.includes(fam)) familias.push(fam); } } catch (e) {}
  const header = document.querySelector('header, [role=banner], nav');
  const pass = [...document.querySelectorAll('input[type=password]')].some(visible);
  const forms = document.querySelectorAll('form').length;
  return {
    url: location.href, titulo: txt(document.title, 160), idioma: (document.documentElement.getAttribute('lang') || '').trim(),
    descripcion: meta('meta[name=description]'),
    og: {site_name: meta('meta[property="og:site_name"]'), title: meta('meta[property="og:title"]'), description: meta('meta[property="og:description"]'),
         image: abs(meta('meta[property="og:image"]') || meta('meta[name="twitter:image"]') || meta('meta[property="og:image:url"]'))},
    app_name: meta('meta[name=application-name]') || meta('meta[name=apple-mobile-web-app-title]'),
    theme_color: [...document.querySelectorAll('meta[name=theme-color]')].map(m => ({c: (m.getAttribute('content') || '').trim(), media: m.getAttribute('media') || ''})),
    manifest: man ? abs(man.getAttribute('href')) : '', iconos, h1, h2,
    ctas: ctas.map((c, i) => ({i, t: c.t, bg: c.bg, color: c.color, y: c.y, x: c.x, w: c.w, h: c.h, con_fondo: c.conFondo})),
    nav, ligas,
    estilos: {body: estilo(document.body), html: estilo(document.documentElement), header: estilo(header),
              h1: estilo(document.querySelector('h1')), cta: ctas.length ? estilo(ctas[0].el) : null,
              a: estilo([...document.querySelectorAll('main a, article a, p a')].find(visible) || null)},
    fuentes_cargadas: familias.slice(0, 12), password: pass, formularios: forms, logos,
    alto: Math.max(document.documentElement.scrollHeight, document.body ? document.body.scrollHeight : 0),
    muestra: txt(document.body ? document.body.innerText : '', 1200),
  };
}
"""


def extraer_dom(page) -> dict:
    try:
        return page.evaluate(JS_DOM) or {}
    except Exception:  # noqa: BLE001  (página rara o cerrada: se sigue con lo que haya)
        return {}


# ====================================================================== HTML sin navegador (respaldo y pruebas)
def extraer_html(html: str, url: str) -> dict:
    """Lo mismo que el DOM pero solo de las etiquetas (sin estilos calculados ni JS)."""
    from lxml import html as LH
    try:
        doc = LH.fromstring(html or "<html></html>")
    except Exception:  # noqa: BLE001  (HTML vacío o roto)
        return {}

    def meta(**kv):
        for k, v in kv.items():
            for m in doc.xpath(f"//meta[@{k}]"):
                if (m.get(k) or "").lower() == v:
                    return (m.get("content") or "").strip()
        return ""

    def absu(u):
        try:
            return urllib.parse.urljoin(url, u) if u else ""
        except ValueError:
            return ""

    def textos(tag, n):
        out = []
        for e in doc.iter(tag):
            t = re.sub(r"\s+", " ", e.text_content() or "").strip()
            if t:
                out.append(t[:160])
            if len(out) >= n:
                break
        return out
    iconos = [{"rel": (l.get("rel") or "").lower(), "href": absu(l.get("href")), "sizes": l.get("sizes") or "",
               "type": l.get("type") or ""} for l in doc.xpath("//link[@rel]") if "icon" in (l.get("rel") or "").lower()]
    man = doc.xpath("//link[@rel='manifest']/@href")
    tit = doc.xpath("//title")
    ligas = [{"href": absu(a.get("href")), "t": re.sub(r"\s+", " ", a.text_content() or "").strip()[:40],
              "download": a.get("download") is not None} for a in doc.xpath("//a[@href]")[:120]]
    nav = [{"t": l["t"], "href": l["href"]} for l in
           [{"href": absu(a.get("href")), "t": re.sub(r"\s+", " ", a.text_content() or "").strip()[:40]}
            for a in doc.xpath("//nav//a | //header//a")] if l["t"]][:16]
    return {
        "url": url, "titulo": re.sub(r"\s+", " ", tit[0].text_content()).strip()[:160] if tit else "",
        "idioma": (doc.get("lang") or "").strip(), "descripcion": meta(name="description"),
        "og": {"site_name": meta(property="og:site_name"), "title": meta(property="og:title"),
               "description": meta(property="og:description"),
               "image": absu(meta(property="og:image") or meta(name="twitter:image"))},
        "app_name": meta(name="application-name") or meta(name="apple-mobile-web-app-title"),
        "theme_color": [{"c": (m.get("content") or "").strip(), "media": m.get("media") or ""}
                        for m in doc.xpath("//meta[@name='theme-color']")],
        "manifest": absu(man[0]) if man else "", "iconos": iconos[:16], "h1": textos("h1", 6), "h2": textos("h2", 10),
        "ctas": [{"t": re.sub(r"\s+", " ", b.text_content() or "").strip()[:60]} for b in doc.xpath("//button")
                 if (b.text_content() or "").strip()][:8],
        "nav": nav, "ligas": ligas, "estilos": {}, "fuentes_cargadas": [],
        "password": bool(doc.xpath("//input[@type='password']")), "formularios": len(doc.xpath("//form")),
        "logos": [], "muestra": re.sub(r"\s+", " ", doc.text_content() or "")[:1200],
    }


# ====================================================================== colores
def parse_color(css) -> tuple[int, int, int] | None:
    """'rgb(1, 2, 3)', 'rgba(…, a)', '#abc', '#aabbcc', 'color(srgb r g b)' o un nombre básico → (r, g, b); None si
    es transparente (alfa < 0.5) o no se entiende."""
    if not css:
        return None
    s = str(css).strip().lower()
    m = re.match(r"rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)(?:\s*[,/]\s*([\d.]+%?))?\s*\)", s)
    if m:
        a = m.group(4)
        if a is not None:
            av = float(a[:-1]) / 100 if a.endswith("%") else float(a)
            if av < 0.5:
                return None
        return tuple(max(0, min(255, round(float(m.group(i))))) for i in (1, 2, 3))
    m = re.match(r"color\(srgb\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)(?:\s*/\s*([\d.]+))?\)", s)
    if m:
        if m.group(4) is not None and float(m.group(4)) < 0.5:
            return None
        return tuple(max(0, min(255, round(float(m.group(i)) * 255))) for i in (1, 2, 3))
    m = re.match(r"#([0-9a-f]{3,8})$", s)
    if m:
        h = m.group(1)
        if len(h) in (3, 4):
            if len(h) == 4 and int(h[3], 16) < 8:
                return None
            return tuple(int(c * 2, 16) for c in h[:3])
        if len(h) in (6, 8):
            if len(h) == 8 and int(h[6:8], 16) < 128:
                return None
            return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
        return None
    return COLORES_CSS.get(s)


def a_hex(rgb) -> str:
    return "#{:02X}{:02X}{:02X}".format(*[int(round(v)) for v in rgb[:3]])


def _hsv(rgb):
    return colorsys.rgb_to_hsv(*[v / 255 for v in rgb[:3]])


def es_de_marca(rgb) -> bool:
    """Color con personalidad (ni blanco, ni negro, ni gris)."""
    if rgb is None:
        return False
    _, s, v = _hsv(rgb)
    return s >= 0.28 and v >= 0.18


def distancia(a, b) -> float:
    return sum((x - y) ** 2 for x, y in zip(a[:3], b[:3])) ** 0.5


def colores_dominantes(fuente, k: int = 6, semilla: int = 7, lado: int = 96) -> list[dict]:
    """k-means (numpy, determinista) sobre una imagen: [{"hex", "frac"}] de mayor a menor presencia, juntando los
    colores casi iguales. `fuente`: ruta, bytes o PIL.Image."""
    import numpy as np
    from PIL import Image
    if isinstance(fuente, (bytes, bytearray)):
        img = Image.open(io.BytesIO(fuente))
    elif isinstance(fuente, str):
        img = Image.open(fuente)
    else:
        img = fuente
    img = img.convert("RGB")
    img.thumbnail((lado, lado * 3))
    x = np.asarray(img, dtype=np.float32).reshape(-1, 3)
    if len(x) == 0:
        return []
    rng = np.random.default_rng(semilla)
    k = max(1, min(k, len(x)))
    centros = [x[rng.integers(len(x))]]
    for _ in range(1, k):                     # k-means++
        d = np.min(((x[:, None, :] - np.array(centros)[None]) ** 2).sum(-1), axis=1)
        if d.sum() <= 0:
            break
        centros.append(x[rng.choice(len(x), p=d / d.sum())])
    c = np.array(centros)
    for _ in range(14):
        et = np.argmin(((x[:, None, :] - c[None]) ** 2).sum(-1), axis=1)
        nuevo = np.array([x[et == i].mean(0) if np.any(et == i) else c[i] for i in range(len(c))])
        if np.allclose(nuevo, c, atol=0.5):
            break
        c = nuevo
    et = np.argmin(((x[:, None, :] - c[None]) ** 2).sum(-1), axis=1)
    fr = np.bincount(et, minlength=len(c)) / len(x)
    grupos: list[list] = []
    for i in np.argsort(-fr):
        rgb = tuple(float(v) for v in c[i])
        for g in grupos:
            if distancia(g[0], rgb) < 22:
                g[1] += float(fr[i])
                break
        else:
            grupos.append([rgb, float(fr[i])])
    grupos.sort(key=lambda g: -g[1])
    return [{"hex": a_hex(g[0]), "frac": round(g[1], 3)} for g in grupos if g[1] >= 0.01]


def _theme_color(dom: dict) -> tuple | None:
    tcs = dom.get("theme_color") or []
    for t in sorted(tcs, key=lambda t: ("dark" in (t.get("media") or ""), bool(t.get("media")))):
        rgb = parse_color(t.get("c"))
        if rgb:
            return rgb
    return None


def elegir_colores(dom: dict, manifest: dict | None, dominantes: list[dict]) -> dict:
    """Colores en formato kit {primario, secundario, acento, fondo, texto} + paleta y de dónde salió cada uno."""
    est = dom.get("estilos") or {}
    man = manifest or {}

    def col(e, k):
        return parse_color(((est.get(e) or {}).get(k)))
    theme = _theme_color(dom)
    candidatos = [("theme-color", theme), ("manifest theme_color", parse_color(man.get("theme_color"))),
                  ("encabezado", col("header", "bg")), ("botón principal", col("cta", "bg")),
                  ("ligas", col("a", "color")), ("título", col("h1", "color")),
                  ("manifest background_color", parse_color(man.get("background_color")))]
    candidatos += [("captura", parse_color(d["hex"])) for d in dominantes or []]
    de_marca = [(o, c) for o, c in candidatos if es_de_marca(c)]
    elegidos: list[tuple] = []
    for o, c in de_marca:
        if all(distancia(c, e[1]) > 48 for e in elegidos):
            elegidos.append((o, c))
    cta = col("cta", "bg")
    primario = elegidos[0] if elegidos else None
    if primario is None:
        for o, c in (("encabezado", col("header", "bg")), ("theme-color", theme)):
            if c and 0.08 < _hsv(c)[2] < 0.95:
                primario = (o, c)
                break
    acento = None
    if cta and es_de_marca(cta) and (primario is None or distancia(cta, primario[1]) > 48):
        acento = ("botón principal", cta)
    resto = [e for e in elegidos if e is not primario and (acento is None or distancia(e[1], acento[1]) > 48)]
    if acento is None and resto:
        acento = resto.pop(0)
    secundario = resto[0] if resto else None
    fondo = col("body", "bg") or col("html", "bg")
    if fondo is None:
        claros = [parse_color(d["hex"]) for d in dominantes or [] if not es_de_marca(parse_color(d["hex"]))]
        fondo = claros[0] if claros else (255, 255, 255)
    texto = col("body", "color") or ((20, 20, 20) if _hsv(fondo)[2] > 0.5 else (245, 245, 245))
    origen = {}
    out = {"primario": "", "secundario": "", "acento": "", "fondo": a_hex(fondo), "texto": a_hex(texto)}
    for nombre, par in (("primario", primario), ("secundario", secundario), ("acento", acento)):
        if par:
            out[nombre] = a_hex(par[1])
            origen[nombre] = par[0]
    if not out["acento"] and out["primario"]:
        out["acento"] = out["primario"]
        origen["acento"] = origen.get("primario", "")
    out["theme_color"] = a_hex(theme) if theme else ""
    out["paleta"] = (dominantes or [])[:6]
    out["origen"] = origen
    return out


# ====================================================================== tipografías
def familia(stack: str) -> str:
    """Primera familia real de un font-family («"Nunito", system-ui, sans-serif» → «Nunito»)."""
    for f in (stack or "").split(","):
        f = f.strip().strip("\"'").strip()
        if f and f.lower() not in GENERICAS and not f.lower().startswith(("var(", "__")):
            return f
    return ""


def elegir_fuentes(dom: dict) -> dict:
    est = dom.get("estilos") or {}
    out = {"titulos": familia((est.get("h1") or {}).get("font")), "texto": familia((est.get("body") or {}).get("font")),
           "cta": familia((est.get("cta") or {}).get("font"))}
    out["cargadas"] = [texto_seguro(f, 60) for f in (dom.get("fuentes_cargadas") or [])][:10]
    if not out["titulos"]:
        out["titulos"] = out["texto"]
    return out


# ====================================================================== manifest, nombre, idioma
def leer_manifest(url: str, guardia, cancelar=None) -> dict | None:
    if not url:
        return None
    from . import red
    try:
        r = red.obtener(url, guardia=guardia, max_bytes=512 * 1024, timeout=15, cancelar=cancelar)
        d = json.loads(r.contenido.decode("utf-8-sig", "replace"))
    except Exception:  # noqa: BLE001  (manifest roto o inaccesible: no es grave)
        return None
    if not isinstance(d, dict):
        return None
    d["_url"] = r.url
    return d


def nombre_de(dom: dict, manifest: dict | None) -> str:
    man = manifest or {}
    for v in (man.get("name"), man.get("short_name"), (dom.get("og") or {}).get("site_name"), dom.get("app_name")):
        if v and str(v).strip():
            return texto_seguro(v, 80)
    t = dom.get("titulo") or (dom.get("og") or {}).get("title") or ""
    partes = [p.strip() for p in re.split(r"\s+[|·•\-–—:]\s+", t) if p.strip()]
    utiles = [p for p in partes if p.lower() not in PAGINAS_GENERICAS] or partes
    if len(utiles) > 1:           # «Inicio | Mi App» → la marca suele ser la parte más corta (o la última)
        return texto_seguro(min(reversed(utiles), key=len), 80)
    return texto_seguro(utiles[0] if utiles else t, 80)


def idioma_de(dom: dict) -> str:
    lang = (dom.get("idioma") or "").lower()
    if lang:
        return lang.split("-")[0][:5]
    m = " " + (dom.get("muestra") or "").lower() + " "
    es = sum(m.count(f" {w} ") for w in ("de", "la", "que", "el", "en", "los", "para", "con", "tu", "una"))
    en = sum(m.count(f" {w} ") for w in ("the", "and", "of", "to", "your", "with", "for", "you", "is", "a"))
    return "es" if es > en else "en" if en > es else ""


def es_pwa(manifest: dict | None) -> bool:
    return bool(manifest) and str(manifest.get("display", "")).lower() in ("standalone", "fullscreen", "minimal-ui") \
        and bool(manifest.get("icons"))


# ====================================================================== logos
def _tam_icono(sizes: str) -> int:
    nums = [int(a) for a, _ in re.findall(r"(\d+)x(\d+)", sizes or "")]
    return max(nums) if nums else (512 if "any" in (sizes or "") else 0)


def candidatos_logo(dom: dict, manifest: dict | None, extra: list[dict] | None = None) -> list[dict]:
    """Lista ordenada de candidatos {origen, url | elemento, base} (los puntos finales se calculan con la imagen)."""
    out = []
    for l in dom.get("logos") or []:
        base = 100 + (30 if l.get("con_logo") else 0) + (10 if l.get("header") else 0) + (10 if l.get("inicio") else 0)
        origen = "encabezado" if l.get("header") else "página"
        out.append({"origen": origen, "elemento": l.get("i"), "base": base, "alt": l.get("alt", ""),
                    "w": l.get("w"), "h": l.get("h"), "vector": bool(l.get("vector")),
                    "svg_inline": l.get("tag") == "svg" and not l.get("svg_texto")})
        if l.get("src") and not l["src"].startswith("data:"):
            out.append({"origen": origen + " (archivo original)", "url": l["src"], "base": base - 4})
        if l.get("srcset") and l["srcset"] != l.get("src") and not l["srcset"].startswith("data:"):
            out.append({"origen": origen + " (archivo grande)", "url": l["srcset"], "base": base - 3})
    man = manifest or {}
    iconos = []
    for ic in man.get("icons") or []:
        if not isinstance(ic, dict) or not ic.get("src"):
            continue
        try:
            u = urllib.parse.urljoin(man.get("_url") or dom.get("url") or "", ic["src"])
        except ValueError:
            continue
        iconos.append((_tam_icono(ic.get("sizes", "")), u, "maskable" in str(ic.get("purpose", ""))))
    for tam, u, mask in sorted(iconos, key=lambda x: (x[2], -x[0]))[:2]:
        out.append({"origen": "ícono de la app (manifest)", "url": u, "base": 80 + (15 if tam >= 384 else 8 if tam >= 192 else 0)
                    - (10 if mask else 0)})
    links = dom.get("iconos") or []
    apple = [l for l in links if "apple-touch-icon" in l.get("rel", "")]
    if apple:
        out.append({"origen": "apple-touch-icon", "url": max(apple, key=lambda l: _tam_icono(l.get("sizes")))["href"],
                    "base": 70})
    mask = [l for l in links if "mask-icon" in l.get("rel", "")]
    if mask:
        out.append({"origen": "mask-icon", "url": mask[0]["href"], "base": 45})
    fav = [l for l in links if l.get("rel", "") in ("icon", "shortcut icon") or l.get("rel", "").endswith(" icon")]
    fav.sort(key=lambda l: (("svg" in (l.get("type") or "") or l.get("href", "").lower().endswith(".svg")),
                            _tam_icono(l.get("sizes"))), reverse=True)
    for l in fav[:2]:
        out.append({"origen": "favicon", "url": l["href"], "base": 35})
    if not fav and dom.get("url"):
        out.append({"origen": "favicon", "url": urllib.parse.urljoin(dom["url"], "/favicon.ico"), "base": 25})
    og = (dom.get("og") or {}).get("image")
    if og:
        out.append({"origen": "imagen para redes (og:image)", "url": og, "base": 18, "og": True})
    for e in extra or []:
        out.append(dict(e))
    vistos, unicos = set(), []
    for c in out:
        clave = c.get("url") or f"el{c.get('elemento')}"
        if clave and clave not in vistos:
            vistos.add(clave)
            unicos.append(c)
    return unicos


def _es_svg(datos: bytes, tipo: str, url: str) -> bool:
    cab = datos[:300].lstrip().lower()
    return "svg" in (tipo or "") or url.lower().split("?")[0].endswith(".svg") or cab.startswith(b"<svg") or \
        (cab.startswith(b"<?xml") and b"<svg" in datos[:2000].lower())


MAX_LADO_LOGO = 2048           # el logo se guarda hasta aquí: el cierre del video lo puede poner grande sin agrandarlo
LADO_ANCHO, LADO_CUADRADO = 2048, 1024     # tamaño al que se dibujan los vectores (logotipo ancho / ícono)


def lado_objetivo(w, h) -> int:
    """A qué lado largo (px) se dibuja un logo vectorial: 2048 si es un logotipo ancho, 1024 si es un ícono."""
    try:
        w, h = float(w or 0), float(h or 0)
    except (TypeError, ValueError):
        return LADO_CUADRADO
    if w <= 0 or h <= 0:
        return LADO_CUADRADO
    return LADO_ANCHO if max(w, h) / min(w, h) >= 2.5 else LADO_CUADRADO


def _aspecto_svg(datos: bytes) -> float | None:
    """Ancho/alto del SVG según su viewBox (o width/height); None si no lo dice."""
    cab = datos[:4000].decode("utf-8", "replace")
    m = re.search(r"<svg\b[^>]*?\bviewBox\s*=\s*[\"']\s*[-\d.e]+[\s,]+[-\d.e]+[\s,]+([\d.e]+)[\s,]+([\d.e]+)", cab, re.I)
    if not m:
        m = re.search(r"<svg\b(?=[^>]*\bwidth\s*=\s*[\"']([\d.]+))(?=[^>]*\bheight\s*=\s*[\"']([\d.]+))", cab, re.I)
    try:
        w, h = float(m.group(1)), float(m.group(2))
        return w / h if w > 0 and h > 0 else None
    except (AttributeError, ValueError):
        return None


def rasterizar_svg(ctx, datos: bytes, lado: int = LADO_CUADRADO) -> bytes | None:
    """SVG → PNG con fondo transparente cuyo lado largo mide `lado` px, dibujado por el navegador como <img> (sin
    scripts): un vector sale nítido a cualquier tamaño."""
    if ctx is None or not datos:
        return None
    pg = None
    try:
        pg = ctx.new_page()
        dsf = float(pg.evaluate("() => devicePixelRatio") or 1)
        b64 = base64.b64encode(datos).decode("ascii")
        pg.set_content("<html><body style='margin:0;background:transparent'><img id=l style='display:block' "
                       f"src='data:image/svg+xml;base64,{b64}'></body></html>")
        pg.wait_for_function("() => { const i = document.getElementById('l'); return i.complete; }", timeout=5000)
        nw, nh = pg.evaluate("() => { const i = document.getElementById('l'); return [i.naturalWidth, i.naturalHeight]; }")
        asp = _aspecto_svg(datos) or ((nw / nh) if nw and nh else 1.0)
        largo = lado / dsf
        w, h = (largo, largo / asp) if asp >= 1 else (largo * asp, largo)
        pg.set_viewport_size({"width": int(w) + 8, "height": int(h) + 8})
        pg.evaluate("([w, h]) => { const i = document.getElementById('l'); i.style.width = w + 'px'; "
                    "i.style.height = h + 'px'; }", [round(w, 3), round(h, 3)])
        return pg.locator("#l").screenshot(omit_background=True, timeout=8000)
    except Exception:  # noqa: BLE001  (SVG inválido)
        return None
    finally:
        if pg is not None:
            try:
                pg.close()
            except Exception:  # noqa: BLE001
                pass


# un <svg> de la página → archivo SVG independiente: estilos calculados en línea (fill, stroke… ya resueltos, también
# currentColor), sin clases, scripts ni eventos, y los <use> que apuntan fuera del svg copiados a <defs>
JS_SVG = r"""
(sel) => {
  const svg = document.querySelector(sel); if (!svg || svg.tagName.toLowerCase() !== 'svg') return null;
  if (svg.querySelector('text, foreignObject, image')) return null;
  const PROPS = ['fill', 'fill-opacity', 'fill-rule', 'stroke', 'stroke-width', 'stroke-opacity', 'stroke-linecap',
    'stroke-linejoin', 'stroke-miterlimit', 'stroke-dasharray', 'stroke-dashoffset', 'opacity', 'display', 'visibility',
    'stop-color', 'stop-opacity', 'clip-rule', 'paint-order', 'mix-blend-mode'];
  const clon = svg.cloneNode(true);
  const orig = [svg, ...svg.querySelectorAll('*')], copia = [clon, ...clon.querySelectorAll('*')];
  orig.forEach((o, i) => { const c = copia[i]; if (!c) return; const cs = getComputedStyle(o); let st = '';
    for (const p of PROPS) { const v = cs.getPropertyValue(p); if (v) st += p + ':' + v + ';'; }
    c.setAttribute('style', st); c.removeAttribute('class');
    for (const a of [...c.attributes]) if (/^on/i.test(a.name)) c.removeAttribute(a.name); });
  for (const s of clon.querySelectorAll('script, style')) s.remove();
  const NS = 'http://www.w3.org/2000/svg';
  for (const u of clon.querySelectorAll('use')) {
    const h = u.getAttribute('href') || u.getAttribute('xlink:href') || '';
    if (!h.startsWith('#')) continue;
    let dentro = null; try { dentro = clon.querySelector(h); } catch (e) {}
    if (dentro) continue;
    let ref = null; try { ref = document.querySelector(h); } catch (e) {}
    if (!ref) continue;
    let defs = clon.querySelector('defs'); if (!defs) { defs = document.createElementNS(NS, 'defs'); clon.insertBefore(defs, clon.firstChild); }
    defs.appendChild(ref.cloneNode(true));
  }
  const r = svg.getBoundingClientRect();
  if (!clon.getAttribute('viewBox')) clon.setAttribute('viewBox', '0 0 ' + r.width + ' ' + r.height);
  clon.setAttribute('width', String(r.width)); clon.setAttribute('height', String(r.height));
  clon.setAttribute('xmlns', NS); clon.setAttribute('xmlns:xlink', 'http://www.w3.org/1999/xlink');
  clon.removeAttribute('style');
  return new XMLSerializer().serializeToString(clon);
}
"""


def svg_de_elemento(page, selector: str) -> bytes | None:
    """El <svg> de la página como archivo SVG independiente (None si no es svg o usa texto, imágenes o HTML)."""
    try:
        s = page.evaluate(JS_SVG, selector)
    except Exception:  # noqa: BLE001
        return None
    return s.encode("utf-8") if isinstance(s, str) and s.startswith("<svg") and len(s) < 2_000_000 else None


def normalizar_logo(datos: bytes, max_lado: int = MAX_LADO_LOGO):
    """Bytes de imagen → PIL RGBA recortado al contenido (sin bordes transparentes), máx. 2048 px; None si no sirve."""
    from PIL import Image
    try:
        img = Image.open(io.BytesIO(datos))
        if getattr(img, "n_frames", 1) > 1:
            img.seek(0)
        if img.format == "ICO":
            try:
                img.size = max(img.ico.sizes())       # el tamaño más grande del .ico
            except Exception:  # noqa: BLE001
                pass
        img = img.convert("RGBA")
    except Exception:  # noqa: BLE001  (no es imagen)
        return None
    caja = img.getchannel("A").point(lambda a: 255 if a > 8 else 0).getbbox()
    if caja:
        img = img.crop(caja)
    if max(img.size) > max_lado:
        img.thumbnail((max_lado, max_lado), Image.LANCZOS)
    if min(img.size) < 8:
        return None
    return img


def _huella(img) -> int:
    """Huella de 64 bits sobre blanco (la misma imagen a otro tamaño o con otro fondo transparente da lo mismo)."""
    from PIL import Image
    rgba = img.convert("RGBA")
    blanco = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
    g = Image.alpha_composite(blanco, rgba).convert("L").resize((8, 8), Image.BILINEAR)
    px = list(g.getdata())
    m = sum(px) / len(px)
    return sum(1 << i for i, v in enumerate(px) if v > m)


def _puntos(c: dict, img, vector: bool = False) -> float:
    import numpy as np
    w, h = img.size
    p = float(c.get("base", 0))
    if min(w, h) < 48:
        p -= 35
    elif min(w, h) >= 128:
        p += 8
    if max(w, h) >= 1000:             # en alta: el cierre lo puede poner grande sin agrandarlo
        p += 12
    elif max(w, h) >= 500:
        p += 8
    elif max(w, h) < 200:
        p -= 8
    if vector:
        p += 10
    a = np.asarray(img.convert("RGBA"), dtype=np.float32)
    opaco = a[..., 3] > 16
    if opaco.mean() < 0.02 or a[..., :3][opaco].std() < 3:
        p -= 100                      # vacío o de un solo color
    if (a[..., 3] < 16).mean() > 0.05:
        p += 6                        # con transparencia: es un logo, no una foto
    ar = max(w, h) / max(1, min(w, h))
    if c.get("og"):
        p += 15 if ar <= 1.4 else -10
    elif ar > 6:
        p -= 10
    return round(p, 1)


_JS_SIN_FONDO = """
(sel) => { const el = document.querySelector(sel); if (!el) return false; const g = [];
  for (let n = el; n; n = n.parentElement) { g.push([n, n.style.getPropertyValue('background'), n.style.getPropertyPriority('background')]);
    n.style.setProperty('background', 'transparent', 'important'); }
  window.__deveyesFondo = g; return true; }
"""
_JS_CON_FONDO = """
() => { for (const [n, v, p] of (window.__deveyesFondo || [])) { if (v) n.style.setProperty('background', v, p); else n.style.removeProperty('background'); }
  window.__deveyesFondo = null; return true; }
"""


_JS_CAJA_DOC = """
(sel) => { const el = document.querySelector(sel); if (!el) return null; el.scrollIntoView({block: 'center', inline: 'center'});
  const r = el.getBoundingClientRect(); return [r.left + scrollX, r.top + scrollY, r.width, r.height]; }
"""


def foto_elemento(page, selector: str, lado: int | None = None) -> bytes | None:
    """PNG del elemento con fondo TRANSPARENTE: quita un momento el fondo de sus contenedores (y lo regresa).
    Con `lado`: se toma a la escala que deja su lado largo en `lado` px (CDP `clip.scale`: el navegador vuelve a
    dibujar vectores y texto a esa escala, sale nítido; medido con el logotipo de Excalidraw a 8x)."""
    loc = page.locator(selector).first
    quitado = False
    cdp = None
    try:
        quitado = bool(page.evaluate(_JS_SIN_FONDO, selector))
        if lado:
            caja = page.evaluate(_JS_CAJA_DOC, selector)
            if caja and caja[2] >= 1 and caja[3] >= 1:
                from .navegador import factor_clip, sesion_cdp
                cdp = sesion_cdp(page)           # con la emulación fijada: si no, la página queda a densidad 1
                # px de salida = px CSS × scale × factor (la densidad): se pide lo justo para llegar a `lado`
                escala = max(1.0, min(16.0, float(lado) / max(caja[2], caja[3]))) / factor_clip(page)
                cdp.send("Emulation.setDefaultBackgroundColorOverride", {"color": {"r": 0, "g": 0, "b": 0, "a": 0}})
                r = cdp.send("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False,
                                                        "clip": {"x": caja[0], "y": caja[1], "width": caja[2],
                                                                 "height": caja[3], "scale": escala}})
                return base64.b64decode(r["data"])
        return loc.screenshot(omit_background=True, timeout=6000, animations="disabled")
    finally:
        if cdp is not None:          # la sesión NO se suelta (navegador.sesion_cdp): solo se regresa el fondo
            try:
                cdp.send("Emulation.setDefaultBackgroundColorOverride", {})
            except Exception:  # noqa: BLE001
                pass
        if quitado:
            try:
                page.evaluate(_JS_CON_FONDO)
            except Exception:  # noqa: BLE001  (página cerrada)
                pass


def tono(img) -> str:
    """«claro» (va sobre fondo oscuro), «oscuro» o «color», mirando solo los pixeles opacos."""
    import numpy as np
    a = np.asarray(img.convert("RGBA"), dtype=np.float32)
    op = a[..., 3] > 64
    if not op.any():
        return "color"
    rgb = a[..., :3][op]
    sat = (rgb.max(1) - rgb.min(1)).mean()
    lum = (rgb @ np.array([0.299, 0.587, 0.114], dtype=np.float32)).mean()
    if sat > 40:
        return "color"
    return "claro" if lum > 200 else "oscuro" if lum < 70 else "color"


def procesar_logos(candidatos: list[dict], destino: str, *, guardia, page=None, ctx=None, cancelar=None,
                   log=None, maximo: int = MAX_LOGOS, prefijo: str = "logo") -> list[dict]:
    """Baja/fotografía cada candidato, lo valida y puntúa, y guarda los mejores como `destino/<prefijo>_N.png`.
    Alta resolución primero: un <svg> de la página se dibuja como vector a 1024-2048 px (`lado_objetivo`), un
    archivo SVG igual, la foto de un elemento se toma a escala alta y del <img> se baja el archivo más grande
    (srcset). Si dos candidatos son el mismo logo, se queda la versión MÁS GRANDE (con el origen del mejor
    candidato). Devuelve [{archivo, origen, ancho, alto, puntos, tono, vector}] de mejor a peor."""
    from . import red
    os.makedirs(destino, exist_ok=True)
    listos: list[dict] = []
    for c in candidatos[:12]:
        if cancelar and cancelar():
            break
        datos, vector = None, False
        try:
            if c.get("elemento") is not None and page is not None:
                sel = f'[data-deveyes-logo="{int(c["elemento"])}"]'
                lado = lado_objetivo(c.get("w"), c.get("h"))
                if c.get("svg_inline") and ctx is not None:
                    datos = rasterizar_svg(ctx, svg_de_elemento(page, sel), lado)
                    vector = bool(datos)
                if not datos:
                    datos = foto_elemento(page, sel, lado=lado)
                    vector = bool(c.get("vector"))       # foto a escala alta de un vector: igual de nítida
            elif c.get("datos"):
                datos = c["datos"]
            elif c.get("url"):
                r = red.obtener(c["url"], guardia=guardia, max_bytes=5 * 1024 * 1024, timeout=15, cancelar=cancelar)
                datos = r.contenido
                if _es_svg(datos, r.tipo, r.url):
                    a = _aspecto_svg(datos) or 1.0
                    datos = rasterizar_svg(ctx, datos, lado_objetivo(a, 1.0))
                    vector = bool(datos)
        except Exception as e:  # noqa: BLE001  (un candidato que falla no detiene a los demás)
            if log:
                log(f"   logo «{c.get('origen')}» no se pudo ({type(e).__name__})")
            continue
        img = normalizar_logo(datos) if datos else None
        if img is None:
            continue
        h = _huella(img)
        ar = img.size[0] / max(1, img.size[1])
        # la huella de 8x8 no ve la proporción: un logotipo ancho y un ícono del mismo color «se parecen»
        igual = next((x for x in listos if bin(h ^ x["huella"]).count("1") <= 4
                      and abs(ar / (x["img"].size[0] / max(1, x["img"].size[1])) - 1) < 0.15), None)
        if igual is not None:         # la misma imagen por otro camino: se queda la más grande
            if img.size[0] * img.size[1] > igual["img"].size[0] * igual["img"].size[1] * 1.4:
                igual["img"] = img
                igual["vector"] = igual["vector"] or vector
                igual["puntos"] = _puntos(igual["c"], img, igual["vector"])
            continue
        listos.append({"puntos": _puntos(c, img, vector), "c": c, "img": img, "huella": h, "vector": vector})
    listos.sort(key=lambda x: -x["puntos"])
    out = []
    for n, x in enumerate(listos[:maximo], 1):
        img = x["img"]
        ruta = os.path.join(destino, f"{prefijo}_{n}.png")
        img.save(ruta + ".tmp.png", "PNG", optimize=True)
        os.replace(ruta + ".tmp.png", ruta)
        out.append({"archivo": ruta, "origen": x["c"].get("origen", ""), "ancho": img.size[0], "alto": img.size[1],
                    "puntos": x["puntos"], "tono": tono(img), "vector": x["vector"]})
    return out


# ====================================================================== todo junto
def armar(dom: dict, manifest: dict | None, dominantes: list[dict], *, nombre_defecto: str = "") -> dict:
    """Resumen de marca (sin logos: esos los agrega quien llama con `procesar_logos`)."""
    man = manifest or {}
    og = dom.get("og") or {}
    desc = man.get("description") or dom.get("descripcion") or og.get("description") or ""
    ctas = [texto_seguro(c.get("t"), 50) for c in dom.get("ctas") or [] if c.get("t")]
    return {
        "nombre": nombre_de(dom, man) or texto_seguro(nombre_defecto, 80),
        "descripcion": texto_seguro(desc, 300),
        "eslogan": texto_seguro((dom.get("h1") or [""])[0] or og.get("title") or "", 140),
        "idioma": idioma_de(dom),
        "es_pwa": es_pwa(man),
        "requiere_login": bool(dom.get("password")),
        "colores": elegir_colores(dom, man, dominantes),
        "fuentes": elegir_fuentes(dom),
        "textos": {"titulares": [texto_seguro(t, 140) for t in (dom.get("h1") or []) + (dom.get("h2") or [])][:10],
                   "ctas": ctas[:8],
                   "nav": [texto_seguro(n.get("t"), 40) for n in dom.get("nav") or []
                           if n.get("t") and not _SALTAR.match(n["t"])][:14]},
    }


def kit_detectado(ficha: dict, carpeta: str) -> dict:
    """La marca de la ficha en el formato del kit (`marca/kit.py`, deveyes-marca/1) con rutas ABSOLUTAS, para que el
    integrador la aplique con «Usa sus colores y logo». No pisa el kit del usuario: solo se escribe en
    `<proyecto>\\programa\\marca_detectada.json`."""
    col = ficha.get("colores") or {}
    fu = ficha.get("fuentes") or {}
    tx = ficha.get("textos") or {}
    logos = []
    for i, l in enumerate(ficha.get("logos") or []):
        ruta = os.path.join(carpeta, l["ruta"]) if not os.path.isabs(l["ruta"]) else l["ruta"]
        logos.append({"archivo": os.path.basename(ruta), "ruta": ruta, "nombre": l.get("origen", ""),
                      "principal": i == 0})
    return {"formato": "deveyes-marca/1", "origen": "programa", "url": ficha.get("url", ""),
            "nombre": ficha.get("nombre", ""), "logos": logos,
            "colores": {k: col.get(k) or "" for k in ("primario", "secundario", "acento", "texto", "fondo")},
            "tipografias": {"titulos": fu.get("titulos", ""), "texto": fu.get("texto", "")},
            "textos": {"cierre": "", "cta": (tx.get("ctas") or [""])[0], "eslogan": ficha.get("eslogan", "")}}
