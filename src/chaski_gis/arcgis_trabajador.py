# -*- coding: utf-8 -*-
"""Trabajador arcpy de Chaski GIS by AndeanX.

Corre con el Python de ArcGIS Pro (Python 3, arcpy.mp) o con el de ArcMap 10.x (Python 2.7, arcpy.mapping), por eso
este archivo evita sintaxis que no exista en Python 2.7.

Modos:
  python arcgis_trabajador.py --servidor          queda abierto: lee órdenes JSON por línea en stdin (carga arcpy una vez)
  python arcgis_trabajador.py entrada.json salida.json   una sola orden

Regla de oro: no sobrescribe datos ni proyectos; los cambios a un .aprx o .mxd se guardan en una copia.
"""
from __future__ import print_function

import contextlib
import io
import json
import os
import sys
import traceback

try:  # Python 2: acepta str y unicode
    from StringIO import StringIO as _Buffer
except ImportError:
    from io import StringIO as _Buffer

MARCA = "@@CHASKI@@"
PY2 = sys.version_info[0] == 2
_ARCPY = []


def _arcpy():
    if not _ARCPY:
        import arcpy
        arcpy.env.overwriteOutput = False
        _ARCPY.append(arcpy)
    return _ARCPY[0]


def _es_pro():
    return hasattr(_arcpy(), "mp")


def _libre(ruta):
    base, ext = os.path.splitext(ruta)
    r, i = ruta, 1
    while os.path.exists(r) or (ext.lower() == ".shp" and os.path.exists(base + ("_%d" % (i - 1) if i > 1 else "") + ".dbf")):
        r = "%s_%d%s" % (base, i, ext)
        i += 1
    carpeta = os.path.dirname(r)
    if carpeta and not os.path.isdir(carpeta):
        os.makedirs(carpeta)
    return r


def _texto(x):
    if PY2 and isinstance(x, str):
        return x.decode("utf-8", "replace")
    return x


@contextlib.contextmanager
def _sin_salida():
    """arcpy a veces imprime: se desvía para no ensuciar el canal de respuestas."""
    viejo = sys.stdout
    sys.stdout = _Buffer()
    try:
        yield
    finally:
        sys.stdout = viejo


# ------------------------------------------------------------------------------------------------- órdenes
def estado():
    arcpy = _arcpy()
    info = arcpy.GetInstallInfo()
    ext = {}
    for e in ("Spatial", "3D", "ImageAnalyst", "Network", "GeoStats"):
        try:
            ext[e] = arcpy.CheckExtension(e)
        except Exception:  # noqa: BLE001
            ext[e] = "no existe"
        if "Unrecognized" in str(ext[e]):
            ext[e] = "no existe en esta versión"
    return {"producto": info.get("ProductName"), "version": info.get("Version"), "licencia": arcpy.ProductInfo(),
            "python": sys.version.split()[0], "bits": 64 if sys.maxsize > 2 ** 32 else 32, "extensiones": ext}


def proyecto(aprx):
    """Contenido de un .aprx (ArcGIS Pro) o .mxd (ArcMap)."""
    arcpy = _arcpy()
    if aprx.lower().endswith(".mxd"):
        m = arcpy.mapping
        doc = m.MapDocument(aprx)
        marcos = []
        for df in m.ListDataFrames(doc):
            capas = []
            for l in m.ListLayers(doc, "", df):
                d = {"nombre": l.name, "grupo": l.isGroupLayer, "visible": l.visible}
                if l.supports("DATASOURCE"):
                    d["fuente"] = l.dataSource
                capas.append(d)
            marcos.append({"marco": df.name, "crs": df.spatialReference.name, "escala": df.scale, "capas": capas})
        ps = doc.pageSize
        return {"mxd": aprx, "titulo": doc.title, "marcos_de_datos": marcos, "pagina": {"ancho": ps.width, "alto": ps.height},
                "textos": [{"nombre": t.name, "texto": t.text[:120]} for t in m.ListLayoutElements(doc, "TEXT_ELEMENT")][:60]}
    p = arcpy.mp.ArcGISProject(aprx)
    mapas = []
    for mp in p.listMaps():
        capas = []
        for l in mp.listLayers():
            d = {"nombre": l.name, "grupo": l.isGroupLayer, "visible": getattr(l, "visible", None)}
            if l.supports("DATASOURCE"):
                d["fuente"] = l.dataSource
            capas.append(d)
        mapas.append({"mapa": mp.name, "crs": mp.spatialReference.name, "capas": capas})
    lays = [{"nombre": l.name, "ancho": l.pageWidth, "alto": l.pageHeight, "unidades": l.pageUnits,
             "textos": [{"nombre": t.name, "texto": t.text[:120]} for t in l.listElements("TEXT_ELEMENT")][:40]}
            for l in p.listLayouts()]
    return {"aprx": aprx, "mapas": mapas, "layouts": lays, "gdb_por_defecto": p.defaultGeodatabase}


def _obj(nombre):
    obj = _arcpy()
    for parte in nombre.replace("arcpy.", "").split("."):
        obj = getattr(obj, parte)
    return obj


def herramienta(nombre, parametros=None, extensiones=None, salida=None):
    """Cualquier herramienta de geoprocesamiento por nombre ('analysis.Buffer', 'Slope_3d', 'sa.Slope'...)."""
    arcpy = _arcpy()
    for e in extensiones or []:
        arcpy.CheckOutExtension(e)
    obj = _obj(nombre)
    p = parametros or {}
    if isinstance(p, dict):
        p = dict((str(k), v) for k, v in p.items())
    with _sin_salida():
        r = obj(*p) if isinstance(p, list) else obj(**p)
    if hasattr(r, "save") and not hasattr(r, "outputCount"):
        if not salida:
            raise ValueError("Esta herramienta devuelve un raster en memoria: indica 'salida' (p. ej. D:/proyecto/pendiente.tif)")
        destino = _libre(salida)
        r.save(destino)
        return {"salidas": [destino], "mensajes": arcpy.GetMessages()[-4000:]}
    salidas = [_texto(str(r.getOutput(i))) for i in range(r.outputCount)] if hasattr(r, "outputCount") else [_texto(str(r))]
    return {"salidas": salidas, "mensajes": arcpy.GetMessages()[-4000:]}


def ayuda(nombre):
    return {"ayuda": (_obj(nombre).__doc__ or "")[:6000]}


def buscar(texto):
    arcpy = _arcpy()
    t = texto.lower()
    return {"herramientas": [h for h in arcpy.ListTools() if t in h.lower()][:80]}


def describir(ruta):
    arcpy = _arcpy()
    d = arcpy.Describe(ruta)
    if d.dataType == "File":  # ArcMap 10.x: la primera descripción de un dato recién creado sale como "File"
        d = arcpy.Describe(ruta)
    r = {"tipo": d.dataType, "nombre": d.name}
    for a in ("shapeType", "featureType", "bandCount", "format", "compressionType"):
        if hasattr(d, a):
            r[a] = getattr(d, a)
    try:
        if d.spatialReference:
            r["crs"] = "%s (%s)" % (d.spatialReference.name, d.spatialReference.factoryCode)
    except Exception:  # noqa: BLE001
        pass
    try:
        e = d.extent
        r["extension"] = [e.XMin, e.YMin, e.XMax, e.YMax]
    except Exception:  # noqa: BLE001
        pass
    if hasattr(d, "fields"):
        r["campos"] = [{"nombre": f.name, "tipo": f.type, "largo": f.length} for f in d.fields]
    try:
        r["elementos"] = int(arcpy.GetCount_management(ruta).getOutput(0))
    except Exception:  # noqa: BLE001
        pass
    if r["tipo"] in ("Workspace", "Folder"):
        viejo = arcpy.env.workspace
        arcpy.env.workspace = ruta
        r["clases"] = arcpy.ListFeatureClasses() or []
        r["rasters"] = arcpy.ListRasters() or []
        r["tablas"] = arcpy.ListTables() or []
        for ds in arcpy.ListDatasets("", "Feature") or []:
            r["clases"] += ["%s/%s" % (ds, fc) for fc in (arcpy.ListFeatureClasses("", "", ds) or [])]
        arcpy.env.workspace = viejo
    return r


def exportar_layout(aprx, layout=None, salida=None, dpi=300):
    """Exporta un layout de .aprx o la página de un .mxd a PDF, PNG, JPG o TIF."""
    arcpy = _arcpy()
    salida = _libre(salida)
    ext = os.path.splitext(salida)[1].lower()
    if aprx.lower().endswith(".mxd"):
        m = arcpy.mapping
        doc = m.MapDocument(aprx)
        fn = {".pdf": m.ExportToPDF, ".png": m.ExportToPNG, ".jpg": m.ExportToJPEG, ".jpeg": m.ExportToJPEG, ".tif": m.ExportToTIFF,
              ".tiff": m.ExportToTIFF}.get(ext)
        if not fn:
            raise ValueError("Formatos: .pdf, .png, .jpg, .tif")
        fn(doc, salida, resolution=dpi)
        return {"guardado": salida}
    p = arcpy.mp.ArcGISProject(aprx)
    lays = p.listLayouts()
    lay = [l for l in lays if l.name == layout] if layout else lays[:1]
    if not lay:
        raise ValueError("No existe el layout '%s'. Hay: %s" % (layout, [l.name for l in lays]))
    lay = lay[0]
    fn = {".pdf": lay.exportToPDF, ".png": lay.exportToPNG, ".jpg": lay.exportToJPEG, ".jpeg": lay.exportToJPEG,
          ".tif": lay.exportToTIFF, ".tiff": lay.exportToTIFF}.get(ext)
    if not fn:
        raise ValueError("Formatos: .pdf, .png, .jpg, .tif")
    fn(salida, resolution=dpi)
    return {"guardado": salida}


def agregar_capas(aprx, rutas, mapa=None, salida=None):
    """Agrega datos a un mapa (.aprx) o marco de datos (.mxd) y guarda una COPIA; el original no se toca."""
    arcpy = _arcpy()
    base, ext = os.path.splitext(aprx)
    destino = _libre(salida or base + "_chaski" + ext)
    if ext.lower() == ".mxd":
        m = arcpy.mapping
        doc = m.MapDocument(aprx)
        dfs = m.ListDataFrames(doc, mapa or "")
        if not dfs:
            raise ValueError("No existe el marco de datos '%s'" % mapa)
        nombres = []
        for r in rutas:
            lyr = m.Layer(r)
            m.AddLayer(dfs[0], lyr, "TOP")
            nombres.append(lyr.name)
        doc.saveACopy(destino)
        return {"capas_agregadas": nombres, "copia_guardada": destino}
    p = arcpy.mp.ArcGISProject(aprx)
    mapas = p.listMaps(mapa) if mapa else p.listMaps()
    if not mapas:
        raise ValueError("No existe el mapa '%s'" % mapa)
    nombres = [mapas[0].addDataFromPath(r).name for r in rutas]
    p.saveACopy(destino)
    return {"capas_agregadas": nombres, "copia_guardada": destino}


def _clave_texto(t, textos):
    """Un elemento coincide por su nombre o por su texto actual completo (muchos .mxd tienen textos sin nombre)."""
    if t.name and t.name in textos:
        return t.name
    actual = (t.text or "").strip()
    for k in textos:
        if k.strip() == actual:
            return k
    return None


def cambiar_textos(aprx, textos, layout=None, salida=None):
    """Cambia textos del layout y guarda una COPIA. textos = {nombre del elemento o texto actual: texto nuevo}."""
    arcpy = _arcpy()
    base, ext = os.path.splitext(aprx)
    destino = _libre(salida or base + "_chaski" + ext)
    hechos = []
    if ext.lower() == ".mxd":
        m = arcpy.mapping
        doc = m.MapDocument(aprx)
        elementos = m.ListLayoutElements(doc, "TEXT_ELEMENT")
    else:
        p = arcpy.mp.ArcGISProject(aprx)
        elementos = []
        for lay in p.listLayouts(layout) if layout else p.listLayouts():
            elementos += lay.listElements("TEXT_ELEMENT")
    for t in elementos:
        k = _clave_texto(t, textos)
        if k is not None:
            t.text = textos[k]
            hechos.append(k)
    if hechos:
        (doc if ext.lower() == ".mxd" else p).saveACopy(destino)
    return {"cambiados": hechos, "no_encontrados": [k for k in textos if k not in hechos],
            "copia_guardada": destino if hechos else None,
            "textos_disponibles": [] if hechos else [{"nombre": t.name, "texto": t.text[:120]} for t in elementos][:60]}


def python(codigo):
    if os.environ.get("CHASKI_PERMITIR_PYTHON", "0") != "1":
        raise PermissionError("El código libre está desactivado. Actívalo con CHASKI_PERMITIR_PYTHON=1 en la configuración del MCP") \
            if not PY2 else RuntimeError("El código libre está desactivado (CHASKI_PERMITIR_PYTHON=1)")
    ns = {"arcpy": _arcpy(), "resultado": None}
    buf = _Buffer()
    viejo = sys.stdout
    sys.stdout = buf
    try:
        exec(codigo, ns)
    finally:
        sys.stdout = viejo
    salida = buf.getvalue()
    if PY2 and isinstance(salida, str):
        salida = salida.decode("utf-8", "replace")
    return {"salida": salida[-8000:], "resultado": repr(ns.get("resultado"))[:4000]}


def ping():
    return {"ok": True, "python": sys.version.split()[0]}


ORDENES = dict((f.__name__, f) for f in (ping, estado, proyecto, herramienta, ayuda, buscar, describir, exportar_layout,
                                         agregar_capas, cambiar_textos, python))


def ejecutar(msg):
    try:
        args = msg.get("args") or {}
        args = dict((str(k), v) for k, v in args.items())
        return {"id": msg.get("id"), "ok": True, "resultado": ORDENES[msg["cmd"]](**args)}
    except Exception as e:  # noqa: BLE001
        return {"id": msg.get("id"), "ok": False, "error": "%s: %s" % (type(e).__name__, _texto(str(e)) if PY2 else e),
                "detalle": traceback.format_exc()[-3000:]}


def _escribir(obj):
    linea = MARCA + json.dumps(obj, ensure_ascii=True, default=str)
    sys.__stdout__.write(linea + "\n")
    sys.__stdout__.flush()


def servidor():
    """Bucle persistente: una orden por línea, una respuesta por línea marcada."""
    _escribir({"listo": True, "python": sys.version.split()[0]})
    while True:
        linea = sys.stdin.readline()
        if not linea:
            break
        linea = linea.strip()
        if not linea:
            continue
        try:
            msg = json.loads(linea.decode("utf-8") if PY2 else linea)
        except ValueError as e:
            _escribir({"ok": False, "error": "JSON inválido: %s" % e})
            continue
        if msg.get("cmd") == "salir":
            _escribir({"id": msg.get("id"), "ok": True, "resultado": "adios"})
            break
        _escribir(ejecutar(msg))


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--servidor":
        servidor()
    else:
        with io.open(sys.argv[1], encoding="utf-8") as f:
            res = ejecutar(json.load(f))
        with io.open(sys.argv[2], "w", encoding="utf-8") as f:
            f.write(_texto(json.dumps(res, ensure_ascii=True, default=str)))
