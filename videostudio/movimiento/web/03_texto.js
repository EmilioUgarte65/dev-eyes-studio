// Texto cinético: cada letra es un cuadro con su transformación 3D. Acomodo óptimo (nunca se sale de su caja),
// *énfasis* con asteriscos, contornos, máscaras por línea y animadores puros en t.
const MED = document.createElement("canvas").getContext("2d", { willReadFrequently: false });
const RE_EMOJI = /\p{Extended_Pictographic}/u;
async function cargarFuentes(lista, datos) {
  await Promise.all(lista.map(async (id) => {
    const b64 = datos[id]; if (!b64 || cargarFuentes["_" + id]) return;
    const s = atob(b64), u = new Uint8Array(s.length); for (let i = 0; i < s.length; i++) u[i] = s.charCodeAt(i);
    const f = new FontFace("DE" + id, u.buffer); await f.load(); document.fonts.add(f); cargarFuentes["_" + id] = true;
  }));
}
const css = (f, px) => `${px}px "DE${f}", "Segoe UI", "Segoe UI Emoji", sans-serif`;
const ancho1 = (f, s, track) => { MED.font = css(f, 200); return MED.measureText(s).width / 200 + track * max(0, [...s].length); };
// divide palabras en n líneas lo más parejas posible (minimiza el ancho mayor)
function repartir(anchos, esp, n) {
  let lo = max(...anchos), hi = anchos.reduce((a, b) => a + b + esp, 0);
  const parte = (W) => { const L = [[]]; let w = 0; anchos.forEach((a, i) => { const k = L[L.length - 1]; if (k.length && w + esp + a > W + 1e-6) { L.push([i]); w = a; } else { w += (k.length ? esp : 0) + a; k.push(i); } }); return L; };
  for (let i = 0; i < 22; i++) { const m = (lo + hi) / 2; if (parte(m).length <= n) hi = m; else lo = m; }
  const L = parte(hi); return { L, W: max(...L.map((l) => l.reduce((a, i) => a + anchos[i], 0) + esp * (l.length - 1))) };
}
/* bloque de texto listo para dibujar. o: {f, tam, ancho, alto, inter, track, mayus, al:-1|0|1, maxLin, cont (grosor em), nit} */
function bloque(G, txt, o) {
  let s = String(txt ?? "").replace(/\s*\n\s*/g, "\n").trim(); if (o.mayus) s = s.toLocaleUpperCase("es");
  const { f, inter = 1.02, track = 0, al = 0, maxLin = 5 } = o, forz = s.split("\n").filter(Boolean);
  const pal = []; forz.forEach((ren, r) => ren.split(/\s+/).forEach((w) => pal.push({ w, r })));
  let enf = false; for (const p of pal) { const a = p.w.startsWith("*"), z = /\*[.,;:!?)»”]*$/.test(p.w); if (a) enf = true; p.enf = enf; p.w = p.w.replace(/\*/g, ""); if (z && (p.w.length > 0)) enf = false; }
  const P = pal.filter((p) => p.w); if (!P.length) P.push({ w: " ", r: 0 });
  const an = P.map((p) => ancho1(f, p.w, track)), esp = ancho1(f, " ", track) * (o.esp || 1);
  let mej = null;
  if (forz.length > 1 && forz.length <= maxLin) {
    const L = []; P.forEach((p, i) => { (L[p.r] = L[p.r] || []).push(i); }); const W = max(...L.map((l) => l.reduce((a, i) => a + an[i], 0) + esp * (l.length - 1)));
    const t0 = min(o.tam, o.ancho / W, o.alto / (L.length * inter)); if (t0 >= o.tam * 0.55) mej = { L, W, t: t0 };
  }
  for (let n = 1; !mej || n <= min(maxLin, P.length); n++) { const r = repartir(an, esp, n), t = min(o.tam, o.ancho / r.W, o.alto / (r.L.length * inter)); if (!mej || (forz.length < 2 || !mej.f) && t > mej.t * 1.04) mej = { ...r, t }; if (n >= min(maxLin, P.length)) break; }
  const tam = mej.t, L = mej.L, n = L.length, b = { tam, f, n, inter, al, glifos: [], lineas: [], W: 0, H: n * inter * tam, txt: s };
  let gi = 0, pi = 0; MED.font = css(f, 200);
  L.forEach((idx, li) => {
    const lw = (idx.reduce((a, i) => a + an[i], 0) + esp * (idx.length - 1)) * tam; let x = 0, k = 0;
    const lin = { w: lw, y: (li - (n - 1) / 2) * inter * tam, gs: [], x0: 0 }; b.lineas.push(lin); b.W = max(b.W, lw);
    idx.forEach((i) => {
      const cs = Array.from(P[i].w); let pre = "";
      const pal0 = { x: x, w: an[i] * tam };
      cs.forEach((ch, ci) => { const wc = MED.measureText(ch).width / 200; pre += ch; const px = (MED.measureText(pre).width / 200 - wc + track * ci) * tam;
        const g = { ch, x: x + px + wc * tam / 2, w: wc * tam, y: lin.y, li, pi, gi: gi++, k: k++, ci, cn: cs.length, enf: P[i].enf, emo: RE_EMOJI.test(ch) && !/[0-9#*]/.test(ch), pal: pal0 }; b.glifos.push(g); lin.gs.push(g); });
      x += an[i] * tam + esp * tam; pi++;
    });
  });
  b.np = pi; b.ng = gi;
  for (const lin of b.lineas) { lin.x0 = al < 0 ? -b.W / 2 : al > 0 ? b.W / 2 - lin.w : -lin.w / 2; for (const g of lin.gs) g.x += lin.x0; const vis = new Set(); for (const g of lin.gs) if (!vis.has(g.pal)) { vis.add(g.pal); g.pal.x += lin.x0 + g.pal.w / 2; } lin.gs.forEach((g) => { g.kn = lin.gs.length; }); }
  // atlas
  const esc = max(G.H / G.DH, G.vista ? 0.45 : 0); let R = min(esc * (G.vista ? 1.15 : 1.5) * (o.nit || 1), 900 / tam), px, cont, pad, ch, X, Y, un; const AW = G.vista ? 2048 : 4096;
  for (let v = 0; v < 12; v++, R *= 0.82) {          // si las letras no caben en la textura, se dibujan un poco más chicas
    px = tam * R; cont = (o.cont || 0) * px; pad = Math.ceil(px * 0.2 + cont + 2); ch = Math.ceil(px * 1.7 + cont * 2);
    un = new Map(); for (const g of b.glifos) if (!un.has(g.ch)) un.set(g.ch, { w: Math.ceil(g.w * R) + pad * 2 });
    X = Y = 0; let ok = true; for (const c of un.values()) { if (c.w > AW) ok = false; if (X + c.w > AW) { X = 0; Y += ch; } c.x = X; c.y = Y; X += c.w; }
    if (ok && Y + ch <= 4096) break;
  }
  const AH = min(4096, Y + ch), pinta = (trazo) => {
    const cv = document.createElement("canvas"); cv.width = Y ? AW : X; cv.height = AH; const g = cv.getContext("2d"); g.font = css(f, px); g.textAlign = "center"; g.textBaseline = "alphabetic"; g.fillStyle = g.strokeStyle = "#fff"; g.lineJoin = "round";
    for (const [c, u] of un) { const bx = u.x + u.w / 2, by = u.y + ch / 2 + px * 0.35; if (trazo) { g.lineWidth = cont * 2; g.strokeText(c, bx, by); if (trazo === 1) g.fillText(c, bx, by); else { g.globalCompositeOperation = "destination-out"; g.fillText(c, bx, by); g.globalCompositeOperation = "source-over"; } } else g.fillText(c, bx, by); }
    for (const u of un.values()) { u.uv = [u.x / cv.width, u.y / cv.height, (u.x + u.w) / cv.width, (u.y + ch) / cv.height]; }
    return G.textura(cv);
  };
  b.tex = pinta(0); if (o.cont) { b.texC = pinta(o.hueco ? 2 : 1); }
  b.cw = (c) => un.get(c).w / R; b.chh = ch / R; b.un = un; b.em = tam;
  return b;
}
// dibuja el bloque centrado en (x,y). fn(g,i) -> {dx,dy,z,rx,ry,rz,s,sx,sy,a,c,c2,lod,clip:[v0,v1] en em respecto a la línea}
Grafico.prototype.texto = function (b, x, y, o = {}, fn = null) {
  const tex = o.cont ? b.texC : b.tex, H = b.chh, s0 = o.s ?? 1;
  for (const g of b.glifos) {
    const u = b.un.get(g.ch), w = u.w === undefined ? g.w : b.cw(g.ch), k = fn ? fn(g, b) : null;
    if (fn && !k) { if (this.seco) this.inst(0, tex, x + g.x * s0, y + g.y * s0, w, H, { a: 0 }); continue; }
    const e = k || VACIO, dy = e.dy || 0; let clip = CLIP0;
    if (e.clip) { const m = b.em; clip = [-9, 9, (e.clip[0] * m - dy + H / 2) / H, (e.clip[1] * m - dy + H / 2) / H]; }
    const c = e.c || (g.enf && o.ce ? o.ce : o.c), c2 = e.c2 || (e.c ? e.c : g.enf && o.ce ? (o.ce2 || o.ce) : o.c2 || c), bx = e.barrido !== undefined ? (e.barrido * b.W - b.W / 2 - g.x) / w + 0.5 : 0;
    this.inst(g.emo && !o.cont ? 1 : 0, tex, x + (g.x + (e.dx || 0)) * s0, y + (g.y + dy) * s0, w, H, {
      z: (o.z || 0) + (e.z || 0), rx: (o.rx || 0) + (e.rx || 0), ry: (o.ry || 0) + (e.ry || 0), rz: (o.rz || 0) + (e.rz || 0), s: s0 * (e.s ?? 1), sx: e.sx, sy: e.sy, a: (o.a ?? 1) * (e.a ?? 1),
      c: g.emo ? BLANCO : c, c2: g.emo ? CERO : c2, uv: u.uv, clip, lod: (e.lod || 0) + (o.lod || 0), luz: o.luz || 0, barrido: bx, abarrido: e.barrido !== undefined ? (e.ab ?? 0.16) * b.W / w : 0, oy: e.oy, ox: e.ox, sesgo: (o.sesgo || 0) + (e.sesgo || 0), ang: o.ang || 0,
    });
  }
};
const VACIO = {};
// ---- animadores de entrada: (t, opciones) -> fn(g,b). Escalonados por letra ('l'), palabra ('p') o renglón ('r').
const idx = (g, b, por) => (por === "p" ? g.pi : por === "r" ? g.li : g.gi);
const ANI = {
  sube: (t, { por = "l", paso = 0.028, dur = 0.7, ini = 0 } = {}) => (g, b) => { const k = C.sale(tr(t - ini - idx(g, b, por) * paso, 0, dur)); return k <= 0 ? null : { dy: (1 - k) * b.em * 1.15, rz: (1 - k) * 0.12, clip: [-0.78, 0.62] }; },
  baja: (t, { por = "l", paso = 0.028, dur = 0.7, ini = 0 } = {}) => (g, b) => { const k = C.sale(tr(t - ini - idx(g, b, por) * paso, 0, dur)); return k <= 0 ? null : { dy: -(1 - k) * b.em * 1.15, clip: [-0.78, 0.62] }; },
  golpe: (t, { por = "p", paso = 0.13, ini = 0, desde = 2.6 } = {}) => (g, b) => { const u = t - ini - idx(g, b, por) * paso; if (u < 0) return null; const k = res(u, 2.6, 0.52), s = mz(desde, 1, k), cx = por === "p" ? g.pal.x : 0; return { s, dx: (g.x - cx) * (s - 1), dy: por === "p" ? 0 : g.y * (s - 1), a: tr(u, 0, 0.07), rz: 0 }; },
  pop: (t, { por = "l", paso = 0.035, ini = 0, f = 2.6, z = 0.42, giro = 0.5 } = {}) => (g, b) => { const u = t - ini - idx(g, b, por) * paso; if (u < 0) return null; const k = res(u, f, z); return { s: max(0, mz(0.25, 1, k)), dy: (1 - k) * b.em * 0.5, rz: (1 - k) * giro * (g.gi % 2 ? 1 : -1), a: tr(u, 0, 0.09) }; },
  niebla: (t, { por = "l", paso = 0.04, dur = 1.0, ini = 0 } = {}) => (g, b) => { const k = C.sale(tr(t - ini - idx(g, b, por) * paso, 0, dur)); return k <= 0 ? null : { a: min(1, k * 1.3), lod: (1 - k) * 4.2, dy: (1 - k) * b.em * 0.28, s: mz(1.18, 1, k) }; },
  voltea: (t, { por = "l", paso = 0.04, ini = 0 } = {}) => (g, b) => { const u = t - ini - idx(g, b, por) * paso; if (u < 0) return null; const k = res(u, 1.9, 0.55); return { rx: (1 - k) * -1.9, oy: 0.28, a: tr(u, 0, 0.1), z: (1 - k) * 60 }; },
  puerta: (t, { por = "l", paso = 0.03, ini = 0 } = {}) => (g, b) => { const u = t - ini - idx(g, b, por) * paso; if (u < 0) return null; const k = res(u, 1.7, 0.6); return { ry: (1 - k) * 1.8, ox: -0.4, a: tr(u, 0, 0.12) }; },
  abre: (t, { dur = 1.5, ini = 0, desde = 0.5 } = {}) => (g, b) => { const c = (g.kn - 1) / 2, d = abs(g.k - c) / max(1, c), k = C.sale(tr(t - ini - d * 0.25, 0, dur)); return k <= 0 ? null : { dx: -(g.x) * (1 - k) * desde, a: suave(k), lod: (1 - k) * 2.5 }; },
  maquina: (t, { cps = 26, ini = 0 } = {}) => (g) => ((t - ini) * cps < g.gi ? null : { a: 1 }),
  lado: (t, { por = "r", paso = 0.09, dur = 0.75, ini = 0, sig = 1, sesgo = 0.5 } = {}) => (g, b) => { const u = t - ini - idx(g, b, por) * paso - g.k * 0.006; if (u < 0) return null; const k = C.sale(tr(u, 0, dur)); return { dx: (1 - k) * sig * b.W * 1.25 * (por === "r" && b.n > 1 && g.li % 2 ? -1 : 1), sesgo: (1 - k) * sesgo * sig * (por === "r" && b.n > 1 && g.li % 2 ? -1 : 1), a: tr(u, 0, 0.06) }; },
  lluvia: (t, { paso = 0.03, ini = 0, s = 1 } = {}) => (g, b) => { const o = hash(g.gi, s) * b.ng * paso, u = t - ini - o; if (u < 0) return null; const k = res(u, 2.1, 0.5); return { dy: -(1 - k) * b.em * 2.2, rz: (1 - k) * hs(g.gi, s + 4) * 1.2, a: tr(u, 0, 0.08) }; },
};
// suma dos animadores (p. ej. entrada + salida); si uno devuelve null, la letra no se ve
const junta = (...fs) => (g, b) => { let r = null; for (const f of fs) { const k = f && f(g, b); if (f && !k) return null; if (!k) continue; if (!r) { r = { ...k }; continue; } r.dx = (r.dx || 0) + (k.dx || 0); r.dy = (r.dy || 0) + (k.dy || 0); r.z = (r.z || 0) + (k.z || 0); r.rx = (r.rx || 0) + (k.rx || 0); r.ry = (r.ry || 0) + (k.ry || 0); r.rz = (r.rz || 0) + (k.rz || 0); r.s = (r.s ?? 1) * (k.s ?? 1); r.sx = (r.sx ?? 1) * (k.sx ?? 1); r.sy = (r.sy ?? 1) * (k.sy ?? 1); r.a = (r.a ?? 1) * (k.a ?? 1); r.lod = (r.lod || 0) + (k.lod || 0); r.sesgo = (r.sesgo || 0) + (k.sesgo || 0); if (k.clip) r.clip = k.clip; if (k.c) { r.c = k.c; r.c2 = k.c2; } if (k.barrido !== undefined) { r.barrido = k.barrido; r.ab = k.ab; } if (k.oy) r.oy = k.oy; if (k.ox) r.ox = k.ox; } return r || VACIO; };
const onda = (t, amp = 0.03, v = 3.2, d = 0.5) => (g, b) => ({ dy: sin(t * v - g.k * d) * amp * b.em });
const barrido = (t, t0, dur = 0.9, ab = 0.16) => { const k = tr(t, t0, t0 + dur); return k <= 0 || k >= 1 ? null : () => ({ barrido: mz(-0.35, 1.35, C.ida2(k)), ab }); };
