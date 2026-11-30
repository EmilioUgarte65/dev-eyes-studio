// de.fuga_luz: fuga de luz de película (light leak) cálida y saturada que barre el cuadro.
// Portada de la capa de luz de la entrevista v2 (Leak de luz.py): 4 manchas gaussianas anisótropas (ámbar, magenta,
// núcleo caliente, rojo-naranja) que viajan en la dirección elegida, borde de película por donde entra, textura
// orgánica que viaja con la luz, tinte cálido multiplicativo (satura, no lava) y suma en modo pantalla.
// Envolvente sobre la ventana del efecto: entra en el primer 16 %, se sostiene y se va con una caída larga.
// Zona protegida opcional (cara): la luz se limita con una rodilla suave (tope 35 %), como luz.py.
uniform float fuerza;     // = 0.5
uniform float angulo;     // = 180.0
uniform float desvio;     // = 0.24
uniform float calor;      // = 0.55
uniform float proteger;   // = 0.0
uniform vec2 zona_cara;      // = vec2(0.5, 0.40)
uniform vec3 color_a;     // = vec3(1.0, 0.56, 0.08)
uniform vec3 color_b;     // = vec3(0.88, 0.12, 0.42)
uniform vec3 color_c;     // = vec3(1.0, 0.28, 0.04)
uniform float semilla;    // = 1.0
uniform float al_golpe;   // = 0.6

float fl_sms(float x) { x = clamp(x, 0.0, 1.0); return x * x * (3.0 - 2.0 * x); }
float fl_g(float c, float s, float v) { float d = (v - c) / s; return exp(-0.5 * d * d); }
float fl_hash(vec2 p) {
    vec3 q = fract(vec3(p.xyx) * 0.1031);
    q += dot(q, q.yzx + 33.33);
    return fract((q.x + q.y) * q.z);
}
float fl_ruido(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    vec2 u = f * f * (3.0 - 2.0 * f);
    float a = fl_hash(i);
    float b = fl_hash(i + vec2(1.0, 0.0));
    float c = fl_hash(i + vec2(0.0, 1.0));
    float d = fl_hash(i + vec2(1.0, 1.0));
    return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);
}
float fl_fbm(vec2 p) {
    float a = 0.0;
    float w = 0.5;
    for (int i = 0; i < 4; i++) {
        a += w * fl_ruido(p);
        p = p * 2.03 + vec2(17.1, 9.7);
        w *= 0.55;
    }
    return a / 0.9;
}
float fl_tanh(float x) { float e = exp(2.0 * clamp(x, -10.0, 10.0)); return (e - 1.0) / (e + 1.0); }
vec3 fl_pantalla(vec3 a, vec3 b) { return a + b - a * b; }

vec4 efecto(vec2 uv) {
    vec3 base = getColor(uv).rgb;
    float u = progress;
    // ventana sin fin (p. ej. una prueba sin «hasta»): la fuga va y viene suave en vez de quedarse en u = 0
    if (tiempo > 0.1 && progress < tiempo * 0.001) u = 0.5 - 0.5 * cos(6.2831853 * tiempo / 1.8);
    float env = fl_sms(u / 0.16) * pow(1.0 - fl_sms((u - 0.30) / 0.70), 1.25);
    if (env < 0.004 || fuerza <= 0.0) return vec4(base, 1.0);
    // coordenadas en px@1080 con origen arriba-izquierda (como el compositor)
    float S = min(resolucion.x, resolucion.y) / 1080.0;
    vec2 R = resolucion / S;
    vec2 P = vec2(uv.x, 1.0 - uv.y) * R;
    float a = radians(angulo);
    vec2 dir = vec2(cos(a), sin(a));
    vec2 per = vec2(-dir.y, dir.x);
    float largo = abs(dir.x) * R.x + abs(dir.y) * R.y;          // recorrido según el lado que cruza
    vec2 c = vec2(R.x * 0.5, R.y * 0.47) + per * desvio * min(R.x, R.y);
    float d0 = (-1150.0 + 2150.0 * (0.12 + pow(u, 0.8))) * largo / 1080.0;
    vec2 q = P - c;
    float al = dot(q, dir);
    float at = dot(q, per);
    vec3 L = color_a * fl_g(d0, 230.0, al) * fl_g(0.0, 560.0, at);
    L += color_b * 0.75 * fl_g(d0 - 300.0, 300.0, al) * fl_g(200.0, 600.0, at);
    L += vec3(1.0, 0.80, 0.45) * 0.55 * fl_g(d0 + 120.0, 110.0, al) * fl_g(-100.0, 260.0, at);
    L += color_c * 0.65 * fl_g(d0 - 150.0, 260.0, al) * fl_g(-350.0, 420.0, at);
    // borde de película por donde entra la luz (opuesto al sentido de viaje)
    float ex = dir.x < -0.3 ? R.x - P.x : (dir.x > 0.3 ? P.x : 1e4);
    float ey = dir.y < -0.3 ? R.y - P.y : (dir.y > 0.3 ? P.y : 1e4);
    float borde = max(exp(-ey / 220.0), exp(-ex / 220.0)) * (1.0 - fl_sms(u * 1.4));
    L += borde * color_c * 0.7;
    // textura orgánica que viaja con la luz (6 % de su recorrido)
    vec2 deriva = -dir * d0 * 0.06 + vec2(semilla * 131.0, semilla * 57.0);
    float tex = 0.45 + 1.1 * fl_fbm((P + deriva) / 360.0);
    L = clamp(L * tex * fuerza * env * (1.0 + al_golpe * 0.8 * clamp(golpe, 0.0, 1.0)), 0.0, 1.0);
    // zona protegida (cara): elipse suave + rodilla con tope 0.35
    vec2 zq = (P - zona_cara * R) / vec2(185.0, 230.0);
    float pz = proteger * fl_sms((1.4 - length(zq)) / 0.6);
    float m = max(L.r, max(L.g, L.b));
    // tinte cálido: baja G y B en proporción a la luz (satura en vez de lavar)
    float k = m * calor * (1.0 - 0.6 * pz);
    vec3 col = base * (1.0 - k * vec3(0.0, 0.30, 0.62));
    L *= 1.0 - 0.6 * pz;
    m = max(L.r, max(L.g, L.b));
    float s = 0.35 * fl_tanh(m / 0.35) / max(m, 1e-6);
    L *= 1.0 - pz * (1.0 - s);
    return vec4(fl_pantalla(col, L), 1.0);
}
