"""FlowKit - estado del entorno en JSON (barato en tokens, sin captura).

Uso:
    python flowkit/estado.py

Imprime una linea JSON:
    hora           fecha y hora local
    ventana_activa hwnd, pid, app, titulo
    mismo_proceso  otras ventanas visibles del proceso activo (dialogos, etc.)
    cursor         x, y en pantalla
    portapapeles   enmascarado por defecto (vacio, caracteres, oculto);
                   con --clip se ven los primeros 120 caracteres

Sirve para saber que pasa antes de pedir una imagen, y para alertas en hacer.py.
Solo Windows.
"""
import argparse
import ctypes
import ctypes.wintypes as wt
import json
import os
import sys
import time

if not sys.platform.startswith("win"):
    raise SystemExit("FlowKit es solo para Windows por ahora")

user32 = ctypes.windll.user32

try:
    user32.SetProcessDPIAware()
except Exception:
    pass

user32.GetForegroundWindow.restype = wt.HWND
user32.GetWindowTextLengthW.argtypes = [wt.HWND]
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]


class POINT(ctypes.Structure):
    _fields_ = [("x", wt.LONG), ("y", wt.LONG)]


def _titulo(hwnd):
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def _clase(hwnd):
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def _pid(hwnd):
    pid = wt.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def leer(clip=False):
    """Devuelve el estado del entorno como dict.

    Por defecto el portapapeles solo se resume (largo, vacio) para no exponer
    claves o datos privados en registros. Con clip=True incluye el texto.
    """
    from ventanas import listar, _app_de_pid
    from portapapeles import leer as leer_clip
    h = user32.GetForegroundWindow() or 0
    pid = _pid(h) if h else 0
    activa = {
        "hwnd": int(h), "pid": pid,
        "app": _app_de_pid(pid) if pid else "?",
        "titulo": _titulo(h) if h else "",
        "clase": _clase(h) if h else "",
    }
    mismo = []
    try:
        for v in listar(incluir_minimizadas=True):
            if v["pid"] == pid and v["hwnd"] != int(h):
                mismo.append({"hwnd": v["hwnd"], "titulo": v["titulo"],
                              "clase": _clase(v["hwnd"]), "minimizada": v["minimizada"]})
    except Exception:
        pass
    p = POINT()
    user32.GetCursorPos(ctypes.byref(p))
    try:
        texto = leer_clip()
    except Exception:
        texto = ""
    if clip:
        resumen = texto[:120]
    else:
        resumen = {"vacio": not texto, "caracteres": len(texto), "oculto": True,
                   "nota": "usa --clip para ver los primeros 120 caracteres"}
    return {
        "hora": time.strftime("%Y-%m-%d %H:%M:%S"),
        "ventana_activa": activa,
        "mismo_proceso": mismo,
        "cursor": {"x": int(p.x), "y": int(p.y)},
        "portapapeles": resumen,
    }


def main():
    ap = argparse.ArgumentParser(description="FlowKit - estado del entorno en JSON")
    ap.add_argument("--clip", action="store_true",
                    help="incluye los primeros 120 caracteres del portapapeles")
    args = ap.parse_args()
    print(json.dumps(leer(clip=args.clip), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
