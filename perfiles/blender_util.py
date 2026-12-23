"""FlowKit - utilidades para scripts que corren dentro de Blender (consola Python).

Uso al inicio de un script:
    import sys
    sys.path.insert(0, r"C:\\ruta\\al\\proyecto\\flowkit\\perfiles")
    from blender_util import lim, separacion, guardar, mostrar_materiales

Regla (aprendida en E2): una pieza recien creada no tiene matrix_world valida
hasta que se actualiza el grafo de escena. lim() y separacion() llaman a
view_layer.update() antes de medir; si mides a mano, hazlo tu tambien.

Funciones:
    actualizar()             actualiza el grafo de escena
    lim(nombre)              caja que envuelve la malla en el mundo: min, max, tam
    separacion(a, b, eje)    distancia entre cajas en "x", "y" o "z"; negativa = se
                             superponen (contacto); positiva = hueco
    contacto(a, b, eje)      True si separacion < 0
    interior(cont, pieza)    si 'pieza' queda dentro de 'contenedor' sin cruzar su
                             superficie: % de vertices dentro del solido,
                             penetracion maxima (cruce_max) en metros y punto
                             donde ocurre (cruce_punto)
    verificar(nombres)       revisa mallas: vertices/aristas sueltas, huecos,
                             no-manifold, normales inconsistentes o invertidas,
                             suavizado y materiales; muestras: primeros puntos
                             (mundo) de cada problema
    estado()                 estado de la interfaz y del modelo: version,
                             workspace, modo, areas, activa, seleccion, piezas,
                             triangulos y materiales
    torno(nombre, perfil)    pieza de revolucion lisa desde un perfil (r, z)
    toro(nombre, centro, R, r)  toro (asa) con caras suaves
    guardar(ruta, datos)     escribe el JSON de resultado de la accion script
    material(nombre, rgb, rugosidad) crea/ajusta un Principled plano sin
                              tocar use_nodes si el material ya trae arbol
                              (evita el DeprecationWarning de Blender 5.2)
    apoyo(pieza, soporte)    hueco/penetracion de la base de una pieza contra
                              la superficie de su soporte (contactos reales)
    rotacion_vista(az, el)   quaternion de camara para azimut/elevacion dados
                              (az 0 = frente, 90 = derecha; el 0 = horizonte,
                              90 = cenital)
    poner_vista(...)         fija azimut/elevacion/distancia/objetivo en todas
                              las areas VIEW_3D (devuelve cuantas toco)
    vista_objeto(nombre,...) pone la vista centrada en una pieza con margen
    auditar(...)             barrido atomico de contactos/uniones/centros/
                              alturas/interiores/rotaciones; devuelve solo
                              las anomalias (resumen barato para la IA)
    resumen_verificar()      verificar() compacto: solo piezas con problemas
    mostrar_materiales()     hace que el modo solido muestre el color de los materiales
"""
import math

import bmesh
import bpy
import json
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree


def actualizar():
    bpy.context.view_layer.update()


def lim(nombre):
    """Caja que envuelve la malla en coordenadas del mundo: min, max, tam."""
    actualizar()
    o = bpy.data.objects[nombre]
    pts = [o.matrix_world @ v.co for v in o.data.vertices]
    xs = [p.x for p in pts]
    ys = [p.y for p in pts]
    zs = [p.z for p in pts]
    return {
        "min": [round(min(xs), 4), round(min(ys), 4), round(min(zs), 4)],
        "max": [round(max(xs), 4), round(max(ys), 4), round(max(zs), 4)],
        "tam": [round(max(xs) - min(xs), 4), round(max(ys) - min(ys), 4), round(max(zs) - min(zs), 4)],
    }


def dims(nombre, marco="local"):
    # Dimensiones del objeto. marco='local' (recomendado) o 'mundo' (bbox axis-aligned).
    actualizar()
    o = bpy.data.objects[nombre]
    if str(marco).lower() == "local":
        caja = [Vector(c) for c in o.bound_box]
        mins = [min(p[i] for p in caja) for i in range(3)]
        maxs = [max(p[i] for p in caja) for i in range(3)]
        sc = o.matrix_world.to_3x3()
        sx, sy, sz = sc.col[0].length, sc.col[1].length, sc.col[2].length
        vals = [(maxs[0]-mins[0])*sx, (maxs[1]-mins[1])*sy, (maxs[2]-mins[2])*sz]
    else:
        l = lim(nombre)
        vals = [l["max"][i] - l["min"][i] for i in range(3)]
    return {"nombre": nombre, "marco": marco, "dims_mm": [round(v * 1000.0, 3) for v in vals]}


def separacion(nombre_a, nombre_b, eje="x"):
    """Distancia entre las cajas de a y b en el eje: negativa = contacto."""
    actualizar()
    a = lim(nombre_a)
    b = lim(nombre_b)
    i = "xyz".index(str(eje).lower())
    return round(max(a["min"][i] - b["max"][i], b["min"][i] - a["max"][i]), 4)


def contacto(nombre_a, nombre_b, eje="x"):
    return separacion(nombre_a, nombre_b, eje) < 0


def guardar(ruta, datos):
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False)
    return ruta


def material(nombre, rgb=(0.8, 0.8, 0.8), rugosidad=0.5):
    """Crea o ajusta un material Principled de color plano.

    No toca `use_nodes` si el material ya trae node tree (en Blender 5.2+
    asignarlo imprime DeprecationWarning en cada script); solo lo activa
    cuando el arbol no existe.
    """
    m = bpy.data.materials.get(nombre) or bpy.data.materials.new(nombre)
    if m.node_tree is None:
        m.use_nodes = True
    bsdf = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    bsdf.inputs['Base Color'].default_value = (rgb[0], rgb[1], rgb[2], 1.0)
    bsdf.inputs['Roughness'].default_value = float(rugosidad)
    m.diffuse_color = (rgb[0], rgb[1], rgb[2], 1.0)
    return m


def mostrar_materiales():
    """Pone el modo solido en color de material en todas las vistas 3D.

    El modo solido usa el color de vista del material (diffuse_color), no el
    nodo Principled; aqui se copia el Base Color de cada material al color de
    vista y luego se cambia el tipo de color de las vistas 3D a MATERIAL.
    """
    for mat in bpy.data.materials:
        try:
            arbol = mat.node_tree
            if not arbol:
                continue
            for n in arbol.nodes:
                if n.type == 'BSDF_PRINCIPLED':
                    ent = n.inputs.get("Base Color")
                    if ent is not None and not ent.is_linked:
                        c = ent.default_value
                        mat.diffuse_color = (c[0], c[1], c[2], 1.0)
                    break
        except Exception:
            pass
    n = 0
    for pantalla in bpy.data.screens:
        for area in pantalla.areas:
            for espacio in area.spaces:
                if espacio.type == 'VIEW_3D':
                    try:
                        espacio.shading.color_type = 'MATERIAL'
                        area.tag_redraw()
                        n += 1
                    except Exception:
                        pass
    return n


def estado():
    """Estado de la interfaz y del modelo (para guardar en el JSON de script)."""
    actualizar()
    win = bpy.context.window
    pantalla = getattr(bpy.context, "screen", None)
    capa = getattr(bpy.context, "view_layer", None)
    act = capa.objects.active if capa is not None else None
    piezas = []
    for o in bpy.context.scene.objects:
        if o.type != 'MESH':
            continue
        me = o.data
        piezas.append({
            "nombre": o.name,
            "vertices": len(me.vertices),
            "caras": len(me.polygons),
            "triangulos": sum(max(0, len(p.vertices) - 2) for p in me.polygons),
            "materiales": [s.material.name for s in o.material_slots if s.material],
        })
    return {
        "version": bpy.app.version_string,
        "workspace": win.workspace.name if win and win.workspace else "",
        "pantalla": pantalla.name if pantalla else "",
        "modo": bpy.context.mode,
        "areas": [a.type for a in pantalla.areas] if pantalla else [],
        "activa": act.name if act else None,
        "seleccion": [o.name for o in bpy.context.selected_objects],
        "piezas": len(piezas),
        "triangulos": sum(p["triangulos"] for p in piezas),
        "materiales": [m.name for m in bpy.data.materials],
        "detalle": piezas,
    }


def interior(contenedor, pieza, tolerancia=0.0005):
    """Mide si 'pieza' queda en el contenedor sin cruzar su superficie.

    - dentro: fraccion de vertices de pieza dentro del solido del contenedor
      (rayo en diagonal, regla par/impar).
    - cruce_max: maxima penetracion (m) de un vertice de pieza dentro del
      solido, medida contra la cara mas cercana y su normal.
    - ok: True si ningun vertice penetra mas que 'tolerancia' (m).

    Una pieza en el hueco de una taza da dentro ~0 y cruce_max ~0 (no cruza
    la pared). Un cilindro que atraviesa la pared da cruce_max > 0.
    """
    actualizar()
    cont = bpy.data.objects[contenedor]
    pza = bpy.data.objects[pieza]
    malla = cont.data
    verts = [cont.matrix_world @ v.co for v in malla.vertices]
    polys = [tuple(p.vertices) for p in malla.polygons]
    bvh = BVHTree.FromPolygons(verts, polys)
    inv = cont.matrix_world.inverted()
    nrm = cont.matrix_world.to_3x3().inverted().transposed()
    direccion = Vector((0.983, 0.137, 0.121)).normalized()
    n = 0
    dentro = 0
    cruce = 0
    cruce_max = 0.0
    cruce_punto = None
    cruce_radio = None
    for v in pza.data.vertices:
        pw = pza.matrix_world @ v.co
        n += 1
        # dentro del solido: contar cruces de un rayo en diagonal
        origen = pw.copy()
        cruces = 0
        for _ in range(64):
            loc, nor, idx, dist = bvh.ray_cast(origen, direccion)
            if loc is None:
                break
            cruces += 1
            origen = loc + direccion * 1e-5
        if cruces % 2 == 1:
            dentro += 1
        # penetracion: vertice por detras de la cara mas cercana
        ok, loc, nor, idx = cont.closest_point_on_mesh(inv @ pw)
        if ok:
            nw = (nrm @ nor).normalized()
            d = (pw - (cont.matrix_world @ loc)).dot(nw)
            if d < 0.0:
                cruce += 1
                prof = -d
                if prof > cruce_max:
                    cruce_max = prof
                    cruce_punto = [round(pw.x, 4), round(pw.y, 4), round(pw.z, 4)]
                    cruce_radio = round(math.hypot(pw.x, pw.y), 4)
    return {
        "contenedor": contenedor,
        "pieza": pieza,
        "vertices": n,
        "dentro": round(dentro / float(n), 4) if n else 0.0,
        "fuera": round((n - dentro) / float(n), 4) if n else 0.0,
        "cruce_vertices": cruce,
        "cruce_max": round(cruce_max, 5),
        "cruce_max_mm": round(cruce_max * 1000.0, 3),
        "cruce_punto": cruce_punto,
        "cruce_radio": cruce_radio,
        "tolerancia": tolerancia,
        "ok": cruce_max <= tolerancia,
    }


def verificar(nombres=None):
    """Revisa las mallas de la escena (o de 'nombres'): vertices y aristas
    sueltas, huecos (aristas de borde), aristas no-manifold, normales
    inconsistentes o invertidas, suavizado y materiales.

    Devuelve {ok, objetos, piezas: [fila, ...]}; cada fila trae 'problemas'
    (lista de textos) y 'ok'. Una malla abierta a proposito (un plano) da
    'huecos' > 0: revisa si es intencional antes de marcarla como error.
    """
    actualizar()
    if nombres is None:
        objetos = [o for o in bpy.context.scene.objects if o.type == 'MESH']
    else:
        if isinstance(nombres, str):
            nombres = [nombres]
        objetos = [bpy.data.objects[n] for n in nombres if n in bpy.data.objects]
    filas = []
    todo_ok = True
    for o in objetos:
        me = o.data
        bm = bmesh.new()
        bm.from_mesh(me)
        bm.normal_update()
        mw = o.matrix_world

        def _pt(v):
            p = mw @ v.co
            return [round(p.x, 4), round(p.y, 4), round(p.z, 4)]

        def _mid(e):
            p = mw @ ((e.verts[0].co + e.verts[1].co) * 0.5)
            return [round(p.x, 4), round(p.y, 4), round(p.z, 4)]

        muestras = {"vertices_sueltos": [], "aristas_sueltas": [], "huecos": [],
                    "no_manifold": [], "normales_inconsistentes": []}
        for v in bm.verts:
            if not v.link_faces and len(muestras["vertices_sueltos"]) < 3:
                muestras["vertices_sueltos"].append(_pt(v))
        for e in bm.edges:
            k = len(e.link_faces)
            if k == 0 and len(muestras["aristas_sueltas"]) < 3:
                muestras["aristas_sueltas"].append(_mid(e))
            elif k == 1 and len(muestras["huecos"]) < 3:
                muestras["huecos"].append(_mid(e))
            elif k > 2 and len(muestras["no_manifold"]) < 3:
                muestras["no_manifold"].append(_mid(e))
            elif (k == 2 and not e.is_contiguous
                  and len(muestras["normales_inconsistentes"]) < 3):
                muestras["normales_inconsistentes"].append(_mid(e))
        vertices_sueltos = sum(1 for v in bm.verts if not v.link_faces)
        aristas_sueltas = sum(1 for e in bm.edges if len(e.link_faces) == 0)
        huecos = sum(1 for e in bm.edges if len(e.link_faces) == 1)
        no_manifold = sum(1 for e in bm.edges if len(e.link_faces) > 2)
        inconsistentes = sum(1 for e in bm.edges
                             if len(e.link_faces) == 2 and not e.is_contiguous)
        try:
            volumen = bm.calc_volume(signed=True)
        except Exception:
            volumen = 0.0
        bm.free()
        cerrada = huecos == 0 and no_manifold == 0 and len(me.polygons) > 0
        invertida = bool(cerrada and volumen < 0.0)
        caras = len(me.polygons)
        suaves = sum(1 for p in me.polygons if p.use_smooth)
        mats = [s.material.name if s.material else None for s in o.material_slots]
        sin_material = sum(1 for p in me.polygons
                           if not mats or p.material_index >= len(mats)
                           or mats[p.material_index] is None)
        triangulos = sum(max(0, len(p.vertices) - 2) for p in me.polygons)
        problemas = []
        if vertices_sueltos:
            problemas.append("%d vertices sueltos" % vertices_sueltos)
        if aristas_sueltas:
            problemas.append("%d aristas sueltas" % aristas_sueltas)
        if huecos:
            problemas.append("%d aristas de borde (huecos)" % huecos)
        if no_manifold:
            problemas.append("%d aristas no-manifold" % no_manifold)
        if inconsistentes:
            problemas.append("%d normales inconsistentes" % inconsistentes)
        if invertida:
            problemas.append("normales invertidas (volumen %.6f)" % volumen)
        if sin_material:
            problemas.append("%d caras sin material" % sin_material)
        ok = not problemas
        todo_ok = todo_ok and ok
        filas.append({
            "nombre": o.name,
            "ok": ok,
            "vertices": len(me.vertices),
            "caras": caras,
            "triangulos": triangulos,
            "volumen": round(volumen, 6),
            "cerrada": cerrada,
            "vertices_sueltos": vertices_sueltos,
            "aristas_sueltas": aristas_sueltas,
            "huecos": huecos,
            "no_manifold": no_manifold,
            "normales_inconsistentes": inconsistentes,
            "invertida": invertida,
            "suaves": suaves,
            "materiales": mats,
            "sin_material": sin_material,
            "modificadores": [m.name for m in o.modifiers],
            "muestras": muestras,
            "problemas": problemas,
        })
    return {"ok": todo_ok, "objetos": len(filas), "piezas": filas}


def _objeto_cerrado(nombre, bm, material=None, coleccion=None):
    """Pasa un bmesh a objeto nuevo: normales hacia afuera y caras suaves."""
    try:
        # Deja las normales consistentes: el abanico de un polo de torno()
        # puede quedar girado al reves respecto al resto de la malla (E7).
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    except Exception:
        pass
    bm.normal_update()
    try:
        if bm.calc_volume(signed=True) < 0:
            bmesh.ops.reverse_faces(bm, faces=bm.faces[:])
    except Exception:
        pass
    for f in bm.faces:
        f.smooth = True
    me = bpy.data.meshes.new(nombre)
    bm.to_mesh(me)
    bm.free()
    try:
        # Suavizado por angulo: los bordes vivos (borde de una taza, una
        # base plana) quedan duros y las curvas suaves, en vez de todo suave.
        me.set_sharp_from_angle(angle=math.radians(50.0))
    except Exception:
        pass
    ob = bpy.data.objects.new(nombre, me)
    (coleccion or bpy.context.scene.collection).objects.link(ob)
    if material:
        mat = bpy.data.materials.get(material) or bpy.data.materials.new(material)
        me.materials.append(mat)
        for p in me.polygons:
            p.material_index = 0
    actualizar()
    return ob


def torno(nombre, perfil, lados=64, material=None, coleccion=None):
    """Crea una pieza de revolucion lisa (torno) desde un perfil en r-z.

    perfil: lista de (r, z) desde un polo en el eje (r=0) hasta el otro polo
    en el eje (r=0), en orden. Gira alrededor del eje Z con 'lados' segmentos.
    Genera malla cerrada, caras suaves y normales hacia afuera.
    """
    lados = max(8, int(lados))
    if len(perfil) < 3:
        raise ValueError("el perfil necesita al menos 3 puntos (r, z)")
    bm = bmesh.new()
    anillos = []
    for (r, z) in perfil:
        r = float(r)
        z = float(z)
        if r <= 1e-9:
            anillos.append([bm.verts.new((0.0, 0.0, z))])
        else:
            fila = []
            for i in range(lados):
                a = 2.0 * math.pi * i / lados
                fila.append(bm.verts.new((r * math.cos(a), r * math.sin(a), z)))
            anillos.append(fila)
    for k in range(len(anillos) - 1):
        a, b = anillos[k], anillos[k + 1]
        if len(a) == 1 and len(b) == 1:
            continue
        if len(a) == 1:
            pole = a[0]
            for i in range(lados):
                try:
                    bm.faces.new((pole, b[i], b[(i + 1) % lados]))
                except ValueError:
                    pass
        elif len(b) == 1:
            pole = b[0]
            for i in range(lados):
                try:
                    bm.faces.new((a[i], a[(i + 1) % lados], pole))
                except ValueError:
                    pass
        else:
            for i in range(lados):
                try:
                    bm.faces.new((a[i], a[(i + 1) % lados],
                                  b[(i + 1) % lados], b[i]))
                except ValueError:
                    pass
    return _objeto_cerrado(nombre, bm, material, coleccion)


def toro(nombre, centro, radio_mayor, radio_menor, lados=48, anillo=16,
         material=None, plano="xz", coleccion=None):
    """Crea un toro (asa) con centro (x, y, z), radio mayor y radio menor.

    plano "xz": el aro queda de pie en el plano XZ (asa vista de frente);
    plano "xy": tumbado con el eje en Z. Malla cerrada y caras suaves.
    """
    lados = max(8, int(lados))
    anillo = max(6, int(anillo))
    cx, cy, cz = [float(c) for c in centro]
    R = float(radio_mayor)
    r = float(radio_menor)
    bm = bmesh.new()
    grid = []
    for i in range(lados):
        u = 2.0 * math.pi * i / lados
        fila = []
        for j in range(anillo):
            v = 2.0 * math.pi * j / anillo
            a = R + r * math.cos(v)
            b = r * math.sin(v)
            if str(plano).lower() == "xy":
                p = (cx + a * math.cos(u), cy + a * math.sin(u), cz + b)
            else:
                p = (cx + a * math.cos(u), cy + b, cz + a * math.sin(u))
            fila.append(bm.verts.new(p))
        grid.append(fila)
    for i in range(lados):
        for j in range(anillo):
            bm.faces.new((grid[i][j], grid[(i + 1) % lados][j],
                          grid[(i + 1) % lados][(j + 1) % anillo],
                          grid[i][(j + 1) % anillo]))
    return _objeto_cerrado(nombre, bm, material, coleccion)


def apoyo(pieza, soporte, tolerancia_mm=0.2, margen_inferior=0.002, tol_gap_mm=None):
    """Hueco/penetracion de la base de 'pieza' contra la superficie de 'soporte'.

    Para cada vertice de la pieza en su franja inferior (hasta
    `margen_inferior` sobre su z minima) mide la distancia contra la cara mas
    cercana del soporte: positiva = hueco (flota), negativa = penetracion
    (atraviesa la superficie). Es la medida que caza, por ejemplo, una
    galleta de fondo plano sobre un plato curvo, o un pie apoyado torcido.

    Devuelve min/max/medio en mm, el peor punto (mundo) y ok. Falla si
    penetracion_max > tolerancia_mm, o si tol_gap_mm se da y el hueco minimo
    (gap_min) supera ese umbral (pieza flotando).
    """
    actualizar()
    po = bpy.data.objects[pieza]
    so = bpy.data.objects[soporte]
    inv = so.matrix_world.inverted()
    nrm = so.matrix_world.to_3x3().inverted().transposed()
    l = lim(pieza)
    zmin = l["min"][2]
    gaps = []
    peor_d = None
    peor_punto = None
    for v in po.data.vertices:
        pw = po.matrix_world @ v.co
        if pw.z > zmin + margen_inferior:
            continue
        ok, loc, nor, idx = so.closest_point_on_mesh(inv @ pw)
        if not ok:
            continue
        nw = (nrm @ nor).normalized()
        d = (pw - (so.matrix_world @ loc)).dot(nw) * 1000.0
        gaps.append(d)
        if peor_d is None or d < peor_d:
            peor_d = d
            peor_punto = [round(pw.x, 4), round(pw.y, 4), round(pw.z, 4)]
    if not gaps:
        return {"pieza": pieza, "soporte": soporte, "ok": False,
                "error": "sin vertices base medibles"}
    pen = max(0.0, -min(gaps))
    gap_min = min(gaps)
    ok = pen <= float(tolerancia_mm)
    flota = False
    if tol_gap_mm is not None and gap_min > float(tol_gap_mm):
        ok = False
        flota = True
    return {"pieza": pieza, "soporte": soporte,
            "vertices_base": len(gaps),
            "gap_min_mm": round(gap_min, 3),
            "gap_max_mm": round(max(gaps), 3),
            "gap_medio_mm": round(sum(gaps) / float(len(gaps)), 3),
            "penetracion_max_mm": round(pen, 3),
            "punto_peor": peor_punto,
            "tolerancia_mm": tolerancia_mm,
            "tol_gap_mm": tol_gap_mm,
            "flota": flota,
            "ok": ok}


def rotacion_vista(azimut_deg=0.0, elevacion_deg=0.0):
    """Quaternion de camara para un azimut/elevacion dados.

    Convencion: azimut 0 = vista de frente (camara en -Y mirando a +Y),
    azimut 90 = desde la derecha (+X), elevacion 0 = horizonte,
    elevacion 90 = cenital. Elevacion se recorta a [-89, 89].
    """
    az = math.radians(float(azimut_deg))
    el = math.radians(max(-89.0, min(89.0, float(elevacion_deg))))
    dir_h = Vector((math.sin(az), -math.cos(az), 0.0))
    zaxis = (dir_h * math.cos(el) + Vector((0.0, 0.0, 1.0)) * math.sin(el)).normalized()
    if abs(zaxis.z) > 0.999:
        xaxis = Vector((1.0, 0.0, 0.0))
    else:
        xaxis = Vector((0.0, 0.0, 1.0)).cross(zaxis).normalized()
    yaxis = zaxis.cross(xaxis).normalized()
    m = Matrix.Identity(3)
    m.col[0] = xaxis
    m.col[1] = yaxis
    m.col[2] = zaxis
    return m.to_quaternion()


def poner_vista(azimut=0.0, elevacion=0.0, distancia=0.5,
                objetivo=(0.0, 0.0, 0.05), perspectiva="PERSP"):
    """Fija la vista en todas las areas VIEW_3D. Devuelve cuantas toco.

    Ojo: el area principal suele estar en modo CONSOLA mientras corre un
    script por `hacer.py`; hace falta otra area VIEW_3D visible (pantalla
    dividida) para que tenga efecto. La accion `vista` de hacer.py usa en
    su lugar pasos de orbita Numpad desde el frente, que si funcionan a
    pantalla completa.
    """
    actualizar()
    q = rotacion_vista(azimut, elevacion)
    persp = str(perspectiva or "PERSP").upper()
    if persp not in ("PERSP", "ORTHO", "CAMERA"):
        persp = "PERSP"
    n = 0
    pantallas = [bpy.context.screen] if getattr(bpy.context, "screen", None) else list(bpy.data.screens)
    for pantalla in pantallas:
        for area in pantalla.areas:
            if area.type != 'VIEW_3D':
                continue
            espacio = next((s for s in area.spaces if s.type == 'VIEW_3D'), None)
            if espacio is None:
                continue
            rv = espacio.region_3d
            rv.view_rotation = q
            rv.view_location = Vector(objetivo)
            rv.view_distance = float(distancia)
            rv.view_perspective = persp
            area.tag_redraw()
            n += 1
    return n


def vista_objeto(nombre, azimut=35.0, elevacion=20.0, margen=1.35,
                 perspectiva="PERSP"):
    """Pone la vista centrada en una pieza, con margen sobre su caja."""
    l = lim(nombre)
    centro = Vector(((l["min"][0] + l["max"][0]) / 2.0,
                     (l["min"][1] + l["max"][1]) / 2.0,
                     (l["min"][2] + l["max"][2]) / 2.0))
    radio = Vector(l["tam"]).length / 2.0
    persp = str(perspectiva or "PERSP").upper()
    if persp == "ORTHO":
        distancia = max(0.01, radio * 2.0 * float(margen))
    else:
        distancia = max(0.01, radio / math.sin(math.radians(25.0)) * float(margen))
    n = poner_vista(azimut, elevacion, distancia, tuple(centro), persp)
    return {"areas": n, "objeto": nombre, "centro": [round(c, 4) for c in centro],
            "radio": round(radio, 4), "distancia": round(distancia, 4)}


def fraccion_dentro(pieza, contenedor):
    """Fraccion de vertices de `pieza` dentro del solido de `contenedor`.

    Prueba de union soldada/encajada: una pieza bien unida tiene vertices
    dentro de la otra; una flotante o apenas rozando, ninguno. (Para un
    apoyo que solo toca la superficie sin penetrar, usa apoyo().)
    """
    actualizar()
    po = bpy.data.objects[pieza]
    co = bpy.data.objects[contenedor]
    verts = [co.matrix_world @ v.co for v in co.data.vertices]
    polys = [tuple(p.vertices) for p in co.data.polygons]
    bvh = BVHTree.FromPolygons(verts, polys)
    direccion = Vector((0.983, 0.137, 0.121)).normalized()
    dentro = 0
    total = 0
    for v in po.data.vertices:
        pw = po.matrix_world @ v.co
        origen = pw.copy()
        cruces = 0
        for _ in range(64):
            loc, nor, idx, dist = bvh.ray_cast(origen, direccion)
            if loc is None:
                break
            cruces += 1
            origen = loc + direccion * 1e-5
        total += 1
        if cruces % 2 == 1:
            dentro += 1
    return {"pieza": pieza, "contenedor": contenedor, "dentro": dentro,
            "total": total, "fraccion": round(dentro / float(total), 3) if total else 0.0}


def resumen_verificar(nombres=None):
    """verificar() compacto: solo las piezas con problemas."""
    v = verificar(nombres)
    return {"ok": v["ok"], "piezas": v["objetos"],
            "con_problemas": [{"nombre": p["nombre"], "problemas": p["problemas"]}
                              for p in v["piezas"] if p["problemas"]]}


def _centro_lim(nombre):
    l = lim(nombre)
    return [(l["min"][i] + l["max"][i]) / 2.0 for i in range(3)]


def auditar(apoyos=(), uniones=(), centros=(), grupos_altura=(), interiores=(),
            rotaciones=(), verificar_mallas=True, tol_apoyo_mm=0.2,
            tol_centro_mm=1.0, tol_altura_mm=0.5, tol_rot_deg=0.5,
            min_fraccion_union=0.001):
    """Barrido atomico de deteccion: devuelve SOLO las anomalias.

    Cada entrada es un chequeo independiente y barato ( numeros, sin imagen):
      apoyos: [(pieza, soporte)] -> apoyo(), flag si penetra > tol_apoyo_mm
      uniones: [(pieza, contenedor)] -> fraccion_dentro(), flag si ningun
               vertice de la pieza queda dentro del otro (union flotante)
      centros: [(a, b)] o [(a, b, tol_mm)] o [(a, b, tol_mm, ejes)] -> flag si
               los centros por lim() difieren en los ejes pedidos mas que la
               tolerancia (por defecto solo X/Y, la alineacion horizontal;
               las piezas apiladas difieren en Z por diseño)
      grupos_altura: [[nombres...]] -> flag si el zmin del grupo varia mas
               que tol_altura_mm (una pieza hundida/flotante entre pares)
      interiores: [(contenedor, pieza)] -> interior(), flag si no ok
      rotaciones: [nombres] -> flag si algun eje supera tol_rot_deg
    verificar_mallas: incluye el resumen de verificar() (solo fallos).
    Devuelve {"ok", "anomalias": [...], "evaluados": {tipo: n}}.
    """
    def _como_pares(valor):
        # Acepta [[a, b], ...] y tambien una sola pareja [a, b] (planes a mano)
        valor = list(valor or ())
        if valor and isinstance(valor[0], str):
            return [valor]
        return valor

    apoyos = _como_pares(apoyos)
    uniones = _como_pares(uniones)
    centros = _como_pares(centros)
    interiores = _como_pares(interiores)
    if grupos_altura and isinstance(list(grupos_altura)[0], str):
        grupos_altura = [list(grupos_altura)]
    anomalias = []
    evaluados = {"apoyos": 0, "uniones": 0, "centros": 0, "grupos_altura": 0,
                 "interiores": 0, "rotaciones": 0, "mallas": 0}
    for par in apoyos or ():
        evaluados["apoyos"] += 1
        r = apoyo(par[0], par[1], tolerancia_mm=tol_apoyo_mm)
        if not r.get("ok"):
            anomalias.append({"tipo": "apoyo", "pieza": par[0], "soporte": par[1],
                              "penetracion_max_mm": r.get("penetracion_max_mm"),
                              "gap_min_mm": r.get("gap_min_mm"),
                              "punto": r.get("punto_peor")})
    for par in uniones or ():
        evaluados["uniones"] += 1
        f = fraccion_dentro(par[0], par[1])
        if f["dentro"] == 0 or f["fraccion"] < min_fraccion_union:
            anomalias.append({"tipo": "union", "pieza": par[0],
                              "contenedor": par[1], "dentro": f["dentro"],
                              "total": f["total"], "fraccion": f["fraccion"]})
    for par in centros or ():
        evaluados["centros"] += 1
        tol = float(par[2]) if len(par) > 2 else tol_centro_mm
        # Por defecto solo X/Y: las piezas apiladas difieren en Z por diseño.
        # Ejes a comparar: par[3] ("xy" defecto, "xyz" todo, "x", "y", "z").
        ejes_txt = str(par[3]).lower() if len(par) > 3 else "xy"
        indices = [i for i, e in enumerate("xyz") if e in ejes_txt] or [0, 1]
        ca, cb = _centro_lim(par[0]), _centro_lim(par[1])
        dif = [round(abs(ca[i] - cb[i]) * 1000.0, 2) for i in range(3)]
        if max(dif[i] for i in indices) > tol:
            anomalias.append({"tipo": "centro", "a": par[0], "b": par[1],
                              "ejes": ejes_txt, "dif_mm": dif,
                              "max_mm": max(dif[i] for i in indices)})
    for grupo in grupos_altura or ():
        evaluados["grupos_altura"] += 1
        zmins = {}
        for n in grupo:
            zmins[n] = lim(n)["min"][2]
        dispersion = (max(zmins.values()) - min(zmins.values())) * 1000.0 if zmins else 0.0
        if dispersion > tol_altura_mm:
            anomalias.append({"tipo": "altura_grupo",
                              "zmin_mm": {n: round(z * 1000.0, 2) for n, z in zmins.items()},
                              "dispersion_mm": round(dispersion, 2)})
    for par in interiores or ():
        evaluados["interiores"] += 1
        r = interior(par[0], par[1])
        if not r.get("ok"):
            anomalias.append({"tipo": "interior", "contenedor": par[0],
                              "pieza": par[1],
                              "cruce_max_mm": r.get("cruce_max_mm"),
                              "cruce_vertices": r.get("cruce_vertices"),
                              "punto": r.get("cruce_punto")})
    for nombre in rotaciones or ():
        evaluados["rotaciones"] += 1
        ob = bpy.data.objects[nombre]
        grados = [round(math.degrees(ob.rotation_euler[i]), 2) for i in range(3)]
        if max(abs(g) for g in grados) > tol_rot_deg:
            anomalias.append({"tipo": "rotacion", "pieza": nombre, "grados": grados})
    if verificar_mallas:
        evaluados["mallas"] = 1
        rv = resumen_verificar()
        if not rv["ok"]:
            anomalias.append({"tipo": "malla", "piezas_con_problemas": rv["con_problemas"]})
    return {"ok": not anomalias, "anomalias": anomalias, "evaluados": evaluados}


# --- helpers de construccion por restriccion (preventivos) ---

def apoyar_en(pieza, soporte, margen_mm=0.0):
    """Mueve pieza para que su base (z min) quede sobre la cara superior (z max) del soporte."""
    actualizar()
    po = bpy.data.objects[pieza]
    lz = lim(pieza)["min"][2]
    sz = lim(soporte)["max"][2]
    delta = (sz + float(margen_mm) / 1000.0) - lz
    po.location.z += delta
    actualizar()
    return {"pieza": pieza, "soporte": soporte, "delta_z_mm": round(delta * 1000.0, 4)}


def centrar_en(pieza, referencia, ejes="xy", marco=None):
    """Centra pieza sobre referencia en los ejes indicados.

    ejes: combinacion de 'x','y','z' (defecto 'xy').
    marco: nombre de objeto cuyas ejes locales definen el marco; si es None usa mundo.
    Devuelve el delta aplicado en mm (mundo).
    """
    actualizar()
    po = bpy.data.objects[pieza]
    ejes_txt = str(ejes).lower()
    indices = [i for i, e in enumerate("xyz") if e in ejes_txt]
    cp = _centro_lim(pieza)
    cr = _centro_lim(referencia)
    delta_mundo = [0.0, 0.0, 0.0]
    if marco is None:
        for i in indices:
            delta_mundo[i] = cr[i] - cp[i]
    else:
        mo = bpy.data.objects[marco]
        rot = mo.matrix_world.to_3x3().normalized()
        inv = rot.inverted()
        local_p = inv @ Vector(cp)
        local_r = inv @ Vector(cr)
        local_delta = Vector((0.0, 0.0, 0.0))
        for i in indices:
            local_delta[i] = local_r[i] - local_p[i]
        dm = rot @ local_delta
        delta_mundo = [dm.x, dm.y, dm.z]
    po.location.x += delta_mundo[0]
    po.location.y += delta_mundo[1]
    po.location.z += delta_mundo[2]
    actualizar()
    return {"pieza": pieza, "referencia": referencia, "ejes": ejes_txt,
            "marco": marco, "delta_mm": [round(d * 1000.0, 4) for d in delta_mundo]}


def orientar_eje(pieza, eje_local="Z", direccion=(0.0, 0.0, 1.0)):
    """Rota la pieza para que su eje local apunte en direccion (mundo)."""
    actualizar()
    po = bpy.data.objects[pieza]
    idx = {"X": 0, "Y": 1, "Z": 2}.get(str(eje_local).upper(), 2)
    local = Vector((1, 0, 0)) if idx == 0 else Vector((0, 1, 0)) if idx == 1 else Vector((0, 0, 1))
    target = Vector((float(direccion[0]), float(direccion[1]), float(direccion[2])))
    if target.length < 1e-9:
        raise ValueError("direccion nula")
    target.normalize()
    rot_actual = po.matrix_world.to_3x3().normalized()
    eje_mundo = (rot_actual @ local).normalized()
    q = eje_mundo.rotation_difference(target)
    po.rotation_euler = (q.to_matrix() @ rot_actual).to_euler(po.rotation_mode)
    actualizar()
    rot2 = po.matrix_world.to_3x3().normalized()
    eje2 = (rot2 @ local).normalized()
    ang = math.degrees(math.acos(max(-1.0, min(1.0, eje2.dot(target)))))
    return {"pieza": pieza, "eje_local": str(eje_local).upper(),
            "direccion": [round(target.x, 4), round(target.y, 4), round(target.z, 4)],
            "residuo_deg": round(ang, 4)}


def suavizar(nombre, angulo_deg=50):
    """Sombreado suave compatible con Blender 4/5."""
    actualizar()
    o = bpy.data.objects[nombre]
    bpy.context.view_layer.objects.active = o
    o.select_set(True)
    try:
        bpy.ops.object.shade_auto_smooth(use_auto_smooth=True, angle=math.radians(float(angulo_deg)))
    except TypeError:
        # Blender 5.x variantes
        try:
            bpy.ops.object.shade_auto_smooth(angle=math.radians(float(angulo_deg)))
        except Exception:
            bpy.ops.object.shade_smooth()
            if hasattr(o.data, "use_auto_smooth"):
                o.data.use_auto_smooth = True
                o.data.auto_smooth_angle = math.radians(float(angulo_deg))
    o.select_set(False)
    return {"nombre": nombre, "angulo_deg": float(angulo_deg)}


def encajar(pieza, contenedor, eje_local="X", signo=-1, margen_mm=3.0, max_mm=30.0):
    """Mueve la pieza a lo largo de un eje local hasta encajar en el contenedor.

    Busca el vertice de la pieza mas cercano a la superficie del contenedor y
    la desplaza (eje local, sentido `signo`) para que penetre `margen_mm`.
    Util para uniones por cuello (mango->cabeza) sin empuje ad hoc.
    """
    actualizar()
    po = bpy.data.objects[pieza]
    co = bpy.data.objects[contenedor]
    # distancia minima pieza->contenedor
    verts_c = [co.matrix_world @ v.co for v in co.data.vertices]
    polys_c = [tuple(p.vertices) for p in co.data.polygons]
    bvh = BVHTree.FromPolygons(verts_c, polys_c)
    mejor = None
    for v in po.data.vertices:
        pw = po.matrix_world @ v.co
        _loc, _nor, _idx, dist = bvh.find_nearest(pw)
        if dist is not None and (mejor is None or dist < mejor):
            mejor = dist
    if mejor is None:
        return {"pieza": pieza, "contenedor": contenedor, "ok": False, "error": "sin distancia"}
    despl_mm = min(float(max_mm), mejor * 1000.0 + float(margen_mm))
    idx = {"X": 0, "Y": 1, "Z": 2}.get(str(eje_local).upper(), 0)
    eje = Vector((1, 0, 0)) if idx == 0 else Vector((0, 1, 0)) if idx == 1 else Vector((0, 0, 1))
    rot = po.matrix_world.to_3x3().normalized()
    dir_mundo = (rot @ eje).normalized() * (1.0 if signo >= 0 else -1.0)
    po.location += dir_mundo * (despl_mm / 1000.0)
    actualizar()
    f = fraccion_dentro(pieza, contenedor)
    return {"pieza": pieza, "contenedor": contenedor, "eje_local": str(eje_local).upper(),
            "despl_mm": round(despl_mm, 3), "fraccion_dentro": f}
