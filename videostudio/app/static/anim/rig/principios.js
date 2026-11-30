// Principios de animación como MODIFICADORES de cualquier fuente de pose (clips, procedurales, poses clave).
// Reciben base(τ) → pose (función pura del tiempo, memoizada por el actor) y devuelven la pose modificada en t:
//   - anticipación y follow-through: filtro temporal tipo "unsharp mask" (antes de un cambio grande la pose va un
//     poco al lado contrario; después se pasa y regresa). Durante un movimiento uniforme ambos se compensan.
//   - overlapping: los huesos lejos de la raíz de su cadena (antebrazo, mano, cabeza) llegan con retraso.
//   - squash & stretch por la velocidad y la aceleración vertical de la raíz (volumen constante) y en el torso.
//   - arcos: al desplazarse en horizontal la raíz describe un arco (sube un poco a mitad del trayecto).
//   - slow-in/slow-out: se pasa a los clips (`lento`, clips.valorPista).
//   - holds: si la pose está quieta, micro-movimientos con ruido para que nunca quede congelada.
//   - exageración (0.5 realista … 1.5 caricatura) y postura de la personalidad.
//   - control por máscara de huesos: intensidad (amplitud), velocidad y desfase solo en esos huesos.
// Todo es determinista (sin Math.random ni relojes).
import { clonarPose } from "./nucleo.js";
import { correccionReposo, mapaHuesos, signos } from "./clips.js";

/** Presets de personalidad (la IA o el usuario eligen uno; cualquier campo se puede sobrescribir). */
export const PERSONALIDADES = {
  neutra: {},
  energico: { velocidad: 1.15, exageracion: 1.2, anticipacion: 0.7, seguimiento: 0.6, squash: 0.6, arcos: 0.5, lento: 0.2,
    vida: { intensidad: 1.3, beat: 1 } },
  timido: { velocidad: 0.85, exageracion: 0.75, anticipacion: 0.3, seguimiento: 0.45, lento: 0.45,
    postura: { cabeza: 9, torso: 5, brazo: 4 }, vida: { intensidad: 0.7, mirar: 0.5 } },
  robotico: { cuantizar: 8, exageracion: 1, anticipacion: 0, seguimiento: 0, squash: 0, arcos: 0, micro: 0, lento: 0,
    vida: { respiracion: 0.1, idle: false } },
  relajado: { velocidad: 0.9, seguimiento: 0.7, lento: 0.5, anticipacion: 0.3, postura: { torso: -2, cabeza: -3 } },
  caricatura: { exageracion: 1.35, anticipacion: 1, seguimiento: 0.9, squash: 1, arcos: 0.8, lento: 0.5 },
  realista: { exageracion: 0.9, anticipacion: 0.25, seguimiento: 0.35, squash: 0.1, arcos: 0.2, lento: 0.3 },
  cansado: { velocidad: 0.8, exageracion: 0.8, seguimiento: 0.5, postura: { torso: 8, cabeza: 10, brazo: 3 },
    vida: { respiracion: 1.6 } },
  enojado: { velocidad: 1.1, exageracion: 1.15, anticipacion: 0.6, seguimiento: 0.3, postura: { torso: 6, cabeza: 6, brazo: -6, antebrazo: -15 } },
  feliz: { velocidad: 1.08, exageracion: 1.1, squash: 0.5, arcos: 0.6, postura: { torso: -3, cabeza: -5 }, vida: { beat: 1 } },
  triste: { velocidad: 0.8, exageracion: 0.7, lento: 0.5, postura: { torso: 12, cabeza: 16, brazo: 2 }, vida: { respiracion: 1.3 } },
};

// Valores "automáticos" (suaves) cuando el actor no dice nada: se notan sin cambiar el carácter del clip.
const AUTO = { anticipacion: 0.35, seguimiento: 0.35, squash: 0.25, arcos: 0.2, lento: 0.2, micro: 0.5, exageracion: 1 };
const CERO = { anticipacion: 0, seguimiento: 0, squash: 0, arcos: 0, lento: 0, micro: 0, exageracion: 1 };

/**
 * Configuración efectiva: personalidad (params.personalidad: nombre u objeto) + params.principios (true | false |
 * "auto" | objeto) + intensidad global (params.intensidad_principios). Devuelve también `vida` y `velocidad`.
 */
export function configPrincipios(params = {}, R = null) {
  const pers = typeof params.personalidad === "string" ? PERSONALIDADES[params.personalidad] || {} :
    params.personalidad && typeof params.personalidad === "object" ? params.personalidad : {};
  const pr = params.principios;
  const humano = !R || R.tipo === "humanoide";
  const base = pr === false ? CERO : pr === true || pr === "auto" || pr === undefined ? (humano ? AUTO : { ...CERO, squash: 0.3 }) : { ...AUTO };
  const cfg = { ...base, ...pers, ...(pr && typeof pr === "object" ? pr : {}) };
  delete cfg.vida;
  const k = params.intensidad_principios ?? 1;
  for (const c of ["anticipacion", "seguimiento", "squash", "arcos", "micro"]) cfg[c] = (cfg[c] || 0) * k;
  if (params.exageracion != null) cfg.exageracion = params.exageracion;
  cfg.velocidad = (pers.velocidad ?? 1) * (pr && pr.velocidad ? pr.velocidad : 1);
  cfg.vida = { ...(pers.vida || {}) };
  cfg.activo = pr !== false && (cfg.anticipacion || cfg.seguimiento || cfg.squash || cfg.arcos || cfg.micro ||
    cfg.exageracion !== 1 || cfg.postura || (params.control && params.control.length));
  return cfg;
}

/** Profundidad de cada hueso dentro de su cadena (0 = raíz de la extremidad o núcleo; cabeza = 1). */
export function profundidadCadena(R) {
  if (R._profCad) return R._profCad;
  const d = R.huesos.map(() => 0);
  R.huesos.forEach((b, i) => {
    if (b.padre < 0) return;
    const r = R.raices ? R.raices[i] : -1;
    if (r >= 0) { let n = 0, j = i; while (j !== r && j >= 0) { j = R.huesos[j].padre; n++; } d[i] = Math.min(3, n); }
    else if (/cabeza|head|cuello/i.test(b.nombre)) d[i] = 1;
  });
  return (R._profCad = d);
}

function mascaraIdx(R, lista) {
  if (!lista) return null;
  const mapa = mapaHuesos(R), m = new Uint8Array(R.huesos.length);
  const marcar = (i, hijos) => { m[i] = 1; if (hijos) R.huesos.forEach((b, j) => { if (b.padre === i) marcar(j, true); }); };
  for (const n0 of [].concat(lista)) {
    const hijos = n0.endsWith("+"), n = hijos ? n0.slice(0, -1) : n0;
    if (n.endsWith("*")) { R.huesos.forEach((b, i) => { if (b.nombre.startsWith(n.slice(0, -1))) marcar(i, hijos); }); continue; }
    const i = mapa.get(n) ?? R.idx.get(n);
    if (i !== undefined) marcar(i, hijos);
  }
  return m;
}

const clamp = (v, a, b) => (v < a ? a : v > b ? b : v);

/**
 * Pose en t con los principios aplicados. base(τ) debe devolver una pose (no se modifica). aux: {ruido(x, canal),
 * control: [{mascara, amplitud|intensidad, velocidad, desfase}]}. Devuelve {pose, quieto (0-1), velocidad (°/s)}.
 */
export function aplicarPrincipios(R, base, t, cfg, aux = {}) {
  const p0 = base(t);
  const out = clonarPose(p0);
  const nb = R.huesos.length, alto = R.alto;
  const h = 1 / 30;
  const pa = base(t - h), pd = base(t + h);
  // velocidad angular de la pose (para holds y para "quieto")
  let vel = 0;
  for (let i = 0; i < nb; i++) vel += Math.abs(pd.rot[i] - pa.rot[i]);
  vel = vel / (2 * h) + (Math.abs(pd.dx - pa.dx) + Math.abs(pd.dy - pa.dy)) / (2 * h) / alto * 300;
  const quieto = clamp(1 - vel / 60, 0, 1);
  if (!cfg || !cfg.activo) return { pose: out, quieto, velocidad: vel };
  const C0 = correccionReposo(R);
  // overlapping: retraso por profundidad en la cadena
  if (cfg.seguimiento > 0) {
    const lag = 0.045 * cfg.seguimiento, prof = profundidadCadena(R);
    const tard = [p0, base(t - lag), base(t - 2 * lag), base(t - 3 * lag)];
    for (let i = 0; i < nb; i++) if (prof[i] > 0) { out.rot[i] = tard[prof[i]].rot[i]; }
  }
  // anticipación (mira el futuro) y follow-through (mira el pasado)
  const A = cfg.anticipacion || 0, F = cfg.seguimiento || 0;
  if (A > 0 || F > 0) {
    const s = 0.17;
    const f1 = base(t + s * 0.5), f2 = base(t + s), b1 = base(t - s * 0.5), b2 = base(t - s);
    const ka = 0.65 * A, kf = 0.55 * F;
    for (let i = 0; i < nb; i++) {
      const x = p0.rot[i];
      const d = ka * (x - (f1.rot[i] + f2.rot[i]) / 2) + kf * (x - (b1.rot[i] + b2.rot[i]) / 2);
      out.rot[i] += clamp(d, -25, 25);
    }
    for (const c of ["dx", "dy"]) {
      const x = p0[c];
      out[c] += clamp(ka * (x - (f1[c] + f2[c]) / 2) + kf * (x - (b1[c] + b2[c]) / 2), -0.08 * alto, 0.08 * alto);
    }
  }
  // squash & stretch por la raíz (volumen constante) y en el torso
  if (cfg.squash > 0) {
    const vy = (pd.dy - pa.dy) / (2 * h) / alto, ay = (pd.dy - 2 * p0.dy + pa.dy) / (h * h) / alto;
    const estira = clamp(Math.abs(vy) / 2.2, 0, 1), aplasta = clamp(-ay / 35, 0, 1);
    const e = cfg.squash * (0.09 * estira - 0.13 * aplasta);
    out.ey *= 1 + e; out.ex /= 1 + e;
    const it = R.idx.get("torso");
    if (it !== undefined) { out.sl[it] *= 1 + 0.6 * e; out.sa[it] /= 1 + 0.4 * e; }
  }
  // arcos: al moverse en horizontal la raíz sube un poco (trayectoria curva)
  if (cfg.arcos > 0) {
    const vx = (pd.dx - pa.dx) / (2 * h) / alto;
    out.dy -= cfg.arcos * 0.035 * alto * clamp(Math.abs(vx) / 1.2, 0, 1);
  }
  // holds: micro-movimientos cuando la pose está quieta
  if (cfg.micro > 0 && aux.ruido && quieto > 0) {
    const m = cfg.micro * quieto, rn = aux.ruido;
    const add = (n, g, c, f) => { const i = R.idx.get(n); if (i !== undefined) out.rot[i] += g * m * rn(t * f, c); };
    add("torso", 0.7, 11, 0.55); add("cabeza", 1.6, 12, 0.45); add("pelvis", 0.4, 13, 0.4);
    add("brazo_i", 1.0, 14, 0.5); add("brazo_d", 1.0, 15, 0.47); add("antebrazo_i", 1.2, 16, 0.6); add("antebrazo_d", 1.2, 17, 0.63);
  }
  // exageración (alrededor del reposo canónico) y postura
  const X = cfg.exageracion ?? 1;
  if (X !== 1) {
    for (let i = 0; i < nb; i++) out.rot[i] = C0[i] + (out.rot[i] - C0[i]) * X;
    out.dx *= X; out.dy *= X; out.ex = 1 + (out.ex - 1) * X; out.ey = 1 + (out.ey - 1) * X;
  }
  if (cfg.postura && R.tipo === "humanoide") {
    const G = signos(R), mapa = mapaHuesos(R), inv = new Map([...mapa].map(([s, i]) => [i, s]));
    R.huesos.forEach((b, i) => {
      const s = inv.get(i);
      if (!s) return;
      const v = cfg.postura[s] ?? cfg.postura[s.replace(/_[id]$/, "")];
      if (v) out.rot[i] += v * G[i];
    });
  }
  // control por máscara: intensidad / velocidad / desfase en un grupo de huesos
  for (const c of aux.control || []) {
    const M = c._m || (c._m = mascaraIdx(R, c.mascara || c.huesos));
    if (!M) continue;
    const amp = c.amplitud ?? c.intensidad ?? 1, v = c.velocidad ?? 1, df = c.desfase ?? 0;
    const src = v !== 1 || df ? base(t * v + df) : null;
    for (let i = 0; i < nb; i++) {
      if (!M[i]) continue;
      const r = src ? src.rot[i] : out.rot[i];
      out.rot[i] = C0[i] + (r - C0[i]) * amp;
    }
  }
  return { pose: out, quieto, velocidad: vel };
}
