"""FlowKit - vista en vivo: captura rapida, JPEG, rafagas y traer al frente.

Base de la vista en vivo (MJPEG) del servidor (`iniciar.py`) y de la pagina
`vista.html`. Solo Windows. `ctypes` + GDI/GDI+ directo, sin dependencias.

Prueba por linea de comandos:
    python flowkit/vivo.py --foto salida.jpg                  # pantalla
    python flowkit/vivo.py --foto salida.jpg --ventana Blender --frente
    python flowkit/vivo.py --rafaga salida.jpg --n 6 --ms 200
    python flowkit/vivo.py --frente Blender                   # solo traer al frente
"""
import argparse
import ctypes
import ctypes.wintypes as wt
import os
import sys
import threading
import time

if not sys.platform.startswith("win"):
    raise SystemExit("FlowKit es solo para Windows por ahora")

AQUI = os.path.dirname(os.path.abspath(__file__))
if AQUI not in sys.path:
    sys.path.insert(0, AQUI)

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
kernel32 = ctypes.windll.kernel32
ole32 = ctypes.windll.ole32
gdiplus = ctypes.windll.gdiplus

c_void_p = ctypes.c_void_p
c_int = ctypes.c_int

try:
    user32.SetProcessDPIAware()
except Exception:
    pass

TRANSPARENT = 1
GB_MODE = ctypes.c_void_p

# --- firmas (necesarias en 64 bits para no truncar handles) -----------------
user32.GetDC.argtypes = [c_void_p]
user32.GetDC.restype = c_void_p
user32.ReleaseDC.argtypes = [c_void_p, c_void_p]
user32.GetSystemMetrics.argtypes = [c_int]
user32.GetSystemMetrics.restype = c_int
user32.GetForegroundWindow.restype = wt.HWND
user32.SetForegroundWindow.argtypes = [wt.HWND]
user32.SetForegroundWindow.restype = wt.BOOL
user32.BringWindowToTop.argtypes = [wt.HWND]
user32.BringWindowToTop.restype = wt.BOOL
user32.ShowWindow.argtypes = [wt.HWND, c_int]
user32.ShowWindow.restype = wt.BOOL
user32.IsIconic.argtypes = [wt.HWND]
user32.IsIconic.restype = wt.BOOL
user32.keybd_event.argtypes = [wt.BYTE, wt.BYTE, wt.DWORD, ctypes.c_size_t]
user32.AttachThreadInput.argtypes = [wt.DWORD, wt.DWORD, wt.BOOL]
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.GetWindowThreadProcessId.restype = wt.DWORD
user32.FillRect.argtypes = [c_void_p, ctypes.POINTER(wt.RECT), c_void_p]
user32.DrawTextW.argtypes = [c_void_p, wt.LPCWSTR, c_int, ctypes.POINTER(wt.RECT), wt.UINT]
kernel32.GetCurrentThreadId.restype = wt.DWORD

gdi32.CreateCompatibleDC.argtypes = [c_void_p]
gdi32.CreateCompatibleDC.restype = c_void_p
gdi32.CreateCompatibleBitmap.argtypes = [c_void_p, c_int, c_int]
gdi32.CreateCompatibleBitmap.restype = c_void_p
gdi32.SelectObject.argtypes = [c_void_p, c_void_p]
gdi32.SelectObject.restype = c_void_p
gdi32.DeleteObject.argtypes = [c_void_p]
gdi32.DeleteObject.restype = wt.BOOL
gdi32.DeleteDC.argtypes = [c_void_p]
gdi32.DeleteDC.restype = wt.BOOL
gdi32.BitBlt.argtypes = [c_void_p, c_int, c_int, c_int, c_int, c_void_p, c_int, c_int, wt.DWORD]
gdi32.BitBlt.restype = wt.BOOL
gdi32.StretchBlt.argtypes = [c_void_p, c_int, c_int, c_int, c_int, c_void_p, c_int, c_int, c_int, c_int, wt.DWORD]
gdi32.StretchBlt.restype = wt.BOOL
gdi32.SetStretchBltMode.argtypes = [c_void_p, c_int]
gdi32.SetBrushOrgEx.argtypes = [c_void_p, c_int, c_int, c_void_p]
gdi32.GetDIBits.argtypes = [c_void_p, c_void_p, ctypes.c_uint, ctypes.c_uint,
                            c_void_p, c_void_p, ctypes.c_uint]
gdi32.SetDIBits.argtypes = [c_void_p, c_void_p, ctypes.c_uint, ctypes.c_uint,
                            c_void_p, c_void_p, ctypes.c_uint]
gdi32.SetDIBits.restype = c_int
gdi32.CreateSolidBrush.argtypes = [wt.DWORD]
gdi32.CreateSolidBrush.restype = c_void_p
gdi32.CreateFontW.argtypes = [c_int] * 5 + [wt.DWORD] * 8 + [wt.LPCWSTR]
gdi32.CreateFontW.restype = c_void_p
gdi32.SetTextColor.argtypes = [c_void_p, wt.DWORD]
gdi32.SetBkMode.argtypes = [c_void_p, c_int]


# Helpers GDI comunes en gdi.py (una sola copia para vivo.py y capturar.py).
import gdi as _gdi
from gdi import HALFTONE, SRCCOPY

BITMAPINFOHEADER = _gdi.BITMAPINFOHEADER
_nuevo_bmp = _gdi.nuevo_bmp
_liberar = _gdi.liberar
_leer_bgra = _gdi.leer_bgra
_bmp_desde_bgra = _gdi.bmp_desde_bgra


# --- GDI+ solo para codificar JPEG ------------------------------------------

class GUID(ctypes.Structure):
    _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD),
                ("Data4", ctypes.c_ubyte * 8)]


class ImageCodecInfo(ctypes.Structure):
    _fields_ = [("Clsid", GUID), ("FormatID", GUID),
                ("CodecName", wt.LPWSTR), ("DllName", wt.LPWSTR),
                ("FormatDescription", wt.LPWSTR), ("FilenameExtension", wt.LPWSTR),
                ("MimeType", wt.LPWSTR),
                ("Flags", wt.DWORD), ("Version", wt.DWORD),
                ("SigCount", wt.DWORD), ("SigSize", wt.DWORD),
                ("SigPattern", ctypes.c_void_p), ("SigMask", ctypes.c_void_p)]


class GdiplusStartupInput(ctypes.Structure):
    _fields_ = [("GdiplusVersion", ctypes.c_uint32),
                ("DebugEventCallback", ctypes.c_void_p),
                ("SuppressBackgroundThread", ctypes.c_int),
                ("SuppressExternalCodecs", ctypes.c_int)]


class EncoderParameter(ctypes.Structure):
    _fields_ = [("Guid", GUID), ("NumberOfValues", ctypes.c_ulong),
                ("Type", ctypes.c_ulong), ("Value", ctypes.c_void_p)]


class EncoderParameters(ctypes.Structure):
    _fields_ = [("Count", ctypes.c_uint), ("Parameter", EncoderParameter * 1)]


gdiplus.GdiplusStartup.argtypes = [ctypes.POINTER(ctypes.c_size_t),
                                   ctypes.POINTER(GdiplusStartupInput), ctypes.c_void_p]
gdiplus.GdiplusStartup.restype = c_int
gdiplus.GdipCreateBitmapFromScan0.argtypes = [c_int, c_int, c_int, c_int, c_void_p,
                                              ctypes.POINTER(c_void_p)]
gdiplus.GdipCreateBitmapFromScan0.restype = c_int
gdiplus.GdipSaveImageToStream.argtypes = [c_void_p, c_void_p, ctypes.POINTER(GUID), c_void_p]
gdiplus.GdipSaveImageToStream.restype = c_int
gdiplus.GdipDisposeImage.argtypes = [c_void_p]
gdiplus.GdipDisposeImage.restype = c_int
gdiplus.GdipGetImageEncodersSize.argtypes = [ctypes.POINTER(ctypes.c_uint),
                                             ctypes.POINTER(ctypes.c_uint)]
gdiplus.GdipGetImageEncodersSize.restype = c_int
gdiplus.GdipGetImageEncoders.argtypes = [ctypes.c_uint, ctypes.c_uint, c_void_p]
gdiplus.GdipGetImageEncoders.restype = c_int
ole32.CreateStreamOnHGlobal.argtypes = [c_void_p, wt.BOOL, ctypes.POINTER(c_void_p)]
ole32.CreateStreamOnHGlobal.restype = ctypes.c_long
ole32.GetHGlobalFromStream.argtypes = [c_void_p, ctypes.POINTER(c_void_p)]
ole32.GetHGlobalFromStream.restype = ctypes.c_long
kernel32.GlobalLock.argtypes = [c_void_p]
kernel32.GlobalLock.restype = c_void_p
kernel32.GlobalUnlock.argtypes = [c_void_p]
kernel32.GlobalSize.argtypes = [c_void_p]
kernel32.GlobalSize.restype = ctypes.c_size_t

# Encoder.Quality = {1D5BE4B5-FA4A-452D-9CDD-5DB35105E7EB}
GUID_CALIDAD = GUID(0x1D5BE4B5, 0xFA4A, 0x452D,
                    (ctypes.c_ubyte * 8)(0x9C, 0xDD, 0x5D, 0xB3, 0x51, 0x05, 0xE7, 0xEB))
PIXEL_FORMAT_32BPP_RGB = 0x22009

_gp_listo = False
_gp_token = ctypes.c_size_t(0)
_gp_clsid_jpeg = None
_gp_lock = threading.Lock()


def _gdiplus_iniciar():
    global _gp_listo, _gp_clsid_jpeg
    if _gp_listo:
        return
    with _gp_lock:
        if _gp_listo:
            return
        inp = GdiplusStartupInput()
        inp.GdiplusVersion = 1
        st = gdiplus.GdiplusStartup(ctypes.byref(_gp_token), ctypes.byref(inp), None)
        if st != 0:
            raise RuntimeError("GdiplusStartup fallo (status %d)" % st)
        num = ctypes.c_uint(0)
        tam = ctypes.c_uint(0)
        gdiplus.GdipGetImageEncodersSize(ctypes.byref(num), ctypes.byref(tam))
        if num.value == 0 or tam.value == 0:
            raise RuntimeError("GDI+ no tiene codificadores de imagen")
        buf = ctypes.create_string_buffer(tam.value)
        gdiplus.GdipGetImageEncoders(num.value, tam.value, buf)
        paso = ctypes.sizeof(ImageCodecInfo)
        for i in range(num.value):
            info = ImageCodecInfo.from_buffer_copy(buf.raw[i * paso:(i + 1) * paso])
            if info.MimeType and info.MimeType.lower() == "image/jpeg":
                _gp_clsid_jpeg = info.Clsid
                break
        if _gp_clsid_jpeg is None:
            raise RuntimeError("GDI+ no encontro el codificador JPEG")
        _gp_listo = True


def _soltar(stream):
    try:
        vtbl = ctypes.cast(stream, ctypes.POINTER(ctypes.POINTER(c_void_p))).contents
        ctypes.WINFUNCTYPE(ctypes.c_ulong, c_void_p)(vtbl[2])(stream)  # IStream::Release
    except Exception:
        pass


def _escribir_jpeg(bgra, w, h, calidad):
    """Codifica un buffer BGRA (w*h*4) a JPEG con GDI+. Devuelve bytes."""
    _gdiplus_iniciar()
    q = ctypes.c_ulong(max(10, min(100, int(calidad))))
    datos = ctypes.cast(ctypes.c_char_p(bgra), c_void_p)
    bmp = c_void_p(0)
    st = gdiplus.GdipCreateBitmapFromScan0(w, h, w * 4, PIXEL_FORMAT_32BPP_RGB, datos,
                                           ctypes.byref(bmp))
    if st != 0:
        raise RuntimeError("GdipCreateBitmapFromScan0 fallo (status %d)" % st)
    stream = c_void_p(0)
    hr = ole32.CreateStreamOnHGlobal(None, True, ctypes.byref(stream))
    if hr != 0:
        gdiplus.GdipDisposeImage(bmp)
        raise RuntimeError("CreateStreamOnHGlobal fallo (0x%08x)" % (hr & 0xFFFFFFFF))
    try:
        params = EncoderParameters()
        params.Count = 1
        params.Parameter[0].Guid = GUID_CALIDAD
        params.Parameter[0].NumberOfValues = 1
        params.Parameter[0].Type = 4  # EncoderParameterValueTypeLong
        params.Parameter[0].Value = ctypes.cast(ctypes.byref(q), c_void_p)
        st = gdiplus.GdipSaveImageToStream(bmp, stream, ctypes.byref(_gp_clsid_jpeg),
                                           ctypes.byref(params))
        if st != 0:
            raise RuntimeError("GdipSaveImageToStream fallo (status %d)" % st)
        # longitud real del stream: IStream::Seek(hacia el final) = indice 5
        vtbl = ctypes.cast(stream, ctypes.POINTER(ctypes.POINTER(c_void_p))).contents
        pos = ctypes.c_ulonglong(0)
        ctypes.WINFUNCTYPE(ctypes.c_long, c_void_p, ctypes.c_longlong, wt.DWORD,
                           ctypes.POINTER(ctypes.c_ulonglong))(vtbl[5])(
                               stream, 0, 2, ctypes.byref(pos))
        hglobal = c_void_p(0)
        ole32.GetHGlobalFromStream(stream, ctypes.byref(hglobal))
        ptr = kernel32.GlobalLock(hglobal)
        try:
            datos_jpg = ctypes.string_at(ptr, pos.value)
        finally:
            kernel32.GlobalUnlock(hglobal)
        return datos_jpg
    finally:
        _soltar(stream)
        gdiplus.GdipDisposeImage(bmp)


def jpeg_desde_bgra(bgra, w, h, calidad=70):
    return _escribir_jpeg(bgra, w, h, calidad)


# --- objetivo: pantalla completa o region visible de una ventana ------------

def pantalla_virtual():
    return (user32.GetSystemMetrics(76), user32.GetSystemMetrics(77),
            user32.GetSystemMetrics(78), user32.GetSystemMetrics(79))


def traer_al_frente(titulo="", hwnd=None, espera=0.18):
    """Trae una ventana al frente aunque este minimizada o el proceso este en segundo plano."""
    import ventanas
    v = None
    if hwnd:
        try:
            v = ventanas.buscar(hwnd=int(hwnd), incluir_minimizadas=True)
        except (TypeError, ValueError):
            v = None
    if v is None and titulo:
        txt = titulo.lower()
        v = next((x for x in ventanas.listar(True)
                  if txt in x["titulo"].lower() or txt in x["app"].lower()), None)
    if v is None:
        return False
    h = v["hwnd"]
    try:
        if not h:
            return False
        if user32.IsIconic(h):
            user32.ShowWindow(h, 9)  # SW_RESTORE
            time.sleep(0.25)
        # Truco de Alt: Windows solo deja pasar a primer plano a quien "recibe" una tecla.
        user32.keybd_event(0x12, 0, 0, 0)
        user32.SetForegroundWindow(h)
        user32.keybd_event(0x12, 0, 2, 0)
        if user32.GetForegroundWindow() != h:
            fg = user32.GetForegroundWindow()
            pid = wt.DWORD(0)
            fg_t = user32.GetWindowThreadProcessId(fg, ctypes.byref(pid)) if fg else 0
            my = kernel32.GetCurrentThreadId()
            if fg_t and fg_t != my:
                user32.AttachThreadInput(my, fg_t, True)
            try:
                user32.BringWindowToTop(h)
                user32.SetForegroundWindow(h)
            finally:
                if fg_t and fg_t != my:
                    user32.AttachThreadInput(my, fg_t, False)
    except Exception:
        return False
    if espera:
        time.sleep(espera)
    return user32.GetForegroundWindow() == h


def objetivo(modo="pantalla", hwnd=None, titulo=""):
    """Region a capturar: pantalla virtual completa o la parte visible de una ventana.

    Si se pide una ventana concreta (hwnd o titulo) y no existe o no tiene
    region visible suficiente, lanza LookupError: nunca devuelve la pantalla
    completa en silencio (eso media otra cosa creyendo medir la ventana).
    Sin ventana pedida (modo pantalla o ventana sin criterio) devuelve la
    pantalla virtual, como antes.
    """
    sx, sy, sw, sh = pantalla_virtual()
    if modo == "ventana" and (hwnd or titulo):
        import ventanas
        v = None
        if hwnd:
            try:
                v = ventanas.buscar(hwnd=int(hwnd))
            except (TypeError, ValueError):
                v = None
        if v is None and titulo:
            v = ventanas.buscar(texto=titulo)
        if v is None:
            raise LookupError("ventana no encontrada (hwnd=%s, titulo=%r); "
                              "no se sustituye por la pantalla" % (hwnd, titulo))
        x1 = max(v["x"], sx)
        y1 = max(v["y"], sy)
        x2 = min(v["x"] + v["ancho"], sx + sw)
        y2 = min(v["y"] + v["alto"], sy + sh)
        if x2 - x1 < 8 or y2 - y1 < 8:
            raise LookupError("ventana '%s' sin region visible suficiente "
                              "(%dx%d)" % (v["titulo"], x2 - x1, y2 - y1))
        return {"x": x1, "y": y1, "w": x2 - x1, "h": y2 - y1,
                "etiqueta": "ventana '%s'" % v["titulo"], "hwnd": int(v["hwnd"]),
                "modo": "ventana", "nombre": v["app"]}
    return {"x": sx, "y": sy, "w": sw, "h": sh, "etiqueta": "pantalla",
            "hwnd": 0, "modo": "pantalla", "nombre": "pantalla"}


class Capturador:
    """Captura por region con BitBlt, reutilizando DC/bitmap dentro de cada hilo.

    Ojo: un DC de GDI creado en un hilo deja de servir cuando ese hilo termina
    (el servidor atiende cada peticion en un hilo nuevo). Por eso los DC se
    guardan por hilo y `cerrar()` los libera al acabar la peticion o el flujo.
    """

    def __init__(self):
        self._local = threading.local()

    def _estado(self):
        st = self._local
        if not hasattr(st, "dc"):
            st.pant = None
            st.dc = None
            st.bmp = None
            st.old = None
            st.w = 0
            st.h = 0
        return st

    @staticmethod
    def _soltar_dc(st):
        if st.dc is not None:
            _liberar(st.dc, st.bmp, st.old)
        st.dc = st.bmp = st.old = None
        st.w = st.h = 0

    def bgra(self, obj):
        """Captura la region del objetivo (coordenadas de pantalla) como BGRA."""
        x, y, w, h = obj["x"], obj["y"], obj["w"], obj["h"]
        st = self._estado()
        if st.pant is None:
            st.pant = user32.GetDC(None)
        if st.dc is None or w != st.w or h != st.h:
            self._soltar_dc(st)
            st.dc, st.bmp, st.old = _nuevo_bmp(st.pant, w, h)
            st.w, st.h = w, h
        if not gdi32.BitBlt(st.dc, 0, 0, w, h, st.pant, x, y, SRCCOPY):
            raise OSError("BitBlt fallo")
        return _leer_bgra(st.dc, st.bmp, w, h), w, h

    def cerrar(self):
        """Libera el DC y el bitmap de ESTE hilo (llamar al terminar cada peticion o flujo)."""
        st = self._estado()
        self._soltar_dc(st)
        if st.pant is not None:
            try:
                user32.ReleaseDC(None, st.pant)
            except Exception:
                pass
            st.pant = None


def foto_jpeg(capturador, obj, calidad=70):
    bgra, w, h = capturador.bgra(obj)
    return _escribir_jpeg(bgra, w, h, calidad)


# --- hojas de contacto: varias capturas en una sola imagen ------------------

class HojaContacto:
    """Compone una hoja de contacto por celdas con GDI (fondo oscuro y etiquetas).

    Los fotogramas se agregan uno a uno (no se guardan N imagenes completas en
    memoria) y al final se codifica toda la hoja una sola vez a JPEG.
    """

    def __init__(self, n, etiquetas=None, ancho=440, cols=3, relleno=4, etiqueta_alto=16):
        self.n = max(1, min(24, int(n)))
        self.ancho = max(120, min(900, int(ancho)))
        self.cols = max(1, min(self.n, int(cols)))
        self.relleno = relleno
        self.etiqueta_alto = etiqueta_alto
        self.etiquetas = list(etiquetas or [])
        self.pant = None
        self.hdc = None
        self.bmp = None
        self.old = None
        self.fuente = None
        self.alto = 0
        self.W = 0
        self.H = 0
        self.i = 0

    def _preparar(self, w, h):
        self.pant = user32.GetDC(None)
        self.alto = max(40, int(round(self.ancho * h / float(w))))
        filas = (self.n + self.cols - 1) // self.cols
        self.W = self.cols * self.ancho + (self.cols + 1) * self.relleno
        self.H = filas * (self.alto + self.etiqueta_alto) + (filas + 1) * self.relleno
        self.hdc, self.bmp, self.old = _nuevo_bmp(self.pant, self.W, self.H)
        br = gdi32.CreateSolidBrush(0x001D1A1A)
        rc = wt.RECT(0, 0, self.W, self.H)
        user32.FillRect(self.hdc, ctypes.byref(rc), br)
        gdi32.DeleteObject(br)
        gdi32.SetStretchBltMode(self.hdc, HALFTONE)
        gdi32.SetBrushOrgEx(self.hdc, 0, 0, None)

    def _celda(self, i):
        cx = self.relleno + (i % self.cols) * (self.ancho + self.relleno)
        cy = self.relleno + (i // self.cols) * (self.alto + self.etiqueta_alto + self.relleno)
        return cx, cy

    def agregar_dc(self, hdc_origen, x, y, w, h):
        """Copia (reduciendo) una region de un DC de origen en la siguiente celda."""
        if self.hdc is None:
            self._preparar(w, h)
        if self.i >= self.n:
            return
        cx, cy = self._celda(self.i)
        gdi32.StretchBlt(self.hdc, cx, cy, self.ancho, self.alto, hdc_origen, x, y, w, h, SRCCOPY)
        self.i += 1

    def agregar_bgra(self, bgra, w, h):
        """Agrega una imagen BGRA (w*h*4) en la siguiente celda."""
        if self.hdc is None:
            self._preparar(w, h)
        if self.i >= self.n:
            return
        hdc_f, bmp_f, old_f = _bmp_desde_bgra(self.pant, bgra, w, h)
        try:
            cx, cy = self._celda(self.i)
            gdi32.StretchBlt(self.hdc, cx, cy, self.ancho, self.alto, hdc_f, 0, 0, w, h, SRCCOPY)
        finally:
            _liberar(hdc_f, bmp_f, old_f)
        self.i += 1

    def terminar(self, calidad=78, etiquetas=None):
        """Dibuja etiquetas, codifica la hoja a JPEG y libera los recursos GDI."""
        etiquetas = etiquetas if etiquetas is not None else self.etiquetas
        try:
            if self.hdc is None:
                raise RuntimeError("la hoja no tiene fotogramas")
            if etiquetas:
                self.fuente = gdi32.CreateFontW(-12, 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 5, 0, "Consolas")
                old_f = gdi32.SelectObject(self.hdc, self.fuente) if self.fuente else 0
                gdi32.SetBkMode(self.hdc, TRANSPARENT)
                gdi32.SetTextColor(self.hdc, 0x00D2CEC8)
                for i in range(self.i):
                    txt = etiquetas[i] if i < len(etiquetas) else ""
                    if not txt:
                        continue
                    cx, cy = self._celda(i)
                    rc = wt.RECT(cx + 3, cy + self.alto, cx + self.ancho, cy + self.alto + self.etiqueta_alto)
                    user32.DrawTextW(self.hdc, txt, -1, ctypes.byref(rc), 0x24)  # DT_SINGLELINE|DT_VCENTER
                if self.fuente:
                    gdi32.SelectObject(self.hdc, old_f)
                    gdi32.DeleteObject(self.fuente)
                    self.fuente = None
            bgra = _leer_bgra(self.hdc, self.bmp, self.W, self.H)
            jpg = _escribir_jpeg(bgra, self.W, self.H, calidad)
            info = {"frames": self.i, "width": self.W, "height": self.H,
                    "cols": self.cols, "alto_celda": self.alto}
            return jpg, info
        finally:
            self.cancelar()

    def cancelar(self):
        if self.hdc is not None:
            _liberar(self.hdc, self.bmp, self.old)
            self.hdc = self.bmp = self.old = None
        if self.fuente:
            try:
                gdi32.DeleteObject(self.fuente)
            except Exception:
                pass
            self.fuente = None
        if self.pant is not None:
            try:
                user32.ReleaseDC(None, self.pant)
            except Exception:
                pass
            self.pant = None


def rafaga(capturador, obj, n=6, ms=200, ancho=440, cols=3, calidad=80):
    """Toma N capturas separadas `ms` y las une en una hoja JPEG con la hora de cada una."""
    n = max(1, min(12, int(n)))
    ms = max(0, min(2000, int(ms)))
    ancho = max(120, min(900, int(ancho)))
    cols = max(1, min(4, int(cols)))
    cols = min(cols, n)
    hoja = HojaContacto(n, ancho=ancho, cols=cols)
    pant = user32.GetDC(None)
    try:
        t0 = time.time()
        marcas = []
        for i in range(n):
            marcas.append(int((time.time() - t0) * 1000))
            hoja.agregar_dc(pant, obj["x"], obj["y"], obj["w"], obj["h"])
            if i < n - 1 and ms > 0:
                time.sleep(ms / 1000.0)
        etiquetas = ["+%.2f s" % (m / 1000.0) for m in marcas]
        jpg, info = hoja.terminar(calidad, etiquetas)
        info.update(gap_ms=ms, marcas=marcas)
        return jpg, info
    except Exception:
        hoja.cancelar()
        raise
    finally:
        user32.ReleaseDC(None, pant)


def hoja_desde_bgra(fotos, etiquetas=None, ancho=440, cols=3, calidad=76):
    """Une una lista de imagenes BGRA [(bgra, w, h), ...] en una sola hoja JPEG."""
    n = len(fotos)
    if not n:
        raise ValueError("no hay imagenes para la hoja")
    hoja = HojaContacto(n, etiquetas=etiquetas, ancho=ancho, cols=cols)
    try:
        for bgra, w, h in fotos:
            hoja.agregar_bgra(bgra, w, h)
        return hoja.terminar(calidad)
    except Exception:
        hoja.cancelar()
        raise


# --- CLI de prueba ------------------------------------------------------------

def _parse_obj(txt):
    s = txt.strip().lower()
    if s == "pantalla":
        return objetivo("pantalla")
    for pref in ("ventana:", "titulo:", "title:"):
        if s.startswith(pref):
            t = txt.strip()[len(pref):]
            try:
                obj = objetivo("ventana", None, t)
            except LookupError:
                obj = None
            if obj is not None and obj["modo"] == "ventana":
                return obj
    for pref in ("hwnd:", "pid:"):
        if s.startswith(pref):
            from ventanas import buscar
            val = int(s[len(pref):])
            v = buscar(hwnd=val) if pref == "hwnd:" else buscar(pid=val)
            if v:
                try:
                    return objetivo("ventana", v["hwnd"])
                except LookupError:
                    pass
    try:
        obj = objetivo("ventana", None, txt.strip())
    except LookupError:
        raise SystemExit("vivo: no se encontro la ventana '%s'" % txt)
    if obj["modo"] != "ventana":
        raise SystemExit("vivo: no se encontro la ventana '%s'" % txt)
    return obj


def main():
    ap = argparse.ArgumentParser(description="FlowKit - vista en vivo (captura rapida a JPEG)")
    ap.add_argument("--foto", default="", help="guardar una captura JPEG en esta ruta")
    ap.add_argument("--rafaga", default="", help="guardar una hoja de contacto JPEG en esta ruta")
    ap.add_argument("--objetivo", default="pantalla", help="pantalla | texto del titulo | hwnd:N | pid:N")
    ap.add_argument("--frente", nargs="?", const="auto", default=None,
                    help="traer al frente antes de capturar (texto del titulo o 'auto' = el objetivo)")
    ap.add_argument("--calidad", type=int, default=70)
    ap.add_argument("--n", type=int, default=6)
    ap.add_argument("--ms", type=int, default=200)
    ap.add_argument("--ancho", type=int, default=440)
    ap.add_argument("--cols", type=int, default=3)
    args = ap.parse_args()

    if args.frente is not None:
        if args.frente != "auto":
            ok = traer_al_frente(args.frente)
        else:
            obj = _parse_obj(args.objetivo)
            ok = traer_al_frente(obj.get("nombre", ""), obj.get("hwnd") or None)
        print("FRENTE_%s" % ("OK" if ok else "AVISO no se pudo confirmar"))
    obj = _parse_obj(args.objetivo)
    cap = Capturador()
    if args.foto:
        jpg = foto_jpeg(cap, obj, args.calidad)
        with open(args.foto, "wb") as f:
            f.write(jpg)
        print("VIVO_OK %s %dx%d %d bytes [%s]" % (args.foto, obj["w"], obj["h"], len(jpg), obj["etiqueta"]))
        return 0
    if args.rafaga:
        jpg, info = rafaga(cap, obj, args.n, args.ms, args.ancho, args.cols, args.calidad + 8)
        with open(args.rafaga, "wb") as f:
            f.write(jpg)
        print("VIVO_RAFAGA %s %dx%d %d bytes (%d fotos cada %d ms) [%s]" % (
            args.rafaga, info["width"], info["height"], len(jpg), info["frames"],
            info["gap_ms"], obj["etiqueta"]))
        return 0
    print("VIVO_INFO %dx%d en %d,%d [%s]" % (obj["w"], obj["h"], obj["x"], obj["y"], obj["etiqueta"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
