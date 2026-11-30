# Motor de escenas HTML/three.js (guía para autores de elementos)

Este motor dibuja los **gráficos animados** de VideoStudio: títulos que entran de golpe, tipografía cinética,
karaoke, gráficas, maquetas de teléfono, partículas, objetos 3D, logos que aterrizan… Todo lo que sea un elemento
del Taller con `"motor": "html"`.

Tú (la IA o una persona) escribes un archivo `escena.js`. El motor lo abre en Edge sin ventana, le pide un cuadro
por cada instante `t` y guarda el resultado como una **capa transparente** que el compositor pone encima del video.

- Código: `videostudio/escenas/` (paquete S1). Pruebas: `videostudio/escenas/tests/`.
- Ejemplos listos para copiar: `videostudio/escenas/ejemplos/titulo_golpe/` (completo) y `.../demo_circulo/` (mínimo).
- Biblioteca semilla hecha con este contrato: `assets/plugins/de.*` (S3).

---

## 1. La carpeta de un elemento

```
mi_elemento/
  manifest.json      id, versión, parámetros (lo valida el Taller, formato defx/2)
  escena.js          OBLIGATORIO: módulo ES con export default { iniciar, dibujar, ... }
  escena.html        opcional: marcado HTML/SVG/CSS (sobre todo para el modo "dom")
  util.js            opcional: más módulos tuyos (import "./util.js")
  logo.svg, fondo.png, letra.ttf, modelo.glb   opcional: archivos propios
```

Solo se sirven archivos de esa carpeta, las imágenes que lleguen como parámetro y three.js. Nada más.

## 2. El contrato

```js
export default {
  async iniciar(ctx) {},   // una vez: prepara todo (cargar imágenes, medir texto, crear la escena 3D)
  dibujar(t) {},           // cada cuadro: dibuja el instante t (segundos desde que empieza el elemento)
  rapidos(t) { return 0 }, // opcional: cuántos subcuadros de desenfoque de movimiento quieres en t (0 o 2..8)
  eventos() { return [] }, // opcional: momentos importantes [{t, tipo, fuerza, caja?}] para sonido y luz
  cajas(t) { return [] },  // opcional: dónde hay texto/logo/gráfico en t [{x, y, w, h, tipo}] (0..1)
};
```

**La regla de oro: `dibujar(t)` es una función pura de `t`.** Con el mismo `t` dibuja exactamente lo mismo, sin
importar qué cuadro se dibujó antes. El motor puede pedir los cuadros en cualquier orden, en dos navegadores a la
vez, o el mismo `t` dos veces (y exige bytes idénticos). Por eso:

- calcula la posición de todo **a partir de `t`** (curvas, `ctx.tramo`, `ctx.ease`), nunca sumando «un poquito por
  cuadro»;
- borra el lienzo al empezar cada `dibujar` (`clearRect`, o `renderer.render` que ya limpia);
- lo aleatorio se decide en `iniciar` con `ctx.azar(semilla)` o se calcula con `ctx.hash(i)`;
- no uses relojes, temporizadores ni `requestAnimationFrame` (el motor los congela).

`eventos()` se llama una vez, después de `iniciar`, sin dibujar. `t` en segundos locales; `tipo` corto
(`golpe`, `aparece`, `whoosh`, `moneda`, `pop`…); `fuerza` 1 a 3; `caja` opcional `[x, y, w, h]` normalizada.
El bus de sonido (M) y la luz (N) los usan para poner un golpe grave o un destello justo ahí.

`cajas(t)` dice dónde está lo importante para que el compositor no ponga subtítulos encima, evite las caras y el
crítico revise que nada se salga del área segura. Coordenadas normalizadas a la salida (0..1), `tipo` =
`texto | logo | grafico`.

`rapidos(t)`: cuando algo se mueve muy rápido (un golpe, un whip, una moneda que cae) pide 4–6 subcuadros. El motor
dibuja esos instantes alrededor de `t` (obturador de 0.8 cuadro, como la entrevista final) y los promedia. Devuelve
0 cuando no hay movimiento rápido: cada subcuadro cuesta un cuadro completo.

## 3. Lo que recibe `ctx`

| Campo | Qué es |
|---|---|
| `ctx.lienzo` | `<canvas>` donde dibujas (2D o WebGL, tú eliges con `getContext`). Ya trae supermuestreo |
| `ctx.W`, `ctx.H` | tamaño del lienzo en píxeles (= salida × supermuestreo, p. ej. 2160×3840 para 1080×1920) |
| `ctx.escala`, `ctx.px(v)` | convierte «px@1080» a píxeles del lienzo: `ctx.px(96)` = 96 px en un video de lado corto 1080 |
| `ctx.salida` | `[ancho, alto]` reales del video (sin supermuestreo) |
| `ctx.fps`, `ctx.dur` | cuadros por segundo y duración total del elemento (s) |
| `ctx.params` | los parámetros del plan (textos, colores, listas…) **como datos** |
| `ctx.recursos` | URLs locales: `ctx.recursos["logo.svg"]` (archivo tuyo) o `ctx.recursos.logo` (parámetro `imagen`) |
| `ctx.THREE` | three.js (r186) ya cargado |
| `ctx.renderer3d(op)` | crea un `THREE.WebGLRenderer` bien configurado (transparente, sin antialias porque ya hay supermuestreo, sRGB) |
| `ctx.capa()` | otro `<canvas>` del mismo tamaño, encima del anterior (p. ej. 3D abajo y texto 2D arriba) |
| `ctx.cargarImagen(url)` | `await` → imagen lista para `drawImage` o textura |
| `ctx.cargarFuente(familia, url)` | `await` → tipografía `.ttf/.otf/.woff2` de tu carpeta lista para usar |
| `ctx.svgImagen(texto)` | `await` → un SVG (texto) convertido en imagen |
| `ctx.azar(s)` | generador aleatorio sembrado: `const r = ctx.azar(1); r()` → siempre la misma serie |
| `ctx.hash(i, j…)` | número estable en [0, 1) para unos índices (partícula `i`) |
| `ctx.ruido(x, s)` | ruido suave en [-1, 1] (temblor de cámara a mano, flotar) |
| `ctx.ease` | curvas: `lineal, entrada, salida, suave, salidaExpo, salidaBack` (pasa de largo), `entradaBack`, `salidaElastica`, `rebote` |
| `ctx.resorte(t, {frecuencia, amortiguacion})` | 0→1 con rebote físico (ideal para «pop») |
| `ctx.tramo(t, t0, t1)` | 0 antes de `t0`, 1 después de `t1`, lineal en medio |
| `ctx.mezcla(a, b, k)`, `ctx.limitar(x, a, b)`, `ctx.rgba(hex, a)` | ayudas comunes |
| `ctx.dom` | `<div>` con el contenido de `escena.html` (modo dom) |
| `ctx.ancho_css`, `ctx.alto_css` | tamaño de la página en px CSS (lado corto = 1080) |
| `ctx.vista_previa`, `ctx.semilla`, `ctx.modo`, `ctx.supermuestreo` | por si quieres simplificar en vista previa |

`Math.random()` también está sembrado: en `iniciar` da siempre la misma serie, y en `dibujar(t)` se vuelve a
sembrar con `t` (cambia de cuadro a cuadro pero es reproducible). Para que algo **no** parpadee usa `ctx.hash(i)`.

**Unidades.** Piensa en «px@1080»: un título de 150 px en un video vertical 1080×1920 es `ctx.px(150)`. Así el
mismo código sale igual en 1080×1920, 720×1280 o vista previa 540×960. Para posiciones usa fracciones de
`ctx.W`/`ctx.H`. Las cajas y los eventos van normalizados (0..1).

## 4. Ejemplo completo (copia y adapta)

Es `videostudio/escenas/ejemplos/titulo_golpe/escena.js`: entra grande, aterriza con rebote, contorno grueso,
sombra sólida, relleno degradado, respira mientras está, sale encogiéndose; pide desenfoque solo al moverse rápido;
avisa del golpe para el sonido; dice dónde está el texto.

```js
export default {
  async iniciar(ctx) {
    this.ctx = ctx;
    this.g = ctx.lienzo.getContext("2d");
    const p = ctx.params;
    this.texto = String(p.texto || "¡HOLA!").toUpperCase();
    this.y = ctx.limitar(Number(p.y ?? 0.42), 0.1, 0.9) * ctx.H;
    let tam = ctx.px(Number(p.tamano || 150));                       // px@1080 -> lienzo
    this.g.font = `900 ${tam}px "Segoe UI Black", "Segoe UI", sans-serif`;
    const ancho = this.g.measureText(this.texto).width;
    if (ancho > ctx.W * 0.88) tam *= (ctx.W * 0.88) / ancho;          // que siempre quepa
    this.tam = tam;
    this.fuente = `900 ${tam}px "Segoe UI Black", "Segoe UI", sans-serif`;
    this.g.font = this.fuente;
    this.anchoTexto = this.g.measureText(this.texto).width;
    this.entra = 0.32;
    this.sale = Math.max(this.entra + 0.3, ctx.dur - 0.25);
  },
  pose(t) {                                                           // pura: depende solo de t
    const c = this.ctx;
    if (t < this.entra) {
      const k = c.ease.salidaBack(c.tramo(t, 0, this.entra));
      return { s: c.mezcla(2.6, 1, k), rot: c.mezcla(-0.12, 0, k), a: c.tramo(t, 0, 0.08) };
    }
    if (t < this.sale) return { s: 1 + Math.sin((t - this.entra) * 2.4) * 0.012, rot: 0, a: 1 };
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
    g.translate(c.W / 2, this.y); g.rotate(rot); g.scale(s, s);
    g.font = this.fuente; g.textAlign = "center"; g.textBaseline = "middle"; g.lineJoin = "round";
    const contorno = this.tam * 0.22;
    g.fillStyle = g.strokeStyle = c.params.sombra || "#06123a";       // sombra sólida
    g.lineWidth = contorno;
    g.strokeText(this.texto, 0, this.tam * 0.075);
    g.fillText(this.texto, 0, this.tam * 0.075);
    g.strokeStyle = c.params.contorno || "#0b1f4d";                   // contorno grueso
    g.strokeText(this.texto, 0, 0);
    const gr = g.createLinearGradient(0, -this.tam / 2, 0, this.tam / 2);
    gr.addColorStop(0, "#fff27a"); gr.addColorStop(0.45, c.params.color || "#ffd52e"); gr.addColorStop(1, "#ff8a12");
    g.fillStyle = gr;
    g.fillText(this.texto, 0, 0);
    g.restore();
  },
  rapidos(t) { return t < this.entra * 0.6 ? 8 : t < this.entra ? 5 : t > this.sale ? 3 : 0; },
  eventos() { return [{ t: 0, tipo: "whoosh", fuerza: 2 }, { t: this.entra, tipo: "golpe", fuerza: 3, caja: this.caja() }]; },
  caja() {
    const c = this.ctx, w = (this.anchoTexto + this.tam * 0.3) / c.W, h = (this.tam * 1.3) / c.H;
    return [0.5 - w / 2, this.y / c.H - h / 2, w, h];
  },
  cajas(t) {
    if (this.pose(t).a <= 0.05) return [];
    const [x, y, w, h] = this.caja();
    return [{ x, y, w, h, tipo: "texto" }];
  },
};
```

Pruébalo: `python -m videostudio.escenas render videostudio/escenas/ejemplos/titulo_golpe --salida tmp/golpe
--dur 2.2 --params "{\"texto\": \"¿YA VISTE LO NUEVO?\"}" --png 0,10,20,40`.

### 3D con three.js (lo mínimo)

```js
export default {
  async iniciar(ctx) {
    const T = ctx.THREE;
    this.r = ctx.renderer3d();                         // transparente y del tamaño correcto
    this.escena = new T.Scene();
    this.cam = new T.PerspectiveCamera(35, ctx.W / ctx.H, 0.1, 100);
    this.cam.position.set(0, 0, 8);
    this.escena.add(new T.AmbientLight(0xffffff, 0.6));
    const luz = new T.DirectionalLight(0xffffff, 2); luz.position.set(2, 3, 4); this.escena.add(luz);
    this.moneda = new T.Mesh(new T.CylinderGeometry(1, 1, 0.18, 64), new T.MeshStandardMaterial({ color: "#ffc72c", metalness: 0.8, roughness: 0.3 }));
    this.escena.add(this.moneda);
  },
  dibujar(t) {
    this.moneda.rotation.set(Math.PI / 2, 0, t * 6);  // posición calculada desde t
    this.r.render(this.escena, this.cam);
  },
  rapidos(t) { return 4; },
};
```

Modelos `.glb` de tu carpeta: `import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";` y
`await new GLTFLoader().loadAsync(ctx.recursos["modelo.glb"])` en `iniciar`. Si quieres texto 2D encima del 3D,
pide otra capa: `const g = ctx.capa().getContext("2d")`.

### Modo dom (HTML + CSS + SVG)

Para cosas que salen mejor con CSS (texto con `-webkit-text-stroke` y `paint-order`, `filter: drop-shadow`,
degradados recortados al texto, maquetas de teléfono o notificaciones con mucho diseño) declara `modo: "dom"` en
`manifest.json` (o `export default { modo: "dom", ... }`), pon el marcado en `escena.html` y en `dibujar(t)` solo
cambia estilos: `this.el.style.transform = ...`, `textContent`, `style.opacity`.

- La página mide **1080 px CSS de lado corto** (1080×1920 en vertical): escribe tu CSS en esos px.
- Las animaciones y transiciones CSS (`@keyframes`) **sí** se pueden usar: el motor las pausa y las coloca en `t`
  en cada cuadro, así salen deterministas.
- El modo dom es **más lento** (el motor captura la pantalla en cada cuadro, ~1 c/s en la PC cargada contra 7–15
  c/s del lienzo). Úsalo para títulos y tarjetas; para partículas, 3D o elementos largos usa el lienzo.
- El `ctx.lienzo` también existe en modo dom (queda debajo del HTML; `ctx.capa()` queda encima).

## 5. Hacer y no hacer

**Hacer**
- Anticipación, pasarse de largo y asentarse (`ease.salidaBack`, `resorte`): lo que entra «de golpe» se ve caro.
- Contornos gruesos (`lineJoin = "round"`), sombras sólidas o suaves, degradados: legibilidad sobre cualquier fondo.
- Que nada quede congelado: un respiro de 1–2 % de escala o un brillo que pasa.
- Que todo quepa: mide el texto y achica la letra si no entra en el 88 % del ancho; respeta el área segura.
- Desenfoque solo cuando algo va rápido (`rapidos`), y eventos en los momentos que deben sonar.
- Usar los colores y textos de `ctx.params`, nunca escribirlos fijos en el código.

**No hacer** (el chequeo estático lo rechaza o el motor lo bloquea)
- Red: `fetch`, `XMLHttpRequest`, `WebSocket`, `EventSource`, `sendBeacon`, URLs `http(s)://…` o `//…`.
- Código dinámico: `eval`, `Function`, `import()`, `setTimeout("texto")`, `.constructor`.
- HTML crudo: `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write`, `DOMParser` (usa `textContent` y
  `createElement`; los textos del video llegan como **datos**).
- Almacenamiento e identidad: `document.cookie`, `localStorage`, `indexedDB`, `navigator`, `location`.
- Ventanas e hilos: `open(`, `postMessage`, `Worker`, `window[...]`, `parent`, `top`.
- En `escena.html`: `<script>`, `on...=`, `<iframe>`, `<link>`, `<video>`, `@import`.
- Cambiar el tamaño de `ctx.lienzo`, usar `requestAnimationFrame` o relojes para animar, acumular estado entre
  cuadros, `Math.random()` en `dibujar` para algo que no debe parpadear.

## 6. Rendimiento

Medido el 9-nov-2026 en la PC del proyecto (i5-12450H, RTX 3050 Laptop) **con la CPU al ~95 % por otros procesos**
(en una PC libre sale más rápido). 1080×1920, supermuestreo 2×, 3 s (90 cuadros), tiempo total incluido el
arranque de Edge (~4 s):

| Escena | GPU (ANGLE D3D11, RTX 3050) | SwiftShader (CPU) | dibujo por cuadro GPU / SwiftShader | FFV1 `bgra` |
|---|---|---|---|---|
| Sencilla 2D (círculo + texto) | **7.3–11.0 c/s** (9.0 con 2 navegadores); bucle sin arranque **12–27 c/s** | 5.3 c/s | 10 ms / 75 ms | 2.0 MB/s |
| three.js (cubo + luz + desenfoque 6×) | **7.6 c/s** | 1.5 c/s | 12 ms / 342 ms | 2.4 MB/s |
| Cuadro lleno (degradado + 400 partículas + texto) | 3.1 c/s (3.9 con 2) | 1.8 c/s | 18 ms / 217 ms | 14.6 MB/s |
| Título de golpe (`ejemplos/titulo_golpe`, 2.2 s, subcuadros 3–8) | 5.1 c/s; bucle 10.2 c/s | — | 14 ms (p95 333 ms en los cuadros con 8 subcuadros) | — |
| Modo dom (texto CSS + SVG, 540×960) | ~1 c/s | — | captura de pantalla | 0.6 MB/s |

Decisiones con esas medidas:
- **GPU por defecto** (`gpu="auto"` → GPU; `DEVEYES_ESCENAS_GPU=swiftshader` para forzar CPU). Si WebGL falla por GPU,
  `auto` repite solo por SwiftShader. Edge elige la RTX 3050 (renderer «ANGLE (NVIDIA … Direct3D11)»).
- **La subida de cuadros va comprimida** (deflate del navegador) y **solo la caja con contenido** (mosaico de 16 px
  calculado en la GPU): la subida HTTP local cruda daba 10–30 MB/s en esta PC (≈ 2 c/s a 1080×1920); recortada y
  comprimida, un cuadro típico de título pesa ~20 KB.
- **FFV1** nivel 3, rango, 16 rebanadas: codifica a ~18 c/s un cuadro lleno 1080×1920 (con 4 rebanadas eran 8 c/s,
  mismo tamaño).
- **1 navegador** hasta 8 s de escena; **2** desde 240 cuadros (`DEVEYES_ESCENAS_JOBS` manda; tope 2). El modo dom
  siempre usa 1.
- Cerrar Edge «con educación» tardaba hasta 24 s con la PC cargada: el motor lo termina de golpe (~0.5 s) y borra el
  perfil temporal en segundo plano.

Consejos para que tu elemento sea rápido:
- Lo caro va en `iniciar` (medir texto, crear geometrías, rasterizar un SVG a imagen y reutilizarla).
- Dibuja solo lo que se ve: un título ocupa poco y la capa sale ligera; un fondo de pantalla completa pesa 7×.
- Pide subcuadros solo en los tramos rápidos.
- En vista previa (`ctx.vista_previa`) puedes bajar partículas o calidad.
- 3D: geometrías simples, pocas luces, sin sombras dinámicas salvo que hagan falta.

## 7. Seguridad (por qué no hace falta confiar en el código)

1. **Chequeo estático** (`escenas.validar_elemento(carpeta)`, `videostudio/escenas/seguridad.py`): lo de §5.
2. **Servidor** solo en `127.0.0.1` (puerto 8771 o uno libre; nunca 8765): sirve la carpeta del elemento, los
   recursos declarados y three.js de `app/static/anim/vendor/three` (sin editarlo).
3. **Playwright** aborta toda petición fuera de `/elemento/<id>/` y `/vendor/three/` y la anota en el registro.
4. **CSP** en cada respuesta: `default-src 'none'; script-src 'self' (+ hash del import map); img-src 'self' data:
   blob:; style-src 'self' 'unsafe-inline'; font-src 'self'; connect-src <solo la ruta de salida con su token>`.
5. En la página, `fetch`/`XMLHttpRequest`/`WebSocket`/`Worker`/`open` quedan reemplazados por versiones que anotan
   y fallan; perfil temporal propio, sin descargas, sin service workers, sin ventanas emergentes.

Comprobado en `tests/test_render.py`: un elemento que esquiva el chequeo estático (`globalThis.fetch`) intenta
salir a internet y pedir otra ruta del servidor; ambos fallan y quedan en `registro`/`bloqueados` de la capa.

## 8. Para el código Python (N, S2, S3, P)

```python
from videostudio import escenas
escenas.disponible()                                  # Edge + Playwright presentes
escenas.validar_elemento(carpeta) -> list[str]
man = escenas.render(carpeta, params, W=1080, H=1920, fps=30, dur=2.2, salida="cache/escenas/<clave>",
                     supermuestreo=2, desde=0.0, hasta=None, vista_previa=False, gpu="auto", base_dir=proyecto,
                     progreso=lambda f: ...)
escenas.eventos(carpeta, params, W=1080, H=1920, dur=2.2) -> [{t, tipo, fuerza, caja?}]
from videostudio.escenas import capa
capa.leer_cuadro(man, n) -> np.float32 H×W×4 RGB premultiplicado ; capa.iterar(man) ; capa.cargar(ruta_json)
```

`render` devuelve el manifiesto `deveyes-capa/1` (también escrito en `<salida>/capa.json` junto a `capa.mkv`):
`formato, id, archivo, codec "ffv1", pix_fmt "bgra", alfa "recto", W, H, fps, n, t0, dur, cajas [{n0, n1, x, y, w,
h, tipo}], eventos, huella` + extras `ruta, dur_elemento, modo, supermuestreo, gpu, medidas, registro, bloqueados`.
El cuadro `n` corresponde a `t = t0 + n/fps` (t local del elemento). Si `huella` coincide, `render` reutiliza la
capa sin abrir el navegador (`"reusado": true`). Ventana: `desde`/`hasta` dibujan solo una parte, pero el elemento
siempre ve `ctx.dur` completo. Vista previa: `vista_previa=True` = supermuestreo 1× y sin subcuadros.

Línea de comandos: `python -m videostudio.escenas validar|render|eventos …` (`--help`).
