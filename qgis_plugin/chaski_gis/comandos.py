# Chaski GIS by AndeanX. Copyright (C) 2026 Team AndeanX. GPLv2+.
"""Órdenes que el MCP puede pedirle a QGIS. Compatible con QGIS 3.28+ y QGIS 4 (Qt6).

Reglas: nunca sobrescribir archivos (se usa un nombre libre), cambios de campos en copia por defecto, el código libre
solo si el usuario lo activó en el menú del complemento."""

import contextlib
import io
import os
import unicodedata

from qgis.core import (
    Qgis,
    QgsApplication,
    QgsCategorizedSymbolRenderer,
    QgsColorRampShader,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsExpression,
    QgsExpressionContext,
    QgsExpressionContextUtils,
    QgsFeatureRequest,
    QgsField,
    QgsGeometry,
    QgsGraduatedSymbolRenderer,
    QgsHillshadeRenderer,
    QgsLayoutExporter,
    QgsLayoutItemLabel,
    QgsLayoutItemLegend,
    QgsLayoutItemMap,
    QgsLayoutItemPicture,
    QgsLayoutItemScaleBar,
    QgsLayoutPoint,
    QgsLayoutSize,
    QgsMapLayer,
    QgsPalLayerSettings,
    QgsPrintLayout,
    QgsProcessingContext,
    QgsProcessingFeedback,
    QgsProject,
    QgsRasterLayer,
    QgsRasterShader,
    QgsReadWriteContext,
    QgsRectangle,
    QgsRendererCategory,
    QgsRendererRange,
    QgsSingleBandPseudoColorRenderer,
    QgsStyle,
    QgsSymbol,
    QgsTextBufferSettings,
    QgsTextFormat,
    QgsVectorFileWriter,
    QgsVectorLayer,
    QgsVectorLayerSimpleLabeling,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import QSettings, QSize, QSizeF, Qt, QTimer
from qgis.PyQt.QtGui import QColor, QFont
from qgis.PyQt.QtXml import QDomDocument

VERSION = "0.3.2"
TIPOS_CAPA = {"source", "vector", "raster", "layer", "multilayer", "mesh", "pointcloud", "vectortile"}
EXT_RASTER = {".tif", ".tiff", ".img", ".vrt", ".asc", ".jp2", ".nc", ".hdf", ".dem", ".bil", ".hgt", ".grd", ".sid", ".ecw"}
DRIVERS = {
    ".shp": "ESRI Shapefile",
    ".gpkg": "GPKG",
    ".geojson": "GeoJSON",
    ".json": "GeoJSON",
    ".kml": "KML",
    ".csv": "CSV",
    ".xlsx": "XLSX",
    ".dxf": "DXF",
    ".fgb": "FlatGeobuf",
    ".gml": "GML",
}

iface = None  # lo asigna el complemento


# ------------------------------------------------------------------------------------------------ utilidades
def _proy():
    return QgsProject.instance()


def _sin_tildes(s):
    return unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()


def _libre(ruta, sobrescribir=False):
    ruta = os.path.abspath(os.path.expanduser(ruta))
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    if sobrescribir:
        return ruta
    base, ext = os.path.splitext(ruta)

    def ocupado(r):
        b, e = os.path.splitext(r)
        return any(os.path.exists(b + x) for x in ((".shp", ".dbf", ".shx") if e.lower() == ".shp" else (e,)))

    r, i = ruta, 1
    while ocupado(r):
        r = f"{base}_{i}{ext}"
        i += 1
    return r


def _val(v):
    if v is None:
        return None
    with contextlib.suppress(Exception):
        from qgis.PyQt.QtCore import QVariant

        if isinstance(v, QVariant):
            return None if v.isNull() else _val(v.value())
    if isinstance(v, (bool, int, float, str)):
        return v
    if hasattr(v, "isNull") and hasattr(v, "toString"):
        return None if v.isNull() else v.toString()
    return str(v)


def _capa(ref, tipo=None):
    p = _proy()
    if isinstance(ref, QgsMapLayer):
        return ref
    l = p.mapLayer(str(ref))
    if not l:
        ls = p.mapLayersByName(str(ref)) or [x for x in p.mapLayers().values() if x.name().lower() == str(ref).lower()]
        if len(ls) > 1:
            if len({x.source() for x in ls}) == 1:
                ls = [ls[-1]]  # la misma capa cargada dos veces: se usa la última
            else:
                raise ValueError(f"Hay {len(ls)} capas distintas llamadas '{ref}': usa su id ({[x.id() for x in ls]})")
        l = ls[0] if ls else None
    if not l:
        raise ValueError(f"No encuentro la capa '{ref}'. Capas: {[x.name() for x in p.mapLayers().values()][:50]}")
    if tipo == "vector" and not isinstance(l, QgsVectorLayer):
        raise ValueError(f"'{l.name()}' no es una capa vectorial")
    if tipo == "raster" and not isinstance(l, QgsRasterLayer):
        raise ValueError(f"'{l.name()}' no es un raster")
    return l


def _capa_o_none(ref):
    try:
        return _capa(ref)
    except ValueError:
        return None


def _agregar(capa, grupo=None, nombre=None):
    if nombre:
        capa.setName(nombre)
    p = _proy()
    if grupo:
        raiz = p.layerTreeRoot()
        g = raiz.findGroup(grupo) or raiz.insertGroup(0, grupo)
        p.addMapLayer(capa, False)
        g.insertLayer(0, capa)
    else:
        p.addMapLayer(capa)
    return capa


def _resumen(l):
    d = {"id": l.id(), "nombre": l.name(), "crs": l.crs().authid(), "fuente": l.source()[:400], "proveedor": l.providerType()}
    if isinstance(l, QgsVectorLayer):
        d.update(
            tipo="vector",
            geometria=QgsWkbTypes.displayString(l.wkbType()),
            elementos=l.featureCount(),
            campos=[f.name() for f in l.fields()][:80],
        )
    elif isinstance(l, QgsRasterLayer):
        d.update(tipo="raster", bandas=l.bandCount(), ancho=l.width(), alto=l.height())
    else:
        d["tipo"] = str(l.type())
    nodo = _proy().layerTreeRoot().findLayer(l.id())
    if nodo:
        d["visible"] = nodo.isVisible()
    return d


def _tipo_campo(tipo):
    try:
        from qgis.PyQt.QtCore import QMetaType

        t = {
            "texto": QMetaType.Type.QString,
            "entero": QMetaType.Type.Int,
            "entero64": QMetaType.Type.LongLong,
            "decimal": QMetaType.Type.Double,
            "fecha": QMetaType.Type.QDate,
            "booleano": QMetaType.Type.Bool,
        }[tipo]
        QgsField("x", t)
        return t
    except (TypeError, AttributeError, ImportError):
        from qgis.PyQt.QtCore import QVariant

        return {
            "texto": QVariant.String,
            "entero": QVariant.Int,
            "entero64": QVariant.LongLong,
            "decimal": QVariant.Double,
            "fecha": QVariant.Date,
            "booleano": QVariant.Bool,
        }[tipo]


# nombres que los modelos suelen pedir (de matplotlib o en castellano) y que QGIS no trae
RAMPAS_COMUNES = {
    "terrain": "#2f6b3a,#6fa35a,#c8d79a,#e9dca0,#c49a6c,#8a6a52,#f4f1ee",
    "terreno": "#2f6b3a,#6fa35a,#c8d79a,#e9dca0,#c49a6c,#8a6a52,#f4f1ee",
    "elevacion": "#2f6b3a,#6fa35a,#c8d79a,#e9dca0,#c49a6c,#8a6a52,#f4f1ee",
    "hipsometrica": "#2f6b3a,#6fa35a,#c8d79a,#e9dca0,#c49a6c,#8a6a52,#f4f1ee",
    "altitud": "#2f6b3a,#6fa35a,#c8d79a,#e9dca0,#c49a6c,#8a6a52,#f4f1ee",
    "pendiente": "#1a9850,#91cf60,#d9ef8b,#fee08b,#fc8d59,#d73027",
    "slope": "#1a9850,#91cf60,#d9ef8b,#fee08b,#fc8d59,#d73027",
    "ndvi": "#a50026,#f46d43,#fee08b,#d9ef8b,#66bd63,#006837",
    "agua": "#f7fbff,#c6dbef,#6baed6,#2171b5,#08306b",
    "gray": "#000000,#ffffff",
    "grey": "#000000,#ffffff",
    "grises": "#000000,#ffffff",
    "jet": "#00007f,#0000ff,#00ffff,#7fff7f,#ffff00,#ff0000,#7f0000",
    "rainbow": "#6e40aa,#1ac7c2,#aff05b,#fe9b2d,#d23c1e",
}


def _rampa(nombre=None, invertir=False):
    if nombre and "#" in nombre:  # rampa propia: colores separados por comas, de menor a mayor
        from qgis.core import QgsGradientColorRamp, QgsGradientStop

        cols = [QColor(c.strip()) for c in nombre.split(",") if c.strip()]
        if len(cols) < 2 or not all(c.isValid() for c in cols):
            raise ValueError("Rampa propia: al menos dos colores válidos, p. ej. '#2d6a4f,#f1e3c6,#8d6e63,#ffffff'")
        paradas = [QgsGradientStop(k / (len(cols) - 1), c) for k, c in enumerate(cols[1:-1], start=1)]
        r = QgsGradientColorRamp(cols[0], cols[-1], False, paradas)
        if invertir:
            r.invert()
        return r
    propia = RAMPAS_COMUNES.get(_sin_tildes(nombre or "").replace(" ", "_"))
    if propia:
        return _rampa(propia, invertir)
    estilo = QgsStyle.defaultStyle()
    r = estilo.colorRamp(nombre or "Spectral")
    if r is None:
        disponibles = estilo.colorRampNames()
        exacta = [n for n in disponibles if _sin_tildes(n) == _sin_tildes(nombre or "")]
        cand = exacta or [n for n in disponibles if _sin_tildes(nombre or "") in _sin_tildes(n)]
        if not cand:
            raise ValueError(f"No existe la rampa '{nombre}'. Algunas: {disponibles[:40]}")
        r = estilo.colorRamp(cand[0])
    if invertir:
        r.invert()
    return r


def _enum(*rutas):
    """Primera constante que exista (QGIS 4 movió muchas a Qgis.*)."""
    for r in rutas:
        obj = None
        try:
            partes = r.split(".")
            import qgis.core as qc

            obj = getattr(qc, partes[0])
            for p in partes[1:]:
                obj = getattr(obj, p)
            return obj
        except AttributeError:
            continue
    raise AttributeError(rutas)


# ------------------------------------------------------------------------------------------------ proyecto
def ping():
    return {
        "chaski_gis": VERSION,
        "qgis": Qgis.version() if hasattr(Qgis, "version") else Qgis.QGIS_VERSION,
        "proyecto": _proy().fileName() or "(sin guardar)",
        "codigo_libre": _python_permitido(),
    }


def proyecto():
    p = _proy()
    r = {
        "archivo": p.fileName() or "(sin guardar)",
        "titulo": p.title(),
        "crs": p.crs().authid(),
        "capas": [_resumen(l) for l in p.mapLayers().values()],
        "layouts": [l.name() for l in p.layoutManager().layouts()],
        "cambios_sin_guardar": p.isDirty(),
    }
    if iface:
        e = iface.mapCanvas().extent()
        r["vista"] = [e.xMinimum(), e.yMinimum(), e.xMaximum(), e.yMaximum()]
    return r


def capas():
    raiz = _proy().layerTreeRoot()
    return [_resumen(n.layer()) for n in raiz.findLayers() if n.layer()]


def cargar_capa(ruta, nombre=None, capa=None, hoja=None, x=None, y=None, crs=None, grupo=None):
    ruta = os.path.expanduser(ruta)
    if not os.path.exists(ruta):
        raise FileNotFoundError(ruta)
    ext = os.path.splitext(ruta)[1].lower()
    base = nombre or os.path.splitext(os.path.basename(ruta))[0]
    cargadas = []
    if ext in EXT_RASTER:
        l = QgsRasterLayer(ruta, base)
        cargadas.append(l)
    elif ext in {".csv", ".txt", ".tsv"}:
        uri = "file:///" + ruta.replace("\\", "/") + "?type=csv&detectTypes=yes&geomType=none"
        if x and y:
            uri = "file:///" + ruta.replace("\\", "/") + f"?type=csv&detectTypes=yes&xField={x}&yField={y}&crs={crs or 'EPSG:4326'}"
        cargadas.append(QgsVectorLayer(uri, base, "delimitedtext"))
    elif ext in {".xlsx", ".xls", ".ods"}:
        tabla = QgsVectorLayer(f"{ruta}|layername={hoja}" if hoja else ruta, base, "ogr")
        if x and y and tabla.isValid():  # Excel con coordenadas: capa de puntos (en memoria; se guarda con guardar_capa)
            import processing

            for campo in (x, y):
                if tabla.fields().indexOf(campo) < 0:
                    raise ValueError(f"No existe la columna '{campo}'. Hay: {[f.name() for f in tabla.fields()]}")
            tabla = processing.run(
                "native:createpointslayerfromtable",
                {
                    "INPUT": tabla,
                    "XFIELD": x,
                    "YFIELD": y,
                    "TARGET_CRS": QgsCoordinateReferenceSystem(crs or "EPSG:4326"),
                    "OUTPUT": "memory:",
                },
            )["OUTPUT"]
            tabla.setName(base)
        cargadas.append(tabla)
    elif (ext in {".gpkg", ".gdb", ".sqlite"} or os.path.isdir(ruta)) and not capa:
        from qgis.core import QgsProviderRegistry

        subs = [s.name() for s in QgsProviderRegistry.instance().querySublayers(ruta)]
        if len(subs) > 40:
            raise ValueError(f"Tiene {len(subs)} capas; indica 'capa'. Algunas: {subs[:40]}")
        for s in subs:  # con un nombre pedido: ese nombre (y el de la subcapa si hay varias)
            n = (nombre if len(subs) == 1 else f"{nombre} - {s}") if nombre else s
            cargadas.append(QgsVectorLayer(f"{ruta}|layername={s}", n, "ogr"))
    else:
        cargadas.append(QgsVectorLayer(f"{ruta}|layername={capa}" if capa else ruta, capa or base, "ogr"))
    res, malas = [], []
    for l in cargadas:
        if not l.isValid():
            malas.append(l.name())
            continue
        if crs and not l.crs().isValid():
            l.setCrs(QgsCoordinateReferenceSystem(crs))
        _agregar(l, grupo)
        res.append(_resumen(l))
    if not res:
        raise RuntimeError(f"QGIS no pudo abrir {ruta} ({malas})")
    return {"cargadas": res, "no_validas": malas}


def _centro_de_trabajo():
    """(lon, lat) del centro de lo que se mira: la vista del mapa o, si no hay, las capas del proyecto."""
    wgs = QgsCoordinateReferenceSystem("EPSG:4326")
    p = _proy()
    c = _lienzo()
    ext, crs = None, p.crs()
    if c and not c.extent().isEmpty() and c.extent().width() > 0:
        ext, crs = c.extent(), c.mapSettings().destinationCrs()
    if ext is None or (crs.isGeographic() and ext.width() > 20):
        ext = None
        for l in p.mapLayers().values():
            if l.isValid() and not l.extent().isNull() and l.providerType() not in ("wms", "arcgismapserver"):
                e = QgsCoordinateTransform(l.crs(), wgs, p).transformBoundingBox(l.extent())
                ext = e if ext is None else (ext.combineExtentWith(e) or ext)
        crs = wgs
    if ext is None:
        return None
    pt = QgsCoordinateTransform(crs, wgs, p).transform(ext.center())
    return pt.x(), pt.y()


def _cargar_satelite(clave, nombre, grupo, zmax):
    from . import satelite as S

    clave = (clave or "auto").lower().replace(" ", "_")
    centro = _centro_de_trabajo()
    zooms = {}
    if clave == "auto":
        if centro:
            zooms = S.comparar(*centro)
            clave = S.elegir(zooms) or "esri"
        else:
            clave = "google"
    if clave not in S.SATELITES:
        raise ValueError(f"Servidor satelital desconocido: {clave}. Opciones: auto, {', '.join(S.SATELITES)}")
    s = S.SATELITES[clave]
    if zmax is None:
        base = clave.split("_")[0] if clave == "google_hibrido" else clave
        zmax = zooms.get(base) if zooms else (S.zoom_real(base, *centro) if centro else None)
        zmax = zmax or s["zmax"]
    res = cargar_servicio("xyz", s["url"], nombre=nombre or s["nombre"], grupo=grupo, zmax=int(zmax))
    res.update(
        {
            "servidor": clave,
            "zoom_maximo": int(zmax),
            "metros_por_pixel": round(S.metros_por_pixel(centro[1] if centro else 0, int(zmax)), 2),
            "credito": s["credito"],
            "aviso": S.AVISO,
        }
    )
    if zooms:
        res["comparacion"] = {
            k: (f"zoom {z} (≈{S.metros_por_pixel(centro[1], z):.2f} m/píxel)" if z else "sin imagen aquí") for k, z in zooms.items()
        }
    return res


def cargar_servicio(tipo, url=None, capa=None, nombre=None, crs=None, grupo=None, zmax=None):
    from urllib.parse import quote

    if tipo == "satelite":
        return _cargar_satelite(capa, nombre, grupo, zmax)
    if not url:
        raise ValueError("Falta la url del servicio")
    n = nombre or capa or tipo
    if tipo == "wms":
        l = QgsRasterLayer(
            f"contextualWMSLegend=0&crs={crs or 'EPSG:4326'}&dpiMode=7&format=image/png&layers={capa}&styles=&url={url}", n, "wms"
        )
    elif tipo == "xyz":
        l = QgsRasterLayer(f"type=xyz&url={quote(url, safe=':/{}')}&zmax={int(zmax or 19)}&zmin=0", n, "wms")
    elif tipo == "wfs":
        l = QgsVectorLayer(
            f"pagingEnabled='true' restrictToRequestBBOX='1' typename='{capa}' url='{url}' version='auto'"
            + (f" srsname='{crs}'" if crs else ""),
            n,
            "WFS",
        )
    elif tipo == "arcgis_feature":
        l = QgsVectorLayer(f"url='{url.rstrip('/')}'", n, "arcgisfeatureserver")
    elif tipo == "arcgis_map":
        l = QgsRasterLayer(
            f"format='PNG32' layer='{capa if capa is not None else ''}' url='{url.rstrip('/')}'" + (f" crs='{crs}'" if crs else ""),
            n,
            "arcgismapserver",
        )
    else:
        raise ValueError("tipo: satelite, wms, wfs, xyz, arcgis_feature o arcgis_map")
    if not l.isValid():
        raise RuntimeError(f"No se pudo conectar al servicio ({l.error().summary() if hasattr(l, 'error') else ''})")
    _agregar(l, grupo)
    return _resumen(l)


def info_capa(capa):
    l = _capa(capa)
    d = _resumen(l)
    e = l.extent()
    d["extension"] = [e.xMinimum(), e.yMinimum(), e.xMaximum(), e.yMaximum()]
    if isinstance(l, QgsVectorLayer):
        d["campos"] = [{"nombre": f.name(), "tipo": f.typeName(), "largo": f.length()} for f in l.fields()]
        d["seleccionados"] = l.selectedFeatureCount()
        d["simbologia"] = l.renderer().type() if l.renderer() else None
    else:
        prov = l.dataProvider()
        d["bandas_detalle"] = []
        for b in range(1, min(l.bandCount(), 12) + 1):
            s = prov.bandStatistics(b)
            d["bandas_detalle"].append(
                {
                    "banda": b,
                    "nombre": l.bandName(b),
                    "min": s.minimumValue,
                    "max": s.maximumValue,
                    "media": s.mean,
                    "desv": s.stdDev,
                    "nodata": prov.sourceNoDataValue(b) if prov.sourceHasNoDataValue(b) else None,
                }
            )
        d["resolucion"] = [l.rasterUnitsPerPixelX(), l.rasterUnitsPerPixelY()]
    return d


def atributos(capa, limite=50, filtro=None, campos=None, solo_seleccion=False):
    l = _capa(capa, "vector")
    req = QgsFeatureRequest()
    if filtro:
        req.setFilterExpression(filtro)
    req.setLimit(int(limite))
    feats = l.getSelectedFeatures(req) if solo_seleccion else l.getFeatures(req)
    nombres = campos or [f.name() for f in l.fields()]
    filas = [{"_id": f.id(), **{n: _val(f[n]) for n in nombres}} for f in feats]
    total = l.featureCount()
    return {"filas": filas, "mostradas": len(filas), "total_capa": total}


def valores(capa, campo, limite=200):
    l = _capa(capa, "vector")
    i = l.fields().indexOf(campo)
    if i < 0:
        raise ValueError(f"No existe el campo '{campo}'")
    if l.fields()[i].isNumeric():
        xs = [f[campo] for f in l.getFeatures()]
        nums = [float(v) for v in xs if _val(v) is not None]
        if nums:
            import statistics

            return {
                "numerico": True,
                "n": len(nums),
                "vacios": len(xs) - len(nums),
                "min": min(nums),
                "max": max(nums),
                "media": statistics.fmean(nums),
                "mediana": statistics.median(nums),
                "suma": sum(nums),
                "desv": statistics.pstdev(nums),
                "unicos": len(set(nums)),
            }
    conteo = {}
    for f in l.getFeatures():
        v = _val(f[campo])
        conteo[v] = conteo.get(v, 0) + 1
    orden = sorted(conteo.items(), key=lambda kv: -kv[1])
    return {"numerico": False, "unicos": len(conteo), "valores": [{"valor": v, "n": n} for v, n in orden[: int(limite)]]}


def seleccionar(capa, expresion):
    l = _capa(capa, "vector")
    l.selectByExpression(expresion)
    return {"seleccionados": l.selectedFeatureCount()}


def _guardar_vector(l, ruta, crs=None, solo_seleccion=False):
    ruta = _libre(ruta)
    ext = os.path.splitext(ruta)[1].lower()
    if ext not in DRIVERS:
        raise ValueError(f"Formatos: {sorted(DRIVERS)}")
    op = QgsVectorFileWriter.SaveVectorOptions()
    op.driverName = DRIVERS[ext]
    op.fileEncoding = "UTF-8"
    op.onlySelectedFeatures = bool(solo_seleccion)
    if crs:
        op.ct = QgsCoordinateTransform(l.crs(), QgsCoordinateReferenceSystem(crs), _proy())
    r = QgsVectorFileWriter.writeAsVectorFormatV3(l, ruta, _proy().transformContext(), op)
    if r[0] != QgsVectorFileWriter.NoError:
        raise RuntimeError(f"No se pudo guardar: {r[1]}")
    return ruta


def guardar_capa(capa, ruta, crs=None, solo_seleccion=False, cargar=True):
    l = _capa(capa)
    if isinstance(l, QgsVectorLayer):
        destino = _guardar_vector(l, ruta, crs, solo_seleccion)
        nueva = QgsVectorLayer(destino, os.path.splitext(os.path.basename(destino))[0], "ogr")
    else:
        import processing

        destino = _libre(ruta)
        if crs:
            processing.run("gdal:warpreproject", {"INPUT": l, "TARGET_CRS": crs, "RESAMPLING": 1, "OUTPUT": destino})
        else:
            processing.run("gdal:translate", {"INPUT": l, "OUTPUT": destino})
        nueva = QgsRasterLayer(destino, os.path.splitext(os.path.basename(destino))[0])
    if cargar and nueva.isValid():
        _agregar(nueva)
    return {"guardado": destino}


def actualizar_campo(capa, campo, expresion, filtro=None, tipo="decimal", en_copia=True, ruta_copia=None):
    l = _capa(capa, "vector")
    if en_copia and l.providerType() != "memory":
        fuente = l.source().split("|")[0]
        ext = os.path.splitext(fuente)[1].lower()
        ext = ext if ext in (".shp", ".gpkg", ".geojson") else ".gpkg"
        destino = _guardar_vector(l, ruta_copia or os.path.join(os.path.dirname(fuente), f"{l.name()}_act{ext}"))
        l = _agregar(QgsVectorLayer(destino, f"{l.name()} (actualizada)", "ogr"))
    expr = QgsExpression(expresion)
    if expr.hasParserError():
        raise ValueError(f"Expresión con error: {expr.parserErrorString()}")
    i = l.fields().indexOf(campo)
    if i < 0:
        if not l.dataProvider().addAttributes([QgsField(campo, _tipo_campo(tipo))]):
            raise RuntimeError("No se pudo crear el campo")
        l.updateFields()
        i = l.fields().indexOf(campo)
    ctx = QgsExpressionContext(QgsExpressionContextUtils.globalProjectLayerScopes(l))
    expr.prepare(ctx)
    req = QgsFeatureRequest()
    if filtro:
        req.setFilterExpression(filtro)
    n, errores = 0, []
    l.startEditing()
    for f in l.getFeatures(req):
        ctx.setFeature(f)
        v = expr.evaluate(ctx)
        if expr.hasEvalError():
            errores.append(expr.evalErrorString())
            continue
        l.changeAttributeValue(f.id(), i, v)
        n += 1
    if not l.commitChanges():
        err = l.commitErrors()
        l.rollBack()
        raise RuntimeError(f"No se guardaron los cambios: {err}")
    return {"capa": l.name(), "fuente": l.source(), "actualizados": n, "errores": errores[:10]}


# ---------------------------------------------------------------------------------------------- processing
def _registro():
    return QgsApplication.processingRegistry()


def buscar_algoritmos(texto, limite=40):
    palabras = _sin_tildes(texto).split()
    res = []
    for a in _registro().algorithms():
        t = _sin_tildes(f"{a.id()} {a.displayName()} {a.group()} {' '.join(a.tags())}")
        if all(p in t for p in palabras):
            res.append(
                {"id": a.id(), "nombre": a.displayName(), "grupo": a.group(), "proveedor": a.provider().name() if a.provider() else ""}
            )
    res.sort(key=lambda d: (not d["id"].startswith("native:"), d["id"]))
    return res[: int(limite)]


def _opcional(d):
    try:
        return bool(d.flags() & Qgis.ProcessingParameterFlag.Optional)
    except (AttributeError, TypeError):
        from qgis.core import QgsProcessingParameterDefinition

        return bool(d.flags() & QgsProcessingParameterDefinition.FlagOptional)


def ayuda_algoritmo(algoritmo):
    a = _registro().algorithmById(algoritmo)
    if not a:
        raise ValueError(f"No existe '{algoritmo}'. Usa qgis_buscar_algoritmos")
    ps = []
    for d in a.parameterDefinitions():
        p = {
            "nombre": d.name(),
            "descripcion": d.description(),
            "tipo": d.type(),
            "opcional": _opcional(d),
            "por_defecto": _val(d.defaultValue()),
        }
        if hasattr(d, "options") and callable(d.options):
            with contextlib.suppress(Exception):
                p["opciones"] = {i: o for i, o in enumerate(d.options())}
        ps.append(p)
    return {
        "id": a.id(),
        "nombre": a.displayName(),
        "parametros": ps,
        "salidas": [{"nombre": o.name(), "tipo": o.type(), "descripcion": o.description()} for o in a.outputDefinitions()],
        "ayuda": (a.shortHelpString() or "")[:3000],
    }


def _revisar_distancias(a, p):
    """Frena una distancia en metros aplicada a una capa en grados (10 000 «metros» serían 10 000°)."""
    for d in a.parameterDefinitions():
        if d.type() != "distance" or d.name() not in p:
            continue
        try:
            valor = float(p[d.name()])
        except (TypeError, ValueError):
            continue
        padre = p.get(d.parentParameterName()) if hasattr(d, "parentParameterName") else None
        crs = None
        if isinstance(padre, QgsMapLayer):
            crs = padre.crs()
        elif isinstance(padre, QgsCoordinateReferenceSystem):
            crs = padre
        elif isinstance(padre, str):
            capa = _capa_o_none(padre)
            crs = capa.crs() if capa else QgsCoordinateReferenceSystem(padre.split(" ")[0])
        if crs is not None and crs.isValid() and crs.isGeographic() and abs(valor) > 5:
            raise ValueError(
                f"{d.name()}={valor:g} se aplicaría en grados, porque la capa o el CRS ({crs.authid()}) es geográfico: "
                f"serían {valor:g}°. Reproyecta antes a UTM (native:reprojectlayer, p. ej. a EPSG:32717 o 32718) y "
                "usa metros, o da la distancia en grados (1 km ≈ 0.009°)."
            )


def _renombrar_solo_mayusculas(a, p):
    """'nombre' -> 'NOMBRE' falla en QGIS (compara sin mayúsculas): se hace con Refactorizar campos."""
    capa = p.get("INPUT")
    capa = capa if isinstance(capa, QgsVectorLayer) else _capa_o_none(capa)
    viejo, nuevo = str(p.get("FIELD") or ""), str(p.get("NEW_NAME") or "")
    if not capa or not viejo or viejo == nuevo or viejo.lower() != nuevo.lower():
        return a, p
    mapa = [
        {
            "expression": f'"{f.name()}"',
            "length": f.length(),
            "name": nuevo if f.name() == viejo else f.name(),
            "precision": f.precision(),
            "type": f.type(),
            "type_name": f.typeName(),
            "sub_type": f.subType(),
        }
        for f in capa.fields()
        if f.name().lower() != "fid"
    ]
    return _registro().algorithmById("native:refactorfields"), {"INPUT": capa, "FIELDS_MAPPING": mapa, "OUTPUT": p.get("OUTPUT")}


def ejecutar_algoritmo(algoritmo, parametros=None, cargar=True, nombre=None):
    import processing

    a = _registro().algorithmById(algoritmo)
    if not a:
        raise ValueError(f"No existe '{algoritmo}'. Usa qgis_buscar_algoritmos")
    p = dict(parametros or {})
    avisos = []
    for d in a.parameterDefinitions():
        n = d.name()
        if n in p and d.type() in TIPOS_CAPA:
            v = p[n]
            if isinstance(v, list):
                p[n] = [_capa_o_none(x) or x for x in v]
            elif isinstance(v, str):
                p[n] = _capa_o_none(v) or v
    for d in a.destinationParameterDefinitions():
        n = d.name()
        v = p.get(n)
        if v is None and not _opcional(d):
            p[n] = "TEMPORARY_OUTPUT"
        elif isinstance(v, str) and v not in ("TEMPORARY_OUTPUT", "memory:") and os.path.splitext(v)[1]:
            libre = _libre(v)
            if libre != os.path.abspath(v):
                avisos.append(f"{v} ya existía; se guardó como {libre}")
            p[n] = libre
    _revisar_distancias(a, p)
    if algoritmo == "native:renametablefield":
        a, p = _renombrar_solo_mayusculas(a, p)
    fb = QgsProcessingFeedback()
    ctx = QgsProcessingContext()
    ctx.setProject(_proy())
    try:
        res = processing.run(a, p, context=ctx, feedback=fb)
    except Exception as e:
        raise RuntimeError(f"{e}\n{fb.textLog()[-2500:] if hasattr(fb, 'textLog') else ''}") from None
    cargadas = []
    if cargar:
        for o in a.outputDefinitions():
            v = res.get(o.name())
            if o.type() not in ("outputVector", "outputRaster", "outputLayer", "outputMultilayer"):
                continue
            if isinstance(v, QgsMapLayer):  # salida temporal: QGIS devuelve la capa misma
                l = ctx.takeResultLayer(v.id()) or v
                if l is not None and l.isValid():
                    _agregar(l, nombre=nombre if nombre and not cargadas else o.description())
                    cargadas.append(_resumen(l))
                continue
            if not isinstance(v, str):
                continue
            l = ctx.takeResultLayer(v)
            if l is None and os.path.exists(v.split("|")[0]):
                l = QgsRasterLayer(v, o.description()) if o.type() == "outputRaster" else QgsVectorLayer(v, o.description(), "ogr")
                if not l.isValid():
                    l = QgsRasterLayer(v, o.description())
            if l is not None and l.isValid():
                _agregar(l, nombre=nombre if nombre and not cargadas else (o.description() if l.name() in ("", "output", v) else None))
                cargadas.append(_resumen(l))

    def _res(v):
        if isinstance(v, QgsMapLayer):
            return f"capa: {v.name()}"
        return _val(v) if not isinstance(v, (list, dict)) else str(v)

    return {
        "resultados": {k: _res(v) for k, v in res.items()},
        "cargadas": cargadas,
        "avisos": avisos,
        "registro": (fb.textLog() if hasattr(fb, "textLog") else "")[-1500:],
    }


# ---------------------------------------------------------------------------------------------- simbología
FORMAS = {"circulo": "Circle", "cuadrado": "Square", "rombo": "Diamond", "triangulo": "Triangle", "estrella": "Star", "cruz": "Cross2"}


def _simbolo(l, color=None, color_borde=None, grosor=None, forma=None):
    s = QgsSymbol.defaultSymbol(l.geometryType())
    if forma and "Marker" in type(s).__name__:
        if forma not in FORMAS:
            raise ValueError(f"forma: {', '.join(FORMAS)}")
        with contextlib.suppress(Exception):
            from qgis.core import QgsSimpleMarkerSymbolLayerBase as M

            nombre = FORMAS[forma]
            s.symbolLayer(0).setShape(getattr(M, nombre) if hasattr(M, nombre) else _enum(f"Qgis.MarkerShape.{nombre}"))
    if color:
        s.setColor(QColor(color))
    capa_s = s.symbolLayer(0)
    if color_borde and hasattr(capa_s, "setStrokeColor"):
        capa_s.setStrokeColor(QColor(color_borde))
    if grosor is not None:
        tipo = type(s).__name__
        if "Marker" in tipo:  # en puntos, grosor es el tamaño del símbolo; el borde queda fino
            s.setSize(float(grosor))
        elif "Line" in tipo:
            s.setWidth(float(grosor))
        elif hasattr(capa_s, "setStrokeWidth"):
            capa_s.setStrokeWidth(float(grosor))
    return s


def _suavizar(l):
    """Remuestreo bilineal antes de dibujar: sin escalones ni rayas al acercar un DEM de 30 m."""
    with contextlib.suppress(Exception):
        metodo = _enum("QgsRasterDataProvider.ResamplingMethod.Bilinear", "QgsRasterDataProvider.Bilinear")
        prov = l.dataProvider()
        if prov.enableProviderResampling(True):
            prov.setZoomedInResamplingMethod(metodo)
            prov.setZoomedOutResamplingMethod(metodo)
            l.setResamplingStage(_enum("Qgis.RasterResamplingStage.Provider", "QgsRasterPipe.ResamplingStage.Provider"))
            return
    with contextlib.suppress(Exception):
        from qgis.core import QgsBilinearRasterResampler, QgsCubicRasterResampler

        l.resampleFilter().setZoomedInResampler(QgsBilinearRasterResampler())
        l.resampleFilter().setZoomedOutResampler(QgsCubicRasterResampler())


def _numero(v, rango):
    """Etiqueta legible para leyendas: decimales según el rango de los datos (2345.678 -> 2346; 0.12345 -> 0.12; 5.0 -> 5)."""
    import math

    d = 0 if not rango or rango <= 0 else max(0, min(4, 2 - int(math.floor(math.log10(abs(rango))))))
    t = f"{v:,.{d}f}".replace(",", " ")
    return t.rstrip("0").rstrip(".") if "." in t else t


def _formato_rampa(fcn, rango):
    """La barra de color continua de la leyenda usa los mismos decimales que las etiquetas (no 3,690.771973)."""
    import math

    try:
        from qgis.core import QgsBasicNumericFormat, QgsColorRampLegendNodeSettings

        d = 0 if not rango or rango <= 0 else max(0, min(4, 2 - int(math.floor(math.log10(abs(rango))))))
        fmt = QgsBasicNumericFormat()
        fmt.setNumberDecimalPlaces(d)
        fmt.setShowTrailingZeros(False)
        fmt.setShowThousandsSeparator(False)
        ajustes = QgsColorRampLegendNodeSettings(fcn.legendSettings()) if fcn.legendSettings() else QgsColorRampLegendNodeSettings()
        ajustes.setNumericFormat(fmt)
        fcn.setLegendSettings(ajustes)
    except (ImportError, AttributeError, TypeError):
        pass  # QGIS anterior a 3.18: se queda el formato por defecto


def _colores_de_campo(capa, campo):
    """{valor: color} desde la columna COLOR_OFICIAL de la capa (vacío si no existe)."""
    i = next((k for k, f in enumerate(capa.fields()) if f.name().lower() == "color_oficial"), -1)
    if i < 0:
        return {}
    j = capa.fields().indexOf(campo)
    out = {}
    req = QgsFeatureRequest().setFlags(_enum("Qgis.FeatureRequestFlag.NoGeometry", "QgsFeatureRequest.NoGeometry"))
    req.setSubsetOfAttributes([i, j])
    for f in capa.getFeatures(req):
        v, c = _val(f[j]), f[i]
        if v is not None and c and str(v) not in out and QColor(str(c)).isValid():
            out[str(v)] = str(c)
    return out


def estilo(
    capa,
    tipo="simple",
    campo=None,
    color=None,
    color_borde=None,
    grosor=None,
    opacidad=None,
    rampa=None,
    clases=5,
    metodo="jenks",
    cortes=None,
    colores=None,
    invertir=False,
    archivo_estilo=None,
    forma=None,
    modo=None,
):
    l = _capa(capa)
    if tipo == "archivo":
        if archivo_estilo.lower().endswith(".sld"):
            ok, msg = l.loadSldStyle(archivo_estilo)
        else:
            msg, ok = l.loadNamedStyle(archivo_estilo)
        if not ok:
            raise RuntimeError(f"No se pudo aplicar el estilo: {msg}")
    elif isinstance(l, QgsVectorLayer):
        if tipo == "simple":
            from qgis.core import QgsSingleSymbolRenderer

            l.setRenderer(QgsSingleSymbolRenderer(_simbolo(l, color, color_borde, grosor, forma)))
        elif tipo == "categorizado":
            i = l.fields().indexOf(campo)
            if i < 0:
                raise ValueError(f"No existe el campo '{campo}'")
            todos = list(l.uniqueValues(i))
            orden = {str(k): i for i, k in enumerate(colores or {})}  # la leyenda sigue el orden de 'colores'
            vals = sorted((v for v in todos if _val(v) is not None), key=lambda v: (orden.get(str(_val(v)), len(orden)), str(_val(v))))
            if len(vals) > 400:
                raise ValueError(f"'{campo}' tiene {len(vals)} valores distintos; usa graduado o agrupa antes")
            r = _rampa(rampa, invertir)
            oficial = _colores_de_campo(l, campo)  # COLOR_OFICIAL (GEOCATMIN y otros servicios) si la capa lo trae
            cats = []
            for k, v in enumerate(vals):
                c = (colores or {}).get(str(_val(v))) or oficial.get(str(_val(v))) or r.color(k / max(1, len(vals) - 1)).name()
                cats.append(QgsRendererCategory(v, _simbolo(l, c, color_borde, grosor, forma), str(_val(v))))
            if len(vals) < len(todos):  # vacíos: gris neutro al final de la leyenda, nunca un color de la rampa
                c = (colores or {}).get("Sin dato") or "#d9d9d9"
                cats.append(QgsRendererCategory(None, _simbolo(l, c, color_borde, grosor, forma), "Sin dato"))
            l.setRenderer(QgsCategorizedSymbolRenderer(campo, cats))
        elif tipo == "graduado":
            r = QgsGraduatedSymbolRenderer(campo)
            r.setSourceSymbol(_simbolo(l, None, color_borde, grosor, forma))
            rampa_obj = _rampa(rampa or "Viridis", invertir)
            if cortes:
                c = sorted(float(x) for x in cortes)
                for k in range(len(c) - 1):
                    s = _simbolo(l, rampa_obj.color(k / max(1, len(c) - 2)).name(), color_borde, grosor, forma)
                    r.addClassRange(
                        QgsRendererRange(c[k], c[k + 1], s, f"{_numero(c[k], c[-1] - c[0])} - {_numero(c[k + 1], c[-1] - c[0])}")
                    )
            else:
                from qgis.core import (
                    QgsClassificationEqualInterval,
                    QgsClassificationJenks,
                    QgsClassificationPrettyBreaks,
                    QgsClassificationQuantile,
                    QgsClassificationStandardDeviation,
                )

                m = {
                    "jenks": QgsClassificationJenks,
                    "cuantiles": QgsClassificationQuantile,
                    "intervalo": QgsClassificationEqualInterval,
                    "redondos": QgsClassificationPrettyBreaks,
                    "desviacion": QgsClassificationStandardDeviation,
                }[metodo]
                r.setClassificationMethod(m())
                r.updateClasses(l, int(clases))
                r.updateColorRamp(rampa_obj)
            l.setRenderer(r)
        else:
            raise ValueError("Para vectores: simple, categorizado, graduado o archivo")
    else:
        prov = l.dataProvider()
        _suavizar(l)
        if tipo == "sombreado":
            sombra = QgsHillshadeRenderer(prov, 1, 315.0, 45.0)
            with contextlib.suppress(AttributeError):
                sombra.setMultiDirectional(True)  # luz desde varias direcciones: relieve más legible, sin laderas negras
            l.setRenderer(sombra)
        elif tipo in ("raster_color", "simple"):
            s = prov.bandStatistics(1)
            mn, mx = s.minimumValue, s.maximumValue
            rmp = _rampa(rampa or "Spectral", invertir)
            fcn = QgsColorRampShader(mn, mx)
            if cortes:
                c = sorted(float(x) for x in cortes)
                fcn.setColorRampType(_enum("Qgis.ShaderInterpolationMethod.Discrete", "QgsColorRampShader.Discrete"))
                items = [
                    QgsColorRampShader.ColorRampItem(
                        c[k + 1], rmp.color(k / max(1, len(c) - 2)), f"{_numero(c[k], c[-1] - c[0])} - {_numero(c[k + 1], c[-1] - c[0])}"
                    )
                    for k in range(len(c) - 1)
                ]
            else:
                fcn.setColorRampType(_enum("Qgis.ShaderInterpolationMethod.Linear", "QgsColorRampShader.Interpolated"))
                n = max(2, int(clases) if clases else 5)
                items = [
                    QgsColorRampShader.ColorRampItem(
                        mn + (mx - mn) * k / (n - 1), rmp.color(k / (n - 1)), _numero(mn + (mx - mn) * k / (n - 1), mx - mn)
                    )
                    for k in range(n)
                ]
            fcn.setColorRampItemList(items)
            _formato_rampa(fcn, mx - mn)
            sh = QgsRasterShader()
            sh.setRasterShaderFunction(fcn)
            l.setRenderer(QgsSingleBandPseudoColorRenderer(prov, 1, sh))
        else:
            raise ValueError("Para raster: raster_color, sombreado o archivo")
    if opacidad is not None:
        l.setOpacity(float(opacidad))
    if modo:
        from qgis.PyQt.QtGui import QPainter

        modos = {"normal": "SourceOver", "multiplicar": "Multiply", "pantalla": "Screen", "superponer": "Overlay"}
        if modo not in modos:
            raise ValueError(f"modo: {', '.join(modos)}")
        nombre_modo = "CompositionMode_" + modos[modo]
        valor = getattr(QPainter, nombre_modo, None)  # Qt5: en QPainter; Qt6 (QGIS 4): en QPainter.CompositionMode
        l.setBlendMode(valor if valor is not None else getattr(QPainter.CompositionMode, nombre_modo))
    l.triggerRepaint()
    if iface:
        iface.layerTreeView().refreshLayerSymbology(l.id())
    return {"capa": l.name(), "simbologia": tipo}


def etiquetas(capa, campo, tamano=9, color="#222222", halo=True, activar=True, letra=None, negrita=False):
    l = _capa(capa, "vector")
    if not activar:
        l.setLabelsEnabled(False)
        l.triggerRepaint()
        return {"etiquetas": False}
    s = QgsPalLayerSettings()
    s.fieldName = campo
    s.isExpression = l.fields().indexOf(campo) < 0
    f = QgsTextFormat()
    fuente = QFont(letra or "Arial")
    fuente.setBold(bool(negrita))
    f.setFont(fuente)
    f.setSize(float(tamano))
    f.setColor(QColor(color))
    if halo:
        b = QgsTextBufferSettings()
        b.setEnabled(True)
        b.setSize(0.8)
        b.setColor(QColor("white"))
        f.setBuffer(b)
    s.setFormat(f)
    l.setLabeling(QgsVectorLayerSimpleLabeling(s))
    l.setLabelsEnabled(True)
    l.triggerRepaint()
    r = {"etiquetas": True, "campo": campo}
    if letra and QFont(letra).exactMatch() is False and letra.lower() not in QFont(letra).family().lower():
        r["aviso"] = f"La letra '{letra}' no está instalada; QGIS usará una parecida"
    return r


# ------------------------------------------------------------------------------------------------ vista
# Sin ventana (QGIS sin interfaz, servidores, pruebas) la vista se guarda aquí y se dibuja con las capas visibles
_VISTA = {"extension": None}


def _lienzo():
    return iface.mapCanvas() if iface else None


def _crs_mapa():
    c = _lienzo()
    return c.mapSettings().destinationCrs() if c else _proy().crs()


def _extension_visible():
    """Extensión de las capas visibles, en el CRS del proyecto."""
    ext = QgsRectangle()
    for l in _proy().layerTreeRoot().checkedLayers():
        if l.isValid() and not l.extent().isEmpty():
            ext.combineExtentWith(QgsCoordinateTransform(l.crs(), _proy().crs(), _proy()).transformBoundingBox(l.extent()))
    return ext


def zoom(capa=None, bbox=None, crs="EPSG:4326"):
    destino = _crs_mapa()
    if capa:
        l = _capa(capa)
        ext = QgsCoordinateTransform(l.crs(), destino, _proy()).transformBoundingBox(l.extent())
    elif bbox:
        ext = QgsCoordinateTransform(QgsCoordinateReferenceSystem(crs), destino, _proy()).transformBoundingBox(QgsRectangle(*bbox))
    else:
        raise ValueError("Indica capa o bbox")
    ext.scale(1.05)
    c = _lienzo()
    if c:
        c.setExtent(ext)
        c.refresh()
    else:
        _VISTA["extension"] = QgsRectangle(ext)
    return {"vista": [ext.xMinimum(), ext.yMinimum(), ext.xMaximum(), ext.yMaximum()], "crs": destino.authid()}


def organizar(capa, visible=None, posicion=None, quitar=False, renombrar=None, grupo=None):
    l = _capa(capa)
    raiz = _proy().layerTreeRoot()
    nodo = raiz.findLayer(l.id())
    if grupo and nodo and not quitar:  # mueve la capa a un grupo del árbol (se crea si no existe)
        g = raiz.findGroup(grupo) or raiz.addGroup(grupo)
        if nodo.parent() is not g:
            clon = nodo.clone()
            g.insertChildNode(int(posicion) if posicion is not None else len(g.children()), clon)
            nodo.parent().removeChildNode(nodo)
            nodo = clon
            posicion = None
    if quitar:
        nombre = l.name()
        _proy().removeMapLayer(l.id())
        return {"quitada": nombre, "nota": "El archivo sigue en el disco"}
    if renombrar:
        l.setName(renombrar)
    if visible is not None and nodo:
        nodo.setItemVisibilityChecked(bool(visible))
    if posicion is not None and nodo:
        padre = nodo.parent()
        clon = nodo.clone()
        padre.insertChildNode(int(posicion), clon)
        padre.removeChildNode(nodo)
    return _resumen(l)


def exportar_vista(ruta, ancho=1400, alto=None, dpi=None):
    c = _lienzo()
    from qgis.core import QgsMapRendererParallelJob, QgsMapSettings

    if c:
        ms = c.mapSettings()
        w, h = ms.outputSize().width(), ms.outputSize().height()
    else:
        ms = QgsMapSettings()
        ms.setLayers(_proy().layerTreeRoot().checkedLayers())
        ms.setDestinationCrs(_proy().crs())
        ms.setTransformContext(_proy().transformContext())
        ms.setBackgroundColor(QColor("#ffffff"))
        ext = _VISTA["extension"] or _extension_visible()
        if ext.isEmpty():
            raise RuntimeError("No hay capas visibles para dibujar")
        ms.setExtent(ext)
        w, h = ext.width(), ext.height()
    alto = int(alto) if alto else int(ancho * h / max(1e-9, w))
    ms.setOutputSize(QSize(int(ancho), alto))
    if dpi:  # símbolos y textos en su tamaño real (mm y puntos) para esa resolución
        ms.setOutputDpi(float(dpi))
    job = QgsMapRendererParallelJob(ms)
    job.start()
    job.waitForFinished()
    img = job.renderedImage()
    ruta = _libre(ruta, sobrescribir=True)
    img.save(ruta, "PNG")
    return {"guardado": ruta}


# ------------------------------------------------------------------------------------------------ layouts
def _buscar_svg(nombre):
    for base in QgsApplication.svgPaths():
        r = os.path.join(base, nombre)
        if os.path.exists(r):
            return r
    return None


def _texto(layout, texto, x, y, tam, negrita=False, color="#1d1a22", ancho=None):
    t = QgsLayoutItemLabel(layout)
    t.setText(texto)
    try:
        f = QgsTextFormat()
        fu = QFont("Arial")
        fu.setBold(negrita)
        f.setFont(fu)
        f.setSize(tam)
        f.setColor(QColor(color))
        t.setTextFormat(f)
    except AttributeError:
        fu = QFont("Arial", int(tam))
        fu.setBold(negrita)
        t.setFont(fu)
        t.setFontColor(QColor(color))
    layout.addLayoutItem(t)
    t.adjustSizeToText()
    if ancho:
        t.attemptResize(QgsLayoutSize(ancho, t.sizeWithUnits().height()))
    t.attemptMove(QgsLayoutPoint(x, y))
    return t


def crear_layout(
    nombre,
    titulo,
    capa_extension=None,
    tamano="A4",
    orientacion="horizontal",
    subtitulo=None,
    autor=None,
    fuente=None,
    plantilla=None,
    leyenda=None,
    grilla=True,
    escala=None,
    marcos=None,
    textos=None,
):
    capa_ext = _capa(capa_extension) if capa_extension else None  # valida antes de crear nada
    for cfg in (marcos or {}).values():
        for c in cfg.get("capas") or []:
            _capa(c)
        if cfg.get("capa"):
            _capa(cfg["capa"])
    if plantilla and not os.path.exists(plantilla):
        raise FileNotFoundError(plantilla)
    gestor = _proy().layoutManager()
    antes = {l.name() for l in gestor.layouts()}
    try:
        return _crear_layout(
            nombre, titulo, capa_ext, tamano, orientacion, subtitulo, autor, fuente, plantilla, leyenda, grilla, escala, marcos, textos
        )
    except Exception:
        for l in list(gestor.layouts()):
            if l.name() not in antes:
                gestor.removeLayout(l)
        raise


def _crear_layout(
    nombre, titulo, capa_ext, tamano, orientacion, subtitulo, autor, fuente, plantilla, leyenda, grilla, escala, marcos=None, extra=None
):
    p = _proy()
    gestor = p.layoutManager()
    base, k = nombre, 1
    while gestor.layoutByName(nombre):
        nombre = f"{base} ({k})"
        k += 1
    lay = QgsPrintLayout(p)
    if plantilla:
        doc = QDomDocument()
        with open(plantilla, encoding="utf-8") as fh:
            doc.setContent(fh.read())
        items, ok = lay.loadFromTemplate(doc, QgsReadWriteContext())
        if not ok:
            raise RuntimeError("No se pudo cargar la plantilla")
    else:
        lay.initializeDefaults()
        from qgis.core import QgsLayoutItemPage

        ori = QgsLayoutItemPage.Landscape if orientacion.startswith("h") else QgsLayoutItemPage.Portrait
        lay.pageCollection().page(0).setPageSize(tamano, ori)
    lay.setName(nombre)
    gestor.addLayout(lay)
    pag = lay.pageCollection().page(0).pageSize()
    W, H = pag.width(), pag.height()
    mapas = [i for i in lay.items() if isinstance(i, QgsLayoutItemMap)]
    # el mapa principal: el de id «mapa»; si no, el primero que no sea un mapa secundario (ubicación, detalle...)
    mapa = next((i for i in mapas if i.id() == "mapa"), None) or next((i for i in mapas if i.id() not in (marcos or {})), None)
    if not plantilla or mapa is None:
        mapa, geo = _lienzo_chaski(lay, W, H, grilla, con_panel=not plantilla)
    # contenido del mapa
    ext = None
    if capa_ext is not None:
        if not p.crs().isValid():
            p.setCrs(capa_ext.crs())
        ext = QgsCoordinateTransform(capa_ext.crs(), p.crs(), p).transformBoundingBox(capa_ext.extent())
    elif iface:
        ext = iface.mapCanvas().extent()
    elif _VISTA["extension"] is not None:  # sin ventana: la última vista pedida con qgis_zoom
        ext = QgsRectangle(_VISTA["extension"])
    if ext is not None:
        ext.scale(1.05)
        mapa.zoomToExtent(ext)
    if escala:
        mapa.setScale(float(escala))
    elif not plantilla:
        mapa.setScale(_escala_redonda(mapa.scale()))
    textos = {
        "titulo": titulo,
        "subtitulo": subtitulo,
        "autor": autor,
        "fuente": fuente,
        "sistema": f"{p.crs().description()} ({p.crs().authid()})",
        **(extra or {}),  # cualquier otro texto de la plantilla, por su id
    }
    if plantilla:
        from qgis.core import QgsLayoutItemLabel as L

        for it in lay.items():
            if isinstance(it, L) and it.id() in textos:
                if textos[it.id()]:
                    it.setText(textos[it.id()])
                elif it.text().strip().lower() == it.id():  # marcador sin valor: no se imprime
                    it.setText("")
        _marcos(lay, mapa, marcos)
        for it in lay.items():
            if isinstance(it, QgsLayoutItemLegend):
                it.setLinkedMap(mapa)
                _filtrar_leyenda(it, leyenda)
            if isinstance(it, QgsLayoutItemScaleBar):
                if it.linkedMap() is None or it.linkedMap().id() not in (marcos or {}):
                    it.setLinkedMap(mapa)  # la escala de un mapa secundario se queda con su mapa
                _ajustar_escala(it, it.linkedMap())
        # la grilla de la plantilla conserva su estilo, pero su paso se ajusta a la zona nueva de cada mapa
        for m in mapas if mapa in mapas else [mapa]:
            with contextlib.suppress(Exception):
                e = m.extent()
                for gr in m.grids().asList():
                    paso = _paso_bonito(max(e.width(), e.height()) / (4 if m is mapa else 3))
                    gr.setIntervalX(paso)
                    gr.setIntervalY(paso)
                m.updateBoundingRect()  # sin esto, las coordenadas del borde pueden no dibujarse
                m.refresh()
    else:
        ley, cabe = _vestir_chaski(lay, mapa, geo, titulo, subtitulo, autor, fuente, leyenda, grilla)
    mapa.refresh()
    if iface:
        with contextlib.suppress(Exception):
            iface.openLayoutDesigner(lay)
    if plantilla:
        tamano, orientacion = f"{W:.0f} x {H:.0f} mm", ("horizontal" if W > H else "vertical")
    r = {"layout": nombre, "tamano": tamano, "orientacion": orientacion, "escala": round(mapa.scale())}
    if not plantilla:
        r["leyenda"] = {"cabe": cabe, "tamano_mm_y_letra": getattr(ley, "_chaski_tam", None)}
    return r


# ---- diseño propio de Chaski GIS (layout sin plantilla) ----------------------------------------------------------
# Marco general azul, mapa con coordenadas UTM en azul y cursiva negrita en los cuatro lados, rosa de los vientos,
# escala gráfica y numérica, y un panel con ubicación (país, departamento y zona), simbología y membrete.
AZUL_MARCO, CINTA_FONDO, TINTA = "#005ce6", "#ffffbe", "#111111"
_ROSA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "recursos", "rosa.svg")


def _fuente_rotulos():
    """BankGothic si está instalada (la de los mapas geológicos peruanos); si no, Arial."""
    with contextlib.suppress(Exception):
        from qgis.PyQt.QtGui import QFontDatabase

        familias = QFontDatabase.families() if hasattr(QFontDatabase, "families") else QFontDatabase().families()
        for f in ("BankGothic Md BT", "BankGothic Lt BT", "Bank Gothic"):
            if f in familias:
                return f
    return "Arial"


def _formato(familia, tam, color=TINTA, negrita=False, cursiva=False):
    f = QgsTextFormat()
    q = QFont(familia)
    q.setBold(negrita)
    q.setItalic(cursiva)
    f.setFont(q)
    f.setSize(tam)
    f.setColor(QColor(color))
    return f


def _caja(lay, x, y, w, h, relleno="255,255,255,255", borde=AZUL_MARCO, ancho=0.5):
    from qgis.core import QgsFillSymbol, QgsLayoutItemShape

    r = QgsLayoutItemShape(lay)
    r.setShapeType(_enum("QgsLayoutItemShape.Shape.Rectangle", "QgsLayoutItemShape.Rectangle"))
    r.setSymbol(QgsFillSymbol.createSimple({"color": relleno, "outline_color": borde, "outline_width": str(ancho)}))
    lay.addLayoutItem(r)
    r.attemptMove(QgsLayoutPoint(x, y))
    r.attemptResize(QgsLayoutSize(w, h))
    return r


def _rotulo(lay, texto, x, y, w, h, fmt, centro=False, ident=None, arriba=False):
    t = QgsLayoutItemLabel(lay)
    t.setText(texto)
    t.setTextFormat(fmt)
    al = getattr(Qt, "AlignmentFlag", Qt)
    t.setHAlign(al.AlignHCenter if centro else al.AlignLeft)
    t.setVAlign(al.AlignTop if arriba else al.AlignVCenter)
    lay.addLayoutItem(t)
    t.attemptMove(QgsLayoutPoint(x, y))
    t.attemptResize(QgsLayoutSize(w, h))
    if ident:
        t.setId(ident)
    return t


def _cinta(lay, texto, x, y, w, fuente):
    """Título de recuadro: cinta amarilla con borde negro dentro de un contorno azul."""
    _caja(lay, x - 1, y - 1, w + 2, 9, "255,255,255,255", AZUL_MARCO, 0.45)
    _caja(lay, x, y, w, 7, CINTA_FONDO, TINTA, 0.3)
    _rotulo(lay, texto, x, y + 0.2, w, 7, _formato(fuente, 10.5, TINTA, True), centro=True)


def _lienzo_chaski(lay, W, H, grilla, con_panel=True):
    """Marco general y mapa principal. Devuelve el mapa y la geometría del panel."""
    horizontal = W > H
    m, sep = 6, 3
    g = 7 if grilla else 2  # espacio de las coordenadas entre el recuadro y el mapa
    if con_panel:
        _caja(lay, m, m, W - 2 * m, H - 2 * m, "0,0,0,0", AZUL_MARCO, 0.8)
    x0, y0 = m + 3, m + 3
    if not con_panel:
        caja = (x0, y0, W - 2 * x0, H - 2 * y0)
        panel = None
    elif horizontal:
        ancho_panel = round(W * 0.24)
        caja = (x0, y0, W - 2 * x0 - ancho_panel - sep, H - 2 * y0)
        panel = (x0 + caja[2] + sep, y0, ancho_panel, H - 2 * y0)
    else:
        alto_panel = round(H * 0.26)
        caja = (x0, y0, W - 2 * x0, H - 2 * y0 - alto_panel - sep)
        panel = (x0, y0 + caja[3] + sep, W - 2 * x0, alto_panel)
    if con_panel:
        _caja(lay, *caja)
    mapa = QgsLayoutItemMap(lay)
    lay.addLayoutItem(mapa)
    mapa.attemptMove(QgsLayoutPoint(caja[0] + g + 2, caja[1] + g + 2))
    mapa.attemptResize(QgsLayoutSize(caja[2] - 2 * g - 4, caja[3] - 2 * g - 4))
    mapa.setFrameEnabled(True)
    mapa.setFrameStrokeColor(QColor(TINTA))
    with contextlib.suppress(Exception):
        from qgis.core import QgsLayoutMeasurement

        mapa.setFrameStrokeWidth(QgsLayoutMeasurement(0.8))
    mapa.setId("mapa")
    return mapa, {"panel": panel, "horizontal": horizontal, "W": W, "H": H}


def _vestir_chaski(lay, mapa, geo, titulo, subtitulo, autor, fuente, leyenda, grilla):
    """Grilla, rosa, escala, ubicación, simbología y membrete. Devuelve la leyenda y si cupo."""
    p = _proy()
    fr = _fuente_rotulos()
    mx, my = mapa.positionWithUnits().x(), mapa.positionWithUnits().y()
    mw, mh = mapa.sizeWithUnits().width(), mapa.sizeWithUnits().height()
    # grilla con coordenadas en los cuatro lados
    if grilla:
        with contextlib.suppress(Exception):
            from qgis.core import QgsLayoutItemMapGrid as G

            gr = G("Coordenadas", mapa)
            e = mapa.extent()
            geografico = p.crs().isGeographic()
            paso = _paso_bonito(max(e.width(), e.height()) / 5)
            gr.setIntervalX(paso)
            gr.setIntervalY(paso)
            gr.setStyle(_enum("Qgis.MapGridStyle.Lines", "QgsLayoutItemMapGrid.Solid"))
            gr.setGridLineColor(QColor(0, 0, 0, 70))
            gr.setGridLineWidth(0.1)
            gr.setAnnotationEnabled(True)
            gr.setAnnotationPrecision(2 if geografico else 0)
            gr.setAnnotationTextFormat(_formato("Arial", 7.5, AZUL_MARCO, True, True))
            gr.setAnnotationFrameDistance(1.2)
            vertical = _enum("Qgis.MapGridAnnotationDirection.Vertical", "QgsLayoutItemMapGrid.Vertical")
            for lado in ("Left", "Right"):
                gr.setAnnotationDirection(vertical, _enum(f"Qgis.MapGridBorderSide.{lado}", f"QgsLayoutItemMapGrid.{lado}"))
            gr.setFrameStyle(_enum("Qgis.MapGridFrameStyle.InteriorTicks", "QgsLayoutItemMapGrid.InteriorTicks"))
            gr.setFrameWidth(1.6)
            gr.setFramePenSize(0.3)
            mapa.grids().addGrid(gr)
            mapa.updateBoundingRect()  # sin esto, las coordenadas del borde no se dibujan
    # rosa de los vientos arriba a la derecha, dentro del mapa
    if os.path.exists(_ROSA):
        lado = max(16.0, min(32.0, min(mw, mh) * 0.13))
        r = QgsLayoutItemPicture(lay)
        r.setPicturePath(_ROSA)
        lay.addLayoutItem(r)
        r.attemptResize(QgsLayoutSize(lado, lado * 1.03))
        r.attemptMove(QgsLayoutPoint(mx + mw - lado - 4, my + 4))
        r.setId("norte")
    # escala gráfica (abajo a la izquierda) y numérica
    esc = QgsLayoutItemScaleBar(lay)
    esc.setStyle("Single Box")
    esc.setLinkedMap(mapa)
    lay.addLayoutItem(esc)
    try:
        km = _enum("Qgis.DistanceUnit.Kilometers", "QgsUnitTypes.DistanceKilometers")
        esc.applyDefaultSize(km)
        esc.setUnitLabel("Km")
    except Exception:  # noqa: BLE001
        esc.applyDefaultSize()
    esc.setNumberOfSegments(4)
    esc.setNumberOfSegmentsLeft(0)
    esc.setHeight(2.2)
    esc.setTextFormat(_formato(fr, 8, TINTA))
    esc.setBackgroundEnabled(True)
    esc.setBackgroundColor(QColor(255, 255, 255, 220))
    esc.setId("escala")
    _ajustar_escala(esc, mapa)
    esc.attemptMove(QgsLayoutPoint(mx + 3, my + mh - 13))
    num = QgsLayoutItemLabel(lay)
    num.setText("ESCALA 1:[% replace(format_number(map_get(item_variables('mapa'), 'map_scale'), 0), ',', ' ') %]")
    num.setTextFormat(_formato(fr, 9, TINTA, True))
    lay.addLayoutItem(num)
    num.adjustSizeToText()
    num.setBackgroundEnabled(True)
    num.setBackgroundColor(QColor(255, 255, 255, 220))
    num.setMarginX(1.5)
    num.setId("escala_numero")
    # panel
    px, py, pw, ph = geo["panel"]
    sep = 3
    if geo["horizontal"]:
        num.attemptMove(QgsLayoutPoint(mx + mw - 48, my + mh - 8))
        num.attemptResize(QgsLayoutSize(45, 5.5))
        alto_ubi = min(ph * 0.33, pw * 1.0)
        alto_mem = max(44.0, ph * 0.25)
        cajas = {
            "ubicacion": (px, py, pw, alto_ubi),
            "simbologia": (px, py + alto_ubi + sep, pw, ph - alto_ubi - alto_mem - 2 * sep),
            "membrete": (px, py + ph - alto_mem, pw, alto_mem),
        }
    else:
        num.attemptMove(QgsLayoutPoint(mx + mw - 48, my + mh - 8))
        num.attemptResize(QgsLayoutSize(45, 5.5))
        a = (pw - 2 * sep) / 3.2
        cajas = {
            "ubicacion": (px, py, a, ph),
            "simbologia": (px + a + sep, py, a * 1.2, ph),
            "membrete": (px + 2.2 * a + 2 * sep, py, a, ph),
        }
    for x, y, w, h in cajas.values():
        _caja(lay, x, y, w, h)
    # ubicación
    x, y, w, h = cajas["ubicacion"]
    _cinta(lay, "UBICACIÓN", x + w * 0.18, y + 3, w * 0.64, fr)
    with contextlib.suppress(Exception):
        _mapa_ubicacion(lay, mapa, x + 3, y + 13, w - 6, h - 16)
    # simbología
    x, y, w, h = cajas["simbologia"]
    _cinta(lay, "SIMBOLOGÍA", x + w * 0.18, y + 3, w * 0.64, fr)
    ley = QgsLayoutItemLegend(lay)
    ley.setTitle("")
    ley.setLinkedMap(mapa)
    ley.setBackgroundEnabled(False)
    ley.setFrameEnabled(False)
    lay.addLayoutItem(ley)
    _filtrar_leyenda(ley, leyenda)
    ley.attemptMove(QgsLayoutPoint(x + 3, y + 14))
    cabe = _ajustar_leyenda(ley, w - 6, h - 17)
    ley.setId("leyenda")
    # membrete
    x, y, w, h = cajas["membrete"]
    _rotulo(lay, titulo or "", x + 3, y + 2, w - 6, 12, _formato("Arial", 10.5, TINTA, True), centro=True, ident="titulo")
    alto_sub = 0
    if subtitulo:
        _rotulo(lay, subtitulo, x + 3, y + 13, w - 6, 7, _formato("Arial", 7.5, "#3d4248", False, True), centro=True, ident="subtitulo")
        alto_sub = 6
    yl = y + 15 + alto_sub
    _caja(lay, x, yl, w, 0.01, "0,0,0,0", AZUL_MARCO, 0.35)
    filas = [
        ("ELABORADO POR", autor or "Chaski GIS by AndeanX"),
        ("SISTEMA", f"{p.crs().description()} ({p.crs().authid()})"),
        ("FUENTE", fuente or "Indicar la fuente de los datos"),
    ]
    yy = yl + 1.5
    alto_fila = min(8.0, max(4.5, (y + h - 9 - yy) / len(filas)))
    for k, v in filas:
        _rotulo(lay, k, x + 3, yy, 24, alto_fila, _formato("Arial", 6, TINTA, True), arriba=True)
        _rotulo(lay, v, x + 27, yy, w - 30, alto_fila, _formato("Arial", 6, "#3d4248"), arriba=True)
        yy += alto_fila
    _rotulo(lay, "Chaski GIS by AndeanX", x + 3, y + h - 7, w - 26, 5, _formato("Arial", 5.5, "#8d8996", False, True))
    _rotulo(lay, "MAPA N.°", x + w - 26, y + h - 8, 13, 6, _formato("Arial", 6, TINTA, True))
    _rotulo(lay, "01", x + w - 13, y + h - 9.5, 11, 8, _formato("Arial", 14, TINTA, True, True), ident="numero")
    return ley, cabe


def _mapa_ubicacion(lay, principal, x, y, w, h):
    """País y departamentos (mapa mundial de QGIS), el departamento de la zona en naranja y la zona en rojo."""
    from qgis.core import (
        QgsFillSymbol,
        QgsLayoutItemMapOverview,
        QgsPointXY,
        QgsRuleBasedRenderer,
        QgsVectorLayer,
    )

    p = _proy()
    ruta = os.path.join(QgsApplication.pkgDataPath(), "resources", "data", "world_map.gpkg")
    if not os.path.exists(ruta):
        return None
    wgs = QgsCoordinateReferenceSystem("EPSG:4326")
    c = principal.extent().center()
    c = QgsCoordinateTransform(p.crs(), wgs, p).transform(QgsPointXY(c.x(), c.y()))

    def capa(tabla, nombre):
        ya = p.mapLayersByName(nombre)
        if ya:
            return ya[0]
        v = QgsVectorLayer(f"{ruta}|layername={tabla}", nombre, "ogr")
        if v.isValid():
            p.addMapLayer(v, False)  # solo para el recuadro: no aparece en la lista de capas
        return v if v.isValid() else None

    paises = capa("countries", "Chaski · países (ubicación)")
    deptos = capa("states_provinces", "Chaski · departamentos (ubicación)")
    if paises is None or deptos is None:
        return None
    rq = QgsFeatureRequest().setFilterRect(QgsRectangle(c.x() - 1e-6, c.y() - 1e-6, c.x() + 1e-6, c.y() + 1e-6))
    depto = next((f for f in deptos.getFeatures(rq) if f.geometry().contains(QgsGeometry.fromPointXY(c))), None)
    pais_a3 = depto["adm0_a3"] if depto else None
    nombre_depto = depto["name"] if depto else ""
    simple = QgsFillSymbol.createSimple

    def reglas(capa, reglas_):
        raiz = QgsRuleBasedRenderer.Rule(None)
        for filtro, sim in reglas_:
            raiz.appendChild(QgsRuleBasedRenderer.Rule(sim, filterExp=filtro))
        capa.setRenderer(QgsRuleBasedRenderer(raiz))

    reglas(paises, [("", simple({"color": "#ece9e2", "outline_color": "#9a958c", "outline_width": "0.15"}))])
    if pais_a3:
        nd = nombre_depto.replace("'", "''")
        reglas(
            deptos,
            [
                (
                    f"\"adm0_a3\" = '{pais_a3}' AND \"name\" = '{nd}'",
                    simple({"color": "#f6a54a", "outline_color": "#5c5c5c", "outline_width": "0.12"}),
                ),
                (
                    f"\"adm0_a3\" = '{pais_a3}' AND \"name\" <> '{nd}'",
                    simple({"color": "#fbf3df", "outline_color": "#8b8b8b", "outline_width": "0.1"}),
                ),
            ],
        )
    m = QgsLayoutItemMap(lay)
    lay.addLayoutItem(m)
    m.attemptMove(QgsLayoutPoint(x, y))
    m.attemptResize(QgsLayoutSize(w, h))
    m.setCrs(wgs)
    m.setLayers([deptos, paises])
    m.setKeepLayerSet(True)
    m.setBackgroundEnabled(True)
    m.setBackgroundColor(QColor("#bfe3f5"))
    m.setFrameEnabled(True)
    m.setFrameStrokeColor(QColor(TINTA))
    if pais_a3:
        caja = None
        for f in paises.getFeatures(QgsFeatureRequest().setFilterExpression(f"\"ISO_A3\" = '{pais_a3}'")):
            caja = f.geometry().boundingBox()
        if caja is None:
            caja = depto.geometry().boundingBox()
    else:
        caja = QgsRectangle(c.x() - 8, c.y() - 8, c.x() + 8, c.y() + 8)
    caja.scale(1.12)
    m.zoomToExtent(caja)
    ov = QgsLayoutItemMapOverview("Zona", m)
    ov.setLinkedMap(principal)
    ov.setFrameSymbol(simple({"color": "230,0,0,90", "outline_color": "#e60000", "outline_width": "0.7"}))
    m.overviews().addOverview(ov)
    if nombre_depto:
        t = _rotulo(lay, nombre_depto.upper(), x + 1.5, y + h - 6, w - 3, 5, _formato("Arial", 6.5, "#ffffff", True))
        t.setBackgroundEnabled(False)
        with contextlib.suppress(Exception):
            fmt = t.textFormat()
            from qgis.core import QgsTextBackgroundSettings

            fondo = QgsTextBackgroundSettings()
            fondo.setEnabled(True)
            fondo.setFillColor(QColor(AZUL_MARCO))
            fondo.setSize(QSizeF(1.2, 0.6))
            fmt.setBackground(fondo)
            t.setTextFormat(fmt)
    m.setId("ubicacion")
    m.refresh()
    return m


def _marcos(lay, principal, marcos):
    """Mapas secundarios de una plantilla (ubicación, detalle...), por su id: capas propias, encuadre y recuadro.
    marcos = {id: {"capas": [...], "capa": encuadrar, "bbox": [xmin, ymin, xmax, ymax], "crs_bbox": "EPSG:4326",
    "crs": "EPSG:4326", "escala": 30000, "margen": 0.05, "muestra": id del mapa cuyo encuadre se dibuja como recuadro,
    "fondo": "#bfe3f5"}}"""
    if not marcos:
        return
    from qgis.core import QgsCoordinateReferenceSystem, QgsFillSymbol, QgsLayoutItemMapOverview

    p = _proy()
    por_id = {i.id(): i for i in lay.items() if isinstance(i, QgsLayoutItemMap)}
    por_id.setdefault("mapa", principal)
    faltan = [k for k in marcos if k not in por_id]
    if faltan:
        raise ValueError(f"La plantilla no tiene mapas con id {faltan}. Tiene: {sorted(por_id)}")
    for ident, cfg in marcos.items():
        m = por_id[ident]
        if cfg.get("crs"):
            m.setCrs(QgsCoordinateReferenceSystem(cfg["crs"]))
        crs_m = m.crs() if m.crs().isValid() else p.crs()
        if cfg.get("capas"):
            m.setLayers([_capa(c) for c in cfg["capas"]])
            m.setKeepLayerSet(True)
            m.setKeepLayerStyles(False)
        ext = None
        if cfg.get("bbox"):
            b = cfg["bbox"]
            ext = QgsRectangle(b[0], b[1], b[2], b[3])
            if cfg.get("crs_bbox"):
                ext = QgsCoordinateTransform(QgsCoordinateReferenceSystem(cfg["crs_bbox"]), crs_m, p).transformBoundingBox(ext)
        elif cfg.get("capa"):
            c = _capa(cfg["capa"])
            ext = QgsCoordinateTransform(c.crs(), crs_m, p).transformBoundingBox(c.extent())
            ext.scale(1 + 2 * float(cfg.get("margen", 0.05)))
        if ext is not None:
            m.zoomToExtent(ext)
        if cfg.get("escala"):
            m.setScale(float(cfg["escala"]))
        if cfg.get("fondo"):  # color de fondo del mapa (p. ej. el mar donde no hay datos)
            m.setBackgroundEnabled(True)
            m.setBackgroundColor(QColor(cfg["fondo"]))
        if cfg.get("muestra"):
            otro = por_id.get(cfg["muestra"])
            if otro is None:
                raise ValueError(f"muestra: no hay un mapa con id '{cfg['muestra']}'")
            ov = QgsLayoutItemMapOverview(f"Recuadro {cfg['muestra']}", m)
            ov.setLinkedMap(otro)
            ov.setFrameSymbol(
                QgsFillSymbol.createSimple(
                    {"color": "255,0,0,25", "outline_color": cfg.get("color_recuadro", "#e60000"), "outline_width": "0.6"}
                )
            )
            m.overviews().addOverview(ov)
        m.refresh()


def _filtrar_leyenda(ley, leyenda=None):
    """Solo las capas pedidas, en el orden pedido; sin lista, las que se ven en el mapa."""
    if leyenda:
        ley.setAutoUpdateModel(False)
        raiz = ley.model().rootGroup()
        for n in list(raiz.findLayers()):
            if n.layer() and n.layer().name() not in leyenda:
                n.parent().removeChildNode(n)
        for nombre in reversed(leyenda):  # orden pedido
            n = next((x for x in raiz.findLayers() if x.layer() and x.layer().name() == nombre), None)
            if n is not None and n.parent() is raiz:
                clon = n.clone()
                raiz.insertChildNode(0, clon)
                raiz.removeChildNode(n)
    else:
        with contextlib.suppress(AttributeError):
            ley.setLegendFilterByMapEnabled(True)
    _limpiar_leyenda(ley)


def _limpiar_leyenda(ley):
    """Quita de la leyenda los rótulos técnicos de los rásteres ('Band 1 (Gray)', 'Banda 1') y deja solo los colores."""
    from qgis.core import QgsLayerTreeLayer, QgsMapLayerLegendUtils, QgsRasterLayer

    if not any(isinstance(n.layer(), QgsRasterLayer) for n in ley.model().rootGroup().findLayers()):
        return
    ley.setAutoUpdateModel(False)  # primero: al congelar la leyenda, QGIS copia el árbol y los nodos cambian
    modelo = ley.model()
    for nodo in modelo.rootGroup().findLayers():
        if not isinstance(nodo, QgsLayerTreeLayer) or not isinstance(nodo.layer(), QgsRasterLayer):
            continue
        hijos = modelo.layerOriginalLegendNodes(nodo) if hasattr(modelo, "layerOriginalLegendNodes") else modelo.layerLegendNodes(nodo)
        quedan = []
        for i, h in enumerate(hijos):
            t = str(h.data(0) or "")
            if t.lower().startswith(("band ", "banda ")) or t.lower() in ("gray", "gris"):
                continue
            quedan.append(i)
        if len(quedan) < len(hijos):
            QgsMapLayerLegendUtils.setLegendNodeOrder(nodo, quedan)
            modelo.refreshLayerLegend(nodo)


def _ajustar_leyenda(ley, ancho_max, alto_max):
    """Achica letra y símbolos (y usa columnas si hay espacio) hasta que la leyenda quepa en su panel."""
    from qgis.core import QgsLegendStyle

    estilos = [getattr(getattr(QgsLegendStyle, "Style", QgsLegendStyle), n) for n in ("SymbolLabel", "Subgroup", "Group", "Title")]
    # QGIS no mide la leyenda hasta dibujarla una vez: se dibuja la página en memoria
    with contextlib.suppress(Exception):
        QgsLayoutExporter(ley.layout()).renderPageToImage(0, QSize(300, 220))
    for tam, cols, alto_sim in ((9, 1, 4), (8, 1, 3.5), (7, 1, 3), (7, 2, 3), (6, 2, 2.5), (6, 3, 2.5), (5, 3, 2)):
        for k, e in enumerate(estilos):
            with contextlib.suppress(Exception):
                st = ley.style(e)
                f = st.textFormat()
                f.setSize(tam + (0, 0.5, 1, 2)[k])
                st.setTextFormat(f)
                ley.setStyle(e, st)
        ley.setSymbolHeight(alto_sim)
        ley.setSymbolWidth(alto_sim * 1.6)
        ley.setColumnCount(cols)
        ley.setSplitLayer(cols > 1)
        with contextlib.suppress(Exception):
            ley.updateLegend()
        ley.refresh()
        ley.adjustBoxSize()
        t = ley.sizeWithUnits()
        ley._chaski_tam = (round(t.width(), 1), round(t.height(), 1), tam, cols)
        if t.height() <= alto_max and t.width() <= ancho_max:
            return True
    return False


def _ajustar_escala(esc, mapa):
    """Escala de plantilla: empieza en 0 y sus tramos se ajustan a la zona (más o menos un tercio del ancho del mapa)."""
    with contextlib.suppress(Exception):
        e = mapa.extent()
        if _proy().crs().isGeographic():
            return
        n = max(1, esc.numberOfSegments())
        esc.setNumberOfSegmentsLeft(0)
        unidad = 0.0  # unidades del mapa por unidad de la escala (1000 si el mapa va en metros y la escala en km)
        with contextlib.suppress(Exception):
            from qgis.core import QgsUnitTypes

            unidad = QgsUnitTypes.fromUnitToUnitFactor(esc.units(), _proy().crs().mapUnits())
        if not unidad or unidad != unidad:  # escala en "unidades del mapa"
            unidad = esc.mapUnitsPerScaleBarUnit() or 1.0
        esc.setUnitsPerSegment(_paso_bonito(e.width() / unidad / 3 / n))
        esc.update()


def _escala_redonda(e):
    """La escala que sigue hacia arriba con dos cifras redondas: 269 379 -> 275 000, 48 200 -> 50 000."""
    import math

    if e <= 0:
        return e
    b = 10 ** (math.floor(math.log10(e)) - 1)
    for k in (10, 12, 12.5, 15, 17.5, 20, 22.5, 25, 27.5, 30, 35, 40, 45, 50, 60, 70, 75, 80, 90, 100):
        if e <= k * b:
            return k * b
    return 100 * b


def _paso_bonito(x):
    import math

    if x <= 0:
        return 1
    e = 10 ** math.floor(math.log10(x))
    for k in (1, 2, 2.5, 5, 10):
        if x <= k * e:
            return k * e
    return 10 * e


def exportar_layout(nombre, ruta, dpi=300, sobrescribir=False):
    lay = _proy().layoutManager().layoutByName(nombre)
    if not lay:
        raise ValueError(f"No existe el layout '{nombre}'. Hay: {[l.name() for l in _proy().layoutManager().layouts()]}")
    ruta = _libre(ruta, sobrescribir)
    ex = QgsLayoutExporter(lay)
    ext = os.path.splitext(ruta)[1].lower()
    if ext == ".pdf":
        s = QgsLayoutExporter.PdfExportSettings()
        s.dpi = dpi
        r = ex.exportToPdf(ruta, s)
    elif ext == ".svg":
        s = QgsLayoutExporter.SvgExportSettings()
        s.dpi = dpi
        r = ex.exportToSvg(ruta, s)
    else:
        s = QgsLayoutExporter.ImageExportSettings()
        s.dpi = dpi
        r = ex.exportToImage(ruta, s)
    if r != QgsLayoutExporter.Success:
        raise RuntimeError(f"Falló la exportación (código {r})")
    return {"guardado": ruta}


def abrir_layout(nombre):
    lay = _proy().layoutManager().layoutByName(nombre)
    if not lay:
        raise ValueError(f"No existe el layout '{nombre}'. Hay: {[l.name() for l in _proy().layoutManager().layouts()]}")
    if not iface:
        return {"abierto": False, "aviso": "QGIS corre sin ventana: exporta el layout para verlo"}
    disenador = iface.openLayoutDesigner(lay)
    if disenador and disenador.view():
        QTimer.singleShot(400, disenador.view().zoomFull)  # la hoja entera a la vista
    return {"abierto": True, "layout": nombre}


def _aviso_utm(crs):
    """Si es una zona UTM WGS 84 que no corresponde al lugar de las capas, dice cuál sí."""
    cod = crs.authid().upper()
    if not (cod.startswith("EPSG:326") or cod.startswith("EPSG:327")) or len(cod) != 10:
        return None
    centro = _centro_de_trabajo()
    if not centro:
        return None
    lon, lat = centro
    zona = int((lon + 180) // 6) + 1
    correcto = f"EPSG:{32600 + zona if lat >= 0 else 32700 + zona}"
    usada, sur = int(cod[-2:]), cod.startswith("EPSG:327")
    if abs(usada - zona) <= 1 and sur == (lat < 0):
        return None
    return (
        f"Ojo: {cod} es la zona UTM {usada}{'S' if sur else 'N'}, pero tus capas están en lon {lon:.2f}, lat {lat:.2f}, "
        f"que corresponde a la zona {zona}{'S' if lat < 0 else 'N'} ({correcto}). Las distancias y áreas saldrán deformadas."
    )


def proyecto_archivo(accion, ruta=None, forzar=False, crs=None, color=None):
    p = _proy()
    if accion == "fondo":
        nuevo = QColor(color or "")
        if not nuevo.isValid():
            raise ValueError(f"Color no válido: {color} (usa uno como '#bfe3f5')")
        p.setBackgroundColor(nuevo)
        c = _lienzo()
        if c:
            c.setCanvasColor(nuevo)
            c.refresh()
        return {"fondo": nuevo.name()}
    if accion == "crs":
        nuevo = QgsCoordinateReferenceSystem(crs or "")
        if not nuevo.isValid():
            raise ValueError(f"Sistema de coordenadas no válido: {crs} (usa un código como EPSG:32718)")
        p.setCrs(nuevo)
        c = _lienzo()
        if c:
            c.refresh()
        _VISTA["extension"] = None
        res = {"crs": nuevo.authid(), "descripcion": nuevo.description()}
        aviso = _aviso_utm(nuevo)
        if aviso:
            res["aviso"] = aviso
        return res
    if accion == "guardar_como":
        destino = _libre(ruta or (os.path.splitext(p.fileName())[0] + "_copia.qgz"))
        if not p.write(destino):
            raise RuntimeError("No se pudo guardar")
        return {"guardado": destino}
    if accion == "guardar":
        if not forzar:
            raise PermissionError("Para guardar sobre el proyecto actual usa forzar=True (o guardar_como para una copia)")
        p.write()
        return {"guardado": p.fileName()}
    if accion == "abrir":
        if p.isDirty() and not forzar:
            raise PermissionError("El proyecto actual tiene cambios sin guardar; guárdalo o usa forzar=True")
        if not p.read(ruta):
            raise RuntimeError(f"No se pudo abrir {ruta}")
        return {"abierto": ruta, "capas": len(p.mapLayers())}
    raise ValueError("accion: guardar_como, guardar, abrir, crs o fondo")


# ------------------------------------------------------------------------------------------- código libre
def _python_permitido():
    v = QSettings().value("chaski_gis/permitir_python", False)
    return v is True or str(v).lower() == "true"


def ejecutar_python(codigo):
    if not _python_permitido():
        raise PermissionError("El código libre está desactivado. Actívalo en QGIS: menú Complementos > Chaski GIS > Permitir código Python")
    import processing
    import qgis.core as qc

    ns = {n: getattr(qc, n) for n in dir(qc) if n.startswith("Qgs") or n == "Qgis"}
    ns.update(iface=iface, project=_proy(), processing=processing, resultado=None)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(codigo, ns)
    return {
        "salida": buf.getvalue()[-8000:],
        "resultado": _val(ns.get("resultado")) if not isinstance(ns.get("resultado"), (list, dict)) else ns.get("resultado"),
    }


ORDENES = {
    f.__name__: f
    for f in (
        ping,
        proyecto,
        capas,
        cargar_capa,
        cargar_servicio,
        info_capa,
        atributos,
        valores,
        seleccionar,
        guardar_capa,
        actualizar_campo,
        buscar_algoritmos,
        ayuda_algoritmo,
        ejecutar_algoritmo,
        estilo,
        etiquetas,
        zoom,
        organizar,
        exportar_vista,
        crear_layout,
        exportar_layout,
        abrir_layout,
        proyecto_archivo,
        ejecutar_python,
    )
}


def despachar(cmd, args):
    if cmd not in ORDENES:
        raise ValueError(f"Orden desconocida: {cmd}")
    return ORDENES[cmd](**args)
