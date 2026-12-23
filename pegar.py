"""FlowKit - enfoca una ventana, copia texto y lo pega con Ctrl+V (y Enter si se pide).

Uso:
    python flowkit/pegar.py --ventana blender "view front"
    python flowkit/pegar.py --ventana blender --archivo script.py --exec --enter
    python flowkit/pegar.py --texto "hola" --enter --sin-enfocar

Es un atajo sobre hacer.py: aqui se copia al portapapeles, se enfoca la ventana,
se mueve el cursor al area util y se pulsa Ctrl+V. Imprime el JSON de hacer.py.
Solo Windows.
"""
import argparse
import json
import sys

import hacer


def main():
    ap = argparse.ArgumentParser(description="FlowKit - pegar texto en una ventana")
    ap.add_argument("texto_pos", nargs="?", default="", metavar="texto")
    ap.add_argument("--texto", default="", help="texto a pegar")
    ap.add_argument("--ventana", default="", help="ventana a enfocar antes (texto, hwnd)")
    ap.add_argument("--archivo", default="")
    ap.add_argument("--exec", action="store_true", dest="como_exec",
                    help="con --archivo: pega exec(open(ruta).read()) en una linea")
    ap.add_argument("--enter", action="store_true", help="pulsar Enter despues de pegar")
    ap.add_argument("--esperar-ms", type=int, default=0, help="espera despues de pegar")
    ap.add_argument("--sin-enfocar", action="store_true", help="no enfocar ni mover el cursor")
    args = ap.parse_args()
    acciones = []
    if args.ventana and not args.sin_enfocar:
        acciones.append({"accion": "enfocar", "ventana": args.ventana})
        acciones.append({"accion": "mover", "ventana": args.ventana, "px": 0.45, "py": 0.33})
    if args.archivo:
        acciones.append({"accion": "pegar", "archivo": args.archivo, "exec": args.como_exec})
    else:
        acciones.append({"accion": "pegar", "texto": args.texto or args.texto_pos})
    if args.enter:
        acciones.append({"accion": "esperar", "ms": 150})
        acciones.append({"accion": "tecla", "tecla": "enter"})
    if args.esperar_ms:
        acciones.append({"accion": "esperar", "ms": args.esperar_ms})
    r = hacer.ejecutar(acciones)
    print(json.dumps(r, ensure_ascii=False))
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
