// Actor "corazones": corazones que suben flotando (estilo suave o pixel 8-bit), en forma cerrada por índice
// (determinista: el mismo t da los mismos corazones, aunque se salte hacia atrás).
//
// params: desde, hasta (s de escena), tasa (por s, 2.5), rafagas [{t, n}], area [ancho, alto] (px alrededor del
//   actor), vida (3), subida (px/s, 90), vaiven (px, 24), tamano (34), colores, pixel (false)
import { valor, hash32 } from "../core/azar.js";

export const tipo = "corazones";

export function cargar(params) { return { p: params }; }
export function limites() { return { x: 0, y: 0, w: 40, h: 40 }; }

const PX = ["0110110", "1111111", "1111111", "0111110", "0011100", "0001000"];

function corazon(ctx, s) {
  ctx.beginPath();
  ctx.moveTo(0, s * 0.3);
  ctx.bezierCurveTo(0, 0, -s * 0.5, 0, -s * 0.5, s * 0.3);
  ctx.bezierCurveTo(-s * 0.5, s * 0.6, 0, s * 0.8, 0, s);
  ctx.bezierCurveTo(0, s * 0.8, s * 0.5, s * 0.6, s * 0.5, s * 0.3);
  ctx.bezierCurveTo(s * 0.5, 0, 0, 0, 0, s * 0.3);
  ctx.closePath(); ctx.fill();
}

export function dibujar(ctx, t, e) {
  const p = e.datos.p;
  const desde = p.desde ?? (e.actor.t_in || 0), hasta = p.hasta ?? e.actor.t_out ?? Infinity;
  const vida = p.vida ?? 3, tasa = p.tasa ?? 2.5, area = p.area || [400, 120];
  const cols = p.colores || ["#E0245E", "#FF5C8A", "#FF9EB8", "#FFFFFF"];
  const sem = hash32(e.escena.semilla, e.actor.id);
  const lista = [];
  if (tasa > 0) {
    const a = Math.max(0, Math.floor((t - vida - desde) * tasa)), b = Math.floor((Math.min(t, hasta) - desde) * tasa);
    for (let i = a; i <= b; i++) lista.push([desde + i / tasa, i]);
  }
  (p.rafagas || []).forEach((r, k) => { if (r.t <= t && r.t > t - vida) for (let i = 0; i < (r.n ?? 12); i++) lista.push([r.t, 100000 + k * 1000 + i]); });
  if (!lista.length) return;
  const op0 = ctx.globalAlpha;
  const base = e.transformEn ? e.transformEn(t) : { x: 0, y: 0 };
  e.mundo(ctx);
  if (p.pixel) ctx.imageSmoothingEnabled = false;
  for (const [te, j] of lista) {
    const tt = t - te;
    if (tt < 0 || tt >= vida) continue;
    const R = (c) => valor(sem, j, c), u = tt / vida;
    const rafaga = j >= 100000;
    const x = base.x + (R(1) - 0.5) * area[0] + Math.sin(tt * (1.5 + R(2)) + R(3) * 6) * (p.vaiven ?? 24) + (rafaga ? (R(7) - 0.5) * 500 * Math.min(1, tt) : 0);
    const y = base.y + (R(4) - 0.5) * area[1] - tt * (p.subida ?? 90) * (0.7 + 0.6 * R(5)) - (rafaga ? 260 * Math.min(1, tt * 1.5) : 0);
    const s = (p.tamano ?? 34) * (0.6 + 0.8 * R(6)) * (u < 0.15 ? u / 0.15 : 1);
    ctx.save();
    ctx.globalAlpha = op0 * Math.min(1, (1 - u) * 2.5);
    ctx.fillStyle = cols[Math.floor(R(8) * cols.length) % cols.length];
    ctx.translate(x, y); ctx.rotate(Math.sin(tt * 2 + j) * 0.25);
    if (p.pixel) { const b = s / 7; PX.forEach((f, jj) => [...f].forEach((v, i) => { if (v === "1") ctx.fillRect(-s / 2 + i * b, jj * b, b + 0.5, b + 0.5); })); }
    else corazon(ctx, s);
    ctx.restore();
  }
}
