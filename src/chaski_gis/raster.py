"""Análisis raster sin QGIS ni ArcGIS abiertos: terreno (pendiente, orientación, sombreado, rugosidad), índices
espectrales (NDVI, NDWI, NBR, razones de bandas para alteración hidrotermal...), recorte y reproyección,
reclasificación con tabla de áreas, estadísticas por zonas y perfiles topográficos con la geología debajo.

Cada resultado es un archivo nuevo (GeoTIFF comprimido, CSV, PNG o capa).
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from .analisis import PALETA, a_metros, leer_capa, resumen_numeros
from .locales import guardar
from .seguridad import ruta_libre

NODATA = -9999.0


def _salida(ruta: str, sufijo: str, ext: str = ".tif") -> str:
    p = Path(ruta).expanduser()
    return str(p.with_name(f"{p.stem}_{sufijo}{ext}"))


def _leer(ruta: str, banda: int = 1):
    import rasterio

    with rasterio.open(Path(ruta).expanduser()) as r:
        a = r.read(banda, masked=True).astype("float64")
        perfil = r.profile.copy()
        return a.filled(np.nan), perfil, r.transform, r.crs


def _escribir(a: np.ndarray, perfil: dict, salida: str, tipo: str = "float32", nodata=NODATA) -> str:
    import rasterio

    p = ruta_libre(salida)
    perfil = {**perfil, "driver": "GTiff", "count": 1, "dtype": tipo, "nodata": nodata, "compress": "deflate"}
    perfil.pop("blockxsize", None)
    perfil.pop("blockysize", None)
    perfil["tiled"] = False
    datos = np.where(np.isfinite(a), a, nodata).astype(tipo)
    with rasterio.open(p, "w", **perfil) as w:
        w.write(datos, 1)
    return str(p)


def _tamano_celda_m(transform, crs, filas: int) -> tuple[float, float]:
    """Tamaño de celda en metros (si el raster está en grados, se convierte en la latitud central)."""
    dx, dy = abs(transform.a), abs(transform.e)
    if crs is not None and crs.is_geographic:
        lat = transform.f + transform.e * filas / 2
        return dx * 111320 * math.cos(math.radians(lat)), dy * 110540
    return dx, dy


# --------------------------------------------------------------------------------------------- terreno
PRODUCTOS = ["pendiente", "pendiente_pct", "orientacion", "sombreado", "rugosidad"]


def terreno(
    dem: str,
    productos: list[str] | None = None,
    z_factor: float = 1.0,
    azimut: float = 315.0,
    altura: float = 45.0,
    carpeta: str | None = None,
) -> dict:
    """Derivados del DEM: pendiente (grados o %), orientación (0-360, 0 = norte), sombreado y rugosidad (TRI)."""
    prods = productos or ["pendiente", "orientacion", "sombreado"]
    malos = [p for p in prods if p not in PRODUCTOS]
    if malos:
        raise ValueError(f"Productos desconocidos {malos}. Opciones: {PRODUCTOS}")
    z, perfil, tr, crs = _leer(dem)
    cx, cy = _tamano_celda_m(tr, crs, z.shape[0])
    zp = np.pad(z, 1, mode="edge")
    zp = np.where(np.isnan(zp), np.nanmean(z), zp)
    a, b, c = zp[:-2, :-2], zp[:-2, 1:-1], zp[:-2, 2:]
    d, f = zp[1:-1, :-2], zp[1:-1, 2:]
    g, h, i = zp[2:, :-2], zp[2:, 1:-1], zp[2:, 2:]
    dzdx = ((c + 2 * f + i) - (a + 2 * d + g)) / (8 * cx) * z_factor
    dzdy = ((g + 2 * h + i) - (a + 2 * b + c)) / (8 * cy) * z_factor
    pend = np.arctan(np.hypot(dzdx, dzdy))
    asp = np.arctan2(dzdy, -dzdx)
    asp = np.where(asp < 0, asp + 2 * np.pi, asp)
    vacio = np.isnan(z)
    base = Path(carpeta) if carpeta else Path(dem).expanduser().parent
    nombre = Path(dem).stem
    r: dict = {"celda_m": [round(cx, 3), round(cy, 3)], "archivos": {}}
    for p in prods:
        if p == "pendiente":
            v = np.degrees(pend)
        elif p == "pendiente_pct":
            v = np.tan(pend) * 100
        elif p == "orientacion":
            ang = np.degrees(np.arctan2(dzdy, -dzdx))
            v = np.where(ang < 0, 90 - ang, np.where(ang > 90, 360 - ang + 90, 90 - ang))
            v = np.where(np.hypot(dzdx, dzdy) < 1e-9, -1, v)
        elif p == "sombreado":
            zen = math.radians(90 - altura)
            az = math.radians((360 - azimut + 90) % 360)
            v = 255 * (math.cos(zen) * np.cos(pend) + math.sin(zen) * np.sin(pend) * np.cos(az - asp))
            v = np.clip(v, 0, 255)
        else:  # rugosidad (TRI): diferencia media con las 8 vecinas
            v = sum(np.abs(n - zp[1:-1, 1:-1]) for n in (a, b, c, d, f, g, h, i)) / 8
        v = np.where(vacio, np.nan, v)
        if p == "sombreado":
            ruta = _escribir(np.where(vacio, 0, v), perfil, str(base / f"{nombre}_{p}.tif"), "uint8", 0)
        else:
            ruta = _escribir(v, perfil, str(base / f"{nombre}_{p}.tif"))
        r["archivos"][p] = ruta
        if p != "sombreado":
            r[p] = resumen_numeros(v[v >= 0] if p == "orientacion" else v)
    if crs is not None and crs.is_geographic:
        r["aviso"] = (
            "El DEM está en grados: convertí el tamaño de celda a metros en la latitud central (para precisión, reproyéctalo a UTM)"
        )
    return r


# --------------------------------------------------------------------------------------------- índices espectrales
INDICES = {
    "ndvi": ("(nir - red) / (nir + red)", "vegetación: <0 agua, 0-0.2 suelo desnudo o roca, 0.2-0.5 vegetación rala, >0.5 densa"),
    "ndwi": ("(green - nir) / (green + nir)", "agua (McFeeters): >0 suele ser agua"),
    "mndwi": ("(green - swir16) / (green + swir16)", "agua, mejor en zonas urbanas: >0 suele ser agua"),
    "ndbi": ("(swir16 - nir) / (swir16 + nir)", "construcciones y suelo desnudo: valores altos"),
    "ndmi": ("(nir - swir16) / (nir + swir16)", "humedad de la vegetación"),
    "nbr": ("(nir - swir22) / (nir + swir22)", "áreas quemadas (compara antes y después: dNBR)"),
    "savi": ("1.5 * (nir - red) / (nir + red + 0.5)", "vegetación en zonas áridas (corrige el suelo)"),
    "evi": ("2.5 * (nir - red) / (nir + 6 * red - 7.5 * blue + 1)", "vegetación densa, sin saturarse"),
    "bsi": ("((swir16 + red) - (nir + blue)) / ((swir16 + red) + (nir + blue))", "suelo desnudo"),
    "oxidos_hierro": ("red / blue", "óxidos de hierro (gossan, alteración supérgena): valores altos"),
    "arcillas": ("swir16 / swir22", "arcillas y alteración hidrotermal (argílica, fílica): valores altos"),
    "ferrosos": ("swir16 / nir", "minerales ferrosos: valores altos"),
}
_REFLECTANCIA = {"savi", "evi"}
# la misma fórmula como función (sin evaluar texto)
_CALCULO = {
    "ndvi": lambda b: (b["nir"] - b["red"]) / (b["nir"] + b["red"]),
    "ndwi": lambda b: (b["green"] - b["nir"]) / (b["green"] + b["nir"]),
    "mndwi": lambda b: (b["green"] - b["swir16"]) / (b["green"] + b["swir16"]),
    "ndbi": lambda b: (b["swir16"] - b["nir"]) / (b["swir16"] + b["nir"]),
    "ndmi": lambda b: (b["nir"] - b["swir16"]) / (b["nir"] + b["swir16"]),
    "nbr": lambda b: (b["nir"] - b["swir22"]) / (b["nir"] + b["swir22"]),
    "savi": lambda b: 1.5 * (b["nir"] - b["red"]) / (b["nir"] + b["red"] + 0.5),
    "evi": lambda b: 2.5 * (b["nir"] - b["red"]) / (b["nir"] + 6 * b["red"] - 7.5 * b["blue"] + 1),
    "bsi": lambda b: ((b["swir16"] + b["red"]) - (b["nir"] + b["blue"])) / ((b["swir16"] + b["red"]) + (b["nir"] + b["blue"])),
    "oxidos_hierro": lambda b: b["red"] / b["blue"],
    "arcillas": lambda b: b["swir16"] / b["swir22"],
    "ferrosos": lambda b: b["swir16"] / b["nir"],
}


def indice(
    indice: str,
    bandas: dict[str, str] | None = None,
    ruta: str | None = None,
    orden: list[str] | None = None,
    salida: str | None = None,
) -> dict:
    """Índice espectral. bandas = {'red': 'B04.tif', 'nir': 'B08.tif', ...} (como las baja web_descargar_imagen) o
    un raster multibanda (ruta) con el nombre de cada banda en orden, p. ej. ['blue', 'green', 'red', 'nir']."""
    import rasterio
    from rasterio.warp import Resampling, reproject

    k = indice.lower().strip()
    if k not in INDICES:
        raise ValueError(f"Índice desconocido. Opciones: { {n: v[1] for n, v in INDICES.items()} }")
    formula, guia = INDICES[k]
    necesarias = sorted({n for n in ("blue", "green", "red", "nir", "swir16", "swir22") if n in formula})
    fuentes: dict[str, tuple[str, int]] = {}
    if bandas:
        alias = {
            "b02": "blue",
            "b03": "green",
            "b04": "red",
            "b08": "nir",
            "b8a": "nir",
            "b11": "swir16",
            "b12": "swir22",
            "swir1": "swir16",
            "swir2": "swir22",
        }
        for n, f in bandas.items():
            fuentes[alias.get(n.lower(), n.lower())] = (f, 1)
    elif ruta and orden:
        for j, n in enumerate(orden, start=1):
            fuentes[n.lower()] = (ruta, j)
    else:
        raise ValueError("Indica bandas={'red': ..., 'nir': ...} o ruta + orden de bandas")
    faltan = [n for n in necesarias if n not in fuentes]
    if faltan:
        raise ValueError(f"Para {k} faltan las bandas {faltan} (fórmula: {formula})")
    ref_ruta, ref_b = fuentes[necesarias[0]]
    with rasterio.open(Path(ref_ruta).expanduser()) as ref:
        perfil, forma, tr, crs = ref.profile.copy(), (ref.height, ref.width), ref.transform, ref.crs
    arr: dict[str, np.ndarray] = {}
    for n in necesarias:
        f, j = fuentes[n]
        with rasterio.open(Path(f).expanduser()) as s:
            if (s.height, s.width) == forma and s.transform == tr:
                v = s.read(j, masked=True).astype("float64").filled(np.nan)
            else:  # otra resolución (p. ej. SWIR a 20 m): se lleva a la grilla de referencia
                v = np.full(forma, np.nan)
                reproject(
                    s.read(j).astype("float64"),
                    v,
                    src_transform=s.transform,
                    src_crs=s.crs,
                    dst_transform=tr,
                    dst_crs=crs,
                    src_nodata=s.nodata,
                    dst_nodata=np.nan,
                    resampling=Resampling.bilinear,
                )
        if k in _REFLECTANCIA and np.nanmax(v) > 2:
            v = v / 10000.0
        arr[n] = np.where(v == 0, np.nan, v)
    with np.errstate(divide="ignore", invalid="ignore"):
        res = _CALCULO[k](arr)
    res = np.where(np.isfinite(res), res, np.nan)
    p = _escribir(res, perfil, salida or _salida(ref_ruta, k))
    return {"guardado": p, "indice": k, "formula": formula, "como_leerlo": guia, "estadisticas": resumen_numeros(res)}


# --------------------------------------------------------------------------------------------- recortar y reproyectar
def recortar(
    ruta: str,
    bbox: list[float] | None = None,
    capa_corte: str | None = None,
    crs_salida: str | None = None,
    resolucion: float | None = None,
    salida: str | None = None,
) -> dict:
    """Recorta un raster con un bbox en grados o con una capa de polígonos y, si se pide, lo reproyecta o cambia de
    resolución (en las unidades del CRS de salida)."""
    import geopandas as gpd
    import rasterio
    from rasterio.mask import mask
    from rasterio.warp import Resampling, calculate_default_transform, reproject
    from shapely.geometry import box

    with rasterio.open(Path(ruta).expanduser()) as src:
        if capa_corte:
            geoms = leer_capa(capa_corte).to_crs(src.crs).geometry
        elif bbox:
            geoms = gpd.GeoSeries([box(*bbox)], crs=4326).to_crs(src.crs)
        else:
            geoms = None
        if geoms is not None:
            datos, tr = mask(src, list(geoms), crop=True, nodata=src.nodata if src.nodata is not None else 0)
        else:
            datos, tr = src.read(), src.transform
        perfil = {**src.profile, "height": datos.shape[1], "width": datos.shape[2], "transform": tr, "compress": "deflate"}
        if src.nodata is None and geoms is not None:
            perfil["nodata"] = 0
        perfil.pop("blockxsize", None)
        perfil.pop("blockysize", None)
        perfil["tiled"] = False
        if crs_salida or resolucion:
            destino = crs_salida or src.crs
            l, b, r_, t = rasterio.transform.array_bounds(datos.shape[1], datos.shape[2], tr)
            kw = {"resolution": resolucion} if resolucion else {}
            tr2, w2, h2 = calculate_default_transform(src.crs, destino, datos.shape[2], datos.shape[1], l, b, r_, t, **kw)
            nuevo = np.zeros((datos.shape[0], h2, w2), dtype=datos.dtype)
            for k in range(datos.shape[0]):
                reproject(
                    datos[k],
                    nuevo[k],
                    src_transform=tr,
                    src_crs=src.crs,
                    dst_transform=tr2,
                    dst_crs=destino,
                    src_nodata=perfil.get("nodata"),
                    dst_nodata=perfil.get("nodata"),
                    resampling=Resampling.bilinear,
                )
            datos = nuevo
            perfil.update(crs=destino, transform=tr2, width=w2, height=h2)
    p = ruta_libre(salida or _salida(ruta, "recorte"))
    with rasterio.open(p, "w", **perfil) as w:
        w.write(datos)
    return {
        "guardado": str(p),
        "tamano": [int(perfil["width"]), int(perfil["height"])],
        "crs": str(perfil["crs"]),
        "bandas": int(datos.shape[0]),
    }


# --------------------------------------------------------------------------------------------- reclasificar
def _jenks(v: np.ndarray, k: int) -> list[float]:
    """Cortes naturales de Jenks (Fisher) sobre una muestra ordenada."""
    v = np.sort(v)
    n = len(v)
    mat1 = np.zeros((n + 1, k + 1))
    mat2 = np.full((n + 1, k + 1), np.inf)
    mat1[1, 1:] = 1
    mat2[1, 1:] = 0
    for l in range(2, n + 1):
        s1 = s2 = w = 0.0
        for m in range(1, l + 1):
            i3 = l - m + 1
            val = v[i3 - 1]
            s2 += val * val
            s1 += val
            w += 1
            var = s2 - s1 * s1 / w
            i4 = i3 - 1
            if i4:
                for j in range(2, k + 1):
                    if mat2[l, j] >= var + mat2[i4, j - 1]:
                        mat1[l, j] = i3
                        mat2[l, j] = var + mat2[i4, j - 1]
        mat1[l, 1] = 1
        mat2[l, 1] = var
    cortes = [0.0] * (k + 1)
    cortes[k] = float(v[-1])
    cuenta = n
    for j in range(k, 1, -1):
        idx = int(mat1[cuenta, j]) - 2
        cortes[j - 1] = float(v[idx])
        cuenta = int(mat1[cuenta, j]) - 1
    cortes[0] = float(v[0])
    return cortes


def reclasificar(
    ruta: str,
    limites: list[float] | None = None,
    metodo: str = "naturales",
    clases: int = 5,
    etiquetas: list[str] | None = None,
    salida: str | None = None,
) -> dict:
    """Reclasifica un raster en clases 1..n. limites = cortes propios (p. ej. pendientes [0, 5, 15, 30, 45, 90]) o
    metodo = naturales (Jenks), cuantiles o iguales. Devuelve el área y el porcentaje de cada clase."""
    v, perfil, tr, crs = _leer(ruta)
    validos = v[np.isfinite(v)]
    if not len(validos):
        raise ValueError("El raster no tiene valores válidos")
    if limites:
        cortes = sorted(float(x) for x in limites)
    elif metodo == "cuantiles":
        cortes = list(np.quantile(validos, np.linspace(0, 1, clases + 1)))
    elif metodo == "iguales":
        cortes = list(np.linspace(validos.min(), validos.max(), clases + 1))
    elif metodo == "naturales":
        rng = np.random.default_rng(0)
        muestra = rng.choice(validos, size=min(len(validos), 800), replace=False)
        cortes = _jenks(muestra, clases)
        cortes[0], cortes[-1] = float(validos.min()), float(validos.max())
    else:
        raise ValueError("metodo = naturales, cuantiles o iguales (o da limites)")
    n = len(cortes) - 1
    cls = np.digitize(v, cortes[1:-1], right=True) + 1
    cls = np.where(np.isfinite(v), np.clip(cls, 1, n), 0)
    p = _escribir(cls, perfil, salida or _salida(ruta, "clases"), "uint8", 0)
    cx, cy = _tamano_celda_m(tr, crs, v.shape[0])
    total = int((cls > 0).sum())
    tabla = []
    for k in range(1, n + 1):
        cuenta = int((cls == k).sum())
        tabla.append(
            {
                "clase": k,
                "etiqueta": etiquetas[k - 1] if etiquetas and k <= len(etiquetas) else f"{cortes[k - 1]:.4g} - {cortes[k]:.4g}",
                "desde": round(float(cortes[k - 1]), 4),
                "hasta": round(float(cortes[k]), 4),
                "area_ha": round(cuenta * cx * cy / 1e4, 2),
                "porcentaje": round(100 * cuenta / total, 2) if total else 0,
            }
        )
    return {"guardado": p, "metodo": "limites propios" if limites else metodo, "clases": tabla}


# --------------------------------------------------------------------------------------------- estadísticas por zonas
def estadisticas(ruta: str, zonas: str | None = None, campo: str | None = None, banda: int = 1, salida: str | None = None) -> dict:
    """Estadísticas del raster (todo o por polígono). Con zonas, guarda una capa nueva con media, mín, máx, desviación
    y número de celdas de cada polígono (p. ej. pendiente media por unidad geológica)."""
    import rasterio
    from rasterio.features import geometry_mask
    from rasterio.windows import from_bounds

    with rasterio.open(Path(ruta).expanduser()) as src:
        if not zonas:
            v = src.read(banda, masked=True).astype("float64").filled(np.nan)
            validos = v[np.isfinite(v)]
            hist, bordes = np.histogram(validos, bins=10) if len(validos) else ([], [])
            return {
                "estadisticas": resumen_numeros(v),
                "histograma": [
                    {"desde": round(float(bordes[i]), 3), "hasta": round(float(bordes[i + 1]), 3), "celdas": int(hist[i])}
                    for i in range(len(hist))
                ],
            }
        z = leer_capa(zonas)
        zr = z.to_crs(src.crs)
        filas = []
        for geom in zr.geometry:
            if geom is None or geom.is_empty:
                filas.append({})
                continue
            try:
                win = from_bounds(*geom.bounds, transform=src.transform).round_offsets().round_lengths()
                win = win.intersection(rasterio.windows.Window(0, 0, src.width, src.height))
            except Exception:  # noqa: BLE001  (polígono fuera del raster)
                filas.append({})
                continue
            v = src.read(banda, window=win, masked=True).astype("float64").filled(np.nan)
            m = geometry_mask([geom], out_shape=v.shape, transform=src.window_transform(win), invert=True, all_touched=True)
            sel = v[m & np.isfinite(v)]
            filas.append(
                {
                    "media": float(sel.mean()),
                    "min": float(sel.min()),
                    "max": float(sel.max()),
                    "desv": float(sel.std()),
                    "celdas": int(len(sel)),
                }
                if len(sel)
                else {}
            )
    out = z.copy()
    for k in ("media", "min", "max", "desv", "celdas"):
        out[f"r_{k}"] = [round(f[k], 4) if k in f and k != "celdas" else f.get(k) for f in filas]
    g = guardar(out, salida or _salida(zonas, "estadisticas", ".gpkg"))
    resumen = []
    if campo and campo in out.columns:
        t = out.groupby(campo).agg(r_media=("r_media", "mean"), poligonos=("r_media", "size")).reset_index().round(3)
        resumen = t.sort_values("r_media", ascending=False).head(50).to_dict("records")
    return {**g, "poligonos": len(out), "con_datos": sum(1 for f in filas if f), "por_campo": resumen}


# --------------------------------------------------------------------------------------------- perfil topográfico
def perfil(
    dem: str,
    puntos: list[list[float]] | None = None,
    crs: str = "EPSG:4326",
    ruta_linea: str | None = None,
    muestras: int = 400,
    geologia: str | None = None,
    campo_geologia: str | None = None,
    exageracion: float | None = None,
    titulo: str | None = None,
    salida: str | None = None,
) -> dict:
    """Perfil topográfico entre puntos [[x, y], ...] (en crs) o a lo largo de una línea, con CSV y gráfico PNG.
    Con geologia (capa de polígonos) y campo_geologia, pinta debajo del perfil la unidad que corta en cada tramo."""
    import geopandas as gpd
    import matplotlib
    import rasterio
    from shapely.geometry import LineString, Point

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    if ruta_linea:
        lin = leer_capa(ruta_linea)
        linea, crs_l = lin.geometry.iloc[0], lin.crs
        if linea.geom_type == "MultiLineString":
            linea = max(linea.geoms, key=lambda x: x.length)
    elif puntos and len(puntos) >= 2:
        linea, crs_l = LineString([(float(x), float(y)) for x, y, *_ in puntos]), crs
    else:
        raise ValueError("Indica al menos dos puntos o una capa de línea")
    g = gpd.GeoDataFrame(geometry=[linea], crs=crs_l)
    gm, crs_m = a_metros(g)
    lm = gm.geometry.iloc[0]
    largo = lm.length
    dist = np.linspace(0, largo, max(20, int(muestras)))
    pts_m = gpd.GeoSeries([lm.interpolate(d) for d in dist], crs=crs_m)
    with rasterio.open(Path(dem).expanduser()) as src:
        pts_r = pts_m.to_crs(src.crs)
        muestras_r = list(src.sample([(p.x, p.y) for p in pts_r], masked=True))
        cotas = np.array([np.nan if np.ma.is_masked(v[0]) else float(v[0]) for v in muestras_r], dtype="float64")
        if src.nodata is not None:
            cotas = np.where(cotas == src.nodata, np.nan, cotas)
        if not np.isfinite(cotas).any():
            from rasterio.warp import transform_bounds

            ext = [round(v, 4) for v in transform_bounds(src.crs, 4326, *src.bounds)]
            raise ValueError(f"La línea del perfil cae fuera del DEM (o solo sobre celdas sin dato). Extensión del DEM en grados: {ext}")
    sin_dato = float(np.mean(~np.isfinite(cotas)))
    unidades = None
    if geologia:
        geo = leer_capa(geologia).to_crs(crs_m)
        if not campo_geologia or campo_geologia not in geo.columns:
            raise KeyError(f"Indica campo_geologia. Campos: {[c for c in geo.columns if c != 'geometry']}")
        pts_g = gpd.GeoDataFrame(geometry=pts_m, crs=crs_m)
        j = gpd.sjoin(pts_g, geo[[campo_geologia, "geometry"]], how="left", predicate="within")
        j = j[~j.index.duplicated(keep="first")]
        unidades = j[campo_geologia].astype(object).where(j[campo_geologia].notna(), None).tolist()
    geo_pts = pts_m.to_crs(4326)
    import pandas as pd

    tabla = pd.DataFrame(
        {
            "distancia_m": dist.round(2),
            "x": [p.x for p in pts_m],
            "y": [p.y for p in pts_m],
            "lon": [p.x for p in geo_pts],
            "lat": [p.y for p in geo_pts],
            "cota_m": np.round(cotas, 2),
        }
    )
    if unidades is not None:
        tabla["unidad"] = unidades
    base = salida or str(Path(dem).expanduser().with_name(f"{Path(dem).stem}_perfil"))
    base = str(Path(base).with_suffix(""))
    csv = guardar(tabla, base + ".csv")["guardado"]

    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "axes.spines.top": False, "axes.spines.right": False})
    fig, ax = plt.subplots(figsize=(11, 4.2), dpi=200)
    km = dist / 1000
    validas = np.isfinite(cotas)
    zmin, zmax = float(np.nanmin(cotas)), float(np.nanmax(cotas))
    piso = zmin - 0.12 * (zmax - zmin or 1)
    leyenda = []
    if unidades is not None:
        nombres = [u for u in dict.fromkeys(unidades) if u is not None]
        color = {u: PALETA[i % len(PALETA)] for i, u in enumerate(nombres)}
        # cada tramo continuo de una misma unidad se pinta de una vez (sin rayas entre muestras)
        i = 0
        while i < len(km) - 1:
            u = unidades[i]
            j = i
            while j < len(km) - 1 and unidades[j + 1] == u:
                j += 1
            fin = min(j + 1, len(km) - 1)
            if u is not None:
                tramo = slice(i, fin + 1)
                ax.fill_between(km[tramo], piso, np.where(validas[tramo], cotas[tramo], piso), color=color[u], alpha=0.88, linewidth=0)
            i = j + 1
        from matplotlib.patches import Patch

        leyenda = [Patch(color=color[u], label=str(u)) for u in nombres[:12]]
    else:
        ax.fill_between(km, piso, np.where(validas, cotas, piso), color="#c9b4ff", alpha=0.6, linewidth=0)
    ax.plot(km, cotas, color="#3a2a8f", linewidth=1.4)
    ax.set_xlim(0, km[-1])
    ax.set_ylim(piso, zmax + 0.08 * (zmax - zmin or 1))
    ax.set_xlabel("Distancia (km)")
    ax.set_ylabel("Cota (m s.n.m.)")
    if exageracion:
        ax.set_aspect(float(exageracion) / 1000)
    ax.grid(alpha=0.25)
    ax.set_title(titulo or "Perfil topográfico", loc="left", fontweight="bold", pad=12)
    if leyenda:
        ax.legend(handles=leyenda, loc="upper center", bbox_to_anchor=(0.5, -0.18), ncol=min(4, len(leyenda)), frameon=False, fontsize=7)
    primero = int(np.argmax(validas))
    ultimo = len(cotas) - 1 - int(np.argmax(validas[::-1]))
    for nombre, k, ha in (("A", primero, "left"), ("A'", ultimo, "right")):
        ax.annotate(nombre, (km[k], cotas[k]), xytext=(0, 9), textcoords="offset points", ha=ha, fontweight="bold", fontsize=11)
    fig.tight_layout()
    png = ruta_libre(base + ".png")
    fig.savefig(png, dpi=200)
    plt.close(fig)
    pendientes = np.degrees(np.arctan(np.abs(np.diff(cotas)) / np.diff(dist)))
    r = {
        "csv": csv,
        "grafico": str(png),
        "longitud_km": round(largo / 1000, 3),
        "cota_min": round(zmin, 1),
        "cota_max": round(zmax, 1),
        "desnivel_m": round(zmax - zmin, 1),
        "pendiente_media_grados": round(float(np.nanmean(pendientes)), 2),
        "inicio": [round(Point(geo_pts.iloc[0]).x, 6), round(Point(geo_pts.iloc[0]).y, 6)],
        "fin": [round(Point(geo_pts.iloc[-1]).x, 6), round(Point(geo_pts.iloc[-1]).y, 6)],
    }
    if sin_dato > 0:
        r["aviso"] = f"El {sin_dato:.0%} de la línea no tiene cota (fuera del DEM o en el mar)"
    if unidades is not None:
        tramos = []
        actual, ini = None, 0.0
        for d, u in zip(dist, unidades, strict=False):
            if u != actual:
                if actual is not None:
                    tramos.append({"unidad": actual, "desde_m": round(ini, 1), "hasta_m": round(float(d), 1)})
                actual, ini = u, float(d)
        if actual is not None:
            tramos.append({"unidad": actual, "desde_m": round(ini, 1), "hasta_m": round(float(dist[-1]), 1)})
        r["unidades_cortadas"] = tramos[:60]
    return r
