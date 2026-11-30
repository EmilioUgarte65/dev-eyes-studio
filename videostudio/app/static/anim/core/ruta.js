// Rutas: parser de "d" SVG (M L H V C S Q T A Z, absolutos y relativos) → polilíneas muestreadas con
// longitud acumulada. Sin DOM, así funciona igual en Node (pruebas) que en el navegador.

const cache = new Map();

function tokens(d) {
  const re = /([MLHVCSQTAZmlhvcsqtaz])|(-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)/g;
  const out = [];
  let m;
  while ((m = re.exec(d))) out.push(m[1] || +m[2]);
  return out;
}

function cubica(p0, p1, p2, p3, n, out) {
  for (let i = 1; i <= n; i++) {
    const t = i / n, u = 1 - t;
    out.push([
      u * u * u * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t * t * t * p3[0],
      u * u * u * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t * t * t * p3[1],
    ]);
  }
}

function arco(p0, rx, ry, rotG, grande, barrido, p1, out) {
  // conversión de extremo a centro (SVG 1.1, apéndice F.6)
  if (!rx || !ry) { out.push(p1); return; }
  const phi = (rotG * Math.PI) / 180, cs = Math.cos(phi), sn = Math.sin(phi);
  const dx = (p0[0] - p1[0]) / 2, dy = (p0[1] - p1[1]) / 2;
  const x1 = cs * dx + sn * dy, y1 = -sn * dx + cs * dy;
  rx = Math.abs(rx); ry = Math.abs(ry);
  const lam = (x1 * x1) / (rx * rx) + (y1 * y1) / (ry * ry);
  if (lam > 1) { rx *= Math.sqrt(lam); ry *= Math.sqrt(lam); }
  let num = rx * rx * ry * ry - rx * rx * y1 * y1 - ry * ry * x1 * x1;
  num = Math.max(0, num);
  let co = Math.sqrt(num / (rx * rx * y1 * y1 + ry * ry * x1 * x1));
  if (grande === barrido) co = -co;
  const cx1 = (co * rx * y1) / ry, cy1 = (-co * ry * x1) / rx;
  const cx = cs * cx1 - sn * cy1 + (p0[0] + p1[0]) / 2, cy = sn * cx1 + cs * cy1 + (p0[1] + p1[1]) / 2;
  const ang = (ux, uy, vx, vy) => Math.atan2(ux * vy - uy * vx, ux * vx + uy * vy);
  const a1 = ang(1, 0, (x1 - cx1) / rx, (y1 - cy1) / ry);
  let da = ang((x1 - cx1) / rx, (y1 - cy1) / ry, (-x1 - cx1) / rx, (-y1 - cy1) / ry);
  if (!barrido && da > 0) da -= 2 * Math.PI;
  if (barrido && da < 0) da += 2 * Math.PI;
  const n = Math.max(4, Math.ceil((Math.abs(da) * Math.max(rx, ry)) / 6));
  for (let i = 1; i <= n; i++) {
    const a = a1 + (da * i) / n;
    const x = rx * Math.cos(a), y = ry * Math.sin(a);
    out.push([cs * x - sn * y + cx, sn * x + cs * y + cy]);
  }
}

/** d SVG → lista de subtrayectos (cada uno lista de [x, y]). */
export function parsearD(d) {
  const tk = tokens(d);
  const subs = [];
  let cur = null, p = [0, 0], ini = [0, 0], ctrl = null, cmd = "M", i = 0, prev = "";
  const num = () => tk[i++];
  const pasos = (a, b) => Math.max(6, Math.min(64, Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / 8)));
  while (i < tk.length) {
    if (typeof tk[i] === "string") cmd = tk[i++];
    const rel = cmd === cmd.toLowerCase(), C = cmd.toUpperCase();
    const R = (x, y) => (rel ? [p[0] + x, p[1] + y] : [x, y]);
    if (C === "Z") {
      if (cur) cur.push([ini[0], ini[1]]);
      p = [ini[0], ini[1]];
      ctrl = null; prev = "Z";
      continue;
    }
    if (typeof tk[i] !== "number") { i++; continue; }
    if (C === "M") {
      p = R(num(), num()); ini = p; cur = [p]; subs.push(cur);
      cmd = rel ? "l" : "L"; ctrl = null; prev = "M";
      continue;
    }
    if (!cur) { cur = [p]; subs.push(cur); }
    if (C === "L") { p = R(num(), num()); cur.push(p); ctrl = null; }
    else if (C === "H") { const x = num(); p = [rel ? p[0] + x : x, p[1]]; cur.push(p); ctrl = null; }
    else if (C === "V") { const y = num(); p = [p[0], rel ? p[1] + y : y]; cur.push(p); ctrl = null; }
    else if (C === "C" || C === "S") {
      let c1;
      if (C === "C") c1 = R(num(), num());
      else c1 = ctrl && (prev === "C" || prev === "S") ? [2 * p[0] - ctrl[0], 2 * p[1] - ctrl[1]] : p;
      const c2 = R(num(), num()), e = R(num(), num());
      cubica(p, c1, c2, e, pasos(p, e), cur);
      ctrl = c2; p = e;
    } else if (C === "Q" || C === "T") {
      let q;
      if (C === "Q") q = R(num(), num());
      else q = ctrl && (prev === "Q" || prev === "T") ? [2 * p[0] - ctrl[0], 2 * p[1] - ctrl[1]] : p;
      const e = R(num(), num());
      const c1 = [p[0] + (2 / 3) * (q[0] - p[0]), p[1] + (2 / 3) * (q[1] - p[1])];
      const c2 = [e[0] + (2 / 3) * (q[0] - e[0]), e[1] + (2 / 3) * (q[1] - e[1])];
      cubica(p, c1, c2, e, pasos(p, e), cur);
      ctrl = q; p = e;
    } else if (C === "A") {
      const rx = num(), ry = num(), rot = num(), g = num(), b = num();
      const e = R(num(), num());
      arco(p, rx, ry, rot, !!g, !!b, e, cur);
      p = e; ctrl = null;
    } else { i++; }
    prev = C;
  }
  return subs.filter((s) => s.length > 1);
}

/** Catmull-Rom centrípeta simple por los puntos → polilínea. */
export function catmull(puntos, cerrado = false, n = 16) {
  const P = puntos.map((q) => [+q[0], +q[1]]);
  if (P.length < 3) return P;
  const out = [P[0]];
  const m = P.length, get = (k) => (cerrado ? P[(k + m) % m] : P[Math.max(0, Math.min(m - 1, k))]);
  const segs = cerrado ? m : m - 1;
  for (let s = 0; s < segs; s++) {
    const p0 = get(s - 1), p1 = get(s), p2 = get(s + 1), p3 = get(s + 2);
    for (let i = 1; i <= n; i++) {
      const t = i / n, t2 = t * t, t3 = t2 * t;
      out.push([0, 1].map((k) => 0.5 * (2 * p1[k] + (-p0[k] + p2[k]) * t + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t2 + (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * t3)));
    }
  }
  return out;
}

/** Polilínea con longitudes acumuladas: {pts, acum, largo, en(s) → {x, y, ang}}. */
export function medir(pts) {
  const acum = [0];
  for (let i = 1; i < pts.length; i++) acum.push(acum[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]));
  const largo = acum[acum.length - 1] || 0;
  function en(s) {
    if (pts.length === 1 || largo === 0) return { x: pts[0][0], y: pts[0][1], ang: 0, i: 0 };
    s = Math.max(0, Math.min(largo, s));
    let lo = 0, hi = acum.length - 1;
    while (hi - lo > 1) { const mid = (lo + hi) >> 1; if (acum[mid] <= s) lo = mid; else hi = mid; }
    const seg = acum[hi] - acum[lo] || 1, f = (s - acum[lo]) / seg;
    const a = pts[lo], b = pts[hi];
    return { x: a[0] + (b[0] - a[0]) * f, y: a[1] + (b[1] - a[1]) * f, ang: (Math.atan2(b[1] - a[1], b[0] - a[0]) * 180) / Math.PI, i: lo, f };
  }
  return { pts, acum, largo, en };
}

/** Ruta memoizada desde un comportamiento/params: {d} o {puntos, cerrado}. Une subtrayectos. */
export function rutaDe(spec) {
  const clave = JSON.stringify([spec.d, spec.puntos, spec.cerrado]);
  let r = cache.get(clave);
  if (!r) {
    let pts;
    if (spec.d) pts = parsearD(spec.d).flat();
    else pts = catmull(spec.puntos || [[0, 0], [1, 0]], !!spec.cerrado);
    r = medir(pts.length ? pts : [[0, 0]]);
    cache.set(clave, r);
  }
  return r;
}
