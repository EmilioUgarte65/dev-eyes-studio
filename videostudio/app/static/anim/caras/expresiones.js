// Expresiones faciales + CAPA DE EMOCIÓN para la postura del rig. Espejo de videostudio/animacion/caras/expresiones.py
// (la prueba compara ambas tablas).
//
// API para el agente de rig (capa de emoción sobre cualquier animación):
//   capaEmocion(emocion, intensidad)            → {cabeza, torso, hombros, velocidad, amplitud, rebote, temblor}
//   posturaEn(tramos, t)                         → la misma, mezclada por tramos con fundido
//   aplicarPostura(R, pose, postura, t, op)      → suma la postura a una pose de nucleo.js (op.signo = 1 si mira a la
//                                                  derecha; por defecto R.frente). cabeza/torso en grados (+ = hacia
//                                                  abajo/adelante), hombros 0-1 (+ = caídos), temblor en grados a 9 Hz.
//   velocidad/amplitud/rebote: multiplicadores que el rig aplica a sus clips (no los toca aplicarPostura).
export const EXPRESIONES = {
  normal: { boca: { curva: 0.0, abre: 0.0, ancho: 0.0, ladeo: 0.0 }, cejas: { alto: 0.0, angulo: 0.0 },
    ojos: { abre: 1.0, pupila: 1.0, mirada: [0, 0], rubor: 0.0 },
    postura: { cabeza: 0, torso: 0, hombros: 0.0, velocidad: 1.0, amplitud: 1.0, rebote: 1.0, temblor: 0.0 } },
  feliz: { boca: { curva: 0.8, abre: 0.1, ancho: 0.35, ladeo: 0.0 }, cejas: { alto: 0.35, angulo: 0.0 },
    ojos: { abre: 0.85, pupila: 1.0, mirada: [0, 0], rubor: 0.15 },
    postura: { cabeza: -5, torso: -3, hombros: -0.2, velocidad: 1.15, amplitud: 1.15, rebote: 1.3, temblor: 0.0 } },
  triste: { boca: { curva: -0.8, abre: 0.0, ancho: -0.1, ladeo: 0.0 }, cejas: { alto: 0.1, angulo: 0.9 },
    ojos: { abre: 0.7, pupila: 1.0, mirada: [0, 0.5], rubor: 0.0 },
    postura: { cabeza: 14, torso: 8, hombros: 0.8, velocidad: 0.75, amplitud: 0.7, rebote: 0.5, temblor: 0.0 } },
  enojado: { boca: { curva: -0.5, abre: 0.0, ancho: 0.15, ladeo: 0.0 }, cejas: { alto: -0.7, angulo: -1.0 },
    ojos: { abre: 0.75, pupila: 0.85, mirada: [0, 0], rubor: 0.25 },
    postura: { cabeza: 7, torso: 5, hombros: -0.3, velocidad: 1.1, amplitud: 1.1, rebote: 0.8, temblor: 0.3 } },
  sorprendido: { boca: { curva: 0.0, abre: 0.6, ancho: -0.3, ladeo: 0.0 }, cejas: { alto: 1.0, angulo: 0.2 },
    ojos: { abre: 1.3, pupila: 0.8, mirada: [0, 0], rubor: 0.0 },
    postura: { cabeza: -8, torso: -6, hombros: -0.4, velocidad: 1.0, amplitud: 1.0, rebote: 1.0, temblor: 0.0 } },
  asustado: { boca: { curva: -0.4, abre: 0.3, ancho: 0.4, ladeo: 0.0 }, cejas: { alto: 0.8, angulo: 0.8 },
    ojos: { abre: 1.25, pupila: 0.7, mirada: [-0.4, 0], rubor: 0.0 },
    postura: { cabeza: 6, torso: 7, hombros: -0.5, velocidad: 1.2, amplitud: 0.8, rebote: 0.6, temblor: 1.2 } },
  enamorado: { boca: { curva: 0.6, abre: 0.05, ancho: 0.2, ladeo: 0.0 }, cejas: { alto: 0.4, angulo: 0.4 },
    ojos: { abre: 0.8, pupila: 1.25, mirada: [0.3, -0.2], rubor: 0.9 },
    postura: { cabeza: -6, torso: -2, hombros: 0.0, velocidad: 0.9, amplitud: 1.0, rebote: 1.1, temblor: 0.0 } },
  pensativo: { boca: { curva: -0.15, abre: 0.0, ancho: -0.2, ladeo: 0.6 }, cejas: { alto: 0.2, angulo: -0.4 },
    ojos: { abre: 0.85, pupila: 1.0, mirada: [0.6, -0.7], rubor: 0.0 },
    postura: { cabeza: 5, torso: 2, hombros: 0.1, velocidad: 0.85, amplitud: 0.8, rebote: 0.7, temblor: 0.0 } },
};
export const ALIAS = { alegre: "feliz", contento: "feliz", celebrar: "feliz", amor: "enamorado", enamorada: "enamorado",
  grito: "enojado", enojada: "enojado", molesto: "enojado", furioso: "enojado", sorpresa: "sorprendido",
  sorprendida: "sorprendido", miedo: "asustado", asustada: "asustado", nervioso: "asustado",
  pensamiento: "pensativo", duda: "pensativo", pensativa: "pensativo", triste: "triste", tristeza: "triste",
  susurro: "normal", neutral: "normal", neutro: "normal", "": "normal" };

export function nombre(e) {
  const k = String(e ?? "normal").trim().toLowerCase();
  return EXPRESIONES[k] ? k : (ALIAS[k] || "normal");
}

const mez = (a, b, w) => (Array.isArray(a) ? a.map((x, i) => x + (b[i] - x) * w) : a + (b - a) * w);

/** Expresión (cara + postura) a una intensidad (0 normal, 1 tabla, >1 exagerada). */
export function expresion(e, intensidad = 1) {
  const n = EXPRESIONES.normal, E = EXPRESIONES[nombre(e)], out = {};
  for (const g in E) { out[g] = {}; for (const k in E[g]) out[g][k] = mez(n[g][k], E[g][k], intensidad); }
  return out;
}

export function capaEmocion(e, intensidad = 1) { return expresion(e, intensidad).postura; }

/** Pesos [[emocion, peso]] en t. tramos = [{desde, hasta, emocion, intensidad=1, fundido=0.3}]. */
export function emocionEn(tramos, t, base = "normal") {
  const out = [];
  for (const tr of tramos || []) {
    const a = +(tr.desde ?? tr.t ?? 0), b = tr.hasta == null ? Infinity : +tr.hasta, f = Math.max(1e-3, +(tr.fundido ?? 0.3));
    if (t < a - 1e-9 || t > b + f) continue;
    let w = t < a + f ? Math.min(1, (t - a) / f) : 1;
    if (t > b) w *= Math.max(0, 1 - (t - b) / f);
    out.push([nombre(tr.emocion), w * (tr.intensidad ?? 1)]);
  }
  return out.length ? out : [[nombre(base), 1]];
}

/** Expresión mezclada en t: normal + Σ peso·(E − normal). */
export function expresionEn(tramos, t, base = "normal") {
  const n = EXPRESIONES.normal, out = JSON.parse(JSON.stringify(n));
  for (const [e, w] of emocionEn(tramos, t, base)) {
    const E = EXPRESIONES[e];
    for (const g in E) for (const k in E[g]) {
      if (Array.isArray(n[g][k])) out[g][k] = out[g][k].map((x, i) => x + (E[g][k][i] - n[g][k][i]) * w);
      else out[g][k] += (E[g][k] - n[g][k]) * w;
    }
  }
  return out;
}

export function posturaEn(tramos, t, base = "normal") { return expresionEn(tramos, t, base).postura; }

/** Suma una postura a una pose de nucleo.js (rig humanoide: huesos cabeza, torso, brazo_i/_d). */
export function aplicarPostura(R, pose, p, t = 0, op = {}) {
  if (!p) return pose;
  const sg = op.signo ?? (R.frente || 1), peso = op.peso ?? 1;
  const rot = (n, g) => { const i = R.idx.get(n); if (i !== undefined) pose.rot[i] += g * peso; };
  const tem = p.temblor ? Math.sin(t * 2 * Math.PI * 9) * p.temblor : 0;
  rot("cabeza", (p.cabeza * 0.6 + tem) * sg);
  rot("torso", (p.torso + tem * 0.4) * sg);
  if (p.cabeza) rot("pelvis", 0);
  // hombros caídos: los brazos se pegan al cuerpo (signo según el lado del brazo respecto del torso)
  if (p.hombros) for (const n of ["brazo_i", "brazo_d"]) {
    const i = R.idx.get(n), it = R.idx.get("torso");
    if (i === undefined || it === undefined) continue;
    const lado = Math.sign(R.huesos[i].ix - R.huesos[it].ix) || 1;
    rot(n, -lado * p.hombros * 6);
  }
  return pose;
}
