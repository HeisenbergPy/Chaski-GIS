"""Pruebas de datos locales con datos inventados (no usan internet ni QGIS)."""

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import Point

from chaski_gis import locales


@pytest.fixture()
def datos(tmp_path):
    capa = gpd.GeoDataFrame(
        {
            "CODIGO": ["001", "002", "003", "004"],
            "nombre": ["Cajamarca", "Baños del Inca", "Jesús", "Llacanora"],
            "poblacion": [None, 5.0, None, 1.0],
        },
        geometry=[Point(-78.5, -7.16), Point(-78.47, -7.16), Point(-78.38, -7.25), Point(-78.43, -7.19)],
        crs="EPSG:4326",
    )
    capa.to_file(tmp_path / "distritos.shp", encoding="UTF-8")
    pd.DataFrame({"cod": [1, 2, 2, 5], "habitantes_2017": [218741, 43493, 99, 1000], "provincia": ["Cajamarca"] * 4}).to_excel(
        tmp_path / "censo.xlsx", index=False
    )
    pd.DataFrame({"este": ["774000", "776500,5"], "norte": [9208000, 9207000], "estacion": ["E1", "E2"]}).to_csv(
        tmp_path / "campo.csv", index=False
    )
    return tmp_path


def test_explorar_y_leer(datos):
    r = locales.explorar(str(datos))
    assert len(r["vectores"]) == 1 and len(r["tablas"]) == 2
    info = locales.leer(str(datos / "distritos.shp"))
    assert info["elementos"] == 4 and "CODIGO" in info["campos"]
    assert locales.leer(str(datos / "censo.xlsx"))["filas"] == 4


def test_comparar_normaliza_ceros(datos):
    r = locales.comparar_claves(str(datos / "distritos.shp"), "CODIGO", str(datos / "censo.xlsx"), "cod", quitar_ceros=True)
    assert r["claves_coinciden"] == 2 and r["claves_duplicadas_en_b"] == 1
    assert r["filas_a_sin_pareja"] == 2


def test_unir_no_sobrescribe(datos):
    a = locales.unir(
        str(datos / "distritos.shp"), "CODIGO", str(datos / "censo.xlsx"), "cod", campos=["habitantes_2017"], quitar_ceros=True
    )
    b = locales.unir(
        str(datos / "distritos.shp"), "CODIGO", str(datos / "censo.xlsx"), "cod", campos=["habitantes_2017"], quitar_ceros=True
    )
    assert a["guardado"] != b["guardado"]
    assert a["filas_unidas"] == 2 and a["campos_renombrados_por_shp"] == {"habitantes_2017": "habitantes"}
    g = gpd.read_file(a["guardado"])
    assert g.loc[g.CODIGO == "001", "habitantes"].iloc[0] == 218741
    assert gpd.read_file(datos / "distritos.shp").shape[1] == 4  # el original no cambió


def test_actualizar_solo_vacios(datos):
    r = locales.actualizar(
        str(datos / "distritos.shp"),
        "CODIGO",
        str(datos / "censo.xlsx"),
        "cod",
        {"poblacion": "habitantes_2017", "prov": "provincia"},
        solo_vacios=True,
        quitar_ceros=True,
    )
    g = gpd.read_file(r["guardado"])
    assert g.loc[g.CODIGO == "001", "poblacion"].iloc[0] == 218741  # estaba vacío
    assert g.loc[g.CODIGO == "002", "poblacion"].iloc[0] == 5  # ya tenía valor
    assert r["campos_creados"] == ["prov"]


def test_tabla_a_puntos_utm(datos):
    r = locales.tabla_a_puntos(str(datos / "campo.csv"), "este", "norte", "EPSG:32717")
    g = gpd.read_file(r["guardado"])
    assert len(g) == 2 and g.crs.to_epsg() == 32717
    assert locales.utm_sugerido(-78.5, -7.1) == "EPSG:32717"
