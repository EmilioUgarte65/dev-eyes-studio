// CINÉTICO · HYPE · GEOMÉTRICO — tipografía protagonista
estilo({
  ...BASE, id: "cinetico", nombre: "Tipografía cinética", fuentes: ["archivoblack", "grotesk700"], fT: "archivoblack", fC: "grotesk700", fL: "archivoblack", may: true, mayL: true, inter: 0.9, track: -0.03, bpm: 126, rad: 0, paso: 0.16,
  trans: ["latigo", "corte", "barras", "zoom"], post: { bloom: 0.04, umbral: 0.9, grano: 0.018, vin: 0 },
  paleta(P, S) { const f = [P.p, P.tinta, P.p2][S.i % 3], tx = sobre(f), o = [P.p2, P.vivo, P.tinta][S.i % 3]; const ac = S.i % 3 === 1 ? legible(P.p2, f, 4) : S.i % 3 === 2 ? legible(P.p, f, 3) : legible(P.p2, f, 2.6); const q = contraste(ac, tx) < 1.35 ? (S.i % 3 === 1 ? legible(P.p, f, 4) : tx) : ac; return { fondo: f, tx, tx2: conA(tx, 0.82), ac: q, panel: tx, ptx: f, ptx2: conA(f, 0.75), sac: sobre(q), k1: o, k2: P.tinta, acs: conA(tx, 0.35) }; },
  cam(S, t) { const g = golpe(t - S.tIn - 0.1, 3.4, 0.2), b = S.pulso(t, 9); return { x: g * 26 + deriva(t, S.sem) * 10, y: golpe(t - S.tIn - 0.16, 4, 0.2) * 22, rz: g * 0.012 + deriva(t, S.sem + 2, 0.5) * 0.012, zoom: 1 + 0.035 * tr(t, 0, S.dur) + b * 0.018 + (S.primera ? 0.22 * Math.exp(-t * 5) : 0) + C.mete(tr(t, S.tOut - 0.1, S.tOut + 0.3)) * 0.2 }; },
  fondo(S, t) { S.G.limpiar(S.Q.fondo); },
  decor(S, t) { const { G, Q, R } = S, X = S.x; if (!X.mq) { const w = String(S.d.antetitulo || S.d.titulo || S.pz.datos.marca.nombre || S.d.cta || "YA").replace(/\*/g, "").split(/\s+/).sort((a, b) => b.length - a.length)[0]; X.mq = S.txt(w, { f: "archivoblack", tam: 250, ancho: 9e9, alto: 400, maxLin: 1, mayus: true, track: -0.02, cont: 0.012, hueco: true }); } marquesina(S, t + S.i * 3, X.mq, { filas: Math.ceil(R.H / 250) + 3, alto: 246, v: 120, c: conA(Q.tx, 0.12), ang: -0.16, cont: true, z: -220 }); },
  init_titulo(S) { const R = S.R, z = S.z; S.x.car = cartel(S, S.d.titulo, { f: "archivoblack", ancho: R.w * 1.03, alto: R.h_ * (S.d.sub ? 0.72 : 0.88), maxL: R.h ? 4 : 6 }); const dy = S.d.sub ? -R.h_ * 0.08 : 0; S.x.cy = R.cy * 0.6 + dy; if (z.sub) z.sub[1] = S.x.cy + S.x.car.H / 2 + 40 + (S.x.sub ? S.x.sub.H / 2 : 40); if (z.ante) z.ante[1] = S.x.cy - S.x.car.H / 2 - 50; },
  dib_titulo(S, t) {
    const { G, Q, R, x: X } = S, u = t - S.tIn, n = S.golpeN(t), L = X.car.l, b = 60 / S.bpm;
    L.forEach((l, i) => {
      const sg = i % 2 ? -1 : 1, uu = u - i * 0.09, act = L.length > 1 ? (n > 1 && (n % L.length) === i) : n % 2 === 1 && n > 1, tb = t - S.tIn - n * b, kb = act ? C.sale(tr(tb, 0, 0.2)) * (1 - C.mete(tr(tb, b - 0.12, b))) : 0, y = X.cy + l.y, dr = sg * (sin(u * 0.9 + i) * 14 + u * 5);
      if (kb > 0) G.sesgado(0 - sg * (1 - kb) * R.W * 0.5, y, R.W * 1.5 * kb, l.h * 0.98, 0.12, { c: Q.tx });
      G.texto(l.b, dr, y, { c: kb > 0.5 ? Q.fondo : Q.tx, ce: kb > 0.5 ? Q.fondo : Q.ac }, ANI.lado(uu, { por: "r", dur: 0.62, sig: sg, sesgo: 0.7 }));
    });
    if (X.ante) G.texto(X.ante, 0, S.z.ante[1], { c: Q.ac }, ANI.sube(u, { paso: 0.02 }));
    if (X.sub) { const k = C.sale(tr(u, 0.55, 1.1)); G.rect(0, S.z.sub[1], (X.sub.W + 70) * k, X.sub.H + 34, { c: Q.tx }); G.texto(X.sub, 0, S.z.sub[1], { c: Q.fondo, ce: Q.fondo }, ANI.sube(u - 0.72, { por: "p", paso: 0.04 })); }
  },
  ani: (S, t, o) => ANI.golpe(t, { paso: 0.12, ini: o.ini, desde: 2.4 }),
  panel(S, x, y, w, h, { i, u }) { const k = C.sale(tr(u, 0, 0.4)); S.G.sesgado(x, y, w * k + 30, h, 0.1, { c: i % 2 ? S.Q.tx : S.Q.ac }); },
  dib_lista(S, t) {
    const { G, Q, R, x: X } = S; const n = X.it.length;
    X.it.forEach((q, i) => { const u = t - S.tItem(i), sg = i % 2 ? -1 : 1, k = res(u, 1.9, 0.6), c = i % 2 ? Q.tx : Q.ac, ct = contraste(Q.fondo, c) > 3 ? Q.fondo : sobre(c), hi = S.golpeN(t) % n === i ? S.pulso(t, 6) : 0; if (u < 0 && !G.seco) return;
      G.mete(trs(q.x + (1 - k) * sg * R.W * 1.2 + sin(t * 1.2 + i) * 8, q.y + (X.dyC || 0), 0, 0, 0, -0.02 * sg, 1 + hi * 0.04)); G.sesgado(0, 0, q.w + 60, q.h * 0.94, 0.16, { c }); G.texto(q.num, -q.w / 2 + q.h * 0.36, 0, { c: ct, a: 0.35, s: 1.5 }); G.texto(q.b, -q.w / 2 + q.h * 0.86 + q.b.W / 2, q.b2 ? -q.b2.H * 0.6 : 0, { c: ct, ce: ct }, ANI.lado(u - 0.08, { sig: sg, dur: 0.5 })); if (q.b2) G.texto(q.b2, -q.w / 2 + q.h * 0.86 + q.b2.W / 2, q.b.H * 0.62, { c: ct }, ANI.sube(u - 0.25, { por: "p" })); G.saca(); });
    S.e.textos(S, t);
  },
  aro(S, t) { const { G, Q, x: X, R } = S, u = t - S.tIn; for (let i = 3; i > 0; i--) { const k = C.sale(tr(u - i * 0.08, 0, 1)); G.arco(X.nx, X.ny, (300 + i * 210) * R.u * mz(0.4, 1, k) * (1 + S.pulso(t - i * 0.06, 5) * 0.08), { p0: 10, p1: ((t * 0.12 * (i % 2 ? 1 : -1)) % 1 + 1) % 1, p2: ((t * 0.12 * (i % 2 ? 1 : -1)) % 1 + 1) % 1 + 0.0, c: conA(Q.tx, 0.16 * k), p2: 1.0, p1: 0 }); } },
  foto(S, q, u) { const G = S.G, Q = S.Q; G.rect(26, 26, q.w, q.h, { r: 26, c: Q.ac }); G.imagen(q.T, 0, 0, q.w, q.h, { r: 26, acerca: 1 + 0.06 * tr(u, 0, 4) }); G.marco(0, 0, q.w, q.h, { r: 26, borde: 10, c: Q.tx }); },
  boton(S, x, y, w, h, k, t) { const { G, Q, R } = S; G.sesgado(0, 0, R.W * 1.4 * k, h * 1.12, 0.1, { c: Q.tx }); Q.sac = Q.fondo; },
});
estilo({
  ...BASE, id: "hype", nombre: "Deportivo / hype", fuentes: ["barlowbi", "barlowsb"], fT: "barlowbi", fC: "barlowsb", fL: "barlowbi", may: true, mayL: true, inter: 0.84, track: -0.015, bpm: 140, rad: 0, tamT: 1.18, paso: 0.15,
  trans: ["barras", "latigo", "corte", "zoom"], post: { bloom: 0.3, umbral: 0.6, grano: 0.035, vin: 0.28, ca: 0.8, con: 1.06 },
  postT(S, t) { const f = t - S.tIn; return { flash: 0.28 * decae(f - 0.02, 14) * (f > 0.02 ? 1 : 0), ca: 0.5 + 2.2 * decae(f - 0.05, 7) * (f > 0 ? 1 : 0) }; },
  paleta(P, S) { const osc = S.i % 2 === 0, f = osc ? ok(0.13, min(P.K, 0.05), P.h) : ok(lim(P.L, 0.45, 0.62), P.K, P.h), tx = [1, 1, 1, 1], ac = osc ? legible(P.vivo, f, 5.2, true) : legible(P.p2, f, 2.6, true); return { fondo: f, f2: osc ? ok(0.22, min(P.K, 0.09), P.h) : ok(0.33, P.K, P.h), tx, txb: ok(0.86, 0.02, P.h), tx2: conA(tx, 0.9), ac, acb: ok(0.62, max(P.K, 0.15), P.h + 20), panel: conA(P.tinta, 0.75), sac: sobre(ac), k1: P.vivo, k2: P.tinta, acs: conA(tx, 0.4) }; },
  cam(S, t) { const u = t - S.tIn, g = Math.exp(-max(0, u) * 6) * (u > 0 ? 1 : 0), b = S.pulso(t, 10) * 0.5; return { x: (ruido(t * 24, 1) * 34) * g + ruido(t * 5, 2) * 5, y: (ruido(t * 26, 3) * 34) * g + ruido(t * 5, 4) * 5, rz: -0.035 + ruido(t * 20, 5) * 0.02 * g, ry: deriva(t, S.sem) * 0.05, zoom: 1.02 + 0.06 * tr(t, 0, S.dur) + b * 0.04 + 0.25 * Math.exp(-max(0, u) * 7) * (u > 0 ? 1 : 0) }; },
  fondo(S, t) { S.G.fondo("hype", `vec3 pinta(vec2 u,vec2 p){ p*=giro(.22); float s=fbm(vec2(p.x*.8-t*2.4,p.y*9.)); float s2=fbm(vec2(p.x*.5-t*5.,p.y*26.)); vec3 c=mix(A.rgb,B.rgb,smoothstep(.2,.9,s)); c+=C.rgb*.5*smoothstep(.66,.95,s2); float st=step(.5,fract(p.x*1.2+p.y*.0-t*.25)); c*=1.-.1*st; vec2 q=giro(.6)*p*44.; float d=length(fract(q)-.5); float g=smoothstep(.1,.9,p.y*.8+.45+.2*sin(t)); c=mix(c,D.rgb,.8*smoothstep(.02,-.02,d-.48*g*g)*step(.02,g)); return c; }`, { A: S.Q.fondo, B: S.Q.f2, C: S.Q.ac, D: conA(mzC(S.Q.fondo, S.Q.ac, 0.28), 1) }, t + S.i * 2); },
  decor(S, t) { const { G, Q, R } = S; for (let i = 0; i < 26; i++) { const v = 1800 + 2600 * hash(i, S.sem), L = 260 + 620 * hash(i, 8), x = ((hash(i, 9) * 4000 - t * v) % (R.W * 2.6) + R.W * 2.6) % (R.W * 2.6) - R.W * 1.3, y = hs(i, S.sem + 2) * R.H * 0.62; G.rect(x, y, L, 2 + 5 * hash(i, 11), { r: 2, z: hs(i, 12) * 300, c: conA(i % 4 ? BLANCO : Q.ac, 0.12 + 0.3 * hash(i, 13)), quieto: true, rz: 0.03 }); } },
  init_titulo(S) { const R = S.R, z = S.z; S.x.car = cartel(S, S.d.titulo, { f: "barlowbi", ancho: R.w * 0.98, alto: R.h_ * (S.d.sub || S.d.antetitulo ? 0.7 : 0.86), maxL: R.h ? 3 : 6, inter: 0.8, cont: 0.02, hueco: true }); S.x.cy = R.cy * 0.6 - (S.d.sub ? R.h_ * 0.05 : 0); if (z.sub) z.sub[1] = S.x.cy + S.x.car.H / 2 + 46 + S.x.sub.H / 2; if (z.ante) z.ante[1] = S.x.cy - S.x.car.H / 2 - 46; },
  dib_titulo(S, t) {
    const { G, Q, R, x: X } = S, u = t - S.tIn, n = S.golpeN(t);
    X.car.l.forEach((l, i) => { const uu = u - i * 0.11, y = X.cy + l.y, eco = decae(t - S.tIn - n * 60 / S.bpm, 6); if (uu < 0 && !G.seco) return; const k = res(uu, 2.3, 0.55), s = mz(3.2, 1, k);
      for (let j = 3; j > 0; j--) G.texto(l.b, j * 26 * (0.4 + eco), y, { cont: true, c: conA(Q.ac, 0.28 * (1 - j * 0.22)), s, a: tr(uu, 0.05, 0.25), z: -j * 40 });
      G.texto(l.b, 0, y + 10, { c: conA(P0, 0.5), s, a: tr(uu, 0, 0.06) }); G.texto(l.b, 0, y, { c: Q.tx, c2: Q.txb, ce: Q.ac, s, a: tr(uu, 0, 0.06) }, barrido(t, S.tIn + 0.9 + i * 0.1, 0.6, 0.12)); });
    S.e.extra(S, u);
  },
  extra(S, u) { const { G, Q, x: X, z } = S; if (X.ante) { const k = C.sale(tr(u, 0.1, 0.5)); G.sesgado(0, z.ante[1], (X.ante.W + 90) * k, X.ante.H + 26, 0.3, { c: Q.ac }); G.texto(X.ante, 0, z.ante[1], { c: Q.sac }, ANI.sube(u - 0.2, { paso: 0.015 })); } if (X.sub) { const k = C.sale(tr(u, 0.5, 0.95)); G.sesgado(0, z.sub[1], (X.sub.W + 130) * k, X.sub.H + 36, 0.3, { c: [0, 0, 0, 0.62] }); G.texto(X.sub, 0, z.sub[1], { c: Q.tx, ce: Q.ac }, ANI.lado(u - 0.55, { sig: -1, dur: 0.5 })); } },
  ani: (S, t, o) => ANI.lado(t, { por: "r", ini: o.ini, dur: 0.5, sesgo: 0.9 }),
  panel(S, x, y, w, h, { i, u }) { S.G.sesgado(x, y, w + 40, h * 0.96, 0.26, { c: [0.02, 0.02, 0.04, 0.82] }); S.G.sesgado(x - w / 2 - 4, y, 46, h * 0.96, 0.26, { c: S.Q.ac, s: 1 }); S.G.sesgado(x, y, w + 40, h * 0.96, 0.26, { c: CERO, c2: conA(S.Q.ac, 0.28), ang: 1.57 }); },
  vineta(S, x, y, d, i, u, q) { S.G.texto(q.num, x + 12, y, { c: S.Q.ac, s: 1.5 * res(u - 0.05, 2.4, 0.4), sesgo: -0.1 }); },
  aro(S, t) { const { G, Q, x: X, R } = S, u = t - S.tIn; const k = C.sale(tr(u, 0.1, 0.8)); G.sesgado(X.nx, X.ny, R.W * 1.5 * k, X.num.H * 1.5, 0.3, { c: [0, 0, 0, 0.45] }); G.sesgado(X.nx, X.ny + X.num.H * 0.8, R.W * 1.4 * k, 12, 0.3, { c: Q.ac }); G.sesgado(X.nx, X.ny - X.num.H * 0.8, R.W * 1.4 * k, 12, 0.3, { c: Q.ac }); },
  barra(S, q, i, k) { S.G.sesgado(q.x, q.y1 - q.h * k / 2, q.w * 1.2, q.h * k, min(0.4, 24 / max(1, q.h * k)), { c: i === S.x.top ? S.Q.ac : [1, 1, 1, 0.5], c2: i === S.x.top ? S.Q.acb : [1, 1, 1, 0.25] }); },
  boton(S, x, y, w, h, k, t) { const { G, Q } = S; G.sesgado(0, 0, (w + 60) * k, h, 0.3, { c: Q.ac, c2: Q.acb, ang: 1.57, barrido: (t * 0.8) % 1.6 - 0.3, abarrido: 0.1 }); },
  foto(S, q, u) { const G = S.G, Q = S.Q; G.sesgado(34, 34, q.w, q.h, 0.06, { c: Q.ac }); G.imagen(q.T, 0, 0, q.w, q.h, { r: 8, acerca: 1.02 + 0.08 * tr(u, 0, 4) }); G.marco(0, 0, q.w, q.h, { r: 8, borde: 8, c: BLANCO }); },
});
const P0 = [0, 0, 0, 1];
// teselas geométricas que giran al ritmo
function tesela(G, x, y, d, tipo, rz, c, c2, s) {
  G.mete(trs(x, y, 0, 0, 0, rz, s)); const r = d / 2;
  if (tipo === 0) { G.rect(0, 0, d, d, { c }); G.circ(-r, -r, d * 2, { c: c2, clip: [0.5, 1, 0.5, 1] }); }
  else if (tipo === 1) { G.rect(0, 0, d, d, { c }); G.circ(0, 0, d * 0.78, { c: c2 }); G.circ(0, 0, d * 0.3, { c }); }
  else if (tipo === 2) { G.rect(0, 0, d, d, { c: c2 }); for (let i = 0; i < 3; i++) G.rect(-r + d * (i * 2 + 1) / 6 - 0, 0, d / 6.02, d, { c }); }
  else if (tipo === 3) { G.rect(0, 0, d, d, { c }); G.circ(-r / 2, -r / 2, r, { c: c2 }); G.circ(r / 2, r / 2, r, { c: c2 }); }
  else { G.rect(0, 0, d, d, { c: c2 }); G.rect(0, 0, d * 0.52, d * 0.52, { c, rz: 0.785 }); }
  G.saca();
}
estilo({
  ...BASE, id: "geometrico", nombre: "Geométrico suizo", fuentes: ["bricolage", "grotesk400"], fT: "bricolage", fC: "grotesk400", fL: "bricolage", inter: 0.94, track: -0.025, bpm: 118, rad: 0, paso: 0.18, al: -1, tamT: 1.02,
  trans: ["mosaico", "iris", "pagina", "barras"], post: { bloom: 0, umbral: 2, grano: 0.02, vin: 0 },
  paleta(P, S) { const f = [P.papel, ok(0.2, min(P.K, 0.06), P.h), P.p][S.i % 3], tx = sobre(f); return { fondo: f, tx, tx2: conA(tx, 0.8), ac: legible(S.i % 3 === 2 ? P.p2 : P.p, f, 3.2), panel: S.i % 3 === 0 ? [1, 1, 1, 1] : conA(tx, 0.1), ptx: S.i % 3 === 0 ? P.tinta : tx, cs: [S.i % 3 === 2 ? P.tinta : P.p, P.p2, S.i % 3 === 1 ? P.papel : P.tinta, ok(0.86, 0.1, P.h2 + 40)], k1: P.p, k2: P.p2, sac: sobre(legible(S.i % 3 === 2 ? P.p2 : P.p, f, 3.2)) }; },
  cam(S, t) { return { x: deriva(t, S.sem) * 8, y: deriva(t, S.sem + 4) * 8, zoom: 1 + 0.03 * tr(t, 0, S.dur) }; },
  // franja de teselas: abajo en vertical, a la derecha en horizontal
  decor(S, t) {
    const { G, R, Q } = S, con = ["lista", "grafica", "imagen", "numero"].includes(S.tipo), b = 60 / S.bpm, d = R.h ? R.H / (con ? 6 : 4) : R.W / (con ? 6 : 4), cols = R.h ? (con ? 1 : 3) : Math.round(R.W / d), rows = R.h ? Math.round(R.H / d) : (con ? 1 : R.v ? S.e.filas(S) : 1), u = t - S.tIn;
    for (let c = 0; c < cols; c++) for (let r = 0; r < rows; r++) {
      const id = c * 7 + r * 13 + S.sem, x = R.h ? R.W / 2 - d * (cols - c - 0.5) : -R.W / 2 + d * (c + 0.5), y = R.h ? -R.H / 2 + d * (r + 0.5) : R.H / 2 - d * (rows - r - 0.5), uu = u - (c + r) * 0.05, k = res(uu, 1.8, 0.62), fase = floor(hash(id, 1) * 4), n = (u / b + fase) / 4, q = floor(n), f = n - q, giro = (q + C.ida(tr(f, 0, 0.22))) * TAU / 4, cs = Q.cs, i1 = floor(hash(id, 2) * 4), i2 = (i1 + 1 + floor(hash(id, 3) * 3)) % 4;
      if (uu > 0) tesela(G, x, y, d + 0.6, floor(hash(id, 4) * 5), giro + floor(hash(id, 5) * 4) * TAU / 4, cs[i1], cs[i2], max(0.001, k));
    }
    S.x.libre = R.h ? R.W - d * cols : 0;
  },
  init(S) { if (S.els && (S.els.length || S.esc)) return BASE.init(S); const R0 = S.R, con = ["lista", "grafica", "imagen", "numero"].includes(S.tipo); const R = { ...R0 }; if (R.h) { const d = (R.H / (con ? 6 : 4)) * (con ? 1 : 3); R.x1 -= d - 60; R.w = R.x1 - R.x0; } else { const d = R.W / (con ? 6 : 4) * (con ? 1 : R.v ? S.e.filas(S) : 1); const y1 = R.H / 2 - d - 60; R.y1 = min(R.y1, y1); R.h_ = R.y1 - R.y0; R.cy = (R.y0 + R.y1) / 2; } S.R = R; BASE.init(S); if (R.h) { const dx = (R.x0 + R.x1) / 2; for (const k in S.z) if (Array.isArray(S.z[k]) && !S.z.col) S.z[k][0] = dx; if (!S.z.col) { if (S.x.box) S.e.mueve = 0; } S.x.dx = S.z.col ? 0 : dx; } },
  dib(S, t) { if (S.els && (S.els.length || S.esc)) return BASE.dib(S, t); const { e, G } = S; e.fondo(S, t); G.camara(S.camara(t)); const R = S.R; S.R = S.pz.R; e.decor(S, t); S.R = R; G.mete(trs(S.x.dx && (S.tipo === "lista" || S.tipo === "grafica" || S.tipo === "imagen" || S.tipo === "numero" || S.tipo === "cierre") ? S.x.dx : 0)); if (BASE["dib_" + S.tipo]) BASE["dib_" + S.tipo](S, t); G.saca(); if (S.tipo === "cierre") { if (S.x.dx) { S.z.tit && (S.z.tit[0] = S.x.dx); S.z.sub && (S.z.sub[0] = S.x.dx); } } e.textos(S, t); },
  ani: (S, t, o) => ANI.sube(t, { ...o, dur: 0.6 }),
  filas: (S) => (String(S.d.titulo || "").length > 34 ? 2 : S.pz.R.H > 1500 ? (String(S.d.titulo || "").length > 18 ? 3 : 4) : 2),
  xAl(S, b, z) { return S.tipo === "cierre" || (S.tipo === "numero" && !S.z.col) ? z[0] : BASE.xAl(S, b, z); },
  panel(S, x, y, w, h, { i, u }) { const k = C.sale(tr(u, 0, 0.5)); S.G.rect(x - w * (1 - k) / 2, y, w * k, h, { c: S.Q.panel }); S.G.rect(x - w / 2 + 8, y, 16, h * k, { c: S.Q.cs[i % 2] }); },
  vineta(S, x, y, d, i, u) { const b = 60 / S.bpm, q = floor(u / b / 2), f = u / b / 2 - q; tesela(S.G, x, y, d, i % 5, (q + C.ida(tr(f, 0, 0.3))) * TAU / 4, S.Q.cs[i % 2], S.Q.cs[(i + 1) % 2 + 2], max(0.001, res(u - 0.05, 2, 0.5))); },
  barra(S, q, i, k) { S.G.rect(q.x, q.y1 - q.h * k / 2, q.w, q.h * k, { c: S.Q.cs[i % 2] }); S.G.inst(5, null, q.x, q.y1 - q.h * k, q.w, q.w, { p0: q.w / 2, p1: 0.75, p2: 1, c: S.Q.cs[i % 2], a: 0 }); },
  boton(S, x, y, w, h, k) { S.G.rect(0, 0, w * k, h, { c: S.Q.ac }); },
  foto(S, q, u) { const G = S.G; const k = C.sale(tr(u, 0, 0.7)); G.rect(-q.w * 0.04, q.h * 0.03, q.w, q.h, { c: S.Q.cs[1] }); G.imagen(q.T, 0, 0, q.w, q.h, { r: 0, acerca: 1.12 - 0.1 * k }); },
});
