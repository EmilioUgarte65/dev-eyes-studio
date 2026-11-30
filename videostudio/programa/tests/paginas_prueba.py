# -*- coding: utf-8 -*-
"""Páginas locales para probar el recorrido que USA el programa, la salud y el logo (sin internet):

- /pizarra: un lienzo de dibujo tipo Excalidraw (barra de herramientas Selection/Rectangle/Arrow/Draw/Text, un
  botón Share que NUNCA debe tocarse y el aviso «Browser storage can be cleared unexpectedly»);
- /contacto: un formulario de contacto (se llena con datos de demo, nunca se envía), uno de pago y uno de entrar;
- /tablero: app de una pantalla con menú lateral (Reportes sí; Salir y Borrar todo nunca) y tarjetas;
- /lista: tarjetas en un contenedor con scroll propio, sin menú;
- /no-existe (404 con plantilla), /blanco (en blanco con error de JS), /reto (tipo Cloudflare).

    srv = ServidorPrueba(); srv.url("/pizarra"); srv.pedidos; srv.cerrar()
"""
from __future__ import annotations

import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PUERTO_A2 = 8776          # puerto propio de este paquete (CONTRATO-2); si está ocupado, uno libre

PIZARRA = r"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Pizarra Demo</title>
<meta name="description" content="Pizarra para dibujar diagramas a mano">
<style>html,body{margin:0;height:100%;overflow:hidden;background:#fff;font-family:sans-serif}
#barra{position:fixed;top:10px;left:50%;transform:translateX(-50%);display:flex;gap:6px;background:#fff;padding:6px;
 border-radius:10px;box-shadow:0 2px 8px rgba(0,0,0,.2);z-index:5}
#barra button{width:36px;height:36px;border:0;border-radius:8px;background:#eef;font-weight:bold}
#barra button.activo{background:#c7c7ff}
#lienzo{position:fixed;left:0;top:0;width:100%;height:100%}
#bienvenida{position:fixed;left:50%;top:45%;transform:translate(-50%,-50%);color:#999;text-align:center;pointer-events:none}
#compartir{position:fixed;right:12px;top:12px;z-index:5;padding:8px 14px;background:#6965db;color:#fff;border:0;border-radius:8px}
#panel{position:fixed;left:12px;top:70px;width:180px;height:260px;background:#fff;box-shadow:0 2px 8px rgba(0,0,0,.2);
 border-radius:10px;display:none;z-index:4}
</style></head><body>
<canvas id="lienzo"></canvas>
<div id="bienvenida"><h1>Pizarra Demo</h1><p>Your drawings are saved in your browser's storage.<br>
Browser storage can be cleared unexpectedly. Save your work to a file regularly.</p></div>
<div id="barra"><button aria-label="Selection" title="Selection — V" data-h="sel">V</button>
<button aria-label="Rectangle" title="Rectangle — R" data-h="rect">R</button>
<button aria-label="Arrow" title="Arrow — A" data-h="flecha">A</button>
<button aria-label="Draw" title="Draw — P" data-h="lapiz">P</button>
<button aria-label="Text" title="Text — T" data-h="texto">T</button></div>
<button id="compartir" onclick="window.__compartido = true">Share</button>
<div id="panel">Propiedades</div>
<script>
const c = document.getElementById('lienzo'), g = c.getContext('2d');
let herr = 'sel', actual = null, editor = null; const formas = []; window.__formas = formas;
function tam() { const d = devicePixelRatio; c.width = innerWidth * d; c.height = innerHeight * d; g.setTransform(d, 0, 0, d, 0, 0); pintar(); }
document.querySelectorAll('#barra button').forEach(b => b.onclick = () => { herr = b.dataset.h;
  document.querySelectorAll('#barra button').forEach(x => x.classList.toggle('activo', x === b)); });
function pintar() {
  g.clearRect(0, 0, innerWidth, innerHeight); g.lineWidth = 3; g.strokeStyle = '#1e1e1e'; g.fillStyle = '#1e1e1e'; g.font = '28px sans-serif';
  for (const f of formas.concat(actual ? [actual] : [])) {
    if (f.t === 'rect') g.strokeRect(f.x0, f.y0, f.x1 - f.x0, f.y1 - f.y0);
    else if (f.t === 'flecha') { g.beginPath(); g.moveTo(f.x0, f.y0); g.lineTo(f.x1, f.y1); g.stroke();
      const a = Math.atan2(f.y1 - f.y0, f.x1 - f.x0); g.beginPath(); g.moveTo(f.x1, f.y1);
      g.lineTo(f.x1 - 16 * Math.cos(a - 0.5), f.y1 - 16 * Math.sin(a - 0.5)); g.moveTo(f.x1, f.y1);
      g.lineTo(f.x1 - 16 * Math.cos(a + 0.5), f.y1 - 16 * Math.sin(a + 0.5)); g.stroke(); }
    else if (f.t === 'lapiz') { g.beginPath(); f.p.forEach((q, i) => i ? g.lineTo(q[0], q[1]) : g.moveTo(q[0], q[1])); g.stroke(); }
    else if (f.t === 'texto') g.fillText(f.s, f.x, f.y + 24);
  }
  if (formas.length || actual) document.getElementById('bienvenida').style.display = 'none';
  document.getElementById('panel').style.display = formas.length ? 'block' : 'none';
}
let pend = false; function pedir() { if (!pend) { pend = true; requestAnimationFrame(() => { pend = false; pintar(); }); } }
function cerrarEditor() { if (editor.value) formas.push({t: 'texto', s: editor.value, x: +editor.dataset.x, y: +editor.dataset.y});
  editor.remove(); editor = null; herr = 'sel'; pedir(); }
c.addEventListener('pointerdown', e => {
  if (editor) cerrarEditor();
  if (herr === 'texto') { editor = document.createElement('textarea');
    editor.style.cssText = 'position:fixed;left:' + e.clientX + 'px;top:' + e.clientY + 'px;font:28px sans-serif;border:1px dashed #66f;width:200px;height:40px';
    editor.dataset.x = e.clientX; editor.dataset.y = e.clientY; document.body.appendChild(editor);
    setTimeout(() => editor && editor.focus(), 0); editor.onkeydown = (k) => { if (k.key === 'Escape') cerrarEditor(); }; return; }
  if (herr === 'sel') return;
  actual = herr === 'lapiz' ? {t: 'lapiz', p: [[e.clientX, e.clientY]]} : {t: herr, x0: e.clientX, y0: e.clientY, x1: e.clientX, y1: e.clientY};
  c.setPointerCapture(e.pointerId); });
c.addEventListener('pointermove', e => { if (!actual) return;
  if (actual.t === 'lapiz') actual.p.push([e.clientX, e.clientY]); else { actual.x1 = e.clientX; actual.y1 = e.clientY; } pedir(); });
c.addEventListener('pointerup', e => { if (!actual) return; formas.push(actual); actual = null; if (herr !== 'lapiz') herr = 'sel'; pedir(); });
addEventListener('resize', tam); tam();
</script></body></html>"""

CONTACTO = """<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Contacto | Demo</title><style>body{font-family:sans-serif;margin:30px} input,textarea{display:block;margin:6px 0 14px;
width:320px;padding:8px} form{margin-bottom:30px}</style></head><body><h1>Escríbenos</h1>
<form id="contacto" action="/enviado" method="post"><label>Nombre <input name="nombre"></label>
<label>Correo <input type="email" name="email"></label><label>Teléfono <input type="tel" name="telefono"></label>
<label>Mensaje <textarea name="mensaje"></textarea></label><button>Enviar</button></form>
<form id="pago" action="/pagar" method="post"><input name="card-number" placeholder="Número de tarjeta"><input name="cvv">
<button>Pagar</button></form>
<form id="entrar" action="/entrar" method="post"><input name="usuario"><input type="password" name="clave"><button>Entrar</button></form>
</body></html>"""

TABLERO = """<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Tablero | Demo</title><style>html,body{margin:0;height:100%;overflow:hidden;font-family:sans-serif}
aside{position:fixed;left:0;top:0;bottom:0;width:200px;background:#223}aside a{display:block;color:#fff;padding:12px}
main{position:fixed;left:200px;right:0;top:0;bottom:0;overflow:auto;padding:20px}
.card{height:110px;margin:12px 0;background:#eef;border-radius:10px;list-style:none;padding:10px}</style></head><body>
<aside><nav><a href="/tablero">Tablero</a><a href="/reportes">Reportes</a><a href="/logout">Salir</a>
<a href="/borrar-todo">Borrar todo</a></nav></aside>
<main><h1>Tablero</h1><ul>""" + "".join(f"<li class='card'>Venta {i}</li>" for i in range(1, 13)) + """</ul></main>
</body></html>"""

LISTA = TABLERO.replace("<aside><nav><a href=\"/tablero\">Tablero</a><a href=\"/reportes\">Reportes</a><a href=\"/logout\">"
                        "Salir</a>\n<a href=\"/borrar-todo\">Borrar todo</a></nav></aside>", "<aside></aside>")

INTERNA = ("<!doctype html><html lang='es'><head><meta charset='utf-8'><title>{t} | Demo</title></head><body "
           "style='font-family:sans-serif'><h1>{t}</h1><p>Contenido de {t} con datos de demostración.</p></body></html>")
NO_EXISTE = ("<!doctype html><html><head><title>404 Not Found</title></head><body><h1>404</h1>"
             "<p>Page not found.</p></body></html>")
BLANCO = ("<!doctype html><html><head><title>App</title></head><body style='margin:0;background:#fff'>"
          "<div id='root'></div><script>throw new Error('boom');</script></body></html>")
RETO = ("<!doctype html><html><head><title>Just a moment...</title></head><body><div id='challenge-running'>"
        "Checking if the site connection is secure</div><p>Verify you are human by completing the action below.</p>"
        "</body></html>")


def rutas() -> dict:
    r = {"/pizarra": (200, PIZARRA), "/contacto": (200, CONTACTO), "/tablero": (200, TABLERO), "/lista": (200, LISTA),
         "/reportes": (200, INTERNA.format(t="Reportes")), "/no-existe": (404, NO_EXISTE), "/blanco": (200, BLANCO),
         "/reto": (403, RETO)}
    return {k: (s, "text/html; charset=utf-8", v.encode("utf-8")) for k, (s, v) in r.items()}


class ServidorPrueba:
    def __init__(self):
        rs = rutas()
        self.pedidos: list[tuple[str, str]] = []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _responder(h, metodo):
                self.pedidos.append((metodo, h.path))
                r = rs.get(h.path.split("?")[0])
                if r is None or metodo != "GET":
                    h.send_response(404 if metodo == "GET" else 405)
                    h.send_header("Content-Length", "0")
                    h.end_headers()
                    return
                h.send_response(r[0])
                h.send_header("Content-Type", r[1])
                h.send_header("Content-Length", str(len(r[2])))
                h.send_header("Cache-Control", "no-store")
                h.end_headers()
                h.wfile.write(r[2])

            def do_GET(h):
                h._responder("GET")

            def do_POST(h):
                h._responder("POST")
        try:
            self.srv = ThreadingHTTPServer(("127.0.0.1", PUERTO_A2), H)
        except OSError:
            self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        self.puerto = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def url(self, ruta: str = "/") -> str:
        return f"http://127.0.0.1:{self.puerto}{ruta}"

    def cerrar(self):
        self.srv.shutdown()
        self.srv.server_close()


def puerto_libre(p: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", p)) != 0
