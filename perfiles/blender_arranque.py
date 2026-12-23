"""FlowKit - pre-vuelo para Blender: deja la interfaz en Layout + modo Object.

Lo ejecuta `hacer.py` (accion `ejecutar`, campo `arranque`) por la consola
Python antes del script del usuario. Hace dos cosas:

  1. Cambia al workspace "Layout" si no es el actual.
  2. Pasa a modo Object si Blender quedo en un modo de edicion/pintura.

Y escribe un JSON con el estado de la interfaz antes y despues:

    {"ok": true, "antes": {...}, "despues": {...}, "cambios": [...],
     "errores": [...]}

Cada estado: workspace, pantalla, modo, areas, activa (objeto activo),
seleccion. La ruta del JSON se pasa en la variable global RESULTADO (la pone
hacer.py en el archivo de envoltura; en consola directa se puede definir antes
de ejecutar este archivo).
"""
import json
import os

import bpy


def _ruta_resultado():
    r = globals().get("RESULTADO")
    if r:
        return r
    return os.path.join(os.environ.get("TEMP", "."), "flowkit_arranque.json")


def estado_ui():
    """Estado corto de la interfaz de Blender."""
    win = bpy.context.window
    pantalla = getattr(bpy.context, "screen", None)
    capa = getattr(bpy.context, "view_layer", None)
    act = capa.objects.active if capa is not None else None
    return {
        "workspace": win.workspace.name if win and win.workspace else "",
        "pantalla": pantalla.name if pantalla else "",
        "modo": bpy.context.mode,
        "areas": [a.type for a in pantalla.areas] if pantalla else [],
        "activa": act.name if act else None,
        "seleccion": [o.name for o in bpy.context.selected_objects],
    }


def main():
    res = {"ok": False, "antes": estado_ui(), "cambios": [], "errores": []}
    win = bpy.context.window
    # 1. workspace Layout
    if win is not None:
        ws = bpy.data.workspaces.get("Layout")
        if ws is None:
            res["errores"].append("no existe el workspace 'Layout'")
        elif win.workspace != ws:
            try:
                win.workspace = ws
                res["cambios"].append("workspace -> Layout")
            except Exception as e:
                res["errores"].append("workspace: %s" % e)
    # 2. modo Object
    try:
        if bpy.context.mode != 'OBJECT':
            win = bpy.context.window
            area = None
            pantalla = getattr(bpy.context, "screen", None)
            if pantalla is not None:
                for a in pantalla.areas:
                    if a.type == 'VIEW_3D':
                        area = a
                        break
            override = {"window": win, "screen": win.screen}
            if area is not None:
                override["area"] = area
            with bpy.context.temp_override(**override):
                bpy.ops.object.mode_set(mode='OBJECT')
            res["cambios"].append("modo -> OBJECT")
    except Exception as e:
        res["errores"].append("modo: %s" % e)
    res["despues"] = estado_ui()
    res["ok"] = True
    return res


if __name__ == "__main__":
    datos = main()
    with open(_ruta_resultado(), "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False)
