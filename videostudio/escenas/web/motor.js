// Runtime del motor de escenas (S1). Página de confianza: prepara el reloj virtual y el azar sembrado, bloquea la red,
// carga el elemento (escena.js), le da `ctx` y produce los cuadros.
//  - modo "lienzo" (defecto): el elemento dibuja en canvas 2D/WebGL a supermuestreo; aquí se componen las capas, se
//    baja premultiplicado (caja ss×ss exacta) en un shader, se promedian los subcuadros del desenfoque de movimiento
//    en flotante, se pasa a alfa recto BGRA de 8 bits y se sube cada cuadro en binario (POST) al servidor local.
//  - modo "dom": el elemento mueve DOM/CSS/SVG; Python llama a `__deveyes.dom(t)` y captura la pantalla (CDP).
import * as U from "./utiles.js";

const nodoCfg = document.getElementById("deveyes-cfg");
const cfg = JSON.parse(nodoCfg.textContent);
nodoCfg.remove();                       // el elemento no puede leer la configuración (token de salida)

const REAL = {
  ahora: performance.now.bind(performance),
  fetch: window.fetch.bind(window),
  setTimeout: window.setTimeout.bind(window),
  clearTimeout: window.clearTimeout.bind(window),
  log: console.log.bind(console), warn: console.warn.bind(console), error: console.error.bind(console),
};
const SALIDA = cfg.salida_url;          // "/elemento/<id>/__salida/<token>/"

// ---------------------------------------------------------------- registro
const registro = [];
let perdidos = 0;
function anotar(tipo, msg) {
  if (registro.length < 300) registro.push(`[${tipo}] ${String(msg).slice(0, 600)}`);
  else perdidos++;
}
document.addEventListener("securitypolicyviolation", (e) =>
  anotar("csp", `bloqueado por ${e.effectiveDirective || e.violatedDirective}: ${e.blockedURI || "(en línea)"}`));
window.addEventListener("error", (e) => anotar("error", `${e.message} (${e.filename || "?"}:${e.lineno || 0})`));
window.addEventListener("unhandledrejection", (e) => anotar("promesa", (e.reason && (e.reason.stack || e.reason.message)) || e.reason));
for (const [k, tipo] of [["log", "consola"], ["info", "consola"], ["warn", "aviso"], ["error", "error"]]) {
  const orig = (console[k] || console.log).bind(console);
  console[k] = (...a) => { anotar(tipo, a.map((x) => (typeof x === "string" ? x : safeJson(x))).join(" ")); orig(...a); };
}
function safeJson(x) { try { return JSON.stringify(x); } catch (_) { return String(x); } }

// ---------------------------------------------------------------- reloj virtual (sin reloj real)
let tVirtual = 0;
const EPOCA = Date.UTC(2026, 0, 1, 12, 0, 0);
const DateReal = window.Date;
performance.now = () => tVirtual * 1000;
function FechaVirtual(...a) {
  if (!new.target) return new DateReal(EPOCA + Math.round(tVirtual * 1000)).toString();
  return a.length ? new DateReal(...a) : new DateReal(EPOCA + Math.round(tVirtual * 1000));
}
FechaVirtual.prototype = DateReal.prototype;
FechaVirtual.now = () => EPOCA + Math.round(tVirtual * 1000);
FechaVirtual.UTC = DateReal.UTC;
FechaVirtual.parse = DateReal.parse;
window.Date = FechaVirtual;
let rafActivo = true, rafAvisado = false;
window.requestAnimationFrame = (cb) => {
  if (rafActivo) return REAL.setTimeout(() => cb(tVirtual * 1000), 0);
  if (!rafAvisado) { rafAvisado = true; anotar("aviso", "requestAnimationFrame se ignora al dibujar: todo va en dibujar(t)"); }
  return 0;
};
window.cancelAnimationFrame = (id) => REAL.clearTimeout(id);

// ---------------------------------------------------------------- azar sembrado (por cuadro y subcuadro)
let azarActual = U.azar(cfg.semilla);
Math.random = () => azarActual();
function sembrar(t) { azarActual = U.azar(U.mezclar(cfg.semilla, Math.round(t * 1e6))); }
if (window.crypto) {
  try {
    crypto.getRandomValues = (arr) => {
      const b = new Uint8Array(arr.buffer, arr.byteOffset, arr.byteLength);
      for (let i = 0; i < b.length; i++) b[i] = (azarActual() * 256) | 0;
      return arr;
    };
    crypto.randomUUID = () => {
      const h = [];
      for (let i = 0; i < 16; i++) h.push(((azarActual() * 256) | 0).toString(16).padStart(2, "0"));
      h[6] = "4" + h[6][1];
      return `${h.slice(0, 4).join("")}-${h.slice(4, 6).join("")}-${h.slice(6, 8).join("")}-${h.slice(8, 10).join("")}-${h.slice(10).join("")}`;
    };
  } catch (_) { /* navegadores que no dejan reemplazarlo: el elemento no debe usarlo */ }
}

// ---------------------------------------------------------------- red bloqueada (además de CSP y del bloqueo de Playwright)
window.fetch = (u, ...r) => {
  anotar("red", `fetch bloqueado: ${typeof u === "string" ? u : (u && u.url) || String(u)}`);
  return REAL.fetch(u, ...r);           // CSP (connect-src) lo rechaza: queda la violación en el registro
};
for (const nombre of ["XMLHttpRequest", "WebSocket", "EventSource", "Worker", "SharedWorker", "RTCPeerConnection"]) {
  const real = window[nombre];
  if (!real) continue;
  window[nombre] = function () { anotar("red", `${nombre} bloqueado`); throw new TypeError(`${nombre} no está permitido en una escena`); };
}
window.open = () => { anotar("red", "window.open bloqueado"); return null; };
try { navigator.sendBeacon = () => { anotar("red", "sendBeacon bloqueado"); return false; }; } catch (_) { /* solo lectura */ }

async function postar(ruta, cuerpo, tipo = "application/json") {
  const r = await REAL.fetch(SALIDA + ruta, { method: "POST", body: cuerpo, headers: { "Content-Type": tipo } });
  if (!r.ok) throw new Error(`el servidor rechazó ${ruta} (${r.status})`);
  return r;
}

// Los cuadros de una capa son casi siempre transparentes en su mayoría: deflate (nativo del navegador) los deja en
// una fracción y la subida por HTTP local deja de ser el cuello de botella (medido en docs/escenas.md).
async function comprimir(u8) {
  const cs = new CompressionStream("deflate-raw");
  const w = cs.writable.getWriter();
  w.write(u8);
  w.close();
  return new Uint8Array(await new Response(cs.readable).arrayBuffer());
}

// ---------------------------------------------------------------- lienzos y capas
const SS = cfg.supermuestreo;
const WO = cfg.W, HO = cfg.H;          // salida
const WS = WO * SS, HS = HO * SS;      // lienzo (supermuestreado)
const contenedor = document.getElementById("deveyes-escena");
const capas = [];                       // [{cv, usado}] en orden de abajo hacia arriba

function nuevaCapa() {
  const cv = document.createElement("canvas");
  cv.width = WS; cv.height = HS;
  cv.className = "deveyes-capa";
  const capa = { cv, usado: false };
  const orig = cv.getContext.bind(cv);
  cv.getContext = (tipo, op = {}) => {
    capa.usado = true;
    if (tipo === "2d") op = { alpha: true, ...op };
    return orig(tipo, op);
  };
  capas.push(capa);
  // modo dom: el lienzo principal va debajo del DOM del elemento; las capas extra, encima
  if (cfg.modo === "dom") { if (capas.length === 1) contenedor.prepend(cv); else contenedor.appendChild(cv); }
  return cv;
}

async function cargarImagen(url) {
  const img = new Image();
  img.decoding = "sync";
  img.src = url;
  await img.decode();
  return img;
}

async function cargarFuente(familia, url, descriptores = {}) {
  const f = new FontFace(familia, `url("${url}")`, descriptores);
  await f.load();
  document.fonts.add(f);
  return f;
}

async function svgImagen(svg) {
  const blob = new Blob([svg], { type: "image/svg+xml" });
  const url = URL.createObjectURL(blob);
  try { return await cargarImagen(url); } finally { URL.revokeObjectURL(url); }
}

// ---------------------------------------------------------------- bajada premultiplicada en WebGL2
const VS = `#version 300 es
void main() { vec2 p = vec2(float((gl_VertexID << 1) & 2), float(gl_VertexID & 2)); gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0); }`;
const FS_COMUN = `#version 300 es
precision highp float; precision highp int; precision highp sampler2D;
uniform sampler2D src; uniform sampler2D acc; uniform int ss; uniform float peso; uniform int conAcc;
out vec4 o;
vec4 bajar(ivec2 p) {
  vec4 s = vec4(0.0);
  for (int y = 0; y < 4; y++) { if (y >= ss) break;
    for (int x = 0; x < 4; x++) { if (x >= ss) break; s += texelFetch(src, p * ss + ivec2(x, y), 0); } }
  return s / float(ss * ss);
}
vec4 aRecto(vec4 c) {                 // premultiplicado -> recto, BGRA (orden de bytes de ffmpeg "bgra")
  float a = clamp(c.a, 0.0, 1.0);
  float aq = floor(a * 255.0 + 0.5) / 255.0;   // con el alfa ya cuantizado: al premultiplicar de nuevo da lo exacto
  vec3 rgb = aq > 0.0 ? clamp(c.rgb / aq, 0.0, 1.0) : vec3(0.0);
  return vec4(rgb.b, rgb.g, rgb.r, aq);
}
`;
const FS_DIRECTO = FS_COMUN + `void main() { o = aRecto(bajar(ivec2(gl_FragCoord.xy))); }`;
const FS_ACUMULAR = FS_COMUN + `void main() { ivec2 p = ivec2(gl_FragCoord.xy);
  vec4 a = conAcc == 1 ? texelFetch(acc, p, 0) : vec4(0.0); o = a + bajar(p) * peso; }`;
const FS_FINAL = FS_COMUN + `void main() { o = aRecto(texelFetch(acc, ivec2(gl_FragCoord.xy), 0)); }`;
const FS_COPIA = FS_COMUN + `void main() { o = texelFetch(src, ivec2(gl_FragCoord.xy), 0); }`;
// alfa máximo por bloque de 16×16 (para leer solo la caja con contenido): ss hace de "tamaño de la salida" aquí
const FS_MOSAICO = `#version 300 es
precision highp float; precision highp int; precision highp sampler2D;
uniform sampler2D src; uniform ivec2 tam; out vec4 o;
void main() { ivec2 b = ivec2(gl_FragCoord.xy) * 16; float m = 0.0;
  for (int y = 0; y < 16; y++) { int yy = b.y + y; if (yy >= tam.y) break;
    for (int x = 0; x < 16; x++) { int xx = b.x + x; if (xx >= tam.x) break; m = max(m, texelFetch(src, ivec2(xx, yy), 0).a); } }
  o = vec4(m, 0.0, 0.0, 1.0); }`;

function crearMotorGL() {
  const cv = document.createElement("canvas");
  cv.width = 1; cv.height = 1;
  const gl = cv.getContext("webgl2", { alpha: false, antialias: false, depth: false, stencil: false,
    premultipliedAlpha: false, preserveDrawingBuffer: false, powerPreference: "high-performance" });
  if (!gl) throw new Error("WebGL2 no disponible en el navegador del motor de escenas");
  const flotante = !!gl.getExtension("EXT_color_buffer_float");
  const dbg = gl.getExtension("WEBGL_debug_renderer_info");
  const info = { renderer: dbg ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER),
    vendor: dbg ? gl.getParameter(dbg.UNMASKED_VENDOR_WEBGL) : gl.getParameter(gl.VENDOR), flotante };

  function programa(fs) {
    const p = gl.createProgram();
    for (const [tipo, src] of [[gl.VERTEX_SHADER, VS], [gl.FRAGMENT_SHADER, fs]]) {
      const s = gl.createShader(tipo);
      gl.shaderSource(s, src); gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error("shader del motor: " + gl.getShaderInfoLog(s));
      gl.attachShader(p, s);
    }
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error("programa del motor: " + gl.getProgramInfoLog(p));
    const u = {};
    for (const n of ["src", "acc", "ss", "peso", "conAcc", "tam"]) u[n] = gl.getUniformLocation(p, n);
    return { p, u };
  }
  function textura(w, h, fmt) {
    const t = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, t);
    gl.texStorage2D(gl.TEXTURE_2D, 1, fmt, w, h);
    for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.NEAREST], [gl.TEXTURE_MAG_FILTER, gl.NEAREST],
      [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
    return t;
  }
  function destino(t) {
    const f = gl.createFramebuffer();
    gl.bindFramebuffer(gl.FRAMEBUFFER, f);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, t, 0);
    const st = gl.checkFramebufferStatus(gl.FRAMEBUFFER);
    if (st !== gl.FRAMEBUFFER_COMPLETE) throw new Error("framebuffer incompleto del motor: " + st);
    return f;
  }
  const P = { directo: programa(FS_DIRECTO), acumular: programa(FS_ACUMULAR), final: programa(FS_FINAL), copia: programa(FS_COPIA),
    mosaico: programa(FS_MOSAICO) };
  const MW = Math.ceil(WO / 16), MH = Math.ceil(HO / 16);
  const texMos = textura(MW, MH, gl.RGBA8), fboMos = destino(texMos);
  const bufMos = new Uint8Array(MW * MH * 4);
  const texSrc = textura(WS, HS, gl.RGBA8);
  let texComp = null, fboComp = null;
  const fmtAcc = flotante ? gl.RGBA32F : gl.RGBA8;
  let acc = null;                         // [{t, f}, {t, f}] ping-pong, se crea al primer desenfoque
  const texOut = textura(WO, HO, gl.RGBA8), fboOut = destino(texOut);
  const vao = gl.createVertexArray();
  let lado = 0;

  function dibujar(prog, fbo, w, h, tex0, tex1, peso, conAcc) {
    gl.bindFramebuffer(gl.FRAMEBUFFER, fbo);
    gl.viewport(0, 0, w, h);
    gl.useProgram(prog.p);
    gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, tex0); gl.uniform1i(prog.u.src, 0);
    gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, tex1 || tex0); gl.uniform1i(prog.u.acc, 1);
    gl.uniform1i(prog.u.ss, SS); gl.uniform1f(prog.u.peso, peso); gl.uniform1i(prog.u.conAcc, conAcc ? 1 : 0);
    gl.bindVertexArray(vao);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  }
  function subir(cv) {
    if (cv.width !== WS || cv.height !== HS)
      throw new Error(`una capa cambió de tamaño (${cv.width}×${cv.height}, se espera ${WS}×${HS}): no cambies ctx.lienzo`);
    gl.bindTexture(gl.TEXTURE_2D, texSrc);
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
    gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true);
    gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.NONE);
    gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, gl.RGBA, gl.UNSIGNED_BYTE, cv);
  }
  // compone las capas usadas (premultiplicado "sobre") y devuelve la textura supermuestreada; null = cuadro vacío
  function fuente() {
    const usadas = capas.filter((c) => c.usado);
    if (!usadas.length) return null;
    if (usadas.length === 1) { subir(usadas[0].cv); return texSrc; }
    if (!texComp) { texComp = textura(WS, HS, gl.RGBA8); fboComp = destino(texComp); }
    gl.bindFramebuffer(gl.FRAMEBUFFER, fboComp);
    gl.viewport(0, 0, WS, HS);
    gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
    gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    for (const c of usadas) { subir(c.cv); dibujar(P.copia, fboComp, WS, HS, texSrc, null, 1, false); }
    gl.disable(gl.BLEND);
    return texComp;
  }
  function vaciar() {
    gl.bindFramebuffer(gl.FRAMEBUFFER, fboOut);
    gl.viewport(0, 0, WO, HO);
    gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
  }
  return {
    info,
    directo() { const s = fuente(); if (s) dibujar(P.directo, fboOut, WO, HO, s, null, 1, false); else vaciar(); },
    acumular(peso, primero) {
      if (!acc) { acc = [0, 1].map(() => { const t = textura(WO, HO, fmtAcc); return { t, f: destino(t) }; }); }
      const s = fuente();
      const destinoAcc = acc[lado ^ 1], previo = acc[lado];
      if (s) dibujar(P.acumular, destinoAcc.f, WO, HO, s, previo.t, peso, !primero);
      else if (primero) { gl.bindFramebuffer(gl.FRAMEBUFFER, destinoAcc.f); gl.viewport(0, 0, WO, HO); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT); }
      else dibujar(P.copia, destinoAcc.f, WO, HO, previo.t, null, 1, false);
      lado ^= 1;
    },
    final() { dibujar(P.final, fboOut, WO, HO, acc[lado].t, acc[lado].t, 1, false); },
    // caja (alineada a 16 px) de lo que no es transparente y sus píxeles BGRA recto; null = cuadro vacío
    leer(recortar = true) {
      let x0 = 0, y0 = 0, x1 = WO, y1 = HO;
      if (recortar) {
        gl.bindFramebuffer(gl.FRAMEBUFFER, fboMos);
        gl.viewport(0, 0, MW, MH);
        gl.useProgram(P.mosaico.p);
        gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, texOut); gl.uniform1i(P.mosaico.u.src, 0);
        gl.uniform2i(P.mosaico.u.tam, WO, HO);
        gl.bindVertexArray(vao);
        gl.drawArrays(gl.TRIANGLES, 0, 3);
        gl.readPixels(0, 0, MW, MH, gl.RGBA, gl.UNSIGNED_BYTE, bufMos);
        let a = MW, b = MH, c = -1, d = -1;
        for (let ty = 0; ty < MH; ty++) for (let tx = 0; tx < MW; tx++) {
          if (bufMos[(ty * MW + tx) * 4] > 0) { if (tx < a) a = tx; if (tx > c) c = tx; if (ty < b) b = ty; if (ty > d) d = ty; }
        }
        if (c < 0) return null;
        x0 = a * 16; y0 = b * 16; x1 = Math.min(WO, (c + 1) * 16); y1 = Math.min(HO, (d + 1) * 16);
      }
      const w = x1 - x0, h = y1 - y0, px = new Uint8Array(w * h * 4);
      gl.bindFramebuffer(gl.FRAMEBUFFER, fboOut);
      gl.readPixels(x0, y0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, px);
      return { x: x0, y: y0, w, h, px };
    },
  };
}

// ---------------------------------------------------------------- elemento
let el = null, ctx = null;
const cajasPorCuadro = {};

function subcuadros(t) {
  if (!cfg.desenfoque || typeof el.rapidos !== "function") return 0;
  let k = Number(el.rapidos(t)) || 0;
  k = Math.round(k);
  return k < 2 ? 0 : Math.min(k, cfg.max_subcuadros);
}
function tiemposSub(t, k) {
  // obturador centrado en t, extremos incluidos (como capas_v2.py de la entrevista); nunca antes de 0 ni después de dur
  const s = cfg.obturador / cfg.fps, r = [];
  for (let i = 0; i < k; i++) r.push(U.limitar(t + (i / (k - 1) - 0.5) * s, 0, cfg.dur));
  return r;
}
function dibujarEn(t) {
  tVirtual = t;
  sembrar(t);
  el.dibujar(t);
}
function cajasEn(n, t) {
  if (typeof el.cajas !== "function") return;
  tVirtual = t;
  const c = el.cajas(t);
  if (Array.isArray(c) && c.length) cajasPorCuadro[n] = c.slice(0, 32);
}
function sincronizarAnimacionesCSS(t) {
  // modo dom: las animaciones y transiciones CSS se pausan y se colocan en t (deterministas)
  if (!document.getAnimations) return;
  for (const a of document.getAnimations()) { try { a.pause(); a.currentTime = t * 1000; } catch (_) { /* animación inválida */ } }
}

async function iniciar() {
  const THREE = await import("/vendor/three/three.module.js");
  const mod = await import(cfg.url_escena);
  el = mod && mod.default;
  if (!el || typeof el.dibujar !== "function") throw new Error("escena.js debe exportar por defecto un objeto con dibujar(t)");
  if (el.modo && el.modo !== cfg.modo)
    anotar("aviso", `el elemento dice modo "${el.modo}" pero se renderiza en "${cfg.modo}" (decláralo en manifest.json: "modo")`);
  const lienzo = nuevaCapa();
  const escala = Math.min(WS, HS) / 1080;
  ctx = {
    W: WS, H: HS, fps: cfg.fps, dur: cfg.dur, escala, supermuestreo: SS, salida: [WO, HO],
    vista_previa: !!cfg.vista_previa, modo: cfg.modo, params: cfg.params, recursos: cfg.recursos, semilla: cfg.semilla,
    lienzo, THREE, dom: contenedor, ancho_css: cfg.vw, alto_css: cfg.vh,
    px: (v) => v * escala,
    capa: () => nuevaCapa(),
    renderer3d(op = {}) {
      const cv = capas.some((c) => c.cv === lienzo && !c.usado) ? lienzo : nuevaCapa();
      const r = new THREE.WebGLRenderer({ canvas: cv, alpha: true, premultipliedAlpha: true, antialias: false,
        preserveDrawingBuffer: true, powerPreference: "high-performance", ...op });
      r.setPixelRatio(1);
      r.setSize(WS, HS, false);
      r.setClearColor(0x000000, 0);
      r.outputColorSpace = THREE.SRGBColorSpace;
      return r;
    },
    cargarImagen, cargarFuente, svgImagen,
    azar: (s = 0) => U.azar(U.mezclar(cfg.semilla, s)),
    hash: (...xs) => U.hash(cfg.semilla, ...xs),
    ruido: (x, s = 0) => U.ruido(x, U.mezclar(cfg.semilla, s)),
    ease: U.ease, resorte: U.resorte, limitar: U.limitar, mezcla: U.mezcla, tramo: U.tramo, rgba: U.rgba,
  };
  tVirtual = 0;
  sembrar(0);
  if (typeof el.iniciar === "function") await el.iniciar(ctx);
  if (document.fonts && document.fonts.ready) await document.fonts.ready;
  rafActivo = false;
  let eventos = [];
  if (typeof el.eventos === "function") {
    tVirtual = 0;
    const ev = el.eventos();
    if (Array.isArray(ev)) eventos = ev.slice(0, 500);
  }
  return eventos;
}

async function correrLienzo(eventos, msCarga) {
  const M = crearMotorGL();
  const tiempos = [];
  const enVuelo = new Set();
  let errorEnvio = null;
  const t0 = REAL.ahora();
  for (const n of cfg.cuadros) {
    const t = cfg.desde + n / cfg.fps;
    const ti = REAL.ahora();
    const k = subcuadros(t);
    if (k < 2) { dibujarEn(t); M.directo(); }
    else { tiemposSub(t, k).forEach((ts, i) => { dibujarEn(ts); M.acumular(1 / k, i === 0); }); M.final(); }
    cajasEn(n, t);
    const r = M.leer(cfg.comprimir);
    tiempos.push(REAL.ahora() - ti);
    const envio = !r ? postar(`vacio/${cfg.w}/${n}`, new Uint8Array(0), "application/octet-stream")
      : cfg.comprimir
        ? comprimir(r.px).then((z) => postar(`cuadroz/${cfg.w}/${n}/${r.x}/${r.y}/${r.w}/${r.h}`, z, "application/octet-stream"))
        : postar(`cuadro/${cfg.w}/${n}`, r.px, "application/octet-stream");
    const p = envio
      .catch((e) => { errorEnvio = errorEnvio || e; })
      .finally(() => enVuelo.delete(p));
    enVuelo.add(p);
    if (enVuelo.size >= cfg.en_vuelo) await Promise.race(enVuelo);
    if (errorEnvio) throw errorEnvio;
  }
  await Promise.all(enVuelo);
  if (errorEnvio) throw errorEnvio;
  return { eventos, cajas: cajasPorCuadro, registro, perdidos, ms_carga: msCarga, ms_total: REAL.ahora() - t0,
    ms_cuadro: tiempos, gl: M.info };
}

// API para el modo dom (la llama Python con page.evaluate)
window.__deveyes = {
  dom(t) {
    dibujarEn(t);
    sincronizarAnimacionesCSS(t);
    return true;
  },
  // un solo viaje por cuadro: cajas en t, tiempos de los subcuadros y dibujo del primero
  cuadroDom(n, t) {
    cajasEn(n, t);
    const k = subcuadros(t);
    const subs = k < 2 ? [t] : tiemposSub(t, k);
    dibujarEn(subs[0]);
    sincronizarAnimacionesCSS(subs[0]);
    return subs;
  },
  rapidos(t) { return subcuadros(t); },
  tiempos(t, k) { return tiemposSub(t, k); },
  cajas(n, t) { cajasEn(n, t); return true; },
  cierre() { return { cajas: cajasPorCuadro, registro, perdidos }; },
};

(async () => {
  const t0 = REAL.ahora();
  try {
    const eventos = await iniciar();
    const msCarga = REAL.ahora() - t0;
    if (cfg.solo_eventos) {
      await postar(`fin/${cfg.w}`, JSON.stringify({ eventos, registro, perdidos, ms_carga: msCarga }));
    } else if (cfg.modo === "dom") {
      await postar(`listo/${cfg.w}`, JSON.stringify({ eventos, registro, perdidos, ms_carga: msCarga }));
    } else {
      const fin = await correrLienzo(eventos, msCarga);
      await postar(`fin/${cfg.w}`, JSON.stringify(fin));
    }
  } catch (e) {
    try {
      await postar(`fin/${cfg.w}`, JSON.stringify({ fatal: String((e && (e.stack || e.message)) || e), registro, perdidos }));
    } catch (_) { /* el servidor ya cerró */ }
  }
})();
