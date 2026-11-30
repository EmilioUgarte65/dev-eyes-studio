// Pieza: línea de tiempo, escenas, acomodo por formato, desenfoque automático, transiciones y acabado.
const ESTILOS = {};
const estilo = (d) => { ESTILOS[d.id] = d; };
const cargarImg = (src) => new Promise((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = () => no(new Error("No se pudo abrir una imagen de la pieza.")); i.src = src; });
const aCanvas = (img, mx) => { const k = min(1, mx / max(img.naturalWidth || img.width, img.naturalHeight || img.height)), c = document.createElement("canvas"); c.width = max(1, Math.round((img.naturalWidth || img.width || 512) * k)); c.height = max(1, Math.round((img.naturalHeight || img.height || 512) * k)); const g = c.getContext("2d"); g.imageSmoothingQuality = "high"; g.drawImage(img, 0, 0, c.width, c.height); return c; };
const DISENO = { "9:16": [1080, 1920], "1:1": [1080, 1080], "16:9": [1920, 1080], "4:5": [1080, 1350] };
const fmtNum = (v, dec) => Number(v).toLocaleString("es-MX", { minimumFractionDigits: dec, maximumFractionDigits: dec });
const decimales = (v) => { const s = String(v); return s.includes(".") ? min(2, s.split(".")[1].length) : 0; };

class Escena {
  constructor(pz, i, d, t0, dur) {
    this.pz = pz; this.G = pz.G; this.i = i; this.d = d; this.dur = dur; this.t0 = t0; this.P = pz.P; this.R0 = pz.R; this.R = recortaRegion(pz.R, d.zona || (d.tipo === "escena" ? "tercio" : null)); this.n = pz.datos.escenas.length; this.ultima = i === this.n - 1; this.primera = i === 0;
    this.e = d.codigo ? null : ESTILOS[d.estilo]; this.sem = i * 17 + 3; this.Q = this.e && this.e.paleta ? this.e.paleta(this.P, this) : {}; if (d.acento && this.Q.fondo) { this.Q.ac = legible(d.acento, this.Q.fondo, 3); this.Q.ac2 = this.Q.acb = this.Q.ac; this.Q.sac = sobre(this.Q.ac); }
    this.tipo = d.tipo; this.bpm = pz.datos.bpm || (this.e && this.e.bpm) || 120; this.ev = []; this.x = {};
    this.fuerza = (this.Q.fondo && lumi(this.Q.fondo) > 0.4) ? -1 : 1;
  }
  pulso(t, k = 7) { const b = 60 / this.bpm, u = ((t - this.tIn) % b + b) % b; return t < this.tIn ? 0 : Math.exp(-u * k); }
  golpeN(t) { return floor(max(0, t - this.tIn) / (60 / this.bpm)); }
  suena(t, tipo, fuerza = 1) { if (!this.oyente) this.ev.push({ t: this.t0 + t, tipo, fuerza }); }
  antes(t) { const { e, G } = this; if (this.esc) { this.esc.fondo(t); G.camara(this.camara(t)); this.esc.capa(t, -9999, 0); } else { e.fondo(this, t); G.camara(this.camara(t)); if (!this.els || !this.els.length || e.decorCon) e.decor(this, t); } this.capaEls(t, "atras"); if (this.esc) this.esc.frente(t); this.capaEls(t, "medio"); }
  despues(t) { const G = this.G; if (this.hud) G.camara(this.camara(t)); this.capaEls(t, "frente"); if (this.esc) this.esc.capa(t, 0, 9999); }
  // bloque de texto en caja
  txt(s, o) { return bloque(this.G, s, o); }
  img(k) { return this.pz.imgs[k]; }
  camara(t) { const c = this.camaraE(t), h = camaraHistoria(this, t); if (h) { c.x = (c.x || 0) + h.x; c.y = (c.y || 0) + h.y; c.z = (c.z || 0) + h.z; c.rz = (c.rz || 0) + h.rz; } return c; }
  camaraE(t) { const c = this.e.cam(this, t), k = this.d.energia ?? 1; if (k === 1) return c; for (const q of ["x", "y", "z", "rx", "ry", "rz"]) if (c[q]) c[q] *= k; c.zoom = 1 + ((c.zoom ?? 1) - 1) * k; return c; }
}
// ---- acomodo: cajas (x,y centro, w,h) para el formato
function region(a) {
  const [W, H] = DISENO[a], v = H > W * 1.1, h = W > H * 1.1, mx = h ? 130 : 84, mt = v ? (H > 1500 ? 190 : 96) : 84, mb = v ? (H > 1500 ? 270 : 110) : 84;
  return { W, H, v, h, c: !v && !h, x0: -W / 2 + mx, x1: W / 2 - mx, y0: -H / 2 + mt, y1: H / 2 - mb, w: W - mx * 2, h_: H - mt - mb, cy: (mt - mb) / 2, u: h ? 1 : v ? (H > 1500 ? 1 : 0.92) : 0.86 };
}
// reparte el área segura según lo que trae la escena. Devuelve {ante,tit,cuerpo,sub}
function zonas(S, { al = 0, kT = 1 } = {}) {
  const R = S.R, d = S.d, hayC = ["lista", "grafica", "imagen", "numero"].includes(S.tipo), z = {}, g = 34 * R.u;
  const ha = d.antetitulo ? 54 * R.u : 0, hs = d.sub ? (R.v ? 150 : 110) * R.u : 0, cx = 0;
  if (R.h && hayC && (d.titulo || d.sub)) {
    const wL = R.w * (S.tipo === "numero" ? 0.46 : 0.42), wR = R.w * 0.52, xL = R.x0 + wL / 2, xR = R.x1 - wR / 2, hT = d.titulo ? min(R.h_ * 0.6, 520) : 0, H = ha + hT + hs + (ha ? g : 0) + (hs ? g : 0);
    let y = R.cy - H / 2; if (ha) { z.ante = [xL, y + ha / 2, wL, ha]; y += ha + g; } if (hT) { z.tit = [xL, y + hT / 2, wL, hT]; y += hT + g; } if (hs) z.sub = [xL, y + hs / 2, wL, hs];
    z.cuerpo = [xR, R.cy, wR, R.h_]; z.col = true; return z;
  }
  const libre = R.h_ - (ha ? ha + g : 0) - (hs ? hs + g : 0), hT = d.titulo ? (hayC ? min(libre * (S.tipo === "numero" ? 0.26 : 0.27), (R.v ? 330 : 230) * kT) : min(libre, R.v ? 900 : R.h ? 560 : 560)) : 0, hC = hayC ? libre - hT - (hT ? g : 0) : 0;
  const H = ha + (ha ? g : 0) + hT + (hC ? (hT ? g : 0) + hC : 0) + (hs ? hs + g : 0); let y = R.cy - H / 2;
  if (ha) { z.ante = [cx, y + ha / 2, R.w, ha]; y += ha + g; } if (hT) { z.tit = [cx, y + hT / 2, R.w, hT]; y += hT + g; } if (hC) { z.cuerpo = [cx, y + hC / 2, R.w, hC]; y += hC + g; } if (hs) z.sub = [cx, y + hs / 2, R.w, hs];
  return z;
}
// ---- estilo base: todo lo que un estilo no redefine sale de aquí
const BASE = {
  bpm: 118, sfx: { titulo: "golpe", item: "pop", num: "impacto", cierre: "impacto" }, post: {}, al: 0, may: false, inter: 1.02, track: 0, tamT: 1, rad: 34,
  cam(S, t) { const k = tr(t, 0, S.dur), p = C.mete(tr(t, S.tOut - 0.12, S.tOut + 0.3)); return { x: deriva(t, S.sem) * 16, y: deriva(t, S.sem + 5) * 14, ry: deriva(t, S.sem + 9) * 0.02, rx: deriva(t, S.sem + 13) * 0.014, zoom: mz(1, 1.07, k) + p * 0.12 }; },
  fondo(S, t) { S.G.limpiar(S.Q.fondo); },
  decor() {}, frente() {},
  ani(S, t, o) { return ANI.sube(t, o); }, aniC(S, t, o) { return ANI.sube(t, { por: "p", paso: 0.045, dur: 0.75, ...o }); },
  brilloT(S, t) { return barrido(t, S.tIn + 1.15, 0.9); },
  panel(S, x, y, w, h, o) { S.G.sombra(x, y + 14, w, h, { r: S.e.rad, difu: 40, c: [0, 0, 0, 0.28], ...o }); S.G.rect(x, y, w, h, { r: S.e.rad, c: S.Q.panel, ...o }); },
  init(S) {
    const { e, d, R, Q } = S, z = S.z = zonas(S, e), al = z.col ? -1 : e.al, X = S.x; if (S.tipo === "cita" && z.tit) { z.tit[1] += 70 * R.u; z.tit[3] -= 150 * R.u; }
    if (z.ante) X.ante = S.txt(d.antetitulo, { f: e.fA || e.fC, tam: 38 * R.u, ancho: z.ante[2], alto: z.ante[3], maxLin: 1, mayus: true, track: e.trackA ?? 0.14, al });
    if (z.tit) X.tit = S.txt(d.titulo, { f: e.fT, tam: (["titulo", "cierre", "cita", "escena"].includes(S.tipo) ? (d.titulo.length < 16 ? (R.h ? 250 : 300) : d.titulo.length < 34 ? (R.h ? 210 : 240) : (R.h ? 180 : 200)) : (R.h ? 110 : 128)) * e.tamT * R.u, ancho: z.tit[2] * (z.col ? 1 : e.kA || 1), alto: z.tit[3], mayus: e.may, inter: e.inter, track: e.track, al, maxLin: S.tipo === "titulo" ? 6 : 4, cont: e.cont, hueco: e.hueco });
    if (z.sub) X.sub = S.txt(d.sub, { f: e.fC, tam: (R.h ? 50 : 62) * (d.sub.length < 26 ? 1.2 : 1) * R.u, ancho: z.sub[2] * (z.col ? 1 : 0.94), alto: z.sub[3], inter: 1.22, al, maxLin: 3 });
    e["init_" + S.tipo] && e["init_" + S.tipo](S);
    if (X.car) return;
    // apretar: si el título ocupa menos que su caja, se junta el grupo para que no queden huecos
    if (X.tit && !z.col && z.cuerpo && X.Hc) { const g = 54 * R.u, hs = X.sub ? X.sub.H + g : 0, ha = X.ante ? X.ante.H + 30 * R.u : 0, T = ha + X.tit.H + g + X.Hc + hs; let y = R.cy - T / 2; if (X.ante) z.ante[1] = y + X.ante.H / 2 - (e.cont ? 24 : 0); y += ha; z.tit[1] = y + X.tit.H / 2; y += X.tit.H + g; S.x.dyC = y + X.Hc / 2 - z.cuerpo[1]; if (S.tipo === "numero") { X.ny += S.x.dyC; X.ey += S.x.dyC; } y += X.Hc + g; if (X.sub) z.sub[1] = y + X.sub.H / 2; }
    else if (X.tit && !z.col) { const sob = z.tit[3] - X.tit.H; if (sob > 0) { const c = !!z.cuerpo, q = c ? sob * 0.5 : sob / 2; if (c) { z.ante && (z.ante[1] += q); z.tit[1] += 0; z.cuerpo[1] -= q * 0.0; } else { z.ante && (z.ante[1] += q); z.sub && (z.sub[1] -= q); } } }
    if (e.cont && X.ante && X.tit && !z.cuerpo) z.ante[1] = z.tit[1] - X.tit.H / 2 - X.tit.em * 0.4 - X.ante.H * 0.7;
    if (X.tit && z.col) { const sob = z.tit[3] - X.tit.H; z.ante && (z.ante[1] += sob / 2); z.sub && (z.sub[1] -= sob / 2 - (X.sub.H - z.sub[3]) / 2); }
  },
  xAl(S, b, z) { const al = b.al; return al < 0 ? z[0] - z[2] / 2 + b.W / 2 : al > 0 ? z[0] + z[2] / 2 - b.W / 2 : z[0]; },
  eventos(S) {
    const s = S.e.sfx, t = S.tIn; if (S.tipo === "escena") { if (S.d.titulo) S.suena(S.tTxt, s.titulo, 1); } else if (S.tipo === "titulo" || S.tipo === "cita") S.suena(t + 0.12, s.titulo, 2); else if (S.d.titulo) S.suena(t + 0.1, "swish", 1);
    if (S.tipo === "lista") S.d.items.forEach((_, i) => S.suena(S.tItem(i), s.item, 1)); if (S.tipo === "grafica") S.d.datos.forEach((_, i) => S.suena(S.tItem(i), s.item, 1));
    if (S.tipo === "numero") { S.suena(t + 0.2, "riser", 1); S.suena(S.tNum, s.num, 2); } if (S.tipo === "imagen") S.suena(t + 0.15, "whoosh", 2); if (S.tipo === "cierre") { S.suena(t + 0.1, s.cierre, 3); if (S.d.cta) S.suena(t + 0.75, "pop", 1); }
  },
  textos(S, t) {
    const { e, G, Q, x: X, z } = S, u = t - S.tIn;
    if (X.ante) { G.texto(X.ante, e.xAl ? e.xAl(S, X.ante, z.ante) : z.ante[0], z.ante[1], { c: Q.ac }, e.aniC(S, u, { ini: 0.02, por: "l", paso: 0.016 })); }
    if (X.tit) G.texto(X.tit, e.xAl(S, X.tit, z.tit), z.tit[1], { c: Q.tx, c2: Q.txb, ce: Q.ac, ce2: Q.acb, s: 1 + S.pulso(t, 6) * 0.012 }, junta(e.ani(S, u, { ini: 0.06, por: X.tit.ng > 34 ? "p" : "l", paso: X.tit.ng > 34 ? 0.06 : min(0.03, 0.75 / X.tit.ng) }), e.brilloT && e.brilloT(S, t)));
    if (X.sub) G.texto(X.sub, e.xAl(S, X.sub, z.sub), z.sub[1], { c: Q.tx2, ce: Q.ac }, e.aniC(S, u, { ini: 0.42 }));
  },
  dib(S, t) {
    const { e, G } = S; S.antes(t); const R = S.R; if (S.hud) G.camara(S.camaraE(t)); if (R.dx) G.mete(trs(R.dx)); const tI = S.tIn; if (S.tTxt !== S.tIn) S.tIn = S.tTxt;
    if (S.tipo === "escena") { if (t >= S.tIn - 0.05 || G.seco) e.textos(S, t); } else { const f = e["dib_" + S.tipo]; if (f) f(S, t); if (!f || f === BASE["dib_" + S.tipo]) e.textos(S, t); }
    S.tIn = tI; if (R.dx) G.saca(); if (!S.esc) e.frente(S, t); S.despues(t);
  },
  // ---- lista
  init_lista(S) {
    const { e, d, R, z } = S, n = d.items.length, [cx, cy, w, h] = z.cuerpo, g = 26 * R.u, two = R.c && n > 3, cols = (R.h && !z.col && n >= 3) ? min(n, 4) : 1, rows = Math.ceil(n / cols);
    const hi = min((h - g * (rows - 1)) / rows, (cols > 1 ? 360 : R.h ? 196 : R.v ? 310 - n * 14 : 190) * (cols > 1 ? 1 : R.u)), wi = (w - g * (cols - 1)) / cols, H = hi * rows + g * (rows - 1); S.x.Hc = H;
    S.x.it = d.items.map((s, i) => { const o = typeof s === "string" ? { t: s } : { t: s.titulo || s.t || s.texto || "", s: s.texto && s.titulo ? s.texto : s.sub }; const c = i % cols, r = floor(i / cols); const tx0 = hi * 0.92;
      const b = S.txt(o.t, { f: e.fL || e.fC, tam: min(76 * R.u, hi * (o.s ? 0.32 : 0.46)), ancho: cols > 1 ? wi - 70 : wi - tx0 - hi * 0.22, alto: cols > 1 ? hi * 0.4 : hi * (o.s ? 0.46 : 0.8), maxLin: cols > 1 ? 3 : 2, al: cols > 1 ? 0 : -1, mayus: e.mayL });
      const b2 = o.s ? S.txt(o.s, { f: e.fC, tam: min(40 * R.u, hi * 0.21), ancho: cols > 1 ? wi - 70 : wi - tx0 - hi * 0.22, alto: hi * 0.34, maxLin: 2, al: cols > 1 ? 0 : -1 }) : null;
      return { b, b2, x: cx - w / 2 + wi / 2 + c * (wi + g), y: cy - H / 2 + hi / 2 + r * (hi + g), w: wi, h: hi, cols, num: S.txt(String(i + 1), { f: e.fN || e.fT, tam: hi * 0.42, ancho: hi, alto: hi, maxLin: 1 }) }; });
  },
  dib_lista(S, t) {
    const { e, G, Q } = S;
    S.x.it.forEach((q, i) => {
      const u = t - S.tItem(i); if (u < 0 && !G.seco) return; const k = res(u, 1.7, 0.58), v = t - S.tIn;
      const hi = S.golpeN(t) % S.x.it.length === i && u > 0.7 ? S.pulso(t, 5) : 0; G.mete(trs(q.x + (1 - k) * 260 * (q.cols > 1 ? 0 : 1) + hi * 14, q.y + (S.x.dyC || 0) + (q.cols > 1 ? (1 - k) * 220 : 0) + sin(v * 1.5 + i * 1.1) * 4, (1 - k) * -340 + hi * 40, 0, (1 - k) * -0.7, 0, 1 + hi * 0.025)); const al = G.alfa; G.alfa = tr(u, 0, 0.14);
      e.panel(S, 0, 0, q.w, q.h, { i, u });
      const bx = q.cols > 1 ? 0 : -q.w / 2 + q.h * 0.48, by = q.cols > 1 ? -q.h * 0.26 : 0, bd = q.cols > 1 ? q.h * 0.3 : q.h * 0.56;
      e.vineta(S, bx, by, bd, i, u, q);
      const xt = q.cols > 1 ? 0 : -q.w / 2 + q.h * 0.92 + q.b.W / 2, yt = q.cols > 1 ? q.h * 0.1 : q.b2 ? -q.b2.H * 0.58 : 0;
      G.texto(q.b, xt, yt, { c: Q.ptx || Q.tx, ce: Q.pac || Q.ac }, ANI.sube(u - 0.12, { por: "p", paso: 0.05, dur: 0.6 }));
      if (q.b2) G.texto(q.b2, q.cols > 1 ? 0 : -q.w / 2 + q.h * 0.92 + q.b2.W / 2, yt + q.b.H * 0.5 + q.b2.H * 0.58, { c: Q.ptx2 || Q.tx2, ce: Q.ac }, ANI.sube(u - 0.25, { por: "p", paso: 0.03 }));
      G.alfa = al; G.saca();
    });
  },
  vineta(S, x, y, d, i, u, q) { const k = res(u - 0.1, 2.4, 0.42); S.G.circ(x, y, d * k, { c: S.Q.ac, c2: S.Q.ac2 || S.Q.ac, ang: 0.8 }); S.G.texto(q.num, x, y, { c: S.Q.sac || sobre(S.Q.ac), s: k * min(1, d / q.num.tam * 0.6) }); },
  // ---- número
  init_numero(S) {
    const { e, d, R, z } = S, [cx, cy, w, h] = z.cuerpo, dec = decimales(d.valor), s = (d.prefijo || "") + fmtNum(d.valor, dec) + (d.sufijo || "");
    const hN = d.etiqueta ? h * 0.66 : h * 0.86; S.x.num = odo(S, s, { f: e.fN || e.fT, tam: 520 * R.u * (e.tamN || 1), ancho: w * 0.98 * (z.col ? 1 : e.kA || 1), alto: min(hN, 460) });
    S.x.et = d.etiqueta ? S.txt(d.etiqueta, { f: e.fC, tam: 72 * R.u, ancho: w * 0.94, alto: 190, maxLin: 3, inter: 1.15, mayus: e.mayL }) : null;
    const H = S.x.num.H + (S.x.et ? S.x.et.H + 40 : 0); S.x.ny = cy - H / 2 + S.x.num.H / 2; S.x.ey = cy + H / 2 - (S.x.et ? S.x.et.H / 2 : 0); S.x.nx = cx; if ((e.padN ?? 80) >= 0 && !z.col) S.x.Hc = H + (e.padN ?? 80); S.tNum = S.tIn + min(1.35, S.dur * 0.5);
  },
  dib_numero(S, t) {
    const { e, G, Q, x: X } = S, u = t - S.tIn, g = golpe(t - S.tNum, 3.2, 0.22) * 0.1;
    e.aro && e.aro(S, t);
    odoDib(S, X.num, X.nx, X.ny, tr(u, 0, S.tNum - S.tIn), { c: Q.ac, c2: Q.acb || Q.ac2, s: 1 + g, a: tr(u, 0, 0.15) });
    if (X.et) G.texto(X.et, X.nx, X.ey, { c: Q.tx, ce: Q.ac }, e.aniC(S, u, { ini: 0.3 }));
  },
  // ---- gráfica (barras o línea)
  init_grafica(S) {
    const { e, d, R, z } = S, [cx, cy, w, h] = z.cuerpo, D = d.datos.map((p) => Array.isArray(p) ? { n: String(p[0]), v: Number(p[1]) } : { n: String(p.etiqueta ?? p.nombre ?? ""), v: Number(p.valor) }), n = D.length, mxv = max(...D.map((q) => q.v), 1e-9);
    const modo = d.grafica || (n > 7 ? "linea" : "barras"), hE = 74 * R.u, hV = 124 * R.u, wi = w / n, dec = max(...D.map((q) => decimales(q.v))); S.x.mx = mxv; S.x.modo = modo;
    S.x.gr = D.map((q, i) => ({ ...q, k: max(0, q.v) / mxv, x: cx - w / 2 + wi * (i + 0.5), w: min(wi * 0.66, 150), y1: cy + h / 2 - hE, h: max(0.02, max(0, q.v) / mxv) * (h - hE - hV), en: S.txt(q.n, { f: e.fC, tam: 40 * R.u, ancho: wi * 0.98, alto: hE * 0.9, maxLin: 2 }), ev: S.txt((d.prefijo || "") + fmtNum(q.v, dec) + (d.sufijo || ""), { f: e.fN || e.fT, tam: 56 * R.u, ancho: wi * 0.96, alto: 66 * R.u, maxLin: 1 }) }));
    S.x.box = [cx, cy, w, h]; S.x.top = D.reduce((a, q, i) => (q.v > D[a].v ? i : a), 0);
  },
  barra(S, q, i, k) { S.G.rect(q.x, q.y1 - q.h * k / 2, q.w, q.h * k, { r: min(18, q.w * 0.2), c: i === S.x.top ? S.Q.ac : S.Q.acs || conA(S.Q.ac, 0.55), c2: i === S.x.top ? (S.Q.ac2 || S.Q.ac) : undefined }); },
  dib_grafica(S, t) {
    const { e, G, Q, x: X } = S, [cx, cy, w, h] = X.box, u = t - S.tIn, y0 = X.gr[0].y1;
    G.rect(cx, y0 + 2, w * C.sale(tr(u, 0, 0.7)), 4, { r: 2, c: conA(Q.tx, 0.35) });
    if (X.modo === "linea") {
      const pts = X.gr.map((q) => [q.x, q.y1 - q.h]), N = pts.length - 1, av = C.ida2(tr(u, 0.15, 0.15 + min(1.5, S.dur * 0.55))) * N;
      const nc = 72, xa = pts[0][0], xb = pts[N][0], dx = (xb - xa) / nc; for (let c = 0; c < nc; c++) { const f = (c + 0.5) / nc * N; if (f > av) break; const i = min(N - 1, floor(f)), y = mz(pts[i][1], pts[i + 1][1], f - i); G.rect(xa + (c + 0.5) * dx, (y + y0) / 2, dx * 0.7, max(1, y0 - y), { r: 3, c: conA(Q.ac, 0.36), c2: conA(Q.ac, 0.03) }); }
      for (let i = 0; i < N; i++) { const k = lim(av - i); if (k <= 0) break; const [a, b] = [pts[i], pts[i + 1]], x1 = mz(a[0], b[0], k), y1 = mz(a[1], b[1], k); G.linea(a[0], a[1], x1, y1, 14, { c: Q.ac }); if (k < 1 || i === N - 1) G.halo(x1, y1, 150 * (1 + 0.2 * sin(u * 9)), { c: conA(Q.ac, 0.5) }), G.circ(x1, y1, 34, { c: Q.tx }); }
      X.gr.forEach((q, i) => { const k = res(u - 0.15 - i * 0.12, 2.2, 0.5); if (av >= i - 0.02) G.circ(q.x, q.y1 - q.h, 22 * k, { c: Q.tx }); if (i === X.top || i === N) G.texto(q.ev, q.x, q.y1 - q.h - 58, { c: Q.tx, s: max(0, res(u - 1 - i * 0.02, 2.3, 0.45)) }); G.texto(q.en, q.x, q.y1 + 44, { c: Q.tx2, a: k }); });
      return;
    }
    X.gr.forEach((q, i) => { const uu = t - S.tItem(i), k = max(0, res(uu, 1.5, 0.6)) * (1 + (i === X.top ? 0.035 : 0.015) * S.pulso(t - i * 0.05, 5)); e.barra(S, q, i, k, uu); G.texto(q.ev, q.x, q.y1 - q.h * k - 42, { c: Q.tv || (i === X.top && contraste(Q.ac, Q.fondo) > 2.4 ? Q.ac : Q.tx), a: tr(uu, 0.1, 0.3), s: i === X.top ? 1 + golpe(uu - 0.7, 3, 0.25) * 0.25 : 1 }); G.texto(q.en, q.x, q.y1 + 46, { c: Q.tx2, a: tr(uu, 0, 0.3) }); });
  },
  // ---- imagen
  init_imagen(S) { const T = S.img(S.d.imagen), [cx, cy, w, h] = S.z.cuerpo; const k = T ? T.w / T.h : 1; let iw = w, ih = w / k; if (ih > h) { ih = h; iw = h * k; } S.x.im = { T, x: cx, y: cy, w: iw, h: ih, mov: k < 0.75 }; },
  dib_imagen(S, t) {
    const { e, G } = S, q = S.x.im, u = t - S.tIn, k = res(u, 1.3, 0.62); if (!q.T) return;
    G.mete(trs(q.x, q.y + (1 - k) * 420 + sin(u * 1.3) * 8, (1 - k) * -500, (1 - k) * -0.6 + sin(u * 0.9) * 0.02, (1 - k) * 0.8 + sin(u * 0.7) * 0.07, (1 - k) * 0.12)); const al = G.alfa; G.alfa = tr(u, 0, 0.12); e.foto(S, q, u); G.alfa = al; G.saca();
  },
  foto(S, q, u) { const G = S.G, r = q.mov ? 54 : 30; G.sombra(0, 30, q.w, q.h, { r, difu: 70, c: [0, 0, 0, 0.45] }); G.imagen(q.T, 0, 0, q.w, q.h, { r, acerca: 1 + 0.05 * tr(u, 0, 4) }); G.marco(0, 0, q.w, q.h, { r, borde: 3, c: conA(BLANCO, 0.35) }); },
  // ---- cita
  init_cita(S) { S.x.com = S.txt("“", { f: S.e.fT, tam: 420 * S.R.u, ancho: 600, alto: 600 }); },
  dib_cita(S, t) { const u = t - S.tIn, k = res(u, 1.6, 0.5), z = S.z.tit; S.G.texto(S.x.com, S.e.xAl(S, S.x.tit, z) - (S.x.tit.al < 0 ? S.x.tit.W / 2 - 90 : 0), z[1] - S.x.tit.H / 2 - 20 * S.R.u, { c: conA(S.Q.ac, 0.9), s: k }); },
  // ---- cierre: logo (o nombre), frase y botón
  init_cierre(S) {
    const { e, d, R, z } = S, X = S.x, L = S.pz.logo; X.partes = []; const g = 46 * R.u;
    const hL = L ? (R.v ? 300 : 220) * R.u : 0, nom = !d.titulo && !L ? S.pz.datos.marca.nombre : null;
    if (nom) { X.tit = S.txt(nom, { f: e.fT, tam: 190 * R.u * e.tamT, ancho: R.w, alto: 420, mayus: e.may, inter: e.inter, track: e.track, maxLin: 3, cont: e.cont, hueco: e.hueco }); S.z.tit = [0, 0, R.w, X.tit.H]; }
    else if (X.tit) { X.tit = S.txt(d.titulo, { f: e.fT, kk: 1, tam: (R.v ? 150 : 124) * (d.titulo.length < 12 ? 1.5 : d.titulo.length < 22 ? 1.2 : 1) * e.tamT * R.u, ancho: R.w * (e.kA || 1), alto: R.h_ * (L ? 0.36 : 0.44), mayus: e.may, inter: e.inter, track: e.track, maxLin: 4, cont: e.cont, hueco: e.hueco }); }
    if (d.cta) { X.cta = S.txt(d.cta, { f: e.fB || e.fL || e.fC, tam: 62 * R.u, ancho: R.w * 0.8, alto: 80 * R.u, maxLin: 1 }); X.cw = X.cta.W + 120 * R.u; X.ch = 132 * R.u; }
    if (X.sub) X.sub = S.txt(d.sub, { f: e.fC, tam: 52 * R.u, ancho: R.w * 0.9 * (e.kA || 1), alto: 130 * R.u, inter: 1.22, maxLin: 3 });
    const H = [hL, X.tit ? X.tit.H : 0, X.sub ? X.sub.H : 0, X.cta ? X.ch : 0].filter(Boolean); const cy6 = R.zona ? R.cy : R.cy * 0.6; let y = cy6 - (H.reduce((a, b) => a + b, 0) + g * (H.length - 1)) / 2;
    if (hL) { const k = L.w / L.h, w = min(hL * k, R.w * 0.8); X.lg = [0, y + hL / 2, w, w / k]; y += hL + g; } if (X.tit) { S.z.tit = [0, y + X.tit.H / 2, R.w, X.tit.H]; y += X.tit.H + g; } if (X.sub) { S.z.sub = [0, y + X.sub.H / 2, R.w, X.sub.H]; y += X.sub.H + g; } if (X.cta) X.cy = y + X.ch / 2;
    if (S.d.antetitulo) S.z.ante[1] = cy6 - (H.reduce((a, b) => a + b, 0) + g * (H.length - 1)) / 2 - 60;
  },
  boton(S, x, y, w, h, k, t) { const { G, Q } = S, p = S.pulso(t, 5); G.halo(x, y, w * 1.5, { c: conA(Q.ac, 0.22 * k + 0.12 * p), achata: 0.4 }); G.sombra(x, y + 12, w * k, h, { r: h / 2, difu: 34, c: [0, 0, 0, 0.3] }); G.rect(x, y, w * k, h, { r: h / 2, c: Q.ac, c2: Q.ac2 || Q.ac, ang: 1.57, barrido: (t * 0.55) % 1.6 - 0.3, abarrido: 0.12 }); },
  dib_cierre(S, t) {
    const { e, G, Q, x: X } = S, u = t - S.tIn;
    if (X.lg) { const k = res(u - 0.02, 1.9, 0.45), p = S.pulso(t, 6) * 0.025; G.halo(0, X.lg[1], X.lg[2] * 2.2, { c: conA(Q.ac, 0.3 * k), achata: 0.6 }); G.inst(1, S.pz.logo, X.lg[0], X.lg[1], X.lg[2], X.lg[3], { s: mz(0.3, 1, k) + p, rz: (1 - k) * -0.3, a: tr(u, 0, 0.1), c2: CERO }); }
    if (X.cta) { const k = max(0.001, res(u - 0.7, 2, 0.5)), p = S.pulso(t, 5) * 0.03; if (u > 0.7 || G.seco) { G.mete(trs(0, X.cy, 0, 0, 0, 0, 1 + p)); e.boton(S, 0, 0, X.cw, X.ch, k, t); G.texto(X.cta, 0, 0, { z: 22, c: Q.sac || sobre(Q.ac), a: tr(u, 0.8, 1) }); G.saca(); } }
  },
};
// ---- odómetro: los dígitos ruedan (con desenfoque real) hasta el valor
function odo(S, s, o) { o = { ...o, tam: min(o.tam, o.alto, o.ancho / ancho1(o.f, s, 0)) }; const b = bloque(S.G, "0123456789" + s.replace(/\d/g, ""), { ...o, ancho: 1e6, maxLin: 1, inter: 1 }); const G = Object.fromEntries(b.glifos.map((g) => [g.ch, g])); const cs = Array.from(s).map((ch) => ({ ch, d: /\d/.test(ch) ? +ch : -1, w: /\d/.test(ch) ? G[ch].w * 1.02 : ch === " " ? b.tam * 0.25 : (G[ch] ? G[ch].w : b.tam * 0.3) })); const W = cs.reduce((a, c) => a + c.w, 0), k = min(1, o.ancho / W, o.alto / b.tam); let x = -W / 2; for (const c of cs) { c.x = x + c.w / 2; x += c.w; } return { b, cs, k, W: W * k, H: b.tam * k * 0.86, tam: b.tam * k }; }
function odoDib(S, n, x, y, av, o) {
  const G = S.G, b = n.b, H = b.chh, nd = n.cs.filter((c) => c.d >= 0).length; let di = 0; G.mete(trs(x, y, 0, 0, 0, 0, n.k * (o.s ?? 1)));
  n.cs.forEach((c) => {
    if (c.ch === " ") return; const u = b.un.get(c.ch); const base = { c: o.c, c2: o.c2, a: o.a, luz: o.luz || 0, lod: o.lod || 0 };
    if (c.d < 0) { if (u) G.inst(0, b.tex, c.x, 0, b.cw(c.ch), H, { ...base, uv: u.uv }); return; }
    const j = di++, kk = C.sale(tr(av, j * 0.06, 0.62 + 0.38 * (j + 1) / nd)), vueltas = 1 + (j > 0 ? 1 : 0) + min(j, 2), pos = (c.d + vueltas * 10) * kk, f = pos - floor(pos), d0 = floor(pos) % 10, d1 = (d0 + 1) % 10, paso = b.tam * 1.02;
    for (const [dg, dy] of [[d0, -f * paso], [d1, (1 - f) * paso]]) { if (abs(dy) > b.tam * 1.15) continue; const ch = String(dg), w = b.cw(ch); if (pos >= c.d + vueltas * 10 - 1e-6 && dy !== 0 && dg !== c.d) continue; G.inst(0, b.tex, c.x, dy, w, H, { ...base, uv: b.un.get(ch).uv, clip: [-9, 9, (-0.52 * b.tam - dy + H / 2) / H, (0.5 * b.tam - dy + H / 2) / H] }); }
  });
  G.saca();
}

class Pieza {
  constructor(cv, datos, { W, H, ss = 1, vista = false, fuentes = {} }) { this.datos = datos; this.fuentesB64 = fuentes; this.vista = vista; this.G = new Grafico(cv, W, H, { ss, vista, dis: DISENO[datos.aspecto] }); this.fps = datos.fps || 30; this.OBT = 0.5; this.maxN = vista ? 5 : 16; }
  async preparar() {
    const D = this.datos; this.P = paleta(D.marca); this.R = region(D.aspecto); this.imgs = {};
    const usa = new Set(); this.atlas = new Atlas(this.G); if (D.escenas.some((s) => s.elementos && s.elementos.length || s.escenario)) for (const f of ["bricolage", "archivoblack", "outfit600", "londrina"]) usa.add(f); for (const s of D.escenas) if (s.codigo && s.params && s.params.fuentes) for (const f of s.params.fuentes) usa.add(f); for (const s of D.escenas) if (ESTILOS[s.estilo]) for (const f of ESTILOS[s.estilo].fuentes) usa.add(f);
    const urlsD = []; const busca = (x) => { if (typeof x === "string") { if (x.startsWith("data:image")) urlsD.push(x); } else if (x && typeof x === "object") for (const k in x) busca(x[k]); }; busca(D.dibujos || {}); for (const s of D.escenas) busca(s.elementos || []); const urls = new Set([...D.escenas.flatMap((s) => [s.imagen, ...(s.imagenes || [])]).filter(Boolean), ...urlsD]), mx = this.vista ? 1200 : 2048;
    await Promise.all([cargarFuentes([...usa], this.fuentesB64), ...[...urls].map(async (u) => { this.imgs[u] = this.G.textura(aCanvas(await cargarImg(u), mx)); }), D.marca.logo ? cargarImg(D.marca.logo).then((i) => { this.logo = this.G.textura(aCanvas(i, 1024)); }) : 0]);
    let t = 0; this.E = []; const n = D.escenas.length;
    for (let i = 0; i < n; i++) { const s = D.escenas[i]; const ent = i ? this.dt(i) / 2 : 0, sal = i < n - 1 ? this.dt(i + 1) / 2 : 0; const S = new Escena(this, i, s, t - ent, s.dur + ent + sal); S.corte = t; S.tIn = i ? ent * 0.4 : -(0.34 + min(1.4, String(s.titulo || "").split(/\s+/).length * 0.1)); if (!i && s.codigo) S.tIn = 0; S.tOut = S.dur - sal; S.ent = ent; S.sal = sal; this.E.push(S); t += s.dur; }
    this.dur = t;
    for (const S of this.E) {
      if (!S.e) { await this.prepCodigo(S); continue; }
      const it = S.d.items || S.d.datos, n2 = it ? it.length : 1, paso = min(S.e.paso || 0.2, max(0.06, (S.d.dur - 1.3) / max(1, n2))); S.tItem = (i) => S.tIn + 0.28 + i * paso; S.tNum = S.tIn + 1;
      S.preparaElementos(); if (S.e.film && !S.esc) S.esc = new Escenario(S, "plano"); S.tTxt = S.d.en_texto !== undefined ? S.cuando(S.d.en_texto, 0) : S.tIn; S.e.init(S); const tI = S.tIn; S.e.eventos(S); S.tIn = tI; if (S.camL.some((c) => c.hace !== "quieta")) S.hud = true; S.oyente = true;
    }
    this.atlas.sube(); this.precompila(); return this;
  }
  async prepCodigo(S) {                                   // escena con código propio: mismo contrato que el motor de escenas
    const f = (typeof MOV_CODIGO !== "undefined" ? MOV_CODIGO : {})[S.i]; if (!f) throw new Error("Falta el código de la escena " + (S.i + 1)); const G = this.G, cv = document.createElement("canvas"); cv.width = G.W; cv.height = G.H; const el = f(); const k = min(G.W, G.H) / 1080;
    const capas = [cv], peli = this.E.map((E) => { const v = E.d.voz, b = E.corte + (v ? v.t0 : 0); return { t0: E.corte, t1: E.corte + E.d.dur, texto: v ? v.texto : "", palabras: v ? v.palabras.map((p) => [p[0], b + p[1], b + p[2]]) : [] }; }), ctx = { cache: this.cacheU || (this.cacheU = {}), compartido: this.datos.escenas[0].params || {}, t0: S.t0, total: this.dur, pelicula: peli, W: G.W, H: G.H, fps: this.fps, dur: S.dur, escala: k, supermuestreo: 1, salida: [G.W, G.H], vista_previa: this.vista, modo: "lienzo", params: S.d.params || {}, recursos: S.d.recursos || {}, semilla: 1, lienzo: cv, THREE: window.THREE, px: (v) => v * k, capa: () => { const c = document.createElement("canvas"); c.width = G.W; c.height = G.H; capas.push(c); return c; },
      renderer3d: (op = {}) => { const c = capas.length === 1 && !cv.usado ? cv : ctx.capa(); cv.usado = true; const r = new window.THREE.WebGLRenderer({ canvas: c, alpha: true, premultipliedAlpha: true, antialias: true, preserveDrawingBuffer: true, ...op }); r.setPixelRatio(1); r.setSize(G.W, G.H, false); r.setClearColor(0, 0); return r; },
      cargarImagen: cargarImg, svgImagen: (s) => cargarImg("data:image/svg+xml;charset=utf-8," + encodeURIComponent(s)), cargarFuente: async () => {}, azar: (s = 0) => { let i = 0; return () => hash(s, i++, 5); }, hash: (...a) => hash(...a.map((v) => Math.round(v * 1000))), ruido, limitar: lim, mezcla: mz, tramo: tr, rgba: (h, a) => { const c = hex(h); return `rgba(${c.slice(0, 3).map((v) => Math.round(v * 255)).join()},${a})`; }, resorte: (t, { frecuencia = 2.2, amortiguacion = 0.5 } = {}) => res(t, frecuencia, amortiguacion),
      ease: { lineal: (k) => k, entrada: (k) => k * k * k, salida: (k) => 1 - pow(1 - k, 3), suave, salidaExpo: C.sale, salidaBack: C.pasa, entradaBack: C.antes, salidaElastica: (k) => res(k * 1.6, 2, 0.3), rebote: (k) => res(k * 1.6, 2, 0.4) } };
    if (el.iniciar) await el.iniciar(ctx); const tx = []; S.Q = { fondo: hex(S.d.fondo || "#0b0b12") };
    S.e = { post: S.d.post || {}, trans: ["corte"], dib: (S2, t) => { if (G.seco) return; el.dibujar(lim(t, 0, S.dur)); G.limpiar(S.Q.fondo); G.camara({}); capas.forEach((c, i) => { if (!tx[i]) tx[i] = G.textura(c, 0, 0, { mips: false }); else G.resubir(tx[i], c); G.inst(1, tx[i], 0, 0, G.DW, G.DH, { c2: CERO }); }); G.vaciar(); } };
    S.rap = el.rapidos ? (t) => el.rapidos(t) : null; if (el.eventos) for (const e of el.eventos() || []) S.ev.push({ t: S.t0 + e.t, tipo: e.tipo, fuerza: e.fuerza || 1 });
  }
  precompila() {                                          // todos los programas de la pieza, en paralelo y antes del primer cuadro
    const G = this.G; for (const [a, v, f] of [["q", VS_Q, FS_Q], ["final", VS_F, FS_FINAL], ["copia", VS_F, FS_COPIA], ["baja", VS_F, FS_BAJA], ["sube", VS_F, FS_SUBE], ["acum", VS_F, FS_ACUM], ["pant", VS_F, FS_PANT]]) G.lanza(a, v, f);
    if (!this.vista) G.lanza("yuv", VS_F, FS_YUV); for (let i = 1; i < this.E.length; i++) G.lanza("t_" + this.tid(i), VS_F, this.srcT(TRANS[this.tid(i)]));
    G.lanzando = true; G.hayMalla = false; for (const S of this.E) if (S.tipo) { G.seco = []; G.M = ID; G.pila = []; G.alfa = 1; S.e.dib(S, 0.8); G.seco = null; } G.lanzando = false; if (G.hayMalla) G.lanza("m", VS_M, FS_M); if (this.atlas.hojas.length) { G.lanza("tri", VS_T, FS_T); G.lanza("trit", VS_TT, FS_TT); }
  }
  srcT(T) { return FS_COMUN + GL_RUIDO + T_COMUN + T.g + "\nvoid main(){ vec2 q=(uv-.5)*res/min(res.x,res.y); o=vec4(tra(uv,q),1.); }"; }
  sigue(i) { const a = this.datos.escenas[i], b = this.datos.escenas[i - 1]; return !!(a && b && a.codigo && b.codigo && a.params && a.params.continuo && b.params && b.params.continuo); }
  tid(i) { const s = this.datos.escenas[i], e = ESTILOS[s.estilo] || { trans: ["corte"] }; return s.transicion && TRANS[s.transicion] ? s.transicion : e.trans[i % e.trans.length]; }
  dt(i) { if (this.sigue(i)) return 0; const m = min(this.datos.escenas[i].dur, this.datos.escenas[i - 1].dur); return min(TRANS[this.tid(i)].dur, m * 0.55); }
  eventos() {
    const ev = [], sube = { whoosh: 1, swish: 1, glitch: 1, golpe: 2, cristal: 1 };
    this.E.forEach((S, i) => { if (i && !this.sigue(i)) { const T = TRANS[this.tid(i)]; ev.push({ t: S.corte, tipo: T.sfx, fuerza: sube[T.sfx] || 1, corte: true }); } ev.push(...S.ev); });
    return ev.filter((e) => e.t >= -0.5 && e.t < this.dur - 0.15).map((e) => ({ ...e, t: max(0, e.t) })).sort((a, b) => a.t - b.t);
  }
  activas(t) { const A = []; for (const S of this.E) if (t >= S.t0 - 1e-6 && t < S.t0 + S.dur + (S.ultima ? 1 : 0)) A.push(S); if (A.length > 1 && this.sigue(A[1].i)) return [A[1]]; return A.length ? A.slice(0, 2) : [t < 0 ? this.E[0] : this.E[this.E.length - 1]]; }
  mideQ(S, t) { const k = floor(t * this.fps / 2 + 1e-6), c = S.memQ || (S.memQ = new Map()); let r = c.get(k); if (!r) { r = this.mide(S, (k * 2 + 1) / this.fps); c.set(k, r); if (c.size > 8) c.delete(c.keys().next().value); } return r; }
  mide(S, t) {                                             // px que recorre lo más rápido de la escena en un obturador (en seco, sin GPU)
    const G = this.G, h = this.OBT / this.fps / 2, rec = (tt) => { G.seco = []; G.M = ID; G.pila = []; G.alfa = 1; G.ranura = 9; S.e.dib(S, tt); const r = G.seco; G.seco = null; return r; };
    G.hayMalla = false; const a = rec(t - h), b = rec(t + h); let mx = 0; const n = min(a.length, b.length);
    if (a.length === b.length) for (let i = 0; i < n; i += 5) { if (a[i] < 0.06 || b[i] < 0.06) continue; let vis = false; for (let j = 1; j < 5; j += 2) if (abs(b[i + j]) < 1.1 && abs(b[i + j + 1]) < 1.1) vis = true; if (!vis) continue; for (let j = 1; j < 5; j += 2) { const d = Math.hypot((b[i + j] - a[i + j]) * G.W, (b[i + j + 1] - a[i + j + 1]) * G.H) / 2; if (d > mx && d < G.W * 1.5) mx = d; } }
    return { px: mx, malla: G.hayMalla };
  }
  pinta(S, t, id, N, ss) {
    const G = this.G; G.dst = G.tgt("esc" + id, G.W * G.ss, G.H * G.ss, { prof: true }); G.vw = Math.round(G.W * ss); G.vh = Math.round(G.H * ss); G.ranura = id; G.sello = this.cq + ":" + S.i; G.M = ID; G.pila = []; G.alfa = 1; G.lote = null; G.borroso = null;
    S.e.dib(S, t); G.vaciar(); return [G.vw / G.dst.w, G.vh / G.dst.h];
  }
  dibujar(t, cuadro) {
    const G = this.G, gl = G.gl, A = this.activas(t), B = A[1]; this.cq = cuadro; const T = B ? TRANS[this.tid(B.i)] : null;
    let mp = 0, malla = false; for (const S of A) { if (S.rap) { mp = max(mp, (S.rap(t - S.t0) || 0) * 4); continue; } const r = this.mideQ(S, t - S.t0); mp = max(mp, r.px); malla = malla || r.malla; }
    const esc = 1080 / min(G.W, G.H); let N = Math.ceil(mp * (this.vista ? 0.2 : A.some((S) => S.els && S.els.length) ? 0.2 : 0.28)); if (A.some((S) => S.els && S.els.length)) N = min(N, 10); if (T) N = max(N, this.vista ? Math.ceil(T.n / 3) : T.n); if (malla) N = max(N, this.vista ? 2 : 4); N = lim(N, 1, this.limN || this.maxN); this.N = N;
    const ss = N >= 5 ? 1 : G.ss, acc = G.tgt("acc", G.W, G.H), PA = G.prog("acum", VS_F, FS_ACUM);
    gl.bindFramebuffer(gl.FRAMEBUFFER, acc.f); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
    for (let k = 0; k < N; k++) {
      const ts = t + (N > 1 ? ((k + 0.5) / N - 0.5) * this.OBT / this.fps : 0); G.jit = N > 1 && ss === 1 ? [(hal(k + 1, 2) - 0.5) * 2 / G.vwW(), (hal(k + 1, 3) - 0.5) * 2 / G.H] : [0, 0]; G.tc = t;
      const ea = this.pinta(A[0], ts - A[0].t0, 0, N, ss); let src = G.tgts.esc0, es = ea;
      if (B) { const eb = this.pinta(B, ts - B.t0, 1, N, ss); const p = lim((ts - B.t0) / (A[0].t0 + A[0].dur - B.t0)), P = G.prog("t_" + this.tid(B.i), VS_F, this.srcT(T)), dst = G.tgt("mez", G.W, G.H);
        const d = [[1, 0], [0, 1], [-1, 0], [0, -1]][(B.i * 3 + (G.DH > G.DW ? 1 : 0)) % 4];
        G.pase(P, dst, { a: G.tgts.esc0.t, b: G.tgts.esc1.t, ea, eb, res: [G.W, G.H], e: CURVAS_T[T.c](p), p, t: ts, sem: B.i * 7.3 + 1, K1: B.Q.k1 || this.P.p, K2: B.Q.k2 || this.P.p2, dir: d }); src = dst; es = [1, 1]; }
      gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE); G.pase(PA, acc, { a: src.t, peso: 1 / N, ss: src === G.tgts.esc0 && ss > 1 ? 2 : 1, esc: [es[0] / G.W, es[1] / G.H] }); gl.disable(gl.BLEND);
    }
    G.jit = [0, 0]; this.acabado(t, cuadro, A, acc); G.vw = G.W;
  }
  acabado(t, cuadro, A, acc) {
    const G = this.G, b = [], PB = G.prog("baja", VS_F, FS_BAJA), PS = G.prog("sube", VS_F, FS_SUBE); let src = acc;
    const mezP = (S) => ({ bloom: 0.35, umbral: 0.55, grano: 0.02, vin: 0.15, ca: 0, crt: 0, vhs: 0, trama: 0, papel: 0, exp: 1, con: 1, sat: 1, flash: 0, ...S.e.post, ...(S.e.postT ? S.e.postT(S, t - S.t0) : {}), ...(S.tipo === "imagen" ? { bloom: (S.e.post.bloom ?? 0.35) * 0.3 } : {}) });
    let Z = mezP(A[0]); if (A[1]) { const Y = mezP(A[1]), k = suave(lim((t - A[1].t0) / (A[0].t0 + A[0].dur - A[1].t0))); const r = {}; for (const q in Z) r[q] = mz(Z[q], Y[q], k); Z = r; }
    for (let i = 0; i < 6; i++) { const T = G.tgt("b" + i, max(2, G.W >> (i + 1)), max(2, G.H >> (i + 1))); G.pase(PB, T, { a: src.t, px: [1 / src.w, 1 / src.h], esc: [1, 1], umbral: i ? 0 : Z.umbral }); b.push(T); src = T; }
    let up = b[5]; for (let i = 4; i >= 0; i--) { const T = G.tgt("u" + i, b[i].w, b[i].h); G.pase(PS, T, { a: up.t, b: b[i].t, px: [1 / up.w, 1 / up.h], k: 0.82 }); up = T; }
    const S0 = this.E[0]; let fl = Z.flash; if (t < 0.35 && this.datos.portada !== false) fl += 0;
    const F = G.tgt("fin", G.W, G.H); G.pase(G.prog("final", VS_F, FS_FINAL), F, { a: acc.t, b: up.t, res: [G.W, G.H], tiempo: t, cuadro: cuadro % 997, P0: [Z.bloom, Z.grano, Z.vin, Z.ca], P1: [Z.crt, Z.vhs, Z.trama, Z.papel], P2: [Z.exp, Z.con, Z.sat, fl] });
  }
  aPantalla(cuadro = 0) { const G = this.G; G.pase(G.prog("pant", VS_F, FS_PANT), null, { a: G.tgts.fin.t, cuadro: cuadro % 91 }, G.W, G.H); }
  cerrar() { this.G.soltar(); const x = this.G.gl.getExtension("WEBGL_lose_context"); x && x.loseContext(); }
}
Grafico.prototype.vwW = function () { return this.W; };
const hal = (i, b) => { let f = 1, r = 0; while (i > 0) { f /= b; r += f * (i % b); i = floor(i / b); } return r; };
