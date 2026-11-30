// Montaje de una cara sobre un personaje: lo usan el actor `cara` (adaptador) y el GANCHO de capas de cara de
// rig2d.js (cuando exista: ver docs/caras.md §5).
//
//   const c = await cargarCara(pc, recursos, rig?)   // pc = parámetros de cara (abajo)
//   c.estado(t, e)                                   // estado facial en t (boca, ojos, cejas)
//   c.dibujar(ctx, t, e, {M, k, w, espejo, img})     // ctx en el espacio LOCAL del actor rig2d (antes del espejo);
//                                                    // M = matriz posada del hueso de la cabeza (px del rig)
//   c.postura(R, pose, t)                            // capa de emoción sobre la pose (nucleo.js)
//   c.hueso                                          // hueso al que va pegada ("cabeza")
//
// pc (parámetros de cara, en el actor `cara` o en rig2d.params.cara):
//   cara        spec de-cara (objeto) | alias | ruta/URL del .cara.json (videostudio/animacion/caras)
//   visemas     [[t, visema], …]  (s de escena; X A E O U MBP FV C S)  ← lip-sync de voz o manual
//   hablar      [{texto, desde, cps}]  ← boca con los blips de un globo (mismo conteo que sonidos.py)
//   emocion     emoción base ("normal") · emociones [{desde, hasta, emocion, intensidad, fundido}]
//   mirada      [x, y] | [{t, x, y} | {t, a: "idActor"}] · mirada_viva (true)
//   parpadeo    true | false · parpadeo_cada (4 s) · ojos_cerrados [[t0, t1]]
//   amplitud_boca (1) · transicion (0.06 s) · postura (true: la emoción mueve la postura) · semilla
import { formato } from "../core/legado.js";
import { aperturaEn, formaEn, mezclarListas, miradaEn, visemasBlips } from "./visemas.js";
import { aplicarPostura, expresionEn } from "./expresiones.js";
import { dibujarCara } from "./dibujo.js";
import { hash32 } from "../core/azar.js";

export async function cargarCara(pc, recursos, rig = null) {
  let spec = pc.cara ?? pc.spec;
  if (typeof spec === "string") spec = await recursos.json(spec);
  if (!spec && rig && rig.id) {
    try { spec = await recursos.json(`/api/caras/rig/${encodeURIComponent(rig.id)}`); } catch { spec = null; }
  }
  if (!spec || formato(spec.formato) !== "de-cara") throw new Error("cara: falta la spec de-cara (params.cara)");
  let parche = null;
  if (spec.parche && spec.parche.png && recursos.entorno !== "node") {
    try { parche = await recursos.imagen(spec.parche.png); } catch { parche = null; }
  }
  const hablar = (pc.hablar || []).map((h) => visemasBlips(h.texto || "", h.cps ?? 16, h.desde ?? h.t ?? 0));
  const vis = mezclarListas(pc.visemas || [], ...hablar);
  const semilla = pc.semilla ?? hash32(spec.rig || "", (spec.boca && spec.boca.x) || 0, recursos.semilla ?? 1);
  const c = { spec, parche, vis, pc, semilla, hueso: pc.hueso || spec.hueso || "cabeza" };
  c.estado = (t, e, op) => estadoCara(c, t, e, op);
  c.dibujar = (ctx, t, e, info) => dibujarSobre(c, ctx, t, e, info);
  c.postura = (R, pose, t) => (pc.postura === false ? pose : aplicarPostura(R, pose, expresionEn(pc.emociones, t, pc.emocion).postura, t));
  return c;
}

/** Estado facial en t. op.objetivo(id, t) → [dx, dy] para mirar a otro actor. */
export function estadoCara(c, t, e = null, op = {}) {
  const pc = c.pc;
  const ex = expresionEn(pc.emociones, t, pc.emocion || "normal");
  const f = formaEn(c.vis, t, pc.transicion ?? 0.06);
  const amp = pc.amplitud_boca ?? 1;
  const habla = f.visema !== "X" || f.abre > 0.02;
  const ap = aperturaEn(t, c.semilla, { parpadeo: pc.parpadeo !== false, cada: pc.parpadeo_cada, cerrar: pc.ojos_cerrados });
  const mir = miradaEn(pc.mirada, t, c.semilla, { objetivo: op.objetivo, vivo: pc.mirada_viva !== false });
  return {
    visema: f.visema, habla,
    boca: { abre: Math.max(f.abre * amp, habla ? 0 : ex.boca.abre), ancho: f.ancho + ex.boca.ancho * (habla ? 0.5 : 1),
      redondo: f.redondo, dientes: f.dientes, presion: f.presion, labio_inf: f.labio_inf,
      curva: f.curva + ex.boca.curva, ladeo: habla ? 0 : ex.boca.ladeo },
    ojos: { abre: ex.ojos.abre * ap, apertura: ap, pupila: ex.ojos.pupila, rubor: ex.ojos.rubor,
      mirada: [Math.max(-1, Math.min(1, ex.ojos.mirada[0] + mir[0])), Math.max(-1, Math.min(1, ex.ojos.mirada[1] + mir[1]))] },
    cejas: { alto: ex.cejas.alto + (habla ? 0.15 * f.abre : 0), angulo: ex.cejas.angulo },
    postura: ex.postura,
  };
}

/** Objetivo de mirada: dirección (en px de la imagen, con espejo) desde el actor `yo` hacia el actor `id`. */
export function objetivoMirada(e, yo, espejo) {
  return (id, t) => {
    if (!e || !e.escena || !e.escena.transformDe) return [0, 0];
    const a = e.escena.transformDe(id, t), b = e.escena.transformDe(yo, t);
    if (!a || !b) return [0, 0];
    const ya = a.caja[1] + (a.caja[3] - a.caja[1]) * 0.15, yb = b.caja[1] + (b.caja[3] - b.caja[1]) * 0.15;
    const dx = a.x - b.x, dy = ya - yb, n = Math.hypot(dx, dy) || 1;
    return [(dx / n) * (espejo ? -1 : 1), (dy / n) * 0.6];
  };
}

function dibujarSobre(c, ctx, t, e, info) {
  const est = estadoCara(c, t, e, { objetivo: info.objetivo });
  ctx.save();
  if (info.espejo) { ctx.translate(info.w, 0); ctx.scale(-1, 1); }
  if (info.k && info.k !== 1) ctx.scale(info.k, info.k);
  if (info.M) ctx.transform(info.M[0], info.M[1], info.M[2], info.M[3], info.M[4], info.M[5]);
  dibujarCara(ctx, c.spec, est, { img: info.img, parche: c.parche });
  ctx.restore();
  return est;
}
