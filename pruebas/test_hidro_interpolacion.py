"""Cuencas e interpolación sin programas abiertos, con datos sintéticos cuyo resultado se conoce."""

import numpy as np
import pytest

gpd = pytest.importorskip("geopandas")
rasterio = pytest.importorskip("rasterio")

from chaski_gis import hidro, interpolacion  # noqa: E402


def _dem_valle(ruta):
    """Valle en V que baja hacia el sur, con un hoyo (depresión) en el cauce: todo debe salir por el borde sur."""
    from rasterio.transform import from_origin

    f, c = np.mgrid[0:80, 0:60]
    z = 1000 - f * 5.0 + np.abs(c - 30) * 8.0
    z[40, 30] -= 50  # depresión que el relleno debe quitar
    perfil = {
        "driver": "GTiff",
        "width": 60,
        "height": 80,
        "count": 1,
        "dtype": "float32",
        "crs": "EPSG:32717",
        "transform": from_origin(780000, 9210000, 30, 30),
    }
    with rasterio.open(ruta, "w", **perfil) as w:
        w.write(z.astype("float32"), 1)
    return z


def test_relleno_quita_depresiones():
    z = np.array([[5, 5, 5, 5], [5, 1, 2, 5], [5, 2, 1, 5], [5, 5, 4, 5]], float)
    lleno = hidro._rellenar(z)
    assert lleno[1, 1] > 4 and lleno[2, 2] > 4  # el hoyo se llena hasta el desagüe (4)
    destino = hidro._direcciones(lleno, 30, 30)
    # desde cualquier celda se llega al borde sin ciclos
    for i in range(z.size):
        pasos = 0
        while destino[i] >= 0 and pasos < 20:
            i, pasos = destino[i], pasos + 1
        assert pasos < 20


def test_cuenca_de_un_valle(tmp_path):
    ruta = tmp_path / "valle.tif"
    _dem_valle(ruta)
    # salida en el cauce, en el borde sur (fila 79, columna 30)
    x, y = 780000 + 30.5 * 30, 9210000 - 79.5 * 30
    r = hidro.cuenca(str(ruta), [x, y], crs_punto="EPSG:32717", umbral_km2=0.05)
    area_total = 60 * 80 * 900 / 1e6
    assert r["cuenca"]["area_km2"] == pytest.approx(area_total, rel=0.02)  # todo el valle drena ahí
    assert r["red"]["orden_max"] == 2  # los dos cauces de borde se juntan en la salida
    cauces = gpd.read_file(r["archivos"]["capas"], layer="cauces")
    assert len(cauces) >= 3 and cauces["long_km"].sum() == pytest.approx(r["red"]["long_cauces_km"], abs=0.01)
    assert "aviso" in r  # la cuenca ocupa todo el DEM: toca el borde


def test_interpolar_recupera_una_tendencia(tmp_path):
    rng = np.random.default_rng(3)
    x, y = rng.uniform(0, 5000, 120), rng.uniform(0, 5000, 120)
    v = 10 + x / 500 + y / 1000  # plano: ambos métodos deben estimarlo bien
    capa = tmp_path / "m.gpkg"
    gpd.GeoDataFrame({"ley": v}, geometry=gpd.points_from_xy(x + 780000, y + 9200000), crs="EPSG:32717").to_file(capa)
    for metodo in ("idw", "kriging"):
        r = interpolacion.interpolar(str(capa), "ley", metodo, log=False)
        assert r["validacion_cruzada"]["r2"] > 0.9, metodo
        with rasterio.open(r["archivos"]["raster"]) as im:
            a = im.read(1, masked=True)
            assert 9 < a.min() and a.max() < 26  # el plano va de 10 a 25
    assert r["semivariograma"]["modelo"] in interpolacion.MODELOS


def test_valores_bajo_limite():
    assert interpolacion._numero("<0.5") == 0.25
    assert interpolacion._numero("12,5") == 12.5
    assert np.isnan(interpolacion._numero("ND"))
