// Comportamientos tipo juego. Cada uno es f(tf, t, c) → tf, PURO respecto de t.
// tf = {x, y, sx, sy, rot, op}; c = {p (params), actor, esc (Escena), k (índice en la lista)}.
import { ease, interpolar, lerp } from "./ease.js";
import { ruido } from "./azar.js";
import { rutaDe } from "./ruta.js";

const TAU = Math.PI * 2;

/** Último evento ≤ t: {te, n} (n = índice del evento) o null. Eventos: al_beat/cada o lista `en`. */
export function ultimoEvento(c, t, porDefectoBeat = false) {
  const p = c.p;
  const desde = p.desde ?? -Infinity;
  let mejor = null;
  if (p.cuando && c.esc.eventos) {   // evento entre actores (colisión, proximidad, impacto…): docs/interacciones.md
    c.esc.eventos(p.cuando).forEach((te, n) => { if (te <= t && te >= desde) mejor = { te, n }; });
    if (mejor && p.hasta !== undefined && mejor.te > p.hasta) return null;
    return mejor;
  }
  if (Array.isArray(p.en)) {
    p.en.forEach((te, n) => { if (te <= t && te >= desde) mejor = { te, n }; });
  } else if (typeof p.en === "number" && p.en <= t) {
    mejor = { te: p.en, n: 0 };
  }
  if (p.al_beat || (porDefectoBeat && p.al_beat === undefined && p.en === undefined)) {
    const b = c.esc.ultimoBeat(t, p.cada ?? 1, desde);
    if (b && (!mejor || b.te > mejor.te)) mejor = b;
  }
  if (mejor && p.hasta !== undefined && mejor.te > p.hasta) return null;
  return mejor;
}

function posMundo(c, id, t) {
  const m = c.esc.matrizMundo(id, t);
  return m ? [m[4], m[5]] : null;
}

// memo de resortes: actor.id + k → {t0, dt, vals: {prop: [pos...]}, vels}
const RESORTES = new WeakMap();

export const COMPORTAMIENTOS = {
  fisica(tf, t, c) {
    const f = c.esc.fisica;
    if (!f) return tf;
    const q = f.pose(c.actor.id, t);
    if (!q) return tf;
    return { ...tf, x: q.x, y: q.y, rot: c.p.fijo_rot ? tf.rot : q.rot };
  },

  flotar(tf, t, c) {
    const p = c.p, per = p.periodo ?? 2.4, a = p.amplitud ?? 12, f = (p.fase ?? 0) + TAU * t / per;
    return { ...tf, y: tf.y + a * Math.sin(f), rot: tf.rot + (p.giro ?? 0) * Math.sin(f * 0.5 + 1.3) };
  },

  oscilar(tf, t, c) {
    const p = c.p, prop = p.prop || "y", per = p.periodo ?? 1, a = p.amplitud ?? 20;
    const v = a * Math.sin(TAU * t / per + (p.fase ?? 0));
    const o = { ...tf };
    if (prop === "escala") { o.sx *= 1 + v; o.sy *= 1 + v; }
    else if (prop === "opacidad") o.op = Math.max(0, Math.min(1, o.op + v));
    else o[prop] = (o[prop] ?? 0) + v;
    return o;
  },

  wiggle(tf, t, c) {
    const p = c.p, s = c.semilla, fr = p.frecuencia ?? 2, x = t * fr;
    const a = p.amplitud ?? 10, e = p.escala ?? 0;
    const k = 1 + e * ruido(s, x, 3);
    return { ...tf, x: tf.x + a * ruido(s, x, 0), y: tf.y + a * ruido(s, x, 1), rot: tf.rot + (p.rot ?? 0) * ruido(s, x, 2), sx: tf.sx * k, sy: tf.sy * k };
  },

  ruta(tf, t, c) {
    const p = c.p, r = rutaDe(p);
    const ini = p.inicio ?? c.actor.t_in ?? 0, dur = p.dur ?? 3;
    let u = (t - ini) / dur;
    if (p.bucle) u = u - Math.floor(u); else u = Math.max(0, Math.min(1, u));
    const q = r.en(ease(p.ease || "lineal", u) * r.largo);
    const o = { ...tf };
    if (p.relativo) { const q0 = r.en(0); o.x += q.x - q0.x; o.y += q.y - q0.y; }
    else { o.x = q.x; o.y = q.y; }
    if (p.orientar) {
      let ang = q.ang;
      if (p.espejo_auto && Math.abs(((ang % 360) + 360) % 360 - 180) < 90) { o.sx = -Math.abs(o.sx); ang += 180; }
      o.rot = ang + (p.desfase_rot ?? 0);
    }
    return o;
  },

  orbita(tf, t, c) {
    const p = c.p;
    const cen = p.objetivo ? posMundo(c, p.objetivo, t) || [tf.x, tf.y] : p.centro || [tf.x, tf.y];
    const a = (p.fase ?? 0) + (p.sentido ?? 1) * TAU * t / (p.periodo ?? 3);
    const r = p.radio ?? 200, ry = p.radio_y ?? r;
    const o = { ...tf, x: cen[0] + r * Math.cos(a), y: cen[1] + ry * Math.sin(a) };
    if (p.orientar) o.rot = (a * 180) / Math.PI + 90 * (p.sentido ?? 1);
    return o;
  },

  mirar(tf, t, c) {
    const q = posMundo(c, c.p.objetivo, t);
    if (!q) return tf;
    return { ...tf, rot: (Math.atan2(q[1] - tf.y, q[0] - tf.x) * 180) / Math.PI + (c.p.desfase ?? 0) };
  },

  seguir(tf, t, c) {
    const p = c.p, ret = p.retardo ?? 0.25, suav = p.suavizado ?? 0, off = p.offset || [0, 0];
    let sx = 0, sy = 0, n = 0;
    const N = suav > 0 ? 8 : 1;
    for (let i = 0; i < N; i++) {
      const q = posMundo(c, p.objetivo, Math.max(0, t - ret - (suav * i) / Math.max(1, N - 1)));
      if (q) { sx += q[0]; sy += q[1]; n++; }
    }
    if (!n) return tf;
    return { ...tf, x: sx / n + off[0], y: sy / n + off[1] };
  },

  resorte(tf, t, c) {
    const p = c.p, props = p.props || ["x", "y"], k = p.rigidez ?? 170, d = p.amortiguacion ?? 12;
    const kfs = c.actor.keyframes || [];
    const t0 = c.actor.t_in ?? 0, dt = 1 / 240;
    let memo = RESORTES.get(c.actor);
    if (!memo) { memo = {}; RESORTES.set(c.actor, memo); }
    const clave = c.k + ":" + JSON.stringify(props);
    let m = memo[clave];
    if (!m) {
      const base = { x: c.actor.x ?? 0, y: c.actor.y ?? 0, rot: c.actor.rot ?? 0, escala: c.actor.escala ?? 1, opacidad: c.actor.opacidad ?? 1 };
      m = memo[clave] = { vals: {}, vels: {}, base };
      for (const pr of props) { m.vals[pr] = [interpolar(kfs, pr, t0, base[pr])]; m.vels[pr] = 0; }
    }
    const n = Math.max(0, Math.ceil((t - t0) / dt));
    const o = { ...tf };
    for (const pr of props) {
      const arr = m.vals[pr];
      let v = m.vels[pr];
      while (arr.length <= n + 1) {
        const i = arr.length - 1, ti = t0 + i * dt;
        const obj = interpolar(kfs, pr, ti, m.base[pr]);
        v += (-k * (arr[i] - obj) - d * v) * dt;
        arr.push(arr[i] + v * dt);
      }
      m.vels[pr] = v;
      const f = (t - t0) / dt, i = Math.max(0, Math.floor(f)), u = f - i;
      const val = arr[i] + ((arr[i + 1] ?? arr[i]) - arr[i]) * u;
      const delta = val - interpolar(kfs, pr, t, m.base[pr]);
      if (pr === "escala") { o.sx *= 1 + delta; o.sy *= 1 + delta; }
      else if (pr === "opacidad") o.op += delta;
      else o[pr] += delta;
    }
    return o;
  },

  aparecer(tf, t, c) {
    const p = c.p, en = p.en ?? c.actor.t_in ?? 0, dur = p.dur ?? 0.45, modo = p.modo || "pop";
    const u = (t - en) / dur;
    if (u < 0) return { ...tf, op: 0 };
    if (u >= 1) return tf;
    const o = { ...tf };
    const e0 = p.desde_escala ?? 0;
    if (modo === "pop" || modo === "rebote" || modo === "elastico") {
      const s = lerp(e0, 1, ease(modo === "pop" ? "atras" : "elastico", u));
      o.sx *= s; o.sy *= s;
      o.op *= Math.min(1, u / 0.25);
    } else if (modo === "caer") {
      o.y -= (p.distancia ?? 500) * (1 - ease("rebote", u));
    } else if (modo === "deslizar") {
      const ang = ((p.direccion ?? 180) * Math.PI) / 180, dd = (p.distancia ?? 600) * (1 - ease("cubica_salida", u));
      o.x += Math.cos(ang) * dd; o.y += Math.sin(ang) * dd;
      o.op *= Math.min(1, u / 0.3);
    } else if (modo === "fundido") {
      o.op *= u;
    }
    return o;
  },

  desaparecer(tf, t, c) {
    const p = c.p, en = p.en ?? (c.actor.t_out ?? 1e9) - (p.dur ?? 0.3), dur = p.dur ?? 0.3, modo = p.modo || "fundido";
    const u = (t - en) / dur;
    if (u <= 0) return tf;
    if (u >= 1) return { ...tf, op: 0 };
    const o = { ...tf };
    if (modo === "pop" || modo === "encoger") { const s = 1 - ease(modo === "pop" ? "atras_entrada" : "entrada", u); o.sx *= s; o.sy *= s; }
    else o.op *= 1 - u;
    return o;
  },

  squash(tf, t, c) {
    const p = c.p, dur = p.dur ?? 0.35, f = p.fuerza ?? 0.25;
    let ev = ultimoEvento(c, t);
    let amp = f;
    const fis = c.esc.fisica;
    if (fis && c.esc.tieneFisica(c.actor.id)) {
      const imp = fis.impactosDe(c.actor.id, t);
      const u = imp[imp.length - 1];
      if (u && (!ev || u[0] > ev.te)) { ev = { te: u[0], n: imp.length - 1 }; amp = f * Math.min(1.5, u[1] / 900); }
    }
    if (!ev) return tf;
    const u = (t - ev.te) / dur;
    if (u >= 1) return tf;
    const a = amp * Math.exp(-4 * u) * Math.cos(u * Math.PI * 2.2);
    return { ...tf, sx: tf.sx * (1 + a), sy: tf.sy * (1 - a) };
  },

  disparador(tf, t, c) {
    const p = c.p, dur = p.dur ?? 0.4, accion = p.accion || "saltar";
    const ev = ultimoEvento(c, t, true);
    if (!ev) return tf;
    const u = Math.min(1, (t - ev.te) / dur);
    const o = { ...tf };
    if (accion === "girar") { o.rot += (p.grados ?? 360) * (ev.n + ease("cubica_salida", u)); return o; }
    if (u >= 1) return o;
    if (accion === "saltar") {
      o.y -= (p.altura ?? 120) * 4 * u * (1 - u);
      const s = 0.12 * Math.sin(u * Math.PI);
      o.sx *= 1 - s * 0.6; o.sy *= 1 + s;
    } else if (accion === "pulso") {
      const s = 1 + (p.escala ?? 0.18) * (1 - u) * (1 - u); o.sx *= s; o.sy *= s;
    } else if (accion === "sacudir") {
      const a = (p.fuerza ?? 16) * (1 - u);
      o.x += a * ruido(c.semilla, t * 30, 0); o.y += a * ruido(c.semilla, t * 30, 1);
    } else if (accion === "parpadeo") {
      o.op *= Math.floor(u * 10) % 2 ? 0.15 : 1;
    }
    return o;
  },

  // ---------------------------------------------------------------- interacciones entre actores
  /** Parenting a un hueso o punto de otro actor: {objetivo, punto: "mano_d"|"cabeza"|…, offset, rot (hereda giro)}. */
  pegar(tf, t, c) {
    const p = c.p, q = c.esc.puntoDe ? c.esc.puntoDe(p.objetivo, p.punto || "centro", t) : null;
    if (!q) return tf;
    const off = p.offset || [0, 0], o = { ...tf, x: q[0] + off[0], y: q[1] + off[1] };
    if (p.rot) { const m = c.esc.matrizMundo(p.objetivo, t); if (m) o.rot = tf.rot + (Math.atan2(m[1], m[0]) * 180) / Math.PI; }
    return o;
  },

  /** Vuelo en arco de un punto de A a un punto de B entre desde y hasta (lanzar / pasar / atrapar). */
  arco(tf, t, c) {
    const p = c.p, d0 = p.desde ?? 0, d1 = p.hasta ?? d0 + 0.6;
    const ini = p.de && c.esc.puntoDe ? c.esc.puntoDe(p.de.objetivo, p.de.punto || "centro", d0) : [tf.x, tf.y];
    const fin = p.a && c.esc.puntoDe ? c.esc.puntoDe(p.a.objetivo, p.a.punto || "centro", Math.min(t, d1)) : null;
    if (!ini || !fin) return tf;
    const u = ease(p.ease || "lineal", Math.max(0, Math.min(1, (t - d0) / Math.max(1e-6, d1 - d0))));
    return { ...tf, x: lerp(ini[0], fin[0], u), y: lerp(ini[1], fin[1], u) - (p.altura ?? 120) * 4 * u * (1 - u),
      rot: tf.rot + (p.giros ?? 0) * 360 * u };
  },

  /** Mira hacia otro actor volteándose (personajes): {objetivo, frente: 1 si de origen mira a la derecha, zona}. */
  encarar(tf, t, c) {
    const p = c.p, q = posMundo(c, p.objetivo, t);
    if (!q) return tf;
    const dx = q[0] - tf.x;
    if (Math.abs(dx) < (p.zona ?? 4)) return tf;
    return (dx > 0 ? 1 : -1) === (p.frente ?? 1) ? tf : { ...tf, sx: -tf.sx };
  },

  /** Persigue a otro actor con retardo y se detiene a `distancia` px (eje x; `vertical: true` también y). */
  perseguir(tf, t, c) {
    const p = c.p, q = posMundo(c, p.objetivo, Math.max(0, t - (p.retardo ?? 0.6)));
    if (!q) return tf;
    const lado = p.lado ?? (q[0] >= tf.x ? -1 : 1), dist = p.distancia ?? 160;
    const o = { ...tf, x: q[0] + lado * dist };
    if (p.vertical) o.y = q[1];
    return o;
  },

  /** Huye / se deja empujar: mantiene al menos `distancia` px (eje x) del objetivo, empujado suavemente. */
  huir(tf, t, c) {
    const p = c.p, q = posMundo(c, p.objetivo, t);
    if (!q) return tf;
    const dist = p.distancia ?? 180, dx = tf.x - q[0];
    if (Math.abs(dx) >= dist) return tf;
    const s = dx === 0 ? (p.lado ?? 1) : Math.sign(dx);
    return { ...tf, x: q[0] + s * dist, rot: tf.rot + s * (p.inclinar ?? 0) * (1 - Math.abs(dx) / dist) };
  },

  pulso(tf, t, c) {
    const p = c.p, dur = p.dur ?? 0.3;
    const ev = ultimoEvento(c, t, true);
    if (!ev) return tf;
    const u = (t - ev.te) / dur;
    if (u >= 1) return tf;
    const s = 1 + (p.escala ?? 0.08) * (1 - u) * (1 - u);
    return { ...tf, sx: tf.sx * s, sy: tf.sy * s };
  },

  llegar(tf, t, c) {
    const p = c.p, en = p.en ?? 0, dur = p.dur ?? 0.8;
    const u = (t - en) / dur;
    if (u <= 0) return tf;
    const e = u >= 1 ? 1 : ease(p.ease || "atras", u);
    const o = { ...tf };
    for (const pr of ["x", "y", "rot"]) if (p[pr] !== undefined) o[pr] = lerp(tf[pr], p[pr], e);
    if (p.escala !== undefined) { o.sx = lerp(tf.sx, p.escala * Math.sign(tf.sx || 1), e); o.sy = lerp(tf.sy, p.escala, e); }
    if (p.opacidad !== undefined) o.op = lerp(tf.op, p.opacidad, e);
    return o;
  },

  parpadeo(tf, t, c) {
    const p = c.p, v = Math.sin(TAU * t * (p.frecuencia ?? 8)) >= 0 ? 1 : p.min ?? 0;
    return { ...tf, op: tf.op * v };
  },
};

// ---------------------------------------------------------------- cámara
// cam = {x, y, zoom, rot}
export const COMPORTAMIENTOS_CAMARA = {
  seguir(cam, t, c) {
    const p = c.p, suav = p.suavizado ?? 0.3, off = p.offset || [0, 0], N = 10;
    let sx = 0, sy = 0, n = 0;
    for (let i = 0; i < N; i++) {
      const q = posMundo(c, p.objetivo, Math.max(0, t - (suav * i) / (N - 1)));
      if (q) { sx += q[0]; sy += q[1]; n++; }
    }
    if (!n) return cam;
    const w = p.peso ?? 1;
    return { ...cam, x: lerp(cam.x, sx / n + off[0], w), y: lerp(cam.y, sy / n + off[1], w) };
  },
  shake(cam, t, c) {
    const p = c.p, f = p.fuerza ?? 18, fr = p.frecuencia ?? 20;
    let a = f;
    if (p.en !== undefined || p.al_beat || p.impactos || p.cuando) {
      let ev = ultimoEvento(c, t);
      if (p.impactos && c.esc.fisica) {
        const imp = c.esc.fisica.impactosDe(p.impactos, t).filter((x) => x[1] >= (p.umbral ?? 250));
        const u = imp[imp.length - 1];
        if (u && (!ev || u[0] > ev.te)) ev = { te: u[0], n: imp.length - 1, k: Math.min(1.5, u[1] / 1200) };
      }
      if (!ev) return cam;
      a = f * (ev.k ?? 1) * Math.exp(-(p.caida ?? 6) * (t - ev.te));
      if (a < 0.05) return cam;
    }
    return { ...cam, x: cam.x + a * ruido(c.semilla, t * fr, 0), y: cam.y + a * ruido(c.semilla, t * fr, 1), rot: cam.rot + (p.giro ?? 0.6) * (a / f) * ruido(c.semilla, t * fr, 2) };
  },
  zoom(cam, t, c) {
    const p = c.p, u = (t - (p.desde ?? 0)) / (p.dur ?? 1);
    return { ...cam, zoom: cam.zoom * lerp(p.de ?? 1, p.a ?? 1.3, ease(p.ease || "suave", u)) };
  },
  pulso(cam, t, c) {
    const p = c.p, dur = p.dur ?? 0.25;
    const ev = ultimoEvento(c, t, true);
    if (!ev) return cam;
    const u = (t - ev.te) / dur;
    if (u >= 1) return cam;
    return { ...cam, zoom: cam.zoom * (1 + (p.escala ?? 0.04) * (1 - u) * (1 - u)) };
  },
};
