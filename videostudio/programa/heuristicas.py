# -*- coding: utf-8 -*-
"""Guion automático: cuando nadie da un guion, se mira la página (`inventario(page)`) y se arma uno que USE el
programa (`automatico(inv, vista, dur)`, función pura: se prueba sin navegador):

- lienzo grande (<canvas> de una pizarra o app de dibujo, con herramientas reconocibles) → dibuja algo que se
  reconoce: rectángulo + flecha + «Hola», con los botones de herramienta de la propia app cuando los hay
  (rectángulo, flecha, texto, lápiz); sin herramientas, a mano alzada;
- formularios → los llena con datos de DEMOSTRACIÓN (nunca de gente real) y el cursor señala el botón de enviar
  SIN darle clic; los formularios con contraseña o de pago no se tocan;
- página larga (landing) → el recorrido de siempre: bajadas suaves que paran en los títulos y el cursor en los
  botones principales;
- app con menú o pestañas → visita 2-3 secciones internas (mismo sitio, sin ligas de riesgo);
- listas y tableros → pasa el cursor por las tarjetas y baja.

Los elementos se marcan con `data-deveyes-obj="n"` para volver a encontrarlos; cada objetivo lleva también su «punto»
de respaldo (fracciones de la pantalla) por si la app volvió a dibujar el elemento.
"""
from __future__ import annotations

import re

from . import guion as G
from .seguridad import texto_seguro

FORMAS_HERR = ("rect", "flecha", "elipse", "linea", "texto", "lapiz")
DEMO = {"email": "ana.demo@ejemplo.com", "nombre": "Ana Demo", "empresa": "Empresa Demo", "buscar": "demo",
        "mensaje": "Hola, esto es una prueba de demostración.", "numero": "12", "web": "ejemplo.com",
        "texto": "Demo"}

JS_INVENTARIO = r"""
(op) => {
  const vw = innerWidth, vh = innerHeight;
  const txt = (s, n) => (s || '').replace(/\s+/g, ' ').trim().slice(0, n);
  let n = 0;
  for (const e of document.querySelectorAll('[data-deveyes-obj]')) n = Math.max(n, (+e.getAttribute('data-deveyes-obj') || 0) + 1);
  const marcar = (el) => { let k = el.getAttribute('data-deveyes-obj'); if (k === null) { k = String(n++); el.setAttribute('data-deveyes-obj', k); }
    return '[data-deveyes-obj="' + k + '"]'; };
  const caja = (el) => { const r = el.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; };
  const visible = (el, enPantalla = true) => { if (!el || !el.getBoundingClientRect) return false; const r = el.getBoundingClientRect();
    if (r.width < 4 || r.height < 4) return false;
    if (enPantalla && (r.bottom < 2 || r.right < 2 || r.top > vh - 2 || r.left > vw - 2)) return false;
    const cs = getComputedStyle(el); return cs.visibility !== 'hidden' && cs.display !== 'none' && parseFloat(cs.opacity || '1') > 0.05; };
  const etiqueta = (el) => txt(el.getAttribute('aria-label') || el.getAttribute('title') || el.innerText || el.value || el.getAttribute('placeholder') || '', 60);
  const pistas = (el) => [el.getAttribute('aria-label'), el.getAttribute('title'), el.getAttribute('data-testid'), el.getAttribute('name'),
    el.getAttribute('value'), (el.innerText || '').length <= 24 ? el.innerText : ''].filter(Boolean).join(' ').toLowerCase();
  const obj = (el, t) => ({sel: marcar(el), caja: caja(el), t: txt(t === undefined ? etiqueta(el) : t, 60)});
  const out = {vw, vh, alto: Math.max(document.documentElement.scrollHeight, document.body ? document.body.scrollHeight : 0),
               titulo: txt(document.title, 80), h1: txt((document.querySelector('h1') || {}).innerText, 80),
               url: location.href, lienzo: null, formularios: [], nav: [], tabs: [], tarjetas: [], scroller: null};
  // ---------------------------------------------------------------- herramientas de dibujo
  const KINDS = {rect: /\b(rect|rectangle|rect[aá]ngulo|square|cuadrado)\b/, flecha: /\b(arrow|flecha)\b/,
    elipse: /\b(ellipse|elipse|circle|c[ií]rculo|oval)\b/, linea: /\b(line|l[ií]nea)\b/, texto: /\b(text|texto)\b/,
    lapiz: /\b(pencil|l[aá]piz|draw|dibujar|freedraw|pen|brush|pincel|marker|marcador)\b/,
    seleccion: /\b(selection|selecci[oó]n|seleccionar|pointer|puntero)\b/};
  const herr = {};
  for (const el of document.querySelectorAll('button, [role=button], [role=radio], [role=menuitemradio], label, input[type=radio]')) {
    const blanco = el.tagName === 'INPUT' ? (el.closest('label') || el.parentElement) : el;
    if (!blanco || !visible(blanco)) continue;
    const r = blanco.getBoundingClientRect(); if (r.width > 140 || r.height > 140) continue;
    const prim = ((el.getAttribute('aria-label') || el.getAttribute('title') || '') + '').toLowerCase().trim();
    const todas = pistas(el) + ' ' + pistas(blanco);
    for (const [k, re] of Object.entries(KINDS)) {
      if (!re.test(todas)) continue;
      const m = prim.match(re); const p = m && m.index === 0 ? 3 : (m ? 2 : 1);
      if (!herr[k] || herr[k].p < p) herr[k] = {p, el: blanco};
    }
  }
  const herramientas = {};
  for (const [k, v] of Object.entries(herr)) herramientas[k] = obj(v.el, etiqueta(v.el) || k);
  // ---------------------------------------------------------------- lienzo
  let sup = null;
  const areaVis = (r) => Math.max(0, Math.min(r.right, vw) - Math.max(r.left, 0)) * Math.max(0, Math.min(r.bottom, vh) - Math.max(r.top, 0));
  for (const c of document.querySelectorAll('canvas, .tl-canvas, [class*=whiteboard i], [class*=pizarra i], [class*=lienzo i]')) {
    const a = areaVis(c.getBoundingClientRect());
    if (a >= vw * vh * 0.3 && (!sup || a > sup.a)) sup = {el: c, a};
  }
  const pista_dibujo = /(draw|sketch|whiteboard|paint|pizarra|dibuj|lienzo|canvas|diagram)/i.test(document.title + ' ' + (document.querySelector('meta[name=description]') || {content: ''}).content);
  const n_herr = ['rect', 'flecha', 'elipse', 'linea', 'texto', 'lapiz'].filter(k => herramientas[k]).length;
  if (sup && (n_herr >= 2 || pista_dibujo)) {
    const r = sup.el.getBoundingClientRect();
    const x0 = Math.max(0, r.left), y0 = Math.max(0, r.top), x1 = Math.min(vw, r.right), y1 = Math.min(vh, r.bottom);
    const cols = vw >= vh ? 16 : 9, filas = vw >= vh ? 10 : 16;
    const contenedor = sup.el.parentElement;
    const opaco = (e) => { for (let x = e; x && x !== document.body && x !== document.documentElement; x = x.parentElement) {
        if (x === sup.el || x.contains(sup.el)) return false;
        const cs = getComputedStyle(x); const m = (cs.backgroundColor || '').match(/rgba?\(([^)]+)\)/);
        const partes = m ? m[1].split(/[ ,\/]+/).filter(Boolean) : []; const alfa = partes.length >= 4 ? parseFloat(partes[3]) : (m ? 1 : 0);
        if (alfa > 0.5 || (cs.backgroundImage && cs.backgroundImage !== 'none') || (cs.boxShadow && cs.boxShadow !== 'none')) return true; }
      return false; };
    const rejilla = [];
    for (let f = 0; f < filas; f++) { const fila = [];
      for (let c = 0; c < cols; c++) {
        const x = x0 + (c + 0.5) * (x1 - x0) / cols, y = y0 + (f + 0.5) * (y1 - y0) / filas;
        const e = document.elementFromPoint(x, y);
        let v = 0;
        if (e && (e === sup.el || sup.el.contains(e) || (e.tagName === 'CANVAS' && areaVis(e.getBoundingClientRect()) >= vw * vh * 0.3))) v = 2;
        else if (e && !opaco(e)) v = 1;
        fila.push(v); }
      rejilla.push(fila); }
    sup.el.setAttribute('data-deveyes-lienzo', '1');
    out.lienzo = {caja: [x0, y0, x1 - x0, y1 - y0], rejilla, herramientas, pista: pista_dibujo};
  }
  // ---------------------------------------------------------------- formularios (sin contraseña ni pago)
  const CAMPOS = 'input:not([type]), input[type=text], input[type=email], input[type=search], input[type=url], input[type=number], textarea';
  const grupos = new Map();
  for (const el of document.querySelectorAll(CAMPOS)) {
    if (!visible(el) || el.disabled || el.readOnly) continue;
    const f = el.form || el.closest('form') || null;
    const k = f || el;
    if (!grupos.has(k)) grupos.set(k, {form: f, campos: []});
    const lab = (el.labels && el.labels[0] && el.labels[0].innerText) || el.getAttribute('aria-label') || el.placeholder || el.name || '';
    grupos.get(k).campos.push({el, lab});
    if (grupos.size > 6) break;
  }
  for (const g of grupos.values()) {
    if (g.form && g.form.querySelector('input[type=password], input[autocomplete^=cc-], input[name*=card i], input[name*=tarjeta i]')) continue;
    const campos = g.campos.slice(0, 4).map(c => Object.assign(obj(c.el, c.lab), {tipo: (c.el.getAttribute('type') || c.el.tagName).toLowerCase(),
      pistas: txt([c.el.name, c.el.id, c.el.placeholder, c.el.getAttribute('aria-label'), c.el.getAttribute('autocomplete'), c.lab].filter(Boolean).join(' '), 120)}));
    let enviar = null;
    if (g.form) { const b = [...g.form.querySelectorAll('button, input[type=submit]')].find(x => visible(x)); if (b) enviar = obj(b); }
    out.formularios.push({campos, enviar, en_form: !!g.form});
  }
  // ---------------------------------------------------------------- menú y pestañas (mismo sitio; el filtro de riesgo va en Python)
  for (const el of document.querySelectorAll('[role=tab]')) { if (visible(el) && out.tabs.length < 8) out.tabs.push(Object.assign(obj(el), {sel_activo: el.getAttribute('aria-selected') === 'true'})); }
  const vistos = new Set();
  for (const a of document.querySelectorAll('nav a[href], aside a[href], header a[href], [role=navigation] a[href], [role=menubar] a[href], [class*=sidebar i] a[href], [class*=menu i] a[href]')) {
    if (!visible(a) || out.nav.length >= 12) continue;
    const h = a.href || ''; if (!h || vistos.has(h)) continue; vistos.add(h);
    let mismo = false; try { const u = new URL(h); mismo = u.origin === location.origin && (u.pathname + u.search) !== (location.pathname + location.search); } catch (e) {}
    if (!mismo || a.hasAttribute('download') || (a.target && a.target !== '_self')) continue;
    out.nav.push(Object.assign(obj(a), {href: h}));
  }
  // ---------------------------------------------------------------- tarjetas y filas repetidas
  const padres = new Map();
  for (const el of document.querySelectorAll('li, tr, article, [class*=card i], [class*=item i], [role=row], [role=listitem]')) {
    if (!visible(el)) continue; const r = el.getBoundingClientRect();
    if (r.width < 60 || r.height < 24 || r.width * r.height > vw * vh * 0.5 || el.closest('nav, header, footer')) continue;
    const p = el.parentElement; if (!p) continue;
    if (!padres.has(p)) padres.set(p, []); padres.get(p).push(el);
  }
  let mejor = null;
  for (const [p, hijos] of padres) if (hijos.length >= 3 && (!mejor || hijos.length > mejor.length)) mejor = hijos;
  if (mejor) out.tarjetas = mejor.slice(0, 6).map(el => obj(el, txt(el.innerText, 40)));
  // ---------------------------------------------------------------- contenedor con scroll propio (apps de una sola pantalla)
  if (out.alto <= vh * 1.15) {
    let s = null;
    for (const el of document.querySelectorAll('main, section, div, ul, [role=main], [role=list], [role=grid]')) {
      if (el.scrollHeight <= el.clientHeight + 40 || el.clientHeight < vh * 0.3) continue;
      const cs = getComputedStyle(el); if (!/(auto|scroll)/.test(cs.overflowY)) continue;
      const a = el.clientWidth * el.clientHeight; if (!s || a > s.a) s = {el, a};
    }
    if (s) out.scroller = Object.assign(obj(s.el, ''), {extra: s.el.scrollHeight - s.el.clientHeight});
  }
  return out;
}
"""


def inventario(page) -> dict:
    """Lo que la página ofrece para usarla (ver JS_INVENTARIO). {} si no se pudo leer."""
    try:
        return page.evaluate(JS_INVENTARIO, {}) or {}
    except Exception:  # noqa: BLE001  (página rara o cerrada)
        return {}


# ====================================================================== zona libre del lienzo
def zona_libre(rejilla: list[list[int]], caja: list[float]) -> list[float] | None:
    """El rectángulo más útil de celdas libres (2 = lienzo, 1 = encima solo hay texto transparente que suele
    desaparecer al dibujar) en px CSS: grande, centrado y con pocas celdas de texto encima."""
    if not rejilla or not rejilla[0]:
        return None
    filas, cols = len(rejilla), len(rejilla[0])
    x0, y0, w, h = caja
    cw, ch = w / cols, h / filas
    mejor, pm = None, 0.0
    for f0 in range(filas):
        for f1 in range(f0, filas):
            for c0 in range(cols):
                for c1 in range(c0, cols):
                    celdas = [rejilla[f][c] for f in range(f0, f1 + 1) for c in range(c0, c1 + 1)]
                    if min(celdas) < 1:
                        break                     # más ancho tampoco sirve
                    area = len(celdas) / (filas * cols)
                    cx, cy = (c0 + c1 + 1) / 2 / cols, (f0 + f1 + 1) / 2 / filas
                    dist = ((cx - 0.5) ** 2 + (cy - 0.5) ** 2) ** 0.5 / 0.7071
                    encima = sum(1 for v in celdas if v == 1) / len(celdas)
                    p = area * (1 - 0.6 * dist) * (1 - 0.25 * encima)
                    if p > pm:
                        pm, mejor = p, (f0, f1, c0, c1)
    if not mejor:
        return None
    f0, f1, c0, c1 = mejor
    return [x0 + c0 * cw, y0 + f0 * ch, (c1 - c0 + 1) * cw, (f1 - f0 + 1) * ch]


# ====================================================================== ayudas
def _fr(v: float, total: float) -> float:
    return round(max(0.0, min(1.0, v / max(1.0, total))), 4)


def _caja_fr(x, y, w, h, vw, vh) -> list[float]:
    x, y = max(0.0, x), max(0.0, y)
    w, h = min(w, vw - x), min(h, vh - y)
    return [_fr(x, vw), _fr(y, vh), max(0.01, _fr(w, vw)), max(0.01, _fr(h, vh))]


def _ob(o: dict, vw: float, vh: float) -> dict:
    """Objetivo de un elemento del inventario: su marca y, de respaldo, su centro."""
    x, y, w, h = o["caja"]
    out = {"selector": o["sel"], "punto": [_fr(x + w / 2, vw), _fr(y + h / 2, vh)]}
    if o.get("t"):
        out["etiqueta"] = texto_seguro(o["t"], 60)
    return out


def _seguro(o: dict, url: str) -> bool:
    info = {"href": o.get("href", ""), "textos": [o.get("t", "")]}
    return G.riesgo_clic(info, url) is None


def valor_demo(campo: dict) -> str | None:
    """Dato de DEMOSTRACIÓN para un campo según su tipo, nombre o etiqueta (None = no se llena)."""
    p = (campo.get("pistas") or "") + " " + (campo.get("tipo") or "")
    pl = p.lower()
    if re.search(r"(passw|contrase|card|tarjeta|cvv|cvc|iban|clabe|\bpin\b|\bnip\b|curp|rfc|ssn|otp|c[oó]digo)", pl):
        return None
    if re.search(r"(tel|phone|celular|m[oó]vil|whatsapp)", pl):
        return None                          # un teléfono «de mentira» igual parece real: no se llena
    if "email" in pl or "correo" in pl or "e-mail" in pl:
        return DEMO["email"]
    if re.search(r"(search|buscar|busca|\bq\b|query|filtr)", pl):
        return DEMO["buscar"]
    if re.search(r"(company|empresa|negocio|organiza)", pl):
        return DEMO["empresa"]
    if re.search(r"(url|web|sitio|website)", pl):
        return DEMO["web"]
    if re.search(r"(name|nombre)", pl):
        return DEMO["nombre"]
    if re.search(r"(number|n[uú]mero|cantidad|qty|edad|age)", pl):
        return DEMO["numero"]
    if re.search(r"(message|mensaje|coment|comment|textarea|descrip|nota)", pl):
        return DEMO["mensaje"]
    return DEMO["texto"]


# ====================================================================== guiones por tipo
def _lienzo(inv: dict, vista: str, dur: float) -> list[dict] | None:
    lz = inv.get("lienzo") or {}
    vw, vh = float(inv.get("vw") or 1440), float(inv.get("vh") or 900)
    zona = zona_libre(lz.get("rejilla") or [], lz.get("caja") or [0, 0, vw, vh])
    if not zona or zona[2] < 120 or zona[3] < 120:
        return None
    herr = lz.get("herramientas") or {}
    zx, zy, zw, zh = zona
    cx, cy = zx + zw / 2, zy + zh / 2
    pasos = [{"accion": "esperar", "seg": 0.5, "nota": f"inicio «{texto_seguro(inv.get('h1') or inv.get('titulo'), 50)}»"
              if (inv.get("h1") or inv.get("titulo")) else "inicio"}]
    horizontal = zw >= zh * 1.1
    a_mano = not any(k in herr for k in FORMAS_HERR)      # lienzo sin herramientas: se dibuja con el mouse y ya
    # «Hola» a mano con el lápiz (grande y se ve hecho a mano); tecleado solo si no hay lápiz (sale chico)
    tecleado = "texto" in herr and "lapiz" not in herr and not a_mano
    if horizontal:
        factor = 0.30 + 0.04 + 0.27 + 0.05 + (0.10 if tecleado else 0.30)
        # el grupo ocupa a lo más el 70 % central: estas apps abren paneles a los lados al seleccionar algo
        g = min(zw * 0.70 / factor, zh * 2.4)
        rw = g * 0.30
        rh = min(rw * 0.62, zh * 0.42)
        ancho = g * factor
        rx, ry = cx - ancho / 2, cy - rh / 2           # el grupo completo queda centrado
        flecha = (rx + rw + g * 0.04, cy - rh * 0.2, g * 0.27, rh * 0.4)
        texto_pt = (rx + rw + g * 0.36, cy - 14)
        mano = (rx + rw + g * 0.36, cy - rh * 0.45, g * 0.30, rh * 0.9)
    else:
        g = min(zh * 0.80, zw * 2.2)
        rw = min(zw * 0.62, g * 0.5)
        rh = min(rw * 0.62, g * 0.24)
        alto = rh + g * (0.04 + 0.22 + 0.07) + (g * 0.06 if tecleado else g * 0.2)
        rx, ry = cx - rw / 2, cy - alto / 2
        flecha = (cx - rw * 0.15, ry + rh + g * 0.04, rw * 0.3, g * 0.22)
        texto_pt = (cx - rw * 0.18, ry + rh + g * 0.33)
        mano = (cx - rw * 0.45, ry + rh + g * 0.31, rw * 0.9, g * 0.2)
    caja_r = _caja_fr(rx, ry, rw, rh, vw, vh)
    pausa = 0.3                                    # se ajusta al final: lo que sobra va a ver cada resultado
    sel = herr.get("seleccion")

    def clic_herr(k):
        o = herr[k]
        pasos.append({"accion": "click", "objetivo": _ob(o, vw, vh), "dur": 0.65,
                      "nota": f"elige «{texto_seguro(o.get('t') or k, 30)}»"})

    def con_lapiz() -> bool:
        """Antes de un trazo a mano: elige el lápiz (las apps regresan a «seleccionar» después de cada forma)."""
        if "lapiz" in herr:
            clic_herr("lapiz")
            return True
        return a_mano
    # 1) rectángulo
    if "rect" in herr:
        clic_herr("rect")
        pasos.append({"accion": "trazo", "forma": "rect", "caja": caja_r, "modo": "arrastre", "dur": 1.0})
    elif con_lapiz():
        pasos.append({"accion": "trazo", "forma": "rect", "caja": caja_r, "modo": "contorno", "dur": 1.3})
    else:
        return None
    pasos.append({"accion": "esperar", "seg": pausa})
    # 2) flecha
    if "flecha" in herr:
        clic_herr("flecha")
        pasos.append({"accion": "trazo", "forma": "flecha", "caja": _caja_fr(*flecha, vw, vh), "modo": "arrastre",
                      "dur": 0.85})
        pasos.append({"accion": "esperar", "seg": pausa})
    elif con_lapiz():
        pasos.append({"accion": "trazo", "forma": "flecha", "caja": _caja_fr(*flecha, vw, vh), "modo": "contorno",
                      "dur": 0.9})
        pasos.append({"accion": "esperar", "seg": pausa})
    # 3) «Hola»: a mano con el lápiz o tecleado con la herramienta de texto
    if tecleado:
        clic_herr("texto")
        pasos.append({"accion": "click", "objetivo": {"punto": [_fr(texto_pt[0], vw), _fr(texto_pt[1], vh)],
                                                      "lienzo": True}, "dur": 0.5, "nota": "toca el lienzo"})
        pasos.append({"accion": "esperar", "seg": 0.25})
        pasos.append({"accion": "escribir", "texto": "Hola", "cps": 7})
        pasos.append({"accion": "tecla", "tecla": "Escape"})
    elif con_lapiz():
        pasos.append({"accion": "trazo", "forma": "palabra", "texto": "Hola", "caja": _caja_fr(*mano, vw, vh),
                      "dur": 1.7})
    if herr:
        pasos.append({"accion": "tecla", "tecla": "Escape"})   # suelta la selección: se ve el dibujo limpio
        if sel and vista == "escritorio":
            pasos.append({"accion": "hover", "objetivo": _ob(sel, vw, vh), "dur": 0.6})
    # el tiempo que sobra se reparte en las pausas tras cada dibujo (0.15-1.2 s) y lo demás queda al final
    pausas = [p for p in pasos if p["accion"] == "esperar" and p["seg"] == pausa and "nota" not in p]
    fijo = G.duracion(pasos) - pausa * len(pausas)
    if pausas:
        cada = max(0.15, min(1.2, (dur - fijo - 0.6) / len(pausas)))
        for p in pausas:
            p["seg"] = round(cada, 2)
    pasos.append({"accion": "esperar", "seg": round(max(0.6, dur - G.duracion(pasos)), 3)})
    for p in pasos:                                     # marca interna del lienzo: el clic va al lienzo
        if p.get("objetivo", {}).get("lienzo"):
            p["objetivo"].pop("lienzo")
            p["lienzo"] = True
        if p["accion"] == "trazo":
            p["lienzo"] = True
    return pasos


def _formulario(inv: dict, vista: str, presupuesto: float) -> list[dict]:
    vw, vh = float(inv.get("vw") or 1440), float(inv.get("vh") or 900)
    url = inv.get("url") or ""
    pasos, t = [], 0.0
    for f in inv.get("formularios") or []:
        for c in f.get("campos") or []:
            v = valor_demo(c)
            if v is None:
                continue
            p = {"accion": "escribir", "objetivo": _ob(c, vw, vh), "texto": v, "cps": 13,
                 "nota": f"escribe «{v}»" + (f" en «{texto_seguro(c.get('t'), 30)}»" if c.get("t") else "")}
            d = G.duracion_paso(p)
            if t + d > presupuesto or len(pasos) >= 3:
                break
            pasos.append(p)
            t += d
        if pasos:
            env = f.get("enviar")       # pasar el cursor no da clic: nunca se envía el formulario
            if env and vista == "escritorio" and t + 0.9 <= presupuesto + 0.5:
                nombre = texto_seguro(env.get("t"), 30)
                pasos.append({"accion": "hover", "objetivo": _ob(env, vw, vh), "dur": 0.9,
                              "nota": f"el cursor señala «{nombre}» (sin enviarlo)" if nombre
                              else "el cursor señala el botón (sin enviarlo)"})
            break
    return pasos


def landing(inv: dict, vista: str, dur: float) -> list[dict]:
    """El recorrido de siempre (recorrido.planear) convertido a pasos: quieto → esperar, bajada → scroll, cursor →
    hover (solo en escritorio)."""
    from . import recorrido as R
    med = inv.get("medidas") or {}
    g = R.planear(dur, med, cursor=(vista == "escritorio"))
    vw, vh = float(med.get("vw") or inv.get("vw") or 1440), float(med.get("vh") or inv.get("vh") or 900)
    pasos = []
    for tr in g["tramos"]:
        d = round(tr["t1"] - tr["t0"], 3)
        if d <= 0.01:
            continue
        if tr["tipo"] == "scroll":
            pasos.append({"accion": "scroll", "hasta_y": round(tr["y1"]), "dur": min(G.DUR_PASO_MAX, d),
                          **({"nota": tr["que"]} if tr.get("que") else {})})
        elif tr["tipo"] == "cursor" and tr.get("cta") is not None:
            ob = {"selector": f'[data-deveyes-cta="{int(tr["cta"])}"]',
                  "punto": [_fr(tr["c1"][0] + 6, vw), _fr(tr["c1"][1] + 4, vh)]}
            if tr.get("cta_t"):
                ob["etiqueta"] = texto_seguro(tr["cta_t"], 40)
            pasos.append({"accion": "hover", "objetivo": ob, "dur": min(G.DUR_PASO_MAX, d),
                          **({"nota": tr["que"]} if tr.get("que") else {})})
        else:
            while d > 0.01:
                pasos.append({"accion": "esperar", "seg": round(min(6.0, d), 3),
                              **({"nota": tr["que"]} if tr.get("que") else {})})
                d -= 6.0
    return pasos


def _secciones(inv: dict, vista: str, dur: float) -> list[dict]:
    vw, vh = float(inv.get("vw") or 1440), float(inv.get("vh") or 900)
    url = inv.get("url") or ""
    opciones = [t for t in inv.get("tabs") or [] if not t.get("sel_activo") and _seguro(t, url)]
    ligas = [a for a in inv.get("nav") or [] if _seguro(a, url)]
    pasos = []
    for o in (opciones or ligas)[:3]:
        if G.duracion(pasos) + 2.4 > dur - 0.8:
            break
        acc = "click" if opciones else "navegar"
        pasos.append({"accion": acc, "objetivo": _ob(o, vw, vh), "dur": 0.8,
                      "nota": f"abre «{texto_seguro(o.get('t'), 30)}»"})
        pasos.append({"accion": "esperar", "seg": 1.4})
    return pasos


def _lista(inv: dict, vista: str, dur: float) -> list[dict]:
    vw, vh = float(inv.get("vw") or 1440), float(inv.get("vh") or 900)
    pasos = []
    if vista == "escritorio":
        for o in (inv.get("tarjetas") or [])[:3]:
            pasos.append({"accion": "hover", "objetivo": _ob(o, vw, vh), "dur": 0.8})
            pasos.append({"accion": "esperar", "seg": 0.4})
    sc = inv.get("scroller")
    if sc:
        pasos.append({"accion": "scroll", "pantallas": 0.7, "en": sc["sel"], "dur": 1.3})
        pasos.append({"accion": "esperar", "seg": 0.6})
    return pasos


def automatico(inv: dict, vista: str, dur: float) -> tuple[list[dict], str]:
    """Guion automático para la página: (pasos, origen) con origen auto:lienzo | auto:formulario | auto:pagina |
    auto:secciones | auto:lista. Los pasos pueden traer «hasta_y» (scroll a una altura del documento) y «lienzo»
    (el clic o trazo debe caer en el lienzo): solo los usa el grabador."""
    dur = max(2.0, min(G.DUR_MAX, float(dur)))
    vh = float(inv.get("vh") or 900)
    if inv.get("lienzo"):
        p = _lienzo(inv, vista, dur)
        if p:
            return p, "auto:lienzo"
    partes, origen = [], []
    inicio = {"accion": "esperar", "seg": 0.5, "nota": f"inicio «{texto_seguro(inv.get('h1') or inv.get('titulo'), 50)}»"
              if (inv.get("h1") or inv.get("titulo")) else "inicio"}
    larga = float(inv.get("alto") or 0) > vh * 1.3
    form = _formulario(inv, vista, presupuesto=dur * (0.4 if larga else 0.6))
    if form:
        partes += [inicio] + form + [{"accion": "esperar", "seg": 0.4}]
        origen.append("formulario")
    resto = dur - G.duracion(partes)
    if larga and resto > 2:
        lp = landing(inv, vista, resto)
        if form and lp and lp[0]["accion"] == "esperar":
            lp[0]["seg"] = min(lp[0]["seg"], 0.3)
        partes += lp
        origen.append("pagina")
    elif resto > 2.5:
        sec = _secciones(inv, vista, resto)
        if sec:
            partes += ([] if form else [inicio]) + sec
            origen.append("secciones")
        else:
            li = _lista(inv, vista, resto)
            if li:
                partes += ([] if form else [inicio]) + li
                origen.append("lista")
    if not partes:
        partes = landing(inv, vista, dur)
        origen.append("pagina")
    falta = dur - G.duracion(partes)
    if falta > 0.05:
        partes.append({"accion": "esperar", "seg": round(min(6.0, falta), 3)})
    return partes, "auto:" + "+".join(origen)
