"""FlowKit - sonda: pixel, diferencia por zona y esperas por condicion.

Respuestas baratas en JSON para que la IA verifique sin abrir imagenes:
  - pixel: color RGB en un punto de la pantalla o de una ventana.
  - marcar / diff: guarda una referencia en memoria y luego dice que celdas
    de una rejilla cambiaron (cuanto y donde), sin devolver imagen.
  - esperar: espera hasta que cambie una zona marcada, hasta que el titulo de
    una ventana contenga un texto (o cambie), o hasta que aparezca una ventana
    nueva (un dialogo). Devuelve JSON con ok y los milisegundos que tardo.

Solo Windows; usa vivo.py (ctypes + GDI) y ventanas.py. Sin dependencias.

CLI (imprime JSON en una linea):
    python flowkit/sonda.py --pixel 800,450
    python flowkit/sonda.py --pixel 400,300 --relativo --objetivo Blender
    python flowkit/sonda.py --marcar --slot vista --objetivo Blender
    python flowkit/sonda.py --diff --slot vista --objetivo Blender [--zona x,y,w,h] [--excluir x,y,w,h;...]
    python flowkit/sonda.py --esperar-cambio --slot vista --objetivo Blender --ms 3000
    python flowkit/sonda.py --esperar-titulo --objetivo Blender --contiene "File View"
    python flowkit/sonda.py --esperar-ventana --texto "File View" --ms 3000 [--existente]

--objetivo acepta: pantalla | texto del titulo/app | hwnd:N | pid:N.
En la CLI las marcas se respaldan en %TEMP%/flowkit_marcas (hasta 3 slots)
para poder marcar en una llamada y comparar/esperar en otra; el servidor y
hacer.py las guardan solo en memoria.
"""
import argparse
import ctypes
import ctypes.wintypes as wt
import json
import math
import os
import struct
import sys
import tempfile
import threading
import time

if not sys.platform.startswith("win"):
    raise SystemExit("FlowKit es solo para Windows por ahora")

AQUI = os.path.dirname(os.path.abspath(__file__))
if AQUI not in sys.path:
    sys.path.insert(0, AQUI)

import ventanas
import vivo

_CAP = vivo.Capturador()
_MARCAS = {}
_MARCAS_LOCK = threading.Lock()
MAX_MARCAS = 3
# Solo la CLI activa el respaldo en disco (para --marcar y --diff en procesos
# distintos). El servidor y hacer.py guardan las marcas solo en memoria.
_DIR_MARCAS = None

_user32 = ctypes.windll.user32
_user32.GetWindowTextLengthW.argtypes = [wt.HWND]
_user32.GetWindowTextLengthW.restype = ctypes.c_int
_user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
_user32.GetWindowTextW.restype = ctypes.c_int

REJILLA_DEFECTO = (8, 5)
UMBRAL_DEFECTO = 24
MIN_CELDA_DEFECTO = 0.01
MIN_CAMBIO_DEFECTO = 0.0005  # 0.05 % de los puntos muestreados
MAX_MUESTRAS = 60000


def cerrar():
    """Libera los DC de GDI de ESTE hilo (llamar al final de cada peticion)."""
    _CAP.cerrar()


# --- parametros ---------------------------------------------------------------

def _slot(valor):
    s = "".join(c for c in str(valor or "ref") if c.isalnum() or c in "-_")
    return s[:24] or "ref"


def _num(valor, defecto, minimo, maximo):
    try:
        v = float(valor)
    except (TypeError, ValueError):
        v = float(defecto)
    return max(minimo, min(maximo, v))


def parse_rejilla(valor=REJILLA_DEFECTO):
    """'8x5' (o [8, 5]) -> (columnas, filas) dentro de 1..16 x 1..12."""
    if valor is None or valor == "":
        return REJILLA_DEFECTO
    if isinstance(valor, (list, tuple)):
        if len(valor) != 2:
            raise ValueError("rejilla debe ser columnas x filas (ej. 8x5)")
        c, f = int(valor[0]), int(valor[1])
    else:
        txt = str(valor).lower().replace(" ", "")
        if "x" in txt:
            a, b = txt.split("x", 1)
        elif "," in txt:
            a, b = txt.split(",", 1)
        else:
            raise ValueError("rejilla debe ser columnas x filas (ej. 8x5)")
        c, f = int(a), int(b)
    return max(1, min(16, c)), max(1, min(12, f))


def parse_zona(valor):
    """'x,y,w,h' (o [x, y, w, h]) -> (x, y, w, h) o None."""
    if valor is None or valor == "":
        return None
    if isinstance(valor, (list, tuple)):
        partes = [int(v) for v in valor]
    else:
        try:
            partes = [int(p) for p in str(valor).replace(" ", "").split(",")]
        except ValueError:
            raise ValueError("zona debe ser x,y,w,h (enteros)")
    if len(partes) != 4 or partes[2] <= 0 or partes[3] <= 0:
        raise ValueError("zona debe ser x,y,w,h con w y h positivos")
    return tuple(partes)


def parse_excluir(valor):
    """'x,y,w,h;x,y,w,h' (o lista de rectangulos) -> [(x, y, w, h), ...] o None.

    Rectangulos (relativos a la region capturada) que no se muestrean en el diff:
    sirve para ignorar barras de estado, avisos o relojes que no son del modelo.
    """
    if valor is None or valor == "" or valor == []:
        return None
    if isinstance(valor, str):
        trozos = [t for t in valor.replace(" ", "").split(";") if t]
    else:
        trozos = list(valor)
    res = []
    for t in trozos:
        r = parse_zona(t)
        if r is None:
            continue
        if r[0] < 0 or r[1] < 0:
            raise ValueError("excluir debe usar x,y >= 0")
        res.append(r)
    return res or None


# --- pixel --------------------------------------------------------------------

def capturar(obj):
    bgra, w, h = _CAP.bgra(obj)
    return bgra, w, h


def pixel(x, y, radio=0):
    """Color en un punto de la pantalla (coordenadas absolutas)."""
    x = int(x)
    y = int(y)
    radio = max(0, min(8, int(radio)))
    sx, sy, sw, sh = vivo.pantalla_virtual()
    x = max(sx, min(x, sx + sw - 1))
    y = max(sy, min(y, sy + sh - 1))
    if radio > 0:
        x0 = max(sx, x - radio)
        y0 = max(sy, y - radio)
        x1 = min(sx + sw - 1, x + radio)
        y1 = min(sy + sh - 1, y + radio)
        obj = {"x": x0, "y": y0, "w": x1 - x0 + 1, "h": y1 - y0 + 1}
    else:
        obj = {"x": x, "y": y, "w": 1, "h": 1}
    bgra, w, h = capturar(obj)
    n = w * h
    b = int(round(sum(bgra[0::4]) / float(n)))
    g = int(round(sum(bgra[1::4]) / float(n)))
    r = int(round(sum(bgra[2::4]) / float(n)))
    return {"ok": True, "x": x, "y": y, "rgb": [r, g, b],
            "hex": "#%02x%02x%02x" % (r, g, b), "radio": radio}


def pixel_en(obj, rx, ry, radio=0):
    """Color en coordenadas relativas a la region capturada del objetivo."""
    rx = max(0, min(int(rx), obj["w"] - 1))
    ry = max(0, min(int(ry), obj["h"] - 1))
    r = pixel(obj["x"] + rx, obj["y"] + ry, radio)
    r.update({"rx": rx, "ry": ry, "objetivo": obj.get("etiqueta", ""),
              "ancho_obj": obj["w"], "alto_obj": obj["h"]})
    return r


# --- marcas y diferencias por zona -------------------------------------------

def _guardar_marca_en_disco(clave, reg):
    """Respalda una marca en _DIR_MARCAS (solo CLI): [largo][JSON][BGRA crudo]."""
    if not _DIR_MARCAS:
        return False
    ruta = os.path.join(_DIR_MARCAS, clave + ".marca")
    try:
        os.makedirs(_DIR_MARCAS, exist_ok=True)
        meta = json.dumps({"w": reg["w"], "h": reg["h"], "t": reg["t"],
                           "obj": reg["obj"]}, ensure_ascii=False).encode("utf-8")
        tmp = ruta + ".tmp"
        with open(tmp, "wb") as f:
            f.write(struct.pack("<I", len(meta)))
            f.write(meta)
            f.write(reg["bgra"])
        os.replace(tmp, ruta)
        # mantener como maximo MAX_MARCAS archivos (borrar los mas viejos)
        try:
            archivos = [os.path.join(_DIR_MARCAS, a) for a in os.listdir(_DIR_MARCAS)
                        if a.endswith(".marca")]
            archivos.sort(key=lambda p: os.path.getmtime(p), reverse=True)
            for viejo in archivos[MAX_MARCAS:]:
                os.remove(viejo)
        except OSError:
            pass
        return True
    except OSError:
        return False


def _leer_marca_de_disco(clave):
    if not _DIR_MARCAS:
        return None
    ruta = os.path.join(_DIR_MARCAS, clave + ".marca")
    try:
        with open(ruta, "rb") as f:
            n = struct.unpack("<I", f.read(4))[0]
            meta = json.loads(f.read(n).decode("utf-8"))
            bgra = f.read()
        w, h = int(meta["w"]), int(meta["h"])
        if len(bgra) != w * h * 4:
            return None
        return {"bgra": bgra, "w": w, "h": h, "obj": meta.get("obj", {}),
                "t": float(meta.get("t", time.time()))}
    except (OSError, ValueError, KeyError, struct.error):
        return None


def marcar(obj, slot="ref"):
    """Guarda el estado actual del objetivo como referencia en un slot."""
    bgra, w, h = capturar(obj)
    clave = _slot(slot)
    t = time.time()
    reg = {"bgra": bgra, "w": w, "h": h, "obj": dict(obj), "t": t}
    with _MARCAS_LOCK:
        while len(_MARCAS) >= MAX_MARCAS and clave not in _MARCAS:
            vieja = min(_MARCAS, key=lambda k: _MARCAS[k]["t"])
            _MARCAS.pop(vieja, None)
        _MARCAS[clave] = reg
    en_disco = _guardar_marca_en_disco(clave, reg)
    res = {"ok": True, "marcado": True, "slot": clave, "ancho": w, "alto": h,
           "objetivo": obj.get("etiqueta", ""), "x": obj["x"], "y": obj["y"],
           "hora": time.strftime("%H:%M:%S", time.localtime(t))}
    if _DIR_MARCAS:
        res["disco"] = bool(en_disco)
    return res


def _leer_marca(slot):
    clave = _slot(slot)
    with _MARCAS_LOCK:
        reg = _MARCAS.get(clave)
        if reg is not None:
            return {"bgra": reg["bgra"], "w": reg["w"], "h": reg["h"], "t": reg["t"],
                    "obj": reg.get("obj", {})}
    if _DIR_MARCAS:
        reg = _leer_marca_de_disco(clave)
        if reg is not None:
            with _MARCAS_LOCK:
                while len(_MARCAS) >= MAX_MARCAS and clave not in _MARCAS:
                    vieja = min(_MARCAS, key=lambda k: _MARCAS[k]["t"])
                    _MARCAS.pop(vieja, None)
                _MARCAS[clave] = reg
            return {"bgra": reg["bgra"], "w": reg["w"], "h": reg["h"], "t": reg["t"],
                    "obj": reg.get("obj", {})}
    return None


def diff_bgra(actual, ref, w, h, cols=8, filas=5, umbral=24, min_celda=0.01,
              min_cambio=0.0005, zona=None, paso=None, excluir=None):
    """Compara dos imagenes BGRA del mismo tamano y resume el cambio por celdas.

    Muestrea la imagen (por defecto hasta ~60k puntos) para ser barato en Python.
    Devuelve 'cambio' (fraccion 0..1 de puntos muestreados que cambiaron mas que
    'umbral' en algun canal RGB), 'cambiado' (si supera min_cambio) y 'zonas'
    (celdas de la rejilla cuya fraccion cambiada supera min_celda).
    'zona' debe caer dentro del objetivo (fuera = error claro); 'excluir' es una
    lista de rectangulos x,y,w,h que no se muestrean (barras, avisos, relojes).
    """
    if len(actual) != w * h * 4 or len(ref) != w * h * 4:
        raise ValueError("las imagenes no miden %dx%d" % (w, h))
    cols, filas = parse_rejilla([cols, filas])
    umbral = int(_num(umbral, UMBRAL_DEFECTO, 0, 255))
    min_celda = _num(min_celda, MIN_CELDA_DEFECTO, 0.0, 1.0)
    min_cambio = _num(min_cambio, MIN_CAMBIO_DEFECTO, 0.0, 1.0)
    if zona is None:
        zx, zy, zw, zh = 0, 0, w, h
    else:
        zx, zy, zw, zh = [int(v) for v in zona]
        if zx < 0 or zy < 0 or zx >= w or zy >= h:
            raise ValueError(
                "zona %d,%d,%d,%d fuera del objetivo (%dx%d); usa coordenadas "
                "relativas al tamano actual de la ventana" % (zx, zy, zw, zh, w, h))
        zw = max(1, min(zw, w - zx))
        zh = max(1, min(zh, h - zy))
    ex = []
    for r in (excluir or []):
        rx, ry, rw, rh = [int(v) for v in r]
        if rw > 0 and rh > 0:
            ex.append((rx, ry, rx + rw, ry + rh))
    if paso is None or int(paso) <= 0:
        paso = max(1, int(math.ceil(math.sqrt(zw * zh / float(MAX_MUESTRAS)))))
    else:
        paso = max(1, min(64, int(paso)))
    xs = list(range(zx + paso // 2, zx + zw, paso)) or [zx]
    ys = list(range(zy + paso // 2, zy + zh, paso)) or [zy]
    xs_c = [(x, (x - zx) * cols // zw) for x in xs]
    ys_f = [(y, (y - zy) * filas // zh) for y in ys]

    tot = [[0] * cols for _ in range(filas)]
    cam = [[0] * cols for _ in range(filas)]
    mx = [[0] * cols for _ in range(filas)]
    for y, f in ys_f:
        rangos = [(a, b) for (a, ry0, b, ry1) in ex if ry0 <= y < ry1]
        base = y * w * 4
        tf, cf, mf = tot[f], cam[f], mx[f]
        for x, c in xs_c:
            if rangos:
                fuera = False
                for a, b in rangos:
                    if a <= x < b:
                        fuera = True
                        break
                if fuera:
                    continue
            i = base + x * 4
            d = actual[i] - ref[i]
            if d < 0:
                d = -d
            d1 = actual[i + 1] - ref[i + 1]
            if d1 < 0:
                d1 = -d1
            if d1 > d:
                d = d1
            d2 = actual[i + 2] - ref[i + 2]
            if d2 < 0:
                d2 = -d2
            if d2 > d:
                d = d2
            tf[c] += 1
            if d > mf[c]:
                mf[c] = d
            if d > umbral:
                cf[c] += 1

    n_total = sum(sum(fila) for fila in tot)
    if n_total <= 0:
        raise ValueError("no quedan puntos que muestrear (revisa zona y excluir)")
    n_cam = sum(sum(fila) for fila in cam)
    max_dif = max(max(fila) for fila in mx) if mx else 0
    cambio = n_cam / float(n_total) if n_total else 0.0
    zonas = []
    for f in range(filas):
        for c in range(cols):
            if tot[f][c] <= 0:
                continue
            frac = cam[f][c] / float(tot[f][c])
            if frac <= 0.0 or frac < min_celda:
                continue
            x0 = zx + c * zw // cols
            x1 = zx + (c + 1) * zw // cols
            y0 = zy + f * zh // filas
            y1 = zy + (f + 1) * zh // filas
            zonas.append({"c": c, "f": f, "x": x0, "y": y0,
                          "w": x1 - x0, "h": y1 - y0,
                          "cambio": round(frac, 4), "max": mx[f][c]})
    cambiado = (n_cam > 0) if min_cambio <= 0 else (cambio >= min_cambio)
    res = {"cambio": round(cambio, 5), "cambiado": bool(cambiado),
           "umbral": umbral, "min_cambio": min_cambio, "min_celda": min_celda,
           "paso": paso, "muestras": n_total, "puntos_cambiados": n_cam,
           "max": max_dif, "rejilla": [cols, filas],
           "zona": {"x": zx, "y": zy, "w": zw, "h": zh},
           "zonas_cambiadas": len(zonas), "zonas": zonas}
    if ex:
        res["excluidos"] = [{"x": a, "y": b, "w": c - a, "h": d - b}
                             for (a, b, c, d) in ex]
    return res


def _identidad(obj):
    """Tupla (modo, hwnd) de un objetivo para validar marcas entre llamadas."""
    return (str(obj.get("modo") or "pantalla"), int(obj.get("hwnd") or 0))


def _error_identidad(obj, reg, clave):
    """Error si la marca se hizo sobre otro objetivo; None si coincide."""
    ref_obj = reg.get("obj") or {}
    if ref_obj.get("modo") or ref_obj.get("hwnd"):
        if _identidad(ref_obj) != _identidad(obj):
            return {"ok": False,
                    "error": "la marca '%s' es de %s y ahora se compara %s; "
                             "vuelve a marcar este objetivo" % (
                                 clave, ref_obj.get("etiqueta", "?"),
                                 obj.get("etiqueta", "?")),
                    "objetivo_ref": ref_obj.get("etiqueta", ""),
                    "hwnd_ref": ref_obj.get("hwnd", 0),
                    "slot": clave}
    return None


def comparar(obj, slot="ref", rejilla=REJILLA_DEFECTO, umbral=UMBRAL_DEFECTO,
             min_celda=MIN_CELDA_DEFECTO, min_cambio=MIN_CAMBIO_DEFECTO,
             zona=None, paso=None, excluir=None):
    """Captura el objetivo y lo compara con la marca guardada en el slot.

    La marca guarda el objetivo con el que se marco: si ahora se compara otra
    ventana (u otra cosa) con el mismo slot, devuelve error en vez de un diff
    creible entre dos contenidos distintos. Marcas viejas sin objetivo
    guardado no se pueden validar y se comparan como antes.
    """
    clave = _slot(slot)
    reg = _leer_marca(clave)
    if reg is None:
        return {"ok": False, "error": "no hay marca '%s'; marca antes (diff?marcar=1 o la accion marcar)" % clave}
    ref_obj = reg.get("obj") or {}
    _err = _error_identidad(obj, reg, clave)
    if _err is not None:
        return _err
    bgra, w, h = capturar(obj)
    if (w, h) != (reg["w"], reg["h"]):
        return {"ok": False, "error": "el tamano cambio de %dx%d a %dx%d; vuelve a marcar" % (
                    reg["w"], reg["h"], w, h),
                "ancho": w, "alto": h, "ancho_ref": reg["w"], "alto_ref": reg["h"]}
    cols, filas = parse_rejilla(rejilla)
    d = diff_bgra(bgra, reg["bgra"], w, h, cols, filas, umbral, min_celda,
                  min_cambio, zona, paso, excluir)
    d.update({"ok": True, "slot": clave, "objetivo": obj.get("etiqueta", ""),
              "objetivo_ref": ref_obj.get("etiqueta", ""),
              "ancho": w, "alto": h,
              "ref_edad_seg": round(time.time() - reg["t"], 1)})
    return d


def _comparar_zona(obj, reg, clave, zona, rejilla, umbral, min_celda,
                   min_cambio, paso, excluir):
    """Compara solo la sub-zona: captura el sub-rectangulo, no todo el objetivo.

    Es el camino barato de esperar_cambio con zona: cada vuelta copia y
    compara zw x zh en vez de w x h completos. Las coordenadas devueltas
    (zona y celdas) se desplazan a las del objetivo completo.
    """
    w0, h0 = reg["w"], reg["h"]
    zx, zy, zw, zh = [int(v) for v in zona]
    if zx < 0 or zy < 0 or zx >= w0 or zy >= h0:
        raise ValueError(
            "zona %d,%d,%d,%d fuera del objetivo (%dx%d); usa coordenadas "
            "relativas al tamano actual de la ventana" % (zx, zy, zw, zh, w0, h0))
    zw = max(1, min(zw, w0 - zx))
    zh = max(1, min(zh, h0 - zy))
    sub = {"x": obj["x"] + zx, "y": obj["y"] + zy, "w": zw, "h": zh}
    bgra, w, h = capturar(sub)
    ref = reg["bgra"]
    filas = []
    for yy in range(zy, zy + zh):
        ini = (yy * w0 + zx) * 4
        filas.append(ref[ini:ini + zw * 4])
    excl_adj = None
    if excluir:
        excl_adj = []
        for (rx, ry, rw, rh) in excluir:
            x1, y1 = max(rx, zx), max(ry, zy)
            x2, y2 = min(rx + rw, zx + zw), min(ry + rh, zy + zh)
            if x2 > x1 and y2 > y1:
                excl_adj.append((x1 - zx, y1 - zy, x2 - x1, y2 - y1))
        excl_adj = excl_adj or None
    cols, filas_g = parse_rejilla(rejilla)
    d = diff_bgra(bgra, b"".join(filas), zw, zh, cols, filas_g, umbral,
                  min_celda, min_cambio, None, paso, excl_adj)
    d["zona"] = {"x": d["zona"]["x"] + zx, "y": d["zona"]["y"] + zy,
                 "w": zw, "h": zh}
    for z in d.get("zonas", []):
        z["x"] += zx
        z["y"] += zy
    if d.get("excluidos"):
        for e in d["excluidos"]:
            e["x"] += zx
            e["y"] += zy
    d.update({"ok": True, "slot": clave, "objetivo": obj.get("etiqueta", ""),
              "objetivo_ref": (reg.get("obj") or {}).get("etiqueta", ""),
              "ancho": w0, "alto": h0,
              "ref_edad_seg": round(time.time() - reg["t"], 1)})
    return d


def _comparar_actual(obj, slot, rejilla, umbral, min_celda, min_cambio,
                     zona=None, paso=None, excluir=None):
    """comparar() o, si hay zona, la version que solo captura esa sub-zona."""
    if zona is None:
        return comparar(obj, slot, rejilla, umbral, min_celda, min_cambio,
                        None, paso, excluir)
    clave = _slot(slot)
    reg = _leer_marca(clave)
    if reg is None:
        return {"ok": False, "error": "no hay marca '%s'; marca antes (diff?marcar=1 o la accion marcar)" % clave}
    err = _error_identidad(obj, reg, clave)
    if err is not None:
        return err
    if (obj["w"], obj["h"]) != (reg["w"], reg["h"]):
        return {"ok": False, "error": "el tamano cambio de %dx%d a %dx%d; vuelve a marcar" % (
                    reg["w"], reg["h"], obj["w"], obj["h"]),
                "ancho": obj["w"], "alto": obj["h"],
                "ancho_ref": reg["w"], "alto_ref": reg["h"]}
    return _comparar_zona(obj, reg, clave, zona, rejilla, umbral, min_celda,
                          min_cambio, paso, excluir)


# --- esperas por condicion ----------------------------------------------------

def _limites(max_ms, paso_ms):
    return (int(_num(max_ms, 3000, 20, 60000)),
            int(_num(paso_ms, 100, 20, 2000)))


def esperar_cambio(obj, slot="ref", max_ms=3000, paso_ms=100,
                   rejilla=REJILLA_DEFECTO, umbral=UMBRAL_DEFECTO,
                   min_celda=MIN_CELDA_DEFECTO, min_cambio=MIN_CAMBIO_DEFECTO,
                   zona=None, paso=None, excluir=None):
    """Espera hasta que la region cambie respecto a la marca del slot.

    Con zona: cada vuelta captura solo esa sub-zona (mucho mas barato que el
    objetivo entero). Sin zona: compara el objetivo completo.
    """
    max_ms, paso_ms = _limites(max_ms, paso_ms)
    t0 = time.time()
    r = None
    while True:
        r = _comparar_actual(obj, slot, rejilla, umbral, min_celda, min_cambio, zona, paso, excluir)
        ms = int((time.time() - t0) * 1000)
        if not r.get("ok"):
            r.update(condicion="cambio", ms=ms)
            return r
        if r.get("cambiado"):
            r.update(condicion="cambio", ms=ms)
            return r
        if ms >= max_ms:
            r.update(ok=False, condicion="cambio", ms=ms,
                     error="sin cambio suficiente en %d ms (cambio %.5f, minimo %.5f)" % (
                         max_ms, r.get("cambio", 0.0), min_cambio))
            return r
        time.sleep(min(paso_ms, max(1, max_ms - ms)) / 1000.0)


def titulo_de(hwnd):
    """Titulo actual de una ventana (cadena vacia si no existe)."""
    h = int(hwnd)
    n = _user32.GetWindowTextLengthW(h)
    if n <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(n + 1)
    _user32.GetWindowTextW(h, buf, n + 1)
    return buf.value


def esperar_titulo(hwnd, contiene="", max_ms=3000, paso_ms=100, inicial=None):
    """Espera a que el titulo de la ventana contenga 'contiene' o, si esta vacio, cambie.

    'inicial' permite pasar el titulo de antes de la accion (util para
    confirmar un cambio de titulo con hacer.py).
    """
    max_ms, paso_ms = _limites(max_ms, paso_ms)
    txt = str(contiene or "")
    inicial = titulo_de(hwnd) if inicial is None else str(inicial)
    t0 = time.time()
    while True:
        act = titulo_de(hwnd)
        cumple = (txt.lower() in act.lower()) if txt else (act != inicial)
        ms = int((time.time() - t0) * 1000)
        if cumple:
            return {"ok": True, "condicion": "titulo", "titulo": act,
                    "inicial": inicial, "contiene": txt, "ms": ms}
        if ms >= max_ms:
            return {"ok": False, "condicion": "titulo", "titulo": act,
                    "inicial": inicial, "contiene": txt, "ms": ms,
                    "error": "el titulo no %s en %d ms (actual: '%s')" % (
                        ("contiene '%s'" % txt) if txt else "cambio", max_ms, act)}
        time.sleep(min(paso_ms, max(1, max_ms - ms)) / 1000.0)


def esperar_ventana(texto="", max_ms=3000, paso_ms=100, existente=False, base=None):
    """Espera a que aparezca una ventana visible nueva (un dialogo) que contenga 'texto'.

    Con existente=True tambien vale una ventana que ya estuviera abierta y que
    contenga 'texto' (util si el dialogo pudo aparecer antes de llamar).
    'base' permite pasar la lista de hwnd de antes de la accion (la usa
    hacer.py para confirmar que aparecio un dialogo).
    """
    max_ms, paso_ms = _limites(max_ms, paso_ms)
    txt = str(texto or "").lower()
    if base is None:
        try:
            base = {v["hwnd"] for v in ventanas.listar()}
        except Exception:
            base = set()
    else:
        base = set(base)
    t0 = time.time()
    while True:
        try:
            act = ventanas.listar()
        except Exception:
            act = []
        for v in act:
            if v["hwnd"] in base and not (existente and txt):
                continue
            if txt and txt not in v["titulo"].lower() and txt not in v["app"].lower():
                continue
            return {"ok": True, "condicion": "ventana", "hwnd": v["hwnd"],
                    "titulo": v["titulo"], "app": v["app"],
                    "texto": str(texto or ""), "ms": int((time.time() - t0) * 1000)}
        ms = int((time.time() - t0) * 1000)
        if ms >= max_ms:
            return {"ok": False, "condicion": "ventana", "texto": str(texto or ""),
                    "ms": ms,
                    "error": "no aparecio %s en %d ms" % (
                        ("una ventana con '%s'" % texto) if texto else "ninguna ventana nueva",
                        max_ms)}
        time.sleep(min(paso_ms, max(1, max_ms - ms)) / 1000.0)


# --- CLI ----------------------------------------------------------------------

def _xy(txt):
    try:
        partes = [int(p) for p in str(txt).replace(" ", "").split(",")]
    except ValueError:
        raise argparse.ArgumentTypeError("debe ser x,y (enteros)")
    if len(partes) != 2:
        raise argparse.ArgumentTypeError("debe ser x,y (dos enteros)")
    return partes


def main():
    ap = argparse.ArgumentParser(description="FlowKit - sonda: pixel, diff por zona y esperas")
    ap.add_argument("--pixel", type=_xy, default=None, help="punto x,y (pantalla, o relativo con --relativo)")
    ap.add_argument("--relativo", action="store_true", help="con --pixel: x,y relativos al --objetivo")
    ap.add_argument("--radio", type=int, default=0, help="promediar un cuadrado de radio N (0..8)")
    ap.add_argument("--marcar", action="store_true", help="guardar el estado actual como marca del --slot")
    ap.add_argument("--diff", action="store_true", help="comparar el estado actual con la marca del --slot")
    ap.add_argument("--esperar-cambio", action="store_true", help="esperar a que cambie respecto a la marca")
    ap.add_argument("--esperar-titulo", action="store_true", help="esperar a que el titulo del --objetivo cumpla")
    ap.add_argument("--esperar-ventana", action="store_true", help="esperar a que aparezca una ventana nueva (--texto)")
    ap.add_argument("--objetivo", default="pantalla", help="pantalla | texto del titulo | hwnd:N | pid:N")
    ap.add_argument("--slot", default="ref", help="nombre de la marca (por defecto ref)")
    ap.add_argument("--rejilla", default="8x5", help="columnas x filas de la rejilla (por defecto 8x5)")
    ap.add_argument("--umbral", type=int, default=UMBRAL_DEFECTO, help="diferencia minima por canal RGB (0..255)")
    ap.add_argument("--min-celda", type=float, default=MIN_CELDA_DEFECTO, help="fraccion minima para listar una celda")
    ap.add_argument("--min-cambio", type=float, default=MIN_CAMBIO_DEFECTO, help="fraccion minima para considerar cambiado")
    ap.add_argument("--zona", default="", help="limitar a x,y,w,h relativos a la region capturada")
    ap.add_argument("--excluir", default="",
                    help="rectangulos x,y,w,h (separados por ;) que no se muestrean en el diff")
    ap.add_argument("--paso", type=int, default=0, help="paso de muestreo en pixeles (0 = automatico)")
    ap.add_argument("--contiene", default="", help="texto que debe contener el titulo (si falta, espera a que cambie)")
    ap.add_argument("--texto", default="", help="texto de la ventana nueva a esperar (vacio = cualquiera)")
    ap.add_argument("--existente", action="store_true",
                    help="con --esperar-ventana: vale tambien una ventana que ya este abierta")
    ap.add_argument("--ms", type=int, default=3000, help="tiempo maximo de espera en ms")
    ap.add_argument("--paso-ms", type=int, default=100, help="cada cuanto se revisa la condicion")
    args = ap.parse_args()

    global _DIR_MARCAS
    _DIR_MARCAS = os.path.join(tempfile.gettempdir(), "flowkit_marcas")
    res = {"ok": False, "error": "indica --pixel, --marcar, --diff, --esperar-cambio, --esperar-titulo o --esperar-ventana"}
    try:
        if args.pixel is not None:
            x, y = args.pixel
            if args.relativo:
                res = pixel_en(vivo._parse_obj(args.objetivo), x, y, args.radio)
            else:
                res = pixel(x, y, args.radio)
        elif args.esperar_ventana:
            res = esperar_ventana(args.texto, args.ms, args.paso_ms, args.existente)
        elif args.esperar_titulo:
            obj = vivo._parse_obj(args.objetivo)
            if obj.get("modo") != "ventana" or not obj.get("hwnd"):
                res = {"ok": False, "error": "--esperar-titulo necesita una ventana en --objetivo"}
            else:
                res = esperar_titulo(obj["hwnd"], args.contiene, args.ms, args.paso_ms)
        else:
            obj = vivo._parse_obj(args.objetivo)
            rejilla = parse_rejilla(args.rejilla)
            zona = parse_zona(args.zona) if args.zona else None
            excluir = parse_excluir(args.excluir) if args.excluir else None
            paso = args.paso if args.paso > 0 else None
            if args.marcar:
                res = marcar(obj, args.slot)
            elif args.esperar_cambio:
                res = esperar_cambio(obj, args.slot, args.ms, args.paso_ms, rejilla,
                                     args.umbral, args.min_celda, args.min_cambio, zona, paso, excluir)
            else:
                res = comparar(obj, args.slot, rejilla, args.umbral, args.min_celda,
                               args.min_cambio, zona, paso, excluir)
    except ValueError as e:
        res = {"ok": False, "error": str(e)}
    finally:
        cerrar()
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res.get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(main())
