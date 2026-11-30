// Actor "cara": boca con lip-sync, ojos con parpadeo y mirada, cejas y expresiones (docs/caras.md).
//
// Dos modos:
//  1) SOBRE UN RIG (adaptador hasta que rig2d.js tenga el gancho de capas de cara):
//     {"tipo": "cara", "z": <z del rig + 0.5>, "params": {"sobre": "M", "rig_actor": <copia del actor rig2d M>,
//      "cara": "<ruta .cara.json>|{spec}", "visemas": [[t, v]…], "hablar": [{texto, desde, cps}], "emociones": […], …}}
//     Recalcula la pose del rig (rig2d.poseEn con los mismos params) y dibuja la cara en el hueso de la cabeza.
//     `videostudio.animacion.caras.escena.agregar_caras(esc)` lo arma solo (copia el actor y los diálogos).
//  2) FOTO O DIBUJO SUELTO: {"tipo": "cara", "params": {"src": "foto.jpg", "ancho": 600, "cara": …, "visemas": …}}
//     Dibuja la imagen y encima la cara (en fotos, deformando la boca real).
// Resto de params: los de montaje.js (visemas, hablar, emocion, emociones, mirada, parpadeo, amplitud_boca…).
import { cargarCara, objetivoMirada } from "../caras/montaje.js";
import { matrices } from "../rig/nucleo.js";

export const tipo = "cara";
export const usa3d = false;

export async function cargar(params, recursos) {
  const d = { entorno: recursos.entorno };
  if (params.sobre && params.rig_actor) {
    const ra = params.rig_actor;
    d.rigMod = await import("./rig2d.js");
    d.rig = await d.rigMod.cargar(ra.params || {}, recursos);
    d.ra = ra;
    d.piv = ra.pivote || (d.rigMod.pivoteDefecto ? d.rigMod.pivoteDefecto(d.rig, ra.params || {}) : null) || [0.5, 1];
    d.cara = await cargarCara(params, recursos, d.rig.R.rig);
    d.w = 0; d.h = 0;
  } else if (params.src) {
    d.img = await recursos.imagen(params.src);
    const iw = d.img.width || 1, ih = d.img.height || 1;
    d.k = params.ancho ? params.ancho / iw : params.alto ? params.alto / ih : 1;
    d.w = iw * d.k; d.h = ih * d.k;
    d.cara = await cargarCara(params, recursos, null);
  } else throw new Error("cara: falta params.sobre + rig_actor o params.src");
  return d;
}

export function limites(t, e) { return { x: 0, y: 0, w: e.datos.w, h: e.datos.h }; }

/** Estado facial en t (para el inspector y las pruebas). */
export function estadoEn(t, e) {
  const d = e.datos, p = e.params;
  const yo = p.sobre || e.actor.id, esp = p.sobre ? !!(d.ra.params || {}).espejo : !!p.espejo;
  return d.cara.estado(t, e, { objetivo: objetivoMirada(e, yo, esp) });
}

export function dibujar(ctx, t, e) {
  const d = e.datos, p = e.params;
  if (d.entorno === "node" || typeof ctx.drawImage !== "function") return;
  if (d.rig) {
    const q = e.escena.transformDe(p.sobre, t);
    if (!q || !q.visible) return;
    const ra = d.ra, rp = ra.params || {};
    const fe = { datos: d.rig, params: rp, actor: ra, t_local: t - (ra.t_in || 0), escena: e.escena,
      transformEn: (t2) => e.escena.transformDe(p.sobre, t2) };
    if (d.rigMod.spriteEn && d.rigMod.spriteEn(t, fe)) return;   // cuadro de sprite real: sin huesos, sin cara
    const pose = d.rigMod.poseEn(t, fe);
    const M = matrices(d.rig.R, pose), ic = d.rig.R.idx.get(d.cara.hueso);
    if (ic === undefined) return;
    ctx.save();
    e.mundo(ctx);
    const m = q.matriz;
    ctx.transform(m[0], m[1], m[2], m[3], m[4], m[5]);
    ctx.translate(-d.piv[0] * d.rig.w, -d.piv[1] * d.rig.h);
    ctx.globalAlpha = q.op ?? 1;
    d.cara.dibujar(ctx, t, e, { M: M[ic], k: d.rig.k, w: d.rig.w, espejo: !!rp.espejo, img: d.rig.img,
      objetivo: objetivoMirada(e, p.sobre, !!rp.espejo) });
    ctx.restore();
    return;
  }
  ctx.save();
  if (p.espejo) { ctx.translate(d.w, 0); ctx.scale(-1, 1); }
  ctx.scale(d.k, d.k);
  if (p.dibujar_imagen !== false) ctx.drawImage(d.img, 0, 0);
  d.cara.dibujar(ctx, t, e, { M: null, k: 1, w: 0, espejo: false, img: d.img, objetivo: objetivoMirada(e, e.actor.id, !!p.espejo) });
  ctx.restore();
}
