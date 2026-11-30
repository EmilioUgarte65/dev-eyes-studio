// Prueba del modo dom: texto con contorno de CSS, animación CSS (la mueve el motor por t) y SVG.
export default {
  modo: "dom",
  async iniciar(ctx) { this.ctx = ctx; this.titulo = ctx.dom.querySelector("#titulo"); this.estrella = ctx.dom.querySelector("#estrella");
    this.titulo.textContent = ctx.params.texto || "HOLA"; },
  dibujar(t) { this.estrella.style.transform = `rotate(${t * 180}deg)`; },
  rapidos(t) { return t > 0.8 ? 3 : 0; },
  cajas(t) { return [{ x: 90 / 1080, y: 800 / 1920, w: 900 / 1080, h: 160 / 1920, tipo: "texto" }]; },
};
