# FlowKit - cuello de botella, margen de mejoras e ideas

Estado: FlowKit 0.9.0. Ya existen: ver una ventana, capturar, pegar texto,
lote de 6 vistas con espera activa y tira etiquetada, recorte y escala, estado
en JSON, cola de acciones con alertas, pegar con foco, perfil de Blender, orden
compuesta `ejecutar`, mouse (orbitar/zoom/clic), utilidades de geometria en
Blender, vista en vivo (MJPEG con zoom, selector de ventanas, traer al frente,
rafagas en una sola imagen y boton "al frente" bajo demanda), sonda JSON
(pixel, diff por celdas/zona y esperas por condicion sin capturar imagen),
`confirmar` por accion (efecto verificado con reintento y `sin_efecto`),
pre-vuelo de Blender (Layout + Object), esperas observables en `ejecutar` y
calidad de modelo en `blender_util` (`estado`, `verificar`, `interior`) con
vista 3/4 fija (`vista_34`).

Lo que la vista en vivo de 0.5.0 ya cubre de esta lista: grabacion de video
corta entre capturas (el flujo MJPEG y la rafaga `/flowkit/rafaga`, que une N
fotogramas con su hora en una sola imagen), ver la pantalla mientras se actua
sin esperar a que la IA escriba una PNG, y control de foco al iniciar el flujo
(`frente=1`) o bajo demanda (`/flowkit/frente`).

Lo que 0.6.0 cubre: #8 deteccion de cambio por zona (`sonda.py`, `/flowkit/diff`,
`esperar_cambio` y accion `diff`), #9 tira de vistas (el lote de 6 ejes arma
`ejes.jpg`) y esperas por condicion sin imagen (`esperar_titulo`,
`esperar_ventana`, accion `esperar_condicion`).

Siguen abiertas, por orden: #12 historial de capturas, #13 registro de acciones,
#14 puente de comandos al programa (solo si al medir sale barato; el camino
corto hoy es `script` por la consola de Blender), #19 pruebas automaticas,
#20/#21 empaquetado y portabilidad del nucleo, #22 instalador y, como
adaptador opcional aislado, leer y operar paginas web por CDP (tras la 0.9.0).

## 1. El cuello de botella actual

Hoy la IA solo puede manipular mientras dura su turno, y cada accion gasta un
turno completo. El ciclo real medido en Blender (taza de cafe) es:

```
mirar captura -> pensar -> escribir teclas/clics -> esperar -> mirar captura
```

Costes observados:

- **Ciclo por turno**: cada mensaje de la IA es una ida y vuelta al modelo.
  Aunque la accion sea corta, el modelo vuelve a leer todo el contexto. Eso es
  lo que de verdad limita cuantas acciones caben en una sesion.
- **Llamadas a herramientas**: una llamada = una respuesta del modelo. Escribir
  "view bottom" con 13 pulsaciones en `run_steps` ahorra turnos, pero cada
  llamada sigue costando una respuesta.
- **Captura**: ~0.4 s por ventana con GDI. Barato.
- **Espera de interfaz**: la vista de Blender tarda ~0.5-1 s en asentarse; una
  captura inmediata sale a mitad de animacion y hay que repetirla (turnos
  perdidos).
- **Portapapeles + Ctrl+V**: funciona, pero depende del foco y del cursor real
  dentro del area correcta. Un dialogo abierto bloquea el arrastre
  (`foreground_unavailable`).
- **Visión**: cada captura se lee como imagen entera. Una ventana de 850x900 px
  gasta muchos tokens; mirar seis vistas gasta seis imagenes.
- **Sin estado**: FlowKit no recuerda que ventana esta activa, que dialogos hay
  abiertos ni que comandos fallaron. La IA lo redescubre en cada paso.

Resumen: el tiempo de manipulacion no lo gasta el script (la taza se creo en
~1 s de Python); lo gasta la ida y vuelta IA <-> escritorio entre accion y accion.

## 2. Margen de mejoras (por donde reducir el cuello de botella)

### A. Menos turnos por accion (mayor impacto)

1. **Lote de capturas**: un solo comando que hace N vistas seguidas (por
   ejemplo 6 ejes de Blender), espera lo necesario y guarda una imagen por vista
   en `flowkit/vistas/`. La IA mira despues; gasta 1 turno en vez de 12.
2. **Espera activa**: capturar de nuevo hasta que la imagen deje de cambiar
   (deteccion de transicion). Evita capturas a medias y turnos repetidos.
3. **Guiones de manipulacion (macros)**: secuencias ya probadas guardadas como
   archivo (`flowkit/macros/`), ejecutadas con computer use o pegadas por
   portapapeles. La IA escribe el plan una vez y lo ejecuta en bloque.
4. **Cola de acciones**: `flowkit/hacer.py` que recibe una lista de acciones
   (clic, tecla, esperar, capturar, pegar) y las corre en un proceso, sin volver
   a la IA entre cada una.
5. **Atajos verificados por programa**: tabla de atajos seguros de Blender (vista
   frontal, lateral, encuadrar) y de otros programas, para no caer en dialogos.

### B. Menos tokens por captura (impacto medio)

6. **Recorte por region**: capturar solo el area util (viewport de Blender) y no
   toda la ventana con barras y menus. Menos imagen = menos tokens = turnos mas
   largos.
7. **Escala**: capturas a 0.5x o JPEG de baja calidad cuando solo hace falta
   saber "en que estado esta".
8. **Deteccion de cambio por zona**: decir a la IA solo que regiones cambiaron
   entre dos capturas, no toda la pantalla.
9. **Tira de vistas**: unir varias vistas en una sola imagen (contacto) para
   revisar 6 ejes con una lectura.

### C. Mas estado y menos ceguera (impacto medio)

10. **Estado del entorno en JSON**: ventana activa, titulo, dialogos abiertos del
    mismo proceso, cursor, portapapeles. La IA consulta texto barato antes de
    pedir imagen.
11. **Alertas**: avisar cuando aparece una ventana de dialogo o error tras una
    accion ("se abrio Blender File View"), para corregir sin captura.
12. **Historial de capturas**: guardar las ultimas N con hora y nombre
    (`flowkit/historial/`), para volver a un estado anterior y para depurar.
13. **Registro de acciones**: que se envio y cuando, para no repetir teclas a
    ciegas.

### D. Mas libertad de manipulacion (impacto alto a futuro)

14. **Puente de comandos al programa**: para Blender, un servidor local que
    ejecute Python dentro de Blender (lo que daria un MCP de Blender). FlowKit
    ya tiene el camino corto: portapapeles + consola Python. Formalizarlo
    (encolar scripts, devolver salida a un archivo o a FlowKit) reduce el ciclo
    a "escribir script -> leer salida".
15. **Entrada/salida de texto**: `flowkit/pegar.py` que copie, enfoque la
    ventana, haga Ctrl+V y opcionalmente Enter. Hoy se hace a mano con computer
    use.
16. **Control de foco y ventanas**: traer una ventana al frente, cerrar dialogos
    con Escape, ubicar el cursor en una region por nombre, sin depender de
    coordenadas escritas a mano.
17. **Perfiles por programa**: `flowkit/perfiles/blender.json` con atajos,
    regiones y pasos de verificacion.
18. **Multi-ventana** (dos vistas a la vez, por ejemplo modelado y render en
    paralelo) y **multi-programa** (Blender + navegador en la misma pagina).

### E. Base para que otros lo usen

19. **Pruebas automaticas** de las herramientas (`ventanas.py`, `capturar.py`,
    `portapapeles.py`, servidor) para que la version suba sin miedo.
20. **Version legible por API** (`/flowkit/version` ya existe) y chequeo de
    compatibilidad al copiar FlowKit a otro proyecto.
21. **Portabilidad**: separar el nucleo (servidor + vista) de la capa Windows
    (captura, ventanas, portapapeles) para que el dia que se quiera, funcione
    tambien en Linux o macOS.
22. **Instalador de una linea**: `python flowkit/iniciar.py --instalar` que
    copie la carpeta a un proyecto nuevo.

## 3. Orden sugerido (poco a poco)

| Paso | Que | Por que primero | Version |
|---|---|---|---|
| 1 | Espera activa + captura de 6 ejes en lote | Quita turnos repetidos y el problema de la transicion | 0.2.0 (hecho) |
| 2 | Recorte y escala de captura | Menos tokens por mirada | 0.2.0 (hecho) |
| 3 | Estado en JSON (ventana activa, dialogos, alertas) | Menos ceguera, menos capturas | 0.3.0 (hecho) |
| 4 | `hacer.py` con cola de acciones y `pegar.py` | Acciones compuestas en un turno | 0.3.0 (hecho) |
| 5 | Macros y perfiles por programa (Blender primero) | Reutilizar lo ya probado | 0.4.0 (hecho) |
| 5b | Vista en vivo integrada (MJPEG, zoom, rafagas, traer al frente) | Ver en tiempo real sin depender de otra herramienta | 0.5.0 (hecho) |
| 5c | Pausa del flujo con la pestana oculta | Bajo consumo en equipo modesto | 0.5.1 (hecho) |
| 6 | Tira de 6 ejes, sonda de pixel/diff por zona y `esperar_condicion` | Mirar menos y mas barato: JSON antes que imagen | 0.6.0 (hecho) |
| 7 | Bloque critico: `confirmar` por paso, pre-vuelo de Blender, esperas observables, tamano de ventana | Que cada accion confirme su efecto (bucle cerrado) y que `ejecutar` parta de un estado limpio | 0.7.0 (hecho) |
| 7b | Bloque de mejora: `estado`, `verificar`, `interior`, `vista_34` | Calidad de modelo medible sin mirar imagen | 0.8.0 (hecho) |
| 8 | Auditoria atomica de contactos/uniones + verificacion por camara focalizada | Detectar fallos sin barrido visual lineal (barato en tokens) | 0.10.0 (hecho) |
| 9 | Adaptador web CDP (Chromium/Opera por puerto de depuracion) | Leer y operar paginas como texto/DOM, aislado en `flowkit/adaptadores/` | 0.11.0 |
| 10 | Pruebas automaticas y empaquetado portable | Base solida para versiones mayores | 1.0.0 |

El puente de comandos generico (estilo MCP) y la UIA basica bajo demanda quedan
como ideas abiertas: solo entran si al medir salen baratos frente a la sonda y
al `script` por consola que ya existen.

## 4. Ideas abiertas (sin compromiso)

- Grabacion de video corta entre capturas, para ver movimiento (animaciones,
  transiciones) en vez de fotos fijas.
- Replay: repetir una secuencia grabada de acciones.
- Comparador visual entre dos capturas (diferencias resaltadas).
- Diagnostico de foco: decir por que una tecla no llego (foco, dialogo, cursor
  fuera de la region).
