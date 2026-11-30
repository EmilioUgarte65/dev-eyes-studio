// Arnés de Node para comparar clips.js con clips.py: node clips_node.mjs <rig.json> <entradas.json> <t1,t2,...>
// entradas.json: [{clip: <ruta .anim.json> | objeto, desde, hasta, mezcla, mascara, modo, ...}] → JSON por t.
import { readFileSync } from "node:fs";
import { pathToFileURL, fileURLToPath } from "node:url";
import path from "node:path";

const aqui = path.dirname(fileURLToPath(import.meta.url));
const rig = path.resolve(aqui, "../../../app/static/anim/rig");
const N = await import(pathToFileURL(path.join(rig, "nucleo.js")).href);
const C = await import(pathToFileURL(path.join(rig, "clips.js")).href);
const [rigArg, entArg, tsArg, opArg] = process.argv.slice(2);
const R = N.prepararRig(JSON.parse(readFileSync(rigArg, "utf-8")));
const ent = JSON.parse(readFileSync(entArg, "utf-8")).map((e) => ({ ...e, clip: typeof e.clip === "string" ? JSON.parse(readFileSync(e.clip, "utf-8")) : e.clip }));
const op = opArg ? JSON.parse(opArg) : {};
const out = tsArg.split(",").map(Number).map((t) => {
  const pose = N.nuevaPose(R);
  C.evaluarEntradas(R, pose, ent, t, op);
  const rot = {};
  R.huesos.forEach((b, i) => { rot[b.nombre] = Math.round(pose.rot[i] * 1000) / 1000; });
  return { t, rot, dx: pose.dx, dy: pose.dy, giro: pose.giro, ex: pose.ex, ey: pose.ey };
});
process.stdout.write(JSON.stringify(out));
