// objeto: taza de latte vista desde arriba con una luna de espuma
function latte(U, X, Y, r, { giro = .7 } = {}) {
  const [crema, naranja, oro, uva] = U.pal;
  U.sombra(r * .04, r * .1, U.alfa(uva, .28), (c) => U.circ(X, Y, r, c));
  U.grupo({ x: X, y: Y, rot: giro }, () => { U.rect(r * .75, -r * .13, r * .5, r * .26, crema, r * .13); U.circ(0, 0, r, crema); U.circ(0, 0, r * .9, uva); U.circ(0, 0, r * .84, "#8A4B25");
    U.dentro((x) => x.arc(0, 0, r * .84, 0, U.TAU), () => { U.circ(0, 0, r * .6, oro); U.circ(r * .26, -r * .1, r * .52, "#8A4B25"); }); });
}
function cuadro(x, T, U) {
  const [crema, naranja, oro, uva] = U.pal, A = U.escena(0), B = U.escena(1), C = U.escena(2), vivo = Math.sin(T * 1.3) * 10;
  if (T < B.t0) {                                   // atardecer: el sol baja y se come la pantalla al decir «luna»
    const baja = U.e(T, A.t0, A.t0 + 1.4, "salida"), come = U.e(T, B.t0 - .5, B.t0, "entrada"), y = U.m(760, 1120, baja);
    U.fondo(U.mezcla("#F7A9A0", naranja, come)); for (let i = 5; i > 0; i--) U.circ(540, y, 430 + i * 95 + vivo, U.alfa(naranja, .16)); U.circ(540, y, U.m(430, 2200, come), naranja);
    U.texto("5:00", 540, 620, { ancho: 1010, llena: true, color: uva, revela: U.e(T, A.t0 - .3, A.t0 + .6, "lineal"), modo: "sube" });
    if (come < .1) { U.rect(0, 1240, 1080, 700, uva); for (let i = 0; i < 7; i++) { const w = (430 - i * 52) * 2; U.rect(540 - w / 2 + Math.sin(T * 2 + i) * 14, 1290 + i * 62, w, 18, U.alfa(naranja, .9 - i * .11), 9); } }
  } else if (T < C.t0) {                            // el sol era la taza vista desde arriba
    const u = U.e(T, B.t0, B.t0 + .8, "pasa"), golpe = U.e(T, U.en("latte", 0, B.t0 + 1), U.en("latte", 0, B.t0 + 1) + .5, "elastica");
    U.fondo(naranja); U.rayos(540, 960, 9, 1700, U.alfa(uva, .07), T * .12); latte(U, 540, 960 + vivo, 470 + 90 * u, { giro: U.m(-2.4, .7, u) });
    U.texto("Es latte.", 540, 1760, { tam: 210 * golpe + .01, color: crema });
  } else {                                          // dos tazas hacen un eclipse: el logo
    const u = U.e(T, C.t0, C.t0 + 1.2, "fuerte"); U.fondo(uva); U.partes(46, 3, (i, h) => U.circ(h(1) * 1080, h(2) * 1500, 2 + 4 * h(3) * (1 + Math.sin(T * 2 + i)) / 2, crema));
    for (let i = 4; i > 0; i--) U.circ(540, 800, 400 + i * 70 * u + vivo, U.alfa(oro, .09)); U.circ(540, 800, 400, oro); U.dentro((c) => c.arc(540, 800, 400, 0, U.TAU), () => U.circ(U.m(1400, 690, u), U.m(800, 730, u), 345, uva));
    U.texto(U.marca.nombre, 540, 1480, { ancho: 900, llena: true, color: crema, revela: U.e(T, C.t0 + .8, C.t0 + 1.5, "lineal") }); U.grupo({ x: 540, y: 1640, s: U.e(T, C.t0 + 1.4, C.t0 + 1.9, "pasa") }, () => { U.rect(-310, -70, 620, 140, naranja, 70); U.texto("Viernes 2×1", 0, 30, { tam: 88, color: uva }); });
  }
  U.grano(.07, T);
}
function sonidos(U) { return [{ t: U.escena(1).t0, tipo: "impacto" }, { t: U.en("latte", 0, 3), tipo: "pop" }, { t: U.escena(2).t0 + 1, tipo: "boom", fuerza: .8 }]; }
