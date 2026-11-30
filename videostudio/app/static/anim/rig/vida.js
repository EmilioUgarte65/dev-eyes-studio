// "Que se vea vivo": capa que se suma a cualquier animación de un personaje.
//   - respiración visible (torso que se ensancha y se alarga, hombros y cabeza que acompañan);
//   - idle inteligente: cuando el personaje está quieto elige, de forma DETERMINISTA (semilla del actor), pequeñas
//     acciones cada pocos segundos: cargar el peso en un pie, mirar a un lado o arriba, rascarse la cabeza, estirar
//     el cuello, acomodarse los hombros;
//   - mirada: la cabeza (y un poco el torso) gira hacia un objetivo (punto, actor o hueso de otro actor);
//     `direccionMirada` da al agente de caras hacia dónde deben ir los ojos (contacto visual);
//   - cabeza al beat: asiente con la música (beats de la escena o bpm).
// El parpadeo lo dibuja la capa de cara (anim/actores/cara.js). Todo es función pura de t.
import { beatEn, ik2, matrices, puntoHueso } from "./nucleo.js";
import { mapaHuesos, signos } from "./clips.js";

/** Hash entero determinista → [0, 1). */
export function hash01(...xs) {
  let h = 2166136261 >>> 0;
  for (const x of xs) {
    const s = String(x);
    for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619) >>> 0; }
    h ^= h >>> 13; h = Math.imul(h, 0x5bd1e995) >>> 0; h ^= h >>> 15;
  }
  return (h >>> 0) / 4294967296;
}

const clamp = (v, a, b) => (v < a ? a : v > b ? b : v);
const suave = (u) => (u <= 0 ? 0 : u >= 1 ? 1 : u * u * (3 - 2 * u));
const ACCIONES = ["nada", "peso", "mirar", "peso", "mirar_arriba", "rascarse", "hombros", "mirar", "peso", "cuello"];
// fotos ("títere recortado") y rigs de frente: sin levantar el brazo (una sola imagen no aguanta poses grandes)
const SUTILES = ["nada", "peso", "mirar", "peso", "mirar_arriba", "cuello", "mirar", "nada"];

/**
 * params.vida: true (por defecto en humanoides) | false | {intensidad=1, respiracion=1, idle=true, mirar (objetivo),
 * intensidad_mirada=1, beat=0 (0-1, asentir al ritmo), periodo_respiracion=3.6, acciones: [...]}.
 * params.mirar: objetivo de la mirada (atajo). Ver rig2d.js para el formato del objetivo.
 */
export function configVida(params = {}, R = null, extra = {}) {
  const v = params.vida;
  const humano = !R || R.tipo === "humanoide";
  if (v === false || !humano && !(v && typeof v === "object")) return { activo: false };
  const o = { intensidad: 1, respiracion: 1, idle: true, beat: 0, intensidad_mirada: 1, periodo_respiracion: 3.6,
    ...extra, ...(v && typeof v === "object" ? v : {}) };
  if (params.mirar !== undefined && o.mirar === undefined) o.mirar = params.mirar;
  if (params.beat !== undefined) o.beat = params.beat === true ? 1 : +params.beat || 0;
  if (o.sutil === undefined && R) o.sutil = R.rig.estilo === "foto" || R.rig.vista === "frente";
  o.activo = true;
  return o;
}

function rotar(R, pose, mapa, n, g) {
  const i = mapa.get(n) ?? R.idx.get(n);
  if (i !== undefined) pose.rot[i] += g;
}

/** Acción del idle en t: {nombre, env (0-1), lado (±1), n (ranura)}. */
export function accionIdle(t, cfg, semilla = 0) {
  const L = cfg.duracion_accion ?? 3.4;
  const off = hash01(semilla, "off") * L;
  const n = Math.floor((t + off) / L), u = (t + off) / L - n;
  const lista = cfg.acciones || (cfg.sutil ? SUTILES : ACCIONES);
  const nombre = lista[Math.floor(hash01(semilla, "acc", n) * lista.length)];
  const lado = hash01(semilla, "lado", n) < 0.5 ? -1 : 1;
  const env = suave((u - 0.08) / 0.22) * (1 - suave((u - 0.7) / 0.22));
  return { nombre, env, lado, n, u };
}

/**
 * Suma la vida a la pose. aux: {quieto (0-1), semilla, ruido(x, c), op_beat ({beats, bpm}) , objetivo: [x, y] en
 * coords del rig o null}. Devuelve {accion, mirada: [dx, dy] unitario hacia el objetivo (o null)}.
 */
export function aplicarVida(R, pose, t, cfg, aux = {}) {
  const info = { accion: null, mirada: null };
  if (!cfg || !cfg.activo || R.tipo !== "humanoide") return info;
  const mapa = mapaHuesos(R), G = signos(R);
  const I = cfg.intensidad ?? 1, q = aux.quieto ?? 1;
  const sg = (n) => { const i = mapa.get(n) ?? R.idx.get(n); return i === undefined ? 1 : G[i]; };
  // respiración visible
  const rsp = (cfg.respiracion ?? 1) * I * (0.45 + 0.55 * q);
  if (rsp > 0) {
    const P = cfg.periodo_respiracion ?? 3.6, s = Math.sin(2 * Math.PI * t / P), s2 = Math.sin(2 * Math.PI * t / P - 0.6);
    const it = mapa.get("torso");
    if (it !== undefined) { pose.sl[it] *= 1 + 0.016 * s * rsp; pose.sa[it] *= 1 + 0.028 * s * rsp; }
    for (const n of ["brazo_i", "brazo_d"]) rotar(R, pose, mapa, n, -1.4 * s * rsp * sg(n));
    rotar(R, pose, mapa, "cabeza", 0.9 * s2 * rsp * sg("cabeza"));
    pose.dy -= 0.0035 * R.alto * s * rsp;
  }
  // idle inteligente (solo con el personaje quieto)
  if (cfg.idle !== false && q > 0.05) {
    const a = accionIdle(t, cfg, aux.semilla || 0), w = a.env * q * I;
    info.accion = a.nombre;
    if (w > 0.001) {
      const lado = a.lado;
      if (a.nombre === "peso") {  // carga el peso en un pie: cadera de lado, torso compensa, la otra rodilla se afloja
        pose.dx += lado * 0.014 * R.alto * w;
        rotar(R, pose, mapa, "pelvis", 2.5 * lado * w);
        rotar(R, pose, mapa, "torso", -3 * lado * w * sg("torso"));
        const suelta = lado > 0 ? "_i" : "_d";
        rotar(R, pose, mapa, "muslo" + suelta, -5 * w * sg("muslo" + suelta));
        rotar(R, pose, mapa, "pierna" + suelta, 11 * w * sg("pierna" + suelta));
      } else if (a.nombre === "mirar") {
        rotar(R, pose, mapa, "cabeza", 11 * lado * w);
        rotar(R, pose, mapa, "torso", 2 * lado * w);
        pose.giroCabeza += 25 * lado * w;
      } else if (a.nombre === "mirar_arriba") {
        rotar(R, pose, mapa, "cabeza", -10 * w * sg("cabeza"));
      } else if (a.nombre === "cuello") {
        rotar(R, pose, mapa, "cabeza", (7 * Math.sin(Math.PI * 2 * a.u * 1.5)) * w);
      } else if (a.nombre === "hombros") {
        const it = mapa.get("torso");
        if (it !== undefined) pose.sl[it] *= 1 + 0.03 * w;
        for (const n of ["brazo_i", "brazo_d"]) rotar(R, pose, mapa, n, -5 * w * sg(n));
      } else if (a.nombre === "rascarse") {
        const s = lado > 0 ? "_d" : "_i", ia = mapa.get("antebrazo" + s), ic = mapa.get("cabeza");
        if (ia !== undefined && ic !== undefined) {
          const M = matrices(R, pose), c = puntoHueso(R, M, ic, 0.55), cb = puntoHueso(R, M, ic, "inicio");
          const L = Math.hypot(c[0] - cb[0], c[1] - cb[1]) || R.alto * 0.08;
          const lx = Math.sign(puntoHueso(R, M, mapa.get("brazo" + s) ?? ia, "inicio")[0] - cb[0]) || lado;
          const rasca = 0.06 * L * Math.sin(2 * Math.PI * 5 * t);
          ik2(R, pose, ia, [c[0] + lx * 0.55 * L + rasca, c[1] - 0.15 * L], { flexion: [c[0] + lx * 3 * L, c[1] + 2 * L], peso: w });
          rotar(R, pose, mapa, "cabeza", 5 * -lx * w);
        }
      }
    }
  }
  // mirada hacia un objetivo
  if (aux.objetivo) {
    const ic = mapa.get("cabeza");
    if (ic !== undefined) {
      const M = matrices(R, pose), H = puntoHueso(R, M, ic, 0.5);
      const dx = aux.objetivo[0] - H[0], dy = aux.objetivo[1] - H[1], d = Math.hypot(dx, dy) || 1;
      info.mirada = [dx / d, dy / d];
      const km = (cfg.intensidad_mirada ?? 1);
      const f = R.frente < 0 ? -1 : 1;
      if (R.rig.vista === "frente" || R._vista === "frente") {
        // de frente: inclina la cabeza hacia el lado y un poco hacia arriba/abajo; los ojos hacen el resto
        rotar(R, pose, mapa, "cabeza", clamp(dx / d * 9, -9, 9) * km);
        pose.giroCabeza += clamp(dx / d * 35, -35, 35) * km;
      } else {
        const delante = dx * f >= 0;
        const ang = Math.atan2(dy, Math.abs(dx)) * 180 / Math.PI;  // + = abajo
        const g = clamp(ang * 0.75, -28, 28) * (delante ? 1 : 0.4) * km;
        rotar(R, pose, mapa, "cabeza", g * sg("cabeza"));
        rotar(R, pose, mapa, "torso", g * 0.2 * sg("torso"));
        if (!delante) pose.giroCabeza += 30 * Math.sign(dx) * km;
      }
    }
  }
  // cabeza al beat
  if (cfg.beat > 0 && aux.op_beat && (aux.op_beat.beats || aux.op_beat.bpm)) {
    const b = beatEn(t, aux.op_beat), u = b.u;
    const n = u < 0.45 ? Math.sin(Math.PI * u / 0.45) : 0;
    rotar(R, pose, mapa, "cabeza", 7 * cfg.beat * n * I * sg("cabeza"));
    rotar(R, pose, mapa, "torso", 1.5 * cfg.beat * n * I * sg("torso"));
  }
  return info;
}
