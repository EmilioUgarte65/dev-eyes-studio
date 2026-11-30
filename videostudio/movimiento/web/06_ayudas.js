// Piezas reutilizables entre estilos: cartel tipográfico a todo lo ancho, marquesinas, confeti/polvo y formas.
// cartel: cada renglón llena el ancho (póster). Elige el número de renglones que más llena la caja.
function cartel(S, txt, { f, ancho, alto, mayus = true, inter = 0.86, track = -0.02, maxL = 6, cont, hueco, enfC, tope = 9e9 }) {
  const s = mayus ? String(txt).toLocaleUpperCase("es") : String(txt), pal = s.split(/\s+/).filter(Boolean), an = pal.map((w) => ancho1(f, w.replace(/\*/g, ""), track)), esp = ancho1(f, " ", track); let mej = null;
  for (let n = 1; n <= min(maxL, pal.length); n++) {
    const r = repartir(an, esp, n), tam = r.L.map((l) => min(tope, ancho / (l.reduce((a, i) => a + an[i], 0) + esp * (l.length - 1)))), m = max(...tam), mn = min(...tam), t2 = tam.map((q) => min(q, mn * 2.4)); void m;
    const H = t2.reduce((a, q) => a + q * inter, 0), k = min(1, alto / H), fill = t2.reduce((a, q, i) => a + q * inter * k * (r.W ? (r.L[i].reduce((x, j) => x + an[j], 0) + esp * (r.L[i].length - 1)) * q * k : 0), 0);
    if (!mej || fill > mej.fill * 1.02) mej = { fill, L: r.L, tam: t2.map((q) => q * k), H: H * k };
  }
  let y = -mej.H / 2, enf = false;
  return { H: mej.H, l: mej.L.map((l, i) => { const t = l.map((j) => pal[j]).join(" "); let q = t; if (enf && !q.startsWith("*")) q = "*" + q; const c = (t.match(/\*/g) || []).length; if (c % 2) enf = !enf; const b = bloque(S.G, q, { f, tam: mej.tam[i], ancho: ancho * 1.02, alto: 9e9, maxLin: 1, track, cont, hueco }); const r = { b, y: y + mej.tam[i] * inter / 2, h: mej.tam[i] * inter, tam: mej.tam[i], i }; y += mej.tam[i] * inter; return r; }) };
}
// filas de texto que corren sin fin
function marquesina(S, t, b, { filas = 5, alto, v = 90, c, ang = 0, y0 = 0, gap = 60, cont = false, z = 0, alt = true }) {
  const G = S.G, paso = b.W + gap, n = Math.ceil(G.DW * 1.5 / paso) + 2; G.mete(trs(0, y0, z, 0, 0, ang));
  for (let f = 0; f < filas; f++) { const s = alt && f % 2 ? -1 : 1, off = ((t * v * s + f * 137) % paso + paso) % paso; for (let i = 0; i < n; i++) G.texto(b, -n * paso / 2 + i * paso + off, (f - (filas - 1) / 2) * alto, { c, cont }); }
  G.saca();
}
// partículas puras en t. fn(i, u) -> {x,y,d,c,...}
function polvo(S, t, n, { v = 18, d = 6, c, z = 500, luz = 1, sem = 0, sube = 1 }) {
  const G = S.G, W = G.DW, H = G.DH; for (let i = 0; i < n; i++) { const px = (hs(i, sem, 1) * 0.75) * W + deriva(t + i, i + sem, 0.25) * 60, zz = hs(i, sem, 2) * z, vv = v * (0.5 + hash(i, sem, 3)), py = ((hash(i, sem, 4) * H * 1.4 - t * vv * sube) % (H * 1.4) + H * 1.4) % (H * 1.4) - H * 0.7, tw = 0.5 + 0.5 * sin(t * (1 + hash(i, sem, 5) * 3) + i * 2.1); G.halo(px, py, d * (0.6 + 1.6 * hash(i, sem, 6)) * (1 + abs(zz) / z), { z: zz, c: conA(c, (0.2 + 0.8 * tw) * (c[3] ?? 1)), luz }); }
}
function confeti(S, u, n, { x = 0, y = 0, cs, v = 1500, sem = 0, g = 1500, d = 22 }) {
  if (u < 0 || u > 3) return; const G = S.G; for (let i = 0; i < n; i++) { const a = hash(i, sem, 1) * TAU, vv = v * (0.35 + 0.65 * hash(i, sem, 2)), f = (1 - Math.exp(-2.2 * u)) / 2.2; G.rect(x + cos(a) * vv * f, y + (sin(a) * vv - v * 0.35) * f + g * 0.5 * u * u * 0.6, d, d * 0.5, { z: hs(i, sem, 3) * 300 * f * 2, rx: u * 9 * hs(i, sem, 4), ry: u * 7 * hs(i, sem, 5), rz: u * 4 * hs(i, sem, 6), c: cs[i % cs.length], r: i % 3 ? 2 : d / 4, a: lim(2.6 - u) }); }
}
const flotar = (t, i, a = 10) => ({ dx: ruido(t * 0.5 + i * 3.3, i) * a, dy: sin(t * 1.4 + i * 1.7) * a, rz: ruido(t * 0.4, i + 40) * 0.05 });
// pantalla inventada (no hay captura): interfaz limpia con los colores de la marca
function pantallaDemo(S, txt, w = 720, h = 1560) {
  const c = document.createElement("canvas"); c.width = w; c.height = h; const g = c.getContext("2d"), P = S.P, r = (v) => `rgba(${v.slice(0, 3).map((x) => Math.round(x * 255)).join()},${v[3] ?? 1})`, cj = (x, y, ww, hh, rr, col) => { g.fillStyle = col; g.beginPath(); g.roundRect(x, y, ww, hh, rr); g.fill(); };
  g.fillStyle = r(P.claro); g.fillRect(0, 0, w, h); const gr = g.createLinearGradient(0, 0, w, 520); gr.addColorStop(0, r(P.tono(0.5))); gr.addColorStop(1, r(P.p2)); cj(0, -60, w, 600, 60, gr);
  g.fillStyle = "#fff"; g.font = `600 34px "Segoe UI"`; g.fillText("9:41", 60, 70); g.font = `700 64px "Segoe UI"`; const ps = String(txt || S.pz.datos.marca.nombre || "Hola").replace(/\*/g, "").split(/\s+/); let l = "", y = 220; for (const p of ps.slice(0, 7)) { if (g.measureText(l + p).width > w - 130) { g.fillText(l, 60, y); y += 78; l = ""; if (y > 380) break; } l += p + " "; } g.fillText(l, 60, y);
  cj(60, 470, w - 120, 240, 40, "#fff"); for (let i = 0; i < 7; i++) { const k = 40 + 130 * hash(i, 3, S.i); cj(106 + i * 76, 670 - k, 44, k, 14, r(i === 4 ? P.p : conA(P.p, 0.25))); }
  for (let i = 0; i < 4; i++) { const yy = 750 + i * 168; cj(60, yy, w - 120, 144, 34, "#fff"); cj(88, yy + 30, 84, 84, 26, r(i % 2 ? P.p2 : P.p)); cj(204, yy + 40, 250 + 90 * hash(i, 5), 24, 12, r(conA(P.tinta, 0.75))); cj(204, yy + 82, 180 + 80 * hash(i, 6), 18, 9, r(conA(P.tinta, 0.25))); }
  cj(60, h - 130, w - 120, 96, 48, r(P.p)); return S.G.textura(c);
}
