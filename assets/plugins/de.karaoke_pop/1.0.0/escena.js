// de.karaoke_pop: subtítulo karaoke de 2-4 palabras (receta del tráiler y la entrevista): MAYÚSCULAS, Nunito 900,
// blanco con borde grueso y sombra; la palabra que se está diciendo se pinta en el color clave y da un saltito; las
// palabras clave van en oro y un poco más grandes. Cada trozo entra con «punch» (1.45 → 1 con rebote) y se va rápido.
// Si no cabe, baja de tamaño y luego se parte en 2 renglones parejos. Los tiempos vienen en `trozos` (los llena el
// compositor con la línea de palabras: [{t0, t1, palabras: [{p, t0, t1, clave}]}], en s locales del elemento).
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


function trozosDemo(texto, dur) {
  const pal = String(texto || "").split(/\s+/).filter(Boolean);
  if (!pal.length) return [];
  const paso = Math.max(0.18, (dur - 0.3) / pal.length);
  const out = [];
  let t = 0.1;
  const grupos = [];
  for (let i = 0; i < pal.length; i += 3) grupos.push([i, Math.min(pal.length, i + 3)]);
  if (grupos.length > 1 && grupos[grupos.length - 1][1] - grupos[grupos.length - 1][0] === 1) {
    grupos.pop(); grupos[grupos.length - 1][1] = pal.length;     // nunca una palabra sola al final
  }
  for (const [i, j] of grupos) {
    const ps = pal.slice(i, j).map((p, j) => {
      const cl_ = /\*$/.test(p);
      const a = t + j * paso;
      return { p: p.replace(/\*$/, ""), t0: a, t1: a + paso * 0.9, clave: cl_ };
    });
    out.push({ t0: ps[0].t0, t1: ps[ps.length - 1].t1, palabras: ps });
    t += ps.length * paso;
  }
  return out;
}

export default {
  async iniciar(ctx) {
    this.ctx = ctx;
    const p = (this.p = ctx.params || {});
    this.g = ctx.lienzo.getContext("2d");
    this.aviso = await prepararFuente(ctx);
    this.fuente = FUENTES[p.tipografia] || FUENTES.redonda;
    let tz = Array.isArray(p.trozos) && p.trozos.length ? p.trozos : trozosDemo(p.texto_demo, ctx.dur);
    tz = tz.filter((z) => z && Array.isArray(z.palabras) && z.palabras.length).slice(0, 400);
    this.trozos = tz.map((z, i) => {
      const sig = tz[i + 1];
      const t0 = Number(z.t0 != null ? z.t0 : z.palabras[0].t0) - 0.06;          // entra 0.06 s antes de la palabra
      let t1 = Number(z.t1 != null ? z.t1 : z.palabras[z.palabras.length - 1].t1) + 0.25;
      if (sig) t1 = Math.min(t1, Number(sig.t0 != null ? sig.t0 : sig.palabras[0].t0) - 0.08);
      return { t0, t1: Math.max(t1, t0 + 0.2), palabras: z.palabras.map((w) => ({
        p: p.mayusculas === false ? String(w.p) : String(w.p).toLocaleUpperCase("es"),
        t0: Number(w.t0), t1: Number(w.t1), clave: !!w.clave })) };
    });
    this.cache = new Map();
    this.U = ctx.escala;
  },

  // bitmap de una palabra en uno de 3 estados: normal, activa (se está diciendo), clave (oro)
  palabra(txt, estado, tam) {
    const k = txt + "|" + estado + "|" + Math.round(tam);
    let c = this.cache.get(k);
    if (c) return c;
    const p = this.p;
    const rel = estado === "activa" ? (p.color_clave || "#FFC72C")
      : estado === "clave" ? ["#FFF27A", "#FFD52E", "#FFAB1F", "#FF8A12"] : (p.color_texto || "#FFFFFF");
    c = cachearTexto(txt, { tam, fuente: this.fuente, relleno: rel, contorno: p.color_contorno || "#0A0A14",
      grosor: 0.12, sombra: 0.9 }, 0, 0);
    if (this.cache.size > 300) this.cache.clear();
    this.cache.set(k, c);
    return c;
  },

  // reparto en 1 o 2 renglones con el tamaño que cabe (px reales)
  maqueta(z) {
    if (z._m) return z._m;
    const g = this.g, U = this.U, W = this.ctx.W;
    const maxW = W * (ANCHO_UTIL - 0.04);
    let tam = (this.p.tamano || 112) * U;
    const ancho = (ws, tm) => ws.reduce((a, w) => a + anchoTexto(g, w.p, tm * (w.clave ? 1.08 : 1), this.fuente) + tm * 0.42, -tm * 0.42) + tm * 0.3;
    let lineas = [z.palabras];
    if (ancho(z.palabras, tam) * 1.0 > maxW) {
      const t2 = tam * 0.78;
      if (ancho(z.palabras, t2) <= maxW) tam = t2;
      else {
        let mejor = 1, dif = 1e9;
        for (let i = 1; i < z.palabras.length; i++) {
          const d = Math.abs(ancho(z.palabras.slice(0, i), tam) - ancho(z.palabras.slice(i), tam));
          if (d < dif) { dif = d; mejor = i; }
        }
        lineas = [z.palabras.slice(0, mejor), z.palabras.slice(mejor)];
        const wmax = Math.max(...lineas.map((l) => ancho(l, tam)));
        if (wmax > maxW) tam *= maxW / wmax;
      }
    }
    z._m = { tam, lineas, anchos: lineas.map((l) => ancho(l, tam)) };
    return z._m;
  },

  activo(t) {
    for (const z of this.trozos) if (t >= z.t0 && t < z.t1) return z;
    return null;
  },

  dibujar(t) {
    const { W, H } = this.ctx;
    const g = this.g, p = this.p, U = this.U;
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, W, H);
    const z = this.activo(t);
    if (!z) return;
    const m = this.maqueta(z);
    const k = tramo(t, z.t0, z.t0 + 0.14);
    const ks = tramo(t, z.t1 - 0.08, z.t1);
    const sGrupo = (1 + 0.45 * (1 - eOutBack(k, 2.0))) * (1 - 0.08 * ks);
    const cy = H * (p.altura == null ? 0.63 : p.altura);
    const alto = m.tam * 1.12;
    g.save();
    g.globalAlpha = cl(k * 3) * (1 - ks);
    g.translate(W * X_CENTRO, cy);
    g.scale(sGrupo, sGrupo);
    m.lineas.forEach((ws, li) => {
      const y = (li - (m.lineas.length - 1) / 2) * alto;
      let x = -m.anchos[li] / 2 + m.tam * 0.15;
      for (const w of ws) {
        const tamW = m.tam * (w.clave ? 1.08 : 1);
        const diciendo = t >= w.t0 - 0.03 && t < w.t1;
        const estado = diciendo ? "activa" : w.clave ? "clave" : "normal";
        const c = this.palabra(w.p, estado, tamW);
        const aw = c.ancho;
        const salto = diciendo ? 1 + 0.12 * amort(t - w.t0 + 0.03, 9, 20) * (t - w.t0 + 0.03 < 0.04 ? (t - w.t0 + 0.03) / 0.04 : 1) : 1;
        ponerCache(g, c, x + aw / 2, y - (diciendo ? 4 * U * amort(t - w.t0, 8, 18) : 0), salto, 0);
        x += aw + m.tam * 0.42;
      }
    });
    g.restore();
  },

  rapidos(t) {
    const z = this.activo(t);
    if (z && t < z.t0 + 0.1) return 4;
    return 0;
  },

  eventos() { return []; },

  cajas(t) {
    const z = this.activo(t);
    if (!z) return [];
    const m = this.maqueta(z);
    const { W, H } = this.ctx;
    const w = Math.max(...m.anchos) + m.tam * 0.4, h = m.tam * 1.25 * m.lineas.length;
    const cy = H * (this.p.altura == null ? 0.8 : this.p.altura);
    return [{ x: cl(X_CENTRO - w / 2 / W), y: cl((cy - h / 2) / H), w: cl(w / W), h: cl(h / H), tipo: "texto" }];
  },
};
