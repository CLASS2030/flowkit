"""FlowKit - captura de pantalla o de una ventana a flowkit/captura.png.

Uso:
    python flowkit/ventanas.py                      # lista ventanas con ID
    python flowkit/capturar.py                      # pantalla completa
    python flowkit/capturar.py --indice 2           # ventana 2 de la lista actual
    python flowkit/capturar.py --ventana Blender    # por texto en titulo o app (estable)
    python flowkit/capturar.py --pid 1488           # primera ventana de ese proceso (estable)
    python flowkit/capturar.py --hwnd 328644        # handle exacto (estable)

Opciones de imagen (menos tokens):
    --recorte x,y,w,h      capturar solo esa zona de la ventana
    --escala 0.5           reducir la imagen (promedio por caja)
    --esperar 3000         espera activa: capturar hasta que la imagen deje de
                           cambiar (maximo N ms); evita fotos a medio cambio

Lote de vistas (Blender):
    python flowkit/capturar.py --ventana blender --lote ejes
Guarda frente.png, atras.png, derecha.png, izquierda.png, arriba.png y
abajo.png en flowkit/vistas/ con una sola orden, y ademas arma una tira
(ejes.jpg) con las 6 vistas etiquetadas en una sola imagen (menos tokens).
Enfoca la ventana, mueve el cursor al centro del area 3D y pulsa Numpad 1/3/7
(con Ctrl para las vistas opuestas). Usa --carpeta RUTA para cambiar el
destino, --esperar MS o --recorte/--escala para ajustar cada vista, y
--tira RUTA / --tira-ancho N / --tira-cols N / --sin-tira para la tira.

Otras opciones: --frente (traer al frente antes de capturar), --destino RUTA.
Solo Windows. Usa ctypes + GDI directo (sin PowerShell ni dependencias).
Los IDs de --indice cambian si cambia el orden de las ventanas; para scripts usa
--pid, --ventana o --hwnd.
"""
import argparse
import ctypes
import ctypes.wintypes as wt
import os
import struct
import sys
import time
import zlib

if not sys.platform.startswith("win"):
    raise SystemExit("FlowKit es solo para Windows por ahora")

AQUI = os.path.dirname(os.path.abspath(__file__))
user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
c_void_p = ctypes.c_void_p

try:
    user32.SetProcessDPIAware()
except Exception:
    pass

# --- firmas (necesarias en 64 bits para no truncar handles) -----------------
# Los helpers comunes (bitmap DC, leer BGRA, escalar) viven en gdi.py.
if AQUI not in sys.path:
    sys.path.insert(0, AQUI)
import gdi as _gdi
from gdi import SRCCOPY

BITMAPINFOHEADER = _gdi.BITMAPINFOHEADER
_nuevo_bmp = _gdi.nuevo_bmp
_liberar = _gdi.liberar
_leer_bgra = _gdi.leer_bgra

gdi32.BitBlt.argtypes = [c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                         c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
user32.GetDC.argtypes = [c_void_p]
user32.GetDC.restype = c_void_p
user32.ReleaseDC.argtypes = [c_void_p, c_void_p]
user32.PrintWindow.argtypes = [c_void_p, c_void_p, ctypes.c_uint]
user32.GetWindowRect.argtypes = [c_void_p, ctypes.POINTER(wt.RECT)]
user32.IsIconic.argtypes = [c_void_p]
user32.ShowWindow.argtypes = [c_void_p, ctypes.c_int]
user32.BringWindowToTop.argtypes = [c_void_p]
user32.SetForegroundWindow.argtypes = [c_void_p]

# Vistas de Blender: (nombre, tecla virtual, ctrl)
VISTAS_EJES = [
    ("frente", 0x61, False),     # Numpad 1
    ("atras", 0x61, True),       # Ctrl+Numpad 1
    ("derecha", 0x63, False),    # Numpad 3
    ("izquierda", 0x63, True),   # Ctrl+Numpad 3
    ("arriba", 0x67, False),     # Numpad 7
    ("abajo", 0x67, True),       # Ctrl+Numpad 7
]


# (BITMAPINFOHEADER, _nuevo_bmp, _liberar y _leer_bgra vienen de gdi.py)


def _variacion(bgra, w, h):
    mn, mx = 255, 0
    sx = max(1, w // 16)
    sy = max(1, h // 16)
    for yy in range(0, h, sy):
        for xx in range(0, w, sx):
            i = (yy * w + xx) * 4
            v = 0.114 * bgra[i] + 0.587 * bgra[i + 1] + 0.299 * bgra[i + 2]
            if v < mn:
                mn = v
            if v > mx:
                mx = v
    return mx - mn


def _escribir_png(ruta, w, h, bgra, nivel=6):
    filas = bytearray()
    paso = w * 4
    for y in range(h):
        off = y * paso
        fila = bgra[off:off + paso]
        rgb = bytearray(w * 3)
        rgb[0::3] = fila[2::4]
        rgb[1::3] = fila[1::4]
        rgb[2::3] = fila[0::4]
        filas.append(0)
        filas += rgb

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    contenido = (b"\x89PNG\r\n\x1a\n"
                 + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                 + chunk(b"IDAT", zlib.compress(bytes(filas), nivel))
                 + chunk(b"IEND", b""))
    with open(ruta, "wb") as f:
        f.write(contenido)


def _spans_forma(w, h, forma):
    """[(y, x0, x1)] de filas dentro de la forma ('circulo' inscrito o 'elipse')."""
    import math as _math
    cx, cy = (w - 1) / 2.0, (h - 1) / 2.0
    if forma == "circulo":
        rx = ry = min(w, h) / 2.0
    else:
        rx, ry = w / 2.0, h / 2.0
    res = []
    for yy in range(h):
        dy = (yy - cy) / ry if ry else 1.0
        if dy <= -1.0 or dy >= 1.0:
            continue
        dx = rx * _math.sqrt(max(0.0, 1.0 - dy * dy))
        x0 = max(0, int(_math.ceil(cx - dx)))
        x1 = min(w - 1, int(_math.floor(cx + dx)))
        if x1 >= x0:
            res.append((yy, x0, x1))
    return res


def enmascarar_bgra(bgra, w, h, forma="circulo", fondo=(26, 26, 29)):
    """Copia BGRA con lo de fuera de la forma pintado de fondo (B,G,R).

    Para que la hoja de contacto muestre la forma tal cual se guardo el PNG
    con alfa, sobre el fondo oscuro de la hoja.
    """
    out = bytearray(bgra)
    fondo_px = bytes([fondo[0], fondo[1], fondo[2], 255])
    dentro = [False] * (w * h)
    for (yy, x0, x1) in _spans_forma(w, h, forma):
        ini = yy * w + x0
        for i in range(ini, ini + (x1 - x0 + 1)):
            dentro[i] = True
    for i in range(w * h):
        if not dentro[i]:
            out[i * 4:i * 4 + 4] = fondo_px
    return bytes(out)


def _escribir_png_rgba(ruta, w, h, bgra, forma="circulo"):
    """PNG con alfa recortado a una forma: 'circulo' (inscrito) o 'elipse'.

    Fuera de la forma el alfa es 0 (transparente): sirve para aislar una
    pieza del fondo sin inventar un recorte rectangular.
    """
    forma = str(forma or "rect").lower()
    cx, cy = (w - 1) / 2.0, (h - 1) / 2.0
    if forma == "circulo":
        rx = ry = min(w, h) / 2.0
    else:  # elipse
        rx, ry = w / 2.0, h / 2.0
    rgba = bytearray(w * h * 4)
    rgba[0::4] = bgra[2::4]
    rgba[1::4] = bgra[1::4]
    rgba[2::4] = bgra[0::4]
    alfa = bytearray(w * h)
    for (yy, x0, x1) in _spans_forma(w, h, forma):
        ini = yy * w + x0
        alfa[ini:ini + (x1 - x0 + 1)] = b"\xff" * (x1 - x0 + 1)
    rgba[3::4] = alfa
    filas = bytearray()
    paso = w * 4
    for yy in range(h):
        filas.append(0)
        filas += rgba[yy * paso:(yy + 1) * paso]

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    contenido = (b"\x89PNG\r\n\x1a\n"
                 + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
                 + chunk(b"IDAT", zlib.compress(bytes(filas), 6))
                 + chunk(b"IEND", b""))
    with open(ruta, "wb") as f:
        f.write(contenido)


def _recortar(bgra, w, h, recorte):
    x, y, rw, rh = recorte
    x = max(0, min(x, w - 1))
    y = max(0, min(y, h - 1))
    rw = max(1, min(rw, w - x))
    rh = max(1, min(rh, h - y))
    out = bytearray(rw * rh * 4)
    for yy in range(rh):
        a = ((y + yy) * w + x) * 4
        b = yy * rw * 4
        out[b:b + rw * 4] = bgra[a:a + rw * 4]
    return bytes(out), rw, rh


def _escalar(bgra, w, h, escala):
    """Reduce la imagen con StretchBlt HALFTONE (gdi.escalar_bgra).

    Antes era promedio por caja en Python puro (~0.6 s a 1600x900); ahora
    tarda milisegundos. HALFTONE promedia de forma parecida; para leer texto
    fino sigue valiendo mas recorte a escala 1.
    """
    if escala >= 0.999:
        return bgra, w, h
    nw = max(1, int(round(w * escala)))
    nh = max(1, int(round(h * escala)))
    return _gdi.escalar_bgra(bgra, w, h, nw, nh), nw, nh


def _rect(hwnd):
    r = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def _bgra_ventana(v, frente=False):
    """Devuelve (bgra, w, h, modo) o None si la ventana no tiene tamano."""
    hwnd = v["hwnd"]
    titulo = v["titulo"]
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)
        time.sleep(0.3)
    x, y, w, h = _rect(hwnd)
    if w <= 0 or h <= 0:
        return None

    hdc_pant = user32.GetDC(None)
    if not frente:
        hdc, bmp, old = _nuevo_bmp(hdc_pant, w, h)
        ok = bool(user32.PrintWindow(hwnd, hdc, 2))
        bgra = _leer_bgra(hdc, bmp, w, h) if ok else b""
        _liberar(hdc, bmp, old)
        # Umbral bajo (antes 12): una ventana oscura legitima (terminal,
        # editor en tema oscuro) tiene variacion pequena y aun asi la
        # captura de PrintWindow es valida; con 12 se robaba el foco al
        # traerla al frente sin necesidad. Una captura en negro por GPU
        # sigue cayendo al respaldo porque su variacion es 0.
        if ok and bgra and _variacion(bgra, w, h) > 4:
            user32.ReleaseDC(None, hdc_pant)
            return bgra, w, h, "ventana '%s' PrintWindow" % titulo

    import entrada
    entrada.enfocar(hwnd, espera=0.4)
    x, y, w, h = _rect(hwnd)
    hdc, bmp, old = _nuevo_bmp(hdc_pant, w, h)
    gdi32.BitBlt(hdc, 0, 0, w, h, hdc_pant, x, y, SRCCOPY)
    bgra = _leer_bgra(hdc, bmp, w, h)
    _liberar(hdc, bmp, old)
    user32.ReleaseDC(None, hdc_pant)
    return bgra, w, h, "ventana '%s' al frente" % titulo


def _muestras(bgra, n=4000):
    paso = max(4, (len(bgra) // 4 // n) * 4)
    return bgra[::paso]


def _captura_estable(v, frente, espera_ms, paso=0.12, gracia_ms=1200):
    """Espera activa: captura hasta que dos imagenes seguidas sean iguales.

    Si la imagen no cambia en gracia_ms (por ejemplo ya estabamos en esa vista)
    se acepta la actual. Si sigue cambiando hasta espera_ms, se devuelve la
    ultima. De este modo un cambio de vista no sale a mitad de animacion.
    """
    t0 = time.time()
    prev = _bgra_ventana(v, frente)
    if prev is None or espera_ms <= 0:
        return prev
    visto_cambio = False
    while (time.time() - t0) * 1000 < espera_ms:
        time.sleep(paso)
        act = _bgra_ventana(v, frente)
        if act is None:
            return None
        if act[:3] != prev[:3]:
            prev = act
            continue
        if _muestras(act[0]) == _muestras(prev[0]):
            if visto_cambio or (time.time() - t0) * 1000 >= gracia_ms:
                return act
        else:
            visto_cambio = True
        prev = act
    return prev


def esperar_estable(v, max_ms=3000, frente=False):
    """Espera a que la ventana deje de cambiar (sin escribir archivo).

    Devuelve (estable, ms): estable es True si hubo captura y se quedo quieta.
    """
    t0 = time.time()
    r = _captura_estable(v, frente, int(max_ms))
    return r is not None, int((time.time() - t0) * 1000)


def _imagen_ventana(v, frente, recorte, escala, espera_ms, gracia_ms=1200):
    """Captura (con espera activa si espera_ms > 0) y aplica recorte/escala.

    Devuelve (bgra, w, h, modo) o None si la ventana no tiene tamano visible.
    """
    if espera_ms > 0:
        r = _captura_estable(v, frente, espera_ms, gracia_ms=gracia_ms)
    else:
        r = _bgra_ventana(v, frente)
    if r is None:
        return None
    bgra, w, h, modo = r
    if recorte:
        bgra, w, h = _recortar(bgra, w, h, recorte)
    if escala < 0.999:
        bgra, w, h = _escalar(bgra, w, h, escala)
    return bgra, w, h, modo


def _sufijo_imagen(recorte, escala, espera_ms, forma="rect"):
    extra = ""
    if recorte:
        extra += " recorte=%s" % ",".join(str(c) for c in recorte)
    if escala < 0.999:
        extra += " escala=%s" % escala
    if espera_ms > 0:
        extra += " espera=%dms" % espera_ms
    if forma and forma != "rect":
        extra += " forma=%s" % forma
    return extra


def capturar_ventana(ruta, v, frente=False, recorte=None, escala=1.0, espera_ms=0,
                     forma="rect", gracia_ms=1200):
    r = _imagen_ventana(v, frente, recorte, escala, espera_ms, gracia_ms)
    if r is None:
        print("CAPTURA_ERROR ventana sin tamano visible")
        return 1
    bgra, w, h, modo = r
    carpeta = os.path.dirname(os.path.abspath(ruta))
    os.makedirs(carpeta, exist_ok=True)
    if forma and forma != "rect":
        _escribir_png_rgba(ruta, w, h, bgra, forma)
    else:
        _escribir_png(ruta, w, h, bgra)
    print("CAPTURA_OK %s %dx%d [%s]%s" % (
        ruta, w, h, modo, _sufijo_imagen(recorte, escala, espera_ms, forma)))
    return 0


def lote_ejes(v, carpeta, frente=False, recorte=None, escala=1.0, espera_ms=3000,
              tira=True, tira_ruta=None, tira_ancho=440, tira_cols=3, gracia_ms=700):
    """Pulsa Numpad 1/3/7 (Ctrl para la opuesta), guarda una imagen por vista y la tira."""
    import entrada
    os.makedirs(carpeta, exist_ok=True)
    if tira and not tira_ruta:
        tira_ruta = os.path.join(carpeta, "ejes.jpg")
    if not entrada.enfocar(v["hwnd"]):
        print("LOTE_AVISO no se pudo poner la ventana al frente; las teclas pueden no llegar")
    cx = v["x"] + v["ancho"] // 2
    cy = v["y"] + v["alto"] // 2 - v["alto"] // 8
    entrada.mover_cursor(cx, cy)
    time.sleep(0.15)
    fotos = []
    etiquetas = []
    repetidas = []
    prev_sig = None
    try:
        r0 = _bgra_ventana(v, frente)
        if r0 is not None:
            prev_sig = _muestras(r0[0])
    except Exception:
        prev_sig = None
    for nombre, vk, ctrl in VISTAS_EJES:
        entrada.tecla(vk, ctrl=ctrl)
        r = _imagen_ventana(v, frente, recorte, escala, espera_ms, gracia_ms)
        if r is None:
            print("CAPTURA_ERROR ventana sin tamano visible")
            return 1
        bgra, w, h, modo = r
        sig = _muestras(bgra)
        if prev_sig is not None and sig == prev_sig:
            repetidas.append(nombre)
            print("LOTE_AVISO vista '%s' repetida (la tecla no cambio la "
                  "vista; revisa cursor sobre el area 3D o el keymap)" % nombre)
        prev_sig = sig
        ruta = os.path.join(carpeta, nombre + ".png")
        _escribir_png(ruta, w, h, bgra)
        print("CAPTURA_OK %s %dx%d [%s]%s" % (
            ruta, w, h, modo, _sufijo_imagen(recorte, escala, espera_ms)))
        fotos.append((bgra, w, h))
        etiquetas.append(nombre)
    if repetidas:
        print("LOTE_AVISO vistas repetidas: %s" % ", ".join(repetidas))
    print("LOTE_OK %s 6 vistas en %s" % (v["app"], carpeta))
    if tira:
        try:
            import vivo
            t0 = time.time()
            jpg, info = vivo.hoja_desde_bgra(fotos, etiquetas=etiquetas,
                                             ancho=tira_ancho, cols=tira_cols,
                                             calidad=80)
            carpeta_tira = os.path.dirname(os.path.abspath(tira_ruta))
            os.makedirs(carpeta_tira, exist_ok=True)
            with open(tira_ruta, "wb") as f:
                f.write(jpg)
            print("TIRA_OK %s %dx%d %d bytes (%d vistas, %d ms)" % (
                tira_ruta, info["width"], info["height"], len(jpg),
                info["frames"], int((time.time() - t0) * 1000)))
        except Exception as e:
            print("LOTE_AVISO no se pudo armar la tira: %s: %s" % (type(e).__name__, e))
    return 0


def capturar_pantalla(ruta):
    x = user32.GetSystemMetrics(76)
    y = user32.GetSystemMetrics(77)
    w = user32.GetSystemMetrics(78)
    h = user32.GetSystemMetrics(79)
    hdc_pant = user32.GetDC(None)
    hdc, bmp, old = _nuevo_bmp(hdc_pant, w, h)
    gdi32.BitBlt(hdc, 0, 0, w, h, hdc_pant, x, y, SRCCOPY)
    bgra = _leer_bgra(hdc, bmp, w, h)
    _liberar(hdc, bmp, old)
    user32.ReleaseDC(None, hdc_pant)
    _escribir_png(ruta, w, h, bgra)
    print("CAPTURA_OK %s %dx%d [pantalla]" % (ruta, w, h))
    return 0


def resolver_ventana(args):
    if args.indice is None and not args.ventana and args.pid is None and args.hwnd is None:
        return None
    from ventanas import listar
    lista = listar()
    if args.indice is not None:
        i = args.indice
        if not (1 <= i <= len(lista)):
            print("CAPTURA_ERROR indice %d fuera de rango (hay %d ventanas)" % (i, len(lista)))
            return False
        return lista[i - 1]
    if args.hwnd is not None:
        v = next((v for v in lista if v["hwnd"] == args.hwnd), None)
        if v is None:
            print("CAPTURA_ERROR no hay ventana visible con hwnd %d" % args.hwnd)
            return False
        return v
    if args.pid is not None:
        v = next((v for v in lista if v["pid"] == args.pid), None)
        if v is None:
            print("CAPTURA_ERROR no hay ventana visible del proceso %d" % args.pid)
            return False
        return v
    txt = args.ventana.lower()
    v = next((v for v in lista if txt in v["titulo"].lower() or txt in v["app"].lower()), None)
    if v is None:
        print("CAPTURA_ERROR no hay ventana cuyo titulo o app contenga '%s'" % args.ventana)
        return False
    return v


def _parse_recorte(txt):
    try:
        partes = [int(p) for p in txt.replace(" ", "").split(",")]
    except ValueError:
        raise argparse.ArgumentTypeError("recorte debe ser x,y,w,h (enteros)")
    if len(partes) != 4 or partes[2] <= 0 or partes[3] <= 0:
        raise argparse.ArgumentTypeError("recorte debe ser x,y,w,h con w y h positivos")
    return tuple(partes)


def _parse_escala(txt):
    try:
        e = float(txt)
    except ValueError:
        raise argparse.ArgumentTypeError("escala debe ser un numero (ej. 0.5)")
    if not (0.05 <= e <= 1.0):
        raise argparse.ArgumentTypeError("escala entre 0.05 y 1.0")
    return e


def main():
    ap = argparse.ArgumentParser(description="FlowKit - captura a la carpeta flowkit")
    ap.add_argument("--listar", action="store_true", help="listar ventanas y salir")
    ap.add_argument("--indice", type=int, default=None, help="ID de la ventana en ventanas.py (1 = mas al frente)")
    ap.add_argument("--ventana", default="", help="texto en el titulo o en el nombre de la app")
    ap.add_argument("--pid", type=int, default=None, help="proceso dueno de la ventana")
    ap.add_argument("--hwnd", type=int, default=None, help="handle exacto de la ventana")
    ap.add_argument("--frente", action="store_true", help="traer la ventana al frente antes de capturar")
    ap.add_argument("--destino", default=os.path.join(AQUI, "captura.png"))
    ap.add_argument("--recorte", type=_parse_recorte, default=None,
                    help="zona a capturar: x,y,w,h relativos a la ventana")
    ap.add_argument("--escala", type=_parse_escala, default=1.0,
                    help="reducir la imagen, por ejemplo 0.5")
    ap.add_argument("--esperar", type=int, default=None,
                    help="espera activa: capturar hasta que la imagen deje de cambiar (maximo N ms)")
    ap.add_argument("--lote", default="", help="lote de vistas: 'ejes' (Blender Numpad 1/3/7 con Ctrl)")
    ap.add_argument("--carpeta", default=os.path.join(AQUI, "vistas"),
                    help="carpeta de salida para --lote (por defecto flowkit/vistas)")
    ap.add_argument("--tira", default="", help="ruta de la tira JPEG del lote (por defecto CARPETA/ejes.jpg)")
    ap.add_argument("--tira-ancho", type=int, default=440, help="ancho de cada vista en la tira (120..900)")
    ap.add_argument("--tira-cols", type=int, default=3, help="columnas de la tira (1..4)")
    ap.add_argument("--sin-tira", action="store_true", help="no armar la tira JPEG del lote")
    ap.add_argument("--forma", default="rect", choices=["rect", "circulo", "elipse"],
                    help="recorte con alfa: rect (defecto), circulo inscrito o elipse")
    ap.add_argument("--gracia", type=int, default=0,
                    help="gracia de la espera estable en ms (0 = 1200 captura, 700 lote)")
    args = ap.parse_args()

    if args.listar:
        import ventanas
        ventanas.imprimir()
        return 0

    ventana = resolver_ventana(args)
    if ventana is False:
        return 2
    if args.lote:
        if args.lote.lower() != "ejes":
            print("CAPTURA_ERROR lote desconocido '%s' (usa 'ejes')" % args.lote)
            return 2
        if ventana is None:
            print("CAPTURA_ERROR --lote necesita una ventana (--ventana, --pid, --hwnd o --indice)")
            return 2
        espera = 3000 if args.esperar is None else args.esperar
        return lote_ejes(ventana, args.carpeta, args.frente, args.recorte,
                         args.escala, espera, not args.sin_tira,
                         args.tira or None, args.tira_ancho, args.tira_cols,
                         args.gracia or 700)
    if ventana is None:
        return capturar_pantalla(args.destino)
    espera = 0 if args.esperar is None else args.esperar
    return capturar_ventana(args.destino, ventana, args.frente, args.recorte,
                            args.escala, espera, forma=args.forma,
                            gracia_ms=args.gracia or 1200)


if __name__ == "__main__":
    sys.exit(main())
