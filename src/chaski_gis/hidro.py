"""Cuencas desde un DEM sin QGIS ni ArcGIS abiertos: relleno de depresiones, dirección y acumulación de flujo (D8),
delimitación de la cuenca desde un punto de salida, red de drenaje con orden de Strahler y parámetros morfométricos.

Métodos:
- Relleno: Priority-Flood + ε (Barnes, Lehman y Mulla, 2014, Computers & Geosciences 62: 117-127): cada celda queda
  apenas más alta que la que la drena, así los llanos también desaguan y no hace falta un paso aparte para ellos.
- Dirección D8 (O'Callaghan y Mark, 1984): la vecina con mayor caída por unidad de distancia.
- Orden de Strahler (1957); compacidad de Gravelius Kc = 0,28 P / √A; factor de forma de Horton Kf = A / L²;
  densidad de drenaje Dd = longitud de cauces / área; integral hipsométrica (Pike y Wilson, 1971) ≈ (media - mín) /
  (máx - mín).
"""

from __future__ import annotations

import heapq
import math
from pathlib import Path

import numpy as np

from .raster import _escribir, _leer, _tamano_celda_m
from .seguridad import ruta_libre

MAX_CELDAS = 6_000_000
# vecinas D8: (fila, columna)
VECINAS = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


def _rellenar(z: np.ndarray) -> np.ndarray:
    """Priority-Flood + ε. Las celdas sin dato (NaN) se tratan como borde: el agua sale por ahí."""
    filas, cols = z.shape
    lleno = z.copy()
    hecho = np.isnan(z)
    cola: list = []
    borde = np.zeros_like(hecho)
    borde[[0, -1], :] = True
    borde[:, [0, -1]] = True
    if hecho.any():  # vecinas de huecos también son salidas
        h = np.pad(hecho, 1)
        alrededor = np.zeros_like(hecho)
        for df, dc in VECINAS:
            alrededor |= h[1 + df : 1 + df + filas, 1 + dc : 1 + dc + cols]
        borde |= alrededor
    borde &= ~hecho
    for f, c in zip(*np.nonzero(borde), strict=True):
        heapq.heappush(cola, (lleno[f, c], int(f), int(c)))
        hecho[f, c] = True
    zl = lleno.tolist()
    hl = hecho.tolist()
    empujar, sacar, siguiente = heapq.heappush, heapq.heappop, math.nextafter
    while cola:
        v, f, c = sacar(cola)
        for df, dc in VECINAS:
            nf, nc = f + df, c + dc
            if 0 <= nf < filas and 0 <= nc < cols and not hl[nf][nc]:
                hl[nf][nc] = True
                nv = zl[nf][nc]
                if nv <= v:
                    nv = siguiente(v, math.inf)
                    zl[nf][nc] = nv
                empujar(cola, (nv, nf, nc))
    return np.array(zl, dtype="float64")


def _direcciones(lleno: np.ndarray, cx: float, cy: float) -> np.ndarray:
    """Índice plano de la celda a la que drena cada una (-1 = sale del DEM o no tiene dato)."""
    filas, cols = lleno.shape
    zp = np.pad(lleno, 1, constant_values=np.nan)
    mejor = np.full(lleno.shape, 0.0)
    destino = np.full(lleno.shape, -1, dtype="int64")
    ff, cc = np.indices(lleno.shape)
    for df, dc in VECINAS:
        dist = math.hypot(df * cy, dc * cx)
        vecina = zp[1 + df : 1 + df + filas, 1 + dc : 1 + dc + cols]
        caida = np.where(np.isnan(vecina), -np.inf, (lleno - vecina) / dist)
        nuevo = caida > mejor
        mejor = np.where(nuevo, caida, mejor)
        destino = np.where(nuevo, (ff + df) * cols + (cc + dc), destino)
    destino[np.isnan(lleno)] = -1
    return destino.ravel()


def _ajustar_salida(acum: np.ndarray, f: int, c: int, radio: int) -> tuple[int, int]:
    """Lleva el punto de salida a la celda de mayor acumulación cercana (el punto casi nunca cae justo en el cauce)."""
    f0, f1 = max(f - radio, 0), min(f + radio + 1, acum.shape[0])
    c0, c1 = max(c - radio, 0), min(c + radio + 1, acum.shape[1])
    v = acum[f0:f1, c0:c1]
    i = int(np.nanargmax(v))
    return f0 + i // v.shape[1], c0 + i % v.shape[1]


def cuenca(
    dem: str,
    salida_xy: list[float] | None = None,
    crs_punto: str = "EPSG:4326",
    umbral_km2: float | None = None,
    radio_ajuste_m: float = 300.0,
    carpeta: str | None = None,
) -> dict:
    import geopandas as gpd
    import rasterio.features
    from pyproj import Transformer
    from shapely.geometry import LineString, Point, shape
    from shapely.ops import linemerge, unary_union

    z, perfil, tr, crs = _leer(dem)
    if z.size > MAX_CELDAS:
        raise ValueError(
            f"El DEM tiene {z.size:,} celdas (máximo {MAX_CELDAS:,}): recórtalo a la zona o baja la resolución con "
            "raster_recortar (p. ej. resolucion=30)"
        )
    if np.isnan(z).all():
        raise ValueError("El DEM no tiene datos")
    filas, cols = z.shape
    cx, cy = _tamano_celda_m(tr, crs, filas)
    area_celda_km2 = cx * cy / 1e6

    lleno = _rellenar(z)
    destino = _direcciones(lleno, cx, cy)
    orden = np.argsort(-np.nan_to_num(lleno, nan=-np.inf).ravel(), kind="stable")  # de arriba hacia abajo
    validas = ~np.isnan(lleno.ravel())
    orden = orden[validas[orden]]
    acum_l = validas.astype("float64").tolist()
    dl = destino.tolist()
    for i in orden.tolist():
        d = dl[i]
        if d >= 0:
            acum_l[d] += acum_l[i]
    acum = np.array(acum_l).reshape(lleno.shape)
    acum[np.isnan(lleno)] = np.nan

    base = Path(carpeta) if carpeta else Path(dem).expanduser().parent
    nombre = Path(dem).stem
    r: dict = {"celda_m": [round(cx, 2), round(cy, 2)], "archivos": {}}

    # cuenca desde el punto de salida
    en_cuenca = np.ones(lleno.shape, bool) & ~np.isnan(lleno)
    salida_px = None
    if salida_xy:
        x, y = Transformer.from_crs(crs_punto, crs, always_xy=True).transform(*salida_xy[:2])
        from rasterio.transform import rowcol

        f, c = (int(v) for v in rowcol(tr, x, y))
        if not (0 <= f < filas and 0 <= c < cols):
            raise ValueError("El punto de salida cae fuera del DEM (revisa el orden x, y y crs_punto)")
        f, c = _ajustar_salida(acum, f, c, max(1, round(radio_ajuste_m / max(cx, cy))))
        salida_px = (f, c)
        objetivo = f * cols + c
        dentro = [False] * lleno.size
        dentro[objetivo] = True
        for i in orden[::-1].tolist():  # de abajo hacia arriba: la de abajo ya está decidida
            d = dl[i]
            if d >= 0 and dentro[d]:
                dentro[i] = True
        en_cuenca = np.array(dentro).reshape(lleno.shape)

    celdas = int(en_cuenca.sum())
    area_km2 = celdas * area_celda_km2
    if umbral_km2 is None:  # ~1 % del área analizada, entre 0,05 y 5 km²
        umbral_km2 = float(min(max(area_km2 * 0.01, 0.05), 5.0))
    umbral = max(2.0, umbral_km2 / area_celda_km2)
    cauce = (acum >= umbral) & en_cuenca

    # orden de Strahler (de arriba hacia abajo)
    strahler = np.zeros(lleno.size, dtype="int32")
    max_in = [0] * lleno.size
    n_max = [0] * lleno.size
    es_cauce = cauce.ravel().tolist()
    for i in orden.tolist():
        if not es_cauce[i]:
            continue
        o = max_in[i] + 1 if n_max[i] >= 2 else max(max_in[i], 1)
        strahler[i] = o
        d = dl[i]
        if d >= 0 and es_cauce[d]:
            if o > max_in[d]:
                max_in[d], n_max[d] = o, 1
            elif o == max_in[d]:
                n_max[d] += 1

    # cauces como líneas: cada celda unida a la de abajo, fundidas por orden
    def centro(i):
        return tr.c + tr.a * ((i % cols) + 0.5), tr.f + tr.e * ((i // cols) + 0.5)

    tramos: dict[int, list] = {}
    for i in np.nonzero(cauce.ravel())[0].tolist():
        d = dl[i]
        if d >= 0:
            tramos.setdefault(int(strahler[i]), []).append(LineString([centro(i), centro(d)]))
    filas_c = []
    for o, ls in sorted(tramos.items()):
        g = linemerge(unary_union(ls))
        partes = list(g.geoms) if hasattr(g, "geoms") else [g]
        filas_c += [{"orden": o, "geometry": p} for p in partes]
    cauces = gpd.GeoDataFrame(filas_c, geometry="geometry", crs=crs) if filas_c else None
    factor = 1.0
    if crs is not None and crs.is_geographic:
        factor = cx / abs(tr.a)  # grados -> metros (aprox. en la latitud central)
    if cauces is not None:
        cauces["long_km"] = (cauces.length * factor / 1000).round(3)

    gpkg = ruta_libre(str(base / f"{nombre}_cuenca.gpkg"))
    if cauces is not None:
        cauces.to_file(gpkg, layer="cauces", driver="GPKG")
    r["archivos"]["capas"] = str(gpkg)
    r["archivos"]["acumulacion"] = _escribir(
        np.where(np.isnan(acum), np.nan, acum * area_celda_km2), perfil, str(base / f"{nombre}_acumulacion_km2.tif")
    )
    lt_km = float(cauces["long_km"].sum()) if cauces is not None else 0.0
    r["red"] = {"umbral_km2": round(umbral_km2, 3), "orden_max": int(strahler.max()), "long_cauces_km": round(lt_km, 2)}

    if salida_px:
        f, c = salida_px
        poli = unary_union(
            [shape(g) for g, v in rasterio.features.shapes(en_cuenca.astype("uint8"), mask=en_cuenca, transform=tr) if v == 1]
        )
        poli = poli.buffer(0)
        gpd.GeoDataFrame({"area_km2": [round(area_km2, 3)]}, geometry=[poli], crs=crs).to_file(gpkg, layer="cuenca", driver="GPKG")
        xs, ys = centro(f * cols + c)
        gpd.GeoDataFrame({"acum_km2": [round(float(acum[f, c]) * area_celda_km2, 3)]}, geometry=[Point(xs, ys)], crs=crs).to_file(
            gpkg, layer="salida", driver="GPKG"
        )
        zc = z[en_cuenca]
        per_km = poli.length * factor / 1000
        # longitud de la cuenca: distancia mayor desde la salida a una celda de la cuenca
        ff, cc = np.nonzero(en_cuenca)
        largo_km = float(np.max(np.hypot((ff - f) * cy, (cc - c) * cx))) / 1000
        zmin, zmax, zmed = float(np.nanmin(zc)), float(np.nanmax(zc)), float(np.nanmean(zc))
        r["cuenca"] = {
            "area_km2": round(area_km2, 3),
            "perimetro_km": round(per_km, 3),
            "kc_gravelius": round(0.28 * per_km / math.sqrt(area_km2), 3) if area_km2 else None,
            "kf_horton": round(area_km2 / largo_km**2, 3) if largo_km else None,
            "longitud_km": round(largo_km, 3),
            "cota_min": round(zmin, 1),
            "cota_max": round(zmax, 1),
            "cota_media": round(zmed, 1),
            "relieve_m": round(zmax - zmin, 1),
            "integral_hipsometrica": round((zmed - zmin) / (zmax - zmin), 3) if zmax > zmin else None,
            "densidad_drenaje_km_km2": round(lt_km / area_km2, 3) if area_km2 else None,
            "salida_ajustada": [round(xs, 2), round(ys, 2)],
        }
        r["interpretacion"] = _interpretar(r["cuenca"])
        if en_cuenca[[0, -1], :].any() or en_cuenca[:, [0, -1]].any():
            r["aviso"] = "La cuenca toca el borde del DEM: puede estar incompleta. Baja un DEM con más margen (web_dem)"
    else:
        r["aviso"] = "Sin punto de salida solo se calcula la red de drenaje; da salida_xy para delimitar la cuenca"
    r["archivos"]["figura"] = _figura(z, en_cuenca if salida_px else None, cauces, tr, base / f"{nombre}_cuenca.png", nombre)
    return r


def _interpretar(p: dict) -> list[str]:
    t = []
    kc = p.get("kc_gravelius")
    if kc:
        forma = "casi redonda" if kc < 1.25 else "oval" if kc < 1.5 else "alargada"
        crecida = "más propensa a crecidas rápidas" if kc < 1.25 else "con crecidas más atenuadas"
        t.append(f"Kc {kc}: cuenca {forma}, {crecida} (Gravelius)")
    ih = p.get("integral_hipsometrica")
    if ih is not None:
        etapa = "joven (poco erosionada)" if ih > 0.6 else "madura" if ih > 0.35 else "vieja (muy erosionada)"
        t.append(f"Integral hipsométrica {ih}: etapa {etapa} (Strahler, 1952)")
    return t


def _figura(z, mascara, cauces, tr, ruta, titulo) -> str:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    filas, cols = z.shape
    ext = [tr.c, tr.c + tr.a * cols, tr.f + tr.e * filas, tr.f]
    gy, gx = np.gradient(np.nan_to_num(z, nan=np.nanmean(z)))
    somb = np.clip(0.6 - (gx - gy) / (np.nanstd(gx) * 6 + 1e-9), 0, 1)
    fig, ax = plt.subplots(figsize=(8, 8 * filas / max(cols, 1) + 0.6), dpi=130)
    ax.imshow(somb, cmap="gray", extent=ext, vmin=0, vmax=1)
    ax.imshow(np.ma.masked_invalid(z), cmap="terrain", alpha=0.45, extent=ext)
    if mascara is not None:
        xs = tr.c + tr.a * (np.arange(cols) + 0.5)
        ys = tr.f + tr.e * (np.arange(filas) + 0.5)
        ax.contour(xs, ys, mascara.astype(float), levels=[0.5], colors="#7b3df0", linewidths=1.6)
    if cauces is not None and len(cauces):
        omax = int(cauces["orden"].max())
        for o, g in cauces.groupby("orden"):
            g.plot(ax=ax, color="#1f5fbf", linewidth=0.5 + 1.6 * o / omax)
    ax.set_title(f"Cuenca y red de drenaje: {titulo}", fontsize=10)
    ax.set_xlabel("Este (m)" if abs(tr.a) > 0.01 else "Longitud", fontsize=8)
    ax.set_ylabel("Norte (m)" if abs(tr.a) > 0.01 else "Latitud", fontsize=8)
    ax.ticklabel_format(useOffset=False, style="plain")
    ax.tick_params(labelsize=7)
    fig.tight_layout()
    p = ruta_libre(str(ruta))
    fig.savefig(p)
    plt.close(fig)
    return str(p)
