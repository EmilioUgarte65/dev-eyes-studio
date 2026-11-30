// Visemas, parpadeo y mirada (funciones puras de t). Espejo de videostudio/animacion/caras/visemas.py.
//   X cerrada · A · E (e, i) · O · U · MBP (m b v p) · FV (f) · C (otras consonantes) · S (sonrisa)
// La lista de visemas es [[t, visema], …]: cada uno se mantiene hasta el siguiente.
import { tiemposLetras } from "../actores/globo.js";
import { hash32, rng } from "../core/azar.js";

export const FORMAS = {
  X:   { abre: 0.0,  ancho: 0.0,   redondo: 0.0, dientes: 0.0, presion: 0.0, labio_inf: 0.0, curva: 0.0 },
  A:   { abre: 1.0,  ancho: 0.1,   redondo: 0.0, dientes: 0.3, presion: 0.0, labio_inf: 0.0, curva: 0.0 },
  E:   { abre: 0.5,  ancho: 0.5,   redondo: 0.0, dientes: 1.0, presion: 0.0, labio_inf: 0.0, curva: 0.1 },
  O:   { abre: 0.75, ancho: -0.35, redondo: 1.0, dientes: 0.0, presion: 0.0, labio_inf: 0.0, curva: 0.0 },
  U:   { abre: 0.35, ancho: -0.6,  redondo: 1.0, dientes: 0.0, presion: 0.0, labio_inf: 0.0, curva: 0.0 },
  MBP: { abre: 0.0,  ancho: -0.05, redondo: 0.0, dientes: 0.0, presion: 1.0, labio_inf: 0.0, curva: 0.0 },
  FV:  { abre: 0.15, ancho: 0.15,  redondo: 0.0, dientes: 1.0, presion: 0.0, labio_inf: 1.0, curva: 0.0 },
  C:   { abre: 0.3,  ancho: 0.2,   redondo: 0.0, dientes: 1.0, presion: 0.0, labio_inf: 0.0, curva: 0.0 },
  S:   { abre: 0.1,  ancho: 0.7,   redondo: 0.0, dientes: 0.6, presion: 0.0, labio_inf: 0.0, curva: 1.0 },
};
export const VISEMAS = Object.keys(FORMAS);
const CLAVES = Object.keys(FORMAS.X);
const VOCAL = { a: "A", e: "E", i: "E", o: "O", u: "U" };

const sinAcentos = (c) => c.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
const suena = (c) => /[\p{L}\p{N}]/u.test(c);   // = sonidos.suena (letras y dígitos)

/** Índice del visema activo en t (búsqueda binaria; -1 antes del primero). */
function indiceEn(lista, t) {
  let a = 0, b = lista.length - 1, r = -1;
  while (a <= b) { const m = (a + b) >> 1; if (lista[m][0] <= t + 1e-9) { r = m; a = m + 1; } else b = m - 1; }
  return r;
}

export function visemaEn(lista, t) {
  const i = lista && lista.length ? indiceEn(lista, t) : -1;
  return i < 0 ? "X" : lista[i][1];
}

/** Forma de la boca en t con transición suave de `trans` s entre visemas (coarticulación). */
export function formaEn(lista, t, trans = 0.06) {
  if (!lista || !lista.length) return { ...FORMAS.X, visema: "X" };
  const i = indiceEn(lista, t);
  const v = i < 0 ? "X" : lista[i][1];
  const f = FORMAS[v] || FORMAS.X;
  const ti = i < 0 ? -Infinity : lista[i][0];
  const prev = i <= 0 ? "X" : lista[i - 1][1];
  const u = trans > 0 ? Math.min(1, (t - ti) / trans) : 1;
  if (u >= 1 || !(FORMAS[prev])) return { ...f, visema: v };
  const s = u * u * (3 - 2 * u), p = FORMAS[prev], out = { visema: v };
  for (const k of CLAVES) out[k] = p[k] + (f[k] - p[k]) * s;
  return out;
}

/** Boca de un globo con blips: mismo conteo que sonidos.py (tiemposLetras + suena). */
export function visemasBlips(texto, cps = 16, inicio = 0) {
  const chars = [...String(texto)], ts = tiemposLetras(texto, cps, inicio);
  const paso = 1 / Math.max(1e-3, +cps), dur = paso * 0.9;
  const segs = [];
  chars.forEach((c, i) => {
    if (!suena(c)) return;
    const b = sinAcentos(c);
    let v;
    if (VOCAL[b]) v = VOCAL[b];
    else if ("mbpv".includes(b)) v = "MBP";
    else if (b === "f") v = "FV";
    else {
      v = "C";
      for (const c2 of chars.slice(i + 1)) {
        if (!suena(c2)) break;
        const b2 = sinAcentos(c2);
        if (VOCAL[b2]) { v = "ou".includes(b2) ? VOCAL[b2] : "C"; break; }
      }
    }
    segs.push([ts[i], ts[i] + dur, v]);
  });
  for (let k = 0; k + 1 < segs.length; k++) if (segs[k + 1][0] - segs[k][1] < paso * 1.2) segs[k][1] = segs[k + 1][0];
  // fundir repetidos y armar [[t, v]] con "X" en los huecos
  const out = [];
  let fin = null;
  for (const [a, b, v] of segs) {
    if (fin !== null && a - fin > 1e-6) out.push([+fin.toFixed(3), "X"]);
    if (!out.length || out[out.length - 1][1] !== v) out.push([+a.toFixed(3), v]);
    fin = b;
  }
  if (fin !== null) out.push([+fin.toFixed(3), "X"]);
  const lim = [];   // mismos t por redondeo: gana el último (igual que _salida en Python)
  for (const [t, v] of out) {
    if (lim.length && Math.abs(lim[lim.length - 1][0] - t) < 1e-9) lim[lim.length - 1][1] = v;
    else if (!lim.length || lim[lim.length - 1][1] !== v) lim.push([t, v]);
  }
  return lim;
}

/** Une varias listas (diálogos sucesivos). */
export function mezclarListas(...listas) {
  const todo = listas.flat().filter(Boolean).sort((a, b) => a[0] - b[0]);
  const out = [];
  for (const [t, v] of todo) {
    if (out.length && Math.abs(out[out.length - 1][0] - t) < 1e-9) out[out.length - 1][1] = v;
    else if (!out.length || out[out.length - 1][1] !== v) out.push([t, v]);
  }
  return out;
}

// ------------------------------------------------------------------ parpadeo determinista
const _parp = new Map();
/** Instantes de parpadeo (s) para una semilla, calculados en orden desde 0 (deterministas). op: {cada (4 s medio),
 *  doble (0.15 = prob. de parpadeo doble)}. */
export function parpadeos(semilla, hasta, op = {}) {
  const cada = op.cada ?? 4, doble = op.doble ?? 0.15;
  const k = `${semilla}|${cada}|${doble}`;
  let m = _parp.get(k);
  if (!m) { m = { r: rng(hash32(semilla, "parpadeo")), lista: [], t: 0 }; m.t = 0.4 + m.r() * cada * 0.6; _parp.set(k, m); }
  while (m.t <= hasta + 1) {
    m.lista.push(m.t);
    if (m.r() < doble) m.lista.push(m.t + 0.26);
    m.t += cada * (0.45 + m.r() * 1.1);
  }
  return m.lista;
}

/** Apertura de los ojos (0 cerrados … 1 abiertos) en t. Un parpadeo dura 0.16 s: cierra 0.06, cerrado 0.03,
 *  abre 0.07. op.parpadeo === false lo apaga; op.cerrar = [[t0, t1]] tramos con ojos cerrados a mano. */
export function aperturaEn(t, semilla, op = {}) {
  if (op.cerrar) for (const [a, b] of op.cerrar) if (t >= a && t <= b) return 0;
  if (op.parpadeo === false) return 1;
  const L = parpadeos(semilla, t, op);
  let a = 0, b = L.length - 1, i = -1;
  while (a <= b) { const m = (a + b) >> 1; if (L[m] <= t) { i = m; a = m + 1; } else b = m - 1; }
  let ap = 1;
  for (const j of [i, i - 1]) {
    if (j < 0) continue;
    const d = t - L[j];
    let v = 1;
    if (d < 0.06) v = 1 - d / 0.06;
    else if (d < 0.09) v = 0;
    else if (d < 0.16) v = (d - 0.09) / 0.07;
    ap = Math.min(ap, v);
  }
  return ap;
}

// ------------------------------------------------------------------ mirada
function interpKf(ks, t, clave) {
  const k = ks.filter((q) => q[clave] !== undefined);
  if (!k.length) return 0;
  if (t <= k[0].t) return k[0][clave];
  for (let i = 0; i + 1 < k.length; i++) {
    if (t < k[i + 1].t) {
      const u = (t - k[i].t) / Math.max(1e-6, k[i + 1].t - k[i].t), s = u * u * (3 - 2 * u);
      return k[i][clave] + (k[i + 1][clave] - k[i][clave]) * s;
    }
  }
  return k[k.length - 1][clave];
}

/** Dirección de la mirada [x, y] en -1..1 (x + = derecha de la imagen, y + = abajo). mirada = [x, y] |
 *  [{t, x, y} | {t, a: "idActor"}] ; vivo = micro-movimientos deterministas. `objetivo(id, t)` → [dx, dy] (lo da el actor). */
export function miradaEn(mirada, t, semilla, op = {}) {
  let x = 0, y = 0;
  if (Array.isArray(mirada) && mirada.length === 2 && typeof mirada[0] === "number") [x, y] = mirada;
  else if (Array.isArray(mirada) && mirada.length) {
    const ks = mirada.slice().sort((a, b) => a.t - b.t);
    let act = ks[0];
    for (const k of ks) if (k.t <= t) act = k;
    if (act.a && op.objetivo) [x, y] = op.objetivo(act.a, t) || [0, 0];
    else { x = interpKf(ks, t, "x"); y = interpKf(ks, t, "y"); }
  } else if (mirada && typeof mirada === "object" && mirada.a && op.objetivo) [x, y] = op.objetivo(mirada.a, t) || [0, 0];
  if (op.vivo !== false) {   // sacadas: saltitos cada 0.7-2.2 s
    const r = rng(hash32(semilla, "sacada", Math.floor(t / 1.4)));
    const amp = op.amp_vivo ?? 0.18;
    x += (r() * 2 - 1) * amp; y += (r() * 2 - 1) * amp * 0.5;
  }
  return [Math.max(-1, Math.min(1, x)), Math.max(-1, Math.min(1, y))];
}
