// Ilustración vectorial: figuras con sombreado automático pintadas una vez en un atlas y animadas como marionetas en la GPU.
// El mismo formato declarativo lo usan la biblioteca de elementos y los dibujos que inventa la IA.
const TRAZOS = {                                   // cómo se dibuja todo según el estilo del video
  suave: { modo: "suave", linea: 0, grano: 0.05 }, tinta: { modo: "tinta", linea: 7, grano: 0 }, papel: { modo: "papel", linea: 0, grano: 0.1 },
  plano: { modo: "plano", linea: 0, grano: 0 }, linea: { modo: "linea", linea: 3.4, grano: 0 }, neon: { modo: "neon", linea: 5, grano: 0 },
};
const BASEC = { blanco: [0.99, 0.005, 90], negro: [0.16, 0.01, 280], crema: [0.95, 0.04, 88], rojo: [0.6, 0.21, 27], naranja: [0.73, 0.17, 55], amarillo: [0.87, 0.17, 92], verde: [0.66, 0.15, 150], azul: [0.6, 0.17, 255], celeste: [0.82, 0.09, 225], morado: [0.52, 0.2, 300], rosa: [0.76, 0.14, 0], cafe: [0.42, 0.07, 55], madera: [0.6, 0.09, 62], gris: [0.7, 0.01, 260], acero: [0.8, 0.015, 250], oro: [0.82, 0.14, 85], piel1: [0.9, 0.045, 65], piel2: [0.83, 0.065, 62], piel3: [0.74, 0.085, 58], piel4: [0.62, 0.085, 55], piel5: [0.5, 0.075, 50], piel6: [0.38, 0.055, 48], hoja: [0.6, 0.13, 142], pasto: [0.68, 0.14, 130], ladrillo: [0.56, 0.12, 38], noche: [0.25, 0.06, 275], espuma: [0.94, 0.035, 75], latte: [0.72, 0.08, 65] };
class Pintor {                                     // colores con nombre, ambiente y trazo de una escena
  constructor(P, trazo, amb) { this.P = P; this.T = TRAZOS[trazo] || TRAZOS.suave; this.amb = amb || null; this.cache = {}; }
  ok3(n) {
    if (n[0] === "#") return aOk(hex(n)); const P = this.P;
    if (n === "marca") return [lim(P.L, 0.42, 0.78), P.K, P.h]; if (n === "marca2") return [lim(P.L2, 0.5, 0.86), P.K2, P.h2]; if (n === "tinta") return [0.22, min(0.06, P.K * 0.4 + 0.02), P.h]; if (n === "papel") return [0.965, 0.02, 85];
    return BASEC[n] || BASEC.gris;
  }
  c(s) {                                           // "marca", "marca+2" (más claro), "rojo-1", "#hex", con alfa "marca/0.5"
    if (Array.isArray(s)) return s; s = String(s || "gris"); let k = this.cache[s]; if (k) return k;
    const m = /^(#?[a-z0-9]+?)([+-]\d+)?(?:\/([\d.]+))?$/i.exec(s); let [L, K, h] = this.ok3(m ? m[1] : "gris"); const d = m && m[2] ? +m[2] : 0; L = lim(L + d * 0.07, 0.03, 0.995); if (d > 2) K *= 0.75;
    k = ok(L, K, h); if (this.amb && !(m && m[1][0] === "!")) { const [c, q] = this.amb; k = [...mzC(k, [k[0] * c[0], k[1] * c[1], k[2] * c[2]], q).slice(0, 3)]; } k[3] = m && m[3] ? +m[3] : 1; return (this.cache[s] = k);
  }
  css(s, a = 1) { const c = this.c(s); return `rgba(${Math.round(c[0] * 255)},${Math.round(c[1] * 255)},${Math.round(c[2] * 255)},${(c[3] ?? 1) * a})`; }
}
const GRANO = (() => { let c = null; return () => { if (!c) { c = document.createElement("canvas"); c.width = c.height = 128; const g = c.getContext("2d"), d = g.createImageData(128, 128); for (let i = 0; i < 128 * 128; i++) { const v = hash(i, 77) > 0.5 ? 255 : 0; d.data[i * 4] = d.data[i * 4 + 1] = d.data[i * 4 + 2] = v; d.data[i * 4 + 3] = hash(i, 78) * 70; } g.putImageData(d, 0, 0); } return c; }; })();
const opF = (f) => { const u = f[f.length - 1]; return u && typeof u === "object" && !Array.isArray(u) ? u : VACIO; };
// caja de una figura (control de curvas incluido: siempre cubre)
function cajaFig(f) {
  const o = opF(f), [k, ...a] = f, m = (o.g || 0) / 2 + 2; let b;
  if (k === "rect") b = [a[0] - a[2] / 2, a[1] - a[3] / 2, a[0] + a[2] / 2, a[1] + a[3] / 2]; else if (k === "elipse") b = [a[0] - a[2], a[1] - a[3], a[0] + a[2], a[1] + a[3]]; else if (k === "circulo" || k === "estrella") b = [a[0] - a[2], a[1] - a[2], a[0] + a[2], a[1] + a[2]];
  else if (k === "raya") { const g = (a[4] || 8) / 2; b = [min(a[0], a[2]) - g, min(a[1], a[3]) - g, max(a[0], a[2]) + g, max(a[1], a[3]) + g]; } else if (k === "arco") b = [a[0] - a[2] - a[5] / 2, a[1] - a[2] - a[5] / 2, a[0] + a[2] + a[5] / 2, a[1] + a[2] + a[5] / 2];
  else if (k === "poligono" || k === "linea" || k === "curva") { const x = a[0].filter((_, i) => i % 2 === 0), y = a[0].filter((_, i) => i % 2), w = k === "poligono" ? 0 : (a[1] || 4) / 2; b = [min(...x) - w, min(...y) - w, max(...x) + w, max(...y) + w]; }
  else if (k === "ruta") { const n = (a[0].match(/-?\d*\.?\d+/g) || [0, 0]).map(Number), x = [], y = []; let px = 0; n.forEach((v, i) => (i % 2 ? y.push(v) : x.push(v))); void px; b = [min(...x), min(...y), max(...x), max(...y)]; }
  else if (k === "texto") { const t = a[3] || 40, w = String(a[0]).length * t * 0.72; b = [a[1] - w / 2, a[2] - t * 0.8, a[1] + w / 2, a[2] + t * 0.8]; } else b = [-50, -50, 50, 50];
  if (o.rot) { const cx = (b[0] + b[2]) / 2, cy = (b[1] + b[3]) / 2, r = Math.hypot(b[2] - b[0], b[3] - b[1]) / 2; b = [cx - r, cy - r, cx + r, cy + r]; }
  const bl = (o.blur || 0) * 2; return [b[0] - m - bl, b[1] - m - bl, b[2] + m + bl, b[3] + m + bl];
}
function caminoFig(f) {
  const o = opF(f), [k, ...a] = f, P = new Path2D();
  if (k === "rect") { const r = o.r ?? 0; if (r) P.roundRect(a[0] - a[2] / 2, a[1] - a[3] / 2, a[2], a[3], Array.isArray(r) ? r : min(r, a[2] / 2, a[3] / 2)); else P.rect(a[0] - a[2] / 2, a[1] - a[3] / 2, a[2], a[3]); }
  else if (k === "elipse") P.ellipse(a[0], a[1], a[2], a[3], 0, 0, TAU); else if (k === "circulo") P.arc(a[0], a[1], a[2], 0, TAU);
  else if (k === "poligono") { const q = a[0], n = q.length / 2, r = o.r || 0; for (let i = 0; i < n; i++) { const x = q[i * 2], y = q[i * 2 + 1]; if (!r) { i ? P.lineTo(x, y) : P.moveTo(x, y); continue; } const j = (i + 1) % n, x2 = q[j * 2], y2 = q[j * 2 + 1], L = Math.hypot(x2 - x, y2 - y), t = min(0.5, r / L), l = (i + n - 1) % n; void l; const ax = x + (x2 - x) * t, ay = y + (y2 - y) * t, bx = x2 - (x2 - x) * t, by = y2 - (y2 - y) * t; i ? P.quadraticCurveTo(x, y, ax, ay) : P.moveTo(ax, ay); P.lineTo(bx, by); if (i === n - 1) P.quadraticCurveTo(x2, y2, x2 + (q[(j * 2 + 2) % (2 * n)] - x2) * min(0.5, r / Math.hypot(q[(j * 2 + 2) % (2 * n)] - x2, q[(j * 2 + 3) % (2 * n)] - y2)), y2 + (q[(j * 2 + 3) % (2 * n)] - y2) * min(0.5, r / Math.hypot(q[(j * 2 + 2) % (2 * n)] - x2, q[(j * 2 + 3) % (2 * n)] - y2))); } P.closePath(); }
  else if (k === "estrella") { const n = a[3] || 5, kk = a[4] || 0.45; for (let i = 0; i < n * 2; i++) { const r = i % 2 ? a[2] * kk : a[2], g = i / n * Math.PI - Math.PI / 2; i ? P.lineTo(a[0] + cos(g) * r, a[1] + sin(g) * r) : P.moveTo(a[0] + cos(g) * r, a[1] + sin(g) * r); } P.closePath(); }
  else if (k === "ruta") P.addPath(new Path2D(a[0]));
  else if (k === "raya") { const dx = a[2] - a[0], dy = a[3] - a[1], l = Math.hypot(dx, dy) || 1, g = (a[4] || 8) / 2, nx = -dy / l * g, ny = dx / l * g, mx = a[0] + dx * 0.62, my = a[1] + dy * 0.62; P.moveTo(a[0], a[1]); P.quadraticCurveTo(mx + nx, my + ny, a[2], a[3]); P.quadraticCurveTo(mx - nx, my - ny, a[0], a[1]); P.closePath(); }
  else if (k === "linea") { const q = a[0]; for (let i = 0; i < q.length; i += 2) i ? P.lineTo(q[i], q[i + 1]) : P.moveTo(q[i], q[i + 1]); }
  else if (k === "curva") { const q = a[0], n = q.length / 2; P.moveTo(q[0], q[1]); for (let i = 0; i < n - 1; i++) { const p = (j) => [q[lim(j, 0, n - 1) * 2], q[lim(j, 0, n - 1) * 2 + 1]], [x0, y0] = p(i - 1), [x1, y1] = p(i), [x2, y2] = p(i + 1), [x3, y3] = p(i + 2); P.bezierCurveTo(x1 + (x2 - x0) / 6, y1 + (y2 - y0) / 6, x2 - (x3 - x1) / 6, y2 - (y3 - y1) / 6, x2, y2); } if (o.cerrada) P.closePath(); }
  else if (k === "arco") P.arc(a[0], a[1], a[2], a[3], a[4]);
  if (o.agujeros) for (const h of o.agujeros) P.addPath(caminoFig(h));
  return P;
}
// pinta una figura con el sombreado del trazo. k = px por unidad
function pintaFig(g, f, V, k) {
  const o0 = opF(f), o = o0.agujeros ? { ...o0, regla: "evenodd" } : o0, [tipo, ...a] = f, T = V.T, trazoF = tipo === "linea" || tipo === "arco" || (tipo === "curva" && !o.cerrada); g.save(); if (o.o !== undefined) g.globalAlpha = o.o;
  const b = cajaFig(f), cx = (b[0] + b[2]) / 2, cy = (b[1] + b[3]) / 2, tam = min(b[2] - b[0], b[3] - b[1]); if (o.recorta) g.clip(caminoFig(o.recorta)); if (o.rot) { g.translate(cx, cy); g.rotate(o.rot); g.translate(-cx, -cy); }
  if (o.blur) g.filter = `blur(${o.blur * k}px)`;
  const relleno = (c) => { if (!o.c2) return V.css(c); const an = o.ang ?? 0, R = (Math.abs(sin(an)) * (b[2] - b[0]) + Math.abs(cos(an)) * (b[3] - b[1])) / 2; if (o.radial) { const q = g.createRadialGradient(cx - tam * 0.12, cy - tam * 0.15, 0, cx, cy, max(b[2] - b[0], b[3] - b[1]) / 2); q.addColorStop(0, V.css(c)); q.addColorStop(1, V.css(o.c2)); return q; } const q = g.createLinearGradient(cx - sin(an) * R, cy - cos(an) * R, cx + sin(an) * R, cy + cos(an) * R); q.addColorStop(0, V.css(c)); q.addColorStop(1, V.css(o.c2)); return q; };
  if (tipo === "texto") { let tz = a[3] || 40; g.font = css(o.f || "bricolage", tz); if (o.w) { const an = g.measureText(a[0]).width; if (an > o.w) { tz *= o.w / an; g.font = css(o.f || "bricolage", tz); } } g.textAlign = "center"; g.textBaseline = "middle"; if (o.g) { g.lineWidth = o.g; g.lineJoin = "round"; g.strokeStyle = V.css(o.b || "tinta"); g.strokeText(a[0], a[1], a[2]); } g.fillStyle = relleno(o.c || "tinta"); g.fillText(a[0], a[1], a[2]); g.restore(); return; }
  const P = caminoFig(f); g.lineJoin = g.lineCap = "round";
  if (trazoF) {
    const w = tipo === "arco" ? a[5] : (a[1] || 4);
    if (T.modo === "tinta" && !o.sinlinea && w > 5) { g.lineWidth = w + T.linea * 1.6; g.strokeStyle = V.css("tinta"); g.stroke(P); }
    g.lineWidth = w; g.strokeStyle = T.modo === "linea" || T.modo === "neon" ? V.css(o.c || "tinta") : relleno(o.c || "tinta"); g.stroke(P);
    if (w > 12 && T.modo !== "plano" && (o.s ?? 1) > 0) { g.save(); g.translate(-w * 0.14, -w * 0.16); g.lineWidth = w * 0.34; g.strokeStyle = "rgba(255,255,255,0.22)"; g.stroke(P); g.restore(); }
    g.restore(); return;
  }
  if ((T.modo === "linea" || T.modo === "neon") && !o.solido) {
    const c = V.css(o.c || "marca"); g.fillStyle = V.css("negro", T.modo === "neon" ? 0.72 : 0.5); g.fill(P); g.globalAlpha *= 0.2; g.fillStyle = relleno(o.c || "marca"); g.fill(P); g.globalAlpha = o.o ?? 1; g.lineWidth = T.linea;
    if (T.modo === "neon") { g.shadowColor = c; g.shadowBlur = 16 * k; g.strokeStyle = c; g.stroke(P); g.shadowBlur = 0; g.lineWidth = T.linea * 0.5; g.strokeStyle = "rgba(255,255,255,.85)"; g.stroke(P); } else { const q = g.createLinearGradient(b[0], b[1], b[2], b[3]); q.addColorStop(0, V.css("oro+2")); q.addColorStop(0.5, V.css("oro")); q.addColorStop(1, V.css("oro-3")); g.strokeStyle = q; g.stroke(P); }
    g.restore(); return;
  }
  g.fillStyle = relleno(o.c || "marca"); g.fill(P, o.regla || "nonzero");
  const s = o.s ?? 1; if (s > 0 && T.modo !== "plano" && !o.blur) {
    g.save(); g.clip(P, o.regla || "nonzero"); const fuera = (dx, dy) => { const q = new Path2D(); q.rect(b[0] - 400, b[1] - 400, b[2] - b[0] + 800, b[3] - b[1] + 800); q.addPath(P, new DOMMatrix([1, 0, 0, 1, dx, dy])); return q; };
    if (T.modo === "tinta") { g.fillStyle = `rgba(25,10,40,${0.2 * s})`; g.fill(fuera(-tam * 0.1, -tam * 0.12), "evenodd"); g.fillStyle = `rgba(255,255,255,${0.3 * s})`; g.fill(fuera(tam * 0.045, tam * 0.055), "evenodd"); }
    else {
      const q = g.createLinearGradient(b[0], b[1], mz(b[0], b[2], 0.75), b[3]); q.addColorStop(0, `rgba(255,250,235,${0.3 * s})`); q.addColorStop(0.42, "rgba(255,250,235,0)"); q.addColorStop(0.5, "rgba(40,8,50,0)"); q.addColorStop(1, `rgba(40,8,50,${0.3 * s})`); g.fillStyle = q; g.fillRect(b[0], b[1], b[2] - b[0], b[3] - b[1]);
      const pr = new Path2D(); pr.rect(b[0] - 900, b[1] - 900, b[2] - b[0] + 1800, b[3] - b[1] + 1800); pr.addPath(P); g.shadowColor = `rgba(45,8,55,${0.5 * s})`; g.shadowBlur = tam * 0.16 * k; g.shadowOffsetX = -tam * 0.05 * k; g.shadowOffsetY = -tam * 0.07 * k; g.fillStyle = "#000"; g.fill(pr, "evenodd");
      g.shadowColor = `rgba(255,245,220,${0.65 * s})`; g.shadowBlur = tam * 0.05 * k + 1; g.shadowOffsetX = tam * 0.018 * k + 1; g.shadowOffsetY = tam * 0.025 * k + 1; g.fill(pr, "evenodd");
    }
    g.restore(); if (T.modo === "suave" || T.modo === "papel") { g.save(); g.globalAlpha *= 0.42 * s; g.lineWidth = 2.6; g.strokeStyle = V.css(V.c(o.c || "marca").slice(0, 3).map((v) => v * 0.42)); g.stroke(P); g.restore(); }
  }
  if (T.grano && s > 0 && tam > 26 && !o.blur) { g.save(); g.clip(P, o.regla || "nonzero"); g.globalAlpha *= T.grano * 2; g.globalCompositeOperation = "overlay"; const p = g.createPattern(GRANO(), "repeat"); p.setTransform(new DOMMatrix([1.2 / k, 0, 0, 1.2 / k, 0, 0])); g.fillStyle = p; g.fillRect(b[0], b[1], b[2] - b[0], b[3] - b[1]); g.restore(); }
  if (o.g || (T.modo === "tinta" && !o.sinlinea && tam > 10)) { g.lineWidth = o.g || T.linea; g.strokeStyle = V.css(o.b || "tinta"); g.stroke(P); }
  g.restore();
}
class Atlas {
  constructor(G) { this.G = G; this.tam = G.vista ? 2048 : 4096; this.hojas = []; this.celdas = []; }
  pide(w, h, n = 0) { w = min(this.tam, Math.ceil(w)); h = min(this.tam, Math.ceil(h)); if (n > 1) return { q: this.hojas[0], x: 0, y: 0 }; for (const q of this.hojas) { for (const f of q.filas) if (f.h >= h && f.h < h * 1.6 + 12 && f.x + w <= this.tam) { const r = { q, x: f.x, y: f.y }; f.x += w; return r; } if (q.y + h <= this.tam) { const f = { x: w, y: q.y, h }; q.filas.push(f); q.y += h; return { q, x: 0, y: f.y }; } } const c = document.createElement("canvas"); c.width = c.height = this.tam; const q = { c, g: c.getContext("2d"), filas: [], y: 0 }; this.hojas.push(q); return this.pide(w, h, n + 1); }
  // pinta un grupo de figuras y devuelve su celda {x,y,w,h (unidades), uv, hoja}
  celda(figs, V, k) {
    let b = null; for (const f of figs) { const c = cajaFig(f); b = b ? [min(b[0], c[0]), min(b[1], c[1]), max(b[2], c[2]), max(b[3], c[3])] : c; } if (!b) return null;
    const ex = (V.T.modo === "neon" ? 22 : V.T.modo === "papel" ? 16 : V.T.linea) + 3; b = [b[0] - ex, b[1] - ex, b[2] + ex, b[3] + ex]; const W = b[2] - b[0], H = b[3] - b[1]; k = min(k, (this.tam - 40) / max(W, H, 1), 2200 / max(W, H, 1)); const pad = 14, p = this.pide(W * k + pad * 2, H * k + pad * 2), g = p.q.g;
    g.save(); g.beginPath(); g.rect(p.x, p.y, Math.ceil(W * k + pad * 2), Math.ceil(H * k + pad * 2)); g.clip(); g.translate(p.x + pad - b[0] * k, p.y + pad - b[1] * k); g.scale(k, k);
    if (V.T.modo === "papel") { g.save(); g.lineJoin = "round"; g.strokeStyle = g.fillStyle = "#fbf7ee"; g.shadowColor = "rgba(40,20,10,.4)"; g.shadowBlur = 9 * k; g.shadowOffsetY = 6 * k; g.shadowOffsetX = 3 * k; for (const f of figs) if (!opF(f).blur) { const P = caminoFig(f); g.lineWidth = 16; g.stroke(P); } g.shadowColor = "transparent"; for (const f of figs) if (!opF(f).blur) { const P = caminoFig(f); g.lineWidth = 16; g.stroke(P); } g.restore(); }
    for (const f of figs) pintaFig(g, f, V, k); g.restore();
    const c = { cx: (b[0] + b[2]) / 2, cy: (b[1] + b[3]) / 2, w: W + pad * 2 / k, h: H + pad * 2 / k, q: p.q, uv: [p.x / this.tam, p.y / this.tam, (p.x + W * k + pad * 2) / this.tam, (p.y + H * k + pad * 2) / this.tam] }; return c;
  }
  sube() { for (const q of this.hojas) if (!q.t) q.t = this.G.textura(q.c); }
}
// ---- mallas 2D libres: cintas, cuerdas, brazos, vapor, líquido, tela
const VS_T = `#version 300 es
precision highp float; layout(location=0) in vec3 p; layout(location=1) in vec4 c; uniform mat4 vp; uniform vec2 jit; out vec4 v; void main(){ v=c; gl_Position=vp*vec4(p,1.); gl_Position.xy+=jit*gl_Position.w; }`;
const FS_T = `#version 300 es
precision highp float; in vec4 v; uniform float luz; out vec4 o; void main(){ o=vec4(v.rgb*v.a,v.a*(1.-luz)); }`;
Grafico.prototype.tri = function (verts, luz = 0) {   // verts: [x,y,z,r,g,b,a]*3n en coordenadas del grupo actual
  const M = this.M, n = verts.length / 7;
  if (this.seco) { let a = [9e9, 9e9, -9e9, -9e9]; for (let i = 0; i < n; i++) { const x = verts[i * 7], y = verts[i * 7 + 1]; a = [min(a[0], x), min(a[1], y), max(a[2], x), max(a[3], y)]; } this.inst(2, null, (a[0] + a[2]) / 2, (a[1] + a[3]) / 2, a[2] - a[0], a[3] - a[1], {}); return; }
  if (!n) return; this.vaciar(); const gl = this.gl, b = new Float32Array(verts.length); for (let i = 0; i < n; i++) { const j = i * 7, x = verts[j], y = verts[j + 1], z = verts[j + 2]; b[j] = M[0] * x + M[3] * y + M[6] * z + M[9]; b[j + 1] = M[1] * x + M[4] * y + M[7] * z + M[10]; b[j + 2] = M[2] * x + M[5] * y + M[8] * z + M[11]; b[j + 3] = verts[j + 3]; b[j + 4] = verts[j + 4]; b[j + 5] = verts[j + 5]; b[j + 6] = verts[j + 6] * this.alfa; }
  if (!this.vaoT) { this.vaoT = gl.createVertexArray(); this.vbT = gl.createBuffer(); gl.bindVertexArray(this.vaoT); gl.bindBuffer(gl.ARRAY_BUFFER, this.vbT); gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 28, 0); gl.enableVertexAttribArray(1); gl.vertexAttribPointer(1, 4, gl.FLOAT, false, 28, 12); }
  gl.bindVertexArray(this.vaoT); gl.bindBuffer(gl.ARRAY_BUFFER, this.vbT); gl.bufferData(gl.ARRAY_BUFFER, b, gl.STREAM_DRAW); gl.bindFramebuffer(gl.FRAMEBUFFER, this.dst.f); gl.viewport(0, 0, this.vw, this.vh); gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); gl.disable(gl.DEPTH_TEST);
  this.uni(this.prog("tri", VS_T, FS_T), { vp: this.vp, jit: this.jit, luz }); gl.drawArrays(gl.TRIANGLES, 0, n); gl.disable(gl.BLEND); gl.bindVertexArray(null);
};
// cinta: polilínea con grosor, sombreada a lo ancho y con borde suave. anc(k) grosor, c color (o fn(k)->[c,c2])
Grafico.prototype.cinta = function (pts, anc, c, { c2 = null, z = 0, luz = 0, pl = 1.2, linea = 0, cl = null, punta = true } = {}) {
  const n = pts.length; if (n < 2) return; if (linea) this.cinta(pts, (k) => (typeof anc === "function" ? anc(k) : anc) + linea * 2, cl, { z, punta });
  const v = [], fila = (i) => { const a = pts[max(0, i - 1)], b = pts[min(n - 1, i + 1)], dx = b[0] - a[0], dy = b[1] - a[1], l = Math.hypot(dx, dy) || 1, k = i / (n - 1), w = (typeof anc === "function" ? anc(k) : anc) / 2, nx = -dy / l, ny = dx / l, [x, y] = pts[i], zz = z + (pts[i][2] || 0), cc = typeof c === "function" ? c(k) : [c, c2 || c]; const q = (d, col, al) => [x + nx * d, y + ny * d, zz, col[0], col[1], col[2], (col[3] ?? 1) * al]; return [q(-w - pl, cc[0], 0), q(-w, cc[0], 1), q(0, mzC(cc[0], cc[1], 0.4), 1), q(w, cc[1], 1), q(w + pl, cc[1], 0)]; };
  let f0 = fila(0); for (let i = 1; i < n; i++) { const f1 = fila(i); for (let j = 0; j < 4; j++) v.push(...f0[j], ...f0[j + 1], ...f1[j], ...f0[j + 1], ...f1[j + 1], ...f1[j]); f0 = f1; }
  if (punta) for (const [p, q] of [[pts[0], 0], [pts[n - 1], 1]]) { const w = (typeof anc === "function" ? anc(q) : anc) / 2, cc = typeof c === "function" ? c(q) : [c, c2 || c], m = mzC(cc[0], cc[1], 0.4); for (let i = 0; i < 14; i++) { const a0 = i / 14 * TAU, a1 = (i + 1) / 14 * TAU, P = (a, r, al) => [p[0] + cos(a) * r, p[1] + sin(a) * r, z + (p[2] || 0), m[0], m[1], m[2], (m[3] ?? 1) * al]; v.push(...P(0, 0, 1), ...P(a0, w, 1), ...P(a1, w, 1), ...P(a0, w, 1), ...P(a0, w + pl, 0), ...P(a1, w, 1), ...P(a1, w, 1), ...P(a0, w + pl, 0), ...P(a1, w + pl, 0)); } }
  this.tri(v, luz);
};
const bezP = (p, n = 16) => { const r = []; for (let i = 0; i <= n; i++) { const t = i / n, u = 1 - t; if (p.length === 3) r.push([u * u * p[0][0] + 2 * u * t * p[1][0] + t * t * p[2][0], u * u * p[0][1] + 2 * u * t * p[1][1] + t * t * p[2][1]]); else r.push([u * u * u * p[0][0] + 3 * u * u * t * p[1][0] + 3 * u * t * t * p[2][0] + t * t * t * p[3][0], u * u * u * p[0][1] + 3 * u * u * t * p[1][1] + 3 * u * t * t * p[2][1] + t * t * t * p[3][1]]); } return r; };
// ---- canales de animación declarativos: lista de operaciones que se suman
function canal(ops, t, E, base = 0) {
  if (ops === undefined) return 0; if (typeof ops === "number") return ops; let v = 0; const L = Array.isArray(ops[0]) ? ops : [ops];
  for (const o of L) {
    const a = o[1] ?? 0, T = (x) => (typeof x === "string" ? E.S.cuando(x, 0) - base : x || 0);
    switch (o[0]) {
      case "osc": v += a * sin(t * TAU * (o[2] ?? 0.5) + (o[3] ?? 0)); break; case "viento": v += a * (ruido(t * (o[2] ?? 0.7), E.sem) * 0.75 + ruido(t * (o[2] ?? 0.7) * 2.6 + 5, E.sem + 3) * 0.25); break;
      case "lin": v += a * t; break; case "fijo": v += a; break; case "resorte": { const u = t - T(o[2]); v += a * (1 - res(u, o[3] ?? 2, o[4] ?? 0.4)); break; } case "golpe": v += a * 1.6 * golpe(t - T(o[2]), o[3] ?? 3, o[4] ?? 0.2); break;
      case "pulso": v += a * E.S.pulso(t, o[2] ?? 6); break; case "voz": v += a * E.S.boca(t); break; case "clave": { const K = o[1]; let r = K[0][1]; for (let i = 0; i < K.length - 1; i++) { const t0 = T(K[i][0]), t1 = T(K[i + 1][0]); if (t >= t0) r = mz(K[i][1], K[i + 1][1], C.ida2(tr(t, t0, t1))); } v += r; break; }
    }
  }
  return v;
}
// marioneta: árbol de partes ya pintadas en el atlas
class Marioneta {
  constructor(S, def, k, V) {
    this.S = S; this.V = V; this.def = def; this.ps = (def.partes || []).map((p, i) => ({ ...p, i, pos: p.pos || [0, 0], piv: p.piv || [0, 0], cel: p.fig && p.fig.length ? S.atlas.celda(p.fig, V, k) : null })); this.id = {}; for (const p of this.ps) if (p.id) this.id[p.id] = p; this.ord = this.ps.slice().sort((a, b) => (a.z || 0) - (b.z || 0) || a.i - b.i);
  }
  // E: elemento dueño; ext: {idParte:{rot,x,y,s,sx,sy,a,ry,rx}} que se suma a los canales
  dib(E, t, ext = VACIO, tinte = null) {
    const G = this.S.G, M0 = G.M, A0 = G.alfa, mem = new Map(); const mat = (p) => { let r = mem.get(p); if (r) return r; const an = p.anim || VACIO, x = ext[p.id] || VACIO, v = (q, d = 0) => d + canal(an[q], t, E) + (x[q] || 0); const par = p.de && this.id[p.de] ? mat(this.id[p.de]) : { m: M0, a: A0 }; const s = v("s", 1), sx = s * v("sx", 1) , sy = s * v("sy", 1); let m = mul(par.m, trs(p.pos[0] + v("x"), p.pos[1] + v("y"), v("pz"), v("rx"), v("ry"), (p.rot || 0) + v("rot"), sx, sy)); if (p.piv[0] || p.piv[1]) m = mul(m, trs(-p.piv[0], -p.piv[1])); r = { m, a: par.a * lim(v("a", 1) * (p.o ?? 1)) }; mem.set(p, r); return r; };
    for (const p of this.ord) { if (p.oculta && !(ext[p.id] && ext[p.id].ver)) continue; const q = mat(p); if (ext[p.id] && ext[p.id].no) continue; G.M = q.m; G.alfa = q.a; if (p.dib) p.dib(G, t, E, p); const c = p.cel; if (c) G.inst(1, c.q.t, c.cx, c.cy, c.w, c.h, { uv: c.uv, c: (ext[p.id] && ext[p.id].c) || tinte || BLANCO, c2: CERO, lod: E.lod || 0, luz: p.luz || 0 }); } G.M = M0; G.alfa = A0;
  }
}
