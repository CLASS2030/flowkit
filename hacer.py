"""FlowKit - cola de acciones: enfoca, pulsa, pega, captura y verifica en un proceso.

Uso:
    python flowkit/hacer.py --plan plan.json
    python flowkit/hacer.py --acciones '[{"accion":"enfocar","ventana":"blender"}, ...]'
    python flowkit/hacer.py --acciones -            (plan JSON por stdin)
    python flowkit/hacer.py --atajo vista_frente --ventana blender   (perfil blender)

Plan: {"perfil":"blender","acciones":[...]} o solo la lista de acciones.
Cada accion tiene "accion":
    enfocar   ventana (texto, hwnd o indice) / hwnd
    mover     x,y  o  px,py (0..1 dentro de la ventana enfocada) [+ ventana]
    tecla     tecla (numpad1, enter, f3, v, ...) y mods: ["ctrl","shift","alt"]
    atajo     nombre del perfil; opcional "ventana"
    texto     texto: copia y pega con Ctrl+V
    pegar     texto  o  archivo (+ exec: true para exec(open(ruta).read()))
    esperar   ms
    estado    devuelve el JSON de estado.py
    capturar  ventana / destino / recorte [x,y,w,h] / escala / esperar_ms
    script    archivo, resultado (json), espera_ms: pega exec(open(archivo).read()),
              espera a que el script escriba el JSON de resultado y lo devuelve
    confirmar (en cualquier accion) objeto JSON o true: tras ejecutar la accion
              espera con la sonda a que su efecto se vea. Si no se ve reintenta
              (reintento, 1 por defecto) y falla con "sin_efecto" (captura y
              estado incluidos). Campos: tipo (cambio|titulo|ventana), ms
              (2000), paso_ms (80), reintento (1), captura (ruta de la captura
              de fallo) y los campos de la condicion (slot, rejilla, umbral,
              min_cambio, zona, excluir, contiene, texto, ventana). Con tipo
              "cambio" se marca la ventana justo antes de la accion.
    ejecutar  orden compuesta: enfoca, abre consola, corre el pre-vuelo del
              perfil si existe (arranque), corre el script, vuelve a 3D,
              encuadra y toma las capturas que pidas (ver capturas). Con
              "arranque": false se salta el pre-vuelo. Las esperas fijas
              (pausa_consola_ms, pausa_vista_ms) son ahora el maximo de una
              espera observable por cambio de la ventana (sonda).
    arrastrar ventana, boton (central/izq/der), de [px,py], a [px,py], ms:
              arrastre con fracciones de la ventana (0..1); sirve para orbitar
    rueda     pasos (positivo = zoom in), ventana opcional para centrar cursor
    clic      ventana + px,py (0..1) o x,y en pantalla; boton; doble
    esperar_estable  ventana, ms: espera hasta que la ventana deje de cambiar
              (sin escribir imagen; mas barato que esperar fijo)
    pixel     x,y (pantalla) o rx,ry (relativo a la ventana) [radio, ventana]:
              color RGB en ese punto sin capturar imagen (JSON barato)
    marcar    slot, ventana: guarda una marca en memoria para comparar despues
    diff      slot, rejilla, umbral, min_celda, min_cambio, zona, paso, excluir, ventana:
              compara con la marca y resume por celdas que cambio (sin imagen)
    esperar_condicion  tipo (cambio|titulo|ventana), ms, paso_ms:
              - cambio: slot (y marcar: true para marcar justo antes), rejilla,
                umbral, min_celda, min_cambio, zona, excluir, paso, ventana
              - titulo: ventana, contiene (vacio = espera a que cambie el titulo)
              - ventana: texto, existente (true = vale una ya abierta)
              Si vence sin cumplirse falla el plan (salvo "opcional": true).
    vista     azimut (0=frente, 90=derecha), elevacion (0=horizonte, 90=arriba),
              rueda (pasos de zoom), ventana, encuadrar (true = Frame All antes):
              pone el viewport en ese angulo con pasos de orbita Numpad de 15
              grados desde el frente (los angulos se redondean al paso mas
              cercano) y devuelve los pasos aplicados
    capturar_plan  tomas: lista en TU orden de {nombre, destino, vista
              {azimut, elevacion, rueda} o atajo o vista_nombre, recorte,
              escala, esperar_ms, forma (rect|circulo|elipse)}; captura cada
              toma y arma la hoja de contacto en ese mismo orden (hoja,
              hoja_ancho, hoja_cols, sin_hoja). Devuelve capturas y hoja.
    auditar   apoyos [[pieza,soporte]], uniones [[pieza,contenedor]], centros
              [[a,b,tol_mm?]], grupos_altura [[nombres]], interiores
              [[contenedor,pieza]], rotaciones [nombres], verificar_mallas
              (true por defecto), tol_* opcionales: barrido atomico de
              deteccion en Blender (blender_util.auditar) que devuelve SOLO
              las anomalias en JSON compacto (sin imagenes ni volcados
              verbosos). Pensado como verificacion final: una pasada barata
              en vez de revisar captura a captura.

Imprime una linea JSON: ok, perfil, hechas, total, resultado, resultados,
script, estado, ventana, alertas, confirmaciones, sin_efecto, error.
`resultado` es el de la ultima accion que devuelve datos (capturar, mover,
ejecutar) y `resultados` la lista paso a paso de todas las que devolvieron
datos (para no perder diff/pixel intermedios); `script` es el JSON de la
ultima accion script (si el script lanzo una excepcion trae `_fk_error` y el
`traceback`, y el plan falla con ese error); `estado` es el ultimo JSON de
estado.py pedido en el plan; `ventana` es la ventana del plan con su tamano y
posicion actuales; `confirmaciones` resume las confirmaciones hechas;
`sin_efecto` trae el detalle (captura, estado, intentos) cuando una
confirmacion fallo.
Alertas: ventana nueva en el proceso (dialogo) o foco cambiado a otra ventana.
Solo Windows.
"""
import argparse
import contextlib
import io
import json
import os
import sys
import time

import entrada
import estado
import portapapeles
import ventanas

AQUI = os.path.dirname(os.path.abspath(__file__))
PERFILES = os.path.join(AQUI, "perfiles")


def cargar_perfil(nombre):
    ruta = os.path.join(PERFILES, nombre + ".json")
    with open(ruta, encoding="utf-8") as f:
        return json.load(f)


def _alerta(alertas, txt):
    if txt not in alertas:
        alertas.append(txt)


def _resolver_ventana(valor, ctx):
    if valor is None:
        return ctx.get("ventana")
    if isinstance(valor, int):
        return ventanas.buscar(hwnd=valor)
    txt = str(valor).strip()
    if txt.isdigit():
        return ventanas.buscar(hwnd=int(txt)) or ventanas.buscar(indice=int(txt))
    return ventanas.buscar(texto=txt)


def _objetivo_sonda(paso, ctx):
    """Objetivo de captura para la sonda: 'pantalla' o una ventana (por defecto la del contexto)."""
    import vivo
    if "ventana" in paso:
        valor = paso["ventana"]
        if valor is None or (isinstance(valor, str) and valor.strip().lower() == "pantalla"):
            return vivo.objetivo("pantalla")
        v = _resolver_ventana(valor, ctx)
        if not v:
            raise ValueError("ventana no encontrada (%s)" % valor)
    else:
        v = ctx.get("ventana")
    if not v:
        return vivo.objetivo("pantalla")
    try:
        obj = vivo.objetivo("ventana", v["hwnd"])
    except LookupError:
        raise ValueError("la ventana '%s' no esta visible para la sonda" % v.get("titulo", "?"))
    if obj.get("modo") != "ventana":
        raise ValueError("la ventana '%s' no esta visible para la sonda" % v.get("titulo", "?"))
    return obj


def _normalizar(paso):
    if "accion" in paso:
        return paso
    if "tecla" in paso:
        return dict(paso, accion="tecla")
    if "texto" in paso:
        return dict(paso, accion="texto")
    if "espera_ms" in paso:
        return dict(paso, accion="esperar", ms=paso["espera_ms"])
    if "archivo" in paso:
        return dict(paso, accion="pegar")
    return paso


def _ventana_info(v):
    """Resumen corto de una ventana: tamano y posicion incluidos."""
    if not v:
        return None
    claves = ("hwnd", "pid", "app", "titulo", "x", "y", "ancho", "alto", "minimizada")
    return {k: v.get(k) for k in claves if k in v}


class SinEfecto(Exception):
    """La accion se envio pero la sonda no vio su efecto (tras reintentar)."""

    def __init__(self, mensaje, detalle=None):
        Exception.__init__(self, mensaje)
        self.detalle = detalle or {}


def _conf_preparar(cfg, ctx):
    """Prepara una confirmacion: guarda el estado previo segun el tipo."""
    import sonda
    tipo = str(cfg.get("tipo") or cfg.get("condicion") or "cambio").strip().lower()
    if tipo == "cambio":
        obj = _objetivo_sonda(cfg, ctx)
        slot = cfg.get("slot", "confirmar")
        sonda.marcar(obj, slot)
        return {"tipo": tipo, "obj": obj, "slot": slot}
    if tipo == "titulo":
        v = _resolver_ventana(cfg.get("ventana"), ctx)
        if not v:
            raise ValueError("confirmar (titulo) necesita una ventana")
        return {"tipo": tipo, "hwnd": v["hwnd"], "titulo_inicial": sonda.titulo_de(v["hwnd"])}
    if tipo in ("ventana", "dialogo"):
        try:
            base = {w["hwnd"] for w in ventanas.listar()}
        except Exception:
            base = set()
        return {"tipo": "ventana", "base": base}
    raise ValueError("confirmar: tipo desconocido '%s' (usa cambio, titulo o ventana)" % tipo)


def _conf_esperar(cfg, prep):
    """Espera el efecto de la accion segun la confirmacion preparada."""
    import sonda
    tipo = prep["tipo"]
    max_ms = int(cfg.get("ms", 2000))
    paso_ms = int(cfg.get("paso_ms", 80))
    if tipo == "cambio":
        rejilla = sonda.parse_rejilla(cfg.get("rejilla", "8x5"))
        zona = sonda.parse_zona(cfg["zona"]) if cfg.get("zona") else None
        excluir = sonda.parse_excluir(cfg["excluir"]) if cfg.get("excluir") else None
        return sonda.esperar_cambio(
            prep["obj"], prep["slot"], max_ms, paso_ms, rejilla,
            int(cfg.get("umbral", sonda.UMBRAL_DEFECTO)),
            float(cfg.get("min_celda", sonda.MIN_CELDA_DEFECTO)),
            float(cfg.get("min_cambio", sonda.MIN_CAMBIO_DEFECTO)),
            zona, int(cfg["paso"]) if cfg.get("paso") else None, excluir)
    if tipo == "titulo":
        return sonda.esperar_titulo(prep["hwnd"], cfg.get("contiene", ""), max_ms, paso_ms,
                                    prep["titulo_inicial"])
    return sonda.esperar_ventana(cfg.get("texto", ""), max_ms, paso_ms, False, prep["base"])


def _captura_fallo(cfg, ctx):
    """Captura la ventana para diagnosticar un sin_efecto."""
    import tempfile
    destino = cfg.get("captura") or os.path.join(tempfile.gettempdir(), "flowkit_sin_efecto.png")
    try:
        import capturar
        v = _resolver_ventana(cfg.get("ventana"), ctx)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            if v is None:
                rc = capturar.capturar_pantalla(destino)
            else:
                rc = capturar.capturar_ventana(destino, v, False, None, 0.75, 600)
        return destino if rc == 0 else None
    except Exception:
        return None


def _con_cambio(hwnd, fn, max_ms, zona=None):
    """Ejecuta fn y espera a que la ventana cambie (sonda en vez de espera fija).

    Devuelve {"verificado", "ms"} y "nota" si no se verifico. Si la sonda no
    puede medir la ventana, ejecuta fn y espera fijo max_ms/2.
    """
    import vivo
    import sonda
    max_ms = max(50, int(max_ms))
    obj = None
    try:
        o = vivo.objetivo("ventana", int(hwnd))
        if o.get("modo") == "ventana":
            obj = o
    except Exception:
        obj = None
    if obj is None:
        fn()
        time.sleep(max_ms / 2000.0)
        return {"verificado": False, "ms": 0, "nota": "sonda no disponible; espera fija"}
    try:
        sonda.marcar(obj, "__efecto")
        t0 = time.time()
        fn()
        r = sonda.esperar_cambio(obj, "__efecto", max_ms, 60, (8, 5), sonda.UMBRAL_DEFECTO,
                                 sonda.MIN_CELDA_DEFECTO, sonda.MIN_CAMBIO_DEFECTO,
                                 zona, None, None)
        res = {"verificado": bool(r.get("ok") and r.get("cambiado")),
               "ms": int((time.time() - t0) * 1000)}
        if not res["verificado"]:
            res["nota"] = r.get("error") or "sin cambio"
        return res
    finally:
        try:
            sonda.cerrar()
        except Exception:
            pass


def _pre_vuelo(ruta_script, hwnd, ms_espera, ctx):
    """Corre el script de arranque del perfil y devuelve su JSON de estado."""
    import shutil
    import tempfile
    if not os.path.exists(ruta_script):
        raise ValueError("no existe el script de arranque %s" % ruta_script)
    carpeta = tempfile.mkdtemp(prefix="flowkit_pre_")
    base = "pre_%d_%d" % (os.getpid(), int(time.time() * 1000) % 1000000)
    envoltura = os.path.join(carpeta, base + ".py")
    resultado = os.path.join(carpeta, base + ".json")
    with open(envoltura, "w", encoding="utf-8") as f:
        f.write("_ns = {'__name__': '__main__', 'RESULTADO': %r}\n" % resultado)
        f.write("exec(compile(open(%r, encoding='utf-8').read(), %r, 'exec'), _ns)\n" % (
            ruta_script, ruta_script))
        f.write("del _ns\n")
    ultimo = None
    try:
        for intento in (1, 2):
            try:
                datos = _accion({"accion": "script", "archivo": envoltura,
                                 "resultado": resultado, "espera_ms": ms_espera}, ctx)
                if isinstance(datos, dict):
                    datos["intentos"] = intento
                return datos
            except Exception as e:
                ultimo = e
                time.sleep(0.5)
        st = estado.leer()
        act = st.get("ventana_activa") or {}
        extra = [w.get("titulo", "?") for w in st.get("mismo_proceso", [])
                 if w.get("hwnd") != act.get("hwnd")]
        detalle = {"estado": st, "error_script": str(ultimo)}
        _sc = ctx.get("script") or {}
        if isinstance(_sc, dict) and _sc.get("traceback"):
            detalle["traceback_script"] = _sc["traceback"]
        if extra:
            detalle["dialogos"] = extra
        raise SinEfecto(
            "pre-vuelo sin respuesta en la consola de Blender (%s)%s" % (
                ultimo, (". Ventanas extra del proceso: %s" % "; ".join(extra)) if extra else ""),
            detalle)
    finally:
        shutil.rmtree(carpeta, ignore_errors=True)


def _accion_base(paso, ctx):
    paso = _normalizar(paso)
    a = paso.get("accion")
    perfil = ctx.get("perfil") or {}

    if a == "enfocar":
        v = _resolver_ventana(paso.get("ventana"), ctx)
        if not v:
            raise ValueError("ventana no encontrada (%s)" % paso.get("ventana"))
        if not entrada.enfocar(v["hwnd"]):
            raise ValueError("no se pudo poner al frente '%s'" % v["titulo"])
        ctx["ventana"] = v
        ctx["enfocada"] = True
        return None

    if a == "mover":
        if "x" in paso and "y" in paso:
            x, y = int(paso["x"]), int(paso["y"])
        else:
            v = _resolver_ventana(paso.get("ventana"), ctx)
            if not v:
                raise ValueError("mover necesita x,y o una ventana")
            x = v["x"] + int(v["ancho"] * float(paso.get("px", 0.5)))
            y = v["y"] + int(v["alto"] * float(paso.get("py", 0.5)))
        entrada.mover_cursor(x, y)
        return {"x": x, "y": y}

    if a == "tecla":
        mods = [m.lower() for m in paso.get("mods", [])]
        entrada.tecla(entrada.resolver_vk(paso["tecla"]), ctrl="ctrl" in mods,
                      shift="shift" in mods, alt="alt" in mods)
        return None

    if a in ("texto", "pegar"):
        if paso.get("archivo"):
            ruta = os.path.abspath(paso["archivo"])
            if not os.path.exists(ruta):
                raise ValueError("no existe el archivo %s" % ruta)
            if paso.get("exec"):
                txt = "exec(open(%r).read())" % ruta
            else:
                with open(ruta, encoding="utf-8") as f:
                    txt = f.read()
        else:
            txt = paso.get("texto", "")
        portapapeles.copiar(txt)
        time.sleep(0.08)
        entrada.tecla(0x56, ctrl=True)
        time.sleep(0.1)
        return {"chars": len(txt)}

    if a == "atajo":
        nombre = paso.get("nombre")
        atajos = perfil.get("atajos", {})
        if nombre not in atajos:
            raise ValueError("atajo desconocido: %s (perfil %s)" % (nombre, perfil.get("programa", "?")))
        if paso.get("ventana") is not None:
            _accion({"accion": "enfocar", "ventana": paso["ventana"]}, ctx)
        for p in atajos[nombre]:
            _accion(p, ctx)
        return None

    if a == "esperar":
        time.sleep(max(0, int(paso.get("ms", 0))) / 1000.0)
        return None

    if a == "estado":
        return estado.leer()

    if a == "capturar":
        import capturar
        v = _resolver_ventana(paso.get("ventana"), ctx)
        destino = paso.get("destino") or os.path.join(AQUI, "captura.png")
        recorte = tuple(paso["recorte"]) if paso.get("recorte") else None
        escala = float(paso.get("escala", 1.0))
        espera_ms = int(paso.get("esperar_ms", 0) or 0)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            if v is None:
                rc = capturar.capturar_pantalla(destino)
            else:
                rc = capturar.capturar_ventana(destino, v, False, recorte, escala, espera_ms,
                                               forma=paso.get("forma", "rect"))
        mensaje = buf.getvalue().strip()
        if rc != 0:
            raise ValueError("captura fallo: %s" % mensaje)
        return {"destino": destino, "mensaje": mensaje, "ventana": _ventana_info(v)}

    if a == "script":
        archivo = os.path.abspath(paso["archivo"])
        if not os.path.exists(archivo):
            raise ValueError("no existe el script %s" % archivo)
        resultado_ruta = os.path.abspath(paso["resultado"]) if paso.get("resultado") else None
        # Con resultado: se pega una envoltura que captura la excepcion del
        # script y la escribe en el JSON (_fk_error + traceback), en vez de
        # esperar en silencio hasta el timeout. Sin resultado: exec directo.
        envoltura = None
        pegar = "exec(open(%r).read())" % archivo
        if resultado_ruta is not None:
            import tempfile
            fd, envoltura = tempfile.mkstemp(prefix="flowkit_script_", suffix=".py")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write("import traceback as _fk_tb, json as _fk_json\n")
                f.write("try:\n")
                f.write("    exec(compile(open(%r, encoding='utf-8').read(), %r, 'exec'), globals())\n" % (archivo, archivo))
                f.write("except Exception as _fk_e:\n")
                f.write("    _fk_d = {'ok': False, '_fk_error': True, 'script': %r,\n" % archivo)
                f.write("             'error': '%s: %s' % (type(_fk_e).__name__, _fk_e),\n")
                f.write("             'traceback': _fk_tb.format_exc()}\n")
                f.write("    try:\n")
                f.write("        with open(%r, 'w', encoding='utf-8') as _fk_f:\n" % resultado_ruta)
                f.write("            _fk_json.dump(_fk_d, _fk_f)\n")
                f.write("    except Exception:\n")
                f.write("        pass\n")
                f.write("    raise\n")
            pegar = "exec(open(%r).read())" % envoltura
        t0 = time.time()
        try:
            # limpiar texto que haya quedado en la linea de la consola
            entrada.tecla(0x23)              # End
            entrada.tecla(0x24, shift=True)  # Shift+Home
            entrada.tecla(0x2E)              # Delete
            portapapeles.copiar(pegar)
            time.sleep(0.08)
            entrada.tecla(0x56, ctrl=True)
            time.sleep(0.25)
            obj = ctx.get("ventana")
            if obj:
                act = (estado.leer().get("ventana_activa") or {}).get("hwnd")
                if act != obj["hwnd"]:
                    raise ValueError("foco perdido antes de Enter (ventana activa hwnd %s, se esperaba %s)" % (act, obj["hwnd"]))
            entrada.tecla(0x0D)
            if resultado_ruta is None:
                time.sleep(int(paso.get("espera_ms", 1000)) / 1000.0)
                return None
            espera_ms = int(paso.get("espera_ms", 5000))
            fin = time.time() + espera_ms / 1000.0
            while time.time() < fin:
                try:
                    if os.path.exists(resultado_ruta) and os.path.getmtime(resultado_ruta) >= t0 - 1:
                        with open(resultado_ruta, encoding="utf-8") as f:
                            datos = json.load(f)
                        ctx["script"] = datos
                        if isinstance(datos, dict) and datos.get("_fk_error"):
                            raise ValueError("script fallo en %s: %s (traceback en el campo script)" % (
                                os.path.basename(archivo), datos.get("error", "?")))
                        return datos
                except json.JSONDecodeError:
                    pass  # aun a medio escribir
                except ValueError:
                    raise
                except OSError:
                    pass
                time.sleep(0.05)
            raise ValueError("no aparecio el resultado %s en %d ms" % (resultado_ruta, espera_ms))
        finally:
            if envoltura:
                try:
                    os.remove(envoltura)
                except OSError:
                    pass

    if a == "rueda":
        if paso.get("ventana") is not None:
            _accion({"accion": "mover", "ventana": paso["ventana"], "px": 0.5, "py": 0.4}, ctx)
        entrada.rueda(int(paso.get("pasos", 1)))
        return None

    if a == "clic":
        if "x" in paso and "y" in paso:
            x, y = int(paso["x"]), int(paso["y"])
        else:
            v = _resolver_ventana(paso.get("ventana"), ctx)
            if not v:
                raise ValueError("clic necesita x,y o ventana")
            x = v["x"] + int(v["ancho"] * float(paso.get("px", 0.5)))
            y = v["y"] + int(v["alto"] * float(paso.get("py", 0.5)))
        entrada.clic(x, y, paso.get("boton", "izq"), bool(paso.get("doble", False)))
        return {"x": x, "y": y}

    if a == "arrastrar":
        v = _resolver_ventana(paso.get("ventana"), ctx)
        if not v:
            raise ValueError("arrastrar necesita una ventana")
        de = paso.get("de", [0.40, 0.40])
        a2 = paso.get("a", [0.55, 0.45])
        x1 = v["x"] + int(v["ancho"] * float(de[0]))
        y1 = v["y"] + int(v["alto"] * float(de[1]))
        x2 = v["x"] + int(v["ancho"] * float(a2[0]))
        y2 = v["y"] + int(v["alto"] * float(a2[1]))
        entrada.arrastrar(x1, y1, x2, y2, paso.get("boton", "central"),
                          int(paso.get("ms", 600)), int(paso.get("pasos", 16)))
        return {"de": [x1, y1], "a": [x2, y2]}

    if a == "esperar_estable":
        import capturar
        v = _resolver_ventana(paso.get("ventana"), ctx)
        if not v:
            raise ValueError("esperar_estable necesita una ventana")
        estable, ms = capturar.esperar_estable(v, int(paso.get("ms", 3000)))
        return {"estable": estable, "ms": ms}

    if a == "pixel":
        import sonda
        radio = int(paso.get("radio", 0))
        if "rx" in paso or "ry" in paso:
            obj = _objetivo_sonda(paso, ctx)
            return sonda.pixel_en(obj, int(paso.get("rx", 0)), int(paso.get("ry", 0)), radio)
        if "x" not in paso or "y" not in paso:
            raise ValueError("pixel necesita x,y (pantalla) o rx,ry (relativo a la ventana)")
        return sonda.pixel(int(paso["x"]), int(paso["y"]), radio)

    if a == "marcar":
        import sonda
        obj = _objetivo_sonda(paso, ctx)
        return sonda.marcar(obj, paso.get("slot", "ref"))

    if a == "diff":
        import sonda
        obj = _objetivo_sonda(paso, ctx)
        rejilla = sonda.parse_rejilla(paso.get("rejilla", "8x5"))
        zona = sonda.parse_zona(paso["zona"]) if paso.get("zona") else None
        excluir = sonda.parse_excluir(paso.get("excluir")) if paso.get("excluir") else None
        return sonda.comparar(obj, paso.get("slot", "ref"), rejilla,
                              int(paso.get("umbral", sonda.UMBRAL_DEFECTO)),
                              float(paso.get("min_celda", sonda.MIN_CELDA_DEFECTO)),
                              float(paso.get("min_cambio", sonda.MIN_CAMBIO_DEFECTO)),
                              zona, int(paso["paso"]) if paso.get("paso") else None,
                              excluir)

    if a == "esperar_condicion":
        import sonda
        tipo = str(paso.get("tipo") or paso.get("condicion") or "cambio").strip().lower()
        max_ms = int(paso.get("ms", 3000))
        paso_ms = int(paso.get("paso_ms", 100))
        if tipo == "cambio":
            obj = _objetivo_sonda(paso, ctx)
            slot = paso.get("slot", "ref")
            if paso.get("marcar", False):
                sonda.marcar(obj, slot)
            rejilla = sonda.parse_rejilla(paso.get("rejilla", "8x5"))
            zona = sonda.parse_zona(paso["zona"]) if paso.get("zona") else None
            excluir = sonda.parse_excluir(paso.get("excluir")) if paso.get("excluir") else None
            res = sonda.esperar_cambio(
                obj, slot, max_ms, paso_ms, rejilla,
                int(paso.get("umbral", sonda.UMBRAL_DEFECTO)),
                float(paso.get("min_celda", sonda.MIN_CELDA_DEFECTO)),
                float(paso.get("min_cambio", sonda.MIN_CAMBIO_DEFECTO)),
                zona, int(paso["paso"]) if paso.get("paso") else None, excluir)
        elif tipo == "titulo":
            v = _resolver_ventana(paso.get("ventana"), ctx)
            if not v:
                raise ValueError("esperar_condicion (titulo) necesita una ventana")
            res = sonda.esperar_titulo(v["hwnd"], paso.get("contiene", ""), max_ms, paso_ms)
        elif tipo in ("ventana", "dialogo"):
            res = sonda.esperar_ventana(paso.get("texto", ""), max_ms, paso_ms,
                                        bool(paso.get("existente", False)))
        else:
            raise ValueError("tipo desconocido '%s' (usa cambio, titulo o ventana)" % tipo)
        if not res.get("ok") and not paso.get("opcional", False):
            raise ValueError(res.get("error") or "condicion no cumplida en %d ms" % max_ms)
        return res

    if a == "vista":
        v = _resolver_ventana(paso.get("ventana"), ctx)
        if not v:
            raise ValueError("vista necesita una ventana")
        _accion({"accion": "enfocar", "ventana": v["hwnd"]}, ctx)
        if paso.get("encuadrar"):
            nombre_enc = perfil.get("atajo_encuadrar", "encuadrar")
            if nombre_enc not in perfil.get("atajos", {}):
                raise ValueError("encuadrar pide el atajo %s del perfil, que no existe" % nombre_enc)
            _accion({"accion": "atajo", "nombre": nombre_enc}, ctx)
        va = ventanas.buscar(hwnd=v["hwnd"]) or v
        _accion({"accion": "mover", "x": va["x"] + int(va["ancho"] * 0.45),
                 "y": va["y"] + int(va["alto"] * 0.33)}, ctx)
        # referencia determinista: frente, y desde ahi pasos de 15 grados
        _accion({"accion": "tecla", "tecla": "numpad1"}, ctx)
        time.sleep(0.15)
        az = float(paso.get("azimut", paso.get("az", 0)) or 0)
        el = float(paso.get("elevacion", paso.get("el", 0)) or 0)
        pasos_az = int(round(az / 15.0))
        tecla_az = "numpad6" if pasos_az >= 0 else "numpad4"
        for _ in range(abs(pasos_az)):
            entrada.tecla(entrada.resolver_vk(tecla_az))
            time.sleep(0.06)
        pasos_el = int(round(el / 15.0))
        tecla_el = "numpad8" if pasos_el >= 0 else "numpad2"
        for _ in range(abs(pasos_el)):
            entrada.tecla(entrada.resolver_vk(tecla_el))
            time.sleep(0.06)
        rueda = int(paso.get("rueda", paso.get("pasos_rueda", 0)) or 0)
        if rueda:
            entrada.rueda(rueda)
        time.sleep(0.1)
        return {"vista": {"azimut": az, "elevacion": el,
                         "pasos_azimut": pasos_az, "pasos_elevacion": pasos_el,
                         "rueda": rueda, "ventana": _ventana_info(va)}}

    if a == "capturar_plan":
        import capturar
        v = _resolver_ventana(paso.get("ventana"), ctx)
        if not v:
            raise ValueError("capturar_plan necesita una ventana")
        ctx["ventana"] = v
        tomas = paso.get("tomas") or []
        if not tomas:
            raise ValueError("capturar_plan necesita la lista tomas")
        fotos = []
        etiquetas = []
        salidas = []
        for i, toma in enumerate(tomas):
            if not isinstance(toma, dict):
                raise ValueError("cada toma debe ser un objeto JSON")
            nombre = str(toma.get("nombre") or toma.get("etiqueta") or ("toma%d" % (i + 1)))
            if isinstance(toma.get("vista"), dict):
                _accion(dict({"accion": "vista", "ventana": v["hwnd"]}, **toma["vista"]), ctx)
            elif toma.get("azimut") is not None or toma.get("elevacion") is not None:
                _accion({"accion": "vista", "ventana": v["hwnd"],
                         "azimut": toma.get("azimut", 0),
                         "elevacion": toma.get("elevacion", 0),
                         "rueda": toma.get("rueda", 0)}, ctx)
            elif toma.get("atajo"):
                _accion({"accion": "atajo", "nombre": toma["atajo"]}, ctx)
            elif toma.get("vista_nombre"):
                _accion({"accion": "atajo", "nombre": "vista_" + str(toma["vista_nombre"])}, ctx)
            destino = os.path.abspath(toma.get("destino") or os.path.join(
                AQUI, "capturas_plan", nombre + ".png"))
            os.makedirs(os.path.dirname(destino), exist_ok=True)
            recorte = tuple(toma["recorte"]) if toma.get("recorte") else None
            escala = float(toma.get("escala", paso.get("escala", 0.6)))
            espera_ms = int(toma.get("esperar_ms", paso.get("esperar_ms", 1500)) or 0)
            forma = str(toma.get("forma", "rect") or "rect")
            r = capturar._imagen_ventana(v, False, recorte, escala, espera_ms,
                                         int(toma.get("gracia_ms", 700)))
            if r is None:
                raise ValueError("captura fallo en la toma '%s' (ventana sin tamano visible)" % nombre)
            bgra, w, h, modo = r
            if forma != "rect":
                capturar._escribir_png_rgba(destino, w, h, bgra, forma)
            else:
                capturar._escribir_png(destino, w, h, bgra)
            salidas.append({"nombre": nombre, "destino": destino, "forma": forma,
                            "ancho": w, "alto": h})
            if forma != "rect":
                bgra = capturar.enmascarar_bgra(bgra, w, h, forma)
            fotos.append((bgra, w, h))
            etiquetas.append(nombre)
        hoja = None
        hoja_error = None
        if not paso.get("sin_hoja", False):
            try:
                import vivo
                jpg, info = vivo.hoja_desde_bgra(
                    fotos, etiquetas=etiquetas,
                    ancho=int(paso.get("hoja_ancho", 440)),
                    cols=int(paso.get("hoja_cols", 3)), calidad=80)
                hoja_destino = os.path.abspath(paso.get("hoja") or os.path.join(
                    AQUI, "capturas_plan", "hoja.jpg"))
                os.makedirs(os.path.dirname(hoja_destino), exist_ok=True)
                with open(hoja_destino, "wb") as f:
                    f.write(jpg)
                hoja = {"destino": hoja_destino, "bytes": len(jpg),
                        "width": info["width"], "height": info["height"],
                        "frames": info["frames"]}
            except Exception as e:
                hoja_error = "%s: %s" % (type(e).__name__, e)
        return {"capturas": salidas, "hoja": hoja, "hoja_error": hoja_error}

    if a == "auditar":
        import shutil
        import tempfile
        v = _resolver_ventana(paso.get("ventana"), ctx)
        if not v:
            raise ValueError("auditar necesita una ventana")
        atajos = perfil.get("atajos", {})
        nombre_consola = perfil.get("atajo_consola", "consola")
        nombre_volver = perfil.get("atajo_volver", "volver_3d")
        if nombre_consola not in atajos:
            raise ValueError("auditar necesita el atajo de consola del perfil (%s)" % nombre_consola)
        carpeta = tempfile.mkdtemp(prefix="flowkit_aud_")
        script_ruta = os.path.join(carpeta, "auditar.py")
        res_ruta = os.path.join(carpeta, "auditar.json")
        kwargs = []
        for clave in ("apoyos", "uniones", "centros", "grupos_altura",
                      "interiores", "rotaciones"):
            kwargs.append("%s=%r" % (clave, paso.get(clave) or []))
        kwargs.append("verificar_mallas=%r" % bool(paso.get("verificar_mallas", True)))
        for clave in ("tol_apoyo_mm", "tol_centro_mm", "tol_altura_mm", "tol_rot_deg"):
            if paso.get(clave) is not None:
                kwargs.append("%s=%r" % (clave, paso[clave]))
        with open(script_ruta, "w", encoding="utf-8") as f:
            f.write("import sys, importlib\n")
            f.write("sys.path.insert(0, %r)\n" % os.path.join(AQUI, "perfiles"))
            f.write("import blender_util as bu\n")
            f.write("bu = importlib.reload(bu)\n")
            f.write("datos = bu.auditar(%s)\n" % ", ".join(kwargs))
            f.write("bu.guardar(%r, datos)\n" % res_ruta)

        def _volver():
            if nombre_volver in atajos:
                _accion({"accion": "atajo", "nombre": nombre_volver}, ctx)

        try:
            try:
                _accion({"accion": "enfocar", "ventana": v["hwnd"]}, ctx)
            except Exception:
                time.sleep(0.4)  # el foco pelea de vez en cuando; un reintento basta casi siempre
                _accion({"accion": "enfocar", "ventana": v["hwnd"]}, ctx)
            va = ventanas.buscar(hwnd=v["hwnd"]) or v

            def _abrir():
                _accion({"accion": "mover", "x": va["x"] + int(va["ancho"] * 0.45),
                         "y": va["y"] + int(va["alto"] * 0.33)}, ctx)
                _accion({"accion": "atajo", "nombre": nombre_consola}, ctx)

            _con_cambio(v["hwnd"], _abrir, 1500)
            datos = _accion({"accion": "script", "archivo": script_ruta,
                             "resultado": res_ruta,
                             "espera_ms": int(paso.get("espera_ms", 9000))}, ctx)
        except Exception:
            try:
                _volver()
            except Exception:
                pass
            raise
        else:
            try:
                _con_cambio(v["hwnd"], _volver, 1000)
            except Exception:
                pass
            return datos if isinstance(datos, dict) else {"auditoria": datos}
        finally:
            shutil.rmtree(carpeta, ignore_errors=True)

    if a == "ejecutar":
        archivo = paso.get("archivo")
        if not archivo or not os.path.exists(os.path.abspath(archivo)):
            raise ValueError("no existe el script %s" % archivo)
        v = _resolver_ventana(paso.get("ventana"), ctx)
        if not v:
            raise ValueError("ventana no encontrada (%s)" % paso.get("ventana"))
        atajos = perfil.get("atajos", {})

        def _atajo(clave, defecto):
            nombre = perfil.get(clave, defecto)
            return nombre if nombre in atajos else defecto

        def _v_actual():
            return ventanas.buscar(hwnd=v["hwnd"]) or v

        def _abrir_consola():
            va = _v_actual()
            _accion({"accion": "mover", "x": va["x"] + int(va["ancho"] * 0.45),
                     "y": va["y"] + int(va["alto"] * 0.33)}, ctx)
            _accion({"accion": "atajo", "nombre": _atajo("atajo_consola", "consola")}, ctx)

        ms_consola = int(paso.get("pausa_consola_ms", 1500))
        ms_vista = int(paso.get("pausa_vista_ms", 1500))
        efectos = {}
        _accion({"accion": "enfocar", "ventana": v["hwnd"]}, ctx)
        efectos["consola"] = _con_cambio(v["hwnd"], _abrir_consola, ms_consola)

        pre = None
        arr = paso.get("arranque", True)
        if arr and perfil.get("arranque"):
            ruta_pre = arr if isinstance(arr, str) else perfil["arranque"]
            if not os.path.isabs(ruta_pre):
                ruta_pre = os.path.join(PERFILES, ruta_pre)
            pre = _pre_vuelo(ruta_pre, v["hwnd"], max(ms_consola, 2500), ctx)
            antes = (pre.get("antes") or {}).get("workspace")
            despues = (pre.get("despues") or {}).get("workspace")
            if antes != despues:
                efectos["consola_tras_arranque"] = _con_cambio(
                    v["hwnd"], _abrir_consola, ms_consola)

        try:
            datos = _accion({"accion": "script", "archivo": archivo,
                             "resultado": paso.get("resultado"),
                             "espera_ms": paso.get("espera_ms", 5000)}, ctx)
        except Exception:
            # si el script falla, al menos dejar la vista 3D como estaba
            try:
                _accion({"accion": "atajo", "nombre": _atajo("atajo_volver", "volver_3d")}, ctx)
                time.sleep(0.35)
            except Exception:
                pass
            raise
        efectos["volver_3d"] = _con_cambio(v["hwnd"], lambda: _accion(
            {"accion": "atajo", "nombre": _atajo("atajo_volver", "volver_3d")}, ctx), ms_vista)
        if paso.get("encuadrar", True):
            efectos["encuadrar"] = _con_cambio(v["hwnd"], lambda: _accion(
                {"accion": "atajo", "nombre": _atajo("atajo_encuadrar", "encuadrar")}, ctx), ms_vista)
        capturas = []
        for c in paso.get("capturas", []):
            if c.get("vista"):
                nombre = "vista_" + str(c["vista"])
                efectos[nombre] = _con_cambio(v["hwnd"], lambda n=nombre: _accion(
                    {"accion": "atajo", "nombre": n}, ctx), 1200)
            capturas.append(_accion({"accion": "capturar", "ventana": v["hwnd"],
                                     "destino": c.get("destino"),
                                     "recorte": c.get("recorte"),
                                     "escala": c.get("escala", 0.75),
                                     "esperar_ms": c.get("esperar_ms", 2500)}, ctx))
        return {"script": datos, "capturas": capturas, "pre": pre, "esperas": efectos}

    raise ValueError("accion desconocida: %s" % a)


def _accion(paso, ctx):
    """Ejecuta una accion; si trae 'confirmar', verifica su efecto con la sonda."""
    paso = _normalizar(paso)
    conf = paso.get("confirmar")
    if not conf:
        return _accion_base(paso, ctx)
    if conf is True:
        conf = {}
    if not isinstance(conf, dict):
        raise ValueError("confirmar debe ser un objeto JSON (ej. {\"tipo\": \"cambio\"}) o true")
    cfg = dict(conf)
    intentos = 1 + max(0, min(3, int(cfg.get("reintento", 1))))
    ultimo = None
    prep = None
    for intento in range(1, intentos + 1):
        prep = _conf_preparar(cfg, ctx)
        res = _accion_base(paso, ctx)
        ultimo = _conf_esperar(cfg, prep)
        if ultimo.get("ok"):
            ctx.setdefault("confirmaciones", []).append({
                "accion": paso.get("accion"), "tipo": prep["tipo"], "ok": True,
                "intento": intento, "ms": ultimo.get("ms")})
            return res
        if intento < intentos:
            time.sleep(0.15)
    detalle = {"tipo": prep["tipo"], "intentos": intentos,
               "error": ultimo.get("error"), "condicion": ultimo,
               "estado": estado.leer()}
    if ctx.get("ventana"):
        act = ventanas.buscar(hwnd=ctx["ventana"]["hwnd"]) or ctx["ventana"]
        detalle["ventana"] = _ventana_info(act)
    captura = _captura_fallo(cfg, ctx)
    if captura:
        detalle["captura"] = captura
    ctx.setdefault("confirmaciones", []).append({
        "accion": paso.get("accion"), "tipo": prep["tipo"], "ok": False,
        "intentos": intentos})
    raise SinEfecto("sin_efecto: %s (tras %d intento%s)" % (
        ultimo.get("error") or "la condicion no se cumplio",
        intentos, "" if intentos == 1 else "s"), detalle)


def _revisar(ctx, prev, alertas):
    st = estado.leer()
    act = st.get("ventana_activa") or {}
    obj = ctx.get("ventana")
    antes = {w["hwnd"] for w in prev.get("mismo_proceso", [])}
    pid_obj = obj.get("pid") if obj else None
    # Si el proceso del objetivo no estaba en la instantanea anterior (p. ej.
    # el plan lo acaba de enfocar), sus ventanas no son "nuevas": esa foto es
    # la base y no se alerta. Solo se comparan ventanas del mismo proceso.
    proceso_nuevo = pid_obj is not None and pid_obj not in {
        w.get("pid") for w in prev.get("mismo_proceso", [])}
    for w in st.get("mismo_proceso", []):
        if pid_obj is not None and w.get("pid") != pid_obj:
            continue
        if proceso_nuevo:
            continue
        if w["hwnd"] in antes or w["hwnd"] == act.get("hwnd"):
            continue
        if obj and w["hwnd"] == obj.get("hwnd"):
            continue
        _alerta(alertas, "ventana nueva en %s: '%s' (hwnd %s)" % (
            w.get("app", "?"), w["titulo"], w["hwnd"]))
    if obj and ctx.get("enfocada") and act.get("hwnd") != obj["hwnd"]:
        _alerta(alertas, "foco cambiado a %s: '%s' (hwnd %s)" % (
            act.get("app", "?"), act.get("titulo", "?"), act.get("hwnd")))
    return st


def ejecutar(plan):
    """Ejecuta un plan (dict o lista). Devuelve el dict de resultado."""
    if isinstance(plan, dict):
        acciones = plan.get("acciones") or []
        perfil_nombre = plan.get("perfil")
    else:
        acciones = plan
        perfil_nombre = None
    perfil = {}
    error = None
    if perfil_nombre:
        try:
            perfil = cargar_perfil(perfil_nombre)
        except Exception:
            error = "perfil no encontrado: %s" % perfil_nombre
    ctx = {"perfil": perfil, "ventana": None, "enfocada": False}
    alertas = []
    resultados = []
    resultado = None
    estado_actual = None
    sin_efecto = None
    hechas = 0
    snap = estado.leer()
    if error is None:
        for paso in acciones:
            try:
                res = _accion(paso, ctx)
            except SinEfecto as e:
                nombre = paso.get("accion") or ("atajo" if "tecla" in paso else "?")
                error = "%s: %s" % (nombre, e)
                sin_efecto = dict(e.detalle)
                sin_efecto["paso"] = hechas
                break
            except Exception as e:
                nombre = paso.get("accion") or ("atajo" if "tecla" in paso else "?")
                error = "%s: %s" % (nombre, e)
                break
            if res is not None:
                if isinstance(res, dict) and "ventana_activa" in res and "cursor" in res:
                    estado_actual = res
                else:
                    resultado = res
                    # no perder pasos intermedios (diff, pixel, capturar...):
                    # `resultados` guarda cada accion con su dato, en orden
                    resultados.append({
                        "paso": hechas,
                        "accion": paso.get("accion") or ("atajo" if "tecla" in paso else "?"),
                        "resultado": res})
            hechas += 1
            snap = _revisar(ctx, snap, alertas)
    ventana = None
    if ctx.get("ventana"):
        ventana = _ventana_info(ventanas.buscar(hwnd=ctx["ventana"]["hwnd"]) or ctx["ventana"])
    elif snap.get("ventana_activa"):
        ventana = _ventana_info(snap["ventana_activa"])
    return {"ok": error is None, "perfil": perfil_nombre, "hechas": hechas,
            "total": len(acciones), "resultado": resultado, "resultados": resultados,
            "script": ctx.get("script"),
            "estado": estado_actual, "ventana": ventana, "alertas": alertas,
            "confirmaciones": ctx.get("confirmaciones", []), "sin_efecto": sin_efecto,
            "error": error}


def main():
    ap = argparse.ArgumentParser(description="FlowKit - cola de acciones")
    ap.add_argument("--plan", default="", help="archivo JSON con el plan")
    ap.add_argument("--acciones", default="", help="JSON de acciones o '-' para stdin")
    ap.add_argument("--perfil", default="", help="perfil por defecto (ej. blender)")
    ap.add_argument("--ventana", default="", help="con --atajo: ventana a enfocar antes")
    ap.add_argument("--atajo", default="", help="ejecuta un atajo del perfil")
    args = ap.parse_args()
    plan = None
    if args.plan:
        with open(args.plan, encoding="utf-8") as f:
            plan = json.load(f)
    elif args.acciones:
        txt = sys.stdin.read() if args.acciones == "-" else args.acciones
        plan = json.loads(txt)
    elif args.atajo:
        acciones = []
        if args.ventana:
            acciones.append({"accion": "enfocar", "ventana": args.ventana})
            acciones.append({"accion": "mover", "ventana": args.ventana, "px": 0.45, "py": 0.33})
        acciones.append({"accion": "atajo", "nombre": args.atajo})
        plan = {"perfil": args.perfil or "blender", "acciones": acciones}
    else:
        ap.error("indica --plan, --acciones o --atajo")
    if isinstance(plan, list):
        plan = {"perfil": args.perfil or None, "acciones": plan}
    elif args.perfil and not plan.get("perfil"):
        plan["perfil"] = args.perfil
    r = ejecutar(plan)
    print(json.dumps(r, ensure_ascii=False))
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
