"""Datos de tu computadora: explorar carpetas, leer capas y tablas, comparar claves, unir y actualizar desde otras tablas.

Funciona sin QGIS ni ArcGIS abiertos (usa GDAL a través de pyogrio y rasterio). Nunca modifica los archivos de origen:
cada resultado se guarda como archivo nuevo.
"""

from __future__ import annotations

import datetime as dt
import os
import re
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd

from .seguridad import ruta_libre

VECTOR = {".shp", ".gpkg", ".geojson", ".json", ".kml", ".kmz", ".gml", ".fgb", ".tab", ".mif", ".dxf", ".gpx", ".sqlite"}
RASTER = {".tif", ".tiff", ".img", ".vrt", ".asc", ".jp2", ".nc", ".hdf", ".dem", ".sid", ".ecw", ".bil", ".hgt", ".grd"}
TABLA = {".csv", ".xlsx", ".xls", ".xlsm", ".ods", ".dbf", ".txt", ".tsv"}
PROYECTO = {".qgz", ".qgs", ".aprx", ".mxd", ".lyrx", ".lyr", ".qpt", ".pagx", ".qml", ".sld", ".stylx"}
NUBES = {".las", ".laz", ".e57", ".ply"}


def _mb(p: Path) -> float:
    try:
        if p.is_dir():
            return round(sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) / 1e6, 2)
        return round(p.stat().st_size / 1e6, 2)
    except OSError:
        return 0.0


def explorar(carpeta: str, recursivo: bool = True, maximo: int = 400) -> dict:
    """Lista los datos geográficos de una carpeta, agrupados por tipo."""
    base = Path(carpeta).expanduser()
    if not base.is_dir():
        raise FileNotFoundError(f"No existe la carpeta {base}")
    grupos = {"vectores": [], "raster": [], "tablas": [], "geodatabases": [], "proyectos_y_estilos": [], "nubes_de_puntos": []}
    vistos = 0
    pila = [base]
    while pila and vistos < maximo:
        d = pila.pop()
        try:
            hijos = sorted(d.iterdir(), key=lambda x: x.name.lower())
        except OSError:
            continue
        nombres_shp = {h.stem.lower() for h in hijos if h.suffix.lower() == ".shp"}
        for h in hijos:
            if vistos >= maximo:
                break
            suf = h.suffix.lower()
            if h.is_dir():
                if suf == ".gdb":
                    try:
                        import pyogrio

                        capas = [str(c[0]) for c in pyogrio.list_layers(h)]
                    except Exception as e:  # noqa: BLE001
                        capas = [f"(no se pudo leer: {e})"]
                    grupos["geodatabases"].append({"ruta": str(h), "capas": capas[:200], "n_capas": len(capas)})
                    vistos += 1
                elif recursivo and not h.name.startswith("."):
                    pila.append(h)
                continue
            if suf == ".dbf" and h.stem.lower() in nombres_shp:
                continue  # parte de un shapefile
            fila = {"ruta": str(h), "mb": _mb(h), "modificado": dt.datetime.fromtimestamp(h.stat().st_mtime).strftime("%Y-%m-%d")}
            if suf in VECTOR:
                grupos["vectores"].append(fila)
            elif suf in RASTER:
                grupos["raster"].append(fila)
            elif suf in TABLA:
                grupos["tablas"].append(fila)
            elif suf in PROYECTO:
                grupos["proyectos_y_estilos"].append(fila)
            elif suf in NUBES:
                grupos["nubes_de_puntos"].append(fila)
            else:
                continue
            vistos += 1
    res = {k: v for k, v in grupos.items() if v}
    res["total"] = vistos
    if vistos >= maximo:
        res["aviso"] = f"Se mostraron solo {maximo} elementos; usa una carpeta más específica o sube 'maximo'"
    return res


# ------------------------------------------------------------------------------------------------ lectura
def _leer_csv(ruta: Path, **kw) -> pd.DataFrame:
    for enc in ("utf-8-sig", "latin-1"):
        try:
            return pd.read_csv(ruta, sep=None, engine="python", encoding=enc, **kw)
        except UnicodeDecodeError:
            continue
    raise ValueError(f"No pude leer {ruta} como CSV")


def leer_df(ruta: str, capa: str | None = None, hoja: str | None = None, filas: int | None = None):
    """Devuelve un DataFrame (tablas) o GeoDataFrame (capas) completo o parcial."""
    p = Path(ruta).expanduser()
    suf = p.suffix.lower()
    if suf in {".csv", ".txt", ".tsv"}:
        return _leer_csv(p, nrows=filas)
    if suf in {".xlsx", ".xlsm", ".xls", ".ods"}:
        return pd.read_excel(p, sheet_name=hoja if hoja is not None else 0, nrows=filas)
    import geopandas as gpd

    kw = {"layer": capa} if capa else {}
    if filas:
        kw["max_features"] = filas
    if suf == ".dbf":
        return pd.DataFrame(gpd.read_file(p, ignore_geometry=True, **kw))
    return gpd.read_file(p, **kw)


def _json_seguro(v):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return None
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.floating,)):
        return float(v)
    if isinstance(v, (pd.Timestamp, dt.date, dt.datetime)):
        return str(v)
    if isinstance(v, (str, int, float, bool)):
        return v
    return str(v)


def _vista(df: pd.DataFrame, filas: int) -> list[dict]:
    d = pd.DataFrame(df.head(filas))
    if "geometry" in d.columns:
        d["geometry"] = [getattr(g, "geom_type", None) for g in d["geometry"]]
    return [{k: _json_seguro(v) for k, v in r.items()} for r in d.to_dict("records")]


def leer(ruta: str, capa: str | None = None, hoja: str | None = None, filas: int = 10) -> dict:
    """Resumen de cualquier dato: campos, tipos, filas, CRS, extensión y una muestra."""
    p = Path(ruta).expanduser()
    if not p.exists():
        raise FileNotFoundError(f"No existe {p}")
    suf = p.suffix.lower()
    if suf in RASTER:
        return _info_raster(p)
    if suf in {".xlsx", ".xlsm", ".xls", ".ods"}:
        hojas = pd.ExcelFile(p).sheet_names
        df = leer_df(str(p), hoja=hoja or hojas[0])
        return {
            "tipo": "tabla Excel",
            "hojas": hojas,
            "hoja_leida": hoja or hojas[0],
            "filas": len(df),
            "campos": {c: str(t) for c, t in df.dtypes.items()},
            "muestra": _vista(df, filas),
        }
    if suf in {".csv", ".txt", ".tsv"}:
        df = leer_df(str(p))
        r = {"tipo": "tabla CSV", "filas": len(df), "campos": {c: str(t) for c, t in df.dtypes.items()}, "muestra": _vista(df, filas)}
        xy = [
            c
            for c in df.columns
            if str(c).lower() in {"x", "y", "este", "norte", "lon", "lat", "longitud", "latitud", "longitude", "latitude", "e", "n"}
        ]
        if xy:
            r["posibles_coordenadas"] = xy
        return r
    import pyogrio

    if p.is_dir() or suf in {".gpkg", ".gdb", ".sqlite"}:
        capas = [str(c[0]) for c in pyogrio.list_layers(p)]
        if capa is None and len(capas) != 1:
            return {"tipo": "contenedor de capas", "capas": capas, "aviso": "Indica 'capa' para leer una"}
        capa = capa or capas[0]
    info = pyogrio.read_info(p, layer=capa)
    gdf = leer_df(str(p), capa=capa, filas=filas)
    crs = info.get("crs")
    return {
        "tipo": "capa vectorial" if info.get("geometry_type") else "tabla",
        "capa": capa,
        "elementos": int(info["features"]),
        "geometria": info.get("geometry_type"),
        "crs": crs,
        "extension": [round(float(x), 6) for x in info["total_bounds"]] if info.get("total_bounds") is not None else None,
        "campos": dict(zip(info["fields"].tolist(), [str(t) for t in info["dtypes"]], strict=False)),
        "codificacion": info.get("encoding"),
        "muestra": _vista(gdf, filas),
    }


def _info_raster(p: Path) -> dict:
    import rasterio

    with rasterio.open(p) as r:
        bandas = []
        for i in range(1, min(r.count, 12) + 1):
            # estadística sobre una vista reducida para no leer todo el archivo
            f = max(1, int(max(r.width, r.height) / 1500))
            a = r.read(i, out_shape=(max(1, r.height // f), max(1, r.width // f)), masked=True)
            bandas.append(
                {
                    "banda": i,
                    "tipo": r.dtypes[i - 1],
                    "min": _json_seguro(a.min()),
                    "max": _json_seguro(a.max()),
                    "media": _json_seguro(round(float(a.mean()), 4)) if a.count() else None,
                }
            )
        return {
            "tipo": "raster",
            "crs": str(r.crs) if r.crs else None,
            "ancho": r.width,
            "alto": r.height,
            "bandas": r.count,
            "resolucion": [abs(r.res[0]), abs(r.res[1])],
            "extension": list(r.bounds),
            "nodata": _json_seguro(r.nodata),
            "estadisticas_aprox": bandas,
        }


# -------------------------------------------------------------------------------------------- claves y uniones
def normalizar(v, quitar_ceros: bool = False):
    """Iguala claves escritas distinto: espacios, mayúsculas, tildes, '12.0' frente a '12'."""
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return None
    if isinstance(v, (float, np.floating)) and float(v).is_integer():
        v = int(v)
    s = str(v).strip()
    if re.fullmatch(r"-?\d+\.0+", s):
        s = s.split(".")[0]
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = re.sub(r"\s+", " ", s).upper()
    if quitar_ceros and s.isdigit():
        s = s.lstrip("0") or "0"
    return s or None


def _claves(serie: pd.Series, norm: bool, ceros: bool) -> pd.Series:
    return serie.map(lambda v: normalizar(v, ceros)) if norm else serie.map(lambda v: None if pd.isna(v) else v)


def comparar_claves(
    ruta_a: str,
    campo_a: str,
    ruta_b: str,
    campo_b: str,
    capa_a=None,
    hoja_a=None,
    capa_b=None,
    hoja_b=None,
    normalizar_claves: bool = True,
    quitar_ceros: bool = False,
) -> dict:
    """Antes de unir: cuántas claves coinciden, cuáles no y si hay duplicados."""
    a = leer_df(ruta_a, capa=capa_a, hoja=hoja_a)
    b = leer_df(ruta_b, capa=capa_b, hoja=hoja_b)
    for df, c, r in ((a, campo_a, ruta_a), (b, campo_b, ruta_b)):
        if c not in df.columns:
            raise KeyError(f"El campo '{c}' no está en {r}. Campos: {list(df.columns)[:60]}")
    ka, kb = _claves(a[campo_a], normalizar_claves, quitar_ceros), _claves(b[campo_b], normalizar_claves, quitar_ceros)
    sa, sb = set(ka.dropna()), set(kb.dropna())
    dup = kb[kb.duplicated(keep=False)].dropna().unique().tolist()
    sin_a = sorted(map(str, sa - sb))
    sin_b = sorted(map(str, sb - sa))
    res = {
        "filas_a": len(a),
        "filas_b": len(b),
        "claves_coinciden": len(sa & sb),
        "filas_a_que_se_uniran": int(ka.isin(sb).sum()),
        "filas_a_sin_pareja": int((~ka.isin(sb)).sum()),
        "ejemplos_solo_en_a": sin_a[:15],
        "ejemplos_solo_en_b": sin_b[:15],
        "claves_duplicadas_en_b": len(dup),
        "ejemplos_duplicados_b": [str(x) for x in dup[:10]],
        "normalizado": normalizar_claves,
    }
    if not normalizar_claves:
        n = len({normalizar(x) for x in sa} & {normalizar(x) for x in sb})
        if n > res["claves_coinciden"]:
            res["sugerencia"] = f"Con normalizar_claves=True coincidirían {n} claves"
    if dup:
        res["aviso"] = "Hay claves repetidas en B: al unir se toma la primera, o resume B antes (suma, promedio)"
    return res


def _nombres_shp(cols: list[str]) -> dict:
    """Los shapefile aceptan nombres de hasta 10 caracteres: recorta sin repetir."""
    usados, mapa = set(), {}
    for c in cols:
        if c == "geometry":
            continue
        n = re.sub(r"[^A-Za-z0-9_]", "_", unicodedata.normalize("NFKD", str(c)).encode("ascii", "ignore").decode())[:10] or "campo"
        base, i = n, 1
        while n.upper() in usados:
            suf = str(i)
            n = base[: 10 - len(suf)] + suf
            i += 1
        usados.add(n.upper())
        if n != c:
            mapa[c] = n
    return mapa


def guardar(df, salida: str, sobrescribir: bool = False) -> dict:
    """Guarda en SHP, GPKG, GeoJSON, KML, XLSX o CSV según la extensión, sin pisar archivos."""
    p = ruta_libre(salida, sobrescribir)
    suf = p.suffix.lower()
    aviso = {}
    if suf in {".xlsx", ".csv"}:
        d = pd.DataFrame(df.drop(columns="geometry")) if "geometry" in df.columns else pd.DataFrame(df)
        d.to_excel(p, index=False) if suf == ".xlsx" else d.to_csv(p, index=False, encoding="utf-8-sig")
    else:
        if not hasattr(df, "geometry"):
            raise ValueError("Para guardar como capa hace falta geometría; usa .xlsx o .csv para tablas")
        if suf == ".shp":
            mapa = _nombres_shp(list(df.columns))
            if mapa:
                df = df.rename(columns=mapa)
                aviso["campos_renombrados_por_shp"] = mapa
            df.to_file(p, driver="ESRI Shapefile", encoding="UTF-8")
        else:
            driver = {".gpkg": "GPKG", ".geojson": "GeoJSON", ".kml": "KML", ".fgb": "FlatGeobuf"}.get(suf)
            if not driver:
                raise ValueError(f"Formato no soportado: {suf}")
            df.to_file(p, driver=driver)
    return {"guardado": str(p), **aviso}


def _salida_por_defecto(ruta: str, sufijo: str, ext: str | None = None) -> str:
    p = Path(ruta).expanduser()
    e = ext or (p.suffix if p.suffix.lower() in {".shp", ".gpkg", ".geojson", ".xlsx", ".csv"} else ".gpkg")
    return str(p.with_name(f"{p.stem}_{sufijo}{e}"))


def unir(
    ruta_capa: str,
    campo: str,
    ruta_tabla: str,
    campo_tabla: str,
    campos: list[str] | None = None,
    salida: str | None = None,
    capa=None,
    hoja=None,
    capa_tabla=None,
    hoja_tabla=None,
    normalizar_claves: bool = True,
    quitar_ceros: bool = False,
    prefijo: str = "",
    solo_coincidentes: bool = False,
) -> dict:
    """Une los campos de una tabla (Excel, CSV, DBF u otra capa) a una capa o tabla, por un campo clave."""
    a = leer_df(ruta_capa, capa=capa, hoja=hoja)
    b = leer_df(ruta_tabla, capa=capa_tabla, hoja=hoja_tabla)
    if "geometry" in b.columns:
        b = pd.DataFrame(b.drop(columns="geometry"))
    for df, c, r in ((a, campo, ruta_capa), (b, campo_tabla, ruta_tabla)):
        if c not in df.columns:
            raise KeyError(f"El campo '{c}' no está en {r}. Campos: {list(df.columns)[:60]}")
    traer = [c for c in (campos or [c for c in b.columns if c != campo_tabla])]
    faltan = [c for c in traer if c not in b.columns]
    if faltan:
        raise KeyError(f"No existen en la tabla: {faltan}")
    a["_k_"] = _claves(a[campo], normalizar_claves, quitar_ceros)
    b["_k_"] = _claves(b[campo_tabla], normalizar_claves, quitar_ceros)
    dup = int(b["_k_"].duplicated().sum())
    b2 = b.drop_duplicates("_k_")[["_k_", *traer]]
    renombre = {c: f"{prefijo}{c}" if (prefijo or c in a.columns) else c for c in traer}
    for c, n in list(renombre.items()):
        if n in a.columns:
            renombre[c] = f"{n}_2"
    b2 = b2.rename(columns=renombre)
    r = a.merge(b2, on="_k_", how="inner" if solo_coincidentes else "left")
    unidos = int(a["_k_"].isin(b2["_k_"]).sum())
    r = r.drop(columns="_k_")
    if hasattr(a, "crs"):
        import geopandas as gpd

        r = gpd.GeoDataFrame(r, geometry="geometry", crs=a.crs)
    g = guardar(r, salida or _salida_por_defecto(ruta_capa, "unido"))
    return {
        **g,
        "filas": len(r),
        "filas_unidas": unidos,
        "filas_sin_pareja": len(a) - unidos,
        "campos_agregados": list(renombre.values()),
        "claves_repetidas_en_tabla_ignoradas": dup,
    }


def actualizar(
    ruta_capa: str,
    campo: str,
    ruta_tabla: str,
    campo_tabla: str,
    columnas: dict[str, str],
    salida: str | None = None,
    capa=None,
    hoja=None,
    capa_tabla=None,
    hoja_tabla=None,
    solo_vacios: bool = False,
    normalizar_claves: bool = True,
    quitar_ceros: bool = False,
) -> dict:
    """Actualiza valores de una capa con los de otra tabla. columnas = {campo_destino: campo_origen}.

    Si el campo destino no existe, se crea. Con solo_vacios=True solo rellena celdas vacías.
    """
    a = leer_df(ruta_capa, capa=capa, hoja=hoja)
    b = leer_df(ruta_tabla, capa=capa_tabla, hoja=hoja_tabla)
    for c in [campo_tabla, *columnas.values()]:
        if c not in b.columns:
            raise KeyError(f"El campo '{c}' no está en {ruta_tabla}. Campos: {list(b.columns)[:60]}")
    if campo not in a.columns:
        raise KeyError(f"El campo '{campo}' no está en {ruta_capa}")
    ka = _claves(a[campo], normalizar_claves, quitar_ceros)
    kb = _claves(b[campo_tabla], normalizar_claves, quitar_ceros)
    b = b.assign(_k_=kb).drop_duplicates("_k_").set_index("_k_")
    cambios, creados = {}, []
    for destino, origen in columnas.items():
        if destino not in a.columns:
            a[destino] = None
            creados.append(destino)
        nuevo = ka.map(b[origen])
        hay = nuevo.notna()
        if solo_vacios:
            hay &= a[destino].isna() | (a[destino].astype(str).str.strip() == "")
        distinto = hay & (a[destino].astype(str) != nuevo.astype(str))
        if a[destino].dtype != object and not pd.api.types.is_numeric_dtype(nuevo.dropna()):
            a[destino] = a[destino].astype(object)
        a.loc[distinto, destino] = nuevo[distinto]
        cambios[destino] = int(distinto.sum())
    g = guardar(a, salida or _salida_por_defecto(ruta_capa, "actualizado"))
    return {
        **g,
        "valores_cambiados": cambios,
        "campos_creados": creados,
        "filas_con_pareja": int(ka.isin(b.index).sum()),
        "filas_sin_pareja": int((~ka.isin(b.index)).sum()),
    }


def tabla_a_puntos(ruta_tabla: str, x: str, y: str, crs: str = "EPSG:4326", salida: str | None = None, hoja: str | None = None) -> dict:
    """Convierte una tabla con coordenadas (Excel o CSV) en una capa de puntos."""
    import geopandas as gpd

    df = leer_df(ruta_tabla, hoja=hoja)
    for c in (x, y):
        if c not in df.columns:
            raise KeyError(f"No existe la columna '{c}'. Columnas: {list(df.columns)}")
    xs = pd.to_numeric(df[x].astype(str).str.replace(",", ".", regex=False), errors="coerce")
    ys = pd.to_numeric(df[y].astype(str).str.replace(",", ".", regex=False), errors="coerce")
    ok = xs.notna() & ys.notna()
    malas = int((~ok).sum())
    g = gpd.GeoDataFrame(df[ok], geometry=gpd.points_from_xy(xs[ok], ys[ok]), crs=crs)
    r = guardar(g, salida or _salida_por_defecto(ruta_tabla, "puntos", ".shp"))
    return {**r, "puntos": len(g), "filas_sin_coordenadas_validas": malas}


def reproyectar(ruta: str, crs: str, salida: str | None = None, capa: str | None = None) -> dict:
    """Cambia el sistema de coordenadas de una capa (p. ej. a EPSG:32717 o 32718 para UTM 17S/18S)."""
    g = leer_df(ruta, capa=capa)
    if g.crs is None:
        raise ValueError("La capa no tiene CRS definido; primero hay que asignarlo")
    r = guardar(g.to_crs(crs), salida or _salida_por_defecto(ruta, crs.replace(":", "").lower()))
    return {**r, "de": str(g.crs), "a": crs}


def utm_sugerido(lon: float, lat: float) -> str:
    zona = int((lon + 180) // 6) + 1
    return f"EPSG:{32700 + zona if lat < 0 else 32600 + zona}"


def ruta_existe(r: str) -> bool:
    return os.path.exists(os.path.expanduser(r))
