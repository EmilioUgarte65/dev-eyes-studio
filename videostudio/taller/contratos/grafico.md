## Contrato: gráfico (motor html, `escena.js` módulo ES; `escena.html` opcional)

```js
export default {
  async iniciar(ctx) {},  // ctx = {W, H, fps, dur, escala, params, recursos: {nombre: url_local}, semilla, lienzo, THREE}
  dibujar(t) {},          // función PURA de t (s locales): limpia y dibuja el cuadro completo sobre transparente
  rapidos(t) { return 0 },// subcuadros de desenfoque de movimiento que pide en t (0 = ninguno; 2..8)
  eventos() { return [] },// [{t, tipo, fuerza, caja?: [x, y, w, h]}] sin dibujar: sonidos y luz
  cajas(t) { return [] }  // [{x, y, w, h, tipo: "texto"|"logo"|"grafico"}] normalizadas: lo que ocupa en t
}
```
- `ctx.lienzo` es el canvas (2D o WebGL con `ctx.THREE`). Mide relativo a W y H (px@1080 × min(W,H)/1080).
- Prohibido (chequeo estático + bloqueo de red en ejecución): fetch, XMLHttpRequest, WebSocket, EventSource,
  import(), importScripts, eval, Function, innerHTML, outerHTML, insertAdjacentHTML, document.cookie,
  localStorage, indexedDB, navigator, location, open(, postMessage, Worker, setTimeout/setInterval,
  requestAnimationFrame, Date/performance.now y URLs absolutas. Recursos solo de esta carpeta (`ctx.recursos`).
- Textos visibles = parámetros `texto`/`lista_texto`, dibujados con fillText (nunca innerHTML).
- Cada golpe visible emite un evento (`aparece`, `aterriza`, `moneda`...) en su cuadro exacto y el manifest declara
  `eventos_sonido` ({"en": "evento"} usa los de eventos()).
- Zonas: todo lo importante dentro del área segura (9:16: libre el 14 % de arriba y el 30 % de abajo para texto en
  Reels; la prueba mide fuera_zona_segura_pct); `zonas.respeta_caras` true si no debe tapar caras.
- Alfa limpio: fuera de la figura alfa 0 de verdad; sin halos (combina premultiplicado).
- Presupuesto ≤ 60 ms por cuadro a 1080×1920 (render a 2× dentro de la página).
