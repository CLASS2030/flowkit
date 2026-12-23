# FlowKit 0.9.0

Nucleo portable para que un agente de IA vea y controle el entorno en Windows.

La idea: la IA no depende de MCP ni de un editor concreto. El servidor local de
`iniciar.py` da cuatro cosas:

- **Vista en vivo** (`vista.html`): flujo MJPEG de la pantalla o de una ventana
  concreta, con zoom (rueda, arrastre, doble clic), selector de ventanas, boton
  para traer la ventana al frente y estadisticas (fps, tamano, KB por fotograma).
  La misma pagina vale para Blender, un navegador, un editor de imagenes o
  cualquier programa.
- **Captura PNG** (`captura.png`): la IA escribe una imagen o la hace con
  `capturar.py` y la pagina la muestra sola (casilla `captura.png` en la barra).
- **Herramientas para actuar**: lista ventanas, captura sin computer use
  (recorte, escala, espera activa, lote de 6 vistas en una tira), rafagas en
  una sola imagen, pegar texto o scripts en el programa activo, cola de
  acciones con verificacion de efecto (`confirmar` / `sin_efecto`, 0.7.0) y
  orden compuesta `ejecutar` con pre-vuelo de Blender.
- **Sonda JSON** (`sonda.py`, nuevo en 0.6.0): color de un pixel, comparacion
  por celdas entre dos estados (diff) y esperas por condicion (que cambie una
  zona, que cambie el titulo de una ventana o que aparezca una ventana nueva)
  sin capturar imagenes.

## Version

- La version vive en `flowkit/VERSION` (una linea, por ejemplo `0.6.0`).
- Se usa numeracion `MAYOR.MENOR.PARCHE` (semver):
  - PARCHE: arreglo sin cambio de uso.
  - MENOR: nueva herramienta o funcion compatible.
  - MAYOR: cambio que rompe el uso anterior (por ejemplo renombrar rutas o
    endpoints).
- `iniciar.py` lee `VERSION` y la imprime al arrancar. `--version` la muestra.
- La pagina en vivo muestra nombre y version en la cabecera (`/flowkit/version`).
- Al subir la version, anota el cambio en `CAMBIOS.md`.

## Instalar en un proyecto

1. Copia esta carpeta `flowkit/` dentro del proyecto:
   ```
   MiProyecto/
     flowkit/
       VERSION
       iniciar.py
       vista.html
       vivo.py
       gdi.py
       sonda.py
       ventanas.py
       capturar.py
       entrada.py
       estado.py
       hacer.py
       pegar.py
       portapapeles.py
       perfiles/blender.json
       perfiles/blender_util.py
       perfiles/blender_arranque.py
       config.json
       README.md
       PARA_IA.md
       IDEAS.md
       CAMBIOS.md
       experimentos/
   ```
2. Arranca el servidor (deja la terminal en segundo plano):
   ```
   python flowkit/iniciar.py
   ```
   Imprime:
   ```
   FLOWKIT_VERSION FlowKit 0.9.0
   FLOWKIT_URL http://127.0.0.1:<puerto>/flowkit/vista.html
   FLOWKIT_CAPTURA <ruta>/flowkit/captura.png
   FLOWKIT_RAIZ <carpeta del proyecto>
   ```
3. Abre esa URL en el panel de navegador del editor (o con `--abrir`).
   La pagina muestra la vista en vivo. Si `vivo_ventana` coincide con una
   ventana abierta la elige sola; si no, muestra la pantalla completa.
4. Opcional: escribe una imagen en `flowkit/captura.png` y activa la casilla
   `captura.png` de la barra para ver esa imagen (se refresca sola).

Parametros utiles de la URL de `vista.html`:
```
?modo=ventana&hwnd=123456    fijar una ventana
?titulo=Blender              primera ventana cuyo titulo o app contenga el texto
?frente=1                    traer la ventana al frente al iniciar el flujo
?png=1                       abrir directamente en modo captura.png
```

## Configuracion (`config.json`)

- `nombre` / `titulo`: nombre visible (FlowKit).
- `imagen`: nombre del archivo que se muestra en modo captura (relativo a `flowkit/`).
- `refresco_ms`: cada cuanto la pagina pregunta si la captura PNG cambio.
  El registro de peticiones del servidor esta apagado por defecto (`--log` lo activa).
- `puerto`: puerto preferido; si esta ocupado se usa el siguiente libre.
- `flujo_fps`: cuadros por segundo del flujo en vivo (1 a 30; por defecto 10).
- `flujo_calidad`: calidad JPEG del flujo (20 a 95; por defecto 68).
- `vivo_ventana`: texto de la ventana que la vista elige sola al abrir (por
  ejemplo `"Blender"`). Vacio = pantalla completa.

## Endpoints

- `/flowkit/vista.html`: pagina en vivo (MJPEG o captura.png).
- `/flowkit/stream`: flujo MJPEG. Parametros: `modo=pantalla|ventana`, `hwnd=N`,
  `titulo=Texto`, `fps=1..30`, `calidad=20..95`, `frente=1` (trae la ventana al
  frente antes de empezar).
- `/flowkit/fotograma.jpg`: un fotograma JPEG (mismos parametros). Cabeceras
  `X-Target-X/Y/W/H` y `X-Time` con la region capturada.
- `/flowkit/rafaga`: N fotogramas en una sola hoja de contacto JPEG con la hora
  de cada uno. Parametros: `n=1..12` (6), `ms=0..2000` (200), `ancho=120..900`
  (440), `cols=1..4` (3), mas los de objetivo (`modo`, `hwnd`, `titulo`,
  `frente=1`). Cabeceras `X-Frames` y `X-Gap-Ms`.
- `/flowkit/pixel`: color RGB en un punto, sin imagen. `x,y` (pantalla) o
  `rx,ry` relativos a la ventana (`titulo=` / `hwnd=` / `modo=ventana`), `radio=0..8`
  para promediar un cuadrado. Devuelve `rgb`, `hex`, y con `rx,ry` tambien
  `objetivo`, `ancho_obj`, `alto_obj`.
- `/flowkit/diff`: guarda o compara una marca en memoria (hasta 3 slots).
  `diff?marcar=1&slot=ref&titulo=Blender` guarda; `diff?slot=ref&titulo=Blender`
  compara y devuelve `cambio` (fraccion 0..1 de puntos muestreados que
  cambiaron), `cambiado`, `zonas_cambiadas` y `zonas` (celdas de la rejilla con
  `c,f,x,y,w,h,cambio,max`). Parametros: `rejilla=CxF` (8x5, max 16x12),
  `umbral=24` (diferencia por canal RGB), `min_celda=0.01`, `min_cambio=0.0005`,
  `zona=x,y,w,h` (relativa a la region capturada; fuera del objetivo da error
  400 con el tamano real), `excluir=x,y,w,h;x,y,w,h` (rectangulos que no se
  muestrean: barras, avisos, relojes), `paso=N` (0 = automatico, hasta ~60k
  muestras).
- `/flowkit/esperar`: espera por condicion y devuelve JSON con `ok` y `ms`.
  - `tipo=cambio&slot=ref&ms=3000&paso_ms=100` (+ `rejilla`, `umbral`,
    `min_celda`, `min_cambio`, `zona`, `excluir`, `paso`, objetivo): espera a
    que cambie la region respecto a la marca.
  - `tipo=titulo&titulo=Blender&contiene=File View&ms=3000` (o `hwnd=N`):
    espera a que el titulo contenga el texto; sin `contiene` espera a que
    cambie.
  - `tipo=ventana&texto=File View&ms=3000` (opcional `existente=1`): espera a
    que aparezca una ventana visible nueva (un dialogo) que contenga el texto.
  Si vence el tiempo devuelve `ok: false` y `error`.
- `/flowkit/ventanas`: JSON con las ventanas visibles (indice, hwnd, app,
  titulo, x, y, ancho, alto).
- `/flowkit/frente?titulo=Blender` (o `&hwnd=N`): trae la ventana al frente y
  devuelve `{"ok": true|false, "titulo": ...}`.
- `/flowkit/stats`: JSON con `fps`, `fpsObjetivo`, `frames`, `bytes`, `ancho`,
  `alto`, `streaming`, `modo`, `hwnd`, `uptimeSeg`.
- `/flowkit/estado`: JSON con `nombre`, `version`, `existe`, `mtime`, `bytes`
  (de la captura PNG).
- `/flowkit/version`: JSON con `nombre` y `version`.

## Herramientas

- `vivo.py` (nuevo en 0.5.0): motor de la vista en vivo, `ctypes` puro + GDI/GDI+
  (sin dependencias). Se puede usar suelto:
  ```
  python flowkit/vivo.py --foto salida.jpg                      # pantalla
  python flowkit/vivo.py --foto salida.jpg --objetivo Blender --frente
  python flowkit/vivo.py --rafaga salida.jpg --n 6 --ms 200 --cols 3
  python flowkit/vivo.py --frente Blender                       # solo traer al frente
  ```
  `--objetivo` acepta `pantalla`, texto del titulo, `hwnd:N` o `pid:N`.
- `sonda.py` (nuevo en 0.6.0): pixel, diff por celdas y esperas por condicion
  en JSON, sin dependencias. Sirve por CLI, por HTTP (endpoints de arriba) y
  desde `hacer.py`:
  ```
  python flowkit/sonda.py --pixel 800,450                      # pantalla
  python flowkit/sonda.py --pixel 400,300 --relativo --objetivo Blender
  python flowkit/sonda.py --marcar --slot vista --objetivo Blender
  python flowkit/sonda.py --diff --slot vista --objetivo Blender --rejilla 8x5
  python flowkit/sonda.py --esperar-cambio --slot vista --objetivo Blender --ms 3000
  python flowkit/sonda.py --esperar-titulo --objetivo Blender --contiene "File View"
  python flowkit/sonda.py --esperar-ventana --texto "File View" --ms 3000
  ```
  En la CLI las marcas se respaldan en `%TEMP%/flowkit_marcas` (hasta 3 slots)
  para poder marcar en una llamada y comparar/esperar en otra; el servidor y
  `hacer.py` las guardan solo en memoria.
- `portapapeles.py`: pegar texto en otro programa (por ejemplo la consola de
  Python de Blender):
  ```
  python flowkit/portapapeles.py "View Front"
  python flowkit/portapapeles.py --archivo script.py --exec
  python flowkit/portapapeles.py --leer
  ```
  Luego Ctrl+V en la ventana. `--exec` copia `exec(open(ruta).read())` en una
  sola linea para pegar un script en la consola de Blender.
- `ventanas.py`: lista las ventanas visibles con ID (1 = la mas al frente).
  Omite las minimizadas; `--todas` las incluye.
- `capturar.py` (Windows, sin computer use):
  ```
  python flowkit/capturar.py                       # pantalla completa
  python flowkit/capturar.py --indice 3            # ventana 3 de la lista
  python flowkit/capturar.py --ventana Blender     # texto en titulo o app
  python flowkit/capturar.py --pid 1488            # primera ventana del proceso
  python flowkit/capturar.py --hwnd 328644         # handle exacto
  ```
  Primero captura el contenido real de la ventana con PrintWindow (funciona
  aunque este tapada). Si eso falla, la trae al frente y copia de pantalla. Con
  `--frente` fuerza a traerla al frente antes de capturar (restaura si esta
  minimizada y salta el bloqueo de primer plano de Windows). `--destino RUTA`
  cambia el archivo de salida.
  Opciones para gastar menos turnos y tokens:
  ```
  python flowkit/capturar.py --ventana Blender --recorte 60,120,700,700  # zona
  python flowkit/capturar.py --ventana Blender --escala 0.5             # mitad
  python flowkit/capturar.py --ventana Blender --esperar 3000           # espera activa
  python flowkit/capturar.py --ventana Blender --lote ejes              # 6 vistas
  ```
  - `--recorte x,y,w,h`: captura solo esa zona de la ventana.
  - `--escala 0.5`: reduce la imagen con promedio por caja (0.05 a 1.0).
  - `--esperar MS`: captura en bucle hasta que la imagen deje de cambiar
    (maximo MS). Evita fotos a mitad de una animacion o transicion.
  - `--lote ejes`: lote de vistas de Blender. Enfoca la ventana, mueve el cursor
    al centro del area 3D, pulsa Numpad 1/3/7 (con Ctrl para las opuestas; si una
    vista queda repetida avisa `LOTE_AVISO ... repetida`), espera
    con `--esperar` (por defecto 3000 ms) y guarda una imagen por vista en
    `flowkit/vistas/`: `frente.png`, `atras.png`, `derecha.png`, `izquierda.png`,
    `arriba.png`, `abajo.png`. Ademas arma la tira `ejes.jpg` con las 6 vistas
    etiquetadas en una sola imagen (menos bytes y una sola lectura).
    `--carpeta RUTA` cambia el destino. Acepta `--recorte` y `--escala` para
    todas las vistas (la tira usa las mismas imagenes recortadas/escaladas).
    Opciones de la tira: `--tira RUTA` (por defecto `CARPETA/ejes.jpg`),
    `--tira-ancho N` (440; 120 a 900), `--tira-cols N` (3; 1 a 4) y `--sin-tira`.
  Detalle: los IDs de `--indice` siguen el orden actual y cambian si cambian las
  ventanas; para scripts usa `--pid`, `--ventana` o `--hwnd`.
- `entrada.py`: teclado (SendInput), foco de ventana y cursor con ctypes puro.
  Acepta nombres de tecla (`numpad1`, `enter`, `f3`, `v`, ...). `enfocar(hwnd)`
  trae la ventana al frente de forma fiable (aunque este minimizada).
- `estado.py`: estado del entorno en JSON (ventana activa, otras ventanas del
  proceso activo, cursor y resumen del portapapeles; el texto se oculta por
  defecto y solo se muestra con `--clip`):
  ```
  python flowkit/estado.py
  ```
- `hacer.py`: cola de acciones en un solo proceso. Enfoca, mueve el cursor,
  pulsa teclas, ejecuta atajos del perfil, copia/pega, espera, captura y ejecuta
  un `script` en la consola del programa esperando su JSON de resultado.
  ```
  python flowkit/hacer.py --atajo vista_frente --ventana blender
  python flowkit/hacer.py --plan plan.json
  python flowkit/hacer.py --acciones '[{"accion":"enfocar","ventana":"blender"}]'
  ```
  Devuelve una linea JSON con `ok`, `hechas`, `total`, `resultado`,
  `resultados` (el dato de cada accion, en orden), `script`, `estado`,
  `ventana` (hwnd, titulo, x, y, ancho, alto), `alertas` (ventana nueva =
  dialogo, foco cambiado), `confirmaciones`, `sin_efecto` y `error`. Si un
  `script` lanza una excepcion, el JSON trae `_fk_error` y el `traceback` en
  `script` y el plan falla con ese error (sin esperar al timeout).
  Acciones de mouse: `arrastrar` (boton central = orbitar), `rueda` (zoom
  cerca/lejos) y `clic`. `esperar_estable` espera a que la ventana deje de
  cambiar sin escribir imagen.
  Acciones de sonda (nuevas en 0.6.0): `pixel` (`x,y` o `rx,ry` + `radio`),
  `marcar` (`slot`), `diff` (`slot`, `rejilla`, `umbral`, `min_celda`,
  `min_cambio`, `zona`, `paso`) y `esperar_condicion` (`tipo`: `cambio` con
  `slot` y `marcar: true` opcional, `titulo` con `contiene`, o `ventana` con
  `texto` y `existente`; `ms`, `paso_ms`; `opcional: true` para no fallar el
  plan si vence). Por defecto usan la ventana enfocada del plan; `"ventana":
  "pantalla"` usa la pantalla completa. Ejemplo:
  ```json
  {"perfil": "blender", "acciones": [
    {"accion": "enfocar", "ventana": "blender"},
    {"accion": "mover", "x": 720, "y": 300},
    {"accion": "marcar", "slot": "vista"},
    {"accion": "tecla", "tecla": "numpad1"},
    {"accion": "esperar_condicion", "tipo": "cambio", "slot": "vista",
     "rejilla": "8x5", "ms": 3000, "paso_ms": 80},
    {"accion": "diff", "slot": "vista", "rejilla": "8x5"},
    {"accion": "pixel", "rx": 650, "ry": 450}
  ]}
  ```
  Confirmar el efecto de una accion (0.7.0): cualquier accion acepta
  `"confirmar": {...}` (o `true`). Antes de ejecutarla se guarda el estado de
  la ventana/titulo/ventanas y despues la sonda espera el efecto (`tipo`:
  `cambio` con `slot`, `rejilla`, `zona`, `excluir`; `titulo` con `contiene`;
  `ventana`/`dialogo` con `texto`). Si no se ve, reintenta (`reintento`, 1 por
  defecto) y el plan falla con `sin_efecto` (paso, intentos, estado, ventana y
  captura de diagnostico). Ejemplo: `{"accion": "tecla", "tecla": "numpad1",
  "confirmar": {"tipo": "cambio", "ms": 2000}}`.
  Orden compuesta `ejecutar`: enfoca, abre consola, corre el pre-vuelo del
  perfil (deja Blender en Layout + modo Object; `"arranque": false` lo salta),
  corre el script, espera su JSON, vuelve a 3D, encuadra y hace las capturas
  pedidas. Sus esperas internas son observables por cambio de ventana
  (devuelve `resultado.pre` y `resultado.esperas`):
  ```json
  {"perfil": "blender", "acciones": [{"accion": "ejecutar", "ventana": "blender",
    "archivo": "verificar.py", "resultado": "verificar.json",
    "capturas": [{"vista": "frente", "escala": 0.75}, {"vista": "34"}]}]}
  ```
- `pegar.py`: enfoca una ventana, copia texto o archivo, pega con Ctrl+V y
  opcionalmente pulsa Enter:
  ```
  python flowkit/pegar.py --ventana blender "hola" --enter
  python flowkit/pegar.py --ventana blender --archivo script.py --exec --enter
  ```
- `perfiles/blender.json`: atajos verificados de Blender (`vista_frente` ...
  `vista_abajo`, `vista_34` = vista 3/4 fija sin arrastre, `encuadrar` con
  `confirmar`, `consola`, `volver_3d`), claves de arranque y notas utiles.
- `perfiles/blender_arranque.py`: pre-vuelo que corre `ejecutar` al empezar:
  lee workspace/modo/areas/seleccion, deja Layout + Object si hace falta y
  escribe `{antes, despues, cambios, errores}`.
- `perfiles/blender_util.py`: utilidades para scripts que corren dentro de
  Blender: `lim` (caja de la malla), `separacion` (negativa = contacto),
  `contacto`, `guardar` (JSON de resultado), `mostrar_materiales` (color en
  modo solido), `estado` (0.8.0: version, workspace, modo, piezas, triangulos
  y materiales), `interior` (0.8.0: si una pieza queda dentro de otra sin
  cruzar su superficie, en mm) y `verificar` (0.8.0: mallas sanas por pieza).
  Incluye `view_layer.update()`, necesario para medir piezas recien creadas.
  Ojo: si Blender ya tenia el modulo importado, recargalo con
  `importlib.reload(blender_util)` para ver las funciones nuevas.

## Recursos

- Captura PNG (`capturar.py`): `ctypes` + GDI directo en el mismo proceso
  Python, sin PowerShell ni dependencias. Unos 0.4 s por captura.
- Vista en vivo (`vivo.py`): BitBlt + JPEG con GDI+ en el mismo proceso. Unos
  35 ms por fotograma de 1600x900 (~10 fps con ~3x de margen), 60 a 110 KB por
  fotograma con calidad 68. La rafaga y la tira de ejes usan el compositor
  `HojaContacto` (GDI): la tira de 6 vistas tarda ~100 ms y ocupa ~100 KB en vez
  de ~1 MB de los 6 PNG.
- Sonda (`sonda.py`): pixel 16 ms; diff por celdas (8x5 sobre 1600x900 = 57,600
  muestras) 36 a 64 ms; las esperas revisan cada `paso_ms` (por defecto 100 ms)
  y detectan el cambio en ~0.1 s. Todo devuelve JSON, sin imagen.
- Auditoria (`blender_util.auditar` / accion `auditar`): barrido atomico de
  contactos/uniones (apoyo, fraccion dentro, centros X/Y, zmin de grupo,
  interior, rotacion, mallas) que devuelve SOLO anomalias. Verificacion final
  recomendada: barrido numerico -> camara/recorte solo en lo marcado -> corregir
  -> re-auditar (barato en tokens, evita revision lineal ciega).
- Modulo opcional `auditoria.py` (no integrado): auditoria por manifiesto JSON
  (relaciones declaradas) con niveles `fallo/debil/aviso`, deteccion de piezas
  faltantes y sugerencia de encuadre por anomalia. Manifiesto v2: modelo/ejes,
  piezas con rol, landmarks (punto/empty) y relaciones de contacto+pose. Se
  ejecuta como script en Blender.
- Servidor: un solo proceso, ~25 a 40 MB de memoria, escucha solo en 127.0.0.1.
  Cada conexion de flujo usa un hilo; los recursos GDI se liberan al terminar
  cada peticion o flujo.
- Vista en vivo: la pagina pide el flujo MJPEG (`/flowkit/stream`) y consulta
  `/flowkit/stats` cada 1.5 s. Si la pestana queda oculta el flujo se corta y
  el servidor deja de capturar (0 MB y ~0 % de CPU de codificacion); al volver
  se reanuda conservando el zoom. El boton "pausa" hace lo mismo a mano con la
  pestana visible. El registro de peticiones esta apagado por
  defecto (`--log` lo activa). Para la IA conviene usar fotogramas y rafagas
  bajo demanda en vez de dejar un flujo abierto.
- Servidor: las rutas de API solo aceptan peticiones sin Origin/Referer o de
  127.0.0.1/localhost (una pagina externa recibe 403); `/esperar` admite
  maximo 4 esperas concurrentes (el resto, 429). Opcional: con `"token"` en
  `config.json` las rutas de API exigen tambien `?token=` o la cabecera
  `X-FlowKit-Token` (la vista reenvia el token de su propia URL).

## Que hace y que no

- Hace: servir el proyecto en 127.0.0.1, mostrar la pantalla o una ventana en
  vivo (MJPEG con zoom) o una captura PNG, traer ventanas al frente, listar
  ventanas, capturar (foto, recorte, escala, espera activa, lote con tira,
  rafaga), sondear pixel/diff y esperar por condicion sin imagen, auditar
  contactos/uniones en Blender (JSON de anomalias) y pegar texto al portapapeles.
- No hace: analizar imagenes (eso lo usan los scripts de vision de cada
  proyecto), ni un puente de comandos generico hacia cada programa (la accion
  `script` de `hacer.py` usa la consola del programa, que hoy esta verificada
  solo en Blender). Solo Windows.

## Margen de mejoras

Ver `IDEAS.md` para el cuello de botella actual y las ideas ordenadas.
Ver `experimentos/EXPERIMENTOS_<version>.md` (por ejemplo
`experimentos/EXPERIMENTOS_0.8.0_E6.md`) para el cronometro y la capacidad medida de
cada version. Todos los registros de pruebas van en la carpeta `experimentos/`.
