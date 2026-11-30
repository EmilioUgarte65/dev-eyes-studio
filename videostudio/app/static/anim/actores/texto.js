// Actor "texto": varias líneas, borde, sombra, alineación e interletra, con fuentes del sistema.
export const tipo = "texto";

const fontDe = (p) => `${p.italica ? "italic " : ""}${p.peso || "normal"} ${p.tamano || 120}px "${p.fuente || "Segoe UI Black"}", "Segoe UI", sans-serif`;

export async function cargar(params, recursos) {
  const p = params;
  if (recursos.fuente) await recursos.fuente(p.fuente || "Segoe UI Black", p.url_fuente, p.peso || "normal");
  const lineas = String(p.texto ?? "").split("\n");
  const tam = p.tamano || 120, inter = p.interletra || 0, lh = tam * (p.interlineado || 1.15);
  const cv = recursos.lienzo ? recursos.lienzo(8, 8) : null;
  const cx = cv ? cv.getContext("2d") : null;
  let asc = tam * 0.74, desc = tam * 0.2;
  const anchos = lineas.map((l, i) => {
    const n = [...l].length;
    if (cx) {
      cx.font = fontDe(p);
      const m = cx.measureText(l || " ");
      if (i === 0 && l.trim() && m.actualBoundingBoxAscent !== undefined) asc = m.actualBoundingBoxAscent;
      if (i === lineas.length - 1 && l.trim() && m.actualBoundingBoxDescent !== undefined) desc = Math.max(0, m.actualBoundingBoxDescent);
      return m.width + inter * Math.max(0, n - 1);
    }
    return n * tam * 0.6 + inter * Math.max(0, n - 1);
  });
  const borde = p.borde ?? Math.max(4, tam / 16);
  const m = borde;
  const w = Math.max(1, ...anchos) + 2 * m, h = (lineas.length - 1) * lh + asc + desc + 2 * m;
  return { lineas, anchos, lh, m, w, h, borde, asc };
}

export function limites(t, e) { return { x: 0, y: 0, w: e.datos.w, h: e.datos.h }; }

function linea(ctx, txt, x, y, inter, modo) {
  if (!inter) { modo === "s" ? ctx.strokeText(txt, x, y) : ctx.fillText(txt, x, y); return; }
  for (const ch of txt) {
    modo === "s" ? ctx.strokeText(ch, x, y) : ctx.fillText(ch, x, y);
    x += ctx.measureText(ch).width + inter;
  }
}

export function dibujar(ctx, t, e) {
  const p = e.params, d = e.datos;
  ctx.font = fontDe(p);
  ctx.textBaseline = "alphabetic";
  ctx.textAlign = "left";
  ctx.lineJoin = "round";
  const al = p.alineacion || "centro", inter = p.interletra || 0, maxw = Math.max(...d.anchos);
  const pos = d.lineas.map((l, i) => {
    const x = d.m + (al === "izquierda" ? 0 : al === "derecha" ? maxw - d.anchos[i] : (maxw - d.anchos[i]) / 2);
    return [x, d.m + d.asc + d.lh * i];
  });
  if (p.sombra !== false) {
    ctx.save();
    ctx.shadowColor = p.sombra_color || "rgba(0,0,0,0.75)";
    ctx.shadowBlur = (p.tamano || 120) * 0.12;
    ctx.shadowOffsetY = (p.tamano || 120) * 0.04;
    ctx.fillStyle = p.borde_color || "#0A0A14";
    d.lineas.forEach((l, i) => linea(ctx, l, pos[i][0], pos[i][1], inter, "f"));
    ctx.restore();
  }
  if (d.borde > 0) {
    ctx.strokeStyle = p.borde_color || "#0A0A14";
    ctx.lineWidth = d.borde * 2;
    d.lineas.forEach((l, i) => linea(ctx, l, pos[i][0], pos[i][1], inter, "s"));
  }
  ctx.fillStyle = p.color || "#FFFFFF";
  d.lineas.forEach((l, i) => linea(ctx, l, pos[i][0], pos[i][1], inter, "f"));
}
