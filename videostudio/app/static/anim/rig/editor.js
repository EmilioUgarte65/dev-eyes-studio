// Editor de huesos para rigs 2D (de-rig2d). Usa el mismo núcleo que el actor rig2d.
// API: /api/rig (lista, crear, leer, guardar, recalcular pesos). ?rig=<id> abre uno directamente.
import { animar, ANIMACIONES, articulaciones, deformar, dibujarHuesos, dibujarMalla, ik, matrices, nuevaPose, prepararRig } from "./nucleo.js";
import { iniciarAnimar } from "./editor_animar.js";
import { tipoReposo, vistaDe } from "./clips.js";

const $ = (s) => document.querySelector(s);
const cv = $("#lienzo"), ctx = cv.getContext("2d");
const S = {
  id: null, rig: null, R: null, img: null, sel: 0, modo: "mover",
  vista: { x: 0, y: 0, z: 1 }, arrastre: null, historial: [], jugando: false, t0: 0, tPausa: 0,
  raton: [0, 0], ikObjetivo: null, sucio: false, pestana: "huesos",
};
const QS = new URLSearchParams(location.search);
const PROYECTO = QS.get("proyecto") || "";
const EN_MARCO = window.parent !== window;

// íconos Lucide (docs/diseno.md)
function iconos(raiz = document) {
  raiz.querySelectorAll("[data-ico]").forEach((e) => { e.innerHTML = window.DEVEYES.icono(e.dataset.ico, +(e.dataset.tam || 16)); });
}
iconos();

// ------------------------------------------------------------------ utilidades
function estado(msg, tipo = "") { const e = $("#estado"); e.textContent = msg; e.className = "estado " + tipo; }
async function api(url, op = {}) {
  let r;
  try { r = await fetch(url, op); } catch { throw new Error("No hay conexión con la app (¿está abierta?)."); }
  if (!r.ok) {
    let m = "";
    try { const d = await r.json(); m = typeof d.detail === "string" ? d.detail : ""; } catch { /* */ }
    if (r.status === 405 || (r.status === 404 && (!m || /Not Found/i.test(m))))
      throw new Error("Esta función no está disponible en la app que está corriendo: reinicia Dev-eyes Studio para cargarla.");
    if (r.status === 502) throw new Error(m || "La IA no respondió. Revisa en Ajustes que Claude esté conectado e inténtalo de nuevo.");
    if (r.status >= 500) throw new Error("Falló el servidor" + (m ? ": " + m : ". Inténtalo de nuevo."));
    throw new Error(m || `Error ${r.status}`);
  }
  return r.json();
}
const clon = (o) => JSON.parse(JSON.stringify(o));
function recordar() { S.historial.push(clon(S.rig)); if (S.historial.length > 60) S.historial.shift(); S.sucio = true; }
function rehacerR() { S.R = prepararRig(S.rig); S.pesosVista = null; }
function avisarPadre(msg) { try { if (EN_MARCO) window.parent.postMessage({ origen: "deveyes-rig", ...msg }, location.origin); } catch { /* */ } }
function aRig(px, py) { const r = cv.getBoundingClientRect(); const x = (px - r.left) * devicePixelRatio, y = (py - r.top) * devicePixelRatio; return [(x - S.vista.x) / S.vista.z, (y - S.vista.y) / S.vista.z]; }
const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
function distSeg(p, a, b) {
  const ab = [b[0] - a[0], b[1] - a[1]], L2 = ab[0] ** 2 + ab[1] ** 2 || 1;
  const t = Math.max(0, Math.min(1, ((p[0] - a[0]) * ab[0] + (p[1] - a[1]) * ab[1]) / L2));
  return Math.hypot(p[0] - a[0] - t * ab[0], p[1] - a[1] - t * ab[1]);
}

// ------------------------------------------------------------------ carga
async function cargarLista(elegir) {
  const { rigs } = await api("/api/rig");
  const sel = $("#lista");
  sel.innerHTML = rigs.length ? "" : "<option value=''>(sin rigs: crea uno)</option>";
  for (const r of rigs) sel.add(new Option(`${r.nombre || r.id} · ${r.tipo} · ${r.huesos} huesos`, r.id));
  const id = elegir || new URLSearchParams(location.search).get("rig") || (rigs[0] && rigs[0].id);
  if (id) { sel.value = id; await abrir(id); }
}

async function abrir(id) {
  if (S.sucio && !confirm("Hay cambios sin guardar. ¿Abrir otro rig?")) { $("#lista").value = S.id; return; }
  estado("Cargando…");
  const rig = await api(`/api/rig/${id}`);
  const img = new Image();
  img.src = `/api/rig/${id}/archivo/${rig.textura || "textura.png"}?v=${Date.now()}`;
  await img.decode();
  Object.assign(S, { id, rig, img, sel: 0, historial: [], sucio: false, jugando: false });
  rehacerR();
  const q = new URLSearchParams(location.search); q.set("rig", id);
  history.replaceState(null, "", "?" + q.toString());
  if (AN) { AN.rigCambiado(); if (S.pestana === "animar") AN.activar(); }
  encuadrar();
  $("#a-nombre").innerHTML = "";
  for (const a of ANIMACIONES) $("#a-nombre").add(new Option(a, a));
  $("#mg-proy").textContent = PROYECTO ? "Proyecto " + PROYECTO : "Dev-eyes Studio";
  if (rig.tipo !== "objeto" && (rig.pesos || {}).metodo !== "piezas") setTimeout(ofrecerRegenerar, 300);
  const sug = (rig.animaciones || [])[0];
  if (sug && ANIMACIONES.includes(sug)) $("#a-nombre").value = sug;
  panelHueso();
  estado(`${rig.nombre || id}: ${rig.huesos.length} huesos, ${rig.malla.vertices.length / 2} vértices`, "ok");
  semaforo();
}

function encuadrar() {
  if (!S.rig) return;
  const W = cv.width, H = cv.height, m = 40 * devicePixelRatio;
  const z = Math.min((W - 2 * m) / S.rig.ancho, (H - 2 * m) / S.rig.alto);
  S.vista = { z, x: (W - S.rig.ancho * z) / 2, y: (H - S.rig.alto * z) / 2 };
}

// ------------------------------------------------------------------ panel
function panelHueso() {
  const H = S.rig.huesos, b = H[S.sel];
  $("#h-nombre").value = b ? b.nombre : "";
  $("#h-z").value = b && b.z != null ? b.z : "";
  const p = $("#h-padre");
  p.innerHTML = "";
  p.add(new Option("(raíz)", ""));
  H.forEach((h, i) => { if (i !== S.sel) p.add(new Option(h.nombre, h.nombre)); });
  p.value = b && b.padre ? b.padre : "";
  const ul = $("#arbol");
  ul.innerHTML = "";
  const prof = (h) => { let d = 0, q = h; while (q && q.padre && d < 40) { q = H.find((x) => x.nombre === q.padre); d++; } return d; };
  H.forEach((h, i) => {
    const li = document.createElement("li");
    li.textContent = (prof(h) ? "└ " : "") + h.nombre;
    li.style.paddingLeft = 8 + 12 * prof(h) + "px";
    li.className = i === S.sel ? "sel" : "";
    li.onclick = () => { S.sel = i; S.pesosVista = null; panelHueso(); };
    ul.appendChild(li);
  });
  $("#r-reposo").value = (S.rig.reposo && S.rig.reposo.modo) || "auto";
  $("#r-reposo-info").textContent = S.R && S.rig.tipo === "humanoide" ? `Detectada: ${({ abajo: "brazos abajo", A: "pose en A", T: "pose en T" })[tipoReposo(S.R)]}, vista ${vistaDe(S.R)}.` : "";
  $("#info").textContent = `Tipo: ${S.rig.tipo}. Ancla (pies/raíz): ${S.rig.ancla.map(Math.round).join(", ")}. ` +
    `Pivote sugerido para la escena: [${(S.rig.ancla[0] / S.rig.ancho).toFixed(3)}, ${(S.rig.ancla[1] / S.rig.alto).toFixed(3)}].`;
}

$("#h-nombre").onchange = (e) => {
  const nuevo = e.target.value.trim().replace(/\s+/g, "_");
  const b = S.rig.huesos[S.sel];
  if (!nuevo || S.rig.huesos.some((h) => h.nombre === nuevo)) { e.target.value = b.nombre; return; }
  recordar();
  S.rig.huesos.forEach((h) => { if (h.padre === b.nombre) h.padre = nuevo; });
  b.nombre = nuevo;
  rehacerR(); panelHueso();
};
$("#h-padre").onchange = (e) => {
  const b = S.rig.huesos[S.sel], p = e.target.value || null;
  // no permitir ciclos: el nuevo padre no puede descender de b
  let q = p;
  while (q) { if (q === b.nombre) { e.target.value = b.padre || ""; return estado("Eso crearía un ciclo", "mal"); } q = (S.rig.huesos.find((h) => h.nombre === q) || {}).padre; }
  recordar();
  b.padre = p;
  ordenarHuesos();
  rehacerR(); panelHueso();
};
$("#r-reposo").onchange = (e) => {
  recordar();
  S.rig.reposo = { ...(S.rig.reposo || {}), modo: e.target.value };
  rehacerR(); panelHueso();
  estado("Pose de reposo: " + e.target.selectedOptions[0].textContent + ". Guarda para conservarla.", "ok");
};
$("#h-z").onchange = (e) => { recordar(); const b = S.rig.huesos[S.sel]; if (e.target.value === "") delete b.z; else b.z = +e.target.value; rehacerR(); };

// padres antes que hijos (reindexa los pesos)
function ordenarHuesos() {
  const H = S.rig.huesos, orden = [], vistos = new Set();
  const visitar = (h) => { if (vistos.has(h.nombre)) return; if (h.padre) { const p = H.find((x) => x.nombre === h.padre); if (p) visitar(p); } vistos.add(h.nombre); orden.push(h); };
  H.forEach(visitar);
  const mapa = H.map((h) => orden.indexOf(h));
  S.rig.pesos.indices = S.rig.pesos.indices.map((i) => mapa[i] ?? 0);
  S.sel = mapa[S.sel] ?? 0;
  S.rig.huesos = orden;
}

// ------------------------------------------------------------------ dibujo
function colorPeso(w) { // negro-azul → naranja → amarillo
  const r = Math.min(255, 40 + 400 * w), g = Math.min(255, 20 + 260 * w * w), b = Math.max(0, 140 - 200 * w);
  return `rgba(${r | 0},${g | 0},${b | 0},0.62)`;
}

function pesosDe(b) { // peso del hueso b por vértice
  if (S.pesosVista && S.pesosVista.b === b) return S.pesosVista.w;
  const n = S.R.n, w = new Float32Array(n), I = S.R.I, W = S.R.W;
  for (let v = 0; v < n; v++) for (let j = 0; j < 4; j++) if (I[v * 4 + j] === b) w[v] += W[v * 4 + j];
  S.pesosVista = { b, w };
  return w;
}

function poseActual() {
  const pose = nuevaPose(S.R);
  if (S.jugando) {
    const t = (performance.now() - S.t0) / 1000;
    animar(S.R, pose, $("#a-nombre").value, t, { velocidad: +$("#a-vel").value, amplitud: +$("#a-amp").value, bpm: +$("#a-bpm").value || 120 });
  }
  if (S.modo === "ik" && S.ikObjetivo && S.rig.huesos[S.sel]) {
    const cadena = S.rig.tipo === "objeto" ? 99 : 2;
    ik(S.R, pose, S.rig.huesos[S.sel].nombre, S.ikObjetivo, cadena);
  }
  return pose;
}

function dibujar() {
  requestAnimationFrame(dibujar);
  const W = cv.clientWidth * devicePixelRatio, H = cv.clientHeight * devicePixelRatio;
  if (cv.width !== W || cv.height !== H) { cv.width = W; cv.height = H; if (S.rig && !S._encuadrado) { encuadrar(); S._encuadrado = true; } }
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.clearRect(0, 0, W, H);
  if (!S.R) return;
  ctx.setTransform(S.vista.z, 0, 0, S.vista.z, S.vista.x, S.vista.y);
  const animarV = S.pestana === "animar";
  if (animarV) AN.dibujarDebajo(ctx);
  const pose = animarV ? AN.pose() : poseActual();
  const M = matrices(S.R, pose), P = deformar(S.R, M);
  const animado = animarV || S.jugando || S.modo === "ik" || S.R.atlas;
  if (animado) dibujarMalla(ctx, S.R, S.img, P, 1);
  else { ctx.imageSmoothingEnabled = true; ctx.drawImage(S.img, 0, 0); }
  const T = S.R.T;
  if ($("#v-pesos").checked && !S.jugando && !animarV) {
    const w = pesosDe(S.sel);
    for (let t = 0; t < T.length; t += 3) {
      const a = T[t], b = T[t + 1], c = T[t + 2], m = (w[a] + w[b] + w[c]) / 3;
      if (m < 0.01) continue;
      ctx.fillStyle = colorPeso(m);
      ctx.beginPath(); ctx.moveTo(P[a * 2], P[a * 2 + 1]); ctx.lineTo(P[b * 2], P[b * 2 + 1]); ctx.lineTo(P[c * 2], P[c * 2 + 1]); ctx.fill();
    }
  }
  if ($("#v-malla").checked) {
    ctx.strokeStyle = "rgba(255,255,255,0.16)"; ctx.lineWidth = 1 / S.vista.z;
    ctx.beginPath();
    for (let t = 0; t < T.length; t += 3) {
      const a = T[t], b = T[t + 1], c = T[t + 2];
      ctx.moveTo(P[a * 2], P[a * 2 + 1]); ctx.lineTo(P[b * 2], P[b * 2 + 1]); ctx.lineTo(P[c * 2], P[c * 2 + 1]); ctx.closePath();
    }
    ctx.stroke();
  }
  if ($("#v-huesos").checked) dibujarHuesos(ctx, S.R, articulaciones(S.R, M), 1, S.sel);
  if (S.huesosMal && S.huesosMal.size && !animarV) { // huesos por corregir (semáforo): en rojo
    const J = articulaciones(S.R, M);
    ctx.save(); ctx.strokeStyle = "rgba(255,107,112,.95)"; ctx.lineWidth = 5 / S.vista.z; ctx.setLineDash([8 / S.vista.z, 5 / S.vista.z]);
    S.R.huesos.forEach((b, i) => { if (S.huesosMal.has(b.nombre)) { ctx.beginPath(); ctx.moveTo(...J[i].inicio); ctx.lineTo(...J[i].fin); ctx.stroke(); } });
    ctx.restore();
  }
  if (animarV) { AN.dibujarEncima(ctx, M); return; }
  // ancla
  const [ax, ay] = S.rig.ancla, g = 6 / S.vista.z;
  ctx.strokeStyle = "#35d0ff"; ctx.lineWidth = 2 / S.vista.z; ctx.strokeRect(ax - g, ay - g, 2 * g, 2 * g);
  if (S.modo === "pintar") {
    ctx.strokeStyle = "rgba(255,180,84,0.9)"; ctx.beginPath(); ctx.arc(S.raton[0], S.raton[1], +$("#p-radio").value, 0, 2 * Math.PI); ctx.stroke();
  }
  if (S.arrastre && S.arrastre.tipo === "nuevo") {
    const { a, b } = S.arrastre;
    ctx.strokeStyle = "#ffe066"; ctx.lineWidth = 3 / S.vista.z; ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke();
  }
}

// ------------------------------------------------------------------ edición
function extremoCerca(p) { // [{i, cual}] del extremo más cercano y los que coinciden con él
  let mejor = null, d0 = 12 / S.vista.z;
  S.rig.huesos.forEach((b, i) => ["inicio", "fin"].forEach((c) => { const d = dist(p, b[c]); if (d < d0) { d0 = d; mejor = { i, c, pt: b[c].slice() }; } }));
  if (!mejor) return null;
  const grupo = [];
  S.rig.huesos.forEach((b, i) => ["inicio", "fin"].forEach((c) => { if (dist(mejor.pt, b[c]) < 1.5) grupo.push({ i, c }); }));
  return { ...mejor, grupo };
}
function huesoCerca(p) {
  let mejor = -1, d0 = 14 / S.vista.z;
  S.rig.huesos.forEach((b, i) => { const d = distSeg(p, b.inicio, b.fin); if (d < d0) { d0 = d; mejor = i; } });
  return mejor;
}

function pintar(p, restar) {
  const r = +$("#p-radio").value, f = +$("#p-fuerza").value / 100 * 0.35, b = S.sel;
  const pe = S.rig.pesos, V = S.rig.malla.vertices, n = V.length / 2;
  for (let v = 0; v < n; v++) {
    const d = Math.hypot(V[v * 2] - p[0], V[v * 2 + 1] - p[1]);
    if (d > r) continue;
    const k = f * (1 - d / r) ** 2, o = v * 4;
    let slot = -1;
    for (let j = 0; j < 4; j++) if (pe.indices[o + j] === b && pe.valores[o + j] > 0) slot = j;
    if (slot < 0) {
      if (restar) continue;
      slot = 0;
      for (let j = 1; j < 4; j++) if (pe.valores[o + j] < pe.valores[o + slot]) slot = j;
      pe.indices[o + slot] = b; pe.valores[o + slot] = 0;
    }
    pe.valores[o + slot] = Math.max(0, Math.min(1, pe.valores[o + slot] + (restar ? -k : k)));
    // renormaliza los demás para sumar 1
    let otros = 0;
    for (let j = 0; j < 4; j++) if (j !== slot) otros += pe.valores[o + j];
    const resto = 1 - pe.valores[o + slot];
    for (let j = 0; j < 4; j++) if (j !== slot) pe.valores[o + j] = otros > 0 ? pe.valores[o + j] / otros * resto : 0;
    if (otros <= 0 && resto > 0) { // nada más: el resto va al padre
      const padre = S.rig.huesos.findIndex((h) => h.nombre === S.rig.huesos[b].padre);
      const j2 = (slot + 1) % 4;
      pe.indices[o + j2] = padre >= 0 ? padre : b; pe.valores[o + j2] = resto;
    }
  }
  rehacerR();
}

function borrarHueso(i) {
  const H = S.rig.huesos, b = H[i];
  if (H.length <= 1) return estado("El rig necesita al menos un hueso", "mal");
  if (!b.padre && H.filter((h) => h.padre === b.nombre).length > 1) return estado("No se puede borrar una raíz con varios hijos", "mal");
  recordar();
  const padreIdx = H.findIndex((h) => h.nombre === b.padre);
  H.forEach((h) => { if (h.padre === b.nombre) h.padre = b.padre || null; });
  H.splice(i, 1);
  const pe = S.rig.pesos;
  pe.indices = pe.indices.map((x) => {
    if (x === i) { const destino = padreIdx >= 0 ? padreIdx : 0; return destino > i ? destino - 1 : destino; }
    return x > i ? x - 1 : x;
  });
  // fusiona índices repetidos por vértice
  for (let o = 0; o < pe.indices.length; o += 4) for (let j = 0; j < 4; j++) for (let k = j + 1; k < 4; k++)
    if (pe.indices[o + j] === pe.indices[o + k] && pe.valores[o + k] > 0) { pe.valores[o + j] += pe.valores[o + k]; pe.valores[o + k] = 0; }
  ordenarHuesos();
  S.sel = Math.max(0, Math.min(S.sel, H.length - 1));
  rehacerR(); panelHueso();
  estado(`Hueso "${b.nombre}" borrado; sus pesos pasaron a ${b.padre || "otro hueso"}`, "ok");
}

cv.addEventListener("contextmenu", (e) => e.preventDefault());
cv.addEventListener("pointerdown", (e) => {
  if (!S.rig) return;
  cv.setPointerCapture(e.pointerId);
  const p = aRig(e.clientX, e.clientY);
  if (e.button === 1 || S.espacio) { S.arrastre = { tipo: "vista", x: e.clientX, y: e.clientY, v: { ...S.vista } }; return; }
  if (S.pestana === "animar") { AN.down(e, p); return; }
  if (S.modo === "mover") {
    const ex = extremoCerca(p);
    if (ex) { recordar(); S.sel = ex.i; panelHueso(); S.arrastre = { tipo: "extremo", grupo: e.shiftKey ? [{ i: ex.i, c: ex.c }] : ex.grupo }; return; }
    const h = huesoCerca(p);
    if (h >= 0) { S.sel = h; S.pesosVista = null; panelHueso(); }
  } else if (S.modo === "agregar") {
    const ex = extremoCerca(p);
    const a = ex ? ex.pt : p;
    const padre = ex ? S.rig.huesos[ex.i].nombre : (S.rig.huesos[S.sel] || {}).nombre || null;
    S.arrastre = { tipo: "nuevo", a, b: a, padre };
  } else if (S.modo === "borrar") {
    const h = huesoCerca(p);
    if (h >= 0) borrarHueso(h);
  } else if (S.modo === "pintar") {
    recordar();
    S.arrastre = { tipo: "pintar", restar: e.altKey || e.button === 2 };
    pintar(p, S.arrastre.restar);
  } else if (S.modo === "ik") {
    const h = huesoCerca(p);
    if (h >= 0 && e.shiftKey) { S.sel = h; panelHueso(); }
  }
});
cv.addEventListener("pointermove", (e) => {
  const p = aRig(e.clientX, e.clientY);
  S.raton = p;
  if (S.pestana === "animar" && !S.arrastre) { AN.move(e, p); return; }
  if (S.modo === "ik") S.ikObjetivo = p;
  const a = S.arrastre;
  if (!a) return;
  if (a.tipo === "vista") { S.vista.x = a.v.x + (e.clientX - a.x) * devicePixelRatio; S.vista.y = a.v.y + (e.clientY - a.y) * devicePixelRatio; }
  else if (a.tipo === "extremo") { for (const { i, c } of a.grupo) S.rig.huesos[i][c] = [Math.round(p[0] * 10) / 10, Math.round(p[1] * 10) / 10]; rehacerR(); }
  else if (a.tipo === "nuevo") a.b = p;
  else if (a.tipo === "pintar") pintar(p, a.restar);
});
cv.addEventListener("pointerup", () => {
  if (S.pestana === "animar" && !S.arrastre) { AN.up(); return; }
  const a = S.arrastre;
  S.arrastre = null;
  if (a && a.tipo === "nuevo" && dist(a.a, a.b) > 6 / S.vista.z) {
    recordar();
    let n = S.rig.huesos.length + 1, nombre;
    do nombre = `hueso_${n++}`; while (S.rig.huesos.some((h) => h.nombre === nombre));
    S.rig.huesos.push({ nombre, padre: a.padre, inicio: a.a.map((x) => Math.round(x * 10) / 10), fin: a.b.map((x) => Math.round(x * 10) / 10) });
    ordenarHuesos();
    S.sel = S.rig.huesos.findIndex((h) => h.nombre === nombre);
    rehacerR(); panelHueso();
    estado(`"${nombre}" agregado. Pulsa "Recalcular pesos" (o "Remallar" si sale de la figura) para que mueva la malla.`, "ok");
  }
});
cv.addEventListener("wheel", (e) => {
  e.preventDefault();
  const r = cv.getBoundingClientRect(), mx = (e.clientX - r.left) * devicePixelRatio, my = (e.clientY - r.top) * devicePixelRatio;
  const f = Math.exp(-e.deltaY * 0.0015);
  S.vista.x = mx - (mx - S.vista.x) * f; S.vista.y = my - (my - S.vista.y) * f; S.vista.z *= f;
}, { passive: false });
cv.addEventListener("dblclick", encuadrar);

// ------------------------------------------------------------------ botones y teclado
document.querySelectorAll("[data-modo]").forEach((b) => b.onclick = () => modo(b.dataset.modo));
function modo(m) {
  S.modo = m;
  document.querySelectorAll("[data-modo]").forEach((b) => b.classList.toggle("activo", b.dataset.modo === m));
  if (m !== "ik") S.ikObjetivo = null;
  estado({ mover: "Arrastra articulaciones (Mayús: solo un extremo). Clic en un hueso para elegirlo.",
    agregar: "Arrastra desde un extremo (o desde cualquier punto: hijo del seleccionado).",
    borrar: "Toca un hueso para borrarlo.", pintar: "Pinta el peso del hueso seleccionado. Alt o clic derecho: restar.",
    ik: "El extremo del hueso seleccionado sigue al puntero (Mayús+clic: elegir otro hueso)." }[m]);
}
window.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !document.querySelector("dialog[open]")) { e.preventDefault(); salir(); return; }
  if (e.target.matches("input, select, textarea") || document.querySelector("dialog[open]")) return;
  if (e.key === "?") { $("#dlg-ayuda").showModal(); return; }
  if ((e.ctrlKey || e.metaKey) && e.key === "s") { e.preventDefault(); guardarTodo(); return; }
  if (S.pestana === "animar") { if (AN.tecla(e)) e.preventDefault(); return; }
  if (e.code === "Space") { S.espacio = true; e.preventDefault(); }
  if ((e.ctrlKey || e.metaKey) && e.key === "z") { e.preventDefault(); deshacer(); }
  else if ((e.ctrlKey || e.metaKey) && e.key === "s") { e.preventDefault(); guardar(); }
  else if (!e.ctrlKey) ({ v: "mover", a: "agregar", x: "borrar", b: "pintar", i: "ik" })[e.key] && modo(({ v: "mover", a: "agregar", x: "borrar", b: "pintar", i: "ik" })[e.key]);
  if (e.key === "Delete" && S.rig) borrarHueso(S.sel);
});
window.addEventListener("keyup", (e) => { if (e.code === "Space") S.espacio = false; });
window.addEventListener("beforeunload", (e) => { if (!saliendo && (S.sucio || (AN && AN.sucio()))) { e.preventDefault(); e.returnValue = ""; } });

function deshacer() { const r = S.historial.pop(); if (!r) return; S.rig = r; rehacerR(); S.sel = Math.min(S.sel, r.huesos.length - 1); panelHueso(); estado("Deshecho"); }
$("#b-deshacer").onclick = () => (S.pestana === "animar" ? AN.deshacer() : deshacer());

async function guardar() {
  if (!S.rig) return;
  try {
    estado("Guardando…");
    await api(`/api/rig/${S.id}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(S.rig) });
    S.sucio = false;
    estado("Rig guardado", "ok");
    semaforo();
    avisarPadre({ tipo: "rig-guardado", rig: S.id });
    return true;
  } catch (e) { estado("No se pudo guardar: " + e.message, "mal"); return false; }
}
async function guardarTodo() {
  let ok = true;
  if (S.pestana === "animar") ok = await AN.guardar();
  if (S.sucio) ok = (await guardar()) && ok;
  else if (S.pestana !== "animar") ok = await guardar();
  return ok;
}
$("#b-guardar").onclick = guardarTodo;

// ------------------------------------------------------------------ pestañas, salida y ayuda
function pestana(p) {
  S.pestana = p;
  document.body.classList.toggle("animar", p === "animar");
  for (const b of document.querySelectorAll("[data-pestana]")) b.setAttribute("aria-pressed", String(b.dataset.pestana === p));
  $("#mg-vista").textContent = p === "animar" ? "Animar" : "Rig";
  $("#b-guardar").title = p === "animar" ? "Guardar la animación (Ctrl+S)" : "Guardar el rig (Ctrl+S)";
  S.jugando = false; S.ikObjetivo = null;
  const q = new URLSearchParams(location.search);
  if (p === "animar") q.set("modo", "animar"); else q.delete("modo");
  history.replaceState(null, "", "?" + q.toString());
  if (p === "animar" && S.rig) AN.activar();
  setTimeout(() => { S._encuadrado = false; }, 30);
}
document.querySelectorAll("[data-pestana]").forEach((b) => b.onclick = () => pestana(b.dataset.pestana));
let saliendo = false;
async function salir() {
  const sucio = S.sucio || (AN && AN.sucio());
  if (sucio) {
    const d = $("#dlg-salir");
    $("#salir-msg").textContent = "Hay cambios sin guardar en " + [S.sucio && "el rig", AN.sucio() && "la animación"].filter(Boolean).join(" y ") + ".";
    d.returnValue = "";
    d.showModal();
    const r = await new Promise((ok) => d.addEventListener("close", () => ok(d.returnValue), { once: true }));
    if (r === "guardar") { if (!(await guardarTodo())) return; }
    else if (r !== "descartar") return;
  }
  saliendo = true;
  if (EN_MARCO) { avisarPadre({ tipo: "rig-cerrar", rig: S.id }); saliendo = false; return; }
  location.href = PROYECTO ? `/#${encodeURIComponent(PROYECTO)}/editor` : "/";
}
$("#b-volver").onclick = salir;
if (!EN_MARCO && !PROYECTO) $("#b-volver").lastChild.textContent = " Volver a la app";
$("#b-ayuda").onclick = () => $("#dlg-ayuda").showModal();
const AN = iniciarAnimar({ S, cv, estado, api, distSeg, avisarPadre });
window.__editorRig = { S, AN, pestana, salir, guardarTodo };

// ------------------------------------------------------------------ semáforo de calidad (GET /api/rig/{id}/calidad)
const SEM = { listo: ["ok", "circle-check", "Listo"], revisa: ["warn", "triangle-alert", "Revisa"], no_apto: ["err", "circle-alert", "No apto"] };
async function semaforo() {
  const el = $("#semaforo");
  if (!S.id) return;
  el.hidden = false; el.className = "chip"; el.innerHTML = '<span class="giro"></span> Calidad…';
  try {
    const q = await api(`/api/rig/${S.id}/calidad`);
    S.calidad = q;
    const [cls, ico, txt] = SEM[q.estado] || SEM.revisa;
    el.className = "chip " + cls;
    el.innerHTML = window.DEVEYES.icono(ico, 13) + " " + txt;
    const malas = Object.entries(q.animaciones || {}).filter(([, v]) => !v.ok).map(([k, v]) => `${k} (hasta ${Math.round((v.amplitud_segura || 0) * 100)} %)`);
    el.title = [q.mensaje, ...q.huesos.map((h) => `• ${h.hueso}: ${h.problema}. ${h.sugerencia}.`),
      malas.length ? "Se suavizan solas: " + malas.join(", ") : "", q.aviso_persona || "",
      q.metodo !== "piezas" && S.rig.tipo !== "objeto" ? "Consejo: pulsa Remallar para rehacerlo por piezas (sin membranas ni astillas)." : ""].filter(Boolean).join("\n");
    S.huesosMal = new Set(q.huesos.flatMap((h) => h.hueso.split(", ")));
    if (q.aviso_persona && !S._avisoPersona) { S._avisoPersona = true; estado(q.aviso_persona, "mal"); }
  } catch (e) { el.className = "chip"; el.textContent = "Calidad: n/d"; el.title = e.message; }
}

// rigs hechos con la versión anterior (malla única): ofrecer regenerarlos (POST /api/rig/{id}/regenerar)
function ofrecerRegenerar() {
  const d = $("#dlg-regenerar");
  if (d.open) return;
  d.returnValue = "";
  d.showModal();
  d.addEventListener("close", async () => {
    if (d.returnValue !== "regenerar") return;
    try {
      estado("Regenerando con la versión nueva (pose, piezas, relleno y prueba de calidad)…");
      const r = await api(`/api/rig/${S.id}/regenerar`, { method: "POST" });
      S.sucio = false;
      await abrir(S.id);
      avisarPadre({ tipo: "rig-guardado", rig: S.id });
      estado(`Regenerado: ${r.estilo || ""} ${r.vista || ""}. ${(r.calidad || {}).mensaje || ""}`, (r.calidad || {}).estado === "no_apto" ? "mal" : "ok");
    } catch (e) { estado("No se pudo regenerar: " + e.message, "mal"); }
  }, { once: true });
}

async function recalcular(remallar) {
  try {
    estado(remallar ? "Rehaciendo malla y pesos…" : "Calculando pesos (difusión de calor)…");
    const rig = await api(`/api/rig/${S.id}/pesos`, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ rig: S.rig, remallar, metodo: S.rig.tipo === "objeto" ? "calor" : "piezas" }) });
    recordar();
    if (rig.textura !== S.rig.textura) {
      const img = new Image();
      img.src = `/api/rig/${S.id}/archivo/${rig.textura}?v=${Date.now()}`;
      await img.decode();
      S.img = img;
    }
    S.rig = rig; rehacerR(); panelHueso();
    if (rig.calidad) estado(`Listo: ${rig.malla.vertices.length / 2} vértices, ${rig.calidad.mensaje} Guarda para conservarlo.`, "ok");
    estado(`Listo: ${rig.malla.vertices.length / 2} vértices. Guarda para conservarlo.`, "ok");
  } catch (e) { estado("Error: " + e.message, "mal"); }
}
$("#b-pesos").onclick = () => recalcular(false);
$("#b-remallar").onclick = () => recalcular(true);

$("#lista").onchange = (e) => e.target.value && abrir(e.target.value).catch((er) => estado(er.message, "mal"));
const iconoA = () => { $("#a-play").innerHTML = window.DEVEYES.icono(S.jugando ? "pause" : "play", 16) + (S.jugando ? " Pausa" : " Reproducir"); };
$("#a-play").onclick = () => {
  S.jugando = !S.jugando;
  if (S.jugando) S.t0 = performance.now();
  iconoA();
};
$("#a-reposo").onclick = () => { S.jugando = false; iconoA(); };
for (const [id, out] of [["#p-radio", "#p-radio-v"], ["#p-fuerza", "#p-fuerza-v"], ["#a-vel", "#a-vel-v"], ["#a-amp", "#a-amp-v"]])
  $(id).oninput = () => { $(out).textContent = $(id).value; };
["#v-pesos", "#v-malla", "#v-huesos"].forEach((s) => $(s).onchange = () => {});

$("#b-nuevo").onclick = () => $("#dlg-nuevo").showModal();
$("#dlg-nuevo").addEventListener("close", async () => {
  if ($("#dlg-nuevo").returnValue !== "ok") return;
  const f = $("#n-archivo").files[0];
  if (!f) return;
  const fd = new FormData();
  fd.append("archivo", f);
  if ($("#n-nombre").value) fd.append("nombre", $("#n-nombre").value);
  fd.append("tipo", $("#n-tipo").value);
  if ($("#n-cuadro").value !== "") fd.append("cuadro", $("#n-cuadro").value);
  fd.append("n_huesos", $("#n-huesos").value || 6);
  fd.append("raiz", $("#n-raiz").value);
  try {
    estado("Creando rig (quitar fondo → pose con IA → malla → pesos)…");
    const r = await api("/api/rig/crear", { method: "POST", body: fd });
    S.sucio = false;
    await cargarLista(r.id);
    estado(`Rig "${r.id}" creado: ${r.tipo}, ${r.huesos} huesos`, "ok");
  } catch (e) { estado("No se pudo crear: " + e.message, "mal"); }
});

cargarLista().then(() => { if (QS.get("modo") === "animar") pestana("animar"); }).catch((e) => estado("No hay API de rigs: " + e.message, "mal"));
requestAnimationFrame(dibujar);
