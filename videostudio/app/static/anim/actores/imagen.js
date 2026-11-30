// Actor "imagen" (y "sprite"): PNG/JPG, con hoja de sprites opcional {columnas, filas, cuadros, fps, bucle, inicio}.
export const tipo = "imagen";

export async function cargar(params, recursos) {
  const img = await recursos.imagen(params.src);
  const h = params.hoja || null;
  const cols = h ? h.columnas || 1 : 1, filas = h ? h.filas || 1 : 1;
  const cw = img.width / cols, ch = img.height / filas;
  let w = params.ancho, alto = params.alto;
  if (w && !alto) alto = (w * ch) / cw;
  else if (alto && !w) w = (alto * cw) / ch;
  else if (!w && !alto) { w = cw; alto = ch; }
  return { img, cw, ch, cols, w, h: alto, n: h ? h.cuadros || cols * filas : 1 };
}

export function limites(t, e) { return { x: 0, y: 0, w: e.datos.w, h: e.datos.h }; }

export function cuadroEn(t, e) {
  const h = e.params.hoja, d = e.datos;
  if (!h || d.n <= 1) return 0;
  const f = Math.floor(Math.max(0, e.t_local) * (h.fps || 12) + 1e-6) + (h.inicio || 0);
  return h.bucle === false ? Math.min(d.n - 1, f) : ((f % d.n) + d.n) % d.n;
}

export function dibujar(ctx, t, e) {
  const d = e.datos, p = e.params;
  if (p.pixelado) ctx.imageSmoothingEnabled = false;
  else { ctx.imageSmoothingEnabled = true; ctx.imageSmoothingQuality = "high"; }
  if (p.espejo) { ctx.translate(d.w, 0); ctx.scale(-1, 1); }
  const f = cuadroEn(t, e);
  const sx = (f % d.cols) * d.cw, sy = Math.floor(f / d.cols) * d.ch;
  ctx.drawImage(d.img, sx, sy, d.cw, d.ch, 0, 0, d.w, d.h);
}
