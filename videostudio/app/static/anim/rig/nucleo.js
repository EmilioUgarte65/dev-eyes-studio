// Núcleo del rig 2D (lo usan el actor anim/actores/rig2d.js y el editor anim/rig/editor.html).
// - prepararRig(json): arreglos tipados + jerarquía.
// - Pose = {rot[], sl[], sa[], dx, dy, ex, ey}: rotación local por hueso (grados, horario), estiramiento a lo
//   largo (sl) y a lo ancho (sa) del hueso, desplazamiento de la raíz y escala global alrededor del ancla.
// - matrices(R, pose): afines 2D por hueso (skinning lineal: v' = Σ w_i·M_i·v).
// - animar(R, pose, nombre, t, op): animaciones procedurales (caminar, correr, saltar, saludar, respirar/idle,
//   bailar al beat, ondear) + ik(R, pose, hueso, objetivo, cadena) por CCD.
// - Dibujante: WebGL (un contexto compartido por todos los rig2d) con respaldo en Canvas 2D.
// Todo es función pura de t (sin Math.random ni relojes): apto para el render cuadro a cuadro.

const RAD = Math.PI / 180;
export const MAX_HUESOS = 64;
const NUCLEO_RE = /^(pelvis|torso|cabeza|cuello|lomo|grupa|centro|raiz)$/;

// ------------------------------------------------------------------ preparación
export function prepararRig(rig) {
  const H = rig.huesos || [];
  const idx = new Map(H.map((b, i) => [b.nombre, i]));
  const frente = rig.frente || 1;
  // lado lejano: en una vista 3/4 el miembro que queda hacia donde mira la figura va detrás del cuerpo
  let lejos = frente >= 0 ? "_i" : "_d";
  for (const base of ["brazo", "muslo_del", "muslo"]) {
    const a = H.find((b) => b.nombre === base + "_i"), d = H.find((b) => b.nombre === base + "_d");
    if (a && d) { lejos = a.inicio[0] * frente > d.inicio[0] * frente ? "_i" : "_d"; break; }
  }
  const cerca = lejos === "_i" ? "_d" : "_i";
  const huesos = H.map((b) => {
    const [ix, iy] = b.inicio, [fx, fy] = b.fin;
    let z = b.z;
    if (z == null) z = b.nombre.endsWith(lejos) ? -1 : b.nombre.endsWith(cerca) ? 1 : 0;
    return { nombre: b.nombre, padre: b.padre == null ? -1 : idx.get(b.padre) ?? -1, ix, iy, fx, fy,
      largo: Math.hypot(fx - ix, fy - iy), ang0: Math.atan2(fy - iy, fx - ix), z };
  });
  const V = Float32Array.from(rig.malla.vertices);
  const n = V.length / 2;
  const I = new Uint8Array(n * 4), W = new Float32Array(n * 4);
  const pi = rig.pesos.indices, pv = rig.pesos.valores, k = rig.pesos.k || 4;
  for (let v = 0; v < n; v++) for (let j = 0; j < 4; j++) {
    I[v * 4 + j] = j < k ? pi[v * k + j] : 0;
    W[v * 4 + j] = j < k ? pv[v * k + j] : 0;
  }
  // triángulos ordenados por capa (z del hueso dominante): miembros lejanos detrás, cercanos delante
  const Tsrc = rig.malla.triangulos, nt = Tsrc.length / 3;
  const zt = new Float32Array(nt);
  for (let t = 0; t < nt; t++) {
    let s = 0;
    for (let c = 0; c < 3; c++) { const v = Tsrc[t * 3 + c]; s += huesos[I[v * 4]] ? huesos[I[v * 4]].z : 0; }
    zt[t] = s / 3;
  }
  // grupo de dibujo de cada triángulo = raíz de la extremidad de su hueso dominante (núcleo = -1): el orden entre
  // grupos puede cambiar por cuadro (eje Z: un brazo pasa por delante o por detrás a mitad de la animación)
  const esNucleo = (i) => NUCLEO_RE.test(huesos[i].nombre) || huesos[i].padre < 0;
  const raizDe = (i) => {
    if (i == null || !huesos[i] || (rig.tipo || "objeto") === "objeto" || esNucleo(i)) return -1;
    let r = i;
    while (!esNucleo(huesos[r].padre)) r = huesos[r].padre;
    return r;
  };
  const gt = new Int32Array(nt);
  for (let t = 0; t < nt; t++) gt[t] = raizDe(I[Tsrc[t * 3] * 4]);
  const orden = Array.from({ length: nt }, (_, i) => i).sort((a, b) => zt[a] - zt[b] || gt[a] - gt[b] || a - b);
  const T = new Uint32Array(nt * 3);
  orden.forEach((t, i) => { T[i * 3] = Tsrc[t * 3]; T[i * 3 + 1] = Tsrc[t * 3 + 1]; T[i * 3 + 2] = Tsrc[t * 3 + 2]; });
  const grupos = [];
  orden.forEach((t, i) => {
    const g = grupos[grupos.length - 1];
    if (g && g.raiz === gt[t]) g.n++;
    else grupos.push({ raiz: gt[t], z0: zt[t], ini: i, n: 1 });
  });
  const raices = huesos.map((b, i) => raizDe(i));
  grupos.forEach((g, j) => { g.orden = j; g.huesos = raices.map((r, i) => (r === g.raiz ? i : -1)).filter((i) => i >= 0); });
  // UV: por piezas la textura es un atlas (malla.uv en px del atlas, textura_tam); si no, la textura es la imagen
  const uvp = rig.malla.uv && rig.malla.uv.length === n * 2 ? rig.malla.uv : null;
  const [tw, th] = uvp && rig.textura_tam ? rig.textura_tam : [rig.ancho, rig.alto];
  const SRC = uvp ? Float32Array.from(uvp) : V;  // px de la textura (respaldo Canvas 2D)
  const UV = new Float32Array(n * 2);
  for (let v = 0; v < n; v++) { UV[v * 2] = SRC[v * 2] / tw; UV[v * 2 + 1] = SRC[v * 2 + 1] / th; }
  return { rig, huesos, idx, V, T, I, W, UV, SRC, atlas: !!uvp, n, ancho: rig.ancho, alto: rig.alto,
    ancla: rig.ancla || [rig.ancho / 2, rig.alto / 2], frente, tipo: rig.tipo || "objeto", lejos, cerca, grupos, raices };
}

/** Pose: rot (grados), sl/sa (estiramiento), z (profundidad EXTRA por hueso: +1 = una capa más adelante),
 *  raíz dx/dy/giro/ex/ey, y giros falsos 3D giroY (cuerpo) y giroCabeza (grados, 0 = como en el dibujo). */
export function nuevaPose(R) {
  const nb = R.huesos.length;
  return { rot: new Float32Array(nb), sl: new Float32Array(nb).fill(1), sa: new Float32Array(nb).fill(1),
    z: new Float32Array(nb), dx: 0, dy: 0, ex: 1, ey: 1, giro: 0, giroY: 0, giroCabeza: 0 };
}

/** Copia profunda de una pose (para memoizar sin compartir arreglos). */
export function clonarPose(p) {
  return { ...p, rot: Float32Array.from(p.rot), sl: Float32Array.from(p.sl), sa: Float32Array.from(p.sa),
    z: p.z ? Float32Array.from(p.z) : new Float32Array(p.rot.length) };
}

/** Orden de dibujo de los grupos en esta pose: [{raiz, ini, n, z, huesos}] de atrás hacia adelante (estable). */
export function ordenGrupos(R, pose) {
  const G = R.grupos && R.grupos.length ? R.grupos : [{ raiz: -1, z0: 0, ini: 0, n: R.T.length / 3, orden: 0, huesos: [] }];
  return G.map((g) => {
    let dz = 0;
    if (pose && pose.z) for (const i of g.huesos) dz += pose.z[i];
    return { ...g, z: g.z0 + dz };
  }).sort((a, b) => a.z - b.z || a.orden - b.orden);
}

// ------------------------------------------------------------------ cinemática directa
// afín [a, b, c, d, e, f]: x' = a x + c y + e ; y' = b x + d y + f
const mul = (m, n) => [m[0] * n[0] + m[2] * n[1], m[1] * n[0] + m[3] * n[1], m[0] * n[2] + m[2] * n[3],
  m[1] * n[2] + m[3] * n[3], m[0] * n[4] + m[2] * n[5] + m[4], m[1] * n[4] + m[3] * n[5] + m[5]];
const rotM = (th) => { const c = Math.cos(th), s = Math.sin(th); return [c, s, -s, c, 0, 0]; };
const tras = (x, y) => [1, 0, 0, 1, x, y];
const esc = (x, y) => [x, 0, 0, y, 0, 0];
export const aplicar = (m, x, y) => [m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]];

export function matrices(R, pose) {
  const out = new Array(R.huesos.length);
  const [ax, ay] = R.ancla;
  const G = mul(mul(tras(ax + pose.dx, ay + pose.dy), mul(rotM((pose.giro || 0) * RAD), esc(pose.ex, pose.ey))), tras(-ax, -ay));
  R.huesos.forEach((b, i) => {
    let L = mul(tras(b.ix, b.iy), rotM(pose.rot[i] * RAD));
    if (pose.sl[i] !== 1 || pose.sa[i] !== 1) L = mul(L, mul(mul(rotM(b.ang0), esc(pose.sl[i], pose.sa[i])), rotM(-b.ang0)));
    L = mul(L, tras(-b.ix, -b.iy));
    out[i] = mul(b.padre >= 0 ? out[b.padre] : G, L);
  });
  return out;
}

/** Posiciones de articulaciones posadas: [{inicio:[x,y], fin:[x,y]}] (coordenadas del rig). */
export function articulaciones(R, M) {
  return R.huesos.map((b, i) => ({ inicio: aplicar(b.padre >= 0 ? M[b.padre] : M[i], b.ix, b.iy), fin: aplicar(M[i], b.fx, b.fy) }));
}

export function deformar(R, M, out) {
  const n = R.n, V = R.V, I = R.I, W = R.W;
  out = out && out.length === n * 2 ? out : new Float32Array(n * 2);
  for (let v = 0; v < n; v++) {
    const x = V[v * 2], y = V[v * 2 + 1];
    let ox = 0, oy = 0;
    for (let j = 0; j < 4; j++) {
      const w = W[v * 4 + j];
      if (w <= 0) continue;
      const m = M[I[v * 4 + j]];
      if (!m) continue;
      ox += w * (m[0] * x + m[2] * y + m[4]);
      oy += w * (m[1] * x + m[3] * y + m[5]);
    }
    out[v * 2] = ox; out[v * 2 + 1] = oy;
  }
  return out;
}

// ------------------------------------------------------------------ utilidades de animación
const suave = (u) => u <= 0 ? 0 : u >= 1 ? 1 : u * u * (3 - 2 * u);
const tramo = (t, a, b) => suave((t - a) / (b - a));
function rot(R, pose, nombre, g, peso = 1) { const i = R.idx.get(nombre); if (i !== undefined) pose.rot[i] += g * peso; }
function lados(R, base) { return ["_i", "_d"].map((s) => base + s); }

/** Fase del beat en t: {n (índice), u (0-1 dentro del beat), dur}. op.beats(a,b) o op.bpm. */
export function beatEn(t, op) {
  if (op.beats) {
    const bs = op.beats(t - 4, t + 4) || [];
    let b0 = null, b1 = null;
    for (const b of bs) { if (b <= t) b0 = b; else if (b1 === null) b1 = b; }
    if (b0 !== null && b1 !== null) {
      const dur = b1 - b0, n = Math.round(b0 / dur); // paridad estable aunque cambie la ventana consultada
      return { n, u: (t - b0) / dur, dur, par: ((n % 2) + 2) % 2 };
    }
  }
  const bpm = op.bpm || 120, dur = 60 / bpm, x = (t - (op.primer_beat || 0)) / dur, n = Math.floor(x);
  return { n, u: x - n, dur, par: ((n % 2) + 2) % 2 };
}

// ------------------------------------------------------------------ animaciones procedurales
// op: {velocidad=1, amplitud=1, peso=1, fase=0, bpm, beats(a,b), brazo ('d'|'i'), frecuencia, onda, altura}
export const ANIMACIONES = ["idle", "respirar", "caminar", "correr", "saltar", "saludar", "bailar", "ondear",
  "caminar_cansado", "caminar_feliz", "caminar_sigiloso", "caminar_triste", "caminar_presumido", "trotar"];

export function animar(R, pose, nombre, t, op = {}) {
  const f = ANIM[nombre];
  if (!f) return pose;
  const w = op.peso ?? 1, A = op.amplitud ?? 1, v = op.velocidad ?? 1;
  const tt = t * v + (op.fase || 0);
  const tipo = R.tipo === "humanoide" && !R.idx.has("torso") ? "objeto" : R.tipo;
  f[tipo] ? f[tipo](R, pose, tt, A, w, op, t) : f.objeto && f.objeto(R, pose, tt, A, w, op, t);
  return pose;
}

// "adelante": ángulo que lleva un miembro colgante hacia donde mira el personaje
const adel = (R, g) => -g * R.frente;

function ciclo(R, pose, tt, A, w, cfg) {
  const p = 2 * Math.PI * tt / cfg.periodo, al = R.alto;
  [["_i", 0], ["_d", Math.PI]].forEach(([s, fz]) => {
    const q = p + fz, sw = Math.sin(q), c = Math.cos(q);
    const muslo = cfg.muslo * sw * A;
    const rod = (cfg.rodilla0 + cfg.rodilla * Math.max(0, c)) * A;
    rot(R, pose, "muslo" + s, adel(R, muslo), w);
    rot(R, pose, "pierna" + s, adel(R, -rod), w);
    rot(R, pose, "pie" + s, adel(R, -(muslo - rod) * 0.6 + cfg.pie * Math.max(0, -c)), w);
    const br = -cfg.brazo * sw * A;
    rot(R, pose, "brazo" + s, adel(R, br), w);
    rot(R, pose, "antebrazo" + s, adel(R, (cfg.codo + cfg.codo_var * Math.max(0, -sw)) * A), w);
  });
  rot(R, pose, "torso", adel(R, -cfg.inclina * A) + cfg.giro_torso * Math.sin(p) * A, w);
  rot(R, pose, "cabeza", adel(R, cfg.inclina * 0.6 * A), w);
  pose.dy += (cfg.bote * Math.abs(Math.sin(p)) - cfg.vuelo * Math.max(0, Math.cos(2 * p))) * al * A * w;
}

function cuadrupedoPaso(R, pose, tt, A, w, periodo, amp) {
  const p = 2 * Math.PI * tt / periodo;
  const fases = { del_i: 0, tras_d: 0, del_d: Math.PI, tras_i: Math.PI };
  for (const [n, fz] of Object.entries(fases)) {
    const s = Math.sin(p + fz), c = Math.cos(p + fz);
    rot(R, pose, "muslo_" + n, adel(R, amp * s * A), w);
    rot(R, pose, "pata_" + n, adel(R, -amp * 0.8 * Math.max(0, c) * A), w);
  }
  rot(R, pose, "cabeza", 3 * Math.sin(2 * p) * A, w);
  for (let i = 1; i <= 3; i++) rot(R, pose, "cola_" + i, 10 * Math.sin(p - i * 0.7) * A, w);
  pose.dy += 0.012 * R.alto * Math.abs(Math.sin(p)) * A * w;
}

// ondulación por la cadena (banderas, colas, tentáculos, logos)
function onda(R, pose, tt, A, w, op) {
  const fr = op.frecuencia ?? 1.1, k = op.onda ?? 0.75, amp = 9 * A;
  const orden = profundidades(R);
  R.huesos.forEach((b, i) => {
    if (b.padre < 0) return;
    const d = orden[i], n = orden.max || 1;
    rot(R, pose, b.nombre, amp * (0.5 + 0.5 * d / n) * Math.sin(2 * Math.PI * fr * tt - d * k) * (b.nombre.startsWith("seg_b") ? -1 : 1), w);
  });
}

function profundidades(R) {
  if (R._prof) return R._prof;
  const d = R.huesos.map(() => 0);
  R.huesos.forEach((b, i) => { d[i] = b.padre >= 0 ? d[b.padre] + 1 : 0; });
  d.max = Math.max(...d);
  return (R._prof = d);
}

function respirar(R, pose, tt, A, w, lento = 1) {
  const s = Math.sin(2 * Math.PI * tt / (3.2 * lento));
  const i = R.idx.get("torso");
  if (i !== undefined) { pose.sl[i] += 0.012 * s * A * w; pose.sa[i] += 0.02 * s * A * w; }
  rot(R, pose, "cabeza", 1.2 * Math.sin(2 * Math.PI * tt / (3.2 * lento) - 0.6) * A, w);
  for (const n of lados(R, "brazo")) rot(R, pose, n, adel(R, -1.2 * s * A), w);
  pose.dy += -0.003 * R.alto * s * A * w;
}

const ANIM = {
  respirar: {
    humanoide: (R, pose, tt, A, w) => respirar(R, pose, tt, A, w),
    cuadrupedo: (R, pose, tt, A, w) => { respirar(R, pose, tt, A, w); for (let i = 1; i <= 3; i++) rot(R, pose, "cola_" + i, 4 * Math.sin(2 * Math.PI * tt / 2.5 - i * 0.6) * A, w); },
    objeto: (R, pose, tt, A, w) => { const s = Math.sin(2 * Math.PI * tt / 2.6); pose.ex += 0.03 * s * A * w; pose.ey += 0.03 * s * A * w; },
  },
  idle: {
    humanoide: (R, pose, tt, A, w) => {
      respirar(R, pose, tt, A, w);
      rot(R, pose, "cabeza", 2.5 * Math.sin(2 * Math.PI * tt / 7.3) * A, w);
      rot(R, pose, "torso", 0.8 * Math.sin(2 * Math.PI * tt / 5.1) * A, w);
    },
    cuadrupedo: (R, pose, tt, A, w) => ANIM.respirar.cuadrupedo(R, pose, tt, A, w),
    objeto: (R, pose, tt, A, w, op) => { ANIM.respirar.objeto(R, pose, tt, A * 0.5, w); onda(R, pose, tt * 0.5, A * 0.35, w, op); },
  },
  caminar: {
    humanoide: (R, pose, tt, A, w) => ciclo(R, pose, tt, A, w, { periodo: 1.1, muslo: 24, rodilla0: 4, rodilla: 42, pie: 12,
      brazo: 20, codo: 10, codo_var: 12, inclina: 2, giro_torso: 1.5, bote: 0.018, vuelo: 0 }),
    cuadrupedo: (R, pose, tt, A, w) => cuadrupedoPaso(R, pose, tt, A, w, 1.0, 22),
    objeto: (R, pose, tt, A, w, op) => { onda(R, pose, tt, A, w, op); pose.dy += 0.03 * R.alto * Math.abs(Math.sin(2 * Math.PI * tt / 1.1)) * -A * w; },
  },
  // estilos de caminar (mismo ciclo, otra actitud)
  caminar_cansado: { humanoide: (R, pose, tt, A, w) => { ciclo(R, pose, tt, A, w, { periodo: 1.45, muslo: 17, rodilla0: 8, rodilla: 30, pie: 6,
      brazo: 9, codo: 6, codo_var: 4, inclina: 9, giro_torso: 2.5, bote: 0.022, vuelo: 0 }); rot(R, pose, "cabeza", adel(R, 10 * A), w); } },
  caminar_feliz: { humanoide: (R, pose, tt, A, w) => { ciclo(R, pose, tt, A, w, { periodo: 0.9, muslo: 27, rodilla0: 6, rodilla: 50, pie: 16,
      brazo: 30, codo: 22, codo_var: 14, inclina: -2, giro_torso: 3, bote: 0.032, vuelo: 0.008 }); rot(R, pose, "cabeza", adel(R, -6 * A) + 3 * Math.sin(4 * Math.PI * tt / 0.9) * A, w); } },
  caminar_sigiloso: { humanoide: (R, pose, tt, A, w) => { ciclo(R, pose, tt, A, w, { periodo: 1.7, muslo: 22, rodilla0: 32, rodilla: 46, pie: 10,
      brazo: 6, codo: 70, codo_var: 6, inclina: 16, giro_torso: 1, bote: 0.006, vuelo: 0 });
      for (const s of ["_i", "_d"]) rot(R, pose, "brazo" + s, adel(R, 25 * A), w);
      pose.dy += 0.05 * R.alto * A * w; } },
  caminar_triste: { humanoide: (R, pose, tt, A, w) => { ciclo(R, pose, tt, A, w, { periodo: 1.35, muslo: 15, rodilla0: 5, rodilla: 26, pie: 5,
      brazo: 5, codo: 4, codo_var: 2, inclina: 12, giro_torso: 1, bote: 0.01, vuelo: 0 }); rot(R, pose, "cabeza", adel(R, 22 * A), w); } },
  caminar_presumido: { humanoide: (R, pose, tt, A, w) => { ciclo(R, pose, tt, A, w, { periodo: 1.0, muslo: 26, rodilla0: 3, rodilla: 40, pie: 14,
      brazo: 34, codo: 8, codo_var: 6, inclina: -6, giro_torso: 4, bote: 0.024, vuelo: 0 }); rot(R, pose, "cabeza", adel(R, -10 * A), w); } },
  trotar: { humanoide: (R, pose, tt, A, w) => ciclo(R, pose, tt, A, w, { periodo: 0.8, muslo: 32, rodilla0: 10, rodilla: 65, pie: 16,
      brazo: 26, codo: 60, codo_var: 8, inclina: 5, giro_torso: 2, bote: 0.018, vuelo: 0.012 }) },
  correr: {
    humanoide: (R, pose, tt, A, w) => ciclo(R, pose, tt, A, w, { periodo: 0.66, muslo: 42, rodilla0: 12, rodilla: 85, pie: 20,
      brazo: 38, codo: 70, codo_var: 10, inclina: 9, giro_torso: 2, bote: 0.02, vuelo: 0.025 }),
    cuadrupedo: (R, pose, tt, A, w) => cuadrupedoPaso(R, pose, tt, A, w, 0.55, 38),
    objeto: (R, pose, tt, A, w, op) => onda(R, pose, tt * 1.8, A * 1.3, w, op),
  },
  saltar: {
    // ciclo de 1.6 s: agacharse, despegar, vuelo (parábola), caer, recuperarse
    humanoide: (R, pose, tt, A, w, op) => {
      const P = 1.6, u = ((tt % P) + P) % P / P, h = (op.altura ?? 0.35) * R.alto * A;
      const agache = tramo(u, 0, 0.22) * (1 - tramo(u, 0.22, 0.32)) + tramo(u, 0.78, 0.84) * (1 - tramo(u, 0.86, 1));
      const aire = u > 0.3 && u < 0.8 ? (u - 0.3) / 0.5 : -1;
      const alto = aire >= 0 ? 4 * aire * (1 - aire) : 0;
      const recoge = aire >= 0 ? Math.sin(Math.PI * aire) : 0;
      pose.dy += (agache * 0.07 * R.alto - alto * h) * w;
      for (const s of ["_i", "_d"]) {
        rot(R, pose, "muslo" + s, adel(R, (45 * agache + 50 * recoge) * A), w);
        rot(R, pose, "pierna" + s, adel(R, -(80 * agache + 75 * recoge) * A), w);
        rot(R, pose, "pie" + s, adel(R, (30 * agache + 20 * recoge) * A), w);
        rot(R, pose, "brazo" + s, adel(R, (-30 * agache + 95 * recoge) * A), w);
        rot(R, pose, "antebrazo" + s, adel(R, (20 + 20 * recoge) * A), w);
      }
      rot(R, pose, "torso", adel(R, -(18 * agache - 4 * recoge) * A), w);
      rot(R, pose, "cabeza", adel(R, 10 * agache * A), w);
    },
    cuadrupedo: (R, pose, tt, A, w, op) => {
      const P = 1.4, u = ((tt % P) + P) % P / P, aire = u > 0.25 && u < 0.8 ? (u - 0.25) / 0.55 : -1;
      pose.dy -= (aire >= 0 ? 4 * aire * (1 - aire) : 0) * (op.altura ?? 0.4) * R.alto * A * w;
      const r = aire >= 0 ? Math.sin(Math.PI * aire) : 0;
      for (const n of ["del_i", "del_d"]) rot(R, pose, "muslo_" + n, adel(R, 40 * r * A), w);
      for (const n of ["tras_i", "tras_d"]) rot(R, pose, "muslo_" + n, adel(R, -40 * r * A), w);
    },
    objeto: (R, pose, tt, A, w, op) => {
      const P = 1.2, u = ((tt % P) + P) % P / P, aire = u > 0.2 && u < 0.85 ? (u - 0.2) / 0.65 : -1;
      const alto = aire >= 0 ? 4 * aire * (1 - aire) : 0;
      const sq = aire < 0 ? Math.sin(Math.PI * (u < 0.2 ? u / 0.2 : (u - 0.85) / 0.15)) : 0;
      pose.dy -= alto * (op.altura ?? 0.5) * R.alto * A * w;
      pose.ex += (0.18 * sq - 0.06 * Math.sin(Math.PI * Math.max(0, aire))) * A * w;
      pose.ey += (-0.18 * sq + 0.08 * Math.sin(Math.PI * Math.max(0, aire))) * A * w;
    },
  },
  saludar: {
    humanoide: (R, pose, tt, A, w, op) => {
      const s = op.brazo === "i" ? "_i" : op.brazo === "d" ? "_d" : R.lejos; // por defecto el brazo del frente
      const sube = tramo(tt, 0, 0.35);
      rot(R, pose, "brazo" + s, adel(R, 128 * sube * A), w);
      rot(R, pose, "antebrazo" + s, adel(R, (35 + 25 * Math.sin(2 * Math.PI * 2.4 * tt)) * sube * A), w);
      rot(R, pose, "mano" + s, adel(R, 10 * Math.sin(2 * Math.PI * 2.4 * tt - 0.8) * sube * A), w);
      rot(R, pose, "cabeza", adel(R, -4 * sube * A), w);
      respirar(R, pose, tt, A * 0.6, w);
    },
    cuadrupedo: (R, pose, tt, A, w) => { for (let i = 1; i <= 3; i++) rot(R, pose, "cola_" + i, 18 * Math.sin(2 * Math.PI * 3 * tt - i * 0.8) * A, w); },
    objeto: (R, pose, tt, A, w, op) => onda(R, pose, tt * 2.2, A * 1.4, w, op),
  },
  bailar: {
    humanoide: (R, pose, tt, A, w, op, t) => {
      const b = beatEn(t, op), sg = b.par ? 1 : -1, g = Math.sin(Math.PI * b.u);
      const baja = (1 - Math.cos(2 * Math.PI * b.u)) / 2;
      pose.dy += 0.03 * R.alto * baja * A * w;
      rot(R, pose, "torso", 6 * sg * g * A, w);
      rot(R, pose, "cabeza", (-5 * sg * g + 6 * baja) * A, w);
      for (const s of ["_i", "_d"]) {
        rot(R, pose, "muslo" + s, adel(R, 18 * baja * A), w);
        rot(R, pose, "pierna" + s, adel(R, -30 * baja * A), w);
        rot(R, pose, "pie" + s, adel(R, 12 * baja * A), w);
      }
      const arr = b.par ? "_d" : "_i", aba = b.par ? "_i" : "_d";
      rot(R, pose, "brazo" + arr, adel(R, (110 + 40 * g) * A), w);
      rot(R, pose, "antebrazo" + arr, adel(R, 40 * g * A), w);
      rot(R, pose, "brazo" + aba, adel(R, 25 * g * A), w);
      rot(R, pose, "antebrazo" + aba, adel(R, 60 * A), w);
    },
    cuadrupedo: (R, pose, tt, A, w, op, t) => {
      const b = beatEn(t, op), g = Math.sin(Math.PI * b.u);
      pose.dy -= 0.05 * R.alto * g * A * w;
      rot(R, pose, "cabeza", (b.par ? 8 : -8) * g * A, w);
      for (let i = 1; i <= 3; i++) rot(R, pose, "cola_" + i, (b.par ? 15 : -15) * g * A, w);
    },
    objeto: (R, pose, tt, A, w, op, t) => {
      const b = beatEn(t, op), g = Math.sin(Math.PI * b.u), sg = b.par ? 1 : -1;
      const golpe = Math.exp(-6 * b.u);
      pose.ex += 0.08 * golpe * A * w; pose.ey += -0.06 * golpe * A * w;
      const prof = profundidades(R);
      R.huesos.forEach((h, i) => { if (h.padre >= 0) rot(R, pose, h.nombre, 7 * sg * g * A * (h.nombre.startsWith("seg_b") ? -1 : 1) * (0.5 + prof[i] / (2 * (prof.max || 1))), w); });
    },
  },
  ondear: {
    humanoide: (R, pose, tt, A, w, op) => onda(R, pose, tt, A * 0.4, w, op),
    cuadrupedo: (R, pose, tt, A, w, op) => { for (let i = 1; i <= 3; i++) rot(R, pose, "cola_" + i, 16 * Math.sin(2 * Math.PI * (op.frecuencia ?? 1.1) * tt - i * 0.8) * A, w); },
    objeto: (R, pose, tt, A, w, op) => onda(R, pose, tt, A, w, op),
  },
};

// ------------------------------------------------------------------ poses por keyframes
// kfs: [{t, huesos: {nombre: grados}, ease?}] (t en la misma escala que `t`). Interpola por hueso.
export function posesKeyframes(R, pose, kfs, t, ease = (u) => u) {
  if (!kfs || !kfs.length) return pose;
  const nombres = new Set();
  kfs.forEach((k) => Object.keys(k.huesos || {}).forEach((n) => nombres.add(n)));
  for (const n of nombres) {
    const ks = kfs.filter((k) => k.huesos && k.huesos[n] !== undefined).sort((a, b) => a.t - b.t);
    let g;
    if (t <= ks[0].t) g = ks[0].huesos[n];
    else if (t >= ks[ks.length - 1].t) g = ks[ks.length - 1].huesos[n];
    else {
      let j = 0;
      while (ks[j + 1].t < t) j++;
      const a = ks[j], b = ks[j + 1], u = ease((t - a.t) / Math.max(1e-6, b.t - a.t), a.ease);
      g = a.huesos[n] + (b.huesos[n] - a.huesos[n]) * u;
    }
    rot(R, pose, n, g, 1);
  }
  return pose;
}

// ------------------------------------------------------------------ cinemática inversa (CCD, determinista)
export function ik(R, pose, hueso, objetivo, cadena = 2, peso = 1, iter = 14) {
  const e = R.idx.get(hueso);
  if (e === undefined || !objetivo) return pose;
  const chain = [];
  for (let i = e; i >= 0 && chain.length < cadena; i = R.huesos[i].padre) chain.push(i);
  const antes = chain.map((i) => pose.rot[i]);
  for (let it = 0; it < iter; it++) {
    for (const i of chain) {
      const M = matrices(R, pose);
      const b = R.huesos[i];
      const piv = aplicar(b.padre >= 0 ? M[b.padre] : M[i], b.ix, b.iy);
      const pe = aplicar(M[e], R.huesos[e].fx, R.huesos[e].fy);
      const a1 = Math.atan2(pe[1] - piv[1], pe[0] - piv[0]), a2 = Math.atan2(objetivo[1] - piv[1], objetivo[0] - piv[0]);
      let d = (a2 - a1) / RAD;
      while (d > 180) d -= 360;
      while (d < -180) d += 360;
      pose.rot[i] += d;
    }
  }
  if (peso < 1) chain.forEach((i, j) => { pose.rot[i] = antes[j] + (pose.rot[i] - antes[j]) * peso; });
  return pose;
}

// ------------------------------------------------------------------ IK analítica de DOS huesos (codo / rodilla)
const envolver = (a) => ((a + 180) % 360 + 360) % 360 - 180;

/** Punto posado de un hueso: "inicio" | "fin" | "centro" | u (0-1 a lo largo). Coordenadas del rig. */
export function puntoHueso(R, M, i, punto = "fin") {
  const b = R.huesos[i];
  const u = punto === "inicio" ? 0 : punto === "centro" ? 0.5 : typeof punto === "number" ? punto : 1;
  return aplicar(M[i], b.ix + (b.fx - b.ix) * u, b.iy + (b.fy - b.iy) * u);
}

/** Ángulo en el mundo (grados, del inicio al fin) de un hueso posado. */
export function anguloHueso(R, M, i) {
  const a = puntoHueso(R, M, i, "inicio"), b = puntoHueso(R, M, i, "fin");
  return Math.atan2(b[1] - a[1], b[0] - a[0]) / RAD;
}

/**
 * IK de dos huesos (cerrada, sin iterar): lleva el FIN de `hueso` a `objetivo` girando `hueso` y su padre.
 * op.flexion: hacia dónde se dobla la articulación del medio:
 *   "auto" (conserva el lado actual), "rodilla" (hacia adelante), "codo" (hacia atrás y abajo), +1 / -1 (lado
 *   fijo respecto de la recta raíz→objetivo, sentido horario/antihorario) o un punto [x, y] (polo) en coords del rig.
 * op.peso (0-1) mezcla con la pose original; op.mantener: índice de un hueso hijo (mano/pie) que conserva su ángulo
 * en el mundo (pies planos al plantar). Devuelve {alcanzado, estirado} (estirado = el objetivo quedaba lejos).
 */
export function ik2(R, pose, hueso, objetivo, op = {}) {
  const e = typeof hueso === "number" ? hueso : R.idx.get(hueso);
  if (e === undefined || e < 0 || !objetivo) return { alcanzado: false };
  const p = R.huesos[e].padre;
  if (p < 0) return { alcanzado: false };
  const peso = op.peso ?? 1;
  if (peso <= 0) return { alcanzado: false };
  const r0p = pose.rot[p], r0e = pose.rot[e];
  let M = matrices(R, pose);
  const angHijo0 = op.mantener != null && op.mantener >= 0 ? anguloHueso(R, M, op.mantener) : null;
  const S = puntoHueso(R, M, p, "inicio"), E = puntoHueso(R, M, e, "inicio"), H = puntoHueso(R, M, e, "fin");
  const L1 = Math.hypot(E[0] - S[0], E[1] - S[1]) || 1e-6, L2 = Math.hypot(H[0] - E[0], H[1] - E[1]) || 1e-6;
  const dx = objetivo[0] - S[0], dy = objetivo[1] - S[1];
  const d0 = Math.hypot(dx, dy) || 1e-6;
  const d = Math.min(L1 + L2 - 1e-4, Math.max(Math.abs(L1 - L2) + 1e-4, d0));
  const aT = Math.atan2(dy, dx);
  const cosA = Math.min(1, Math.max(-1, (L1 * L1 + d * d - L2 * L2) / (2 * L1 * d)));
  const A = Math.acos(cosA);
  // lado de la flexión
  let lado;
  const fl = op.flexion ?? "auto";
  const cruz = (ox, oy) => Math.sign(dx * (oy - S[1]) - dy * (ox - S[0])) || 1;
  if (fl === 1 || fl === -1) lado = fl;
  else if (Array.isArray(fl)) lado = cruz(fl[0], fl[1]);
  else if (fl === "rodilla" || fl === "codo") {
    const f = R.frente < 0 ? -1 : 1, Ltot = L1 + L2;
    // rodilla: hacia donde mira el personaje; codo: hacia atrás y un poco abajo
    const polo = fl === "rodilla" ? [S[0] + f * Ltot, S[1] + 0.2 * Ltot] : [S[0] - f * Ltot, S[1] + 0.6 * Ltot];
    lado = cruz(polo[0], polo[1]);
  } else lado = cruz(E[0], E[1]);
  const angP = (aT + lado * A) / RAD;  // cruz > 0 ⇔ el codo queda girado en sentido horario desde la recta
  pose.rot[p] += envolver(angP - anguloHueso(R, M, p));
  M = matrices(R, pose);
  const E2 = puntoHueso(R, M, e, "inicio");
  const angE = Math.atan2(objetivo[1] - E2[1], objetivo[0] - E2[0]) / RAD;
  pose.rot[e] += envolver(angE - anguloHueso(R, M, e));
  if (peso < 1) { pose.rot[p] = r0p + envolver(pose.rot[p] - r0p) * peso; pose.rot[e] = r0e + envolver(pose.rot[e] - r0e) * peso; }
  if (angHijo0 !== null) {
    M = matrices(R, pose);
    pose.rot[op.mantener] += envolver(angHijo0 - anguloHueso(R, M, op.mantener)) * peso;
  }
  return { alcanzado: d0 <= L1 + L2, estirado: d0 > L1 + L2 ? d0 - (L1 + L2) : 0 };
}

/** Pose del rig → coordenadas LOCALES del actor (px del recuadro de limites): x·k (con espejo). */
export function rigALocal(R, k, espejo, p) { return [espejo ? (R.ancho - p[0]) * k : p[0] * k, p[1] * k]; }
export function localARig(R, k, espejo, p) { return [espejo ? R.ancho - p[0] / k : p[0] / k, p[1] / k]; }

// ------------------------------------------------------------------ dibujo
let _gl = null;
function glCompartido() {
  if (_gl !== null) return _gl;
  _gl = false;
  try {
    const cv = typeof OffscreenCanvas !== "undefined" ? new OffscreenCanvas(256, 256) : document.createElement("canvas");
    const op = { alpha: true, premultipliedAlpha: true, preserveDrawingBuffer: true, antialias: true };
    const gl = cv.getContext("webgl2", op) || cv.getContext("webgl", op);
    if (!gl) return _gl;
    const vs = `attribute vec2 p; attribute vec2 uv; uniform vec4 caja; varying vec2 v;
      void main(){ v = uv; vec2 q = (p - caja.xy) / caja.zw; gl_Position = vec4(q.x*2.0-1.0, 1.0-q.y*2.0, 0.0, 1.0); }`;
    const fs = `precision mediump float; varying vec2 v; uniform sampler2D tex; void main(){ gl_FragColor = texture2D(tex, v); }`;
    const sh = (tipo, src) => { const s = gl.createShader(tipo); gl.shaderSource(s, src); gl.compileShader(s); return s; };
    const prog = gl.createProgram();
    gl.attachShader(prog, sh(gl.VERTEX_SHADER, vs)); gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, fs));
    gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) return _gl;
    _gl = { cv, gl, prog, gl2: typeof WebGL2RenderingContext !== "undefined" && gl instanceof WebGL2RenderingContext,
      aP: gl.getAttribLocation(prog, "p"), aUV: gl.getAttribLocation(prog, "uv"), uCaja: gl.getUniformLocation(prog, "caja"),
      bP: gl.createBuffer(), bUV: gl.createBuffer(), bI: gl.createBuffer(), tex: new WeakMap(), ultimo: null };
    if (!_gl.gl2) gl.getExtension("OES_element_index_uint");
  } catch { _gl = false; }
  return _gl;
}

function texturaGL(G, R, img, pixelado) {
  let t = G.tex.get(R);
  if (t && t.pixelado === pixelado) return t.tex;
  const gl = G.gl, tex = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, tex);
  gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, img);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  const pot = (n) => (n & (n - 1)) === 0;
  const mip = !pixelado && (G.gl2 || (pot(img.width) && pot(img.height)));
  if (mip) gl.generateMipmap(gl.TEXTURE_2D);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, pixelado ? gl.NEAREST : mip ? gl.LINEAR_MIPMAP_LINEAR : gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, pixelado ? gl.NEAREST : gl.LINEAR);
  G.tex.set(R, { tex, pixelado });
  return tex;
}

/** Recuadro [x0, y0, x1, y1] de los vértices deformados. */
export function caja(P) {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (let i = 0; i < P.length; i += 2) {
    const x = P[i], y = P[i + 1];
    if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y;
  }
  return [x0, y0, x1, y1];
}

/** Índices de triángulos de una lista de grupos (cacheado por combinación). */
function indicesDe(R, grupos) {
  const clave = grupos.map((g) => g.orden).join(",");
  R._idx ||= new Map();
  let T = R._idx.get(clave);
  if (T) return T;
  const total = grupos.reduce((a, g) => a + g.n, 0);
  T = new Uint32Array(total * 3);
  let o = 0;
  for (const g of grupos) { T.set(R.T.subarray(g.ini * 3, (g.ini + g.n) * 3), o); o += g.n * 3; }
  if (R._idx.size > 64) R._idx.clear();
  R._idx.set(clave, T);
  return T;
}

/**
 * Dibuja la malla deformada P (coords del rig) en ctx. `k` = px locales por px del rig (el ctx ya trae la
 * transformación del actor). op: {pixelado, espejo, bloque, mantener, pose (orden Z dinámico por grupo),
 * cara(ctx) (gancho "capas de cara": se llama justo después del núcleo —cabeza— y antes de las piezas que van
 * delante), contorno: {color, grosor (px de pantalla)}}.
 */
export function dibujarMalla(ctx, R, img, P, k = 1, op = {}) {
  const [x0, y0, x1, y1] = caja(P);
  const m = ctx.getTransform ? ctx.getTransform() : { a: 1, b: 0, c: 0, d: 1 };
  const escPant = Math.sqrt(Math.abs(m.a * m.d - m.b * m.c)) || 1;  // px de pantalla por px local
  let dens = escPant * k || 1; // px de pantalla por px del rig
  // pixel art con "mantener píxeles": se rasteriza a la resolución del arte (1 px por píxel del sprite) y se escala
  // con nearest: los píxeles giran como bloques y no aparece aliasing irregular
  const bloquear = op.pixelado && op.bloque > 1 && op.mantener !== false;
  if (bloquear) dens = 1 / op.bloque;
  const cont = op.contorno && (op.contorno.grosor ?? 2) > 0 ? op.contorno : null;
  const gr = cont ? (bloquear ? op.bloque : (cont.grosor ?? 2) / escPant / k) : 0;  // grosor en px del rig
  const pad = 2 / dens + gr;
  const bx = x0 - pad, by = y0 - pad, bw = x1 - x0 + 2 * pad, bh = y1 - y0 + 2 * pad;
  // pasadas: orden Z de los grupos en esta pose; con cara, se corta después del núcleo
  const orden = ordenGrupos(R, op.pose);
  let pasadas = [orden];
  if (op.cara) {
    const j = orden.findIndex((g) => g.raiz === -1);
    pasadas = j >= 0 ? [orden.slice(0, j + 1), orden.slice(j + 1)] : [orden, []];
  }
  const G = op.canvas2d ? false : glCompartido();
  ctx.save();
  if (op.espejo) { ctx.translate(R.ancho * k, 0); ctx.scale(-1, 1); }
  pasadas.forEach((gs, pi) => {
    if (gs.length) {
      if (G) dibujarGL(ctx, G, R, img, P, k, gs, { bx, by, bw, bh, dens, pixelado: !!op.pixelado, cont, gr });
      else {
        if (cont) contorno2D(ctx, R, P, k, gs, cont, gr);
        for (const g of gs) dibujarMalla2D(ctx, R, img, P, k, g.ini, g.n);
      }
    }
    if (pi === 0 && op.cara) {
      ctx.save();
      try { op.cara(ctx); } catch (e) { if (!R._avisoCara) { R._avisoCara = 1; console.warn("[rig2d] capa de cara:", e); } }
      ctx.restore();
    }
  });
  ctx.restore();
}

function dibujarGL(ctx, G, R, img, P, k, grupos, o) {
  const { bx, by, bw, bh, dens } = o;
  const pw = Math.max(1, Math.min(4096, Math.ceil(bw * dens))), ph = Math.max(1, Math.min(4096, Math.ceil(bh * dens)));
  const gl = G.gl;
  if (G.cv.width < pw || G.cv.height < ph) { G.cv.width = Math.max(G.cv.width, pw); G.cv.height = Math.max(G.cv.height, ph); }
  gl.viewport(0, G.cv.height - ph, pw, ph);
  gl.disable(gl.SCISSOR_TEST);
  gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
  gl.useProgram(G.prog);
  gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
  gl.bindBuffer(gl.ARRAY_BUFFER, G.bP); gl.bufferData(gl.ARRAY_BUFFER, P, gl.DYNAMIC_DRAW);
  gl.enableVertexAttribArray(G.aP); gl.vertexAttribPointer(G.aP, 2, gl.FLOAT, false, 0, 0);
  if (G.ultimo !== R) {
    gl.bindBuffer(gl.ARRAY_BUFFER, G.bUV); gl.bufferData(gl.ARRAY_BUFFER, R.UV, gl.STATIC_DRAW);
    G.ultimo = R;
  }
  const T = indicesDe(R, grupos);
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, G.bI);
  if (G.ultimoIdx !== T) { gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, T, gl.DYNAMIC_DRAW); G.ultimoIdx = T; }
  gl.bindBuffer(gl.ARRAY_BUFFER, G.bUV);
  gl.enableVertexAttribArray(G.aUV); gl.vertexAttribPointer(G.aUV, 2, gl.FLOAT, false, 0, 0);
  gl.activeTexture(gl.TEXTURE0);
  gl.bindTexture(gl.TEXTURE_2D, texturaGL(G, R, img, o.pixelado));
  gl.uniform4f(G.uCaja, bx, by, bw, bh);
  gl.drawElements(gl.TRIANGLES, T.length, gl.UNSIGNED_INT, 0);
  ctx.imageSmoothingEnabled = !o.pixelado;
  if (o.cont) {  // contorno: la silueta teñida, corrida en 8 direcciones, debajo de la pieza
    const tin = lienzoTinte(G, pw, ph);
    const tc = tin.getContext("2d");
    tc.clearRect(0, 0, tin.width, tin.height);
    tc.globalCompositeOperation = "source-over";
    tc.drawImage(G.cv, 0, 0, pw, ph, 0, 0, pw, ph);
    tc.globalCompositeOperation = "source-in";
    tc.fillStyle = o.cont.color || "#111";
    tc.fillRect(0, 0, pw, ph);
    tc.globalCompositeOperation = "source-over";
    const g = o.gr;
    for (let a = 0; a < 8; a++) {
      const ox = Math.cos(a * Math.PI / 4) * g, oy = Math.sin(a * Math.PI / 4) * g;
      ctx.drawImage(tin, 0, 0, pw, ph, (bx + ox) * k, (by + oy) * k, bw * k, bh * k);
    }
  }
  ctx.drawImage(G.cv, 0, 0, pw, ph, bx * k, by * k, bw * k, bh * k);
}

function lienzoTinte(G, w, h) {
  if (!G.tinte || G.tinte.width < w || G.tinte.height < h) {
    const W = Math.max(w, G.tinte ? G.tinte.width : 0), H = Math.max(h, G.tinte ? G.tinte.height : 0);
    if (typeof OffscreenCanvas !== "undefined") G.tinte = new OffscreenCanvas(W, H);
    else { G.tinte = document.createElement("canvas"); G.tinte.width = W; G.tinte.height = H; }
  }
  return G.tinte;
}

function contorno2D(ctx, R, P, k, grupos, cont, gr) {
  // respaldo sin WebGL: silueta por triángulos rellenos con el color, corrida en 8 direcciones
  ctx.save();
  ctx.fillStyle = cont.color || "#111";
  for (let a = 0; a < 8; a++) {
    const ox = Math.cos(a * Math.PI / 4) * gr * k, oy = Math.sin(a * Math.PI / 4) * gr * k;
    ctx.beginPath();
    for (const g of grupos) for (let t = g.ini * 3; t < (g.ini + g.n) * 3; t += 3) {
      const A = R.T[t], B = R.T[t + 1], C = R.T[t + 2];
      ctx.moveTo(P[A * 2] * k + ox, P[A * 2 + 1] * k + oy); ctx.lineTo(P[B * 2] * k + ox, P[B * 2 + 1] * k + oy);
      ctx.lineTo(P[C * 2] * k + ox, P[C * 2 + 1] * k + oy); ctx.closePath();
    }
    ctx.fill();
  }
  ctx.restore();
}

// Respaldo sin WebGL: triángulo a triángulo con recorte y transformación afín (más lento, con costuras mínimas).
function dibujarMalla2D(ctx, R, img, P, k, ini = 0, n = R.T.length / 3) {
  const V = R.SRC || R.V, T = R.T;
  for (let t = ini * 3; t < (ini + n) * 3; t += 3) {
    const a = T[t], b = T[t + 1], c = T[t + 2];
    const u0 = V[a * 2], v0 = V[a * 2 + 1], u1 = V[b * 2], v1 = V[b * 2 + 1], u2 = V[c * 2], v2 = V[c * 2 + 1];
    const x0 = P[a * 2] * k, y0 = P[a * 2 + 1] * k, x1 = P[b * 2] * k, y1 = P[b * 2 + 1] * k, x2 = P[c * 2] * k, y2 = P[c * 2 + 1] * k;
    const den = u0 * (v1 - v2) + u1 * (v2 - v0) + u2 * (v0 - v1);
    if (Math.abs(den) < 1e-9) continue;
    const ma = (x0 * (v1 - v2) + x1 * (v2 - v0) + x2 * (v0 - v1)) / den;
    const mb = (y0 * (v1 - v2) + y1 * (v2 - v0) + y2 * (v0 - v1)) / den;
    const mc = (x0 * (u2 - u1) + x1 * (u0 - u2) + x2 * (u1 - u0)) / den;
    const md = (y0 * (u2 - u1) + y1 * (u0 - u2) + y2 * (u1 - u0)) / den;
    const me = (x0 * (u1 * v2 - u2 * v1) + x1 * (u2 * v0 - u0 * v2) + x2 * (u0 * v1 - u1 * v0)) / den;
    const mf = (y0 * (u1 * v2 - u2 * v1) + y1 * (u2 * v0 - u0 * v2) + y2 * (u0 * v1 - u1 * v0)) / den;
    // triángulo agrandado 0.6 px para tapar costuras
    const cx = (x0 + x1 + x2) / 3, cy = (y0 + y1 + y2) / 3, g = (x, y) => { const d = Math.hypot(x - cx, y - cy) || 1; return [x + (x - cx) / d * 0.6, y + (y - cy) / d * 0.6]; };
    const A = g(x0, y0), B = g(x1, y1), C = g(x2, y2);
    ctx.save();
    ctx.beginPath(); ctx.moveTo(A[0], A[1]); ctx.lineTo(B[0], B[1]); ctx.lineTo(C[0], C[1]); ctx.closePath(); ctx.clip();
    ctx.transform(ma, mb, mc, md, me, mf);
    ctx.drawImage(img, 0, 0);
    ctx.restore();
  }
}

/** Huesos encima (depuración / editor). J = articulaciones(R, M). */
export function dibujarHuesos(ctx, R, J, k = 1, sel = -1) {
  ctx.save();
  const m = ctx.getTransform(), dens = Math.sqrt(Math.abs(m.a * m.d - m.b * m.c)) || 1;
  const g = 1 / dens;
  J.forEach((j, i) => {
    const [ax, ay] = j.inicio, [bx, by] = j.fin;
    const L = Math.hypot(bx - ax, by - ay) * k, ang = Math.atan2(by - ay, bx - ax), wd = Math.min(10 * g, L * 0.18);
    ctx.save();
    ctx.translate(ax * k, ay * k); ctx.rotate(ang);
    ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(L * 0.18, -wd); ctx.lineTo(L, 0); ctx.lineTo(L * 0.18, wd); ctx.closePath();
    ctx.fillStyle = i === sel ? "rgba(255,200,40,0.85)" : "rgba(255,140,0,0.55)";
    ctx.strokeStyle = i === sel ? "#fff" : "rgba(20,20,20,0.9)"; ctx.lineWidth = 1.5 * g;
    ctx.fill(); ctx.stroke();
    ctx.restore();
    ctx.beginPath(); ctx.arc(ax * k, ay * k, 4 * g, 0, 2 * Math.PI);
    ctx.fillStyle = "#ffe066"; ctx.fill(); ctx.stroke();
  });
  ctx.restore();
}
