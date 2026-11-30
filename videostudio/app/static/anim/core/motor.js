// Runtime de escenas animadas de Dev-eyes Studio (el mismo en el editor y en el render final).
//   const esc = await cargarEscena(json, {recursos});   esc.dibujar(ctx, t);   esc.estado(t)
// Determinista: sin Math.random ni relojes; la física corre a paso fijo con historial (core/fisica.js).
import { interpolar } from "./ease.js";
import { hash32, rng, ruido } from "./azar.js";
import { COMPORTAMIENTOS, COMPORTAMIENTOS_CAMARA } from "./comportamientos.js";
import { Fisica } from "./fisica.js";
import { matrices as matricesRig, aplicar as aplicarRig } from "../rig/nucleo.js";

export const VERSION = "anim1";
export const FORMATO = "deveyes/escena@1";

// ------------------------------------------------------------------ matrices [a, b, c, d, e, f]
const I = [1, 0, 0, 1, 0, 0];
export function mul(m, n) {
  return [m[0] * n[0] + m[2] * n[1], m[1] * n[0] + m[3] * n[1], m[0] * n[2] + m[2] * n[3], m[1] * n[2] + m[3] * n[3],
    m[0] * n[4] + m[2] * n[5] + m[4], m[1] * n[4] + m[3] * n[5] + m[5]];
}
export function matTf(x, y, rotG, sx, sy) {
  const r = (rotG * Math.PI) / 180, c = Math.cos(r), s = Math.sin(r);
  return [c * sx, s * sx, -s * sy, c * sy, x, y];
}
export function aplicar(m, x, y) { return [m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]]; }

// ------------------------------------------------------------------ carga de módulos de actores
const ALIAS = { sprite: "imagen" };
const MODULOS = new Map();
function importarActor(tipo, base) {
  const nombre = ALIAS[tipo] || tipo;
  if (!/^[a-z0-9_]+$/i.test(nombre)) return Promise.reject(new Error(`tipo de actor inválido: ${tipo}`));
  const url = new URL(`${nombre}.js`, base).href;
  if (!MODULOS.has(url)) MODULOS.set(url, import(url));
  return MODULOS.get(url);
}

// puntos típicos ([u, v] del recuadro) para actores sin huesos (imagen, modelo3d, silueta…)
const PUNTOS = { centro: [0.5, 0.5], cabeza: [0.5, 0.12], arriba: [0.5, 0], pies: [0.5, 1], abajo: [0.5, 1],
  mano: [0.78, 0.52], torso: [0.5, 0.38], pecho: [0.5, 0.35], frente: [0.85, 0.45], espalda: [0.15, 0.45] };
const encogerCaja = (c, f) => { const dx = (c[2] - c[0]) * f / 2, dy = (c[3] - c[1]) * f / 2; return [c[0] + dx, c[1] + dy, c[2] - dx, c[3] - dy]; };

const ACTOR_DEF = { x: 0, y: 0, escala: 1, escala_x: 1, escala_y: 1, rot: 0, opacidad: 1, pivote: [0.5, 0.5], z: 0, t_in: 0, t_out: null };

export class Escena {
  constructor(json, recursos) {
    this.json = json;
    this.W = json.ancho || 1920;
    this.H = json.alto || 1080;
    this.semilla = json.semilla ?? 1;
    this.duracion = json.duracion ?? null;
    this.recursos = recursos;
    this.actores = [];
    this.porId = new Map();
    this.memo = new Map();
    this.fisica = null;
    this._conFisica = new Set();
    this._gl = null;
    this.errores = [];
  }

  // -------------------------------------------------------------- ritmo
  _beatsBase() {
    if (this._bb) return this._bb;
    const r = this.json.ritmo || {};
    if (Array.isArray(r.beats) && r.beats.length) {
      const bs = r.beats.map((b) => +b + (r.desfase || 0)).sort((a, b) => a - b);
      this._bb = { lista: bs };
    } else {
      const bpm = r.bpm || 120;
      this._bb = { spb: 60 / bpm, pb: (r.primer_beat || 0) + (r.desfase || 0) };
    }
    return this._bb;
  }
  _expandida(cada) {
    const b = this._beatsBase();
    this._exp ||= new Map();
    if (!this._exp.has(cada)) {
      const L = b.lista, out = [];
      const sub = cada < 1 ? Math.round(1 / cada) : 1, paso = cada >= 1 ? Math.round(cada) : 1;
      for (let i = 0; i < L.length; i += paso) {
        const sig = L[i + paso] ?? (L[i] + (i >= paso ? L[i] - L[i - paso] : 0.5));
        for (let j = 0; j < sub; j++) out.push(L[i] + ((sig - L[i]) * j) / sub);
      }
      this._exp.set(cada, out);
    }
    return this._exp.get(cada);
  }
  /** Último beat ≤ t (cada = 0.5, 1, 2, 4...), contando desde `desde`: {te, n}. */
  ultimoBeat(t, cada = 1, desde = -Infinity) {
    const b = this._beatsBase();
    if (b.lista) {
      let best = null, n = 0;
      for (const te of this._expandida(cada)) {
        if (te < desde - 1e-9) continue;
        if (te > t + 1e-9) break;
        best = { te, n: n++ };
      }
      return best;
    }
    const per = b.spb * cada;
    const ini = Number.isFinite(desde) ? b.pb + Math.ceil((desde - b.pb) / per - 1e-9) * per : b.pb;
    if (t < ini - 1e-9) return null;
    const n = Math.floor((t - ini) / per + 1e-9);
    return { te: ini + n * per, n };
  }
  /** Beats en [a, b). */
  beats(a, b, cada = 1) {
    const bb = this._beatsBase();
    if (bb.lista) return this._expandida(cada).filter((x) => x >= a - 1e-9 && x < b);
    const out = [], per = bb.spb * cada;
    let k = Math.ceil((a - bb.pb) / per - 1e-9);
    for (let te = bb.pb + k * per; te < b; te = bb.pb + ++k * per) if (te >= a - 1e-9) out.push(te);
    return out;
  }

  // -------------------------------------------------------------- carga
  async cargar(baseActores) {
    const defs = this.json.actores || [];
    defs.forEach((d, i) => {
      const a = { def: { ...ACTOR_DEF, ...d, id: d.id ?? `a${i}` }, i, mod: null, datos: null, error: null, hijos: [], pivoteExplicito: d.pivote !== undefined };
      a.semilla = hash32(this.semilla, a.def.id);
      this.actores.push(a);
      this.porId.set(a.def.id, a);
    });
    for (const a of this.actores) if (a.def.padre && this.porId.has(a.def.padre)) this.porId.get(a.def.padre).hijos.push(a);
    await Promise.all(this.actores.map(async (a) => {
      try {
        a.mod = await importarActor(a.def.tipo || "forma", baseActores);
        const rec = this.recursos.paraActor ? this.recursos.paraActor(a.semilla, this) : this.recursos;
        a.datos = a.mod.cargar ? await a.mod.cargar(a.def.params || {}, rec, a.def) : {};
        // contrato opcional: el actor propone su pivote (p. ej. los pies de un rig) si la escena no trae uno
        if (!a.pivoteExplicito && a.mod.pivoteDefecto) {
          const pv = a.mod.pivoteDefecto(a.datos, a.def.params || {});
          if (Array.isArray(pv) && pv.length === 2) a.def.pivote = pv;
        }
      } catch (e) {
        a.error = String(e && e.message ? e.message : e);
        this.errores.push(`${a.def.id}: ${a.error}`);
      }
    }));
    // física: actores con comportamiento "fisica"
    const cuerpos = [];
    for (const a of this.actores) {
      const comp = (a.def.comportamientos || []).find((c) => c.tipo === "fisica");
      if (!comp || a.error) continue;
      this._conFisica.add(a.def.id);
      const lim = this.limites(a, a.def.t_in);
      const piv = a.def.pivote || [0.5, 0.5];
      cuerpos.push({
        id: a.def.id, p: comp, t_in: Math.max(a.def.t_in || 0, comp.desde ?? 0), t_out: a.def.t_out,
        pose0: (t) => this.poseKeyframes(a, t),
        caja: { w: lim.w, h: lim.h, cx: lim.x + lim.w / 2 - (lim.x + piv[0] * lim.w), cy: lim.y + lim.h / 2 - (lim.y + piv[1] * lim.h) },
      });
    }
    if (cuerpos.length) this.fisica = new Fisica(this.json.fisica, cuerpos, this.W, this.H);
    return this;
  }

  tieneFisica(id) { return this._conFisica.has(id); }

  limites(a, t) {
    if (a.error || !a.mod || !a.mod.limites) return a.error ? { x: 0, y: 0, w: 100, h: 100 } : { x: 0, y: 0, w: 0, h: 0 };
    try { return a.mod.limites(t, this._estadoActor(a, t, null)) || { x: 0, y: 0, w: 0, h: 0 }; } catch { return { x: 0, y: 0, w: 0, h: 0 }; }
  }

  // -------------------------------------------------------------- transformaciones
  poseKeyframes(a, t) {
    const d = a.def, k = d.keyframes || [];
    const esc = interpolar(k, "escala", t, d.escala);
    return {
      x: interpolar(k, "x", t, d.x), y: interpolar(k, "y", t, d.y), rot: interpolar(k, "rot", t, d.rot),
      sx: esc * interpolar(k, "escala_x", t, d.escala_x), sy: esc * interpolar(k, "escala_y", t, d.escala_y),
      op: interpolar(k, "opacidad", t, d.opacidad),
    };
  }

  /** Transformación local (sin padre ni cámara) tras keyframes y comportamientos. */
  local(a, t) {
    const key = a.def.id + (this._escaneando ? "|S|" : "|L|") + t;
    const m = this.memo.get(key);
    if (m) return m;
    let tf = this.poseKeyframes(a, t);
    (a.def.comportamientos || []).forEach((p, k) => {
      if (p.activo === false) return;
      if (this._escaneando && p.cuando) return;   // al buscar eventos no se aplican las reacciones (sin recursión)
      if (p.tipo !== "fisica" && ((p.desde !== undefined && t < p.desde && !["aparecer", "llegar"].includes(p.tipo)) || (p.hasta !== undefined && t > p.hasta))) return;
      const f = COMPORTAMIENTOS[p.tipo];
      if (!f) return;
      const nuevo = f(tf, t, { p, actor: a.def, esc: this, k, semilla: hash32(a.semilla, k, p.tipo) });
      const w = p.peso ?? 1;
      tf = w >= 1 ? nuevo : { x: tf.x + (nuevo.x - tf.x) * w, y: tf.y + (nuevo.y - tf.y) * w, rot: tf.rot + (nuevo.rot - tf.rot) * w, sx: tf.sx + (nuevo.sx - tf.sx) * w, sy: tf.sy + (nuevo.sy - tf.sy) * w, op: tf.op + (nuevo.op - tf.op) * w };
    });
    tf.op = Math.max(0, Math.min(1, tf.op));
    this.memo.set(key, tf);
    return tf;
  }

  /** Matriz en coordenadas de ESCENA (padres incluidos, sin cámara) del pivote del actor. */
  matrizMundo(id, t, _prof = 0) {
    const a = typeof id === "string" ? this.porId.get(id) : id;
    if (!a || _prof > 32) return null;
    const tf = this.local(a, t);
    let m = matTf(tf.x, tf.y, tf.rot, tf.sx, tf.sy);
    if (a.def.padre && this.porId.has(a.def.padre)) {
      const pm = this.matrizMundo(a.def.padre, t, _prof + 1); // hijos: relativos al PIVOTE del padre
      if (pm) m = mul(pm, m);
    }
    return m;
  }

  opacidadMundo(a, t) {
    let op = this.local(a, t).op, p = a.def.padre, n = 0;
    while (p && this.porId.has(p) && n++ < 32) { const pa = this.porId.get(p); op *= this.local(pa, t).op; p = pa.def.padre; }
    return op;
  }

  visible(a, t) {
    const d = a.def;
    if (t < (d.t_in || 0) - 1e-9) return false;
    if (d.t_out !== null && d.t_out !== undefined && t >= d.t_out - 1e-9) return false;
    let p = d.padre, n = 0;
    while (p && this.porId.has(p) && n++ < 32) { const pa = this.porId.get(p); if (!this.visible(pa, t)) return false; p = pa.def.padre; }
    return true;
  }

  camara(t) {
    const c = this.json.camara || {};
    const k = c.keyframes || [];
    let cam = { x: interpolar(k, "x", t, c.x ?? this.W / 2), y: interpolar(k, "y", t, c.y ?? this.H / 2), zoom: interpolar(k, "zoom", t, c.zoom ?? 1), rot: interpolar(k, "rot", t, c.rot ?? 0) };
    (c.comportamientos || []).forEach((p, i) => {
      if ((p.desde !== undefined && t < p.desde && p.tipo !== "zoom") || (p.hasta !== undefined && t > p.hasta)) return;
      const f = COMPORTAMIENTOS_CAMARA[p.tipo];
      if (f) cam = f(cam, t, { p, esc: this, actor: { id: "_camara" }, semilla: hash32(this.semilla, "cam", i) });
    });
    return cam;
  }

  matrizCamara(t) {
    const c = this.camara(t);
    return mul(mul([1, 0, 0, 1, this.W / 2, this.H / 2], matTf(0, 0, -c.rot, c.zoom, c.zoom)), [1, 0, 0, 1, -c.x, -c.y]);
  }

  _estadoActor(a, t, extra) {
    const esc = this;
    return {
      datos: a.datos, params: this._paramsEn(a, t), actor: a.def, t_local: t - (a.def.t_in || 0),
      tf: extra && extra.tf, escena: { ancho: this.W, alto: this.H, semilla: this.semilla, ritmo: this.json.ritmo, beats: (x, y, c) => esc.beats(x, y, c), ultimoBeat: (x, c) => esc.ultimoBeat(x, c), impactos: (id, t2) => (esc.fisica ? esc.fisica.impactosDe(id, t2) : []),
        transformDe: (id, t2 = t) => esc.transformDe(id, t2), camara: (t2 = t) => esc.camara(t2),
        puntoDe: (id, nombre, t2 = t) => esc.puntoDe(id, nombre, t2), eventos: (cuando) => esc.eventos(cuando) },
      azar: (n = 0) => rng(hash32(a.semilla, n)),
      ruido: (x, canal = 0) => ruido(a.semilla, x, canal),
      mundo: (ctx) => { if (extra && extra.base) ctx.setTransform(...extra.base); },
      transformEn: (t2) => { const tf = esc.local(a, t2), m = esc.matrizMundo(a, t2); return { ...tf, x: m[4], y: m[5], matriz: m }; },
      gl: extra && extra.gl, escala_salida: extra ? extra.s : 1,
      limites: (t2) => esc.limites(a, t2),
    };
  }

  _glPara(w, h) {
    if (typeof document === "undefined" && typeof OffscreenCanvas === "undefined") return null;
    if (this._gl && this._gl.canvas.width === w && this._gl.canvas.height === h) return this._gl;
    const cv = typeof document !== "undefined" ? document.createElement("canvas") : new OffscreenCanvas(w, h);
    cv.width = w; cv.height = h;
    const op = { alpha: true, premultipliedAlpha: true, preserveDrawingBuffer: true, antialias: true };
    const gl = cv.getContext("webgl2", op) || cv.getContext("webgl", op);
    this._gl = gl ? { canvas: cv, gl } : null;
    return this._gl;
  }

  /** Transformación en el mundo de otro actor en t: {x, y, sx, sy, rot, op, visible, matriz, caja} o null. */
  transformDe(id, t) {
    const a = this.porId.get(id);
    if (!a) return null;
    const tf = this.local(a, t), m = this.matrizMundo(a, t);
    const lim = this.limites(a, t), piv = a.def.pivote || [0.5, 0.5];
    const ox = -(lim.x + piv[0] * lim.w), oy = -(lim.y + piv[1] * lim.h);
    const esq = [[lim.x + ox, lim.y + oy], [lim.x + lim.w + ox, lim.y + oy], [lim.x + lim.w + ox, lim.y + lim.h + oy], [lim.x + ox, lim.y + lim.h + oy]].map(([x, y]) => aplicar(m, x, y));
    const xs = esq.map((p) => p[0]), ys = esq.map((p) => p[1]);
    return { x: m[4], y: m[5], sx: tf.sx, sy: tf.sy, rot: tf.rot, op: this.opacidadMundo(a, t), visible: this.visible(a, t), matriz: m,
      caja: [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)] };
  }

  // -------------------------------------------------------------- interacciones (docs/interacciones.md)
  /** Punto con nombre de un actor en coordenadas de ESCENA: "mano_d", "mano_i", "cabeza", "pies", "centro",
   *  "arriba"… Rig 2D: el extremo del hueso posado (con IK y espejo; "<hueso>:inicio" para su arranque).
   *  Otros actores: `params.puntos[nombre]` ([u, v] del recuadro) o un punto típico del recuadro. Contrato
   *  opcional del actor: `export function punto(nombre, t, estado) → [x, y]` locales (de limites()). */
  puntoDe(id, nombre = "centro", t = 0) {
    const a = this.porId.get(id);
    if (!a || a.error) return null;
    const key = id + "|P|" + nombre + "|" + t + (this._escaneando ? "S" : "") + (this._sinIK ? "N" : "");
    if (this.memo.has(key)) return this.memo.get(key);
    const m = this.matrizMundo(a, t), lim = this.limites(a, t), piv = a.def.pivote || [0.5, 0.5];
    const prm = a.def.params || {};
    let loc = null;
    try {
      if (a.mod && a.mod.punto) loc = a.mod.punto(nombre, t, this._estadoActor(a, t, null));
      if (!loc && a.mod && a.mod.poseEn && a.datos && a.datos.R) loc = this._puntoRig(a, nombre, t);
    } catch { loc = null; }
    if (!loc) {
      const uv = (prm.puntos && prm.puntos[nombre]) || PUNTOS[nombre] || PUNTOS[String(nombre).replace(/_[id]$/, "")] || [0.5, 0.5];
      loc = [lim.x + uv[0] * lim.w, lim.y + uv[1] * lim.h];
    }
    const q = aplicar(m, loc[0] - (lim.x + piv[0] * lim.w), loc[1] - (lim.y + piv[1] * lim.h));
    this.memo.set(key, q);
    return q;
  }

  _puntoRig(a, nombre, t) {
    const d = a.datos, R = d.R;
    let [hb, cual] = String(nombre).split(":");
    if (!R.idx.has(hb)) {   // "mano" sin lado: la del lado _d; "cabeza", "pies"… alias comunes
      const al = { mano: "mano_d", manos: "mano_d", pie: "pie_d", pies: "pie_d", torso: "torso", pecho: "torso" }[hb];
      if (al && R.idx.has(al)) hb = al;
      else if (R.idx.has(hb + "_d")) hb = hb + "_d";
      else return null;
    }
    const i = R.idx.get(hb), b = R.huesos[i];
    const pose = a.mod.poseEn(t, this._estadoActor(a, t, null));
    const M = matricesRig(R, pose);
    const [x, y] = cual === "inicio" ? aplicarRig(b.padre >= 0 ? M[b.padre] : M[i], b.ix, b.iy) : aplicarRig(M[i], b.fx, b.fy);
    const lx = x * d.k, ly = y * d.k;
    return [(a.def.params || {}).espejo ? d.w - lx : lx, ly];
  }

  /** params del actor en t. IK con ventana (`desde`, `hasta`, `fundido`), objetivo dinámico ({actor, punto}: el
   *  punto de OTRO actor, p. ej. alinear la mano con la de la pareja) y `espacio: "escena"` con espejo: el motor
   *  lo convierte a px locales del actor sin espejo (espacio "motor") antes de pasarlo a rig2d. */
  _paramsEn(a, t) {
    const p = a.def.params || {};
    if (!p.ik || this._sinIK) return this._sinIK && p.ik ? { ...p, ik: [] } : p;
    const lista = Array.isArray(p.ik) ? p.ik : [p.ik];
    if (!lista.some((q) => q && (q.desde !== undefined || q.hasta !== undefined || q.espacio === "escena" || (q.objetivo && q.objetivo.actor)))) return p;
    const iks = [];
    for (const q of lista) {
      if (!q) continue;
      const d0 = q.desde ?? -Infinity, d1 = q.hasta ?? Infinity, fu = Math.max(1e-3, q.fundido ?? 0.25);
      if (t < d0 || t > d1) continue;
      let w = (q.peso ?? 1) * Math.min(1, Number.isFinite(d0) ? (t - d0) / fu : 1, Number.isFinite(d1) ? (d1 - t) / fu : 1);
      if (w <= 0) continue;
      let o = q.objetivo, esc = q.espacio === "escena";
      if (o && !Array.isArray(o) && typeof o === "object" && o.actor) {
        const prev = this._sinIK; this._sinIK = true;
        try { o = this.puntoDe(o.actor, o.punto || "mano", t); } finally { this._sinIK = prev; }
        if (!o) continue;
        esc = true;
      } else if (Array.isArray(o) && o.length && typeof o[0] === "object") {
        const k = o.slice().sort((x, y) => x.t - y.t);
        o = [interpolar(k, "x", t, k[0].x), interpolar(k, "y", t, k[0].y)];
      }
      if (!esc || !Array.isArray(o) || !a.datos) { iks.push({ ...q, peso: w, objetivo: o }); continue; }
      const m = this.matrizMundo(a, t), det = m[0] * m[3] - m[1] * m[2];
      const dx = o[0] - m[4], dy = o[1] - m[5];
      const piv = a.def.pivote || [0.5, 0.5], W = a.datos.w || 0, H = a.datos.h || 0;
      let lx = (m[3] * dx - m[2] * dy) / det + piv[0] * W;
      const ly = (-m[1] * dx + m[0] * dy) / det + piv[1] * H;
      if (p.espejo) lx = W - lx;
      iks.push({ ...q, peso: w, objetivo: [lx, ly], espacio: "motor" });
    }
    return { ...p, ik: iks };
  }

  /** Instantes (s de la escena, ordenados) en que ocurre un evento entre actores. Determinista: se busca a paso
   *  fijo desde `desde` (memoizado). cuando = {tipo: colision|proximidad|separacion|impacto|fin, a, b,
   *  distancia (px), encoger (0.25: recorta las cajas transparentes), desde, hasta, paso (1/30), una_vez}. */
  eventos(cuando) {
    if (!cuando || typeof cuando !== "object") return [];
    const key = JSON.stringify(cuando);
    this._ev ||= new Map();
    if (this._ev.has(key)) return this._ev.get(key);
    const tipo = cuando.tipo || "colision", out = [];
    if (tipo === "impacto") {
      const fin = cuando.hasta ?? this.duracion ?? 60;
      for (const [te, f] of this.fisica ? this.fisica.impactosDe(cuando.a, fin) : []) if (f >= (cuando.umbral ?? 250)) out.push(te);
    } else if (tipo === "fin") {
      const a = this.porId.get(cuando.a);
      if (a && a.def.t_out != null) out.push(a.def.t_out);
    } else {
      const paso = cuando.paso ?? 1 / 30, desde = cuando.desde ?? 0, hasta = cuando.hasta ?? this.duracion ?? 30;
      const enc = cuando.encoger ?? 0.25, dist = cuando.distancia ?? 150;
      const prev = this._escaneando;
      this._escaneando = true;
      try {
        let antes = false;
        const n = Math.ceil((hasta - desde) / paso);
        for (let k = 0; k <= n; k++) {
          const t = desde + k * paso;
          const A = this.transformDe(cuando.a, t), B = this.transformDe(cuando.b, t);
          if (!A || !B || !A.visible || !B.visible) { antes = false; continue; }
          let si;
          if (tipo === "colision") {
            const ca = encogerCaja(A.caja, enc), cb = encogerCaja(B.caja, enc);
            si = ca[0] <= cb[2] && cb[0] <= ca[2] && ca[1] <= cb[3] && cb[1] <= ca[3];
          } else {
            const dd = Math.hypot((A.caja[0] + A.caja[2]) / 2 - (B.caja[0] + B.caja[2]) / 2, cuando.solo_x ? 0 : (A.caja[1] + A.caja[3]) / 2 - (B.caja[1] + B.caja[3]) / 2);
            si = tipo === "separacion" ? dd > dist : dd < dist;
          }
          if (si && !antes) out.push(Math.round(t * 1e4) / 1e4);
          antes = si;
          if (cuando.una_vez && out.length) break;
        }
      } finally { this._escaneando = prev; }
    }
    const res = out.map((x) => x + (cuando.retraso || 0)).sort((x, y) => x - y);
    this._ev.set(key, res);
    return res;
  }

  // -------------------------------------------------------------- API pública
  /** Estado de todos los actores en t (para el editor: selección, cajas, depuración). */
  estado(t) {
    return this.actores.map((a) => {
      const q = this.transformDe(a.def.id, t);
      return { id: a.def.id, tipo: a.def.tipo, visible: q.visible, x: q.x, y: q.y, sx: q.sx, sy: q.sy, rot: q.rot, opacidad: q.op, caja: q.caja, error: a.error };
    });
  }

  /** Actor visible más alto bajo (x, y) en coordenadas de escena (sin cámara), o null. */
  tocar(x, y, t) {
    const est = this.estado(t).filter((e) => e.visible && e.tipo !== "grupo");
    for (let i = est.length - 1; i >= 0; i--) {
      const c = est[i].caja;
      if (x >= c[0] && x <= c[2] && y >= c[1] && y <= c[3]) return est[i].id;
    }
    return null;
  }

  ordenDibujo() {
    if (!this._orden) this._orden = this.actores.filter((a) => (a.def.tipo || "forma") !== "grupo").slice().sort((p, q) => (p.def.z || 0) - (q.def.z || 0) || p.i - q.i);
    return this._orden;
  }

  /** Dibuja la escena en t sobre ctx (escala al tamaño de ctx.canvas; fondo transparente salvo `fondo`). */
  dibujar(ctx, t, opciones = {}) {
    if (this.memo.size > 20000) this.memo.clear();
    const cw = ctx.canvas ? ctx.canvas.width : this.W, ch = ctx.canvas ? ctx.canvas.height : this.H;
    const s = opciones.escala ?? cw / this.W;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.globalAlpha = 1;
    ctx.globalCompositeOperation = "source-over";
    if (opciones.limpiar !== false) ctx.clearRect(0, 0, cw, ch);
    if (this.json.fondo) { ctx.fillStyle = this.json.fondo; ctx.fillRect(0, 0, cw, ch); }
    const base = mul([s, 0, 0, s, 0, 0], this.matrizCamara(t));
    let gl = null;
    for (const a of this.ordenDibujo()) {
      if (!this.visible(a, t)) continue;
      const op = this.opacidadMundo(a, t);
      if (op <= 0.001) continue;
      const m = this.matrizMundo(a, t);
      const lim = this.limites(a, t), piv = a.def.pivote || [0.5, 0.5];
      const M = mul(mul(base, m), [1, 0, 0, 1, -(lim.x + piv[0] * lim.w), -(lim.y + piv[1] * lim.h)]);
      ctx.save();
      ctx.setTransform(...M);
      ctx.globalAlpha = op;
      if (a.def.mezcla) ctx.globalCompositeOperation = a.def.mezcla;
      try {
        if (a.error) throw new Error(a.error);
        if (a.mod.usa3d && !gl) gl = this._glPara(cw, ch);
        a.mod.dibujar(ctx, t, this._estadoActor(a, t, { tf: { ...this.local(a, t), x: m[4], y: m[5], opacidad: op }, base, gl: a.mod.usa3d ? gl : undefined, s }));
      } catch (e) {
        if (!a._avisado) { a._avisado = true; if (typeof console !== "undefined") console.warn(`[anim] actor ${a.def.id}:`, e); }
        ctx.setTransform(...M);
        ctx.strokeStyle = "#ff3355"; ctx.lineWidth = 3 / s;
        if (ctx.setLineDash) ctx.setLineDash([10, 6]);
        ctx.strokeRect(0, 0, lim.w || 100, lim.h || 100);
      }
      ctx.restore();
    }
    ctx.setTransform(1, 0, 0, 1, 0, 0);
  }
}

/** Recursos por defecto para el navegador: imágenes/JSON/fuentes con caché por URL. */
export function recursosNavegador(json, opciones = {}) {
  const alias = json.recursos || {};
  const urlArchivo = opciones.urlArchivo || ((r) => "/api/anim/recurso?ruta=" + encodeURIComponent(r));
  const cache = opciones.cache || new Map();
  const url = (src) => {
    if (src == null) return src;
    let s = alias[src] !== undefined ? alias[src] : src;
    if (typeof s !== "string") return s;
    if (/^(https?:|data:|blob:)/i.test(s) || s.startsWith("/") && !/^\/[a-z]:/i.test(s) && !s.startsWith("//")) return s;
    if (/^[a-z]:[\\/]/i.test(s) || s.startsWith("\\\\") || s.startsWith("//")) return urlArchivo(s);
    return s; // relativa a la página
  };
  const una = (k, f) => { if (!cache.has(k)) cache.set(k, f()); return cache.get(k); };
  const base = {
    entorno: "navegador",
    url,
    imagen: (src) => una("img:" + url(src), () => new Promise((ok, mal) => {
      const im = new Image();
      im.crossOrigin = "anonymous";
      im.onload = () => ok(im);
      im.onerror = () => mal(new Error(`no se pudo cargar la imagen ${src}`));
      im.src = url(src);
    })),
    texto: (src) => una("txt:" + url(src), () => fetch(url(src)).then((r) => { if (!r.ok) throw new Error(`${src}: HTTP ${r.status}`); return r.text(); })),
    json: (src) => (typeof src === "object" ? Promise.resolve(src) : una("json:" + url(src), () => fetch(url(src)).then((r) => { if (!r.ok) throw new Error(`${src}: HTTP ${r.status}`); return r.json(); }))),
    binario: (src) => una("bin:" + url(src), () => fetch(url(src)).then((r) => r.arrayBuffer())),
    fuente: async (familia, u, peso = "normal") => {
      if (u) { const ff = new FontFace(familia, `url(${url(u)})`); await ff.load(); document.fonts.add(ff); }
      try { await document.fonts.load(`${peso} 40px "${familia}"`); } catch { /* fuente del sistema */ }
    },
    lienzo: (w, h) => { if (typeof OffscreenCanvas !== "undefined") return new OffscreenCanvas(w, h); const c = document.createElement("canvas"); c.width = w; c.height = h; return c; },
    semilla: json.semilla ?? 1,
  };
  return {
    ...base,
    paraActor(semilla, esc) {
      return { ...base, azar: (n = 0) => rng(hash32(semilla, n)), gl: () => esc._glPara(esc.W, esc.H), escena: { ancho: esc.W, alto: esc.H } };
    },
  };
}

/** Carga una escena. opciones: {recursos, actores (URL base de actores/), urlArchivo}. */
export async function cargarEscena(json, opciones = {}) {
  if (typeof json === "string") json = JSON.parse(json);
  const recursos = opciones.recursos || recursosNavegador(json, opciones);
  const esc = new Escena(json, recursos);
  await esc.cargar(opciones.actores || new URL("../actores/", import.meta.url));
  return esc;
}
