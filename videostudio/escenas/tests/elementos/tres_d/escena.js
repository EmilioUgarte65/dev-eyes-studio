// Prueba 3D: cubo de three.js con luz, giro rápido (desenfoque de movimiento por subcuadros), cajas y eventos.
export default {
  async iniciar(ctx) {
    const T = ctx.THREE;
    this.ctx = ctx;
    this.r = ctx.renderer3d();
    this.escena = new T.Scene();
    this.cam = new T.PerspectiveCamera(35, ctx.W / ctx.H, 0.1, 100);
    this.cam.position.set(0, 0, 6);
    this.escena.add(new T.AmbientLight(0xffffff, 0.6));
    const luz = new T.DirectionalLight(0xffffff, 2.0);
    luz.position.set(2, 3, 4);
    this.escena.add(luz);
    this.cubo = new T.Mesh(new T.BoxGeometry(1.6, 1.6, 1.6), new T.MeshStandardMaterial({ color: ctx.params.color || "#ffc400", roughness: 0.4 }));
    this.escena.add(this.cubo);
    this.chispas = [];
    for (let i = 0; i < 40; i++) this.chispas.push([Math.random() * 2 - 1, Math.random() * 2 - 1]);  // azar sembrado
  },
  giro(t) { return t < 0.5 ? t * t * 12 : 3 + (t - 0.5) * 0.5; },
  dibujar(t) {
    this.cubo.rotation.set(0.5, this.giro(t), 0.2);
    this.cubo.position.x = t < 0.5 ? -2 + 4 * t : 0;
    this.r.render(this.escena, this.cam);
  },
  rapidos(t) { return t < 0.5 ? 6 : 0; },
  eventos() { return [{ t: 0.5, tipo: "golpe", fuerza: 3, caja: [0.3, 0.4, 0.4, 0.2] }]; },
  cajas(t) { return t >= 0.5 ? [{ x: 0.25, y: 0.35, w: 0.5, h: 0.3, tipo: "logo" }] : []; },
};
