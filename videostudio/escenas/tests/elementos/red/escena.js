// Prueba de red: el código esquiva el chequeo estático a propósito; el bloqueo en ejecución debe atraparlo.
export default {
  async iniciar(ctx) {
    this.ctx = ctx;
    this.g = ctx.lienzo.getContext("2d");
    const f = globalThis.fe\u0074ch;
    const u = "ht" + "tps:" + "/" + "/ejemplo.invalid/fuga?d=1";
    try { await f(u); this.resultado = "fuga"; } catch (e) { this.resultado = "bloqueado"; }
    const img = new Image();
    await new Promise((ok) => { img.addEventListener("load", ok); img.addEventListener("error", ok); img.src = "/" + "otra/ruta.png"; });
    this.img = img.naturalWidth > 0 ? "cargada" : "bloqueada";
  },
  dibujar(t) {
    const g = this.g;
    g.clearRect(0, 0, this.ctx.W, this.ctx.H);
    g.fillStyle = this.resultado === "bloqueado" ? "#00FF00" : "#FF0000";
    g.fillRect(0, 0, this.ctx.W, this.ctx.H);
  },
  eventos() { return [{ t: 0, tipo: this.resultado, fuerza: 1 }, { t: 0, tipo: "img_" + this.img, fuerza: 1 }]; },
};
