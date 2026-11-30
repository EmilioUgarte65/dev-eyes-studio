// Actor "firma": dibuja trazos vectoriales ordenados (de videostudio/animacion/firma.py o de un SVG) trazo a
// trazo, con grosor variable, velocidad natural (frena en las curvas), pausas de pluma y brillo en la punta.
import { parsearD } from "../core/ruta.js";
import { ease } from "../core/ease.js";

export const tipo = "firma";

export async function cargar(params, recursos) {
  let src = params.trazos;
  if (typeof src === "string") src = await recursos.json(src);
  let trazos, ancho, alto;
  if (src && src.trazos) { trazos = src.trazos; ancho = src.ancho; alto = src.alto; }
  else if (Array.isArray(src)) trazos = src;
  else if (params.svg) {
    const ds = Array.isArray(params.svg) ? params.svg : [params.svg];
    trazos = ds.flatMap((d) => parsearD(d)).map((s) => s.map(([x, y]) => [x, y, params.grosor_svg ?? 6]));
  } else trazos = [];
  trazos = trazos.filter((s) => s.length > 1);
  if (!ancho) {
    let x1 = 0, y1 = 0;
    for (const s of trazos) for (const q of s) { x1 = Math.max(x1, q[0]); y1 = Math.max(y1, q[1]); }
    ancho = x1 + 10; alto = y1 + 10;
  }
  const k = (params.ancho || ancho) / ancho;
  // costo de tiempo por segmento: largo × (1 + curvatura) si velocidad_variable
  const vv = params.velocidad_variable !== false;
  const segs = []; // [trazo, i, costo_acumulado_al_final]
  let costo = 0;
  const pausa = params.pausa ?? 0.12;
  const inicios = [];
  let largoTotal = 0;
  trazos.forEach((s, ti) => {
    inicios.push(costo);
    for (let i = 1; i < s.length; i++) {
      const L = Math.hypot(s[i][0] - s[i - 1][0], s[i][1] - s[i - 1][1]) * k;
      largoTotal += L;
      let curv = 0;
      if (vv && i > 1) {
        const a1 = Math.atan2(s[i - 1][1] - s[i - 2][1], s[i - 1][0] - s[i - 2][0]), a2 = Math.atan2(s[i][1] - s[i - 1][1], s[i][0] - s[i - 1][0]);
        let da = Math.abs(a2 - a1); if (da > Math.PI) da = 2 * Math.PI - da;
        curv = Math.min(3, da * 2.2);
      }
      costo += L * (1 + curv);
      segs.push([ti, i, costo]);
    }
    costo += pausa * 900; // la pausa se expresa en "px de costo" (se reescala a la duración total)
  });
  const dur = params.dur ?? Math.max(0.8, Math.min(6, largoTotal / 1400 + trazos.length * pausa));
  return { trazos, k, segs, costo: Math.max(1, costo), ancho: ancho * k, alto: alto * k, dur, inicios };
}

export function limites(t, e) { return { x: 0, y: 0, w: e.datos.ancho, h: e.datos.alto }; }

/** Progreso 0..1 del costo acumulado en t. */
function avance(t, e) {
  const p = e.params, d = e.datos;
  const ini = p.inicio ?? e.actor.t_in ?? 0;
  const u = (t - ini) / d.dur;
  return u <= 0 ? 0 : u >= 1 ? 1 : ease(p.ease || "lineal", u);
}

// ---------------------------------------------------------------- mano o lápiz visible (estilo pizarrón)
// params.mano: true | "mano" (mano con marcador) | "lapiz" | "marcador". Sigue la punta del trazo; entre trazos
// se queda donde terminó el anterior y al acabar sale por abajo a la derecha (0,5 s). Determinista por t.
function puntaEn(e, d, objetivo) {
  let prev = 0, ult = null;
  for (const [ti, i, c] of d.segs) {
    const s = d.trazos[ti], a = s[i - 1], b = s[i];
    if (c <= objetivo) { prev = c; ult = [b[0] * d.k, b[1] * d.k]; continue; }
    const f = Math.max(0, Math.min(1, (objetivo - prev) / Math.max(1e-6, c - prev)));
    return [(a[0] + (b[0] - a[0]) * f) * d.k, (a[1] + (b[1] - a[1]) * f) * d.k];
  }
  return ult;
}

function dibujarMano(ctx, t, e, punta, terminado) {
  const p = e.params, d = e.datos;
  const ini = p.inicio ?? e.actor.t_in ?? 0, fin = ini + d.dur;
  let q = punta || puntaEn(e, d, Math.min(d.costo, Math.max(0, (Math.min(t, fin) - ini) / d.dur) * d.costo));
  if (!q || t < ini - 0.4) return;
  const tam = p.tamano_mano ?? Math.max(90, Math.min(d.ancho, d.alto) * 0.34);
  let sale = 0;
  if (terminado) { sale = Math.min(1, (t - fin) / 0.5); if (sale >= 1) return; }
  if (t < ini) sale = Math.min(1, (ini - t) / 0.4);   // entra desde abajo a la derecha
  const x = q[0] + sale * sale * tam * 2.2, y = q[1] + sale * sale * tam * 2.6;
  const tipo = p.mano === true ? "mano" : p.mano;
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(-0.55 + 0.04 * Math.sin(t * 9));         // leve vaivén al escribir
  const L = tam * 1.05, gr = tam * 0.16;
  // lápiz / marcador: punta en (0,0), cuerpo hacia abajo-derecha
  ctx.lineJoin = "round";
  if (tipo === "lapiz") {
    ctx.fillStyle = "#F4C542"; ctx.fillRect(-gr / 2, gr * 1.2, gr, L);
    ctx.fillStyle = "#E9B48A"; ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(gr / 2, gr * 1.2); ctx.lineTo(-gr / 2, gr * 1.2); ctx.closePath(); ctx.fill();
    ctx.fillStyle = "#333"; ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(gr * 0.18, gr * 0.4); ctx.lineTo(-gr * 0.18, gr * 0.4); ctx.closePath(); ctx.fill();
    ctx.fillStyle = "#E57373"; ctx.fillRect(-gr / 2, gr * 1.2 + L, gr, gr * 0.8);
  } else {
    ctx.fillStyle = p.color || "#1B1B2F"; ctx.fillRect(-gr * 0.25, 0, gr * 0.5, gr * 0.6);
    ctx.fillStyle = "#F5F5F5"; ctx.strokeStyle = "#555"; ctx.lineWidth = Math.max(1, gr * 0.08);
    ctx.beginPath(); ctx.rect(-gr * 0.55, gr * 0.6, gr * 1.1, L); ctx.fill(); ctx.stroke();
    ctx.fillStyle = p.color || "#1B1B2F"; ctx.fillRect(-gr * 0.55, gr * 0.6 + L * 0.82, gr * 1.1, L * 0.18);
  }
  if (tipo !== "lapiz_solo" && tipo !== "marcador_solo") {   // mano que lo sostiene (caricatura plana)
    const piel = p.color_piel || "#F2C29B", borde = "#B9805A";
    ctx.fillStyle = piel; ctx.strokeStyle = borde; ctx.lineWidth = Math.max(1.5, tam * 0.025);
    ctx.beginPath(); ctx.ellipse(gr * 1.3, L * 0.86, tam * 0.27, tam * 0.33, -0.25, 0, Math.PI * 2); ctx.fill(); ctx.stroke();   // palma
    for (let k = 0; k < 3; k++) {   // dedos sobre el lápiz
      ctx.beginPath(); ctx.ellipse(-gr * 0.2 + k * gr * 0.2, L * 0.55 + k * tam * 0.1, tam * 0.12, tam * 0.07, -0.2, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
    }
    ctx.beginPath(); ctx.ellipse(gr * 1.0, L * 0.52, tam * 0.07, tam * 0.15, 0.5, 0, Math.PI * 2); ctx.fill(); ctx.stroke();   // pulgar
    ctx.fillStyle = p.color_manga || "#3D5A99";
    const my = L * 0.86;
    ctx.beginPath(); ctx.moveTo(gr * 1.3 + tam * 0.12, my + tam * 0.22); ctx.lineTo(gr * 1.3 + tam * 0.75, my + tam * 1.5);
    ctx.lineTo(gr * 1.3 + tam * 0.1, my + tam * 1.7); ctx.lineTo(gr * 1.3 - tam * 0.3, my + tam * 0.35); ctx.closePath(); ctx.fill();   // manga
  }
  ctx.restore();
}

export function dibujar(ctx, t, e) {
  const p = e.params, d = e.datos;
  const objetivo = avance(t, e) * d.costo;
  if (objetivo <= 0) { if (p.mano) dibujarMano(ctx, t, e, null, false); return; }
  const g = p.grosor ?? 1, col = p.color || "#101828";
  ctx.lineCap = "round"; ctx.lineJoin = "round"; ctx.strokeStyle = col;
  // tipo de pluma (aditivo): fuente (defecto, presión del trazo) | marcador (grosor parejo) | lapiz | gis | pincel
  const pl = p.pluma || "fuente";
  const anchoDe = (a, b) => {
    const w = ((a[2] ?? 4) + (b[2] ?? 4)) * 0.5;
    if (pl === "marcador") return Math.max(0.6, (p.grosor_marcador ?? 6) * d.k * g);
    if (pl === "lapiz" || pl === "gis") return Math.max(0.5, Math.min(w, 5) * 0.6 * d.k * g);
    if (pl === "pincel") return Math.max(0.6, Math.pow(w, 1.35) * 0.6 * d.k * g);
    return Math.max(0.6, w * d.k * g);
  };
  if (pl === "lapiz" || pl === "gis") ctx.globalAlpha *= pl === "gis" ? 0.8 : 0.85;
  if (Array.isArray(p.degradado) && p.degradado.length > 1 && ctx.createLinearGradient) {   // tinta metálica
    const gr = ctx.createLinearGradient(0, 0, d.ancho, d.alto);
    p.degradado.forEach((c, i) => gr.addColorStop(i / (p.degradado.length - 1), c));
    ctx.strokeStyle = gr;
  }
  let punta = null, ancho = 0;
  let prev = 0;
  for (const [ti, i, c] of d.segs) {
    const s = d.trazos[ti];
    const a = s[i - 1], b = s[i];
    if (c <= objetivo) {
      ctx.lineWidth = anchoDe(a, b);
      ctx.beginPath(); ctx.moveTo(a[0] * d.k, a[1] * d.k); ctx.lineTo(b[0] * d.k, b[1] * d.k); ctx.stroke();
      if (pl === "lapiz" || pl === "gis") {   // grano: una segunda pasada fina y corrida
        const o = ctx.lineWidth * 0.45;
        ctx.save(); ctx.globalAlpha *= 0.5; ctx.lineWidth *= 0.5;
        ctx.beginPath(); ctx.moveTo(a[0] * d.k + o, a[1] * d.k - o); ctx.lineTo(b[0] * d.k + o, b[1] * d.k - o); ctx.stroke(); ctx.restore();
      }
      prev = c;
      continue;
    }
    // segmento parcial (la pluma está aquí) — salvo que estemos en la pausa entre trazos
    const f = (objetivo - prev) / Math.max(1e-6, c - prev);
    if (f > 0 && f < 1 && i > 0) {
      const x = a[0] + (b[0] - a[0]) * f, y = a[1] + (b[1] - a[1]) * f;
      ancho = anchoDe(a, a);
      ctx.lineWidth = ancho;
      ctx.beginPath(); ctx.moveTo(a[0] * d.k, a[1] * d.k); ctx.lineTo(x * d.k, y * d.k); ctx.stroke();
      punta = [x * d.k, y * d.k];
    }
    break;
  }
  if (p.mano) dibujarMano(ctx, t, e, punta, objetivo >= d.costo);
  if (punta && p.brillo !== false) {
    const r = Math.max(10, ancho * 4) * (p.tamano_brillo ?? 1);
    ctx.save();
    ctx.globalCompositeOperation = "lighter";
    const cb = p.color_brillo || "#FFE9A8";
    const gr = ctx.createRadialGradient(punta[0], punta[1], 0, punta[0], punta[1], r);
    gr.addColorStop(0, "rgba(255,255,255,0.95)"); gr.addColorStop(0.25, cb); gr.addColorStop(1, "rgba(255,200,80,0)");
    ctx.fillStyle = gr; ctx.beginPath(); ctx.arc(punta[0], punta[1], r, 0, Math.PI * 2); ctx.fill();
    // chispitas deterministas alrededor de la punta
    const R = e.azar(Math.floor(t * 30));
    ctx.fillStyle = "#FFF6D0";
    for (let n = 0; n < 5; n++) {
      const an = R() * Math.PI * 2, rr = r * (0.4 + R() * 0.9), sz = 1 + R() * 2.5;
      ctx.fillRect(punta[0] + Math.cos(an) * rr, punta[1] + Math.sin(an) * rr, sz, sz);
    }
    ctx.restore();
  }
}
