// Actor "silueta": personaje de relleno (cuando falta la imagen del personaje). Cabeza + cuerpo redondeados con
// su inicial, respiración suave y "habla" (rebote) en los tramos indicados. Pivote en los pies.
//
// params: alto (400), color ("#4A5A7A"), borde ("#FFFFFF"), nombre ("?"), hablar [[t0, t1], …] (s de escena),
//         saltos [t, …] (s de escena: salta 0.5 s)
export const tipo = "silueta";

export function cargar(params) { const a = params.alto || 400; return { a, w: a * 0.52 }; }
export function limites(t, e) { return { x: 0, y: 0, w: e.datos.w, h: e.datos.a }; }
export function pivoteDefecto() { return [0.5, 1]; }

export function dibujar(ctx, t, e) {
  const { a, w } = e.datos, p = e.params;
  const hablando = (p.hablar || []).some(([t0, t1]) => t >= t0 && t < t1);
  let dy = Math.sin(t * 2.4) * a * 0.008;
  if (hablando) dy += -Math.abs(Math.sin(t * 11)) * a * 0.02;
  for (const ts of p.saltos || []) { const u = (t - ts) / 0.5; if (u >= 0 && u < 1) dy -= Math.sin(Math.PI * u) * a * 0.25; }
  ctx.translate(0, dy);
  const col = p.color || "#4A5A7A";
  ctx.fillStyle = col; ctx.strokeStyle = p.borde || "rgba(255,255,255,0.85)"; ctx.lineWidth = Math.max(3, a / 80);
  // cuerpo
  const cw = w * 0.9, ch = a * 0.62, cx = (w - cw) / 2, cy = a - ch;
  ctx.beginPath();
  ctx.moveTo(cx, a); ctx.lineTo(cx, cy + cw * 0.45); ctx.quadraticCurveTo(cx, cy, cx + cw / 2, cy);
  ctx.quadraticCurveTo(cx + cw, cy, cx + cw, cy + cw * 0.45); ctx.lineTo(cx + cw, a); ctx.closePath();
  ctx.fill(); ctx.stroke();
  // cabeza
  const r = w * 0.36, hy = cy - r * 0.92;
  ctx.beginPath(); ctx.arc(w / 2, hy, r, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
  // inicial
  ctx.fillStyle = p.borde || "rgba(255,255,255,0.9)";
  ctx.font = `bold ${Math.round(r * 1.1)}px "Segoe UI Black", "Segoe UI", sans-serif`;
  ctx.textAlign = "center"; ctx.textBaseline = "middle";
  ctx.fillText(String(p.nombre || "?").slice(0, 2), w / 2, hy + r * 0.05);
}
