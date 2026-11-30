uniform float curva; // = 0.18
uniform float lineas; // = 0.35
uniform float aberracion; // = 0.006

vec4 efecto(vec2 uv) {
    vec2 c = uv * 2.0 - 1.0;
    c *= 1.0 + curva * dot(c, c) * 0.5;
    vec2 q = c * 0.5 + 0.5;
    if (q.x < 0.0 || q.x > 1.0 || q.y < 0.0 || q.y > 1.0) return vec4(0.0, 0.0, 0.0, 1.0);
    float ab = aberracion * (1.0 + 2.0 * golpe);
    vec3 col = vec3(getColor(q + vec2(ab, 0.0)).r, getColor(q).g, getColor(q - vec2(ab, 0.0)).b);
    float l = 0.5 + 0.5 * sin(q.y * resolucion.y * 3.14159);
    col *= 1.0 - lineas * (1.0 - l);
    return vec4(col, 1.0);
}
