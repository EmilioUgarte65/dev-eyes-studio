// Actor "rig2d": personaje u objeto 2D con huesos (rig.json de videostudio/animacion/rig), malla deformada con
// skinning lineal (WebGL compartido; respaldo Canvas 2D) y animaciones procedurales o por keyframes.
// Contrato completo y ejemplos: docs/rigging.md (§4 actor, §9 clips, §15 vida/pies/principios/2.5D/interacciones).
//
// params (principales):
//   rig        alias/ruta/URL de rig.json (o el objeto ya cargado). La textura se busca junto al rig.json.
//   textura    (opcional) alias/ruta de la textura si no está junto al rig.
//   alto|ancho tamaño en px de escena (conserva proporción; por defecto el de la textura).
//   animacion  CLIPS de la biblioteca: "caminar" | ruta | clip | [{animacion, desde, hasta, mezcla, velocidad, bucle,
//              peso, amplitud, fase, mascara, modo, curva_mezcla, empatar, reaccion}] (§9; reaccion = {actor, evento,
//              retraso}: la entrada empieza cuando OTRO rig2d dispara ese evento de su clip, con retraso natural).
//   anim       animaciones PROCEDURALES (compatibilidad): "caminar" | … | [{nombre, peso, velocidad, amplitud, …}]
//   velocidad, amplitud, mezcla, bucle, curva_mezcla ("suave"), empatar (true: fase del clip que entra que mejor
//              empata con la pose del que sale)
//   poses      keyframes de huesos: [{t, huesos: {nombre: grados}, z: {nombre: capas}, ease}] (se suman)
//   ik         {hueso, cadena=2, peso, flexion ("auto"|"codo"|"rodilla"|±1|[x,y]), objetivo: [x,y] | [{t,x,y}],
//               espacio: "local" | "escena" | "motor" (ya convertido por el motor)}  (o lista)
//   principios true | false | {anticipacion, seguimiento, squash, arcos, lento, micro, exageracion}  (por defecto
//              suaves en humanoides) · personalidad: "energico"|"timido"|"robotico"|"relajado"|"caricatura"|
//              "realista"|"cansado"|"enojado"|"feliz"|"triste" | objeto · exageracion · control: [{mascara,
//              amplitud, velocidad, desfase}] (intensidad/velocidad por parte del cuerpo)
//   vida       true (humanoides) | false | {intensidad, respiracion, idle, beat, mirar, …} · mirar: [x,y] escena |
//              {actor, punto|hueso} · beat: 0-1 (asiente al ritmo)
//   pies       true | false | {plantar, tolerancia} · suelo: y | [[x,y]…] | {actor} · sombra · polvo
//   resortes   true | false | ["cola_1+", …] | {huesos, rigidez, amortiguacion, gravedad} · viento
//   z          {hueso: capas | [{t, z}]} (2.5D: un brazo pasa delante o detrás) · giro_y / giro_cabeza (grados o
//              [{t, v}]) · profundidad (px o [{t, z}]) + focal + horizonte · parallax (true)
//   contorno   true | {color, grosor} · cara (gancho "capas de cara": parámetros de anim/caras/montaje.js)
//   espejo, pixelado, mantener_pixeles, ver_huesos, usar_sprites, sin_limite, forzar
import { anguloHueso, articulaciones, animar, clonarPose, deformar, dibujarHuesos, dibujarMalla, ik, ik2, matrices,
  nuevaPose, posesKeyframes, prepararRig, puntoHueso } from "../rig/nucleo.js";
import { ease } from "../core/ease.js";
import { formato } from "../core/legado.js";
import { correccionReposo, evaluarEntradas, mapaHuesos, signos, tipoReposo, vistaDe } from "../rig/clips.js";
import { aplicarPrincipios, configPrincipios } from "../rig/principios.js";
import { aplicarVida, configVida, hash01 } from "../rig/vida.js";
import { aterrizajes, configPies, dibujarPolvo, dibujarSombra, piernas, plantarPies, suela, alturaSuelo } from "../rig/pies.js";
import { configResortes, empatarFases, resortesEn } from "../rig/secundaria.js";

export const tipo = "rig2d";
export const usa3d = false;

// Rigs cargados por id de actor (reacciones a eventos de otro personaje). Se llena en cargar().
const REGISTRO = new Map();

function dirDe(ruta) {
  const i = Math.max(ruta.lastIndexOf("/"), ruta.lastIndexOf("\\"));
  return i >= 0 ? ruta.slice(0, i + 1) : "";
}

export async function cargar(params, recursos, def = null) {
  if (!params.rig) throw new Error("rig2d: falta params.rig (ruta de rig.json)");
  const rig = typeof params.rig === "object" ? params.rig : await recursos.json(params.rig);
  if (!rig || formato(rig.formato) !== "de-rig2d") throw new Error("rig2d: el archivo no es un rig de-rig2d");
  let tex = params.textura;
  if (!tex) {
    const nombre = rig.textura || "textura.png";
    if (/^([a-z]:[\\/]|https?:|\/)/i.test(nombre)) tex = nombre;
    else if (typeof params.rig !== "string") throw new Error("rig2d: con un rig en línea hace falta params.textura");
    else {
      const base = String(recursos.url(params.rig));
      const abs = new URL(base, typeof location !== "undefined" ? location.href : "http://localhost/");
      const ruta = abs.searchParams.get("ruta");
      // ruta local servida por /api/anim/recurso?ruta=...: la textura va en la misma carpeta
      tex = ruta ? dirDe(ruta) + nombre : new URL(nombre, abs).href;
    }
  }
  const img = await recursos.imagen(tex);
  // cuadros reales de hojas de sprites (sprites.py): se usan en lugar de deformar cuando la animación los tiene
  let spr = null;
  if (rig.sprites && rig.sprites.textura && params.usar_sprites !== false && typeof params.rig === "string") {
    try {
      const base = String(recursos.url(params.rig));
      const abs = new URL(base, typeof location !== "undefined" ? location.href : "http://localhost/");
      const ruta = abs.searchParams.get("ruta");
      spr = await recursos.imagen(ruta ? dirDe(ruta) + rig.sprites.textura : new URL(rig.sprites.textura, abs).href);
    } catch { spr = null; }
  }
  const R = prepararRig(rig);
  if (vistaDe(R) === "frente") rig._vistaFrente = true;
  let entradas = params.animacion ? await resolverEntradas(params, recursos, rig) : null;
  // personaje de frente o en pose A/T: las procedurales (pensadas de perfil con brazos abajo) se cambian por sus
  // CLIPS, que se aplican contra la pose canónica con el espejo por lado (clips.js)
  const saltarProc = new Set();
  const frontal = vistaDe(R) === "frente", abiertos = tipoReposo(R) !== "abajo";
  if (R.tipo === "humanoide" && (frontal || abiertos) && !params.sin_variantes) {
    for (const c of capas(params)) {
      const v = c && (frontal && VARIANTE_FRENTE[c.nombre] || (PROCEDURALES.has(c.nombre) ? c.nombre : null));
      if (!v) continue;
      try {
        const clip = await resolverClip(v, params, recursos);
        if (clip.__procedural) continue;
        (entradas ||= []).push({ ...c, clip, fundido: undefined, mezcla: c.fundido ?? 0.3 });
        saltarProc.add(c.nombre);
      } catch { /* sin biblioteca: se queda la procedural */ }
    }
  }
  let k = 1;
  if (params.alto) k = params.alto / rig.alto;
  else if (params.ancho) k = params.ancho / rig.ancho;
  const cfgP = configPrincipios(params, R);
  const d = { R, img, k, w: rig.ancho * k, h: rig.alto * k, entorno: recursos.entorno, entradas, saltarProc, spr,
    cfgP, cfgV: configVida(params, R, cfgP.vida), cfgPies: configPies(params, R), cfgRes: configResortes(params, R),
    memo: { base: new Map(), pre: new Map(), contacto: new Map(), sim: {} }, id: def && def.id, def };
  if (entradas && params.empatar !== false) empatarFases(R, entradas, { velocidad: params.velocidad, amplitud: params.amplitud });
  // gancho "capas de cara" (docs/rigging.md §15.6): la cara se dibuja sobre el hueso de la cabeza, entre el
  // núcleo y las piezas que van delante (un brazo delante de la cara la tapa)
  if (params.cara) {
    try {
      const m = await import("../caras/montaje.js");
      const pc = typeof params.cara === "object" && !params.cara.formato ? params.cara : { cara: params.cara };
      d.cara = await m.cargarCara(pc, recursos, rig);
      d.caraMod = m;
    } catch (e) { d.cara = null; d.errorCara = String(e && e.message || e); }
  } else if (params.emocion || params.emociones) {
    // emoción sin cara: solo la capa de postura (anim/caras/expresiones.js, bloque G.1)
    try { d.expr = await import("../caras/expresiones.js"); } catch { d.expr = null; }
  }
  if (def && def.id != null) REGISTRO.set(def.id, d);
  return d;
}

/** Pivote propuesto: el ancla del rig (pies o raíz), con espejo. */
export function pivoteDefecto(datos, params = {}) {
  const R = datos.R, [ax, ay] = R.ancla;
  return [params.espejo ? 1 - ax / R.ancho : ax / R.ancho, ay / R.alto];
}

// ------------------------------------------------------------------ clips de la biblioteca
const PROCEDURALES = new Set(["idle", "respirar", "caminar", "correr", "saltar", "saludar", "bailar", "ondear"]);
const SUTILES = new Set(["idle", "respirar"]);
const VARIANTE_FRENTE = { caminar: "caminar_frente", correr: "correr_frente", saltar: "saltar_frente" };

function candidatos(id, params) {
  const out = [];
  const q = params.proyecto ? `?proyecto=${encodeURIComponent(params.proyecto)}` : "";
  if (params.animaciones_dir) out.push(params.animaciones_dir.replace(/[\\/]?$/, "/") + id + ".anim.json");
  if (typeof params.rig === "string") {
    const r = params.rig.replace(/\\/g, "/");
    const m = r.match(/^(.*\/)rigs\/[^/]+\/rig\.json$/i); // …/assets/rigs/<id>/rig.json → …/assets/animaciones/
    if (m && !/^\/api\//.test(r)) out.push(m[1] + "animaciones/" + id + ".anim.json");
  }
  out.push(`/api/rig/animaciones/${encodeURIComponent(id)}${q}`);
  return out;
}

async function resolverClip(ref, params, recursos) {
  if (ref && typeof ref === "object") {
    if (formato(ref.formato) === "de-anim") return ref;
    ref = ref.clip || ref.ruta || ref.id || ref.animacion;
    if (ref && typeof ref === "object") return ref;
  }
  if (typeof ref !== "string" || !ref) throw new Error("rig2d: animación vacía");
  const esRuta = /[\\/]/.test(ref) || /\.json$/i.test(ref);
  const lista = esRuta ? [ref] : candidatos(ref, params);
  let ultimo;
  for (const src of lista) {
    try {
      const c = await recursos.json(src);
      if (c && formato(c.formato) === "de-anim") return c;
    } catch (e) { ultimo = e; }
  }
  if (!esRuta && PROCEDURALES.has(ref)) return { __procedural: ref };  // sin biblioteca: la procedural de siempre
  throw new Error(`rig2d: no se encontró la animación "${ref}"` + (ultimo ? ` (${ultimo.message})` : ""));
}

async function resolverEntradas(params, recursos, rig) {
  const a = params.animacion;
  const lista = Array.isArray(a) ? a : [typeof a === "object" && !a.formato && (a.animacion || a.id || a.ruta || a.clip) ? a : { animacion: a }];
  const out = [];
  for (const e of lista) {
    const ref = typeof e === "string" || (e && e.formato) ? e : (e.animacion ?? e.clip ?? e.ruta ?? e.id);
    let clip = await resolverClip(ref, params, recursos);
    const vf = rig && (rig.vista === "frente" || (rig._vistaFrente)) && !params.sin_variantes && clip.variantes && clip.variantes.frente;
    if (vf) { try { const c2 = await resolverClip(vf, params, recursos); if (!c2.__procedural) clip = c2; } catch { /* se queda la de perfil */ } }
    const base = typeof e === "object" && !e.formato ? e : {};
    const ent = { ...base, clip: clip.__procedural ? null : clip, procedural: clip.__procedural || null };
    if (base.reaccion || (base.desde && typeof base.desde === "object")) { ent.reaccion = base.reaccion || base.desde; ent.desde = Infinity; ent._pendiente = true; }
    out.push(ent);
  }
  return out;
}

export function limites(t, e) { return { x: 0, y: 0, w: e.datos.w, h: e.datos.h }; }

function easeDe(u, nombre) { if (!nombre) return u; try { return ease(nombre, u); } catch { return u; } }

function capas(p) {
  if (Array.isArray(p.anim)) return p.anim;
  if (typeof p.anim === "string") return [{ nombre: p.anim }];
  return [];
}

/** Valor de un parámetro animable: número | [{t, v|z|valor, ease}] (t en s de la escena). */
function valorEn(v, t, campo = "v") {
  if (v == null) return 0;
  if (typeof v === "number") return v;
  if (!Array.isArray(v) || !v.length) return 0;
  const ks = v.slice().sort((a, b) => a.t - b.t), val = (k) => k[campo] ?? k.v ?? k.z ?? k.valor ?? 0;
  if (t <= ks[0].t) return val(ks[0]);
  if (t >= ks[ks.length - 1].t) return val(ks[ks.length - 1]);
  let j = 0;
  while (ks[j + 1].t < t) j++;
  const a = ks[j], b = ks[j + 1], u = easeDe((t - a.t) / Math.max(1e-9, b.t - a.t), a.ease || "suave");
  return val(a) + (val(b) - val(a)) * u;
}

// ------------------------------------------------------------------ espacios (rig ↔ local ↔ escena)
function pivote(e) { return (e.actor && e.actor.pivote) || pivoteDefecto(e.datos, e.params || {}); }

/** rig → escena en τ. Sin transformEn (Node), local = escena. */
function aEscena(e, tau, p) {
  const d = e.datos, esp = !!(e.params && e.params.espejo);
  const lx = esp ? d.w - p[0] * d.k : p[0] * d.k, ly = p[1] * d.k;
  const piv = pivote(e), x = lx - piv[0] * d.w, y = ly - piv[1] * d.h;
  if (!e.transformEn) return [lx, ly];
  const m = e.transformEn(tau).matriz;
  return [m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]];
}

/** escena → rig en τ. */
function aRig(e, tau, P) {
  const d = e.datos, esp = !!(e.params && e.params.espejo);
  let lx = P[0], ly = P[1];
  if (e.transformEn) {
    const m = e.transformEn(tau).matriz, det = m[0] * m[3] - m[1] * m[2] || 1e-9;
    const dx = P[0] - m[4], dy = P[1] - m[5], piv = pivote(e);
    lx = (m[3] * dx - m[2] * dy) / det + piv[0] * d.w;
    ly = (-m[1] * dx + m[0] * dy) / det + piv[1] * d.h;
  }
  return [esp ? (d.w - lx) / d.k : lx / d.k, ly / d.k];
}

function objetivoEn(ikp, t, e) {
  let o = ikp.objetivo;
  if (!o) return null;
  if (!Array.isArray(o[0]) && typeof o[0] === "object") { // keyframes [{t, x, y}]
    const ks = o.slice().sort((a, b) => a.t - b.t);
    if (t <= ks[0].t) o = [ks[0].x, ks[0].y];
    else if (t >= ks[ks.length - 1].t) o = [ks[ks.length - 1].x, ks[ks.length - 1].y];
    else {
      let j = 0;
      while (ks[j + 1].t < t) j++;
      const a = ks[j], b = ks[j + 1], u = easeDe((t - a.t) / (b.t - a.t), a.ease);
      o = [a.x + (b.x - a.x) * u, a.y + (b.y - a.y) * u];
    }
  }
  if (!Array.isArray(o) || typeof o[0] !== "number") return null;
  if (ikp.espacio === "escena") return aRig(e, t, o);     // con espejo (corregido)
  return [o[0] / e.datos.k, o[1] / e.datos.k];             // "local" o "motor" (ya sin espejo): px del rig
}

/** Objetivo de la mirada en coords del rig: [x, y] escena | {actor, punto|hueso} | {x, y} | "actor:id". */
function miradaEn(spec, t, e) {
  if (!spec) return null;
  let P = null;
  if (typeof spec === "string") spec = { actor: spec.replace(/^actor:/, "") };
  if (Array.isArray(spec) && typeof spec[0] === "object") spec = { x: valorEn(spec, t, "x"), y: valorEn(spec, t, "y"), a: spec.find((k) => k.a)?.a };
  if (Array.isArray(spec)) P = spec;
  else if (spec.actor || spec.a) {
    const id = spec.actor || spec.a, esc = e.escena;
    if (esc && esc.puntoDe) P = esc.puntoDe(id, spec.punto || spec.hueso || "cabeza", t);
    if (!P && esc && esc.transformDe) { const q = esc.transformDe(id, t); if (q && q.caja) P = [(q.caja[0] + q.caja[2]) / 2, q.caja[1] + (q.caja[3] - q.caja[1]) * 0.2]; }
  } else if (typeof spec.x === "number") P = [spec.x, spec.y];
  return P ? aRig(e, t, P) : null;
}

// amplitud segura por animación (calidad.py la mide al crear el rig): no rompe la imagen aunque se pida más.
function ampSegura(R, id, pedida, p) {
  const a = pedida ?? 1, s = R.rig.amplitud_segura && R.rig.amplitud_segura[id];
  return s && !p.sin_limite ? Math.min(a, s) : a;
}
const LIM = { pelvis: [-30, 30], torso: [-40, 75], cabeza: [-45, 45], brazo: [-200, 80], antebrazo: [-160, 10],
  mano: [-70, 70], muslo: [-130, 50], pierna: [-5, 160], pie: [-75, 90] };
function limitar(R, pose) { // límites articulares (en el sentido del clip: se reflejan si el rig mira a la izquierda)
  if (R.tipo !== "humanoide") return;
  const G = signos(R), C0 = correccionReposo(R);
  R.huesos.forEach((b, i) => {
    const L = LIM[b.nombre.replace(/_[id]$/, "")];
    if (!L) return;
    const g = G[i], v = (pose.rot[i] - C0[i]) * g;  // en el sentido del clip y sin la corrección de reposo
    if (v < L[0]) pose.rot[i] = L[0] * g + C0[i]; else if (v > L[1]) pose.rot[i] = L[1] * g + C0[i];
  });
}

// ------------------------------------------------------------------ reacciones (acción → reacción con retraso)
/** Eventos de los clips de un rig2d en [a, b) (s de la escena): [{t, nombre, clip}]. */
export function eventosClip(datos, params, a, b) {
  const out = [];
  for (const en of datos.entradas || []) {
    if (!en.clip || !(en.clip.eventos || []).length || en._pendiente) continue;
    const desde = Number.isFinite(en.desde) ? en.desde : 0, hasta = en.hasta ?? Infinity;
    const vel = (en.velocidad ?? params.velocidad ?? 1) * ((datos.cfgP && datos.cfgP.velocidad) || 1);
    const dur = (en.clip.duracion || 1) / vel, bucle = en.bucle ?? params.bucle ?? en.clip.bucle;
    const fase = (en.fase || 0) / vel;
    for (let n = 0; n < (bucle ? 200 : 1); n++) {
      const t0 = desde + n * dur - fase;
      if (t0 > Math.min(b, hasta)) break;
      for (const ev of en.clip.eventos) {
        const te = t0 + ev.t / vel;
        if (te >= a && te < b && te >= desde && te < hasta) out.push({ t: te, nombre: ev.nombre, clip: en.clip.id });
      }
    }
  }
  return out.sort((x, y) => x.t - y.t);
}

function resolverReacciones(d, p) {
  if (!d.entradas || !d.entradas.some((x) => x._pendiente)) return;
  for (const en of d.entradas) {
    if (!en._pendiente) continue;
    const r = en.reaccion, otro = REGISTRO.get(r.actor);
    en._pendiente = false;
    if (!otro) { en.desde = Infinity; continue; }
    const evs = eventosClip(otro, otro.def ? otro.def.params || {} : {}, r.despues ?? -1e9, 1e9).filter((x) => !r.evento || x.nombre === r.evento);
    const n = r.indice ?? 0;
    if (!evs[n]) { en.desde = Infinity; continue; }
    const retraso = r.retraso ?? 0.1 + 0.2 * hash01(d.id, r.actor, r.evento);  // natural: 0,1-0,3 s
    en.desde = evs[n].t + retraso;
    if (r.duracion != null) en.hasta = en.desde + r.duracion;
  }
}

// ------------------------------------------------------------------ pose
// ruido suave propio (igual para el actor y para quien lo consulte desde otro actor: determinista)
function ruidoDe(d) {
  if (d._ruido) return d._ruido;
  const s = hash01(d.id ?? "rig", "ruido") * 1e6;
  const v = (i, c) => hash01(s, i, c) * 2 - 1;
  return (d._ruido = (x, c = 0) => { const i = Math.floor(x), f = x - i, u = f * f * (3 - 2 * f); return v(i, c) * (1 - u) + v(i + 1, c) * u; });
}

const clave = (t) => Math.round(t * 1e5);
function memoPose(mapa, t, f) {
  const k = clave(t);
  let p = mapa.get(k);
  if (!p) { p = f(); if (mapa.size > 5000) mapa.clear(); mapa.set(k, p); }
  return p;
}

/** Pose BASE en t: clips + procedurales + poses clave (sin modificadores). */
export function poseBase(t, e) {
  const d = e.datos, p = e.params, R = d.R;
  const pose = nuevaPose(R);
  const tl = t - ((e.actor && e.actor.t_in) || 0);
  const vg = (p.velocidad ?? 1) * ((d.cfgP && d.cfgP.velocidad) || 1);
  const op0 = { velocidad: vg, amplitud: p.amplitud, fase: p.fase, frecuencia: p.frecuencia, onda: p.onda,
    altura: p.altura, brazo: p.brazo, bpm: p.bpm || e.escena?.ritmo?.bpm,
    beats: !p.bpm && e.escena?.beats ? (a, b) => e.escena.beats(a, b) : null };
  const noApto = R.rig.calidad && R.rig.calidad.estado === "no_apto" && !p.forzar;
  for (const c of capas(p)) {
    if (!c || !c.nombre || (d.saltarProc && d.saltarProc.has(c.nombre))) continue;
    if (noApto && !SUTILES.has(c.nombre)) continue;  // pose mal detectada: solo movimientos sutiles hasta corregirla
    const desde = c.desde ?? -Infinity, hasta = c.hasta ?? Infinity, fu = c.fundido ?? 0.25;
    if (t < desde - fu || t > hasta + fu) continue;
    let w = c.peso ?? 1;
    if (Number.isFinite(desde) && fu > 0) w *= Math.min(1, Math.max(0, (t - desde) / fu + 1));
    if (Number.isFinite(hasta) && fu > 0) w *= Math.min(1, Math.max(0, (hasta - t) / fu + 1));
    const tc = Number.isFinite(desde) ? t - desde : tl;
    const amp = ampSegura(R, c.nombre, c.amplitud ?? op0.amplitud, p);
    animar(R, pose, c.nombre, tc, { ...op0, ...c, velocidad: (c.velocidad ?? 1) * vg, amplitud: amp, peso: w });
  }
  // rig con reposo distinto al canónico (p. ej. pose en T): las procedurales parten de brazos colgando
  if (!d.entradas && capas(p).some((c) => c && (!noApto || SUTILES.has(c.nombre))) && !p.sin_ajuste) { const C0 = correccionReposo(R); for (let i = 0; i < C0.length; i++) pose.rot[i] += C0[i]; }
  if (d.entradas) {
    resolverReacciones(d, p);
    for (const en of d.entradas) if (en.procedural) {  // respaldo sin biblioteca
      const desde = en.desde ?? -Infinity;
      if (t < desde || t > (en.hasta ?? Infinity)) continue;
      animar(R, pose, en.procedural, Number.isFinite(desde) ? t - desde : tl, { ...op0, velocidad: (en.velocidad ?? 1) * vg, peso: en.peso ?? 1 });
    }
    const ents0 = noApto ? d.entradas.filter((x) => x.clip && SUTILES.has(x.clip.id)) : d.entradas;
    const ents = R.rig.amplitud_segura && !p.sin_limite ? ents0.map((x) => (x.clip ? { ...x, amplitud: ampSegura(R, x.clip.id, x.amplitud ?? p.amplitud, p) } : x)) : ents0;
    evaluarEntradas(R, pose, ents, t, { bpm: op0.bpm, beats: op0.beats, t_local: tl, velocidad: vg,
      amplitud: p.amplitud, mezcla: p.mezcla, bucle: p.bucle, ajuste_reposo: p.ajuste_reposo,
      curva_mezcla: p.curva_mezcla ?? "suave", lento: d.cfgP ? d.cfgP.lento : 0 });
  }
  if (p.poses) {
    posesKeyframes(R, pose, p.poses, t, easeDe);
    for (const k of p.poses) if (k.z) for (const [n, v] of Object.entries(k.z)) { const i = R.idx.get(n); if (i !== undefined) pose.z[i] = v; }
  }
  if (p.z) for (const [n, v] of Object.entries(p.z)) { const i = R.idx.get(n) ?? mapaHuesos(R).get(n); if (i !== undefined) pose.z[i] += valorEn(v, t, "z"); }
  return pose;
}

/** Pose "pre" (base + principios + vida + límites), memoizada; sin resortes, IK ni pies. */
function posePre(t, e) {
  const d = e.datos, p = e.params, R = d.R;
  return memoPose(d.memo.pre, t, () => {
    const q = d.cfgP && d.cfgP.cuantizar ? 1 / d.cfgP.cuantizar : 0;
    const base = (tau) => memoPose(d.memo.base, q ? Math.floor(tau / q + 1e-6) * q : tau, () => poseBase(q ? Math.floor(tau / q + 1e-6) * q : tau, e));
    const r = aplicarPrincipios(R, base, t, d.cfgP, { ruido: ruidoDe(d), control: p.control });
    const pose = r.pose;
    if (d.cfgV && d.cfgV.activo) {
      const info = aplicarVida(R, pose, t, d.cfgV, { quieto: r.quieto, semilla: d.id ?? 0,
        op_beat: { bpm: p.bpm || e.escena?.ritmo?.bpm, beats: !p.bpm && e.escena?.beats ? (a, b) => e.escena.beats(a, b) : null },
        objetivo: d.cfgV.mirar ? miradaEn(d.cfgV.mirar, t, e) : null });
      pose._vida = info;
    }
    // capa de emoción sobre la postura (caras: triste encorva, feliz levanta…), antes de los límites
    if (d.cara && d.cara.postura) d.cara.postura(R, pose, t);
    else if (d.expr) d.expr.aplicarPostura(R, pose, d.expr.expresionEn(p.emociones, t, p.emocion || "normal").postura, t);
    pose.giroY += valorEn(p.giro_y, t);
    pose.giroCabeza += valorEn(p.giro_cabeza, t);
    if (!p.sin_limite) limitar(R, pose);
    return pose;
  });
}

/** Pose del rig en t (exportada para el editor, el motor, las caras y las pruebas). op.sinPies, op.sinIK. */
export function poseEn(t, e, op = {}) {
  const d = e.datos, p = e.params, R = d.R;
  const pose = clonarPose(posePre(t, e));
  pose._vida = posePre(t, e)._vida;
  const ctx = { pre: (tau) => posePre(tau, e), mundo: (tau, P) => aEscena(e, tau, P), rig: (tau, P) => aRig(e, tau, P),
    escena: e.escena, ruido: ruidoDe(d), t_ini: (e.actor && e.actor.t_in) || 0 };
  // física secundaria
  if (d.cfgRes) {
    const off = resortesEn(R, t, d.cfgRes, ctx, d.memo.sim);
    for (let i = 0; i < off.length; i++) pose.rot[i] += off[i];
  }
  // IK de usuario / interacciones
  const iks = !op.sinIK && p.ik ? (Array.isArray(p.ik) ? p.ik : [p.ik]) : [];
  for (const q of iks) {
    const obj = objetivoEn(q, t, e);
    if (!obj) continue;
    const h = q.hueso || "antebrazo_d";
    if ((q.cadena ?? 2) === 2 && q.flexion !== "ccd") ik2(R, pose, h, obj, { flexion: q.flexion ?? "auto", peso: q.peso ?? 1 });
    else ik(R, pose, h, obj, q.cadena ?? 2, q.peso ?? 1);
  }
  // pies plantados y terreno
  if (!op.sinPies && d.cfgPies && d.cfgPies.activo) pose._pies = plantarPies(R, pose, t, ctx, d.cfgPies, d.memo.contacto);
  // giro falso de la cabeza: se angosta un poco al girar (la cara se corre: lo hace la capa de cara)
  if (pose.giroCabeza) {
    const ic = R.idx.get("cabeza");
    if (ic !== undefined) pose.sa[ic] *= 0.86 + 0.14 * Math.cos(pose.giroCabeza * Math.PI / 180);
  }
  return pose;
}

/** Punto con nombre en coordenadas LOCALES del actor (contrato opcional del motor): "mano_d", "mano_d:inicio",
 *  "cabeza", "pies" (entre las suelas), "pie_i", "centro", "<hueso>:centro"… */
export function punto(nombre, t, e) {
  const d = e.datos, R = d.R;
  const pose = poseEn(t, e), M = matrices(R, pose);
  let [hb, cual] = String(nombre).split(":");
  const toLocal = (P) => [e.params.espejo ? d.w - P[0] * d.k : P[0] * d.k, P[1] * d.k];
  if (hb === "pies") {
    const P = piernas(R).map((pp) => suela(R, M, pp));
    if (P.length) return toLocal([P.reduce((a, q) => a + q[0], 0) / P.length, Math.max(...P.map((q) => q[1]))]);
  }
  if (hb === "centro") return [d.w / 2, d.h / 2];
  const mapa = mapaHuesos(R);
  let i = R.idx.get(hb) ?? mapa.get(hb);
  if (i === undefined) { const al = { mano: "mano_d", pie: "pie_d", pecho: "torso" }[hb]; if (al) i = R.idx.get(al) ?? mapa.get(al); }
  if (i === undefined && R.idx.has(hb + "_d")) i = R.idx.get(hb + "_d");
  if (i === undefined) return null;
  return toLocal(puntoHueso(R, M, i, cual === "inicio" ? "inicio" : cual === "centro" ? "centro" : "fin"));
}

/** Transformación de un hueso para pegarle un objeto (parenting): {x, y, rot (grados, horario), escala} en
 *  coordenadas LOCALES del actor. `punto`: "fin" | "inicio" | "centro" | 0-1. */
export function transformHueso(nombre, t, e, puntoH = "fin") {
  const d = e.datos, R = d.R, i = R.idx.get(nombre) ?? mapaHuesos(R).get(nombre);
  if (i === undefined) return null;
  const pose = poseEn(t, e), M = matrices(R, pose), P = puntoHueso(R, M, i, puntoH);
  const b = R.huesos[i];
  let rot = anguloHueso(R, M, i) - b.ang0 * 180 / Math.PI;
  const esp = !!e.params.espejo;
  if (esp) rot = -rot;
  return { x: esp ? d.w - P[0] * d.k : P[0] * d.k, y: P[1] * d.k, rot, escala: Math.hypot(M[i][0], M[i][1]) };
}

/** Dirección de la mirada (para los ojos de la capa de cara): [dx, dy] unitario en coords del rig o null. */
export function direccionMirada(t, e) { const p = posePre(t, e); return p._vida ? p._vida.mirada : null; }

/** Cuadro de sprite activo en t: {c: info del clip, i: índice} o null. Gana la entrada/capa de más peso. */
export function spriteEn(t, e) {
  const d = e.datos, p = e.params, S = d.R.rig.sprites;
  if (!d.spr || !S || p.usar_sprites === false) return null;
  let mejor = null;
  const ver = (id, w, tc, vel) => { if (S.clips[id] && w > 0 && (!mejor || w > mejor.w)) mejor = { id, w, tc: tc * (vel ?? 1) }; };
  const tl = e.t_local ?? t;
  for (const c of capas(p)) {
    if (!c || !c.nombre) continue;
    const desde = c.desde ?? -Infinity, hasta = c.hasta ?? Infinity;
    if (t < desde || t > hasta) continue;
    ver(c.nombre, c.peso ?? 1, Number.isFinite(desde) ? t - desde : tl, c.velocidad ?? p.velocidad);
  }
  for (const en of d.entradas || []) {
    if (!en.clip || (en.mascara && en.mascara.length)) continue;
    const desde = en.desde ?? -Infinity, hasta = en.hasta ?? Infinity;
    if (t < desde || t >= hasta) continue;
    ver(en.clip.id, (en.peso ?? 1) + 0.001, Number.isFinite(desde) ? t - desde : tl, en.velocidad ?? p.velocidad);
  }
  if (!mejor) return null;
  const c = S.clips[mejor.id], n = c.cuadros.length, u = mejor.tc / Math.max(1e-6, c.duracion);
  const i = c.bucle ? ((Math.floor(u * n) % n) + n) % n : Math.min(n - 1, Math.max(0, Math.floor(u * n)));
  return { c, i, id: mejor.id };
}

// ------------------------------------------------------------------ dibujo
/** Escala y desplazamiento 2.5D (profundidad, horizonte y parallax) en coords locales: {s, dx, dy}. */
function profundidadEn(t, e) {
  const p = e.params;
  if (p.profundidad == null) return null;
  const z = valorEn(p.profundidad, t, "z"), f = p.focal ?? 1200, s = f / Math.max(1, f + z);
  const tf = e.tf || {}, sy = Math.abs(tf.sy || 1) || 1, sx = Math.abs(tf.sx || 1) || 1;
  let dy = 0, dx = 0;
  if (p.horizonte != null && tf.y != null) dy = (p.horizonte - tf.y) * (1 - s) / sy;
  if (p.parallax !== false && e.escena && e.escena.camara && e.escena.ancho) {
    const c = e.escena.camara(t);
    if (c) dx = (c.x - e.escena.ancho / 2) * (1 - s) / sx;
  }
  return { s, dx, dy };
}

export function dibujar(ctx, t, e) {
  const d = e.datos, p = e.params, R = d.R;
  if (d.entorno === "node" || typeof ctx.drawImage !== "function") return;
  const piv = pivote(e), px = piv[0] * d.w, py = piv[1] * d.h;
  const pz = profundidadEn(t, e);
  ctx.save();
  if (pz) { ctx.translate(px + pz.dx, py + pz.dy); ctx.scale(pz.s, pz.s); ctx.translate(-px, -py); }
  const sp = spriteEn(t, e);
  if (sp) {
    const [sx, sy, sw, sh, dx, dy] = sp.c.cuadros[sp.i];
    let ry = 0, rx = 0;
    if (sp.c.raiz) { const pzz = poseBase(t, e); ry = pzz.dy; rx = pzz.dx; }
    if (d.cfgPies && d.cfgPies.sombra) dibujarSombra(ctx, px, R.ancla[1] * d.k, 0.16 * d.h, Math.max(0, -ry), R.alto, d.cfgPies);
    if (p.espejo) { ctx.translate(d.w, 0); ctx.scale(-1, 1); }
    ctx.imageSmoothingEnabled = !p.pixelado;
    ctx.drawImage(d.spr, sx, sy, sw, sh, (dx + rx) * d.k, (dy + ry) * d.k, sw * d.k, sh * d.k);
    ctx.restore();
    return;
  }
  const pose = poseEn(t, e);
  const M = matrices(R, pose);
  // giro falso 3D del cuerpo: se angosta alrededor del pivote
  if (pose.giroY) { const c = Math.max(0.15, Math.abs(Math.cos(pose.giroY * Math.PI / 180))); ctx.translate(px, 0); ctx.scale(c, 1); ctx.translate(-px, 0); }
  // sombra de contacto: debajo de los pies, más chica y clara al despegar
  if (d.cfgPies && d.cfgPies.sombra) {
    const P = piernas(R).map((pp) => suela(R, M, pp));
    const gy = (pose._pies && pose._pies.suelo) ?? R.ancla[1];
    const alt = pose._pies ? Math.min(...pose._pies.alturas) : Math.max(0, -pose.dy);
    const xs = P.length ? P.map((q) => q[0]) : [R.ancla[0]];
    const cx = (Math.min(...xs) + Math.max(...xs)) / 2, span = Math.max(...xs) - Math.min(...xs);
    const lx = p.espejo ? d.w - cx * d.k : cx * d.k;
    dibujarSombra(ctx, lx, gy * d.k, (0.5 * span + 0.11 * R.alto) * d.k, alt, R.alto, d.cfgPies);
  }
  const P = deformar(R, M);
  const pix = p.pixelado ?? !!R.rig.pixelado;
  const cont = p.contorno ? (p.contorno === true ? { color: "#151515", grosor: 2 } : p.contorno) : null;
  let cara = null;
  if (d.cara) {
    const ic = R.idx.get(d.cara.hueso || "cabeza");
    if (ic !== undefined) cara = (c2) => {
      // la capa de cara espera el espacio LOCAL del actor antes del espejo (anim/caras/montaje.js)
      if (p.espejo) { c2.translate(R.ancho * d.k, 0); c2.scale(-1, 1); }
      const objetivo = d.caraMod && d.caraMod.objetivoMirada ? d.caraMod.objetivoMirada(e, e.actor ? e.actor.id : null, !!p.espejo) : null;
      d.cara.dibujar(c2, t, e, { M: M[ic], k: d.k, w: d.w, espejo: !!p.espejo, img: d.img, objetivo,
        mirada: pose._vida ? pose._vida.mirada : null, giroCabeza: pose.giroCabeza, accion: pose._vida ? pose._vida.accion : null, pose, R });
    };
  }
  dibujarMalla(ctx, R, d.img, P, d.k, { pixelado: !!pix, espejo: !!p.espejo, bloque: R.rig.bloque_px || 0,
    mantener: p.mantener_pixeles, pose, cara, contorno: cont });
  if (p.ver_huesos) {
    ctx.save();
    if (p.espejo) { ctx.translate(d.w, 0); ctx.scale(-1, 1); }
    dibujarHuesos(ctx, R, articulaciones(R, M), d.k);
    ctx.restore();
  }
  ctx.restore();
  // polvo al aterrizar, en el mundo (se queda donde cayó aunque el actor se mueva)
  if (d.cfgPies && d.cfgPies.polvo && e.mundo && e.transformEn) {
    const ctxP = { pre: (tau) => posePre(tau, e), mundo: (tau, Q) => aEscena(e, tau, Q), t_ini: (e.actor && e.actor.t_in) || 0 };
    const lista = aterrizajes(R, t, ctxP, d.cfgPies, d.memo.contacto);
    if (lista.length) {
      ctx.save();
      e.mundo(ctx);
      const tf = e.transformEn(t), esc = d.k * Math.abs(tf.sy || tf.sx || 1) * (pz ? pz.s : 1);
      dibujarPolvo(ctx, t, lista, d.cfgPies, esc, R.alto, d.id ?? 0);
      ctx.restore();
    }
  }
}
