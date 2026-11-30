## Contrato: transición (motor glsl, `shader.glsl`, formato gl-transitions)

```glsl
uniform float suave; // = 0.1
vec4 transition(vec2 uv) {              // uv 0..1, origen ABAJO-izquierda
    return mix(getFromColor(uv), getToColor(uv), smoothstep(progress - suave, progress + suave, uv.x));
}
```
- Variables: `progress` (0 = toma A completa, 1 = toma B completa), `ratio`. La prueba exige que con progress=0 se
  vea A (inicio_vs_A ≤ 12/255) y con progress=1 se vea B (fin_vs_B ≤ 12/255).
- Mismas prohibiciones que un efecto GLSL (sin `#`, sin texturas extra, `for` literal ≤ 64).
- `duracion_sugerida` 0.3-0.8 s. En el plan: `"transicion": {"tipo": "usr.x@1.0.0?suave=0.2", "dur": 0.5}`.
- Desenfoque igual a la velocidad en barridos rápidos (6-12 muestras a lo largo del movimiento).
