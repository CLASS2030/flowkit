"""Auditoria de modelo (modulo opcional, no integrado al nucleo de FlowKit).

Corre una lista declarada de relaciones del modelo (manifiesto JSON) y devuelve
SOLO anomalias, con nivel (fallo/debil) y una sugerencia de encuadre para la
camara. Pensado para verificacion final atomica: numeros primero, imagen solo
sobre lo marcado.

No depende de otra IA. Se ejecuta dentro de Blender (via hacer.py accion
ejecutar / script) o como modulo importado.

Manifiesto v1 (compatible):
{
  "piezas": ["Taza_Cuerpo", "Taza_Plato", ...],
  "relaciones": [ {"tipo": "apoyo", ...}, ... ],
  "tolerancias": {...}
}

Manifiesto v2 (spec declarada, recomendada):
{
  "version": 2,
  "modelo": {"nombre": "cuchara", "arriba": [0,0,1], "frente": [1,0,0]},
  "piezas": [{"nombre": "Cuchara_Mango", "rol": "mango"}, ...]  (o strings como v1)
  "landmarks": {"cuello": [x,y,z], "punta": "Empty_Punta"},   (coord o nombre de objeto/empty)
  "relaciones": [ ... ],
  "tolerancias": {...},
  "baseline": { ... }  (opcional: medidas aprobadas)
}

    {"tipo": "orientacion", "pieza": "Brazo", "eje_local": "Z",
     "direccion_esperada": [0,0,1], "tol_deg": 2},
    {"tipo": "angulo_entre", "a": "Antebrazo", "eje_a": "Y", "b": "Brazo",
     "eje_b": "Y", "esperado_deg": 45, "tol_deg": 3},
    {"tipo": "offset", "a": "Asa", "b": "Taza", "delta_esperado_mm": [0,0,10],
     "tol_mm": 1},
    {"tipo": "articulacion", "pieza": "Antebrazo", "padre": "Brazo",
     "pivote": [0,0,0], "eje_local": "Y", "tol_pivote_mm": 1.5, "tol_eje_deg": 2,
     "rango_deg": [-30, 120]}

Niveles:
- fallo: defecto claro (penetra, no toca, falta pieza, cruce, desalineado,
  orientacion/angulo/offset/pivote fuera de tolerancia).
- debil: pasa el minimo pero es sospechoso (union con muy poca fraccion dentro,
  contacto justo en el borde). Requiere confirmacion visual focal.
- aviso: candidato no declarado (piezas cercanas sin relacion conocida).

Nota: sin "intencion declarada" no hay pose correcta verificable; las relaciones
de pose/orientacion codifican esa intencion de forma determinista.
"""

import json
import math
import os

# blender_util se importa en tiempo de uso (dentro de Blender).
bu = None


def _bu():
    global bu
    if bu is None:
        import blender_util as _bu_mod
        bu = _bu_mod
    return bu


def _cargar(manifiesto):
    if isinstance(manifiesto, dict):
        return manifiesto
    with open(manifiesto, "r", encoding="utf-8") as f:
        return json.load(f)


def _tol(manifiesto, nombre, defecto):
    return float((manifiesto.get("tolerancias") or {}).get(nombre, defecto))


def _nombres_piezas(manifiesto):
    """Acepta piezas como strings (v1) o como objetos {nombre, rol, ...} (v2)."""
    res = []
    for p in manifiesto.get("piezas") or []:
        if isinstance(p, str):
            res.append(p)
        elif isinstance(p, dict) and p.get("nombre"):
            res.append(p["nombre"])
    return res


def _resolver_punto(valor, manifiesto=None):
    """Resuelve un punto 3D desde: [x,y,z], {'objeto'/'empty': nombre}, o nombre de landmark."""
    import bpy
    from mathutils import Vector
    if valor is None:
        return None
    if isinstance(valor, (list, tuple)) and len(valor) == 3:
        return Vector((float(valor[0]), float(valor[1]), float(valor[2])))
    if isinstance(valor, dict):
        nombre = valor.get("objeto") or valor.get("empty") or valor.get("nombre")
        if nombre:
            ob = bpy.data.objects[nombre]
            return ob.matrix_world.translation.copy()
    if isinstance(valor, str):
        # primero landmark declarado
        lm = (manifiesto or {}).get("landmarks") or {}
        if valor in lm:
            return _resolver_punto(lm[valor], manifiesto)
        # si no, nombre de objeto/empty de la escena
        if valor in bpy.data.objects:
            ob = bpy.data.objects[valor]
            return ob.matrix_world.translation.copy()
    raise ValueError("No se pudo resolver punto: %r" % (valor,))


def _existe(nombre):
    import bpy
    return nombre in bpy.data.objects


def _sugerencia_captura(nombre):
    """Centro y radio para encuadrar la pieza marcada (para capturar_plan/vista_objeto)."""
    try:
        b = _bu()
        l = b.lim(nombre)
        centro = [(l["min"][i] + l["max"][i]) / 2.0 for i in range(3)]
        radio = max((l["max"][i] - l["min"][i]) for i in range(3)) / 2.0
        return {"objeto": nombre, "centro": [round(c, 4) for c in centro],
                "radio": round(radio, 4)}
    except Exception:
        return {"objeto": nombre}


def _distancia_superficies(a, b):
    """Distancia minima aproximada muestreando vertices de a contra la superficie de b."""
    import bpy
    from mathutils.bvhtree import BVHTree
    oa = bpy.data.objects[a]
    ob = bpy.data.objects[b]
    verts_b = [ob.matrix_world @ v.co for v in ob.data.vertices]
    polys_b = [tuple(p.vertices) for p in ob.data.polygons]
    bvh = BVHTree.FromPolygons(verts_b, polys_b)
    mejor = None
    for v in oa.data.vertices:
        pw = oa.matrix_world @ v.co
        _loc, _nor, _idx, dist = bvh.find_nearest(pw)
        if dist is not None and (mejor is None or dist < mejor):
            mejor = dist
    return round(mejor * 1000.0, 3) if mejor is not None else None


def _eje_local(nombre, eje):
    """Eje local (X/Y/Z o vector de 3) de un objeto, en coordenadas mundo."""
    import bpy
    from mathutils import Vector
    ob = bpy.data.objects[nombre]
    rot = ob.matrix_world.to_3x3().normalized()
    if isinstance(eje, str):
        eje = eje.strip().upper()
        idx = {"X": 0, "Y": 1, "Z": 2}.get(eje)
        if idx is None:
            raise ValueError("eje_local invalido: %r (usa X, Y, Z o [x,y,z])" % (eje,))
        v = rot @ Vector((1, 0, 0) if idx == 0 else (0, 1, 0) if idx == 1 else (0, 0, 1))
    else:
        v = rot @ Vector((float(eje[0]), float(eje[1]), float(eje[2])))
    if v.length < 1e-9:
        return Vector((0, 0, 1))
    return v.normalized()


def _angulo_entre(v1, v2):
    from mathutils import Vector
    a = Vector(v1).normalized()
    b = Vector(v2).normalized()
    # clamp por redondeo numerico
    dot = max(-1.0, min(1.0, a.dot(b)))
    return math.degrees(math.acos(dot))


def _fraccion_dentro(a, b):
    return _bu().fraccion_dentro(a, b)


def _pares_declarados(manifiesto):
    pares = set()
    for r in manifiesto.get("relaciones") or []:
        t = r.get("tipo")
        if t in ("apoyo", "interior"):
            pares.add(tuple(sorted((r.get("pieza", ""), r.get("soporte") or r.get("contenedor", "")))))
        elif t == "union":
            pares.add(tuple(sorted((r.get("pieza", ""), r.get("contenedor", "")))))
        elif t == "centro":
            pares.add(tuple(sorted((r.get("a", ""), r.get("b", "")))))
        elif t == "mismo_nivel":
            grupo = list(r.get("piezas") or [])
            for i in range(len(grupo)):
                for j in range(i + 1, len(grupo)):
                    pares.add(tuple(sorted((grupo[i], grupo[j]))))
    return pares


def _cajas_cercanas(nombres, cerca_mm):
    """Pares de mallas con bbox a menos de cerca_mm (candidatos a contacto no declarado)."""
    b = _bu()
    info = []
    for n in nombres:
        try:
            l = b.lim(n)
            info.append((n, l["min"], l["max"]))
        except Exception:
            pass
    pares = []
    umbral = cerca_mm / 1000.0
    for i in range(len(info)):
        na, a0, a1 = info[i]
        for j in range(i + 1, len(info)):
            nb, b0, b1 = info[j]
            # distancia entre cajas (0 si se solapan)
            dx = max(a0[0] - b1[0], b0[0] - a1[0], 0.0)
            dy = max(a0[1] - b1[1], b0[1] - a1[1], 0.0)
            dz = max(a0[2] - b1[2], b0[2] - a1[2], 0.0)
            d = math.sqrt(dx * dx + dy * dy + dz * dz)
            if d <= umbral:
                pares.append((na, nb, round(d * 1000.0, 3)))
    return pares


def auditar_manifiesto(manifiesto, descubrir_cercanos=True):
    """Ejecuta el manifiesto y devuelve solo anomalias + avisos.

    devuelve: {ok, anomalias, avisos, evaluados, piezas_faltantes}
    - anomalias: fallos/debiles (requieren accion o confirmacion)
    - avisos: contactos cercanos no declarados (revisar, no necesariamente error)
    """
    m = _cargar(manifiesto)
    b = _bu()
    anomalias = []
    avisos = []
    evaluados = {"apoyos": 0, "uniones": 0, "centros": 0, "grupos_altura": 0,
                 "interiores": 0, "rotaciones": 0, "orientaciones": 0,
                 "angulos": 0, "offsets": 0, "articulaciones": 0, "piezas": 0}

    tol_apoyo = _tol(m, "apoyo_mm", 0.2)
    tol_gap = _tol(m, "apoyo_gap_mm", 1.0)
    tol_centro = _tol(m, "centro_mm", 1.0)
    tol_altura = _tol(m, "altura_mm", 0.5)
    tol_rot = _tol(m, "rot_deg", 0.5)
    union_min = _tol(m, "union_min_fraccion", 0.001)
    union_debil = _tol(m, "union_debil_fraccion", 0.05)
    cerca_mm = _tol(m, "cerca_mm", 5.0)

    # 0) piezas declaradas que deben existir
    piezas = _nombres_piezas(m)
    piezas_faltantes = []
    for n in piezas:
        evaluados["piezas"] += 1
        if not _existe(n):
            piezas_faltantes.append(n)
            anomalias.append({"nivel": "fallo", "tipo": "pieza_faltante", "pieza": n,
                              "motivo": "declarada en manifiesto pero no existe en la escena"})

    def falta(n):
        return (n in piezas_faltantes) or (not _existe(n))

    # 1) relaciones declaradas
    for r in m.get("relaciones") or []:
        t = r.get("tipo")

        if t == "apoyo":
            pieza, soporte = r["pieza"], r["soporte"]
            evaluados["apoyos"] += 1
            if falta(pieza) or falta(soporte):
                anomalias.append({"nivel": "fallo", "tipo": "apoyo", "pieza": pieza,
                                  "soporte": soporte, "motivo": "pieza ausente"})
                continue
            tol_gap_r = float(r.get("tol_gap_mm", tol_gap))
            res = b.apoyo(pieza, soporte, tolerancia_mm=tol_apoyo, tol_gap_mm=tol_gap_r)
            if not res.get("ok"):
                anomalias.append({"nivel": "fallo", "tipo": "apoyo", "pieza": pieza,
                                  "soporte": soporte,
                                  "penetracion_max_mm": res.get("penetracion_max_mm"),
                                  "gap_min_mm": res.get("gap_min_mm"),
                                  "flota": res.get("flota"),
                                  "punto": res.get("punto_peor"),
                                  "captura": _sugerencia_captura(pieza)})

        elif t == "union":
            pieza, cont = r["pieza"], r["contenedor"]
            evaluados["uniones"] += 1
            if falta(pieza) or falta(cont):
                anomalias.append({"nivel": "fallo", "tipo": "union", "pieza": pieza,
                                  "contenedor": cont, "motivo": "pieza ausente"})
                continue
            f = _fraccion_dentro(pieza, cont)
            f_inv = _fraccion_dentro(cont, pieza)
            dist = _distancia_superficies(pieza, cont)
            dentro = f["dentro"]
            fr = f["fraccion"]
            # calidad: falla si no hay contacto real en ningun sentido
            sin_contacto = (dentro == 0 or fr < union_min) and (f_inv["dentro"] == 0 or f_inv["fraccion"] < union_min)
            debil = (not sin_contacto) and (fr < union_debil and f_inv["fraccion"] < union_debil)
            base = {"tipo": "union", "pieza": pieza, "contenedor": cont,
                    "dentro": dentro, "total": f["total"], "fraccion": fr,
                    "dentro_inverso": f_inv["dentro"], "total_inverso": f_inv["total"],
                    "fraccion_inversa": f_inv["fraccion"],
                    "dist_min_mm": dist, "captura": _sugerencia_captura(pieza)}
            if sin_contacto:
                base.update({"nivel": "fallo", "motivo": "sin contacto real (flotante/separado)"})
                anomalias.append(base)
            elif debil:
                base.update({"nivel": "debil", "motivo": "contacto muy escaso (union debil, confirmar)"})
                anomalias.append(base)

        elif t == "centro":
            a, c = r["a"], r["b"]
            evaluados["centros"] += 1
            if falta(a) or falta(c):
                anomalias.append({"nivel": "fallo", "tipo": "centro", "a": a, "b": c,
                                  "motivo": "pieza ausente"})
                continue
            tol = float(r.get("tol_mm", tol_centro))
            ejes_txt = str(r.get("ejes", "xy")).lower()
            indices = [i for i, e in enumerate("xyz") if e in ejes_txt] or [0, 1]
            ca, cb = b._centro_lim(a), b._centro_lim(c)
            dif = [round(abs(ca[i] - cb[i]) * 1000.0, 2) for i in range(3)]
            max_d = max(dif[i] for i in indices)
            if max_d > tol:
                anomalias.append({"nivel": "fallo", "tipo": "centro", "a": a, "b": c,
                                  "ejes": ejes_txt, "dif_mm": dif, "max_mm": max_d,
                                  "captura": _sugerencia_captura(a)})

        elif t == "mismo_nivel":
            grupo = list(r.get("piezas") or [])
            evaluados["grupos_altura"] += 1
            aus = [n for n in grupo if falta(n)]
            if aus:
                anomalias.append({"nivel": "fallo", "tipo": "mismo_nivel", "piezas": grupo,
                                  "motivo": "pieza ausente", "ausentes": aus})
                continue
            zmins = {n: b.lim(n)["min"][2] for n in grupo}
            dispersion = (max(zmins.values()) - min(zmins.values())) * 1000.0 if zmins else 0.0
            tol = float(r.get("tol_mm", tol_altura))
            if dispersion > tol:
                anomalias.append({"nivel": "fallo", "tipo": "mismo_nivel",
                                  "zmin_mm": {n: round(z * 1000.0, 2) for n, z in zmins.items()},
                                  "dispersion_mm": round(dispersion, 2),
                                  "captura": _sugerencia_captura(grupo[0])})

        elif t == "interior":
            cont, pieza = r["contenedor"], r["pieza"]
            evaluados["interiores"] += 1
            if falta(cont) or falta(pieza):
                anomalias.append({"nivel": "fallo", "tipo": "interior", "contenedor": cont,
                                  "pieza": pieza, "motivo": "pieza ausente"})
                continue
            res = b.interior(cont, pieza)
            if not res.get("ok"):
                anomalias.append({"nivel": "fallo", "tipo": "interior", "contenedor": cont,
                                  "pieza": pieza,
                                  "cruce_max_mm": res.get("cruce_max_mm"),
                                  "cruce_vertices": res.get("cruce_vertices"),
                                  "punto": res.get("cruce_punto"),
                                  "captura": _sugerencia_captura(pieza)})

        elif t == "rotacion_cero":
            nombre = r["pieza"]
            evaluados["rotaciones"] += 1
            if falta(nombre):
                anomalias.append({"nivel": "fallo", "tipo": "rotacion_cero", "pieza": nombre,
                                  "motivo": "pieza ausente"})
                continue
            import bpy
            ob = bpy.data.objects[nombre]
            grados = [round(math.degrees(ob.rotation_euler[i]), 2) for i in range(3)]
            tol = float(r.get("tol_deg", tol_rot))
            if max(abs(g) for g in grados) > tol:
                anomalias.append({"nivel": "fallo", "tipo": "rotacion_cero", "pieza": nombre,
                                  "grados": grados, "captura": _sugerencia_captura(nombre)})

        elif t == "orientacion":
            nombre = r["pieza"]
            evaluados["orientaciones"] += 1
            if falta(nombre):
                anomalias.append({"nivel": "fallo", "tipo": "orientacion", "pieza": nombre,
                                  "motivo": "pieza ausente"})
                continue
            eje_local = r.get("eje_local", "Z")
            esperado = r.get("direccion_esperada", [0, 0, 1])
            tol = float(r.get("tol_deg", tol_rot))
            real = _eje_local(nombre, eje_local)
            ang = _angulo_entre(real, esperado)
            if ang > tol:
                anomalias.append({"nivel": "fallo", "tipo": "orientacion", "pieza": nombre,
                                  "eje_local": eje_local,
                                  "direccion_esperada": list(esperado),
                                  "direccion_real": [round(real.x, 4), round(real.y, 4), round(real.z, 4)],
                                  "angulo_deg": round(ang, 3), "tol_deg": tol,
                                  "captura": _sugerencia_captura(nombre)})

        elif t == "angulo_entre":
            a, c = r["a"], r["b"]
            evaluados["angulos"] += 1
            if falta(a) or falta(c):
                anomalias.append({"nivel": "fallo", "tipo": "angulo_entre", "a": a, "b": c,
                                  "motivo": "pieza ausente"})
                continue
            eje_a = r.get("eje_a", "Z")
            eje_b = r.get("eje_b", "Z")
            esperado = float(r.get("esperado_deg", 0.0))
            tol = float(r.get("tol_deg", tol_rot))
            va = _eje_local(a, eje_a)
            vb = _eje_local(c, eje_b)
            real = _angulo_entre(va, vb)
            delta = abs(real - esperado)
            # normalizar por si el sentido opuesto es el esperado (ejes simetricos)
            delta_alt = abs((180.0 - real) - esperado)
            delta = min(delta, delta_alt)
            if delta > tol:
                anomalias.append({"nivel": "fallo", "tipo": "angulo_entre", "a": a, "b": c,
                                  "eje_a": eje_a, "eje_b": eje_b,
                                  "esperado_deg": esperado, "angulo_real_deg": round(real, 3),
                                  "delta_deg": round(delta, 3), "tol_deg": tol,
                                  "captura": _sugerencia_captura(a)})

        elif t == "offset":
            a, c = r["a"], r["b"]
            evaluados["offsets"] += 1
            if falta(a) or falta(c):
                anomalias.append({"nivel": "fallo", "tipo": "offset", "a": a, "b": c,
                                  "motivo": "pieza ausente"})
                continue
            esperado = r.get("delta_esperado_mm", [0, 0, 0])
            tol = float(r.get("tol_mm", tol_centro))
            marco = r.get("marco")  # nombre de objeto: mide delta en sus ejes locales
            ca, cb = b._centro_lim(a), b._centro_lim(c)
            if marco:
                import bpy
                from mathutils import Vector
                rot = bpy.data.objects[marco].matrix_world.to_3x3().normalized()
                inv = rot.inverted()
                va = inv @ Vector(ca); vb = inv @ Vector(cb)
                real_mm = [(va[i] - vb[i]) * 1000.0 for i in range(3)]
            else:
                real_mm = [(ca[i] - cb[i]) * 1000.0 for i in range(3)]
            dif = [round(real_mm[i] - float(esperado[i]), 3) for i in range(3)]
            max_d = max(abs(x) for x in dif)
            if max_d > tol:
                anomalias.append({"nivel": "fallo", "tipo": "offset", "a": a, "b": c,
                                  "marco": marco,
                                  "delta_esperado_mm": list(esperado),
                                  "delta_real_mm": [round(x, 3) for x in real_mm],
                                  "error_mm": dif, "max_error_mm": round(max_d, 3),
                                  "tol_mm": tol, "captura": _sugerencia_captura(a)})

        elif t == "articulacion":
            pieza = r["pieza"]
            padre = r.get("padre")
            evaluados["articulaciones"] += 1
            if falta(pieza) or (padre and falta(padre)):
                anomalias.append({"nivel": "fallo", "tipo": "articulacion", "pieza": pieza,
                                  "padre": padre, "motivo": "pieza ausente"})
                continue
            # pivote: distancia desde el origen (o centro) de la pieza al punto declarado
            pivote = r.get("pivote")
            tol_pivote = float(r.get("tol_pivote_mm", 1.5))
            if pivote is not None:
                import bpy
                origen = bpy.data.objects[pieza].matrix_world.translation
                pv = _resolver_punto(pivote, m)
                dist_pivote = (origen - pv).length * 1000.0
                if dist_pivote > tol_pivote:
                    anomalias.append({"nivel": "fallo", "tipo": "articulacion", "pieza": pieza,
                                      "padre": padre, "motivo": "pivote fuera de posicion",
                                      "pivote_esperado": [round(pv.x, 4), round(pv.y, 4), round(pv.z, 4)],
                                      "origen_real": [round(origen.x, 4), round(origen.y, 4), round(origen.z, 4)],
                                      "dist_pivote_mm": round(dist_pivote, 3), "tol_pivote_mm": tol_pivote,
                                      "captura": _sugerencia_captura(pieza)})
            # eje de articulacion alineado con el eje del padre
            eje_local = r.get("eje_local")
            eje_padre = r.get("eje_padre", eje_local)
            tol_eje = float(r.get("tol_eje_deg", tol_rot))
            if eje_local and padre:
                va = _eje_local(pieza, eje_local)
                vb = _eje_local(padre, eje_padre)
                ang = _angulo_entre(va, vb)
                if ang > tol_eje:
                    anomalias.append({"nivel": "fallo", "tipo": "articulacion_eje", "pieza": pieza,
                                      "padre": padre, "eje_local": eje_local, "eje_padre": eje_padre,
                                      "angulo_deg": round(ang, 3), "tol_eje_deg": tol_eje,
                                      "captura": _sugerencia_captura(pieza)})
            # rango de angulo (opcional, alrededor del eje local)
            rango = r.get("rango_deg")
            eje_rango = r.get("eje_rango")  # 'X'|'Y'|'Z' en euler local
            if rango is not None and eje_rango:
                import bpy
                ob = bpy.data.objects[pieza]
                idx = {"X": 0, "Y": 1, "Z": 2}[str(eje_rango).upper()]
                val = math.degrees(ob.rotation_euler[idx])
                if val < float(rango[0]) - 1e-6 or val > float(rango[1]) + 1e-6:
                    anomalias.append({"nivel": "fallo", "tipo": "articulacion_rango", "pieza": pieza,
                                      "eje": str(eje_rango).upper(), "angulo_deg": round(val, 3),
                                      "rango_deg": list(rango), "captura": _sugerencia_captura(pieza)})

        else:
            avisos.append({"tipo": "relacion_desconocida", "relacion": r})

    # 2) candidatos cercanos no declarados (red de seguridad)
    if descubrir_cercanos:
        # limitar a mallas declaradas (o a todas las mallas si no hay lista)
        import bpy
        nombres = piezas if piezas else [o.name for o in bpy.data.objects if o.type == "MESH"]
        nombres = [n for n in nombres if _existe(n)]
        declarados = _pares_declarados(m)
        for a, c, dist_mm in _cajas_cercanas(nombres, cerca_mm):
            par = tuple(sorted((a, c)))
            if par in declarados:
                continue
            # solo avisar si no hay contacto medible claro (posible union olvidada)
            try:
                f = _fraccion_dentro(a, c)
                if f["dentro"] == 0:
                    avisos.append({"nivel": "aviso", "tipo": "cercanos_sin_relacion",
                                   "a": a, "b": c, "dist_cajas_mm": dist_mm,
                                   "fraccion_dentro_a_en_b": f["fraccion"],
                                   "motivo": "cajas cercanas sin relacion declarada ni vertices dentro; revisar (puede ser apoyo planar legitimo)",
                                   "captura": _sugerencia_captura(a)})
            except Exception:
                pass

    ok = not any(x.get("nivel") == "fallo" for x in anomalias)
    res = {"ok": ok, "anomalias": anomalias, "avisos": avisos,
           "evaluados": evaluados, "piezas_faltantes": piezas_faltantes}
    # metadata v2 (si existe) para trazabilidad
    if m.get("modelo"):
        res["modelo"] = m.get("modelo")
    if m.get("version") is not None:
        res["version_manifiesto"] = m.get("version")
    if m.get("landmarks"):
        res["landmarks_declarados"] = list(m["landmarks"].keys())
    return res


def borrador_manifiesto(nombres=None, incluir_cercanos=True, tol_apoyo_gap_mm=1.0, tol_centro_mm=2.0):
    """Genera un borrador de manifiesto v2 a partir de la escena (heuristico).

    No es la verdad: es un punto de partida para que el humano/IA lo ajuste.
    Detecta apoyos probables (base cerca de la cara superior de otro y solape XY),
    grupos al mismo nivel y pares cercanos como candidatos de union.
    """
    import bpy
    b = _bu()
    if nombres is None:
        nombres = [o.name for o in bpy.data.objects if o.type == "MESH"]
    nombres = [n for n in nombres if _existe(n)]
    piezas = [{"nombre": n, "rol": ""} for n in nombres]
    relaciones = []

    info = {}
    for n in nombres:
        l = b.lim(n)
        info[n] = {"min": l["min"], "max": l["max"], "centro": b._centro_lim(n)}

    # apoyos probables: zmin de pieza cerca de zmax de soporte + solape XY
    for n in nombres:
        a = info[n]
        candidatos = []
        for s in nombres:
            if s == n:
                continue
            binfo = info[s]
            gap = (a["min"][2] - binfo["max"][2]) * 1000.0
            if gap < -0.5 or gap > tol_apoyo_gap_mm:
                continue
            ox = min(a["max"][0], binfo["max"][0]) - max(a["min"][0], binfo["min"][0])
            oy = min(a["max"][1], binfo["max"][1]) - max(a["min"][1], binfo["min"][1])
            if ox <= 0 or oy <= 0:
                continue
            area = ox * oy
            candidatos.append((area, s, round(gap, 3)))
        if candidatos:
            candidatos.sort(reverse=True)
            _, soporte, gap = candidatos[0]
            relaciones.append({"tipo": "apoyo", "pieza": n, "soporte": soporte, "_gap_mm": gap, "_borrador": True})

    # grupos al mismo nivel (zmin similar)
    usados = set()
    for i, n in enumerate(nombres):
        if n in usados:
            continue
        grupo = [n]
        for j in range(i + 1, len(nombres)):
            m = nombres[j]
            if m in usados:
                continue
            if abs((info[n]["min"][2] - info[m]["min"][2]) * 1000.0) <= 0.8:
                grupo.append(m)
        if len(grupo) > 1:
            usados.update(grupo)
            relaciones.append({"tipo": "mismo_nivel", "piezas": grupo, "_borrador": True})

    # candidatos cercanos no apoyados
    if incluir_cercanos:
        vistos = set()
        declarados = _pares_declarados({"relaciones": relaciones})
        # mismo_nivel no implica contacto/union; permitir candidatos de union igual
        mismo_nivel_pares = set()
        for r in relaciones:
            if r.get("tipo") == "mismo_nivel":
                g = list(r.get("piezas") or [])
                for i in range(len(g)):
                    for j in range(i + 1, len(g)):
                        mismo_nivel_pares.add(tuple(sorted((g[i], g[j]))))
        for i in range(len(nombres)):
            for j in range(i + 1, len(nombres)):
                a, c = nombres[i], nombres[j]
                par = tuple(sorted((a, c)))
                if par in vistos or (par in declarados and par not in mismo_nivel_pares):
                    continue
                vistos.add(par)
                ai, bi = info[a], info[c]
                dx = max(ai["min"][0] - bi["max"][0], bi["min"][0] - ai["max"][0], 0.0)
                dy = max(ai["min"][1] - bi["max"][1], bi["min"][1] - ai["max"][1], 0.0)
                dz = max(ai["min"][2] - bi["max"][2], bi["min"][2] - ai["max"][2], 0.0)
                d = math.sqrt(dx * dx + dy * dy + dz * dz) * 1000.0
                if d <= 3.0:
                    relaciones.append({"tipo": "union", "pieza": a, "contenedor": c,
                                       "_dist_cajas_mm": round(d, 3), "_borrador": True,
                                       "_nota": "candidato por cercania; confirmar o borrar"})

    return {"version": 2, "modelo": {"nombre": "", "arriba": [0, 0, 1], "frente": [1, 0, 0]},
            "piezas": piezas, "landmarks": {}, "relaciones": relaciones,
            "tolerancias": {"apoyo_mm": 0.2, "apoyo_gap_mm": 1.0, "centro_mm": 1.0,
                            "altura_mm": 0.5, "rot_deg": 0.5, "union_min_fraccion": 0.001,
                            "union_debil_fraccion": 0.05, "cerca_mm": 5.0},
            "_nota": "Borrador generado por heuristica; revisar roles, anclas y relaciones antes de usar como spec."}


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Auditoria atomica por manifiesto (modulo opcional).")
    parser.add_argument("--manifiesto", help="Ruta al manifiesto JSON")
    parser.add_argument("--salida", help="Ruta donde guardar el JSON resultado")
    parser.add_argument("--sin-descubrir", action="store_true", help="No buscar pares cercanos no declarados")
    parser.add_argument("--borrador", action="store_true", help="Generar manifiesto borrador desde la escena")
    parser.add_argument("--piezas", help="Lista de piezas separada por comas (para borrador)")
    args = parser.parse_args()
    if args.borrador:
        nombres = [p.strip() for p in args.piezas.split(",") if p.strip()] if args.piezas else None
        res = borrador_manifiesto(nombres=nombres, incluir_cercanos=not args.sin_descubrir)
    else:
        if not args.manifiesto:
            raise SystemExit("--manifiesto es requerido (o usa --borrador)")
        res = auditar_manifiesto(args.manifiesto, descubrir_cercanos=not args.sin_descubrir)
    texto = json.dumps(res, ensure_ascii=False, indent=2)
    if args.salida:
        with open(args.salida, "w", encoding="utf-8") as f:
            f.write(texto)
    print(texto)


if __name__ == "__main__":
    main()
