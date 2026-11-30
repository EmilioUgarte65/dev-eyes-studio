// de.bloom: resplandor de las luces altas (receta de componer.py de la persecución v3 + la del walkout).
// Solo el EXCESO sobre el umbral brilla (rodilla suave), en dos tamaños de halo (núcleo y velo), muestreado en una
// espiral de Vogel con giro por píxel (sin anillos) y promediado con peso gaussiano. Se suma protegiendo los
// blancos (im += halo · (1 − k·im)): el halo cae alrededor de una tarjeta blanca, no encima. Puede latir al golpe.
// 33 lecturas por píxel (el filtrado bilineal de cada lectura promedia 2×2 gratis).
uniform float fuerza;      // = 0.7
uniform float umbral;      // = 0.62
uniform float radio;       // = 40.0
uniform vec3 tinte;        // = vec3(1.0, 0.96, 0.9)
uniform float al_golpe;    // = 0.35
uniform float proteger_blancos; // = 0.7

vec3 bl_alto(vec3 c) {
    float m = max(c.r, max(c.g, c.b));
    float k = clamp((m - umbral) / max(1.0 - umbral, 0.02), 0.0, 1.0);
    return c * k * k * (3.0 - 2.0 * k);
}

vec4 efecto(vec2 uv) {
    vec3 base = getColor(uv).rgb;
    float f = fuerza * (1.0 + al_golpe * clamp(golpe, 0.0, 1.0) * 1.5);
    if (f <= 0.0) return vec4(base, 1.0);
    float S = min(resolucion.x, resolucion.y) / 1080.0;
    vec2 paso = vec2(1.0) / resolucion;
    // giro por píxel (ruido de gradiente intercalado): quita los anillos del patrón fijo
    vec2 fc = uv * resolucion;
    float giro = 6.2831853 * fract(52.9829189 * fract(dot(fc, vec2(0.06711056, 0.00583715))));
    vec3 acc1 = bl_alto(base);
    float w1 = 1.0;
    vec3 acc2 = vec3(0.0);
    float w2 = 0.0;
    float r1 = radio * 0.33 * S;
    float r2 = radio * S;
    for (int i = 0; i < 12; i++) {
        float fi = float(i) + 0.5;
        float rr = sqrt(fi / 12.0);
        float a = fi * 2.3999632 + giro;
        vec2 o = vec2(cos(a), sin(a)) * rr * r1 * paso;
        float w = exp(-2.0 * rr * rr);
        acc1 += bl_alto(getColor(uv + o).rgb) * w;
        w1 += w;
    }
    for (int i = 0; i < 20; i++) {
        float fi = float(i) + 0.5;
        float rr = sqrt(fi / 20.0);
        float a = fi * 2.3999632 + giro * 1.7;
        vec2 o = vec2(cos(a), sin(a)) * rr * r2 * paso;
        float w = exp(-2.2 * rr * rr);
        acc2 += bl_alto(getColor(uv + o).rgb) * w;
        w2 += w;
    }
    vec3 halo = (acc1 / w1 * 0.6 + acc2 / max(w2, 1e-4) * 0.4) * tinte * f * 2.2;
    // el halo cae ALREDEDOR de lo brillante: se pesa por lo oscuro del píxel (lo ya claro casi no cambia) y se suma
    // en modo pantalla, que nunca pasa de 1 (no quema)
    float l = dot(base, vec3(0.2126, 0.7152, 0.0722));
    float k = mix(1.0, pow(clamp(1.0 - l, 0.0, 1.0), 1.5), clamp(proteger_blancos, 0.0, 1.0));
    halo = clamp(halo * k, 0.0, 1.0);
    // suma en pantalla con hombro: lo que ya es casi blanco no llega a 1 (sin recorte)
    vec3 sal = base + halo * (1.0 - base);
    return vec4(min(sal, vec3(0.975)) + max(base - 0.975, 0.0), 1.0);
}
