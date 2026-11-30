// Actor "aparicion": una imagen (logo, dibujo, foto, diagrama) que APARECE animada de muchas maneras.
// Determinista por t (el azar sale de la semilla; los lienzos auxiliares se redibujan completos en cada cuadro).
//
// params:
//   src          imagen final (alias/ruta)
//   ancho|alto   tamaño en px de escena (conserva proporción)
//   estilo       fundido | barrido | pixel | escaner | holograma | glitch | papel | sello | rompecabezas |
//                particulas | pincel | tinta | acuarela | boceto | capas | pizarron (el contorno lo dibuja un actor
//                "firma" aparte; aquí solo entra el color)
//   inicio, dur  s de la escena (defecto t_in, 1.6)
//   ease         curva del progreso ("suave")
//   forma        barrido: lineal | diagonal | circular | diamante | persiana   direccion: der | izq | abajo | arriba
//   bloques      pixel/rompecabezas: celdas por lado (pixel 16, rompecabezas 4)   n (particulas por lado, 48)
//   boceto       ruta del boceto (estilo boceto; lo prepara videostudio/animacion/aparicion.py)
//   capas        [rutas] (estilo capas: de lo más simple a lo más detallado; la última es la imagen final)
//   color        color de acento (línea del escáner, holograma, borde del papel, tinta)
import { valor, hash32 } from "../core/azar.js";
import { ease } from "../core/ease.js";

export const tipo = "aparicion";

export async function cargar(params, recursos) {
  const img = await recursos.imagen(params.src);
  let w = params.ancho, h = params.alto;
  if (w && !h) h = (w * img.height) / img.width;
  else if (h && !w) w = (h * img.width) / img.height;
  else if (!w && !h) { w = img.width; h = img.height; }
  const extra = {};
  if (params.boceto) extra.boceto = await recursos.imagen(params.boceto);
  if (Array.isArray(params.capas)) extra.capas = await Promise.all(params.capas.map((c) => recursos.imagen(c)));
  const buf = recursos.lienzo ? recursos.lienzo(Math.max(1, Math.ceil(w)), Math.max(1, Math.ceil(h))) : null;
  const chico = recursos.lienzo ? recursos.lienzo(64, 64) : null;
  return { img, w, h, buf, chico, ...extra };
}

export function limites(t, e) { return { x: 0, y: 0, w: e.datos.w, h: e.datos.h }; }

const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
function prog(t, e, a = 0, b = 1) {
  const p = e.params, ini = p.inicio ?? e.actor.t_in ?? 0, dur = p.dur ?? 1.6;
  const u = clamp((t - ini) / dur, 0, 1);
  const v = clamp((u - a) / (b - a), 0, 1);
  try { return ease(p.ease || "suave", v); } catch { return v; }
}

/** Dibuja la imagen enmascarada por `mascara(c)` (c = contexto del lienzo auxiliar, en px locales). */
function conMascara(ctx, d, mascara, img = d.img) {
  if (!d.buf) { ctx.drawImage(img, 0, 0, d.w, d.h); return; }
  const c = d.buf.getContext("2d");
  c.setTransform(1, 0, 0, 1, 0, 0); c.globalCompositeOperation = "source-over"; c.globalAlpha = 1;
  c.clearRect(0, 0, d.buf.width, d.buf.height);
  mascara(c);
  c.globalCompositeOperation = "source-in"; c.globalAlpha = 1;
  c.drawImage(img, 0, 0, d.w, d.h);
  c.globalCompositeOperation = "source-over";
  ctx.drawImage(d.buf, 0, 0);
}

function recorteBarrido(ctx, d, u, p) {
  const W = d.w, H = d.h, f = p.forma || "lineal", dir = p.direccion || "der";
  ctx.beginPath();
  if (f === "circular") ctx.arc(W / 2, H / 2, Math.hypot(W, H) * 0.5 * u, 0, Math.PI * 2);
  else if (f === "diamante") { const r = (W + H) * 0.5 * u; ctx.moveTo(W / 2, H / 2 - r); ctx.lineTo(W / 2 + r, H / 2); ctx.lineTo(W / 2, H / 2 + r); ctx.lineTo(W / 2 - r, H / 2); ctx.closePath(); }
  else if (f === "persiana") { const n = p.tiras || 8; for (let i = 0; i < n; i++) ctx.rect(0, (i * H) / n, W, (H / n) * u); }
  else if (f === "diagonal") { const L = (W + H) * u; ctx.moveTo(0, 0); ctx.lineTo(L, 0); ctx.lineTo(0, L); ctx.closePath(); }
  else if (dir === "izq") ctx.rect(W * (1 - u), 0, W * u, H);
  else if (dir === "abajo") ctx.rect(0, 0, W, H * u);
  else if (dir === "arriba") ctx.rect(0, H * (1 - u), W, H * u);
  else ctx.rect(0, 0, W * u, H);
  ctx.clip();
}

export function dibujar(ctx, t, e) {
  const d = e.datos, p = e.params, W = d.w, H = d.h;
  const est = p.estilo || "fundido";
  const sem = hash32(e.escena.semilla, e.actor.id, est);
  const R = (i, c) => valor(sem, i, c);
  const u = prog(t, e);
  if (u <= 0 && !["papel", "sello"].includes(est)) return;
  const acento = p.color || "#35F2FF";
  if (u >= 1 && !["holograma", "sello", "papel"].includes(est)) { ctx.drawImage(d.img, 0, 0, W, H); return; }
  switch (est) {
    case "barrido": ctx.save(); recorteBarrido(ctx, d, u, p); ctx.drawImage(d.img, 0, 0, W, H); ctx.restore(); break;
    case "escaner": {
      const y = H * u;
      ctx.save(); ctx.beginPath(); ctx.rect(0, 0, W, y); ctx.clip(); ctx.drawImage(d.img, 0, 0, W, H); ctx.restore();
      ctx.save(); ctx.globalAlpha *= 0.25; ctx.strokeStyle = acento; ctx.lineWidth = 1;
      for (let yy = y; yy < H; yy += 12) { ctx.beginPath(); ctx.moveTo(0, yy); ctx.lineTo(W, yy); ctx.stroke(); }
      ctx.restore();
      const g = ctx.createLinearGradient(0, y - 30, 0, y + 6);
      g.addColorStop(0, "rgba(0,0,0,0)"); g.addColorStop(1, acento);
      ctx.fillStyle = g; ctx.fillRect(-10, y - 30, W + 20, 36);
      break;
    }
    case "pixel": {
      const n = p.bloques || 16, bw = W / n, bh = H / n;
      const pix = Math.max(1, Math.round(2 + (1 - u) * 28));   // de bloques grandes a nítido
      const src = d.chico && pix > 1 ? d.chico : null;
      if (src) {
        const cw = Math.max(1, Math.round(W / pix)), ch = Math.max(1, Math.round(H / pix));
        src.width = Math.min(cw, 512); src.height = Math.min(ch, 512);
        const c = src.getContext("2d"); c.imageSmoothingEnabled = true; c.clearRect(0, 0, src.width, src.height); c.drawImage(d.img, 0, 0, src.width, src.height);
      }
      ctx.save(); ctx.imageSmoothingEnabled = false; ctx.beginPath();
      for (let i = 0; i < n * n; i++) if (R(i, 1) * 0.7 <= u) ctx.rect((i % n) * bw, Math.floor(i / n) * bh, bw + 0.5, bh + 0.5);
      ctx.clip();
      if (src) ctx.drawImage(src, 0, 0, src.width, src.height, 0, 0, W, H); else ctx.drawImage(d.img, 0, 0, W, H);
      ctx.restore();
      break;
    }
    case "rompecabezas": {
      const n = p.bloques || 4, bw = W / n, bh = H / n, iw = d.img.width / n, ih = d.img.height / n;
      for (let i = 0; i < n * n; i++) {
        const cx = i % n, cy = Math.floor(i / n), a0 = R(i, 1) * 0.5, v = clamp((u - a0) / 0.5, 0, 1);
        if (v <= 0) continue;
        const k = ease("atras", v), dx = (R(i, 2) - 0.5) * W * 1.4 * (1 - k), dy = (R(i, 3) - 0.3) * H * 1.2 * (1 - k), rot = (R(i, 4) - 0.5) * 1.6 * (1 - k);
        ctx.save(); ctx.globalAlpha *= Math.min(1, v * 3);
        ctx.translate(cx * bw + bw / 2 + dx, cy * bh + bh / 2 + dy); ctx.rotate(rot);
        ctx.drawImage(d.img, cx * iw, cy * ih, iw, ih, -bw / 2, -bh / 2, bw + 0.5, bh + 0.5);
        if (v < 1) { ctx.strokeStyle = "rgba(255,255,255,0.7)"; ctx.lineWidth = 2; ctx.strokeRect(-bw / 2, -bh / 2, bw, bh); }
        ctx.restore();
      }
      break;
    }
    case "particulas": {
      const n = p.n || 48, cw = W / n, chh = H / n, iw = d.img.width / n, ih = d.img.height / n;
      for (let i = 0; i < n * n; i++) {
        const cx = i % n, cy = Math.floor(i / n), a0 = R(i, 1) * 0.35, v = clamp((u - a0) / 0.65, 0, 1);
        if (v <= 0) continue;
        const k = ease("cubica_salida", v), ang = R(i, 2) * Math.PI * 2, r = (0.6 + R(i, 3)) * Math.max(W, H) * (1 - k);
        const x = cx * cw + Math.cos(ang) * r + Math.sin(t * 3 + i) * 12 * (1 - k), y = cy * chh + Math.sin(ang) * r;
        ctx.globalAlpha = Math.min(1, v * 2);
        const s = 1 + (1 - k) * 1.5;
        ctx.drawImage(d.img, cx * iw, cy * ih, iw, ih, x, y, cw * s + 0.6, chh * s + 0.6);
      }
      ctx.globalAlpha = 1;
      if (u > 0.9) { ctx.globalAlpha = (u - 0.9) / 0.1; ctx.drawImage(d.img, 0, 0, W, H); ctx.globalAlpha = 1; }
      break;
    }
    case "holograma":
    case "glitch": {
      const q = 1 - u, holo = est === "holograma";
      const tiras = 18;
      for (let i = 0; i < tiras; i++) {
        const y0 = (i * H) / tiras, hh = H / tiras + 1;
        const salto = Math.floor(t * 20);
        const dx = (valor(sem, i * 131 + salto, 5) - 0.5) * W * 0.25 * q * q;
        ctx.save(); ctx.globalAlpha *= holo ? 0.55 + 0.45 * u : 1;
        ctx.drawImage(d.img, 0, (y0 / H) * d.img.height, d.img.width, (hh / H) * d.img.height, dx, y0, W, hh);
        ctx.restore();
      }
      if (q > 0.02 || holo) {
        // líneas solo sobre la figura (lienzo auxiliar con source-atop); sin lienzo, se omiten
        if (d.buf) {
          const c = d.buf.getContext("2d");
          c.setTransform(1, 0, 0, 1, 0, 0); c.globalCompositeOperation = "source-over"; c.globalAlpha = 1;
          c.clearRect(0, 0, d.buf.width, d.buf.height);
          c.drawImage(d.img, 0, 0, W, H);
          c.globalCompositeOperation = "source-in"; c.fillStyle = acento;
          c.fillRect(0, 0, d.buf.width, d.buf.height);
          c.globalCompositeOperation = "destination-in"; c.fillStyle = "#000";
          c.beginPath(); for (let yy = (t * 60) % 6; yy < H; yy += 6) c.rect(0, yy, W, 2); c.fill();
          c.globalCompositeOperation = "source-over";
          ctx.save(); ctx.globalCompositeOperation = "lighter"; ctx.globalAlpha *= holo ? 0.35 : 0.6 * q;
          ctx.drawImage(d.buf, 0, 0); ctx.restore();
        }
        if (!holo) { ctx.save(); ctx.globalAlpha *= 0.35 * q; ctx.drawImage(d.img, 8 * q * 3, 0, W, H); ctx.restore(); }
      }
      break;
    }
    case "papel": {
      const v = prog(t, e);
      if (v <= 0) return;
      const k = ease("rebote", v), rot = (1 - k) * -0.5 + (p.giro ?? -0.04);
      ctx.save();
      ctx.translate(W / 2, H / 2 - (1 - k) * H * 1.2); ctx.rotate(rot);
      const m = Math.max(6, W * 0.02);
      ctx.fillStyle = "rgba(0,0,0,0.25)"; ctx.fillRect(-W / 2 - m + 10, -H / 2 - m + 14, W + 2 * m, H + 2 * m);
      ctx.fillStyle = p.color || "#FFFFFF"; ctx.fillRect(-W / 2 - m, -H / 2 - m, W + 2 * m, H + 2 * m);
      ctx.drawImage(d.img, -W / 2, -H / 2, W, H);
      ctx.restore();
      break;
    }
    case "sello": {
      const v = prog(t, e, 0, 0.35);
      if (v <= 0) return;
      const s = 2.6 - 1.6 * ease("expo_salida", v);
      const tras = clamp((prog(t, e) - 0.35) / 0.65, 0, 1), sacude = v >= 1 ? Math.sin(tras * 40) * 6 * (1 - tras) : 0;
      ctx.save(); ctx.translate(W / 2 + sacude, H / 2); ctx.rotate((p.giro ?? -8) * Math.PI / 180); ctx.scale(s, s);
      ctx.globalAlpha *= Math.min(1, v * 2) * (p.tinta ?? 0.92);
      ctx.drawImage(d.img, -W / 2, -H / 2, W, H);
      ctx.restore();
      break;
    }
    case "pincel": {
      const n = p.pasadas || 7, g = H / n;
      conMascara(ctx, d, (c) => {
        c.strokeStyle = "#000"; c.lineCap = "round"; c.lineWidth = g * 1.5;
        const total = u * n;
        for (let i = 0; i < n; i++) {
          const f = clamp(total - i, 0, 1);
          if (f <= 0) break;
          const y = g * (i + 0.5), izq = i % 2 === 0;
          c.beginPath(); c.moveTo(izq ? -g : W + g, y);
          c.lineTo(izq ? -g + (W + 2 * g) * f : W + g - (W + 2 * g) * f, y + (R(i, 1) - 0.5) * g * 0.4); c.stroke();
        }
      });
      break;
    }
    case "tinta":
    case "acuarela": {
      const n = est === "tinta" ? 9 : 16, suave = est === "acuarela";
      conMascara(ctx, d, (c) => {
        for (let i = 0; i < n; i++) {
          const a0 = R(i, 1) * 0.5, v = clamp((u - a0) / 0.55, 0, 1);
          if (v <= 0) continue;
          const x = R(i, 2) * W, y = R(i, 3) * H, r = ease("cubica_salida", v) * Math.max(W, H) * (suave ? 0.55 : 0.45);
          if (suave) {
            const g = c.createRadialGradient(x, y, r * 0.2, x, y, r);
            g.addColorStop(0, "rgba(0,0,0,1)"); g.addColorStop(0.7, "rgba(0,0,0,0.85)"); g.addColorStop(1, "rgba(0,0,0,0)");
            c.fillStyle = g; c.beginPath(); c.arc(x, y, r, 0, Math.PI * 2); c.fill();
          } else {
            c.fillStyle = "#000"; c.beginPath();
            for (let k = 0; k <= 24; k++) {
              const an = (k / 24) * Math.PI * 2, rr = r * (0.8 + 0.35 * valor(sem, i * 50 + k, 9));
              k ? c.lineTo(x + Math.cos(an) * rr, y + Math.sin(an) * rr) : c.moveTo(x + Math.cos(an) * rr, y + Math.sin(an) * rr);
            }
            c.fill();
          }
        }
      });
      break;
    }
    case "boceto": {
      const a = prog(t, e, 0, 0.55), b = prog(t, e, 0.45, 1);
      if (d.boceto && a > 0) {
        ctx.save(); ctx.globalAlpha *= 1 - b * 0.8;
        ctx.beginPath(); ctx.rect(0, 0, W * a, H); ctx.clip(); ctx.drawImage(d.boceto, 0, 0, W, H); ctx.restore();
      }
      if (b > 0) { const eAux = { ...e, params: { ...p, estilo: "pincel", inicio: (p.inicio ?? 0) + (p.dur ?? 1.6) * 0.45, dur: (p.dur ?? 1.6) * 0.55 } }; dibujar(ctx, t, eAux); }
      break;
    }
    case "capas": {
      const L = d.capas && d.capas.length ? d.capas : [d.img];
      const k = u * L.length;
      for (let i = 0; i < L.length; i++) {
        const v = clamp(k - i, 0, 1);
        if (v <= 0) break;
        ctx.save(); ctx.globalAlpha *= v; ctx.drawImage(L[i], 0, 0, W, H); ctx.restore();
      }
      break;
    }
    case "pizarron":
    case "fundido":
    default: ctx.save(); ctx.globalAlpha *= u; ctx.drawImage(d.img, 0, 0, W, H); ctx.restore();
  }
}
