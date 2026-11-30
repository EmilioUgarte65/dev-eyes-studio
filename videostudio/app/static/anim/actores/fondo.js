// Actor "fondo": fondo procedural que cubre toda la escena (lo usa el compositor de escenas cuando no hay imagen).
// Se dibuja en coordenadas de ESCENA (con la cámara) con un margen extra para que el zoom no muestre bordes.
//
// params:
//   modo      "cielo" | "degradado" | "vineta"
//   cielo     "atardecer" | "noche" | "dia" | "amanecer"   (modo cielo: degradado + sol/luna + nubes + estrellas)
//   colores   ["#arriba", "#abajo", ...] (modo degradado; también sobreescribe los del cielo)
//   suelo     color del suelo (opcional; franja inferior con horizonte en `horizonte` 0-1, defecto 0.78)
//   tinte     color de la viñeta/tinte (modo vineta), fuerza 0-1 (0.45)
//   pixel     true: bandas escalonadas (look 8-bit)
import { valor } from "../core/azar.js";

export const tipo = "fondo";

const CIELOS = {
  atardecer: { colores: ["#2B1B4A", "#7A2E6B", "#E0566B", "#FF9E5E", "#FFD08A"], sol: "#FFE3A3", nubes: "rgba(255,170,150,0.55)", estrellas: 0.15, suelo: "#3A2340" },
  noche: { colores: ["#050818", "#0E1640", "#23306B"], sol: "#F4F1D8", nubes: "rgba(120,130,190,0.25)", estrellas: 1, suelo: "#0B0F24", luna: true },
  dia: { colores: ["#3E8EEA", "#7DB9F5", "#CDE8FF"], sol: "#FFF6C8", nubes: "rgba(255,255,255,0.85)", estrellas: 0, suelo: "#4E8C3A" },
  amanecer: { colores: ["#3A4C8C", "#9A7BC0", "#F4A7B9", "#FFE0B0"], sol: "#FFF1C4", nubes: "rgba(255,220,230,0.6)", estrellas: 0.05, suelo: "#44405E" },
};

export function cargar(params) { return { p: params }; }

export function limites(t, e) { return { x: 0, y: 0, w: e.escena.ancho, h: e.escena.alto }; }
export function pivoteDefecto() { return [0.5, 0.5]; }

function bandas(ctx, x, y, w, h, colores, pixel) {
  if (pixel) {
    const n = colores.length * 6;
    for (let i = 0; i < n; i++) {
      const u = i / (n - 1), k = u * (colores.length - 1), j = Math.min(colores.length - 2, Math.floor(k));
      ctx.fillStyle = mezcla(colores[j], colores[j + 1], k - j);
      ctx.fillRect(x, y + (i * h) / n, w, h / n + 1);
    }
    return;
  }
  const g = ctx.createLinearGradient(0, y, 0, y + h);
  colores.forEach((c, i) => g.addColorStop(i / Math.max(1, colores.length - 1), c));
  ctx.fillStyle = g; ctx.fillRect(x, y, w, h);
}

function rgb(hex) {
  const h = hex.replace("#", ""), n = parseInt(h.length === 3 ? h.split("").map((c) => c + c).join("") : h.slice(0, 6), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}
function mezcla(a, b, u) {
  const A = rgb(a), B = rgb(b);
  return `rgb(${A.map((v, i) => Math.round(v + (B[i] - v) * u)).join(",")})`;
}

export function dibujar(ctx, t, e) {
  const p = e.datos.p, W = e.escena.ancho, H = e.escena.alto;
  e.mundo(ctx);
  const m = 0.25, x0 = -W * m, y0 = -H * m, w = W * (1 + 2 * m), h = H * (1 + 2 * m);
  const modo = p.modo || "cielo";
  if (modo === "vineta") {
    const g = ctx.createRadialGradient(W / 2, H * 0.55, Math.min(W, H) * 0.25, W / 2, H * 0.55, Math.max(W, H) * 0.8);
    const [r, gg, b] = rgb(p.tinte || "#FF8A5C");
    g.addColorStop(0, `rgba(${r},${gg},${b},0)`);
    g.addColorStop(1, `rgba(${r},${gg},${b},${p.fuerza ?? 0.45})`);
    ctx.fillStyle = g; ctx.fillRect(x0, y0, w, h);
    return;
  }
  if (modo === "degradado") { bandas(ctx, x0, y0, w, h, p.colores || ["#1B1B3A", "#6B2E5E"], p.pixel); return; }
  const c = { ...(CIELOS[p.cielo] || CIELOS.atardecer) };
  if (p.colores) c.colores = p.colores;
  const hor = H * (p.horizonte ?? 0.78);
  bandas(ctx, x0, y0, w, hor - y0, c.colores, p.pixel);
  // estrellas (titilan)
  const ne = Math.round(140 * c.estrellas);
  for (let i = 0; i < ne; i++) {
    const sx = x0 + valor(e.escena.semilla, i, 1) * w, sy = y0 + valor(e.escena.semilla, i, 2) * (hor - y0) * 0.7;
    const a = 0.35 + 0.65 * Math.abs(Math.sin(t * (0.8 + valor(e.escena.semilla, i, 3) * 2) + i));
    ctx.fillStyle = `rgba(255,255,240,${(a * (0.4 + 0.6 * c.estrellas)).toFixed(3)})`;
    const s = 1.5 + valor(e.escena.semilla, i, 4) * 2.5;
    ctx.fillRect(sx, sy, s, s);
  }
  // sol o luna (baja muy despacio)
  const sx = W * (p.sol_x ?? 0.62), sy = hor - H * 0.1 + t * (p.baja ?? 2);
  const rs = Math.min(W, H) * (c.luna ? 0.06 : 0.11);
  const halo = ctx.createRadialGradient(sx, sy, rs * 0.5, sx, sy, rs * 4);
  halo.addColorStop(0, c.sol); halo.addColorStop(1, "rgba(255,200,150,0)");
  ctx.fillStyle = halo; ctx.fillRect(sx - rs * 4, sy - rs * 4, rs * 8, rs * 8);
  ctx.fillStyle = c.sol; ctx.beginPath(); ctx.arc(sx, sy, rs, 0, Math.PI * 2); ctx.fill();
  // nubes (se desplazan)
  ctx.fillStyle = c.nubes;
  for (let i = 0; i < 6; i++) {
    const vy = y0 + (0.15 + 0.5 * valor(e.escena.semilla, i, 7)) * (hor - y0) * 0.8;
    const vx = x0 + ((valor(e.escena.semilla, i, 8) * w + t * (8 + 10 * valor(e.escena.semilla, i, 9))) % w);
    const s = W * (0.08 + 0.08 * valor(e.escena.semilla, i, 10));
    ctx.beginPath();
    ctx.ellipse(vx, vy, s, s * 0.28, 0, 0, Math.PI * 2);
    ctx.ellipse(vx + s * 0.5, vy - s * 0.12, s * 0.6, s * 0.25, 0, 0, Math.PI * 2);
    ctx.fill();
  }
  // suelo
  ctx.fillStyle = p.suelo || c.suelo;
  ctx.fillRect(x0, hor, w, y0 + h - hor);
}
