// Vista previa: reproduce la pieza en vivo (mismo código que el render), con pausa, barra y sonido sintetizado opcional.
// Funciona como archivo local, dentro de un iframe con CSP estricta y como MCP App (recibe {pieza} por ui/notifications/tool-result).
function sonidoVivo(ev, dur, bpm, voz) {
  const ac = new (window.AudioContext || window.webkitAudioContext)(), sal = ac.createGain(), comp = ac.createDynamicsCompressor(); sal.gain.value = voz ? 0.22 : 0.5; sal.connect(comp).connect(ac.destination);
  const nb = ac.createBuffer(1, ac.sampleRate, ac.sampleRate), d = nb.getChannelData(0); for (let i = 0; i < d.length; i++) d[i] = hs(i, 3);
  const env = (t, a, dd, v) => { const g = ac.createGain(); t = max(t, ac.currentTime); g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(v, t + a); g.gain.exponentialRampToValueAtTime(0.0001, t + a + dd); g.connect(sal); return g; };
  const tono = (t, f0, f1, dd, v, tp = "sine") => { const o = ac.createOscillator(); t = max(t, ac.currentTime); o.type = tp; o.frequency.setValueAtTime(f0, t); o.frequency.exponentialRampToValueAtTime(max(20, f1), t + dd); o.connect(env(t, 0.004, dd, v)); o.start(t); o.stop(t + dd + 0.05); };
  const soplo = (t, f0, f1, dd, v, q = 1.2) => { const s = ac.createBufferSource(); t = max(t, ac.currentTime); s.buffer = nb; s.loop = true; const f = ac.createBiquadFilter(); f.type = "bandpass"; f.Q.value = q; f.frequency.setValueAtTime(f0, t); f.frequency.exponentialRampToValueAtTime(f1, t + dd); s.connect(f).connect(env(t, dd * 0.45, dd * 0.55, v)); s.start(t); s.stop(t + dd + 0.1); };
  const SF = { whoosh: (t) => soplo(t - 0.22, 300, 2600, 0.45, 0.5), swish: (t) => soplo(t, 1800, 5200, 0.2, 0.22), golpe: (t) => { tono(t, 170, 42, 0.32, 0.9); soplo(t, 2500, 600, 0.08, 0.4); }, impacto: (t) => { tono(t, 130, 30, 0.7, 1); soplo(t, 1200, 200, 0.3, 0.45); }, boom: (t) => tono(t, 90, 26, 1, 1), pop: (t) => tono(t, 420, 900, 0.07, 0.3), clic_ui: (t) => soplo(t, 3500, 3000, 0.03, 0.4), glitch: (t) => { for (let i = 0; i < 5; i++) tono(t + i * 0.035, 200 + hash(i, 4) * 1800, 120, 0.03, 0.2, "square"); }, riser: (t) => soplo(t, 400, 5000, 0.9, 0.22, 3), cristal: (t) => { for (let i = 0; i < 4; i++) tono(t + i * 0.02, 2400 + i * 700, 2200 + i * 700, 0.18, 0.06); } };
  let bufV = null; const cargaV = voz ? (() => { const s = atob(voz), u = new Uint8Array(s.length); for (let i = 0; i < s.length; i++) u[i] = s.charCodeAt(i); return ac.decodeAudioData(u.buffer).then((b) => { bufV = b; }, () => {}); })() : null; let ini = null; const habla = (desde) => { if (!bufV) return; const n = ac.createBufferSource(); n.buffer = bufV; n.connect(ac.destination); n.start(ac.currentTime + 0.05, desde); }; const reloj = () => (ini === null ? null : ac.currentTime - ini);
  const toca = (desde) => { ini = ac.currentTime + 0.05 - desde; if (cargaV) cargaV.then(() => habla(max(0, ac.currentTime - ini))); const t0 = ac.currentTime + 0.05 - desde, b = 60 / bpm, N = [0, 0, -4, -4, -7, -7, -5, -5]; for (const e of ev) if (e.t >= desde) (SF[e.tipo] || SF.pop)(t0 + e.t); if (voz) return; for (let i = Math.ceil(desde / b); i * b < dur - 0.4; i++) { const t = t0 + i * b; tono(t, 120, 40, 0.16, 0.42); soplo(t + b / 2, 7000, 6000, 0.05, 0.1, 0.8); if (i % 2) soplo(t, 1500, 1100, 0.12, 0.18); const f = 55 * pow(2, N[(i >> 1) % 8] / 12); tono(t, f, f, b * 0.42, 0.22, "triangle"); tono(t + b / 2, f * 2, f * 2, b * 0.3, 0.12, "triangle"); } };
  return { toca, reloj, cerrar: () => ac.close() };
}
function reproductor(raiz, datos) {
  const $ = (t, c, p) => { const e = document.createElement(t); if (c) e.className = c; (p || raiz).appendChild(e); return e; };
  raiz.textContent = ""; const marco = $("div", "marco"), cv = $("canvas", "", marco), aviso = $("div", "aviso", marco), bar = $("div", "barra"); aviso.textContent = "Preparando vista previa…";
  const [DW, DH] = DISENO[datos.aspecto]; marco.style.aspectRatio = DW + "/" + DH; marco.style.setProperty("--asp", DW / DH);
  const ico = (d) => { const N = "http://www.w3.org/2000/svg", s = document.createElementNS(N, "svg"), q = document.createElementNS(N, "path"); s.setAttribute("viewBox", "0 0 24 24"); q.setAttribute("d", d); s.appendChild(q); return s; };
  const I = { play: "M8 5.2v13.6L19 12z", pausa: "M7 5h3.6v14H7zM13.4 5H17v14h-3.6z", otra: "M12 5V1.8L7 6.6l5 4.8V8a5 5 0 1 1-5 5H4a8 8 0 1 0 8-8z", son: "M4 9v6h4l5 4V5L8 9zM16 8.2l1.4-1.4a7.4 7.4 0 0 1 0 10.4L16 15.8a5.4 5.4 0 0 0 0-7.6z", mudo: "M4 9v6h4l5 4V5L8 9zM16 9.4l1.4-1.4 2.1 2.1L21.6 8 23 9.4 20.9 11.5 23 13.6 21.6 15l-2.1-2.1L17.4 15 16 13.6l2.1-2.1z" };
  const bt = (d, n) => { const b = $("button", "", bar); b.type = "button"; b.pon = (dd, nn) => { b.replaceChildren(ico(dd)); b.setAttribute("aria-label", nn); b.title = nn; }; b.pon(d, n); return b; };
  const bPlay = bt(I.play, "Reproducir"), bOtra = bt(I.otra, "Repetir desde el inicio"), rg = $("input", "", bar), tm = $("output", "", bar), bSon = bt(I.mudo, "Activar sonido");
  rg.type = "range"; rg.min = 0; rg.step = 0.001; rg.value = 0; rg.setAttribute("aria-label", "Momento del video");
  let p = null, t = 0, anda = false, ult = 0, son = null, conSon = false, q = 1, lentos = 0, vistos = 0, vis = true, vivo = true, volver = false, pide = 0;
  const dpr = min(window.devicePixelRatio || 1, 2);
  const corto = () => { const r = marco.getBoundingClientRect(); return lim(Math.round(min(r.width, r.height) * max(dpr, 1.5) * q / 4) * 4, 240, 864); };
  const muestra = () => { if (!p) return; p.dibujar(t, Math.round(t * p.fps)); p.aPantalla(Math.round(t * 60)); rg.value = t; rg.style.setProperty("--k", (100 * t / p.dur) + "%"); tm.textContent = t.toFixed(1) + " / " + p.dur.toFixed(1) + " s"; };
  const sigue = () => { cancelAnimationFrame(pide); ult = 0; pide = requestAnimationFrame(paso); };
  const pon = (a) => { if (!p) return; anda = a; bPlay.pon(a ? I.pausa : I.play, a ? "Pausar" : "Reproducir"); son && son.cerrar(); son = null; if (a && conSon) { son = sonidoVivo(p.eventos(), p.dur, datos.bpm || 120, datos.audio); son.toca(t); } if (a) sigue(); };
  const tam = (k) => { const [W, H] = escala(datos.aspecto, k), G = p.G; if (G.W === W) return; G.W = G.vw = W; G.H = G.vh = H; cv.width = W; cv.height = H; };
  function paso(ts) {
    if (!anda || !vivo || !vis) return;
    if (ult) { const dt = (ts - ult) / 1000; const rj = son && son.reloj(); if (rj !== null && rj !== undefined && rj >= 0) t = max(t, rj); else t += min(dt, 0.1); if (dt > 0.042 && ++vistos > 60) { if (++lentos > 24 && q > 0.6) { q *= 0.8; lentos = 0; vistos = 30; tam(corto()); p.limN = 3; } } else { vistos++; lentos = max(0, lentos - 0.5); } }
    ult = ts; if (t >= p.dur) { t = 0; if (conSon) { pon(true); return; } }
    muestra(); pide = requestAnimationFrame(paso);
  }
  bPlay.onclick = () => pon(!anda); bOtra.onclick = () => { t = 0; muestra(); pon(true); }; const oir = $("button", "oir", marco); oir.type = "button"; oir.textContent = "▶ Toca para oírlo"; oir.onclick = (e) => { e.stopPropagation(); t = 0; bSon.onclick(); };
  bSon.onclick = () => { oir.remove(); conSon = !conSon; bSon.pon(conSon ? I.son : I.mudo, conSon ? "Quitar sonido" : "Activar sonido"); pon(conSon ? true : anda); };
  rg.oninput = () => { if (anda) { volver = true; pon(false); } t = +rg.value; muestra(); }; rg.onchange = () => { if (volver) { volver = false; pon(true); } };
  marco.onclick = () => pon(!anda);
  const tecla = (e) => { if (!p || e.target === rg || e.target.tagName === "BUTTON") return; if (e.key === " ") { e.preventDefault(); pon(!anda); } else if (e.key === "ArrowRight" || e.key === "ArrowLeft") { pon(false); t = lim(t + (e.key === "ArrowRight" ? 0.1 : -0.1), 0, p.dur); muestra(); } };
  document.addEventListener("keydown", tecla);
  const listo = (async () => {
    try {
      const [W, H] = escala(datos.aspecto, corto()); p = await abrir(datos, cv, { W, H, ss: 1, vista: true }); rg.max = p.dur; aviso.remove(); muestra(); document.documentElement.dataset.listo = "1";
      if (!matchMedia("(prefers-reduced-motion: reduce)").matches) pon(true);
    } catch (e) { aviso.textContent = "No se pudo mostrar la vista previa: " + (e && e.message || e); aviso.classList.add("mal"); document.documentElement.dataset.error = String(e && e.message || e); }
    if (window.ResizeObserver) new ResizeObserver(() => { if (p && vivo) { tam(corto()); muestra(); } }).observe(marco);
    if (window.IntersectionObserver) new IntersectionObserver((l) => { const v = l[l.length - 1].isIntersecting; if (v !== vis) { vis = v; if (v && anda) sigue(); } }).observe(marco);
    document.addEventListener("visibilitychange", () => { if (document.hidden) { son && son.cerrar(); son = null; } else if (anda && vivo) sigue(); });
  })();
  return { listo, ir: (x) => { pon(false); t = x; muestra(); }, cerrar: () => { vivo = false; pon(false); document.removeEventListener("keydown", tecla); p && p.cerrar(); }, get pieza() { return p; } };
}
// puente mínimo de MCP Apps (JSON-RPC por postMessage, solo con el anfitrión). Sin anfitrión no hace nada.
function puente(alLlegar) {
  if (window.parent === window) return; const host = window.parent, app = document.getElementById("app");
  const manda = (m) => host.postMessage({ jsonrpc: "2.0", ...m }, "*"), talla = () => manda({ method: "ui/notifications/size-changed", params: { width: document.documentElement.clientWidth, height: Math.ceil(app.getBoundingClientRect().height) + 2 } });
  window.addEventListener("message", (e) => {
    if (e.source !== host || !e.data || e.data.jsonrpc !== "2.0") return; const m = e.data;
    if (m.id === 1 && m.result) { const c = m.result.hostContext || {}; if (c.theme) document.documentElement.dataset.theme = c.theme; manda({ method: "ui/notifications/initialized", params: {} }); talla(); }
    else if (m.method === "ui/notifications/tool-result") { const r = m.params || {}, d = (r._meta || {}).pieza || (r.structuredContent || {}).pieza; if (d && Array.isArray(d.escenas)) alLlegar(d, talla); }
    else if (m.method === "ping" || m.method === "ui/resource-teardown") manda({ id: m.id, result: {} });
  });
  manda({ id: 1, method: "ui/initialize", params: { protocolVersion: "2026-01-26", appInfo: { name: "Dev-eyes Movimiento", version: "1.0.0" }, appCapabilities: {} } });
  if (window.ResizeObserver) new ResizeObserver(talla).observe(app);
}
window.MOV_INICIAR = () => {
  const raiz = document.getElementById("app"), nodo = document.getElementById("pieza"); let d = null; try { d = nodo ? JSON.parse(nodo.textContent) : null; } catch (_) { d = null; }
  let r = d ? reproductor(raiz, d) : null; window.MOV_REP = r;
  puente((x, talla) => { if (r) r.cerrar(); r = window.MOV_REP = reproductor(raiz, x); r.listo.then(talla); });
};
