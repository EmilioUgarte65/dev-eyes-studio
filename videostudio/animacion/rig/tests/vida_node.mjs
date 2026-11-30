// Comprobaciones del runtime nuevo (5-oct) en Node; las lee test_vida.py. Uso: node vida_node.mjs <obrero rig.json> <dir animaciones>
import { readFileSync } from "node:fs";
import { pathToFileURL, fileURLToPath } from "node:url";
import path from "node:path";

const aqui = path.dirname(fileURLToPath(import.meta.url));
const st = path.resolve(aqui, "../../../app/static/anim");
const imp = (f) => import(pathToFileURL(path.join(st, f)).href);
const N = await imp("rig/nucleo.js"), A = await imp("actores/rig2d.js"), P = await imp("rig/pies.js");
const Pr = await imp("rig/principios.js"), S = await imp("rig/secundaria.js"), V = await imp("rig/vida.js");
const [rigArg, animDir] = process.argv.slice(2);
const rigJ = JSON.parse(readFileSync(rigArg, "utf-8"));
const R = N.prepararRig(rigJ);
const out = {};
const rec = { entorno: "node", url: (s) => s, imagen: async () => ({ width: 1, height: 1 }),
  json: async (s) => { if (/^\/api\//.test(s)) throw new Error("sin api"); return JSON.parse(readFileSync(s, "utf-8")); } };
async function actor(params, id = "a", mov = null) {
  const def = { id, t_in: 0, params };
  const d = await A.cargar({ animaciones_dir: animDir, ...params }, rec, def);
  def.pivote = A.pivoteDefecto(d, params);
  const tf = (t) => { const x = mov ? mov(t) : 0; return { x, y: 600, sx: 1, sy: 1, rot: 0, matriz: [1, 0, 0, 1, x, 600] }; };
  const e = (t) => ({ datos: d, params: { animaciones_dir: animDir, ...params }, actor: def, t_local: t, transformEn: tf, escena: { ancho: 1920, alto: 1080, beats: null } });
  return { d, e, def };
}

// 1) IK de dos huesos: alcanza el objetivo y respeta el lado de la flexión
{
  const res = [];
  for (const fl of [1, -1, "rodilla"]) {
    const pose = N.nuevaPose(R), i = R.idx.get("pierna_d");
    let M = N.matrices(R, pose);
    const tob = N.puntoHueso(R, M, i, "fin"), obj = [tob[0] + 40, tob[1] - 120];
    N.ik2(R, pose, i, obj, { flexion: fl });
    M = N.matrices(R, pose);
    const f = N.puntoHueso(R, M, i, "fin"), S0 = N.puntoHueso(R, M, R.idx.get("muslo_d"), "inicio"), K = N.puntoHueso(R, M, i, "inicio");
    const cruz = (obj[0] - S0[0]) * (K[1] - S0[1]) - (obj[1] - S0[1]) * (K[0] - S0[0]);
    res.push({ flexion: fl, error: Math.hypot(f[0] - obj[0], f[1] - obj[1]), lado: Math.sign(cruz), rodilla_x: K[0] - S0[0] });
  }
  out.ik2 = res;
}

// 2) Pies plantados: al caminar con el actor avanzando a la velocidad de la zancada, el pie apoyado no se desliza
{
  const v = 710 * 300 / R.alto;  // px de escena por s (zancada del clip "caminar" a alto 300)
  const { d, e } = await actor({ rig: rigJ, textura: "x.png", alto: 300, animacion: "caminar", usar_sprites: false }, "camina", (t) => v * t);
  let maxDesliz = 0, apoyos = 0, quietos = 0;
  let prev = null;
  for (let j = 0; j < 90; j++) {
    const t = 0.3 + j / 60, pose = A.poseEn(t, e(t)), M = N.matrices(R, pose);
    const k = d.k, piv = e(t).actor.pivote;
    const W = P.piernas(R).map((pp) => { const s = P.suela(R, M, pp); return s[0] * k - piv[0] * d.w + v * t; });
    const c = pose._pies.contacto;
    if (prev) c.forEach((ok, q) => { if (ok && prev.c[q]) { apoyos++; const dd = Math.abs(W[q] - prev.W[q]); maxDesliz = Math.max(maxDesliz, dd); if (dd < 0.5) quietos++; } });
    prev = { c, W };
  }
  // sin plantar: el mismo pie "apoyado" (el más bajo) se desliza
  const { d: d2, e: e2 } = await actor({ rig: rigJ, textura: "x.png", alto: 300, animacion: "caminar", usar_sprites: false, pies: false }, "camina2", (t) => v * t);
  let quietos0 = 0, n0 = 0, prev2 = null;
  for (let j = 0; j < 90; j++) {
    const t = 0.3 + j / 60, M = N.matrices(R, A.poseEn(t, e2(t))), piv = e2(t).actor.pivote;
    const Sg = P.piernas(R).map((pp) => P.suela(R, M, pp)), q = Sg[0][1] > Sg[1][1] ? 0 : 1;
    const W = Sg.map((s) => s[0] * d2.k - piv[0] * d2.w + v * t);
    if (prev2 && prev2.q === q) { n0++; if (Math.abs(W[q] - prev2.W[q]) < 0.5) quietos0++; }
    prev2 = { q, W };
  }
  const desliz0 = n0 ? quietos0 / n0 : 0;
  out.pies = { maxDesliz, apoyos, quietos, quietos_sin_plantar: desliz0 };
}

// 3) Determinismo: el mismo t da la misma pose aunque se pida en otro orden (vida, principios, resortes)
{
  const p = { rig: rigJ, textura: "x.png", alto: 300, animacion: "saltar", usar_sprites: false, personalidad: "energico",
    resortes: ["mano_i", "mano_d"], viento: { fuerza: 1 }, vida: { beat: 1 } };
  const a = await actor(p, "det1"), b = await actor(p, "det1");
  const ts = [0.1, 0.9, 2.3, 1.7, 0.4];
  const fa = ts.map((t) => Array.from(A.poseEn(t, a.e(t)).rot));
  const fb = ts.slice().reverse().map((t) => Array.from(A.poseEn(t, b.e(t)).rot)).reverse();
  let dif = 0;
  fa.forEach((x, i) => x.forEach((v, j) => { dif = Math.max(dif, Math.abs(v - fb[i][j])); }));
  out.determinismo = dif;
}

// 4) Principios: anticipación (antes de despegar baja más que sin principios) y squash al aterrizar
{
  const base = { rig: rigJ, textura: "x.png", alto: 300, animacion: "saltar", usar_sprites: false, vida: false, pies: false };
  const a = await actor({ ...base, principios: false }, "p0"), b = await actor({ ...base, personalidad: "caricatura" }, "p1");
  let dy0 = 0, dy1 = 0, ey1 = 9;
  for (let j = 0; j < 30; j++) { const t = 0.15 + j * 0.01; dy0 = Math.max(dy0, A.poseEn(t, a.e(t)).dy); dy1 = Math.max(dy1, A.poseEn(t, b.e(t)).dy); }
  for (let j = 0; j < 40; j++) { const t = 1.1 + j * 0.01; ey1 = Math.min(ey1, A.poseEn(t, b.e(t)).ey); }
  out.principios = { agache_sin: dy0, agache_con: dy1, ey_min_aterrizaje: ey1 };
}

// 5) Vida: el idle cambia de acción con la semilla (determinista) y respira
{
  const a = await actor({ rig: rigJ, textura: "x.png", alto: 300, animacion: "idle", usar_sprites: false }, "vivo");
  const acciones = new Set();
  for (let t = 0; t < 30; t += 0.5) acciones.add(A.poseEn(t, a.e(t))._vida.accion);
  const it = R.idx.get("torso");
  const s = [0, 0.9, 1.8, 2.7].map((t) => A.poseEn(t, a.e(t)).sa[it]);
  out.vida = { acciones: [...acciones], torso_sa: s };
  // mirada a un punto a la derecha y arriba: la cabeza gira hacia allá
  const m = await actor({ rig: rigJ, textura: "x.png", alto: 300, animacion: "idle", usar_sprites: false, vida: { idle: false, respiracion: 0 }, mirar: [900, 100] }, "mira");
  const m0 = await actor({ rig: rigJ, textura: "x.png", alto: 300, animacion: "idle", usar_sprites: false, vida: { idle: false, respiracion: 0 } }, "mira0");
  const ic = R.idx.get("cabeza");
  out.vida.mirada = A.poseEn(1, m.e(1)).rot[ic] - A.poseEn(1, m0.e(1)).rot[ic];
  out.vida.mirada_dir = A.poseEn(1, m.e(1))._vida.mirada;
}

// 6) Eje Z: cruzar_brazos lleva el brazo de atrás por delante del cuerpo a mitad del clip
{
  const a = await actor({ rig: rigJ, textura: "x.png", alto: 300, animacion: "cruzar_brazos", usar_sprites: false, vida: false, principios: false }, "z");
  out.z = [0.05, 0.6].map((t) => N.ordenGrupos(R, A.poseEn(t, a.e(t))).map((g) => (g.raiz >= 0 ? R.huesos[g.raiz].nombre : "nucleo")));
}

// 7) Resortes: simular hacia adelante o saltar directo da lo mismo; con viento la mano se desvía
{
  const p = { rig: rigJ, textura: "x.png", alto: 300, animacion: "idle", usar_sprites: false, vida: false, resortes: ["mano_d"], viento: { fuerza: 2, rafagas: 0 } };
  const a = await actor(p, "r1"), b = await actor(p, "r1");
  for (let t = 0; t < 2; t += 0.1) A.poseEn(t, a.e(t));
  const im = R.idx.get("mano_d");
  const x = A.poseEn(2, a.e(2)).rot[im], y = A.poseEn(2, b.e(2)).rot[im];
  const c = await actor({ ...p, resortes: false }, "r2");
  out.resortes = { dif: Math.abs(x - y), desvio: Math.abs(x - A.poseEn(2, c.e(2)).rot[im]) };
}

// 8) Transición: empatar elige la fase del clip que entra más parecida a la pose del que sale
{
  const a = await actor({ rig: rigJ, textura: "x.png", alto: 300, usar_sprites: false, animacion: [{ animacion: "caminar", hasta: 1.0 }, { animacion: "correr", desde: 1.0 }] }, "emp");
  const e = a.d.entradas.find((x) => x.clip && x.clip.id === "correr");
  out.empatar = { fase: e.fase, empatada: !!e._empatada };
}

// 9) Reacción con retraso: N empieza "caer" cuando M da el golpe del martillo (+0,1-0,3 s)
{
  const m = await actor({ rig: rigJ, textura: "x.png", alto: 300, usar_sprites: false, animacion: [{ animacion: "golpear_martillo", desde: 0.5 }] }, "M");
  const n = await actor({ rig: rigJ, textura: "x.png", alto: 300, usar_sprites: false, animacion: [{ animacion: "idle" }, { animacion: "caer", reaccion: { actor: "M", evento: "golpe" } }] }, "N");
  A.poseEn(0.1, n.e(0.1));
  const ev = A.eventosClip(m.d, m.e(0).params, 0, 5);
  out.reaccion = { golpe: ev.find((x) => x.nombre === "golpe")?.t, inicio: n.d.entradas[1].desde };
}

// 10) punto(): la mano en coords locales, y transformHueso
{
  const a = await actor({ rig: rigJ, textura: "x.png", alto: 300, animacion: "saludar", usar_sprites: false }, "pt");
  out.punto = { mano: A.punto("mano_d", 1, a.e(1)), pies: A.punto("pies", 1, a.e(1)), tf: A.transformHueso("mano_d", 1, a.e(1)), w: a.d.w, h: a.d.h };
}
process.stdout.write(JSON.stringify(out));
