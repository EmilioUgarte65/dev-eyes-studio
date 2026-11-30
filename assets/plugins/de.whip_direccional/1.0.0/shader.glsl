// de.whip_direccional (transición): barrido de cámara («whip pan») con desenfoque direccional real. La toma A sale
// disparada y la B entra del lado contrario con aceleración cúbica (lento → rapidísimo → asienta); el desenfoque
// sigue a la velocidad (máximo en el centro), las 24 muestras se promedian en luz casi lineal (no oscurece las
// estelas), el rojo y el azul se separan un poco a lo largo del movimiento y hay un destello leve en el pico.
// Receta del whip de la entrevista v2 (85 % del cuadro, desenfoque = velocidad) y del barrido de unos teasers.
uniform int direccion;     // = 0
uniform float desenfoque;  // = 0.8
uniform float aberracion;  // = 0.5
uniform float destello;    // = 0.12
uniform float recorrido;   // = 1.0

vec2 wh_dir() {
    if (direccion == 1) return vec2(1.0, 0.0);
    if (direccion == 2) return vec2(0.0, 1.0);
    if (direccion == 3) return vec2(0.0, -1.0);
    return vec2(-1.0, 0.0);
}

// imagen compuesta (A que sale, B que entra) en la posición x del barrido
vec3 wh_comp(vec2 uv, vec2 d, float s) {
    vec2 qa = uv - d * s;
    float fuera = max(max(-qa.x, qa.x - 1.0), max(-qa.y, qa.y - 1.0));
    if (fuera <= 0.0) return getFromColor(qa).rgb;
    vec2 qb = qa + d * recorrido;
    return getToColor(clamp(qb, 0.0, 1.0)).rgb;
}

vec4 transition(vec2 uv) {
    float p = clamp(progress, 0.0, 1.0);
    float e = p < 0.5 ? 4.0 * p * p * p : 1.0 - pow(-2.0 * p + 2.0, 3.0) / 2.0;
    float v = p < 0.5 ? 12.0 * p * p : 3.0 * pow(2.0 - 2.0 * p, 2.0);      // velocidad (máx. 3 en el centro)
    float vn = v / 3.0;
    vec2 d = wh_dir();
    float s = e * recorrido;
    float L = desenfoque * 0.30 * vn * recorrido;
    float ca = aberracion * 0.014 * vn;
    // giro por píxel de las muestras (ruido de gradiente intercalado): sin bandas en la estela
    float wh_j = fract(52.9829189 * fract(dot(uv * vec2(1920.0, 1080.0), vec2(0.06711056, 0.00583715)))) - 0.5;
    vec3 acc = vec3(0.0);
    for (int i = 0; i < 24; i++) {
        float o = ((float(i) + wh_j) / 23.0 - 0.5) * L;
        vec3 x;
        x.r = wh_comp(uv + d * (o + ca), d, s).r;
        x.g = wh_comp(uv + d * o, d, s).g;
        x.b = wh_comp(uv + d * (o - ca), d, s).b;
        acc += x * x;
    }
    vec3 col = sqrt(acc / 24.0);
    col += destello * vn * vn * (1.0 - col);
    return vec4(col, 1.0);
}
