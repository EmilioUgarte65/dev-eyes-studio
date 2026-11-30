// Pestaña "Animar" del editor de huesos: biblioteca de clips (de-anim), línea de tiempo por hueso con keyframes,
// rotar / IK / raíz con autokey, títere en tiempo real, papel cebolla, copiar/pegar/espejo, video (mocap), IA y
// combinar. Usa el mismo núcleo que el actor rig2d (nucleo.js + clips.js), así que lo que ves es lo que se renderiza.
import { articulaciones, deformar, dibujarMalla, ik, matrices, nuevaPose } from "./nucleo.js";
import { EASE_NOMBRES, deltaClip, intercambiarLados, limitar, mapaHuesos, muestrear, reducir, suavizar, tiempoClip, valorPista } from "./clips.js";

const $ = (s) => document.querySelector(s);
const clon = (o) => JSON.parse(JSON.stringify(o));
const FPS = 30, snap = (t) => Math.round(t * FPS) / FPS;
const RAIZ = ["dx", "dy", "giro", "ex", "ey"];

export function iniciarAnimar(E) {
  const { S, cv, estado, api } = E;
  const qs = new URLSearchParams(location.search);
  const proyecto = qs.get("proyecto") || "";
  const A = { clip: null, id: null, ambito: "global", t: 0, jugando: false, tBase: 0, t0: 0, modo: "rotar", arr: null,
    kf: null, fila: -1, porta: null, sucio: false, lista: [], hist: [], grab: null, lt: null };

  // ------------------------------------------------------------------ utilidades del clip
  const R = () => S.R;
  const f = () => (S.R && S.R.frente < 0 ? -1 : 1);
  function pistaDe(i) { // nombre de pista para el hueso i del rig (estándar si se puede)
    const m = mapaHuesos(S.R);
    for (const [std, j] of m) if (j === i) return std;
    return S.R.huesos[i].nombre;
  }
  function recordar() { if (A.clip) { A.hist.push(clon(A.clip)); if (A.hist.length > 80) A.hist.shift(); } A.sucio = true; }
  function invalidar() { A.clip = { ...A.clip, pistas: { ...A.clip.pistas }, raiz: { ...A.clip.raiz } }; }
  function valor(pista, t) { const k = pistaKeys(pista); return k ? valorPista(k, t, A.clip.easing || "curva") : (pista === "ex" || pista === "ey" ? 1 : 0); }
  function pistaKeys(p) { return RAIZ.includes(p) ? A.clip.raiz[p] : A.clip.pistas[p]; }
  function ponerClave(pista, v, t = A.t) {
    t = Math.min(A.clip.duracion, Math.max(0, snap(t)));
    const esRaiz = RAIZ.includes(pista), cont = esRaiz ? A.clip.raiz : A.clip.pistas;
    if (!esRaiz) v = limitar(pista, v);
    let keys = cont[pista];
    if (!keys) { keys = cont[pista] = []; invalidar(); }
    const j = keys.findIndex((k) => Math.abs(k[0] - t) < 1e-3);
    const kv = Math.round(v * 1000) / 1000;
    if (j >= 0) keys[j][1] = kv; else { keys.push([t, kv]); keys.sort((a, b) => a[0] - b[0]); }
  }
  function tiempos() { // todos los tiempos con keyframe
    const s = new Set();
    for (const k of [...Object.values(A.clip.pistas), ...Object.values(A.clip.raiz)]) k.forEach((x) => s.add(Math.round(x[0] * 1000) / 1000));
    return [...s].sort((a, b) => a - b);
  }
  function tiempoVista() {
    if (!A.jugando) return A.t;
    const tt = A.tBase + (performance.now() - A.t0) / 1000 * (+$("#c-vel").value || 1);
    if (!A.clip.bucle && tt >= A.clip.duracion && !A.grab) { A.jugando = false; A.t = A.clip.duracion; iconoPlay(); return A.t; }
    return A.grab ? Math.min(A.clip.duracion, tt) : tiempoClip(A.clip, tt, true);
  }
  function poseEn(t) {
    const pose = nuevaPose(S.R);
    if (!A.clip) return pose;
    const d = deltaClip(S.R, A.clip, Math.min(A.clip.duracion, Math.max(0, t)));
    for (let i = 0; i < pose.rot.length; i++) { pose.rot[i] += d.rot[i]; pose.sl[i] += d.sl[i]; pose.sa[i] += d.sa[i]; }
    pose.dx += d.dx; pose.dy += d.dy; pose.giro += d.giro; pose.ex += d.ex; pose.ey += d.ey;
    return pose;
  }

  // ------------------------------------------------------------------ vista: pose, cebolla y extras
  function pose() {
    if (!A.clip) return nuevaPose(S.R);
    A.t = tiempoVista();
    const p = poseEn(A.t);
    if (A.arr && A.arr.vivo) A.arr.vivo(p);
    if (A.grab) grabarCuadro(p);
    return p;
  }
  function dibujarDebajo(ctx) { // papel cebolla: pose del keyframe anterior y del siguiente
    if (!A.clip || A.jugando || !$("#v-cebolla").checked) return;
    const ts = tiempos(), prev = [...ts].reverse().find((x) => x < A.t - 1e-3), sig = ts.find((x) => x > A.t + 1e-3);
    for (const [t, col] of [[prev, "106,168,255"], [sig, "61,214,140"]]) {
      if (t === undefined) continue;
      const M = matrices(S.R, poseEn(t));
      ctx.save(); ctx.globalAlpha = 0.2;
      dibujarMalla(ctx, S.R, S.img, deformar(S.R, M), 1);
      ctx.restore();
      ctx.save(); ctx.strokeStyle = `rgba(${col},0.85)`; ctx.lineWidth = 3 / S.vista.z; ctx.beginPath();
      for (const j of articulaciones(S.R, M)) { ctx.moveTo(j.inicio[0], j.inicio[1]); ctx.lineTo(j.fin[0], j.fin[1]); }
      ctx.stroke(); ctx.restore();
    }
  }
  function dibujarEncima(ctx, M) {
    if (A.modo === "ik" || A.modo === "titere") { // tiradores de manos y pies
      const J = articulaciones(S.R, M), g = 7 / S.vista.z;
      efectores().forEach((i) => { const p = J[i].fin; ctx.beginPath(); ctx.arc(p[0], p[1], g, 0, 7); ctx.fillStyle = A.grab && A.grab.i === i ? "#FF4D5E" : "rgba(245,184,46,.9)"; ctx.fill(); ctx.strokeStyle = "#111"; ctx.lineWidth = 1.5 / S.vista.z; ctx.stroke(); });
    }
    dibujarLinea();
  }
  function efectores() {
    const out = [];
    S.R.huesos.forEach((b, i) => { if (!S.R.huesos.some((h) => h.padre === i)) out.push(i); });
    return out;
  }

  // ------------------------------------------------------------------ edición en el lienzo
  function huesoPosado(p, M) {
    const J = articulaciones(S.R, M);
    let mejor = -1, d0 = 16 / S.vista.z;
    J.forEach((j, i) => { const d = E.distSeg(p, j.inicio, j.fin); if (d < d0) { d0 = d; mejor = i; } });
    return mejor;
  }
  function extremoPosado(p, M) {
    const J = articulaciones(S.R, M);
    let mejor = -1, d0 = 18 / S.vista.z;
    for (const i of efectores()) { const d = Math.hypot(J[i].fin[0] - p[0], J[i].fin[1] - p[1]); if (d < d0) { d0 = d; mejor = i; } }
    return mejor;
  }
  function cadenaIK(i) { // agarra la punta del hueso i; mueve i y su padre (y el abuelo si i es mano/pie)
    const n = S.R.huesos[i].nombre, corta = /^(mano|pie)/.test(n) ? 3 : 2;
    return { hueso: n, cadena: S.rig.tipo === "objeto" ? 99 : corta };
  }
  function aplicarIK(p, i, objetivo) {
    const antes = Float32Array.from(p.rot);
    const { hueso, cadena } = cadenaIK(i);
    ik(S.R, p, hueso, objetivo, cadena);
    const cambios = [];
    p.rot.forEach((r, j) => { if (Math.abs(r - antes[j]) > 1e-4) cambios.push([j, r - antes[j]]); });
    return cambios;
  }

  function down(e, p) {
    if (!A.clip) nueva(true);
    if (A.jugando && A.modo !== "titere") pausar();
    const M = matrices(S.R, poseEn(A.t));
    if (A.modo === "rotar") {
      const i = huesoPosado(p, M);
      if (i < 0) return false;
      A.fila = i; S.sel = i;
      const J = articulaciones(S.R, M)[i];
      recordar();
      const pista = pistaDe(i), v0 = valor(pista, A.t), a0 = Math.atan2(p[1] - J.inicio[1], p[0] - J.inicio[0]);
      A.arr = { tipo: "rotar", mover: (q) => {
        let d = (Math.atan2(q[1] - J.inicio[1], q[0] - J.inicio[0]) - a0) * 180 / Math.PI;
        d = ((d + 540) % 360) - 180;
        ponerClave(pista, v0 + d * f());
      } };
      return true;
    }
    if (A.modo === "raiz") {
      recordar();
      const dx0 = valor("dx", A.t), dy0 = valor("dy", A.t), al = S.R.alto;
      A.arr = { tipo: "raiz", mover: (q) => {
        if (!e.shiftKey) ponerClave("dx", dx0 + (q[0] - p[0]) / al * f());
        ponerClave("dy", dy0 + (q[1] - p[1]) / al);
      } };
      return true;
    }
    if (A.modo === "ik" || A.modo === "titere") {
      const i = extremoPosado(p, M);
      if (i < 0) return false;
      recordar();
      if (A.modo === "titere") { iniciarTitere(i, p); return true; }
      A.arr = { tipo: "ik", mover: (q) => {
        const base = poseEn(A.t);
        for (const [j, d] of aplicarIK(base, i, q)) ponerClave(pistaDe(j), valor(pistaDe(j), A.t) + d * f());
      } };
      return true;
    }
    return false;
  }
  function move(e, p) {
    if (A.grab) { A.grab.objetivo = p; return true; }
    if (!A.arr) return false;
    A.arr.mover(p);
    return true;
  }
  function up() {
    if (A.grab) { terminarTitere(); return true; }
    if (!A.arr) return false;
    A.arr = null;
    panelKf();
    return true;
  }

  // ------------------------------------------------------------------ títere (grabación en tiempo real con IK)
  function iniciarTitere(i, p) {
    A.grab = { i, objetivo: p, muestras: new Map(), t0: A.t >= A.clip.duracion - 1e-3 ? 0 : A.t };
    A.tBase = A.grab.t0; A.t0 = performance.now(); A.jugando = true; iconoPlay();
    $("#grabando").hidden = false;
  }
  function grabarCuadro(p) {
    const g = A.grab, t = A.t;
    const cambios = aplicarIK(p, g.i, g.objetivo); // aplica también a la vista
    for (const [j] of cambios) {
      const pista = pistaDe(j);
      if (!g.muestras.has(pista)) g.muestras.set(pista, []);
      g.muestras.get(pista).push([t, p.rot[j] * f() - (deltaSinPista(j))]);
    }
    if (t >= A.clip.duracion - 1e-4) terminarTitere();
  }
  function deltaSinPista() { return 0; }
  function terminarTitere() {
    const g = A.grab;
    A.grab = null; A.jugando = false; iconoPlay();
    $("#grabando").hidden = true;
    if (!g) return;
    let n = 0;
    for (const [pista, arr] of g.muestras) {
      if (arr.length < 3) continue;
      const vals = suavizar(arr.map((x) => x[1]), 3);
      const red = reducir(arr.map((x, k) => [snap(x[0]), vals[k]]), 1.0);
      const t0 = red[0][0], t1 = red[red.length - 1][0];
      const cont = A.clip.pistas;
      if (!cont[pista]) { cont[pista] = []; invalidar(); }
      A.clip.pistas[pista] = A.clip.pistas[pista].filter((k) => k[0] < t0 - 1e-3 || k[0] > t1 + 1e-3).concat(red.map((k) => [k[0], limitar(pista, k[1])])).sort((a, b) => a[0] - b[0]);
      n += red.length;
    }
    invalidar();
    A.sucio = true;
    estado(`Títere grabado: ${n} keyframes tras suavizar y reducir`, "ok");
  }

  // ------------------------------------------------------------------ línea de tiempo
  const ltc = $("#lt"), lctx = ltc.getContext("2d"), ALTO = 18, REGLA = 22, X0 = 118;
  function filas() {
    const out = [{ nombre: "Raíz", pistas: RAIZ, i: -1 }];
    S.R.huesos.forEach((b, i) => out.push({ nombre: b.nombre, pistas: [pistaDe(i)], i }));
    const usadas = new Set(out.flatMap((r) => r.pistas));
    if (A.clip) for (const p of Object.keys(A.clip.pistas)) if (!usadas.has(p)) out.push({ nombre: p, pistas: [p], i: -2 });
    return out;
  }
  const xDe = (t, W) => X0 + (W - X0 - 12) * t / Math.max(0.05, A.clip.duracion);
  const tDe = (x, W) => Math.min(A.clip.duracion, Math.max(0, (x - X0) / (W - X0 - 12) * A.clip.duracion));
  function dibujarLinea() {
    const W = ltc.parentElement.clientWidth, F = S.R ? filas() : [], H = REGLA + F.length * ALTO + 4, dpr = devicePixelRatio;
    if (ltc.width !== W * dpr || ltc.height !== H * dpr) { ltc.width = W * dpr; ltc.height = H * dpr; ltc.style.height = H + "px"; }
    const c = lctx;
    c.setTransform(dpr, 0, 0, dpr, 0, 0);
    c.fillStyle = "#16171A"; c.fillRect(0, 0, W, H);
    $("#lt-tiempo").textContent = A.clip ? `${A.t.toFixed(2)} / ${A.clip.duracion.toFixed(2)} s` : "sin animación";
    if (!A.clip) return;
    c.font = "11px Inter var, Segoe UI, sans-serif"; c.textBaseline = "middle";
    // regla
    c.fillStyle = "#1D1F23"; c.fillRect(0, 0, W, REGLA);
    const paso = A.clip.duracion > 8 ? 1 : A.clip.duracion > 3 ? 0.5 : 0.25;
    for (let t = 0; t <= A.clip.duracion + 1e-6; t += paso / 5) {
      const x = xDe(t, W), mayor = Math.abs(t / paso - Math.round(t / paso)) < 1e-6;
      c.strokeStyle = mayor ? "#5E626B" : "#3A3D44"; c.beginPath(); c.moveTo(x + 0.5, mayor ? 8 : 15); c.lineTo(x + 0.5, REGLA); c.stroke();
      if (mayor) { c.fillStyle = "#A9ACB4"; c.fillText(t.toFixed(t % 1 ? 2 : 0), x + 3, 8); }
    }
    for (const ev of A.clip.eventos || []) { const x = xDe(ev.t, W); c.fillStyle = "#6AA8FF"; c.fillRect(x - 1, 0, 2, 6); }
    F.forEach((r, k) => {
      const y = REGLA + k * ALTO;
      c.fillStyle = r.i === A.fila || (r.i === -1 && A.fila === -1 && A.kf?.fila === 0) ? "rgba(245,184,46,.10)" : k % 2 ? "#18191C" : "#16171A";
      c.fillRect(0, y, W, ALTO);
      c.fillStyle = r.i === S.sel && r.i >= 0 ? "#F5B82E" : "#A9ACB4";
      c.fillText(r.nombre, 8, y + ALTO / 2);
      const ts = new Set();
      for (const p of r.pistas) (pistaKeys(p) || []).forEach((kf) => ts.add(Math.round(kf[0] * 1000) / 1000));
      for (const t of ts) {
        const x = xDe(t, W), sel = A.kf && A.kf.fila === k && Math.abs(A.kf.t - t) < 1e-3;
        c.fillStyle = sel ? "#F5B82E" : "#ECEDEF"; c.strokeStyle = "#0E0F11";
        c.beginPath(); c.moveTo(x, y + 3); c.lineTo(x + 5, y + 9); c.lineTo(x, y + 15); c.lineTo(x - 5, y + 9); c.closePath(); c.fill(); c.stroke();
      }
    });
    c.strokeStyle = "#2A2C31"; c.beginPath(); c.moveTo(X0 - 6.5, 0); c.lineTo(X0 - 6.5, H); c.stroke();
    const xp = xDe(A.t, W);
    c.strokeStyle = "#FF4D5E"; c.lineWidth = 2; c.beginPath(); c.moveTo(xp, 0); c.lineTo(xp, H); c.stroke(); c.lineWidth = 1;
    c.fillStyle = "#FF4D5E"; c.beginPath(); c.moveTo(xp - 6, 0); c.lineTo(xp + 6, 0); c.lineTo(xp, 8); c.fill();
  }
  function kfEn(x, y) {
    const W = ltc.clientWidth, k = Math.floor((y - REGLA) / ALTO), F = filas();
    if (k < 0 || k >= F.length) return { fila: k, kf: null };
    let mejor = null;
    for (const p of F[k].pistas) for (const kf of pistaKeys(p) || []) { const d = Math.abs(xDe(kf[0], W) - x); if (d < 7 && (!mejor || d < mejor.d)) mejor = { d, t: kf[0] }; }
    return { fila: k, kf: mejor ? { fila: k, t: mejor.t } : null };
  }
  ltc.addEventListener("pointerdown", (e) => {
    if (!A.clip) return;
    ltc.setPointerCapture(e.pointerId);
    const r = ltc.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top, W = ltc.clientWidth;
    pausar();
    const { fila, kf } = kfEn(x, y);
    const F = filas();
    if (fila >= 0 && fila < F.length) { A.fila = F[fila].i; if (F[fila].i >= 0) S.sel = F[fila].i; }
    if (y > REGLA && kf) {
      A.kf = kf; A.t = kf.t; recordar();
      A.ltArr = { tipo: "mover", fila, t: kf.t };
    } else { A.kf = null; A.t = snap(tDe(x, W)); A.ltArr = { tipo: "cabezal" }; }
    panelKf();
  });
  ltc.addEventListener("pointermove", (e) => {
    const a = A.ltArr;
    if (!a) return;
    const r = ltc.getBoundingClientRect(), W = ltc.clientWidth, t = snap(tDe(e.clientX - r.left, W));
    if (a.tipo === "cabezal") { A.t = t; return; }
    if (Math.abs(t - a.t) < 1e-3) return;
    for (const p of filas()[a.fila].pistas) {
      const ks = pistaKeys(p);
      if (!ks || ks.some((k) => Math.abs(k[0] - t) < 1e-3)) continue;
      const k = ks.find((k) => Math.abs(k[0] - a.t) < 1e-3);
      if (k) { k[0] = t; ks.sort((x, y) => x[0] - y[0]); }
    }
    a.t = t; A.kf = { fila: a.fila, t }; A.t = t;
  });
  ltc.addEventListener("pointerup", () => { A.ltArr = null; });
  ltc.addEventListener("dblclick", (e) => {
    if (!A.clip) return;
    const r = ltc.getBoundingClientRect(), W = ltc.clientWidth, y = e.clientY - r.top;
    const k = Math.floor((y - REGLA) / ALTO), F = filas();
    if (k < 0 || k >= F.length) return;
    recordar();
    A.t = snap(tDe(e.clientX - r.left, W));
    for (const p of F[k].pistas) if (F[k].i !== -1 || pistaKeys(p)) ponerClave(p, valor(p, A.t));
    if (F[k].i === -1 && !RAIZ.some((p) => pistaKeys(p))) ponerClave("dy", 0);
    A.kf = { fila: k, t: A.t };
    panelKf();
  });

  function panelKf() {
    const sel = $("#k-ease");
    if (!A.kf || !A.clip) { sel.value = ""; sel.disabled = true; return; }
    sel.disabled = false;
    const p = filas()[A.kf.fila].pistas.find((x) => pistaKeys(x));
    const k = p && pistaKeys(p).find((x) => Math.abs(x[0] - A.kf.t) < 1e-3);
    sel.value = (k && k[2]) || "";
  }

  // ------------------------------------------------------------------ panel del clip
  function llenarSelect(sel, opciones) { sel.innerHTML = ""; for (const [v, t] of opciones) sel.add(new Option(t, v)); }
  llenarSelect($("#c-ease"), EASE_NOMBRES.map((n) => [n, n === "curva" ? "curva (suave por los keyframes)" : n]));
  llenarSelect($("#k-ease"), [["", "(la del clip)"], ...EASE_NOMBRES.map((n) => [n, n])]);
  if (proyecto) $("#c-ambito").add(new Option("Este proyecto", proyecto));
  function panelClip() {
    const c = A.clip;
    $("#c-nombre").value = c ? c.nombre || "" : "";
    $("#c-dur").value = c ? c.duracion : "";
    $("#c-bucle").checked = !!(c && c.bucle);
    $("#c-ease").value = c ? c.easing || "curva" : "curva";
    $("#c-ambito").value = A.ambito === "proyecto" ? proyecto : "";
    const n = c ? Object.values(c.pistas).reduce((a, k) => a + k.length, 0) + Object.values(c.raiz).reduce((a, k) => a + k.length, 0) : 0;
    $("#an-info").textContent = c ? `${c.origen || "poses"} · ${Object.keys(c.pistas).length} pistas · ${n} keyframes` +
      (c.predeterminada ? " · predeterminada (se guarda como copia)" : "") : "Elige una animación o crea una nueva.";
    panelKf();
  }
  $("#c-nombre").onchange = (e) => { if (A.clip) { A.clip.nombre = e.target.value; A.sucio = true; } };
  $("#c-bucle").onchange = (e) => { if (A.clip) { recordar(); A.clip.bucle = e.target.checked; } };
  $("#c-ease").onchange = (e) => { if (A.clip) { recordar(); A.clip.easing = e.target.value; } };
  $("#c-dur").onchange = (e) => {
    const d = Math.max(0.1, +e.target.value || 1);
    if (!A.clip) return;
    recordar();
    const k = d / A.clip.duracion;
    for (const ks of [...Object.values(A.clip.pistas), ...Object.values(A.clip.raiz)]) ks.forEach((x) => { x[0] = Math.round(x[0] * k * 1e4) / 1e4; });
    (A.clip.eventos || []).forEach((ev) => { ev.t *= k; });
    if (A.clip.bucle_desde) A.clip.bucle_desde *= k;
    A.clip.duracion = d; A.t = Math.min(A.t, d);
    estado(`Duración ${d} s (keyframes escalados)`, "ok");
  };
  $("#k-ease").onchange = (e) => {
    if (!A.kf) return;
    recordar();
    for (const p of filas()[A.kf.fila].pistas) {
      const k = (pistaKeys(p) || []).find((x) => Math.abs(x[0] - A.kf.t) < 1e-3);
      if (k) { if (e.target.value) k[2] = e.target.value; else k.length = 2; }
    }
  };
  function poseCabezal() { const m = muestrear(A.clip, A.t), o = {}; for (const [k, v] of Object.entries(m)) o[k] = v; return o; }
  function pegar(p) {
    for (const [k, v] of Object.entries(p)) ponerClave(k[0] === "$" ? k.slice(1) : k, v);
  }
  $("#k-copiar").onclick = () => { if (!A.clip) return; A.porta = poseCabezal(); estado(`Pose copiada (t = ${A.t.toFixed(2)} s)`, "ok"); };
  $("#k-pegar").onclick = () => { if (!A.clip || !A.porta) return estado("Primero copia una pose", "mal"); recordar(); pegar(A.porta); estado("Pose pegada", "ok"); };
  $("#k-espejo").onclick = () => {
    if (!A.clip) return;
    recordar();
    const p = poseCabezal(), huesos = {}, raiz = {};
    for (const [k, v] of Object.entries(p)) (k[0] === "$" ? raiz : huesos)[k] = v;
    const esp = intercambiarLados(huesos);
    for (const k of Object.keys(huesos)) if (!(k in esp)) esp[k] = 0;
    for (const k of Object.keys(esp)) if (/_[id](\.|$)/.test(k) && !A.clip.pistas[k]) A.clip.pistas[k] = [];
    invalidar();
    pegar(esp);
    for (const k of Object.keys(A.clip.pistas)) if (!A.clip.pistas[k].length) delete A.clip.pistas[k];
    estado("Espejo izquierda-derecha aplicado en el cabezal", "ok");
  };
  $("#k-clave").onclick = () => {
    if (!A.clip) return;
    recordar();
    S.R.huesos.forEach((b, i) => ponerClave(pistaDe(i), valor(pistaDe(i), A.t)));
    ponerClave("dy", valor("dy", A.t));
    estado(`Keyframe de todos los huesos en ${A.t.toFixed(2)} s`, "ok");
  };
  function borrarClave() {
    if (!A.kf || !A.clip) return;
    recordar();
    for (const p of filas()[A.kf.fila].pistas) {
      const cont = RAIZ.includes(p) ? A.clip.raiz : A.clip.pistas;
      if (!cont[p]) continue;
      cont[p] = cont[p].filter((k) => Math.abs(k[0] - A.kf.t) >= 1e-3);
      if (!cont[p].length) delete cont[p];
    }
    invalidar(); A.kf = null; panelKf();
  }
  $("#k-borrar").onclick = borrarClave;

  // ------------------------------------------------------------------ transporte
  function iconoPlay() { $("#lt-play").innerHTML = window.DEVEYES.icono(A.jugando ? "pause" : "play", 16); }
  function reproducir() { if (!A.clip) return; if (!A.clip.bucle && A.t >= A.clip.duracion - 1e-3) A.t = 0; A.tBase = A.t; A.t0 = performance.now(); A.jugando = true; iconoPlay(); }
  function pausar() { if (A.jugando) { A.t = snap(tiempoVista()); A.jugando = false; iconoPlay(); } }
  $("#lt-play").onclick = () => (A.jugando ? pausar() : reproducir());
  $("#lt-inicio").onclick = () => { pausar(); A.t = 0; };
  const saltar = (dir) => { if (!A.clip) return; pausar(); const ts = tiempos(); const t = dir < 0 ? [...ts].reverse().find((x) => x < A.t - 1e-3) : ts.find((x) => x > A.t + 1e-3); if (t !== undefined) A.t = t; };
  $("#lt-prev").onclick = () => saltar(-1);
  $("#lt-sig").onclick = () => saltar(1);
  document.querySelectorAll("[data-amodo]").forEach((b) => b.onclick = () => modo(b.dataset.amodo));
  function modo(m) {
    A.modo = m;
    document.querySelectorAll("[data-amodo]").forEach((b) => b.classList.toggle("activo", b.dataset.amodo === m));
    estado({ rotar: "Arrastra un hueso para girarlo: se crea un keyframe en el cabezal.",
      ik: "Arrastra una mano o un pie (puntos ámbar): el brazo o la pierna se doblan solos.",
      raiz: "Arrastra para mover todo el cuerpo (Mayús: solo vertical).",
      titere: "Títere: arrastra una mano o un pie; el tiempo corre y se graba hasta que sueltes." }[m]);
  }

  // ------------------------------------------------------------------ biblioteca
  async function cargarLista(elegir) {
    if (!S.id) return;
    try {
      A.lista = await api(`/api/rig/animaciones?rig=${encodeURIComponent(S.id)}${proyecto ? "&proyecto=" + encodeURIComponent(proyecto) : ""}`);
    } catch (e) { A.lista = []; estado("No hay API de animaciones: " + e.message, "mal"); }
    pintarLista();
    if (elegir) await abrirClip(elegir);
  }
  function pintarLista() {
    const q = $("#bib-buscar").value.trim().toLowerCase(), ul = $("#bib");
    ul.innerHTML = "";
    for (const a of A.lista) {
      if (q && !(a.nombre + " " + a.id + " " + a.etiquetas.join(" ")).toLowerCase().includes(q)) continue;
      const li = document.createElement("li");
      li.className = a.id === A.id ? "sel" : "";
      li.title = `${a.nombre} · ${a.duracion.toFixed(2)} s${a.bucle ? " · bucle" : ""}${a.descripcion ? "\n" + a.descripcion : ""}`;
      li.innerHTML = `${a.preview_url ? `<img loading="lazy" alt="" src="${a.preview_url}">` : "<img alt=''>"}` +
        `<div class="nom">${a.nombre}<small>${a.duracion.toFixed(1)} s · ${a.origen || a.tipo_rig}</small></div>` + (a.ambito === "proyecto" ? `<span class="amb">proyecto</span>` : "");
      li.onclick = () => abrirClip(a.id);
      ul.appendChild(li);
    }
  }
  $("#bib-buscar").oninput = pintarLista;
  async function abrirClip(id) {
    if (A.sucio && A.clip && !confirm("La animación actual tiene cambios sin guardar. ¿Abrir otra?")) return;
    const c = await api(`/api/rig/animaciones/${id}${proyecto ? "?proyecto=" + encodeURIComponent(proyecto) : ""}`);
    const amb = c.ambito;
    delete c.ambito; delete c.ruta;
    ponerClip(c, id, amb);
    reproducir();
  }
  function ponerClip(c, id, ambito = "global") {
    c.pistas = c.pistas || {}; c.raiz = c.raiz || {};
    Object.assign(A, { clip: c, id, ambito, t: 0, kf: null, hist: [], sucio: !id });
    pintarLista(); panelClip();
    estado(`${c.nombre}: ${c.duracion.toFixed(2)} s${c.bucle ? ", en bucle" : ""}`, "ok");
  }
  function nueva(silencio) {
    const c = { formato: "de-anim", version: 1, nombre: "Nueva animación", tipo_rig: S.rig.tipo === "humanoide" ? "humanoide" : "cualquiera",
      duracion: 2, bucle: false, fps: FPS, easing: "suave", pistas: {}, raiz: {}, eventos: [], etiquetas: [], origen: "poses" };
    ponerClip(c, null);
    pausar();
    if (!silencio) estado("Animación nueva: mueve el cabezal y gira huesos para crear keyframes.", "ok");
  }
  $("#an-nueva").onclick = () => { if (A.sucio && A.clip && !confirm("Hay cambios sin guardar. ¿Empezar una nueva?")) return; nueva(); };
  async function guardar() {
    if (!A.clip) return false;
    const pid = $("#c-ambito").value || null, q = pid ? "?proyecto=" + encodeURIComponent(pid) : "";
    const c = clon(A.clip);
    c.nombre = $("#c-nombre").value || c.nombre;
    try {
      let r;
      const mismaUbic = (A.ambito === "proyecto") === !!pid;
      if (A.id && mismaUbic && !(c.predeterminada && !pid)) {
        r = await api(`/api/rig/animaciones/${A.id}${q}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(c) });
      } else {
        if (c.predeterminada) { c.nombre = prompt("Es una predeterminada: se guarda como copia. Nombre:", c.nombre + " (mía)") || c.nombre + " (mía)"; delete c.predeterminada; }
        else if (!A.id) c.nombre = prompt("Nombre de la animación:", c.nombre) || c.nombre;
        c.id = null;
        r = await api("/api/rig/animaciones", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ clip: c, proyecto: pid }) });
      }
      const a = r.animacion;
      A.id = a.id; A.ambito = a.ambito; A.clip.nombre = a.nombre; A.sucio = false;
      if (A.clip.predeterminada && a.id !== c.id) delete A.clip.predeterminada;
      await cargarLista();
      panelClip();
      estado(`Animación "${a.nombre}" guardada` + (r.avisos && r.avisos.length ? ` (${r.avisos.length} avisos: ${r.avisos[0]})` : ""), "ok");
      E.avisarPadre({ tipo: "animacion-guardada", id: a.id, rig: S.id, ambito: a.ambito });
      return true;
    } catch (e) { estado("No se pudo guardar: " + e.message, "mal"); return false; }
  }
  $("#bib-dup").onclick = async () => {
    if (!A.id) return estado("Elige una animación de la biblioteca", "mal");
    const nombre = prompt("Nombre de la copia:", (A.clip.nombre || A.id) + " (copia)");
    if (nombre === null) return;
    const pid = $("#c-ambito").value || null;
    const r = await api(`/api/rig/animaciones/${A.id}/duplicar`, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ nombre, proyecto: A.ambito === "proyecto" ? proyecto : null, destino_proyecto: pid }) });
    A.sucio = false;
    await cargarLista(r.id);
    estado(`Duplicada como "${r.nombre}"`, "ok");
  };
  $("#bib-ren").onclick = async () => {
    if (!A.id) return;
    const nombre = prompt("Nuevo nombre:", A.clip.nombre);
    if (!nombre) return;
    try {
      await api(`/api/rig/animaciones/${A.id}/renombrar`, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ nombre, proyecto: A.ambito === "proyecto" ? proyecto : null }) });
      A.clip.nombre = nombre; await cargarLista(); panelClip(); estado("Renombrada", "ok");
    } catch (e) { estado(e.message, "mal"); }
  };
  $("#bib-borrar").onclick = async () => {
    if (!A.id || !confirm(`¿Borrar la animación "${A.clip.nombre}"?`)) return;
    try {
      await api(`/api/rig/animaciones/${A.id}${A.ambito === "proyecto" ? "?proyecto=" + encodeURIComponent(proyecto) : ""}`, { method: "DELETE" });
      A.sucio = false; A.clip = null; A.id = null; await cargarLista(); panelClip(); estado("Borrada", "ok");
    } catch (e) { estado(e.message, "mal"); }
  };

  // ------------------------------------------------------------------ IA
  $("#an-ia").onclick = () => { $("#dlg-ia").showModal(); $("#ia-texto").focus(); };
  $("#ia-ok").onclick = async () => {
    const texto = $("#ia-texto").value.trim();
    if (!texto) return;
    const b = $("#ia-ok");
    b.disabled = true; $("#ia-msg").innerHTML = `<span class="giro"></span> Generando con Claude…`;
    try {
      const r = await api("/api/rig/animaciones/ia", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ texto, duracion: +$("#ia-dur").value || null }) });
      ponerClip(r.clip, null); reproducir();
      const u = r.uso || {};
      A.ultimaIA = r;
      $("#ia-msg").textContent = `Listo en ${(r.duracion_s || 0).toFixed(1)} s · ${(u.entrada || 0) + (u.cache_lectura || 0) + (u.cache_escritura || 0)} tokens de entrada, ${u.salida ?? "?"} de salida` +
        (r.costo_usd ? ` · US$ ${r.costo_usd.toFixed(4)}` : "") + (r.avisos.length ? ` · ${r.avisos.length} ajustes a límites` : "") + ". Revísala y pulsa Guardar.";
      estado(`IA: "${r.clip.nombre}" (${r.clip.duracion} s). Ajusta y guarda si te gusta.`, "ok");
    } catch (e) { $("#ia-msg").textContent = "Error: " + e.message; }
    b.disabled = false;
  };

  // ------------------------------------------------------------------ video (mocap)
  let grab = null, trozos = [], blob = null;
  $("#an-video").onclick = () => { $("#v-msg").textContent = ""; $("#dlg-video").showModal(); };
  $("#v-suave").oninput = () => { $("#v-suave-v").textContent = $("#v-suave").value; };
  $("#v-grabar").onclick = async () => {
    const v = $("#v-cam");
    if (grab) { grab.stop(); return; }
    try {
      const st = await navigator.mediaDevices.getUserMedia({ video: true });
      v.srcObject = st; v.hidden = false; await v.play();
      trozos = []; grab = new MediaRecorder(st);
      grab.ondataavailable = (e) => trozos.push(e.data);
      grab.onstop = () => { blob = new Blob(trozos, { type: "video/webm" }); st.getTracks().forEach((t) => t.stop()); grab = null;
        v.srcObject = null; v.src = URL.createObjectURL(blob); v.controls = true; $("#v-grabar").innerHTML = window.DEVEYES.icono("video", 16) + " Grabar otra vez";
        $("#v-msg").textContent = `Grabación lista (${(blob.size / 1e6).toFixed(1)} MB).`; };
      grab.start(); $("#v-grabar").textContent = "Detener grabación";
    } catch (e) { $("#v-msg").textContent = "No hay cámara disponible: " + e.message; }
  };
  $("#v-ok").onclick = async () => {
    const f0 = $("#v-archivo").files[0];
    if (!f0 && !blob) return ($("#v-msg").textContent = "Elige un video o graba uno.");
    const fd = new FormData();
    fd.append("archivo", f0 || blob, f0 ? f0.name : "camara.webm");
    fd.append("nombre", $("#v-nombre").value || (f0 ? f0.name.replace(/\.[^.]+$/, "") : "captura"));
    fd.append("raiz", $("#v-raiz").value); fd.append("bucle", $("#v-bucle").checked);
    fd.append("suavizado", $("#v-suave").value);
    if ($("#v-desde").value) fd.append("desde", $("#v-desde").value);
    if ($("#v-hasta").value) fd.append("hasta", $("#v-hasta").value);
    const prog = $("#v-prog"), barra = prog.firstElementChild;
    prog.hidden = false; barra.style.width = "2%"; $("#v-ok").disabled = true;
    try {
      const { tarea } = await api("/api/rig/animaciones/mocap", { method: "POST", body: fd });
      for (;;) {
        await new Promise((r) => setTimeout(r, 600));
        const T = await api(`/api/rig/animaciones/tareas/${tarea}`);
        barra.style.width = Math.round(T.progreso * 100) + "%";
        $("#v-msg").textContent = T.mensaje;
        if (T.estado === "error") throw new Error(T.error);
        if (T.estado === "listo") {
          const inf = T.resultado.informe;
          ponerClip(T.resultado.clip, null); reproducir();
          $("#v-msg").textContent = `Listo: ${inf.cuadros} cuadros, confianza media ${inf.confianza_media}, ${inf.keyframes} keyframes, mira a la ${inf.mira_a}. Revisa y guarda.`;
          estado("Captura lista: revísala en la línea de tiempo y guarda.", "ok");
          break;
        }
      }
    } catch (e) { $("#v-msg").textContent = "Error: " + e.message; }
    $("#v-ok").disabled = false;
  };

  // ------------------------------------------------------------------ combinar
  function filaSec(id = "", rep = 1) {
    const d = document.createElement("div");
    d.className = "fila";
    const s = document.createElement("select");
    for (const a of A.lista) s.add(new Option(a.nombre, a.id));
    s.value = id || (A.lista[0] && A.lista[0].id);
    const n = document.createElement("input");
    n.type = "number"; n.min = 1; n.max = 20; n.value = rep; n.title = "Repeticiones";
    const x = document.createElement("button");
    x.type = "button"; x.className = "icono-btn"; x.title = "Quitar"; x.innerHTML = window.DEVEYES.icono("x", 14);
    x.onclick = () => d.remove();
    d.append(s, n, x);
    $("#cb-sec").appendChild(d);
  }
  $("#an-combinar").onclick = () => {
    $("#cb-sec").innerHTML = "";
    filaSec("caminar", 2); filaSec("saltar", 1);
    const cp = $("#cb-capa");
    cp.innerHTML = "<option value=''>(ninguna)</option>";
    for (const a of A.lista) cp.add(new Option(a.nombre, a.id));
    $("#cb-msg").textContent = "";
    $("#dlg-comb").showModal();
  };
  $("#cb-mas").onclick = () => filaSec();
  $("#cb-ok").onclick = async () => {
    const sec = [...$("#cb-sec").children].map((d) => ({ id: d.querySelector("select").value, repeticiones: +d.querySelector("input").value || 1 }));
    const spec = { secuencia: sec, mezcla: +$("#cb-mezcla").value, velocidad: +$("#cb-vel").value || 1, bucle: $("#cb-bucle").checked,
      nombre: sec.map((s) => s.id).join(" + ") };
    if ($("#cb-capa").value) {
      spec.capas = [{ id: $("#cb-capa").value, mascara: $("#cb-mascara").value.split(","), desde: +$("#cb-desde").value || 0,
        hasta: $("#cb-hasta").value ? +$("#cb-hasta").value : null }];
      spec.nombre += " + " + $("#cb-capa").value;
    }
    try {
      const r = await api("/api/rig/animaciones/combinar", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ spec, proyecto: proyecto || null }) });
      ponerClip(r.clip, null); reproducir();
      $("#cb-msg").textContent = `Listo: ${r.clip.duracion.toFixed(2)} s. Revísala y guarda.`;
      $("#dlg-comb").close();
    } catch (e) { $("#cb-msg").textContent = "Error: " + e.message; }
  };

  // ------------------------------------------------------------------ teclado
  function tecla(e) {
    if ((e.ctrlKey || e.metaKey) && e.key === "z") { deshacer(); return true; }
    if ((e.ctrlKey || e.metaKey) && e.key === "c") { $("#k-copiar").click(); return true; }
    if ((e.ctrlKey || e.metaKey) && e.key === "v") { $("#k-pegar").click(); return true; }
    if (e.ctrlKey || e.metaKey || e.altKey) return false;
    const m = { r: "rotar", i: "ik", g: "raiz", t: "titere" }[e.key];
    if (m) { modo(m); return true; }
    if (e.code === "Space") { A.jugando ? pausar() : reproducir(); return true; }
    if (e.key === "k") { $("#k-clave").click(); return true; }
    if (e.key === "m") { $("#k-espejo").click(); return true; }
    if (e.key === "n") { $("#an-nueva").click(); return true; }
    if (e.key === ",") { saltar(-1); return true; }
    if (e.key === ".") { saltar(1); return true; }
    if (e.key === "Home") { pausar(); A.t = 0; return true; }
    if (e.key === "Delete" || e.key === "Backspace") { borrarClave(); return true; }
    return false;
  }
  function deshacer() { const c = A.hist.pop(); if (!c) return; A.clip = c; panelClip(); estado("Deshecho"); }

  return {
    A, pose, dibujarDebajo, dibujarEncima, down, move, up, tecla, guardar, deshacer, sucio: () => A.sucio && !!A.clip,
    activar: async () => { if (!A.lista.length) await cargarLista(qs.get("anim")); panelClip(); modo(A.modo); dibujarLinea(); },
    rigCambiado: () => { A.lista = []; A.clip = null; A.id = null; A.sucio = false; panelClip(); },
    // para pruebas y automatización
    ponerClip, nueva, ponerClave, reproducir, pausar, irA: (t) => { pausar(); A.t = t; }, cargarLista,
  };
}
