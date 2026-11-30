"""Pruebas del cerebro con un CLI simulado (no gastan tokens).

    python -m unittest discover -s videostudio/brain/tests -t .
"""
import json
import os
import subprocess
import tempfile
import unittest
from unittest import mock

from videostudio.brain import cli_claude as cc
from videostudio.brain import planificador as pl

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
SCHEMA_REAL = os.path.join(RAIZ, "videostudio", "schema", "plan.schema.json")
SCHEMA_MIN = os.path.join(RAIZ, "videostudio", "brain", "ejemplos", "plan_minimo.schema.json")
SCHEMA = SCHEMA_REAL if os.path.isfile(SCHEMA_REAL) else SCHEMA_MIN
PLAN = os.path.join(RAIZ, "videostudio", "brain", "ejemplos", "plan_juguete.json")


def _leer_plan():
    with open(PLAN, encoding="utf-8") as f:
        return json.load(f)


def _salida(result="", structured=None, is_error=False, subtype="success", costo=0.01):
    d = {"type": "result", "subtype": subtype, "is_error": is_error, "result": result,
         "total_cost_usd": costo, "num_turns": 1,
         "usage": {"input_tokens": 1000, "output_tokens": 200, "cache_read_input_tokens": 0,
                   "cache_creation_input_tokens": 0, "output_tokens_details": {"thinking_tokens": 50}},
         "modelUsage": {"claude-sonnet-5": {}}}
    if structured is not None:
        d["structured_output"] = structured
    return subprocess.CompletedProcess([], 0, json.dumps(d), "")


class CLIMock:
    """Devuelve respuestas en orden y guarda los prompts (stdin) y argumentos recibidos."""

    def __init__(self, *respuestas):
        self.respuestas = list(respuestas)
        self.llamadas = []

    def __call__(self, cmd, input=None, **kw):
        self.llamadas.append({"cmd": cmd, "prompt": input})
        r = self.respuestas.pop(0)
        if isinstance(r, BaseException):
            raise r
        return r


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.env = mock.patch.dict(os.environ, {"DEVEYES_LOG_DIR": self.tmp,   # proveedor: Claude (no el de Ajustes)
                                                "DEVEYES_CEREBRO_CONFIG": os.path.join(self.tmp, "cerebro.json")})
        self.env.start()
        self.sleep = mock.patch.object(cc.time, "sleep", lambda s: None)
        self.sleep.start()

    def tearDown(self):
        self.env.stop()
        self.sleep.stop()

    def correr(self, mock_cli, fn, *a, **kw):
        with mock.patch.object(cc.subprocess, "run", mock_cli):
            return fn(*a, _cli="claude-falso", **kw)


class TestJSON(unittest.TestCase):
    def test_extraer(self):
        self.assertEqual(cc.extraer_json('```json\n{"a":1}\n```'), {"a": 1})
        self.assertEqual(cc.extraer_json('Aquí va: {"a":[1,2]} listo'), {"a": [1, 2]})
        with self.assertRaises(ValueError):
            cc.extraer_json("sin json")

    def test_patch_simple_igual_a_jsonpatch(self):
        plan = _leer_plan()
        ops = [{"op": "replace", "path": "/overlays/1/texto", "value": "SIEMPRE NUEVO"},
               {"op": "add", "path": "/sfx/-", "value": {"tipo": "whoosh", "t": 3.8}},
               {"op": "remove", "path": "/timeline/2/tomas/0/desenfoque"},
               {"op": "move", "from": "/overlays/0", "path": "/overlays/2"}]
        a = pl._aplicar_patch_simple(json.loads(json.dumps(plan)), ops)
        b = pl.aplicar_patch(plan, ops)
        self.assertEqual(a, b)
        self.assertEqual(plan["overlays"][1]["texto"], "CADA NIVEL ES ÚNICO")  # original intacto


class TestEjecutar(Base):
    def test_ok_y_flags_baratas(self):
        m = CLIMock(_salida('{"ok": true}'))
        r = self.correr(m, cc.ejecutar_claude, "hola", modelo="haiku")
        self.assertEqual(r["json"], {"ok": True})
        self.assertEqual(r["uso"]["entrada"], 1000)
        cmd = m.llamadas[0]["cmd"]
        for flag in ("-p", "--output-format", "--system-prompt", "--tools", "--safe-mode",
                     "--no-session-persistence", "--model"):
            self.assertIn(flag, cmd)
        self.assertEqual(cmd[cmd.index("--tools") + 1], "")          # sin herramientas
        self.assertEqual(m.llamadas[0]["prompt"], "hola")             # prompt por stdin
        with open(cc.ruta_log(), encoding="utf-8") as f:
            ev = json.loads(f.readlines()[-1])
        self.assertTrue(ev["ok"])
        self.assertEqual(ev["costo_usd"], 0.01)

    def test_adjuntos_habilitan_read(self):
        img = os.path.join(self.tmp, "m.jpg")
        with open(img, "wb") as f:
            f.write(b"x")
        m = CLIMock(_salida("{}"))
        self.correr(m, cc.ejecutar_claude, "mira", archivos_adjuntos=[img])
        cmd = m.llamadas[0]["cmd"]
        self.assertEqual(cmd[cmd.index("--tools") + 1], "Read")
        self.assertIn("--add-dir", cmd)
        self.assertIn(img, m.llamadas[0]["prompt"])

    def test_reintento_json_corto(self):
        schema = {"type": "object", "required": ["x"]}
        m = CLIMock(_salida("no es json"), _salida('{"x": 1}'))
        r = self.correr(m, cc.ejecutar_claude, "PROMPT LARGO " * 100, schema=schema)
        self.assertEqual(r["json"], {"x": 1})
        self.assertEqual(r["intentos"], 2)
        self.assertNotIn("PROMPT LARGO", m.llamadas[1]["prompt"])  # el reintento no reenvía el contexto
        self.assertAlmostEqual(r["costo_usd"], 0.02)

    def test_schema_no_cumplido(self):
        schema = {"type": "object", "required": ["x"]}
        m = CLIMock(_salida('{"y": 1}'), _salida('{"y": 2}'))
        with self.assertRaises(cc.ClaudeRespuestaInvalida):
            self.correr(m, cc.ejecutar_claude, "p", schema=schema)

    def test_structured_output(self):
        m = CLIMock(_salida('{"a":1}', structured={"a": 1}))
        r = self.correr(m, cc.ejecutar_claude, "p", schema={"type": "object"}, schema_en_cli=True)
        self.assertEqual(r["json"], {"a": 1})
        self.assertIn("--json-schema", m.llamadas[0]["cmd"])

    def test_errores_claros(self):
        casos = [
            (subprocess.CompletedProcess([], 1, "", "Invalid API key · Please run /login"), cc.ClaudeSinSesion),
            (_salida("Claude AI usage limit reached|1759160000", is_error=True), cc.ClaudeLimiteUso),
            (_salida("", is_error=True, subtype="error_max_budget_usd"), cc.ClaudePresupuesto),
            (FileNotFoundError("no existe"), cc.ClaudeNoInstalado),
        ]
        for resp, clase in casos:
            with self.subTest(clase=clase.__name__):
                with self.assertRaises(clase) as ctx:
                    self.correr(CLIMock(resp), cc.ejecutar_claude, "p")
                self.assertTrue(str(ctx.exception))

    def test_timeout_reintenta_una_vez(self):
        to = subprocess.TimeoutExpired("claude", 5)
        with self.assertRaises(cc.ClaudeTimeout):
            self.correr(CLIMock(to, to), cc.ejecutar_claude, "p", timeout=5)
        m = CLIMock(to, _salida("{}"))
        self.assertEqual(self.correr(m, cc.ejecutar_claude, "p")["json"], {})

    def test_sobrecarga_reintenta(self):
        m = CLIMock(_salida("API Error: 529 overloaded", is_error=True), _salida('{"a":2}'))
        self.assertEqual(self.correr(m, cc.ejecutar_claude, "p")["json"], {"a": 2})

    def test_no_instalado_sin_cli(self):
        with mock.patch.dict(os.environ, {"DEVEYES_CLAUDE_CLI": ""}), \
                mock.patch.object(cc.shutil, "which", lambda n: None), \
                mock.patch.object(cc.glob, "glob", lambda p: []), \
                mock.patch.object(cc.os.path, "isfile", lambda p: False):
            with self.assertRaises(cc.ClaudeNoInstalado):
                cc.localizar_claude()


class TestPlanificador(Base):
    def _analisis(self):
        return {"version": "de-analisis/1.0", "carpeta_salida": self.tmp, "medios": [
            {"id": "A", "tipo": "video", "ruta": "C:\\v\\a.mp4", "nombre": "a.mp4", "dur": 300.0,
             "analisis": {"w": 1502, "h": 604, "fps": 30, "dur": 300.0, "n_escenas": 2, "muertos": [],
                          "segmentos": [{"id": "A#001", "t0": 0, "t1": 150, "punt": 0.8, "mov": 0.5, "pico": 20},
                                        {"id": "A#002", "t0": 150, "t1": 300, "punt": 0.4, "mov": 0.2, "pico": 160}],
                          "mosaicos": []}},
            {"id": "M1", "tipo": "audio", "ruta": "C:\\m\\x.wav", "nombre": "x.wav", "dur": 180.0,
             "analisis": {"dur": 180.0, "bpm": 120.0, "primer_beat": 0.052, "primer_downbeat": 0.052,
                          "beats_por_compas": 4, "compas_s": 2.0, "secciones": [], "golpes": [], "silencios": []}}]}

    def test_generar_plan_completa_fuentes_y_musica(self):
        respuesta = {"formato": "deveyes/plan@1", "proyecto": {"duracion": 8.0},
                     "musica": {"fuente": "M1", "tramos": [{"compas_desde": 24, "compas_hasta": 28, "en": 0}]},
                     "timeline": [{"tomas": [{"fuente": "A", "inicio": 20.0, "dur": 4},
                                             {"fuente": "A", "inicio": 298.0, "dur": 4}]}]}
        m = CLIMock(_salida(json.dumps(respuesta)))
        cuest = {"tipo_video": "comercial", "nombre": "X", "logo": "C:/logo.png", "notas": ""}
        with mock.patch.object(cc.subprocess, "run", m):
            with mock.patch.object(pl, "ejecutar_claude",
                                   lambda *a, **k: cc.ejecutar_claude(*a, _cli="claude-falso", **k)):
                plan = pl.generar_plan(cuest, self._analisis(), SCHEMA)
        self.assertEqual(plan["fuentes"]["A"], "C:/v/a.mp4")
        self.assertEqual(plan["fuentes"]["logo"], "C:/logo.png")
        self.assertEqual(plan["musica"]["bpm"], 120.0)
        self.assertTrue(any("pasa del final" in a for a in plan["_avisos"]))
        prompt = m.llamadas[0]["prompt"]
        self.assertIn("COMERCIAL", prompt)
        self.assertIn("A#001", prompt)
        self.assertNotIn('"notas"', prompt)  # respuestas vacías no se mandan

    # ----------------------------------------------------------------- {{PRODUCCION}} y plantilla app (9-nov)
    def _con_guia(self, contenido):
        """Parchea leer_prompt: "produccion" devuelve `contenido` (o falta si es None); lo demás, el archivo real."""
        real = pl.leer_prompt

        def falso(nombre):
            if nombre == "produccion":
                if contenido is None:
                    raise FileNotFoundError("prompts/produccion.md")
                return contenido
            return real(nombre)
        return mock.patch.object(pl, "leer_prompt", falso)

    def _prompt(self, tipo, **cuest):
        return pl.construir_prompt_plan({"tipo_video": tipo, "nombre": "X", **cuest}, self._analisis(),
                                        pl.cargar_schema(SCHEMA))

    def test_marcador_produccion_en_todas_las_plantillas(self):
        for tipo, plantilla in pl.PLANTILLAS.items():
            with self.subTest(plantilla=plantilla):
                txt = pl.leer_prompt(plantilla)
                for m in ("{{COMUN}}", "{{PRODUCCION}}", "{{DATOS}}"):
                    self.assertIn(m, txt)
                # la guía (fija) va antes que la plantilla y los datos (variables), por la caché de prompts
                self.assertLess(txt.index("{{COMUN}}"), txt.index("{{PRODUCCION}}"))
                self.assertLess(txt.index("{{PRODUCCION}}"), txt.index("{{DATOS}}"))
        with self._con_guia("# Guía de producción\nGANCHO EN EL PRIMER SEGUNDO"):
            for tipo in ("videojuego", "producto", "entrevista", "app"):
                with self.subTest(tipo=tipo):
                    p = self._prompt(tipo)
                    self.assertEqual(p.count("GANCHO EN EL PRIMER SEGUNDO"), 1)
                    self.assertNotIn("{{", p)
                    self.assertLess(p.index("GANCHO EN EL PRIMER SEGUNDO"), p.index("# Plantilla:"))
                    self.assertEqual(p.count("manda la plantilla"), 1)   # la plantilla manda en lo de su tipo
        with self._con_guia("# Guía\nSi la plantilla dice otra cosa, manda la plantilla."):
            self.assertEqual(self._prompt("app").count("manda la plantilla"), 1)   # no se repite

    def test_produccion_faltante_o_vacia_no_truena(self):
        for contenido in (None, "", "   \n<!-- solo un comentario -->\n"):
            with self.subTest(contenido=contenido), self._con_guia(contenido):
                self.assertEqual(pl.produccion(), "")
                p = self._prompt("videojuego")
                self.assertNotIn("{{PRODUCCION}}", p)
                self.assertIn("TRÁILER ÉPICO", p)
                self.assertNotIn("manda la plantilla", p)

    def test_produccion_con_tope_de_tamano(self):
        linea = "- Regla de producción con suficiente texto para llenar una línea completa del playbook.\n"
        grande = "# Guía\n" + linea * 400                      # ~36k caracteres, ~10k tokens
        tope = int(pl.MAX_TOKENS_PRODUCCION * pl.CHARS_POR_TOKEN)
        with self._con_guia(grande), self.assertLogs("videostudio.brain", level="WARNING") as log:
            g = pl.guia("produccion")
        self.assertLessEqual(len(g), tope)
        self.assertGreater(len(g), tope - len(linea) - 1)       # se corta en el último salto de línea
        self.assertTrue(g.endswith("playbook."))
        self.assertIn("se recortó", log.output[0])
        with self._con_guia("# Guía\n" + linea * 10):           # chica: entra completa y sin aviso
            self.assertEqual(pl.guia("produccion"), ("# Guía\n" + linea * 10).strip())
        self.assertLessEqual(len(pl.guia("produccion")), tope)  # la guía real (si ya existe) tampoco pasa del tope

    def test_marcador_en_los_datos_no_se_reemplaza(self):
        with self._con_guia("GUIA-UNICA"):
            p = self._prompt("producto", notas="{{PRODUCCION}} {{COMUN}}")
        self.assertEqual(p.count("GUIA-UNICA"), 1)              # una sola pasada: el texto del usuario queda literal
        self.assertIn('"notas":"{{PRODUCCION}} {{COMUN}}"', p)

    def test_plantilla_app_para_tipo_app(self):
        self.assertEqual(pl.PLANTILLAS["app"], "plan_app")
        with self._con_guia(""):
            p = self._prompt("app", url_programa="https://demo.ejemplo.com", tipo_pieza="teaser")
            epico = self._prompt("videojuego")
        self.assertIn("PROMO DE APP O PROGRAMA", p)
        self.assertNotIn("TRÁILER ÉPICO", p)
        self.assertNotIn("PROMO DE APP", epico)
        self.assertIn("MÁXIMO 15 s", p)                           # reglas del usuario en la plantilla
        self.assertIn("nada de negro", p)
        self.assertIn('"url_programa":"https://demo.ejemplo.com"', p)   # el brief del tipo app llega al plan

    def test_ajustar_plan_aplica_patch(self):
        plan = _leer_plan()
        ops = {"patch": [{"op": "replace", "path": "/overlays/1/texto", "value": "SIEMPRE NUEVO"},
                         {"op": "replace", "path": "/timeline/1/tomas/0/beats", "value": 1}],
               "resumen": "texto 2 y drop más rápido"}
        m = CLIMock(_salida(json.dumps(ops)))
        with mock.patch.object(cc.subprocess, "run", m):
            with mock.patch.object(pl, "ejecutar_claude",
                                   lambda *a, **k: cc.ejecutar_claude(*a, _cli="claude-falso", **k)):
                d = pl.ajustar_plan(plan, "drop más rápido y texto 2 = SIEMPRE NUEVO", SCHEMA, devolver_detalle=True)
        self.assertEqual(d["plan"]["overlays"][1]["texto"], "SIEMPRE NUEVO")
        self.assertEqual(d["plan"]["timeline"][1]["tomas"][0]["beats"], 1)
        self.assertEqual(plan["overlays"][1]["texto"], "CADA NIVEL ES ÚNICO")
        self.assertLess(len(m.llamadas[0]["prompt"]) // 4, 1500)  # prompt de ajuste chico

    def test_ajustar_plan_reintenta_patch_invalido(self):
        plan = _leer_plan()
        malo = {"patch": [{"op": "replace", "path": "/overlays/9/texto", "value": "X"}]}
        bueno = {"patch": [{"op": "replace", "path": "/overlays/2/texto", "value": "YA DISPONIBLE"}]}
        m = CLIMock(_salida(json.dumps(malo)), _salida(json.dumps(bueno)))
        with mock.patch.object(cc.subprocess, "run", m):
            with mock.patch.object(pl, "ejecutar_claude",
                                   lambda *a, **k: cc.ejecutar_claude(*a, _cli="claude-falso", **k)):
                nuevo = pl.ajustar_plan(plan, "cambia el cierre", SCHEMA)
        self.assertEqual(nuevo["overlays"][2]["texto"], "YA DISPONIBLE")
        self.assertIn("no se pudo aplicar", m.llamadas[1]["prompt"])


# ----------------------------------------------------------------------------- ronda 2 (K2): familias, ejemplos, director
import contextlib as _contextlib
import copy as _copy
import importlib as _importlib
import re as _re
import sys as _sys
import types as _types

# biblioteca semilla del contrato (§4.6): los ejemplos de las plantillas solo usan estos o usr.* (de «Elementos
# disponibles»)
SEMILLA = {"de.fuga_luz", "de.bloom", "de.grano_pelicula", "de.flash", "de.whip_direccional", "de.zoom_blur",
           "de.glitch_rgb", "de.fondo_rayos", "de.texto_slam", "de.texto_pop", "de.karaoke_pop", "de.titulo_pregunta",
           "de.confeti", "de.destellos", "de.monedas", "de.lineas_velocidad", "de.logo_aterriza", "de.telefono",
           "de.notificacion", "de.contador", "de.sfx_whoosh", "de.sfx_golpe", "de.sfx_monedas", "de.sfx_brillo",
           "de.sfx_pop", "de.pieza_sticker", "de.pieza_golpe_titulo", "de.pieza_logo_final"}
CLAVES_NUEVAS = ("cuadro", "cues", "edicion", "graficos", "luz", "audio_pro", "critico")
PLANOS = {"fondo", "detras_persona", "delante", "texto", "post"}
EFECTOS_LUZ = {"flash", "leak", "flare", "rgb", "pulso", "quemado", "vineta", "rayos", "bloom"}
CON_EJEMPLO = ("entrevista", "tutorial", "evento", "producto", "reel", "teaser", "explicativo", "anuncio", "app")
BPM_EJEMPLO = 120.0   # el de plan_evento (tomas en beats)


def ejemplo_de(familia):
    """El plan de ejemplo de la plantilla de una familia (la línea JSON tras «## Ejemplo completo») o None."""
    txt = pl.leer_prompt(pl.PLANTILLAS[familia])
    m = _re.search(r"^## Ejemplo completo[^\n]*\n(\{.*\})[ \t]*$", txt, _re.M)
    return json.loads(m.group(1)) if m else None


def _cues_usados(plan):
    usados = []

    def cam_persona(c, donde):
        if not isinstance(c, dict):
            return
        for k in ("golpes", "whip", "tilt", "sacudidas"):
            for x in (c.get("camara") or {}).get(k) or []:
                usados.append((f"{donde}.camara.{k}", x.get("cue")))
        for x in (c.get("persona") or {}).get("freeze") or []:
            usados.append((f"{donde}.persona.freeze", x.get("cue")))
    cam_persona((plan.get("cuadro") or {}).get("defectos"), "cuadro.defectos")
    for gi, g in enumerate(plan.get("timeline") or []):
        for ti, t in enumerate(g.get("tomas") or []):
            cam_persona(t.get("cuadro"), f"timeline[{gi}].tomas[{ti}].cuadro")
    usados += [(f"graficos.{x.get('id')}", x["cue"]) for x in plan.get("graficos") or [] if "cue" in x]
    usados += [("luz.eventos", x["cue"]) for x in (plan.get("luz") or {}).get("eventos") or [] if "cue" in x]
    ap = plan.get("audio_pro") or {}
    entra = (ap.get("musica") or {}).get("entra") or {}
    if "cue" in entra:
        usados.append(("audio_pro.musica.entra", entra["cue"]))
    for k in ("swells", "silencios_dramaticos"):
        usados += [(f"audio_pro.{k}", x.get("cue")) for x in ap.get(k) or []]
    return usados


def _dur_toma(t):
    return t["dur"] if "dur" in t else t.get("beats", 0) * 60.0 / BPM_EJEMPLO


def revisar_ejemplo(plan, familia):
    """Lo que el contrato (§2) pide y el ejemplo debe cumplir aunque falten módulos. Devuelve errores."""
    e = []
    if "fuentes" in plan:
        e.append("el ejemplo no lleva «fuentes» (las completa la app)")
    cues = {c.get("id"): c for c in plan.get("cues") or []}
    if len(cues) != len(plan.get("cues") or []):
        e.append("cues con id repetido")
    for c in cues.values():
        anclas = [k for k in ("t", "palabra", "toma", "accion") if k in c]
        if len(anclas) != 1:
            e.append(f"cue {c.get('id')}: una sola ancla (t|palabra|toma|accion), tiene {anclas}")
        if c.get("fuerza", 1) not in (1, 2, 3):
            e.append(f"cue {c.get('id')}: fuerza 1-3")
    for donde, cue in _cues_usados(plan):
        if cue not in cues:
            e.append(f"{donde}: el cue {cue!r} no existe")
    recorte = bool((((plan.get("cuadro") or {}).get("defectos") or {}).get("persona") or {}).get("recorte")) or any(
        ((t.get("cuadro") or {}).get("persona") or {}).get("recorte")
        for g in plan.get("timeline") or [] for t in g.get("tomas") or [])
    gids = [g.get("id") for g in plan.get("graficos") or []]
    if len(gids) != len(set(gids)):
        e.append("graficos con id repetido")
    for g in plan.get("graficos") or []:
        ref, d = g.get("elemento", ""), f"graficos.{g.get('id')}"
        if not _re.match(r"^[a-z0-9]+\.[a-z0-9_]+@\d+\.\d+\.\d+$", ref):
            e.append(f"{d}: ref con versión ({ref!r})")
        elif not (ref.split("@")[0] in SEMILLA or ref.startswith("usr.")):
            e.append(f"{d}: {ref} no es de la semilla (§4.6) ni usr.*")
        formas = [("t_in" in g and ("t_out" in g or "dur" in g)), ("cue" in g and "dur" in g),
                  ("desde_palabra" in g and "hasta_palabra" in g)]
        if sum(formas) != 1:
            e.append(f"{d}: una sola forma de tiempo")
        if g.get("plano") not in PLANOS:
            e.append(f"{d}: plano {g.get('plano')!r}")
        if g.get("plano") == "detras_persona" and not recorte:
            e.append(f"{d}: detras_persona sin persona.recorte")
        z = g.get("zona")
        if z is not None and z not in ("arriba", "centro", "abajo", "auto") and not (isinstance(z, list) and len(z) == 4):
            e.append(f"{d}: zona {z!r}")
        for k, v in (g.get("params") or {}).items():
            if isinstance(v, str) and len(v) > 200:
                e.append(f"{d}.params.{k}: texto de más de 200 caracteres")
    for ev in (plan.get("luz") or {}).get("eventos") or []:
        if ev.get("efecto") not in EFECTOS_LUZ:
            e.append(f"luz: efecto {ev.get('efecto')!r}")
        t = ev.get("t", (cues.get(ev.get("cue")) or {}).get("t"))
        if ev.get("efecto") == "flash" and isinstance(t, (int, float)) and t < 0.1:
            e.append("luz: flash en el cuadro 0")
    pr = plan.get("proyecto") or {}
    if plan.get("timeline") == []:
        if not isinstance(plan.get("edicion"), dict):
            e.append("timeline vacío sin «edicion»")
        if pr.get("duracion"):
            e.append("con «edicion» y timeline vacío no va proyecto.duracion")
    else:
        total = sum(_dur_toma(t) for g in plan["timeline"] for t in g["tomas"])
        if abs(total - (pr.get("duracion") or total)) > 0.01:
            e.append(f"las tomas suman {total:.2f} s y proyecto.duracion = {pr.get('duracion')}")
        if familia in ("teaser", "app"):
            if total > 15.0 + 1e-6:
                e.append(f"teaser de {total:.1f} s (máximo 15)")
            logos = [cues[g["cue"]]["t"] for g in plan.get("graficos") or []
                     if "logo" in g.get("elemento", "") and "t" in (cues.get(g.get("cue")) or {})]
            if not logos or total - max(logos) > 3.0 + 1e-6:
                e.append("la firma con el logo dura más de 3 s (o no hay)")
    if pr.get("fundido_entrada", 0) != 0:
        e.append("gancho en el cuadro 0: fundido_entrada 0")
    if "critico" not in plan:
        e.append("falta «critico» (revisión antes de entregar)")
    return e


def completar_como_la_app(plan):
    """Lo que la app pone antes de validar: fuentes de todos los alias usados y el bpm de la música."""
    p = _copy.deepcopy(plan)
    alias = {t["fuente"] for g in p.get("timeline") or [] for t in g.get("tomas") or [] if t.get("fuente")}
    for x in ((p.get("musica") or {}).get("fuente"), ((p.get("audio_pro") or {}).get("musica") or {}).get("fuente"),
              (p.get("edicion") or {}).get("medio")):
        if x:
            alias.add(x)
    for g in p.get("graficos") or []:
        alias |= {v for v in (g.get("params") or {}).values() if isinstance(v, str) and _re.fullmatch(r"logo|img\d+", v)}
    p["fuentes"] = {a: f"media/{a}.{'png' if a == 'logo' or a.startswith('img') else 'mp4'}" for a in sorted(alias)}
    if isinstance(p.get("musica"), dict):
        p["musica"].setdefault("bpm", BPM_EJEMPLO)
        p["musica"].setdefault("primer_beat", 0.0)
    if not p.get("timeline") and isinstance(p.get("edicion"), dict):   # lo que haría edicion.expandir
        p["timeline"] = [{"id": "g0", "tomas": [{"fuente": p["edicion"].get("medio", "A"), "inicio": 0.0, "dur": 10.0}]}]
    return p


_FALTA = object()


@_contextlib.contextmanager
def _solo_modulos(mods):
    """Pone (o quita, con None) SOLO esos módulos en sys.modules y los restaura al salir; no toca los demás (un
    mock.patch.dict de sys.modules borraría numpy y compañía importados adentro)."""
    viejos = {k: _sys.modules.get(k, _FALTA) for k in mods}
    _sys.modules.update(mods)
    try:
        yield
    finally:
        for k, v in viejos.items():
            if v is _FALTA:
                _sys.modules.pop(k, None)
            else:
                _sys.modules[k] = v


def _sin_no_instalado(errores):
    """Sin los «no instalado» de refs de la semilla o usr.* (S3 aún publica; un usr.* sale del paso director)."""
    return [x for x in errores if "no instalado" not in x]


class TestPlantillasFamilias(unittest.TestCase):
    def test_cada_familia_tiene_plantilla_ejemplo_y_tamano(self):
        topes = {"plan_app": 11500}
        for fam, nombre in pl.PLANTILLAS.items():
            with self.subTest(familia=fam):
                txt = pl.leer_prompt(nombre)
                self.assertIn("# Plantilla:", txt)
                self.assertNotIn("manda la plantilla", txt.lower())       # esa frase es de la guía (una sola vez)
                self.assertLessEqual(len(txt), topes.get(nombre, 8500))    # compactas: van en cada plan
                if fam in CON_EJEMPLO:
                    self.assertIsNotNone(ejemplo_de(fam), f"{nombre} sin «## Ejemplo completo»")
        self.assertLessEqual(len(pl.leer_prompt("_comun")), 9500)
        self.assertLessEqual(len(pl.leer_prompt("director")), 7000)
        self.assertLessEqual(len(pl.leer_prompt("taller")), 10500)

    def test_ejemplos_cumplen_el_contrato(self):
        for fam in CON_EJEMPLO:
            with self.subTest(familia=fam):
                self.assertEqual(revisar_ejemplo(ejemplo_de(fam), fam), [])

    def test_ejemplos_validan_con_el_motor_y_los_modulos(self):
        """Schema + efectos del motor y la tabla de validadores de §2 (cuadro.registro: cámara, persona, cues,
        edición, gráficos, luz, audio_pro, crítico). Un módulo ausente no da error (stubs)."""
        from videostudio.engine.plan import validar_efectos, validar_schema
        try:
            from videostudio.cuadro import registro
        except ImportError:
            registro = None
        tmp = tempfile.mkdtemp()
        for fam in CON_EJEMPLO:
            with self.subTest(familia=fam):
                p = completar_como_la_app(ejemplo_de(fam))
                self.assertEqual(validar_schema(p) + validar_efectos(p), [])
                if registro is not None:
                    self.assertEqual(_sin_no_instalado(registro.validar(p, tmp)), [])

    def test_ejemplos_con_edicion_validan_con_f(self):
        """«edicion» (con un rango por tiempo para el cierre) y los cues anclados a palabra: validador de F."""
        try:
            from videostudio.edicion import validar, validar_cues
        except ImportError:
            self.skipTest("sin videostudio.edicion")
        for fam in CON_EJEMPLO:
            with self.subTest(familia=fam):
                p = ejemplo_de(fam)
                if "edicion" in p:
                    self.assertEqual(validar(p["edicion"], "plan.edicion"), [])
                self.assertEqual(validar_cues(p["cues"], "plan.cues"), [])


class TestDatosRonda2(Base):
    """Familia → plantilla y lo que se agrega a DATOS (Biblioteca, transcripción, elementos disponibles)."""
    _analisis = TestPlanificador._analisis
    _con_guia = TestPlanificador._con_guia
    _prompt = TestPlanificador._prompt

    def _modulos(self, taller=None, edicion=None):
        """Parchea sys.modules: None = módulo ausente (ImportError); una función = el módulo falso con ella."""
        mods = {}
        for nombre, fn, attr in (("videostudio.taller", taller, "catalogo_llm"),
                                 ("videostudio.edicion", edicion, "texto_para_ia")):
            if fn is None:
                mods[nombre] = None
            else:
                m = _types.ModuleType(nombre)
                setattr(m, attr, fn)
                mods[nombre] = m
        return _solo_modulos(mods)

    def test_familia_elige_la_plantilla(self):
        casos = {"entrevista": "ENTREVISTA O TESTIMONIO", "tutorial": "TUTORIAL O DEMO", "evento": "RESUMEN DE EVENTO",
                 "producto": "VIDEO DE PRODUCTO", "redes": "VLOG O REEL", "entretenimiento": "VLOG O REEL",
                 "memes": "ANUNCIO CORTO O MEME", "educativo": "EXPLICATIVO CON INFOGRAFÍAS", "app": "PROMO DE APP",
                 "videojuego": "TRÁILER ÉPICO", "marketing": "COMERCIAL", "ejecutiva": "EJECUTIVO"}
        with self._con_guia(""), self._modulos():
            for tipo, titulo in casos.items():
                with self.subTest(tipo=tipo):
                    self.assertIn("# Plantilla: " + titulo, self._prompt(tipo))
            self.assertIn("# Plantilla: TEASER", self._prompt("marketing", familia="teaser"))
            a = self._analisis()
            sin_video = {**a, "medios": [m for m in a["medios"] if m["tipo"] != "video"]}
            p = pl.construir_prompt_plan({"tipo_video": "marketing", "nombre": "X"}, sin_video,
                                         pl.cargar_schema(SCHEMA))
            self.assertIn("# Plantilla: TEASER O PROMO DESDE CERO", p)          # desde cero y corto
            p = pl.construir_prompt_plan({"tipo_video": "educativo", "nombre": "X", "duracion_s": 60}, sin_video,
                                         pl.cargar_schema(SCHEMA))
            self.assertIn("# Plantilla: EXPLICATIVO", p)                         # desde cero y largo

    def test_datos_con_biblioteca_y_transcripcion(self):
        with self._con_guia(""), self._modulos(taller=lambda *a, **k: "- de.texto_slam@1.0.0(texto): golpe {{COMUN}}",
                                               edicion=lambda carpeta, **k: f"A#0 0.43: Hola ·1 mundo ({carpeta})"):
            p = self._prompt("entrevista")
        i_schema, i_bib = p.index("# Esquema JSON del plan"), p.index("# Biblioteca del Taller")
        i_cuest, i_tr = p.index("# Cuestionario"), p.index("# Transcripción por palabra")
        self.assertLess(i_schema, i_bib)                 # fijo → semifijo → variable (caché de prompts)
        self.assertLess(i_bib, i_cuest)
        self.assertLess(p.index("# Análisis de medios"), i_tr)
        self.assertIn(f"A#0 0.43: Hola ·1 mundo ({self.tmp})", p)   # carpeta del proyecto = carpeta_salida
        self.assertIn("golpe {{COMUN}}", p)                          # una sola pasada: lo insertado queda literal
        self.assertEqual(p.count("Devuelve solo el JSON del plan."), 1)

    def test_datos_sin_modulos_o_que_truenan(self):
        def truena(*a, **k):
            raise RuntimeError("stub")
        for taller, edicion in ((None, None), (truena, truena), (lambda *a, **k: "", lambda *a, **k: "")):
            with self.subTest(taller=taller), self._con_guia(""), self._modulos(taller, edicion):
                p = self._prompt("entrevista")
                self.assertNotIn("# Biblioteca del Taller", p)
                self.assertNotIn("# Transcripción por palabra", p)
                self.assertNotIn("# Elementos disponibles", p)
                self.assertIn("ENTREVISTA", p)

    def test_elementos_disponibles(self):
        lista = [
            {"id": "n1", "que": "karaoke pop", "tipo": "grafico", "momento": "todo", "prioridad": 1,
             "usar": "de.karaoke_pop@1.0.0", "crear": None},
            {"id": "n2", "que": "barras que crecen", "tipo": "grafico", "momento": "30-34 s", "prioridad": 1,
             "usar": None, "crear": {"id": "barras", "tipo": "grafico", "pedido": "x" * 30,
                                     "params_esperados": [{"id": "valores", "tipo": "lista"}]},
             "resultado": {"ref": "usr.barras@1.0.0", "ok": True, "puntaje": 8.1}},
            {"id": "n3", "que": "caja registradora", "tipo": "sonido", "momento": "30 s", "prioridad": 2,
             "usar": None, "crear": {"id": "caja", "tipo": "sonido", "pedido": "y" * 30, "params_esperados": []},
             "resultado": {"ok": False, "motivo": "puntaje 6.2"}},
            {"id": "n4", "que": "brillo", "tipo": "efecto", "momento": "cierre", "prioridad": 3, "usar": None,
             "crear": {"id": "brillo", "tipo": "efecto", "pedido": "z" * 30, "params_esperados": []}},
            {"id": "n5", "que": "foto real del cliente", "tipo": "grafico", "prioridad": 3, "usar": None,
             "crear": None, "nota": "fotorrealismo: se usa una silueta"}]
        self.assertEqual(pl.elementos_disponibles(self.tmp), "")             # sin paso director: nada
        pl.guardar_necesidades(self.tmp, lista)
        txt = pl.elementos_disponibles(self.tmp)
        self.assertIn("- karaoke pop (todo): de.karaoke_pop@1.0.0", txt)
        self.assertIn("usr.barras@1.0.0 (creado para este video, puntaje 8.1); parámetros: valores (lista)", txt)
        self.assertIn("no se pudo crear (puntaje 6.2)", txt)
        self.assertIn("todavía no está listo; no lo uses", txt)
        self.assertIn("sin elemento (fotorrealismo: se usa una silueta)", txt)
        with self._con_guia(""), self._modulos():
            p = self._prompt("entrevista")
        self.assertIn("# Elementos disponibles para este video", p)
        self.assertLess(p.index("# Análisis de medios"), p.index("# Elementos disponibles para este video"))

    def test_revisar_plan_con_edicion(self):
        plan = {"proyecto": {"duracion": 30}, "edicion": {"medio": "A", "conservar": [[0, 10]]}, "timeline": [],
                "fuentes": {"A": "C:/v/a.mp4"}}
        self.assertFalse([a for a in pl.revisar_plan(plan, self._analisis()) if "suma" in a])

    def test_generar_plan_con_edicion_la_expande(self):
        """El modelo puede devolver «edicion» con timeline vacío; la app lo expande (edicion.expandir) antes de
        validar con el schema completo."""
        if "edicion" not in pl.cargar_schema(SCHEMA).get("properties", {}):
            self.skipTest("el schema aún no tiene «edicion»")
        respuesta = {"formato": "deveyes/plan@1", "proyecto": {"ancho": 1080, "alto": 1920},
                     "edicion": {"medio": "A", "conservar": [[0, 12]]}, "timeline": []}
        llamados = []

        def expandir(plan, base_dir, **k):
            llamados.append(base_dir)
            return dict(plan, timeline=[{"tomas": [{"fuente": "A", "inicio": 1.0, "dur": 4.0}]}])
        m = _types.ModuleType("videostudio.edicion")
        m.expandir = expandir
        m.texto_para_ia = lambda *a, **k: "A#0 0.4: Hola"
        cli = CLIMock(_salida(json.dumps(respuesta)))
        with _solo_modulos({"videostudio.edicion": m, "videostudio.taller": None}), \
                mock.patch.object(cc.subprocess, "run", cli), \
                mock.patch.object(pl, "ejecutar_claude", lambda *a, **k: cc.ejecutar_claude(*a, _cli="claude-falso", **k)):
            plan = pl.generar_plan({"tipo_video": "entrevista", "nombre": "X"}, self._analisis(), SCHEMA)
        self.assertEqual(llamados, [self.tmp])
        self.assertEqual(plan["timeline"][0]["tomas"][0]["dur"], 4.0)
        self.assertEqual(len(cli.llamadas), 1)                      # timeline vacío no es un error del modelo
        self.assertIn("A#0 0.4: Hola", cli.llamadas[0]["prompt"])


def _necesidad(i, **kw):
    n = {"id": f"n{i}", "que": f"elemento {i}", "tipo": "grafico", "momento": "todo", "prioridad": 2,
         "usar": None, "crear": {"id": f"elem_{i}", "tipo": "grafico",
                                 "pedido": "Gráfica de barras verticales que crecen una tras otra con rebase de 10 % y "
                                           "asentamiento; contorno grueso oscuro; colores de la marca como parámetros.",
                                 "params_esperados": [{"id": "valores", "tipo": "lista"},
                                                      {"id": "etiquetas", "tipo": "lista_texto"}]}}
    n.update(kw)
    return n


class TestDirector(Base):
    """Paso director (prompts/director.md → ia/necesidades.json, deveyes-necesidades/1) con un CLI falso."""
    _analisis = TestPlanificador._analisis

    def _correr(self, *respuestas):
        cli = CLIMock(*[_salida(json.dumps(r)) for r in respuestas])
        with _solo_modulos({"videostudio.taller": None, "videostudio.edicion": None}), \
                mock.patch.object(cc.subprocess, "run", cli), \
                mock.patch.object(pl, "ejecutar_claude", lambda *a, **k: cc.ejecutar_claude(*a, _cli="claude-falso", **k)):
            r = pl.dirigir({"tipo_video": "entrevista", "nombre": "X"}, self._analisis(), self.tmp)
        return r, cli

    def test_director_produce_necesidades_validas(self):
        buena = {"necesidades": [
            {"id": "n1", "que": "karaoke pop", "tipo": "grafico", "momento": "todo", "prioridad": 1,
             "usar": "de.karaoke_pop@1.0.0", "crear": None},
            _necesidad(2, momento="30-34 s", prioridad=1),
            {"id": "n3", "que": "caja registradora", "tipo": "sonido", "momento": "cada moneda", "prioridad": 2,
             "usar": None, "crear": {"id": "caja_registradora", "tipo": "sonido",
                                     "pedido": "Sonido corto de caja registradora: timbre de cajón y monedas, seco, sin "
                                               "campanitas largas; termina en 0.5 s.", "params_esperados": []}}]}
        r, cli = self._correr(buena)
        self.assertEqual(r["avisos"], [])
        self.assertEqual(r["ruta"], os.path.join(self.tmp, "ia", "necesidades.json"))
        with open(r["ruta"], encoding="utf-8") as fh:
            escrito = json.load(fh)
        self.assertIsInstance(escrito, list)                        # el archivo es la lista (deveyes-necesidades/1)
        self.assertEqual(pl.validar_necesidades(escrito), [])
        self.assertEqual([n["id"] for n in escrito], ["n1", "n2", "n3"])
        self.assertEqual(escrito[1]["crear"]["params_esperados"][1], {"id": "etiquetas", "tipo": "lista_texto"})
        prompt = cli.llamadas[0]["prompt"]
        for trozo in ("# Paso director", "# Biblioteca (elementos instalados)", "# Familia de este video: entrevista",
                      "# Cuestionario", "# Análisis de medios", "{\"necesidades\": [...]}"):
            self.assertIn(trozo, prompt)
        self.assertEqual(len(cli.llamadas), 1)

    def test_director_reintenta_con_los_errores(self):
        mala = {"necesidades": [_necesidad(i) for i in range(1, 6)]
                + [_necesidad(6, crear={"tipo": "grafico", "pedido": "como en https://ejemplo.com, usa <script>",
                                        "params_esperados": []})]}
        buena = {"necesidades": [_necesidad(1), _necesidad(2)]}
        r, cli = self._correr(mala, buena)
        self.assertEqual(len(cli.llamadas), 2)
        self.assertIn("Tiene estos errores", cli.llamadas[1]["prompt"])
        self.assertIn("máximo 4 «crear»", cli.llamadas[1]["prompt"])
        self.assertEqual([n["id"] for n in r["necesidades"]], ["n1", "n2"])

    def test_director_normaliza_si_sigue_mal(self):
        mala = {"necesidades": [_necesidad(i, prioridad=3 if i > 2 else 1) for i in range(1, 7)]
                + [_necesidad(7, crear={"tipo": "grafico", "pedido": "Ve a www.ejemplo.com y copia su gráfica",
                                        "params_esperados": [{"id": "x", "tipo": "numero"}]})]}
        r, cli = self._correr(mala, mala)
        with open(r["ruta"], encoding="utf-8") as fh:
            escrito = json.load(fh)
        self.assertEqual(pl.validar_necesidades(escrito), [])        # lo escrito siempre es válido
        self.assertEqual(sum(1 for n in escrito if n["crear"]), 4)    # máximo 4, los de mayor prioridad
        self.assertTrue(escrito[0]["crear"] and escrito[1]["crear"])
        self.assertIsNone(escrito[6]["crear"])                       # pedido con liga: descartado, no recortado
        self.assertIn("pedido descartado", escrito[6]["nota"])
        self.assertTrue(r["avisos"])

    def test_validar_necesidades_reglas(self):
        self.assertEqual(pl.validar_necesidades([]), [])
        self.assertEqual(pl.validar_necesidades({"necesidades": [_necesidad(1)]}), [])
        malos = {
            "no es lista": "x",
            "usar y crear": [_necesidad(1, usar="de.karaoke_pop@1.0.0")],
            "ninguno sin nota": [_necesidad(1, crear=None)],
            "ref mala": [_necesidad(1, crear=None, usar="Karaoke")],
            "tipo malo": [_necesidad(1, tipo="video")],
            "id repetido": [_necesidad(1), _necesidad(1)],
            "clave rara": [_necesidad(1, extra=1)],
            "prioridad": [_necesidad(1, prioridad=7)],
            "5 crear": [_necesidad(i) for i in range(5)],
            "13": [_necesidad(i, crear=None, usar="de.texto_slam@1.0.0") for i in range(13)],
            "param reservado": [_necesidad(1, crear={"tipo": "grafico", "pedido": "z" * 40,
                                                     "params_esperados": [{"id": "dur", "tipo": "num"}]})],
            "param tipo": [_necesidad(1, crear={"tipo": "grafico", "pedido": "z" * 40,
                                                "params_esperados": [{"id": "x", "tipo": "codigo"}]})],
            "plano": [_necesidad(1, crear={"tipo": "grafico", "pedido": "z" * 40, "plano": "encima"})],
        }
        for caso, data in malos.items():
            with self.subTest(caso=caso):
                self.assertTrue(pl.validar_necesidades(data))
        sin_nada = [_necesidad(1, crear=None, nota="video fotorrealista: no se puede; se usa una silueta")]
        self.assertEqual(pl.validar_necesidades(sin_nada), [])

    def test_problemas_pedido(self):
        bien = ("Contador grande que sube de 0 al valor en 1.2 s con anticipación y rebase de 12 %; el prefijo y el "
                "texto son parámetros; contorno 0.1 × tamaño y sombra dura; 9:16, deja libre el 12 % de abajo; "
                "emite «aterriza» al llegar. «¿Y SI…?» va como parámetro.")
        self.assertEqual(pl.problemas_pedido(bien), [])
        for malo in ("corto", "x" * 801, "mira https://ejemplo.com", "ve a www.algo.mx", "usa ```js``` aquí ok",
                     "pon <b>negritas</b> en el título del elemento", "const a = 1; dibuja el texto así",
                     "lee C:\\Users\\x\\datos.txt para el texto", "haz fetch(algo) y dibuja la respuesta",
                     "un JSON así: {\"a\": 1} para los valores"):
            with self.subTest(pedido=malo[:30]):
                self.assertTrue(pl.problemas_pedido(malo))

    def test_texto_director_para_el_chat(self):
        with _solo_modulos({"videostudio.taller": None}):
            t = pl.texto_director(self.tmp)
        self.assertIn("# Paso director", t)
        self.assertIn("ia/necesidades.json", t)
        self.assertIn("No hay Biblioteca instalada", t)
        m = _types.ModuleType("videostudio.taller")
        m.catalogo_llm = lambda *a, **k: "- de.texto_slam@1.0.0(texto): título que golpea"
        e = _types.ModuleType("videostudio.edicion")
        e.texto_para_ia = lambda *a, **k: "A#0 0.4: Hola"
        with _solo_modulos({"videostudio.taller": m, "videostudio.edicion": e}):
            t = pl.texto_director(self.tmp)
            t2 = pl.texto_director(self.tmp, con_transcripcion=True)
        self.assertIn("de.texto_slam@1.0.0(texto)", t)
        self.assertNotIn("A#0 0.4", t)                                # el turno director no repite la transcripción
        self.assertIn("A#0 0.4: Hola", t2)



if __name__ == "__main__":
    unittest.main()
