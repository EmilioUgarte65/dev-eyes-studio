// Dibujo de la cara en coordenadas de la IMAGEN (px de la spec de-cara): boca, ojos, cejas y rubor.
//   pixel     → bloques del tamaño del pixel art con la paleta del personaje (boca dibujada por código, ojos y
//               cejas reales copiados y desplazados por bloques)
//   ilustrada → boca vectorial, ojos y cejas reales
//   foto      → deformación local (malla de triángulos) de la boca real, párpados y cejas
// est = {boca: {abre, ancho, redondo, dientes, presion, labio_inf, curva, ladeo}, ojos: {abre, apertura, pupila,
//        mirada: [x, y], rubor}, cejas: {alto, angulo}}
// src = {img (imagen de origen: textura del rig o foto), parche (rasgos borrados, opcional)}

const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const suave = (u) => { u = clamp(u, 0, 1); return u * u * (3 - 2 * u); };

export function dibujarCara(ctx, spec, est, src) {
  if (!spec || !est) return;
  if (spec.estilo === "foto") return dibujarFoto(ctx, spec, est, src);
  const pixel = spec.estilo === "pixel";
  if (src.parche && spec.parche) ctx.drawImage(src.parche, spec.parche.x, spec.parche.y);
  ctx.save();
  ctx.imageSmoothingEnabled = !pixel;
  for (let i = 0; i < (spec.cejas || []).length; i++) ceja(ctx, spec, spec.cejas[i], est, src, pixel);
  for (const o of spec.ojos || []) ojo(ctx, spec, o, est, src, pixel);
  if (est.ojos.rubor > 0.02) rubor(ctx, spec, est.ojos.rubor, pixel);
  if (pixel) bocaPixel(ctx, spec, est.boca); else bocaIlustrada(ctx, spec, est.boca);
  ctx.restore();
}

// ------------------------------------------------------------------ pixel / ilustrada
function rect(ctx, x, y, w, h, col) { if (w <= 0 || h <= 0) return; ctx.fillStyle = col; ctx.fillRect(x - 0.15, y - 0.15, w + 0.3, h + 0.3); }

function bocaPixel(ctx, spec, B) {
  const b = spec.bloque || 4, m = spec.boca, fr = spec.frente || 1;
  const P = { ...spec.paleta, contorno: spec.paleta.boca || spec.paleta.contorno };
  const wb0 = Math.max(3, Math.round(m.ancho / b));
  const abierta = B.abre > 0.17;
  let w = Math.max(2, Math.round(wb0 * (1 + 0.45 * B.ancho)));
  if (B.redondo > 0.5) w = Math.min(w, Math.max(3, Math.round(wb0 * 0.75)));
  if (abierta) w = Math.max(3, w);
  const hmax = Math.max(2, Math.round(wb0 * 0.55));
  const h = abierta ? Math.max(1, Math.round(B.abre * hmax)) : 0;
  const cu = B.curva > 0.35 ? 1 : B.curva < -0.35 ? -1 : 0;
  // de perfil (un solo ojo) la boca se corre hacia el frente al abrirse; ladeo = boca de lado (pensativo)
  const lad = Math.round((B.ladeo || 0) * fr + ((spec.ojos || []).length === 1 && abierta ? fr : 0));
  const x0 = Math.round((m.x - (w * b) / 2) / b) * b + lad * b, y0 = Math.round((m.y - b / 2) / b) * b;
  const R = (i, j, wi, hi, col) => rect(ctx, x0 + i * b, y0 + j * b, wi * b, hi * b, col);
  if (!abierta) {
    if (B.labio_inf > 0.5) {            // F/V: dientes de arriba sobre el labio de abajo
      R(1, 0, w - 2, 1, P.dientes); R(0, 1, w, 1, P.contorno);
      return;
    }
    R(cu ? 1 : 0, 0, w - (cu ? 2 : 0), 1, P.contorno);
    if (cu) { R(0, -cu, 1, 1, P.contorno); R(w - 1, -cu, 1, 1, P.contorno); }
    if (B.presion > 0.5) R(1, 1, w - 2, 1, P.labio || P.sombra || P.contorno);
    return;
  }
  const red = B.redondo > 0.5 ? 1 : 0;
  // contorno: arriba, lados y abajo (redonda: esquinas recortadas)
  R(red, 0, w - 2 * red, 1, P.contorno);
  R(0, red ? 1 : 0, 1, h + 1 - (red ? 1 : 0) + (red ? 0 : 1), P.contorno);
  R(w - 1, red ? 1 : 0, 1, h + 1 - (red ? 1 : 0) + (red ? 0 : 1), P.contorno);
  R(red, h + 1, w - 2 * red, 1, P.contorno);
  R(1, 1, w - 2, h, P.interior);
  if (B.dientes > 0.5) R(1, 1, w - 2, 1, P.dientes);
  if (h >= 3 && w >= 4) R(2, h, w - 4, 1, P.lengua);
  if (cu > 0) { R(-1, -1, 1, 1, P.contorno); R(w, -1, 1, 1, P.contorno); }       // comisuras arriba (sonrisa)
  if (cu < 0) { R(-1, h + 1, 1, 1, P.contorno); R(w, h + 1, 1, 1, P.contorno); } // comisuras abajo
}

function bocaIlustrada(ctx, spec, B) {
  const P = spec.paleta, m = spec.boca;
  const W = m.ancho * (1 + 0.35 * B.ancho) * (B.redondo > 0.5 ? 0.75 : 1);
  const H = Math.max(0, B.abre) * m.ancho * 0.55;
  const cu = -B.curva * m.ancho * 0.14, x0 = m.x - W / 2, x1 = m.x + W / 2, y = m.y + (B.ladeo || 0) * 0;
  ctx.lineCap = "round"; ctx.lineJoin = "round";
  ctx.strokeStyle = P.contorno; ctx.lineWidth = Math.max(1.5, m.ancho * 0.06);
  if (H < m.ancho * 0.05) {
    ctx.beginPath(); ctx.moveTo(x0, y + cu); ctx.quadraticCurveTo(m.x, y - cu * 0.6, x1, y + cu); ctx.stroke();
    return;
  }
  ctx.beginPath();
  ctx.moveTo(x0, y + cu);
  ctx.bezierCurveTo(x0 + W * 0.25, y - H * 0.25, x1 - W * 0.25, y - H * 0.25, x1, y + cu);
  ctx.bezierCurveTo(x1 - W * 0.15, y + H * 1.1, x0 + W * 0.15, y + H * 1.1, x0, y + cu);
  ctx.closePath();
  ctx.fillStyle = P.interior; ctx.fill();
  ctx.save(); ctx.clip();
  if (B.dientes > 0.5) { ctx.fillStyle = P.dientes; ctx.fillRect(x0, y - H, W, H * 0.6); }
  if (H > m.ancho * 0.3) { ctx.fillStyle = P.lengua; ctx.beginPath(); ctx.ellipse(m.x, y + H * 0.85, W * 0.3, H * 0.35, 0, 0, Math.PI * 2); ctx.fill(); }
  ctx.restore();
  ctx.stroke();
}

function ojo(ctx, spec, o, est, src, pixel) {
  const b = pixel ? (spec.bloque || 4) : 1, P = spec.paleta, E = est.ojos;
  const x0 = o.x - o.ancho / 2, y0 = o.y - o.alto / 2;
  const ab = E.abre;
  if (ab < 0.35) {                               // cerrado: una línea
    const yl = pixel ? Math.round((o.y + o.alto * 0.15) / b) * b : o.y + o.alto * 0.15;
    if (pixel) rect(ctx, x0, yl, o.ancho, b, P.contorno);
    else { ctx.strokeStyle = P.contorno; ctx.lineWidth = Math.max(1.5, o.alto * 0.25); ctx.beginPath(); ctx.moveTo(x0, yl); ctx.quadraticCurveTo(o.x, yl + o.alto * 0.3, x0 + o.ancho, yl); ctx.stroke(); }
    return;
  }
  // abierto: el ojo real (copiado de la imagen), desplazado por la mirada (en pixel art, 1 bloque como máximo)
  const mx = E.mirada ? E.mirada[0] : 0, my = E.mirada ? E.mirada[1] : 0;
  const mueve = !pixel || o.ancho / b >= 3;      // ojos de 1-2 bloques: no se corre la pupila
  let dx = !mueve ? 0 : pixel ? Math.round(mx * 0.75) * b : mx * o.ancho * 0.12, dy = !mueve ? 0 : pixel ? Math.round(my * 0.6) * b : my * o.alto * 0.12;
  if (src.img) {
    ctx.save();
    ctx.beginPath(); ctx.rect(x0, y0, o.ancho, o.alto); ctx.clip();
    if (dx || dy) { ctx.fillStyle = P.blanco_ojo; ctx.fillRect(x0, y0, o.ancho, o.alto); }
    ctx.drawImage(src.img, x0, y0, o.ancho, o.alto, x0 + dx, y0 + dy, o.ancho, o.alto);
    ctx.restore();
  }
  if (ab < 0.8) {                                // medio cerrado: párpado de piel arriba
    const hp = pixel ? Math.max(b, Math.round(o.alto * (1 - ab) / b) * b) : o.alto * (1 - ab);
    rect(ctx, x0, y0, o.ancho, hp, P.piel);
    rect(ctx, x0, y0 + hp - (pixel ? b : 1.5), o.ancho, pixel ? b : 1.5, P.contorno);
  } else if (ab > 1.12 && pixel && mueve) {      // muy abierto (ojos de 3+ bloques): un bloque de blanco arriba
    rect(ctx, x0, y0 - b, o.ancho, b, P.blanco_ojo);
    rect(ctx, x0, y0 - 2 * b, o.ancho, b, P.contorno);
  }
}

function ceja(ctx, spec, c, est, src, pixel) {
  const b = pixel ? (spec.bloque || 4) : 1, P = spec.paleta, C = est.cejas;
  const cara = spec.cara || [0, 0, 0, 0], cxCara = (cara[0] + cara[2]) / 2;
  const paso = pixel ? b : Math.max(2, (c.alto || 6) * 0.6);
  const subir = pixel ? -Math.round(C.alto * 1.2) * b : -C.alto * paso * 1.6;
  const interior = (spec.cejas.length > 1 ? (c.x < cxCara ? 1 : -1) : (spec.frente || 1));   // hacia dónde queda el lado interior
  const dInt = pixel ? -Math.round(C.angulo) * b : -C.angulo * paso * 1.2;
  const x0 = c.x - c.ancho / 2, y0 = c.y - c.alto / 2, mitad = c.ancho / 2;
  const partes = [[x0, mitad, interior < 0 ? dInt : 0], [x0 + mitad, c.ancho - mitad, interior > 0 ? dInt : 0]];
  if (c.codigo) {                                // sin ceja en el dibujo: se dibuja una con el color de ceja
    if (Math.abs(C.alto) < 0.05 && Math.abs(C.angulo) < 0.05) return;
    for (const [px, pw, d] of partes) rect(ctx, px, y0 + subir + d, pw, pixel ? b : c.alto, P.ceja || P.contorno);
    return;
  }
  if (!src.img) return;
  for (const [px, pw, d] of partes) ctx.drawImage(src.img, px, y0, pw, c.alto, px, y0 + subir + d, pw, c.alto);
}

function rubor(ctx, spec, r, pixel) {
  const b = pixel ? (spec.bloque || 4) : 1, P = spec.paleta;
  ctx.save();
  ctx.globalAlpha *= clamp(r, 0, 1) * (pixel ? 0.75 : 0.35);
  for (const o of spec.ojos || []) {
    const y = o.y + o.alto / 2 + (pixel ? b : o.alto * 0.9);
    if (pixel) rect(ctx, Math.round((o.x - b) / b) * b, Math.round(y / b) * b, 2 * b, b, P.rubor);
    else { ctx.fillStyle = P.rubor; ctx.beginPath(); ctx.ellipse(o.x, y + o.alto, o.ancho * 0.55, o.alto * 0.6, 0, 0, Math.PI * 2); ctx.fill(); }
  }
  ctx.restore();
}

// ------------------------------------------------------------------ foto: deformación con malla
/** Triángulo de la imagen s0-s1-s2 dibujado en d0-d1-d2 (afín). */
function tri(ctx, img, s0, s1, s2, d0, d1, d2) {
  const [x0, y0] = s0, [x1, y1] = s1, [x2, y2] = s2, [u0, v0] = d0, [u1, v1] = d1, [u2, v2] = d2;
  const den = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0);
  if (Math.abs(den) < 1e-9) return;
  const a = ((u1 - u0) * (y2 - y0) - (u2 - u0) * (y1 - y0)) / den;
  const c = ((u2 - u0) * (x1 - x0) - (u1 - u0) * (x2 - x0)) / den;
  const bb = ((v1 - v0) * (y2 - y0) - (v2 - v0) * (y1 - y0)) / den;
  const d = ((v2 - v0) * (x1 - x0) - (v1 - v0) * (x2 - x0)) / den;
  const e = u0 - a * x0 - c * y0, f = v0 - bb * x0 - d * y0;
  const cx = (u0 + u1 + u2) / 3, cy = (v0 + v1 + v2) / 3, ex = (p) => [p[0] + Math.sign(p[0] - cx) * 0.6, p[1] + Math.sign(p[1] - cy) * 0.6];
  const q0 = ex(d0), q1 = ex(d1), q2 = ex(d2);
  ctx.save();
  ctx.beginPath(); ctx.moveTo(q0[0], q0[1]); ctx.lineTo(q1[0], q1[1]); ctx.lineTo(q2[0], q2[1]); ctx.closePath(); ctx.clip();
  ctx.transform(a, bb, c, d, e, f);
  const sx = Math.floor(Math.min(x0, x1, x2)) - 2, sy = Math.floor(Math.min(y0, y1, y2)) - 2;
  const sw = Math.ceil(Math.max(x0, x1, x2)) + 2 - sx, sh = Math.ceil(Math.max(y0, y1, y2)) + 2 - sy;
  const W = img.width, H = img.height;
  const ax = clamp(sx, 0, W), ay = clamp(sy, 0, H), aw = clamp(sx + sw, 0, W) - ax, ah = clamp(sy + sh, 0, H) - ay;
  if (aw > 0 && ah > 0) ctx.drawImage(img, ax, ay, aw, ah, ax, ay, aw, ah);
  ctx.restore();
}

/** Malla cols×rows: pos(i, j) → [x, y] en la imagen; campo(x, y) → [dx, dy]. */
function malla(ctx, img, cols, rows, pos, campo) {
  const S = [], D = [];
  for (let j = 0; j <= rows; j++) for (let i = 0; i <= cols; i++) {
    const p = pos(i, j), d = campo(p[0], p[1], i, j);
    S.push(p); D.push([p[0] + d[0], p[1] + d[1]]);
  }
  const id = (i, j) => j * (cols + 1) + i;
  for (let j = 0; j < rows; j++) for (let i = 0; i < cols; i++) {
    const a = id(i, j), b = id(i + 1, j), c = id(i, j + 1), d = id(i + 1, j + 1);
    tri(ctx, img, S[a], S[b], S[d], D[a], D[b], D[d]);
    tri(ctx, img, S[a], S[d], S[c], D[a], D[d], D[c]);
  }
}

/** Curva por la que se abre la boca: el borde interior del labio de ABAJO (los dientes de arriba quedan con el
 *  labio superior, como en la realidad); en una boca cerrada coincide con la línea media. */
function lineaLabios(m) {
  const pts = (m.labio_inf || []).map((p) => [p[0], p[1]]).sort((a, b) => a[0] - b[0]);
  if (!pts.length) return () => m.y;
  return (x) => {
    if (x <= pts[0][0]) return pts[0][1];
    for (let i = 0; i + 1 < pts.length; i++) if (x <= pts[i + 1][0]) {
      const u = (x - pts[i][0]) / Math.max(1e-6, pts[i + 1][0] - pts[i][0]);
      return pts[i][1] + (pts[i + 1][1] - pts[i][1]) * u;
    }
    return pts[pts.length - 1][1];
  };
}

/** ¿La foto ya tiene la boca abierta (dientes visibles)? → no se dibujan dientes de arriba. */
function bocaAbiertaEnFoto(m, mw) {
  const s = m.labio_sup || [], i = m.labio_inf || [];
  if (!s.length || s.length !== i.length) return false;
  const k = s.length >> 1;
  return i[k][1] - s[k][1] > mw * 0.06;
}

function dibujarFoto(ctx, spec, est, src) {
  const img = src.img;
  if (!img) return;
  const P = spec.paleta, B = est.boca;
  for (let i = 0; i < (spec.cejas || []).length; i++) cejaFoto(ctx, img, spec, spec.cejas[i], est.cejas, i);
  for (const o of spec.ojos || []) ojoFoto(ctx, img, spec, o, est.ojos);
  if (est.ojos.rubor > 0.02) rubor(ctx, spec, est.ojos.rubor, false);
  // ---- boca
  const m = spec.boca, [c1, c2] = m.comisuras || [[m.x - m.ancho / 2, m.y], [m.x + m.ancho / 2, m.y]];
  const mw = Math.max(4, Math.hypot(c2[0] - c1[0], c2[1] - c1[1])), cx = (c1[0] + c2[0]) / 2;
  const yl = lineaLabios(m);
  const nariz = m.nariz ? m.nariz[1] : m.y - mw * 0.45, menton = m.menton ? m.menton[1] : m.y + mw * 0.75;
  const ytop = nariz + (yl(cx) - nariz) * 0.15, ybot = menton + (menton - yl(cx)) * 0.9;
  const xa = Math.min(c1[0], c2[0]) - mw * 0.5, xb = Math.max(c1[0], c2[0]) + mw * 0.5;
  const sxw = (1 + 0.2 * B.ancho) * (B.redondo > 0.5 ? 0.85 : 1);
  const d = Math.max(0, B.abre) * mw * 0.3, du = d * 0.2, dd = d * 0.8;
  const yaAbierta = bocaAbiertaEnFoto(m, mw);
  const semi = mw / 2;
  const forma = (x) => { const u = (x - cx) / (semi * sxw); return Math.pow(Math.max(0, 1 - u * u), 0.6); };
  const mand = (x) => 1 - suave((Math.abs(x - cx) - semi * 0.9) / (xb - cx - semi * 0.9));
  const banda = (y) => 1 - suave(Math.abs(y - yl(cx)) / (mw * 0.55));
  const curva = (x) => Math.exp(-Math.pow((Math.abs(x - cx) - semi) / (semi * 0.35), 2));
  const horiz = (x, y) => (x - cx) * (sxw - 1) * banda(y) * (1 - suave((Math.abs(x - cx) - semi) / (semi * 0.6)));
  const subeComis = (x, y) => -B.curva * mw * 0.08 * curva(x) * banda(y);
  const campoSup = (x, y) => {
    const v = suave((y - ytop) / Math.max(1, yl(x) - ytop));
    return [horiz(x, y), -du * forma(x) * v + subeComis(x, y)];
  };
  const campoInf = (x, y) => {
    const y0 = yl(x), mid = y0 + (menton - y0) * 0.5;
    const v = clamp((y - y0) / Math.max(1, mid - y0), 0, 1);
    const caida = y > menton ? 1 - suave((y - menton) / Math.max(1, ybot - menton)) : 1;
    return [horiz(x, y), dd * (forma(x) * (1 - v) + mand(x) * v) * caida + subeComis(x, y)];
  };
  const cols = 16, fs = 6, fi = 9;
  const X = (i) => xa + (xb - xa) * i / cols;
  // interior (primero): entre el labio de arriba y el de abajo ya desplazados
  if (d > 0.6) {
    const arriba = [], abajo = [];
    for (let i = 0; i <= 24; i++) {
      const x = c1[0] + (c2[0] - c1[0]) * i / 24, y = yl(x);
      const s = campoSup(x, y), q = campoInf(x, y);
      arriba.push([x + s[0], y + s[1]]); abajo.push([x + q[0], y + q[1]]);
    }
    ctx.save();
    ctx.beginPath(); arriba.forEach((p, i) => (i ? ctx.lineTo(p[0], p[1]) : ctx.moveTo(p[0], p[1])));
    for (let i = abajo.length - 1; i >= 0; i--) ctx.lineTo(abajo[i][0], abajo[i][1]);
    ctx.closePath(); ctx.fillStyle = P.interior; ctx.fill(); ctx.clip();
    const top = Math.min(...arriba.map((p) => p[1]));
    if (B.dientes > 0.2 && !yaAbierta) { ctx.fillStyle = P.dientes; ctx.globalAlpha *= 0.92; ctx.fillRect(xa, top - 2, xb - xa, Math.min(d * 0.4, mw * 0.13) + 2); ctx.globalAlpha /= 0.92; }
    if (d > mw * 0.16) { ctx.fillStyle = P.lengua; ctx.beginPath(); ctx.ellipse(cx, yl(cx) + dd * 0.95, mw * 0.28, d * 0.3, 0, 0, Math.PI * 2); ctx.fill(); }
    ctx.restore();
  }
  if (d > 0.3 || Math.abs(B.ancho) > 0.02 || Math.abs(B.curva) > 0.02) {
    malla(ctx, img, cols, fs, (i, j) => { const x = X(i); return [x, ytop + (yl(x) - ytop) * j / fs]; }, campoSup);
    malla(ctx, img, cols, fi, (i, j) => { const x = X(i); return [x, yl(x) + (ybot - yl(x)) * j / fi]; }, campoInf);
  }
}

function ojoFoto(ctx, img, spec, o, E) {
  const sup = o.parpado_sup, inf = o.parpado_inf, P = spec.paleta;
  // mirada: el iris se corre dentro del ojo (malla recortada al contorno del ojo)
  const mx = E.mirada ? E.mirada[0] : 0, my = E.mirada ? E.mirada[1] : 0;
  if (sup && inf && (Math.abs(mx) > 0.05 || Math.abs(my) > 0.05) && E.abre > 0.5) {
    const r = o.r || o.ancho * 0.2, [ix, iy] = o.iris || [o.x, o.y];
    ctx.save();
    ctx.beginPath(); sup.forEach((p, i) => (i ? ctx.lineTo(p[0], p[1]) : ctx.moveTo(p[0], p[1])));
    for (let i = inf.length - 1; i >= 0; i--) ctx.lineTo(inf[i][0], inf[i][1]);
    ctx.closePath(); ctx.clip();
    const x0 = o.x - o.ancho * 0.75, y0 = o.y - o.alto * 1.2, w = o.ancho * 1.5, h = o.alto * 2.4;
    malla(ctx, img, 8, 6, (i, j) => [x0 + w * i / 8, y0 + h * j / 6], (x, y) => {
      const g = Math.exp(-((x - ix) ** 2 + (y - iy) ** 2) / (2 * (r * 1.4) ** 2));
      return [mx * r * 0.55 * g, my * r * 0.35 * g];
    });
    ctx.restore();
  }
  // párpado
  const ab = Math.min(1, E.abre);
  if (!sup || !inf || ab > 0.97) return;
  const lid = sup.map((p, i) => [p[0] + (inf[i][0] - p[0]) * (1 - ab), p[1] + (inf[i][1] - p[1]) * (1 - ab) + 0.5]);
  ctx.save();
  ctx.beginPath();
  sup.forEach((p, i) => { const q = [p[0], p[1] - o.alto * 0.25]; i ? ctx.lineTo(q[0], q[1]) : ctx.moveTo(q[0], q[1]); });
  for (let i = lid.length - 1; i >= 0; i--) ctx.lineTo(lid[i][0], lid[i][1]);
  ctx.closePath();
  const g = ctx.createLinearGradient(0, o.y - o.alto, 0, o.y + o.alto);
  g.addColorStop(0, P.piel); g.addColorStop(1, P.sombra || P.piel);
  ctx.fillStyle = g; ctx.fill();
  ctx.strokeStyle = "rgba(40,24,20,0.85)"; ctx.lineWidth = Math.max(1, o.alto * 0.18);
  ctx.beginPath(); lid.forEach((p, i) => (i ? ctx.lineTo(p[0], p[1]) : ctx.moveTo(p[0], p[1]))); ctx.stroke();
  ctx.restore();
}

function cejaFoto(ctx, img, spec, c, C, k) {
  if (Math.abs(C.alto) < 0.03 && Math.abs(C.angulo) < 0.03) return;
  const ojos = spec.ojos || [], o = ojos[k] || ojos[0];
  const dist = o ? Math.max(4, o.y - c.y) : c.alto * 2;
  const cara = spec.cara || [0, 0, 0, 0], cxc = (cara[0] + cara[2]) / 2;
  const interiorX = Math.abs(c.x - c.ancho / 2 - cxc) < Math.abs(c.x + c.ancho / 2 - cxc) ? c.x - c.ancho / 2 : c.x + c.ancho / 2;
  const x0 = c.x - c.ancho, y0 = c.y - dist * 1.1, w = c.ancho * 2, h = dist * 2.0;
  malla(ctx, img, 10, 8, (i, j) => [x0 + w * i / 10, y0 + h * j / 8], (x, y) => {
    const gx = Math.exp(-(((x - c.x) / (c.ancho * 0.62)) ** 4)), gy = Math.exp(-(((y - c.y) / (dist * 0.6)) ** 2));
    const lado = 1 - Math.min(1, Math.abs(x - interiorX) / c.ancho);   // 1 en el extremo interior
    return [0, (-C.alto * dist * 0.35 - C.angulo * dist * 0.25 * lado) * gx * gy];
  });
}
