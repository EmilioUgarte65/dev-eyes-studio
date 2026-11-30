# -*- coding: utf-8 -*-
"""Lo que se le enseña a una IA para que dibuje y anime cualquier cosa (≤ 1400 tokens)."""
from __future__ import annotations

_P = '''Dibuja UN objeto animado en JSON. El motor pone volumen y sombra. Centro 0,0; y hacia ABAJO; "caja":[ancho,alto] cubre todo (200-600).
{"id","descripcion","caja","params":{"color":"marca","texto":"2x1"} ("$color-2","$texto"),"partes":[],"estados":{},"sonidos":{"entra":"pop"}}; sonidos: pop swish golpe whoosh impacto boom
PARTE {id,de:padre,pos,piv:[x,y],rot,z,fig:[],anim:{canal:op}}; orden = atrás→adelante.
FIG: ["rect",cx,cy,w,h,{r}] ["elipse",cx,cy,rx,ry] ["circulo",cx,cy,r] ["poligono",[x,y…],{r}] ["ruta","M0 0C…Q…L…Z"] ["linea",[x,y…],grosor] ["curva",[x,y…],grosor,{cerrada}] ["estrella",cx,cy,r,puntas,hundido] ["arco",cx,cy,r,a0,a1,grosor] ["raya",x0,y0,x1,y1,grosor] (velocidad) ["texto","x",cx,cy,tam,{f,w}]. Opc c,c2,radial,b+g (borde),s (volumen 0-1),rot,agujeros:[fig].
COLOR (texto): marca marca2 tinta papel blanco negro crema rojo naranja amarillo verde azul celeste morado rosa cafe madera gris acero oro piel1-6 hoja; +2 claro, -2 oscuro, /0.5 alfa, #hex.
CANAL x y rot s sx sy a rx ry nivel k corre: se SUMA (s,a: -1 = nada). OP ["osc",amp,hz,fase] ["viento",amp] ["resorte",desde,t0,hz,freno] ["golpe",amp,t0,hz] ["clave",[[t,v]…]] ["lin",vel] ["sigue",k,retraso] (arrastre del padre) ["pulso",amp] ["voz",amp].
GENERADORES en la parte: repite{n,en:linea|circulo|rejilla|curva|cilindro,dx,dy,r,curva,desfase,letras,colores} (fig con "{i}" y c:"{c}"; desfase = cascada; cilindro+corre: rodea un cuerpo redondo); cuerda{de,a,comba,c,cadena,cuelga:{n,fig,letras,colores,brilla}}; tela{w,h,sujeta:arriba|izquierda}; brazo{de,a,largo,grosor:[a,b],c,codo:±1} (IK; puntos [x,y], "@parte:x,y"; mano = parte con en_brazo:id); cara{sep,r,y,estilo:grandes|puntos,boca:{w,y}}; liquido{forma:fig,nivel,c}; vapor{n,alto}; emisor{forma:confeti|gota|chispa|humo|hoja|corazon|moneda|estrella|nota,n,vida,vel,disp,g,desde,c,continuo,luz,hacia:{texto,w}}; morfo{de:fig,a:fig,c} con canal k; ventana:[cx,cy,w,h]; grueso; brilla{k,halo,c}.
ESTADOS entra, reposo, sale, "accion:verbo": {dur,todo:{canal:op},partes:{id:{canal:op}},emite:[emisor+de:"@parte",en],rompe:[ids],queda} (sin queda regresa).
OFICIO: llena la caja; 8-25 partes; 3-4 colores; reposo vivo; anticipa-exagera-asienta. Brazos: de:"@torso:±70,-60" (hombro), largo = 1.15×distancia (codo). Ráfaga: n 60, sin vel/desde.
EJEMPLO objeto:
{"id":"caja_regalo","descripcion":"caja de regalo que se abre","caja":[300,360],"params":{"color":"marca"},"partes":[{"id":"cuerpo","fig":[["rect",0,80,210,160,{"r":14,"c":"$color"}]]},{"id":"tapa","piv":[-115,0],"fig":[["rect",0,-16,240,56,{"r":12,"c":"$color+1"}]],"anim":{"rot":["viento",0.02]}},{"id":"mono","de":"tapa","pos":[0,-44],"fig":[["ruta","M0 0C-70 -70 -110 -10 0 0Z",{"c":"amarillo"}]],"anim":{"rot":["sigue",0.8,0.1]}}],"estados":{"accion:abre":{"dur":2,"queda":true,"partes":{"tapa":{"rot":["clave",[[0,0],[0.15,0.1],[0.45,-1.9]]]}},"emite":[{"forma":"confeti","n":60,"en":0.3}]}}}
EJEMPLO personaje:
{"id":"nube_feliz","descripcion":"nube que saluda","caja":[420,360],"partes":[{"id":"b2","brazo":{"de":[120,20],"a":[180,80],"largo":130,"grosor":[26,20],"c":"blanco-1","codo":-1}},{"id":"mano","en_brazo":"b2","fig":[["circulo",0,0,24,{"c":"blanco"}]]},{"id":"cuerpo","piv":[0,80],"fig":[["curva",[-150,60,-160,-10,-60,-80,60,-90,165,0,140,70],4,{"cerrada":true,"c":"blanco","c2":"celeste+1"}]],"anim":{"sy":["osc",0.03,0.5]}},{"id":"rostro","de":"cuerpo","cara":{"sep":80,"r":20,"y":-10,"estilo":"grandes","boca":{"w":60,"y":44}}}],"estados":{"accion:saluda":{"dur":1.4,"partes":{"b2":{"x":["osc",40,1.8],"y":["clave",[[0,0],[0.2,-150]]]}}}}}'''

_EST = {"papel": "El estilo es papel recortado: formas planas y simples, sin detalles finos.", "lujo": "Estilo de línea dorada: siluetas limpias y pocas figuras.",
        "neon": "Estilo de tubos de neón: contornos claros, pocas figuras rellenas.", "geometrico": "Estilo plano: figuras geométricas puras.",
        "caricatura": "Caricatura: formas infladas, exageradas, acciones muy físicas.", "comic": "Cómic: formas con carácter, acciones exageradas."}


def prompt(estilo: str | None = None) -> str:
    return _P + ("\n" + _EST[estilo] if estilo in _EST else "")


def ejemplos() -> list[dict]:
    """Los dos ejemplos del texto (se prueban: lo que se enseña tiene que servir)."""
    import json
    a, b = _P.split("EJEMPLO objeto:\n")[1].split("\nEJEMPLO personaje:\n")
    return [json.loads(a), json.loads(b)]
