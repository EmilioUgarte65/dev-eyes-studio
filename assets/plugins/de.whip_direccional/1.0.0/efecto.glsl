// de.whip_direccional (variante efecto, para usar sobre UNA toma con desde/hasta): la imagen se dispara en la
// dirección elegida con desenfoque direccional igual a la velocidad y envoltura (la orilla que sale entra por el
// otro lado, como el whip de la entrevista v2 con BORDER_WRAP). fase 0 = salida (al final de la toma A: arranca
// lento y se va rapidísimo), 1 = entrada (al inicio de la toma B: llega rapidísimo y se asienta), 2 = ida y vuelta
// (dentro de una sola toma). Pon «salida» en los últimos ~0.15 s de A y «entrada» en los primeros ~0.15 s de B y
// el corte queda escondido en el barrido.
uniform int direccion;     // = 0
uniform int fase;          // = 0
uniform float desenfoque;  // = 0.8
uniform float aberracion;  // = 0.5
uniform float recorrido;   // = 0.85

vec2 wf_dir() {
    if (direccion == 1) return vec2(1.0, 0.0);
    if (direccion == 2) return vec2(0.0, 1.0);
    if (direccion == 3) return vec2(0.0, -1.0);
    return vec2(-1.0, 0.0);
}

vec4 efecto(vec2 uv) {
    float p = clamp(progress, 0.0, 1.0);
    if (tiempo > 0.1 && progress < tiempo * 0.001) p = 0.5 - 0.5 * cos(6.2831853 * tiempo / 1.2);   // ventana sin fin: vaivén
    float s = 0.0;
    float v = 0.0;
    if (fase == 0) { s = p * p * p; v = 3.0 * p * p; }
    else if (fase == 1) { s = -pow(1.0 - p, 3.0); v = 3.0 * (1.0 - p) * (1.0 - p); }
    else { s = p < 0.5 ? 4.0 * p * p * p : 1.0 - pow(2.0 - 2.0 * p, 3.0) / 2.0; v = p < 0.5 ? 12.0 * p * p : 3.0 * pow(2.0 - 2.0 * p, 2.0); }
    float vn = clamp(v / 3.0, 0.0, 1.0);
    if (vn < 0.002 && abs(s) < 0.0005) return getColor(uv);
    vec2 d = wf_dir();
    float L = desenfoque * 0.30 * vn * recorrido;
    float ca = aberracion * 0.014 * vn;
    // giro por píxel de las muestras (ruido de gradiente intercalado): sin bandas en la estela
    float wf_j = fract(52.9829189 * fract(dot(uv * vec2(1920.0, 1080.0), vec2(0.06711056, 0.00583715)))) - 0.5;
    vec3 acc = vec3(0.0);
    for (int i = 0; i < 24; i++) {
        float o = ((float(i) + wf_j) / 23.0 - 0.5) * L;
        vec2 q = uv - d * (s * recorrido - o);
        vec3 x;
        x.r = getColor(fract(q + d * ca)).r;
        x.g = getColor(fract(q)).g;
        x.b = getColor(fract(q - d * ca)).b;
        acc += x * x;
    }
    return vec4(sqrt(acc / 24.0), 1.0);
}
