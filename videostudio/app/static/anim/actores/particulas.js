// Actor "particulas": emisor. Cada partícula se calcula en forma CERRADA desde su nacimiento (sin estado entre
// cuadros), con azar por índice: el mismo t da exactamente las mismas partículas, aunque se salte hacia atrás.
import { valor, hash32 } from "../core/azar.js";

export const tipo = "particulas";

const PRESETS = {
  chispas: { vida: 0.7, velocidad: 900, angulo: -90, dispersion: 360, gravedad: 1400, arrastre: 1.5, tamano: 5, tasa: 0, colores: ["#FFFFFF", "#FFE27A", "#FF9A2E", "#FF4D1A"], mezcla: "lighter" },
  confeti: { vida: 3.2, velocidad: 1300, angulo: -90, dispersion: 70, gravedad: 900, arrastre: 1.6, tamano: 16, colores: ["#FFD23F", "#FF3366", "#3EC1FF", "#7CFF6B", "#B46BFF", "#FFFFFF"] },
  humo: { vida: 2.4, velocidad: 120, angulo: -90, dispersion: 50, gravedad: -40, arrastre: 0.8, tamano: 50, colores: ["#9A9AA6", "#6E6E78"], tasa: 18 },
  monedas: { vida: 2.8, velocidad: 1100, angulo: -90, dispersion: 120, gravedad: 2200, arrastre: 0, tamano: 40, rebote: 0.45, colores: ["#FFD23F"] },
  estrellas: { vida: 1.1, velocidad: 380, angulo: -90, dispersion: 360, gravedad: 300, arrastre: 1.2, tamano: 22, colores: ["#FFFFFF", "#FFF3B0", "#9BE8FF"], mezcla: "lighter" },
};

// moneda pixel art 10x10 (0 vacío, 1 borde oscuro, 2 cuerpo, 3 brillo)
const MONEDA = ["0011111100", "0122222210", "1223322221", "1232222221", "1232222221", "1232222221", "1222222231", "1222222331", "0122233210", "0011111100"];
const PAL = { 1: "#8A4B08", 2: "#FFC21F", 3: "#FFF3A6" };

export async function cargar(params, recursos) {
  const p = { ...(PRESETS[params.preset] || PRESETS.chispas), ...params };
  const d = { p, sprite: null, moneda: null };
  if (p.sprite) d.sprite = await recursos.imagen(p.sprite);
  if ((p.preset === "monedas") && !p.sprite && recursos.lienzo) {
    const cv = recursos.lienzo(10, 10), c = cv.getContext("2d");
    MONEDA.forEach((fila, y) => [...fila].forEach((v, x) => { if (v !== "0") { c.fillStyle = PAL[v]; c.fillRect(x, y, 1, 1); } }));
    d.moneda = cv;
  }
  return d;
}

export function limites() { return { x: 0, y: 0, w: 40, h: 40 }; }

/** Lista de nacimientos [{te, j}] de partículas vivas en t. */
function nacimientos(t, e, p) {
  const out = [];
  const t0 = e.actor.t_in || 0, t1 = p.hasta ?? e.actor.t_out ?? Infinity;
  const vmax = p.vida * 1.3;
  let j = 0;
  if (p.tasa > 0) {
    const ini = p.desde ?? t0, fin = Math.min(t, t1);
    const a = Math.max(0, Math.floor((t - vmax - ini) * p.tasa)), b = Math.floor((fin - ini) * p.tasa + 1e-9);
    for (let i = a; i <= b; i++) out.push({ te: ini + i / p.tasa, j: i });
    j = 1e6;
  }
  const rafagas = (p.rafagas || []).slice();
  if (p.disparos) {
    const q = p.disparos;
    for (const tb of e.escena.beats(q.desde ?? t0, Math.min(q.hasta ?? t1, t + 1e-6), q.cada ?? 1)) rafagas.push({ t: tb, n: q.n ?? 12 });
  }
  if (p.al_impacto) {
    for (const [ti, fz] of e.escena.impactos(p.al_impacto, t)) if (fz >= (p.umbral_impacto ?? 250)) rafagas.push({ t: ti, n: Math.round((p.n_impacto ?? 24) * Math.min(1.5, fz / 1200)) });
  }
  if (p.rafaga) rafagas.push({ t: p.rafaga_t ?? t0, n: p.rafaga });
  rafagas.forEach((r, k) => {
    if (r.t > t || r.t < t - vmax) return;
    for (let i = 0; i < (r.n ?? 20); i++) out.push({ te: r.t, j: j + k * 10000 + i });
  });
  const max = p.max ?? 1500;
  return out.length > max ? out.slice(out.length - max) : out;
}

/** Posición cerrada con gravedad, arrastre lineal y rebote en el suelo (sin arrastre). */
function mover(x0, y0, vx, vy, g, k, tt, suelo, rebote) {
  if (suelo === undefined || suelo === null) {
    if (k > 0) {
      const e = Math.exp(-k * tt), f = (1 - e) / k;
      return [x0 + vx * f, y0 + (vy + g / k) * f - (g / k) * tt, vx * e, (vy + g / k) * e - g / k, false];
    }
    return [x0 + vx * tt, y0 + vy * tt + 0.5 * g * tt * tt, vx, vy + g * tt, false];
  }
  let x = x0, y = y0, t = tt;
  for (let b = 0; b < 8; b++) {
    // tiempo hasta tocar el suelo: y + vy s + g s²/2 = suelo
    const A = 0.5 * g, B = vy, C = y - suelo;
    let s = Infinity;
    if (Math.abs(A) < 1e-9) { if (B > 0) s = -C / B; }
    else { const disc = B * B - 4 * A * C; if (disc >= 0) { const r = (-B + Math.sqrt(disc)) / (2 * A); if (r > 1e-6) s = r; } }
    if (s >= t) return [x + vx * t, y + vy * t + A * t * t, vx, vy + g * t, false];
    x += vx * s; y = suelo; t -= s;
    vy = -(vy + g * s) * rebote; vx *= 0.7;
    if (Math.abs(vy) < 60) { const xf = x + vx * Math.min(t, 0.3) * 0.5; return [xf, suelo, 0, 0, true]; }
  }
  return [x, suelo, 0, 0, true];
}

export function dibujar(ctx, t, e) {
  const d = e.datos, p = d.p;
  const sem = hash32(e.escena.semilla, e.actor.id, p.semilla ?? 0);
  const lista = nacimientos(t, e, p);
  if (!lista.length) return;
  const opBase = ctx.globalAlpha;
  e.mundo(ctx);
  if (p.mezcla) ctx.globalCompositeOperation = p.mezcla;
  const ang0 = p.angulo, disp = p.dispersion, area = p.area ?? 0;
  let tfCache = new Map();
  for (const { te, j } of lista) {
    const R = (c) => valor(sem, j, c);
    const vida = p.vida * (0.7 + 0.6 * R(0));
    const tt = t - te;
    if (tt < 0 || tt >= vida) continue;
    const u = tt / vida;
    let tf = tfCache.get(te);
    if (!tf) { tf = e.transformEn(te); tfCache.set(te, tf); }
    const a = ((ang0 + (R(1) - 0.5) * disp) * Math.PI) / 180;
    const v = p.velocidad * (0.45 + 0.75 * R(2));
    const ox = (R(3) - 0.5) * 2 * area, oy = (R(4) - 0.5) * 2 * area * (p.area_y ?? 1);
    const [x, y, vx, vy, quieto] = mover(tf.x + ox, tf.y + oy, Math.cos(a) * v, Math.sin(a) * v, p.gravedad, p.arrastre || 0, tt, p.suelo, p.rebote ?? 0.4);
    const col = p.colores[Math.floor(R(5) * p.colores.length) % p.colores.length];
    const tam = p.tamano * (0.6 + 0.8 * R(6));
    const pre = p.preset || "chispas";
    ctx.save();
    if (pre === "chispas") {
      ctx.globalAlpha = opBase * (1 - u);
      ctx.strokeStyle = col; ctx.lineCap = "round";
      ctx.lineWidth = Math.max(0.5, tam * (1 - u * 0.7));
      ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x - vx * 0.035, y - vy * 0.035); ctx.stroke();
    } else if (pre === "confeti") {
      const sway = Math.sin(tt * (3 + R(7) * 3) + R(8) * 6) * 30 * Math.min(1, tt);
      ctx.globalAlpha = opBase * Math.min(1, (1 - u) * 4);
      ctx.translate(x + sway, y);
      ctx.rotate(R(9) * 6.28 + tt * (R(10) - 0.5) * 14);
      ctx.scale(1, Math.cos(tt * (6 + R(11) * 8)));
      ctx.fillStyle = col; ctx.fillRect(-tam / 2, -tam / 4, tam, tam / 2);
    } else if (pre === "humo") {
      const r = tam * (0.6 + 1.8 * u);
      const g = ctx.createRadialGradient(x, y, 0, x, y, r);
      const al = (p.opacidad_humo ?? 0.35) * Math.sin(Math.PI * Math.min(1, u * 1.2 + 0.05));
      g.addColorStop(0, hexA(col, al)); g.addColorStop(1, hexA(col, 0));
      ctx.fillStyle = g; ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.fill();
    } else if (pre === "monedas") {
      ctx.globalAlpha = opBase * Math.min(1, (1 - u) * 5);
      ctx.translate(x, y - tam / 2);
      ctx.imageSmoothingEnabled = !!p.suavizado;
      const img = d.sprite || d.moneda;
      if (img && p.hoja) {   // hoja de sprites en fila: {columnas, fps}
        const n = p.hoja.columnas || 1, cw = img.width / n, f = quieto ? 0 : Math.floor(tt * (p.hoja.fps || 12) + R(13) * n) % n;
        ctx.drawImage(img, f * cw, 0, cw, img.height, -tam / 2, -tam / 2, tam, (tam * img.height) / cw);
      } else {
        const giro = quieto ? 1 : Math.max(0.15, Math.abs(Math.cos(tt * (7 + R(12) * 6) + R(13) * 3)));
        ctx.scale(giro, 1);
        if (img) ctx.drawImage(img, -tam / 2, -tam / 2, tam, tam);
        else { ctx.fillStyle = col; ctx.fillRect(-tam / 2, -tam / 2, tam, tam); }
      }
    } else {
      ctx.globalAlpha = opBase * (1 - u);
      ctx.translate(x, y); ctx.rotate(tt * 3 + R(14) * 6);
      const s = tam * (1 - u * 0.5);
      ctx.fillStyle = col; ctx.beginPath();
      for (let i = 0; i < 8; i++) { const r = i % 2 ? s * 0.18 : s * 0.5, an = (i / 8) * Math.PI * 2; i ? ctx.lineTo(Math.cos(an) * r, Math.sin(an) * r) : ctx.moveTo(Math.cos(an) * r, Math.sin(an) * r); }
      ctx.closePath(); ctx.fill();
    }
    ctx.restore();
  }
}

function hexA(hex, a) {
  const h = hex.replace("#", "");
  const n = parseInt(h.length === 3 ? h.split("").map((c) => c + c).join("") : h.slice(0, 6), 16);
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${Math.max(0, Math.min(1, a)).toFixed(4)})`;
}
