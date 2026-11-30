# -*- coding: utf-8 -*-
"""Plan -> línea de tiempo neutra (modelo.Linea) + carpeta media/ con todo lo necesario.

Pistas de video (de abajo hacia arriba):
    V1  Tomas            cruda (archivo original, in/out, velocidad, escala) u horneada (render del motor)
    V2  Crudas (desact.) la toma cruda equivalente de cada horneada, DESACTIVADA
    V3  Flashes          destellos (.mov con alfa)
    V4  Viñeta           PNG
    V5  Letterbox        PNG
    V6+ Overlays k       textos, logos, resplandores (PNG fijo + .mov de entrada/salida)
    ..  Marca de agua    PNG + .mov
    ..  Fundido          fundido de entrada / salida a negro (.mov)
Pistas de audio:
    A1 Música (tramos sobre el archivo original)  A2.. SFX (WAV)  A3 Voz  A4 Audio original  (+ referencia)
"""
from __future__ import annotations

import math
import os
import re

from videostudio.engine import ffmpeg as ff
from videostudio.engine.cache import Cache
from videostudio.engine.plan import cargar_plan

from . import medios as M
from .modelo import Clip, Linea, Marcador, Pista, Transicion

RAIZ_PROYECTO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DIR_LUTS = os.path.join(RAIZ_PROYECTO, "assets", "efectos", "luts")

MAPA_TRANS = {"fade": "disolver", "dissolve": "disolver", "fadeblack": "negro", "fadewhite": "blanco"}


def _log_nulo(*a, **k):
    pass


def _tamano_recortado(W0, H0, rec):
    try:
        from videostudio.engine.recorte import tamano
        return tamano(W0, H0, rec)
    except Exception:
        if isinstance(rec, int) and rec:
            return W0 - 2 * rec, H0 - 2 * rec
        return W0, H0


def _razones_horneado(tt) -> list:
    sh = tt.sh
    r = []
    if tt.fx is not None:
        nombres = []
        for it in getattr(tt.fx, "insts", []) or []:
            n = getattr(it, "nombre", "?")
            if n not in nombres:
                nombres.append(n)
        r.append("efectos: " + ", ".join(nombres) if nombres else "efectos")
    if sh.negro:
        return r
    if sh.freeze:
        r.append("congelado")
    if sh.ramp:
        r.append("rampa de velocidad")
    z0, z1 = max(sh.z[0], 1.0), max(sh.z[1], 1.0)
    if abs(z0 - z1) > 1e-6:
        r.append(f"zoom animado {z0:g}->{z1:g}")
    if max(z0, z1) > 1 + 1e-6 and (sh.px[0] or sh.px[1] or sh.py[0] or sh.py[1]):
        r.append("paneo/encuadre desplazado")
    if sh.sh:
        r.append(f"shake {sh.sh:g}")
    if sh.blur:
        r.append("desenfoque")
    if sh.dark:
        r.append(f"oscurecer {sh.dark:g}s")
    if sh.recorte and not isinstance(sh.recorte, int):
        r.append("recorte asimétrico")
    if getattr(sh, "color", None):
        r.append("corrección de color")
    return r


def _luts_del_plan(plan) -> list:
    """[(nombre, intensidad, donde)] de los efectos 'lut' del plan (en toma, grupo, global y presets)."""
    out = []
    try:
        from videostudio.efectos.integracion import expandir
        from videostudio.efectos.nucleo import resolver_params
    except Exception:
        return out
    raw = plan.raw

    def ver(lista, donde):
        try:
            for ef, ps, d in expandir(lista, donde):
                if ef.nombre == "lut":
                    p = resolver_params(ef, ps, d)
                    out.append((p.get("nombre"), p.get("intensidad", 1.0), d))
        except Exception:
            pass
    ver(raw.get("efectos"), "plan.efectos")
    for gi, g in enumerate(raw.get("timeline", [])):
        ver(g.get("efectos"), f"timeline[{gi}].efectos")
        for ti, t in enumerate(g.get("tomas", [])):
            ver(t.get("efectos"), f"timeline[{gi}].tomas[{ti}].efectos")
    return out


class Exportador:
    def __init__(self, plan_path: str, destino: str, cache_dir: str | None = None, jobs: int | None = None,
                 horneado: str = "h264", copiar_fuentes: str = "audio", marcadores: str = "compases",
                 log=print, progreso=None, calidad: str | None = None):
        self.plan_path = os.path.abspath(plan_path)
        self.destino = os.path.abspath(destino)
        self.media = os.path.join(self.destino, "media")
        self.cache = Cache(cache_dir) if cache_dir else Cache()
        from videostudio.engine.render import jobs_tomas
        self.jobs = jobs or jobs_tomas(ff.resolver_codec("auto"))
        self.horneado = horneado
        self.copiar_fuentes = copiar_fuentes
        self.modo_marcadores = marcadores
        self.log = log or _log_nulo
        self.prog = progreso or (lambda *a: None)
        self.notas = []
        self.calidad = calidad

    # ------------------------------------------------------------------ rutas
    def dir(self, *partes) -> str:
        p = os.path.join(self.media, *partes)
        os.makedirs(p, exist_ok=True)
        return p

    def fuente(self, ruta: str, tipo_copia: str) -> str:
        """Ruta que usará la exportación para un archivo original (copiado a media/fuentes si se pidió)."""
        if self.copiar_fuentes == "todo" or (self.copiar_fuentes == "audio" and tipo_copia == "audio"):
            dst = os.path.join(self.dir("fuentes"), os.path.basename(ruta))
            return M.copiar(ruta, dst)
        return ruta

    # ------------------------------------------------------------------ principal
    def construir(self) -> Linea:
        plan, avisos = cargar_plan(self.plan_path)
        self.plan = plan
        self.notas += [f"aviso del plan: {a}" for a in avisos]
        fps, W, H = plan.fps, plan.W, plan.H
        total = int(round(plan.total * fps))
        linea = Linea(nombre=plan.titulo, W=W, H=H, fps=fps, total=total)
        linea.info.update(plan=self.plan_path, duracion_s=plan.total, letterbox=plan.pad_y > 0,
                          imagen=f"{plan.VW}x{plan.VH}")
        self.linea = linea
        self.prog("tomas", 0.0)
        v1, v2, marc = self._tomas(plan, total)
        linea.video.append(v1)
        linea.video.append(v2)
        linea.marcadores += marc
        self.prog("capas", 0.0)
        linea.video += self._capas(plan, total)
        self.prog("overlays", 0.0)
        ov_pistas, marca, textos = self._overlays(plan, total)
        linea.video += ov_pistas
        if marca is not None:
            linea.video.append(marca)
        linea.textos = textos
        fund = self._fundidos(plan, total)
        if fund is not None:
            linea.video.append(fund)
        self.prog("audio", 0.0)
        linea.audio += self._audio(plan, total)
        linea.marcadores += self._marcadores_musica(plan, total)
        self._luts(plan)
        linea.marcadores.sort(key=lambda m: (m.cuadro, m.tipo))
        linea.notas = self.notas
        self.prog("listo", 1.0)
        return linea

    # ------------------------------------------------------------------ V1 / V2
    def _tomas(self, plan, total):
        from videostudio.engine.video import preparar_tomas, render_tomas
        fps = plan.fps
        trans_orig = [g.transicion for g in plan.grupos]
        # los mismos intermedios que el render (engine/calidad.py, NVENC si hay GPU): las tomas que ya hizo el render
        # final se reutilizan de la caché en vez de rehacerse con libx264
        from videostudio.engine.calidad import perfil
        venc = perfil(plan, self.calidad)["venc_int"]
        grupos = preparar_tomas(plan, self.cache, venc)
        orig = getattr(plan, "_fx_trans_orig", None) or trans_orig
        trans_fin = [g.transicion for g in plan.grupos]
        items = []
        cursor = 0
        for gi, g in enumerate(grupos):
            for k, tt in enumerate(g):
                n_tr = 0
                tr = None
                if k == 0 and gi > 0 and trans_fin[gi]:
                    n_tr = max(1, int(round(trans_fin[gi][1] * fps)))
                    tr = (orig[gi], trans_fin[gi])
                ini = cursor - n_tr
                cursor = ini + tt.frames
                razones = _razones_horneado(tt)
                if tt.sh.negro and tt.fx is None:
                    tipo = "hueco"
                elif razones:
                    tipo = "horneada"
                else:
                    tipo = "cruda"
                items.append(dict(gi=gi, k=k, tt=tt, sh=tt.sh, ini=ini, frames=tt.frames, tipo=tipo, tr=tr,
                                  n_tr=n_tr, razones=razones, grupo=plan.grupos[gi]))
        if cursor != total:
            self.notas.append(f"las tomas suman {cursor} cuadros (cada una se redondea a cuadros enteros, como en el "
                              f"motor) y la secuencia dura {total}: " + ("el motor corta el final, aquí también"
                                                                         if cursor > total else "el final queda en negro"))
        # render de las horneadas (con la caché del motor: las ya renderizadas se reutilizan)
        horneadas = [it["tt"] for it in items if it["tipo"] == "horneada"]
        if horneadas:
            self.log(f"   tomas horneadas: {len(horneadas)} (renderizando las que falten en la caché)")
            hechas, reus = render_tomas([horneadas], self.jobs,
                                        lambda k, n, t: self.prog("tomas", k / max(1, n)))
            self.log(f"   tomas: {hechas} renderizadas, {reus} desde caché")
        # rangos visibles y transiciones
        for it in items:
            it["vis0"] = it["ini"]
        for j, it in enumerate(items):
            nxt = items[j + 1] if j + 1 < len(items) else None
            it["vis1"] = min(total, nxt["ini"] if nxt else it["ini"] + it["frames"])
            it["vis0"] = min(it["vis0"], total)
        v1 = Pista("Tomas", "video", nota="tomas: crudas (archivo original) u horneadas (render del motor)")
        v2 = Pista("Crudas (desactivadas)", "video", nota="toma cruda equivalente a cada horneada, desactivada")
        marc = []
        for j, it in enumerate(items):
            if it["k"] == 0:
                g = it["grupo"]
                marc.append(Marcador(it["ini"], f"Grupo {g.id}", (plan.raw["timeline"][it["gi"]].get("etiqueta") or ""),
                                     "grupo"))
            if not it["tr"] or j == 0:
                continue
            (t_orig, t_fin) = it["tr"]
            prev = items[j - 1]
            T, n = it["ini"], it["n_tr"]
            nombre = t_orig[0]
            tipo = MAPA_TRANS.get(nombre)
            nota_cat = ""
            if tipo is None and t_fin[0] in ("fade", "dissolve"):
                tipo = "disolver"
                nota_cat = " (transición del catálogo: sus efectos de cola/cabeza van horneados en las tomas)"
            ph, sh_ = prev["tipo"] == "hueco", it["tipo"] == "hueco"
            if tipo is None or (ph and sh_):
                c = T
                if tipo is None:
                    marc.append(Marcador(T, f"Transición: {nombre} {t_orig[1]:g}s",
                                         f"En el motor era '{nombre}' ({t_orig[1]:g} s, {n} cuadros); aquí es un corte. "
                                         f"Rehazla con una transición de Premiere/Resolve si quieres.", "transicion"))
                it["vis0"] = prev["vis1"] = c
                continue
            if ph:
                c, al = T, "start-black"
            elif sh_:
                c, al = T + n, "end-black"
            else:
                c, al = T + n // 2, "center"
            prev["vis1"] = c
            it["vis0"] = c
            v1.transiciones.append(Transicion(inicio=T, dur=n, corte=c, tipo=tipo, alineacion=al, nombre=nombre))
            if nota_cat:
                marc.append(Marcador(T, f"Transición: {nombre}", nombre + nota_cat, "transicion"))
        # clips
        d_tomas = self.dir("tomas")
        W, H, VW, VH = plan.W, plan.H, plan.VW, plan.VH
        for j, it in enumerate(items):
            sh, tt = it["sh"], it["tt"]
            a, b = it["vis0"], it["vis1"]
            if b <= a or it["tipo"] == "hueco":
                continue
            nombre = f"T{j + 1:03d}_{M.slug(it['grupo'].id, 16)}_{it['k'] + 1:02d}"
            ref = sh.ref.replace("plan.", "")
            if it["tipo"] == "horneada":
                dst = os.path.join(d_tomas, nombre + (".mov" if self.horneado == "prores" else ".mp4"))
                self._hornear(tt.out, dst)
                med = M.sondear(dst, "video")
                v1.clips.append(Clip(nombre, med, a, b, fuente_s=(a - it["ini"]) / plan.fps, vel=1.0,
                                     escala=100.0 * VW / max(1, med.ancho), escala_fit=1.0, rol="horneada",
                                     notas=f"{ref}: horneada ({'; '.join(it['razones'])})"))
                if not sh.negro and sh.src:
                    v2.clips.append(self._clip_crudo(nombre + "_cruda", sh, it, a, b, activo=False,
                                                     notas=f"{ref}: toma cruda (desactivada) de {nombre}"))
            else:
                v1.clips.append(self._clip_crudo(nombre, sh, it, a, b, activo=True, notas=f"{ref}: toma cruda"))
        v1.ordenar()
        v2.ordenar()
        n_h = sum(1 for c in v1.clips if c.rol == "horneada")
        self.linea.info.update(tomas=len([i for i in items if i["tipo"] != "hueco"]), horneadas=n_h,
                               crudas=len(v1.clips) - n_h, huecos=sum(1 for i in items if i["tipo"] == "hueco"),
                               transiciones=len(v1.transiciones))
        self.items = items
        return v1, v2, marc

    def _hornear(self, src, dst):
        if os.path.exists(dst) and os.path.getsize(dst) > 0 and os.path.getmtime(dst) >= os.path.getmtime(src):
            return
        if self.horneado == "prores":
            ff.run(["-i", src, "-c:v", "prores_ks", "-profile:v", "2", "-pix_fmt", "yuv422p10le", "-vendor", "apl0",
                    "-an", dst + ".tmp.mov"], desc=f"ProRes {os.path.basename(dst)}")
            os.replace(dst + ".tmp.mov", dst)
        else:
            M.copiar(src, dst)

    def _clip_crudo(self, nombre, sh, it, a, b, activo, notas):
        plan = self.plan
        fps = plan.fps
        src = self.fuente(sh.src, "video")
        med = M.sondear(src, "video")
        if sh.ramp:
            v1_, v2_, tc = sh.ramp
            d = sh.d
            vel = (v1_ * min(tc, d) + v2_ * max(0.0, d - tc)) / max(d, 1e-6)
            notas += f" (rampa {v1_:g}->{v2_:g}: velocidad media {vel:.3f})"
        elif sh.freeze:
            vel = 1.0
            notas += " (en el motor es un cuadro congelado)"
        else:
            vel = sh.vel
        cw, ch = _tamano_recortado(med.ancho, med.alto, sh.recorte)
        cover = max(plan.VW / max(1, cw), plan.VH / max(1, ch))
        z = max(sh.z[0], 1.0)
        fit = min(plan.W / max(1, med.ancho), plan.H / max(1, med.alto))
        fuente_s = sh.ss + (a - it["ini"]) / fps * vel
        return Clip(nombre, med, a, b, fuente_s=fuente_s, vel=vel, activo=activo, escala=round(cover * z * 100, 3),
                    escala_fit=round(cover * z / fit, 5), rol="cruda" if activo else "referencia", notas=notas)

    # ------------------------------------------------------------------ capas
    def _capas(self, plan, total):
        W, H, VW, VH, pad = plan.W, plan.H, plan.VW, plan.VH, plan.pad_y
        fps = plan.fps
        d = self.dir("capas")
        pistas = []
        # flashes
        pf = Pista("Flashes", "video", nota="destellos del plan (aprox.: en el motor suman brillo)")
        for i, (ma, mb, alfas) in enumerate(M.flashes_agrupados(plan.flashes, fps, total)):
            out = os.path.join(d, f"flash_{i + 1:03d}.mov")
            M.mov_color((255, 255, 255), alfas, W, H, fps, out, zona=(0, pad, VW, VH))
            pf.clips.append(Clip(f"flash_{i + 1:03d}", M.sondear(out, "video"), ma, mb, rol="capa",
                                 notas=f"flash t={ma / fps:.2f}s"))
        pistas.append(pf)
        vin = plan.look.get("vineta")
        if vin is not False and vin is not None:
            out = os.path.join(d, "vineta.png")
            M.png_vineta(W, H, VW, VH, pad, vin, out)
            pv = Pista("Viñeta", "video", nota=f"vignette angle={vin}")
            pv.clips.append(Clip("vineta", M.sondear(out), 0, total, rol="capa", notas=f"viñeta {vin}"))
            pistas.append(pv)
        if pad > 0 or VH != H:
            out = os.path.join(d, "letterbox.png")
            M.png_letterbox(W, H, VH, pad, out)
            pl = Pista("Letterbox", "video", nota=f"barras negras (imagen {VW}x{VH})")
            pl.clips.append(Clip("letterbox", M.sondear(out), 0, total, rol="capa", notas="letterbox"))
            pistas.append(pl)
        # LUT del look (no se puede poner en el XML: capa de ajuste en Premiere / nodo en Resolve)
        L = plan.look
        if abs(L["contraste"] - 1) > 1e-9 or abs(L["saturacion"] - 1) > 1e-9 or abs(L["brillo"]) > 1e-9:
            out = os.path.join(self.dir("luts"), "look_plan.cube")
            M.cube_look({"contraste": L["contraste"], "saturacion": L["saturacion"], "brillo": L["brillo"]}, out)
            self.linea.info["lut_look"] = out
            self.linea.info["look"] = dict(contraste=L["contraste"], saturacion=L["saturacion"], brillo=L["brillo"])
        return [p for p in pistas if p.clips]

    def _fundidos(self, plan, total):
        fps, W, H = plan.fps, plan.W, plan.H
        fe, fs = plan.fundido_entrada, plan.fundido_salida
        p = Pista("Fundido", "video", nota="fundido de entrada y salida a negro (encima de todo)")
        d = self.dir("capas")
        if fe > 0:
            n = min(total, math.ceil(fe * fps - M.EPS))
            alfas = [1 - min(1.0, (m / fps) / fe) for m in range(n)]
            out = os.path.join(d, "fundido_entrada.mov")
            M.mov_color((0, 0, 0), alfas, W, H, fps, out)
            p.clips.append(Clip("fundido_entrada", M.sondear(out, "video"), 0, n, rol="capa"))
        if fs > 0:
            st = plan.total - fs
            m0 = max(0, math.ceil(st * fps - M.EPS))
            alfas = [min(1.0, max(0.0, (m / fps - st) / fs)) for m in range(m0, total)]
            out = os.path.join(d, "fundido_salida.mov")
            M.mov_color((0, 0, 0), alfas, W, H, fps, out)
            p.clips.append(Clip("fundido_salida", M.sondear(out, "video"), m0, total, rol="capa"))
        return p if p.clips else None

    # ------------------------------------------------------------------ overlays
    def _overlays(self, plan, total):
        from videostudio.engine.texto import png_overlay
        fps = plan.fps
        pngs = []
        for ov in plan.overlays:
            try:
                p, _ = png_overlay(ov, self.cache, fps)
            except TypeError:
                p, _ = png_overlay(ov, self.cache)
            pngs.append(p)
        try:
            from videostudio.engine.final import _x_linea
            xl = _x_linea(plan, pngs)
        except Exception as e:
            self.notas.append(f"no se pudo calcular 'linea' de los overlays: {e}")
            xl = {}
        d = self.dir("overlays")
        dt = self.dir("textos")
        self._pend_ov, self._clip_de = [], {}
        pistas = []          # lista de Pista (overlays)
        ocup = []            # por pista: lista de (m0, m1)
        marca = None
        textos = []
        raw_ovs = plan.raw.get("overlays", [])
        for n, (ov, png) in enumerate(zip(plan.overlays, pngs)):
            anim = M.Overlay(ov, png, plan.W, plan.H, fps, total, xl.get(n))
            segs = anim.segmentos()
            if not segs:
                continue
            m_ref = re.search(r"overlays\[(\d+)\]", ov.ref or "")
            raw = raw_ovs[int(m_ref.group(1))] if m_ref and int(m_ref.group(1)) < len(raw_ovs) else {}
            es_marca = ov.ref == "plan.proyecto.marca_agua"
            if ov.tipo == "escena":      # escena animada (motor de animación): secuencia con alfa -> .mov ProRes 4444
                esc = raw.get("escena") if isinstance(raw.get("escena"), dict) else {}
                etiqueta = esc.get("nombre") or "animacion"
            else:
                etiqueta = ov.spec.get("texto") if ov.tipo == "texto" else (
                    os.path.splitext(os.path.basename(ov.spec.get("imagen", "")))[0] if ov.tipo == "imagen" else "resplandor")
            base = f"O{n + 1:02d}_{M.slug(raw.get('id') or etiqueta)}" if not es_marca else "marca_agua"
            clips = []
            for si, (ma, mb, tipo) in enumerate(segs):
                if tipo == "fijo":
                    out = os.path.join(d, f"{base}.png")
                    parte = "fijo"
                else:
                    parte = "entrada" if si == 0 and len(segs) > 1 else ("salida" if si == len(segs) - 1 and len(segs) > 1
                                                                         else "anim")
                    out = os.path.join(d, f"{base}_{parte}.mov")
                # se codifican después, en paralelo y con caché (ver _codificar_overlays)
                self._pend_ov.append((anim, ov, png, ma, mb, tipo, out))
                clips.append(Clip(f"{base}_{parte}", None, ma, mb, rol="overlay",
                                  notas=f"{ov.ref.replace('plan.', '')}: {ov.tipo} '{etiqueta}' anim={ov.anim} ({parte})"))
                self._clip_de[out] = clips[-1]
            if es_marca:
                marca = Pista("Marca de agua", "video", clips=clips, nota="marca de agua del plan")
            else:
                m0, m1 = anim.m0, anim.m1
                # pista = 1 + la más alta de los overlays anteriores que se cruzan (conserva el orden de dibujo)
                req = 0
                for pi, ivs in enumerate(ocup):
                    if any(a < m1 and m0 < b for a, b in ivs):
                        req = pi + 1
                while len(pistas) <= req:
                    pistas.append(Pista(f"Overlays {len(pistas) + 1}", "video", nota="textos, logos, resplandores y animaciones"))
                    ocup.append([])
                pistas[req].clips += clips
                ocup[req].append((m0, m1))
            # PNG "limpio" (sin posicionar) para reutilizar
            if ov.tipo == "texto":
                limpio = os.path.join(dt, f"{base}.png")
                if "%" not in os.path.basename(png):
                    M.copiar(png, limpio)
                textos.append(self._info_texto(ov, raw, n, anim, limpio if os.path.exists(limpio) else ""))
        self._codificar_overlays(plan)
        for p in pistas:
            p.ordenar()
        return pistas, marca, textos

    def _codificar_overlays(self, plan):
        """PNG fijos y .mov ProRes 4444 de los overlays, EN PARALELO (4 hilos: el cuadro se arma con numpy/PIL y
        ffmpeg codifica) y con caché en <caché>/export_ov por contenido: exportar otra vez tras un cambio solo rehace
        los overlays que cambiaron (antes, ~85 s de los 145 s de una exportación con la caché del render llena)."""
        import json as _json

        from videostudio.engine.cache import clave as _clave, id_archivo
        from videostudio.engine.procesos import Ejecutor
        dc = os.path.join(self.cache.raiz, "export_ov")
        os.makedirs(dc, exist_ok=True)

        def uno(item):
            anim, ov, png, ma, mb, tipo, out = item
            ident = _json.dumps({k: v for k, v in vars(ov).items()}, sort_keys=True, default=str)
            k = _clave("export_ov", ident, png, id_archivo(png) if "%" not in os.path.basename(png) else png, ma, mb,
                       tipo, plan.W, plan.H, plan.fps, getattr(anim, "x_linea", None))
            cache = os.path.join(dc, k + os.path.splitext(out)[1])
            if not os.path.exists(cache):
                tmp = cache + ".tmp" + os.path.splitext(out)[1]
                if tipo == "fijo":
                    anim.cuadro(ma).save(tmp, optimize=True)
                else:
                    M.encode_mov((anim.cuadro(m) for m in range(ma, mb)), plan.W, plan.H, plan.fps, tmp)
                os.replace(tmp, cache)
            if os.path.exists(out):
                os.remove(out)
            M.copiar(cache, out)
            self._clip_de[out].medio = M.sondear(out, None if tipo == "fijo" else "video")
        with Ejecutor(max_workers=4) as ex:
            list(ex.map(uno, self._pend_ov))

    def _info_texto(self, ov, raw, n, anim, png):
        sp = ov.spec
        fps = self.plan.fps

        def hx(c):
            return "#%02X%02X%02X" % tuple(c[:3])
        fuente = sp.get("fuente", "")
        familia = ""
        try:
            from PIL import ImageFont
            f = ImageFont.truetype(fuente, 20)
            familia = " ".join(x for x in f.getname() if x)
        except Exception:
            pass
        return dict(n=n + 1, id=raw.get("id", ""), texto=sp.get("texto", ""), t_in=ov.t_in, t_out=ov.t_out,
                    cuadro_in=anim.m0, cuadro_out=anim.m1, estilo=raw.get("estilo", ""), tipografia=familia,
                    archivo_tipografia=fuente, tamano=sp.get("tamano"), color=hx(sp.get("color", (255, 255, 255))),
                    borde=sp.get("borde"), color_borde=hx(sp.get("borde_color", (10, 10, 20))),
                    sombra=sp.get("sombra"), sombra_opacidad=round(sp.get("sombra_alfa", 200) / 255, 3),
                    anim=ov.anim, pos=raw.get("pos", "centro"), centro_y=round(ov.y, 1),
                    centro_x=round(ov.x, 1) if ov.x is not None else "", alinear=ov.alinear, png=png)

    # ------------------------------------------------------------------ audio
    def _audio(self, plan, total):
        fps = plan.fps
        pistas = []
        # A1 música
        pm = Pista("Música", "audio", nota="tramos de la música sobre el archivo original")
        raw_tr = (plan.raw.get("musica") or {}).get("tramos", [])
        et = [(t.get("etiqueta") or "") for t in raw_tr]
        cfs = [float(t.get("crossfade", 0) or 0) for t in raw_tr]
        tramos = list(plan.tramos)
        # deshacer el ensanche del crossfade del motor: corte = en original, sin solape
        cortes = []
        for i, t in enumerate(tramos):
            cf = cfs[i] if i < len(cfs) else 0
            a, en = t.a, t.en
            if cf > 0 and i > 0:
                a, en = t.a + cf / 2, t.en + cf / 2
            cortes.append((a, en))
        for i, t in enumerate(tramos):
            a, en = cortes[i]
            b = t.b
            if i + 1 < len(tramos) and i + 1 < len(cfs) and cfs[i + 1] > 0:
                b = t.b - cfs[i + 1] / 2
            c0 = int(round(en * fps))
            c1 = int(round((en + b - a) * fps))
            c1 = min(c1, total)
            if c1 <= c0:
                continue
            src = self.fuente(t.src, "audio")
            med = M.sondear(src, "audio")
            nivel = 20 * math.log10(max(t.vol, 1e-6))
            pm.clips.append(Clip(f"musica_{i + 1:02d}", med, c0, c1, fuente_s=max(0.0, a + (c0 / fps - en)), rol="musica",
                                 nivel_db=nivel, notas=f"tramo {i + 1}: {a:.3f}-{b:.3f} s -> {en:.3f} s"
                                 + (f" ({et[i]})" if i < len(et) and et[i] else "")))
            if i > 0 and i < len(cfs) and cfs[i] > 0 and pm.clips[:-1]:
                n = max(1, int(round(cfs[i] * fps)))
                pm.transiciones.append(Transicion(inicio=c0 - n // 2, dur=n, corte=c0, tipo="audio",
                                                  nombre=f"crossfade {cfs[i]:g}s"))
        # empalmar cortes (redondeo) para que no queden huecos de 1 cuadro entre tramos contiguos
        for x, y in zip(pm.clips, pm.clips[1:]):
            if 0 < y.inicio - x.fin <= 1 or x.fin > y.inicio:
                x.fin = y.inicio
        pm.ordenar()
        self._alinear_musica(pm, fps)
        if pm.clips:
            pistas.append(pm)
        # A2 SFX (varias pistas si se solapan)
        d = self.dir("sfx")
        sfx_p = []
        hechos = {}
        for j, (tipo, T, vol) in enumerate(plan.sfx):
            if tipo not in hechos:
                if tipo.startswith("@"):   # sfx con archivo propio (blips/SFX 8-bit del compositor de escenas)
                    src = tipo[1:]
                    out = os.path.join(d, os.path.basename(src))
                    M.copiar(src, out)
                    hechos[tipo] = (out, M.sondear(out, "audio").dur_s)
                else:
                    out = os.path.join(d, f"{tipo}.wav")
                    hechos[tipo] = (out, M.wav_sfx(tipo, out))
            out, dur = hechos[tipo]
            med = M.sondear(out, "audio")
            if tipo.startswith("@"):
                tipo = os.path.splitext(os.path.basename(out))[0]
            c0 = int(round(T * fps))
            c1 = min(total, c0 + math.ceil(dur * fps - M.EPS))
            if c1 <= c0:
                continue
            cl = Clip(f"sfx_{j + 1:02d}_{tipo}", med, c0, c1, fuente_s=(c0 / fps - T) if c0 / fps > T else 0.0,
                      rol="sfx", nivel_db=20 * math.log10(max(vol, 1e-6)), notas=f"{tipo} t={T:g}s vol={vol:g}")
            for p in sfx_p:
                if all(c.fin <= c0 or c.inicio >= c1 for c in p.clips):
                    p.clips.append(cl)
                    break
            else:
                sfx_p.append(Pista(f"SFX {len(sfx_p) + 1}" if sfx_p else "SFX", "audio", clips=[cl],
                                   nota="efectos de sonido sintetizados (WAV)"))
        for p in sfx_p:
            p.ordenar()
        pistas += sfx_p
        # voz
        pistas += self._voz(plan, total)
        # ganancia global aproximada (el motor normaliza la mezcla con loudnorm)
        self._ganancia_global(plan, pistas, total)
        # referencia: la mezcla exacta del motor (desactivada)
        try:
            from videostudio.engine.audio import nivelar, render_audio
            wav, _ = render_audio(plan, self.cache, log=self.log)
            wav, _ = nivelar(plan, wav, self.cache, log=self.log)   # modo «medido»: la mezcla sale cruda; se nivela
            dst = os.path.join(self.dir("audio"), "mezcla_motor.wav")
            M.copiar(wav, dst)
            pr = Pista("Referencia: mezcla del motor", "audio", nota="mezcla final exacta del motor (desactivada)")
            pr.clips.append(Clip("mezcla_motor", M.sondear(dst, "audio"), 0, total, activo=False, rol="referencia",
                                 notas="mezcla final del motor (loudnorm incluido), desactivada: actívala para comparar"))
            pistas.append(pr)
        except Exception as e:
            self.notas.append(f"no se pudo copiar la mezcla del motor como referencia: {e}")
        return pistas

    def _alinear_musica(self, pista, fps):
        """El FCP7 XML solo admite puntos de entrada en cuadros enteros. Si todos los tramos de una canción caen en
        la misma fracción de cuadro (lo normal: salen de la misma rejilla de compases), se guarda una copia de la
        canción con ese pedacito de silencio al principio, y así cada punto de entrada queda exacto."""
        por_src = {}
        for c in pista.clips:
            por_src.setdefault(c.medio.ruta, []).append(c)
        for ruta, clips in por_src.items():
            fr = [(c.fuente_s * fps) % 1.0 for c in clips]
            f0 = fr[0]
            if any(min(abs(f - f0), 1 - abs(f - f0)) > 1e-3 for f in fr) or min(f0, 1 - f0) < 1e-3:
                if any(min(f, 1 - f) > 1e-3 for f in fr):
                    self.notas.append(f"música {os.path.basename(ruta)}: los tramos caen en fracciones de cuadro "
                                      "distintas; en el FCP7 XML sus entradas se redondean al cuadro")
                continue
            med = clips[0].medio
            sr = med.sr or 48000
            pad_n = int(round((1.0 - f0) / fps * sr))
            base, ext = os.path.splitext(os.path.basename(ruta))
            dst = os.path.join(self.dir("fuentes"), f"{base}_alineada_{pad_n}m.wav")
            if not os.path.exists(dst):
                ff.run(["-i", ruta, "-af", f"adelay={pad_n}S:all=1", "-c:a", "pcm_s24le", dst + ".tmp.wav"],
                       desc="música alineada")
                os.replace(dst + ".tmp.wav", dst)
            nm = M.sondear(dst, "audio")
            for c in clips:
                c.medio = nm
                c.fuente_s += pad_n / sr
                c.notas += f" (copia alineada: +{pad_n} muestras de silencio al inicio)"
            self.linea.info.setdefault("musica_alineada", []).append(dict(original=ruta, copia=dst, muestras=pad_n))
            if os.path.normcase(ruta).startswith(os.path.normcase(self.media)) and os.path.exists(ruta):
                os.remove(ruta)          # la copia sin alinear ya no se usa

    def _voz(self, plan, total):
        cfg = plan.raw.get("voz")
        if cfg is None or cfg.get("activa") is False:
            return []
        fps = plan.fps
        try:
            from videostudio.engine.audio import _tramos_voz_plan
            voz = _tramos_voz_plan(plan, log=self.log)
        except Exception as e:
            self.notas.append(f"voz: no se pudo preparar ({e}); exporta sin la pista de voz")
            return []
        if not voz:
            return []
        d = self.dir("voz")
        copias = {}

        def medio_de(ruta, alias):
            if ruta not in copias:
                dst = os.path.join(d, f"{alias}_{os.path.basename(ruta)}")
                copias[ruta] = M.sondear(M.copiar(ruta, dst), "audio")
            return copias[ruta]
        alias_de = {}
        for k, v in (plan.raw.get("fuentes") or {}).items():
            p = v if isinstance(v, str) else v.get("ruta", "")
            alias_de[os.path.normcase(os.path.abspath(os.path.join(plan.base_dir, os.path.expandvars(p))))] = k
        vol_voz = float(voz["cfg"].get("volumen", 1.0))
        pv = Pista("Voz", "audio", nota="voz sincronizada (separada/limpia por videostudio.voz)")
        for n, (src, ss, t, dd, vel) in enumerate(voz["piezas_voz"]):
            med = medio_de(voz["prep"][src]["voz"], M.slug(alias_de.get(os.path.normcase(src), "voz"), 8))
            c0, c1 = int(round(t * fps)), min(total, int(round((t + dd) * fps)))
            if c1 > c0:
                pv.clips.append(Clip(f"voz_{n + 1:03d}", med, c0, c1, fuente_s=ss + (c0 / fps - t) * vel, vel=vel,
                                     rol="voz", nivel_db=20 * math.log10(max(vol_voz, 1e-6))))
        crudos = [it for it in (cfg.get("continua") or []) if isinstance(it, dict)]
        n_ia = 0
        for n, c in enumerate(voz["continua"]):
            med = medio_de(voz["prep"][c["src"]]["voz"], "continua")
            c0, c1 = int(round(c["t"] * fps)), min(total, int(round((c["t"] + c["b"] - c["a"]) * fps)))
            # voz generada con IA (docs/voces.md §6): etiqueta visible en el nombre del clip y un marcador
            tts = next((it.get("_tts") for it in crudos if isinstance(it.get("_tts"), dict)
                        and abs(float(it.get("en", -1)) - c["t"]) < 1e-3 and abs(float(it.get("desde", -1)) - c["a"]) < 1e-3),
                       None) or {}
            es_ia = bool(tts.get("sintetica") or tts.get("clonada"))
            if c1 > c0:
                nombre = f"voz_continua_{n + 1:02d}" + ("_VOZ_IA" + ("_clonada" if tts.get("clonada") else "")
                                                        if es_ia else "")
                pv.clips.append(Clip(nombre, med, c0, c1, fuente_s=c["a"], rol="voz",
                                     nivel_db=20 * math.log10(max(vol_voz * c["vol"], 1e-6))))
                if es_ia:
                    n_ia += 1
                    self.linea.marcadores.append(Marcador(
                        c0, "Voz IA", f"Voz generada con IA{' (clonada)' if tts.get('clonada') else ''}: "
                        f"{str(tts.get('texto') or '')[:80]} · voz {tts.get('voz') or '-'} · consentimiento "
                        f"{tts.get('consentimiento') or '-'}", "voz_ia"))
        if n_ia:
            self.linea.info["voz_ia"] = n_ia
            self.notas.append(f"{n_ia} locución(es) con voz generada con IA: van marcadas «Voz IA» en la pista de voz")
        # sin solapes en una pista: si dos piezas se cruzan (redondeo), recorta la anterior
        pv.ordenar()
        for x, y in zip(pv.clips, pv.clips[1:]):
            if x.fin > y.inicio:
                x.fin = y.inicio
        pv.clips = [c for c in pv.clips if c.fin > c.inicio]
        out = [pv] if pv.clips else []
        if voz["modo_orig"] != "ninguno" and voz["piezas_orig"]:
            orig = voz["cfg"].get("original") or {}
            clave = "resto" if voz["modo_orig"] == "resto" else "completo"
            po = Pista("Audio original", "audio", nota=f"audio original de los videos ({voz['modo_orig']})")
            for n, (src, ss, t, dd, vel) in enumerate(voz["piezas_orig"]):
                ruta = voz["prep"][src].get(clave) or voz["prep"][src].get("completo")
                if not ruta:
                    continue
                med = medio_de(ruta, clave)
                c0, c1 = int(round(t * fps)), min(total, int(round((t + dd) * fps)))
                if c1 > c0:
                    po.clips.append(Clip(f"orig_{n + 1:03d}", med, c0, c1, fuente_s=ss, vel=vel, rol="original",
                                         nivel_db=20 * math.log10(max(float(orig.get("volumen", 0.7)), 1e-6))))
            po.ordenar()
            for x, y in zip(po.clips, po.clips[1:]):
                if x.fin > y.inicio:
                    x.fin = y.inicio
            if po.clips:
                out.append(po)
        duck = (voz["cfg"].get("ducking") or {}).get("modo", "tramos")
        if duck != "ninguno":
            self.notas.append(f"voz: el ducking del motor ({duck}, {voz['cfg'].get('ducking', {}).get('reduccion_db', 12)} dB) "
                              "no se exporta; en Premiere usa Essential Sound > Ducking sobre A1")
        return out

    def _ganancia_global(self, plan, pistas, total):
        """Mide la sonoridad de la mezcla exportada (sin loudnorm) y ajusta todos los niveles para acercarse al
        objetivo del motor: `lufs` exacto en el modo «medido» (el de siempre desde el 9-nov-2026, docs/calidad.md §3);
        lufs + ganancia_final solo en el modo «dinamico» (loudnorm de una pasada)."""
        clips = [c for p in pistas for c in p.clips if c.activo]
        if not clips:
            return
        objetivo = plan.mezcla["lufs"] + (plan.mezcla["gan"] if plan.mezcla.get("nivelado") == "dinamico" else 0)
        args, fc, labs = [], [], []
        idx = {}
        for c in clips:
            if c.medio.ruta not in idx:
                idx[c.medio.ruta] = len(idx)
                args += ["-i", c.medio.ruta]
        fps = plan.fps
        for n, c in enumerate(clips):
            a = c.fuente_s
            L = c.dur / fps * c.vel
            tempo = ""
            if abs(c.vel - 1) > 1e-6:
                from videostudio.engine.audio import _atempo
                tempo = _atempo(c.vel) + ","
            fc.append(f"[{idx[c.medio.ruta]}:a]atrim=start={a:.6f}:end={a + L:.6f},asetpts=PTS-STARTPTS,"
                      f"aformat=sample_rates=48000:channel_layouts=stereo,{tempo}volume={c.nivel_db:.3f}dB,"
                      f"adelay={int(round(c.inicio / fps * 48000))}S:all=1[m{n}]")
            labs.append(f"[m{n}]")
        fc.append("".join(labs) + f"amix=inputs={len(labs)}:normalize=0:duration=longest,atrim=0:{total / fps:.4f},"
                  "ebur128=framelog=quiet[a]")
        fcf = os.path.join(self.cache.raiz, "tmp", f"fc_export_loud_{os.getpid()}.txt")
        with open(fcf, "w", encoding="utf-8") as fh:
            fh.write(";\n".join(fc))
        try:
            import subprocess
            p = subprocess.run([ff.FFMPEG, "-hide_banner", "-nostdin", "-v", "info", "-y"] + args +
                               ["-/filter_complex", fcf, "-map", "[a]", "-f", "null", "-"],
                               capture_output=True, text=True, encoding="utf-8", errors="replace",
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            txt = p.stderr
            if p.returncode != 0:
                raise RuntimeError(txt.strip().splitlines()[-1] if txt.strip() else f"código {p.returncode}")
        except Exception as e:
            self.notas.append(f"no se pudo medir la sonoridad de la mezcla exportada: {e}")
            return
        finally:
            if os.path.exists(fcf):
                os.remove(fcf)
        m = re.findall(r"I:\s+(-?[\d.]+) LUFS", txt or "")
        if not m:
            # ff.run usa -v error: repetir con info
            self.notas.append("no se pudo leer la sonoridad (ebur128)")
            return
        L = float(m[-1])
        g = max(-24.0, min(12.0, objetivo - L))
        for c in clips:
            c.nivel_db = round(c.nivel_db + g, 2)
        self.linea.info["sonoridad"] = dict(medida_lufs=L, objetivo_lufs=objetivo, ganancia_db=round(g, 2))

    # ------------------------------------------------------------------ marcadores
    def _marcadores_musica(self, plan, total):
        fps = plan.fps
        out = []
        raw_tr = (plan.raw.get("musica") or {}).get("tramos", [])
        for i, t in enumerate(plan.tramos):
            et = raw_tr[i].get("etiqueta", "") if i < len(raw_tr) else ""
            cf = float(raw_tr[i].get("crossfade", 0) or 0) if i < len(raw_tr) else 0
            en = t.en + (cf / 2 if cf > 0 and i > 0 else 0)
            out.append(Marcador(int(round(en * fps)), f"Música {i + 1}" + (f": {et}" if et else ""),
                                f"tramo {i + 1} de la música", "seccion"))
        if self.modo_marcadores in ("compases", "beats"):
            try:
                from videostudio.efectos.integracion import rejilla_beats
                beats, spb, bpc = rejilla_beats(plan)
            except Exception as e:
                self.notas.append(f"no se pudo calcular la rejilla de beats: {e}")
                beats, bpc = [], 4
            ultimo = -1
            for tb, k in beats:
                es_compas = (k % bpc) == 0
                if self.modo_marcadores == "compases" and not es_compas:
                    continue
                c = int(round(tb * fps))
                if c == ultimo or c >= total:
                    continue
                ultimo = c
                out.append(Marcador(c, f"Compás {k // bpc}" if es_compas else f"b{k % bpc + 1}",
                                    f"beat {k} de la canción (t={tb:.3f} s)", "compas" if es_compas else "beat"))
        return out

    # ------------------------------------------------------------------ LUTs de efectos
    def _luts(self, plan):
        usadas = _luts_del_plan(plan)
        info = []
        for nombre, intensidad, donde in usadas:
            src = os.path.join(DIR_LUTS, f"{nombre}.cube")
            if os.path.exists(src):
                M.copiar(src, os.path.join(self.dir("luts"), f"{nombre}.cube"))
            info.append(dict(nombre=nombre, intensidad=intensidad, donde=donde, existe=os.path.exists(src)))
        self.linea.info["luts_efectos"] = info
