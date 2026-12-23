"""FlowKit - helpers GDI comunes (ctypes puro, sin dependencias).

Antes estos helpers (BITMAPINFOHEADER, crear/liberar bitmaps, leer BGRA)
estaban duplicados casi iguales en vivo.py y capturar.py; cualquier
correccion habia que hacerla dos veces. Aqui vive una sola copia.

Solo Windows. Firmas fijadas para 64 bits (no truncar handles).
"""
import ctypes
import ctypes.wintypes as wt

if not __import__("sys").platform.startswith("win"):
    raise SystemExit("FlowKit es solo para Windows por ahora")

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
c_void_p = ctypes.c_void_p
c_int = ctypes.c_int

SRCCOPY = 0x00CC0020
HALFTONE = 4

user32.GetDC.argtypes = [c_void_p]
user32.GetDC.restype = c_void_p
user32.ReleaseDC.argtypes = [c_void_p, c_void_p]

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


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
                ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG),
                ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                ("biClrImportant", wt.DWORD)]


def nuevo_bmp(hdc_ref, w, h):
    """DC compatible con bitmap seleccionado: devuelve (hdc, bmp, old)."""
    hdc = gdi32.CreateCompatibleDC(hdc_ref)
    bmp = gdi32.CreateCompatibleBitmap(hdc_ref, max(1, w), max(1, h))
    old = gdi32.SelectObject(hdc, bmp)
    return hdc, bmp, old


def liberar(hdc, bmp, old):
    gdi32.SelectObject(hdc, old)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(hdc)


def leer_bgra(hdc, bmp, w, h):
    """Lee un bitmap de 32 bpp como BGRA (w*h*4), fila superior primero."""
    bi = BITMAPINFOHEADER()
    bi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bi.biWidth = w
    bi.biHeight = -h
    bi.biPlanes = 1
    bi.biBitCount = 32
    bi.biCompression = 0
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(hdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
    return buf.raw


def bmp_desde_bgra(hdc_ref, bgra, w, h):
    """DC/bitmap compatible desde una imagen BGRA (w*h*4)."""
    hdc = gdi32.CreateCompatibleDC(hdc_ref)
    bmp = gdi32.CreateCompatibleBitmap(hdc_ref, max(1, w), max(1, h))
    bi = BITMAPINFOHEADER()
    bi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bi.biWidth = w
    bi.biHeight = -h
    bi.biPlanes = 1
    bi.biBitCount = 32
    bi.biCompression = 0
    datos = ctypes.cast(ctypes.c_char_p(bgra), c_void_p)
    # SetDIBits espera que el bitmap NO este seleccionado en un DC.
    gdi32.SetDIBits(hdc_ref, bmp, 0, h, datos, ctypes.byref(bi), 0)
    old = gdi32.SelectObject(hdc, bmp)
    return hdc, bmp, old


def escalar_bgra(bgra, w, h, nw, nh):
    """Reduce (o amplía) una imagen BGRA a nw x nh con StretchBlt HALFTONE.

    Sustituye al promedio por caja en Python puro de capturar._escalar
    (~0.6 s a 1600x900): esto tarda milisegundos y promedia igual de bien
    para mirar/inspeccionar (el texto fino se sigue leyendo mejor con
    recorte a escala 1).
    """
    nw = max(1, int(nw))
    nh = max(1, int(nh))
    pant = user32.GetDC(None)
    try:
        hdc_f, bmp_f, old_f = bmp_desde_bgra(pant, bgra, w, h)
        try:
            hdc, bmp, old = nuevo_bmp(pant, nw, nh)
            try:
                gdi32.SetStretchBltMode(hdc, HALFTONE)
                gdi32.SetBrushOrgEx(hdc, 0, 0, None)
                gdi32.StretchBlt(hdc, 0, 0, nw, nh, hdc_f, 0, 0, w, h, SRCCOPY)
                return leer_bgra(hdc, bmp, nw, nh)
            finally:
                liberar(hdc, bmp, old)
        finally:
            liberar(hdc_f, bmp_f, old_f)
    finally:
        user32.ReleaseDC(None, pant)
