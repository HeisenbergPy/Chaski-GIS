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
    if not mapas and mapa and p.listMaps():  # un mapa nuevo (ubicación, detalle...) en el sistema del primero
        nuevo = p.createMap(mapa)
        nuevo.spatialReference = p.listMaps()[0].spatialReference
        for l in nuevo.listLayers():
            nuevo.removeLayer(l)
        mapas = [nuevo]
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


# ------------------------------------------------------------------------------------------------- ArcGIS Pro: mapa y layout
# Estas órdenes son solo de Pro (arcpy.mp). Cada una guarda una COPIA del proyecto, como las demás.
def _proyecto_pro(aprx):
    arcpy = _arcpy()
    if not _es_pro():
        raise RuntimeError("Esta herramienta es solo de ArcGIS Pro")
    return arcpy.mp.ArcGISProject(aprx)


def _copia(aprx, salida):
    base, ext = os.path.splitext(aprx)
    return _libre(salida or base + "_chaski" + ext)


def _mapa_pro(p, mapa=None):
    mapas = p.listMaps(mapa) if mapa else p.listMaps()
    if not mapas:
        raise ValueError("No existe el mapa '%s'. Hay: %s" % (mapa, [m.name for m in p.listMaps()]))
    return mapas[0]


def _capa_pro(m, nombre):
    capas = [l for l in m.listLayers() if l.name == nombre]
    if not capas:
        capas = [l for l in m.listLayers() if l.name.lower() == nombre.lower()]
    if not capas:
        raise ValueError("No existe la capa '%s' en el mapa '%s'. Hay: %s" % (nombre, m.name, [l.name for l in m.listLayers()]))
    return capas[0]


def _rgb(color, alfa=100):
    c = color.lstrip("#")
    if len(c) == 8:  # #RRGGBBAA
        alfa = int(round(int(c[6:8], 16) / 2.55))
    return {"RGB": [int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), alfa]}


def _cim_rgb(color):
    arcpy = _arcpy()
    c = arcpy.cim.CreateCIMObjectFromClassName("CIMRGBColor", "V3")
    v = _rgb(color)["RGB"]
    c.values = [v[0], v[1], v[2], v[3]]
    return c


def _plantilla_vacia():
    info = _arcpy().GetInstallInfo()
    r = os.path.join(info["InstallDir"], "Resources", "ArcToolBox", "Services", "routingservices", "data", "Blank.aprx")
    if not os.path.exists(r):
        raise RuntimeError("No encuentro el proyecto en blanco de ArcGIS Pro; indica 'plantilla' (un .aprx)")
    return r


def _atbx_vacio(ruta, nombre):
    import zipfile

    with zipfile.ZipFile(ruta, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("toolbox.content", json.dumps({"version": "1.0", "alias": "", "displayname": "$rc:title", "toolsets": {}}))
        z.writestr("toolbox.content.rc", json.dumps({"map": {"title": nombre}}))


def crear_proyecto(ruta, mapa="Mapa", crs=None, plantilla=None, fondo=None):
    """Proyecto .aprx nuevo con un mapa vacío (sin mapa base) en el sistema de coordenadas pedido."""
    arcpy = _arcpy()
    if not ruta.lower().endswith(".aprx"):
        raise ValueError("La ruta debe terminar en .aprx")
    p = _proyecto_pro(plantilla or _plantilla_vacia())
    destino = _libre(ruta)
    mapas = p.listMaps()
    if mapas:  # el proyecto en blanco trae un mapa: se renombra para que sea el primero (el que usan las demás órdenes)
        m = (p.listMaps(mapa) or mapas)[0]
        m.name = mapa
    else:
        m = p.createMap(mapa)
    for l in m.listLayers():
        if getattr(l, "isBasemapLayer", False):
            m.removeLayer(l)
    if crs:
        codigo = str(crs).upper().replace("EPSG:", "")
        m.spatialReference = arcpy.SpatialReference(int(codigo)) if codigo.isdigit() else arcpy.SpatialReference(crs)
    if fondo:  # color de fondo del mapa (p. ej. el mar donde no hay datos)
        cim_mapa = m.getDefinition("V3")
        cim_mapa.backgroundColor = _cim_rgb(fondo)
        m.setDefinition(cim_mapa)
    # carpeta y geodatabase propias, al lado del proyecto (el proyecto en blanco apunta a la carpeta de instalación)
    carpeta, nombre = os.path.split(os.path.splitext(destino)[0])
    gdb = os.path.join(carpeta, nombre + ".gdb")
    if not os.path.exists(gdb):
        with _sin_salida():
            arcpy.management.CreateFileGDB(carpeta, nombre + ".gdb")
    p.homeFolder = carpeta
    p.defaultGeodatabase = gdb
    atbx = os.path.join(carpeta, nombre + ".atbx")  # caja de herramientas vacía propia (si no, Pro pide repararla)
    if not os.path.exists(atbx):
        _atbx_vacio(atbx, nombre)
    with contextlib.suppress(Exception):
        p.defaultToolbox = atbx
    with contextlib.suppress(Exception):  # quita la conexión a la carpeta de instalación
        p.updateFolderConnections([f for f in p.folderConnections if "routingservices" not in f["connectionString"].lower()] +
                                  [{"connectionString": carpeta, "alias": "", "isHomeFolder": True}], validate=False)
    p.saveACopy(destino)
    return {"proyecto": destino, "mapa": m.name, "crs": m.spatialReference.name, "geodatabase": gdb}


def _simbolo(s, color=None, color_borde=None, grosor=None, tipo_geo=None):
    if color:
        s.color = _rgb(color)
    if color_borde:
        try:
            s.outlineColor = _rgb(color_borde)
        except Exception:  # noqa: BLE001  (las líneas no tienen borde)
            pass
    if grosor is not None:
        if tipo_geo == "Point":
            s.size = float(grosor) * 2.835  # mm a puntos
        elif tipo_geo == "Polyline":
            s.width = float(grosor) * 2.835
        else:
            try:
                s.outlineWidth = float(grosor) * 2.835
            except Exception:  # noqa: BLE001
                pass


FORMAS_PRO = {"circulo": "Circle 1", "cuadrado": "Square 1", "rombo": "Diamond 1", "triangulo": "Triangle 1",
              "estrella": "Star 1", "cruz": "Cross 1"}


def estilo(aprx, capa, tipo="simple", campo=None, colores=None, color=None, color_borde=None, grosor=None,
           transparencia=None, archivo_estilo=None, rampa=None, modo=None, forma=None, mapa=None, salida=None):
    """Simbología de una capa de un .aprx (copia): simple, valores_unicos, estirado (raster) o archivo (.lyrx).
    colores = {valor: '#hex'}; grosor en mm (tamaño en puntos); modo = 'multiplicar' para sombreados."""
    arcpy = _arcpy()
    p = _proyecto_pro(aprx)
    m = _mapa_pro(p, mapa)
    l = _capa_pro(m, capa)
    destino = _copia(aprx, salida)
    if tipo == "archivo":
        if not archivo_estilo or not os.path.exists(archivo_estilo):
            raise ValueError("Indica 'archivo_estilo' con un .lyrx existente")
        fuente = arcpy.mp.LayerFile(archivo_estilo).listLayers()[0]
        l.symbology = fuente.symbology
    elif l.isRasterLayer:
        sym = l.symbology
        if hasattr(sym, "updateColorizer"):
            sym.updateColorizer("RasterStretchColorizer")
            if rampa:
                rs = p.listColorRamps(rampa)
                if not rs:
                    raise ValueError("No existe la rampa '%s'" % rampa)
                sym.colorizer.colorRamp = rs[0]
            l.symbology = sym
    else:
        geo = arcpy.Describe(l.dataSource).shapeType if l.supports("DATASOURCE") else None
        sym = l.symbology
        if tipo == "simple":
            sym.updateRenderer("SimpleRenderer")
            if forma and geo == "Point":
                try:
                    sym.renderer.symbol.applySymbolFromGallery(FORMAS_PRO.get(forma, forma))
                except Exception:  # noqa: BLE001
                    pass
            _simbolo(sym.renderer.symbol, color, color_borde, grosor, geo)
        elif tipo == "valores_unicos":
            if not campo:
                raise ValueError("Indica 'campo' para valores únicos")
            sym.updateRenderer("UniqueValueRenderer")
            sym.renderer.fields = [campo]
            l.symbology = sym
            sym = l.symbology
            colores = colores or {}
            for g in sym.renderer.groups:
                for it in g.items:
                    v = str(it.values[0][0]) if it.values and it.values[0] else ""
                    c = colores.get(v)
                    if c is None and v in ("<Null>", "", "None"):
                        c = colores.get("Sin dato", "#d9d9d9")
                    _simbolo(it.symbol, c, color_borde, grosor, geo)
            l.symbology = sym
            if colores:  # la leyenda sigue el orden de 'colores'
                orden = dict((str(k), i) for i, k in enumerate(colores))
                cim = l.getDefinition("V3")
                for g in cim.renderer.groups:
                    g.classes = sorted(g.classes, key=lambda c: (orden.get(str(c.values[0].fieldValues[0]) if c.values else "", len(orden)),
                                                                  c.label))
                l.setDefinition(cim)
            sym = l.symbology
        else:
            raise ValueError("tipo: simple, valores_unicos, estirado (raster) o archivo")
        l.symbology = sym
    if transparencia is not None:
        l.transparency = int(transparencia)
    if modo:
        cim = l.getDefinition("V3")
        cim.blendingMode = {"multiplicar": "Multiply", "normal": "Normal", "pantalla": "Screen"}.get(modo, modo)
        l.setDefinition(cim)
    p.saveACopy(destino)
    return {"capa": l.name, "simbologia": tipo, "copia_guardada": destino}


def etiquetas(aprx, capa, campo, tamano=9, color="#222222", letra=None, negrita=False, halo=True, activar=True,
              mapa=None, salida=None):
    """Etiquetas de una capa de un .aprx (copia) con un campo, en la letra y tamaño pedidos."""
    arcpy = _arcpy()
    p = _proyecto_pro(aprx)
    m = _mapa_pro(p, mapa)
    l = _capa_pro(m, capa)
    destino = _copia(aprx, salida)
    if not activar:
        l.showLabels = False
        p.saveACopy(destino)
        return {"etiquetas": False, "copia_guardada": destino}
    lc = l.listLabelClasses()[0]
    lc.expression = "$feature.%s" % campo
    lc.visible = True
    l.showLabels = True
    cim = l.getDefinition("V3")
    ts = cim.labelClasses[0].textSymbol.symbol
    ts.height = float(tamano)
    if letra:
        ts.fontFamilyName = letra
    ts.fontStyleName = "Bold" if negrita else "Regular"
    try:
        ts.symbol.symbolLayers[0].color = _cim_rgb(color)
    except Exception:  # noqa: BLE001
        pass
    if halo:
        relleno = arcpy.cim.CreateCIMObjectFromClassName("CIMSolidFill", "V3")
        relleno.color = _cim_rgb("#ffffff")
        poligono = arcpy.cim.CreateCIMObjectFromClassName("CIMPolygonSymbol", "V3")
        poligono.symbolLayers = [relleno]
        ts.haloSymbol = poligono
        ts.haloSize = 1
    l.setDefinition(cim)
    p.saveACopy(destino)
    return {"etiquetas": True, "campo": campo, "copia_guardada": destino}


def organizar(aprx, capa, visible=None, renombrar=None, quitar=False, debajo_de=None, encima_de=None, mapa=None, salida=None):
    """Orden, visibilidad, nombre o retiro de una capa de un .aprx (copia)."""
    p = _proyecto_pro(aprx)
    m = _mapa_pro(p, mapa)
    l = _capa_pro(m, capa)
    destino = _copia(aprx, salida)
    if quitar:
        m.removeLayer(l)
    else:
        if visible is not None:
            l.visible = bool(visible)
        if debajo_de or encima_de:
            ref = _capa_pro(m, debajo_de or encima_de)
            if ref.name != l.name:
                m.moveLayer(ref, l, "AFTER" if debajo_de else "BEFORE")
        if renombrar:
            l.name = renombrar
    p.saveACopy(destino)
    return {"capa": renombrar or capa, "copia_guardada": destino}


def crear_layout(aprx, plantilla, marcos=None, textos=None, leyenda=None, salida=None):
    """Importa un layout de plantilla (.pagx) a un .aprx (copia) y apunta sus marcos de mapa.
    marcos = {nombre del marco: {"mapa": nombre, "capa": capa para encuadrar, "bbox": [xmin, ymin, xmax, ymax],
    "escala": 50000, "margen": 0.05, "muestra": marco cuyo encuadre se dibuja como recuadro, "fondo": "#bfe3f5"}};
    textos = {nombre del texto: texto nuevo}; leyenda = capas en ese orden."""
    arcpy = _arcpy()
    p = _proyecto_pro(aprx)
    if not os.path.exists(plantilla):
        raise ValueError("No existe la plantilla %s" % plantilla)
    destino = _copia(aprx, salida)
    antes = set(m.name for m in p.listMaps())
    lay = p.importDocument(plantilla)
    hechos = []
    for mf in lay.listElements("MAPFRAME_ELEMENT"):
        cfg = (marcos or {}).get(mf.name)
        if cfg is None:
            continue
        if cfg.get("mapa"):
            mf.map = _mapa_pro(p, cfg["mapa"])
        if cfg.get("bbox"):
            b = cfg["bbox"]
            ext = arcpy.Extent(b[0], b[1], b[2], b[3])
            ext.spatialReference = mf.map.spatialReference
            mf.camera.setExtent(ext)
        elif cfg.get("capa"):
            ext = mf.getLayerExtent(_capa_pro(mf.map, cfg["capa"]), False, True)
            mg = float(cfg.get("margen", 0.05))
            dx, dy = (ext.XMax - ext.XMin) * mg, (ext.YMax - ext.YMin) * mg
            nuevo = arcpy.Extent(ext.XMin - dx, ext.YMin - dy, ext.XMax + dx, ext.YMax + dy)
            nuevo.spatialReference = ext.spatialReference
            mf.camera.setExtent(nuevo)
        if cfg.get("escala"):
            mf.camera.scale = float(cfg["escala"])
        if cfg.get("fondo") and mf.map is not None:  # Pro pinta el fondo del marco con el color de fondo del mapa
            cim_mapa = mf.map.getDefinition("V3")
            cim_mapa.backgroundColor = _cim_rgb(cfg["fondo"])
            mf.map.setDefinition(cim_mapa)
        hechos.append(mf.name)
    # recuadro rojo con el encuadre de otro marco ("muestra": "detalle"), como en QGIS
    recuadros = dict((k, v["muestra"]) for k, v in (marcos or {}).items() if v.get("muestra"))
    fondos = dict((k, v["fondo"]) for k, v in (marcos or {}).items() if v.get("fondo"))
    if recuadros or fondos:
        cim = lay.getDefinition("V3")
        for e in cim.elements:
            if getattr(e, "name", None) in fondos:  # color de fondo del marco (p. ej. el mar donde no hay datos)
                relleno = arcpy.cim.CreateCIMObjectFromClassName("CIMSolidFill", "V3")
                relleno.color = _cim_rgb(fondos[e.name])
                relleno.enable = True
                fondo = arcpy.cim.CreateCIMObjectFromClassName("CIMPolygonSymbol", "V3")
                fondo.symbolLayers = [relleno]
                ref_fondo = arcpy.cim.CreateCIMObjectFromClassName("CIMSymbolReference", "V3")
                ref_fondo.symbol = fondo
                e.graphicFrame.backgroundSymbol = ref_fondo
                e.useMapBackgroundColor = True
            if getattr(e, "name", None) in recuadros:
                ind = arcpy.cim.CreateCIMObjectFromClassName("CIMExtentIndicator", "V3")
                ind.sourceMapFrame = recuadros[e.name]
                ind.name = "Recuadro " + recuadros[e.name]
                trazo = arcpy.cim.CreateCIMObjectFromClassName("CIMSolidStroke", "V3")
                trazo.color = _cim_rgb("#e60000")
                trazo.width = 1.7
                trazo.enable = True
                poligono = arcpy.cim.CreateCIMObjectFromClassName("CIMPolygonSymbol", "V3")
                poligono.symbolLayers = [trazo]
                ref = arcpy.cim.CreateCIMObjectFromClassName("CIMSymbolReference", "V3")
                ref.symbol = poligono
                ind.symbol = ref
                e.extentIndicators = [ind]
        lay.setDefinition(cim)
    # los mapas vacíos que trajo la plantilla y ya no usa ningún marco se quitan
    usados = set(mf.map.name for mf in lay.listElements("MAPFRAME_ELEMENT") if mf.map)
    for m in p.listMaps():
        if m.name not in antes and m.name not in usados:
            p.deleteItem(m)
    marcos_mapa = lay.listElements("MAPFRAME_ELEMENT")
    principal = next((mf for mf in marcos_mapa if mf.name == "mapa"), marcos_mapa[0] if marcos_mapa else None)
    for ley in lay.listElements("LEGEND_ELEMENT"):
        mf = ley.mapFrame or principal
        if mf is None or mf.map is None:
            continue
        for it in list(ley.items):
            with contextlib.suppress(Exception):
                ley.removeItem(it)
        for nombre in leyenda or [l.name for l in mf.map.listLayers() if l.visible and not l.isBasemapLayer]:
            with contextlib.suppress(Exception):
                ley.addItem(_capa_pro(mf.map, nombre), "BOTTOM")
    if leyenda:  # solo las capas pedidas, sin que se sumen solas; si no entran, la letra se achica
        cim = lay.getDefinition("V3")
        for e in cim.elements:
            if type(e).__name__ == "CIMLegend":
                e.autoAdd = False
                e.items = [it for it in e.items if it.name in leyenda]
                e.fittingStrategy = "AdjustFontSize"
        lay.setDefinition(cim)
    textos = dict(textos or {})
    if principal is not None and principal.map is not None and "sistema" not in textos:
        textos["sistema"] = principal.map.spatialReference.name.replace("_", " ")
    cambiados = []
    for t in lay.listElements("TEXT_ELEMENT"):
        if t.name in textos:
            t.text = textos[t.name] or " "
            cambiados.append(t.name)
    p.saveACopy(destino)
    return {"layout": lay.name, "marcos": hechos, "textos": cambiados, "copia_guardada": destino,
            "marcos_disponibles": [mf.name for mf in lay.listElements("MAPFRAME_ELEMENT")]}


ORDENES = dict((f.__name__, f) for f in (ping, estado, proyecto, herramienta, ayuda, buscar, describir, exportar_layout,
                                         agregar_capas, cambiar_textos, python, crear_proyecto, estilo, etiquetas,
                                         organizar, crear_layout))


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
