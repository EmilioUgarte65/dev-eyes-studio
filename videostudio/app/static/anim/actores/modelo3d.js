// Actor "modelo3d": modelo .glb/.gltf con three.js local (anim/vendor/three, r186, MIT), o un rig 3D procedural.
// Se dibuja en el contexto WebGL compartido del runtime (usa3d) dentro de un recuadro ancho×alto y se compone
// como capa con alfa (sombra suave incluida) con la transformación del actor (posición, escala, rot, opacidad).
//
// params:
//   src         alias/ruta/URL del .glb o .gltf (los .gltf con .bin/texturas externas: usar URL http)
//   procedural  "tentaculo" (en vez de src): SkinnedMesh con cadena de huesos generada en código
//   ancho, alto recuadro en px de escena (600 × 600)
//   clip        nombre o índice del clip del modelo (0); "ninguno" = pose de reposo
//   velocidad   del clip (1) · clips: [{clip, desde, hasta}] para cambiar de clip con fundido de 0.3 s
//   giro        [x, y, z] grados base del modelo · rotar: grados/s alrededor de Y (0) · oscilar: grados (0)
//   flotar      amplitud relativa a la altura del modelo (0) · periodo (2.4 s)
//   camara      {fov: 30, elevacion: 12 (grados), azimut: 0, distancia: 1 (múltiplo del encuadre automático)}
//   luz         intensidad (1) · color ("#ffffff") · ambiente (0.55)
//   sombra      true: sombra suave en un piso invisible · opacidad_sombra (0.28)
//   color       color del procedural ("#3fa7ff") · segmentos (8) · amplitud (1) · frecuencia (0.8 Hz)
export const tipo = "modelo3d";
export const usa3d = true;

const RAD = Math.PI / 180;
let THREE = null, GLTFLoader = null;
const renderers = new WeakMap();

async function three() {
  if (!THREE) {
    THREE = await import("../vendor/three/three.module.js");
    ({ GLTFLoader } = await import("../vendor/three/addons/loaders/GLTFLoader.js"));
  }
  return THREE;
}

function tentaculo(T, p) {
  const n = p.segmentos || 8, alto = 4, radio = 0.45;
  const geo = new T.CylinderGeometry(radio * 0.25, radio, alto, 24, n * 4, false);
  geo.translate(0, alto / 2, 0);
  const pos = geo.attributes.position, idx = [], pes = [];
  for (let i = 0; i < pos.count; i++) {
    const y = pos.getY(i) / alto * n, b = Math.min(n - 1, Math.floor(y)), f = y - b;
    idx.push(b, Math.min(n - 1, b + 1), 0, 0);
    pes.push(1 - f, f, 0, 0);
  }
  geo.setAttribute("skinIndex", new T.Uint16BufferAttribute(idx, 4));
  geo.setAttribute("skinWeight", new T.Float32BufferAttribute(pes, 4));
  const huesos = [];
  for (let i = 0; i < n; i++) {
    const b = new T.Bone();
    b.position.y = i === 0 ? 0 : alto / n;
    if (i) huesos[i - 1].add(b);
    huesos.push(b);
  }
  const mat = new T.MeshStandardMaterial({ color: p.color || "#3fa7ff", roughness: 0.45, metalness: 0.1, flatShading: false });
  const malla = new T.SkinnedMesh(geo, mat);
  malla.add(huesos[0]);
  malla.bind(new T.Skeleton(huesos));
  malla.castShadow = true;
  const g = new T.Group();
  g.add(malla);
  g.userData.animar = (t) => {
    const A = p.amplitud ?? 1, fr = p.frecuencia ?? 0.8;
    huesos.forEach((b, i) => {
      b.rotation.z = 0.22 * A * Math.sin(2 * Math.PI * fr * t - i * 0.55);
      b.rotation.x = 0.12 * A * Math.sin(2 * Math.PI * fr * 0.7 * t - i * 0.45 + 1.3);
    });
  };
  return { escena: g, clips: [] };
}

export async function cargar(params, recursos) {
  const w = params.ancho || 600, h = params.alto || 600;
  if (recursos.entorno === "node") return { w, h, nodo: true };
  const T = await three();
  let modelo;
  if (params.procedural) modelo = tentaculo(T, params);
  else {
    if (!params.src) throw new Error("modelo3d: falta params.src o params.procedural");
    const url = String(recursos.url(params.src));
    const loader = new GLTFLoader();
    const gltf = /\.gltf(\?|$)/i.test(url) && !/[?&]ruta=/.test(url)
      ? await loader.loadAsync(url)
      : await new Promise(async (ok, mal) => { try { loader.parse(await recursos.binario(params.src), "", ok, mal); } catch (e) { mal(e); } });
    modelo = { escena: gltf.scene, clips: gltf.animations || [] };
  }
  const raiz = new T.Group();
  const obj = modelo.escena;
  obj.traverse((o) => { if (o.isMesh) { o.castShadow = true; o.frustumCulled = false; } });
  // encuadre: base en y=0, centrado en x/z, altura 1
  const caja = new T.Box3().setFromObject(obj);
  const tam = caja.getSize(new T.Vector3()), centro = caja.getCenter(new T.Vector3());
  const s = 1 / Math.max(tam.y, tam.x * 0.8, tam.z * 0.8, 1e-6);
  obj.position.set(-centro.x * s, -caja.min.y * s, -centro.z * s);
  obj.scale.setScalar(s);
  const pivote = new T.Group();
  pivote.add(obj);
  raiz.add(pivote);
  const esc = new T.Scene();
  esc.add(raiz);
  const L = params.luz ?? 1;
  esc.add(new T.HemisphereLight("#ffffff", "#445066", params.ambiente ?? 0.55));
  const sol = new T.DirectionalLight(params.color_luz || "#ffffff", 2.2 * L);
  sol.position.set(1.4, 3, 2.2);
  sol.castShadow = params.sombra !== false;
  sol.shadow.mapSize.set(1024, 1024);
  sol.shadow.radius = 6;
  sol.shadow.blurSamples = 12;
  Object.assign(sol.shadow.camera, { left: -1.5, right: 1.5, top: 1.5, bottom: -1.5, near: 0.1, far: 10 });
  sol.shadow.bias = -0.0015;
  esc.add(sol);
  if (params.sombra !== false) {
    const piso = new T.Mesh(new T.PlaneGeometry(6, 6), new T.ShadowMaterial({ opacity: params.opacidad_sombra ?? 0.28 }));
    piso.rotation.x = -Math.PI / 2;
    piso.receiveShadow = true;
    esc.add(piso);
  }
  const c = params.camara || {};
  const cam = new T.PerspectiveCamera(c.fov || 30, w / h, 0.05, 50);
  const dist = (0.62 / Math.tan((c.fov || 30) * RAD / 2) + 0.6) * (c.distancia || 1) * Math.max(1, h / w);
  const el = (c.elevacion ?? 12) * RAD, az = (c.azimut || 0) * RAD;
  cam.position.set(Math.sin(az) * Math.cos(el) * dist, 0.5 + Math.sin(el) * dist, Math.cos(az) * Math.cos(el) * dist);
  cam.lookAt(0, 0.5, 0);
  const mixer = modelo.clips.length ? new T.AnimationMixer(obj) : null;
  const acciones = mixer ? modelo.clips.map((cl) => mixer.clipAction(cl)) : [];
  return { T, esc, cam, raiz, pivote, obj, modelo, mixer, acciones, clips: modelo.clips.map((c) => c.name), w, h };
}

export function limites(t, e) { return { x: 0, y: 0, w: e.datos.w, h: e.datos.h }; }

function indiceClip(d, clip) {
  if (clip === "ninguno" || clip === null) return -1;
  if (typeof clip === "number") return Math.min(d.acciones.length - 1, clip);
  const i = d.clips.indexOf(clip);
  return i >= 0 ? i : 0;
}

function posar(t, e) {
  const d = e.datos, p = e.params, tl = e.t_local ?? t;
  if (d.mixer) {
    const pesos = new Array(d.acciones.length).fill(0), tiempos = new Array(d.acciones.length).fill(0);
    const v = p.velocidad ?? 1;
    if (Array.isArray(p.clips) && p.clips.length) {
      for (const c of p.clips) {
        const i = indiceClip(d, c.clip), a = c.desde ?? 0, b = c.hasta ?? Infinity, fu = 0.3;
        if (i < 0 || t < a - fu || t > b + fu) continue;
        const w = Math.min(1, (t - a) / fu + 1, (b - t) / fu + 1);
        pesos[i] = Math.max(pesos[i], w);
        tiempos[i] = Math.max(0, t - a) * (c.velocidad ?? v);
      }
    } else {
      const i = indiceClip(d, p.clip ?? 0);
      if (i >= 0) { pesos[i] = 1; tiempos[i] = tl * v; }
    }
    d.mixer.stopAllAction();
    d.acciones.forEach((a, i) => {
      if (pesos[i] <= 0) return;
      a.reset(); a.play(); a.setEffectiveWeight(pesos[i]);
      const dur = a.getClip().duration || 1;
      a.time = ((tiempos[i] % dur) + dur) % dur;
    });
    d.mixer.update(0);
  }
  if (d.obj.userData.animar) d.obj.userData.animar(tl * (p.velocidad ?? 1));
  const g = p.giro || [0, 0, 0];
  d.pivote.rotation.set(g[0] * RAD, (g[1] + (p.rotar || 0) * tl + (p.oscilar || 0) * Math.sin(2 * Math.PI * tl / (p.periodo || 2.4))) * RAD, g[2] * RAD);
  d.raiz.position.y = (p.flotar || 0) * (0.5 + 0.5 * Math.sin(2 * Math.PI * tl / (p.periodo || 2.4)));
}

export function dibujar(ctx, t, e) {
  const d = e.datos;
  if (d.nodo || !e.gl) return;
  const { canvas, gl } = e.gl;
  const T = d.T;
  let r = renderers.get(gl);
  if (!r) {
    r = new T.WebGLRenderer({ canvas, context: gl, alpha: true, premultipliedAlpha: true, antialias: true });
    r.setPixelRatio(1);
    r.shadowMap.enabled = true;
    r.shadowMap.type = T.PCFSoftShadowMap;
    r.autoClear = false;
    renderers.set(gl, r);
  }
  posar(t, e);
  const m = ctx.getTransform();
  const dens = Math.sqrt(Math.abs(m.a * m.d - m.b * m.c)) || 1;
  const pw = Math.max(1, Math.min(canvas.width, Math.round(d.w * dens))), ph = Math.max(1, Math.min(canvas.height, Math.round(d.h * dens)));
  r.resetState();
  r.setScissorTest(false);
  r.setClearColor(0x000000, 0);
  r.setViewport(0, 0, canvas.width, canvas.height);
  r.clear(true, true, true);
  r.setViewport(0, canvas.height - ph, pw, ph);
  d.cam.aspect = pw / ph;
  d.cam.updateProjectionMatrix();
  r.render(d.esc, d.cam);
  ctx.save();
  ctx.imageSmoothingEnabled = true;
  ctx.drawImage(canvas, 0, 0, pw, ph, 0, 0, d.w, d.h);
  ctx.restore();
}
