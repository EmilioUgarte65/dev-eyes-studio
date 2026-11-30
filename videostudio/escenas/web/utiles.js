// Utilidades deterministas que el motor de escenas (S1) le da a cada elemento en `ctx` (ver docs/escenas.md).
// Todo es función pura: mismo argumento -> mismo resultado, en cualquier cuadro y en cualquier navegador.

// ---------------------------------------------------------------- azar sembrado
export function mezclar(...xs) {
  // hash entero de 32 bits de una lista de números (enteros o reales)
  let h = 0x811c9dc5 >>> 0;
  for (const x of xs) {
    let v = Number.isInteger(x) ? x | 0 : Math.round(Number(x) * 1e6) | 0;
    for (let i = 0; i < 4; i++) {
      h ^= v & 0xff;
      h = Math.imul(h, 0x01000193) >>> 0;
      v >>>= 8;
    }
  }
  h ^= h >>> 16; h = Math.imul(h, 0x85ebca6b) >>> 0;
  h ^= h >>> 13; h = Math.imul(h, 0xc2b2ae35) >>> 0;
  h ^= h >>> 16;
  return h >>> 0;
}

export function azar(semilla = 0) {
  // generador sfc32 sembrado: devuelve una función () -> [0, 1)
  let a = mezclar(semilla, 1), b = mezclar(semilla, 2), c = mezclar(semilla, 3), d = mezclar(semilla, 4);
  const f = () => {
    a >>>= 0; b >>>= 0; c >>>= 0; d >>>= 0;
    let t = (a + b) | 0;
    a = b ^ (b >>> 9);
    b = (c + (c << 3)) | 0;
    c = (c << 21) | (c >>> 11);
    d = (d + 1) | 0;
    t = (t + d) | 0;
    c = (c + t) | 0;
    return (t >>> 0) / 4294967296;
  };
  for (let i = 0; i < 12; i++) f();
  return f;
}

export function hash(...xs) {
  // número estable en [0, 1) para una combinación de índices: ctx.hash(i), ctx.hash(i, 7)
  return mezclar(...xs) / 4294967296;
}

export function ruido(x, semilla = 0) {
  // ruido suave 1D en [-1, 1] (interpolación coseno entre valores hash por entero)
  const i = Math.floor(x), f = x - i;
  const a = hash(i, semilla) * 2 - 1, b = hash(i + 1, semilla) * 2 - 1;
  const u = f * f * (3 - 2 * f);
  return a + (b - a) * u;
}

// ---------------------------------------------------------------- curvas de animación
const c1 = 1.70158, c3 = c1 + 1, c4 = (2 * Math.PI) / 3;
export const ease = {
  lineal: (x) => x,
  entrada: (x) => x * x * x,
  salida: (x) => 1 - Math.pow(1 - x, 3),
  suave: (x) => (x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2),
  salidaExpo: (x) => (x >= 1 ? 1 : 1 - Math.pow(2, -10 * x)),
  salidaBack: (x) => 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2),   // pasa de largo y regresa (overshoot)
  entradaBack: (x) => c3 * x * x * x - c1 * x * x,
  salidaElastica: (x) => (x <= 0 ? 0 : x >= 1 ? 1 : Math.pow(2, -10 * x) * Math.sin((x * 10 - 0.75) * c4) + 1),
  rebote: (x) => {
    const n1 = 7.5625, d1 = 2.75;
    if (x < 1 / d1) return n1 * x * x;
    if (x < 2 / d1) return n1 * (x -= 1.5 / d1) * x + 0.75;
    if (x < 2.5 / d1) return n1 * (x -= 2.25 / d1) * x + 0.9375;
    return n1 * (x -= 2.625 / d1) * x + 0.984375;
  },
};

export function limitar(x, a = 0, b = 1) { return x < a ? a : x > b ? b : x; }
export function mezcla(a, b, k) { return a + (b - a) * k; }
export function tramo(t, t0, t1) { return t1 <= t0 ? (t >= t1 ? 1 : 0) : limitar((t - t0) / (t1 - t0)); }

export function resorte(t, { frecuencia = 2.2, amortiguacion = 0.35 } = {}) {
  // respuesta de un resorte de 0 a 1 que empieza en t = 0 (pasa de largo y se asienta): ideal para "pop"
  if (t <= 0) return 0;
  const w = 2 * Math.PI * frecuencia, z = limitar(amortiguacion, 0.01, 0.99);
  const wd = w * Math.sqrt(1 - z * z);
  return 1 - Math.exp(-z * w * t) * (Math.cos(wd * t) + (z * w / wd) * Math.sin(wd * t));
}

// ---------------------------------------------------------------- color
export function rgba(hex, a = 1) {
  const m = /^#?([0-9a-f]{6})$/i.exec(String(hex || ""));
  const v = m ? parseInt(m[1], 16) : 0xffffff;
  return `rgba(${(v >> 16) & 255},${(v >> 8) & 255},${v & 255},${a})`;
}
