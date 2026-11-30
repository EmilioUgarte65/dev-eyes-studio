// Azar determinista: todo sale de una semilla (nunca Math.random).

export function hash32(...xs) {
  let h = 0x811c9dc5 | 0;
  for (const x of xs) {
    const s = typeof x === "number" ? String(x) : String(x ?? "");
    for (let i = 0; i < s.length; i++) {
      h ^= s.charCodeAt(i);
      h = Math.imul(h, 0x01000193);
    }
    h ^= 0x2f;
    h = Math.imul(h, 0x01000193);
  }
  return h >>> 0;
}

/** mulberry32: devuelve () => [0, 1). */
export function rng(semilla) {
  let a = semilla >>> 0;
  return function () {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Valor aleatorio sin estado para (semilla, i, canal) en [0,1). */
export function valor(semilla, i, canal = 0) {
  let h = hash32(semilla, i, canal);
  h = Math.imul(h ^ (h >>> 16), 0x45d9f3b);
  h = Math.imul(h ^ (h >>> 16), 0x45d9f3b);
  h ^= h >>> 16;
  return (h >>> 0) / 4294967296;
}

/** Ruido 1D suave (value noise con interpolación quíntica, 2 octavas), en [-1, 1]. */
export function ruido(semilla, x, canal = 0) {
  let total = 0, amp = 1, frec = 1, norm = 0;
  for (let o = 0; o < 2; o++) {
    const xx = x * frec, i = Math.floor(xx), f = xx - i;
    const u = f * f * f * (f * (f * 6 - 15) + 10);
    const a = valor(semilla, i, canal * 7 + o) * 2 - 1;
    const b = valor(semilla, i + 1, canal * 7 + o) * 2 - 1;
    total += (a + (b - a) * u) * amp;
    norm += amp;
    amp *= 0.5;
    frec *= 2.03;
  }
  return total / norm;
}
