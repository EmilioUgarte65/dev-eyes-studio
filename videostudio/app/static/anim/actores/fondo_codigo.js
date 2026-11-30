// Actor "fondo_codigo": fondo o ambiente CREADO COMO CÓDIGO (por la IA o a mano; biblioteca de fondos del perfil,
// videostudio/animacion/fondos). Cubre toda la escena (con margen para la cámara) y hace parallax por capas con la
// cámara de la escena. Determinista por t: el código recibe t y un azar con semilla, nunca Math.random ni relojes.
//
// params:
//   fondo      ruta/alias/URL del fondo.json (formato deveyes/fondo@1) o el objeto ya cargado
//   parallax   fuerza del parallax con la cámara (1)
//   margen     sobra alrededor para la cámara (0.12)
// Tipos (fondo.tipo):
//   svg     capas [{svg, profundidad 0 (lejos) … 1 (cerca), deriva px/s}] ilustradas
//   pixel   codigo con `function pintar(ctx, t, info)` (+ opcional `var CAPAS = n`), lienzo chico `res` [w, h]
//           escalado con vecino más cercano; info = {w, h, capa, capas, rand(i, c), ruido(x, c), paleta}
//   shader  codigo GLSL con `vec4 fondo(vec2 uv, float t)` (uv 0..1, y hacia arriba), res [w, h]
//   3d      codigo con `function construir(T, escena, info)` que arma una escena three.js y devuelve
//           {camara: {pos: [x,y,z], mira: [x,y,z], fov}, animar: function (t) {...}}
import { formato } from "../core/legado.js";
import { valor, ruido as ruido1 } from "../core/azar.js";

export const tipo = "fondo_codigo";
let THREE = null;

function compilar(codigo, nombres) {
  // el código ya pasó la validación de videostudio/animacion/fondos/validar.py (sin red, DOM ni eval)
  const cuerpo = `"use strict";\n${codigo}\nreturn {${nombres.map((n) => `${n}: typeof ${n} !== "undefined" ? ${n} : undefined`).join(", ")}};`;
  return new Function(cuerpo)();   // eslint-disable-line no-new-func
}

function infoBase(f, sem) {
  return {
    paleta: f.paleta || [], suelo: f.suelo ?? 0.8,
    rand: (i, c = 0) => valor(sem, i, c),
    ruido: (x, c = 0) => ruido1(sem, x, c),
  };
}

export async function cargar(params, recursos) {
  const f = typeof params.fondo === "object" ? params.fondo : await recursos.json(params.fondo);
  if (!f || formato(f.formato) !== "deveyes/fondo@1") throw new Error("fondo_codigo: no es un fondo deveyes/fondo@1");
  const sem = (f.semilla ?? 7) >>> 0;
  const d = { f, tipo: f.tipo, sem, W0: f.ancho || 1920, H0: f.alto || 1080 };
  const lienzo = recursos.lienzo;
  if (f.tipo === "svg") {
    d.capas = await Promise.all((f.capas || []).map(async (c) => ({
      img: await recursos.imagen("data:image/svg+xml;charset=utf-8," + encodeURIComponent(c.svg)),
      prof: c.profundidad ?? 0.5, deriva: c.deriva || 0,
    })));
  } else if (f.tipo === "pixel") {
    const m = compilar(f.codigo, ["pintar", "CAPAS"]);
    if (typeof m.pintar !== "function") throw new Error("fondo pixel: falta function pintar(ctx, t, info)");
    d.pintar = m.pintar; d.n = Math.max(1, Math.min(6, m.CAPAS || 1));
    const [w, h] = f.res || [320, 180];
    d.res = [w, h];
    if (lienzo) {
      d.cvs = Array.from({ length: d.n }, () => lienzo(w, h));
      for (const t of [0, 1.3]) for (let k = 0; k < d.n; k++) pintarCapa(d, k, t);   // prueba: los errores salen aquí
    }
  } else if (f.tipo === "shader") {
    const [w, h] = f.res || [640, 360];
    d.res = [w, h];
    if (lienzo) {
      d.cv = lienzo(w, h);
      const gl = d.cv.getContext("webgl", { preserveDrawingBuffer: true, premultipliedAlpha: false });
      if (!gl) throw new Error("fondo shader: sin WebGL");
      const sh = (tp, src) => { const s = gl.createShader(tp); gl.shaderSource(s, src); gl.compileShader(s); if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error("GLSL: " + gl.getShaderInfoLog(s)); return s; };
      const pr = gl.createProgram();
      gl.attachShader(pr, sh(gl.VERTEX_SHADER, "attribute vec2 p; varying vec2 v_uv; void main(){ v_uv = p * 0.5 + 0.5; gl_Position = vec4(p, 0.0, 1.0); }"));
      gl.attachShader(pr, sh(gl.FRAGMENT_SHADER, "precision highp float;\nuniform float u_t; uniform vec2 u_res; varying vec2 v_uv;\n" + f.codigo + "\nvoid main(){ gl_FragColor = fondo(v_uv, u_t); }"));
      gl.linkProgram(pr);
      if (!gl.getProgramParameter(pr, gl.LINK_STATUS)) throw new Error("GLSL: " + gl.getProgramInfoLog(pr));
      gl.useProgram(pr);
      const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b);
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, -1, 1, 1, -1, 1, 1]), gl.STATIC_DRAW);
      const loc = gl.getAttribLocation(pr, "p"); gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
      d.gl = gl; d.uT = gl.getUniformLocation(pr, "u_t");
      gl.uniform2f(gl.getUniformLocation(pr, "u_res"), w, h);
    }
  } else if (f.tipo === "3d") {
    const m = compilar(f.codigo, ["construir"]);
    if (typeof m.construir !== "function") throw new Error("fondo 3d: falta function construir(T, escena, info)");
    if (lienzo) {
      THREE ||= await import("../vendor/three/three.module.js");
      const T = THREE;
      let [w, h] = f.res || [1280, 720];
      // el 3D se renderiza con la proporción de la ESCENA (9:16, 1:1…): no se recorta, se reencuadra la cámara
      const EW = recursos.escena && recursos.escena.ancho, EH = recursos.escena && recursos.escena.alto;
      const A0 = w / h, A = EW && EH ? EW / EH : A0;
      if (Math.abs(A - A0) > 0.01) { const m = Math.max(w, h); [w, h] = A >= 1 ? [m, Math.round(m / A)] : [Math.round(m * A), m]; d.W0 = EW; d.H0 = EH; }
      d.res = [w, h];
      d.cv = lienzo(w, h);
      const r = new T.WebGLRenderer({ canvas: d.cv, antialias: true, preserveDrawingBuffer: true, alpha: false });
      r.setPixelRatio(1); r.setSize(w, h, false);
      r.shadowMap.enabled = true;
      const esc = new T.Scene();
      const res = m.construir(T, esc, { ...infoBase(f, sem), w, h }) || {};
      const c = res.camara || {};
      // formato más angosto que el original: se abre el campo vertical para conservar parte del ancho
      const kf = A < A0 ? Math.min(2.2, (A0 / A) * 0.6) : 1;
      const fov = kf > 1 ? (2 * Math.atan(Math.tan(((c.fov || 45) * Math.PI) / 360) * kf) * 180) / Math.PI : c.fov || 45;
      const cam = new T.PerspectiveCamera(fov, w / h, 0.1, 2000);
      d.cam0 = { pos: c.pos || [0, 3, 12], mira: c.mira || [0, 1, 0] };
      cam.position.set(...d.cam0.pos); cam.lookAt(...d.cam0.mira);
      Object.assign(d, { r, esc, cam, animar: typeof res.animar === "function" ? res.animar : null, T });
      if (d.animar) { d.animar(0); d.animar(1.3); }
      r.render(esc, cam);
    }
  } else throw new Error(`fondo_codigo: tipo '${f.tipo}' desconocido`);
  return d;
}

function pintarCapa(d, k, t) {
  const c = d.cvs[k].getContext("2d");
  c.setTransform(1, 0, 0, 1, 0, 0); c.globalAlpha = 1; c.globalCompositeOperation = "source-over";
  c.clearRect(0, 0, d.res[0], d.res[1]); c.imageSmoothingEnabled = false;
  d.pintar(c, t, { ...infoBase(d.f, d.sem), w: d.res[0], h: d.res[1], capa: k, capas: d.n });
}

export function limites(t, e) { return { x: 0, y: 0, w: e.escena.ancho, h: e.escena.alto }; }
export function pivoteDefecto() { return [0.5, 0.5]; }

/** Rectángulo (en px de escena) que cubre la escena con margen, conservando la proporción del fondo. */
function cubrir(W, H, W0, H0, m) {
  const k = Math.max((W * (1 + 2 * m)) / W0, (H * (1 + 2 * m)) / H0);
  const w = W0 * k, h = H0 * k;
  return [(W - w) / 2, (H - h) / 2, w, h];
}

/** Transformación de parallax de una capa de profundidad `prof` (1 = se mueve con la escena, 0 = casi fija). */
function parallax(ctx, e, prof, fuerza) {
  const cam = e.escena.camara ? e.escena.camara() : null;
  if (!cam || !fuerza) return;
  const W = e.escena.ancho, H = e.escena.alto, f = (1 - prof) * fuerza;
  // la capa lejana acompaña un poco a la cámara (se mueve menos) y crece menos con el zoom
  ctx.translate(cam.x, cam.y);
  const z = Math.pow(cam.zoom || 1, -f * 0.8);
  ctx.scale(z, z);
  ctx.translate(-cam.x, -cam.y);
  ctx.translate((cam.x - W / 2) * f, (cam.y - H / 2) * f);
}

export function dibujar(ctx, t, e) {
  const d = e.datos, p = e.params, W = e.escena.ancho, H = e.escena.alto;
  const fz = p.parallax ?? 1, m = p.margen ?? 0.12;
  e.mundo(ctx);
  const [x, y, w, h] = cubrir(W, H, d.W0, d.H0, m);
  if (d.tipo === "svg") {
    for (const c of d.capas) {
      ctx.save(); parallax(ctx, e, c.prof, fz);
      if (c.deriva) {
        const dx = ((c.deriva * t) % w + w) % w;
        ctx.drawImage(c.img, x + dx, y, w, h); ctx.drawImage(c.img, x + dx - w, y, w, h);
      } else ctx.drawImage(c.img, x, y, w, h);
      ctx.restore();
    }
  } else if (d.tipo === "pixel") {
    if (!d.cvs) return;
    ctx.imageSmoothingEnabled = false;
    for (let k = 0; k < d.n; k++) {
      pintarCapa(d, k, t);
      ctx.save(); parallax(ctx, e, d.n > 1 ? k / (d.n - 1) : 1, fz);
      ctx.drawImage(d.cvs[k], x, y, w, h); ctx.restore();
    }
  } else if (d.tipo === "shader") {
    if (!d.gl) return;
    const gl = d.gl;
    gl.viewport(0, 0, d.res[0], d.res[1]); gl.uniform1f(d.uT, t); gl.drawArrays(gl.TRIANGLES, 0, 6);
    ctx.save(); parallax(ctx, e, 0.2, fz); ctx.drawImage(d.cv, x, y, w, h); ctx.restore();
  } else if (d.tipo === "3d") {
    if (!d.r) return;
    if (d.animar) d.animar(t);
    const cam = e.escena.camara ? e.escena.camara() : null;
    const [px, py, pz] = d.cam0.pos, mira = d.cam0.mira;
    const ox = cam ? ((cam.x - W / 2) / W) * 4 * fz : 0, oy = cam ? (-(cam.y - H / 2) / H) * 2 * fz : 0;
    const zoom = cam ? cam.zoom || 1 : 1;
    d.cam.position.set(px + ox, py + oy, mira[2] + (pz - mira[2]) / Math.pow(zoom, 0.5));
    d.cam.lookAt(mira[0] + ox, mira[1] + oy, mira[2]);
    d.r.render(d.esc, d.cam);
    ctx.drawImage(d.cv, x, y, w, h);
  }
}
