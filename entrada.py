"""FlowKit - teclado y foco de ventanas para Windows (ctypes puro, sin dependencias).

Lo usa el lote de vistas de capturar.py para mandar teclas (Numpad 1/3/7 y
Ctrl+Numpad) a la ventana activa. Solo Windows.
"""
import ctypes
import ctypes.wintypes as wt
import sys
import time

if not sys.platform.startswith("win"):
    raise SystemExit("FlowKit es solo para Windows por ahora")

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

try:
    user32.SetProcessDPIAware()
except Exception:
    pass

INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12

user32.SendInput.argtypes = [ctypes.c_uint, ctypes.c_void_p, ctypes.c_int]
user32.SendInput.restype = ctypes.c_uint
user32.MapVirtualKeyW.argtypes = [ctypes.c_uint, ctypes.c_uint]
user32.MapVirtualKeyW.restype = ctypes.c_uint
user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
user32.GetForegroundWindow.restype = wt.HWND
user32.SetForegroundWindow.argtypes = [wt.HWND]
user32.BringWindowToTop.argtypes = [wt.HWND]
user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
user32.IsIconic.argtypes = [wt.HWND]
user32.keybd_event.argtypes = [wt.BYTE, wt.BYTE, wt.DWORD, ctypes.c_size_t]
user32.AttachThreadInput.argtypes = [wt.DWORD, wt.DWORD, wt.BOOL]
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.GetWindowThreadProcessId.restype = wt.DWORD
kernel32.GetCurrentThreadId.restype = wt.DWORD


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD),
                ("dwFlags", wt.DWORD), ("time", wt.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wt.DWORD), ("wParamL", wt.WORD), ("wParamH", wt.WORD)]


class _UNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _UNION)]


def _enviar(vk, arriba=False):
    scan = user32.MapVirtualKeyW(vk, 0)
    inp = INPUT(type=INPUT_KEYBOARD)
    inp.u.ki = KEYBDINPUT(wVk=vk, wScan=scan,
                          dwFlags=KEYEVENTF_KEYUP if arriba else 0,
                          time=0, dwExtraInfo=0)
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def tecla(vk, ctrl=False, alt=False, shift=False, pausa=0.03):
    """Pulsa y suelta una tecla (codigo virtual), con Ctrl/Alt/Shift opcionales."""
    mods = []
    if ctrl:
        mods.append(VK_CONTROL)
    if alt:
        mods.append(VK_MENU)
    if shift:
        mods.append(VK_SHIFT)
    for m in mods:
        _enviar(m)
        time.sleep(pausa)
    _enviar(vk)
    time.sleep(pausa)
    _enviar(vk, True)
    time.sleep(pausa)
    for m in reversed(mods):
        _enviar(m, True)
        time.sleep(pausa)


def enfocar(hwnd, espera=0.25):
    """Trae la ventana al frente aunque este minimizada o el proceso este en segundo plano.

    Windows bloquea SetForegroundWindow si quien llama no tiene el foco; el truco
    de pulsar Alt (keybd_event) y AttachThreadInput lo desbloquea. Devuelve True
    si la ventana quedo al frente.
    """
    h = int(hwnd)
    if user32.IsIconic(h):
        user32.ShowWindow(h, 9)  # SW_RESTORE
        time.sleep(0.2)
    user32.keybd_event(VK_MENU, 0, 0, 0)
    user32.SetForegroundWindow(h)
    user32.keybd_event(VK_MENU, 0, 2, 0)
    if user32.GetForegroundWindow() != h:
        fg = user32.GetForegroundWindow()
        pid = wt.DWORD(0)
        fg_t = user32.GetWindowThreadProcessId(fg, ctypes.byref(pid)) if fg else 0
        my = kernel32.GetCurrentThreadId()
        if fg_t and fg_t != my:
            user32.AttachThreadInput(my, fg_t, True)
        try:
            user32.BringWindowToTop(h)
            user32.ShowWindow(h, 9)
            user32.SetForegroundWindow(h)
        finally:
            if fg_t and fg_t != my:
                user32.AttachThreadInput(my, fg_t, False)
    time.sleep(espera)
    return user32.GetForegroundWindow() == h


def mover_cursor(x, y):
    user32.SetCursorPos(int(x), int(y))


VK = {
    "enter": 0x0D, "return": 0x0D, "escape": 0x1B, "esc": 0x1B, "tab": 0x09,
    "space": 0x20, "backspace": 0x08, "home": 0x24, "end": 0x23, "delete": 0x2E,
    "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
    "numpad0": 0x60, "numpad1": 0x61, "numpad2": 0x62, "numpad3": 0x63,
    "numpad4": 0x64, "numpad5": 0x65, "numpad6": 0x66, "numpad7": 0x67,
    "numpad8": 0x68, "numpad9": 0x69,
    "v": 0x56, "c": 0x43, "x": 0x58, "a": 0x41, "z": 0x5A, "s": 0x53, "f": 0x46,
}
for _i in range(1, 13):
    VK["f%d" % _i] = 0x6F + _i


def resolver_vk(nombre):
    """Convierte 'numpad1', 'enter', 'f3' o 'v' en codigo virtual de Windows."""
    n = str(nombre).strip().lower()
    if n in VK:
        return VK[n]
    if len(n) == 1 and n.isalnum():
        return ord(n.upper())
    raise ValueError("tecla desconocida: %s" % nombre)


# --- mouse (clic, rueda, arrastre) ------------------------------------------
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800

user32.mouse_event.argtypes = [wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, ctypes.c_size_t]
user32.mouse_event.restype = None

_BOTONES = {
    "izq": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
    "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
    "der": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
    "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
    "central": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
    "medio": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
    "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
}


def clic(x=None, y=None, boton="izq", doble=False):
    """Clic en pantalla. Si x,y se dan, mueve el cursor antes."""
    if x is not None and y is not None:
        mover_cursor(x, y)
        time.sleep(0.05)
    abajo, arriba = _BOTONES.get(str(boton).lower(), _BOTONES["izq"])
    for _ in range(2 if doble else 1):
        user32.mouse_event(abajo, 0, 0, 0, 0)
        time.sleep(0.04)
        user32.mouse_event(arriba, 0, 0, 0, 0)
        time.sleep(0.06)


def rueda(pasos, pausa=0.06):
    """Gira la rueda: pasos positivos = adelante (zoom in en Blender)."""
    p = int(pasos)
    for _ in range(abs(p)):
        user32.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, 120 if p > 0 else -120, 0)
        time.sleep(pausa)


def arrastrar(x1, y1, x2, y2, boton="central", duracion_ms=600, pasos=16):
    """Mantiene pulsado el boton, mueve con interpolacion y suelta."""
    abajo, arriba = _BOTONES.get(str(boton).lower(), _BOTONES["central"])
    p = max(2, int(pasos))
    mover_cursor(x1, y1)
    time.sleep(0.08)
    user32.mouse_event(abajo, 0, 0, 0, 0)
    time.sleep(0.05)
    for i in range(1, p + 1):
        t = i / float(p)
        mover_cursor(int(round(x1 + (x2 - x1) * t)), int(round(y1 + (y2 - y1) * t)))
        time.sleep(max(0.0, duracion_ms / 1000.0 / p))
    user32.mouse_event(arriba, 0, 0, 0, 0)
