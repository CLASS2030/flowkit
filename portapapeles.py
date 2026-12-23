"""FlowKit - copia texto al portapapeles de Windows para pegarlo con Ctrl+V.

Uso:
    python flowkit/portapapeles.py "View Front"
    python flowkit/portapapeles.py --archivo ruta.py
    python flowkit/portapapeles.py --archivo ruta.py --exec
    python flowkit/portapapeles.py --leer

--exec copia una sola linea: exec(open(<ruta>).read())
Util para pegar un script en la consola de Python de Blender.
Solo Windows. Sin dependencias.
"""
import argparse
import ctypes
import os
import sys

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002

if sys.platform.startswith("win"):
    k32 = ctypes.windll.kernel32
    u32 = ctypes.windll.user32
    k32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    k32.GlobalAlloc.restype = ctypes.c_void_p
    k32.GlobalLock.argtypes = [ctypes.c_void_p]
    k32.GlobalLock.restype = ctypes.c_void_p
    k32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    u32.OpenClipboard.argtypes = [ctypes.c_void_p]
    u32.OpenClipboard.restype = ctypes.c_int
    u32.EmptyClipboard.restype = ctypes.c_int
    u32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    u32.SetClipboardData.restype = ctypes.c_void_p
    u32.GetClipboardData.argtypes = [ctypes.c_uint]
    u32.GetClipboardData.restype = ctypes.c_void_p
    u32.IsClipboardFormatAvailable.argtypes = [ctypes.c_uint]
    u32.IsClipboardFormatAvailable.restype = ctypes.c_int
    u32.CloseClipboard.restype = ctypes.c_int


def copiar(texto):
    data = (texto + "\0").encode("utf-16-le")
    h = k32.GlobalAlloc(GMEM_MOVEABLE, len(data))
    if not h:
        raise RuntimeError("GlobalAlloc fallo")
    p = k32.GlobalLock(h)
    ctypes.memmove(p, data, len(data))
    k32.GlobalUnlock(h)
    for _ in range(10):
        if u32.OpenClipboard(None):
            break
    else:
        raise RuntimeError("No se pudo abrir el portapapeles")
    try:
        u32.EmptyClipboard()
        u32.SetClipboardData(CF_UNICODETEXT, h)
    finally:
        u32.CloseClipboard()


def leer():
    if not u32.IsClipboardFormatAvailable(CF_UNICODETEXT):
        return ""
    if not u32.OpenClipboard(None):
        return ""
    try:
        h = u32.GetClipboardData(CF_UNICODETEXT)
        if not h:
            return ""
        p = k32.GlobalLock(h)
        txt = ctypes.wstring_at(p)
        k32.GlobalUnlock(h)
        return txt
    finally:
        u32.CloseClipboard()


def main():
    ap = argparse.ArgumentParser(description="Copiar texto al portapapeles")
    ap.add_argument("texto", nargs="?", default="")
    ap.add_argument("--archivo", default="")
    ap.add_argument("--exec", action="store_true", dest="como_exec",
                    help="con --archivo: copia exec(open(ruta).read()) en una linea")
    ap.add_argument("--leer", action="store_true", help="imprime el texto del portapapeles")
    args = ap.parse_args()
    if not sys.platform.startswith("win"):
        print("PORTAPAPELES_ERROR solo Windows")
        return 1
    if args.leer:
        print(leer())
        return 0
    if args.archivo:
        ruta = os.path.abspath(args.archivo)
        if args.como_exec:
            txt = "exec(open(%r).read())" % ruta
        else:
            with open(ruta, encoding="utf-8") as f:
                txt = f.read()
    else:
        txt = args.texto
    copiar(txt)
    print("PORTAPAPELES_OK %d chars" % len(txt))
    return 0


if __name__ == "__main__":
    sys.exit(main())
