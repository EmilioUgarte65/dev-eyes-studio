// Escena que cubre todo el cuadro (fondo degradado + 400 partículas + texto): peor caso de tamaño de capa.
export default {
  async iniciar(ctx) {
    this.ctx = ctx; this.g = ctx.lienzo.getContext("2d");
    const a = ctx.azar(7);
    this.p = Array.from({ length: 400 }, () => [a(), a(), a() * 2 - 1, 4 + a() * 18]);
  },
  dibujar(t) {
    const { W, H, escala } = this.ctx, g = this.g;
    const gr = g.createLinearGradient(0, 0, W, H);
    gr.addColorStop(0, "#1b3a8a"); gr.addColorStop(1, "#ff8a12");
    g.fillStyle = gr; g.fillRect(0, 0, W, H);
    g.fillStyle = "rgba(255, 255, 255, 0.8)";
    for (const [x, y, v, r] of this.p) {
      g.beginPath(); g.arc(((x + t * v * 0.2) % 1 + 1) % 1 * W, ((y + t * 0.15) % 1) * H, r * escala, 0, Math.PI * 2); g.fill();
    }
    g.font = `900 ${Math.round(140 * escala)}px "Segoe UI", sans-serif`;
    g.textAlign = "center"; g.fillStyle = "#ffffff";
    g.fillText("HOLA", W / 2, H / 2);
  },
};
