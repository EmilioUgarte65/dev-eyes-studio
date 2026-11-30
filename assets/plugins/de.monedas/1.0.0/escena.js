// de.monedas: monedas doradas que saltan y caen girando en 3D (el ancho visible es |cos| del giro, con canto grueso
// más oscuro y reflejo que pasa cuando la cara mira a la cámara). Modos: explosión (salen de un punto hacia arriba y
// caen con gravedad), fuente (salen de un punto todo el tiempo) y lluvia (caen desde arriba). La cara de la moneda se
// dibuja UNA vez (degradado dorado, anillo en relieve y símbolo) y en cada cuadro solo se coloca.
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


function caraMoneda(r, color, simbolo, fuente) {
  const S = Math.ceil(r * 2 + 4);
  const cv = new OffscreenCanvas(S, S);
  const g = cv.getContext("2d");
  const c = S / 2;
  const gr = g.createRadialGradient(c - r * 0.35, c - r * 0.4, r * 0.1, c, c, r);
  gr.addColorStop(0, aclarar(color, 0.55)); gr.addColorStop(0.55, color); gr.addColorStop(1, oscurecer(color, 0.28));
  g.fillStyle = gr;
  g.beginPath(); g.arc(c, c, r, 0, Math.PI * 2); g.fill();
  g.lineWidth = r * 0.09; g.strokeStyle = oscurecer(color, 0.35);
  g.beginPath(); g.arc(c, c, r * 0.95, 0, Math.PI * 2); g.stroke();
  g.lineWidth = r * 0.06; g.strokeStyle = aclarar(color, 0.35);
  g.beginPath(); g.arc(c, c, r * 0.74, 0, Math.PI * 2); g.stroke();
  if (simbolo) {
    g.font = "900 " + Math.round(r * 1.05) + "px " + fuente;
    g.textAlign = "center"; g.textBaseline = "alphabetic";
    const m = g.measureText(simbolo);
    const yb = c + (m.actualBoundingBoxAscent - m.actualBoundingBoxDescent) / 2;
    g.fillStyle = oscurecer(color, 0.38); g.fillText(simbolo, c + r * 0.04, yb + r * 0.05);   // relieve
    g.fillStyle = aclarar(color, 0.45); g.fillText(simbolo, c, yb);
  }
  return { cv, S };
}

export default {
  async iniciar(ctx) {
    this.ctx = ctx;
    const p = (this.p = ctx.params || {});
    this.g = ctx.lienzo.getContext("2d");
    this.mascara = (ctx.params || {}).area === "completa" ? null : mascaraSegura(ctx);
    this.aviso = await prepararFuente(ctx);
    const U = ctx.escala;
    this.r = (p.tamano == null ? 92 : p.tamano) * U / 2;
    const col = /^#[0-9a-fA-F]{6}$/.test(String(p.color)) ? p.color : "#FFC21A";
    this.col = col;
    this.cara = caraMoneda(this.r, col, String(p.simbolo == null ? "$" : p.simbolo).slice(0, 2), FUENTES.redonda);
    const n = Math.round(cl(p.cantidad == null ? 18 : p.cantidad, 1, 120));
    const rnd = generador(p.semilla_azar == null ? 5 : p.semilla_azar);
    this.modo = p.variante || "explosion";
    this.m = [];
    for (let i = 0; i < n; i++) {
      this.m.push({ vx: (rnd() - 0.5) * 1100, vy: -(1300 + rnd() * 900), giro0: rnd() * 6.28, vg: (7 + rnd() * 8) * (rnd() < 0.5 ? -1 : 1),
        rot: (rnd() - 0.5) * 0.8, esc: 0.75 + rnd() * 0.45, ret: this.modo === "fuente" ? (i / n) * Math.max(0.2, ctx.dur - 1.0)
          : this.modo === "lluvia" ? rnd() * Math.max(0.2, ctx.dur - 1.0) : rnd() * 0.06, x0: rnd(), vyl: 900 + rnd() * 500 });
    }
  },

  pos(q, k) {
    const { W, H, escala: U } = this.ctx, p = this.p;
    const grav = 2600 * U * (p.gravedad == null ? 1 : p.gravedad);
    if (this.modo === "lluvia") return [q.x0 * W, -this.r * 2 + q.vyl * U * k + 0.5 * grav * 0.25 * k * k];
    const cx = W * (p.x == null ? 0.5 : p.x), cy = H * (p.y == null ? 0.62 : p.y);
    const f = p.fuerza == null ? 1 : p.fuerza;
    return [cx + q.vx * U * f * k, cy + q.vy * U * f * k + 0.5 * grav * k * k];
  },

  dibujar(t) {
    const { W, H, escala: U } = this.ctx;
    const g = this.g, r = this.r;
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, W, H);
    const t0 = this.p.retraso || 0;
    for (const q of this.m) {
      const k = t - t0 - q.ret;
      if (k < 0 || k > 3.5) continue;
      const [x, y] = this.pos(q, k);
      if (y > H + r * 3 || y < -r * 6) continue;
      const giro = q.giro0 + q.vg * k;
      const c = Math.cos(giro);
      const ac = Math.max(0.06, Math.abs(c));
      const esc = q.esc * (this.modo === "explosion" ? eOutBack(cl(k / 0.12), 2) : 1);
      const grosor = r * 0.16 * Math.sqrt(1 - ac * ac);       // el canto se ve cuando la moneda está de lado
      g.save();
      g.translate(x, y);
      g.rotate(q.rot + Math.sin(k * 3 + q.giro0) * 0.15);
      g.scale(esc, esc);
      if (grosor > 0.4) {                                     // canto
        g.fillStyle = oscurecer(this.col, 0.42);
        g.beginPath(); g.ellipse(Math.sign(c || 1) * grosor, 0, r * ac, r, 0, 0, Math.PI * 2); g.fill();
        g.fillRect(Math.min(0, Math.sign(c || 1) * grosor), -r, Math.abs(grosor), r * 2);
      }
      g.save();
      g.scale(ac * (c < 0 ? -1 : 1), 1);
      g.drawImage(this.cara.cv, -this.cara.S / 2, -this.cara.S / 2);
      g.restore();
      const brillo = Math.pow(Math.max(0, c), 8);             // reflejo cuando la cara mira de frente
      if (brillo > 0.02) {
        g.globalCompositeOperation = "lighter";
        const gr = g.createLinearGradient(-r, -r, r, r);
        gr.addColorStop(0.3, "rgba(255,255,255,0)"); gr.addColorStop(0.5, "rgba(255,255,255," + (0.55 * brillo).toFixed(3) + ")");
        gr.addColorStop(0.7, "rgba(255,255,255,0)");
        g.fillStyle = gr;
        g.beginPath(); g.ellipse(0, 0, r * ac, r, 0, 0, Math.PI * 2); g.fill();
      }
      g.restore();
    }
    aplicarMascara(this.g, this.mascara);
  },

  rapidos(t) {
    const t0 = this.p.retraso || 0;
    return t >= t0 ? 4 : 0;
  },

  eventos() {
    const t0 = this.p.retraso || 0;
    if (this.modo === "fuente") {
      const ev = [];
      for (let i = 0; i < this.m.length; i += 4) ev.push({ t: +(t0 + this.m[i].ret).toFixed(3), tipo: "aparece", fuerza: 1 });
      return ev;
    }
    return [{ t: +t0.toFixed(3), tipo: "aparece", fuerza: 2 }];
  },

  cajas() { return []; },
};
