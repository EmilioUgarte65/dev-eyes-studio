// de.titulo_pregunta: título grande para una PREGUNTA o un REMATE (en la entrevista no iban como subtítulo sino como
// título): una banda diagonal de color entra disparada de lado a lado (degradado, puntos de medio tono, rayas que
// corren y orillas blancas, como banda() de la persecución v3) y encima las palabras caen una por una con rebote;
// la palabra clave va en oro y más grande; los signos ¿? rebotan aparte. Se va con la banda barriendo hacia el otro lado.
// ---------------------------------------------------------------------------------------------------------------
// Utilidades comunes de la biblioteca semilla (S3). Van COPIADAS en cada elemento: un elemento no depende de otro.
// Unidades: el lienzo viene supermuestreado (ctx.W × ctx.H px reales); todo tamaño de diseño va en «px@1080»
// (px para un lado corto de 1080) y se multiplica por U = ctx.escala. Todo es función pura de t.
// ---------------------------------------------------------------------------------------------------------------
const cl = (x, a = 0, b = 1) => (x < a ? a : x > b ? b : x);
const tramo = (t, a, b) => (b <= a ? (t >= b ? 1 : 0) : cl((t - a) / (b - a)));
const mezcla = (a, b, k) => a + (b - a) * k;
const eOut = (k, p = 3) => 1 - Math.pow(1 - cl(k), p);                     // salida (frena al llegar)
const eIn = (k, p = 3) => Math.pow(cl(k), p);                               // entrada (acelera al irse)
const eInOut = (k) => { k = cl(k); return k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2; };
const eOutBack = (k, s = 1.9) => { k = cl(k) - 1; return 1 + (s + 1) * k * k * k + s * k * k; };   // pasa y regresa
const eInBack = (k, s = 1.7) => { k = cl(k); return (s + 1) * k * k * k - s * k * k; };            // toma vuelo
const suave = (k) => { k = cl(k); return k * k * (3 - 2 * k); };
const amort = (d, k = 7, w = 18) => (d < 0 ? 0 : Math.exp(-k * d) * Math.cos(w * d));            // 1 → 0 oscilando
const hashN = (n) => { const x = Math.sin(n * 127.1 + 311.7) * 43758.5453; return x - Math.floor(x); };
function generador(semilla) {                                                // azar determinista (mulberry32)
  let s = (Math.floor(semilla * 9973) ^ 0x6d2b79f5) >>> 0;
  return () => {
    s = (s + 0x6d2b79f5) >>> 0;
    let t = Math.imul(s ^ (s >>> 15), 1 | s);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const FUENTES = {
  redonda: '"DEVEYES Nunito", "Nunito", "Arial Rounded MT Bold", "Segoe UI Black", "Arial Black", sans-serif',
  pesada: '"Segoe UI Black", "Arial Black", "DEVEYES Nunito", sans-serif',
};
async function prepararFuente(ctx) {
  // Nunito 900 (OFL, va en la carpeta del elemento). Si no carga, se usa la de respaldo del sistema.
  const url = ctx.recursos && ctx.recursos["Nunito-Black.ttf"];
  if (!url) return "sin archivo de fuente";
  try {
    if (ctx.cargarFuente) await ctx.cargarFuente("DEVEYES Nunito", url, { weight: "900" });
    else { const f = new FontFace("DEVEYES Nunito", "url(" + url + ")", { weight: "900" }); await f.load(); document.fonts.add(f); }
    return "";
  } catch (e) {
    return "fuente de respaldo: " + String(e && e.message ? e.message : e);
  }
}

function hexRgb(h) {
  const m = /^#?([0-9a-fA-F]{6})$/.exec(String(h || ""));
  const v = m ? parseInt(m[1], 16) : 0xffffff;
  return [(v >> 16) & 255, (v >> 8) & 255, v & 255];
}
function rgba(h, a = 1) { const c = hexRgb(h); return "rgba(" + c[0] + "," + c[1] + "," + c[2] + "," + a + ")"; }
function aclarar(h, k) { const c = hexRgb(h).map((x) => Math.round(x + (255 - x) * k)); return "rgb(" + c.join(",") + ")"; }
function oscurecer(h, k) { const c = hexRgb(h).map((x) => Math.round(x * (1 - k))); return "rgb(" + c.join(",") + ")"; }
function escalaActual(g) { const m = g.getTransform(); return Math.hypot(m.a, m.b) || 1; }

// Texto «de juego» (receta de unos teasers y la entrevista): sombra suave + sombra dura desplazada + contorno
// exterior opcional (blanco/amarillo) + contorno grueso + relleno con degradado vertical. (x, y) = centro del
// renglón. o = {tam (px reales), fuente, relleno: "#hex" | ["#arriba", ..., "#abajo"], contorno, grosor (fracción
// del tamaño, 0.09-0.12), contorno2, grosor2 (0.05), sombra (1 = normal, 0 = sin), alinear, tracking (em)}.
function textoJuego(g, txt, x, y, o) {
  const tam = o.tam;
  g.save();
  g.font = "900 " + tam + "px " + (o.fuente || FUENTES.redonda);
  g.textAlign = o.alinear || "center";
  g.textBaseline = "alphabetic";
  g.lineJoin = "round";
  g.miterLimit = 2;
  if (o.tracking) g.letterSpacing = (o.tracking * tam).toFixed(2) + "px";
  const m = g.measureText(txt);
  const asc = m.actualBoundingBoxAscent, desc = m.actualBoundingBoxDescent;
  const yb = y + (asc - desc) / 2;                       // línea base para que (x, y) quede al centro de la tinta
  const gr = tam * (o.grosor == null ? 0.1 : o.grosor);
  const gr2 = o.contorno2 ? tam * (o.grosor2 == null ? 0.05 : o.grosor2) : 0;
  const ext = 2 * (gr + gr2);
  const k = escalaActual(g);
  const sombra = o.sombra == null ? 1 : o.sombra;
  const cExt = o.contorno2 || o.contorno || "#0B1A54";
  if (sombra > 0) {
    g.save();                                            // sombra suave (ambiente)
    g.shadowColor = "rgba(0,0,0," + (0.38 * sombra).toFixed(3) + ")";
    g.shadowBlur = 0.12 * tam * k;
    g.shadowOffsetY = 0.13 * tam * k;
    g.strokeStyle = cExt; g.fillStyle = cExt; g.lineWidth = ext;
    g.strokeText(txt, x, yb); g.fillText(txt, x, yb);
    g.restore();
    g.save();                                            // sombra dura (extrusión corta hacia abajo)
    g.globalAlpha *= Math.min(1, sombra);
    g.strokeStyle = o.color_sombra || "#06123A"; g.fillStyle = o.color_sombra || "#06123A"; g.lineWidth = ext;
    g.strokeText(txt, x, yb + 0.075 * tam); g.fillText(txt, x, yb + 0.075 * tam);
    g.restore();
  }
  if (gr2 > 0) { g.strokeStyle = o.contorno2; g.lineWidth = ext; g.strokeText(txt, x, yb); }
  if (gr > 0) { g.strokeStyle = o.contorno || "#0B1A54"; g.lineWidth = 2 * gr; g.strokeText(txt, x, yb); }
  const rel = o.relleno || "#FFFFFF";
  if (Array.isArray(rel)) {
    const d = g.createLinearGradient(0, yb - asc, 0, yb + desc);
    rel.forEach((c, i) => d.addColorStop(rel.length > 1 ? i / (rel.length - 1) : 0, c));
    g.fillStyle = d;
  } else g.fillStyle = rel;
  g.fillText(txt, x, yb);
  g.restore();
  return { ancho: m.width, asc, desc };
}
// Pre-dibuja un renglón (con sombras y contornos, ya girado e inclinado) en un lienzo propio UNA vez: cada cuadro
// solo lo pone con drawImage (las sombras con desenfoque son lo caro). En reposo se pone a escala 1: queda nítido.
function cachearTexto(txt, o, giro = 0, inclinacion = 0) {
  const tam = o.tam;
  const medir = new OffscreenCanvas(8, 8).getContext("2d");
  const w0 = anchoTexto(medir, txt, tam, o.fuente, o.tracking) + tam * 0.6;
  const h0 = tam * 1.9;
  // caja del renglón girado e inclinado + margen para sombras
  const c = Math.cos(giro), s = Math.sin(giro);
  const pts = [[-w0 / 2, -h0 / 2], [w0 / 2, -h0 / 2], [w0 / 2, h0 / 2], [-w0 / 2, h0 / 2]].map(([x, y]) => {
    const xs = x - inclinacion * y;
    return [xs * c - y * s, xs * s + y * c];
  });
  const W = Math.ceil(Math.max(...pts.map((p) => Math.abs(p[0]))) * 2 + tam * 0.4);
  const H = Math.ceil(Math.max(...pts.map((p) => Math.abs(p[1]))) * 2 + tam * 0.5);
  const cv = new OffscreenCanvas(Math.max(2, W), Math.max(2, H));
  const g = cv.getContext("2d");
  g.translate(W / 2, H / 2);
  g.rotate(giro);
  g.transform(1, 0, -inclinacion, 1, 0, 0);
  const r = textoJuego(g, txt, 0, 0, o);
  return { cv, w: W, h: H, ancho: r.ancho };
}
// pone un renglón cacheado centrado en (x, y) con escala y giro extra; alfa global ya puesto por quien llama
function ponerCache(g, c, x, y, esc = 1, giro = 0) {
  g.save();
  g.translate(x, y);
  if (giro) g.rotate(giro);
  if (esc !== 1) g.scale(esc, esc);
  g.imageSmoothingEnabled = true;
  g.imageSmoothingQuality = "high";
  g.drawImage(c.cv, -c.w / 2, -c.h / 2);
  g.restore();
}
function anchoTexto(g, txt, tam, fuente, tracking) {
  g.save();
  g.font = "900 " + tam + "px " + (fuente || FUENTES.redonda);
  if (tracking) g.letterSpacing = (tracking * tam).toFixed(2) + "px";
  const w = g.measureText(txt).width;
  g.restore();
  return w;
}
// tamaño que cabe: baja el tamaño hasta que el texto (con su contorno) entre en `maximo` px
function tamQueCabe(g, txt, tam, maximo, fuente, grosor = 0.1) {
  const w = anchoTexto(g, txt, tam, fuente) + tam * grosor * 2.4;
  return w <= maximo ? tam : tam * maximo / w;
}

// Chispa de 4 puntas con resplandor (las «chispitas» de la firma y del logo). r en px reales.
function chispa(g, x, y, r, a = 1, color = "#FFFFFF") {
  if (a <= 0.003 || r < 0.5) return;
  g.save();
  g.translate(x, y);
  g.globalCompositeOperation = "lighter";
  const halo = g.createRadialGradient(0, 0, 0, 0, 0, r * 1.6);
  halo.addColorStop(0, rgba(color, 0.55 * a)); halo.addColorStop(1, rgba(color, 0));
  g.fillStyle = halo; g.beginPath(); g.arc(0, 0, r * 1.6, 0, Math.PI * 2); g.fill();
  g.globalCompositeOperation = "source-over";
  g.fillStyle = rgba(color, a);
  const w = r * 0.16;
  g.beginPath();                                          // estrella de 4 puntas con lados cóncavos
  g.moveTo(0, -r * 1.9);
  g.quadraticCurveTo(w, -w, r * 1.9, 0);
  g.quadraticCurveTo(w, w, 0, r * 1.9);
  g.quadraticCurveTo(-w, w, -r * 1.9, 0);
  g.quadraticCurveTo(-w, -w, 0, -r * 1.9);
  g.fill();
  g.fillStyle = rgba("#FFFFFF", a);
  g.beginPath(); g.arc(0, 0, r * 0.22, 0, Math.PI * 2); g.fill();
  g.restore();
}
function anillo(g, x, y, r, grosor, a, color = "#FFFFFF") {
  if (a <= 0.003 || r <= 0 || grosor <= 0.2) return;
  g.save();
  g.strokeStyle = rgba(color, a);
  g.lineWidth = grosor;
  g.shadowColor = rgba(color, a * 0.8);
  g.shadowBlur = grosor * 1.2;
  g.beginPath(); g.arc(x, y, r, 0, Math.PI * 2); g.stroke();
  g.restore();
}
// Área segura de las redes verticales (márgenes de engine/formatos.py, Reels: izq 6 %, arriba 14 %, der 12 %,
// abajo 30 %): ahí van los textos y ahí se quedan las partículas (lo de afuera lo tapa la interfaz de la red).
const SEGURA = { x0: 0.06, y0: 0.14, x1: 0.88, y1: 0.70 };
const X_CENTRO = (SEGURA.x0 + SEGURA.x1) / 2;           // 0.47: centro del área segura
const ANCHO_UTIL = 1 - 2 * Math.max(SEGURA.x0, 1 - SEGURA.x1);   // 0.76: ancho simétrico seguro
// Máscara suave del área segura (alfa 1 adentro, se apaga en ~40 px@1080 hacia afuera). Una sola vez por elemento.
function mascaraSegura(ctx) {
  const { W, H, escala: U } = ctx;
  const cv = new OffscreenCanvas(W, H);
  const g = cv.getContext("2d");
  const m = 40 * U;
  g.filter = "blur(" + (m * 0.5).toFixed(1) + "px)";
  g.fillStyle = "#FFFFFF";
  g.fillRect(SEGURA.x0 * W + m * 0.5, SEGURA.y0 * H + m * 0.5, (SEGURA.x1 - SEGURA.x0) * W - m, (SEGURA.y1 - SEGURA.y0) * H - m);
  return cv;
}
// recorta lo ya dibujado a la máscara (las partículas que salen del área segura se apagan suave)
function aplicarMascara(g, mascara) {
  if (!mascara) return;
  g.save();
  g.setTransform(1, 0, 0, 1, 0, 0);
  g.globalCompositeOperation = "destination-in";
  g.drawImage(mascara, 0, 0);
  g.restore();
}
function rectRedondo(g, x, y, w, h, r) {
  r = Math.min(r, w / 2, h / 2);
  g.beginPath();
  g.moveTo(x + r, y);
  g.arcTo(x + w, y, x + w, y + h, r);
  g.arcTo(x + w, y + h, x, y + h, r);
  g.arcTo(x, y + h, x, y, r);
  g.arcTo(x, y, x + w, y, r);
  g.closePath();
}


function puntosMedioTono(paso, r) {
  const cv = new OffscreenCanvas(Math.ceil(paso), Math.ceil(paso));
  const g = cv.getContext("2d");
  g.fillStyle = "rgba(255,255,255,1)";
  g.beginPath(); g.arc(paso * 0.25, paso * 0.25, r, 0, Math.PI * 2); g.fill();
  g.beginPath(); g.arc(paso * 0.75, paso * 0.75, r, 0, Math.PI * 2); g.fill();
  return cv;
}

export default {
  async iniciar(ctx) {
    this.ctx = ctx;
    const p = (this.p = ctx.params || {});
    this.g = ctx.lienzo.getContext("2d");
    this.aviso = await prepararFuente(ctx);
    this.fuente = FUENTES[p.tipografia] || FUENTES.redonda;
    const U = ctx.escala, W = ctx.W;
    let s = String(p.texto == null ? "" : p.texto).slice(0, 200);
    if (p.mayusculas !== false) s = s.toLocaleUpperCase("es");
    const pal = s.split(/\s+/).filter(Boolean).slice(0, 10);
    let clave = String(p.palabra_clave || "").toLocaleUpperCase("es").replace(/[¿?¡!.,]/g, "");
    if (!clave && pal.length) clave = pal[pal.length - 1].replace(/[¿?¡!.,]/g, "");
    const tamBase = (p.tamano || 110) * U;
    const colA = p.color_a || "#FFF36A", colB = p.color_b || "#FF8A1A";
    // reparto: la palabra clave va en su propio renglón (más grande); lo de antes y lo de después en renglones
    // parejos que caben en 0.86·W (si un renglón no cabe, se baja el tamaño de ese renglón, nunca se deja una sola
    // palabra colgando si se puede evitar)
    const maxW = W * (ANCHO_UTIL - 0.06);
    const g = this.g;
    const ws = pal.map((w) => ({ w, esClave: w.replace(/[¿?¡!.,]/g, "") === clave }));
    const ic = ws.findIndex((o) => o.esClave);
    const grupos = ic < 0 ? [ws] : [ws.slice(0, ic), [ws[ic]], ws.slice(ic + 1)].filter((x) => x.length);
    const anchoL = (l, tam) => l.reduce((a, o) => a + anchoTexto(g, o.w, tam * (o.esClave ? 1.35 : 1), this.fuente)
      + tam * 0.25, 0) + (l.length - 1) * tam * 0.28;
    const lineas = [];
    for (const gr of grupos) {
      if (gr.length > 2 && anchoL(gr, tamBase) > maxW) {      // partir en dos renglones parejos
        let mejor = 1, dif = 1e18;
        for (let i = 1; i < gr.length; i++) {
          const d = Math.abs(anchoL(gr.slice(0, i), tamBase) - anchoL(gr.slice(i), tamBase));
          if (d < dif) { dif = d; mejor = i; }
        }
        lineas.push(gr.slice(0, mejor), gr.slice(mejor));
      } else lineas.push(gr);
    }
    for (const l of lineas) {
      const esc = Math.min(1, maxW / anchoL(l, tamBase));
      for (const o of l) { o.tam = tamBase * (o.esClave ? 1.35 : 1) * esc; o.ancho = anchoTexto(g, o.w, o.tam, this.fuente) + o.tam * 0.25; }
    }
    // posiciones (centro de cada palabra) y bitmaps
    let y = 0;
    const altos = lineas.map((l) => Math.max(...l.map((o) => o.tam)) * 1.04);
    const total = altos.reduce((a, b) => a + b, 0);
    y = -total / 2;
    let n = 0;
    this.P = [];
    lineas.forEach((l, li) => {
      const anchoL = l.reduce((a, o) => a + o.ancho, 0) + (l.length - 1) * l[0].tam * 0.28;
      let x = -anchoL / 2;
      const yc = y + altos[li] / 2;
      for (const o of l) {
        this.P.push({ x: x + o.ancho / 2, y: yc + (o.esClave ? 0 : altos[li] * 0.04), i: n++, esClave: o.esClave,
          c: cachearTexto(o.w, { tam: o.tam, fuente: this.fuente,
            relleno: o.esClave ? [colA, colA, colB] : [p.color_texto || "#FFFFFF", "#FFFFFF", "#DCE6FF"],
            contorno: p.color_contorno || "#0B1A54", grosor: o.esClave ? 0.1 : 0.12,
            contorno2: o.esClave ? "#FFFFFF" : null, grosor2: 0.045 }, 0, 0) });
        x += o.ancho + o.tam * 0.28;
      }
      y += altos[li];
    });
    this.alto = total;
    this.paso = p.intervalo == null ? 0.07 : p.intervalo;
    this.t0p = p.banda === false ? 0 : 0.12;               // las palabras esperan a que llegue la banda
    this.giro = ((p.giro == null ? -7 : p.giro) * Math.PI) / 180;
    this.mt = puntosMedioTono(26 * U, 6.5 * U);
    this.ultimo = this.t0p + (this.P.length - 1) * this.paso + 0.2;
  },

  banda(g, t, cx, cy, ent, sal) {
    const { W, escala: U } = this.ctx, p = this.p;
    const altoB = this.alto + 150 * U;
    const dx = 0;
    const ext = W * (SEGURA.x1 - SEGURA.x0) * 0.5 - altoB * 0.12;   // la banda termina dentro del área segura
    g.save();
    g.translate(cx + dx, cy);
    g.rotate(this.giro);
    g.scale(Math.max(0.001, ent * (1 - sal)), 1);   // crece desde el centro
    const c0 = p.color_banda_a || "#FF7A1A", c1 = p.color_banda_b || "#D71E19";
    const gr = g.createLinearGradient(0, -altoB / 2, 0, altoB / 2);
    gr.addColorStop(0, c0); gr.addColorStop(1, c1);
    g.fillStyle = gr;
    const corte = altoB * 0.22;                         // puntas en diagonal (cinta), no a sangre
    g.beginPath(); g.moveTo(-ext + corte, -altoB / 2); g.lineTo(ext + corte, -altoB / 2);
    g.lineTo(ext - corte, altoB / 2); g.lineTo(-ext - corte, altoB / 2); g.closePath();
    g.fill();
    g.save();                                           // puntos de medio tono que corren
    g.beginPath(); g.rect(-ext, -altoB / 2, ext * 2, altoB); g.clip();
    g.globalAlpha = 0.13;
    const pat = g.createPattern(this.mt, "repeat");
    g.translate((t * 120 * U) % (26 * U), 0);
    g.fillStyle = pat;
    g.fillRect(-ext - 30 * U, -altoB / 2, ext * 2 + 60 * U, altoB);
    g.restore();
    g.save();                                           // rayas diagonales que corren
    g.beginPath(); g.rect(-ext, -altoB / 2, ext * 2, altoB); g.clip();
    g.globalAlpha = 0.08;
    g.fillStyle = "#FFFFFF";
    const per = 90 * U, desp = (t * 6 * per) % per;
    for (let x = -ext - altoB; x < ext + altoB; x += per) {
      g.beginPath();
      g.moveTo(x + desp, -altoB / 2); g.lineTo(x + desp + per * 0.18, -altoB / 2);
      g.lineTo(x + desp + per * 0.18 - altoB * 0.6, altoB / 2); g.lineTo(x + desp - altoB * 0.6, altoB / 2);
      g.fill();
    }
    g.restore();
    g.fillStyle = p.color_orilla || "#FFFFFF";          // orillas blancas gruesas
    g.fillRect(-ext + corte, -altoB / 2 - 6 * U, ext * 2, 12 * U);
    g.fillRect(-ext - corte, altoB / 2 - 6 * U, ext * 2, 12 * U);
    g.restore();
  },

  dibujar(t) {
    const { W, H, escala: U, dur } = this.ctx;
    const g = this.g, p = this.p;
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, W, H);
    if (!this.P.length) return;
    const cx = W * X_CENTRO, cy = H * (p.altura == null ? 0.61 : p.altura);
    const sal = eIn(tramo(t, dur - 0.22, dur), 3);
    if (p.banda !== false) this.banda(g, t, cx, cy, eOutBack(tramo(t, 0, 0.18), 1.3), sal);
    // sacudida corta cuando cae la palabra clave
    const pc = this.P.find((q) => q.esClave);
    const dl = pc ? t - (this.t0p + pc.i * this.paso + 0.12) : -1;
    let sx = 0, sy = 0;
    if (dl >= 0 && dl < 0.3) {
      const a = Math.pow(1 - dl / 0.3, 2) * 12 * U;
      sx = a * Math.sin(dl * 91); sy = a * Math.sin(dl * 77 + 1);
    }
    g.save();
    g.translate(cx + sx, cy + sy);
    g.scale(1 - sal * 0.9, 1 - sal * 0.9);
    g.rotate(this.giro);
    for (const q of this.P) {
      const t0 = this.t0p + q.i * this.paso;
      const k = tramo(t, t0, t0 + 0.16);
      if (k <= 0) continue;
      const e = eOutBack(k, 2.6);
      const caida = (1 - eOut(k, 2)) * -90 * U;
      let s = q.esClave ? 1 + 1.2 * (1 - e) : e;
      const vida = 1 + 0.015 * Math.sin((t - t0) * 2.4 + q.i);
      g.globalAlpha = cl(k * 3) * (1 - sal);
      const r = q.esClave ? 0.06 * amort(t - t0 - 0.12, 6, 30) : 0;
      ponerCache(g, q.c, q.x, q.y + caida, s * vida, r);
    }
    g.restore();
  },

  rapidos(t) {
    if (t < this.ultimo) return 8;
    if (t > this.ctx.dur - 0.22) return 8;
    return 0;
  },

  eventos() {
    const ev = [{ t: 0, tipo: "aparece", fuerza: 2 }];
    const pc = this.P.find((q) => q.esClave);
    if (pc) ev.push({ t: +(this.t0p + pc.i * this.paso + 0.12).toFixed(3), tipo: "golpe", fuerza: 3 });
    return ev;
  },

  cajas(t) {
    if (!this.P.length || t < 0.1) return [];
    const { W, H } = this.ctx;
    const h = this.alto + 180 * this.ctx.escala;
    const cy = H * (this.p.altura == null ? 0.18 : this.p.altura);
    return [{ x: SEGURA.x0, y: cl((cy - h / 2) / H), w: SEGURA.x1 - SEGURA.x0, h: cl(h / H), tipo: "texto" }];
  },
};
