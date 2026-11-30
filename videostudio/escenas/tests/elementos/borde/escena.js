// Prueba de alfa: bordes de cobertura parcial (exactos con supermuestreo 2×) y una zona semitransparente.
export default {
  async iniciar(ctx) { this.ctx = ctx; this.g = ctx.lienzo.getContext("2d"); },
  dibujar(t) {
    const g = this.g, s = this.ctx.supermuestreo;
    g.clearRect(0, 0, this.ctx.W, this.ctx.H);
    g.fillStyle = "#FF0000";
    g.fillRect(10 * s, 10 * s, 10 * s + 1, 10 * s + 1);     // la columna/fila 20 de salida queda cubierta a la mitad
    g.fillStyle = "rgba(0, 0, 255, 0.5)";
    g.fillRect(40 * s, 40 * s, 20 * s, 20 * s);             // azul al 50 %
  },
  cajas(t) { return [{ x: 10 / 64, y: 10 / 64, w: 11 / 64, h: 11 / 64, tipo: "grafico" }]; },
};
