// Física secundaria (spring bones) y transiciones sin saltos.
//
// Resortes: pelo, ropa, capa, cola, cables, herramientas colgantes, orejas… Cada hueso-resorte guarda un ángulo
// EXTRA respecto de lo que dice la animación; ese ángulo se mueve como un resorte amortiguado empujado por:
//   - la inercia del giro de su padre y del desplazamiento del actor (si el cuerpo frena, el pelo sigue);
//   - la gravedad (accesorios que cuelgan) y el viento (global con ráfagas de ruido).
// Determinista: se simula a paso fijo (60 Hz) desde t_in del actor, con puntos de control cada 0,5 s; saltar a
// cualquier t (adelante o atrás) da siempre el mismo cuadro.
//
// Transiciones: `empatarFases` elige la fase del clip que entra que mejor coincide con la pose del que sale
// ("motion matching" sencillo), y el fundido usa una curva (clips.evaluarEntradas: curva_mezcla).
import { anguloHueso, matrices, puntoHueso } from "./nucleo.js";
import { deltaClip, mapaHuesos, tiempoDe } from "./clips.js";

const PASO = 1 / 60;
const RE_RESORTE = /(pelo|cabello|mech|coleta|trenza|cola|capa|cable|cuerda|colgante|herramienta|llave|oreja|antena|bufanda|corbata|falda|cinta|tela|seg_|hair|tail|cape|ear|chain)/i;
const clamp = (v, a, b) => (v < a ? a : v > b ? b : v);
const env = (a) => ((a + 180) % 360 + 360) % 360 - 180;

/**
 * params.resortes: true ("auto": huesos con nombres de pelo/cola/capa/cable… o con `resorte` en el rig) | false |
 * lista de huesos (["mano_d", "cola_1+"]) | {huesos, rigidez=70, amortiguacion=8, gravedad=0, inercia=1}.
 * params.viento: número (fuerza) | {fuerza, direccion=0 (grados; 0 = hacia la derecha), rafagas=0.5}.
 */
export function configResortes(params = {}, R) {
  const r = params.resortes;
  if (r === false) return null;
  const o = { rigidez: 70, amortiguacion: 8, gravedad: 0, inercia: 1, ...(r && typeof r === "object" && !Array.isArray(r) ? r : {}) };
  const lista = Array.isArray(r) ? r : Array.isArray(o.huesos) ? o.huesos : null;
  let idx = [];
  if (lista) {
    const mapa = mapaHuesos(R);
    const marcar = (i, hijos) => { if (!idx.includes(i)) idx.push(i); if (hijos) R.huesos.forEach((b, j) => { if (b.padre === i) marcar(j, true); }); };
    for (const n0 of lista) { const h = n0.endsWith("+"), n = h ? n0.slice(0, -1) : n0; const i = mapa.get(n) ?? R.idx.get(n); if (i !== undefined) marcar(i, h); }
  } else if (r === true || r === "auto" || r === undefined) {
    idx = R.huesos.map((b, i) => i).filter((i) => R.huesos[i].padre >= 0 && (RE_RESORTE.test(R.huesos[i].nombre) || R.rig.huesos[i].resorte));
    if (r === undefined && R.tipo === "objeto") idx = [];  // objetos: solo si se pide
  }
  if (!idx.length) return null;
  idx.sort((a, b) => prof(R, a) - prof(R, b));
  const v = params.viento;
  o.viento = v == null ? null : typeof v === "number" ? { fuerza: v, direccion: 0, rafagas: 0.5 } : { direccion: 0, rafagas: 0.5, fuerza: 1, ...v };
  o.huesos = idx;
  o.porHueso = idx.map((i) => ({ ...o, ...(R.rig.huesos[i].resorte || {}) }));
  return o;
}

function prof(R, i) { let n = 0; while (R.huesos[i].padre >= 0) { i = R.huesos[i].padre; n++; } return n; }

/**
 * Ángulos extra (grados) por hueso en t. ctx: {pre(τ) → pose, mundo(τ, [x,y]) → escena, ruido(x, c), t_ini}.
 * sim: objeto de memoria del actor ({} la primera vez).
 */
export function resortesEn(R, t, cfg, ctx, sim) {
  const nb = R.huesos.length, out = new Float32Array(nb);
  if (!cfg) return out;
  const t0 = ctx.t_ini ?? 0;
  if (t <= t0) return out;
  const n = Math.floor((t - t0) / PASO), u = (t - t0) / PASO - n;
  sim.ck ||= new Map();
  // punto de control más cercano hacia atrás
  let k = Math.floor(n / 30) * 30, st = null;
  while (k >= 0 && !(st = sim.ck.get(k))) k -= 30;
  if (!st) { k = 0; st = estadoInicial(R, cfg, ctx, t0); sim.ck.set(0, st); }
  st = copiar(st);
  let prev = st;
  for (let j = k; j < n + 1; j++) {
    prev = st;
    st = paso(R, cfg, ctx, st, t0 + (j + 1) * PASO);
    if ((j + 1) % 30 === 0 && !sim.ck.has(j + 1)) { if (sim.ck.size > 2000) sim.ck.clear(); sim.ck.set(j + 1, copiar(st)); }
  }
  // st = estado en n+1, prev = estado en n → interpolar
  cfg.huesos.forEach((i, q) => { out[i] = prev.th[q] + (st.th[q] - prev.th[q]) * u; });
  return out;
}

function copiar(s) { return { th: Float32Array.from(s.th), v: Float32Array.from(s.v), a1: Float32Array.from(s.a1), a2: Float32Array.from(s.a2), p1: s.p1.map((p) => p.slice()), p2: s.p2.map((p) => p.slice()) }; }

function medir(R, cfg, ctx, tau) {
  const pose = ctx.pre(tau), M = matrices(R, pose);
  return cfg.huesos.map((i) => {
    const b = R.huesos[i];
    const a = anguloHueso(R, M, i);
    const p = ctx.mundo(tau, puntoHueso(R, M, b.padre >= 0 ? b.padre : i, b.padre >= 0 ? "fin" : "inicio"));
    return { a, p };
  });
}

function estadoInicial(R, cfg, ctx, t0) {
  const m = medir(R, cfg, ctx, t0), q = cfg.huesos.length;
  return { th: new Float32Array(q), v: new Float32Array(q), a1: Float32Array.from(m.map((x) => x.a)), a2: Float32Array.from(m.map((x) => x.a)),
    p1: m.map((x) => x.p.slice()), p2: m.map((x) => x.p.slice()) };
}

function paso(R, cfg, ctx, s, tau) {
  const m = medir(R, cfg, ctx, tau), out = copiar(s), dt = PASO;
  cfg.huesos.forEach((i, q) => {
    const c = cfg.porHueso[q], L = Math.max(4, R.huesos[i].largo);
    // aceleración angular del hueso animado (grados/s²) y lineal de su articulación (px/s²)
    const da1 = env(m[q].a - s.a1[q]), da2 = env(s.a1[q] - s.a2[q]);
    const alfa = (da1 - da2) / (dt * dt);
    const ax = (m[q].p[0] - 2 * s.p1[q][0] + s.p2[q][0]) / (dt * dt), ay = (m[q].p[1] - 2 * s.p1[q][1] + s.p2[q][1]) / (dt * dt);
    const ang = (m[q].a + s.th[q]) * Math.PI / 180, dir = [Math.cos(ang), Math.sin(ang)];
    // torque por la aceleración lineal: componente perpendicular al hueso
    const perp = -(ax * -dir[1] + ay * dir[0]) / L * 180 / Math.PI;
    let acc = -c.rigidez * s.th[q] - c.amortiguacion * s.v[q] - c.inercia * clamp(alfa, -2e5, 2e5) * 0.9 + c.inercia * clamp(perp, -4e4, 4e4) * 0.35;
    if (c.gravedad) acc += c.gravedad * 60 * Math.sin(Math.PI / 2 - ang);
    if (cfg.viento) {
      const w = cfg.viento, f = w.fuerza * (1 - w.rafagas + w.rafagas * (0.5 + 0.5 * (ctx.ruido ? ctx.ruido(tau * 0.7, 31) : 0)));
      acc += f * 90 * Math.sin((w.direccion || 0) * Math.PI / 180 - ang);
    }
    out.v[q] = s.v[q] + acc * dt;
    out.th[q] = clamp(s.th[q] + out.v[q] * dt, -70, 70);
    out.a2[q] = s.a1[q]; out.a1[q] = m[q].a;
    out.p2[q] = s.p1[q].slice(); out.p1[q] = m[q].p.slice();
  });
  return out;
}

// ------------------------------------------------------------------ transiciones
/**
 * Elige la fase del clip que ENTRA para que su pose se parezca a la del que SALE en el momento del cambio.
 * entradas ya resueltas (con clip). Modifica `fase` en las que tienen bucle y no traen fase propia.
 */
export function empatarFases(R, entradas, op = {}) {
  const base = entradas.filter((e) => e && e.clip && !(e.mascara && e.mascara.length) && e.modo !== "sumar" && Number.isFinite(e.desde))
    .sort((a, b) => a.desde - b.desde);
  const peso = R.huesos.map((b) => (/muslo|pierna|pie/.test(b.nombre) ? 1.2 : /brazo|antebrazo/.test(b.nombre) ? 0.6 : 0.8));
  for (let j = 0; j < base.length; j++) {
    const e = base[j];
    if (e.fase != null || e.empatar === false || !e.clip.bucle) continue;
    const prev = [...entradas].filter((x) => x && x.clip && x !== e && !(x.mascara && x.mascara.length) && (x.desde ?? -Infinity) < e.desde)
      .sort((a, b) => (b.desde ?? -1e9) - (a.desde ?? -1e9))[0];
    if (!prev) continue;
    const tc = e.desde - (Number.isFinite(prev.desde) ? prev.desde : 0);
    const dp = deltaClip(R, prev.clip, tiempoDe(prev.clip, tc, e.desde, { ...op, ...prev }), { ...op, ...prev });
    let mejor = 0, md = Infinity;
    const N = 24, dur = e.clip.duracion || 1;
    for (let q = 0; q < N; q++) {
      const ph = q / N * dur;
      const d = deltaClip(R, e.clip, ph, { ...op, ...e });
      let s = 0;
      for (let i = 0; i < d.rot.length; i++) { const x = env(d.rot[i] - dp.rot[i]); s += peso[i] * x * x; }
      s += 4e4 * ((d.dy - dp.dy) / R.alto) ** 2;
      if (s < md - 1e-6) { md = s; mejor = ph; }
    }
    e.fase = mejor;
    e._empatada = true;
  }
  return entradas;
}
