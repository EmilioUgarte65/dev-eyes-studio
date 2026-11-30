// de.texto_pop: texto corto que aparece con «pop» (escala con rebote, gelatina que se asienta, giro leve) y se va
// con un pop hacia adentro. Contorno grueso + sombra dura; estilo texto suelto o PASTILLA (rectángulo redondeado con
// borde azul marino y sombra desplazada, como pastilla() de unos teasers: «NUEVO», «YA LLEGÓ»).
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


function pastilla(txt, o) {
  // pastilla: alto = texto + relleno; radio = alto/2; borde 0.1·tam; sombra dura desplazada 0.09·tam
  const tam = o.tam;
  const med = new OffscreenCanvas(8, 8).getContext("2d");
  const w = anchoTexto(med, txt, tam, o.fuente);
  const px = tam * 0.55, py = tam * 0.36, bo = Math.max(2, tam * 0.1), off = tam * 0.09;
  const Wt = Math.ceil(w + 2 * px + 2 * bo + off + tam * 0.2), Ht = Math.ceil(tam * 1.0 + 2 * py + 2 * bo + off + tam * 0.2);
  const cv = new OffscreenCanvas(Wt, Ht);
  const g = cv.getContext("2d");
  const x0 = tam * 0.1, y0 = tam * 0.1, wi = Wt - off - tam * 0.2, hi = Ht - off - tam * 0.2;
  g.fillStyle = "rgba(4,10,40,0.66)";
  rectRedondo(g, x0 + off, y0 + off, wi, hi, hi / 2); g.fill();
  g.fillStyle = o.borde; rectRedondo(g, x0, y0, wi, hi, hi / 2); g.fill();
  const gr = g.createLinearGradient(0, y0, 0, y0 + hi);
  gr.addColorStop(0, aclarar(o.fondo, 0.18)); gr.addColorStop(0.55, o.fondo); gr.addColorStop(1, oscurecer(o.fondo, 0.08));
  g.fillStyle = gr; rectRedondo(g, x0 + bo, y0 + bo, wi - 2 * bo, hi - 2 * bo, hi / 2 - bo); g.fill();
  g.fillStyle = "rgba(255,255,255,0.22)";                // brillo de arriba
  rectRedondo(g, x0 + bo * 2, y0 + bo * 1.6, wi - 4 * bo, (hi - 2 * bo) * 0.36, (hi - 2 * bo) * 0.18); g.fill();
  g.font = "900 " + tam + "px " + o.fuente;
  g.textAlign = "center"; g.textBaseline = "alphabetic";
  const m = g.measureText(txt);
  g.fillStyle = o.color;
  g.fillText(txt, x0 + wi / 2, y0 + hi / 2 + (m.actualBoundingBoxAscent - m.actualBoundingBoxDescent) / 2);
  return { cv, w: Wt, h: Ht };
}

export default {
  async iniciar(ctx) {
    this.ctx = ctx;
    const p = (this.p = ctx.params || {});
    this.g = ctx.lienzo.getContext("2d");
    this.aviso = await prepararFuente(ctx);
    let s = String(p.texto == null ? "" : p.texto).slice(0, 200);
    if (p.mayusculas !== false) s = s.toLocaleUpperCase("es");
    this.txt = s;
    const U = ctx.escala;
    const fuente = FUENTES[p.tipografia] || FUENTES.redonda;
    const estilo = p.estilo || "texto";
    const giro = ((p.giro == null ? -4 : p.giro) * Math.PI) / 180;
    if (!s) { this.c = null; return; }
    if (estilo === "pastilla") {
      const tam = tamQueCabe(this.g, s, (p.tamano || 70) * U, ctx.W * (ANCHO_UTIL - 0.04), fuente, 1.4);
      const b = pastilla(s, { tam, fuente, fondo: p.color_fondo || "#FFD23A", color: p.color_texto_pastilla || "#0B1A54",
        borde: p.color_contorno || "#0B1A54" });
      // la pastilla se gira al ponerla (es un rectángulo: el giro con remuestreo no se nota)
      this.c = b; this.giroPoner = giro;
    } else {
      const tam = tamQueCabe(this.g, s, (p.tamano || 120) * U, ctx.W * (ANCHO_UTIL - 0.04), fuente, 0.16);
      this.c = cachearTexto(s, { tam, fuente, relleno: p.color_relleno2 ? [p.color_relleno || "#FFFFFF", p.color_relleno2] : (p.color_relleno || "#FFFFFF"),
        contorno: p.color_contorno || "#0B1A54", grosor: p.grosor == null ? 0.12 : p.grosor }, giro, 0);
      this.giroPoner = 0;
    }
    this.ent = 0.32;
  },

  dibujar(t) {
    const { W, H, escala: U, dur } = this.ctx;
    const g = this.g, p = this.p;
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, W, H);
    if (!this.c) return;
    const t0 = p.retraso || 0;
    const k = tramo(t, t0, t0 + this.ent);
    if (k <= 0) return;
    let s = eOutBack(k, 2.4);
    const d = t - t0 - this.ent * 0.55;
    const gel = 0.11 * amort(d, 7, 26);                    // gelatina: se aplasta y se estira hasta asentarse
    let sx = s * (1 + gel), sy = s * (1 - gel);
    let rot = this.giroPoner + 0.14 * amort(t - t0, 5, 17) * (1 - k * 0.3);
    const vida = Math.sin((t - t0) * 2.2) * 4 * U;
    let alfa = cl(k * 4);
    if ((p.salida || "pop") === "pop") {
      const u = tramo(t, dur - 0.2, dur);
      if (u > 0) { const e = 1 - eInBack(u, 2.0); sx *= e; sy *= e; alfa *= cl(1.4 - u * 1.4); }
    }
    const x = W * (p.x == null ? X_CENTRO : p.x), y = H * (p.altura == null ? 0.62 : p.altura) + vida;
    g.save();
    g.globalAlpha = alfa;
    g.translate(x, y);
    g.rotate(rot);
    g.scale(Math.max(0, sx), Math.max(0, sy));
    g.imageSmoothingQuality = "high";
    g.drawImage(this.c.cv, -this.c.w / 2, -this.c.h / 2);
    g.restore();
  },

  rapidos(t) {
    const t0 = this.p.retraso || 0;
    if (t > t0 && t < t0 + 0.14) return 4;
    if (t > this.ctx.dur - 0.12) return 4;
    return 0;
  },

  eventos() { return [{ t: +(this.p.retraso || 0).toFixed(3), tipo: "aparece", fuerza: 1 }]; },

  cajas(t) {
    if (!this.c || t < (this.p.retraso || 0) + 0.05) return [];
    const { W, H } = this.ctx, p = this.p;
    const x = W * (p.x == null ? X_CENTRO : p.x), y = H * (p.altura == null ? 0.62 : p.altura);
    return [{ x: cl((x - this.c.w / 2) / W), y: cl((y - this.c.h / 2) / H), w: cl(this.c.w / W), h: cl(this.c.h / H), tipo: "texto" }];
  },
};
