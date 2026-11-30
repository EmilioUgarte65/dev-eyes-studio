function azar(n) { const x = Math.sin(n * 12.9898) * 43758.5453; return x - Math.floor(x); }
function dibujar(ctx, t, p, info) {
  const px = Math.max(2, Math.round(6 * info.escala));
  ctx.fillStyle = p.color;
  for (let i = 0; i < p.cantidad; i++) {
    const fase = (t * 1.3 + azar(i + 1)) % 1;
    const vida = Math.sin(fase * Math.PI) * (0.6 + 0.4 * info.golpe);
    const x = Math.floor(azar(i * 7 + Math.floor(t * 1.3 + azar(i + 1))) * info.W);
    const y = Math.floor(azar(i * 13 + 3 + Math.floor(t * 1.3 + azar(i + 1))) * info.H * 0.8);
    const r = Math.round(vida * 3);
    ctx.globalAlpha = Math.max(0, vida);
    ctx.fillRect(x - px / 2, y - px / 2 - r * px, px, px * (2 * r + 1));
    ctx.fillRect(x - px / 2 - r * px, y - px / 2, px * (2 * r + 1), px);
  }
}
