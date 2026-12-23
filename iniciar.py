"""FlowKit - servidor local de vista en vivo y herramientas de entorno.

Uso:
    python flowkit/iniciar.py            (usa config.json)
    python flowkit/iniciar.py --version
    python flowkit/iniciar.py --puerto 9000 --abrir

Sirve la carpeta del proyecto (la carpeta que contiene flowkit) en 127.0.0.1
y muestra la pagina flowkit/vista.html: vista en vivo (MJPEG) de la pantalla o
de una ventana, con zoom, o la captura PNG flowkit/captura.png si se prefiere.
La captura PNG se escribe por fuera (computer use, capturar.py o cualquier
herramienta de captura).

Endpoints de la vista en vivo:
    /flowkit/stream?...        flujo MJPEG (modo=pantalla|ventana, hwnd, titulo, fps, calidad, frente=1)
    /flowkit/fotograma.jpg?... un fotograma JPEG (mismos parametros)
    /flowkit/rafaga?...        N fotogramas en una hoja de contacto (n, ms, ancho, cols)
    /flowkit/ventanas          JSON con las ventanas visibles
    /flowkit/frente?titulo=X   trae la ventana al frente (JSON ok)
    /flowkit/stats             JSON con fps, tamano, frames del flujo

Endpoints de la sonda (JSON barato, sin imagen):
    /flowkit/pixel?x=&y=       color RGB en pantalla (o &rx=&ry= relativos al objetivo, &radio=N)
    /flowkit/diff?marcar=1     guarda una marca (slot, por defecto ref) del objetivo
    /flowkit/diff?slot=ref     compara el objetivo con la marca: cambio y celdas cambiadas
    /flowkit/esperar?tipo=cambio&slot=ref&ms=3000       espera a que cambie la zona marcada
    /flowkit/esperar?tipo=titulo&titulo=Blender&contiene=File View
    /flowkit/esperar?tipo=ventana&texto=File View       espera a que aparezca una ventana nueva
"""
import argparse
import http.server
import json
import os
import socket
import sys
import threading
import time
import webbrowser
from functools import partial
from urllib.parse import parse_qs, urlparse

AQUI = os.path.dirname(os.path.abspath(__file__))
PROYECTO = os.path.dirname(AQUI)
if AQUI not in sys.path:
    sys.path.insert(0, AQUI)


def version():
    try:
        with open(os.path.join(AQUI, "VERSION"), encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return "0.0.0"


NOMBRE = "FlowKit"
VERSION = version()


def leer_config():
    cfg = {"nombre": NOMBRE, "titulo": NOMBRE, "imagen": "captura.png",
           "refresco_ms": 800, "puerto": 8770, "token": "",
           "flujo_fps": 10, "flujo_calidad": 68, "vivo_ventana": ""}
    try:
        with open(os.path.join(AQUI, "config.json"), encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    return cfg


def puerto_libre(pedido):
    for p in [pedido] + list(range(pedido + 1, pedido + 50)):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    raise RuntimeError("No hay puerto libre cerca de %d" % pedido)


RUTA_IMAGEN = None
CFG = {}
VERBOSO = False
PARAR = threading.Event()
BLOQUEO = threading.Lock()
FLUJO = {"frames": 0, "ventana": 0, "ventana_t0": 0.0, "fps": 0.0, "bytes": 0,
         "w": 0, "h": 0, "streaming": False, "modo": "", "hwnd": "",
         "flujos": 0, "inicio": time.time()}
CAPTURADOR = None  # vivo.Capturador (se crea en main)
VIVO = None        # modulo vivo (solo se importa en Windows)
SONDA = None       # modulo sonda (pixel, diff, esperas)
ESPERAR_SEM = threading.BoundedSemaphore(4)  # maximo de /esperar a la vez

_RUTAS_API = ("/flowkit/stream", "/flowkit/fotograma.jpg", "/flowkit/rafaga",
              "/flowkit/pixel", "/flowkit/diff", "/flowkit/esperar",
              "/flowkit/frente", "/flowkit/ventanas", "/flowkit/stats",
              "/flowkit/estado", "/flowkit/version")


# --- vista en vivo -----------------------------------------------------------

def _q(qs):
    d = {}
    try:
        for k, v in parse_qs(qs, keep_blank_values=True).items():
            d[k.lower()] = v[-1] if v else ""
    except Exception:
        pass
    return d


def _entero(d, k, defecto, minimo, maximo):
    try:
        v = int(float(d.get(k, defecto)))
    except (TypeError, ValueError):
        v = int(defecto)
    return max(minimo, min(maximo, v))


def _si(d, k):
    return str(d.get(k, "")).strip().lower() in ("1", "si", "sí", "true", "on", "yes")


def _origen_local(handler):
    """True si no hay Origin/Referer o viene de 127.0.0.1/localhost.

    Los scripts locales (curl, la IA) no mandan Origin y pasan; una pagina
    web externa que intenta disparar endpoints con efecto (CSRF) si lo manda
    y queda rechazada con 403. Sin token que gestionar en el uso normal.
    """
    bruto = handler.headers.get("Origin") or handler.headers.get("Referer") or ""
    if not bruto:
        return True
    host = urlparse(bruto).hostname or ""
    return host in ("127.0.0.1", "localhost", "::1")


def _token_ok(handler, d):
    """Si config.json fija `token`, exige ese valor (?token= o X-FlowKit-Token).

    Sin token configurado (defecto) acepta como antes: el origen local ya
    frena al navegador externo, y esto cubre el caso de querer una clave
    compartida solo entre procesos locales de confianza.
    """
    esperado = str(CFG.get("token", "") or "").strip()
    if not esperado:
        return True
    dado = str(d.get("token") or handler.headers.get("X-FlowKit-Token") or "").strip()
    return dado == esperado


def _flotante(d, k, defecto, minimo, maximo):
    try:
        v = float(d.get(k, defecto))
    except (TypeError, ValueError):
        v = float(defecto)
    return max(minimo, min(maximo, v))


def _rejilla(d):
    return SONDA.parse_rejilla(d.get("rejilla", "8x5"))


def _zona(d):
    return SONDA.parse_zona(d.get("zona", ""))


def _excluir(d):
    return SONDA.parse_excluir(d.get("excluir", ""))


def _hwnd_objetivo(d):
    """Ventana a vigilar para tipo=titulo: hwnd, titulo o la ventana por defecto."""
    hwnd = d.get("hwnd")
    if hwnd:
        try:
            return int(hwnd)
        except (TypeError, ValueError):
            pass
    import ventanas
    titulo = d.get("titulo") or CFG.get("vivo_ventana", "")
    if not titulo:
        return 0
    v = ventanas.buscar(texto=titulo, incluir_minimizadas=True)
    return v["hwnd"] if v else 0


def _objetivo(d, frente=True):
    """Resuelve que capturar. Con frente=1 trae la ventana al frente antes."""
    modo = str(d.get("modo", "")).strip().lower()
    if modo not in ("pantalla", "ventana"):
        modo = "ventana" if (d.get("hwnd") or d.get("titulo")) else "pantalla"
    hwnd = d.get("hwnd") or None
    titulo = d.get("titulo", "")
    if frente and _si(d, "frente"):
        try:
            if modo == "ventana" and (hwnd or titulo):
                VIVO.traer_al_frente(titulo, hwnd)
            elif CFG.get("vivo_ventana"):
                VIVO.traer_al_frente(CFG["vivo_ventana"])
            elif titulo:
                VIVO.traer_al_frente(titulo)
        except Exception:
            pass
    return VIVO.objetivo(modo, hwnd, titulo)


def _ventanas_json():
    import ventanas
    res = []
    try:
        lista = ventanas.listar()
    except Exception:
        lista = []
    for v in lista:
        res.append({"indice": v["indice"], "hwnd": v["hwnd"], "app": v["app"],
                    "titulo": v["titulo"], "x": v["x"], "y": v["y"],
                    "ancho": v["ancho"], "alto": v["alto"]})
    return res


def _contar_fotograma(w, h, nbytes):
    with BLOQUEO:
        FLUJO["frames"] += 1
        FLUJO["ventana"] += 1
        FLUJO["bytes"] = nbytes
        FLUJO["w"] = w
        FLUJO["h"] = h
        t = time.time()
        dt = t - FLUJO["ventana_t0"]
        if dt >= 1.0:
            FLUJO["fps"] = FLUJO["ventana"] / dt
            FLUJO["ventana"] = 0
            FLUJO["ventana_t0"] = t


def _stats():
    with BLOQUEO:
        return {"fps": round(FLUJO["fps"], 1), "fpsObjetivo": int(CFG.get("flujo_fps", 10)),
                "frames": FLUJO["frames"], "bytes": FLUJO["bytes"],
                "ancho": FLUJO["w"], "alto": FLUJO["h"],
                "streaming": FLUJO["streaming"], "modo": FLUJO["modo"],
                "hwnd": FLUJO["hwnd"], "uptimeSeg": int(time.time() - FLUJO["inicio"])}


class Manejador(http.server.SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def end_headers(self):
        self.send_header("Cache-Control", "no-store, max-age=0")
        super().end_headers()

    # --- respuestas ---------------------------------------------------------

    def _json(self, datos, codigo=200):
        cuerpo = json.dumps(datos, ensure_ascii=False).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def _texto(self, codigo, texto):
        cuerpo = texto.encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def _jpeg(self, jpg, extras=None):
        self.send_response(200)
        self.send_header("Content-Type", "image/jpeg")
        self.send_header("Content-Length", str(len(jpg)))
        for k, v in (extras or {}).items():
            self.send_header(k, str(v))
        self.end_headers()
        self.wfile.write(jpg)

    # --- endpoints ----------------------------------------------------------

    def _fotograma(self, d):
        calidad = _entero(d, "calidad", int(CFG.get("flujo_calidad", 68)), 20, 95)
        obj = _objetivo(d)
        try:
            jpg = VIVO.foto_jpeg(CAPTURADOR, obj, calidad)
        finally:
            CAPTURADOR.cerrar()
        self._jpeg(jpg, {"X-Target-X": obj["x"], "X-Target-Y": obj["y"],
                         "X-Target-W": obj["w"], "X-Target-H": obj["h"],
                         "X-Time": time.strftime("%H:%M:%S")})

    def _rafaga(self, d):
        calidad = _entero(d, "calidad", int(CFG.get("flujo_calidad", 68)) + 8, 20, 95)
        n = _entero(d, "n", 6, 1, 12)
        ms = _entero(d, "ms", 200, 0, 2000)
        ancho = _entero(d, "ancho", 440, 120, 900)
        cols = _entero(d, "cols", 3, 1, 4)
        obj = _objetivo(d)
        jpg, info = VIVO.rafaga(CAPTURADOR, obj, n, ms, ancho, cols, calidad)
        self._jpeg(jpg, {"X-Frames": info["frames"], "X-Gap-Ms": info["gap_ms"],
                         "X-Target-X": obj["x"], "X-Target-Y": obj["y"],
                         "X-Target-W": obj["w"], "X-Target-H": obj["h"],
                         "X-Time": time.strftime("%H:%M:%S")})

    # --- sonda: pixel, diff por zona y esperas por condicion ---

    def _pixel(self, d):
        radio = _entero(d, "radio", 0, 0, 8)
        if "rx" in d or "ry" in d:
            obj = _objetivo(d, frente=False)
            return SONDA.pixel_en(obj, _entero(d, "rx", 0, 0, 100000),
                                  _entero(d, "ry", 0, 0, 100000), radio)
        if "x" not in d and "y" not in d:
            return {"ok": False, "error": "indica x,y (pantalla) o rx,ry (relativos al objetivo)"}
        return SONDA.pixel(_entero(d, "x", 0, -100000, 100000),
                           _entero(d, "y", 0, -100000, 100000), radio)

    def _diff(self, d):
        slot = d.get("slot", "ref")
        if _si(d, "marcar"):
            return SONDA.marcar(_objetivo(d), slot)
        obj = _objetivo(d, frente=False)
        return SONDA.comparar(obj, slot, _rejilla(d),
                              _entero(d, "umbral", 24, 0, 255),
                              _flotante(d, "min_celda", 0.01, 0.0, 1.0),
                              _flotante(d, "min_cambio", 0.0005, 0.0, 1.0),
                              _zona(d), _entero(d, "paso", 0, 0, 64) or None,
                              _excluir(d))

    def _esperar(self, d):
        tipo = str(d.get("tipo") or d.get("condicion") or "cambio").strip().lower()
        max_ms = _entero(d, "ms", 3000, 50, 30000)
        paso_ms = _entero(d, "paso_ms", 100, 20, 2000)
        if tipo == "cambio":
            obj = _objetivo(d, frente=False)
            return SONDA.esperar_cambio(obj, d.get("slot", "ref"), max_ms, paso_ms,
                                        _rejilla(d), _entero(d, "umbral", 24, 0, 255),
                                        _flotante(d, "min_celda", 0.01, 0.0, 1.0),
                                        _flotante(d, "min_cambio", 0.0005, 0.0, 1.0),
                                        _zona(d), _entero(d, "paso", 0, 0, 64) or None,
                                        _excluir(d))
        if tipo == "titulo":
            hwnd = _hwnd_objetivo(d)
            if not hwnd:
                return {"ok": False, "error": "no se encontro la ventana a vigilar (usa hwnd, titulo o vivo_ventana)"}
            return SONDA.esperar_titulo(hwnd, d.get("contiene", ""), max_ms, paso_ms)
        if tipo in ("ventana", "dialogo"):
            return SONDA.esperar_ventana(d.get("texto", ""), max_ms, paso_ms,
                                         _si(d, "existente"))
        return {"ok": False, "error": "tipo desconocido '%s' (usa cambio, titulo o ventana)" % tipo}

    def _stream(self, d):
        fps = _entero(d, "fps", int(CFG.get("flujo_fps", 10)), 1, 30)
        calidad = _entero(d, "calidad", int(CFG.get("flujo_calidad", 68)), 20, 95)
        obj = _objetivo(d)
        modo = obj["modo"]
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.send_header("Pragma", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        intervalo = 1.0 / fps
        hwnd = d.get("hwnd", "") if modo == "ventana" else ""
        self._en_flujo = True
        with BLOQUEO:
            FLUJO["flujos"] += 1
            FLUJO.update(streaming=True, modo=modo, hwnd=hwnd, ventana=0,
                         ventana_t0=time.time(), fps=0.0)
        if VERBOSO:
            sys.stderr.write("FLOWKIT stream %s fps=%d calidad=%d\n" % (obj["etiqueta"], fps, calidad))
        ultimo_obj = time.time()
        try:
            while not PARAR.is_set():
                t0 = time.time()
                if obj["modo"] == "ventana" and t0 - ultimo_obj > 0.6:
                    # seguir la ventana si se movio o cambio de tamano;
                    # si ya no existe, cerrar el flujo en vez de seguir con
                    # la pantalla completa
                    try:
                        obj = VIVO.objetivo("ventana", d.get("hwnd") or None, d.get("titulo", ""))
                    except LookupError:
                        break
                    ultimo_obj = t0
                jpg = VIVO.foto_jpeg(CAPTURADOR, obj, calidad)
                cab = ("--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n"
                       % len(jpg)).encode("ascii")
                self.wfile.write(cab)
                self.wfile.write(jpg)
                self.wfile.write(b"\r\n")
                self.wfile.flush()
                _contar_fotograma(obj["w"], obj["h"], len(jpg))
                resto = intervalo - (time.time() - t0)
                if resto > 0:
                    PARAR.wait(resto)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            try:
                CAPTURADOR.cerrar()
            except Exception:
                pass
            with BLOQUEO:
                FLUJO["flujos"] = max(0, FLUJO["flujos"] - 1)
                FLUJO["streaming"] = FLUJO["flujos"] > 0
                if not FLUJO["streaming"]:
                    FLUJO["fps"] = 0.0

    def do_GET(self):
        u = urlparse(self.path)
        ruta = u.path
        d = _q(u.query)
        esperando = False
        try:
            if ruta in _RUTAS_API and not _origen_local(self):
                self._json({"ok": False, "error": "origen no local: FlowKit solo "
                           "acepta peticiones de 127.0.0.1/localhost (o sin Origin)"}, 403)
                return
            if ruta in _RUTAS_API and not _token_ok(self, d):
                self._json({"ok": False, "error": "token ausente o invalido "
                           "(configura token en config.json o pidelo en la URL)"}, 403)
                return
            if ruta == "/flowkit/esperar":
                if not ESPERAR_SEM.acquire(blocking=False):
                    self._json({"ok": False, "error": "demasiadas esperas en curso (maximo 4)"}, 429)
                    return
                esperando = True
            if ruta == "/flowkit/version":
                self._json({"nombre": NOMBRE, "version": VERSION})
            elif ruta == "/flowkit/estado":
                datos = {"nombre": NOMBRE, "version": VERSION, "existe": False}
                try:
                    st = os.stat(RUTA_IMAGEN)
                    datos.update(existe=True, mtime=st.st_mtime_ns, bytes=st.st_size)
                except OSError:
                    pass
                self._json(datos)
            elif ruta == "/flowkit/ventanas":
                self._json({"ventanas": _ventanas_json()})
            elif ruta == "/flowkit/stats":
                self._json(_stats())
            elif ruta == "/flowkit/frente":
                titulo = d.get("titulo", "") or CFG.get("vivo_ventana", "")
                ok = bool(VIVO.traer_al_frente(titulo, d.get("hwnd") or None))
                self._json({"ok": ok, "titulo": titulo})
            elif ruta == "/flowkit/fotograma.jpg":
                self._fotograma(d)
            elif ruta == "/flowkit/rafaga":
                self._rafaga(d)
            elif ruta == "/flowkit/pixel":
                self._json(self._pixel(d))
            elif ruta == "/flowkit/diff":
                self._json(self._diff(d))
            elif ruta == "/flowkit/esperar":
                self._json(self._esperar(d))
            elif ruta == "/flowkit/stream":
                self._stream(d)
            else:
                super().do_GET()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except (ValueError, LookupError) as e:
            try:
                self._json({"ok": False, "error": str(e)}, 400)
            except Exception:
                pass
        except Exception as e:
            sys.stderr.write("FLOWKIT error %s: %s: %s\n" % (ruta, type(e).__name__, e))
            if getattr(self, "_en_flujo", False):
                return  # las cabeceras del flujo ya se enviaron: no se puede responder 500
            try:
                self._texto(500, "error: %s" % e)
            except Exception:
                pass
        finally:
            if esperando:
                try:
                    ESPERAR_SEM.release()
                except Exception:
                    pass
            if SONDA is not None:
                try:
                    SONDA.cerrar()  # libera los DC de GDI de este hilo de peticion
                except Exception:
                    pass

    def log_message(self, fmt, *args):
        if VERBOSO:
            sys.stderr.write("FLOWKIT %s\n" % (fmt % args))


def main():
    global RUTA_IMAGEN, VERBOSO, CFG, CAPTURADOR, VIVO, SONDA
    CFG = leer_config()
    ap = argparse.ArgumentParser(description="Servidor de %s" % NOMBRE)
    ap.add_argument("--version", action="version", version="%s %s" % (NOMBRE, VERSION))
    ap.add_argument("--puerto", type=int, default=CFG["puerto"])
    ap.add_argument("--proyecto", default=PROYECTO, help="carpeta raiz que se sirve")
    ap.add_argument("--abrir", action="store_true", help="abrir el navegador del sistema")
    ap.add_argument("--log", action="store_true", help="mostrar cada peticion (por defecto no)")
    ap.add_argument("--sin-log", action="store_true", help="igual que el modo por defecto")
    args = ap.parse_args()

    VERBOSO = bool(args.log) and not args.sin_log
    RUTA_IMAGEN = os.path.join(AQUI, CFG["imagen"])
    if sys.platform.startswith("win"):
        import vivo
        import sonda
        VIVO = vivo
        SONDA = sonda
        CAPTURADOR = vivo.Capturador()
    puerto = puerto_libre(args.puerto)
    raiz = os.path.abspath(args.proyecto)
    handler = partial(Manejador, directory=raiz)
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", puerto), handler)
    httpd.daemon_threads = True
    url = "http://127.0.0.1:%d/flowkit/vista.html" % puerto
    captura = os.path.join(AQUI, CFG["imagen"])
    print("FLOWKIT_VERSION %s %s" % (NOMBRE, VERSION), flush=True)
    print("FLOWKIT_URL %s" % url, flush=True)
    print("FLOWKIT_CAPTURA %s" % captura, flush=True)
    print("FLOWKIT_RAIZ %s" % raiz, flush=True)
    if args.abrir:
        webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        PARAR.set()
        httpd.server_close()


if __name__ == "__main__":
    main()
