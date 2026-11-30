// de.logo_aterriza: el logo CAE, se aplasta al aterrizar y se asienta (receta de la firma de la persecución v3):
// baja en 0.16 s con k^2.2 estirado (sx 0.92, sy 1.1) con desenfoque de movimiento, aplastamiento
// sq = 0.16·e^(−9k)·cos(26k), silueta azul marino como sombra suave, anillo de impacto, polvo de estrellas, halo
// detrás, sacudida, chispitas que titilan alrededor y un DESTELLO que barre el logo recortado a su propia forma
// (o solo a un símbolo, si das su centro). Late con el golpe final de la música. NUNCA agranda el logo: se dibuja a su
// tamaño nativo o menor. Sin logo dibuja un emblema de muestra genérico.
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


function muestraLogo(U, texto, fuente) {
  // emblema genérico de muestra (cuando no se da `logo`): escudo redondo con estrella y texto
  const S = Math.round(520 * U);
  const cv = new OffscreenCanvas(S, S);
  const g = cv.getContext("2d");
  const c = S / 2, r = S * 0.46;
  const gr = g.createLinearGradient(0, c - r, 0, c + r);
  gr.addColorStop(0, "#FFFFFF"); gr.addColorStop(1, "#DDE6FF");
  g.fillStyle = "#0B1A54"; g.beginPath(); g.arc(c, c, r, 0, Math.PI * 2); g.fill();
  g.fillStyle = gr; g.beginPath(); g.arc(c, c, r * 0.9, 0, Math.PI * 2); g.fill();
  const g2 = g.createLinearGradient(0, c - r * 0.8, 0, c + r * 0.8);
  g2.addColorStop(0, "#FFB21A"); g2.addColorStop(1, "#FF6A00");
  g.fillStyle = g2; g.beginPath();
  for (let i = 0; i < 10; i++) {
    const a = -Math.PI / 2 + i * Math.PI / 5, rr = i % 2 ? r * 0.3 : r * 0.62;
    g.lineTo(c + Math.cos(a) * rr, c - r * 0.12 + Math.sin(a) * rr);
  }
  g.closePath(); g.fill();
  g.font = "900 " + Math.round(r * 0.34) + "px " + fuente;
  g.textAlign = "center"; g.lineJoin = "round";
  g.lineWidth = r * 0.07; g.strokeStyle = "#0B1A54"; g.strokeText(texto, c, c + r * 0.72);
  g.fillStyle = "#FFFFFF"; g.fillText(texto, c, c + r * 0.72);
  return cv;
}
function silueta(img, w, h, color) {
  const cv = new OffscreenCanvas(w, h);
  const g = cv.getContext("2d");
  g.drawImage(img, 0, 0, w, h);
  g.globalCompositeOperation = "source-in";
  g.fillStyle = color; g.fillRect(0, 0, w, h);
  return cv;
}

export default {
  async iniciar(ctx) {
    this.ctx = ctx;
    const p = (this.p = ctx.params || {});
    this.g = ctx.lienzo.getContext("2d");
    this.aviso = await prepararFuente(ctx);
    const U = ctx.escala, ss = ctx.supermuestreo || 1;
    let img = null;
    const url = ctx.recursos && ctx.recursos.logo;
    if (url && typeof url === "string") {
      try { img = await ctx.cargarImagen(url); } catch (e) { this.aviso = "no se pudo cargar el logo: " + String(e); img = null; }
    }
    if (!img) img = muestraLogo(U, String(p.texto_muestra == null ? "LOGO" : p.texto_muestra).slice(0, 12), FUENTES.redonda);
    const nw = img.naturalWidth || img.width, nh = img.naturalHeight || img.height;
    // tamaño: el pedido (px@1080) pero nunca más grande que el nativo (en px de salida = lienzo / supermuestreo)
    const pedido = (p.ancho == null ? 440 : p.ancho) * U;
    const maxNativo = img.naturalWidth ? nw * ss : Infinity;
    this.w = Math.min(pedido, maxNativo);
    this.limitado = pedido > maxNativo;
    this.h = this.w * nh / nw;
    // copia a su tamaño final (una sola vez, en alta calidad) + silueta para la sombra
    const cv = new OffscreenCanvas(Math.max(1, Math.round(this.w)), Math.max(1, Math.round(this.h)));
    const g = cv.getContext("2d");
    g.imageSmoothingQuality = "high";
    g.drawImage(img, 0, 0, cv.width, cv.height);
    this.logo = cv;
    this.sombra = silueta(cv, cv.width, cv.height, p.color_sombra || "#050C32");
    this.tierra = 0.16;
    this.tDestello = p.t_destello == null || p.t_destello < 0 ? this.tierra + 0.55 : p.t_destello;
  },

  geom(t) {
    const { W, H } = this.ctx, p = this.p;
    const u = t - (p.retraso || 0);
    const yFin = H * (p.altura == null ? 0.59 : p.altura);
    const k = tramo(u, 0, this.tierra);
    let y, sx, sy;
    if (u < this.tierra) { y = -this.h + (yFin + this.h) * Math.pow(k, 2.2); sx = 0.92; sy = 1.1; }
    else {
      const kk = u - this.tierra, sq = 0.16 * Math.exp(-kk * 9) * Math.cos(kk * 26);
      y = yFin; sx = 1 + sq * 0.8; sy = 1 - sq;
    }
    let pulso = 1;
    if (p.t_golpe_final != null && p.t_golpe_final >= 0) {
      const kp = t - p.t_golpe_final;
      if (kp >= 0) pulso = 1 + 0.05 * Math.exp(-kp * 7) * Math.cos(kp * 20);
    }
    return { u, y, yFin, sx: sx * pulso, sy: sy * pulso, x: W * (p.x == null ? X_CENTRO : p.x) };
  },

  dibujar(t) {
    const { W, H, escala: U } = this.ctx;
    const g = this.g, p = this.p;
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, W, H);
    const G = this.geom(t);
    if (G.u < 0) return;
    const w = this.logo.width, h = this.logo.height;
    // sacudida del lienzo al aterrizar
    const ki = G.u - this.tierra;
    let shx = 0, shy = 0;
    if (ki >= 0 && ki < 0.3) {
      const a = 0.016 * W * Math.pow(1 - ki / 0.3, 2);
      shx = a * (Math.sin(ki * 91) * 0.6 + Math.sin(ki * 157) * 0.4);
      shy = a * (Math.sin(ki * 77 + 1) * 0.6 + Math.sin(ki * 131) * 0.4);
    }
    g.save();
    g.translate(shx, shy);
    // halo detrás (aparece en el impacto)
    if (ki >= 0 && p.halo !== false) {
      const a = 0.55 * Math.exp(-ki * 1.6) + 0.18;
      const r = Math.max(w, h) * (0.75 + 0.25 * eOut(cl(ki / 0.5)));
      const gr = g.createRadialGradient(G.x, G.yFin, 0, G.x, G.yFin, r);
      gr.addColorStop(0, rgba(p.color_halo || "#FFF6D8", a)); gr.addColorStop(0.45, rgba(p.color_halo || "#FFE08A", a * 0.35));
      gr.addColorStop(1, rgba(p.color_halo || "#FFE08A", 0));
      g.fillStyle = gr; g.fillRect(G.x - r, G.yFin - r, 2 * r, 2 * r);
    }
    // anillo de impacto y polvo de estrellas
    if (ki >= 0 && ki < 0.6) {
      const kk = ki / 0.6;
      anillo(g, G.x, G.yFin + h * 0.06, (120 + 900 * eOut(kk, 2)) * U, 18 * U * (1 - kk), 0.8 * (1 - kk), "#FFFFFF");
      const rnd = generador(8);
      for (let i = 0; i < 14; i++) {
        const a = rnd() * Math.PI * 2, v = (380 + rnd() * 420) * U, e = eOut(kk, 2);
        chispa(g, G.x + Math.cos(a) * v * e, G.yFin - h * 0.1 + Math.sin(a) * v * 0.7 * e, (14 + rnd() * 18) * U * (1 - kk), 1);
      }
    }
    // sombra suave (silueta azul marino desplazada) y logo; mientras cae, varias posiciones = desenfoque
    const ancla = (yy) => yy + h * 0.5 * G.sy;
    g.save();
    g.globalAlpha = 0.45;
    g.translate(G.x + 10 * U, ancla(G.y) + 22 * U);
    g.scale(G.sx * 1.01, G.sy * 1.01);
    g.drawImage(this.sombra, -w / 2, -h);
    g.restore();
    g.save();
    g.translate(G.x, ancla(G.y));
    g.scale(G.sx, G.sy);
    g.imageSmoothingQuality = "high";
    g.drawImage(this.logo, -w / 2, -h);
    // destello que barre el logo, recortado a su forma (source-atop sobre una copia)
    const kb = tramo(t, this.tDestello - 0.02, this.tDestello + 0.32);
    if (kb > 0 && kb < 1 && p.destello !== false) {
      const tmp = new OffscreenCanvas(w, h);
      const q = tmp.getContext("2d");
      q.drawImage(this.logo, 0, 0);
      q.globalCompositeOperation = "source-atop";
      const conCentro = p.destello_x != null && p.destello_x >= 0;
      const cx = conCentro ? p.destello_x * w : w / 2, cy = conCentro ? (p.destello_y == null ? 0.5 : p.destello_y) * h : h / 2;
      const rr = conCentro ? (p.destello_r == null ? 0.12 : p.destello_r) * w : Math.max(w, h) * 0.6;
      q.save();
      if (conCentro) { q.beginPath(); q.arc(cx, cy, rr * 1.05, 0, Math.PI * 2); q.clip(); }
      const bx = cx - rr * 1.6 + kb * rr * 3.2;
      q.translate(bx, cy); q.rotate(0.45);
      const ancho = rr * 0.35;
      const gr = q.createLinearGradient(-ancho, 0, ancho, 0);
      gr.addColorStop(0, "rgba(255,255,255,0)"); gr.addColorStop(0.5, "rgba(255,255,255," + (0.85 * Math.sin(Math.PI * kb)).toFixed(3) + ")");
      gr.addColorStop(1, "rgba(255,255,255,0)");
      q.fillStyle = gr; q.fillRect(-ancho, -rr * 2.5, ancho * 2, rr * 5);
      q.restore();
      g.drawImage(tmp, -w / 2, -h);
      if (conCentro) chispa(g, -w / 2 + cx + rr * 0.9, -h + cy - rr * 0.9, 34 * U * Math.sin(Math.PI * kb), 1);
    }
    g.restore();
    // chispitas que titilan alrededor (después del aterrizaje)
    if (G.u > 0.35 && p.chispitas !== false) {
      const rnd = generador(12);
      for (let i = 0; i < 10; i++) {
        const ph = rnd(), per = 0.9 + rnd() * 0.8, kk = ((G.u + ph * per) % per) / per;
        const ang = rnd() * Math.PI * 2, dist = 0.55 + rnd() * 0.35;
        chispa(g, G.x + Math.cos(ang) * w * dist, G.yFin + Math.sin(ang) * h * dist * 0.9,
          18 * U * Math.pow(Math.sin(Math.PI * kk), 2), 0.9);
      }
    }
    g.restore();
  },

  rapidos(t) {
    const u = t - (this.p.retraso || 0);
    if (u >= -0.02 && u < this.tierra + 0.02) return 8;
    return 0;
  },

  eventos() {
    const t0 = this.p.retraso || 0;
    const ev = [{ t: +t0.toFixed(3), tipo: "aparece", fuerza: 2 }, { t: +(t0 + this.tierra).toFixed(3), tipo: "golpe", fuerza: 3 }];
    if (this.p.destello !== false) ev.push({ t: +this.tDestello.toFixed(3), tipo: "destello", fuerza: 1 });
    return ev;
  },

  cajas(t) {
    const G = this.geom(t);
    if (G.u < this.tierra) return [];
    const { W, H } = this.ctx;
    const w = this.logo.width, h = this.logo.height;
    return [{ x: cl((G.x - w / 2) / W), y: cl((G.yFin - h / 2) / H), w: cl(w / W), h: cl(h / H), tipo: "logo" }];
  },
};
