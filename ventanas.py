"""FlowKit - lista las ventanas visibles de Windows, de frente a atras.

Uso:
    python flowkit/ventanas.py
    python flowkit/ventanas.py --todas   (incluye minimizadas)

Cada ventana tiene un ID (1 = la mas al frente). Ese ID se usa con
`capturar.py --indice N`. Solo Windows.
"""
import ctypes
import ctypes.wintypes as wt
import os
import sys

if not sys.platform.startswith("win"):
    raise SystemExit("FlowKit es solo para Windows por ahora")

user32 = ctypes.windll.user32
dwmapi = ctypes.windll.dwmapi
kernel32 = ctypes.windll.kernel32

try:
    user32.SetProcessDPIAware()
except Exception:
    pass

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
DWMWA_CLOAKED = 14


def _app_de_pid(pid):
    try:
        h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not h:
            return "?"
        buf = ctypes.create_unicode_buffer(1024)
        size = wt.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return os.path.splitext(os.path.basename(buf.value))[0]
        kernel32.CloseHandle(h)
    except Exception:
        pass
    return "?"


def listar(incluir_minimizadas=False):
    """Devuelve una lista de dicts: indice, hwnd, pid, app, titulo, x, y, ancho, alto, minimizada."""
    res = []
    Proc = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)

    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if n == 0:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        titulo = buf.value
        cloaked = ctypes.c_int(0)
        try:
            dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked),
                                         ctypes.sizeof(cloaked))
        except Exception:
            pass
        if cloaked.value:
            return True
        r = wt.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        w, h = r.right - r.left, r.bottom - r.top
        if w < 8 or h < 8:
            return True
        pid = wt.DWORD(0)
        if not incluir_minimizadas and user32.IsIconic(hwnd):
            return True
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        app = _app_de_pid(pid.value)
        if titulo.startswith("Cua.AgentCursorOverlay"):
            return True
        res.append({
            "indice": len(res) + 1,
            "hwnd": int(hwnd),
            "pid": int(pid.value),
            "app": app,
            "titulo": titulo,
            "x": r.left, "y": r.top, "ancho": w, "alto": h,
            "minimizada": bool(user32.IsIconic(hwnd)),
        })
        return True

    user32.EnumWindows(Proc(cb), 0)
    return res


def buscar(**sel):
    """Primera ventana que cumpla: indice, hwnd, pid o texto (en titulo o app)."""
    lista = listar(sel.get("incluir_minimizadas", False))
    if sel.get("indice") is not None:
        i = sel["indice"]
        return lista[i - 1] if 1 <= i <= len(lista) else None
    if sel.get("hwnd"):
        return next((v for v in lista if v["hwnd"] == sel["hwnd"]), None)
    if sel.get("pid"):
        return next((v for v in lista if v["pid"] == sel["pid"]), None)
    txt = (sel.get("texto") or "").lower()
    if txt:
        return next((v for v in lista if txt in v["titulo"].lower()
                     or txt in v["app"].lower()), None)
    return None


def imprimir(incluir_minimizadas=False):
    lista = listar(incluir_minimizadas)
    if not lista:
        print("VENTANAS 0")
        return
    print("%-3s %-14s %-7s %-12s %-12s %s" % ("ID", "APP", "PID", "TAMANO", "POS", "TITULO"))
    for v in lista:
        marca = " (min)" if v["minimizada"] else ""
        print("%-3d %-14s %-7d %-12s %-12s %s%s" % (
            v["indice"], v["app"][:14], v["pid"],
            "%dx%d" % (v["ancho"], v["alto"]),
            "%d,%d" % (v["x"], v["y"]),
            v["titulo"][:70], marca))


if __name__ == "__main__":
    imprimir("--todas" in sys.argv)
