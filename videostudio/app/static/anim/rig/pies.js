// Contacto con el suelo para personajes rig2d:
//   - pies plantados (foot locking): mientras un pie está apoyado se queda FIJO en el mundo aunque el actor se
//     desplace (keyframes de x) o el clip lo deslice; la pierna se resuelve con IK de dos huesos (rodilla hacia
//     adelante) y el pie conserva su ángulo; la cadera baja si el pie quedaría fuera de alcance;
//   - ajuste al terreno: `suelo` (altura fija, polilínea o el techo de otro actor) → cada pie sobre su altura y la
//     cadera a la del pie más bajo (escaleras, rampas, plataformas);
//   - sombra de contacto suave que se achica y aclara al despegar;
//   - polvo al aterrizar (y opcionalmente en cada paso).
// Todo es función pura de t: el estado (desde cuándo está apoyado un pie) se RECALCULA mirando hacia atrás en una
// rejilla fija de tiempo (60 Hz) con memoria; saltar a cualquier t da el mismo resultado.
import { ik2, matrices, puntoHueso } from "./nucleo.js";
import { mapaHuesos, vistaDe } from "./clips.js";
import { hash01 } from "./vida.js";

export const PASO = 1 / 60;
const clamp = (v, a, b) => (v < a ? a : v > b ? b : v);
const suave = (u) => (u <= 0 ? 0 : u >= 1 ? 1 : u * u * (3 - 2 * u));

/** Cadenas de las piernas: [{lado, muslo, pierna, pie}] (índices). */
export function piernas(R) {
  if (R._piernas) return R._piernas;
  const m = mapaHuesos(R), out = [];
  for (const s of ["_i", "_d"]) {
    const a = m.get("muslo" + s), b = m.get("pierna" + s), c = m.get("pie" + s);
    if (a !== undefined && b !== undefined && R.huesos[b].padre === a) out.push({ lado: s, muslo: a, pierna: b, pie: c ?? -1 });
  }
  return (R._piernas = out);
}

/** Suelas en la pose de reposo (cacheado): el "piso" propio de cada pie. */
export function suelasReposo(R) {
  if (R._suelas0) return R._suelas0;
  const M = matrices(R, { rot: new Float32Array(R.huesos.length), sl: new Float32Array(R.huesos.length).fill(1),
    sa: new Float32Array(R.huesos.length).fill(1), dx: 0, dy: 0, ex: 1, ey: 1, giro: 0 });
  return (R._suelas0 = piernas(R).map((p) => suela(R, M, p)));
}

/** Punto de apoyo (suela) de una pierna posada, coords del rig: el más bajo de tobillo y punta. */
export function suela(R, M, p) {
  const tob = puntoHueso(R, M, p.pierna, "fin");
  if (p.pie < 0) return tob;
  const pun = puntoHueso(R, M, p.pie, "fin");
  return [(tob[0] + pun[0]) / 2, Math.max(tob[1], pun[1])];
}

/**
 * params.pies: true (por defecto en humanoides con piernas) | false | {plantar=true, tolerancia=0.018 (fracción
 * del alto), max_bloqueo=1.2 s}; params.suelo: número (y de la ESCENA) | [[x, y], …] polilínea en px de escena |
 * {actor: id} (techo de su caja) | {y, puntos}. params.sombra: true | false | {opacidad=0.32, ancho=1, color};
 * params.polvo: true | false | {color, cantidad=12, pasos=false}.
 */
export function configPies(params = {}, R) {
  const pp = params.pies;
  const hay = R.tipo === "humanoide" && piernas(R).length > 0;
  const o = { activo: hay && pp !== false, plantar: true, tolerancia: 0.02, max_altura: 0.09, max_vel: 0.5, max_bloqueo: 1.2,
    ...(pp && typeof pp === "object" ? pp : {}) };
  const so = params.sombra;
  o.sombra = so === false ? null : { opacidad: 0.32, ancho: 1, color: "#000", ...(so && typeof so === "object" ? so : {}) };
  if (so === undefined && !hay) o.sombra = null;
  const po = params.polvo;
  o.polvo = po === false || !hay ? null : { color: "#cdbb9c", cantidad: 12, pasos: false, ...(po && typeof po === "object" ? po : {}) };
  o.suelo = params.suelo ?? null;
  o.frontal = vistaDe(R) === "frente";
  return o;
}

/** Altura del suelo en x (px de escena) o null. spec: número | [[x,y]…] | {y} | {puntos} | {actor} (con escena). */
export function alturaSuelo(spec, x, escena, t) {
  if (spec == null) return null;
  if (typeof spec === "number") return spec;
  const pts = Array.isArray(spec) ? spec : spec.puntos;
  if (pts && pts.length) {
    if (x <= pts[0][0]) return pts[0][1];
    for (let i = 1; i < pts.length; i++) {
      if (x <= pts[i][0]) {
        const [x0, y0] = pts[i - 1], [x1, y1] = pts[i];
        if (spec.escalones) return x - x0 < x1 - x ? y0 : y1;
        return y0 + (y1 - y0) * (x - x0) / Math.max(1e-9, x1 - x0);
      }
    }
    return pts[pts.length - 1][1];
  }
  if (typeof spec.y === "number") return spec.y;
  if (spec.actor && escena && escena.transformDe) {
    const q = escena.transformDe(spec.actor, t);
    if (q && q.caja && x >= q.caja[0] - 1 && x <= q.caja[2] + 1) return q.caja[1] + (spec.desfase || 0);
    return spec.fuera ?? null;
  }
  return null;
}

/**
 * Estado de contacto en la rejilla. ctx: {pre(τ) → pose sin pies, mundo(τ, [x,y]) → escena}. Memo en `memo`.
 * Devuelve por pierna {c: apoyado?, s: suela rig, w: suela escena}.
 */
function contactoEn(R, j, ctx, cfg, memo) {
  let v = memo.get(j);
  if (v) return v;
  const tau = j * PASO, pose = ctx.pre(tau), M = matrices(R, pose), tol = cfg.tolerancia * R.alto, S0 = suelasReposo(R);
  // apoyado = el pie más bajo (o casi) y cerca de su altura de reposo; en el aire (salto) ninguno lo está
  const ss = piernas(R).map((p) => suela(R, M, p)), hs = ss.map((s, k) => S0[k][1] - s[1]);
  const hmin = Math.min(...hs);
  // y casi quieto EN EL MUNDO (un pie que todavía avanza al bajar no se planta: evita saltos al soltarlo)
  const Mp = matrices(R, ctx.pre(tau - PASO)), escala = Math.hypot(...ctx.mundo(tau, [1, 0]).map((x, i) => x - ctx.mundo(tau, [0, 0])[i])) || 1;
  v = ss.map((s, k) => {
    const w = ctx.mundo(tau, s), w0 = ctx.mundo(tau - PASO, suela(R, Mp, piernas(R)[k]));
    const vel = Math.abs(w[0] - w0[0]) / PASO / escala / R.alto;  // altos por segundo
    return { c: hs[k] - hmin <= tol && hs[k] <= cfg.max_altura * R.alto && vel < cfg.max_vel, s, w, h: hs[k], vel };
  });
  if (memo.size > 6000) memo.clear();
  memo.set(j, v);
  return v;
}

/**
 * Planta los pies en la pose (modifica `pose`). ctx: {pre, mundo, rig(t, P) → coords del rig, escena, t_ini}.
 * Devuelve {alturas: [px del rig sobre el suelo por pierna], contacto: [bool], suelo_local_y (rig) | null}.
 */
export function plantarPies(R, pose, t, ctx, cfg, memo) {
  const P = piernas(R), info = { alturas: P.map(() => 0), contacto: P.map(() => false), suelo: null };
  if (!cfg || !cfg.activo || !P.length) return info;
  const S0 = suelasReposo(R), gy = R.ancla[1];
  const j0 = Math.round(t / PASO), jmin = Math.ceil((ctx.t_ini ?? -1e9) / PASO);
  const ahora = contactoEn(R, j0, ctx, cfg, memo);
  let M = matrices(R, pose);
  const maxAtras = Math.round(cfg.max_bloqueo / PASO);
  // 1) objetivo de cada suela: x (fija en el mundo mientras está apoyada) e y (su piso)
  const obj = P.map((p, k) => {
    const s = suela(R, M, p);
    const o = { x: s[0], y: s[1], fijo: false, w: 0 };
    if (!ahora[k].c || !cfg.plantar) return o;
    info.contacto[k] = true;
    let js = j0;
    for (let n = 1; n <= maxAtras && js - 1 >= jmin; n++) { if (!contactoEn(R, js - 1, ctx, cfg, memo)[k].c) break; js--; }
    let je = j0;
    for (let n = 1; n <= 18; n++) { if (!contactoEn(R, je + 1, ctx, cfg, memo)[k].c) break; je++; }
    const loc = ctx.rig(t, contactoEn(R, js, ctx, cfg, memo)[k].w);  // dónde se apoyó (escena → rig de ahora)
    // entra y sale suave (sin saltos al apoyar ni al despegar)
    let w = Math.min(je - j0 >= 18 ? 1 : suave((je - j0) / 8), suave((j0 - js + 1) / 3));
    // si el cuerpo se aleja demasiado del pie (deslizarse en idle), se suelta en vez de estirar la pierna
    const wy = w;
    w *= 1 - suave((Math.abs(loc[0] - s[0]) / R.alto - 0.12) / 0.08);
    o.x = s[0] + (loc[0] - s[0]) * w;
    o.y = s[1] + (S0[k][1] - s[1]) * wy;  // apoyada: a su piso (el clip puede dejarla flotando)
    o.fijo = true; o.w = w;
    return o;
  });
  // 2) terreno: altura del suelo bajo cada pie; la cadera baja/sube a la del pie más bajo
  let dyCad = 0;
  if (cfg.suelo != null && ctx.escena) {
    const off = P.map((p, k) => {
      const W = ctx.mundo(t, [obj[k].x, S0[k][1]]);
      const Y = alturaSuelo(cfg.suelo, W[0], ctx.escena, t);
      return Y == null ? null : ctx.rig(t, [W[0], Y])[1] - S0[k][1];  // + = el suelo está más abajo que el reposo
    });
    const vals = off.filter((v) => v != null);
    if (vals.length) {
      dyCad = Math.max(...vals);
      P.forEach((p, k) => { obj[k].off = off[k] ?? dyCad; if (obj[k].fijo) obj[k].y += obj[k].off; });
      info.suelo = gy + dyCad;
    }
  }
  if (dyCad) { pose.dy += dyCad; M = matrices(R, pose); }
  // 3) la cadera baja si una pierna apoyada no alcanza su objetivo
  let baja = 0;
  P.forEach((p, k) => {
    if (!obj[k].fijo) return;
    const s = suela(R, M, p), tob = puntoHueso(R, M, p.pierna, "fin"), H = puntoHueso(R, M, p.muslo, "inicio");
    const ax = obj[k].x + tob[0] - s[0], ay = obj[k].y + tob[1] - s[1];
    const L = 0.995 * (R.huesos[p.muslo].largo + R.huesos[p.pierna].largo), ddx = Math.abs(ax - H[0]);
    const need = ddx >= L ? 0.12 * R.alto : (ay - H[1]) - Math.sqrt(L * L - ddx * ddx);
    if (need > 0) baja = Math.max(baja, Math.min(need, 0.12 * R.alto));
  });
  if (baja > 0) { pose.dy += baja; M = matrices(R, pose); }
  // 4) IK de cada pierna (rodilla hacia adelante de perfil; de frente conserva su flexión) y pie con su ángulo
  P.forEach((p, k) => {
    const o = obj[k];
    if (!o.fijo && !o.off) return;
    const s = suela(R, M, p);
    // apoyada: a su objetivo; en el aire: sigue al cuerpo más el desnivel de su propio suelo
    const tx = o.fijo ? o.x : s[0], ty = o.fijo ? o.y : s[1] + (o.off - dyCad);
    if (Math.abs(tx - s[0]) < 0.05 && Math.abs(ty - s[1]) < 0.05) return;
    const tob = puntoHueso(R, M, p.pierna, "fin");
    ik2(R, pose, p.pierna, [tob[0] + tx - s[0], tob[1] + ty - s[1]], { flexion: cfg.frontal ? "auto" : "rodilla", mantener: p.pie });
    M = matrices(R, pose);
  });
  P.forEach((p, k) => { info.alturas[k] = Math.max(0, S0[k][1] + (obj[k].off ?? dyCad) - suela(R, M, p)[1]); });
  return info;
}

/** Aterrizajes recientes (para el polvo): [{t, pts: [[X, Y] escena…], fuerte}] en (t - ventana, t]. */
export function aterrizajes(R, t, ctx, cfg, memo, ventana = 0.75) {
  const out = [];
  if (!cfg || !cfg.polvo || !piernas(R).length) return out;
  const j0 = Math.round(t / PASO), jmin = Math.ceil((ctx.t_ini ?? -1e9) / PASO);
  const n = Math.round(ventana / PASO), aire = Math.round(0.14 / PASO);
  for (let j = j0; j > j0 - n && j - 1 >= jmin; j--) {
    const a = contactoEn(R, j, ctx, cfg, memo), b = contactoEn(R, j - 1, ctx, cfg, memo);
    const nuevos = a.map((x, k) => x.c && !b[k].c);
    if (!nuevos.some(Boolean)) continue;
    // ¿venía del aire (ningún pie apoyado un rato)?
    // ¿venía del aire (ningún pie apoyado un rato y los dos pies despegados de verdad)?
    let enAire = 0, hmax = 0;
    for (let i = 1; i <= 90 && j - i >= jmin; i++) {
      const c = contactoEn(R, j - i, ctx, cfg, memo);
      if (c.some((x) => x.c)) break;
      enAire++; hmax = Math.max(hmax, Math.min(...c.map((x) => x.h)));
    }
    const fuerte = enAire >= aire && hmax > 0.04 * R.alto;
    if (!fuerte && !cfg.polvo.pasos) continue;
    out.push({ t: j * PASO, pts: a.filter((x, k) => nuevos[k] || fuerte && x.c).map((x) => x.w), fuerte });
  }
  return out;
}

/** Dibuja el polvo en coordenadas de ESCENA (ctx ya en el mundo). escala = px de escena por px del rig. */
export function dibujarPolvo(ctx, t, lista, cfg, escala, alto, semilla = 0) {
  const pc = cfg.polvo;
  if (!pc) return;
  for (const ev of lista) {
    const a = t - ev.t, vida = ev.fuerte ? 0.7 : 0.45;
    if (a < 0 || a > vida) continue;
    const u = a / vida, N = Math.round((pc.cantidad || 12) * (ev.fuerte ? 1 : 0.5));
    for (const [X, Y] of ev.pts) {
      for (let i = 0; i < N; i++) {
        const h1 = hash01(semilla, ev.t.toFixed(3), X.toFixed(0), i), h2 = hash01(semilla, "b", ev.t.toFixed(3), i);
        const dir = (i % 2 ? 1 : -1) * (0.35 + 0.65 * h1);
        const dist = alto * escala * (ev.fuerte ? 0.16 : 0.08) * (1 - Math.pow(1 - u, 2.2)) * (0.5 + h2);
        const sube = alto * escala * 0.03 * Math.sin(Math.PI * Math.min(1, u * 1.2)) * (0.4 + h2);
        const r = alto * escala * (ev.fuerte ? 0.022 : 0.014) * (0.6 + 1.4 * u) * (0.6 + 0.8 * h1);
        ctx.globalAlpha = 0.5 * (1 - u) * (1 - u) * (0.6 + 0.4 * h2);
        ctx.fillStyle = pc.color || "#cdbb9c";
        ctx.beginPath();
        ctx.arc(X + dir * dist, Y - sube - r * 0.3, r, 0, Math.PI * 2);
        ctx.fill();
      }
    }
  }
  ctx.globalAlpha = 1;
}

/** Sombra de contacto (elipse suave) en coordenadas LOCALES del actor. */
export function dibujarSombra(ctx, cx, cy, rx, altura, alto, cfg) {
  const so = cfg.sombra;
  if (!so) return;
  const s = 1 / (1 + 3.2 * altura / alto);
  const r = rx * (so.ancho ?? 1) * (0.55 + 0.45 * s), ry = r * 0.2;
  if (r <= 0.5) return;
  ctx.save();
  ctx.translate(cx, cy);
  ctx.scale(1, ry / r);
  const g = ctx.createRadialGradient(0, 0, 0, 0, 0, r);
  const col = so.color || "#000", op = (so.opacidad ?? 0.32) * s * s;
  g.addColorStop(0, hexA(col, op)); g.addColorStop(0.6, hexA(col, op * 0.55)); g.addColorStop(1, hexA(col, 0));
  ctx.fillStyle = g;
  ctx.beginPath(); ctx.arc(0, 0, r, 0, Math.PI * 2); ctx.fill();
  ctx.restore();
}

function hexA(c, a) {
  const m = /^#?([0-9a-f]{6})$/i.exec(c);
  if (!m) return `rgba(0,0,0,${a})`;
  const n = parseInt(m[1], 16);
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${clamp(a, 0, 1).toFixed(4)})`;
}
