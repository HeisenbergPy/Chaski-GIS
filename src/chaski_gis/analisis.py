"""Análisis sin QGIS ni ArcGIS abiertos: geoprocesos vectoriales, crear capas desde coordenadas, conversión de formatos
(KML, KMZ, GPX, DXF, GeoJSON, GPKG, SHP, CSV, Excel), conversión de coordenadas (grados, GMS y UTM), estadísticas por
grupos y gráficos listos para informes.

Nunca modifica los archivos de origen: cada resultado se guarda como archivo nuevo.
"""

from __future__ import annotations

import re
import tempfile
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

from .locales import _json_seguro, _salida_por_defecto, guardar, leer_df, utm_sugerido
from .seguridad import ruta_libre

# colores de la marca para los gráficos (violeta AndeanX y tonos que se distinguen bien)
PALETA = ["#7b3df0", "#19a7a0", "#f0a33d", "#d9487a", "#3b82c4", "#8bb83a", "#a5683a", "#6b6b8a", "#c4a5ff", "#2f5f9e"]


# --------------------------------------------------------------------------------------------- lectura
def leer_capa(ruta: str, capa: str | None = None):
    """Lee una capa (también KMZ y KML con varias carpetas). Devuelve un GeoDataFrame."""
    import geopandas as gpd
    import pyogrio

    p = Path(ruta).expanduser()
    if p.suffix.lower() == ".kmz":
        tmp = Path(tempfile.mkdtemp(prefix="chaski_kmz_"))
        with zipfile.ZipFile(p) as z:
            kml = next((n for n in z.namelist() if n.lower().endswith(".kml")), None)
            if not kml:
                raise ValueError("El KMZ no tiene un archivo KML adentro")
            destino = tmp / "doc.kml"
            destino.write_bytes(z.read(kml))
        p = destino
    if p.suffix.lower() == ".kml" and not capa:
        capas = [c[0] for c in pyogrio.list_layers(p)]
        if len(capas) > 1:
            partes = []
            for c in capas:
                g = gpd.read_file(p, layer=c)
                if len(g):
                    g["carpeta"] = c
                    partes.append(g)
            if not partes:
                raise ValueError("El KML no tiene elementos")
            return gpd.GeoDataFrame(pd.concat(partes, ignore_index=True), crs=partes[0].crs)
    g = leer_df(str(p), capa=capa)
    if not hasattr(g, "geometry"):
        raise ValueError(f"{ruta} no es una capa con geometría (es una tabla)")
    return g


def a_metros(g):
    """Copia en un sistema métrico: si está en grados, la UTM de su zona. Devuelve (capa, crs)."""
    if g.crs is None:
        raise ValueError("La capa no tiene sistema de coordenadas definido; asígnalo primero")
    if not g.crs.is_geographic:
        return g, g.crs
    c = g.to_crs(4326).geometry.union_all().centroid if hasattr(g.geometry, "union_all") else g.to_crs(4326).unary_union.centroid
    crs = utm_sugerido(c.x, c.y)
    return g.to_crs(crs), crs


def _bbox_poligono(bbox: list[float], crs):
    import geopandas as gpd
    from shapely.geometry import box

    if len(bbox) != 4:
        raise ValueError("bbox = [oeste, sur, este, norte] en grados")
    return gpd.GeoDataFrame(geometry=[box(*bbox)], crs=4326).to_crs(crs)


# --------------------------------------------------------------------------------------------- geoprocesos
OPERACIONES = {
    "buffer": "área de influencia de 'distancia' metros (disolver=True une todo)",
    "recortar": "recorta con otra capa de polígonos o con un bbox en grados",
    "intersectar": "partes comunes de dos capas, con los campos de ambas",
    "diferencia": "lo que queda de la capa al quitarle la otra",
    "unir_espacial": "agrega a cada elemento los campos del elemento de la otra capa que lo toca",
    "contar_en": "cuántos elementos de la otra capa (p. ej. muestras) caen en cada polígono",
    "disolver": "une elementos por un campo (p. ej. por unidad geológica)",
    "medir": "agrega área (m², ha), perímetro o longitud (m) y coordenadas, en UTM",
    "centroides": "un punto dentro de cada polígono",
    "simplificar": "simplifica bordes con 'tolerancia' metros",
    "envolvente": "polígono que envuelve todo (o por campo)",
}


def geoproceso(
    operacion: str,
    ruta: str,
    otra: str | None = None,
    distancia: float | None = None,
    campo: str | None = None,
    bbox: list[float] | None = None,
    tolerancia: float | None = None,
    disolver: bool = False,
    capa: str | None = None,
    capa_otra: str | None = None,
    salida: str | None = None,
) -> dict:
    import geopandas as gpd

    op = operacion.lower().strip()
    if op not in OPERACIONES:
        raise ValueError(f"Operación desconocida '{operacion}'. Opciones: {OPERACIONES}")
    a = leer_capa(ruta, capa)
    crs0 = a.crs
    b = leer_capa(otra, capa_otra) if otra else None
    if op in {"intersectar", "diferencia", "unir_espacial", "contar_en"} and b is None:
        raise ValueError(f"'{op}' necesita la otra capa (parámetro otra)")
    if b is not None and b.crs != a.crs:
        b = b.to_crs(a.crs)
    extra: dict = {}

    if op == "buffer":
        if not distancia:
            raise ValueError("buffer necesita distancia (en metros)")
        m, _ = a_metros(a)
        m = m.copy()
        m["geometry"] = m.geometry.buffer(float(distancia))
        if disolver:
            m = gpd.GeoDataFrame(geometry=[m.geometry.union_all()], crs=m.crs)
        r = m.to_crs(crs0)
    elif op == "recortar":
        if b is None and not bbox:
            raise ValueError("recortar necesita otra capa (otra) o un bbox")
        mascara = b if b is not None else _bbox_poligono(bbox, crs0)
        r = gpd.clip(a, mascara)
    elif op == "intersectar":
        r = gpd.overlay(a, b, how="intersection", keep_geom_type=False)
    elif op == "diferencia":
        r = gpd.overlay(a, b, how="difference")
    elif op == "unir_espacial":
        r = gpd.sjoin(a, b, how="left", predicate="intersects").drop(columns="index_right", errors="ignore")
        r = r[~r.index.duplicated(keep="first")]
    elif op == "contar_en":
        j = gpd.sjoin(b, a, how="inner", predicate="within")
        cuenta = j.groupby("index_right").size()
        r = a.copy()
        r["n_dentro"] = cuenta.reindex(r.index).fillna(0).astype(int).values
        extra["total_contados"] = int(cuenta.sum())
    elif op == "disolver":
        r = a.dissolve(by=campo, as_index=False) if campo else gpd.GeoDataFrame(geometry=[a.geometry.union_all()], crs=crs0)
    elif op == "medir":
        m, crs_m = a_metros(a)
        r = a.copy()
        tipos = set(m.geometry.geom_type.dropna())
        if tipos & {"Polygon", "MultiPolygon"}:
            r["area_m2"] = m.geometry.area.round(2).values
            r["area_ha"] = (m.geometry.area / 1e4).round(4).values
            r["perim_m"] = m.geometry.length.round(2).values
            extra["area_total_ha"] = round(float(m.geometry.area.sum() / 1e4), 4)
        if tipos & {"LineString", "MultiLineString"}:
            r["long_m"] = m.geometry.length.round(2).values
            extra["longitud_total_km"] = round(float(m.geometry.length.sum() / 1000), 3)
        if tipos & {"Point"}:
            r["este"] = m.geometry.x.round(2).values
            r["norte"] = m.geometry.y.round(2).values
            geo = a.to_crs(4326)
            r["lon"] = geo.geometry.x.round(6).values
            r["lat"] = geo.geometry.y.round(6).values
        extra["medido_en"] = str(crs_m)
    elif op == "centroides":
        r = a.copy()
        r["geometry"] = a.geometry.representative_point()
    elif op == "simplificar":
        if not tolerancia:
            raise ValueError("simplificar necesita tolerancia (en metros)")
        m, _ = a_metros(a)
        m = m.copy()
        m["geometry"] = m.geometry.simplify(float(tolerancia), preserve_topology=True)
        r = m.to_crs(crs0)
    else:  # envolvente
        if campo:
            r = a.dissolve(by=campo, as_index=False)
            r["geometry"] = r.geometry.convex_hull
        else:
            r = gpd.GeoDataFrame(geometry=[a.geometry.union_all().convex_hull], crs=crs0)

    if len(r) == 0:
        return {"elementos": 0, "aviso": "El resultado quedó vacío (las capas no se tocan o el recorte no cubre nada)"}
    g = guardar(r, salida or _salida_por_defecto(ruta, op))
    return {**g, "operacion": op, "elementos": len(r), "crs": str(r.crs), **extra}


# --------------------------------------------------------------------------------------------- crear capas
def _par_de_numeros(c):
    """Normaliza coordenadas que llegan como texto: "780500, 9201000", "780500 9201000" o "[[1, 2], [3, 4]]"."""
    import json
    import re

    if isinstance(c, str):
        t = c.strip()
        if t.startswith("["):
            return _par_de_numeros(json.loads(t))
        nums = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", t)]
        if len(nums) < 2 or len(nums) % 2:
            raise ValueError(f"No entiendo la coordenada {c!r}: usa [x, y]")
        return [nums[0], nums[1]] if len(nums) == 2 else [[nums[i], nums[i + 1]] for i in range(0, len(nums), 2)]
    if isinstance(c, (list, tuple)):
        if c and all(isinstance(v, (int, float)) for v in c):
            return list(c)
        return [_par_de_numeros(v) for v in c]
    return c


def crear(
    geometria: str,
    coordenadas: list,
    crs: str = "EPSG:4326",
    atributos: list[dict] | dict | None = None,
    salida: str | None = None,
) -> dict:
    """Crea una capa desde coordenadas: puntos [[x, y], ...], una línea [[x, y], ...] o un polígono (p. ej. los
    vértices de una concesión en UTM). Para varios polígonos o líneas, una lista de listas."""
    import geopandas as gpd
    from shapely.geometry import LineString, Point, Polygon

    tipo = geometria.lower().strip()
    coordenadas = _par_de_numeros(coordenadas)
    if not coordenadas:
        raise ValueError("Faltan coordenadas")
    if tipo in {"punto", "puntos"}:
        geoms = [Point(float(c[0]), float(c[1])) for c in coordenadas]
    else:
        partes = coordenadas if isinstance(coordenadas[0][0], (list, tuple)) else [coordenadas]
        if tipo in {"linea", "línea", "lineas", "líneas"}:
            geoms = [LineString([(float(x), float(y)) for x, y, *_ in p]) for p in partes]
        elif tipo in {"poligono", "polígono", "poligonos", "polígonos"}:
            geoms = [Polygon([(float(x), float(y)) for x, y, *_ in p]) for p in partes]
            malos = [i for i, g in enumerate(geoms) if not g.is_valid]
            if malos:
                geoms = [g.buffer(0) if i in malos else g for i, g in enumerate(geoms)]
        else:
            raise ValueError("geometria = puntos, linea o poligono")
    if isinstance(atributos, dict):
        atributos = [atributos] * len(geoms)
    df = pd.DataFrame(atributos or [{} for _ in geoms])
    if len(df) != len(geoms):
        raise ValueError(f"Hay {len(geoms)} geometrías y {len(df)} filas de atributos")
    g = gpd.GeoDataFrame(df, geometry=geoms, crs=crs)
    destino = salida or str(Path(tempfile.gettempdir()) / f"chaski_{tipo}.gpkg")
    r = guardar(g, destino)
    info = {**r, "elementos": len(g), "crs": crs}
    if tipo.startswith("pol"):
        m, _ = a_metros(g)
        info["area_ha"] = round(float(m.geometry.area.sum() / 1e4), 4)
    return info


# --------------------------------------------------------------------------------------------- convertir formatos
FORMATOS = {
    "shp": ".shp",
    "gpkg": ".gpkg",
    "geojson": ".geojson",
    "kml": ".kml",
    "kmz": ".kmz",
    "gpx": ".gpx",
    "dxf": ".dxf",
    "csv": ".csv",
    "xlsx": ".xlsx",
    "fgb": ".fgb",
}


def convertir(ruta: str, formato: str, salida: str | None = None, capa: str | None = None) -> dict:
    """Convierte una capa a otro formato: shp, gpkg, geojson, kml, kmz (Google Earth), gpx (GPS), dxf (AutoCAD),
    csv o xlsx (puntos con x/y y lon/lat; otras geometrías en WKT)."""
    fmt = formato.lower().strip(". ")
    if fmt not in FORMATOS:
        raise ValueError(f"Formato desconocido. Opciones: {list(FORMATOS)}")
    g = leer_capa(ruta, capa)
    destino = Path(salida) if salida else Path(_salida_por_defecto(ruta, "conv", FORMATOS[fmt]))
    aviso: dict = {}
    if fmt in {"kml", "kmz", "gpx"} and g.crs is not None and g.crs.to_epsg() != 4326:
        g = g.to_crs(4326)
        aviso["reproyectado_a"] = "EPSG:4326 (lo pide el formato)"
    if fmt in {"csv", "xlsx"}:
        d = pd.DataFrame(g.drop(columns="geometry"))
        if set(g.geometry.geom_type.dropna()) <= {"Point"}:
            d["x"] = g.geometry.x
            d["y"] = g.geometry.y
            if g.crs is not None and not g.crs.is_geographic:
                geo = g.to_crs(4326)
                d["lon"] = geo.geometry.x.round(7)
                d["lat"] = geo.geometry.y.round(7)
        else:
            d["wkt"] = g.geometry.to_wkt()
        d["crs"] = str(g.crs) if g.crs else ""
        return {**guardar(d, str(destino)), **aviso, "elementos": len(d)}
    if fmt == "kmz":
        tmp = Path(tempfile.mkdtemp(prefix="chaski_kmz_")) / "doc.kml"
        g.to_file(tmp, driver="KML")
        p = ruta_libre(str(destino))
        with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(tmp, "doc.kml")
        return {"guardado": str(p), "elementos": len(g), **aviso}
    if fmt == "gpx":
        tipos = set(g.geometry.geom_type.dropna())
        p = ruta_libre(str(destino))
        nombre = next((c for c in g.columns if c.lower() in {"name", "nombre", "estacion", "estación", "id", "codigo", "código"}), None)
        sal = g[["geometry"]].copy()
        sal["name"] = g[nombre].astype(str) if nombre else [f"P{i + 1}" for i in range(len(g))]
        if tipos <= {"Point"}:
            sal.to_file(p, driver="GPX", layer="waypoints")
        elif tipos <= {"LineString", "MultiLineString"}:
            sal["geometry"] = sal.geometry.apply(
                lambda x: x if x.geom_type == "MultiLineString" else __import__("shapely").MultiLineString([x])
            )
            sal.to_file(p, driver="GPX", layer="tracks")
        else:
            raise ValueError("GPX solo guarda puntos (waypoints) o líneas (tracks)")
        return {"guardado": str(p), "elementos": len(g), **aviso}
    if fmt == "dxf":
        p = ruta_libre(str(destino))
        g[["geometry"]].to_file(p, driver="DXF")
        return {"guardado": str(p), "elementos": len(g), "aviso": "DXF guarda solo la geometría (sin atributos)"}
    return {**guardar(g, str(destino)), **aviso, "elementos": len(g)}


# --------------------------------------------------------------------------------------------- coordenadas
_GMS = re.compile(
    r"(?P<g>-?\d+(?:[.,]\d+)?)\s*[°º d]\s*"
    r"(?:(?P<m>\d+(?:[.,]\d+)?)\s*['’′m]\s*)?"
    r"(?:(?P<s>\d+(?:[.,]\d+)?)\s*(?:\"|”|″|''|s)\s*)?"
    r"(?P<h>[NSEWOnsewo])?"
)


def _num(t: str) -> float:
    return float(t.replace(",", "."))


def _parsear_texto(t: str) -> tuple[float, float]:
    """'12°03'45"S 77°02'30"W', '-12.0625, -77.0417' (orden lat, lon como Google Maps) o '77°2'30"W 12°3'45"S'."""
    s = t.strip()
    partes = [m for m in _GMS.finditer(s) if m.group("g")]
    if len(partes) >= 2 and any(m.group("m") or m.group("h") for m in partes[:2]):
        vals = []
        for m in partes[:2]:
            v = (
                abs(_num(m.group("g")))
                + (_num(m.group("m")) / 60 if m.group("m") else 0)
                + (_num(m.group("s")) / 3600 if m.group("s") else 0)
            )
            h = (m.group("h") or "").upper()
            if h in {"S", "W", "O"} or m.group("g").startswith("-"):
                v = -v
            vals.append((v, h))
        (a, ha), (b, hb) = vals
        if ha in {"E", "W", "O"} or hb in {"N", "S"}:
            return a, b  # lon, lat
        return b, a  # lat primero
    nums = [_num(x) for x in re.findall(r"-?\d+(?:[.,]\d+)?", s.replace(", ", " ").replace(";", " "))]
    if len(nums) < 2:
        raise ValueError(f"No entiendo la coordenada '{t}'")
    lat, lon = nums[0], nums[1]
    if abs(lat) > 90 and abs(lon) <= 90:
        lat, lon = lon, lat
    return lon, lat


def _gms(v: float, positivo: str, negativo: str) -> str:
    h = positivo if v >= 0 else negativo
    v = abs(v)
    g = int(v)
    m = int((v - g) * 60)
    s = (v - g - m / 60) * 3600
    if s >= 59.995:
        s, m = 0.0, m + 1
    if m == 60:
        m, g = 0, g + 1
    return f"{g}°{m:02d}'{s:05.2f}\"{h}"


def coordenadas(puntos: list, de_crs: str = "EPSG:4326", a_crs: str | None = None) -> dict:
    """Convierte coordenadas entre grados decimales, grados-minutos-segundos y UTM (u otro sistema).
    puntos: [[x, y], ...] (este y norte, o lon y lat) o textos como '12°03'45"S 77°02'30"W' o '-12.06, -77.04'."""
    from pyproj import CRS, Transformer

    if not puntos:
        raise ValueError("Faltan puntos")
    if len(puntos) > 20000:
        raise ValueError("Máximo 20 000 puntos por pedido; para más, usa una tabla con datos_tabla_a_puntos")
    origen = CRS.from_user_input(de_crs)
    lonlat = []
    for p in puntos:
        if isinstance(p, str):
            x, y = _parsear_texto(p)
            lonlat.append((x, y))
            continue
        x, y = float(p[0]), float(p[1])
        if origen.is_geographic:
            lonlat.append((x, y))
        else:
            t = Transformer.from_crs(origen, 4326, always_xy=True)
            lonlat.append(t.transform(x, y))
    filas = []
    for i, (lon, lat) in enumerate(lonlat):
        destino = CRS.from_user_input(a_crs) if a_crs else CRS.from_user_input(utm_sugerido(lon, lat))
        x, y = Transformer.from_crs(4326, destino, always_xy=True).transform(lon, lat)
        filas.append(
            {
                "entrada": puntos[i] if isinstance(puntos[i], str) else list(puntos[i]),
                "lon": round(lon, 7),
                "lat": round(lat, 7),
                "gms": f"{_gms(lat, 'N', 'S')} {_gms(lon, 'E', 'W')}",
                "x": round(x, 3),
                "y": round(y, 3),
                "crs_xy": f"EPSG:{destino.to_epsg()}" if destino.to_epsg() else destino.to_string(),
            }
        )
    zonas = sorted({f["crs_xy"] for f in filas})
    r: dict = {"puntos": filas}
    if len(zonas) > 1 and not a_crs:
        r["aviso"] = f"Los puntos caen en varias zonas UTM ({', '.join(zonas)}); para un solo sistema, indica a_crs"
    return r


# --------------------------------------------------------------------------------------------- estadísticas y gráficos
def estadisticas(
    ruta: str,
    campos: list[str] | None = None,
    por: str | None = None,
    capa: str | None = None,
    hoja: str | None = None,
    salida: str | None = None,
) -> dict:
    """Resumen de una tabla o capa: estadísticas de los campos numéricos y, con 'por', totales por grupo. En capas de
    polígonos suma el área (ha) y el porcentaje de cada grupo; en líneas, la longitud (km)."""
    df = leer_df(ruta, capa=capa, hoja=hoja)
    geo = hasattr(df, "geometry") and "geometry" in df.columns
    d = pd.DataFrame(df.drop(columns="geometry")) if geo else pd.DataFrame(df)
    if geo and df.crs is not None:
        m, _ = a_metros(df)
        tipos = set(m.geometry.geom_type.dropna())
        if tipos & {"Polygon", "MultiPolygon"}:
            d["area_ha"] = (m.geometry.area / 1e4).values
        if tipos & {"LineString", "MultiLineString"}:
            d["long_km"] = (m.geometry.length / 1000).values
    num = [c for c in (campos or d.columns) if c in d.columns and pd.api.types.is_numeric_dtype(d[c])]
    if por and not campos:  # sin campos pedidos, por grupo solo se suman área o longitud (no IDs ni SHAPE_*)
        num = [c for c in num if c in {"area_ha", "long_km"}]
    r: dict = {"filas": len(d)}
    if num:
        r["numericos"] = {c: {k: _json_seguro(round(float(v), 4)) for k, v in d[c].describe().items()} for c in num}
    if por:
        if por not in d.columns:
            raise KeyError(f"No existe el campo '{por}'. Campos: {list(d.columns)}")
        agg = {"n": (por, "size")}
        for c in num:
            if c in {"area_ha", "long_km"}:
                agg[c] = (c, "sum")
            else:
                agg[f"{c}_prom"] = (c, "mean")
        t = d.groupby(por, dropna=False).agg(**agg).reset_index()
        if "area_ha" in t.columns:
            t["area_pct"] = (100 * t["area_ha"] / t["area_ha"].sum()).round(2)
            t = t.sort_values("area_ha", ascending=False)
        t = t.round(4)
        r["por_grupo"] = [{k: _json_seguro(v) for k, v in f.items()} for f in t.head(200).to_dict("records")]
        r["grupos"] = len(t)
        if salida:
            r.update(guardar(t, salida))
    else:
        texto = [c for c in d.columns if c not in num][:8]
        r["textos"] = {
            c: {"distintos": int(d[c].nunique()), "mas_frecuentes": d[c].astype(str).value_counts().head(5).to_dict()} for c in texto
        }
    return r


TIPOS_GRAFICO = ["barras", "barras_h", "torta", "histograma", "dispersion", "linea", "caja"]
NOMBRES = {"area_ha": "Área (ha)", "long_km": "Longitud (km)", "area_m2": "Área (m²)", "long_m": "Longitud (m)"}


def grafico(
    ruta: str,
    tipo: str = "barras",
    x: str | None = None,
    y: str | None = None,
    por: str | None = None,
    titulo: str | None = None,
    salida: str | None = None,
    capa: str | None = None,
    hoja: str | None = None,
    maximo: int = 15,
) -> dict:
    """Gráfico PNG listo para informes desde una tabla o capa. Con 'por' y sin 'y' cuenta elementos por grupo; con
    y='area_ha' en polígonos suma el área por grupo."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    t = tipo.lower()
    if t not in TIPOS_GRAFICO:
        raise ValueError(f"tipo = {TIPOS_GRAFICO}")
    df = leer_df(ruta, capa=capa, hoja=hoja)
    geo = hasattr(df, "geometry") and "geometry" in df.columns
    d = pd.DataFrame(df.drop(columns="geometry")) if geo else pd.DataFrame(df)
    if geo and df.crs is not None and y in {"area_ha", "long_km"}:
        m, _ = a_metros(df)
        d["area_ha"] = (m.geometry.area / 1e4).values
        d["long_km"] = (m.geometry.length / 1000).values
    for c in (x, y, por):
        if c and c not in d.columns:
            raise KeyError(f"No existe el campo '{c}'. Campos: {list(d.columns)}")

    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.spines.top": False, "axes.spines.right": False})
    fig, ax = plt.subplots(figsize=(8, 5), dpi=200)
    grupo = por or x
    if t in {"barras", "barras_h", "torta"}:
        if not grupo:
            raise ValueError("Para barras o torta indica 'por' (o 'x') con el campo de grupos")
        serie = d.groupby(grupo)[y].sum() if y else d.groupby(grupo).size()
        serie = serie.sort_values(ascending=False)
        if len(serie) > maximo:
            serie = pd.concat([serie.head(maximo - 1), pd.Series({"Otros": serie.iloc[maximo - 1 :].sum()})])
        colores = [PALETA[i % len(PALETA)] for i in range(len(serie))]
        if t == "barras":
            ax.bar([str(i) for i in serie.index], serie.values, color=colores)
            ax.tick_params(axis="x", rotation=40)
            plt.setp(ax.get_xticklabels(), ha="right")
            ax.set_ylabel(NOMBRES.get(y, y) if y else "Cantidad")
        elif t == "barras_h":
            ax.barh([str(i) for i in serie.index][::-1], serie.values[::-1], color=colores[::-1])
            ax.set_xlabel(NOMBRES.get(y, y) if y else "Cantidad")
        else:
            ax.pie(
                serie.values,
                labels=[str(i) for i in serie.index],
                colors=colores,
                autopct="%1.1f%%",
                startangle=90,
                wedgeprops={"linewidth": 1, "edgecolor": "white"},
            )
            ax.axis("equal")
    elif t == "histograma":
        c = x or y
        ax.hist(pd.to_numeric(d[c], errors="coerce").dropna(), bins=20, color=PALETA[0], edgecolor="white")
        ax.set_xlabel(c)
        ax.set_ylabel("Frecuencia")
    elif t in {"dispersion", "linea"}:
        if not (x and y):
            raise ValueError("Para dispersión o línea indica x e y")
        grupos = d.groupby(por) if por else [("", d)]
        for i, (n, g) in enumerate(grupos):
            g = g.sort_values(x) if t == "linea" else g
            kw = {"color": PALETA[i % len(PALETA)], "label": str(n) if por else None}
            ax.plot(g[x], g[y], marker="o", markersize=3, **kw) if t == "linea" else ax.scatter(g[x], g[y], s=18, alpha=0.8, **kw)
        ax.set_xlabel(x)
        ax.set_ylabel(y)
        if por:
            ax.legend(frameon=False, fontsize=8)
    else:  # caja
        if not y:
            raise ValueError("Para caja indica y (y opcionalmente 'por')")
        if por:
            nombres = list(d[por].dropna().unique())[:maximo]
            datos = [pd.to_numeric(d.loc[d[por] == n, y], errors="coerce").dropna() for n in nombres]
            ax.boxplot(datos, tick_labels=[str(n) for n in nombres], patch_artist=True, boxprops={"facecolor": PALETA[8]})
            ax.tick_params(axis="x", rotation=40)
        else:
            ax.boxplot(pd.to_numeric(d[y], errors="coerce").dropna(), patch_artist=True, boxprops={"facecolor": PALETA[8]})
        ax.set_ylabel(y)
    ax.set_title(titulo or "", fontsize=12, fontweight="bold", loc="left")
    ax.grid(axis="y" if t != "barras_h" else "x", alpha=0.25)
    fig.tight_layout()
    p = ruta_libre(salida or _salida_por_defecto(ruta, f"grafico_{t}", ".png"))
    fig.savefig(p, dpi=200)
    plt.close(fig)
    return {"guardado": str(p), "tipo": t}


def resumen_numeros(v: np.ndarray) -> dict:
    v = v[np.isfinite(v)]
    if not len(v):
        return {"validos": 0}
    p = np.percentile(v, [2, 25, 50, 75, 98])
    return {
        "validos": int(len(v)),
        "min": round(float(v.min()), 4),
        "max": round(float(v.max()), 4),
        "media": round(float(v.mean()), 4),
        "desv": round(float(v.std()), 4),
        "p2": round(float(p[0]), 4),
        "p25": round(float(p[1]), 4),
        "mediana": round(float(p[2]), 4),
        "p75": round(float(p[3]), 4),
        "p98": round(float(p[4]), 4),
    }
