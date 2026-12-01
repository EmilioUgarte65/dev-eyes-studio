// Ayudas del lienzo (U). Todo es función pura del tiempo T (segundos de la película). Diseño: U.W × U.H unidades.
const U = (() => {
  const cl = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v)), m = (a, b, u) => a + (b - a) * u, TAU = Math.PI * 2;
  const CURVAS = {
    lineal: (u) => u, entrada: (u) => u * u * u, salida: (u) => 1 - (1 - u) ** 3, suave: (u) => (u < .5 ? 4 * u ** 3 : 1 - (-2 * u + 2) ** 3 / 2),
    expo: (u) => (u >= 1 ? 1 : 1 - 2 ** (-10 * u)), fuerte: (u) => (u < .5 ? 16 * u ** 5 : 1 - (-2 * u + 2) ** 5 / 2), pasa: (u) => 1 + 2.70158 * (u - 1) ** 3 + 1.70158 * (u - 1) ** 2,
    antes: (u) => 2.70158 * u ** 3 - 1.70158 * u * u, elastica: (u) => (u <= 0 ? 0 : u >= 1 ? 1 : 2 ** (-9 * u) * Math.sin((u * 9 - .75) * TAU / 3) + 1),
    rebote: (u) => { const n = 7.5625, d = 2.75; return u < 1 / d ? n * u * u : u < 2 / d ? n * (u -= 1.5 / d) * u + .75 : u < 2.5 / d ? n * (u -= 2.25 / d) * u + .9375 : n * (u -= 2.625 / d) * u + .984375; } };
  const o = { W: 1080, H: 1920, cx: 540, cy: 960, TAU, cl, m, x: null, ctx: null, esc: [], pal: [], marca: {}, imgs: {}, vids: {}, dur: 0, rev: null, txs: [], T: 0 };
  o.e = (T, a, b, c = "suave") => (CURVAS[c] || CURVAS.suave)(cl((T - a) / Math.max(1e-6, b - a)));          // 0→1 entre a y b
  o.ida = (T, a, b, c, d, q = "suave") => o.e(T, a, b, q) * (1 - o.e(T, c, d, q));                           // entra a→b y sale c→d
  o.hash = (...v) => { let h = 2166136261; for (const n of v) { h ^= Math.round(n * 1000) | 0; h = Math.imul(h, 16777619); h ^= h >>> 13; h = Math.imul(h, 1274126177); } return ((h ^ (h >>> 16)) >>> 0) / 4294967296; };
  o.ruido = (t, s = 0) => { const i = Math.floor(t), f = t - i, u = f * f * (3 - 2 * f); return m(o.hash(i, s), o.hash(i + 1, s), u) * 2 - 1; };
  const rgb = (c) => { const s = String(c).replace("#", ""), h = s.length === 3 ? [...s].map((q) => q + q).join("") : s; return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16) || 0); };
  o.mezcla = (a, b, u) => { const A = rgb(a), B = rgb(b); return "#" + A.map((v, i) => Math.round(m(v, B[i], cl(u))).toString(16).padStart(2, "0")).join(""); };
  o.alfa = (c, a) => `rgba(${rgb(c).join()},${cl(a)})`;
  // tiempo de la voz: U.en("luna") = segundo en que se dice; U.en("luna",1) la 2ª vez; U.escena(i) = {t0,t1}
  const lim = (w) => String(w).toLowerCase().normalize("NFD").replace(/[^a-z0-9ñ]/g, "");
  o.en = (w, n = 0, si = 0) => { const k = lim(w); for (const e of o.esc) for (const p of e.palabras) if (lim(p[0]) === k && n-- === 0) return p[1]; return si; };
  o.escena = (i) => o.esc[cl(i, 0, o.esc.length - 1)] || { t0: 0, t1: o.dur, palabras: [] };
  o.habla = (T) => { for (const e of o.esc) for (const p of e.palabras) if (T >= p[1] && T < p[2]) return 1; return 0; };
  // formas
  o.fondo = (c) => { const x = o.x; x.save(); x.setTransform(o.k, 0, 0, o.k, 0, 0); x.globalAlpha = 1; x.fillStyle = c; x.fillRect(-2, -2, o.W + 4, o.H + 4); x.restore(); };
  const pinta = (c, g) => { const x = o.x; if (g) { x.strokeStyle = c; x.lineWidth = g; x.lineJoin = x.lineCap = "round"; x.stroke(); } else { x.fillStyle = c; x.fill(); } };
  o.circ = (X, Y, r, c, g = 0) => { o.x.beginPath(); o.x.arc(X, Y, Math.max(0, r), 0, TAU); pinta(c, g); };
  o.elipse = (X, Y, a, b, c, rot = 0, g = 0) => { o.x.beginPath(); o.x.ellipse(X, Y, Math.max(0, a), Math.max(0, b), rot, 0, TAU); pinta(c, g); };
  o.rect = (X, Y, w, h, c, r = 0, g = 0) => { o.x.beginPath(); o.x.roundRect(X, Y, w, h, Math.max(0, Math.min(r, Math.abs(w) / 2, Math.abs(h) / 2))); pinta(c, g); };       // X,Y = esquina
  o.linea = (P, c, g = 6, cerrada = false) => { const x = o.x; x.beginPath(); P.forEach((p, i) => (i ? x.lineTo(p[0], p[1]) : x.moveTo(p[0], p[1]))); if (cerrada) x.closePath(); pinta(c, g); };
  o.poli = (P, c, g = 0) => { const x = o.x; x.beginPath(); P.forEach((p, i) => (i ? x.lineTo(p[0], p[1]) : x.moveTo(p[0], p[1]))); x.closePath(); pinta(c, g); };
  o.ruta = (d, c, g = 0) => { const x = o.x, p = new Path2D(d); if (g) { x.strokeStyle = c; x.lineWidth = g; x.lineJoin = x.lineCap = "round"; x.stroke(p); } else { x.fillStyle = c; x.fill(p); } };
  o.arco = (X, Y, r, a0, a1, c, g) => { o.x.beginPath(); o.x.arc(X, Y, Math.max(0, r), a0, a1); pinta(c, g); };
  o.rayos = (X, Y, n, r, c, giro = 0, ancho = .5) => { const x = o.x; x.fillStyle = c; x.beginPath(); for (let i = 0; i < n; i++) { const a = giro + i * TAU / n, b = a + TAU / n * ancho; x.moveTo(X, Y); x.lineTo(X + Math.cos(a) * r, Y + Math.sin(a) * r); x.lineTo(X + Math.cos(b) * r, Y + Math.sin(b) * r); } x.fill(); };
  o.grupo = ({ x: X = 0, y: Y = 0, rot = 0, s = 1, sx = 1, sy = 1, alfa = 1 }, f) => { const x = o.x; x.save(); x.translate(X, Y); x.rotate(rot); x.scale(s * sx, s * sy); x.globalAlpha *= cl(alfa); f(); x.restore(); };
  o.bulto = (d, c, q = {}) => {          // forma con cuerpo: color, media luna de sombra y canto de luz, planos (luz arriba a la izquierda)
    const x = o.x, p = new Path2D(typeof d === "string" ? d : undefined), g = q.g || 34; if (typeof d !== "string") d(p);
    const borde = (dx, dy, k) => { const f = new Path2D(); f.rect(-9e3, -9e3, 18e3, 18e3); f.addPath(p, { e: dx, f: dy }); x.fillStyle = k; x.fill(f, "evenodd"); };
    x.save(); x.fillStyle = c; x.fill(p); x.clip(p); if (q.dentro) q.dentro(); borde(-g * .8, -g, o.alfa(q.sombra || o.mezcla(c, "#1a0f2e", .5), .42)); borde(g * .22, g * .28, o.alfa(q.luz || o.mezcla(c, "#ffffff", .75), .6)); x.restore();
  };
  o.dentro = (marca, f) => { const x = o.x; x.save(); x.beginPath(); marca(x); x.clip(); f(); x.restore(); };  // recorta: marca(x) traza la forma
  // formas que se transforman: todas con 120 puntos
  const N = 120, remu = (P) => { const L = [0]; for (let i = 0; i < P.length; i++) { const a = P[i], b = P[(i + 1) % P.length]; L.push(L[i] + Math.hypot(b[0] - a[0], b[1] - a[1])); } const tot = L[P.length], out = []; let j = 0; for (let i = 0; i < N; i++) { const d = tot * i / N; while (j < P.length - 1 && L[j + 1] < d) j++; const u = (d - L[j]) / Math.max(1e-6, L[j + 1] - L[j]), a = P[j], b = P[(j + 1) % P.length]; out.push([m(a[0], b[0], u), m(a[1], b[1], u)]); } return out; };
  o.pts = { circulo: (X, Y, r) => Array.from({ length: N }, (_, i) => { const a = -Math.PI / 2 + i * TAU / N; return [X + Math.cos(a) * r, Y + Math.sin(a) * r]; }),
    poli: (P) => remu(P), rect: (X, Y, w, h) => remu([[X + w / 2, Y], [X + w, Y], [X + w, Y + h], [X, Y + h], [X, Y]]), regular: (X, Y, r, n, giro = 0) => remu(Array.from({ length: n }, (_, i) => [X + Math.cos(giro - Math.PI / 2 + i * TAU / n) * r, Y + Math.sin(giro - Math.PI / 2 + i * TAU / n) * r])),
    estrella: (X, Y, r, n = 5, hu = .45, giro = 0) => remu(Array.from({ length: n * 2 }, (_, i) => { const q = i % 2 ? r * hu : r, a = giro - Math.PI / 2 + i * Math.PI / n; return [X + Math.cos(a) * q, Y + Math.sin(a) * q]; })),
    gota: (X, Y, r) => remu(Array.from({ length: 80 }, (_, i) => { const a = i * TAU / 80; return [X + r * Math.sin(a) * Math.sin(a / 2) ** 1.4, Y - r * 1.25 * Math.cos(a)]; })),
    luna: (X, Y, r, f = .5) => { const A = []; for (let i = 0; i <= 60; i++) { const a = -Math.PI * .5 - i * Math.PI / 60; A.push([X + Math.cos(a) * r, Y + Math.sin(a) * r]); } for (let i = 0; i <= 60; i++) { const a = Math.PI * .5 + i * Math.PI / 60; A.push([X + Math.cos(a) * r * (1 - f), Y + Math.sin(a) * r]); } return remu(A); },
    corazon: (X, Y, r) => remu(Array.from({ length: 100 }, (_, i) => { const a = i * TAU / 100; return [X + r * .0625 * 16 * Math.sin(a) ** 3, Y - r * .0625 * (13 * Math.cos(a) - 5 * Math.cos(2 * a) - 2 * Math.cos(3 * a) - Math.cos(4 * a))]; })),
    hoja: (X, Y, r) => remu(Array.from({ length: 80 }, (_, i) => { const a = i * TAU / 80; return [X + r * .5 * Math.sin(a) * Math.abs(Math.sin(a)) ** .3, Y - r * Math.cos(a)]; })) };
  o.morf = (A, B, u) => { const a = A.length === N ? A : remu(A), b = B.length === N ? B : remu(B); return a.map((p, i) => [m(p[0], b[i][0], u), m(p[1], b[i][1], u)]); };   // no lo limites: u puede pasarse (elástico)
  // texto: {tam, ancho (autoajusta), color, alinea:"centro|izq|der", fuente, inter, track, revela:0..1, modo:"sube|mascara|escala|tecla|cae"}
  o.mide = (s, tam, f = "cartel", track = -.03) => { const x = o.x; x.save(); x.font = `${tam}px ${o.F[f] || o.F.cartel}`; x.letterSpacing = `${track * tam}px`; const w = x.measureText(s).width; x.restore(); return w; };
  o.texto = (s, X, Y, op = {}) => {
    const x = o.x, { color = o.pal[3] || "#111", alinea = "centro", fuente = "cartel", inter = .95, track = -.03, ancho = 0, alto = 0, revela = 1, modo = "sube", contorno = 0, seTapa = false } = op; let tam = op.tam || 120; const L = String(s).split("\n");
    const may = () => Math.max(...L.map((l) => o.mide(l, tam, fuente, track))); if (ancho) { const w = may(); if (w > ancho || op.llena) tam *= ancho / Math.max(1, w); } if (alto && L.length * tam * inter > alto) tam = alto / (L.length * inter);
    const an = may(), rx0 = alinea === "izq" ? X : alinea === "der" ? X - an : X - an / 2, rb = o.rev && revela >= .98 && x.globalAlpha > .6 && !contorno && tam > 8 ? caja(rx0, Y - tam * .72, an, (L.length - 1) * tam * inter + tam * .76) : null, d0 = rb ? antes(s, color, rb) : null;
    x.save(); x.font = `${tam}px ${o.F[fuente] || o.F.cartel}`; x.letterSpacing = `${track * tam}px`; x.textBaseline = "alphabetic"; x.textAlign = "left"; x.fillStyle = x.strokeStyle = color; x.lineJoin = "round"; let idx = 0; const tot = L.join("").length || 1;
    L.forEach((l, i) => { const w = o.mide(l, tam, fuente, track), bx = alinea === "izq" ? X : alinea === "der" ? X - w : X - w / 2, by = Y + i * tam * inter; let ax = bx; x.save(); if (revela < 1 && (modo === "sube" || modo === "mascara")) { x.beginPath(); x.rect(bx - tam, by - tam * 1.05, w + tam * 2, tam * 1.38); x.clip(); }
      if (revela >= 1) { contorno ? (x.lineWidth = contorno, x.strokeText(l, bx, by)) : x.fillText(l, bx, by); } else for (const c of l) { const u = cl(revela * (tot * .6 + 8) - idx * .6, 0, 8) / 8, q = CURVAS.expo(u), cw = x.measureText(c).width; x.save(); if (modo === "tecla") x.globalAlpha *= u > 0 ? 1 : 0; else if (modo === "escala") { x.translate(ax + cw / 2, by - tam * .35); x.scale(CURVAS.pasa(u), CURVAS.pasa(u)); x.translate(-ax - cw / 2, -by + tam * .35); } else if (modo === "cae") { x.globalAlpha *= cl(u * 3); x.translate(0, -(1 - CURVAS.rebote(u)) * tam * 2); } else x.translate(0, (1 - q) * tam * 1.25); x.fillText(c, ax, by); x.restore(); ax += cw; idx++; } x.restore(); });
    x.restore(); if (d0 && !seTapa) o.txs.push({ s, b: rb, d0, d1: lee(rb) }); return { tam, alto: L.length * tam * inter, ancho: may() };
  };
  // revisión automática (solo en la hoja que mira la IA): mide cada texto y la pantalla con los pixeles de verdad
  const caja = (bx, by, w, h) => { const M = o.x.getTransform(), P = [[bx, by], [bx + w, by], [bx, by + h], [bx + w, by + h]].map(([a, b]) => [M.a * a + M.c * b + M.e, M.b * a + M.d * b + M.f]), X = P.map((p) => p[0]), Y = P.map((p) => p[1]); return [Math.min(...X), Math.min(...Y), Math.max(...X), Math.max(...Y)]; };
  const lee = (b) => { const a = Math.max(0, Math.floor(b[0])), c = Math.max(0, Math.floor(b[1])), w = Math.min(o.ctx.W, Math.ceil(b[2])) - a, h = Math.min(o.ctx.H, Math.ceil(b[3])) - c; return w > 1 && h > 1 ? o.x.getImageData(a, c, w, h).data : null; };
  const lu = (r, g, b) => { const f = (v) => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; }; return .2126 * f(r) + .7152 * f(g) + .0722 * f(b); };
  const nota = (tipo, txt) => o.rev.push({ t: +o.T.toFixed(2), tipo, txt: String(txt).replace(/\n/g, " ").slice(0, 40) });
  const antes = (s, c, b) => { const d = lee(b), ar = (b[2] - b[0]) * (b[3] - b[1]), dx = Math.min(b[2], o.ctx.W) - Math.max(b[0], 0), dy = Math.min(b[3], o.ctx.H) - Math.max(b[1], 0); if (!d || ar < 40) return null; const dentro = dx * dy / ar; if (dentro < .3) return null; if (dentro < .95) nota("corta", s);
    o.x.save(); o.x.fillStyle = c; const q = o.x.fillStyle; o.x.restore(); const C = q[0] === "#" ? rgb(q) : (q.match(/[\d.]+/g) || [0, 0, 0]).map(Number), L = lu(C[0], C[1], C[2]); let malos = 0, n = 0; for (let i = 0; i < d.length; i += 4 * Math.max(1, Math.floor(d.length / 4 / 160))) { const l = lu(d[i], d[i + 1], d[i + 2]); n++; if ((Math.max(l, L) + .05) / (Math.min(l, L) + .05) < 1.7) malos++; } if (malos / n > .4) nota("ilegible", s);
    for (const t of o.txs) { if (t.s === s) { t.d0 = null; continue; } const w = Math.min(b[2], t.b[2]) - Math.max(b[0], t.b[0]), h = Math.min(b[3], t.b[3]) - Math.max(b[1], t.b[1]); if (w > 0 && h > 0 && w * h / Math.min(ar, (t.b[2] - t.b[0]) * (t.b[3] - t.b[1])) > .22) nota("encimado", s + " / " + t.s); } return d; };
  o.finRev = () => { for (const t of o.txs) { const f = lee(t.b); if (!f || !t.d0 || f.length !== t.d1.length) continue; let n = 0, m = 0; const dif = (a, b, i) => Math.abs(a[i] - b[i]) + Math.abs(a[i + 1] - b[i + 1]) + Math.abs(a[i + 2] - b[i + 2]); for (let i = 0; i < f.length; i += 4) if (dif(t.d0, t.d1, i) > 90) { n++; if (dif(t.d1, f, i) > 130) m++; } if (n > 8 && m / n > .25) nota("tapado", t.s); }
    const d = o.x.getImageData(0, 0, o.ctx.W, o.ctx.H).data, K = {}; let n = 0, mx = 0; for (let i = 0; i < d.length; i += 4 * 37) { const k = (d[i] >> 4) * 256 + (d[i + 1] >> 4) * 16 + (d[i + 2] >> 4); K[k] = (K[k] || 0) + 1; n++; if (K[k] > mx) mx = K[k]; } if (mx / n > .975) nota("vacio", ""); };
  // acabados
  let gr = null; o.grano = (a = .08, T = 0) => { const x = o.x; if (!gr) { gr = document.createElement("canvas"); gr.width = gr.height = 256; const g = gr.getContext("2d"), I = g.createImageData(256, 256); let s = 7; for (let i = 0; i < I.data.length; i += 4) { s = (s * 16807) % 2147483647; const v = s & 255; I.data[i] = I.data[i + 1] = I.data[i + 2] = v; I.data[i + 3] = 255; } g.putImageData(I, 0, 0); } x.save(); x.setTransform(1, 0, 0, 1, 0, 0); x.globalAlpha = a; x.globalCompositeOperation = "overlay"; const f = Math.floor(T * 12), dx = Math.floor(o.hash(f, 1) * 256), dy = Math.floor(o.hash(f, 2) * 256); x.fillStyle = x.createPattern(gr, "repeat"); x.translate(-dx, -dy); x.fillRect(0, 0, o.ctx.W + 256, o.ctx.H + 256); x.restore(); };
  o.trama = (c, paso = 26, r = 5, f = null) => { for (let Y = 0, j = 0; Y < o.H + paso; Y += paso, j++) for (let X = (j % 2) * paso / 2; X < o.W + paso; X += paso) { const q = f ? f(X, Y) : 1; if (q > .02) o.circ(X, Y, r * q, c); } };
  o.partes = (n, sem, f) => { for (let i = 0; i < n; i++) f(i, (k) => o.hash(i, sem, k)); };
  o.sombra = (dx, dy, c, f) => { const x = o.x; x.save(); x.translate(dx, dy); f(c); x.restore(); };            // sombra plana: vuelve a dibujar la forma en color c
  o.foto = (n, X, Y, w, h = 0, r = 0) => { const im = o.imgs[n]; if (!im) return; const x = o.x, q = im.width / im.height; if (!h) h = w / q; x.save(); x.beginPath(); x.roundRect(X - w / 2, Y - h / 2, w, h, r); x.clip(); const k = Math.max(w / im.width, h / im.height); x.drawImage(im, X - im.width * k / 2, Y - im.height * k / 2, im.width * k, im.height * k); x.restore(); };
  o.video = (n, seg, X, Y, w, h = 0, r = 0) => { const v = o.vids[n]; if (!v || !v.c.length) return; const i = cl(Math.floor(seg * v.fps), 0, v.c.length - 1); o.imgs["~" + n] = v.c[i]; o.foto("~" + n, X, Y, w, h, r); };   // cuadro del clip en su segundo
  o.F = { cartel: "DEbricolage", ancha: "DEarchivoblack", alta: "DEanton", limpia: "DEoutfit600", fina: "DEoutfit300", mano: "DElondrina", tecno: "DEgrotesk700", elegante: "DEinstrument", condensada: "DEbarlowsb" };
  return o;
})();
