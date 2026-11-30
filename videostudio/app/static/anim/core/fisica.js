// Física 2D determinista sobre planck.js: paso fijo desde t=0 y HISTORIAL de poses por paso, así cualquier t
// (hacia adelante o hacia atrás) se responde leyendo el historial; solo se simula lo que falta, una vez.
import * as planck from "../vendor/planck.mjs";

const PX = 100; // px de escena por metro de planck

export class Fisica {
  /**
   * cfg = escena.fisica; cuerpos = [{id, p (params del comportamiento), t_in, t_out, pose0(t) → {x,y,rot,sx,sy},
   * caja: {w, h, cx, cy} (tamaño natural y centro de la caja respecto del pivote, en px sin escala)}]
   */
  constructor(cfg, cuerpos, W, H) {
    cfg = cfg || {};
    this.hz = cfg.hz || 120;
    this.dt = 1 / this.hz;
    this.cfg = cfg;
    this.W = W; this.H = H;
    this.cuerpos = cuerpos.slice().sort((a, b) => a.t_in - b.t_in || (a.id < b.id ? -1 : 1));
    this.reiniciar();
  }

  reiniciar() {
    const cfg = this.cfg;
    const g = cfg.gravedad ?? 2400;
    const gv = Array.isArray(g) ? g : [0, g];
    this.mundo = new planck.World({ gravity: planck.Vec2(gv[0] / PX, gv[1] / PX) });
    this.paso = 0;
    this.hist = new Map(); // id → {nace: paso, xs, ys, as}
    this.impactos = new Map(); // id → [[t, fuerza]]
    this.vivos = new Map(); // id → {body, c}
    const suelo = cfg.suelo === undefined ? this.H - 40 : cfg.suelo;
    const est = this.mundo.createBody();
    this.estatico = est;
    if (suelo !== null && suelo !== false) {
      est.createFixture(planck.Edge(planck.Vec2(-50 * this.W / PX, suelo / PX), planck.Vec2(51 * this.W / PX, suelo / PX)),
        { friction: cfg.friccion_suelo ?? 0.6, restitution: 0 }).setUserData("suelo");
    }
    if (cfg.paredes) {
      const alto = (suelo ?? this.H) / PX;
      for (const x of [0, this.W / PX]) {
        est.createFixture(planck.Edge(planck.Vec2(x, alto - 50 * this.H / PX), planck.Vec2(x, alto)), { friction: 0.2 }).setUserData("pared");
      }
    }
    this.mundo.on("begin-contact", (ct) => {
      const t = this.paso * this.dt;
      for (const f of [ct.getFixtureA(), ct.getFixtureB()]) {
        const id = f.getBody().getUserData();
        if (!id) continue;
        const v = f.getBody().getLinearVelocity();
        const fuerza = Math.hypot(v.x, v.y) * PX;
        if (fuerza < 60) continue;
        if (!this.impactos.has(id)) this.impactos.set(id, []);
        this.impactos.get(id).push([t, fuerza]);
      }
    });
    this.pendientes = this.cuerpos.slice();
  }

  _crear(c) {
    const p = c.p;
    const t0 = this.paso * this.dt;
    const pose = c.pose0(t0);
    const tipo = p.cuerpo === "estatico" ? "static" : p.cuerpo === "cinematico" ? "kinematic" : "dynamic";
    const rot = (pose.rot * Math.PI) / 180;
    const cx = c.caja.cx * pose.sx, cy = c.caja.cy * pose.sy;
    const centro = [pose.x + cx * Math.cos(rot) - cy * Math.sin(rot), pose.y + cx * Math.sin(rot) + cy * Math.cos(rot)];
    const body = this.mundo.createBody({
      type: tipo, position: planck.Vec2(centro[0] / PX, centro[1] / PX), angle: rot,
      fixedRotation: !!p.fijo_rot, bullet: !!p.bala, linearDamping: p.amortiguacion ?? 0, angularDamping: p.amortiguacion_giro ?? 0.05,
    });
    body.setUserData(c.id);
    const ec = p.escala_caja ?? 1;
    const w = Math.max(2, Math.abs(c.caja.w * pose.sx) * ec) / PX, h = Math.max(2, Math.abs(c.caja.h * pose.sy) * ec) / PX;
    const forma = p.forma === "circulo" ? planck.Circle(Math.min(w, h) / 2) : planck.Box(w / 2, h / 2);
    body.createFixture(forma, { density: p.densidad ?? 1, friction: p.friccion ?? 0.3, restitution: p.rebote ?? 0.4 });
    if (tipo === "dynamic") {
      const v = p.vel || [0, 0];
      body.setLinearVelocity(planck.Vec2(v[0] / PX, v[1] / PX));
      body.setAngularVelocity(((p.giro || 0) * Math.PI) / 180);
    }
    this.vivos.set(c.id, { body, c, off: [cx, cy] });
    this.hist.set(c.id, { nace: this.paso, xs: [], ys: [], as: [] });
  }

  _avanzarUno() {
    const t = this.paso * this.dt;
    while (this.pendientes.length && this.pendientes[0].t_in <= t + 1e-9) this._crear(this.pendientes.shift());
    for (const [id, v] of this.vivos) {
      if (v.c.t_out != null && t >= v.c.t_out) { this.mundo.destroyBody(v.body); this.vivos.delete(id); continue; }
      if (v.body.getType() === "kinematic") {
        const a = v.c.pose0(t), b = v.c.pose0(t + this.dt);
        v.body.setLinearVelocity(planck.Vec2((b.x - a.x) / PX / this.dt, (b.y - a.y) / PX / this.dt));
        v.body.setAngularVelocity((((b.rot - a.rot) * Math.PI) / 180) / this.dt);
      }
    }
    // registrar la pose del paso actual, luego avanzar
    for (const [id, v] of this.vivos) {
      const h = this.hist.get(id), pos = v.body.getPosition(), ang = v.body.getAngle();
      const co = Math.cos(ang), si = Math.sin(ang);
      h.xs.push(pos.x * PX - (v.off[0] * co - v.off[1] * si));
      h.ys.push(pos.y * PX - (v.off[0] * si + v.off[1] * co));
      h.as.push((ang * 180) / Math.PI);
    }
    this.mundo.step(this.dt, this.cfg.iter_vel ?? 8, this.cfg.iter_pos ?? 3);
    this.paso++;
  }

  /** Pose física del actor en t: {x, y, rot} o null si aún no nace / ya murió. */
  pose(id, t) {
    const objetivo = Math.floor(t * this.hz) + 2;
    let n = 0;
    while (this.paso < objetivo && n++ < 200000) this._avanzarUno();
    const h = this.hist.get(id);
    if (!h) return null;
    const f = t * this.hz - h.nace;
    if (f < 0) return null;
    const i = Math.floor(f), u = f - i;
    if (i >= h.xs.length - 1) {
      const k = h.xs.length - 1;
      return k < 0 ? null : { x: h.xs[k], y: h.ys[k], rot: h.as[k], muerto: true };
    }
    return { x: h.xs[i] + (h.xs[i + 1] - h.xs[i]) * u, y: h.ys[i] + (h.ys[i + 1] - h.ys[i]) * u, rot: h.as[i] + (h.as[i + 1] - h.as[i]) * u };
  }

  /** Impactos (contactos nuevos) del actor antes de t: [[t, fuerza_px_s]]. */
  impactosDe(id, t) {
    this.pose(id, t);
    return (this.impactos.get(id) || []).filter((x) => x[0] <= t);
  }
}
