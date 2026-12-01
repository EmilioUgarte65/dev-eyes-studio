// Salida: hoja de contacto (guion gráfico) y cuadros I420 para el codificador.
async function abrir(datos, cv, op) { const p = new Pieza(cv, datos, { ...op, fuentes: window.MOV_FUENTES || {} }); await p.preparar(); return p; }
const escala = (a, corto) => { const [W, H] = DISENO[a], k = corto / 1080, par = (v) => Math.round(v * k / 4) * 4; return [par(W), par(H)]; };
const MOV = {
  ESTILOS, TRANS, abrir, escala, paleta, contraste,
  lista: () => Object.values(ESTILOS).map((e) => ({ id: e.id, nombre: e.nombre, trans: e.trans, fuentes: e.fuentes })),
  _hojas: {},
  // n instantes -> un JPEG en base64. Reutiliza el lienzo (y sus shaders) por formato: la segunda vez es casi instantánea
  async hoja({ datos, n = 8, tiempos = null, corto = 0, cols = 0, calidad = 0.8, max_kb = 200, sinTiempo = false, ss = 1, subs = 4 }) {
    const asp = datos.aspecto, h = asp === "16:9", anchoT = corto || (h ? 250 : 270), [W, H] = escala(asp, anchoT), k = asp + W;
    const c0 = this._hojas[k] || (this._hojas[k] = { cv: document.createElement("canvas") });
    const p = new Pieza(c0.cv, datos, { W, H, ss, vista: true, fuentes: window.MOV_FUENTES || {} }); if (c0.progs) p.G.progs = c0.progs; p.maxN = subs;
    await p.preparar(); const D = p.dur, T = tiempos || Array.from({ length: n }, (_, i) => (i === 0 ? 0.04 : D * (i + 0.35) / n)); n = T.length;
    const cs = cols || (h ? min(n, 4) : min(n, asp === "9:16" ? 8 : 4)), rs = Math.ceil(n / cs), g = 8, out = document.createElement("canvas"); out.width = cs * (W + g) + g; out.height = rs * (H + g) + g; const c = out.getContext("2d"); c.fillStyle = "#14141a"; c.fillRect(0, 0, out.width, out.height);
    T.forEach((t, i) => { p.dibujar(t, Math.round(t * p.fps)); p.aPantalla(0); const x = g + (i % cs) * (W + g), y = g + floor(i / cs) * (H + g); c.drawImage(c0.cv, x, y); if (!sinTiempo) { c.font = "600 15px Segoe UI, sans-serif"; const s = t.toFixed(1) + " s", w = c.measureText(s).width; c.fillStyle = "rgba(0,0,0,.62)"; c.fillRect(x + 6, y + H - 28, w + 14, 22); c.fillStyle = "#fff"; c.fillText(s, x + 13, y + H - 12); } });
    c0.progs = p.G.progs; p.G.soltar(); for (const id in p.G.tgts) { const q = p.G.tgts[id]; p.G.gl.deleteTexture(q.t); p.G.gl.deleteFramebuffer(q.f); if (q.d) p.G.gl.deleteRenderbuffer(q.d); }
    let q = calidad, b = ""; for (let i = 0; i < 6; i++) { b = out.toDataURL("image/jpeg", q).split(",")[1]; if (b.length * 0.75 <= max_kb * 1024) break; q -= 0.12; }
    return { jpeg: b, dur: D, eventos: p.eventos(), avisos: (p.cacheU && p.cacheU.avisos) || [] };
  },
  async eventos(datos) { const p = await abrir(datos, document.createElement("canvas"), { W: 64, H: 64, vista: true }); const r = { eventos: p.eventos(), dur: p.dur }; p.cerrar(); return r; },
  // cuadros [a,b) de la pieza -> POST binario I420 al servidor local
  async exportar({ datos, W, H, ss, a, b, url, k, subs, subida = 4, wc = null }) {
    const t0 = performance.now(), cv = document.createElement("canvas"), p = await abrir(datos, cv, { W, H, ss, vista: false }); p.maxN = subs; const G = p.G, gl = G.gl, QW = W / 4, QH = H * 1.5, nb = W * H * 1.5, carga = performance.now() - t0;
    const tex = gl.createTexture(), fb = gl.createFramebuffer(); gl.bindTexture(gl.TEXTURE_2D, tex); gl.texStorage2D(gl.TEXTURE_2D, 1, gl.RGBA8, QW, QH); gl.bindFramebuffer(gl.FRAMEBUFFER, fb); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, tex, 0);
    // codificador H.264 de la GPU (WebCodecs): por la red local solo viajan los datos ya comprimidos
    let enc = null, paq = [], npaq = 0, pesoPaq = 0; const mandaPaq = () => { if (!paq.length) return; const cuerpo = new Blob(paq), n = npaq++; paq = []; pesoPaq = 0; const pr = fetch(`${url}cuadro/${k}/${n}`, { method: "POST", body: cuerpo }).then(async (r) => { await r.arrayBuffer(); if (!r.ok) throw new Error("el servidor rechazó el video"); }).catch((e) => { err = err || e; }).finally(() => vuelo.delete(pr)); vuelo.add(pr); };
    if (wc && window.VideoEncoder) { const cfg = { codec: W * H > 2100000 ? "avc1.640034" : "avc1.640033", width: W, height: H, framerate: p.fps, bitrate: wc.bitrate, bitrateMode: wc.modo || "variable", hardwareAcceleration: "prefer-hardware", latencyMode: "quality", avc: { format: "annexb" } }; let s = { supported: false }; try { s = await VideoEncoder.isConfigSupported(cfg); } catch (_) { s = { supported: false }; } if (s.supported) { enc = new VideoEncoder({ output: (c) => { const u = new Uint8Array(c.byteLength); c.copyTo(u); paq.push(u); pesoPaq += u.length; MOV.avance++; if (pesoPaq > 1200000) mandaPaq(); }, error: (e) => { err = err || e; } }); enc.configure(cfg); } }
    if (wc && !enc) throw new Error("SIN_WEBCODECS");
    const PY = G.prog("yuv", VS_F, FS_YUV), cola = [], libres = [], vuelo = new Set(); let err = null, sumN = 0, tD = 0, tE = 0, tP = 0, tF = 0, tG = 0; MOV.avance = 0; MOV.alto = false;
    const pausa = () => new Promise((r) => { const c = new MessageChannel(); c.port1.onmessage = () => r(); c.port2.postMessage(0); });
    const entrega = async (espera) => {
      const q = cola[0]; if (!q) return false; const tf = performance.now();
      for (;;) { const s = gl.clientWaitSync(q.f, gl.SYNC_FLUSH_COMMANDS_BIT, 0); if (s === gl.ALREADY_SIGNALED || s === gl.CONDITION_SATISFIED) break; if (!espera) return false; await pausa(); }
      tF += performance.now() - tf; const tg = performance.now(); cola.shift(); gl.deleteSync(q.f); const px = new Uint8Array(nb); gl.bindBuffer(gl.PIXEL_PACK_BUFFER, q.b); gl.getBufferSubData(gl.PIXEL_PACK_BUFFER, 0, px); gl.bindBuffer(gl.PIXEL_PACK_BUFFER, null); libres.push(q.b); tG += performance.now() - tg;
      if (enc) { const te = performance.now(); while (enc.encodeQueueSize > 4 && !err) await pausa(); tE += performance.now() - te; const f = new VideoFrame(px, { format: "I420", codedWidth: W, codedHeight: H, timestamp: Math.round(q.n * 1e6 / p.fps), duration: Math.round(1e6 / p.fps), colorSpace: { primaries: "bt709", transfer: "bt709", matrix: "bt709", fullRange: false } }); enc.encode(f, { keyFrame: (q.n - a) % (p.fps * 2) === 0, avc: wc.q ? { quantizer: wc.q } : undefined }); f.close(); return true; }
      const ti = performance.now(); while (vuelo.size >= subida) await Promise.race(vuelo); tE += performance.now() - ti;
      const pr = fetch(`${url}cuadro/${k}/${q.n}`, { method: "POST", body: px, headers: { "Content-Type": "application/octet-stream" } }).then(async (r) => { await r.arrayBuffer(); if (!r.ok) throw new Error("el servidor rechazó el cuadro " + q.n); MOV.avance++; }).catch((e) => { err = err || e; }).finally(() => vuelo.delete(pr)); vuelo.add(pr); return true;
    };
    for (let n = a; n < b && !err && !MOV.alto; n++) {
      const ti = performance.now(); p.dibujar(n / p.fps, n); if (n === a) tP = performance.now() - ti; sumN += p.N; gl.bindFramebuffer(gl.FRAMEBUFFER, fb); gl.viewport(0, 0, QW, QH); G.uni(PY, { a: G.tgts.fin.t, tam: [W, H], cuadro: n % 89 }); gl.bindVertexArray(G.vacio); gl.drawArrays(gl.TRIANGLES, 0, 3);
      const bf = libres.pop() || gl.createBuffer(); gl.bindBuffer(gl.PIXEL_PACK_BUFFER, bf); gl.bufferData(gl.PIXEL_PACK_BUFFER, nb, gl.STREAM_READ); gl.readPixels(0, 0, QW, QH, gl.RGBA, gl.UNSIGNED_BYTE, 0); gl.bindBuffer(gl.PIXEL_PACK_BUFFER, null); cola.push({ f: gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE, 0), b: bf, n }); gl.flush(); tD += performance.now() - ti;
      while (cola.length > 2) await entrega(true); while (await entrega(false)); if (n % 4 === 0) await pausa();
    }
    while (cola.length && !err && !MOV.alto) await entrega(true); if (enc && !err) { await enc.flush(); enc.close(); mandaPaq(); } await Promise.all(vuelo); if (err) throw err;
    const inf = gl.getExtension("WEBGL_debug_renderer_info"), r = { eventos: p.eventos(), dur: p.dur, n: b - a, paquetes: npaq, carga, total: performance.now() - t0, js: tD, espera_subida: tE, primer: tP, espera_gpu: tF, lectura: tG, subcuadros: sumN / max(1, b - a), gpu: inf ? gl.getParameter(inf.UNMASKED_RENDERER_WEBGL) : "" }; p.cerrar(); return r;
  },
};
window.MOV = MOV;
