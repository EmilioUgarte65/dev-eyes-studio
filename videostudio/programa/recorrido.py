# -*- coding: utf-8 -*-
"""Recorrido grabado de un programa web que USA el programa, cuadro por cuadro y determinista (tecnica_teasers
§3.2, tecnica_trailer_entrevista §1.4):

1. un GUION de acciones (`guion.py`: clic, escribir letra por letra, trazos a mano, arrastrar, bajar, navegar,
   esperar, pasar el cursor, tecla) que da el usuario o la IA, o que arman las heurísticas (`heuristicas.py`:
   dibuja en un lienzo, llena formularios con datos de demo, visita secciones, recorre listas o baja una landing);
2. el reloj falso de Playwright se pausa y cada cuadro avanza EXACTAMENTE 1/30 s (`clock.run_for`); entre cuadro
   y cuadro se mandan los movimientos del mouse (4 por cuadro en los trazos: líneas suaves), las teclas y el scroll;
   las animaciones CSS/Web Animations se ponen en ese tiempo y los <video> se adelantan igual;
3. cada cuadro se toma por CDP (`Page.captureScreenshot` JPEG con `clip.scale` = densidad de salida) y va directo
   a ffmpeg por tubería → MP4 H.264 yuv420p, 30 fps CFR, medidas pares, BT.709;
4. cada acción deja su MARCA mientras pasa en `recorrido_<n>.eventos.json` (`eventos.py`, formato fijo) y lo que
   aparece en pantalla después de una acción (un panel, un menú) queda como «aparece».

En escritorio se dibuja un cursor (flecha) y en celular un dedo mientras toca; cada clic deja un anillo que se
abre. Seguridad: cada clic se revisa en la página antes de darlo (`guion.riesgo_clic`), solo se escribe en campos de
texto normales (`guion.riesgo_campo`) y solo se navega dentro del mismo sitio.

    from videostudio.programa import recorrido
    info = recorrido.grabar(page, "programa/recorridos/recorrido_1.mp4", vista="escritorio", dur=8)
    info = recorrido.grabar(page, ruta, vista="movil", guion=[{"accion": "scroll", "pantallas": 1}])
    recorrido.codificar_cuadros(lista_de_jpg, "x.mp4", fps=30)       # también sirve solo
"""
from __future__ import annotations

import base64
import json
import math
import os
import subprocess
import time

from . import trazos as T
from .seguridad import texto_seguro

FPS = 30
DUR_MAX = 20.0
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
CURSOR_SVG = ("<svg xmlns='http://www.w3.org/2000/svg' width='28' height='34' viewBox='0 0 28 34'>"
              "<path d='M2 2 L2 27 L8.5 21 L13 32 L17.5 30 L13 19.5 L22 19.5 Z' fill='#111' stroke='#fff' "
              "stroke-width='2' stroke-linejoin='round'/></svg>")

_JS_ANCLAS = r"""
() => {
  const txt = (s, n) => (s || '').replace(/\s+/g, ' ').trim().slice(0, n);
  const out = [];
  for (const el of document.querySelectorAll('h1, h2, h3, section, [class*=section i], [class*=hero i]')) {
    const r = el.getBoundingClientRect(); if (r.height < 20 || r.width < 40) continue;
    const cs = getComputedStyle(el); if (cs.visibility === 'hidden' || cs.display === 'none' || cs.position === 'fixed') continue;
    let t = /^H[1-3]$/.test(el.tagName) ? txt(el.innerText, 80) : '';
    if (!t) { const h = el.querySelector('h1, h2, h3'); t = h ? txt(h.innerText, 80) : ''; }
    out.push({y: Math.round(r.top + scrollY), t, tag: el.tagName.toLowerCase()});
    if (out.length > 300) break;
  }
  const ctas = [...document.querySelectorAll('[data-deveyes-cta]')].map(el => { const r = el.getBoundingClientRect();
    return {i: +el.getAttribute('data-deveyes-cta'), t: txt(el.innerText || el.value || el.getAttribute('aria-label'), 50),
            x: r.left + scrollX + r.width / 2, y: r.top + scrollY + r.height / 2, w: r.width, h: r.height}; })
    .filter(c => c.w > 4 && c.h > 4);
  return {anclas: out, ctas, alto: Math.max(document.documentElement.scrollHeight, document.body ? document.body.scrollHeight : 0),
          vh: innerHeight, vw: innerWidth, h1: txt((document.querySelector('h1') || {}).innerText, 80), titulo: txt(document.title, 80)};
}
"""

_JS_PREPARAR = """
() => { window.scrollTo({top: 0, left: 0, behavior: 'instant'}); window.__deveyesDoc = Math.random(); return true; }
"""

# por cuadro: scroll pedido, cursor/dedo, anillo del clic, animaciones al reloj, y lo nuevo que apareció
_JS_CUADRO = """
(a) => {
  const [cx, cy, modo, abajo, pulso, sc, svg] = a;
  const d = document.documentElement;
  if (sc) {
    if (sc[0]) { try { const el = document.querySelector(sc[0]); if (el) el.scrollTop = sc[1]; } catch (e) {} }
    else window.scrollTo({top: sc[1], left: scrollX, behavior: 'instant'});
  }
  let c = document.getElementById('__deveyes_cursor');
  if (!c && modo) { c = document.createElement('div'); c.id = '__deveyes_cursor'; c.setAttribute('aria-hidden', 'true');
    c.style.cssText = 'position:fixed;left:0;top:0;z-index:2147483647;pointer-events:none;will-change:transform;display:none';
    d.appendChild(c); }
  if (c) {
    if (modo === 'flecha') {
      if (c.dataset.m !== 'f') { c.dataset.m = 'f'; c.innerHTML = svg; c.style.width = '28px'; c.style.height = '34px';
        c.style.borderRadius = ''; c.style.background = ''; c.style.border = ''; c.style.boxShadow = ''; }
      c.style.transform = 'translate(' + (cx - 2) + 'px,' + (cy - 2) + 'px)' + (abajo ? ' scale(0.9)' : '');
      c.style.display = 'block';
    } else if (modo === 'dedo' && abajo) {
      if (c.dataset.m !== 'd') { c.dataset.m = 'd'; c.innerHTML = ''; c.style.width = '40px'; c.style.height = '40px';
        c.style.borderRadius = '50%'; c.style.background = 'rgba(30,30,30,.22)';
        c.style.border = '2px solid rgba(255,255,255,.9)'; c.style.boxShadow = '0 0 0 1px rgba(0,0,0,.2)'; }
      c.style.transform = 'translate(' + (cx - 20) + 'px,' + (cy - 20) + 'px)'; c.style.display = 'block';
    } else c.style.display = 'none';
  }
  let p = document.getElementById('__deveyes_pulso');
  if (pulso) {
    if (!p) { p = document.createElement('div'); p.id = '__deveyes_pulso'; p.setAttribute('aria-hidden', 'true');
      p.style.cssText = 'position:fixed;left:0;top:0;width:44px;height:44px;border-radius:50%;z-index:2147483646;'
        + 'pointer-events:none;border:3px solid rgba(255,255,255,.95);box-shadow:0 0 0 2px rgba(0,0,0,.3);display:none';
      d.appendChild(p); }
    const [px, py, u] = pulso;
    p.style.transform = 'translate(' + (px - 22) + 'px,' + (py - 22) + 'px) scale(' + (0.45 + u) + ')';
    p.style.opacity = String(Math.max(0, 0.85 * (1 - u))); p.style.display = 'block';
  } else if (p) p.style.display = 'none';
  if (!window.__deveyesObs && window.MutationObserver) {
    window.__deveyesNuevos = [];
    const o = new MutationObserver((ms) => { for (const m of ms) for (const n of m.addedNodes)
      if (n.nodeType === 1 && n.id !== '__deveyes_cursor' && n.id !== '__deveyes_pulso') window.__deveyesNuevos.push(n);
      if (window.__deveyesNuevos.length > 300) window.__deveyesNuevos.splice(0, 150); });
    o.observe(d, {childList: true, subtree: true}); window.__deveyesObs = o;
  }
  let nuevo = null;
  if (window.__deveyesNuevos && window.__deveyesNuevos.length) {
    const ns = window.__deveyesNuevos.splice(0); const set = new Set(ns); const vw = innerWidth, vh = innerHeight; let mejor = 0;
    for (const n of ns) {
      if (!n.isConnected) continue;
      let dentro = false; for (let q = n.parentElement; q; q = q.parentElement) if (set.has(q)) { dentro = true; break; }
      if (dentro) continue;
      const r = n.getBoundingClientRect();
      const x0 = Math.max(0, r.left), y0 = Math.max(0, r.top), x1 = Math.min(vw, r.right), y1 = Math.min(vh, r.bottom);
      const ar = (x1 - x0) * (y1 - y0);
      if (x1 <= x0 || y1 <= y0 || ar < vw * vh * 0.012 || ar > vw * vh * 0.85) continue;
      const cs = getComputedStyle(n); if (cs.visibility === 'hidden' || cs.display === 'none') continue;
      if (ar > mejor) { mejor = ar; nuevo = [x0, y0, x1 - x0, y1 - y0,
        (n.getAttribute('aria-label') || n.innerText || '').replace(/\\s+/g, ' ').trim().slice(0, 60)]; }
    }
  }
  const now = performance.now();
  for (const an of document.getAnimations()) {
    try {
      if (an.__deveyes === undefined) { an.__deveyes = now - (Number(an.currentTime) || 0); an.pause(); }
      const t = (now - an.__deveyes) * (an.playbackRate || 1);
      const fin = an.effect && an.effect.getComputedTiming ? an.effect.getComputedTiming().endTime : Infinity;
      if (isFinite(fin) && t >= fin) { an.finish(); continue; }
      an.currentTime = t;
    } catch (e) {}
  }
  for (const v of document.querySelectorAll('video')) {
    try {
      if (v.__deveyes === undefined) { v.__deveyes = {t0: now, base: v.currentTime || 0, iba: !v.paused}; v.pause(); }
      const d = v.duration;
      if (v.__deveyes.iba && isFinite(d) && d > 0) { const tt = v.__deveyes.base + (now - v.__deveyes.t0) / 1000;
        v.currentTime = v.loop ? tt % d : Math.min(tt, d - 0.05); }
    } catch (e) {}
  }
  return [scrollX, scrollY, nuevo];
}
"""

# qué hay en un punto de la pantalla (para decidir si el clic es seguro): el elemento interactivo y sus textos
JS_INSPECCIONAR = r"""
([x, y]) => {
  const e = document.elementFromPoint(x, y); if (!e) return null;
  const t = (s, n) => (s || '').replace(/\s+/g, ' ').trim().slice(0, n);
  const grande = (c) => { const r = c.getBoundingClientRect(); return r.width * r.height >= innerWidth * innerHeight * 0.25; };
  const lienzo = (e.tagName === 'CANVAS' && grande(e)) || !!e.closest('[data-deveyes-lienzo]');
  const el = e.closest('a[href], button, [role=button], [role=link], [role=menuitem], [role=tab], [role=option], '
    + '[role=checkbox], [role=switch], [role=radio], label, input, select, textarea, summary, [onclick], [contenteditable=""], '
    + '[contenteditable="true"]');
  if (!el) return {lienzo, interactivo: false, tag: e.tagName.toLowerCase(),
                   textos: [e.getAttribute('aria-label'), e.getAttribute('title'), e.id].filter(Boolean)};
  const ctrl = el.tagName === 'LABEL' ? (el.control || el.querySelector('input, button') || el) : el;
  const form = ctrl.form || (ctrl.closest ? ctrl.closest('form') : null);
  const a = el.closest('a[href]');
  const tipo = (ctrl.tagName === 'BUTTON' ? (ctrl.getAttribute('type') || (form ? 'submit' : 'button'))
                                          : (ctrl.getAttribute('type') || '')).toLowerCase();
  const cls = typeof el.className === 'string' ? el.className : '';
  return {lienzo, interactivo: true, tag: el.tagName.toLowerCase(), tipo, en_form: !!form, href: a ? a.href : '',
          descarga: !!(a && a.hasAttribute('download')),
          textos: [el.getAttribute('aria-label'), el.getAttribute('title'), t(el.innerText, 80),
                   ctrl !== el ? t(ctrl.getAttribute('aria-label'), 60) : '',
                   (ctrl.type !== 'password' && ctrl.value) ? t(String(ctrl.value), 40) : '',
                   el.getAttribute('data-testid'), el.id, t(cls, 80), ctrl.getAttribute ? ctrl.getAttribute('name') : ''].filter(Boolean)};
}
"""

# el elemento de un objetivo {selector, etiqueta, texto, punto}: su caja (px CSS de la pantalla) y su nombre
JS_RESOLVER = r"""
(o) => {
  const vw = innerWidth, vh = innerHeight;
  const vis = (el) => { if (!el || !el.getBoundingClientRect) return false; const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false; const cs = getComputedStyle(el);
    return cs.visibility !== 'hidden' && cs.display !== 'none' && parseFloat(cs.opacity || '1') > 0.05; };
  const norm = (s) => (s || '').replace(/\s+/g, ' ').trim().toLowerCase();
  let el = null;
  if (o.selector) { try { el = [...document.querySelectorAll(o.selector)].find(vis) || null; } catch (e) { el = null; } }
  if (!el && o.etiqueta) {
    const q = norm(o.etiqueta);
    const cs = [...document.querySelectorAll('[aria-label], [title], [placeholder], [data-testid]')].filter(vis);
    const at = (x) => [x.getAttribute('aria-label'), x.getAttribute('title'), x.getAttribute('placeholder')].map(norm);
    el = cs.find(x => at(x).includes(q)) || cs.find(x => at(x).some(v => v && v.startsWith(q))) || null;
  }
  if (!el && o.texto) {
    const q = norm(o.texto);
    const cs = [...document.querySelectorAll('a, button, [role=button], [role=tab], [role=link], [role=menuitem], label, '
      + 'summary, input, textarea, [aria-label], [title], [placeholder]')].filter(vis);
    const tx = (x) => [x.innerText, x.value, x.getAttribute('aria-label'), x.getAttribute('title'), x.getAttribute('placeholder')].map(norm);
    el = cs.find(x => tx(x).includes(q)) || cs.find(x => tx(x).some(v => v && v.startsWith(q))) || null;
    if (!el && document.body) {
      const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); let n;
      while ((n = w.nextNode())) { const v = norm(n.textContent);
        if (v === q || (q.length > 3 && v.includes(q))) { const p = n.parentElement; if (p && vis(p)) { el = p; break; } } }
    }
  }
  if (el) { const r = el.getBoundingClientRect();
    return {caja: [r.left, r.top, r.width, r.height], elemento: true,
            t: (el.getAttribute('aria-label') || el.getAttribute('title') || el.innerText || el.value || el.getAttribute('placeholder') || '')
               .replace(/\s+/g, ' ').trim().slice(0, 60)}; }
  if (o.punto) return {caja: [o.punto[0] * vw - 1, o.punto[1] * vh - 1, 2, 2], elemento: false, t: ''};
  return null;
}
"""

# el campo que tiene el foco (para decidir si se puede escribir)
JS_FOCO = r"""
() => { const a = document.activeElement; if (!a || a === document.body || a === document.documentElement) return null;
  const tag = a.tagName; const tipo = (a.getAttribute('type') || '').toLowerCase();
  const editable = a.isContentEditable || tag === 'TEXTAREA' || (tag === 'INPUT' && ['', 'text', 'search', 'email', 'url', 'number', 'tel'].includes(tipo));
  const r = a.getBoundingClientRect();
  return {tag: tag.toLowerCase(), tipo, editable, multilinea: a.isContentEditable || tag === 'TEXTAREA',
          autocomplete: a.getAttribute('autocomplete') || '',
          nombre: [a.name, a.id, a.getAttribute('aria-label'), a.placeholder, (a.labels && a.labels[0] && a.labels[0].innerText) || '']
                  .filter(Boolean).join(' ').slice(0, 160),
          caja: [r.left, r.top, r.width, r.height]}; }
"""

# el punto más cercano que cae sobre el lienzo (no sobre una barra o un botón)
JS_PUNTO_LIBRE = r"""
([x, y, radio]) => {
  const ok = (px, py) => { if (px < 4 || py < 4 || px > innerWidth - 4 || py > innerHeight - 4) return false;
    const e = document.elementFromPoint(px, py); if (!e) return false;
    if (e.closest('[data-deveyes-lienzo]')) return true;
    if (e.tagName !== 'CANVAS') return false; const r = e.getBoundingClientRect();
    return r.width * r.height >= innerWidth * innerHeight * 0.25; };
  if (ok(x, y)) return [x, y];
  for (let r = 10; r <= radio; r += 10) for (let k = 0; k < 16; k++) {
    const a = k * Math.PI / 8, px = x + r * Math.cos(a), py = y + r * Math.sin(a); if (ok(px, py)) return [px, py]; }
  return null;
}
"""

# quién hace scroll: la ventana o el contenedor con scroll propio (apps de una sola pantalla)
JS_SCROLL_INFO = r"""
(en) => {
  let el = null;
  if (en) { try { el = document.querySelector(en); } catch (e) { el = null; } }
  const doc = document.scrollingElement || document.documentElement;
  if (!el && doc.scrollHeight <= innerHeight + 40) {
    let s = null;
    for (const x of document.querySelectorAll('main, section, div, ul, [role=main], [role=list], [role=grid]')) {
      if (x.scrollHeight <= x.clientHeight + 40 || x.clientHeight < innerHeight * 0.3) continue;
      if (!/(auto|scroll)/.test(getComputedStyle(x).overflowY)) continue;
      const a = x.clientWidth * x.clientHeight; if (!s || a > s.a) s = {x, a}; }
    if (s) el = s.x;
  }
  if (!el) return {sel: null, y: scrollY, max: Math.max(0, doc.scrollHeight - innerHeight), alto: innerHeight,
                   caja: [0, 0, innerWidth, innerHeight]};
  let k = el.getAttribute('data-deveyes-obj');
  if (k === null) { k = 's' + Math.floor(Math.random() * 1e9); el.setAttribute('data-deveyes-obj', k); }
  const r = el.getBoundingClientRect();
  return {sel: '[data-deveyes-obj="' + k + '"]', y: el.scrollTop, max: Math.max(0, el.scrollHeight - el.clientHeight),
          alto: el.clientHeight, caja: [r.left, r.top, r.width, r.height]};
}
"""

_JS_VISIBLE = r"""
(sel) => { try { return [...document.querySelectorAll(sel)].some(el => { const r = el.getBoundingClientRect();
  const cs = getComputedStyle(el); return r.width > 1 && r.height > 1 && cs.visibility !== 'hidden' && cs.display !== 'none'; }); }
  catch (e) { return false; } }
"""


class RecorridoError(RuntimeError):
    pass


class _Fin(Exception):
    """Se llegó al tope de duración del recorrido: se dejan de ejecutar pasos."""


# ====================================================================== guion
def _suave(u: float) -> float:            # easeInOutCubic
    u = max(0.0, min(1.0, u))
    return 4 * u * u * u if u < 0.5 else 1 - (-2 * u + 2) ** 3 / 2


def _dedo(u: float) -> float:             # arranca suave y acelera, como una mano real
    u = max(0.0, min(1.0, u))
    return (u * u * (3 - 2 * u)) * 0.6 + u * 0.4


def elegir_paradas(max_scroll: float, vh: float, anclas: list[dict], n_max: int) -> list[dict]:
    """Paradas al bajar: en el título de una sección cuando lo hay, cada 0.45-1.1 pantallas."""
    cands = sorted({int(max(0, a["y"] - vh * 0.12)): a.get("t", "") for a in anclas if a.get("y", 0) > vh * 0.3}.items())
    out, cur = [], 0.0
    while len(out) < n_max and cur < max_scroll - 4:
        lo, hi, ideal = cur + vh * 0.45, cur + vh * 1.1, cur + vh * 0.85
        en_rango = [(y, t) for y, t in cands if lo <= y <= hi and y <= max_scroll + vh * 0.12]
        if en_rango:
            y, t = min(en_rango, key=lambda c: abs(c[0] - ideal) - (vh * 0.2 if c[1] else 0))
        else:
            y, t = ideal, ""
        y = min(float(y), max_scroll)
        if y - cur < vh * 0.2:
            break
        if not t:     # el título más cercano a la parte de arriba de esa pantalla
            vis = [a for a in anclas if y - vh * 0.1 <= a.get("y", 0) <= y + vh * 0.55 and a.get("t")]
            t = vis[0]["t"] if vis else ""
        out.append({"y": round(y), "t": t})
        cur = y
    return out


def planear(dur: float, medidas: dict, *, cursor: bool) -> dict:
    """Guion del recorrido: lista de tramos {t0, t1, tipo, y0, y1, c0, c1, que} con tiempos en segundos."""
    dur = max(2.0, min(DUR_MAX, float(dur)))
    vh, vw = float(medidas.get("vh") or 800), float(medidas.get("vw") or 1200)
    max_scroll = max(0.0, float(medidas.get("alto") or 0) - vh)
    anclas = medidas.get("anclas") or []
    ctas = medidas.get("ctas") or []
    h0, hf = min(1.4, dur * 0.15), min(1.0, dur * 0.1)
    n_max = max(0, int((dur - h0 - hf) / 1.7))
    paradas = elegir_paradas(max_scroll, vh, anclas, n_max) if max_scroll > vh * 0.15 else []
    inicio = texto_seguro(medidas.get("h1") or medidas.get("titulo") or "", 60)
    tramos = []
    c_ini = (vw * 0.64, vh * 0.7)

    def cta_en(y):
        vis = [c for c in ctas if y + vh * 0.08 < c["y"] < y + vh * 0.88 and 0 < c["x"] < vw]
        return min(vis, key=lambda c: c.get("i", 9)) if vis else None

    def hover(t0, t1, y, c_actual):
        """Si hay un botón visible, el cursor va hacia él (y se queda encima)."""
        c = cta_en(y) if cursor else None
        if c is None or t1 - t0 < 0.6:
            tramos.append({"t0": t0, "t1": t1, "tipo": "quieto", "y0": y, "y1": y, "c0": c_actual, "c1": c_actual})
            return c_actual, None
        destino = (c["x"] - 6, c["y"] - y - 4)
        mover = min(0.75, (t1 - t0) * 0.6)
        tramos.append({"t0": t0, "t1": t0 + mover, "tipo": "cursor", "y0": y, "y1": y, "c0": c_actual, "c1": destino,
                       "que": f"el cursor pasa por «{texto_seguro(c.get('t'), 40)}»", "cta": c.get("i"),
                       "cta_t": texto_seguro(c.get("t"), 40)})
        tramos.append({"t0": t0 + mover, "t1": t1, "tipo": "quieto", "y0": y, "y1": y, "c0": destino, "c1": destino})
        return destino, c

    fin_inicio = dur if not paradas else h0
    t_ver = min(0.4, fin_inicio * 0.3)        # un momento quieto arriba antes de mover nada
    tramos.append({"t0": 0.0, "t1": t_ver, "tipo": "quieto", "y0": 0.0, "y1": 0.0, "c0": c_ini, "c1": c_ini,
                   "que": f"inicio «{inicio}»" if inicio else "pantalla de inicio"})
    c_act, _ = hover(t_ver, fin_inicio, 0.0, c_ini)
    if not paradas:
        return {"dur": dur, "tramos": tramos, "paradas": []}
    t = h0
    slot = (dur - h0 - hf) / len(paradas)
    y = 0.0
    for k, p in enumerate(paradas):
        mover = slot * 0.62
        tramos.append({"t0": t, "t1": t + mover, "tipo": "scroll", "y0": y, "y1": float(p["y"]), "c0": c_act, "c1": c_act,
                       "que": f"baja a «{texto_seguro(p['t'], 60)}»" if p.get("t") else "sigue bajando"})
        t += mover
        y = float(p["y"])
        fin_quieto = t + (slot - mover) + (hf if k == len(paradas) - 1 else 0.0)
        c_act, _ = hover(t, fin_quieto, y, c_act)
        t = fin_quieto
    tramos[-1]["t1"] = dur
    return {"dur": dur, "tramos": tramos, "paradas": paradas}


def posicion(guion: dict, t: float) -> tuple[float, float, float]:
    """(scroll_y, cursor_x, cursor_y) en el instante t."""
    tramos = guion["tramos"]
    tr = next((x for x in tramos if x["t0"] <= t < x["t1"]), tramos[-1])
    u = (t - tr["t0"]) / max(1e-6, tr["t1"] - tr["t0"])
    if tr["tipo"] == "scroll":
        y = tr["y0"] + (tr["y1"] - tr["y0"]) * _suave(u)
    else:
        y = tr["y1"]
    (x0, y0), (x1, y1) = tr["c0"], tr["c1"]
    if tr["tipo"] == "cursor":
        k = _dedo(u)
        arco = math.sin(math.pi * min(1.0, u)) * 0.08 * math.hypot(x1 - x0, y1 - y0)
        cx = x0 + (x1 - x0) * k
        cy = y0 + (y1 - y0) * k - arco
    else:
        cx, cy = x1, y1
    return y, cx, cy


def tramos_visibles(guion: dict) -> list[dict]:
    """Tramos con texto para la nota del medio: [{t0, t1, que}] (juntando los quietos)."""
    out = []
    for tr in guion["tramos"]:
        que = tr.get("que")
        if que:
            out.append({"t0": round(tr["t0"], 2), "t1": round(tr["t1"], 2), "que": que})
        elif out:
            out[-1]["t1"] = round(tr["t1"], 2)
    return out


# ====================================================================== codificación
def _ffmpeg() -> str:
    try:
        from videostudio.engine.ffmpeg import FFMPEG
        return FFMPEG
    except Exception:  # noqa: BLE001
        import shutil
        return shutil.which("ffmpeg") or "ffmpeg"


def _ffprobe() -> str:
    try:
        from videostudio.engine.ffmpeg import FFPROBE
        return FFPROBE
    except Exception:  # noqa: BLE001
        import shutil
        return shutil.which("ffprobe") or "ffprobe"


class Codificador:
    """ffmpeg leyendo JPEG (o PNG) por la entrada estándar → MP4 H.264 yuv420p BT.709, CFR, medidas pares.

    Los cuadros se escriben desde un hilo aparte (cola de 24): el navegador captura el siguiente mientras ffmpeg
    codifica. `veryfast` con CRF 16: medido a 1170x2532, `medium` codifica a ~8 cuadros/s y frenaba la captura;
    `veryfast` va a ~55 cuadros/s con el mismo tamaño de archivo (es material fuente: el render final recodifica)."""

    def __init__(self, salida: str, fps: int = FPS, *, entrada: str = "mjpeg", crf: int = 16, preset: str = "veryfast"):
        import queue
        import threading
        from videostudio.engine import procesos
        os.makedirs(os.path.dirname(os.path.abspath(salida)) or ".", exist_ok=True)
        self.salida = salida
        self.tmp = salida + ".tmp.mp4"
        self.err = salida + ".ffmpeg.log"
        self._log = open(self.err, "wb")
        vf = ("scale=trunc(iw/2)*2:trunc(ih/2)*2:flags=lanczos:out_color_matrix=bt709:out_range=tv,format=yuv420p,"
              "setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv")
        cmd = [_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-f", "image2pipe", "-framerate", str(fps),
               "-c:v", entrada, "-i", "-", "-vf", vf, "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
               "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
               "-color_range", "tv", "-r", str(fps), "-movflags", "+faststart", "-an", self.tmp]
        self.proc = procesos.popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=self._log,
                                   creationflags=_NO_WINDOW)
        self.cuadros = 0
        self._cola = queue.Queue(maxsize=24)
        self._fallo = None
        self._hilo = threading.Thread(target=self._escribir, name="programa-ffmpeg", daemon=True)
        self._hilo.start()

    def _escribir(self):
        while True:
            datos = self._cola.get()
            if datos is None:
                return
            if self._fallo is not None:
                continue
            try:
                self.proc.stdin.write(datos)
            except (BrokenPipeError, OSError, ValueError) as e:
                self._fallo = e

    def cuadro(self, datos: bytes):
        if self._fallo is not None:
            raise RecorridoError("ffmpeg se cerró a media grabación: " + self._error())
        self._cola.put(datos)
        self.cuadros += 1

    def _error(self) -> str:
        try:
            if not self._log.closed:
                self._log.flush()
            with open(self.err, encoding="utf-8", errors="replace") as fh:
                return fh.read()[-600:]
        except OSError:
            return ""

    def cerrar(self, ok: bool = True, timeout: float = 180) -> str:
        from videostudio.engine import procesos
        if not ok:
            self._fallo = self._fallo or RuntimeError("cancelado")
            procesos.matar_arbol(self.proc.pid)
        self._cola.put(None)
        self._hilo.join(timeout)
        try:
            if self.proc.stdin:
                self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.wait(timeout)
        except subprocess.TimeoutExpired:
            procesos.matar_arbol(self.proc.pid)
        procesos.quitar(self.proc)
        self._log.close()
        msg = self._error()
        try:
            os.remove(self.err)
        except OSError:
            pass
        if not ok:
            try:
                os.remove(self.tmp)
            except OSError:
                pass
            return ""
        if self.proc.returncode != 0 or not os.path.isfile(self.tmp) or self._fallo is not None:
            raise RecorridoError("ffmpeg no pudo codificar el recorrido: " + msg)
        os.replace(self.tmp, self.salida)
        return self.salida


def codificar_cuadros(cuadros, salida: str, fps: int = FPS, *, entrada: str = "mjpeg", crf: int = 16) -> dict:
    """Lista/iterador de imágenes (bytes JPEG o PNG) → MP4. Devuelve lo que mide ffprobe."""
    cod = Codificador(salida, fps, entrada=entrada, crf=crf)
    ok = False
    try:
        for c in cuadros:
            cod.cuadro(c)
        ok = True
    finally:
        cod.cerrar(ok)
    return sondear(salida)


def sondear(ruta: str) -> dict:
    """ffprobe: {codec, pix_fmt, ancho, alto, fps, dur, cuadros}."""
    r = subprocess.run([_ffprobe(), "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                        "stream=codec_name,pix_fmt,width,height,avg_frame_rate,nb_read_packets:format=duration",
                        "-of", "json", ruta], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       creationflags=_NO_WINDOW, timeout=60)
    if r.returncode != 0:
        raise RecorridoError("ffprobe no pudo leer el video: " + r.stderr[-300:])
    d = json.loads(r.stdout or "{}")
    s = (d.get("streams") or [{}])[0]
    num, _, den = (s.get("avg_frame_rate") or "0/1").partition("/")
    fps = float(num) / float(den or 1) if float(den or 1) else 0.0
    return {"codec": s.get("codec_name"), "pix_fmt": s.get("pix_fmt"), "ancho": s.get("width"), "alto": s.get("height"),
            "fps": round(fps, 3), "dur": round(float((d.get("format") or {}).get("duration") or 0), 3),
            "cuadros": int(s.get("nb_read_packets") or 0)}


# ====================================================================== grabación
def medir(page) -> dict:
    try:
        return page.evaluate(_JS_ANCLAS) or {}
    except Exception:  # noqa: BLE001
        return {}


class _Grabador:
    """Ejecuta los pasos del guion cuadro por cuadro: entre cuadros manda mouse, teclas y scroll; cada cuadro
    avanza el reloj falso 1/fps y se captura. Deja las marcas de eventos mientras pasan."""
    SUB = 4                      # submovimientos del mouse por cuadro en trazos y arrastres

    def __init__(self, page, salida: str, *, vista: str, vw: int, vh: int, escala: float, fps: int, calidad: int,
                 reloj: bool, modo: str, n_max: int, cancelar=None, progreso=None, log=None, guardia=None):
        from .eventos import Marcas, ruta_eventos
        self.page, self.salida, self.vista = page, salida, vista
        self.vw, self.vh, self.escala, self.fps, self.calidad = vw, vh, escala, fps, calidad
        self.reloj, self.modo, self.n_max = reloj, modo, n_max
        self.cancelar, self.progreso, self.log, self.guardia = cancelar, progreso, log or (lambda m: None), guardia
        self.i, self.ms, self.falso = 0, 0, False
        self.cx, self.cy = vw * 0.62, vh * 0.68
        self.abajo, self.pulso, self.scroll_pedido = False, None, None
        ancho, alto = int(vw * escala) // 2 * 2, int(vh * escala) // 2 * 2
        self.marcas = Marcas(ruta_eventos(salida), escala=escala, ancho=ancho, alto=alto)
        self.cod = self.cdp = None
        self.primero = self.ultimo = None
        self.tramos: list[dict] = []
        self.avisos: list[str] = []
        self.hechos = 0
        self.ultimo_aparece = -9.0
        self._semillas = 0
        import random
        self.rnd = random.Random(20261109)

    # ------------------------------------------------------------------ ciclo
    def t(self) -> float:
        return self.i / self.fps

    def empezar(self):
        from .navegador import factor_clip, sesion_cdp
        # la sesión propia de la página con la emulación fijada: sin eso el primer cuadro dejaba la página a densidad
        # 1 (un <canvas> se dibujaba a 1x y se agrandaba) y sin modo celular; no se suelta al terminar (ver sesion_cdp)
        self.cdp = sesion_cdp(self.page)
        # px del video = px CSS × clip.scale × factor (la densidad, medida): se pide justo la escala de salida
        self.escala_clip = self.escala / factor_clip(self.page)
        if self.reloj:
            try:
                ahora = self.page.evaluate("() => Date.now()")
                self.page.clock.pause_at(int(ahora) + 50)
                self.falso = True
            except Exception as e:  # noqa: BLE001  (sin reloj falso: tiempo real)
                self.log(f"   recorrido sin reloj falso ({type(e).__name__})")
        self.cod = Codificador(self.salida, self.fps)

    def cerrar(self, ok: bool):
        try:
            if self.abajo:
                self.page.mouse.up()
        except Exception:  # noqa: BLE001
            pass
        try:
            if self.cod is not None:
                self.cod.cerrar(ok)
        finally:
            if self.falso:
                try:
                    self.page.clock.resume()
                except Exception:  # noqa: BLE001
                    pass

    def aviso(self, m: str):
        from .seguridad import texto_seguro
        m = texto_seguro(m, 160, comillas=False)
        self.log("   " + m)
        if m not in self.avisos:
            self.avisos.append(m)

    def _semilla(self) -> int:
        self._semillas += 1
        return 1000 + self._semillas * 7

    def _comprobar(self):
        from videostudio.engine import procesos
        procesos.comprobar()
        if self.cancelar and self.cancelar():
            raise procesos.Cancelado()

    def _esperar_doc(self):
        try:
            self.page.wait_for_load_state("domcontentloaded", timeout=15000)
        except Exception:  # noqa: BLE001  (se reintenta en el siguiente cuadro)
            pass

    def _eval(self, js, arg=None):
        """page.evaluate que aguanta una navegación a media acción (espera el documento nuevo y reintenta)."""
        for intento in range(2):
            try:
                return self.page.evaluate(js, arg)
            except Exception:  # noqa: BLE001
                self._comprobar()
                if intento:
                    return None
                self._esperar_doc()
        return None

    def _captura(self, sx, sy) -> bytes:
        clip = {"x": float(sx or 0), "y": float(sy or 0), "width": self.vw, "height": self.vh,
                "scale": getattr(self, "escala_clip", self.escala)}
        for intento in range(2):
            try:
                r = self.cdp.send("Page.captureScreenshot", {"format": "jpeg", "quality": int(self.calidad),
                                                             "optimizeForSpeed": True, "clip": clip})
                return base64.b64decode(r["data"])
            except Exception:  # noqa: BLE001
                self._comprobar()
                if intento and self.ultimo is not None:
                    return self.ultimo            # el mismo cuadro otra vez: el tiempo del video no se mueve
                if intento:
                    raise
                self._esperar_doc()
        return self.ultimo

    def cuadro(self):
        if self.i >= self.n_max:
            raise _Fin()
        self._comprobar()
        objetivo = int(round(self.i * 1000 / self.fps))
        if self.falso and objetivo > self.ms:
            self.page.clock.run_for(objetivo - self.ms)
            self.ms = objetivo
        pulso = None
        if self.pulso:
            px, py, i0 = self.pulso
            u = (self.i - i0) / (0.45 * self.fps)
            if u < 1:
                pulso = [round(px, 1), round(py, 1), round(u, 3)]
            else:
                self.pulso = None
        res = self._eval(_JS_CUADRO, [round(self.cx, 1), round(self.cy, 1), self.modo, self.abajo, pulso,
                                      self.scroll_pedido, CURSOR_SVG])
        self.scroll_pedido = None
        sx, sy, nuevo = (res if isinstance(res, list) and len(res) == 3 else [0, 0, None])
        if nuevo and self.i > 2 and self.t() - self.ultimo_aparece >= 0.6:
            if self.marcas.agregar(self.t(), "aparece", nuevo[:4], nuevo[4] if len(nuevo) > 4 else None):
                self.ultimo_aparece = self.t()
        datos = self._captura(sx, sy)
        self.cod.cuadro(datos)
        if self.primero is None:
            self.primero = datos
        self.ultimo = datos
        self.i += 1
        if self.progreso and self.i % 6 == 0:
            self.progreso(min(0.999, self.i / max(1, self.n_max)))

    def esperar(self, seg: float):
        for _ in range(max(0, int(round(seg * self.fps)))):
            self.cuadro()

    # ------------------------------------------------------------------ mouse
    def mover(self, x: float, y: float):
        x = max(0.0, min(self.vw - 1.0, float(x)))
        y = max(0.0, min(self.vh - 1.0, float(y)))
        self.page.mouse.move(x, y)
        self.cx, self.cy = x, y

    def ir_a(self, x: float, y: float, dur: float):
        """El cursor viaja como una mano (un movimiento por cuadro). En celular no hay cursor: el dedo «aparece»
        donde toca (se espera el tiempo del viaje y se mueve al final)."""
        n = max(1, int(round(dur * self.fps)))
        if self.modo != "flecha":
            self.esperar((n - 1) / self.fps)
            self.mover(x, y)
            self.cuadro()
            return
        for p in T.camino_mano((self.cx, self.cy), (x, y), n, semilla=self._semilla()):
            self.mover(*p)
            self.cuadro()

    def pulsar(self, anillo: bool = True):
        self.page.mouse.down()
        self.abajo = True
        if anillo:
            self.pulso = (self.cx, self.cy, self.i)

    def soltar(self):
        self.page.mouse.up()
        self.abajo = False

    # ------------------------------------------------------------------ objetivos
    def resolver(self, ob: dict):
        res = self._eval(JS_RESOLVER, ob)
        return res if isinstance(res, dict) and res.get("caja") else None

    def a_la_vista(self, ob: dict, res: dict) -> dict:
        """Si el elemento está fuera de la pantalla, baja (o sube) suave hasta dejarlo a media pantalla."""
        x, y, w, h = res["caja"]
        cy = y + h / 2
        if not res.get("elemento") or self.vh * 0.06 <= cy <= self.vh * 0.94:
            return res
        info = self._eval(JS_SCROLL_INFO, None)
        if not info or info.get("sel"):
            return res
        destino = max(0.0, min(float(info["max"]), float(info["y"]) + cy - self.vh * 0.45))
        if abs(destino - info["y"]) > 2:
            self.marcas.agregar(self.t(), "scroll", info["caja"])
            self._scroll_a(None, float(info["y"]), destino, 0.6)
        return self.resolver(ob) or res

    def centro(self, res: dict) -> tuple[float, float]:
        x, y, w, h = res["caja"]
        if not res.get("elemento"):
            return x + w / 2, y + h / 2
        jx = self.rnd.uniform(-1, 1) * min(4.0, w * 0.1)
        jy = self.rnd.uniform(-1, 1) * min(3.0, h * 0.1)
        return x + w / 2 + jx, y + h / 2 + jy

    @staticmethod
    def nombre(ob: dict | None, res: dict | None = None) -> str:
        from .seguridad import texto_seguro
        ob = ob or {}
        return texto_seguro((res or {}).get("t") or ob.get("etiqueta") or ob.get("texto") or ob.get("selector") or "", 40)

    def _scroll_a(self, sel, y0: float, y1: float, dur: float, mov: float = 0.85):
        n = max(1, int(round(dur * self.fps)))
        nm = max(1, int(round(n * mov)))
        for k in range(1, n + 1):
            self.scroll_pedido = [sel, round(y0 + (y1 - y0) * _suave(min(1.0, k / nm)), 2)]
            self.cuadro()

    # ------------------------------------------------------------------ pasos
    def correr(self, pasos: list[dict]):
        from videostudio.engine import procesos
        for p in pasos:
            t0 = self.t()
            try:
                hecho = getattr(self, "_p_" + p["accion"])(p)
            except (_Fin, procesos.Cancelado):
                raise
            except Exception as e:  # noqa: BLE001  (un paso que falla no tumba la grabación)
                self._comprobar()
                if self.abajo:
                    try:
                        self.soltar()
                    except Exception:  # noqa: BLE001
                        pass
                self.aviso(f"El paso «{p['accion']}» no funcionó ({type(e).__name__}).")
                hecho = False
            self._anotar(p, t0, bool(hecho))

    def _anotar(self, p: dict, t0: float, hecho: bool):
        from . import guion as G
        t1 = self.t()
        if hecho:
            self.hechos += 1
        if hecho and (p["accion"] != "esperar" or p.get("nota")) and t1 > t0:
            self.tramos.append({"t0": round(t0, 2), "t1": round(t1, 2), "que": G.describir(p)})
        elif self.tramos:
            self.tramos[-1]["t1"] = round(t1, 2)

    def _p_esperar(self, p: dict) -> bool:
        if p.get("selector"):
            limite = self.i + int(round(float(p.get("max", 3.0)) * self.fps))
            while self.i < limite:
                if self.i % 3 == 0 and self._eval(_JS_VISIBLE, p["selector"]):
                    break
                self.cuadro()
            return True
        self.esperar(float(p.get("seg", 0.6)))
        return True

    def _p_click(self, p: dict, marca: str | None = "click") -> bool:
        from . import guion as G
        dur = G.duracion_paso(p)
        ob = p["objetivo"]
        res = self.resolver(ob)
        if not res:
            self.aviso(f"No encontré «{self.nombre(ob)}» para darle clic.")
            self.esperar(min(0.3, dur))
            return False
        res = self.a_la_vista(ob, res)
        x, y = self.centro(res)
        if p.get("lienzo"):
            libre = self._eval(JS_PUNTO_LIBRE, [x, y, 160])
            if not libre:
                self.aviso("No encontré un lugar libre del lienzo para tocar.")
                return False
            x, y = libre
        motivo = G.riesgo_clic(self._eval(JS_INSPECCIONAR, [x, y]), self.page.url)
        if motivo:
            self.aviso(f"No di clic en «{self.nombre(ob, res)}»: {motivo}.")
            self.esperar(min(0.3, dur))
            return False
        mover = max(0.2, min(0.7, dur * 0.55))
        self.ir_a(x, y, mover)
        self.esperar(0.07)
        if marca:
            caja = res["caja"] if res.get("elemento") else (x - 18, y - 18, 36, 36)
            self.marcas.agregar(self.t(), marca, caja, self.nombre(ob, res) or None)
        self.pulsar()
        self.cuadro()
        self.soltar()
        if self._eval("() => window.__deveyesDoc") is None:     # documento nuevo (navegó): cookies fuera
            self._esperar_doc()
            from .capturas import limpiar
            limpiar(self.page)
            self._eval(_JS_PREPARAR)
        self.esperar(max(0.0, dur - mover - 0.07 - 1 / self.fps))
        return True

    def _p_hover(self, p: dict) -> bool:
        from . import guion as G
        dur = G.duracion_paso(p)
        res = self.resolver(p["objetivo"])
        if not res:
            self.aviso(f"No encontré «{self.nombre(p['objetivo'])}» para pasar el cursor.")
            self.esperar(min(0.3, dur))
            return False
        res = self.a_la_vista(p["objetivo"], res)
        x, y = self.centro(res)
        mover = max(0.2, min(0.8, dur * 0.7))
        self.ir_a(x, y, mover)
        self.esperar(dur - mover)
        return True

    def _p_navegar(self, p: dict) -> bool:
        import urllib.parse
        from . import guion as G
        from .capturas import _RIESGO, esperar_carga, limpiar
        from .seguridad import UrlNoPermitida, mismo_origen, validar_url
        if p.get("objetivo"):
            return self._p_click(p, marca="navegar")
        dur = G.duracion_paso(p)
        actual = self.page.url
        try:
            url = validar_url(urllib.parse.urljoin(actual, p["url"]), guardia=self.guardia)
        except UrlNoPermitida as e:
            self.aviso(f"No navegué a esa liga: {e}")
            return False
        if not mismo_origen(url, actual):
            self.aviso("Solo navego dentro del mismo sitio.")
            return False
        partes = urllib.parse.urlsplit(url)
        if _RIESGO.search(partes.path or "") or _RIESGO.search(partes.query or ""):
            self.aviso("No abro ligas de salir, borrar, pagar o cuenta.")
            return False
        self.marcas.agregar(self.t(), "navegar", (0, 0, self.vw, self.vh), partes.path or "/")
        self.page.goto(url, wait_until="domcontentloaded", timeout=20000)
        esperar_carga(self.page, 8000)
        limpiar(self.page)
        self._eval(_JS_PREPARAR)
        self.esperar(dur)
        return True

    def _p_escribir(self, p: dict) -> bool:
        from . import guion as G
        if p.get("objetivo"):
            paso = {"accion": "click", "objetivo": p["objetivo"], "dur": 0.7}
            if p.get("lienzo"):
                paso["lienzo"] = True
            if not self._p_click(paso, marca=None):
                return False
        info = self._eval(JS_FOCO)
        motivo = G.riesgo_campo(info)
        texto = p["texto"]
        if motivo:
            self.aviso(f"No escribí «{texto}»: {motivo}.")
            return False
        ev = self.marcas.agregar(self.t(), "escribir", info["caja"], texto)
        cps = float(p.get("cps") or G.CPS_DEFECTO)
        tiempos, t = [], 0.0
        for _ in texto:
            t += self.rnd.uniform(0.65, 1.35) / cps
            tiempos.append(t)
        k, t_ini = 0, self.t()
        while k < len(texto):
            ahora = self.t() - t_ini + 1 / self.fps
            while k < len(texto) and tiempos[k] <= ahora:
                self.page.keyboard.type(texto[k])
                k += 1
            self.cuadro()
        fin = self._eval(JS_FOCO)                     # el campo pudo crecer al escribir: la marca lo abarca
        if fin and fin.get("caja"):
            self.marcas.ampliar(ev, fin["caja"])
        self.esperar(0.25)
        return True

    def _p_tecla(self, p: dict) -> bool:
        from . import guion as G
        tecla = p["tecla"]
        if tecla == "Enter":
            motivo = G.riesgo_campo(self._eval(JS_FOCO), "Enter")
            if motivo:
                self.aviso(f"No di Enter: {motivo}.")
                return False
        self.page.keyboard.press(tecla)
        self.esperar(G.duracion_paso(p))
        return True

    def _p_trazo(self, p: dict) -> bool:
        from . import guion as G
        vw, vh = self.vw, self.vh
        caja = None
        if p.get("caja"):
            fx, fy, fw, fh = p["caja"]
            caja = (fx * vw, fy * vh, fw * vw, fh * vh)
        puntos = [(a * vw, b * vh) for a, b in p.get("puntos") or []]
        golpes = T.forma(p["forma"], caja or (0, 0, vw, vh), modo=p.get("modo", "contorno"), texto=p.get("texto", ""),
                         puntos=puntos, semilla=self._semilla())
        golpes = [g for g in golpes if len(g) >= 2]
        if not golpes:
            self.aviso("El trazo quedó vacío.")
            return False
        x0, y0 = golpes[0][0]
        info = self._eval(JS_INSPECCIONAR, [x0, y0])
        if p.get("lienzo") or (info or {}).get("lienzo"):
            libre = self._eval(JS_PUNTO_LIBRE, [x0, y0, 160])
            if not libre:
                self.aviso("No encontré un lugar libre del lienzo para dibujar.")
                return False
            dx, dy = libre[0] - x0, libre[1] - y0
            if abs(dx) > 0.5 or abs(dy) > 0.5:
                golpes = [[(x + dx, y + dy) for x, y in g] for g in golpes]
        else:
            motivo = G.riesgo_clic(info, self.page.url)
            if motivo:
                self.aviso(f"No dibujé ahí: {motivo}.")
                return False
        dur = G.duracion_paso(p)
        llegar = min(0.35, dur * 0.25)
        self.ir_a(*golpes[0][0], llegar)
        cx, cy, cw, ch = T.caja_de(golpes)
        nombre = {"rect": "rectángulo", "elipse": "círculo", "flecha": "flecha", "linea": "línea",
                  "palabra": p.get("texto") or "palabra", "libre": "dibujo"}[p["forma"]]
        self.marcas.agregar(self.t(), "trazo", (cx - 6, cy - 6, cw + 12, ch + 12), nombre)
        for movs in T.muestrear(golpes, max(0.2, dur - llegar), self.fps, sub=self.SUB):
            for x, y, _abajo, ev in movs:
                self.mover(x, y)
                if ev == "baja" and not self.abajo:
                    self.pulsar(anillo=False)
                elif ev == "sube" and self.abajo:
                    self.soltar()
            self.cuadro()
        if self.abajo:
            self.soltar()
        return True

    def _p_arrastrar(self, p: dict) -> bool:
        from . import guion as G
        a, b = self.resolver(p["desde"]), self.resolver(p["hasta"])
        if not a or not b:
            self.aviso("No encontré qué arrastrar o a dónde.")
            return False
        a = self.a_la_vista(p["desde"], a)
        b = self.resolver(p["hasta"]) or b
        (xa, ya), (xb, yb) = self.centro(a), self.centro(b)
        for x, y in ((xa, ya), (xb, yb)):
            info = self._eval(JS_INSPECCIONAR, [x, y])
            motivo = None if (info or {}).get("lienzo") else G.riesgo_clic(info, self.page.url)
            if motivo:
                self.aviso(f"No arrastré: {motivo}.")
                return False
        dur = G.duracion_paso(p)
        llegar = min(0.4, dur * 0.3)
        self.ir_a(xa, ya, llegar)
        ux0, uy0 = min(a["caja"][0], b["caja"][0]), min(a["caja"][1], b["caja"][1])
        ux1 = max(a["caja"][0] + a["caja"][2], b["caja"][0] + b["caja"][2])
        uy1 = max(a["caja"][1] + a["caja"][3], b["caja"][1] + b["caja"][3])
        self.marcas.agregar(self.t(), "arrastrar", (ux0, uy0, ux1 - ux0, uy1 - uy0), self.nombre(p["desde"], a) or None)
        self.pulsar(anillo=False)
        self.esperar(0.1)
        n = max(2, int(round((dur - llegar - 0.25) * self.fps)))
        camino = T.camino_mano((xa, ya), (xb, yb), n * self.SUB, semilla=self._semilla())
        for k in range(n):
            for x, y in camino[k * self.SUB:(k + 1) * self.SUB]:
                self.mover(x, y)
            self.cuadro()
        self.esperar(0.08)
        self.soltar()
        self.esperar(0.07)
        return True

    def _p_scroll(self, p: dict) -> bool:
        from . import guion as G
        dur = G.duracion_paso(p)
        info = self._eval(JS_SCROLL_INFO, p.get("en"))
        if not info:
            self.esperar(dur)
            return False
        y0, mx = float(info["y"]), float(info["max"])
        if p.get("hasta_y") is not None:
            y1 = float(p["hasta_y"])
        elif p.get("dy") is not None:
            y1 = y0 + float(p["dy"])
        elif p.get("pantallas") is not None:
            y1 = y0 + float(p["pantallas"]) * float(info["alto"])
        else:
            res = self.resolver(p["hasta"])
            if not res:
                self.aviso(f"No encontré «{self.nombre(p['hasta'])}» para bajar hasta ahí.")
                self.esperar(min(0.3, dur))
                return False
            y1 = y0 + (res["caja"][1] - info["caja"][1]) - float(info["alto"]) * 0.12
        y1 = max(0.0, min(mx, y1))
        if abs(y1 - y0) < 2:
            self.esperar(dur)
            return False
        self.marcas.agregar(self.t(), "scroll", info["caja"], p.get("nota"))
        self._scroll_a(info.get("sel"), y0, y1, dur)
        return True


def grabar(page, salida: str, *, vista: str, dur: float = 10.0, fps: int = FPS, cursor: bool | None = None,
           ancho_salida: int | None = None, reloj: bool = True, calidad: int = 90, cancelar=None, progreso=None,
           log=None, guion: list[dict] | None = None, usar: bool = True, guardia=None,
           salud_pagina: dict | None = None, errores: dict | None = None) -> dict:
    """Graba el recorrido de la página ya abierta (arriba del todo) ejecutando `guion` (pasos ya validados con
    `guion.normalizar`) o, sin guion, el que arman las heurísticas (`usar=True`) o el recorrido de solo bajar
    (`usar=False`). Devuelve {ruta, dur, fps, ancho, alto, codec, pix_fmt, vista, tramos, cuadros, segundos,
    reloj_falso, eventos, n_eventos, guion, pasos, guion_usado, avisos, cambio_visual, salud}."""
    from . import guion as G
    from . import heuristicas as H
    from . import salud as S
    t_ini = time.perf_counter()
    log = log or (lambda m: None)
    try:
        page.evaluate(_JS_PREPARAR)
    except Exception:  # noqa: BLE001
        pass
    m = medir(page)
    vw, vh = int(m.get("vw") or page.viewport_size["width"]), int(m.get("vh") or page.viewport_size["height"])
    cursor = (vista == "escritorio") if cursor is None else cursor
    if guion:
        pasos, origen = [dict(p) for p in guion], "dado"
    else:
        inv = H.inventario(page) if usar else {"vw": vw, "vh": vh}
        inv["medidas"] = m
        pasos, origen = H.automatico(inv, vista, dur) if usar else (H.landing(inv, vista, dur), "auto:pagina")
    # largo del video: lo pedido o lo que dura el guion dado (+0.4 s para ver el final); el tope duro es +3 s por si
    # algún paso se alarga (bajar hasta un elemento, esperar un selector)
    dur_total = max(2.0, min(G.DUR_MAX, max(float(dur), G.duracion(pasos) + (0.4 if origen == "dado" else 0.0))))
    dsf = float(page.evaluate("() => devicePixelRatio") or 1)
    escala = (ancho_salida / vw) if ancho_salida else dsf
    escala = min(escala, dsf)                 # nunca más que la densidad real (se vería borroso)
    errores_ini = (errores or {}).get("js", 0)
    g = _Grabador(page, salida, vista=vista, vw=vw, vh=vh, escala=escala, fps=fps, calidad=calidad, reloj=reloj,
                  modo="flecha" if cursor else "dedo", n_max=int(round(min(G.DUR_MAX, dur_total + 3.0) * fps)),
                  cancelar=cancelar, progreso=progreso, log=log, guardia=guardia)
    log(f"   guion {origen}: {len(pasos)} pasos, ~{G.duracion(pasos):.1f} s")
    ok = False
    try:
        g.empezar()
        try:
            g.correr(pasos)
            while g.i < int(round(dur_total * fps)):
                g.cuadro()
        except _Fin:
            if g.hechos < len(pasos):
                g.aviso(f"El recorrido llegó a su tope ({g.n_max / fps:.0f} s): no hice los últimos pasos.")
        ok = True
    finally:
        g.cerrar(ok)
    info = sondear(salida)
    cambio = S.cambio(g.primero, g.ultimo) if g.primero and g.ultimo else 0.0
    errores_js = max(0, (errores or {}).get("js", 0) - errores_ini)
    return {"ruta": salida, "dur": info["dur"], "fps": info["fps"], "ancho": info["ancho"], "alto": info["alto"],
            "codec": info["codec"], "pix_fmt": info["pix_fmt"], "vista": vista, "tramos": g.tramos,
            "cuadros": info["cuadros"], "segundos": round(time.perf_counter() - t_ini, 1), "reloj_falso": g.falso,
            "eventos": g.marcas.ruta, "n_eventos": len(g.marcas.eventos), "guion": origen, "pasos": g.hechos,
            "guion_usado": pasos, "avisos": g.avisos[:6], "cambio_visual": cambio,
            "salud": S.de_recorrido(salud_pagina, g.primero, g.ultimo, errores_js)}
