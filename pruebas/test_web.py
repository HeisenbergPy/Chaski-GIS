"""Partes de web.py que no necesitan internet: zonas, conversión de Esri JSON, nombres y catálogo."""

import httpx
import pytest
from shapely.geometry import shape

from chaski_gis import web


def test_bbox_formas():
    assert web._bbox([-78.5, -7.2, -78.4, -7.1]) == (-78.5, -7.2, -78.4, -7.1)
    assert web._bbox("-78.4,-7.1,-78.5,-7.2") == (-78.5, -7.2, -78.4, -7.1)  # se ordena solo
    assert web._bbox("[-78.5; -7.2; -78.4; -7.1]") == (-78.5, -7.2, -78.4, -7.1)


@pytest.mark.parametrize("malo", [[774000, 9208000, 776000, 9210000], [-78.5, -7.2, -78.5, -7.1], "a,b,c,d", [1, 2, 3], None])
def test_bbox_errores_claros(malo):
    with pytest.raises(ValueError):
        web._bbox(malo)


def test_esri_poligono_con_hueco():
    exterior = [[0, 0], [0, 10], [10, 10], [10, 0], [0, 0]]  # horario: exterior en Esri
    hueco = [[2, 2], [4, 2], [4, 4], [2, 4], [2, 2]]  # antihorario: hueco
    f = web._esri_a_geojson({"attributes": {"id": 1}, "geometry": {"rings": [exterior, hueco]}}, "esriGeometryPolygon")
    g = shape(f["geometry"])
    assert g.geom_type == "Polygon" and len(g.interiors) == 1 and g.area == 96


def test_esri_varios_poligonos_y_anillos_raros():
    a = [[0, 0], [0, 1], [1, 1], [1, 0], [0, 0]]
    b = [[5, 5], [5, 6], [6, 6], [6, 5], [5, 5]]
    f = web._esri_a_geojson({"geometry": {"rings": [a, b, [[0, 0], [1, 1]]]}}, "esriGeometryPolygon")
    assert shape(f["geometry"]).geom_type == "MultiPolygon"
    invertido = [list(reversed(a))]  # servidor que manda el exterior antihorario
    assert shape(web._esri_a_geojson({"geometry": {"rings": invertido}}, "x")["geometry"]).area == 1


def test_esri_puntos_lineas_y_vacio():
    assert web._esri_a_geojson({"geometry": {"x": 1, "y": 2}}, "")["geometry"]["type"] == "Point"
    assert web._esri_a_geojson({"geometry": {"paths": [[[0, 0], [1, 1]]]}}, "")["geometry"]["type"] == "MultiLineString"
    assert web._esri_a_geojson({"attributes": {"a": 1}}, "")["geometry"] is None


def test_nombre_archivo():
    assert web._nombre_archivo("Geología 50k / Hoja: 15f") == "geologia_50k_hoja_15f"
    assert web._nombre_archivo("../../x") == "x"
    assert web._nombre_archivo("???") == "capa"


def test_json_con_pagina_de_error():
    r = httpx.Response(502, text="<html><body>Bad Gateway</body></html>")
    with pytest.raises(RuntimeError, match="HTTP 502"):
        web._json(r, "GEOCATMIN")


def test_catalogo_completo():
    fs = web.catalogo()
    ids = [f["id"] for f in fs]
    assert len(ids) == len(set(ids)), "ids repetidos en el catálogo"
    for f in fs:
        assert f.get("nombre") and f.get("temas") and f.get("licencia") and (f.get("url") or f.get("herramienta")), f["id"]


def test_buscar_fuentes_sin_tildes():
    r = web.buscar_fuentes("geologia")
    assert r["total"] >= 1 and r["fuentes"][0]["id"] == "geocatmin"
    assert web.buscar_fuentes("elevación")["total"] >= 1


def test_motivo_overpass_legible():
    html = "<html><p><strong>Error</strong>: runtime error: rate_limited. Please check /api/status </p></html>"
    assert "rate_limited" in web._motivo_overpass(httpx.Response(200, text=html))
