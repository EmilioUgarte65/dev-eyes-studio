"use strict";
// Dev-eyes Studio — chat con la IA (componente reutilizable).
//   const c = DEVEYES.montarChat(proyectoId, contenedor, { bienvenida, opciones, grande, alTerminar(tarea, ok) });
//   c.adjuntar(files) · c.enviar(texto) · c.enfocar() · c.desmontar()
// La conversación vive en el servidor (<proyecto>/chat.json + UNA sesión de Claude Code por proyecto); aquí solo
// se pinta. El modal «Nuevo video con IA» y la pestaña «Asistente IA» del editor muestran el MISMO historial; los
// eventos de la app (ediciones a mano, archivos, renders) salen discretos (rol "evento"). Usa DEVEYES.api, DEVEYES.toast,
// DEVEYES.progresoTarea y DEVEYES.subirVarios de app.js.
(() => {
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const ESPECIALES = new Set(["Deshacer", "Render final", "Descargar", "Me gusta", "Intentar de nuevo", "Reintentar sin IA",
    "Ver en Reglas", "Quitar la regla", "Ponle la voz", "Copia ligera para WhatsApp", "Descargar copia para WhatsApp",
    "Cuenta de prueba"]);
  const ic = (n, t = 16) => (window.DEVEYES && DEVEYES.icono ? DEVEYES.icono(n, t) : "");
  const ICO_CLIP = ic("paperclip", 17), ICO_ENVIAR = ic("send-horizontal", 16);
  // íconos de los eventos (el servidor manda un carácter; aquí se traduce al set Lucide)
  const ICO_EV = { "✎": "type", "📎": "paperclip", "✓": "check", "⇪": "share", "↶": "undo-2", "!": "circle-alert", "•": "info" };

  // nombre humano del rol de un medio (el servidor manda rol_texto; si no, se traduce la clave interna)
  const ROLES = { video: "video", musica: "música", logo: "logo", imagen: "imagen", marca_agua: "marca de agua", fondo: "fondo",
    personaje: "personaje", voz: "voz", sfx: "efecto de sonido" };
  const rolTexto = (m) => (m.rol_texto || ROLES[m.rol] || String(m.rol || "archivo").replace(/_/g, " ")).toLowerCase();
  window.DEVEYES = window.DEVEYES || {};
  DEVEYES.montarChat = (pid, cont, op = {}) => {
    const url = `/api/proyectos/${encodeURIComponent(pid)}`;
    cont.innerHTML = `<div class="chat ${op.grande ? "grande" : ""}">
      <div class="chat-barra"><span class="chat-titulo">${ic("sparkles", 14)} Asistente IA <span class="chat-prov muy-tenue" hidden></span></span><button type="button" class="btn fantasma chico chat-elementos" title="Lo que la IA ha dibujado para ti, para usarlo otra vez">${ic("layers", 13)} Mis elementos</button><button type="button" class="btn fantasma chico chat-nueva" title="Empieza otra conversación con la IA; el proyecto, sus archivos y el video se quedan">${ic("rotate-ccw", 13)} Nueva conversación</button></div>
      <div class="chat-msgs" role="log" aria-live="polite" aria-label="Conversación con la IA"></div>
      <div class="chat-compositor">
        <form class="chat-cuenta" autocomplete="off" aria-label="Cuenta de prueba del programa" style="display:none;flex-direction:column;gap:6px;padding:8px 10px;margin:0 0 6px;border:1px solid var(--borde,#444);border-radius:8px">
          <b>${ic("key-round", 13)} Cuenta de prueba</b>
          <span class="muy-tenue pequeno">Para capturar lo que hay después de iniciar sesión. Usa una cuenta de DEMOSTRACIÓN con datos inventados: va directo a la captura, no la ve la IA y no se guarda.</span>
          <input name="usuario" type="text" placeholder="Usuario o correo" aria-label="Usuario de la cuenta de prueba" autocomplete="off" spellcheck="false">
          <input name="contrasena" type="password" placeholder="Contraseña" aria-label="Contraseña de la cuenta de prueba" autocomplete="new-password">
          <input name="boton" type="text" placeholder="Botón para llegar al inicio de sesión (opcional, p. ej. «Iniciar sesión»)" aria-label="Botón para llegar al inicio de sesión" autocomplete="off">
          <div style="display:flex;gap:6px"><button type="submit" class="btn primario chico">${ic("log-in", 13)} Entrar y capturar</button><button type="button" class="btn fantasma chico chat-cuenta-cerrar">Ahora no</button></div>
        </form>
        <div class="chat-chips" aria-label="Sugerencias"></div>
        <form class="chat-pie">
          <textarea rows="1" placeholder="Pídele a la IA… por ejemplo «textos más grandes», o pega la liga de tu app" aria-label="Mensaje para la IA"></textarea>
          <div class="chat-pie-barra">
            <button type="button" class="icono-btn chat-adj" title="Agregar videos, música o logo (no se copian)">${ICO_CLIP}</button>
            <span class="muy-tenue chat-hint"><kbd>Enter</kbd> envía · <kbd>Shift+Enter</kbd> nueva línea</span>
            <button class="btn primario chico chat-enviar" title="Enviar (Enter)" aria-label="Enviar">${ICO_ENVIAR}</button>
          </div>
          <input type="file" multiple hidden accept="video/*,audio/*,image/*,.mkv,.mov,.svg,.glb,.gltf,.obj,.stl,.ply,.3mf,.off,.fbx,.blend,.usd,.usdz,.dae,.3ds,.ttf,.otf,.woff2">
        </form>
      </div>
      <div class="chat-soltar" hidden>${ic("upload", 28)}<b>Suelta aquí tus archivos</b></div></div>`;
    const $c = (s) => cont.querySelector(s);
    const msgs = $c(".chat-msgs"), chips = $c(".chat-chips"), ta = $c("textarea"), fin = $c("input[type=file]");
    let estado = { mensajes: [] }, vivo = true, sondeo = null, esperando = false, ultimoUsuario = "", nMsgs = -1, sondeoTrabajos = null;
    let cuentaVista = null, cuentaUrl = "";   // formulario «Cuenta de prueba» (las credenciales NUNCA pasan por enviar())
    const cuenta = $c(".chat-cuenta");
    const extras = [];   // burbujas locales (subidas, respuestas sin servidor)

    // vista previa en vivo (iframe aislado) y video ya listo de una pieza de movimiento
    function previaMov(m) {
      const ok = (u) => typeof u === "string" && /^\/api\/proyectos\/[^?#"'<>]+\/movimiento\/[0-9a-f]{8}(\.mp4)?$/.test(u);
      const ar = { "16:9": "16 / 9", "1:1": "1 / 1", "4:5": "4 / 5" }[m.aspecto] || "9 / 16";
      if (ok(m.previa)) return `<iframe class="previa-mov" style="aspect-ratio:${ar}" sandbox="allow-scripts" loading="lazy" title="Vista previa en movimiento" src="${esc(m.previa)}${document.documentElement.dataset.theme === "light" ? "" : "?tema=oscuro"}"></iframe>`;
      if (ok(m.video)) return `<video class="previa-mov" controls playsinline preload="metadata" src="${esc(m.video)}"></video>`;
      return "";
    }
    // «Mis elementos»: lo que la IA ya dibujó; al tocar uno se pide en el mensaje
    async function misElementos() {
      let els = [];
      try { els = (await DEVEYES.api("/api/elementos")).elementos || []; } catch (e) { return DEVEYES.toast && DEVEYES.toast("No pude leer tus elementos.", "error"); }
      const d = document.createElement("dialog"); d.className = "mis-elementos"; d.setAttribute("aria-label", "Mis elementos");
      d.innerHTML = `<header><b>Mis elementos</b><button type="button" class="icono-btn cerrar" aria-label="Cerrar">${ic("x", 15)}</button></header>` + (els.length
        ? `<div class="rejilla">${els.map((x, i) => `<figure><button type="button" class="usar" data-i="${i}" title="Usarlo en un video"><img loading="lazy" alt="" src="/api/elementos/${encodeURIComponent(x.ref)}.jpg"><figcaption>${esc(x.que)}</figcaption></button>${x.tipo === "objeto" ? `<button type="button" class="icono-btn quitar" data-i="${i}" title="Quitar" aria-label="Quitar ${esc(x.que)}">${ic("trash-2", 13)}</button>` : ""}</figure>`).join("")}</div>`
        : `<p class="tenue">Todavía no hay. Cada vez que apruebes un video, lo que la IA dibujó se guarda aquí solo.</p>`);
      cont.appendChild(d); d.addEventListener("close", () => d.remove()); d.querySelector(".cerrar").onclick = () => d.close();
      d.querySelectorAll(".usar").forEach((b) => b.onclick = () => { ta.value = (ta.value ? ta.value.trim() + " " : "") + `Usa mi elemento «${els[+b.dataset.i].que}». `; d.close(); ta.focus(); });
      d.querySelectorAll(".quitar").forEach((b) => b.onclick = async () => { try { await DEVEYES.api("/api/elementos/" + encodeURIComponent(els[+b.dataset.i].ref), { method: "DELETE" }); b.closest("figure").remove(); } catch (e) { DEVEYES.toast && DEVEYES.toast("No se pudo quitar.", "error"); } });
      d.showModal();
    }
    $c(".chat-elementos").onclick = misElementos;
    // guion por aprobar (lo que se oye / lo que se ve) y dibujos nuevos
    function tablaGuion(g) {
      if (!g || !Array.isArray(g.escenas)) return "";
      const els = (g.elementos || []).map((x) => `<span class="guion-el" title="${esc(x)}">${esc(x)}</span>`).join("");
      return `<section class="guion" aria-label="Guion del video"><p class="guion-idea">${esc(g.concepto)}</p>${(g.paleta || []).length || g.motivo ? `<p class="guion-arte">${(g.paleta || []).filter((x) => /^#[0-9a-f]{6}$/i.test(x)).map((x) => `<i style="background:${x}" title="${x}"></i>`).join("")}<span class="tenue">${esc(g.motivo || "")}</span></p>` : ""}<ol>${g.escenas.map((e) => `<li><p class="guion-voz">${e.voz ? "«" + esc(e.voz) + "»" : "<i>sin voz</i>"}</p><p class="guion-ve">${esc(e.se_ve)}${e.texto ? ` <b>${esc(e.texto)}</b>` : ""}</p></li>`).join("")}</ol>${els ? `<p class="guion-els"><span class="tenue">Voy a dibujar:</span> ${els}</p>` : ""}${(g.otras || []).length ? `<details class="guion-otras"><summary>Otras ideas que pensé</summary><ul>${g.otras.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></details>` : ""}${(g.preguntas || []).map((x) => `<p class="guion-preg">${esc(x)}</p>`).join("")}</section>`;
    }
    function fotoEl(u) {
      return typeof u === "string" && /^\/api\/proyectos\/[^?#"'<>]+\/elemento\/[0-9a-f]{8}\.jpg$/.test(u) ? `<a href="${esc(u)}" target="_blank" rel="noopener"><img class="foto-el" loading="lazy" alt="Así quedó el dibujo" src="${esc(u)}"></a>` : "";
    }
    function burbuja(m, idx) {
      if (m.rol === "sistema") return `<div class="msg sistema">${esc(m.texto)}</div>`;
      if (m.rol === "evento") return m.oculto ? "" : `<div class="msg evento" title="${m.enviado ? "La IA ya lo sabe" : "La IA lo sabrá en tu próximo mensaje"}">${ic(ICO_EV[m.icono] || "info", 13)}<span>${esc(m.texto)}</span></div>`;
      if (m.rol === "usuario") return `<div class="msg yo"><div class="texto">${esc(m.texto)}</div></div>`;
      // acciones en línea tras un cambio de la IA: ver la vista previa y deshacer
      let acciones = m.evento === "listo" && ["ajustar", "generar"].includes(m.tarea)
        ? `<div class="msg-acciones"><button type="button" class="btn chico" data-accion="ver">${ic("play", 13)} Ver el resultado</button>${m.tarea === "ajustar" ? `<button type="button" class="btn chico fantasma" data-accion="deshacer">${ic("undo-2", 13)} Deshacer</button>` : ""}</div>` : "";
      // tarea que falló DESPUÉS de la IA (el motor guardó su trabajo): retomar sin volver a llamarla
      if (m.recuperable) acciones = `<div class="msg-acciones"><button type="button" class="btn chico" data-accion="reintentar-sin-ia" title="Usa el plan que ya hizo la IA; no gasta tokens">${ic("rotate-cw", 13)} Reintentar sin IA</button></div>`;
      // regla automática: abrir el panel Reglas del editor en esa regla
      if (m.regla) acciones = `<div class="msg-acciones"><button type="button" class="btn chico" data-accion="reglas" data-regla="${esc(m.regla)}">${ic("list-checks", 13)} Ver en Reglas</button></div>`;
      // render final revisado (engine/qa.py): la hoja de contacto con los cuadros del video
      if (m.qa && m.qa.hoja) acciones = `<div class="msg-acciones"><a class="btn chico" href="${url}/qa/hoja?archivo=final" target="_blank" rel="noopener">${ic("images", 13)} Ver la hoja de revisión</a></div>`;
      return `<div class="msg ia ${m.evento === "error" ? "error" : ""} ${m.recuperable ? "recuperable" : ""}"><span class="avatar" aria-hidden="true">${ic(m.evento === "error" ? "circle-alert" : "sparkles", 13)}</span><div class="cuerpo"><div class="texto">${esc(m.texto)}</div>${tablaGuion(m.guion)}${fotoEl(m.foto)}${previaMov(m)}${acciones}</div></div>`;
    }
    function pintar(progreso) {
      const ms = estado.mensajes || [];
      let html = !ms.length && op.bienvenida ? burbuja({ rol: "ia", texto: op.bienvenida }) : "";
      html += ms.map((m, i) => burbuja(m, i)).join("") + extras.map((x) => x.html).join("");
      if (!(estado.medios || []).length && !esperando) html += `<div class="chat-vacio">${ic("upload", 26)}<b>Arrastra aquí tus videos, música o logo</b>
        <span class="tenue">o <button type="button" class="enlace chat-explorar">elígelos de tu PC</button> (no se copian: se usan donde están). ¿Es de una app o una página? Pega su liga en el mensaje.</span></div>`;
      if (esperando) html += `<div class="msg ia escribiendo"><span class="avatar" aria-hidden="true">${ic("sparkles", 13)}</span><div class="cuerpo"><div class="texto" aria-label="La IA está escribiendo"><i></i><i></i><i></i></div></div></div>`;
      for (const tr of (estado.trabajando || [])) html += `<div class="msg progreso trabajo"><div class="p-txt"><span class="giro"></span><span>${esc(tr)}…</span></div><div class="muy-tenue pequeno">Puedes seguir platicando; te aviso aquí.</div></div>`;
      if (progreso) html += `<div class="msg progreso"><div class="p-txt"><span class="giro"></span><span>${esc(progreso.texto)}…</span><span class="num">${Math.round(progreso.frac * 100)}%</span>
        <span class="tenue">${DEVEYES.fmtEta ? DEVEYES.fmtEta(progreso.eta) : ""}</span><button type="button" class="btn fantasma chico chat-cancelar">Cancelar</button></div><div class="barra"><div style="width:${progreso.frac * 100}%"></div></div>
        <div class="muy-tenue pequeno">Puedes seguir editando; te aviso al terminar.</div></div>`;
      msgs.innerHTML = html;
      const b = msgs.querySelector(".chat-cancelar"); if (b) b.onclick = cancelar;
      const ex = msgs.querySelector(".chat-explorar"); if (ex) ex.onclick = explorarPC;
      msgs.querySelectorAll("[data-accion]").forEach((x) => x.onclick = () => {
        if (x.dataset.accion === "deshacer") return evento("deshacer");
        if (x.dataset.accion === "reintentar-sin-ia") return evento("reintentar_sin_ia");
        if (x.dataset.accion === "reglas") return abrirReglas(x.dataset.regla);
        window.dispatchEvent(new CustomEvent("deveyes:ver-resultado", { detail: { pid } }));
        if (!(window.DEED && window.DEED.E && window.DEED.E.pid === pid)) DEVEYES.toast && DEVEYES.toast("Abre el proyecto en el editor para verlo.", "info");
      });
      msgs.scrollTop = msgs.scrollHeight;
      const ultimo = ms.filter((m) => m.rol !== "evento").pop();
      if (ultimo && ultimo.rol === "ia" && ultimo.formulario === "cuenta_demo" && ultimo.ts !== cuentaVista) { cuentaVista = ultimo.ts; mostrarCuenta(true, ultimo.url); }
      const ops = esperando || progreso ? [] : (ultimo && ultimo.rol === "ia" ? ultimo.opciones || [] : !ms.length ? op.opciones || [] : []);
      chips.innerHTML = ops.map((o) => `<button class="chip-op" type="button">${esc(o)}</button>`).join("");
      chips.querySelectorAll(".chip-op").forEach((b) => b.onclick = () => chip(b.textContent));
    }
    async function cargar() {
      try { estado = await DEVEYES.api(`${url}/chat`); } catch (e) { return; }
      if (!vivo) return;
      const nuevos = estado.mensajes.slice(Math.max(0, nMsgs));
      if (nMsgs >= 0) for (const m of nuevos) if (m.evento && m.tarea) terminado(m.tarea, m.evento === "listo");
      nMsgs = estado.mensajes.length;
      const pv = $c(".chat-prov");   // con otro cerebro (ChatGPT u OpenAI) se ve discreto junto al título
      if (pv) { pv.hidden = !estado.proveedor || estado.proveedor === "claude"; pv.textContent = estado.proveedor_nombre ? "· " + estado.proveedor_nombre : ""; }
      pintar();
      if (estado.ocupado || estado.pendiente) vigilar();
      clearTimeout(sondeoTrabajos);   // trabajos del chat en segundo plano (regla que revisa videos, efecto nuevo)
      if ((estado.trabajando || []).length) sondeoTrabajos = setTimeout(() => vivo && cargar(), 2000);
    }
    function terminado(tarea, ok) {
      if (ok && ["generar", "ajustar", "preview"].includes(tarea)) planCambiado(tarea);
      op.alTerminar && op.alTerminar(tarea, ok);
    }
    // Avisa al editor (y a quien escuche) que el plan cambió: generar, ajustar, deshacer y la vista previa posterior.
    let ultimoAviso = { tarea: "", t: 0 };   // un solo aviso por tarea aunque dos sondeos vean el mismo mensaje
    function planCambiado(tarea) {
      const ahora = Date.now();
      if (ultimoAviso.tarea === tarea && ahora - ultimoAviso.t < 3000) return;
      ultimoAviso = { tarea, t: ahora };
      window.dispatchEvent(new CustomEvent("deveyes:plan-cambiado", { detail: { pid, tarea } }));
    }
    function vigilar() {
      if (sondeo) return;
      const f = async () => {
        if (!vivo) return;
        let e; try { e = await DEVEYES.api(`${url}/estado`); } catch { return; }
        if (e.corriendo) { pintar(DEVEYES.progresoTarea(e)); return; }
        clearInterval(sondeo); sondeo = null;
        await cargar();
      };
      sondeo = setInterval(f, 1200); f();
    }
    async function enviar(texto) {
      texto = (texto || "").trim();
      if (!texto || esperando) return;
      ultimoUsuario = texto;
      estado.mensajes = [...(estado.mensajes || []), { rol: "usuario", texto }]; nMsgs = estado.mensajes.length + 1;
      esperando = true; pintar(); ta.value = ""; ajustarAlto();
      const idT = "chat:" + pid;
      DEVEYES.tareas && DEVEYES.tareas.poner(idT, { titulo: "La IA está respondiendo", tipo: "chat", texto: texto.slice(0, 80), frac: null });
      try {
        const r = await DEVEYES.api(`${url}/chat`, { method: "POST", json: { texto } });
        esperando = false;
        DEVEYES.tareas && DEVEYES.tareas.terminar(idT, true, { texto: "Respondió en el chat.", silenciosa: true });
        await cargar();
        if (r.tarea) { DEVEYES.vigilar && DEVEYES.proyectoActual && DEVEYES.proyectoActual() === pid && DEVEYES.vigilar(); vigilar(); }
      } catch (e) {
        esperando = false;
        DEVEYES.tareas && DEVEYES.tareas.terminar(idT, false, { texto: "No pude hablar con la IA.", silenciosa: true });
        const s = DEVEYES.sugerir ? DEVEYES.sugerir(e.message, e.datos || {}) : {};
        estado.mensajes.push({ rol: "ia", evento: "error", texto: (s.titulo ? s.titulo + ". " : "") + e.message.split("\nDetalle")[0], opciones: ["Intentar de nuevo"] });
        pintar();
        if (s.accion) DEVEYES.toast(s.titulo || "No pude hablar con la IA", "error", { accion: s.accion });
      }
    }
    async function evento(tipo, texto = "") {
      try {
        const r = await DEVEYES.api(`${url}/chat/evento`, { method: "POST", json: { tipo, texto } });
        if (tipo === "deshacer") planCambiado("deshacer");
        await cargar(); if (r.tarea) vigilar();
      }
      catch (e) { DEVEYES.errorToast(e); }
    }
    // «Cuenta de prueba»: el usuario y la contraseña van DIRECTO a la captura (POST …/programa/cuenta_demo), nunca al
    // chat ni a la IA; los campos se vacían al mandar (docs/uso-app.md §3.1.2)
    function mostrarCuenta(on, urlPrograma) {
      if (urlPrograma) cuentaUrl = urlPrograma;
      cuenta.style.display = on ? "flex" : "none";
      if (on) setTimeout(() => cuenta.elements.usuario.focus(), 0);
      else { cuenta.elements.contrasena.value = ""; }
    }
    cuenta.onsubmit = async (e) => {
      e.preventDefault();
      const f = cuenta.elements, datos = { usuario: f.usuario.value.trim(), contrasena: f.contrasena.value, boton: f.boton.value.trim() || null, url: cuentaUrl || null };
      if (!datos.usuario && !datos.contrasena) return f.usuario.focus();
      f.contrasena.value = ""; f.usuario.value = ""; f.boton.value = "";
      try {
        await DEVEYES.api(`${url}/programa/cuenta_demo`, { method: "POST", json: datos });
        mostrarCuenta(false); await cargar(); vigilar();
      } catch (err) { DEVEYES.errorToast ? DEVEYES.errorToast(err) : alert(err.message); }
      datos.contrasena = ""; datos.usuario = "";
    };
    $c(".chat-cuenta-cerrar").onclick = () => mostrarCuenta(false);
    function chip(t) {
      if (!ESPECIALES.has(t)) return enviar(t);
      if (t === "Cuenta de prueba") return mostrarCuenta(true);
      if (t === "Ponle la voz") return evento("locucion");   // frases "_locucion" del plan, sin volver a llamar a la IA
      if (t === "Copia ligera para WhatsApp") return evento("whatsapp");
      if (t === "Descargar copia para WhatsApp") { const a = document.createElement("a"); a.href = `${url}/qa/whatsapp?archivo=final`; a.download = `${pid}.whatsapp.mp4`; return a.click(); }
      if (t === "Deshacer") return evento("deshacer");
      if (t === "Render final") return evento("final");
      if (t === "Intentar de nuevo") { estado.mensajes.pop(); return enviar(ultimoUsuario || (estado.mensajes.filter((m) => m.rol === "usuario").pop() || {}).texto); }
      if (t === "Descargar") { const a = document.createElement("a"); a.href = `${url}/video/final`; a.download = `${pid}.mp4`; return a.click(); }
      if (t === "Me gusta") return evento("me_gusta");   // el estilo aprende que esta versión le gustó
      if (t === "Reintentar sin IA") return evento("reintentar_sin_ia");
      const ultimaRegla = (estado.mensajes.filter((m) => m.regla).pop() || {}).regla;
      if (t === "Ver en Reglas") return abrirReglas(ultimaRegla);
      if (t === "Quitar la regla" && ultimaRegla) return evento("quitar_regla", ultimaRegla);
    }
    // Panel «Reglas» del editor (contrato en docs/reglas.md): DEVEYES.abrirReglas(pid, regla) si existe; si no, el evento.
    function abrirReglas(regla) {
      window.dispatchEvent(new CustomEvent("deveyes:abrir-reglas", { detail: { pid, regla } }));
      if (DEVEYES.abrirReglas) return DEVEYES.abrirReglas(pid, regla);
      if (!(window.DEED && window.DEED.E && window.DEED.E.pid === pid)) DEVEYES.toast && DEVEYES.toast("Abre el proyecto en el editor para ver sus reglas.", "info");
    }
    async function cancelar() { if (DEVEYES.cancelarTarea && DEVEYES.proyectoActual() === pid) return DEVEYES.cancelarTarea();
      try { await DEVEYES.api(`${url}/cancelar`, { method: "POST" }); } catch (e) { DEVEYES.errorToast(e); } }
    async function adjuntar(files) {
      files = [...files]; if (!files.length) return;
      const x = { html: "" }; extras.push(x);
      const pint = (fr, nom) => { x.html = `<div class="msg progreso"><div class="p-txt">Subiendo ${esc(nom || "archivos")}… ${Math.round(fr * 100)}%</div><div class="barra"><div style="width:${fr * 100}%"></div></div></div>`; pintar(); };
      pint(0, files[0].name);
      const ok = await DEVEYES.subirVarios(pid, files, pint);
      extras.splice(extras.indexOf(x), 1);
      if (!ok.length) return pintar();
      await evento("adjunto", "Agregaste: " + ok.map((m) => `${m.nombre} (${rolTexto(m)})`).join(", "));
      DEVEYES.refrescar && DEVEYES.proyectoActual && DEVEYES.proyectoActual() === pid && DEVEYES.refrescar();
    }
    // Ventana de Windows (sin copiar: se usa el archivo donde está); si no se puede abrir, el selector del navegador.
    async function explorarPC() {
      const nuevos = DEVEYES.elegirMedios ? await DEVEYES.elegirMedios(pid) : [];
      if (!nuevos.length) return;
      await evento("adjunto", "Agregaste: " + nuevos.map((m) => `${m.nombre} (${rolTexto(m)})`).join(", "));
      DEVEYES.refrescar && DEVEYES.proyectoActual && DEVEYES.proyectoActual() === pid && DEVEYES.refrescar();
      DEVEYES.refrescarMediosNuevo && DEVEYES.refrescarMediosNuevo();
    }
    async function nuevaConversacion() {
      const ok = DEVEYES.confirmar ? await DEVEYES.confirmar({ titulo: "¿Empezar una conversación nueva?", cuerpo: "La IA olvidará lo platicado (queda guardado en el proyecto). Tus archivos y el video no cambian.", si: "Empezar de nuevo" })
        : confirm("¿Empezar una conversación nueva? La IA olvidará lo platicado; tus archivos y el video no cambian.");
      if (!ok) return;
      try { await DEVEYES.api(`${url}/chat/evento`, { method: "POST", json: { tipo: "reiniciar" } }); nMsgs = 0; await cargar(); }
      catch (e) { DEVEYES.errorToast(e); }
    }
    function ajustarAlto() { ta.style.height = "auto"; ta.style.height = Math.min(140, ta.scrollHeight) + "px"; }

    $c(".chat-pie").onsubmit = (e) => { e.preventDefault(); enviar(ta.value); };
    ta.onkeydown = (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); enviar(ta.value); } };
    ta.oninput = ajustarAlto;
    $c(".chat-adj").onclick = () => DEVEYES.elegirMedios ? explorarPC() : fin.click();
    $c(".chat-nueva").onclick = nuevaConversacion;
    fin.onchange = () => { adjuntar(fin.files); fin.value = ""; };
    const zona = $c(".chat");
    zona.addEventListener("dragover", (e) => { e.preventDefault(); $c(".chat-soltar").hidden = false; });
    zona.addEventListener("dragleave", (e) => { if (!zona.contains(e.relatedTarget)) $c(".chat-soltar").hidden = true; });
    zona.addEventListener("drop", (e) => { e.preventDefault(); e.stopPropagation(); $c(".chat-soltar").hidden = true;
      const s = document.getElementById("soltar"); if (s) s.hidden = true;
      if (!e.dataTransfer.files.length) {   // soltó una liga (desde la barra del navegador): se manda como mensaje
        const liga = (e.dataTransfer.getData("text/uri-list") || e.dataTransfer.getData("text/plain") || "").trim().split(/\s+/)[0];
        if (/^(https?:\/\/|www\.)/i.test(liga)) return enviar(liga);
      }
      adjuntar(e.dataTransfer.files); });
    cargar();
    return {
      pid, adjuntar, enviar, recargar: cargar,
      enfocar: () => ta.focus(),
      desmontar: () => { vivo = false; clearInterval(sondeo); clearTimeout(sondeoTrabajos); cont.innerHTML = ""; },
    };
  };
})();
