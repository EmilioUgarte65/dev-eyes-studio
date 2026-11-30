// Motor gráfico propio en WebGL2: cuadros texturizados/SDF con cámara 3D real, fondos GLSL, vidrio con refracción,
// mallas con luz de estudio, desenfoque de movimiento por subcuadros (en luz lineal), bloom, transiciones y acabado.
const UV1 = [0, 0, 1, 1], BLANCO = [1, 1, 1, 1], CERO = [0, 0, 0, 0], CLIP0 = [-9, 9, -9, 9];
const GL_RUIDO = `
float h21(vec2 p){ vec3 q=fract(vec3(p.xyx)*.1031); q+=dot(q,q.yzx+33.33); return fract((q.x+q.y)*q.z); }
vec2 h22(vec2 p){ vec3 q=fract(vec3(p.xyx)*vec3(.1031,.1030,.0973)); q+=dot(q,q.yzx+33.33); return fract((q.xx+q.yz)*q.zy); }
float vn(vec2 p){ vec2 i=floor(p),f=fract(p); vec2 u=f*f*f*(f*(f*6.-15.)+10.); return mix(mix(h21(i),h21(i+vec2(1,0)),u.x),mix(h21(i+vec2(0,1)),h21(i+vec2(1,1)),u.x),u.y); }
float fbm(vec2 p){ float s=0.,a=.5; for(int i=0;i<4;i++){ s+=a*vn(p); p=mat2(1.6,1.2,-1.2,1.6)*p+3.1; a*=.5; } return s; }
mat2 giro(float a){ float c=cos(a),s=sin(a); return mat2(c,-s,s,c); }
`;
const VS_Q = `#version 300 es
precision highp float;
layout(location=0) in vec4 a0; layout(location=1) in vec4 a1; layout(location=2) in vec4 a2; layout(location=3) in vec4 a3;
layout(location=4) in vec4 a4; layout(location=5) in vec4 a5; layout(location=6) in vec4 a6; layout(location=7) in vec4 a7; layout(location=8) in vec4 a8;
uniform mat4 vp; uniform vec2 jit;
out vec2 vq; out vec2 vuv; flat out vec2 vt; flat out int vk; flat out vec4 c1,c2,pp,cl,fx; flat out vec4 vr;
void main(){ vec2 q=vec2(float(gl_VertexID&1),float(gl_VertexID>>1))-.5; vk=int(a2.w+.5);
 float ext=vk==4?a6.z*1.6:(vk==2||vk==3||vk==5||vk>=8&&vk!=10)?2.+a6.z*float(vk==2||vk==3||vk==11):0.; vec2 k=1.+2.*ext/max(vec2(a0.w,a1.w),vec2(.001));
 q*=k; vq=q*vec2(a0.w,a1.w); vuv=q+.5; vr=a3; vt=vec2(a0.w,a1.w); c1=a4;c2=a5;pp=a6;cl=a7;fx=a8;
 gl_Position=vp*vec4(a2.xyz+a0.xyz*vq.x+a1.xyz*vq.y,1.); gl_Position.xy+=jit*gl_Position.w; }`;
const FS_Q = `#version 300 es
precision highp float; precision highp int; uniform sampler2D t0; uniform sampler2D t1; uniform vec2 res;
in vec2 vq; in vec2 vuv; flat in vec2 vt; flat in int vk; flat in vec4 c1,c2,pp,cl,fx; flat in vec4 vr; out vec4 o;
float rr(vec2 p, vec2 b, float r){ r=min(r,min(b.x,b.y)); vec2 q=abs(p)-b+r; return min(max(q.x,q.y),0.)+length(max(q,0.))-r; }
float h21(vec2 p){ vec3 q=fract(vec3(p.xyx)*.1031); q+=dot(q,q.yzx+33.33); return fract((q.x+q.y)*q.z); }
vec4 tx(vec2 u, float lod){ if(lod<.35) return texture(t0,u,-.7); vec2 px=pow(2.,lod)/vec2(textureSize(t0,0)); float l=max(lod-1.,0.); vec4 s=textureLod(t0,u,l)*.28;
 for(int i=0;i<6;i++){ float a=float(i)*1.0472+.4; s+=textureLod(t0,u+vec2(cos(a),sin(a))*px*1.15,l)*.12; } return s; }
void main(){
 vec2 q=vq, f=vuv; float aa=max(length(vec2(dFdx(q.x),dFdy(q.x)))+length(vec2(dFdx(q.y),dFdy(q.y))),1e-4)*.7; vec2 fw=max(fwidth(f),vec2(1e-6)); float m=1.;
 vec4 ts=vec4(0.); if(vk<2) ts=tx(mix(vr.xy,vr.zw,clamp(f,0.,1.)),fx.y);
 m*=clamp((f.x-cl.x)/fw.x+.5,0.,1.)*clamp((cl.y-f.x)/fw.x+.5,0.,1.)*clamp((f.y-cl.z)/fw.y+.5,0.,1.)*clamp((cl.w-f.y)/fw.y+.5,0.,1.);
 float g=dot(f-.5,vec2(sin(pp.w),cos(pp.w)))+.5; vec4 col=mix(c1,c2,clamp(g,0.,1.)); float a=1.;
 if(vk==0) a=ts.a;
 else if(vk==1){ float d=rr(q,vt*.5,pp.x); a=clamp(.5-d/aa,0.,1.); float al=max(ts.a,1e-4); col=vec4(ts.rgb/al*c1.rgb+c2.rgb,c1.a); a*=ts.a; }
 else if(vk==2) a=clamp(.5-rr(q,vt*.5,pp.x)/max(aa,pp.z),0.,1.);
 else if(vk==3){ float d=rr(q,vt*.5,pp.x); d=abs(d+pp.y*.5)-pp.y*.5; a=clamp(.5-d/max(aa,pp.z),0.,1.); }
 else if(vk==4){ float s=pp.z*1.5; float k=clamp(.5-rr(q,vt*.5,pp.x)/(2.*s),0.,1.); a=k*k*(3.-2.*k); a*=a; }
 else if(vk==5){ float r=length(q),R=vt.x*.5,d=abs(r-R+pp.x*.5)-pp.x*.5; a=clamp(.5-d/aa,0.,1.); float an=atan(q.x,-q.y)/6.2831853; an=an<0.?an+1.:an; float s0=pp.y,s1=pp.z,ea=aa/(6.2831*max(r,1.));
   float ka=clamp((an-s0)/ea+.5,0.,1.)*clamp((s1-an)/ea+.5,0.,1.); if(s1-s0>.999) ka=1.; a*=ka; vec2 e1=vec2(sin(s1*6.2831853),-cos(s1*6.2831853))*(R-pp.x*.5), e0=vec2(sin(s0*6.2831853),-cos(s0*6.2831853))*(R-pp.x*.5);
   if(s1>s0+.001) a=max(a,max(clamp(.5-(length(q-e1)-pp.x*.5)/aa,0.,1.),clamp(.5-(length(q-e0)-pp.x*.5)/aa,0.,1.))); col=mix(c1,c2,clamp((an-s0)/max(s1-s0,.001),0.,1.)); }
 else if(vk==6){ vec2 b=vt*.5; float d=rr(q,b,pp.x); a=clamp(.5-d/aa,0.,1.); float e=1.5; vec2 n=vec2(rr(q+vec2(e,0),b,pp.x)-rr(q-vec2(e,0),b,pp.x),rr(q+vec2(0,e),b,pp.x)-rr(q-vec2(0,e),b,pp.x))/(2.*e);
   float bo=smoothstep(-pp.y,0.,d); vec2 su=gl_FragCoord.xy/res-vec2(n.x,-n.y)*bo*bo*.06; vec3 bk=vec3(0.); vec2 px=1./vec2(textureSize(t1,0));
   for(int i=0;i<8;i++){ float an=float(i)*.785; bk+=textureLod(t1,su+vec2(cos(an),sin(an))*px*(i%2==0?1.2:2.6),0.).rgb*.125; }
   float lb=pow(bo,3.)*(.3+.9*max(0.,dot(n,normalize(vec2(-.5,-.85))))+.35*max(0.,dot(n,normalize(vec2(.5,.85))))); vec3 cc=mix(bk*1.08,col.rgb,col.a)+vec3(lb*pp.z)+(1.-f.y)*.045;
   o=vec4(cc*a*m,a*m)*fx.z; return; }
 else if(vk==7){ vec2 u=abs(f-.5)*2.; a=pow(max(0.,1.-u.x),pp.x)*exp(-u.y*u.y*pp.y)*smoothstep(1.,.7,u.y); }
 else if(vk==8){ float an=atan(q.y,q.x)+pp.w, n=pp.x, s=abs(fract(an/6.2831853*n)-.5)*2., R=vt.x*.5, jt=1.+(h21(vec2(mod(floor(an/6.2831853*n+.5)+n,n),3.))-.5)*pp.z, rad=mix(R*pp.y,R*jt,s); a=clamp(.5-(length(q)-rad)*.75/aa,0.,1.); col=mix(c1,c2,clamp(length(q)/R,0.,1.)); }
 else if(vk==9){ a=clamp(.5-rr(q,vt*.5,pp.x)/aa,0.,1.); vec2 u=mat2(.7071,-.7071,.7071,.7071)*q/pp.y; vec2 c=fract(u)-.5; a*=clamp(.5-(length(c)-pp.z*clamp(g,0.,1.))*pp.y/aa,0.,1.); col=c1; }
 else if(vk==10){ float r=length(q)/(vt.x*.5); a=exp(-r*r*pp.x)*smoothstep(1.,.75,r); }
 else if(vk==11){ vec2 s=vec2(1.,vt.x/max(vt.y,.001)); a=clamp(.5-(length(q*s)-vt.x*.5)/max(aa*max(s.y,1.),pp.z),0.,1.); }
 else if(vk==12){ vec2 p=q; p.x+=p.y*pp.x; vec2 b=vt*.5; vec2 dd=abs(p)-vec2(b.x-abs(pp.x)*b.y,b.y); a=clamp(.5-dd.x/(aa*(1.+abs(pp.x))),0.,1.)*clamp(.5-dd.y/aa,0.,1.); }
 if(fx.w>0.){ float s=(f.x+(f.y-.5)*.35-fx.z)/fx.w; col.rgb+=vec3(exp(-s*s*4.))*.38; }
 a*=m*col.a; o=vec4(col.rgb*a,a*(1.-fx.x)); }`;
const VS_F = `#version 300 es
precision highp float; out vec2 uv; void main(){ vec2 p=vec2(float((gl_VertexID<<1)&2),float(gl_VertexID&2)); uv=vec2(p.x,1.-p.y); gl_Position=vec4(p*2.-1.,0.,1.); }`;
const VS_M = `#version 300 es
precision highp float; layout(location=0) in vec3 p; layout(location=1) in vec3 n; uniform mat4 vp; uniform mat4 mm; uniform vec2 jit; out vec3 vn3; out vec3 vp3;
void main(){ vec4 w=mm*vec4(p,1.); vp3=w.xyz; vn3=mat3(mm)*n; gl_Position=vp*w; gl_Position.xy+=jit*gl_Position.w; }`;
const FS_M = `#version 300 es
precision highp float; in vec3 vn3; in vec3 vp3; uniform vec3 ojo; uniform vec4 col; uniform vec3 mat; uniform vec3 luzA; uniform vec3 luzB; out vec4 o;
float caja(vec3 r, vec3 d, vec2 t, float s){ vec3 u=normalize(cross(d,vec3(0.,1.,.01))), v=cross(u,d); float z=dot(r,d); vec2 p=vec2(dot(r,u),dot(r,v))/max(z,.001); vec2 q=abs(p)-t; return z>0.?smoothstep(s,-s,max(q.x,q.y)):0.; }
vec3 estudio(vec3 r, float ro){ float s=.05+ro*.9; vec3 c=mix(vec3(.035,.037,.045),vec3(.15,.155,.17),smoothstep(-.4,.9,-r.y)); c+=vec3(1.9)*caja(r,normalize(vec3(-.75,-.55,.6)),vec2(.22,.8),s); c+=vec3(1.5)*caja(r,normalize(vec3(.9,-.15,.35)),vec2(.1,1.1),s); c+=vec3(1.1)*caja(r,normalize(vec3(.05,-1.,.15)),vec2(.9,.25),s); c+=luzA*1.3*caja(r,normalize(vec3(.8,.5,-.35)),vec2(.5,.9),s+.2); c+=luzB*1.2*caja(r,normalize(vec3(-.9,.45,-.2)),vec2(.5,.9),s+.2); return c; }
void main(){ vec3 n=normalize(vn3), v=normalize(ojo-vp3); vec3 r=reflect(-v,n); float ro=mat.x, me=mat.y, fr=pow(1.-max(dot(n,v),0.),5.); vec3 F=mix(vec3(.045),col.rgb,me); F=F+(1.-F)*fr*(1.-ro*.7);
 vec3 c=col.rgb*(1.-me)*(estudio(n,1.)*.8+.2+.75*max(dot(n,normalize(vec3(-.25,-.45,.85))),0.))+estudio(r,ro)*F*mat.z; o=vec4(pow(clamp(c/(1.+c*.12),0.,4.),vec3(.4545)),1.)*col.a; }`;
const FS_COMUN = `#version 300 es
precision highp float; precision highp int; in vec2 uv; out vec4 o;
`;
const FS_COPIA = FS_COMUN + `uniform sampler2D a; uniform vec2 esc; void main(){ o=textureLod(a,vec2(uv.x,1.-uv.y)*esc,0.); }`;
const FS_BAJA = FS_COMUN + `uniform sampler2D a; uniform vec2 px; uniform vec2 esc; uniform float umbral;
void main(){ vec2 u=vec2(uv.x,1.-uv.y)*esc, d=px; vec3 s=texture(a,u).rgb*.25+(texture(a,u+d).rgb+texture(a,u+vec2(-d.x,d.y)).rgb+texture(a,u+vec2(d.x,-d.y)).rgb+texture(a,u-d).rgb)*.125;
 s+=(texture(a,u+vec2(2.*d.x,0.)).rgb+texture(a,u-vec2(2.*d.x,0.)).rgb+texture(a,u+vec2(0.,2.*d.y)).rgb+texture(a,u-vec2(0.,2.*d.y)).rgb)*.0625;
 if(umbral>0.){ float l=max(max(s.r,s.g),s.b), k=max(l-umbral,0.); k=k*k/(k+.25); s*=k/max(l,1e-4); } o=vec4(s,1.); }`;
const FS_SUBE = FS_COMUN + `uniform sampler2D a; uniform sampler2D b; uniform vec2 px; uniform float k;
void main(){ vec2 u=vec2(uv.x,1.-uv.y); vec3 s=vec3(0.); for(int y=-1;y<=1;y++) for(int x=-1;x<=1;x++){ float w=(x==0?2.:1.)*(y==0?2.:1.)/16.; s+=texture(a,u+vec2(x,y)*px).rgb*w; } o=vec4(texture(b,u).rgb+s*k,1.); }`;
const FS_ACUM = FS_COMUN + `uniform sampler2D a; uniform vec2 esc; uniform float peso; uniform int ss; void main(){ vec3 c=ss<2?texelFetch(a,ivec2(gl_FragCoord.xy),0).rgb:textureLod(a,gl_FragCoord.xy*esc,0.).rgb; o=vec4(pow(max(c,0.),vec3(2.2))*peso,peso); }`;
const FS_FINAL = FS_COMUN + GL_RUIDO + `uniform sampler2D a; uniform sampler2D b; uniform vec2 res; uniform float tiempo; uniform float cuadro; uniform vec4 P0; uniform vec4 P1; uniform vec4 P2;
// P0: bloom, grano, viñeta, aberración   P1: crt, vhs, trama, papel   P2: exposición, contraste, saturación, destello
vec3 leer(vec2 u){ return textureLod(a,vec2(u.x,1.-u.y),0.).rgb; }
void main(){ vec2 u=uv; float asp=res.x/res.y, mr=min(res.x,res.y); vec2 c=(u-.5)*vec2(max(asp,1.),max(1./asp,1.));
 if(P1.y>0.){ float l=floor(u.y*270.*max(1./asp,1.)); float bl=h21(vec2(floor(tiempo*24.),floor(l/9.))); float j=(vn(vec2(l*.11,tiempo*31.))-.5)*.0025; j+=step(.985,bl)*(vn(vec2(l*.6,tiempo*60.))-.5)*.045; float ban=smoothstep(.12,0.,abs(u.y-fract(tiempo*.21+.15)))*.004*sin(u.y*140.+tiempo*40.); float pie=smoothstep(.965,1.,u.y); j+=pie*(vn(vec2(l*.9,tiempo*90.))-.2)*.09; u.x+=(j+ban)*P1.y; }
 if(P1.x>0.){ vec2 d=u-.5; d*=1.+dot(d,d)*.07*P1.x; u=d+.5; }
 vec2 dir=(u-.5)*P0.w*.012; vec3 col;
 if(P1.y>0.){ float w=.0022*P1.y; vec3 y=leer(u), cr=vec3(0.); for(int i=0;i<5;i++) cr+=leer(u+vec2((float(i)-1.2)*w*1.6,0.))*.2; float ly=dot(y,vec3(.2126,.7152,.0722)), lc=dot(cr,vec3(.2126,.7152,.0722)); col=max(vec3(ly)+(cr-lc)*1.25,0.); col.r=mix(col.r,leer(u+vec2(.0035*P1.y,0.)).r,.55); col.b=mix(col.b,leer(u-vec2(.0035*P1.y,0.)).b,.55); }
 else if(P0.w>.001) col=vec3(leer(u+dir).r,leer(u).g,leer(u-dir).b); else col=leer(u);
 col+=textureLod(b,vec2(u.x,1.-u.y),0.).rgb*P0.x; col*=P2.x; col+=P2.w*1.2;
 float lu=dot(col,vec3(.2126,.7152,.0722)); col=mix(vec3(lu),col,P2.z); col=pow(max(col,0.),vec3(1./2.2)); col=(col-.5)*P2.y+.5;
 if(P1.z>0.){ vec2 q=giro(.5)*(uv*res)/(mr/150.); float l=dot(clamp(col,0.,1.),vec3(.3,.6,.1)), r=sqrt(1.-l)*.62, k=smoothstep(r+.12,r-.12,length(fract(q)-.5)); col=mix(col,col*mix(vec3(1.),vec3(.72,.7,.78),k),P1.z); }
 if(P1.w>0.){ vec2 q=uv*res/(mr/1080.); float f=fbm(q*.09)+.5*fbm(q*vec2(.5,.03)+7.)+.35*vn(q*.7), f2=fbm((q+1.5)*.09)+.5*fbm((q+1.5)*vec2(.5,.03)+7.)+.35*vn((q+1.)*.7); col*=1.+(f-f2)*.42*P1.w+(f-.95)*.07*P1.w; }
 col*=1.-P0.z*smoothstep(.28,1.05,length(c))*.85;
 if(P1.x>0.){ float sl=.5+.5*sin(u.y*540.*max(1./asp,1.)*3.14159); col*=1.-.16*P1.x*sl; float mk=mod(gl_FragCoord.x/(mr/1080.),3.); col*=1.+P1.x*.05*(vec3(mk<1.,mk>=1.&&mk<2.,mk>=2.)-.33); vec2 e=smoothstep(vec2(0.),vec2(.012),u)*smoothstep(vec2(0.),vec2(.012),1.-u); col*=mix(1.,e.x*e.y,min(P1.x,1.)); }
 float g=h21(gl_FragCoord.xy+vec2(cuadro*17.13,cuadro*5.71))+h21(gl_FragCoord.xy+vec2(91.+cuadro*3.1,cuadro*11.7))-1., ml=dot(clamp(col,0.,1.),vec3(.33)); col+=g*P0.y*(.35+.65*(1.-abs(ml*2.-1.)));
 o=vec4(clamp(col,0.,1.),1.); }`;
const FS_PANT = FS_COMUN + `uniform sampler2D a; uniform float cuadro; float h(vec2 p){ vec3 q=fract(vec3(p.xyx)*.1031); q+=dot(q,q.yzx+33.33); return fract((q.x+q.y)*q.z); }
void main(){ vec3 c=texelFetch(a,ivec2(gl_FragCoord.xy),0).rgb; float d=h(gl_FragCoord.xy+cuadro)+h(gl_FragCoord.xy+cuadro+37.)-1.; o=vec4(c+d/255.,1.); }`;
// I420 bt709 limitado, empacado en RGBA (W/4 × 1.5H), con difuminado para que los degradados no hagan bandas
const FS_YUV = FS_COMUN + `uniform sampler2D a; uniform ivec2 tam; uniform float cuadro; float h(vec2 p){ vec3 q=fract(vec3(p.xyx)*.1031); q+=dot(q,q.yzx+33.33); return fract((q.x+q.y)*q.z); }
vec3 px(int x,int y){ return clamp(texelFetch(a,ivec2(min(x,tam.x-1),tam.y-1-min(y,tam.y-1)),0).rgb,0.,1.); }
float byt(int i){ int n=tam.x*tam.y; float d=h(vec2(float(i%tam.x),float(i/tam.x))+cuadro)+h(vec2(float(i%tam.x)+51.,float(i/tam.x))+cuadro*1.3)-1.;
 if(i<n){ vec3 c=px(i%tam.x,i/tam.x); return (16.+219.*dot(c,vec3(.2126,.7152,.0722))+d*.5)/255.; }
 i-=n; bool esV=i>=n/4; if(esV) i-=n/4; int w=tam.x/2, x=(i%w)*2, y=(i/w)*2; vec3 c=(px(x,y)+px(x+1,y)+px(x,y+1)+px(x+1,y+1))*.25; float l=dot(c,vec3(.2126,.7152,.0722));
 return (128.+224.*(esV?(c.r-l)/1.5748:(c.b-l)/1.8556)+d*.4)/255.; }
void main(){ ivec2 p=ivec2(gl_FragCoord.xy); int i=(p.y*(tam.x/4)+p.x)*4; o=floor(vec4(byt(i),byt(i+1),byt(i+2),byt(i+3))*255.+.5)/255.; }`;

class Grafico {
  constructor(cv, W, H, { ss = 1, dis = [1080, 1920], vista = false, semilla = 1 } = {}) {
    this.cv = cv; this.W = W; this.H = H; this.ss = ss; this.vista = vista; this.semilla = semilla;
    this.DW = dis[0]; this.DH = dis[1];           // medidas de diseño (lado corto 1080)
    cv.width = W; cv.height = H;
    const gl = this.gl = cv.getContext("webgl2", { alpha: false, antialias: false, depth: false, stencil: false, preserveDrawingBuffer: true, powerPreference: "high-performance" });
    if (!gl) throw new Error("Este equipo no tiene WebGL2: no se puede dibujar la vista previa.");
    if (!gl.getExtension("EXT_color_buffer_float")) gl.getExtension("EXT_color_buffer_half_float");
    gl.getExtension("OES_texture_float_linear");
    this.aniso = gl.getExtension("EXT_texture_filter_anisotropic");
    gl.getExtension("KHR_parallel_shader_compile"); this.pend = {}; this.progs = {}; this.tgts = {}; this.geos = {}; this.texs = [];
    this.MAXI = 6000; this.buf = new Float32Array(this.MAXI * 36); this.n = 0; this.lotes = [];
    this.vb = gl.createBuffer(); this.vao = gl.createVertexArray(); this.vacio = gl.createVertexArray();
    gl.bindVertexArray(this.vao); gl.bindBuffer(gl.ARRAY_BUFFER, this.vb); gl.bufferData(gl.ARRAY_BUFFER, this.buf.byteLength, gl.DYNAMIC_DRAW);
    for (let i = 0; i < 9; i++) { gl.enableVertexAttribArray(i); gl.vertexAttribPointer(i, 4, gl.FLOAT, false, 144, i * 16); gl.vertexAttribDivisor(i, 1); }
    gl.bindVertexArray(null);
    this.blanca = this.textura(null, 1, 1);
    this.M = ID; this.pila = []; this.seco = null; this.jit = [0, 0]; this.cuadro = 0; this.alfa = 1; this.ranura = 0; this.sello = "";
    this.camara({});
  }
  // ---- recursos
  // lanza la compilación sin esperarla: el controlador compila varios programas a la vez
  lanza(id, vs, fs) {
    if (this.progs[id] || this.pend[id]) return; const gl = this.gl, p = gl.createProgram(), s = [];
    for (const [t, f] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]]) { const sh = gl.createShader(t); gl.shaderSource(sh, f); gl.compileShader(sh); gl.attachShader(p, sh); s.push(sh); }
    gl.linkProgram(p); this.pend[id] = { p, s };
  }
  prog(id, vs, fs) {
    if (this.progs[id]) return this.progs[id];
    this.lanza(id, vs, fs); const { p, s } = this.pend[id], gl = this.gl; delete this.pend[id];
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error("shader " + id + ": " + s.map((x) => gl.getShaderInfoLog(x) || "").join(" ") + (gl.getProgramInfoLog(p) || ""));
    const u = {}; for (let i = 0, n = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS); i < n; i++) { const a = gl.getActiveUniform(p, i); u[a.name] = { l: gl.getUniformLocation(p, a.name), t: a.type }; }
    return (this.progs[id] = { p, u });
  }
  uni(P, vals) {
    const gl = this.gl; gl.useProgram(P.p); let k0 = 0;
    for (const k in vals) {
      const u = P.u[k], v = vals[k]; if (!u) continue;
      switch (u.t) {
        case gl.SAMPLER_2D: gl.activeTexture(gl.TEXTURE0 + k0); gl.bindTexture(gl.TEXTURE_2D, v); gl.uniform1i(u.l, k0++); break;
        case gl.FLOAT: gl.uniform1f(u.l, v); break; case gl.INT: gl.uniform1i(u.l, v); break;
        case gl.FLOAT_VEC2: gl.uniform2f(u.l, v[0], v[1]); break; case gl.INT_VEC2: gl.uniform2i(u.l, v[0], v[1]); break;
        case gl.FLOAT_VEC3: gl.uniform3f(u.l, v[0], v[1], v[2]); break; case gl.FLOAT_VEC4: gl.uniform4f(u.l, v[0], v[1], v[2], v[3] ?? 1); break;
        case gl.FLOAT_MAT4: gl.uniformMatrix4fv(u.l, false, v); break;
      }
    }
  }
  textura(fuente, w, h, { mips = true } = {}) {
    const gl = this.gl, t = gl.createTexture(); gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, t);
    gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true); gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.NONE);
    if (fuente) { gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, gl.RGBA, gl.UNSIGNED_BYTE, fuente); t.w = fuente.width; t.h = fuente.height; if (mips) gl.generateMipmap(gl.TEXTURE_2D); }
    else { gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, w, h, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array(w * h * 4).fill(255)); t.w = w; t.h = h; mips = false; }
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, mips ? gl.LINEAR_MIPMAP_LINEAR : gl.LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    if (this.aniso && mips) gl.texParameterf(gl.TEXTURE_2D, this.aniso.TEXTURE_MAX_ANISOTROPY_EXT, 8);
    if (fuente) this.texs.push(t);
    return t;
  }
  resubir(t, fuente) { const gl = this.gl; gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, t); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, gl.RGBA, gl.UNSIGNED_BYTE, fuente); }
  tgt(id, w, h, { prof = false } = {}) {
    w = max(1, Math.round(w)); h = max(1, Math.round(h));
    const k = this.tgts[id]; if (k && k.w === w && k.h === h) return k;
    const gl = this.gl; if (k) { gl.deleteTexture(k.t); gl.deleteFramebuffer(k.f); if (k.d) gl.deleteRenderbuffer(k.d); }
    const t = gl.createTexture(), f = gl.createFramebuffer(); let d = null;
    gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, t); gl.texStorage2D(gl.TEXTURE_2D, 1, gl.RGBA16F, w, h);
    for (const [a, b] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, a, b);
    gl.bindFramebuffer(gl.FRAMEBUFFER, f); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, t, 0);
    if (prof) { d = gl.createRenderbuffer(); gl.bindRenderbuffer(gl.RENDERBUFFER, d); gl.renderbufferStorage(gl.RENDERBUFFER, gl.DEPTH_COMPONENT24, w, h); gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.RENDERBUFFER, d); }
    return (this.tgts[id] = { t, f, w, h, d });
  }
  pase(P, dst, vals, w, h) {
    const gl = this.gl; gl.bindFramebuffer(gl.FRAMEBUFFER, dst ? dst.f : null); gl.viewport(0, 0, w ?? (dst ? dst.w : this.W), h ?? (dst ? dst.h : this.H));
    this.uni(P, vals); gl.bindVertexArray(this.vacio); gl.drawArrays(gl.TRIANGLES, 0, 3);
  }
  // ---- cámara y pila
  camara({ x = 0, y = 0, z = 0, rx = 0, ry = 0, rz = 0, zoom = 1, fov = 38 }) {
    this.lote = null;
    const D = this.DH / 2 / Math.tan(fov * TAU / 720), m0 = rot(rx, ry, rz), r = [m0[0], m0[3], m0[6], m0[1], m0[4], m0[7], m0[2], m0[5], m0[8]], sx = 2 * D / this.DW * zoom, sy = -2 * D / this.DH * zoom, n = D * 0.04, f = D * 7, dz = D + z; x += m0[6] * dz; y += m0[7] * dz; const pz = m0[8] * dz;
    const T = [-(r[0] * x + r[3] * y + r[6] * pz), -(r[1] * x + r[4] * y + r[7] * pz), -(r[2] * x + r[5] * y + r[8] * pz)];
    const A = -(f + n) / (f - n), B = -2 * f * n / (f - n), m = new Float32Array(16);
    for (let c = 0; c < 4; c++) { const vx = c < 3 ? r[c * 3] : T[0], vy = c < 3 ? r[c * 3 + 1] : T[1], vz = c < 3 ? r[c * 3 + 2] : T[2]; m[c * 4] = sx * vx; m[c * 4 + 1] = sy * vy; m[c * 4 + 2] = A * vz + (c === 3 ? B : 0); m[c * 4 + 3] = -vz; }
    this.vp = m; this.ojo = [x, y, pz]; this.D = D;
  }
  mete(m) { this.pila.push(this.M); this.M = mul(this.M, m); }
  saca() { this.M = this.pila.pop(); }
  // ---- instancias
  inst(kind, tex, x, y, w, h, o) {
    const s = o.s ?? 1, sx = (o.sx ?? 1) * s, sy = (o.sy ?? 1) * s, a = (o.a ?? 1) * this.alfa;
    if ((a <= 0.002 || !sx || !sy) && !this.seco) return;
    const M = this.M; let X0 = sx, X1 = 0, X2 = 0, Y0 = 0, Y1 = sy, Y2 = 0, z = o.z || 0;
    if (o.rx || o.ry || o.rz) { const r = rot(o.rx || 0, o.ry || 0, o.rz || 0); X0 = r[0] * sx; X1 = r[1] * sx; X2 = r[2] * sx; Y0 = r[3] * sy; Y1 = r[4] * sy; Y2 = r[5] * sy; }
    if (o.sesgo) { Y0 += X0 * o.sesgo; Y1 += X1 * o.sesgo; Y2 += X2 * o.sesgo; }
    if (o.ox || o.oy) { const ox = (o.ox || 0) * w, oy = (o.oy || 0) * h; x += ox - X0 * ox - Y0 * oy; y += oy - X1 * ox - Y1 * oy; z -= X2 * ox + Y2 * oy; }   // pivote (-.5..5)
    const Ox = M[0] * x + M[3] * y + M[6] * z + M[9], Oy = M[1] * x + M[4] * y + M[7] * z + M[10], Oz = M[2] * x + M[5] * y + M[8] * z + M[11];
    const ax = M[0] * X0 + M[3] * X1 + M[6] * X2, ay = M[1] * X0 + M[4] * X1 + M[7] * X2, az = M[2] * X0 + M[5] * X1 + M[8] * X2;
    const bx = M[0] * Y0 + M[3] * Y1 + M[6] * Y2, by = M[1] * Y0 + M[4] * Y1 + M[7] * Y2, bz = M[2] * Y0 + M[5] * Y1 + M[8] * Y2;
    if (this.seco) {
      if (o.quieto) return;
      const v = this.vp, L = this.seco, hw = w / 2, hh = h / 2, p = (px, py, pz) => { const cw = v[3] * px + v[7] * py + v[11] * pz + v[15]; L.push((v[0] * px + v[4] * py + v[8] * pz + v[12]) / cw, (v[1] * px + v[5] * py + v[9] * pz + v[13]) / cw); };
      L.push(a * (o.c ? o.c[3] ?? 1 : 1)); p(Ox - ax * hw - bx * hh, Oy - ay * hw - by * hh, Oz - az * hw - bz * hh); p(Ox + ax * hw + bx * hh, Oy + ay * hw + by * hh, Oz + az * hw + bz * hh);
      return;
    }
    if (this.n >= this.MAXI) this.vaciar();
    const usa = kind < 2 ? tex : null; let L = this.lote;
    if (!L || (usa && L.tex && L.tex !== usa)) { L = this.lote = { tex: usa, vp: this.vp, i: this.n, n: 0 }; this.lotes.push(L); } else if (usa) L.tex = usa;
    const b = this.buf; let i = this.n * 36; this.n++; L.n++;
    b[i++] = ax; b[i++] = ay; b[i++] = az; b[i++] = w; b[i++] = bx; b[i++] = by; b[i++] = bz; b[i++] = h; b[i++] = Ox; b[i++] = Oy; b[i++] = Oz; b[i++] = kind;
    const uv = o.uv || UV1; b[i++] = uv[0]; b[i++] = uv[1]; b[i++] = uv[2]; b[i++] = uv[3];
    const c = o.c || BLANCO, c2 = o.c2 || c; b[i++] = c[0]; b[i++] = c[1]; b[i++] = c[2]; b[i++] = (c[3] ?? 1) * (kind === 6 ? 1 : a); b[i++] = c2[0]; b[i++] = c2[1]; b[i++] = c2[2]; b[i++] = (c2[3] ?? 1) * (kind === 6 ? 1 : a);
    b[i++] = o.p0 ?? o.r ?? 0; b[i++] = o.p1 ?? o.borde ?? 0; b[i++] = o.p2 ?? o.difu ?? 0; b[i++] = o.ang ?? 0;
    const q = o.clip || CLIP0; b[i++] = q[0]; b[i++] = q[1]; b[i++] = q[2]; b[i++] = q[3];
    b[i++] = o.luz || 0; b[i++] = o.lod || 0; b[i++] = kind === 6 ? a : (o.barrido ?? 0); b[i++] = kind === 6 ? 0 : (o.abarrido || 0);
  }
  rect(x, y, w, h, o) { this.inst(2, null, x, y, w, h, o); }
  marco(x, y, w, h, o) { this.inst(3, null, x, y, w, h, o); }
  sombra(x, y, w, h, o) { this.inst(4, null, x, y, w, h, o); }
  arco(x, y, d, o) { this.inst(5, null, x, y, d, d, o); }
  brillo(x, y, w, h, o) { this.inst(7, null, x, y, w, h, { p0: 1.6, p1: 9, luz: 1, ...o }); }      // destello alargado
  halo(x, y, d, o) { this.inst(10, null, x, y, d, d, { p0: 5, luz: 1, ...o }); }
  circ(x, y, d, o) { this.inst(11, null, x, y, d, d * (o.achata || 1), o); }
  estrella(x, y, d, o) { this.inst(8, null, x, y, d, d, o); }
  trama(x, y, w, h, o) { this.inst(9, null, x, y, w, h, o); }
  sesgado(x, y, w, h, sk, o) { this.inst(12, null, x, y, w, h, { ...o, p0: sk }); }
  linea(x0, y0, x1, y1, g, o) { const dx = x1 - x0, dy = y1 - y0; this.inst(2, null, (x0 + x1) / 2, (y0 + y1) / 2, Math.hypot(dx, dy) + (o.punta ?? g), g, { r: g / 2, rz: Math.atan2(dy, dx), ...o }); }
  imagen(tex, x, y, w, h, o = {}) {            // cubre la caja recortando (cover)
    const kx = tex.w / tex.h, kb = w / h; let uv = UV1; const z = o.acerca || 1, px = o.px || 0, py = o.py || 0;
    if (!o.entera) { let uw = 1, uh = 1; if (kx > kb) uw = kb / kx; else uh = kx / kb; uw /= z; uh /= z; const cx = 0.5 + px * (1 - uw) / 2, cy = 0.5 + py * (1 - uh) / 2; uv = [cx - uw / 2, cy - uh / 2, cx + uw / 2, cy + uh / 2]; }
    this.inst(1, tex, x, y, w, h, { ...o, uv, c2: o.suma || CERO, ang: 0 });
  }
  vidrio(x, y, w, h, o) { if (!this.seco) { this.vaciar(); this.difuminar(); } this.inst(6, null, x, y, w, h, { p0: o.r ?? 40, p1: o.bisel ?? 26, p2: o.filo ?? 0.35, ...o }); }
  vaciar() {
    const gl = this.gl; if (this.n && !this.seco) {
      const P = this.prog("q", VS_Q, FS_Q); gl.bindFramebuffer(gl.FRAMEBUFFER, this.dst.f); gl.viewport(0, 0, this.vw, this.vh);
      gl.bindVertexArray(this.vao); gl.bindBuffer(gl.ARRAY_BUFFER, this.vb); gl.bufferSubData(gl.ARRAY_BUFFER, 0, this.buf.subarray(0, this.n * 36));
      gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); gl.disable(gl.DEPTH_TEST);
      for (const L of this.lotes) if (L.n) {
        this.uni(P, { t0: L.tex || this.blanca, t1: this.borroso ? this.borroso.t : this.blanca, vp: L.vp, jit: this.jit, res: [this.vw, this.vh] });
        for (let i = 0; i < 9; i++) gl.vertexAttribPointer(i, 4, gl.FLOAT, false, 144, i * 16 + L.i * 144);
        gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, L.n);
      }
      gl.disable(gl.BLEND); gl.bindVertexArray(null);
    }
    this.n = 0; this.lotes = []; this.lote = null;
  }
  difuminar() {                                  // copia borrosa de lo ya dibujado (para el vidrio)
    const PB = this.prog("baja", VS_F, FS_BAJA), PS = this.prog("sube", VS_F, FS_SUBE), w = this.dst.w, h = this.dst.h, e = [4, 8, 16].map((k, i) => this.tgt("v" + i, this.W / k, this.H / k));
    this.pase(PB, e[0], { a: this.dst.t, px: [1.6 * this.vw / this.W / w, 1.6 * this.vh / this.H / h], esc: [this.vw / w, this.vh / h], umbral: 0 });
    this.pase(PB, e[1], { a: e[0].t, px: [1 / e[0].w, 1 / e[0].h], esc: [1, 1], umbral: 0 }); this.pase(PB, e[2], { a: e[1].t, px: [1 / e[1].w, 1 / e[1].h], esc: [1, 1], umbral: 0 });
    const f1 = this.tgt("vf1", e[1].w, e[1].h), neg = this.tgt("neg", 1, 1); this.pase(PS, f1, { a: e[2].t, b: neg.t, px: [1 / e[2].w, 1 / e[2].h], k: 1 });
    this.borroso = f1;
  }
  // ---- fondo GLSL (se dibuja una vez por cuadro y escena, a tamaño de salida)
  fondo(id, glsl, u, t) {
    if (this.seco && !this.lanzando) return;
    const src = FS_COMUN + GL_RUIDO + "uniform vec2 res; uniform float t; uniform vec4 A,B,C,D,U,V;\n" + glsl + "\nvoid main(){ vec2 p=(uv-.5)*res/min(res.x,res.y); o=vec4(pinta(uv,p),1.); }";
    if (this.seco) { this.lanza("f_" + id, VS_F, src); return; }
    this.vaciar();
    const P = this.prog("f_" + id, VS_F, src);
    const T = this.tgt("fondo" + this.ranura, this.W, this.H), z = [0, 0, 0, 1];
    if (T.sello !== this.sello + id) { this.pase(P, T, { res: [this.W, this.H], t, A: u.A || z, B: u.B || z, C: u.C || z, D: u.D || z, U: u.U || z, V: u.V || z }); T.sello = this.sello + id; }
    this.pase(this.prog("copia", VS_F, FS_COPIA), this.dst, { a: T.t, esc: [1, 1] }, this.vw, this.vh);
  }
  limpiar(c) { if (this.seco) return; this.vaciar(); const gl = this.gl; gl.bindFramebuffer(gl.FRAMEBUFFER, this.dst.f); gl.clearColor(c[0], c[1], c[2], 1); gl.clear(gl.COLOR_BUFFER_BIT); }
  // ---- malla: caja redondeada extruida con bisel (teléfono, tarjetas gruesas, monedas)
  cajaR(w, h, d, r, bis) {
    const k = [w, h, d, r, bis].join(); if (this.geos[k]) return this.geos[k];
    const gl = this.gl, N = 14, B = 6, per = [], V = [], I = [], an = [];
    for (let q = 0; q < 4; q++) for (let i = 0; i <= N; i++) { const a = (q + i / N) * TAU / 4; per.push([(q === 0 || q === 3 ? 1 : -1) * (w / 2 - r), (q < 2 ? 1 : -1) * (h / 2 - r), cos(a), sin(a)]); }
    for (let s = 0; s <= B; s++) { const a = s / B * TAU / 4; an.push([bis * (1 - sin(a)), d / 2 - bis * (1 - cos(a)), sin(a), cos(a)]); }
    const full = [...an, ...an.slice().reverse().map(([i, z, nr, nz]) => [i, -z, nr, -nz])], M = per.length;
    for (const [ins, z, nr, nz] of full) for (const [cx, cy, ux, uy] of per) V.push(cx + ux * (r - ins), cy + uy * (r - ins), z, ux * nr, uy * nr, nz);
    for (let s = 0; s < full.length - 1; s++) for (let i = 0; i < M; i++) { const a = s * M + i, b = s * M + (i + 1) % M; I.push(a, b, a + M, b, b + M, a + M); }
    for (const [z, nz, s0] of [[d / 2, 1, 0], [-d / 2, -1, full.length - 1]]) { const c = V.length / 6; V.push(0, 0, z, 0, 0, nz); for (let i = 0; i < M; i++) { const j = (s0 * M + i) * 6; V.push(V[j], V[j + 1], z, 0, 0, nz); } for (let i = 0; i < M; i++) I.push(c, c + 1 + i, c + 1 + (i + 1) % M); }
    const vao = gl.createVertexArray(); gl.bindVertexArray(vao); gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(V), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 24, 0); gl.enableVertexAttribArray(1); gl.vertexAttribPointer(1, 3, gl.FLOAT, false, 24, 12);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, new Uint16Array(I), gl.STATIC_DRAW); gl.bindVertexArray(null);
    return (this.geos[k] = { vao, n: I.length, w, h, d });
  }
  malla(geo, m, { c = BLANCO, rug = 0.35, metal = 0, luz = 1, A = [1, 1, 1], B = [1, 1, 1], nueva = true } = {}) {
    if (this.seco) { const S = this.M; this.M = mul(S, m); this.inst(2, null, 0, 0, geo.w, geo.h, {}); this.M = S; this.hayMalla = true; return; }
    this.vaciar(); const gl = this.gl, w = mul(this.M, m), mm = new Float32Array([w[0], w[1], w[2], 0, w[3], w[4], w[5], 0, w[6], w[7], w[8], 0, w[9], w[10], w[11], 1]);
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.dst.f); gl.viewport(0, 0, this.vw, this.vh); gl.enable(gl.DEPTH_TEST); gl.depthMask(true); if (nueva) { gl.clearDepth(1); gl.clear(gl.DEPTH_BUFFER_BIT); }
    this.uni(this.prog("m", VS_M, FS_M), { vp: this.vp, mm, jit: this.jit, ojo: this.ojo, col: [pow(c[0], 2.2), pow(c[1], 2.2), pow(c[2], 2.2), c[3] ?? 1], mat: [rug, metal, luz], luzA: A, luzB: B });
    gl.bindVertexArray(geo.vao); gl.drawElements(gl.TRIANGLES, geo.n, gl.UNSIGNED_SHORT, 0); gl.disable(gl.DEPTH_TEST); gl.bindVertexArray(null);
  }
  soltar() { const gl = this.gl; for (const t of this.texs) gl.deleteTexture(t); this.texs = []; for (const k in this.tgts) this.tgts[k].sello = null; }
}
