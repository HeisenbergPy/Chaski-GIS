"""Imagen satelital: teselas, clave de Bing, resolución y elección del servidor (sin red)."""

import importlib.util
from pathlib import Path

RUTA = Path(__file__).resolve().parents[1] / "qgis_plugin" / "chaski_gis" / "satelite.py"
spec = importlib.util.spec_from_file_location("satelite", RUTA)
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)


def test_tesela_y_quadkey():
    # ejemplo de la documentación de Bing Maps: tesela (3, 5) del nivel 3 = "213"
    assert S.quadkey(3, 5, 3) == "213"
    x, y = S.tesela(-78.4525, -7.148, 17)
    assert (x, y) == (36972, 68145)
    assert S.url_tesela("https://t/{z}/{y}/{x}?q={q}", 3, 5, 3) == "https://t/3/5/3?q=213"


def test_metros_por_pixel():
    assert round(S.metros_por_pixel(0, 0)) == 156543
    assert 0.14 < S.metros_por_pixel(-7.15, 20) < 0.16
    assert 1.1 < S.metros_por_pixel(-7.15, 17) < 1.3


def test_elegir_el_mas_nitido_y_desempate():
    assert S.elegir({"google": 20, "bing": 19, "esri": 17}) == "google"
    assert S.elegir({"google": None, "bing": 19, "esri": 19}) == "bing"
    assert S.elegir({"esri": 18, "esri_clarity": 18}) == "esri"
    assert S.elegir({"google": None, "esri": None}) is None


def test_catalogo_completo():
    for clave, s in S.SATELITES.items():
        assert {"nombre", "url", "zmax", "credito"} <= set(s), clave
        assert "{z}" in s["url"] or "{q}" in s["url"]
