## Contrato: fondo (motor glsl, `shader.glsl`)

```glsl
uniform vec3 color_a; // = vec3(0.16, 0.43, 0.98)
uniform vec3 color_b; // = vec3(0.07, 0.23, 0.69)
vec4 fondo(vec2 uv) {                   // uv 0..1, origen ABAJO-izquierda; NO hay imagen de entrada
    float r = length((uv - 0.5) * vec2(ratio, 1.0));
    vec3 c = mix(color_a, color_b, smoothstep(0.0, 0.9, r));
    return vec4(c, 1.0);                // opaco
}
```
- Variables: `tiempo`, `progress`, `golpe`, `resolucion`, `ratio` (como un efecto, pero sin getColor).
- Opaco (alfa 1). Colores de marca como parámetros `color` (en el shader `uniform vec3`).
- Movimiento lento y continuo (derivas, giros, partículas por hash); que respire en cada `golpe`. Nada de
  parpadeo: lo que cambia por cuadro cambia suave (parpadeo2 ≤ 20/255).
- Presupuesto ≤ 12 ms extra por cuadro a 1080×1920. Azar: `fract(sin(n * 127.1 + 311.7) * 43758.5453)`.
- `plano` "fondo". En el plan: ítem de `graficos` con `plano: "fondo"` (la app lo renderiza a una capa opaca).
- Mismas prohibiciones que un efecto GLSL.
