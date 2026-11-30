// Matemáticas, curvas, resortes (forma cerrada), ruido y color. Todo es función pura de sus argumentos.
const TAU = Math.PI * 2, abs = Math.abs, min = Math.min, max = Math.max, sin = Math.sin, cos = Math.cos, pow = Math.pow, floor = Math.floor;
const lim = (x, a = 0, b = 1) => (x < a ? a : x > b ? b : x);
const mz = (a, b, k) => a + (b - a) * k;
const tr = (t, a, b) => (b <= a ? (t >= b ? 1 : 0) : lim((t - a) / (b - a)));
const suave = (k) => k * k * (3 - 2 * k);
// cubic-bezier (curvas con carácter, no las del navegador)
function bez(x1, y1, x2, y2) {
  const N = 64, T = new Float32Array(N + 1);
  const B = (a, b, u) => 3 * a * u * (1 - u) * (1 - u) + 3 * b * u * u * (1 - u) + u * u * u;
  for (let i = 0, u = 0; i <= N; i++) {
    const x = i / N; let lo = 0, hi = 1;
    for (let j = 0; j < 24; j++) { u = (lo + hi) / 2; if (B(x1, x2, u) < x) lo = u; else hi = u; }
    T[i] = B(y1, y2, u);
  }
  T[0] = 0; T[N] = 1;
  return (k) => { if (k <= 0) return 0; if (k >= 1) return 1; const f = k * N, i = f | 0; return T[i] + (T[i + 1] - T[i]) * (f - i); };
}
const C = {
  sale: bez(0.16, 1, 0.3, 1),        // salida exponencial: entra de golpe y frena largo
  fuerte: bez(0.05, 0.9, 0.1, 1),
  cajon: bez(0.32, 0.72, 0, 1),
  ida: bez(0.83, 0, 0.17, 1),        // entra y sale, muy marcada
  ida2: bez(0.65, 0, 0.35, 1),
  mete: bez(0.7, 0, 0.84, 0),        // solo para SALIR de cuadro
  antes: bez(0.36, 0, 0.66, -0.56),  // toma vuelo hacia atrás y sale
  pasa: bez(0.34, 1.56, 0.64, 1),    // se pasa y regresa
};
// resorte subamortiguado 0->1 (f = oscilaciones/s, z = amortiguación). Puro en t.
function res(t, f = 2.2, z = 0.5) {
  if (t <= 0) return 0;
  const w = TAU * f;
  if (z >= 0.999) return 1 - Math.exp(-w * t) * (1 + w * t);
  const wd = w * Math.sqrt(1 - z * z);
  return 1 - Math.exp(-z * w * t) * (cos(wd * t) + (z * w / wd) * sin(wd * t));
}
// golpe: 0 -> impulso -> 0 (para temblores, latigazos de escala)
const golpe = (t, f = 3, z = 0.28) => (t <= 0 ? 0 : Math.exp(-z * TAU * f * t) * sin(TAU * f * t));
const decae = (t, k = 6) => (t < 0 ? 0 : Math.exp(-k * t));
function hash(a, b = 0, c = 0) {
  let h = (Math.imul(a | 0, 374761393) + Math.imul(b | 0, 668265263) + Math.imul(c | 0, 2147483647 ^ 0x5bd1e995)) | 0;
  h = Math.imul(h ^ (h >>> 13), 1274126177); h ^= h >>> 16;
  h = Math.imul(h, 2246822519); h ^= h >>> 13;
  return (h >>> 0) / 4294967296;
}
const hs = (a, b = 0, c = 0) => hash(a, b, c) * 2 - 1;
function ruido(x, s = 0) { const i = floor(x), f = x - i, u = f * f * f * (f * (f * 6 - 15) + 10); return mz(hs(i, s, 7), hs(i + 1, s, 7), u); }
const deriva = (t, s, v = 0.35) => ruido(t * v, s) * 0.7 + ruido(t * v * 2.3 + 9, s + 31) * 0.3;

// ---- color (hex/sRGB <-> OKLCH) para derivar paletas legibles de cualquier color de marca
const aLin = (v) => (v <= 0.04045 ? v / 12.92 : pow((v + 0.055) / 1.055, 2.4));
const aSrgb = (v) => (v <= 0.0031308 ? 12.92 * v : 1.055 * pow(max(v, 0), 1 / 2.4) - 0.055);
function hex(h) {
  if (Array.isArray(h)) return h;
  let s = String(h || "#000").replace("#", "");
  if (s.length === 3) s = [...s].map((c) => c + c).join("");
  const n = parseInt(s.slice(0, 6), 16) || 0;
  return [(n >> 16 & 255) / 255, (n >> 8 & 255) / 255, (n & 255) / 255, s.length >= 8 ? parseInt(s.slice(6, 8), 16) / 255 : 1];
}
function aOk(c) {
  const [r, g, b] = [aLin(c[0]), aLin(c[1]), aLin(c[2])];
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b), m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b), s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  const L = 0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s, A = 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s, B = 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s;
  return [L, Math.hypot(A, B), Math.atan2(B, A) * 360 / TAU];
}
function okRgb(L, Ch, h) {
  const A = Ch * cos(h * TAU / 360), B = Ch * sin(h * TAU / 360);
  const l = pow(L + 0.3963377774 * A + 0.2158037573 * B, 3), m = pow(L - 0.1055613458 * A - 0.0638541728 * B, 3), s = pow(L - 0.0894841775 * A - 1.291485548 * B, 3);
  return [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s, -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s, -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s];
}
function ok(L, Ch, h, a = 1) {       // OKLCH -> rgba dentro de gama (baja croma, no recorta)
  L = lim(L);
  for (let k = Ch, i = 0; i < 24; i++, k *= 0.9) {
    const v = okRgb(L, k, h);
    if (v.every((x) => x > -0.002 && x < 1.002) || i === 23) return [...v.map((x) => lim(aSrgb(lim(x)))), a];
  }
}
const lumi = (c) => 0.2126 * aLin(c[0]) + 0.7152 * aLin(c[1]) + 0.0722 * aLin(c[2]);
const contraste = (a, b) => { const x = lumi(a), y = lumi(b); return (max(x, y) + 0.05) / (min(x, y) + 0.05); };
const conA = (c, a) => [c[0], c[1], c[2], a];
const mzC = (a, b, k) => [mz(a[0], b[0], k), mz(a[1], b[1], k), mz(a[2], b[2], k), mz(a[3] ?? 1, b[3] ?? 1, k)];
// texto legible sobre `fondo`: el color pedido si contrasta; si no, se aclara u oscurece hasta lograrlo
function legible(color, fondo, meta = 4.5, claroF) {
  const c = hex(color);
  if (contraste(c, fondo) >= meta) return c;
  const [L, K, h] = aOk(c), claro = claroF ?? contraste([1, 1, 1], fondo) > contraste([0, 0, 0], fondo);
  for (let i = 1; i <= 20; i++) { const n = ok(claro ? mz(L, 1, i / 20) : mz(L, 0.05, i / 20), K * (1 - i / 28), h); if (contraste(n, fondo) >= meta) return n; }
  return claro ? [1, 1, 1, 1] : [0.03, 0.03, 0.05, 1];
}
const sobre = (fondo) => (contraste([1, 1, 1], fondo) * 1.25 >= contraste([0.04, 0.04, 0.06], fondo) ? [1, 1, 1, 1] : [0.05, 0.05, 0.08, 1]);
// paleta de marca: principal, acento (2.º color o giro de tono), versiones profundas y claras
function paleta(marca) {
  const p = hex(marca.color || "#5B5BF6"), [L, K, h] = aOk(p);
  const neutro = K < 0.03;
  const p2 = marca.color2 ? hex(marca.color2) : neutro ? ok(0.72, 0.17, 45) : ok(lim(L + 0.12, 0.6, 0.8), max(K, 0.14), h + 55);
  const [L2, K2, h2] = aOk(p2);
  return {
    p, p2, h, K, L, h2, K2, L2, neutro,
    tono: (l, k = K, dh = 0, a = 1) => ok(l, neutro && k > 0 ? min(k, K) : k, h + dh, a),
    tono2: (l, k = K2, dh = 0, a = 1) => ok(l, k, h2 + dh, a),
    vivo: ok(lim(L, 0.6, 0.78), neutro ? K : max(K, 0.16), h), vivo2: ok(lim(L2, 0.62, 0.82), max(K2, 0.15), h2),
    hondo: ok(0.16, min(K, 0.05), h), noche: ok(0.1, min(K, 0.03), h), claro: ok(0.965, min(K, 0.02), h), papel: ok(0.955, 0.014, 85),
    blanco: [1, 1, 1, 1], tinta: [0.05, 0.05, 0.08, 1],
  };
}
// ---- matrices afines 3x4 (pila) y proyección
const ID = [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0];          // X(3) Y(3) Z(3) O(3)
function rot(rx, ry, rz) {
  const a = cos(rx), b = sin(rx), c = cos(ry), d = sin(ry), e = cos(rz), f = sin(rz);
  return [c * e, b * d * e + a * f, -a * d * e + b * f, -c * f, -b * d * f + a * e, a * d * f + b * e, d, -b * c, a * c];
}
function mul(m, n) {
  const a = m[0], b = m[1], c = m[2], d = m[3], e = m[4], f = m[5], g = m[6], h = m[7], i = m[8], z0 = 0;
  void z0; return [a * n[0] + d * n[1] + g * n[2], b * n[0] + e * n[1] + h * n[2], c * n[0] + f * n[1] + i * n[2], a * n[3] + d * n[4] + g * n[5], b * n[3] + e * n[4] + h * n[5], c * n[3] + f * n[4] + i * n[5], a * n[6] + d * n[7] + g * n[8], b * n[6] + e * n[7] + h * n[8], c * n[6] + f * n[7] + i * n[8], a * n[9] + d * n[10] + g * n[11] + m[9], b * n[9] + e * n[10] + h * n[11] + m[10], c * n[9] + f * n[10] + i * n[11] + m[11]];
}
function trs(x = 0, y = 0, z = 0, rx = 0, ry = 0, rz = 0, sx = 1, sy = sx, sz = 1) {
  if (!rx && !ry && !rz) return [sx, 0, 0, 0, sy, 0, 0, 0, sz, x, y, z];
  const r = rot(rx, ry, rz);
  return [r[0] * sx, r[1] * sx, r[2] * sx, r[3] * sy, r[4] * sy, r[5] * sy, r[6] * sz, r[7] * sz, r[8] * sz, x, y, z];
}
