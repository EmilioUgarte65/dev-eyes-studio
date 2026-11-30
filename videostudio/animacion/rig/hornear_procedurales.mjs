// Hornea las animaciones procedurales de anim/rig/nucleo.js en muestras por cuadro (las usa predeterminadas.py).
// Uso: node hornear_procedurales.mjs <rig.json> <nombre> <duracion> <fps> [op.json]  → JSON {pista: [valores]}
import { readFileSync } from "node:fs";
import { pathToFileURL, fileURLToPath } from "node:url";
import path from "node:path";

const aqui = path.dirname(fileURLToPath(import.meta.url));
const N = await import(pathToFileURL(path.resolve(aqui, "../../app/static/anim/rig/nucleo.js")).href);
const [rigArg, nombre, durArg, fpsArg, opArg] = process.argv.slice(2);
const R = N.prepararRig(JSON.parse(readFileSync(rigArg, "utf-8")));
const dur = +durArg, fps = +fpsArg, op = opArg ? JSON.parse(opArg) : {};
const n = Math.round(dur * fps) + 1, out = {};
const push = (k, v) => { (out[k] ||= []).push(Math.round(v * 10000) / 10000); };
for (let i = 0; i < n; i++) {
  const t = i / fps, pose = N.nuevaPose(R);
  N.animar(R, pose, nombre, t, op);
  R.huesos.forEach((b, j) => {
    push(b.nombre, pose.rot[j]);
    push(b.nombre + ".sl", pose.sl[j]); push(b.nombre + ".sa", pose.sa[j]);
  });
  push("dx", pose.dx / R.alto); push("dy", pose.dy / R.alto); push("giro", pose.giro || 0);
  push("ex", pose.ex); push("ey", pose.ey);
}
process.stdout.write(JSON.stringify(out));
