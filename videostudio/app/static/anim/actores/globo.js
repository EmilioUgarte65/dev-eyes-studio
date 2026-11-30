// Actor "globo": globo de diálogo o de pensamiento (cómic, pixel 8-bit o elegante) con texto que se escribe letra
// por letra (typewriter), pausas en la puntuación, emociones y colita que apunta al personaje (y lo sigue).
// Determinista: todo sale de t (sin estado entre cuadros).
//
// params:
//   texto        lo que dice (admite \n y emojis; ❤ late)
//   desde        s de la escena en que empieza a escribirse (antes hace "pop" 0.18 s)
//   hasta        s en que se va (defecto: fin de la escritura + 1.6 s)
//   cps          letras por segundo (ya con la emoción aplicada; la misma que usa sonidos.py para los blips)
//   tiempos      (opcional) segundo de cada carácter; si falta se calcula con tiemposLetras (idéntico a Python)
//   estilo       "comic" | "pixel" | "elegante"
//   tipo         "dialogo" | "pensamiento"
//   emocion      "normal" | "amor" (❤ que suben + temblor) | "grito" (grande, picos, sacudida) | "susurro" (letra chica, borde punteado)
//   objetivo     id del actor al que apunta la colita (lo sigue aunque se mueva); o cola: [x, y] en px de escena
//   nombre       etiqueta con el nombre de quien habla; color_nombre
//   tamano (44), ancho_max (760), fuente, color_texto, relleno, borde, margen_pantalla (24),
//   area_segura [x0, y0, x1, y1] (px de escena; el globo se corre para no salirse de ella)
export const tipo = "globo";

// ------------------------------------------------------------------ tiempos (¡igual que videostudio/animacion/sonidos.py!)
export const PAUSA_CORTA = ",;:", PAUSA_LARGA = ".!?…", T_CORTA = 0.16, T_LARGA = 0.36, T_LINEA = 0.2;
export function tiemposLetras(texto, cps = 16, inicio = 0) {
  const chars = [...String(texto)];
  const paso = 1.0 / Math.max(1e-3, +cps);
  let t = +inicio;
  const out = [];
  for (let i = 0; i < chars.length; i++) {
    const c = chars[i];
    out.push(t);
    t += paso;
    const sig = i + 1 < chars.length ? chars[i + 1] : "";
    if (PAUSA_LARGA.includes(c) && !(sig && PAUSA_LARGA.includes(sig))) t += T_LARGA;
    else if (PAUSA_CORTA.includes(c)) t += T_CORTA;
    else if (c === "\n") t += T_LINEA;
  }
  return out;
}

const ESTILOS = {
  comic: { fuente: "Comic Sans MS", peso: "bold", relleno: "#FFFFFF", borde: "#111111", grosor: 5, texto: "#111111", radio: 38 },
  pixel: { fuente: "Consolas", peso: "bold", relleno: "#FFF8E7", borde: "#1B1B2F", grosor: 0, texto: "#1B1B2F", radio: 0 },
  elegante: { fuente: "Georgia", peso: "italic", relleno: "rgba(24,18,36,0.86)", borde: "#E8C27A", grosor: 2.5, texto: "#FFF4E6", radio: 26 },
};
const EMO = { normal: { tam: 1, texto: null }, amor: { tam: 1, texto: { comic: "#C2185B", pixel: "#B0124A", elegante: "#FFC2D4" } },
  grito: { tam: 1.3, texto: null }, susurro: { tam: 0.78, texto: { comic: "#555555", pixel: "#55556A", elegante: "#D9CFC4" } },
  pensamiento: { tam: 1, texto: null } };

const fontDe = (e, tam) => {
  const peso = e.peso === "italic" ? "italic normal" : e.peso === "bold" ? "normal bold" : "normal normal";
  return `${peso} ${Math.round(tam)}px "${e.fuente}", "Segoe UI", sans-serif`;
};

function estiloDe(p) {
  const base = ESTILOS[p.estilo] || ESTILOS.comic;
  return { ...base, fuente: p.fuente || base.fuente, relleno: p.relleno || base.relleno, borde: p.borde || base.borde };
}

export async function cargar(params, recursos) {
  const p = params, est = estiloDe(p), emo = EMO[p.emocion] || EMO.normal;
  if (recursos.fuente) { try { await recursos.fuente(est.fuente); } catch { /* fuente del sistema */ } }
  const tam = (p.tamano || 44) * emo.tam;
  const cv = recursos.lienzo ? recursos.lienzo(8, 8) : null;
  const cx = cv ? cv.getContext("2d") : null;
  if (cx) cx.font = fontDe(est, tam);
  const anchoCar = (c) => (cx ? cx.measureText(c).width : tam * (p.estilo === "pixel" ? 0.62 : 0.55));
  const chars = [...String(p.texto ?? "")];
  const maxW = p.ancho_max || 760;
  // partir en líneas por palabras (índice global de cada carácter para el typewriter)
  const lineas = [];
  let linea = [], w = 0, palabra = [], wp = 0;
  const cerrarPalabra = () => {
    if (!palabra.length) return;
    if (w + wp > maxW && linea.length) { lineas.push(linea); linea = []; w = 0; while (palabra.length && palabra[0].c === " ") wp -= palabra.shift().w; }
    linea.push(...palabra); w += wp; palabra = []; wp = 0;
  };
  chars.forEach((c, i) => {
    if (c === "\n") { cerrarPalabra(); lineas.push(linea); linea = []; w = 0; return; }
    const cw = anchoCar(c);
    palabra.push({ c, i, w: cw }); wp += cw;
    if (c === " ") cerrarPalabra();
  });
  cerrarPalabra();
  if (linea.length || !lineas.length) lineas.push(linea);
  const lh = tam * 1.28;
  const anchos = lineas.map((l) => l.reduce((s, x) => s + x.w, 0));
  const pad = Math.round(tam * (p.estilo === "pixel" ? 0.62 : 0.55));
  const bw = Math.max(tam * 2.2, Math.max(...anchos) + pad * 2), bh = lineas.length * lh + pad * 2 - (lh - tam) * 0.4;
  const tiempos = Array.isArray(p.tiempos) && p.tiempos.length === chars.length ? p.tiempos : tiemposLetras(p.texto ?? "", p.cps || 16, p.desde || 0);
  const fin = tiempos.length ? tiempos[tiempos.length - 1] + 1 / (p.cps || 16) : (p.desde || 0);
  return { est, emo, tam, lineas, anchos, lh, pad, w: bw, h: bh, tiempos, fin, n: chars.length };
}

export function limites(t, e) { return { x: 0, y: 0, w: e.datos.w, h: e.datos.h }; }

// ------------------------------------------------------------------ utilidades de dibujo
function inv(m) {
  const det = m[0] * m[3] - m[1] * m[2] || 1e-9;
  return [m[3] / det, -m[1] / det, -m[2] / det, m[0] / det, (m[2] * m[5] - m[3] * m[4]) / det, (m[1] * m[4] - m[0] * m[5]) / det];
}
const ap = (m, x, y) => [m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]];
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const atras = (u) => { const c1 = 1.70158, c3 = c1 + 1; return 1 + c3 * Math.pow(u - 1, 3) + c1 * Math.pow(u - 1, 2); };

function rectRedondo(ctx, x, y, w, h, r) {
  r = Math.min(r, h / 2, w / 2);
  ctx.beginPath();
  ctx.moveTo(x + r, y); ctx.lineTo(x + w - r, y); ctx.quadraticCurveTo(x + w, y, x + w, y + r);
  ctx.lineTo(x + w, y + h - r); ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
  ctx.lineTo(x + r, y + h); ctx.quadraticCurveTo(x, y + h, x, y + h - r);
  ctx.lineTo(x, y + r); ctx.quadraticCurveTo(x, y, x + r, y); ctx.closePath();
}

function picos(ctx, x, y, w, h, n = 18) {
  const cx = x + w / 2, cy = y + h / 2;
  ctx.beginPath();
  for (let i = 0; i <= n * 2; i++) {
    const a = (i / (n * 2)) * Math.PI * 2, k = i % 2 ? 1.0 : 1.16;
    const px = cx + Math.cos(a) * (w / 2) * k * 1.04, py = cy + Math.sin(a) * (h / 2) * k * 1.1;
    i ? ctx.lineTo(px, py) : ctx.moveTo(px, py);
  }
  ctx.closePath();
}

function nube(ctx, x, y, w, h) {
  const cx = x + w / 2, cy = y + h / 2, n = Math.max(8, Math.round((w + h) / 70));
  ctx.beginPath();
  for (let i = 0; i < n; i++) {
    const a = (i / n) * Math.PI * 2, px = cx + Math.cos(a) * w * 0.5, py = cy + Math.sin(a) * h * 0.5;
    const r = Math.min(w, h) * 0.26;
    ctx.moveTo(px + r, py); ctx.arc(px, py, r, 0, Math.PI * 2);
  }
  ctx.moveTo(x + w * 0.1, cy); ctx.ellipse(cx, cy, w * 0.5, h * 0.5, 0, 0, Math.PI * 2);
}

function corazon(ctx, x, y, s) {
  ctx.beginPath();
  ctx.moveTo(x, y + s * 0.3);
  ctx.bezierCurveTo(x, y, x - s * 0.5, y, x - s * 0.5, y + s * 0.3);
  ctx.bezierCurveTo(x - s * 0.5, y + s * 0.6, x, y + s * 0.8, x, y + s);
  ctx.bezierCurveTo(x, y + s * 0.8, x + s * 0.5, y + s * 0.6, x + s * 0.5, y + s * 0.3);
  ctx.bezierCurveTo(x + s * 0.5, y, x, y, x, y + s * 0.3);
  ctx.closePath();
}
const CORAZON_PX = ["0110110", "1111111", "1111111", "0111110", "0011100", "0001000"];
function corazonPixel(ctx, x, y, s) {
  const b = s / 7;
  CORAZON_PX.forEach((f, j) => [...f].forEach((v, i) => { if (v === "1") ctx.fillRect(x - s / 2 + i * b, y + j * b, b + 0.5, b + 0.5); }));
}

/** Punta de la colita en coordenadas locales del globo (o null). */
function puntaCola(t, e, d) {
  const p = e.params;
  let mundo = null;
  if (p.objetivo && e.escena.transformDe) {
    const q = e.escena.transformDe(p.objetivo, t);
    if (q && q.caja) mundo = [(q.caja[0] + q.caja[2]) / 2, q.caja[1] + (p.cola_margen ?? 0.04) * (q.caja[3] - q.caja[1])];
  } else if (Array.isArray(p.cola)) mundo = p.cola;
  if (!mundo || !e.transformEn) return null;
  const m = e.transformEn(t).matriz;
  const piv = e.actor.pivote || [0.5, 0.5];
  const [lx, ly] = ap(inv(m), mundo[0], mundo[1]);
  return [lx + piv[0] * d.w, ly + piv[1] * d.h];
}

// ------------------------------------------------------------------ dibujo
export function dibujar(ctx, t, e) {
  const d = e.datos, p = e.params, est = d.est;
  const desde = p.desde || 0, hasta = p.hasta ?? d.fin + 1.6;
  const emocion = p.emocion || "normal";
  // entrada (pop) y salida
  let s = 1, op = 1;
  const uIn = (t - (desde - 0.18)) / 0.18;
  if (uIn < 1) s = Math.max(0.001, atras(clamp(uIn, 0, 1)) * (emocion === "grito" ? 1.08 : 1));
  if (t > hasta) { const u = clamp((t - hasta) / 0.2, 0, 1); s *= 1 - 0.4 * u; op = 1 - u; }
  if (op <= 0.001 || uIn <= 0) return;
  const W = d.w, H = d.h;
  // que no se salga de la pantalla: corre el cuerpo (la colita sigue apuntando al personaje)
  let dx = 0, dy = 0;
  if (e.transformEn) {
    const tf = e.transformEn(t), piv = e.actor.pivote || [0.5, 0.5];
    const sx = Math.abs(tf.sx || 1), sy = Math.abs(tf.sy || 1), mg = p.margen_pantalla ?? 24, EW = e.escena.ancho;
    // área segura del formato (engine.formatos.area_segura: [x0, y0, x1, y1] en px de escena) o márgenes simples
    const A = Array.isArray(p.area_segura) ? p.area_segura : [mg, -Infinity, EW - mg, Infinity];
    const izq = tf.x - piv[0] * W * sx, der = izq + W * sx;
    if (izq < A[0]) dx = (A[0] - izq) / sx; else if (der > A[2]) dx = (A[2] - der) / sx;
    const arr = tf.y - piv[1] * H * sy, aba = arr + H * sy;
    if (arr < A[1]) dy = (A[1] - arr) / sy; else if (aba > A[3]) dy = (A[3] - aba) / sy;
  }
  // temblor (amor, grito) determinista
  let jx = 0, jy = 0, jr = 0;
  const escribiendo = t >= desde && t <= d.fin + 0.1;
  if (emocion === "amor") { jx = Math.sin(t * 37.0) * 1.6; jy = Math.cos(t * 29.0) * 1.2; jr = Math.sin(t * 23.0) * 0.006; }
  if (emocion === "grito" && escribiendo) { jx = Math.sin(t * 61.0) * 4; jy = Math.cos(t * 53.0) * 3; }
  const punta = puntaCola(t, e, d);
  ctx.save();
  ctx.globalAlpha *= op;
  const cxB = W / 2 + dx, cyB = H + dy;   // la escala de entrada se hace desde la base del globo
  ctx.translate(cxB + jx, cyB + jy); ctx.rotate(jr); ctx.scale(s, s); ctx.translate(-W / 2, -H);
  const tip = punta ? [(punta[0] - cxB) / s + W / 2 - jx / s, (punta[1] - cyB) / s + H - jy / s] : null;
  const pixel = p.estilo === "pixel";
  if (pixel) ctx.imageSmoothingEnabled = false;
  const pensamiento = p.tipo === "pensamiento";
  // --- colita
  ctx.fillStyle = est.relleno; ctx.strokeStyle = est.borde; ctx.lineWidth = est.grosor || 4;
  if (emocion === "susurro" && ctx.setLineDash) ctx.setLineDash([10, 8]);
  if (tip) {
    const abajo = tip[1] > H * 0.5;
    const by = abajo ? H : 0;
    const bx = clamp(tip[0], W * 0.18, W * 0.82);
    const dist = Math.hypot(tip[0] - bx, tip[1] - by);
    const largo = Math.min(dist, (p.cola_max ?? 150));
    const ux = (tip[0] - bx) / (dist || 1), uy = (tip[1] - by) / (dist || 1);
    const tx = bx + ux * largo, ty = by + uy * largo;
    const ancho = Math.min(W * 0.18, 46);
    if (pensamiento) {
      for (let k = 1; k <= 3; k++) {
        const u = k / 3.4, r = ancho * (0.42 - k * 0.09);
        ctx.beginPath(); ctx.arc(bx + (tx - bx) * u, by + (ty - by) * u, Math.max(4, r), 0, Math.PI * 2); ctx.fill(); if (est.grosor) ctx.stroke();
      }
    } else if (pixel) {
      // colita escalonada: primero el borde (un bloque más ancho y más largo), luego el relleno encima
      const b = Math.max(3, Math.round(d.tam / 9)), pasos = Math.max(2, Math.round(largo / b));
      const fila = (k, extra) => {
        const u = k / pasos, a = Math.max(b, ancho * 0.7 * (1 - u));
        const x0 = Math.round((bx + (tx - bx) * u - a / 2) / b) * b, y0 = Math.round((by + (ty - by) * u - (abajo ? 0 : b)) / b) * b;
        ctx.fillRect(x0 - extra, y0, Math.round(a / b) * b + 2 * extra, b + (abajo ? 0 : 0));
      };
      ctx.fillStyle = est.borde;
      for (let k = 0; k <= pasos; k++) fila(k, b);
      ctx.fillStyle = est.relleno;
      for (let k = 0; k < pasos - 1; k++) fila(k, 0);
    } else {
      const nx = -uy, ny = ux;
      ctx.beginPath();
      ctx.moveTo(bx - ancho / 2, by); ctx.quadraticCurveTo(bx + nx * 8, by + (ty - by) * 0.5, tx, ty);
      ctx.quadraticCurveTo(bx + ancho * 0.1, by + (ty - by) * 0.4, bx + ancho / 2, by);
      ctx.closePath(); ctx.fill(); if (est.grosor) ctx.stroke();
    }
  }
  // --- cuerpo
  ctx.fillStyle = est.relleno; ctx.strokeStyle = est.borde; ctx.lineWidth = (est.grosor || 4) * (emocion === "grito" ? 1.5 : 1);
  if (pixel) {
    const b = Math.max(3, Math.round(d.tam / 9));
    ctx.fillStyle = est.borde;
    ctx.fillRect(b, 0, W - 2 * b, H); ctx.fillRect(0, b, W, H - 2 * b);
    ctx.fillStyle = est.relleno;
    ctx.fillRect(2 * b, b, W - 4 * b, H - 2 * b); ctx.fillRect(b, 2 * b, W - 2 * b, H - 4 * b);
    ctx.fillStyle = "rgba(0,0,0,0.10)"; ctx.fillRect(2 * b, H - 2 * b, W - 4 * b, b);
    if (tip && !pensamiento) {   // abre el borde donde nace la colita
      const abajo = tip[1] > H * 0.5, bx = clamp(tip[0], W * 0.18, W * 0.82), a = Math.min(W * 0.18, 46) * 0.7;
      ctx.fillStyle = est.relleno;
      ctx.fillRect(Math.round((bx - a / 2) / b) * b, abajo ? H - 2 * b : 0, Math.round(a / b) * b, 2 * b + 1);
    }
    if (emocion === "grito") { ctx.fillStyle = est.borde; for (let k = 0; k < 4; k++) ctx.fillRect(-2 * b - k * b, H * 0.2 + k * 2 * b, 2 * b, b); }
  } else {
    if (pensamiento) nube(ctx, 0, 0, W, H);
    else if (emocion === "grito" && p.estilo === "comic") picos(ctx, 0, 0, W, H);
    else rectRedondo(ctx, 0, 0, W, H, est.radio);
    ctx.fill(); if (est.grosor) ctx.stroke();
    if (tip && !pensamiento && p.estilo !== "elegante") {   // tapa la unión colita-cuerpo
      const abajo = tip[1] > H * 0.5, bx = clamp(tip[0], W * 0.18, W * 0.82), a = Math.min(W * 0.18, 46);
      ctx.fillStyle = est.relleno; ctx.fillRect(bx - a / 2 + 3, abajo ? H - est.grosor - 2 : 0, a - 6, est.grosor + 4);
    }
  }
  if (ctx.setLineDash) ctx.setLineDash([]);
  // --- nombre
  if (p.nombre) {
    const tn = Math.round(d.tam * 0.62);
    ctx.font = fontDe({ ...est, peso: "bold" }, tn);
    const wn = (ctx.measureText(p.nombre).width || tn * p.nombre.length * 0.6) + tn;
    ctx.fillStyle = p.color_nombre || est.borde;
    if (pixel) ctx.fillRect(d.pad * 0.6, -tn * 0.9, wn, tn * 1.35);
    else { rectRedondo(ctx, d.pad * 0.6, -tn * 0.9, wn, tn * 1.35, tn * 0.5); ctx.fill(); }
    ctx.fillStyle = "#FFFFFF"; ctx.textBaseline = "middle"; ctx.textAlign = "left";
    ctx.fillText(p.nombre, d.pad * 0.6 + tn * 0.5, -tn * 0.9 + tn * 0.7);
  }
  // --- texto (typewriter)
  ctx.font = fontDe(est, d.tam);
  ctx.textBaseline = "alphabetic"; ctx.textAlign = "left";
  const colorT = p.color_texto || (d.emo.texto && d.emo.texto[p.estilo || "comic"]) || est.texto;
  const cps = p.cps || 16;
  let y = d.pad + d.tam * 0.86;
  d.lineas.forEach((ln) => {
    let x = d.pad;
    for (const ch of ln) {
      const ti = d.tiempos[ch.i];
      if (ti > t + 1e-9) return;
      if (ch.c !== " ") {
        const edad = t - ti;
        const pop = edad < 0.08 ? 1 + 0.25 * (1 - edad / 0.08) : 1;
        ctx.save();
        ctx.translate(x + ch.w / 2, y - d.tam * 0.35);
        let k = pop;
        if (ch.c === "❤" || ch.c === "♥") { ctx.fillStyle = "#E0245E"; k *= 1 + 0.12 * Math.sin(t * 9); } else ctx.fillStyle = colorT;
        if (emocion === "grito" && escribiendo) ctx.rotate(Math.sin(t * 47 + ch.i) * 0.05);
        ctx.scale(k, k);
        ctx.fillText(ch.c, -ch.w / 2, d.tam * 0.35);
        ctx.restore();
      }
      x += ch.w;
    }
    y += d.lh;
  });
  // cursor parpadeante mientras escribe
  if (t >= desde && t < d.fin && Math.floor(t * cps / 3) % 2 === 0 && pixel) {
    ctx.fillStyle = colorT; ctx.fillRect(W - d.pad * 0.9, H - d.pad * 0.8, d.tam * 0.35, d.tam * 0.2);
  }
  // corazones que suben (amor), deterministas
  if (emocion === "amor") {
    for (let k = 0; k < 12; k++) {
      const te = desde + k * 0.55, vida = 1.6, u = (t - te) / vida;
      if (u < 0 || u >= 1 || te > hasta) continue;
      const hx = W * (0.75 + 0.2 * Math.sin(k * 2.3)) + Math.sin(u * 6 + k) * 10, hy = -u * 120, sz = d.tam * (0.45 + 0.2 * ((k * 7) % 3) / 2);
      ctx.globalAlpha = op * (1 - u);
      ctx.fillStyle = k % 3 === 2 ? "#FF7AA2" : "#E0245E";
      if (pixel) corazonPixel(ctx, hx, hy, sz); else { corazon(ctx, hx, hy, sz); ctx.fill(); }
    }
  }
  ctx.restore();
}
