// Arnés de Node para las pruebas de caras: node caras_node.mjs <orden> <args JSON>
//   blips {texto, cps, inicio}            → visemasBlips (para comparar con Python)
//   parpadeo {semilla, ts}                → apertura de los ojos en cada t
//   tablas {}                             → FORMAS y EXPRESIONES (para comparar con Python)
//   escena {archivo, ts, ids}             → estado facial de los actores cara en cada t (sin dibujar)
import { readFileSync } from "node:fs";
import { pathToFileURL, fileURLToPath } from "node:url";
import path from "node:path";

const aqui = path.dirname(fileURLToPath(import.meta.url));
const anim = path.resolve(aqui, "../../../app/static/anim");
const imp = (r) => import(pathToFileURL(path.join(anim, r)).href);
const V = await imp("caras/visemas.js");
const X = await imp("caras/expresiones.js");
const [, , orden, argsJ] = process.argv;
const a = JSON.parse(argsJ || "{}");
let out;
if (orden === "blips") out = V.visemasBlips(a.texto, a.cps, a.inicio);
else if (orden === "parpadeo") out = a.ts.map((t) => V.aperturaEn(t, a.semilla));
else if (orden === "tablas") out = { formas: V.FORMAS, expresiones: X.EXPRESIONES, alias: X.ALIAS };
else if (orden === "escena") {
  const { cargarEscena } = await imp("core/motor.js");
  const { rng, hash32 } = await imp("core/azar.js");
  const json = JSON.parse(readFileSync(a.archivo, "utf8"));
  const base = { entorno: "node", url: (s) => (typeof s === "string" && /^[a-z]:[\\/]/i.test(s) ? pathToFileURL(s).href : s), imagen: async (s) => ({ width: 200, height: 100, src: s }),
    json: async (s) => (typeof s === "object" ? s : JSON.parse(readFileSync(json.recursos?.[s] ?? s, "utf8"))),
    texto: async (s) => readFileSync(s, "utf8"), binario: async () => new ArrayBuffer(0), fuente: async () => {} };
  const rec = { ...base, paraActor: (sem) => ({ ...base, azar: (n = 0) => rng(hash32(sem, n)), gl: () => null }) };
  const esc = await cargarEscena(json, { recursos: rec, actores: pathToFileURL(path.join(anim, "actores") + "/") });
  const mod = await imp("actores/cara.js");
  out = { errores: esc.errores, t: {} };
  for (const t of a.ts) {
    out.t[t] = {};
    for (const act of esc.actores) {
      if (act.def.tipo !== "cara" || (a.ids && !a.ids.includes(act.def.id)) || act.error) continue;
      const e = esc._estadoActor(act, t);
      const s = mod.estadoEn(t, e);
      out.t[t][act.def.id] = { visema: s.visema, abre: +s.boca.abre.toFixed(3), curva: +s.boca.curva.toFixed(3),
        ojos: +s.ojos.abre.toFixed(3), mirada: s.ojos.mirada.map((v) => +v.toFixed(3)), cejas: +s.cejas.alto.toFixed(3) };
    }
  }
}
process.stdout.write(JSON.stringify(out));
