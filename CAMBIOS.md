# Cambios de FlowKit

## 0.10.3 - 2026-12-21

Deteccion de flotacion + helpers preventivos (debilidades de la prueba).

- `blender_util.apoyo(...)`: nuevo parametro `tol_gap_mm` (opcional). Antes
  solo fallaba por penetracion; ahora tambien marca `flota=true` y `ok=false`
  cuando el hueco minimo de la base supera el umbral (pieza flotando). Defecto
  `None` para no romper usos existentes.
- `auditoria.py`: pasa `apoyo_gap_mm` (defecto 1.0 mm) al chequeo de apoyo.
  `offset` acepta `marco` (objeto de referencia) para medir el delta en ejes
  locales (evita ambiguedad mundo vs local en piezas rotadas). `union` reporta
  calidad en ambos sentidos (directo/inverso) y marca `debil` solo cuando
  ambos son escasos.
- `blender_util`: helpers de construccion por restriccion `apoyar_en`,
  `centrar_en` (con `marco` local opcional) y `orientar_eje` para prevenir
  errores de colocacion.
- `auditoria.py`: `borrador_manifiesto()` genera un manifiesto v2 borrador
  desde la escena (apoyos probables, grupos al mismo nivel, candidatos por
  cercania) para no escribir la spec desde cero; requiere revision humana.
- Detectado en prueba real: la cuchara elevada 201 mm sobre la bandeja daba
  `apoyo ok=true` antes del fix; con el fix queda `flota=true`/fallo.

## 0.10.2 - 2026-12-21

Spec de modelo (manifiesto v2) en el modulo de auditoria (sin tocar nucleo).

- `auditoria.py` acepta manifiesto v2: `version`, `modelo` (nombre +
  ejes de referencia), `piezas` como objetos con `rol` (o strings v1),
  `landmarks` (puntos con nombre: coordenada o referencia a objeto/empty de
  la escena) y `baseline` opcional. Compatible con v1.
- Los puntos de referencia se resuelven por nombre (`_resolver_punto`), asi
  `articulacion.pivote` (y referencias futuras) pueden anclarse a un landmark
  o a un empty en vez de solo a coordenadas fijas.
- Motivo: la verificacion fisica generica no alcanza para "pose correcta";
  la spec declarada (anclas + roles + relaciones) define la intencion medible.

## 0.10.1 - 2026-12-21

Modulo opcional de auditoria por manifiesto (no integrado al nucleo).

- Nuevo `flowkit/auditoria.py`: carga un manifiesto JSON (piezas + relaciones
  declaradas) y devuelve anomalias con nivel `fallo/debil` y avisos de pares
  cercanos sin relacion declarada. Cada anomalia incluye sugerencia de captura
  (`objeto`, centro, radio) para encuadrar el punto marcado.
- Relaciones de contacto/existencia: `apoyo`, `union` (fraccion dentro, marca
  `debil` si contacto escaso), `centro` (X/Y por defecto), `mismo_nivel`,
  `interior`, `rotacion_cero`, mas deteccion de piezas faltantes.
- Relaciones de pose/intencion (para casos tipo brazo/pieza inclinada, donde
  contacto no basta): `orientacion` (eje local vs direccion esperada, grados),
  `angulo_entre` (angulo entre ejes de dos piezas), `offset` (delta esperado
  entre centros), `articulacion` (pivote + alineacion de eje + rango opcional).
  La pose correcta se valida contra la intencion declarada, no por "adivinar".
- Dise?ado para usarse como script via `ejecutar` o importado dentro de Blender;
  no a?ade accion en `hacer.py`.
- Probado sobre E16: detecta `Taza_Asa` y `Bandeja_Borde` ausentes y reporta
  avisos de contactos cercanos no declarados. Prueba de pose: detecta eje Z
  desviado 90 grados (fallo) y offset fuera de tolerancia.

## 0.10.0 - 2026-12-21

Verificacion final atomica (de la leccion E12-E15: la deteccion lineal y solo
visual dejaba pasar juntas no medidas, como la cucharilla; la camara debe
acercarse solo a lo marcado).

- `perfiles/blender_util.py`: `auditar(apoyos, uniones, centros,
  grupos_altura, interiores, rotaciones, verificar_mallas, tol_*)` recorre una
  lista declarada de contactos/uniones y devuelve SOLO las anomalias en JSON
  compacto (sin imagen ni volcado verboso). Chequeos atomicos: `apoyo` (hueco/
  penetracion), `fraccion_dentro` (union soldada: 0 vertices dentro = flotante),
  centros por `lim` (por defecto solo X/Y, alineacion horizontal; Z opcional
  con `ejes="xyz"`), dispersion de `zmin` en grupo, `interior` y rotacion.
  `fraccion_dentro()` y `resumen_verificar()` quedan expuestas.
- `hacer.py`: accion `auditar` (misma forma que `ejecutar`: abre consola,
  corre el barrido, vuelve a 3D, trae el JSON). Reintenta el foco una vez
  (fallo transitorio observado) y acepta planes con pareja suelta.
- Metodo de trabajo fijado: barrido numerico primero (una pasada, salida = solo
  fallos) -> camara/recorte solo sobre lo marcado (misma toma antes/despues) ->
  corregir -> re-auditar. La lista de chequeos sale del grafo de uniones del
  modelo, no de la memoria.
- Medido (E16, escena E15): 6 apoyos + 3 uniones + 3 centros + 1 grupo altura +
  1 interior + 2 rotaciones + mallas en 1.9 s; marco la cucharilla
  (Cuchara_Mango↔Cuchara_Cuenco 0/8 dentro, gap 2.587 mm) como unica anomalia.
  Corregida moviendo la cara extrema del mango (4 verts, +gap+3 mm hacia el
  cuenco) -> 2/8 dentro, re-auditoria ok:true. Toma antes/despues en la misma
  vista cercana guardada. Nota: E14/E15 no tenia `Taza_Asa` (defecto de
  construccion no detectado entonces); la auditoria lo expone al incluirla.

## 0.9.0 - 2026-12-20

Navegacion de viewport y capturas personalizadas (de la leccion de E12: las
galletas hundidas en su plato pasaron `verificar` y todas las medidas
relativas; faltaban vista libre, tomas a medida e inspeccion de contactos).

- `hacer.py`: accion `vista` (azimut 0=frente/90=derecha, elevacion
  0=horizonte/90=cenital, rueda, encuadrar opcional): resetea al frente y
  orbita con pasos Numpad de 15 grados (redondeo al paso mas cercano), asi
  el angulo pedido es reproducible plan tras plan sin arrastrar a ciegas.
- `hacer.py`: accion `capturar_plan`: ejecuta tus tomas en tu orden
  (cada una con su vista/atajo, recorte, escala, espera y forma
  rect|circulo|elipse) y arma la hoja de contacto en ese orden con tus
  etiquetas; la forma se aplica tambien en la hoja (enmascarada sobre el
  fondo oscuro).
- `capturar.py`: `--forma circulo|elipse` escribe PNG con alfa recortado a
  la forma (color type 6); `--gracia MS` ajusta la paciencia de la espera
  estable (lote: 700 por defecto; mide 6.2 s frente a ~9.5 s).
- `perfiles/blender_util.py`: `apoyo(pieza, soporte)` mide hueco/penetracion
  de la base de una pieza contra la superficie real de su soporte (en E12
  detecta 2.65-2.77 mm de penetracion de las galletas en su plato curvo sin
  que haya que corregir el modelo); `rotacion_vista`/`poner_vista`/
  `vista_objeto` fijan azimut/elevacion/distancia exactos en las areas
  VIEW_3D de la pantalla activa (con el area principal en consola hacen
  falta otra area 3D visible; la accion `vista` cubre el caso a pantalla
  completa); `material()` ya existia desde 0.8.2 y `_objeto_cerrado` ahora
  aplica suavizado por angulo (50 grados: bordes vivos duros, curvas suaves).
- `iniciar.py`: token opcional en config.json (`"token"`): si esta fijado,
  las rutas de API exigen `?token=` o cabecera `X-FlowKit-Token` (403 si
  falta); vacio = comportamiento anterior (solo origen local). La vista
  reenvia el token de su URL a las rutas de API.
- Medido (E13): `vista` az90/el45 pone el asa de frente y mira desde arriba;
  plan frente-detalle-arriba en 6.8 s con hoja en ese orden y detalle
  circular (PNG tipo 6); token sin token 403 / con token y con cabecera 200 /
  token malo 403; `apoyo` detecta la penetracion de las galletas (2.65 mm)
  con el cuerpo de la taza en 0.0 mm de apoyo limpio.

## 0.8.2 - 2026-12-20

Debilidades atendidas tras E7/E8 (rendimiento, lote verificado y servidor):

- Nuevo `gdi.py`: los helpers GDI comunes (BITMAPINFOHEADER, crear/liberar
  bitmaps, leer BGRA, escalar) viven una sola vez; `vivo.py` y `capturar.py`
  los importan (nombres `_nuevo_bmp`, `_liberar`, `_leer_bgra` se conservan).
- `capturar.py`: `_escalar` usa `StretchBlt` HALFTONE vía `gdi.escalar_bgra`
  (14.5 ms a 1600x900 -> 0.5, frente a ~0.6 s del promedio en Python puro).
- `capturar.py`: `--lote ejes` compara una firma muestreada de cada vista con
  la anterior (y con la inicial) y avisa `LOTE_AVISO vista '...' repetida` si
  la tecla no cambio la vista (cursor fuera del area 3D, keymap distinto),
  en vez de etiquetar dos veces la misma imagen.
- `capturar.py`: el respaldo de `PrintWindow` acepta capturas con variacion
  > 4 (antes > 12): una ventana oscura legitima ya no provoca un robo de foco
  innecesario al traerla al frente; el negro total de GPU sigue cayendo.
- `sonda.py`: `esperar_cambio` (y `_comparar_actual`) con `zona` captura solo
  ese sub-rectangulo en cada vuelta, no el objetivo entero. Medido 1.2 s a
  paso 50 ms: completo 27 % de un nucleo; zona 120x90, 10 %.
- `iniciar.py`: las rutas de API exigen origen local (sin Origin/Referer, o
  127.0.0.1/localhost): una pagina externa que dispare endpoints con efecto
  recibe 403. Los scripts locales y la propia vista no cambian. `/esperar`
  admite maximo 4 esperas concurrentes (el resto, 429).
- `vista.html`: boton "pausa" manual (ademas de la pausa al ocultar la
  pestana): corta el flujo y los sondeos, muestra "en pausa (manual)" y
  "seguir" lo reanuda conservando zoom.
- `perfiles/blender_util.py`: `material(nombre, rgb, rugosidad)` crea/ajusta
  un Principled plano sin tocar `use_nodes` si el material ya trae arbol
  (sin el DeprecationWarning de Blender 5.2 en cada script nuevo; un material
  recien creado si necesita activarlo una vez).
- Medido (E9): escalado 14.5 ms; zona derecha detectada en 108 ms con
  coordenadas correctas; origen externo 403 y esperas concurrentes 4x200 +
  2x429; lote sin avisos falsos en Blender; pausa manual probada en navegador.

## 0.8.1 - 2026-12-20

Correcciones de errores de la lista revisada tras E7 (sin funciones nuevas; las
debilidades de calidad y rendimiento quedan para la siguiente tanda).

- `vivo.py`: `objetivo()` ya no devuelve la pantalla completa cuando se pide
  una ventana inexistente (hwnd o titulo): lanza `LookupError`. El servidor
  responde 400 con `{"ok": false, "error": ...}` en vez de medir otra cosa, y
  el flujo MJPEG se cierra si la ventana desaparece a mitad. Pedir pantalla (o
  ventana sin criterio) sigue funcionando igual.
- `sonda.py`: `comparar()` valida la identidad (modo, hwnd) de la marca: si se
  compara otra ventana con el mismo slot devuelve error claro (`objetivo_ref`)
  en vez de un diff creible entre contenidos distintos.
- `hacer.py`: la accion `script` (con `resultado`) corre envuelta: si el script
  lanza una excepcion, la envoltura escribe `{"_fk_error": true, "error": ...,
  "traceback": ...}` en el JSON y el plan falla con "script fallo ..." en vez
  de esperar al timeout; el detalle queda en el campo `script` del resultado
  (y en `sin_efecto.traceback_script` del pre-vuelo). Un `%%s` inicial en la
  envoltura daba SyntaxError; corregido en la misma prueba (E8).
- `hacer.py`: el resultado trae `resultados` (dato de cada accion con su paso,
  en orden) ademas de `resultado` (el ultimo, compatible), para no perder
  pasos intermedios como `diff` o `pixel`.
- `hacer.py`: `_revisar` ya no alerta "ventana nueva" con todas las ventanas
  de un proceso que acaba de enfocarse (esa foto pasa a ser la base), y la
  alerta usa el app/titulo/hwnd de la ventana nueva real.
- Medido (E8): objetivo inexistente = LookupError en proceso y HTTP 400 en
  pixel/diff/fotograma; marca de otra ventana = error de identidad sin
  capturar; script que explota falla en 1.6 s con traceback (antes timeout de
  6 s seco); plan pixel+marcar+diff conserva los 3 resultados; regression de
  `ejecutar` bueno en 4.0 s con pre-vuelo al primer intento.

## 0.8.0 - 2026-12-20

Bloque de mejora (calidad de modelo) tras la prueba E6.

- `perfiles/blender_util.py`: tres funciones nuevas para scripts dentro de
  Blender:
  - `estado()`: version, workspace, modo, areas, activa, seleccion, piezas,
    triangulos y materiales (resumen por pieza en `detalle`).
  - `interior(contenedor, pieza, tolerancia=0.0005)`: mide si la pieza queda
    en el contenedor sin cruzar su superficie. Devuelve `dentro` (fraccion de
    vertices del solido, regla par/impar), `cruce_vertices`, `cruce_max` (m y
    mm) y `ok`. Detecta el defecto de E5 (un cilindro que atravesaba la pared
    de la taza) sin mirar la imagen.
  - `verificar(nombres=None)`: revisa las mallas: vertices y aristas sueltas,
    huecos (aristas de borde), aristas no-manifold, normales inconsistentes o
    invertidas (volumen con signo), suavizado y caras sin material. Devuelve
    `ok` por pieza, `problemas` y `modificadores`.
- `perfiles/blender.json`: atajo `vista_34` (frente + 2 pasos Numpad6 + 2
  pasos Numpad8: vista 3/4 fija sin arrastre largo) y `encuadrar` con
  `confirmar` en vez de esperas fijas.
- Nota de uso: si Blender ya tiene `blender_util` importado de antes, hay que
  recargarlo (`importlib.reload(blender_util)`) para ver las funciones nuevas.
- Correccion (prueba E7): el abanico del polo inicial de `torno()` salia con la
  normal al reves (64 aristas inconsistentes en el plato de prueba).
  `_objeto_cerrado` ahora aplica `bmesh.ops.recalc_face_normals` antes de
  medir el volumen, asi las normales quedan consistentes en toda pieza cerrada.

## 0.7.0 - 2026-12-20

Bloque critico (necesario) tras la prueba E6: efecto verificado y pre-vuelo.

- `hacer.py`: campo `confirmar` en cualquier accion (objeto JSON o `true`).
  Antes de la accion se guarda el estado de la ventana (o titulo, o lista de
  ventanas); despues la sonda espera el efecto: `tipo` `cambio` (slot,
  rejilla, umbral, zona, excluir), `titulo` (`contiene`) o `ventana`/`dialogo`
  (`texto`). Si no se ve, se reintenta una vez (`reintento`, 1 por defecto) y
  el plan falla con `sin_efecto`: el JSON trae `sin_efecto` con el paso, los
  intentos, el estado (`estado.py`), la ventana y una captura (`captura` o
  `%TEMP%/flowkit_sin_efecto.png`). En el resultado se anade `ventana` (hwnd,
  titulo, x, y, ancho, alto) y `confirmaciones`.
- `perfiles/blender_arranque.py` (nuevo): pre-vuelo de Blender. Lee workspace,
  modo, areas, objeto activo y seleccion; pasa al workspace "Layout" y a modo
  Object si hace falta; escribe `{antes, despues, cambios, errores}`.
- `hacer.py` accion `ejecutar`: corre el pre-vuelo del perfil (`arranque`,
  o `"arranque": false` para saltarlo) antes del script; si cambio el
  workspace, reabre la consola; reintenta una vez si la consola aun no
  responde; si no responde da error claro (con estado y dialogos del proceso)
  en vez de un timeout seco. Devuelve `resultado.pre` y `resultado.esperas`.
- `hacer.py`: las esperas fijas de `ejecutar` pasan a ser el maximo de una
  espera observable por cambio de ventana (`_con_cambio`, con la sonda):
  abrir consola, volver a 3D, encuadrar y cambiar de vista. Si la ventana no
  se puede medir, cae a una espera fija corta.
- `hacer.py`: cada `capturar` devuelve `ventana` con tamano y posicion.
- `sonda.py`: `esperar_titulo` acepta `inicial` y `esperar_ventana` acepta
  `base` (para confirmar el efecto de una accion con `hacer.py`).
- Medido en Blender 5.2.4 (E6): pre-vuelo desde workspace "Shading" y modo
  EDIT_MESH dejo Layout + Object y el script corrio; `sin_efecto` detecto una
  tecla sin efecto en 2 intentos con captura y estado.

## 0.6.1 - 2026-12-20

Correcciones de la prueba E4 (modelo hibrido con computer use).

- `estado.py`: el portapapeles ya no se devuelve en texto plano por defecto.
  Imprime `{"vacio", "caracteres", "oculto", "nota"}`; con `--clip` (o
  `leer(clip=True)`) muestra los primeros 120 caracteres. Evita filtrar claves
  o datos privados en registros y salidas de herramientas.
- `sonda.py`: una `zona` fuera del objetivo (x >= ancho o y >= alto) ahora da
  error claro con el tamano real de la captura, en vez de devolver 0.0 falso.
- `sonda.py`, `iniciar.py`, `hacer.py`: parametro `excluir` en diff y esperar
  por cambio (`excluir=x,y,w,h;x,y,w,h`, relativo a la captura): los puntos
  dentro de esos rectangulos no se muestrean. Sirve para ignorar barras de
  estado, avisos o relojes que no son del modelo. La respuesta lista
  `excluidos`; si no quedan muestras, error claro.
- `PARA_IA.md`: reglas de entrada de computer use en Blender (primer plano,
  modales con `bring_to_front` + teclas `scope: desktop` una a una, teclas
  sueltas en vez de `type_text` para numeros).
- Sin cambios de uso para el resto de herramientas: sigue siendo 0.6.x.

## 0.6.0 - 2026-12-20

Mirar menos y mas barato: tira de los 6 ejes, sonda en JSON (pixel, diff por
zona y esperas por condicion) y acciones nuevas en `hacer.py`.

- `vivo.py`: compositor de hojas de contacto reutilizable `HojaContacto`
  (`agregar_dc`, `agregar_bgra`, `terminar`, `cancelar`) y `hoja_desde_bgra()`;
  `rafaga()` ahora lo usa. `SetDIBits` con bitmap fuera de DC (`_bmp_desde_bgra`).
- `capturar.py`: `--lote ejes` arma ademas la tira `ejes.jpg` con las 6 vistas
  etiquetadas en una sola imagen. Opciones `--tira RUTA`, `--tira-ancho`
  (440), `--tira-cols` (3) y `--sin-tira`. La tira respeta `--recorte` y
  `--escala`.
- Nuevo `sonda.py` (solo `ctypes` + GDI, sin dependencias): `pixel` /
  `pixel_en` (color RGB en 16 ms), `marcar` / `comparar` / `diff_bgra` (cambio
  por celdas de una rejilla, con umbral, zona y paso de muestreo; 36-64 ms en
  1600x900), `esperar_cambio`, `esperar_titulo` y `esperar_ventana` (con
  `existente`). CLI JSON con `--pixel`, `--marcar`, `--diff`,
  `--esperar-cambio`, `--esperar-titulo` y `--esperar-ventana`; en la CLI las
  marcas se respaldan en `%TEMP%/flowkit_marcas` (hasta 3) para usarlas entre
  procesos.
- `iniciar.py`: endpoints `/flowkit/pixel`, `/flowkit/diff` y
  `/flowkit/esperar` (tipo `cambio`, `titulo` o `ventana`). Cada peticion
  libera sus DC de GDI al terminar y los parametros invalidos responden 400.
- `hacer.py`: acciones `pixel`, `marcar`, `diff` y `esperar_condicion`
  (`cambio` con `marcar: true` opcional, `titulo` o `ventana`; `opcional: true`
  para no fallar el plan si vence). Las marcas viven en memoria del proceso.
- `experimentos/`: los registros `EXPERIMENTOS_0.2.0.md`, `0.3.0.md` y el nuevo
  `0.6.0.md` (E3) pasan a esa carpeta, junto con la muestra
  `muestra_ejes_0.6.0.jpg`.
- Medido (E3): tira de 6 vistas en 104 ms y 100.9 KB (~10x menos que los 6 PNG);
  pixel 16 ms; diff 8x5 en 36-64 ms; espera con paso 50-80 ms detecta el evento
  en 56-103 ms; primer `ejecutar` tras abrir Blender fallo una vez (ver E3).

## 0.5.1 - 2026-12-20

Ahorro de recursos en la vista en vivo.

- `vista.html`: el flujo MJPEG se pausa cuando la pestana queda oculta (el
  cliente corta la conexion y el servidor deja de capturar y codificar) y se
  reanuda al volver, conservando el zoom y el desplazamiento. En modo
  `captura.png` tambien se detiene la consulta periodica mientras esta oculta.
  Mientras dura la pausa la barra muestra "en pausa".
- Sin cambios en el servidor ni en los endpoints: sigue siendo 0.5.x.

## 0.5.0 - 2026-12-19

Vista en vivo integrada en FlowKit (sustituye al servidor externo live-screen).

- Nuevo `vivo.py`: motor de la vista en vivo con `ctypes` + GDI/GDI+ puro, sin
  dependencias. Captura por region (BitBlt), codifica JPEG con GDI+ (~35 ms por
  fotograma de 1600x900), compone rafagas en hoja de contacto y trae ventanas al
  frente. Tambien sirve por linea de comandos (`--foto`, `--rafaga`, `--frente`).
- `iniciar.py`: endpoints nuevos `/flowkit/stream` (MJPEG), `/flowkit/fotograma.jpg`,
  `/flowkit/rafaga` (N fotogramas en una sola imagen con horas), `/flowkit/ventanas`,
  `/flowkit/frente` y `/flowkit/stats`. Los DC de GDI se guardan por hilo y se
  liberan al terminar cada peticion o flujo (un DC muere con su hilo).
- `vista.html`: ahora muestra la vista en vivo con zoom (rueda, arrastre, doble
  clic, boton ajustar, teclas + - 0), selector de ventanas, casilla "al frente",
  barra que se oculta y estadisticas. Casilla `captura.png` para volver al modo
  anterior (PNG que escribe la IA). Parametros de URL: `modo`, `hwnd`, `titulo`,
  `frente=1`, `png=1`.
- `entrada.py`: `enfocar()` mas fiable (restaura minimizadas, truco de Alt y
  AttachThreadInput para saltar el bloqueo de primer plano de Windows).
- `capturar.py`: `--frente` usa el `enfocar()` nuevo.
- `vivo.py`: `traer_al_frente()` encuentra tambien ventanas minimizadas.
- `config.json`: claves nuevas `flujo_fps` (10), `flujo_calidad` (68) y
  `vivo_ventana` (ventana que se elige sola al abrir la vista; aqui "Blender").
- Medido: 9.3 a 9.9 fps reales a 1600x900 con 58 a 110 KB por fotograma;
  rafaga de 6 fotogramas cada 150 ms en 1.2 s; zoom 228 % y vuelta a 100 %.

## 0.4.0 - 2026-12-19

Puntos debiles de la prueba E2 (3.0.0) y herramientas de vista libre.

- `hacer.py`: accion compuesta `ejecutar` (enfoca, abre consola, corre el script,
  espera el JSON, vuelve a 3D, encuadra y captura las vistas pedidas). Un plan
  pasa de 10-12 acciones a 1.
- `hacer.py`: acciones de mouse `arrastrar` (orbitar, fracciones de ventana),
  `rueda` (zoom cerca/lejos) y `clic`.
- `hacer.py`: accion `esperar_estable` (espera a que la ventana deje de cambiar,
  sin escribir imagen) y `capturar.esperar_estable()`.
- `entrada.py`: `arrastrar`, `rueda` y `clic` con ctypes puro (sin dependencias).
- Nuevo `perfiles/blender_util.py`: utilidades para scripts dentro de Blender:
  `lim`, `separacion`, `contacto`, `guardar`, `mostrar_materiales`, con
  `view_layer.update()` incluido (evita el falso negativo del paso 2 de E2).
- `perfiles/blender.json`: claves `atajo_consola`, `atajo_volver`,
  `atajo_encuadrar` y notas nuevas (geometria, cerca/lejos, color).
- El modo solido ya puede mostrar el color de los materiales con
  `mostrar_materiales()`.
- Corrige puntos debiles de E2: medir piezas nuevas, orbitar/zoom sin computer
  use, planes repetitivos y color gris.

## 0.3.0 - 2026-12-19

- Nuevo `estado.py`: estado del entorno en JSON (ventana activa, otras ventanas
  del mismo proceso = dialogos, cursor, portapapeles). Barato en tokens.
- Nuevo `hacer.py`: cola de acciones en un solo proceso (`enfocar`, `mover`,
  `tecla`, `atajo`, `texto`, `pegar`, `esperar`, `estado`, `capturar`, `script`).
  Imprime un JSON con `ok`, `resultado`, `alertas` y `error`.
- Alertas en `hacer.py`: avisa si aparece una ventana nueva del proceso
  (dialogo) o si el foco cambia a otra ventana.
- Accion `script`: pega `exec(open(archivo).read())` en la consola del programa,
  espera el JSON de resultado que escribe el script y lo devuelve. Da
  verificacion automatica (por ejemplo, contacto entre piezas).
- Nuevo `pegar.py`: enfoca, copia, pega con Ctrl+V y opcionalmente Enter.
- Perfiles de atajos: `perfiles/blender.json` con atajos verificados (6 vistas,
  encuadrar con F3 "Frame All", consola Shift+F4, volver Shift+F5) y notas.
- `entrada.py`: nombres de teclas (`numpad1`, `enter`, `f3`, `v`, ...) y Shift.
- Corrige debiles de la prueba E1: teclado en una sola orden, aviso de dialogos,
  encuadrar verificado.

## 0.2.0 - 2026-12-19

- Espera activa en `capturar.py`: `--esperar MS` captura hasta que la imagen
  deje de cambiar (evita fotos a medio cambio de vista).
- Lote de vistas de Blender: `capturar.py --ventana blender --lote ejes` pulsa
  Numpad 1/3/7 (Ctrl para la opuesta), espera a que la vista se asiente y guarda
  `frente/atras/derecha/izquierda/arriba/abajo.png` en `flowkit/vistas/`.
  Una orden en vez de seis capturas una por una.
- Recorte por region: `--recorte x,y,w,h` (relativo a la ventana).
- Escala: `--escala 0.5` (promedio por caja). Menos pixeles = menos tokens.
- Nuevo `entrada.py`: teclas (SendInput), foco de ventana y movimiento del
  cursor con ctypes puro, sin dependencias. Solo Windows.

## 0.1.0 - 2026-12-19

- Primera version con nombre y version. Antes se llamaba `envivo_core`.
- Carpeta renombrada `envivo_core/` -> `flowkit/`.
- Rutas nuevas: `/flowkit/vista.html`, `/flowkit/estado`, `/flowkit/version`.
- `VERSION` como fuente unica; `iniciar.py --version`; nombre y version en la
  cabecera de la pagina en vivo.
- Variables impresas al arrancar: `FLOWKIT_VERSION`, `FLOWKIT_URL`,
  `FLOWKIT_CAPTURA`, `FLOWKIT_RAIZ`.
- Incluye: `ventanas.py`, `capturar.py`, `portapapeles.py`, `iniciar.py`,
  `vista.html`, `config.json`.
- Documentos: `README.md`, `PARA_IA.md`, `IDEAS.md`, `CAMBIOS.md`.
