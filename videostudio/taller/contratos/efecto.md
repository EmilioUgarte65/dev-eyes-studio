## Contrato: efecto (motor glsl, `shader.glsl`)

```glsl
uniform float fuerza; // = 0.6          <- cada parámetro del manifest es un uniform (color -> vec3, enum/int -> int)
vec4 efecto(vec2 uv) {                  // uv 0..1, origen ABAJO-izquierda
    vec4 c = getColor(uv);              // el cuadro de entrada (fuera de 0..1 se recorta al borde)
    return vec4(c.rgb, 1.0);
}
```
- Variables: `tiempo` (s desde el inicio de la ventana), `progress` (0..1 de la ventana), `golpe` (1 en cada golpe
  y decae e^(−8·Δt)), `resolucion` (px), `ratio` (ancho/alto). Funciones: solo `getColor(uv)` lee la imagen.
- Prohibido: cualquier `#` (#define, #include...), `//!`, `sampler2D`/`texture*`/`texelFetch`, `HOOKED`, `while`,
  `do`; `for` solo con límites literales y ≤ 64 vueltas (≤ 256 anidados): `for (int i = 0; i < 12; i++)`, sin
  cambiar `i` dentro. Usa `const float PI = 3.14159265;`.
- Sin NaN: `max(x, 1e-4)` antes de dividir, `sqrt(max(x, 0.0))`, `pow(max(x, 0.0), k)`.
- Presupuesto: ≤ 12 ms extra por cuadro a 1080×1920 (pocos muestreos por píxel; desenfoques con 8-16 muestras).
- `plano` "post"; `zonas` {"respeta_caras": false} si el efecto es de pantalla completa (la app protege caras con
  sus zonas cuando el plan lo pide).
- Se usa en el plan como efecto de toma (`{"efecto": "usr.x@1.0.0", "fuerza": 0.8, "al_beat": true}`) o como
  ítem de `graficos` con `plano: "post"`. Los parámetros num son animables (kf / al_beat).
