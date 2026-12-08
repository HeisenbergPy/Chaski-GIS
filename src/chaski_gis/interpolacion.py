"""Interpolación de puntos a raster sin QGIS ni ArcGIS abiertos: IDW y kriging ordinario con semivariograma
ajustado, validación cruzada y transformación logarítmica para datos sesgados (p. ej. geoquímica).

Métodos:
- IDW: peso 1/d^p con los vecinos más cercanos (Shepard, 1968).
- Kriging ordinario local con semivariograma esférico, exponencial o gaussiano (Isaaks y Srivastava, 1989,
  cap. 12 y 16; Webster y Oliver, 2007, cap. 6). El ajuste es por mínimos cuadrados ponderados por el número de
  pares de cada intervalo (Cressie, 1985, simplificado).
- Validación cruzada dejando uno fuera: cada punto se estima con sus vecinos sin él (RMSE, error medio, R²).
- Concentraciones con fuerte sesgo positivo: se interpolan en log10 y se vuelven a la escala original (la
  vuelta da la mediana, no la media: no se corrige el sesgo lognormal).
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from .analisis import leer_capa
from .raster import _escribir
from .seguridad import ruta_libre

MAX_NODOS = 1_500_000
MODELOS = {
    "esferico": lambda x: np.where(x < 1, 1.5 * x - 0.5 * x**3, 1.0),
    "exponencial": lambda x: 1 - np.exp(-3 * x),
    "gaussiano": lambda x: 1 - np.exp(-3 * x**2),
}


def _vecinos(destino: np.ndarray, origen: np.ndarray, k: int) -> tuple[np.ndarray, np.ndarray]:
    """k vecinos más cercanos por bloques (sin scipy): índices y distancias, ordenados de cerca a lejos."""
    k = min(k, len(origen))
    bloque = max(1, int(4_000_000 // max(len(origen), 1)))
    idx = np.empty((len(destino), k), dtype="int64")
    dist = np.empty((len(destino), k))
    for i in range(0, len(destino), bloque):
        d = np.hypot(destino[i : i + bloque, 0, None] - origen[None, :, 0], destino[i : i + bloque, 1, None] - origen[None, :, 1])
        p = np.argpartition(d, k - 1, axis=1)[:, :k] if k < d.shape[1] else np.tile(np.arange(d.shape[1]), (len(d), 1))
        dp = np.take_along_axis(d, p, axis=1)
        o = np.argsort(dp, axis=1)
        idx[i : i + bloque] = np.take_along_axis(p, o, axis=1)
        dist[i : i + bloque] = np.take_along_axis(dp, o, axis=1)
    return idx, dist


def _semivariograma(xy: np.ndarray, z: np.ndarray, intervalos: int = 12) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(0)
    if len(z) > 2500:  # los pares crecen con n²: una muestra basta para la forma
        s = rng.choice(len(z), 2500, replace=False)
        xy, z = xy[s], z[s]
    i, j = np.triu_indices(len(z), 1)
    h = np.hypot(*(xy[i] - xy[j]).T)
    g = 0.5 * (z[i] - z[j]) ** 2
    hmax = h.max() / 2
    bordes = np.linspace(0, hmax, intervalos + 1)
    b = np.digitize(h, bordes) - 1
    ok = (b >= 0) & (b < intervalos)
    n = np.bincount(b[ok], minlength=intervalos)
    sh = np.bincount(b[ok], h[ok], minlength=intervalos)
    sg = np.bincount(b[ok], g[ok], minlength=intervalos)
    v = n > 0
    return sh[v] / n[v], sg[v] / n[v], n[v]


def _ajustar(h, g, n, modelo: str) -> dict:
    """Pepita c0, meseta parcial c y alcance a: para cada alcance, c0 y c salen por mínimos cuadrados lineales."""
    mejor = None
    for nombre in MODELOS if modelo == "auto" else [modelo]:
        f = MODELOS[nombre]
        for a in np.linspace(h.min(), h.max() * 1.5, 80):
            A = np.column_stack([np.ones_like(h), f(h / a)]) * np.sqrt(n)[:, None]
            c0, c = np.linalg.lstsq(A, g * np.sqrt(n), rcond=None)[0]
            if c0 < 0:  # pepita negativa no tiene sentido: se fija en 0
                c0, c = 0.0, float(np.sum(n * g * f(h / a)) / np.sum(n * f(h / a) ** 2))
            if c <= 0:
                continue
            sse = float(np.sum(n * (g - c0 - c * f(h / a)) ** 2))
            if mejor is None or sse < mejor["sse"]:
                mejor = {"modelo": nombre, "pepita": float(c0), "meseta_parcial": float(c), "alcance": float(a), "sse": sse}
    if mejor is None:
        raise ValueError("No se pudo ajustar un semivariograma (¿valores casi constantes?): usa metodo='idw'")
    return mejor


def _gamma(h, v):
    return np.where(h > 0, v["pepita"] + v["meseta_parcial"] * MODELOS[v["modelo"]](h / v["alcance"]), 0.0)


def _estimar(destino, xy, z, metodo, k, potencia, v=None, sin_si_mismo=False):
    idx, dist = _vecinos(destino, xy, k + (1 if sin_si_mismo else 0))
    if sin_si_mismo:
        idx, dist = idx[:, 1:], dist[:, 1:]
    if metodo == "idw":
        w = 1 / np.maximum(dist, 1e-9) ** potencia
        exacto = dist[:, 0] < 1e-9
        est = np.sum(w * z[idx], axis=1) / np.sum(w, axis=1)
        est[exacto] = z[idx[exacto, 0]]
        return est, None
    m, kk = idx.shape
    pv = xy[idx]  # (m, k, 2)
    dij = np.hypot(pv[:, :, None, 0] - pv[:, None, :, 0], pv[:, :, None, 1] - pv[:, None, :, 1])
    K = np.ones((m, kk + 1, kk + 1))
    K[:, :kk, :kk] = _gamma(dij, v)
    K[:, kk, kk] = 0
    b = np.ones((m, kk + 1))
    b[:, :kk] = _gamma(dist, v)
    sol = np.linalg.solve(K + np.eye(kk + 1)[None] * 1e-10, b[..., None])[..., 0]
    w = sol[:, :kk]
    est = np.sum(w * z[idx], axis=1)
    var = np.sum(sol * b, axis=1)
    return est, np.sqrt(np.maximum(var, 0))


def interpolar(
    ruta: str,
    campo: str,
    metodo: str = "kriging",
    celda: float | None = None,
    vecinos: int | None = None,
    potencia: float = 2.0,
    modelo: str = "auto",
    log: bool | None = None,
    mascara: str | None = None,
    capa: str | None = None,
    salida: str | None = None,
) -> dict:
    import geopandas as gpd

    metodo = metodo.lower()
    if metodo not in ("idw", "kriging"):
        raise ValueError("metodo: 'idw' o 'kriging'")
    if modelo != "auto" and modelo not in MODELOS:
        raise ValueError(f"modelo: auto o {list(MODELOS)}")
    gdf = leer_capa(ruta, capa)
    if campo not in gdf.columns:
        raise ValueError(f"No existe el campo '{campo}'. Campos: {[c for c in gdf.columns if c != 'geometry']}")
    if gdf.crs is None:
        raise ValueError("La capa no tiene sistema de coordenadas")
    if gdf.crs.is_geographic:
        gdf = gdf.to_crs(gdf.estimate_utm_crs())
    gdf = gdf[gdf.geometry.notna() & ~gdf.geometry.is_empty].copy()
    gdf["geometry"] = gdf.geometry.centroid if (gdf.geom_type != "Point").any() else gdf.geometry
    gdf["_v"] = gdf[campo].apply(_numero).astype(float)
    bajo_limite = int(gdf[campo].astype(str).str.strip().str.startswith("<").sum())
    gdf = gdf[np.isfinite(gdf["_v"])]
    # puntos repetidos: se promedian (el kriging no admite dos valores en el mismo lugar)
    gdf["_x"], gdf["_y"] = gdf.geometry.x.round(3), gdf.geometry.y.round(3)
    t = gdf.groupby(["_x", "_y"], as_index=False)["_v"].mean()
    if len(t) < 5:
        raise ValueError(f"Hay {len(t)} puntos con valor numérico: se necesitan al menos 5")
    xy, z = t[["_x", "_y"]].to_numpy(float), t["_v"].to_numpy(float)
    r: dict = {"metodo": metodo, "puntos": int(len(z)), "repetidos_promediados": int(len(gdf) - len(z))}
    if bajo_limite:
        r["bajo_limite_deteccion"] = f"{bajo_limite} valores '<LD' se tomaron como LD/2"

    sesgo = float(((z - z.mean()) ** 3).mean() / (z.std() ** 3 + 1e-12))
    usar_log = (z.min() > 0 and sesgo > 1) if log is None else bool(log)
    if usar_log and z.min() <= 0:
        raise ValueError("Con log=True todos los valores deben ser mayores que 0")
    zt = np.log10(z) if usar_log else z
    r["log10"] = usar_log
    r["sesgo"] = round(sesgo, 2)

    k = vecinos or (12 if metodo == "idw" else 16)
    v = None
    if metodo == "kriging":
        h, g, n = _semivariograma(xy, zt)
        v = _ajustar(h, g, n, modelo)
        r["semivariograma"] = {kk: (round(x, 6) if isinstance(x, float) else x) for kk, x in v.items() if kk != "sse"}
        r["semivariograma"]["pepita_relativa"] = round(v["pepita"] / (v["pepita"] + v["meseta_parcial"]), 3)

    # validación cruzada
    cv, _ = _estimar(xy, xy, zt, metodo, k, potencia, v, sin_si_mismo=True)
    cv_o = 10**cv if usar_log else cv
    err = cv_o - z
    r["validacion_cruzada"] = {
        "rmse": round(float(np.sqrt(np.mean(err**2))), 4),
        "error_medio": round(float(err.mean()), 4),
        "r2": round(float(np.corrcoef(cv_o, z)[0, 1] ** 2), 3) if z.std() > 0 else None,
    }

    # grilla
    x0, y0 = xy.min(0)
    x1, y1 = xy.max(0)
    margen = 0.05 * max(x1 - x0, y1 - y0)
    x0, y0, x1, y1 = x0 - margen, y0 - margen, x1 + margen, y1 + margen
    if not celda:
        bruto = max(x1 - x0, y1 - y0) / 250
        e = 10 ** math.floor(math.log10(bruto))
        celda = min((m * e for m in (1, 2, 2.5, 5, 10) if m * e >= bruto), default=bruto)
    cols, filas = int(math.ceil((x1 - x0) / celda)), int(math.ceil((y1 - y0) / celda))
    if cols * filas > MAX_NODOS:
        raise ValueError(f"La grilla tendría {cols * filas:,} celdas: usa una celda más grande (ahora {celda})")
    from rasterio.transform import from_origin

    tr = from_origin(x0, y1, celda, celda)
    gx, gy = np.meshgrid(x0 + celda * (np.arange(cols) + 0.5), y1 - celda * (np.arange(filas) + 0.5))
    nodos = np.column_stack([gx.ravel(), gy.ravel()])

    # máscara: polígono dado o envolvente de los puntos con margen (fuera de ahí es extrapolar)
    if mascara:
        zona = leer_capa(mascara).to_crs(gdf.crs).union_all()
    else:
        zona = gpd.GeoSeries(gpd.points_from_xy(xy[:, 0], xy[:, 1]), crs=gdf.crs).union_all().convex_hull.buffer(margen)
    import shapely

    dentro = shapely.contains_xy(zona, nodos[:, 0], nodos[:, 1])
    est = np.full(len(nodos), np.nan)
    de = np.full(len(nodos), np.nan)
    for i in range(0, len(nodos), 20000):
        s = np.nonzero(dentro[i : i + 20000])[0] + i
        if len(s):
            e_, d_ = _estimar(nodos[s], xy, zt, metodo, k, potencia, v)
            est[s] = e_
            if d_ is not None:
                de[s] = d_
    mapa = (10**est if usar_log else est).reshape(filas, cols)

    perfil = {"crs": gdf.crs, "transform": tr, "width": cols, "height": filas}
    base = Path(salida).expanduser() if salida else Path(ruta).expanduser().with_name(f"{Path(ruta).stem}_{campo}_{metodo}.tif")
    r["celda"] = celda
    r["crs"] = gdf.crs.to_string()
    r["archivos"] = {"raster": _escribir(mapa, perfil, str(base))}
    if metodo == "kriging":
        r["archivos"]["desviacion_kriging"] = _escribir(de.reshape(filas, cols), perfil, str(base.with_name(base.stem + "_desv.tif")))
        if usar_log:
            r["nota"] = "La desviación del kriging está en unidades log10; el mapa volvió a la escala original (mediana)"
    r["resumen"] = {
        "min": round(float(np.nanmin(mapa)), 4),
        "max": round(float(np.nanmax(mapa)), 4),
        "media": round(float(np.nanmean(mapa)), 4),
    }
    r["archivos"]["figura"] = _figura(mapa, tr, xy, z, campo, metodo, v, (h, g) if v else None, base.with_suffix(".png"))
    return r


def _numero(x) -> float:
    """12 | '12,5' | '<0.5' (bajo el límite de detección: la mitad del límite, práctica usual en geoquímica)."""
    if isinstance(x, (int, float, np.number)) and not isinstance(x, bool):
        return float(x)
    t = str(x).strip().replace(",", ".")
    mitad = t.startswith("<")
    try:
        v = float(t.lstrip("<").strip())
    except ValueError:
        return np.nan
    return v / 2 if mitad else v


def _figura(mapa, tr, xy, z, campo, metodo, v, exp, ruta) -> str:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    filas, cols = mapa.shape
    ext = [tr.c, tr.c + tr.a * cols, tr.f + tr.e * filas, tr.f]
    n = 2 if v else 1
    fig, ejes = plt.subplots(1, n, figsize=(7.5 + 4 * (n - 1), 6.2), dpi=130, gridspec_kw={"width_ratios": [1.8, 1][:n]})
    ax = ejes[0] if n == 2 else ejes
    im = ax.imshow(np.ma.masked_invalid(mapa), extent=ext, cmap="viridis")
    ax.scatter(xy[:, 0], xy[:, 1], c=z, cmap="viridis", s=14, edgecolors="black", linewidths=0.5, vmin=im.norm.vmin, vmax=im.norm.vmax)
    fig.colorbar(im, ax=ax, shrink=0.8, label=campo)
    ax.set_title(f"{campo}: {'kriging ordinario' if metodo == 'kriging' else 'IDW'}", fontsize=10)
    ax.ticklabel_format(useOffset=False, style="plain")
    ax.tick_params(labelsize=7)
    ax.set_xlabel("Este (m)", fontsize=8)
    ax.set_ylabel("Norte (m)", fontsize=8)
    if v:
        h, g = exp
        hh = np.linspace(0, h.max() * 1.05, 200)
        ejes[1].plot(h, g, "o", color="#7b3df0", label="experimental")
        ejes[1].plot(hh, _gamma(hh, v), color="#19a7a0", label=f"{v['modelo']}")
        ejes[1].set_xlabel("Distancia (m)", fontsize=8)
        ejes[1].set_ylabel("Semivarianza", fontsize=8)
        ejes[1].set_title("Semivariograma", fontsize=10)
        ejes[1].legend(fontsize=7)
        ejes[1].tick_params(labelsize=7)
        ejes[1].set_ylim(bottom=0)
    fig.tight_layout()
    p = ruta_libre(str(ruta))
    fig.savefig(p)
    plt.close(fig)
    return str(p)
