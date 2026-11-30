// Elemento de ejemplo mínimo del motor de escenas (S1): un círculo que entra con rebote y un texto.
// Contrato completo y guía para autores: docs/escenas.md
export default {
  async iniciar(ctx) {
    this.ctx = ctx;
    this.g = ctx.lienzo.getContext("2d");
  },
  dibujar(t) {
    const { W, H, escala } = this.ctx;
    const g = this.g;
    g.clearRect(0, 0, W, H);
    const k = Math.min(1, t / 0.5);
    const rebote = 1 + 2.70158 * Math.pow(k - 1, 3) + 1.70158 * Math.pow(k - 1, 2);   // easeOutBack
    const r = 220 * escala * Math.max(0, rebote);
    g.fillStyle = this.ctx.params.color || "#FFC400";
    g.beginPath();
    g.arc(W / 2, H / 2, r, 0, Math.PI * 2);
    g.fill();
    g.fillStyle = "#111111";
    g.font = `900 ${Math.round(90 * escala)}px "Segoe UI", sans-serif`;
    g.textAlign = "center";
    g.textBaseline = "middle";
    g.fillText(this.ctx.params.texto || "HOLA", W / 2, H / 2);
  },
  rapidos(t) { return t < 0.5 ? 4 : 0; },
  eventos() { return [{ t: 0.0, tipo: "aparece", fuerza: 2 }, { t: 0.5, tipo: "golpe", fuerza: 1 }]; },
  cajas(t) { return t < 0.05 ? [] : [{ x: 0.3, y: 0.4, w: 0.4, h: 0.2, tipo: "texto" }]; },
};
