# Guia para la IA - FlowKit 0.10.3

Usa este protocolo cuando necesites ver o controlar el programa activo (Blender,
un editor, etc.).

1. **Arranca el servidor** si no esta corriendo:
   ```
   python flowkit/iniciar.py
   ```
   Guarda la URL que imprime (`FLOWKIT_URL .../flowkit/vista.html`).
2. **Abre la URL** en el navegador del editor. La pagina muestra la vista en
   vivo de la pantalla o de una ventana (flujo MJPEG) con zoom; la casilla
   `captura.png` vuelve al modo de captura PNG.
3. **Mira el estado barato** antes de pedir imagen:
   ```
   python flowkit/estado.py
   ```
   Una linea JSON: ventana activa, dialogos del proceso (`mismo_proceso`),
   cursor y resumen del portapapeles (`vacio`, `caracteres`, `oculto`). El
   texto no se imprime por defecto; `python flowkit/estado.py --clip` lo muestra.
4. **Actua en bloque** con `hacer.py`. La orden mas corta es la compuesta
   `ejecutar`: enfoca, abre consola, corre el pre-vuelo de Blender
   (`perfiles/blender_arranque.py`: deja Layout + Object y devuelve el estado
   de la interfaz), corre el script, espera su JSON, vuelve a 3D, encuadra y
   captura:
   ```json
   {"perfil": "blender", "acciones": [
     {"accion": "ejecutar", "ventana": "blender",
      "archivo": "verificar.py", "resultado": "verificar.json",
      "capturas": [{"vista": "frente", "escala": 0.75},
                    {"vista": "34", "escala": 0.75}]}]}
   ```
   Guarda el plan en un `.json` y corre `python flowkit/hacer.py --plan plan.json`.
   Salida: una linea JSON con `ok`, `hechas`, `total`, `resultado`, `script`,
   `estado`, `ventana`, `alertas`, `confirmaciones`, `sin_efecto`, `error`.
   `resultado` de `ejecutar` trae `script`, `capturas` (cada una con `ventana`:
   tamano y posicion), `pre` (estado de la interfaz antes/despues) y `esperas`
   (cada espera con `verificado` y `ms`). Si hay `alertas`, miralas antes de
   seguir. `"arranque": false` salta el pre-vuelo; `"vista": "34"` usa el
   atajo `vista_34` (3/4 fija).
5. **Verifica**: mira el `script` (datos exactos) y, antes de pedir una imagen,
   usa la sonda (abajo) si solo necesitas saber si algo cambio o que color hay.
   Lee las capturas cuando necesites ver la forma.

## Confirmar el efecto de cada accion (`confirmar`, 0.7.0)

Cualquier accion de `hacer.py` acepta `"confirmar": {...}` (o `true`). Antes
se marca la ventana; despues la sonda espera a ver el efecto. Si no lo ve,
reintenta una vez y el plan se detiene con `sin_efecto` (captura, estado,
ventana e intentos incluidos):

```json
{"accion": "tecla", "tecla": "enter",
 "confirmar": {"tipo": "cambio", "ms": 2000}}
{"accion": "texto", "texto": "halo infinite",
 "confirmar": {"tipo": "titulo", "contiene": "halo infinite", "ms": 3000}}
{"accion": "clic", "ventana": "blender", "px": 0.5, "py": 0.5,
 "confirmar": {"tipo": "ventana", "texto": "File", "ms": 2000}}
```

- `tipo`: `cambio` (por defecto; acepta `slot`, `rejilla`, `umbral`,
  `min_cambio`, `zona`, `excluir`), `titulo` (`contiene`; vacio = que cambie)
  o `ventana`/`dialogo` (`texto`; vale tambien una que ya exista: `existente`).
- `ms` (2000), `paso_ms` (80), `reintento` (1), `ventana` (por defecto la del
  plan), `captura` (ruta de la captura de fallo; por defecto
  `%TEMP%/flowkit_sin_efecto.png`).
- Si el plan falla, revisa `sin_efecto`: `paso`, `tipo`, `intentos`, `error`,
  `estado`, `ventana` y `captura`. No repitas a ciegas: mira la captura o el
  estado y corrige la causa (foco, dialogo, cursor, campo equivocado).

## Ver de lejos y de cerca (acciones de mouse en hacer.py)

- `{"accion":"rueda","ventana":"blender","pasos":4}`: zoom in en el area 3D.
  Pasos negativos = zoom out (de lejos).
- `{"accion":"arrastrar","ventana":"blender","boton":"central","de":[0.4,0.4],"a":[0.55,0.45]}`:
  orbita la vista. `de` y `a` son fracciones de la ventana (0..1).
- `{"accion":"clic","ventana":"blender","px":0.5,"py":0.4,"boton":"izq"}`:
  clic por fraccion de ventana.
- `{"accion":"esperar_estable","ventana":"blender","ms":3000}`: espera a que la
  ventana deje de cambiar sin escribir imagen.
- Despues de mover la vista: `{"accion":"capturar","ventana":"blender","escala":0.75,"esperar_ms":2500}`.
- `{"accion":"vista","ventana":"blender","azimut":90,"elevacion":45,"rueda":2}`:
  pone el viewport en ese angulo (0/0 = frente) con pasos de orbita de 15
  grados desde el frente y zoom por rueda. `"encuadrar": true` hace Frame
  All antes. Es reproducible plan tras plan, sin arrastrar a ciegas.
- `{"accion":"capturar_plan","ventana":"blender","tomas":[...]}`: ejecuta tus
  tomas en tu orden (cada una: `vista {azimut,elevacion,rueda}` o `atajo`,
  `recorte`, `escala`, `forma` rect|circulo|elipse) y arma la hoja de contacto
  en ese orden con tus etiquetas. Util para inspeccionar contactos de cerca:
  recorte a escala 1 sobre la zona, no la vista general.
- `{"accion":"auditar","ventana":"blender","apoyos":[["pieza","soporte"]], "uniones":[["pieza","contenedor"]], "centros":[["a","b"]], "grupos_altura":[["n1","n2"]], "interiores":[["cont","pieza"]], "rotaciones":["n"]}`:
  barrido atomico de deteccion en Blender. Devuelve SOLO anomalias en JSON
  compacto (sin imagen). Usalo como verificacion final: una pasada barata; la
  camara se acerca solo a lo que marque.

## Verificacion final atomica (recomendada)

Para no gastar tokens ni caer en revision lineal:
1. **Barrido numerico primero**: `auditar` con la lista de contactos/uniones del
   modelo (la que declaraste al construir). Si devuelve `ok:true` y sin
   anomalias, no hace falta captura de inspeccion.
2. **Camara solo sobre lo marcado**: por cada anomalia, `vista`/`capturar_plan`
   con recorte a escala 1 centrado en ese punto (misma toma antes/despues).
3. **Corregir y re-auditar**: aplica el ajuste medido, repite el mismo chequeo.
   No confies en `verificar` de mallas para forma/posicion/contacto: mide.
- Atajo de inspeccion: para contactos (piezas apoyadas, bordes que se cruzan)
  usa `apoyo(pieza, soporte)` de `blender_util` dentro de un script:
  mide hueco/penetracion de la base contra la superficie real del soporte.
  Comparar solo entre piezas iguales puede ocultar un defecto comun a todas
  (leccion de las galletas de E11/E12): mide tambien contra el soporte.

## Verificar geometria desde dentro de Blender (`perfiles/blender_util.py`)

En un script que se ejecuta con `ejecutar` o `script`:

```python
import sys
sys.path.insert(0, r"C:\ruta\al\proyecto\flowkit\perfiles")
from blender_util import lim, separacion, contacto, guardar, mostrar_materiales

mostrar_materiales()                       # color de materiales en modo solido
caja = lim("Taza_A_Cuerpo")                # min, max, tam en el mundo
gap = separacion("Taza_A_Asa", "Taza_A_Cuerpo", "x")   # negativa = contacto
guardar(r"C:\ruta\al\resultado.json", {"caja": caja, "gap": gap})
```

Regla: una pieza recien creada no tiene `matrix_world` valida hasta que se
actualiza el grafo de escena. `lim()` y `separacion()` ya lo hacen
(`view_layer.update()`). Si mides a mano, llamalo tu; si no, falso negativo.

Calidad del modelo (0.8.0):

```python
import importlib
import blender_util
importlib.reload(blender_util)          # si Blender ya tenia el modulo de antes

estado = blender_util.estado()         # version, workspace, modo, areas, piezas, triangulos
revisa = blender_util.verificar()      # mallas: sueltos, huecos, normales, materiales
chequeo = blender_util.interior("Taza_Cuerpo", "Taza_Cafe")   # dentro de la taza sin cruzar la pared
```

- `verificar(nombres=None)`: por pieza da `ok`, `problemas`, `cerrada`,
  `volumen`, `vertices_sueltos`, `aristas_sueltas`, `huecos`, `no_manifold`,
  `normales_inconsistentes`, `invertida`, `suaves`, `materiales`, `sin_material`
  y `modificadores`. Una malla abierta a proposito (un plano) da `huecos` > 0.
- `interior(contenedor, pieza, tolerancia=0.0005)`: `dentro` (fraccion de
  vertices dentro del solido), `cruce_vertices`, `cruce_max` (m) y `ok`.
  Una pieza en el hueco de la taza da `dentro` ~0 y `cruce_max` ~0. Un
  cilindro que atraviesa la pared da `cruce_max` grande. Un contacto
  intencional de 1 mm da `ok` false con la tolerancia por defecto: sube
  `tolerancia` si lo permitiste. Medido en E5: el cafe se mete 0.71 mm en la
  pared interior de la taza.
- `estado()` sirve para guardar en el JSON del script el estado real tras la
  accion (workspace, modo, areas, activa, piezas, triangulos, materiales).
- `verificar()` e `interior()` no miran la imagen: usalos antes de capturar.

## Ver en vivo y en rafaga (0.5.0)

Servidor arriba (`iniciar.py`), puerto `FLOWKIT_URL`:

- Flujo MJPEG para el ojo o para incrustar en una pagina:
  `/flowkit/stream?modo=ventana&hwnd=N&fps=10&calidad=68&frente=1`
  (o `modo=pantalla`, o `titulo=Blender` en vez de `hwnd`).
- Un fotograma JPEG suelto: `/flowkit/fotograma.jpg?...` con cabeceras
  `X-Target-X/Y/W/H` y `X-Time`.
- **Rafaga en una sola imagen** (sirve para ver el efecto de unas teclas):
  `/flowkit/rafaga?n=6&ms=200&ancho=440&cols=3&ventana...` devuelve una hoja
  de contacto JPEG con 6 fotogramas y la hora de cada uno. Se puede lanzar
  justo antes de mandar teclas con `hacer.py` o computer use.
- Traer una ventana al frente bajo demanda: `/flowkit/frente?titulo=Blender`
  devuelve `{"ok": true}`; `vivo.py --frente Blender` hace lo mismo desde
  consola. `capturar.py --frente` y `hacer.py` ya lo usan al enfocar.
- Ventanas para el selector: `/flowkit/ventanas` (JSON).
- Estado del flujo: `/flowkit/stats` (`fps`, `ancho`, `alto`, `streaming`...).
- Desde consola sin servidor: `python flowkit/vivo.py --foto x.jpg --objetivo
  Blender --frente` o `--rafaga x.jpg --n 6 --ms 200`.
- La vista en vivo muestra la region visible: si otra ventana tapa Blender, se
  ve la de encima. Para ver Blender tapado usa `frente=1` al iniciar el flujo,
  `capturar.py --ventana Blender` (PrintWindow) o la captura PNG.

## Medir sin imagen: sonda (0.6.0)

Todo devuelve JSON barato (sin imagen) y sirve por HTTP, por CLI (`sonda.py`)
y como acciones de `hacer.py`:

- **Pixel**: `/flowkit/pixel?x=800&y=450` (pantalla) o
  `/flowkit/pixel?titulo=Blender&rx=650&ry=450&radio=2` (relativo a la ventana).
  Devuelve `rgb`, `hex` y, si es relativo, el tamano del objetivo.
  CLI: `python flowkit/sonda.py --pixel 650,450 --relativo --objetivo blender`.
- **Diff por zona**: primero se marca y luego se compara:
  ```
  /flowkit/diff?marcar=1&slot=vista&titulo=Blender
  /flowkit/diff?slot=vista&titulo=Blender&rejilla=8x5&min_cambio=0.002
  /flowkit/diff?slot=vista&titulo=Blender&rejilla=4x3&zona=400,150,600,450
  ```
  Devuelve `cambio` (fraccion de puntos muestreados que cambiaron), `cambiado`
  y `zonas` (celdas de la rejilla que cambiaron, con `c,f,x,y,w,h,cambio,max`).
  Parametros: `rejilla=CxF` (8x5), `umbral=24` por canal, `min_celda=0.01`,
  `min_cambio=0.0005`, `zona=x,y,w,h` relativa al objetivo, `paso` (0 = auto),
  `excluir=x,y,w,h;x,y,w,h` (rectangulos que no se muestrean: barra de estado,
  avisos, relojes).
  - La `zona` se mide sobre el tamano REAL de la captura: usa el `ancho`/`alto`
    de la propia respuesta (o de `/flowkit/ventanas`); si cae fuera, la sonda
    responde error claro en vez de un 0.0 falso.
  - Con `excluir` el diff no cuenta avisos ni barras: `excluir=0,720,300,180`
    ignora una franja inferior de 180 px de alto en una ventana de 900 px.
- **Esperar por condicion**: en vez de `esperar` fijo:
  ```
  /flowkit/esperar?tipo=cambio&slot=vista&titulo=Blender&ms=3000&paso_ms=80
  /flowkit/esperar?tipo=titulo&titulo=Blender&contiene=File+View&ms=3000
  /flowkit/esperar?tipo=ventana&texto=File+View&ms=3000
  ```
  - `cambio`: espera a que la region difiera de la marca del `slot`.
  - `titulo`: espera a que el titulo de la ventana contenga `contiene` (sin
    `contiene`, a que cambie). Usa `hwnd=N` si el titulo ya pudo cambiar.
  - `ventana`: espera una ventana visible nueva (dialogo) que contenga `texto`;
    con `existente=1` vale tambien una que ya este abierta.
  Devuelve `ok`, `ms` y `error` si vence el tiempo.
- **En `hacer.py`** (por defecto sobre la ventana enfocada del plan; usar
  `"ventana": "pantalla"` para toda la pantalla):
  ```json
  {"accion": "marcar", "slot": "vista"},
  {"accion": "esperar_condicion", "tipo": "cambio", "slot": "vista",
   "rejilla": "8x5", "ms": 3000, "paso_ms": 80},
  {"accion": "diff", "slot": "vista", "rejilla": "8x5"},
  {"accion": "pixel", "rx": 650, "ry": 450, "radio": 2}
  ```
  `esperar_condicion` acepta `"marcar": true` para marcar justo antes de
  esperar, y `"opcional": true` para que el plan no falle si vence. `diff` y
  `esperar_condicion` (tipo `cambio`) aceptan `"excluir": "x,y,w,h;..."`.
- **Regla**: marcar -> actuar (teclas, clic) -> `esperar_condicion` -> `diff`
  o `pixel`. Captura solo si necesitas ver la forma. Si hay video o animacion
  en la zona, limita con `zona` o `rejilla` para no medir ruido.
- En la CLI las marcas se respaldan en `%TEMP%/flowkit_marcas` (hasta 3 slots)
  para usarlas entre llamadas; en el servidor y `hacer.py` viven en memoria.

## Computer use en Blender (reglas de E4, 0.6.1)

Si el control lo hace una herramienta de computer use (no `hacer.py`) sobre la
ventana de Blender:

- El area 3D no recibe entrada en segundo plano (PostMessage): las teclas y
  arrastres dicen "enviado, no verificado" y no pasa nada. Usa primer plano.
- `run_steps` en primer plano restaura el foco entre paso y paso y cancela los
  modos de Blender (G, R, S): la tecla entra pero el movimiento no se confirma.
  Para secuencias modales usa `bring_to_front` y teclas con `scope: "desktop"`
  (no aceptan pid/window_id), una llamada por tecla.
- `type_text` no entra en el campo numerico de Blender. Manda teclas sueltas:
  G, Z, ".", "1", Enter deja 10 cm. Verifica en la cabecera o con la sonda.
- El arrastre central y la rueda si funcionan en primer plano (orbitar/zoom).
- Un script deja activa la ultima pieza que creo. Si vas a mezclar scripts y
  computer use, deja activa la pieza objetivo en el script y no crees piezas
  dependientes antes de terminar el movimiento manual.

## Otras acciones de hacer.py

`enfocar`, `mover`, `tecla` (+ `mods`), `atajo`, `texto`, `pegar`, `esperar`,
`estado`, `capturar`, `script`, `ejecutar`, `arrastrar`, `rueda`, `clic`,
`esperar_estable`, `pixel`, `marcar`, `diff`, `esperar_condicion`.
`diff` y `esperar_condicion` aceptan `excluir` (rectangulos que no se muestrean).

Atajos utiles:
```
python flowkit/hacer.py --atajo vista_frente --ventana blender
python flowkit/hacer.py --atajo encuadrar --ventana blender
python flowkit/pegar.py --ventana blender "texto" --enter
python flowkit/pegar.py --ventana blender --archivo script.py --exec --enter
```

## Capturas baratas

- Espera activa: `--esperar 3000` en `capturar.py` o `"esperar_ms"` en
  `capturar`/`ejecutar` (captura hasta que la imagen deje de cambiar).
- Lote de 6 vistas: `python flowkit/capturar.py --ventana blender --lote ejes`
  guarda `frente/atras/derecha/izquierda/arriba/abajo.png` en `flowkit/vistas/`
  y ademas la tira `ejes.jpg` con las 6 vistas etiquetadas (una sola imagen,
  ~10x menos bytes que los 6 PNG). Leela primero; abre un PNG solo si necesitas
  detalle. Ajustes: `--tira RUTA`, `--tira-ancho 440`, `--tira-cols 3`,
  `--sin-tira`.
- Recorte: `--recorte x,y,w,h` (relativo a la ventana).
- Escala: `--escala 0.5` (0.05 a 1.0). Para leer texto usa escala 1 con recorte.

## Perfil de Blender (`perfiles/blender.json`)

Atajos verificados: `vista_frente`, `vista_atras`, `vista_derecha`,
`vista_izquierda`, `vista_arriba`, `vista_abajo`, `vista_34` (frente + 2
Numpad6 + 2 Numpad8: 3/4 fija), `encuadrar` (F3 "Frame All", con `confirmar`
en cada paso), `consola` (Shift+F4), `volver_3d` (Shift+F5). El perfil tambien
indica que atajo usar para consola, volver y encuadrar en `ejecutar`, y el
script de pre-vuelo (`arranque`: `perfiles/blender_arranque.py`).

Reglas:

- Los atajos van al area bajo el cursor. `ejecutar` y `mover`/`arrastrar`/`rueda`
  con `ventana` colocan el cursor solos.
- `--indice N` depende del orden actual de las ventanas; usa `--pid`,
  `--ventana` o `--hwnd`.
- Si el puerto elegido esta ocupado, el servidor usa otro. Lee `FLOWKIT_URL`.
- El servidor solo escucha en 127.0.0.1.
- En busquedas F3 escribe la frase completa (`view back`, no `back`).
- La tecla Home por SendInput no encuadro en la prueba E1; usa `encuadrar`.
- `--lote` mueve el mouse y deja la vista en la ultima tecla (abajo).
- Recien abierto Blender, el primer `ejecutar` puede fallar por la consola aun
  no lista (ver E3): pasa `"pausa_consola_ms": 700` o reintenta.
- El texto de la tira de 6 vistas es pequeno; para leer interfaz usa captura
  con recorte/escala, no la tira.
- Si el servidor cae, reinicia con `python flowkit/iniciar.py`.
- Verifica siempre: si la imagen no coincide, repite con `--frente`.
