// Título que entra de golpe (slam): grande -> tamaño final con rebote, contorno grueso, sombra sólida y relleno
// degradado; desenfoque de movimiento en la entrada y en la salida. Ejemplo completo de docs/escenas.md.
export default {
  async iniciar(ctx) {
    this.ctx = ctx;
    this.g = ctx.lienzo.getContext("2d");
    const p = ctx.params;
    this.texto = String(p.texto || "¡HOLA!").toUpperCase();
    this.y = ctx.limitar(Number(p.y ?? 0.42), 0.1, 0.9) * ctx.H;
    // tamaño en px@1080 -> px del lienzo; se achica si el texto no cabe en el 88 % del ancho
    let tam = ctx.px(Number(p.tamano || 150));
    this.g.font = `900 ${tam}px "Segoe UI Black", "Segoe UI", sans-serif`;
    const ancho = this.g.measureText(this.texto).width;
    if (ancho > ctx.W * 0.88) tam *= (ctx.W * 0.88) / ancho;
    this.tam = tam;
    this.fuente = `900 ${tam}px "Segoe UI Black", "Segoe UI", sans-serif`;
    this.g.font = this.fuente;
    this.anchoTexto = this.g.measureText(this.texto).width;
    this.entra = 0.32;                                  // s hasta el golpe
    this.sale = Math.max(this.entra + 0.3, ctx.dur - 0.25);
  },

  // escala, giro y opacidad en t (función pura: no guarda nada entre cuadros)
  pose(t) {
    const c = this.ctx;
    if (t < this.entra) {
      const k = c.ease.salidaBack(c.tramo(t, 0, this.entra));
      return { s: c.mezcla(2.6, 1, k), rot: c.mezcla(-0.12, 0, k), a: c.tramo(t, 0, 0.08) };
    }
    if (t < this.sale) {
      const flota = Math.sin((t - this.entra) * 2.4) * 0.012;       // respira un poco: nunca queda congelado
      return { s: 1 + flota, rot: 0, a: 1 };
    }
    const k = c.ease.entrada(c.tramo(t, this.sale, c.dur));
    return { s: c.mezcla(1, 0.6, k), rot: 0, a: 1 - k };
  },

  dibujar(t) {
    const c = this.ctx, g = this.g;
    g.clearRect(0, 0, c.W, c.H);
    const { s, rot, a } = this.pose(t);
    if (a <= 0) return;
    g.save();
    g.globalAlpha = a;
    g.translate(c.W / 2, this.y);
    g.rotate(rot);
    g.scale(s, s);
    g.font = this.fuente;
    g.textAlign = "center";
    g.textBaseline = "middle";
    g.lineJoin = "round";
    const contorno = this.tam * 0.22;
    // sombra sólida (como el título de la entrevista): el contorno desplazado hacia abajo
    g.fillStyle = g.strokeStyle = c.params.sombra || "#06123a";
    g.lineWidth = contorno;
    g.strokeText(this.texto, 0, this.tam * 0.075);
    g.fillText(this.texto, 0, this.tam * 0.075);
    // contorno grueso y relleno degradado encima
    g.strokeStyle = c.params.contorno || "#0b1f4d";
    g.strokeText(this.texto, 0, 0);
    const gr = g.createLinearGradient(0, -this.tam / 2, 0, this.tam / 2);
    gr.addColorStop(0, "#fff27a");
    gr.addColorStop(0.45, c.params.color || "#ffd52e");
    gr.addColorStop(1, "#ff8a12");
    g.fillStyle = gr;
    g.fillText(this.texto, 0, 0);
    g.restore();
  },

  // subcuadros de desenfoque solo cuando algo se mueve rápido
  rapidos(t) { return t < this.entra * 0.6 ? 8 : t < this.entra ? 5 : t > this.sale ? 3 : 0; },

  // sin dibujar: para el bus de sonido y la luz
  eventos() {
    return [{ t: 0, tipo: "whoosh", fuerza: 2 }, { t: this.entra, tipo: "golpe", fuerza: 3,
      caja: this.caja() }];
  },

  caja() {
    const c = this.ctx, w = (this.anchoTexto + this.tam * 0.3) / c.W, h = (this.tam * 1.3) / c.H;
    return [0.5 - w / 2, this.y / c.H - h / 2, w, h];
  },

  // dónde está el texto (normalizado a la salida), para que nada se le encime y el crítico lo revise
  cajas(t) {
    if (this.pose(t).a <= 0.05) return [];
    const [x, y, w, h] = this.caja();
    return [{ x, y, w, h, tipo: "texto" }];
  },
};
