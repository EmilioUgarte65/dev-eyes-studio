// Actor "grupo": no dibuja; los actores con `padre: <id>` heredan su transformación y opacidad.
export const tipo = "grupo";
export async function cargar() { return {}; }
export function limites(t, e) { const p = e.params; return { x: 0, y: 0, w: p.ancho || 0, h: p.alto || 0 }; }
export function dibujar() {}
