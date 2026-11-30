// Arnés de Node para las pruebas del runtime (sin DOM): carga una escena con recursos falsos, "dibuja" con un
// contexto que registra las llamadas y devuelve, por cada t pedido, un hash del registro + el estado.
// Uso: node runtime_node.mjs <escena.json> <t1,t2,...>   → JSON en stdout
import { readFileSync } from "node:fs";
import { pathToFileURL, fileURLToPath } from "node:url";
import path from "node:path";
import { createHash } from "node:crypto";

const aqui = path.dirname(fileURLToPath(import.meta.url));
const anim = path.resolve(aqui, "../../app/static/anim");
const { cargarEscena } = await import(pathToFileURL(path.join(anim, "core/motor.js")).href);
const { rng, hash32 } = await import(pathToFileURL(path.join(anim, "core/azar.js")).href);

function ctxFalso(w, h) {
  const log = [];
  const r = (v) => (typeof v === "number" ? Math.round(v * 1000) / 1000 : v);
  const grad = { addColorStop: (...a) => log.push(["stop", ...a.map(r)]) };
  const props = {};
  const ctx = new Proxy({ canvas: { width: w, height: h } }, {
    get(o, k) {
      if (k in o) return o[k];
      if (k === "log") return log;
      if (k === "measureText") return (s) => ({ width: String(s).length * 10 });
      if (k === "createRadialGradient" || k === "createLinearGradient") return (...a) => { log.push([k, ...a.map(r)]); return grad; };
      if (k in props) return props[k];
      return (...a) => log.push([k, ...a.map(r)]);
    },
    set(o, k, v) { props[k] = v; log.push(["=" + String(k), r(v)]); return true; },
  });
  return ctx;
}

const recursosNode = (json) => {
  const base = {
    entorno: "node", url: (s) => s,
    imagen: async (s) => ({ width: 200, height: 100, src: s }),
    json: async (s) => (typeof s === "object" ? s : JSON.parse(readFileSync(json.recursos?.[s] ?? s, "utf8"))),
    texto: async (s) => readFileSync(s, "utf8"), binario: async () => new ArrayBuffer(0),
    fuente: async () => {}, lienzo: null,
  };
  return { ...base, paraActor: (sem, esc) => ({ ...base, azar: (n = 0) => rng(hash32(sem, n)), gl: () => null }) };
};

const [, , archivo, ts] = process.argv;
const json = JSON.parse(readFileSync(archivo, "utf8"));
const salida = [];
const orden = (ts || "0").split(",").map(Number);
const esc = await cargarEscena(json, { recursos: recursosNode(json), actores: pathToFileURL(path.join(anim, "actores") + "/") });
for (const t of orden) {
  const ctx = ctxFalso(json.ancho || 1920, json.alto || 1080);
  esc.dibujar(ctx, t);
  const h = createHash("sha256").update(JSON.stringify(ctx.log)).digest("hex").slice(0, 16);
  salida.push({ t, hash: h, llamadas: ctx.log.length, estado: esc.estado(t).map((e) => ({ id: e.id, x: +e.x.toFixed(3), y: +e.y.toFixed(3), rot: +e.rot.toFixed(3), op: +e.opacidad.toFixed(3), v: e.visible })) });
}
process.stdout.write(JSON.stringify({ errores: esc.errores, t: salida }));
