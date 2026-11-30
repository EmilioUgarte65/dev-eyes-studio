// de.telefono: maqueta de teléfono flotante con la PANTALLA CAPTURADA (parámetro imagen; p. ej. las capturas a
// escala 3 del recorrido de un programa). Marco con bisel, isla, reflejo de vidrio que barre, sombra suave, entrada
// con rebote, giro 3D simulado (la pantalla se dibuja en tiras verticales con perspectiva) que se asienta, flotación
// leve, cambio a una segunda pantalla con barrido y acercamiento («macro») a un punto de la pantalla.
// Sin captura dibuja una pantalla de muestra genérica (tarjetas grises, sin datos reales).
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


function pantallaMuestra(w, h, U) {
  const cv = new OffscreenCanvas(w, h);
  const g = cv.getContext("2d");
  g.fillStyle = "#F3F5FA"; g.fillRect(0, 0, w, h);
  const gr = g.createLinearGradient(0, 0, w, h * 0.25);
  gr.addColorStop(0, "#3D7BFF"); gr.addColorStop(1, "#6C4DFF");
  g.fillStyle = gr; g.fillRect(0, 0, w, h * 0.24);
  g.fillStyle = "rgba(255,255,255,0.9)";
  rectRedondo(g, w * 0.07, h * 0.08, w * 0.45, h * 0.03, h * 0.015); g.fill();
  rectRedondo(g, w * 0.07, h * 0.13, w * 0.3, h * 0.022, h * 0.011); g.fill();
  for (let i = 0; i < 4; i++) {
    const y = h * (0.28 + i * 0.165);
    g.fillStyle = "#FFFFFF";
    g.shadowColor = "rgba(20,30,70,0.12)"; g.shadowBlur = 12 * U; g.shadowOffsetY = 4 * U;
    rectRedondo(g, w * 0.06, y, w * 0.88, h * 0.14, w * 0.05); g.fill();
    g.shadowColor = "transparent";
    g.fillStyle = ["#FFC21A", "#3CBC54", "#FF7A1A", "#5C9AFF"][i];
    rectRedondo(g, w * 0.1, y + h * 0.025, h * 0.09, h * 0.09, h * 0.025); g.fill();
    g.fillStyle = "#C9D0DF";
    rectRedondo(g, w * 0.1 + h * 0.11, y + h * 0.035, w * 0.42, h * 0.02, h * 0.01); g.fill();
    g.fillStyle = "#E1E6F0";
    rectRedondo(g, w * 0.1 + h * 0.11, y + h * 0.075, w * 0.3, h * 0.016, h * 0.008); g.fill();
  }
  g.fillStyle = "#FFFFFF"; g.fillRect(0, h * 0.92, w, h * 0.08);
  return cv;
}

export default {
  async iniciar(ctx) {
    this.ctx = ctx;
    const p = (this.p = ctx.params || {});
    this.g = ctx.lienzo.getContext("2d");
    const U = ctx.escala;
    this.alto = (p.alto == null ? 600 : p.alto) * U;
    this.ancho = this.alto * 0.462;
    this.bisel = this.alto * 0.017;
    this.radio = this.alto * 0.085;
    const sw = Math.round(this.ancho - 2 * this.bisel), sh = Math.round(this.alto - 2 * this.bisel);
    this.sw = sw; this.sh = sh;
    const cargar = async (nombre) => {
      const url = ctx.recursos && ctx.recursos[nombre];
      if (!url || typeof url !== "string") return null;
      try { return await ctx.cargarImagen(url); } catch (e) { this.aviso = "no se pudo cargar " + nombre; return null; }
    };
    const a = (await cargar("pantalla")) || pantallaMuestra(sw, sh, U);
    const b = await cargar("pantalla2");
    // cada pantalla se escala UNA vez al tamaño del vidrio (cubrir, alineada arriba)
    const ajustar = (img) => {
      const cv = new OffscreenCanvas(sw, sh);
      const g = cv.getContext("2d");
      const iw = img.naturalWidth || img.width, ih = img.naturalHeight || img.height;
      const s = Math.max(sw / iw, sh / ih);
      g.imageSmoothingQuality = "high";
      g.drawImage(img, (sw - iw * s) / 2, 0, iw * s, ih * s);
      return cv;
    };
    this.pA = ajustar(a);
    this.pB = b ? ajustar(b) : null;
    this.plano = new OffscreenCanvas(Math.ceil(this.ancho), Math.ceil(this.alto));   // teléfono plano (se rehace al cambiar)
    this.ultimoPlano = "";
  },

  // dibuja el teléfono PLANO (marco + pantalla con su barrido/acercamiento) en this.plano
  planoEn(t) {
    const p = this.p, U = this.ctx.escala;
    const tc = p.t_cambio == null ? 1.2 : p.t_cambio;
    const kc = this.pB ? eInOut(tramo(t, tc, tc + 0.35)) : 0;
    const ta = p.t_acercar == null ? 0.9 : p.t_acercar;
    const acer = p.acercar ? 1 + (p.acercar || 0) * eInOut(tramo(t, ta, ta + 0.6)) : 1;
    const clave = kc.toFixed(3) + "|" + acer.toFixed(4);
    if (clave === this.ultimoPlano) return;
    this.ultimoPlano = clave;
    const g = this.plano.getContext("2d");
    const W = this.plano.width, H = this.plano.height, b = this.bisel, r = this.radio;
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, W, H);
    const marco = p.color_marco || "#15171C";
    const gm = g.createLinearGradient(0, 0, W, 0);
    gm.addColorStop(0, aclarar(marco, 0.25)); gm.addColorStop(0.08, marco); gm.addColorStop(0.92, marco); gm.addColorStop(1, aclarar(marco, 0.2));
    g.fillStyle = gm; rectRedondo(g, 0, 0, W, H, r); g.fill();
    g.strokeStyle = "rgba(255,255,255,0.18)"; g.lineWidth = Math.max(1, 2 * U);
    rectRedondo(g, U, U, W - 2 * U, H - 2 * U, r - U); g.stroke();
    g.save();
    rectRedondo(g, b, b, this.sw, this.sh, r - b); g.clip();
    g.translate(b, b);
    const fx = (p.foco_x == null ? 0.5 : p.foco_x) * this.sw, fy = (p.foco_y == null ? 0.4 : p.foco_y) * this.sh;
    g.translate(fx, fy); g.scale(acer, acer); g.translate(-fx, -fy);
    g.imageSmoothingQuality = "high";
    if (kc <= 0) g.drawImage(this.pA, 0, 0);
    else {
      g.drawImage(this.pA, -kc * this.sw, 0);
      g.drawImage(this.pB, (1 - kc) * this.sw, 0);
    }
    g.restore();
    g.fillStyle = "#050608";                                 // isla
    rectRedondo(g, W / 2 - this.ancho * 0.16, b + this.alto * 0.012, this.ancho * 0.32, this.alto * 0.032, this.alto * 0.016); g.fill();
  },

  dibujar(t) {
    const { W, H, escala: U, dur } = this.ctx;
    const g = this.g, p = this.p;
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, W, H);
    this.planoEn(t);
    const ent = p.entrada || "pop";
    const k = ent === "ninguna" ? 1 : tramo(t, 0, ent === "pop" ? 0.4 : 0.55);
    const e = eOutBack(k, 1.5);
    let dy = 0;
    if (ent === "sube") dy = (1 - e) * H * 0.75;
    if (ent === "cae") dy = -(1 - e) * H * 0.75;
    const ks = tramo(t, dur - 0.25, dur);
    const sal = p.salida || "pop";
    if (sal === "baja" && ks > 0) dy += eIn(ks, 3) * H * 0.8;
    let escPop = ent === "pop" ? 0.55 + 0.45 * e : 1;
    if (sal === "pop" && ks > 0) escPop *= 1 - eInBack(ks, 1.6) * 0.9;
    const flota = Math.sin(t * 1.6) * 8 * U;
    const cx = W * (p.x == null ? 0.74 : p.x), cy = H * (p.altura == null ? 0.5 : p.altura) + dy + flota;
    const giro3d = (p.giro3d == null ? -0.2 : p.giro3d) + (1 - e) * 0.35 + Math.sin(t * 1.1) * 0.02;
    const rot = ((p.giro == null ? -3 : p.giro) * Math.PI) / 180 * (0.6 + 0.4 * e) + (1 - e) * 0.12;
    const w = this.plano.width, h = this.plano.height;
    g.save();
    g.translate(cx, cy);
    g.rotate(rot);
    g.scale(escPop, escPop);
    g.globalAlpha = cl(k * 3) * (sal === "pop" ? 1 - eIn(ks, 2) : 1);
    // sombra suave debajo
    g.save();
    g.filter = "blur(" + (28 * U).toFixed(1) + "px)";
    g.fillStyle = "rgba(4,10,40,0.45)";
    rectRedondo(g, -w / 2 + 18 * U, -h / 2 + 34 * U, w, h, this.radio); g.fill();
    g.restore();
    // perspectiva por tiras: rotación en Y con punto de fuga a distancia d
    const N = 56, d = w * 2.6, sn = Math.sin(giro3d), cs = Math.cos(giro3d);
    const proy = (x) => { const z = x * sn; const f = d / (d + z); return { x: x * cs * f, f }; };
    for (let i = 0; i < N; i++) {
      const x0 = -w / 2 + (w * i) / N, x1 = -w / 2 + (w * (i + 1)) / N;
      const a = proy(x0), b = proy(x1);
      const fm = (a.f + b.f) / 2;
      g.drawImage(this.plano, (w * i) / N, 0, w / N + 0.5, h, a.x, -h / 2 * fm, b.x - a.x + 0.6, h * fm);
    }
    // reflejo de vidrio que barre al asentarse
    const kr = tramo(t, 0.45, 1.25);
    if (kr > 0 && kr < 1) {
      g.save();
      g.globalCompositeOperation = "lighter";
      const xr = mezcla(-w, w, eInOut(kr));
      const gr = g.createLinearGradient(xr - w * 0.25, 0, xr + w * 0.25, 0);
      gr.addColorStop(0, "rgba(255,255,255,0)"); gr.addColorStop(0.5, "rgba(255,255,255,0.16)"); gr.addColorStop(1, "rgba(255,255,255,0)");
      g.fillStyle = gr;
      g.transform(1, 0, -0.35, 1, 0, 0);
      g.fillRect(-w, -h / 2, w * 2, h);
      g.restore();
    }
    g.restore();
  },

  rapidos(t) {
    if ((this.p.entrada || "pop") !== "ninguna" && t < 0.25) return 6;
    if ((this.p.salida || "pop") !== "corte" && t > this.ctx.dur - 0.2) return 6;
    return 0;
  },

  eventos() {
    const ev = [{ t: 0, tipo: "aparece", fuerza: 2 }];
    if (this.pB) ev.push({ t: +(this.p.t_cambio == null ? 1.2 : this.p.t_cambio).toFixed(3), tipo: "cambio", fuerza: 1 });
    return ev;
  },

  cajas(t) {
    const { W, H } = this.ctx, p = this.p;
    if (t < 0.3) return [];
    const cx = W * (p.x == null ? 0.74 : p.x), cy = H * (p.altura == null ? 0.5 : p.altura);
    return [{ x: cl((cx - this.ancho / 2) / W), y: cl((cy - this.alto / 2) / H), w: cl(this.ancho / W), h: cl(this.alto / H), tipo: "grafico" }];
  },
};
