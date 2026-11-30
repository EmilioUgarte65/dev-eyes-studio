// Clips de animación retargeteables (formato de-anim v1; referencia en Python: videostudio/animacion/rig/clips.py).
// - valorPista / muestrear: keyframes [t, v, ease?] con los easings de core/ease.js + "curva" (Hermite).
// - enlazar(R, clip): retarget por NOMBRES de hueso estándar (alias en inglés, Mixamo, _l/_r, izq/der…) o por
//   posición en la cadena ("@0.5"); espejo automático si el rig mira a la izquierda; ajuste de reposo opcional.
// - aplicarClip(R, pose, clip, tc, op): suma el clip (peso, amplitud, máscara, modo reemplazar/sumar).
// - evaluarEntradas(R, pose, entradas, t, op): secuencia con fundido cruzado normalizado + capas con máscara.
// Todo es función pura de t (determinista).
import { EASES } from "../core/ease.js";
import { beatEn } from "./nucleo.js";

export const HUESOS_HUMANOIDE = ["pelvis", "torso", "cabeza", "brazo_i", "antebrazo_i", "mano_i", "brazo_d", "antebrazo_d",
  "mano_d", "muslo_i", "pierna_i", "pie_i", "muslo_d", "pierna_d", "pie_d"];
export const LIMITES = { pelvis: [-30, 30], torso: [-40, 75], cabeza: [-45, 45], brazo: [-200, 80], antebrazo: [-160, 10],
  mano: [-70, 70], muslo: [-130, 50], pierna: [-5, 160], pie: [-75, 90] };
export const EASE_NOMBRES = [...Object.keys(EASES), "curva"];
export const baseDe = (n) => n.replace(/_[id]$/, "");
export const limiteDe = (n) => LIMITES[baseDe(n)] || null;
const RAIZ = ["dx", "dy", "giro", "ex", "ey"];

// ------------------------------------------------------------------ pistas
export function valorPista(keys, t, easeDef = "curva", lento = 0) {
  const n = keys.length;
  if (!n) return 0;
  if (n === 1 || t <= keys[0][0]) return keys[0][1];
  if (t >= keys[n - 1][0]) return keys[n - 1][1];
  let lo = 0, hi = n - 1;
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (keys[m][0] <= t) lo = m; else hi = m; }
  const a = keys[lo], b = keys[lo + 1], dt = Math.max(1e-9, b[0] - a[0]);
  let u = (t - a[0]) / dt;
  // slow-in/slow-out extra (modificador del runtime; 0 = igual que clips.py): frena al llegar y al salir de cada clave
  const e = a[2] || easeDef;
  // (en "curva" no: la Hermite ya pasa suave por las claves y frenar en cada una la volvería entrecortada)
  if (lento > 0 && e !== "curva") u = u + (u * u * (3 - 2 * u) - u) * Math.min(1, lento);
  if (e === "curva") {
    const p = lo > 0 ? keys[lo - 1] : a, q = lo + 2 < n ? keys[lo + 2] : b;
    const m0 = (b[1] - p[1]) / Math.max(1e-9, b[0] - p[0]) * dt, m1 = (q[1] - a[1]) / Math.max(1e-9, q[0] - a[0]) * dt;
    const u2 = u * u, u3 = u2 * u;
    return (2 * u3 - 3 * u2 + 1) * a[1] + (u3 - 2 * u2 + u) * m0 + (-2 * u3 + 3 * u2) * b[1] + (u3 - u2) * m1;
  }
  const f = EASES[e] || EASES.suave;
  return a[1] + (b[1] - a[1]) * f(Math.min(1, Math.max(0, u)));
}

/** Tiempo local → tiempo del clip (bucle con bucle_desde; sin bucle se queda en el último cuadro). */
export function tiempoClip(clip, tc, bucle = clip.bucle) {
  const dur = Math.max(1e-6, clip.duracion || 1);
  if (bucle) {
    const ini = Math.min(Math.max(0, clip.bucle_desde || 0), dur * 0.999);
    if (tc < ini) return Math.max(0, tc);
    const L = dur - ini;
    return ini + (((tc - ini) % L) + L) % L;
  }
  return Math.min(dur, Math.max(0, tc));
}

/** {nombre de pista: valor} en el tiempo del clip ya envuelto. */
export function muestrear(clip, tt, lento = 0) {
  const out = {}, e = clip.easing || "curva";
  for (const [n, k] of Object.entries(clip.pistas || {})) out[n] = valorPista(k, tt, e, lento);
  for (const [n, k] of Object.entries(clip.raiz || {})) out["$" + n] = valorPista(k, tt, e, lento);
  return out;
}

// ------------------------------------------------------------------ retarget
const IZQ = new Set(["l", "left", "izq", "izquierdo", "izquierda", "i", "lft"]);
const DER = new Set(["r", "right", "der", "derecho", "derecha", "d", "rgt"]);
const ALIAS = {
  pelvis: ["pelvis", "hips", "hip", "cadera", "caderas", "root", "raiz", "pelvic"],
  torso: ["torso", "spine", "spine1", "chest", "pecho", "columna", "tronco", "body", "upperbody", "espalda"],
  cabeza: ["cabeza", "head", "neck", "cuello", "craneo"],
  brazo: ["brazo", "upperarm", "arm", "uparm", "hombro", "shoulder", "biceps"],
  antebrazo: ["antebrazo", "forearm", "lowerarm", "lowarm", "elbow", "codo"],
  mano: ["mano", "hand", "wrist", "muneca", "palm"],
  muslo: ["muslo", "thigh", "upleg", "upperleg", "femur"],
  pierna: ["pierna", "shin", "calf", "leg", "lowerleg", "lowleg", "knee", "rodilla", "espinilla", "canilla"],
  pie: ["pie", "foot", "ankle", "tobillo", "toe", "pies"],
};
const BASE_ALIAS = new Map(Object.entries(ALIAS).flatMap(([b, l]) => l.map((a) => [a, b])));
const PADRES_STD = new Set(HUESOS_HUMANOIDE);

export function normalizarNombre(nombre) {
  const s = String(nombre).split(":").pop().replace(/([a-z0-9])([A-Z])/g, "$1_$2").toLowerCase();
  let lado = "";
  const resto = [];
  for (const x of s.split(/[_.\-\s]+/).filter((x) => x && x !== "mixamorig")) {
    if (!lado && IZQ.has(x)) lado = "_i"; else if (!lado && DER.has(x)) lado = "_d"; else resto.push(x);
  }
  if (!resto.length) return null;
  let clave = resto.join("");
  if (!BASE_ALIAS.has(clave)) clave = clave.replace(/\d+$/, "");
  const b = BASE_ALIAS.get(clave);
  if (!b) return null;
  if (b === "pelvis" || b === "torso" || b === "cabeza") return lado ? null : b;
  return lado ? b + lado : null;
}

/** Map estándar → índice de hueso del rig (cacheado en R). */
export function mapaHuesos(R) {
  if (R._mapaStd) return R._mapaStd;
  const m = new Map();
  R.huesos.forEach((b, i) => { if (PADRES_STD.has(b.nombre) && !m.has(b.nombre)) m.set(b.nombre, i); });
  R.huesos.forEach((b, i) => { const s = normalizarNombre(b.nombre); if (s && !m.has(s)) m.set(s, i); });
  const head = R.huesos.findIndex((b) => normalizarNombre(b.nombre) === "cabeza" && /head|cabeza/i.test(b.nombre));
  if (head >= 0 && !R.idx.has("cabeza")) m.set("cabeza", head);
  return (R._mapaStd = m);
}

function profundidad(R) {
  if (R._profC) return R._profC;
  const d = R.huesos.map(() => 0);
  R.huesos.forEach((b, i) => { d[i] = b.padre >= 0 ? d[b.padre] + 1 : 0; });
  d.max = Math.max(1, ...d);
  return (R._profC = d);
}

const envolver = (a) => ((a + 180) % 360 + 360) % 360 - 180;
const ENLACES = new WeakMap();

/** Enlace clip → rig: [{pista, i, k}] (k = factor), cadena, raíz y corrección de reposo. Cacheado. */
export function enlazar(R, clip) {
  let porR = ENLACES.get(clip);
  if (!porR) { porR = new WeakMap(); ENLACES.set(clip, porR); }
  let E = porR.get(R);
  if (E) return E;
  const f = R.frente < 0 ? -1 : 1, mapa = mapaHuesos(R), rot = [], esc = [], cadena = [], prof = [];
  const pos = Object.keys(clip.pistas || {}).filter((n) => n[0] === "@").map((n) => [+n.slice(1), n]).sort((a, b) => a[0] - b[0]);
  if (pos.length) {
    const prof = profundidad(R);
    R.huesos.forEach((b, i) => {
      if (!prof[i]) return;
      const u = prof[i] / prof.max, s = b.nombre.startsWith("seg_b") ? -1 : 1;
      let j = 0;
      while (j < pos.length - 1 && pos[j + 1][0] < u) j++;
      if (u <= pos[0][0]) cadena.push({ i, a: pos[0][1], b: pos[0][1], w: 0, k: s * f });
      else if (j >= pos.length - 1) cadena.push({ i, a: pos[j][1], b: pos[j][1], w: 0, k: s * f });
      else { const [ua, na] = pos[j], [ub, nb] = pos[j + 1]; cadena.push({ i, a: na, b: nb, w: (u - ua) / Math.max(1e-9, ub - ua), k: s * f }); }
    });
  }
  const G = signos(R, mapa), inv = new Map([...mapa].map(([s, i]) => [i, s]));
  const frontal = vistaDe(R) === "frente" && !(clip.etiquetas || []).includes("frente");
  for (const n of Object.keys(clip.pistas || {})) {
    if (n[0] === "@") continue;
    const [h, sfx] = n.split(".");
    const i = mapa.get(h) ?? R.idx.get(h);
    if (i === undefined) continue;
    if (sfx === "sl" || sfx === "sa") esc.push({ pista: n, i, cual: sfx });
    else if (sfx === "z") prof.push({ pista: n, i });  // profundidad (2.5D): +1 = una capa más adelante
    else rot.push({ pista: n, i, k: G[i] * (frontal && inv.has(i) ? FRENTE_ESCALA[baseDe(inv.get(i))] ?? 1 : 1) });
  }
  // ajuste de reposo: que el ángulo en el mundo coincida con el esqueleto de origen del clip (o el canónico:
  // brazos y piernas colgando). Automático si el dibujo está en otra pose de reposo (p. ej. en T).
  const reposo = clip.reposo || REPOSO_STD, solo = clip.reposo ? null : EXTREMIDADES;
  const usa = (s) => s !== undefined && reposo[s] !== undefined && (!solo || solo.includes(baseDe(s)));
  const W = (i) => R.huesos[i].ang0 * 180 / Math.PI;
  const angClip = (s, i) => (G[i] > 0 ? reposo[s] : 180 - reposo[s]);
  const ajuste = new Float32Array(R.huesos.length);
  R.huesos.forEach((b, i) => {
    const s = inv.get(i);
    if (!usa(s)) return;
    let c = envolver(angClip(s, i) - W(i));
    const ps = b.padre >= 0 ? inv.get(b.padre) : undefined;
    if (usa(ps)) c -= envolver(angClip(ps, b.padre) - W(b.padre));
    ajuste[i] = envolver(c);
  });
  const desvio = tipoReposo(R) !== "abajo";
  E = { f, rot, esc, cadena, prof, ajuste, desvio, n: rot.length + esc.length + cadena.length + prof.length };
  porR.set(R, E);
  return E;
}

/** Corrección automática de reposo del rig (ceros si su reposo ya es el canónico). Para límites articulares. */
const VACIO = { pistas: {}, raiz: {} };
export function correccionReposo(R) {
  if (R._corrReposo) return R._corrReposo;
  const E = enlazar(R, VACIO);
  return (R._corrReposo = E.desvio ? E.ajuste : new Float32Array(R.huesos.length));
}

const EXTREMIDADES = ["brazo", "antebrazo", "muslo", "pierna"];
const REPOSO_BASE = { pelvis: -90, torso: -90, cabeza: -90, brazo: 90, antebrazo: 90, mano: 90, muslo: 90, pierna: 90, pie: 0 };
const REPOSO_STD = Object.fromEntries(HUESOS_HUMANOIDE.map((h) => [h, REPOSO_BASE[baseDe(h)]]));
const FRENTE_ESCALA = { torso: 0.3, pelvis: 0.3, cabeza: 0.5, muslo: 0.35, pierna: 0.35, pie: 0.35 };

/** 0 = el hueso cuelga vertical; 90 = horizontal. */
const desdeAbajo = (b) => Math.abs(envolver(b.ang0 * 180 / Math.PI - 90));

/** "abajo" | "A" | "T" (brazos en reposo; o lo elegido a mano en rig.reposo.modo). Igual que clips.tipo_reposo. */
export function tipoReposo(R) {
  if (R._tipoReposo) return R._tipoReposo;
  const modo = R.rig.reposo && R.rig.reposo.modo;
  if (modo === "abajo" || modo === "A" || modo === "T") return (R._tipoReposo = modo);
  const mapa = mapaHuesos(R), angs = ["brazo_i", "brazo_d"].map((s) => mapa.get(s)).filter((i) => i !== undefined).map((i) => desdeAbajo(R.huesos[i]));
  const m = angs.length ? Math.max(...angs) : 0;
  return (R._tipoReposo = m < 25 ? "abajo" : m < 60 ? "A" : "T");
}

/** Vista guardada o detectada al vuelo en rigs viejos (igual que construir.detectar_vista). */
export function vistaDe(R) {
  if (R._vista) return R._vista;
  let v = R.rig.vista;
  if (!v) {
    v = "perfil";
    const m = mapaHuesos(R), t = m.get("torso"), bi = m.get("brazo_i"), bd = m.get("brazo_d");
    if (R.tipo === "humanoide" && t !== undefined && bi !== undefined && bd !== undefined) {
      const r = Math.abs(R.huesos[bi].ix - R.huesos[bd].ix) / (R.huesos[t].largo || 1);
      const P = (R.rig.pose && R.rig.pose.puntos) || {};
      let centrada = false;
      if (P.nariz && P.hombro_i && P.hombro_d) {
        const mid = (P.hombro_i[0] + P.hombro_d[0]) / 2;
        centrada = Math.abs(P.nariz[0] - mid) < 0.18 * Math.max(1, Math.abs(P.hombro_i[0] - P.hombro_d[0]));
      }
      v = r < 0.3 ? "perfil" : r > 0.55 && centrada ? "frente" : "tres_cuartos";
    }
  }
  return (R._vista = v);
}

/** Signo por hueso: el frente en perfil; DE FRENTE (o con los brazos abiertos, pose en A o T) las extremidades del
 *  lado izquierdo de la imagen se reflejan para que "adelante/arriba" abra hacia afuera en los dos lados. */
export function signos(R, mapa = mapaHuesos(R)) {
  if (R._signos) return R._signos;
  const f = R.frente < 0 ? -1 : 1, out = R.huesos.map(() => f);
  if (vistaDe(R) === "frente" || tipoReposo(R) !== "abajo") {
    const t = mapa.get("torso") ?? mapa.get("pelvis");
    const inv = new Map([...mapa].map(([s, i]) => [i, s]));
    const lado = (i) => { const s = inv.get(i); return s && /_[id]$/.test(s); };
    if (t !== undefined) R.huesos.forEach((b, i) => {
      if (!lado(i)) return;
      let r = i;
      while (R.huesos[r].padre >= 0 && lado(R.huesos[r].padre)) r = R.huesos[r].padre;
      out[i] = R.huesos[r].ix >= R.huesos[t].ix ? 1 : -1;
    });
  }
  return (R._signos = out);
}

// ------------------------------------------------------------------ evaluación
/** Delta del clip en su tiempo tt: {rot Float32Array, sl, sa, dx, dy, giro, ex, ey} (unidades del rig). */
export function deltaClip(R, clip, tt, op = {}) {
  const E = enlazar(R, clip), m = muestrear(clip, tt, op.lento || 0), nb = R.huesos.length;
  const d = { rot: new Float32Array(nb), sl: new Float32Array(nb), sa: new Float32Array(nb), z: new Float32Array(nb), dx: 0, dy: 0, giro: 0, ex: 0, ey: 0 };
  const A = op.amplitud ?? 1;
  for (const r of E.rot) d.rot[r.i] += m[r.pista] * r.k * A;
  for (const c of E.cadena) d.rot[c.i] += (m[c.a] + (m[c.b] - m[c.a]) * c.w) * c.k * A;
  for (const s of E.esc) d[s.cual][s.i] += (m[s.pista] - 1) * A;
  for (const z of E.prof || []) d.z[z.i] += m[z.pista];
  const aj = op.ajuste_reposo ?? clip.ajuste_reposo ?? (E.desvio ? 1 : 0);
  if (aj) for (let i = 0; i < nb; i++) d.rot[i] += E.ajuste[i] * aj;
  if (m.$dx !== undefined) d.dx = m.$dx * R.alto * E.f * A;
  if (m.$dy !== undefined) d.dy = m.$dy * R.alto * A;
  if (m.$giro !== undefined) d.giro = m.$giro * E.f * A;
  if (m.$ex !== undefined) d.ex = (m.$ex - 1) * A;
  if (m.$ey !== undefined) d.ey = (m.$ey - 1) * A;
  return d;
}

/** Tiempo del clip para un tiempo local tc (velocidad, fase, bucle y, si el clip es "al beat", el ritmo). */
export function tiempoDe(clip, tc, t, op = {}) {
  if (clip.ritmo && clip.ritmo.beats && (op.beats || op.bpm) && op.sincronizar !== false) {
    const b = beatEn(t, op), nb = clip.ritmo.beats;
    return ((((b.n % nb) + nb) % nb) + b.u) / nb * clip.duracion;
  }
  return tiempoClip(clip, tc * (op.velocidad ?? 1) + (op.fase || 0), op.bucle ?? clip.bucle);
}

function sumarDelta(pose, d, w, mascara) {
  for (let i = 0; i < d.rot.length; i++) {
    if (mascara && !mascara[i]) continue;
    pose.rot[i] += d.rot[i] * w; pose.sl[i] += d.sl[i] * w; pose.sa[i] += d.sa[i] * w;
    if (pose.z && d.z) pose.z[i] += d.z[i] * w;
  }
  if (!mascara || mascara.raiz) {
    pose.dx += d.dx * w; pose.dy += d.dy * w; pose.giro = (pose.giro || 0) + d.giro * w;
    pose.ex += d.ex * w; pose.ey += d.ey * w;
  }
}

/** Suma un clip a la pose (tc = tiempo local de la entrada). op: {peso, amplitud, velocidad, fase, bucle, bpm, beats}. */
export function aplicarClip(R, pose, clip, tc, op = {}, t = tc) {
  const d = deltaClip(R, clip, tiempoDe(clip, tc, t, op), op);
  sumarDelta(pose, d, op.peso ?? 1, null);
  return pose;
}

function mascaraDe(R, lista) {
  if (!lista || !lista.length) return null;
  const mapa = mapaHuesos(R), m = new Uint8Array(R.huesos.length);
  for (const n of lista) {
    if (n === "raiz") { m.raiz = true; continue; }
    if (n.endsWith("*")) { const b = n.slice(0, -1); HUESOS_HUMANOIDE.filter((h) => h.startsWith(b)).forEach((h) => { const i = mapa.get(h); if (i !== undefined) m[i] = 1; }); continue; }
    const i = mapa.get(n) ?? R.idx.get(n);
    if (i !== undefined) m[i] = 1;
  }
  // brazo completo: si se nombra "brazo_i" también van sus hijos
  const hijos = (i) => R.huesos.forEach((b, j) => { if (b.padre === i && !m[j]) { m[j] = 1; hijos(j); } });
  if (lista.some((n) => n.endsWith("+"))) for (const n of lista.filter((x) => x.endsWith("+"))) { const i = mapa.get(n.slice(0, -1)) ?? R.idx.get(n.slice(0, -1)); if (i !== undefined) { m[i] = 1; hijos(i); } }
  return m;
}

const rampa = (t, a, b) => Math.min(1, Math.max(0, (t - a) / Math.max(1e-9, b - a)));

/**
 * Entradas ya resueltas: [{clip, desde, hasta, mezcla=0.3, velocidad, bucle, peso, amplitud, fase,
 *   mascara: [huesos] | null, modo: "reemplazar"|"sumar"}]. Sin máscara = base (fundido cruzado normalizado);
 * con máscara o modo "sumar" = capa encima (p. ej. caminar + saludar solo con el brazo).
 */
export function evaluarEntradas(R, pose, entradas, t, op = {}) {
  const base = [], capas = [];
  for (const e of entradas) if (e && e.clip) ((e.mascara && e.mascara.length) || e.modo === "sumar" || e.capa ? capas : base).push(e);
  const nb = R.huesos.length;
  const acc = { rot: new Float32Array(nb), sl: new Float32Array(nb), sa: new Float32Array(nb), z: new Float32Array(nb), dx: 0, dy: 0, giro: 0, ex: 0, ey: 0 };
  let wsum = 0;
  const pesoDe = (e) => {
    const m = e.mezcla ?? op.mezcla ?? 0.3, h = m / 2;
    const desde = e.desde ?? -Infinity, hasta = e.hasta ?? Infinity;
    // curva de la mezcla (transiciones sin saltos): e.curva_mezcla / op.curva_mezcla = un easing ("suave")
    const cm = e.curva_mezcla ?? op.curva_mezcla, f = cm && EASES[cm] ? EASES[cm] : (u) => u;
    let w = e.peso ?? 1;
    if (Number.isFinite(desde)) w *= m > 0 ? f(rampa(t, desde - h, desde + h)) : t >= desde ? 1 : 0;
    if (Number.isFinite(hasta)) w *= m > 0 ? 1 - f(rampa(t, hasta - h, hasta + h)) : t < hasta ? 1 : 0;
    return w;
  };
  const tLocal = (e) => (Number.isFinite(e.desde) ? t - e.desde : (op.t_local ?? t));
  for (const e of base) {
    const w = pesoDe(e);
    if (w <= 0) continue;
    const d = deltaClip(R, e.clip, tiempoDe(e.clip, tLocal(e), t, { ...op, ...e }), { ...op, ...e });
    sumarDelta(acc, d, w, null);
    wsum += w;
  }
  const k = wsum > 1 ? 1 / wsum : 1;
  sumarDelta(pose, acc, k, null);
  for (const e of capas) {
    const w = pesoDe(e);
    if (w <= 0) continue;
    const d = deltaClip(R, e.clip, tiempoDe(e.clip, tLocal(e), t, { ...op, ...e }), { ...op, ...e });
    const M = mascaraDe(R, e.mascara);
    if (e.modo === "sumar") { sumarDelta(pose, d, w, M); continue; }
    // reemplazar: en los huesos de la máscara, la capa manda (mezcla por peso)
    for (let i = 0; i < nb; i++) {
      if (M && !M[i]) continue;
      pose.rot[i] += (d.rot[i] - pose.rot[i]) * w;
      pose.sl[i] += ((1 + d.sl[i]) - pose.sl[i]) * w;
      pose.sa[i] += ((1 + d.sa[i]) - pose.sa[i]) * w;
      if (pose.z) pose.z[i] += (d.z[i] - pose.z[i]) * w;
    }
    if (M && M.raiz) { pose.dx += (d.dx - pose.dx) * w; pose.dy += (d.dy - pose.dy) * w; }
  }
  return pose;
}

/** Pose "cruda" de un clip en tt (grados por nombre de pista), útil para el editor. */
export function poseClip(clip, tt) { return muestrear(clip, tiempoClip(clip, tt)); }

// ------------------------------------------------------------------ utilidades de edición
/** Ramer-Douglas-Peucker sobre [[t, v]] (conserva extremos). */
export function reducir(keys, tol) {
  if (keys.length <= 2) return keys.map((k) => k.slice());
  const keep = new Uint8Array(keys.length); keep[0] = keep[keys.length - 1] = 1;
  const pila = [[0, keys.length - 1]];
  while (pila.length) {
    const [a, b] = pila.pop();
    if (b - a < 2) continue;
    let mx = -1, im = -1;
    for (let i = a + 1; i < b; i++) {
      const v = keys[a][1] + (keys[b][1] - keys[a][1]) * (keys[i][0] - keys[a][0]) / Math.max(1e-9, keys[b][0] - keys[a][0]);
      const e = Math.abs(keys[i][1] - v);
      if (e > mx) { mx = e; im = i; }
    }
    if (mx > tol) { keep[im] = 1; pila.push([a, im], [im, b]); }
  }
  return keys.filter((_, i) => keep[i]).map(([t, v]) => [Math.round(t * 1e4) / 1e4, Math.round(v * 1e3) / 1e3]);
}

/** Suavizado gaussiano simple (radio en muestras) de una serie. */
export function suavizar(vals, r = 2) {
  if (r <= 0) return vals.slice();
  const out = new Array(vals.length), s = r / 2 || 1;
  for (let i = 0; i < vals.length; i++) {
    let a = 0, w = 0;
    for (let j = -r; j <= r; j++) { const k = i + j; if (k < 0 || k >= vals.length) continue; const g = Math.exp(-(j * j) / (2 * s * s)); a += vals[k] * g; w += g; }
    out[i] = a / w;
  }
  return out;
}

/** brazo_i ↔ brazo_d (espejo izquierda-derecha de una pose {nombre: valor}). */
export function intercambiarLados(p) {
  const o = {};
  for (const [k, v] of Object.entries(p)) {
    const [b, s] = k.split(".");
    const n = b.endsWith("_i") ? b.slice(0, -2) + "_d" : b.endsWith("_d") ? b.slice(0, -2) + "_i" : b;
    o[s ? n + "." + s : n] = v;
  }
  return o;
}

/** Recorta un valor a los límites articulares del hueso estándar. */
export function limitar(nombre, v) { const L = limiteDe(nombre); return L ? Math.min(L[1], Math.max(L[0], v)) : v; }

/** Nombres de las animaciones procedurales que tienen clip equivalente en la biblioteca. */
export const PROCEDURAL_A_CLIP = { idle: "idle", respirar: "respirar", caminar: "caminar", correr: "correr", saltar: "saltar",
  saludar: "saludar", bailar: "bailar", ondear: "ondear" };
