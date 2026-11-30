"use strict";
// Dev-eyes Studio — Editor: modo Simple (para quien no edita video). Es otra cara del MISMO editor: usa el estado de
// editor.js (DEED.E), sus operaciones (hacer), su visor, su historial de deshacer y su exportación. Aquí no se guarda
// nada por separado: cambiar entre Simple y Avanzado no toca el plan. Lo que solo se puede editar en Avanzado se
// muestra como «Hecho en Avanzado» y se conserva tal cual. Guía de uso: docs/uso-app.md («Simple o Avanzado»).
(() => {
  const ED = window.DEED;
  const { E, V, $, $$, el, pedir, hacer, r3, clamp, pidURL, ico } = ED;
  const DE = () => window.DEVEYES || {};
  const S = { panel: null, texto: null, medidas: {}, avanzado: null, pid: null, bajando: null, finalHash: "", sub: null, llave: "", pend: false, abridor: null, rafaga: null };
  const activo = () => document.body.classList.contains("modo-simple");
  const planas = () => (E.plan ? ED.tomasPlanas() : []);
  const total = () => (E.plan ? V().total : 0);
  const aviso = (msg, deshacer) => (DE().toast ? DE().toast(msg, "info", { ms: 5000, accion: deshacer ? { etiqueta: "Deshacer", fn: () => ED.deshacer() } : undefined }) : ED.toast(msg, "info"));
  const fallo = (msg) => ED.toast(ED.llano(msg || "No se pudo hacer el cambio. Inténtalo otra vez."));
  const nr = (r) => String(r || "").replace(/\\/g, "/").toLowerCase();
  const reloj = (t) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;
  const seg = (t) => `${(Math.round(t * 10) / 10).toLocaleString("es-MX")} s`;
  const cuantos = (n, uno, varios) => `${n} ${n === 1 ? uno : varios}`;
  const corto = (m) => (m.nombre || m.ruta.split(/[\\/]/).pop()).replace(/\.[^.]+$/, "");
  const decir = (txt) => { const v = $("#sp-vivo"); if (!v) return; v.textContent = ""; clearTimeout(S.hV); S.hV = setTimeout(() => { v.textContent = txt; }, 120); };
  const ic = (n, t = 20) => el("span", { class: "sp-ico", html: ico(n, t), "aria-hidden": "true" });
  const mini = (fuente, t, w = 160) => `${pidURL()}/editor/miniatura?fuente=${encodeURIComponent(fuente)}&t=${Number(t || 0).toFixed(1)}&w=${w}`;

  // ================================================================== piezas de la interfaz
  function boton(txt, icono, fn, o = {}) {
    return el("button", { type: "button", class: "sp-btn " + (o.clase || ""), "data-f": o.f || txt, disabled: o.off, title: o.tit, "aria-label": o.aria, onclick: fn }, icono ? ic(icono, 18) : null, el("span", {}, txt));
  }
  // Opciones excluyentes: botones con aria-pressed (funcionan con Tab y Enter en cualquier lector).
  function opciones(nombre, lista, valor, fn, clase = "") {
    return el("div", { class: "sp-ops " + clase, role: "group", "aria-label": nombre },
      ...lista.map(([v, t, d]) => el("button", { type: "button", "data-f": nombre + v, "aria-pressed": String(v === valor), title: d, onclick: () => { if (v !== valor) fn(v); } }, t)));
  }
  const campo = (titulo, ...c) => el("div", { class: "sp-campo" }, el("div", { class: "sp-et" }, titulo), ...c);
  function rango(nombre, valor, o, fn) {
    const r = el("input", { type: "range", min: o.min, max: o.max, step: o.step, "aria-label": nombre, "data-f": nombre });
    r.value = valor;
    const num = el("output", { class: "sp-num" }, o.texto(valor));
    const pinta = () => { num.textContent = o.texto(Number(r.value)); r.setAttribute("aria-valuetext", num.textContent); };
    r.addEventListener("input", pinta);
    r.addEventListener("change", () => fn(Number(r.value)));
    if (DE().pintarRango) DE().pintarRango(r);
    pinta();
    return el("div", { class: "sp-rango" }, r, num);
  }
  const nota = (txt) => el("p", { class: "sp-nota" }, txt);
  // Lo que solo se edita en Avanzado: se ve, no se toca.
  function soloAvanzado(cosas, extra = "Se conserva tal cual.") {
    if (!cosas.length) return null;
    return el("div", { class: "sp-avz" }, ic("lock", 16), el("div", {}, el("b", {}, "Hecho en Avanzado"), el("span", {}, `${cosas.join(", ").replace(/^./, (c) => c.toUpperCase())}. ${extra}`)),
      el("button", { type: "button", class: "sp-enlace", "data-f": "avz", onclick: () => DE().ponerModo && DE().ponerModo("avanzado") }, "Editar en Avanzado"));
  }

  // ================================================================== clips (todas las operaciones pasan por hacer)
  // Si un cambio mueve la duración y la música cubría todo el video, se vuelve a ajustar (es el mismo paso al deshacer).
  async function cambiar(op, opc = {}) {
    const antes = total(), m = musicaSimple(), cubria = m && m.en < 0.05 && Math.abs(m.fin - antes) < 0.3;
    const ok = await hacer(op, opc);
    if (ok && cubria && Math.abs(total() - antes) > 0.02 && musicaSimple()) await new Promise((q) => setTimeout(q, 250)).then(() => hacer({ op: "lote", desc: "música al largo del video", ops: opsMusica(musicaSimple()) }, { sinHistorial: true, mantenerSel: true }));   // la pausa deja al visor terminar de leer el plan
    if (ok) pintar();
    return ok;
  }
  const lote = (ops, desc) => (ops.length === 1 ? ops[0] : { op: "lote", desc, ops });
  const clipSel = () => (E.sel && E.sel.tipo === "toma" ? planas().find((x) => x.g === E.sel.g && x.k === E.sel.k) || null : null);
  function elegirClip(x, { mover = true, abrir = true } = {}) {
    if (!x) return;
    E.multi = [{ tipo: "toma", g: x.g, k: x.k }]; E.sel = E.multi[0]; E.vivo = null;
    if (mover && !(E.t >= x.t0 && E.t < x.t0 + x.dur)) { ED.pausa(); ED.ponerT(r3(x.t0 + 0.01)); }
    if (abrir) abrirPanel("clip"); else pintar();
  }
  async function dividir() {
    const x = ED.tomaEn(E.t); if (!x) return;
    const d = E.t - x.t0;
    if (d < 0.1 || x.dur - d < 0.1) return aviso("Mueve la barra de tiempo al punto donde quieres cortar y vuelve a pulsar Dividir.");
    ED.pausa();
    if (await cambiar({ op: "toma_dividir", t: r3(E.t) })) { decir("Clip dividido en dos"); aviso("Listo: ahora son dos clips.", true); }
  }
  async function borrar(x = clipSel()) {
    if (!x) return;
    if (planas().length <= 1) return aviso("Tu video necesita al menos un clip. Agrega otro antes de borrar este.");
    const i = planas().indexOf(x);
    if (await cambiar({ op: "toma_borrar", g: x.g, k: x.k, ripple: true })) {
      const ls = planas(); elegirClip(ls[Math.min(i, ls.length - 1)], { abrir: S.panel === "clip" });
      decir("Clip borrado"); aviso("Clip borrado.", true);
    }
  }
  async function duplicar(x = clipSel()) {
    if (x && await cambiar({ op: "toma_duplicar", g: x.g, k: x.k, ripple: true })) { decir("Clip duplicado"); aviso("Clip duplicado.", true); }
  }
  // Mueve el clip i al lugar j. Los textos y sonidos que empiezan sobre un clip se van con él.
  async function moverClip(i, j) {
    const ls = planas(); j = clamp(j, 0, ls.length - 1);
    if (i === j || !ls[i]) return false;
    const x = ls[i], d = ls[j], orden = ls.slice(); orden.splice(i, 1); orden.splice(j, 0, x);
    const nuevo = new Map(); let t = 0; for (const y of orden) { nuevo.set(y, t); t += y.dur; }
    const corre = (t0) => { const y = ls.find((q) => t0 >= q.t0 - 1e-6 && t0 < q.t0 + q.dur - 1e-6); return y ? r3(nuevo.get(y) - y.t0) : 0; };
    const ops = [];
    (E.plan.overlays || []).forEach((o, k) => {
      const a = Number(o.t_in || 0), dt = corre(a); if (!dt) return;
      ops.push({ op: "lista_props", lista: "overlays", i: k, props: { t_in: r3(Math.max(0, a + dt)), ...(typeof o.t_out === "number" ? { t_out: r3(Math.min(total(), o.t_out + dt)) } : {}) } });
    });
    (E.plan.sfx || []).forEach((o, k) => { const dt = corre(Number(o.t || 0)); if (dt) ops.push({ op: "lista_props", lista: "sfx", i: k, props: { t: r3(Math.max(0, Number(o.t || 0) + dt)) } }); });
    ops.push({ op: "toma_mover", g: x.g, k: x.k, a_g: d.g, a_k: j > i ? d.k + 1 : d.k });
    const ok = await cambiar(lote(ops, "mover clip"));
    if (ok) { const y = planas()[j]; elegirClip(y, { mover: false, abrir: S.panel === "clip" }); ED.ponerT(r3(y.t0 + 0.01)); decir(`Clip movido al lugar ${j + 1} de ${ls.length}`); }
    return ok;
  }
  async function recortar(x, dIni, dFin) {   // segundos del video final que se quitan (+) o se recuperan (−) de cada lado
    const ops = [];
    if (Math.abs(dIni) > 0.015) ops.push({ op: "toma_recortar", g: x.g, k: x.k, lado: "inicio", delta: r3(dIni), ripple: true });
    if (Math.abs(dFin) > 0.015) ops.push({ op: "toma_recortar", g: x.g, k: x.k, lado: "fin", delta: r3(-dFin), ripple: true });
    if (!ops.length) return pintar(true);
    ED.pausa();
    const ok = await cambiar(lote(ops, "recortar clip"));
    if (ok) { const y = clipSel(); if (y) { ED.ponerT(r3(dFin && !dIni ? Math.max(y.t0, y.t0 + y.dur - 0.04) : y.t0 + 0.01)); decir(`El clip dura ${seg(y.dur)}`); } }
    return ok;
  }

  // ================================================================== archivos
  const elegirArchivos = async (filtro) => (DE().elegirMedios ? DE().elegirMedios(E.pid, { filtro }) : []);
  async function agregar() { const ms = await elegirArchivos("medios"); if (ms.length) await recibir(ms); }
  async function recibirArchivos(files) {
    if (!E.pid || !DE().subirVarios) return;
    ocupar("Copiando tus archivos…");
    const ms = await DE().subirVarios(E.pid, files); ocupar("");
    if (ms.length) await recibir(ms);
  }
  async function medir(rutas) {
    const faltan = rutas.filter((r) => r && !S.medidas[nr(r)]);
    if (faltan.length) {
      const r = await pedir(`${pidURL()}/simple/medidas`, { method: "POST", json: { rutas: faltan } });
      if (r.ok) for (const m of r.d.medidas) S.medidas[nr(m.ruta)] = m;
    }
    return (r) => S.medidas[nr(r)] || null;
  }
  const aliasDeRuta = (ruta) => { const p = Object.entries(E.fuentes).find(([, f]) => f.ruta && nr(f.ruta) === nr(ruta)); return p ? p[0] : null; };
  const noCuadra = (m) => { const v = V(); return !!(m && m.ancho && m.alto && Math.abs((v.W / v.H) / (m.ancho / m.alto) - 1) >= 0.08); };
  async function recibir(ms) {
    if (S.agregando) return;
    const vis = ms.filter((m) => m.tipo === "video" || m.tipo === "imagen"), aud = ms.filter((m) => m.tipo === "audio");
    S.agregando = true; ocupar("Agregando tus archivos…");
    try {
      await ED.cargarMedios();
      if (!E.plan) {
        if (!vis.length) return aviso("Primero agrega un video o una foto; después le ponemos la música.");
        const r = await pedir(`${pidURL()}/simple/inicio`, { method: "POST", json: { rutas: vis.map((m) => m.ruta) } });
        if (!r.ok) return fallo(r.d.detail);
        E.undo = []; E.redo = [];
        await ED.cargar(true);
        ED.ponerT(0); if (DE().refrescar) DE().refrescar();
        if (S.panel && S.panel !== "ia") S.panel = null;
        elegirClip(planas()[0], { abrir: false }); decir("Tu video ya está en la pantalla");
      } else if (vis.length) await insertar(vis);
      if (aud.length && E.plan) await ponerMusica(aud[0].ruta);
    } finally { S.agregando = false; ocupar(""); pintar(); }
  }
  async function registrar(ms) {   // da de alta los archivos como fuentes del video (no es un paso aparte al deshacer)
    const ops = ms.filter((m) => !aliasDeRuta(m.ruta)).map((m) => ({ op: "fuente_agregar", ruta: m.ruta, rol: m.tipo === "video" ? "video" : m.tipo === "audio" ? "musica" : "imagen" }));
    return !ops.length || hacer({ op: "lote", desc: "archivos", ops }, { sinHistorial: true, mantenerSel: true });
  }
  async function insertar(ms) {
    const medida = await medir(ms.map((m) => m.ruta)), malos = ms.filter((m) => !medida(m.ruta));
    for (const m of malos) await pedir(`${pidURL()}/medios?ruta=${encodeURIComponent(m.ruta)}`, { method: "DELETE" });   // no se puede abrir: no se queda en la lista
    if (malos.length) { await ED.cargarMedios(); fallo(`No se pudo abrir ${malos.map(corto).join(", ")}. Prueba con otro archivo.`); ms = ms.filter((m) => medida(m.ruta)); }
    if (!ms.length || !await registrar(ms)) return;
    const sel = clipSel(), gs = V().grupos, fin = gs[gs.length - 1];
    const g = sel ? sel.g : fin.g; let k = sel ? sel.k + 1 : fin.tomas.length;
    const ops = [], voces = {}, n = sel ? planas().indexOf(sel) : -1;
    for (const m of ms) {
      const a = aliasDeRuta(m.ruta), f = E.fuentes[a], md = medida(m.ruta); if (!a || !f) continue;
      const toma = m.tipo === "imagen" ? { fuente: a, inicio: 0, dur: 3, movimiento: "push", intensidad: 0.6 } : { fuente: a, inicio: 0, dur: r3(Math.max(0.2, (f.dur || 2) - 0.05)) };
      if (m.tipo === "video" && noCuadra(md)) toma.efectos = [{ efecto: "reencuadre", modo: "fondo", hud: "no" }];
      if (md.audio) voces[a] = { pista: 0, separar: false, limpiar: false, normalizar: false };
      ops.push({ op: "toma_insertar", g, k: k++, toma, ripple: true });
    }
    if (!ops.length) return;
    const nOps = ops.length, vz = E.plan.voz, nuevas = Object.fromEntries(Object.entries(voces).filter(([a]) => !(vz && vz.fuentes && vz.fuentes[a])));
    if (Object.keys(nuevas).length) ops.unshift({ op: "seccion_props", seccion: "voz", props: { ...(vz ? {} : { velocidad: "atempo", fuentes_solo_declaradas: true }), fuentes: { ...((vz && vz.fuentes) || {}), ...nuevas } } });
    if (await cambiar({ op: "lote", desc: "agregar clips", ops })) {
      const ls = planas(), x = ls[sel ? n + 1 : ls.length - nOps] || ls[ls.length - 1];
      elegirClip(x, { abrir: false, mover: false }); ED.ponerT(r3(x.t0 + 0.01));
      const li = $(`#sp-tira [data-i="${ls.indexOf(x)}"]`); if (li) li.scrollIntoView({ block: "nearest", inline: "center" });
      aviso(`${cuantos(nOps, "archivo agregado", "archivos agregados")} ${sel ? "después del clip elegido" : "al final"}.`, true);
    }
  }

  // ================================================================== música
  // Una canción, quizá repetida hasta el final. Otra cosa (varias canciones, mezclas) se edita en Avanzado.
  function musicaSimple() {
    const ms = E.plan ? V().musica : []; if (!ms.length) return null;
    const c = ms[0]; let t = null;
    for (const m of ms) { if (m.fuente !== c.fuente || m.vol !== c.vol || m.en_compases || m.crossfade || (t !== null && Math.abs(m.en - t) > 0.05)) return null; t = m.fin; }
    return { fuente: c.fuente, vol: c.vol, en: c.en, a: c.a, fin: t, n: ms.length };
  }
  function opsMusica(m, quitar = V().musica.length) {
    const ops = []; for (let i = quitar - 1; i >= 0; i--) ops.push({ op: "lista_borrar", lista: "musica", i });
    const dur = Math.max(0.5, ((E.fuentes[m.fuente] || {}).dur || 30) - 0.02), T = total();
    let t = r3(m.en || 0), a = m.a < dur - 0.3 ? m.a : 0;
    for (let n = 0; n < 60 && t < T - 0.2; n++) {
      const L = r3(Math.min(dur - a, T - t)), ult = t + L >= T - 0.2 || n === 59, f = (x) => r3(Math.min(x, L / 2));
      ops.push({ op: "lista_nuevo", lista: "musica", item: { fuente: m.fuente, desde: r3(a), hasta: r3(a + L), en: t, volumen: m.vol, fade_in: n ? 0.02 : f(0.4), fade_out: ult ? f(1) : 0.02 } });
      t = r3(t + L); a = 0;
    }
    return ops;
  }
  async function ponerMusica(ruta) {
    if (!E.plan || !await registrar([{ ruta, tipo: "audio" }])) return;
    const a = aliasDeRuta(ruta); if (!a || !E.fuentes[a].dur) return fallo("No se pudo abrir esa canción. Prueba con otra.");
    const ant = musicaSimple();
    if (V().musica.length && !ant) return aviso("La música de este video se armó en Avanzado. Cámbiala ahí para no perder esa mezcla.");
    if (await hacer({ op: "lote", desc: ant ? "cambiar música" : "agregar música", ops: opsMusica({ fuente: a, vol: ant ? ant.vol : 0.5, en: 0, a: 0 }) }, { mantenerSel: true })) { abrirPanel("musica", { forzar: true }); aviso(ant ? "Música cambiada." : "Música agregada.", true); }
  }

  // ================================================================== textos y subtítulos
  const ESTILOS = [["titulo", "Título"], ["reels", "Contorno"], ["acento", "De color"], ["subtitulo", "Con fondo"], ["frase", "Frase"]];
  const COLORES = [["", "El color del estilo"], ["#FFFFFF", "Blanco"], ["#FFD23F", "Amarillo"], ["#FF5A5F", "Rojo"], ["#4DA3FF", "Azul"], ["#3DD68C", "Verde"]];
  const esSub = (o) => /^sub_/.test(String(o.id || ""));
  const textoSimple = (o) => !!(o && "texto" in o && !(o.keyframes || []).length && !o.linea && !o.resaltar && !o.rotacion);
  const enMedio = (v) => r3(Math.min(v.t_in + 0.6, (v.t_in + v.t_out) / 2));
  async function nuevoTexto(estilo = "titulo") {
    if (!E.plan) return;
    const t = r3(clamp(E.t, 0, Math.max(0, total() - 0.6)));
    const item = { texto: "Escribe aquí", t_in: t, t_out: r3(Math.min(total(), t + 3)), anim: "fade", pos: estilo === "subtitulo" ? "abajo" : "centro", estilo };
    ED.pausa();
    if (!await hacer({ op: "lista_nuevo", lista: "overlays", item })) return;
    S.texto = E.plan.overlays.length - 1; S.rafaga = null;
    ED.ponerT(enMedio(item));
    abrirPanel("texto", { forzar: true });
    const ta = $("#sp-texto"); if (ta) { ta.focus(); ta.select(); }
    decir("Texto agregado. Escribe lo que quieras que diga.");
  }
  async function setTexto(i, props) { const ok = await hacer({ op: "lista_props", lista: "overlays", i, props }, { mantenerSel: true }); if (ok) pintar(); return ok; }
  async function borrarTexto(i) {
    if (!await hacer({ op: "lista_borrar", lista: "overlays", i })) return;
    E.sel = null; E.multi = []; S.texto = null; pintar(true); ED.actualizarVisor(); aviso("Texto borrado.", true);
  }
  // Subtítulos: la transcripción local del editor (sin IA en la nube).
  async function subtitular(estilo) {
    if (S.sub) return;
    S.sub = "Escuchando tu video…"; pintar(true);
    try {
      const pid = E.pid;
      let r = await pedir(`${pidURL()}/editor/transcripcion`, { method: "POST", json: {} });
      if (!r.ok) return fallo(r.d.detail);
      while (r.ok && r.d.estado === "trabajando") {
        await new Promise((ok) => setTimeout(ok, 1500));
        if (E.pid !== pid) return;
        r = await pedir(`${pidURL()}/editor/transcripcion`);
        const p = $("#sp-sub-av"); if (p) p.textContent = `Escuchando tu video… ${Math.round((r.d.pct || 0) * 100)} %`;
      }
      if (!r.ok || r.d.estado !== "listo") return fallo(/No module|whisper|instal/i.test(r.d.error || r.d.detail || "") ? "Para crear subtítulos falta instalar una parte de la app. Ve a Ajustes > Dependencias y pulsa «Instalar o reparar»." : "No se pudo escuchar el video. Revisa que tenga voz e inténtalo otra vez.");
      r = await pedir(`${pidURL()}/editor/subtitulos`, { method: "POST", json: { estilo, max_palabras: 3 } });
      if (!r.ok) return fallo(r.d.detail);
      const items = r.d.items || [];
      if (!items.length) return aviso("No encontré voz en tu video, así que no hay subtítulos que poner.");
      const ops = opsQuitarSubs().concat(items.map((item) => ({ op: "lista_nuevo", lista: "overlays", item: { ...item, pista: 3 } })));
      if (await hacer({ op: "lote", desc: `subtítulos (${items.length})`, ops })) { E.sel = null; E.multi = []; aviso("Subtítulos listos. Revísalos: puedes corregir cualquier palabra.", true); }
    } finally { S.sub = null; pintar(true); }
  }
  const opsQuitarSubs = () => (E.plan.overlays || []).map((o, i) => (esSub(o) ? i : -1)).filter((i) => i >= 0).reverse().map((i) => ({ op: "lista_borrar", lista: "overlays", i }));

  // ================================================================== filtros, formato y encuadre
  const LOOKS = [["ninguno", "Original", {}], ["vivo", "Vivo", { contraste: 1.1, saturacion: 1.35 }], ["cine", "Cine", { contraste: 1.16, saturacion: 0.85, vineta: true }],
    ["suave", "Suave", { contraste: 0.9, saturacion: 0.92, brillo: 0.04 }], ["drama", "Dramático", { contraste: 1.32, saturacion: 0.75, brillo: -0.04, vineta: true }], ["bn", "Blanco y negro", { contraste: 1.1, saturacion: 0 }]];
  const cssLook = (l) => `contrast(${l.contraste ?? 1}) saturate(${l.saturacion ?? 1}) brightness(${1 + (l.brillo ?? 0)})`;
  function lookActual() {   // null = uno a la medida, hecho en Avanzado o por la IA
    const l = (E.plan.proyecto || {}).look || {};
    if (typeof l.vineta === "string" || typeof l.vineta === "number") return null;
    const igual = (a) => [["contraste", 1], ["saturacion", 1], ["brillo", 0]].every(([k, d]) => Math.abs((a[k] ?? d) - (l[k] ?? d)) < 1e-6) && !!a.vineta === !!l.vineta;
    const f = LOOKS.find(([, , a]) => igual(a)); return f ? f[0] : null;
  }
  async function ponerLook(id) {
    const l = LOOKS.find((x) => x[0] === id)[2];
    const props = { contraste: l.contraste ?? null, saturacion: l.saturacion ?? null, brillo: l.brillo ?? null, vineta: l.vineta ?? null };
    if (await hacer({ op: "seccion_props", seccion: "proyecto.look", props }, { mantenerSel: true })) { ED.dimensionarVisor(); pintar(); }
  }
  const FORMATOS = [["9:16", "Vertical", "Reels y TikTok"], ["1:1", "Cuadrado", "Publicaciones"], ["16:9", "Horizontal", "YouTube"]];
  const formatoActual = () => { const v = V(), p = v.W / v.H; return Math.abs(p - 16 / 9) < 0.02 ? "16:9" : Math.abs(p - 9 / 16) < 0.02 ? "9:16" : Math.abs(p - 1) < 0.02 ? "1:1" : null; };
  async function ponerFormato(f) {
    ED.pausa();
    await E.cola;
    const previo = { plan: E.plan, sel: E.sel };
    ED.marcarGuardado("guardando"); ocupar("Cambiando el formato…");
    try {
      const r = await pedir(`${pidURL()}/editor/version_formato`, { method: "POST", json: { formato: f } });
      if (!r.ok) { ED.marcarGuardado("error"); return fallo(r.d.detail); }
      await ED.cargar(true);
      await encuadrarTodo(E.plan._hecho_en_simple || f === "16:9" ? "fondo" : null);
      E.undo.push(previo); E.redo = [];
      ED.marcarGuardado("ok"); ED.ponerT(E.t);
      decir(`Formato ${f}`); aviso(`Tu video ahora es ${FORMATOS.find((x) => x[0] === f)[1].toLowerCase()} (${f}).`, true);
    } finally { ocupar(""); pintar(true); ED.dimensionarVisor(); ED.actualizarVisor(); }
  }
  const nomEf = (e) => (typeof e === "string" ? e : e.efecto || e.preset);
  const reencuadre = (t) => (t.efectos || []).find((e) => nomEf(e) === "reencuadre" || nomEf(e) === "reencuadre_9x16");
  const modoEncuadre = (t) => { const e = reencuadre(t); return !e ? null : (typeof e === "string" ? "seguir" : e.modo || "seguir"); };
  const conEncuadre = (t, modo) => [{ efecto: "reencuadre", modo, ...(modo === "fondo" ? { hud: "no" } : {}) }, ...(t.efectos || []).filter((e) => e !== reencuadre(t))];
  // Cada video cuya forma no es la del cuadro: entero con fondo, o llenando la pantalla.
  async function opsEncuadre(modo) {
    const ls = planas(), rutas = ls.map((x) => E.fuentes[x.fuente] || {}).filter((f) => f.tipo === "video").map((f) => f.ruta);
    const medida = await medir([...new Set(rutas)]), ops = [];
    for (const x of ls) {
      const f = E.fuentes[x.fuente]; if (!f || f.tipo !== "video" || !noCuadra(medida(f.ruta))) continue;
      const t = ED.tomaCruda(x.g, x.k); if (modoEncuadre(t) === modo) continue;
      ops.push({ op: "toma_props", g: x.g, k: x.k, props: { efectos: conEncuadre(t, modo) }, toda_serie: true });
    }
    return ops;
  }
  async function encuadrarTodo(modo) {   // null = se queda el automático
    const ops = modo ? await opsEncuadre(modo) : [];
    return !ops.length || hacer({ op: "lote", desc: "acomodar videos", ops }, { sinHistorial: true, mantenerSel: true });
  }
  // Lo llama el visor (editor_player.js) en cada video: lo muestra entero o lleno, como saldrá. En Avanzado, como siempre.
  function encuadrar(v, x) {
    let ajuste = "";
    if (activo() && E.plan) { const t = (E.plan.timeline[x.g] || { tomas: [] }).tomas[x.ti], m = t && modoEncuadre(t); if (m) ajuste = m === "fondo" || m === "mixto" || m === "pila" ? "contain" : "cover"; }
    if (v._encuadre !== ajuste) { v._encuadre = ajuste; v.style.objectFit = ajuste; }
  }

  // ================================================================== entrada y sonido de un clip
  const TRANS = [["", "Corte"], ["fade", "Fundido"], ["fadeblack", "A negro"], ["slideleft", "Deslizar"], ["zoomin", "Acercar"], ["wipeleft", "Barrido"]];
  const transDe = (x) => (x.k === 0 && x.g > 0 ? V().grupos[x.g].transicion : null);
  async function ponerTrans(x, tipo) {
    const n = planas().indexOf(x), prev = planas()[n - 1]; if (!prev) return;
    const dur = r3(clamp(Math.min(x.dur, prev.dur) * 0.4, 0.1, 0.5)), transicion = tipo ? { tipo, dur } : null;
    if (x.k > 0 && !tipo) return;
    const ok = await cambiar(x.k === 0 ? { op: "grupo_props", g: x.g, props: { transicion } }
      : { op: "lote", desc: "entrada del clip", ops: [{ op: "grupo_dividir", g: x.g, k: x.k }, { op: "grupo_props", g: x.g + 1, props: { transicion } }] }, { mantenerSel: true });
    if (ok) { const y = planas()[n]; elegirClip(y, { mover: false }); if (tipo) { ED.pausa(); ED.ponerT(r3(y.t0 + dur / 2)); } }
  }
  function sonido(x) {   // "si" | "no" (silenciado) | "sin" (el video no lleva el sonido de este archivo) | null (no tiene)
    const vz = E.plan.voz, f = E.fuentes[x.fuente], md = f && S.medidas[nr(f.ruta)];
    if (!f || f.tipo !== "video" || (md && !md.audio)) return null;
    if (!vz || vz.activa === false || vz.sincronizada === false || (vz.fuentes_solo_declaradas && !(vz.fuentes || {})[x.fuente])) return "sin";
    return x.voz ? "si" : "no";
  }
  async function ponerSonido(x, on) {
    const ops = [{ op: "toma_props", g: x.g, k: x.k, props: { voz: on ? null : false } }];
    if (on && sonido(x) === "sin") {
      const vz = E.plan.voz || {};
      if (vz.activa === false || vz.sincronizada === false) return aviso("El sonido de este video se armó en Avanzado. Actívalo ahí.");
      // solo se enciende este clip: los demás del mismo archivo siguen callados
      for (const y of planas()) if (y.fuente === x.fuente && !(y.g === x.g && y.k === x.k)) ops.push({ op: "toma_props", g: y.g, k: y.k, props: { voz: false } });
      ops.unshift({ op: "seccion_props", seccion: "voz", props: { ...(E.plan.voz ? {} : { velocidad: "atempo", fuentes_solo_declaradas: true }), fuentes: { ...(vz.fuentes || {}), [x.fuente]: { pista: 0, separar: false, limpiar: false, normalizar: false } } } });
    }
    if (await hacer(lote(ops, "sonido del clip"), { mantenerSel: true })) pintar();
  }

  // ================================================================== descargar
  function bajar() { const a = el("a", { href: `${pidURL()}/video/final?t=${Date.now()}`, download: `${(E.plan && E.plan.titulo) || E.pid}.mp4` }); document.body.append(a); a.click(); a.remove(); decir("Descargando tu video"); }
  async function descargar() {
    if (!E.plan) return aviso("Todavía no hay video que descargar. Sube uno o pídeselo a la IA.");
    if (S.bajando) return;
    ED.pausa(); await E.cola;
    if (S.finalHash === E.hash) return bajar();
    const hash = E.hash, pid = E.pid;
    const r = await pedir(`${pidURL()}/tareas/final`, { method: "POST", json: {} });
    if (!r.ok) return r.status === 409 ? aviso("Espera a que termine lo que se está preparando y vuelve a pulsar Descargar.") : fallo(r.d.detail);
    S.bajando = pid; barraBajar(0.01); if (DE().vigilar) DE().vigilar();
    aviso("Estoy preparando tu video en buena calidad. Puedes seguir editando; se descarga solo al terminar.");
    for (;;) {
      await new Promise((ok) => setTimeout(ok, 1000));
      const q = await pedir(`/api/proyectos/${encodeURIComponent(pid)}/estado`).catch(() => null);
      if (!q || !q.ok) { if (q && q.status === 404) { S.bajando = null; return barraBajar(0); } continue; }
      if (q.d.corriendo) { barraBajar(DE().progresoTarea ? Math.max(0.01, DE().progresoTarea(q.d).frac) : 0.01); continue; }
      S.bajando = null; barraBajar(0);
      if (q.d.ok) { if (E.pid === pid) { S.finalHash = hash; bajar(); } } else if (!DE().tareas) fallo("No se pudo preparar el video. Inténtalo otra vez.");
      return;
    }
  }
  function barraBajar(f) {
    const b = $("#sp-descargar"); if (!b) return;
    const pc = Math.round(f * 100);
    b.classList.toggle("trabajando", f > 0); b.style.setProperty("--av", pc + "%");
    b.querySelector(".txt").textContent = f > 0 ? `${pc} %` : "Descargar";
    b.setAttribute("aria-label", f > 0 ? `Preparando tu video, ${pc} por ciento` : "Descargar el video");
  }
  function ocupar(txt) { const o = $("#sp-ocupado"); if (!o) return; o.hidden = !txt; o.lastChild.textContent = txt; }

  // ================================================================== paneles
  const TITULO = { agregar: "Agregar", clip: "Clip", texto: "Texto", musica: "Música", filtros: "Filtros", formato: "Formato" };
  // el marco punteado del texto solo se ve mientras se edita ese texto
  function soltarTexto() { if (E.sel && E.sel.tipo === "overlays") { E.sel = null; E.multi = []; ED.colocarOverlays(); } }
  function abrirPanel(id, o = {}) {
    if (id === "ia") return abrirIA();
    if (S.panel === "ia") cerrarIA();
    const a = document.activeElement;
    if (a && a.closest && a.closest("#sp-herr, #sp-tira")) S.abridor = a.dataset.f || null;
    const nuevo = S.panel !== id; S.panel = id;
    if (nuevo && id !== "texto") { S.texto = null; soltarTexto(); }
    pintar(o.forzar || nuevo);
    if (nuevo) { const p = $("#sp-cuerpo"); if (p) p.scrollTop = 0; }
  }
  function cerrarPanel() {
    if (S.panel === "ia") return cerrarIA();
    const a = document.activeElement, dentro = a && a.closest && a.closest("#sp-panel");
    if (dentro) a.blur();   // guarda lo que se estaba escribiendo
    S.panel = null; S.texto = null; soltarTexto(); pintar(true);
    if (dentro) { const b = S.abridor && $(`#simple [data-f="${CSS.escape(S.abridor)}"]`); (b || $("#sp-play")).focus(); }
  }
  function abrirIA() { const b = $('#der-tabs button[data-d="ia"]'); if (b) b.click(); setTimeout(() => { const ta = $("#der-ia textarea"); if (ta) ta.focus(); }, 60); }
  function cerrarIA() { const b = $('#der-tabs button[data-d="insp"]'); if (b) b.click(); }

  function panelClip(c) {
    const x = clipSel(); if (!x) { c.append(nota("Toca un clip de abajo para editarlo.")); return; }
    const ls = planas(), n = ls.indexOf(x), t = ED.tomaCruda(x.g, x.k), f = E.fuentes[x.fuente], foto = f && f.tipo === "imagen", video = f && f.tipo === "video" && !x.negro;
    const set = (props) => ({ op: "toma_props", g: x.g, k: x.k, props });
    c.append(el("div", { class: "sp-fila cuatro" },
      boton("Antes", "chevron-left", () => moverClip(n, n - 1), { f: "antes", off: n === 0, aria: "Mover el clip un lugar antes", clase: "alto" }),
      boton("Después", "chevron-right", () => moverClip(n, n + 1), { f: "despues", off: n === ls.length - 1, aria: "Mover el clip un lugar después", clase: "alto" }),
      boton("Duplicar", "copy", () => duplicar(), { clase: "alto" }),
      boton("Borrar", "trash-2", () => borrar(), { clase: "alto peligro", off: ls.length <= 1, tit: ls.length <= 1 ? "Tu video necesita al menos un clip" : undefined })));
    if (x.negro) c.append(nota("Este clip es una pantalla de color. Su contenido se cambia en Avanzado."));
    if (foto) c.append(campo("¿Cuánto dura la foto?", rango("Duración de la foto", r3(x.dur), { min: 0.5, max: 15, step: 0.5, texto: seg }, (v) => cambiar({ ...set({ dur: v }), ripple: true }, { mantenerSel: true }))),
      campo("Movimiento", opciones("Movimiento", [["fijo", "Quieta"], ["push", "Acercar"], ["pull", "Alejar"], ["pan_der", "Recorrer"]], x.movimiento || "fijo", (v) => hacer(set({ movimiento: v === "fijo" ? null : v, zoom: null, pan_x: null, pan_y: null }), { mantenerSel: true }).then(() => pintar()))));
    if (video) {
      c.append(campo("Recortar", recortador(x, f)));
      if (!t.rampa && !t.congelar) c.append(campo("Velocidad", opciones("Velocidad", [[0.5, "0.5×", "Cámara lenta"], [0.75, "0.75×"], [1, "Normal"], [1.5, "1.5×"], [2, "2×", "El doble de rápido"]], x.velocidad || 1, (v) => cambiar({ op: "toma_velocidad", g: x.g, k: x.k, velocidad: v, mantener_fuente: true, ripple: true }, { mantenerSel: true }))));
      const s = sonido(x);
      if (s) c.append(campo("Sonido", opciones("Sonido", [[true, "Se escucha"], [false, "En silencio"]], s === "si", (v) => ponerSonido(x, v)), s === "sin" ? nota("Hoy este clip no suena en el video. Puedes activarlo.") : null));
    }
    if (n > 0) {
      const tr = transDe(x), conocida = !tr || TRANS.some(([v]) => v === tr.tipo);
      c.append(campo("¿Cómo entra este clip?", opciones("Entrada", TRANS, tr ? tr.tipo : "", (v) => ponerTrans(x, v), "tres"), conocida ? null : nota(`Tiene una entrada hecha en Avanzado (${ED.humano(tr.tipo)}). Se conserva mientras no elijas otra.`)));
    }
    const med = f && S.medidas[nr(f.ruta)];
    if (video && noCuadra(med)) c.append(campo("¿Cómo se acomoda en la pantalla?", opciones("Encuadre", [["fondo", "Completo"], ["centro", "Llenar"]], modoEncuadre(t), (v) => hacer(set({ efectos: conEncuadre(t, v) }), { mantenerSel: true }).then(() => { pintar(); ED.actualizarVisor(); }))));
    if (video && !med && !S.midiendo) { S.midiendo = true; medir([f.ruta]).finally(() => { S.midiendo = false; }).then(() => { if (S.panel === "clip" && S.medidas[nr(f.ruta)]) pintar(); }); }
    const av = [], fx = (t.efectos || []).filter((e) => e !== reencuadre(t)).length + (V().grupos[x.g].efectos || []).length;
    for (const [si, txt] of [[(t.keyframes || []).length, "movimientos de cámara"], [t.rampa, "velocidad variable"], [t.congelar, "imagen congelada"], [fx, cuantos(fx, "efecto", "efectos")], [t.color, "color propio"], [t.cuadro, "composición especial"],
      [!foto && ((t.movimiento && t.movimiento !== "fijo") || t.zoom), "acercamiento"], [t.shake, "sacudida"], [t.desenfoque, "desenfoque"], [t.oscurecer, "final a negro"]]) if (si) av.push(txt);
    c.append(soloAvanzado(av) || "");
  }
  // Recorte con dos asas sobre los cuadros del video. Muestra el tramo usado y un margen para recuperar lo cortado.
  function recortador(x, f) {
    const vel = x.velocidad || 1, a0 = Number(x.inicio) || 0, b0 = r3(a0 + x.consumo), D = Math.max(f.dur ? f.dur - 0.05 : b0, b0);
    const m = Math.max(2, (b0 - a0) * 0.35), v0 = Math.max(0, a0 - m), v1 = Math.min(D, b0 + m), W = Math.max(0.1, v1 - v0), minimo = 0.2 * vel;
    let a = a0, b = b0, h = null, hecho = false;
    const pista = el("div", { class: "sp-pista", "aria-hidden": "true" }, ...Array.from({ length: 8 }, (_, i) => el("img", { alt: "", loading: "lazy", decoding: "async", draggable: "false", src: mini(x.fuente, v0 + W * (i + 0.5) / 8, 120) })));
    const izq = el("div", { class: "sp-velo" }), der = el("div", { class: "sp-velo der" }), marco = el("div", { class: "sp-marco" });
    const asa = (lado, nom) => el("div", { class: "sp-asa " + lado, role: "slider", tabindex: "0", "aria-label": nom, "aria-valuemin": "0", "aria-valuemax": String(r3(D)), "data-f": "asa" + lado }, el("i", {}));
    const A = asa("ini", "Inicio del clip"), B = asa("fin", "Final del clip"), txt = el("div", { class: "sp-rec-txt sp-num" });
    const pinta = () => {
      const p = (t) => ((t - v0) / W) * 100;
      izq.style.width = p(a) + "%"; der.style.width = (100 - p(b)) + "%"; marco.style.left = p(a) + "%"; marco.style.width = (p(b) - p(a)) + "%";
      A.style.left = p(a) + "%"; B.style.left = p(b) + "%";
      A.setAttribute("aria-valuenow", String(r3(a))); B.setAttribute("aria-valuenow", String(r3(b)));
      A.setAttribute("aria-valuetext", `Empieza en ${seg(a)} del video original`); B.setAttribute("aria-valuetext", `Termina en ${seg(b)} del video original`);
      txt.textContent = `Dura ${seg((b - a) / vel)}`;
    };
    const ver = (t) => { const q = x.t0 + (t - a0) / vel; if (q >= x.t0 && q < x.t0 + x.dur) ED.ponerT(r3(q)); };
    const guardar = () => { clearTimeout(h); if (hecho || (Math.abs(a - a0) < 0.01 && Math.abs(b - b0) < 0.01)) return; hecho = true; recortar(x, (a - a0) / vel, (b0 - b) / vel); };
    const poner = (lado, t) => { if (lado === "ini") { a = clamp(t, v0, b - minimo); ver(a); } else { b = clamp(t, a + minimo, v1); ver(b - 0.02); } pinta(); };
    const caja = el("div", { class: "sp-rec" }, pista, izq, der, marco, A, B);
    for (const [H, lado] of [[A, "ini"], [B, "fin"]]) {
      H.addEventListener("pointerdown", (e) => {
        if (e.button) return;
        e.preventDefault(); H.focus({ preventScroll: true }); H.setPointerCapture(e.pointerId); ED.pausa();
        const r = caja.getBoundingClientRect(), dx = e.clientX - (r.left + ((lado === "ini" ? a : b) - v0) / W * r.width);
        const mover = (ev) => { if (ev.pointerId === e.pointerId) poner(lado, v0 + clamp((ev.clientX - dx - r.left) / r.width, 0, 1) * W); };
        const soltar = (ev) => { if (ev.pointerId !== e.pointerId) return; H.removeEventListener("pointermove", mover); H.removeEventListener("pointerup", soltar); H.removeEventListener("pointercancel", soltar); guardar(); };
        H.addEventListener("pointermove", mover); H.addEventListener("pointerup", soltar); H.addEventListener("pointercancel", soltar);
      });
      H.addEventListener("keydown", (e) => {
        const d = { ArrowLeft: -0.1, ArrowDown: -0.1, ArrowRight: 0.1, ArrowUp: 0.1, PageDown: -1, PageUp: 1 }[e.key]; if (!d) return;
        e.preventDefault(); e.stopPropagation(); poner(lado, (lado === "ini" ? a : b) + d * (e.shiftKey ? 10 : 1) * vel); clearTimeout(h); h = setTimeout(guardar, 600);
      });
      H.addEventListener("blur", guardar);
    }
    pinta();
    const usar = (lado) => () => {
      const y = clipSel(); if (!y) return; const l = E.t - y.t0;
      if (l < 0.1 || l > y.dur - 0.1) return aviso("Mueve la barra de tiempo a un punto dentro de este clip.");
      recortar(y, lado === "ini" ? l : 0, lado === "fin" ? y.dur - l : 0);
    };
    return el("div", {}, caja, txt, el("div", { class: "sp-fila tres" }, boton("Empieza aquí", "skip-back", usar("ini"), { clase: "alto", f: "desdeaqui", tit: "Quita lo que está antes del momento que estás viendo" }),
      boton("Dividir aquí", "scissors", dividir, { clase: "alto", f: "dividirp", tit: "Corta el clip en dos en el momento que estás viendo" }), boton("Termina aquí", "skip-forward", usar("fin"), { clase: "alto", f: "hastaaqui", tit: "Quita lo que está después del momento que estás viendo" })));
  }

  function panelTexto(c) {
    const ovs = E.plan.overlays || [], o = S.texto !== null ? ovs[S.texto] : null;
    if (o) return editarTexto(c, S.texto, o);
    const est = ED.estilosTodos();
    c.append(campo("Agrega un texto", el("div", { class: "sp-estilos" }, ...ESTILOS.filter(([id]) => est[id]).map(([id, n]) => el("button", { type: "button", class: "sp-estilo e-" + id, "data-f": "est" + id, onclick: () => nuevoTexto(id) }, el("span", { "aria-hidden": "true" }, "Aa"), n)))));
    const par = ovs.map((q, i) => [q, i]), subs = par.filter(([q]) => esSub(q)), textos = par.filter(([q]) => textoSimple(q) && !esSub(q));
    const fila = ([q, i]) => el("li", {}, el("button", { type: "button", class: "sp-renglon", "data-f": "txt" + i, onclick: () => { S.texto = i; S.rafaga = null; E.sel = { tipo: "overlays", i }; E.multi = [E.sel]; ED.pausa(); ED.ponerT(enMedio(V().overlays[i])); pintar(true); } },
      ic("type", 16), el("span", { class: "sp-corta" }, q.texto || "(vacío)"), el("span", { class: "sp-num" }, reloj(V().overlays[i].t_in))));
    if (textos.length) c.append(campo("Textos de tu video", el("ul", { class: "sp-lista" }, ...textos.map(fila))));
    c.append(campo("Subtítulos automáticos", S.sub ? el("p", { class: "sp-nota", id: "sp-sub-av", role: "status" }, S.sub)
      : el("div", { class: "sp-fila dos" }, boton("Palabras grandes", "zap", () => subtitular("reels"), { f: "subr" }), boton("Renglones abajo", "rows-3", () => subtitular("clasico"), { f: "subc" })),
      S.sub ? null : nota(subs.length ? "Al hacerlos otra vez se reemplazan los de ahora." : "La app escucha tu video y escribe lo que se dice. Tarda un poco la primera vez.")));
    if (subs.length) c.append(el("details", { class: "sp-det" }, el("summary", {}, `Corregir ${cuantos(subs.length, "subtítulo", "subtítulos")}`), el("ul", { class: "sp-lista" }, ...subs.filter(([q]) => textoSimple(q)).map(fila))),
      boton("Quitar los subtítulos", "trash-2", () => hacer(lote(opsQuitarSubs(), "quitar subtítulos")).then((ok) => { if (ok) { E.sel = null; E.multi = []; pintar(true); ED.actualizarVisor(); aviso("Subtítulos quitados.", true); } }), { clase: "peligro" }));
    const av = [], cuenta = (fn, u, v) => { const n = ovs.filter(fn).length; if (n) av.push(cuantos(n, u, v)); };
    cuenta((q) => "texto" in q && !textoSimple(q), "texto animado", "textos animados"); cuenta((q) => "imagen" in q, "imagen o logo", "imágenes o logos"); cuenta((q) => "escena" in q || "guion" in q, "animación", "animaciones");
    c.append(soloAvanzado(av) || "");
  }
  function editarTexto(c, i, o) {
    const v = V().overlays[i], est = ED.estilosTodos();
    const ta = el("textarea", { id: "sp-texto", rows: 2, "aria-label": "Qué dice el texto", "data-f": "sp-texto" });
    ta.value = o.texto || "";
    const guardar = () => {
      clearTimeout(S.hT);
      const val = ta.value; if (!val.trim() || val === ta._v || val === o.texto && ta._v === undefined) return;
      ta._v = val; const seguida = S.rafaga === i; S.rafaga = i; if (seguida) E.redo = [];   // toda la ráfaga es un solo paso al deshacer
      hacer({ op: "lista_props", lista: "overlays", i, props: { texto: val } }, { mantenerSel: true, sinHistorial: seguida });
    };
    ta.addEventListener("input", () => { clearTimeout(S.hT); S.hT = setTimeout(guardar, 450); });
    ta.addEventListener("blur", () => { guardar(); S.rafaga = null; if (S.pend) setTimeout(() => pintar(), 60); });
    const cerca = (a, b) => Math.abs(a - b) < 0.06, dur = r3(v.t_out - v.t_in), todo = v.t_in < 0.05 && v.t_out > total() - 0.05;
    const esc_ = o.escala ?? 1, tam = cerca(esc_, 0.7) ? "ch" : cerca(esc_, 1.35) ? "gr" : cerca(esc_, 1) ? "no" : null;
    const nomEst = ESTILOS.some(([id]) => id === o.estilo) ? o.estilo : null;
    const ponDur = (d) => { if (d === "todo") return setTexto(i, { t_in: 0, t_out: "fin" }); const a = Math.min(v.t_in, Math.max(0, total() - 0.5)); return setTexto(i, { t_in: r3(a), t_out: r3(Math.min(total(), a + d)) }); };
    c.append(el("button", { type: "button", class: "sp-enlace volver", "data-f": "volver", onclick: () => { S.texto = null; E.sel = null; E.multi = []; pintar(true); ED.actualizarVisor(); } }, ic("chevron-left", 16), "Todos los textos"), ta,
      campo("Estilo", opciones("Estilo", ESTILOS.filter(([id]) => est[id]), nomEst, (s) => setTexto(i, { estilo: s, tamano: null, color: null, tipografia: null }), "tres"), o.estilo && !nomEst ? nota("Tiene un estilo hecho en Avanzado. Se conserva mientras no elijas otro.") : null),
      campo("Lugar", opciones("Lugar", [["arriba", "Arriba"], ["centro", "Centro"], ["abajo", "Abajo"]], o.pos ?? "centro", (p) => setTexto(i, { pos: p, dy: null, dx: null, x: null })), nota("También puedes arrastrarlo sobre el video.")),
      campo("Tamaño", opciones("Tamaño", [["ch", "Chico"], ["no", "Normal"], ["gr", "Grande"]], tam, (t) => setTexto(i, { escala: { ch: 0.7, no: null, gr: 1.35 }[t] }))),
      campo("Color", el("div", { class: "sp-colores", role: "group", "aria-label": "Color" }, ...COLORES.map(([h, n]) => el("button", { type: "button", class: "sp-color" + (h ? "" : " auto"), "data-f": "col" + h, "aria-label": n, title: n, "aria-pressed": String(h ? !!o.color && ED.hexDe(o.color).toUpperCase() === h : !o.color), style: h ? { background: h } : {}, onclick: () => setTexto(i, { color: h || null }) }, h ? null : "Auto")))),
      campo("¿Cuánto tiempo se ve?", opciones("Tiempo", [[2, "2 s"], [3, "3 s"], [5, "5 s"], ["todo", "Siempre"]], todo ? "todo" : [2, 3, 5].find((q) => cerca(dur, q)) ?? null, ponDur)),
      el("div", { class: "sp-fila dos" }, boton("Empieza aquí", "clock", () => { const a = r3(Math.min(E.t, Math.max(0, total() - 0.5))); setTexto(i, { t_in: a, t_out: r3(Math.min(total(), a + Math.max(0.5, dur))) }); }, { f: "aparece", tit: "El texto aparece en el momento que estás viendo" }),
        boton("Borrar texto", "trash-2", () => borrarTexto(i), { clase: "peligro" })));
  }

  function panelMusica(c) {
    const ms = V().musica, m = musicaSimple(), usada = new Set(ms.map((q) => nr((E.fuentes[q.fuente] || {}).ruta)));
    const otras = (E.medios || []).filter((q) => q.tipo === "audio" && q.rol !== "voz" && q.rol !== "efecto" && !usada.has(nr(q.ruta)));
    const puede = m || !ms.length;
    if (m) {
      c.append(el("div", { class: "sp-cancion" }, ic("music", 20), el("div", { class: "sp-corta" }, el("b", {}, ED.nombreFuente(m.fuente)), el("span", {}, m.n > 1 ? "Se repite hasta el final" : `Suena hasta ${reloj(m.fin)}`)),
        boton("Quitar", "trash-2", () => hacer(lote(ms.map((_, i) => ({ op: "lista_borrar", lista: "musica", i })).reverse(), "quitar música"), { mantenerSel: true }).then((ok) => { if (ok) { pintar(true); aviso("Música quitada.", true); } }), { clase: "peligro", aria: "Quitar la música" })),
        campo("Volumen de la música", rango("Volumen de la música", Math.round(m.vol * 100), { min: 0, max: 150, step: 5, texto: (x) => `${x} %` }, (x) => hacer(lote(V().musica.map((_, i) => ({ op: "lista_props", lista: "musica", i, props: { volumen: x / 100 } })), "volumen de la música"), { mantenerSel: true }))),
        Math.abs(m.fin - total()) > 0.3 ? boton("Que dure todo el video", "move-horizontal", () => hacer(lote(opsMusica(m), "música al largo del video"), { mantenerSel: true }).then(() => pintar(true))) : "");
    } else if (ms.length) c.append(soloAvanzado([`Música con ${cuantos(ms.length, "parte", "partes")}`]));
    if (puede) c.append(boton(m ? "Cambiar la canción" : "Elegir música de tu PC", "upload", async () => { const a = (await elegirArchivos("audio")).find((q) => q.tipo === "audio"); if (a) { await ED.cargarMedios(); await ponerMusica(a.ruta); } }, { clase: m ? "" : "principal", f: "elegirm" }));
    if (puede && otras.length) c.append(campo("Música de este proyecto", el("ul", { class: "sp-lista" }, ...otras.map((q) => el("li", {}, el("button", { type: "button", class: "sp-renglon", "data-f": "mus" + q.ruta, onclick: () => ponerMusica(q.ruta) }, ic("music", 16), el("span", { class: "sp-corta" }, corto(q)), el("span", { class: "sp-num" }, "Usar")))))));
    const vz = E.plan.voz;
    if (vz && vz.activa !== false && vz.sincronizada !== false) c.append(campo("Volumen del sonido de tus videos", rango("Volumen de los videos", Math.round((vz.volumen ?? 1) * 100), { min: 0, max: 200, step: 5, texto: (x) => `${x} %` }, (x) => hacer({ op: "seccion_props", seccion: "voz", props: { volumen: x / 100 } }, { mantenerSel: true })), m && (vz.ducking || {}).modo !== "ninguno" ? nota("Cuando alguien habla, la música baja sola en el video final.") : null));
  }
  function panelFiltros(c) {
    const act = lookActual(), x = ED.tomaEn(E.t) || planas().find((q) => !q.negro);
    const src = x && x.fuente ? mini(x.fuente, Number(x.inicio || 0) + x.consumo / 2) : "";
    c.append(el("div", { class: "sp-looks", role: "group", "aria-label": "Filtros" }, ...LOOKS.map(([id, n, l]) => el("button", { type: "button", "data-f": "look" + id, "aria-pressed": String(act === id), onclick: () => { if (act !== id) ponerLook(id); } },
      el("span", { class: "sp-look" + (l.vineta ? " vin" : "") }, src ? el("img", { src, alt: "", loading: "lazy", decoding: "async", style: { filter: cssLook(l) } }) : null), n))));
    if (!act) c.append(soloAvanzado(["Un filtro a la medida"], "Si eliges otro de aquí, lo reemplaza; puedes deshacerlo."));
    const n = (E.plan.efectos || []).length; c.append(soloAvanzado(n ? [cuantos(n, "efecto en todo el video", "efectos en todo el video")] : []) || "");
  }
  function panelFormato(c) {
    const act = formatoActual();
    c.append(el("div", { class: "sp-formatos", role: "group", "aria-label": "Formato del video" }, ...FORMATOS.map(([id, n, d]) => el("button", { type: "button", "data-f": "fmt" + id, "aria-pressed": String(act === id), onclick: () => { if (act !== id) ponerFormato(id); } },
      el("span", { class: "sp-forma f" + id.replace(":", "x"), "aria-hidden": "true" }), el("b", {}, n), el("span", {}, id), el("small", {}, d)))));
    if (!act) c.append(soloAvanzado([`Un tamaño a la medida (${V().W}×${V().H})`]));
    const hay = el("div", {}); c.append(hay);
    medir([...new Set(planas().map((x) => E.fuentes[x.fuente]).filter((f) => f && f.tipo === "video").map((f) => f.ruta))]).then((med) => {
      const otra = planas().filter((x) => { const f = E.fuentes[x.fuente]; return f && f.tipo === "video" && noCuadra(med(f.ruta)); });
      if (!hay.isConnected || !otra.length) return;
      const modos = new Set(otra.map((x) => modoEncuadre(ED.tomaCruda(x.g, x.k))));
      hay.append(campo("Tus videos tienen otra forma. ¿Cómo los acomodo?", opciones("Acomodar", [["fondo", "Completos"], ["centro", "Llenar la pantalla"]], modos.size === 1 ? [...modos][0] : null, async (v) => {
        const ops = await opsEncuadre(v); if (ops.length && await hacer(lote(ops, "acomodar videos"), { mantenerSel: true })) { pintar(true); ED.actualizarVisor(); }
      }), nota("Completos: se ve todo, con un fondo borroso. Llenar: se recortan las orillas.")));
    });
  }
  function panelAgregar(c) {
    c.append(boton("Elegir de tu PC", "upload", () => agregar(), { clase: "principal", f: "elegir" }), nota("Videos, fotos o música. También puedes arrastrarlos a esta ventana."));
    const ls = (E.medios || []).filter((m) => m.tipo !== "audio"), sel = clipSel();
    if (ls.length) c.append(campo("Archivos de este proyecto", el("div", { class: "sp-medios" }, ...ls.map((m) => el("button", { type: "button", "data-f": "med" + m.ruta, "aria-label": `Agregar ${corto(m)}`, onclick: () => recibir([m]) },
      el("span", { class: "sp-mini" }, el("img", { alt: "", loading: "lazy", decoding: "async", src: mini(m.ruta, 1) }), ic("plus", 18)), el("span", { class: "sp-corta" }, corto(m))))), nota(sel ? "Se agrega después del clip elegido." : "Se agrega al final.")));
  }
  const PANEL = { clip: panelClip, texto: panelTexto, musica: panelMusica, filtros: panelFiltros, formato: panelFormato, agregar: panelAgregar };
  const editando = () => { const a = document.activeElement; return !!(a && a.closest && a.closest("#sp-cuerpo") && (a.id === "sp-texto" || a.type === "range")); };
  function pintarPanel(forzar) {
    const deed = $("#deed"), p = $("#sp-panel"); if (!p) return;
    const id = E.plan || S.panel === "ia" ? S.panel : null;
    deed.classList.toggle("sp-con-panel", !!id); deed.classList.toggle("sp-ia", id === "ia");
    p.hidden = !id || id === "ia";
    for (const b of $$("#sp-herr [data-p]")) b.setAttribute("aria-expanded", String(b.dataset.p === id));
    if (p.hidden) return;
    const c = $("#sp-cuerpo"), clave = id + (S.texto ?? "");
    if (editando() && !forzar && c.dataset.p === clave) { S.pend = true; return; }
    S.pend = false;
    const a = document.activeElement, f = a && c.contains(a) ? a.dataset.f : null;
    const top = c.scrollTop, misma = c.dataset.p === clave, abiertos = misma && !!c.querySelector("details[open]");
    c.dataset.p = clave;
    const x = clipSel();
    $("#sp-tit").textContent = id === "clip" && x ? `Clip ${planas().indexOf(x) + 1} de ${planas().length}` : TITULO[id];
    c.innerHTML = "";
    try { PANEL[id](c); } catch (e) { console.error(e); c.append(nota("No se pudo mostrar esta parte. Cierra y vuelve a abrir el panel.")); }
    if (abiertos) $$("details", c).forEach((d) => { d.open = true; });
    if (misma) c.scrollTop = top;
    if (f) { const q = c.querySelector(`[data-f="${CSS.escape(f)}"]`); (q && !q.disabled ? q : $("#sp-tit")).focus({ preventScroll: true }); }
  }

  // ================================================================== tira de clips
  function pintarTira() {
    const tira = $("#sp-tira"), ls = planas(), x = clipSel();
    const datos = ls.map((q) => ({ f: q.fuente, t: r3((Number(q.inicio) || 0) + q.consumo / 2), d: q.dur, n: q.negro, v: q.velocidad, m: sonido(q) === "no", tr: (transDe(q) || {}).tipo || "" }));
    const llave = E.pid + JSON.stringify(datos);
    if (llave !== S.llave || !tira.children.length) {
      S.llave = llave;
      const a = document.activeElement, foco = a && tira.contains(a) ? a.dataset.f : null, izq = tira.scrollLeft;
      tira.innerHTML = "";
      datos.forEach((d, i) => {
        const fu = E.fuentes[d.f], nom = d.n ? "pantalla de color" : fu ? ED.nombreFuente(d.f) : "clip";
        tira.append(el("li", { class: "sp-clip", "data-i": i }, d.tr ? el("span", { class: "sp-union", "aria-hidden": "true", html: ico("arrow-right-left", 12) }) : null,
          el("button", { type: "button", "data-f": "clip" + i, "aria-pressed": "false", "aria-describedby": "sp-ayuda-tira", "aria-label": `Clip ${i + 1} de ${datos.length}: ${nom}, dura ${seg(d.d)}${d.m ? ", en silencio" : ""}${d.v && d.v !== 1 ? `, velocidad ${d.v}` : ""}` },
            d.n || !fu ? el("span", { class: "sp-negro" }) : el("img", { alt: "", loading: "lazy", decoding: "async", draggable: "false", src: mini(d.f, d.t) }),
            el("span", { class: "sp-n" }, String(i + 1)), el("span", { class: "sp-marcas" }, d.v && d.v !== 1 ? el("span", { class: "sp-marca" }, `${d.v}×`) : null, d.m ? el("span", { class: "sp-marca", html: ico("volume-x", 12) }) : null),
            el("span", { class: "sp-dur" }, seg(d.d)))));
      });
      tira.append(el("li", { class: "sp-mas" }, el("button", { type: "button", "data-f": "mas", "aria-label": "Agregar videos o fotos", onclick: () => abrirPanel("agregar") }, ic("plus", 22))));
      tira.scrollLeft = izq;
      if (foco) { const q = tira.querySelector(`[data-f="${CSS.escape(foco)}"]`); if (q) q.focus({ preventScroll: true }); }
    }
    const n = x ? ls.indexOf(x) : -1;
    for (const li of $$(".sp-clip", tira)) { const on = Number(li.dataset.i) === n; li.classList.toggle("sel", on); li.querySelector("button").setAttribute("aria-pressed", String(on)); }
    tiempo(true);
  }
  // Arrastrar para reordenar: ratón directo; con el dedo, mantener pulsado (así deslizar sigue moviendo la tira).
  // Alternativas: botones Antes/Después del clip y Alt + flechas.
  function enlazarTira(tira) {
    let A = null;
    const fin = () => {
      if (!A) return; cancelAnimationFrame(A.raf); clearTimeout(A.h);
      A.li.classList.remove("lleva"); A.li.style.translate = ""; tira.classList.remove("arrastrando", "caer"); tira.style.removeProperty("--caer"); document.documentElement.classList.remove("sp-agarra"); A = null;
    };
    const lugar = () => {   // lugar donde caería: por la mitad de cada clip en el acomodo
      const r = tira.getBoundingClientRect(), px = clamp(A.x, r.left, r.right) - r.left + tira.scrollLeft, lis = $$(".sp-clip", tira);
      let j = lis.findIndex((l) => px < l.offsetLeft + l.offsetWidth / 2); if (j < 0) j = lis.length;
      const u = lis[lis.length - 1];
      tira.style.setProperty("--caer", (j < lis.length ? lis[j].offsetLeft - 6 : u.offsetLeft + u.offsetWidth + 2) + "px");
      A.j = j > A.i ? j - 1 : j; tira.classList.toggle("caer", A.j !== A.i);
    };
    const seguir = () => { A.li.style.translate = `${A.x - A.x0 + tira.scrollLeft - A.s0}px 0`; lugar(); };
    const bucle = () => {
      if (!A || !A.on) return;
      const r = tira.getBoundingClientRect(), z = Math.min(70, r.width / 3), d = A.x < r.left + z ? A.x - (r.left + z) : A.x > r.right - z ? A.x - (r.right - z) : 0;
      if (d) { const s = tira.scrollLeft; tira.scrollLeft += clamp(d / 6, -16, 16); if (tira.scrollLeft !== s) seguir(); }
      A.raf = requestAnimationFrame(bucle);
    };
    const empezar = () => {
      if (!A) return;
      A.on = true; ED.pausa(); A.li.classList.add("lleva"); tira.classList.add("arrastrando"); document.documentElement.classList.add("sp-agarra");
      try { tira.setPointerCapture(A.id); } catch { A.on = false; return fin(); }
      seguir(); A.raf = requestAnimationFrame(bucle);
    };
    tira.addEventListener("pointerdown", (e) => {
      const li = e.target.closest(".sp-clip"); if (!li || e.button || A || planas().length < 2) return;
      A = { id: e.pointerId, li, i: Number(li.dataset.i), j: Number(li.dataset.i), x0: e.clientX, y0: e.clientY, x: e.clientX, s0: tira.scrollLeft, on: false, dedo: e.pointerType === "touch" };
      if (A.dedo) A.h = setTimeout(empezar, 280);
    });
    tira.addEventListener("pointermove", (e) => {
      if (!A || e.pointerId !== A.id) return;
      A.x = e.clientX;
      if (A.on) return seguir();
      if (Math.hypot(e.clientX - A.x0, e.clientY - A.y0) > 7) { if (A.dedo) fin(); else empezar(); }
    });
    tira.addEventListener("pointerup", (e) => { if (!A || e.pointerId !== A.id) return; const { on, i, j } = A; fin(); if (on) { tira._sinClic = performance.now(); if (i !== j) moverClip(i, j); } });
    tira.addEventListener("pointercancel", (e) => { if (A && e.pointerId === A.id) fin(); });
    tira.addEventListener("touchmove", (e) => { if (A && A.on) e.preventDefault(); }, { passive: false });
    tira.addEventListener("contextmenu", (e) => { if (A && A.dedo) e.preventDefault(); });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && A && A.on) { e.stopPropagation(); fin(); decir("No se movió el clip"); } }, true);
    tira.addEventListener("click", (e) => {
      const li = e.target.closest(".sp-clip"); if (!li || performance.now() - (tira._sinClic || -1e3) < 80) return;
      const x = planas()[Number(li.dataset.i)], y = clipSel();
      if (y && x && y.g === x.g && y.k === x.k && S.panel === "clip") return cerrarPanel();
      elegirClip(x);
    });
    tira.addEventListener("keydown", (e) => {
      const b = e.target.closest(".sp-clip button"); if (!b) return;
      const i = Number(b.closest("li").dataset.i), n = planas().length, irA = (k) => { const q = tira.querySelector(`[data-f="clip${k}"]`); if (q) { q.focus({ preventScroll: true }); q.closest("li").scrollIntoView({ block: "nearest", inline: "nearest" }); } };
      const corta = () => { e.preventDefault(); e.stopPropagation(); };
      if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
        corta(); const d = e.key === "ArrowRight" ? 1 : -1;
        if (!e.altKey) irA(clamp(i + d, 0, n - 1)); else if (i + d >= 0 && i + d < n) moverClip(i, i + d).then((ok) => ok && irA(i + d));
      } else if (e.key === "Home" || e.key === "End") { corta(); irA(e.key === "Home" ? 0 : n - 1); }
      else if (e.key === "Delete" || e.key === "Backspace") { corta(); borrar(planas()[i]).then(() => irA(Math.min(i, planas().length - 1))); }
    });
  }

  // ================================================================== tiempo, vacío y pintado general
  function tiempo(forzar) {
    const r = $("#sp-barra"); if (!r || !E.plan) return;
    const txt = `${reloj(E.t)} / ${reloj(total())}`;
    if (forzar || S.txt !== txt) { S.txt = txt; $("#sp-tiempo").textContent = txt; r.setAttribute("aria-valuetext", `${reloj(E.t)} de ${reloj(total())}`); }
    if (forzar) r.max = r3(total());
    r.value = E.t; if (DE().pintarRango) DE().pintarRango(r);
    const i = planas().findIndex((x) => E.t >= x.t0 - 1e-6 && E.t < x.t0 + x.dur - 1e-6);
    if (forzar || i !== S.enClip) { S.enClip = i; for (const li of $$("#sp-tira .sp-clip")) li.classList.toggle("ahora", Number(li.dataset.i) === i); }
  }
  function pintarVacio() {
    $("#sp-vacio").hidden = !!E.plan; if (E.plan) return;
    const n = (E.medios || []).filter((m) => m.tipo !== "audio").length, usar = $("#sp-usar");
    usar.hidden = !n; usar.textContent = n === 1 ? "Empezar con el archivo que ya subiste" : `Empezar con los ${n} archivos que ya subiste`;
  }
  function pintar(forzar) {
    if (!activo() || !E.abierto || !$("#simple")) return;
    $("#deed").classList.toggle("sp-sin-plan", !E.plan);
    pintarVacio();
    if (S.texto !== null && !textoSimple(((E.plan || {}).overlays || [])[S.texto])) S.texto = null;
    for (const b of $$("#deed [data-hist]")) b.disabled = !E.plan || !E[b.dataset.hist].length;
    const bd = $("#sp-descargar"); if (bd) bd.disabled = !E.plan;
    if (E.plan) pintarTira();
    pintarPanel(forzar);
    $("#sp-bloqueo").hidden = !E.bloqueado;
  }
  // El visor eligió algo (p. ej. tocaron un texto sobre el video).
  function seleccion() {
    const s = E.sel;
    if (s && s.tipo === "overlays" && S.texto !== s.i && textoSimple(((E.plan || {}).overlays || [])[s.i]) && S.panel !== "musica") {
      S.rafaga = null; S.texto = s.i; if (S.panel === "ia") cerrarIA(); S.panel = "texto"; pintar(true);
    }
  }

  // ================================================================== montaje, entrada y salida
  const HERR = [["agregar", "Agregar", "plus"], ["dividir", "Dividir", "scissors"], ["texto", "Texto", "type"], ["musica", "Música", "music"], ["filtros", "Filtros", "wand-sparkles"], ["formato", "Formato", "scan"]];
  // en el celular la barra de herramientas se esconde con un panel abierto: deshacer y rehacer pasan a su cabecera
  const hist = (icono, nombre, fn) => el("button", { type: "button", class: "sp-h sp-mov", "data-hist": icono, "aria-label": nombre, onclick: fn, html: ico(icono, 20) });
  function montar() {
    const deed = $("#deed"); if (!deed || deed.querySelector("#simple")) return;
    S.llave = "";
    $("#mon-prog").append(
      el("div", { class: "sp-trans", id: "sp-trans" },
        el("button", { type: "button", class: "sp-play", id: "sp-play", "aria-label": "Reproducir", title: "Reproducir o pausar (Espacio)", html: ico("play", 22), onclick: () => ED.alternarPlay() }),
        el("input", { type: "range", id: "sp-barra", min: 0, max: 1, step: 0.02, value: 0, "aria-label": "Momento del video" }),
        el("span", { class: "sp-num", id: "sp-tiempo" }, "0:00 / 0:00"),
        el("button", { type: "button", class: "sp-btn", id: "sp-ver", "aria-label": "Ver cómo queda", title: "Prepara el video con todo y lo reproduce tal como quedará", onclick: () => { if (E.plan) ED.vistaPrevia(); } }, ic("eye", 18), el("span", { class: "txt" }, "Ver cómo queda"))),
      el("div", { class: "sp-vacio", id: "sp-vacio", hidden: true }, el("div", { class: "sp-vacio-caja" }, el("span", { class: "sp-vacio-ico", html: ico("film", 36), "aria-hidden": "true" }),
        el("h2", {}, "Empecemos tu video"), el("p", {}, "Arrastra aquí tus videos o fotos, o elige una opción."),
        el("div", { class: "sp-vacio-btns" }, boton("Sube tu video", "upload", () => agregar(), { clase: "principal", f: "subir" }), boton("Pídeselo a la IA", "sparkles", abrirIA, { f: "pedir" })),
        el("button", { type: "button", class: "sp-enlace", id: "sp-usar", hidden: true, onclick: () => recibir((E.medios || []).filter((m) => m.tipo !== "audio")) }))),
      el("div", { class: "sp-ocupado", id: "sp-ocupado", role: "status", hidden: true }, el("span", { class: "giro" }), el("span", {})));
    $("#de-mid").append(el("aside", { class: "sp-panel", id: "sp-panel", hidden: true, "aria-labelledby": "sp-tit" },
      el("div", { class: "sp-cab" }, el("h2", { id: "sp-tit", tabindex: "-1" }), hist("undo", "Deshacer", () => ED.deshacer()), hist("redo", "Rehacer", () => ED.rehacer()), el("button", { type: "button", class: "sp-btn", id: "sp-listo", onclick: cerrarPanel }, ic("check", 18), el("span", {}, "Listo"))),
      el("div", { class: "sp-cuerpo", id: "sp-cuerpo" })));
    $("#de-der").prepend(el("div", { class: "sp-cab sp-cab-ia" }, el("h2", {}, "Asistente IA"), el("button", { type: "button", class: "sp-btn", onclick: () => { cerrarIA(); $("#btn-ia").focus(); } }, ic("check", 18), el("span", {}, "Listo"))));
    const tira = el("ol", { class: "sp-tira", id: "sp-tira", "aria-label": "Clips de tu video, en orden" });
    deed.append(el("section", { class: "simple", id: "simple", "aria-label": "Editor simple" },
      el("div", { class: "sp-bloqueo", id: "sp-bloqueo", role: "status", hidden: true }, el("span", { class: "giro" }), "La IA está trabajando en tu video. En cuanto termine puedes seguir."),
      tira, el("p", { class: "sp-oculto", id: "sp-ayuda-tira" }, "Enter para editarlo. Alt y flechas para moverlo. Suprimir para borrarlo."),
      el("div", { class: "sp-herr", id: "sp-herr", role: "group", "aria-label": "Herramientas" },
        el("div", { class: "sp-hist" },
          el("button", { type: "button", class: "sp-h", id: "sp-deshacer", "data-hist": "undo", title: "Deshacer (Ctrl+Z)", "aria-label": "Deshacer", onclick: () => ED.deshacer(), html: ico("undo", 20) }),
          el("button", { type: "button", class: "sp-h", id: "sp-rehacer", "data-hist": "redo", title: "Rehacer (Ctrl+Y)", "aria-label": "Rehacer", onclick: () => ED.rehacer(), html: ico("redo", 20) })),
        ...HERR.map(([id, n, i]) => el("button", { type: "button", class: "sp-h", "data-f": "h-" + id, ...(id === "dividir" ? { title: "Corta el clip en el momento que estás viendo (S)" } : { "data-p": id, "aria-expanded": "false", "aria-controls": "sp-panel" }),
          onclick: () => (id === "dividir" ? dividir() : S.panel === id && S.texto === null ? cerrarPanel() : (S.texto = null, abrirPanel(id, { forzar: true }))) }, ic(i), el("span", {}, n)))),
      el("div", { class: "sp-oculto", id: "sp-vivo", role: "status", "aria-live": "polite" })));
    enlazarTira(tira);
    if (!$("#sp-descargar")) ($("#appbar-editor") || deed).after(el("button", { type: "button", class: "btn primario sp-descargar", id: "sp-descargar", "aria-label": "Descargar el video", onclick: descargar }, ic("download", 18), el("span", { class: "txt" }, "Descargar")));
    const barra = $("#sp-barra");
    barra.addEventListener("input", () => { ED.pausa(); ED.ponerT(Number(barra.value)); });
    // reproduciendo o no: se lee del botón del transporte, que es de editor.js
    new MutationObserver(() => {
      const on = $("#ed-play").classList.contains("on"), b = $("#sp-play"); if (b._on === on) return;
      b._on = on; b.innerHTML = ico(on ? "pause" : "play", 22); b.setAttribute("aria-label", on ? "Pausar" : "Reproducir");
    }).observe($("#ed-play"), { attributes: true, attributeFilter: ["class"] });
  }
  // Al entrar se apartan ajustes de la INTERFAZ de Avanzado que cambiarían el resultado de un clic (no el plan); al
  // salir se devuelven.
  function entrar() {
    if (!E.abierto || S.avanzado) return;
    S.avanzado = { ripple: E.ripple, herramienta: E.herramienta, zoomVisor: E.zoomVisor, monitor: E.monitor, rango: E.rango, marcaIn: E.marcaIn, calidad: E.calidad };
    ED.cerrarMenus(); ED.cerrarModal();
    ED.herramienta("sel");
    Object.assign(E, { ripple: false, zoomVisor: 0, rango: null, marcaIn: null, calidad: "fluida" });
    if (ED.pro && E.monitor !== "programa") { ED.pro.monitor("programa"); ED.lsSet("deed_monitor", S.avanzado.monitor); }
    if (document.body.classList.contains("deed-minimo") && ED.minimo) ED.minimo(false);
    S.panel = !$("#der-ia").hidden ? "ia" : null; S.texto = null; S.llave = "";
    if (E.sel && E.sel.tipo !== "toma") { E.sel = null; E.multi = []; } else if (E.sel) E.multi = [E.sel];
    pintar(true);
    requestAnimationFrame(() => { if (E.plan) { ED.dimensionarVisor(); ED.actualizarVisor(); } });
  }
  function salir() {
    const a = S.avanzado; if (!a) return;
    S.avanzado = null; S.panel = null; S.texto = null;
    $("#deed").classList.remove("sp-con-panel", "sp-ia", "sp-sin-plan");
    ED.herramienta(a.herramienta);
    Object.assign(E, { ripple: a.ripple, zoomVisor: a.zoomVisor, rango: a.rango, marcaIn: a.marcaIn, calidad: a.calidad });
    ED.marcarBoton("#ed-ripple", E.ripple);
    if (ED.pro && a.monitor !== "programa") ED.pro.monitor(a.monitor);
    if (!E.plan) return ED.cargar(true);
    requestAnimationFrame(() => { if (!activo()) { E.zoomAjustado = true; E.pps = 0; ED.ajustarZoom(); ED.renderTodo(); ED.ponerT(E.t, { seguir: true }); } });
  }
  function abierto() {
    if (S.pid !== E.pid) Object.assign(S, { pid: E.pid, medidas: {}, finalHash: "", sub: null, avanzado: null, panel: null, texto: null, llave: "" });
    if (activo()) { if (S.avanzado) pintar(true); else entrar(); }
  }

  window.addEventListener("deveyes:modo", () => { if (!E.abierto) return; ED.pausa(); if (activo()) entrar(); else salir(); });
  window.addEventListener("deveyes:panel-derecho", (e) => {
    if (!activo()) return;
    if (e.detail.panel === "ia") S.panel = "ia"; else if (S.panel === "ia") S.panel = null;
    pintar(true);
  });
  window.addEventListener("deveyes:estado", (e) => {
    const st = e.detail.estado, b = $("#sp-ver"); if (!b || !activo()) return;
    const previa = st.corriendo && /^preview/.test(st.tarea || "");
    b.disabled = !!st.corriendo; b.querySelector(".txt").textContent = previa && DE().progresoTarea ? `Preparando ${Math.round(DE().progresoTarea(st).frac * 100)} %` : "Ver cómo queda";
  });
  // Teclado en Simple: solo atajos de lo que se ve; los botones conservan su Espacio y Enter, y los campos, sus teclas.
  ED.ganchosTecla.unshift((e, ctrl, enCampo) => {
    if (!activo()) return false;
    const barra = enCampo && e.target.type === "range";
    if (e.key === "Escape") {
      if (document.querySelector("dialog[open]") || $("#de-modal")) return false;
      if (e.target.tagName === "TEXTAREA") e.target.blur(); else if (S.panel) cerrarPanel();
      return true;
    }
    if (enCampo && !barra) return true;
    if (ctrl) {
      const k = e.key.toLowerCase();
      if (k === "z" || k === "y") { e.preventDefault(); (k === "y" || e.shiftKey ? ED.rehacer : ED.deshacer)(); }
      else if (k === "d") { e.preventDefault(); duplicar(); } else if (k === "p") e.preventDefault();
      return true;
    }
    if (!E.plan) return true;
    if ((e.key === " " || e.key === "Enter") && e.target.closest("button, summary, a, [role=slider]")) return true;
    if (barra && /^(Arrow|Home|End|Page)/.test(e.key)) return true;
    const paso = 1 / (V().fps || 30), quitar = () => (S.texto !== null ? borrarTexto(S.texto) : borrar());
    const acc = { " ": () => ED.alternarPlay(), s: dividir, S: dividir, t: () => nuevoTexto(), T: () => nuevoTexto(), Delete: quitar, Backspace: quitar, f: () => $("#ed-pantalla").click(),
      ArrowLeft: () => ED.ponerT(E.t - (e.shiftKey ? 1 : paso)), ArrowRight: () => ED.ponerT(E.t + (e.shiftKey ? 1 : paso)), Home: () => ED.ponerT(0), End: () => ED.ponerT(total()), "?": () => ED.ayuda() }[e.key];
    if (acc) { e.preventDefault(); acc(); }
    return true;
  });

  ED.simple = { activo, montar, abierto, pintar, tiempo, seleccion, encuadrar, recibirArchivos, recibir, moverClip, descargar, abrirPanel, _S: S };
})();
