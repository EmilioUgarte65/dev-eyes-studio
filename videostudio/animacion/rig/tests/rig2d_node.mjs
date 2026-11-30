// Arnés de Node para el actor rig2d completo (vida, principios, pies, resortes, IK, 2.5D) sin navegador.
// Uso: node rig2d_node.mjs <spec.json>  → JSON por t.
// spec: {params: {...params del actor rig2d}, ts: [t…], mov: {x0, x1, t0, t1, y, escala} (traslación del actor),
//        pivote: [px, py] (opcional), id, escena: {bpm}}
// Salida por t: {t, rot{hueso}, z{hueso}, dy, ex, ey, suelas: [[X, Y] escena…], contacto, alturas, orden: [raíces],
//               aterrizajes: n, punto_mano_d: [x, y]}
import { readFileSync } from "node:fs";
import { pathToFileURL, fileURLToPath } from "node:url";
import path from "node:path";

const aqui = path.dirname(fileURLToPath(import.meta.url));
const st = path.resolve(aqui, "../../../app/static/anim");
const A = await import(pathToFileURL(path.join(st, "actores/rig2d.js")).href);
const N = await import(pathToFileURL(path.join(st, "rig/nucleo.js")).href);
const P = await import(pathToFileURL(path.join(st, "rig/pies.js")).href);
const spec = JSON.parse(readFileSync(process.argv[2], "utf-8"));
const recursos = {
  entorno: "node",
  url: (s) => s,
  json: async (s) => {
    if (/^\/api\/rig\/animaciones\//.test(s)) throw new Error("sin api");
    return JSON.parse(readFileSync(s, "utf-8"));
  },
  imagen: async () => ({ width: 1, height: 1 }),
};
const def = { id: spec.id || "a", t_in: 0, params: spec.params };
const datos = await A.cargar(spec.params, recursos, def);
def.pivote = spec.pivote || A.pivoteDefecto(datos, spec.params);
const mov = spec.mov || { x0: 0, x1: 0, t0: 0, t1: 1, y: 0, escala: 1 };
const tf = (t) => {
  const u = Math.min(1, Math.max(0, (t - mov.t0) / Math.max(1e-9, mov.t1 - mov.t0)));
  const x = mov.x0 + (mov.x1 - mov.x0) * u, s = mov.escala ?? 1;
  return { x, y: mov.y ?? 0, sx: s, sy: s, rot: 0, matriz: [s, 0, 0, s, x, mov.y ?? 0] };
};
const bpm = spec.escena && spec.escena.bpm;
const e = (t) => ({ datos, params: spec.params, actor: def, t_local: t, transformEn: tf,
  escena: { ancho: 1920, alto: 1080, ritmo: bpm ? { bpm } : null, beats: null, transformDe: () => null } });
const out = spec.ts.map((t) => {
  const est = e(t), pose = A.poseEn(t, est), R = datos.R, M = N.matrices(R, pose);
  const rot = {}, z = {};
  R.huesos.forEach((b, i) => { rot[b.nombre] = Math.round(pose.rot[i] * 1000) / 1000; z[b.nombre] = pose.z[i]; });
  const suelas = P.piernas(R).map((pp) => {
    const s = P.suela(R, M, pp), lx = s[0] * datos.k - def.pivote[0] * datos.w, ly = s[1] * datos.k - def.pivote[1] * datos.h;
    const m = tf(t).matriz;
    return [m[0] * lx + m[4], m[3] * ly + m[5]];
  });
  const orden = N.ordenGrupos(R, pose).map((g) => (g.raiz >= 0 ? R.huesos[g.raiz].nombre : "nucleo"));
  const ctxP = { pre: (tau) => A.poseEn(tau, e(tau), { sinPies: true, sinIK: true }), mundo: (tau, Q) => {
    const lx = Q[0] * datos.k - def.pivote[0] * datos.w, ly = Q[1] * datos.k - def.pivote[1] * datos.h, m = tf(tau).matriz;
    return [m[0] * lx + m[4], m[3] * ly + m[5]]; }, t_ini: 0 };
  const at = datos.cfgPies && datos.cfgPies.polvo ? P.aterrizajes(R, t, ctxP, datos.cfgPies, new Map()).filter((a) => a.fuerte).length : 0;
  return { t, rot, z, dx: pose.dx, dy: pose.dy, ex: pose.ex, ey: pose.ey, giroCabeza: pose.giroCabeza, suelas,
    contacto: pose._pies ? pose._pies.contacto : null, alturas: pose._pies ? pose._pies.alturas : null, orden,
    aterrizajes: at, accion: pose._vida ? pose._vida.accion : null, mirada: pose._vida ? pose._vida.mirada : null,
    punto_mano_d: A.punto("mano_d", t, est) };
});
process.stdout.write(JSON.stringify(out));
