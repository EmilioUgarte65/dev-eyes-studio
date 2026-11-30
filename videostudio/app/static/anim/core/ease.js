// Curvas de easing. Las 5 primeras son idénticas a engine.plan.EASES (Python).
const c1 = 1.70158, c3 = c1 + 1;

function rebote(p) {
  const n1 = 7.5625, d1 = 2.75;
  if (p < 1 / d1) return n1 * p * p;
  if (p < 2 / d1) return n1 * (p -= 1.5 / d1) * p + 0.75;
  if (p < 2.5 / d1) return n1 * (p -= 2.25 / d1) * p + 0.9375;
  return n1 * (p -= 2.625 / d1) * p + 0.984375;
}

export const EASES = {
  lineal: (p) => p,
  entrada: (p) => p * p,
  salida: (p) => 1 - (1 - p) * (1 - p),
  suave: (p) => p * p * (3 - 2 * p),
  mantener: () => 0,
  entrada_salida: (p) => (p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2),
  cubica_salida: (p) => 1 - Math.pow(1 - p, 3),
  atras: (p) => 1 + c3 * Math.pow(p - 1, 3) + c1 * Math.pow(p - 1, 2),
  atras_entrada: (p) => c3 * p * p * p - c1 * p * p,
  elastico: (p) => (p === 0 || p === 1 ? p : Math.pow(2, -10 * p) * Math.sin((p * 10 - 0.75) * ((2 * Math.PI) / 3)) + 1),
  rebote,
  expo_salida: (p) => (p === 1 ? 1 : 1 - Math.pow(2, -10 * p)),
  seno: (p) => -(Math.cos(Math.PI * p) - 1) / 2,
};
export const EASE_DEFECTO = "suave";

export function ease(nombre, p) {
  const f = EASES[nombre] || EASES[EASE_DEFECTO];
  return f(Math.min(1, Math.max(0, p)));
}

export const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
export const lerp = (a, b, p) => a + (b - a) * p;

/** Igual que engine.plan.interpolar: solo keyframes que definen `prop`, ease del keyframe de origen. */
export function interpolar(kfs, prop, t, defecto) {
  let ks = null;
  for (const k of kfs || []) if (k[prop] !== undefined && k[prop] !== null) (ks ||= []).push(k);
  if (!ks) return defecto;
  if (ks.length > 1) ks.sort((a, b) => a.t - b.t);
  if (t <= ks[0].t) return +ks[0][prop];
  for (let i = 0; i < ks.length - 1; i++) {
    const a = ks[i], b = ks[i + 1];
    if (t < b.t) {
      const span = b.t - a.t;
      const p = span > 0 ? (t - a.t) / span : 1;
      return +a[prop] + (+b[prop] - +a[prop]) * ease(a.ease || EASE_DEFECTO, p);
    }
  }
  return +ks[ks.length - 1][prop];
}
