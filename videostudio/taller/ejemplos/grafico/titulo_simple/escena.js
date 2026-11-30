// Título que golpea: entra ×1.6 con rebase y resorte; contorno grueso + sombra dura. Función pura de t.
const ATERRIZA = 0.28;
function resorte(d) { return d <= 0 ? 0 : Math.exp(-7.5 * d) * Math.cos(22 * d); }
export default {
  async iniciar(ctx) { this.c = ctx; this.g = ctx.lienzo.getContext("2d"); },
  dibujar(t) {
    const { W, H, params } = this.c, g = this.g;
    g.clearRect(0, 0, W, H);
    if (t < 0.02) return;
    const k = Math.min(1, t / ATERRIZA);
    const s = t < ATERRIZA ? 1.6 - 0.6 * (1 - Math.pow(1 - k, 3)) : 1 + 0.08 * resorte(t - ATERRIZA);
    const base = Math.min(W, H) * 0.14;
    g.save();
    g.translate(W / 2, H * 0.32);
    g.scale(s, s);
    g.font = "900 " + base + "px sans-serif";
    g.textAlign = "center"; g.textBaseline = "middle"; g.lineJoin = "round";
    const txt = String(params.texto || "");
    g.fillStyle = "rgba(0,0,0,0.85)"; g.fillText(txt, base * 0.06, base * 0.06);
    g.lineWidth = base * 0.11; g.strokeStyle = params.contorno; g.strokeText(txt, 0, 0);
    g.fillStyle = params.color; g.fillText(txt, 0, 0);
    g.restore();
  },
  rapidos(t) { return t < ATERRIZA ? 6 : 0; },
  eventos() { return [{ t: ATERRIZA, tipo: "aterriza", fuerza: 3 }]; },
  cajas(t) { return t < 0.02 ? [] : [{ x: 0.1, y: 0.25, w: 0.8, h: 0.14, tipo: "texto" }]; }
};
