// Actor "forma": rect | circulo | estrella | linea | trazo (d SVG). `progreso` (0-1) o `dibujar: {desde, dur, ease}`
// dibuja el contorno parcialmente (efecto "se va trazando").
import { parsearD, medir } from "../core/ruta.js";
import { ease } from "../core/ease.js";

export const tipo = "forma";

function contorno(p) {
  const f = p.forma || "rect";
  if (f === "rect") {
    const w = p.ancho ?? 200, h = p.alto ?? 200;
    return [[[0, 0], [w, 0], [w, h], [0, h], [0, 0]]];
  }
  if (f === "circulo") {
    const r = p.radio ?? 100, ry = p.radio_y ?? r, n = 96, out = [];
    for (let i = 0; i <= n; i++) { const a = -Math.PI / 2 + (i / n) * Math.PI * 2; out.push([r + r * Math.cos(a), ry + ry * Math.sin(a)]); }
    return [out];
  }
  if (f === "estrella") {
    const r = p.radio ?? 100, ri = p.radio_interior ?? r * 0.45, n = p.puntas ?? 5, out = [];
    for (let i = 0; i <= n * 2; i++) { const a = -Math.PI / 2 + (i / (n * 2)) * Math.PI * 2, rr = i % 2 ? ri : r; out.push([r + rr * Math.cos(a), r + rr * Math.sin(a)]); }
    return [out];
  }
  if (f === "linea") return [[[0, 0], [p.x2 ?? 300, p.y2 ?? 0]]];
  if (f === "trazo") return parsearD(p.d || "M0 0 L100 0");
  return [[[0, 0]]];
}

export async function cargar(params) {
  const subs = contorno(params);
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const s of subs) for (const [x, y] of s) { x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x); y1 = Math.max(y1, y); }
  const g = (params.grosor ?? (params.borde ? 6 : 0)) / 2;
  const med = subs.map(medir);
  return { subs, med, largo: med.reduce((a, m) => a + m.largo, 0), caja: { x: x0 - g, y: y0 - g, w: x1 - x0 + 2 * g, h: y1 - y0 + 2 * g } };
}

export function limites(t, e) { return e.datos.caja; }

function progreso(p, t) {
  if (p.dibujar) {
    const d = p.dibujar;
    return ease(d.ease || "suave", (t - (d.desde ?? 0)) / (d.dur ?? 1));
  }
  return p.progreso ?? 1;
}

export function dibujar(ctx, t, e) {
  const p = e.params, d = e.datos, pr = progreso(p, t);
  const f = p.forma || "rect";
  ctx.lineJoin = "round"; ctx.lineCap = "round";
  const camino = (hasta) => {
    ctx.beginPath();
    let resto = hasta;
    for (let k = 0; k < d.subs.length && resto > 0; k++) {
      const s = d.subs[k], m = d.med[k];
      ctx.moveTo(s[0][0], s[0][1]);
      if (resto >= m.largo) { for (let i = 1; i < s.length; i++) ctx.lineTo(s[i][0], s[i][1]); resto -= m.largo; continue; }
      const q = m.en(resto);
      for (let i = 1; i <= q.i; i++) ctx.lineTo(s[i][0], s[i][1]);
      ctx.lineTo(q.x, q.y);
      resto = 0;
    }
  };
  const rellenar = p.relleno && pr >= 1 && f !== "linea";
  if (rellenar) {
    if (f === "rect" && p.esquinas && ctx.roundRect) { ctx.beginPath(); ctx.roundRect(0, 0, p.ancho ?? 200, p.alto ?? 200, p.esquinas); }
    else if (f === "trazo" && typeof Path2D !== "undefined") { ctx.fillStyle = p.relleno; ctx.fill(new Path2D(p.d)); }
    else camino(d.largo);
    if (f !== "trazo") { ctx.fillStyle = p.relleno; ctx.fill(); }
  } else if (p.relleno && p.relleno_gradual && pr > 0) {
    ctx.save(); ctx.globalAlpha *= pr; camino(d.largo); ctx.fillStyle = p.relleno; ctx.fill(); ctx.restore();
  }
  const grosor = p.grosor ?? (p.borde || f === "linea" || f === "trazo" ? 6 : 0);
  if (grosor > 0 && pr > 0) {
    camino(d.largo * Math.min(1, pr));
    ctx.strokeStyle = p.borde || p.color || "#FFFFFF";
    ctx.lineWidth = grosor;
    ctx.stroke();
  }
}
