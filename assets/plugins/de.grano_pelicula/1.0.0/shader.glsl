// de.grano_pelicula: grano de película orgánico (no «nieve» de TV). Ruido de valor suave a media resolución
// (granos de ~1.6 px@1080), distribución casi gaussiana, nuevo en cada cuadro, más fuerte en los medios tonos y
// suave en negros y blancos (receta del walkout y la persecución v3), con un poco de grano de color opcional y
// parpadeo de exposición muy leve. Determinista: el mismo cuadro da el mismo grano.
uniform float fuerza;     // = 0.45
uniform float tamano;     // = 1.6
uniform float color_grano; // = 0.12
uniform float medios;     // = 0.7
uniform float parpadeo;   // = 0.0

vec3 gr_hash3(vec3 p) {
    p = fract(p * vec3(0.1031, 0.1030, 0.0973));
    p += dot(p, p.yxz + 33.33);
    return fract((p.xxy + p.yxx) * p.zyx);
}
// ruido de valor suave con 3 canales independientes por esquina (una sola llamada de hash por esquina)
vec3 gr_ruido3(vec2 p, float s) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    vec2 u = f * f * (3.0 - 2.0 * f);
    vec3 a = gr_hash3(vec3(i, s));
    vec3 b = gr_hash3(vec3(i + vec2(1.0, 0.0), s));
    vec3 c = gr_hash3(vec3(i + vec2(0.0, 1.0), s));
    vec3 d = gr_hash3(vec3(i + vec2(1.0, 1.0), s));
    return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);
}

vec4 efecto(vec2 uv) {
    vec3 c = getColor(uv).rgb;
    if (fuerza <= 0.0) return vec4(c, 1.0);
    float S = min(resolucion.x, resolucion.y) / 1080.0;
    vec2 px = uv * resolucion / (max(tamano, 0.5) * S);
    float cuadro = floor(tiempo * 60.0 + 0.5);
    float s = mod(cuadro, 997.0) * 1.37 + 3.0;
    float l = dot(c, vec3(0.2126, 0.7152, 0.0722));
    float mt = clamp(l * (1.0 - l) * 4.0, 0.0, 1.0);
    float m = mix(1.0, 0.05 + 1.0 * mt, clamp(medios, 0.0, 1.0));
    float sigma = 0.045 * fuerza * m;
    vec3 r3 = gr_ruido3(px, s) - 0.5;                       // 3 uniformes suaves, media 0
    float n = (r3.x + r3.y + r3.z) * 3.4;                     // su suma ~ gaussiana (desviación ~1)
    vec3 g = mix(vec3(n), r3 * 5.9, clamp(color_grano, 0.0, 1.0));
    float fl = 1.0 + parpadeo * 0.035 * (gr_hash3(vec3(cuadro, 1.0, 2.0)).x - 0.5);
    vec3 d = g * sigma;
    // margen: el grano se encoge cerca de 0 y de 1 (en vez de recortarse contra el borde)
    vec3 arriba = clamp((1.0 - c) / 0.08, 0.0, 1.0), abajo = clamp(c / 0.08, 0.0, 1.0);
    d *= mix(abajo, arriba, step(0.0, d));
    return vec4(clamp(c * fl + d, 0.0, 1.0), 1.0);
}
