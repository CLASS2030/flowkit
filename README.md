# FlowKit

**Version 0.10.3** · Solo Windows · Python 3 (sin dependencias)

> **Proyecto incompleto y en pausa.** El desarrollo se detuvo en la versión
> 0.10.3. Sirve como base funcional, pero faltan funciones y pruebas.

FlowKit es una caja de herramientas local que permite a un agente de IA **ver y
controlar el programa que esta abierto en el escritorio** (Blender, un editor de
imagenes, un navegador...). No depende de MCP ni de un editor concreto:
funciona con cualquier ventana de Windows.

## Como funciona

Un servidor local (`iniciar.py`) escucha solo en `127.0.0.1` y ofrece:

- **Vista en vivo** (`vista.html`): flujo MJPEG de la pantalla o de una ventana
  concreta, con zoom, selector de ventanas y estadisticas.
- **Captura PNG** (`captura.png`): una imagen que la IA escribe o genera con
  `capturar.py` y la pagina muestra sola.
- **Sonda JSON** (`sonda.py`): color de un pixel, comparacion por celdas entre
  dos estados (diff) y esperas por condicion (que cambie una zona, que cambie un
  titulo, que aparezca un dialogo) sin capturar imagenes.
- **Herramientas para actuar**: listar ventanas, traer una ventana al frente,
  capturar (recorte, escala, espera activa, rafaga en una imagen, lote de 6
  vistas en una tira), y una cola de acciones (`hacer.py`) que enfoca, mueve el
  cursor, pulsa teclas, pega texto o lanza un script en la consola del programa
  y verifica que la accion tuvo efecto.

Todo usa `ctypes` + GDI/GDI+ de Windows: no hay paquetes externos.

## Inicio rapido

1. Copia la carpeta `flowkit/` dentro de tu proyecto.
2. Arranca el servidor:
   ```
   python flowkit/iniciar.py
   ```
   Imprime `FLOWKIT_URL http://127.0.0.1:<puerto>/flowkit/vista.html`.
3. Abre esa URL en el navegador (o usa `--abrir`). Si `vivo_ventana` en
   `config.json` coincide con una ventana abierta, la elige sola.
4. Para actuar:
   ```
   python flowkit/hacer.py --atajo vista_frente --ventana blender
   python flowkit/capturar.py --ventana Blender --lote ejes
   python flowkit/sonda.py --pixel 800,450
   ```

## Herramientas

| Archivo | Para que sirve |
| --- | --- |
| `iniciar.py` | Servidor local: vista en vivo, captura y endpoints JSON. |
| `vista.html` | Pagina de la vista en vivo (MJPEG con zoom) o de la captura PNG. |
| `vivo.py` | Motor de la vista en vivo y de las rafagas (ctypes + GDI/GDI+). |
| `capturar.py` | Captura de pantalla o de una ventana, con recorte, escala, espera y lote de 6 vistas. |
| `sonda.py` | Medir sin imagen: pixel, diff por celdas y esperas por condicion. |
| `hacer.py` | Cola de acciones con verificacion de efecto (`confirmar`) y orden compuesta `ejecutar`. |
| `entrada.py` | Teclado, cursor y foco de ventana (SendInput). |
| `pegar.py` / `portapapeles.py` | Pegar texto o scripts en el programa activo. |
| `estado.py` / `ventanas.py` | Estado del entorno y lista de ventanas visibles, en JSON. |
| `perfiles/` | Atajos y utilidades de Blender (`blender_util.py` mide contactos, mallas e interiores). |
| `auditoria.py` | Auditoria opcional de un modelo de Blender contra un manifiesto JSON. |
| `gdi.py`, `config.json`, `VERSION` | Helpers GDI, configuracion y version. |

## Que hace y que no

- **Hace**: mostrar la pantalla o una ventana, traer ventanas al frente,
  capturar, medir cambios y colores, actuar con teclado/mouse/portapapeles,
  lanzar scripts en Blender y auditar contactos de un modelo.
- **No hace**: analizar imagenes (eso lo hacen los scripts de cada proyecto),
  ni dar un puente generico a cualquier programa (el script por consola esta
  probado solo en Blender). Solo funciona en Windows.

## Documentacion

- [`MANUAL.md`](MANUAL.md): manual completo (parametros, endpoints y opciones).
- [`PARA_IA.md`](PARA_IA.md): guia de uso para el agente de IA.
- [`CAMBIOS.md`](CAMBIOS.md): historial de versiones.
- [`IDEAS.md`](IDEAS.md): limites conocidos y mejoras pendientes.
