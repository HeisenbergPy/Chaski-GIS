"""Pruebas de las herramientas que trabajan sin QGIS ni ArcGIS: geoprocesos, formatos, coordenadas, gráficos, raster
y asesor. Usan datos sintéticos con resultados conocidos."""

from __future__ import annotations

import math
import zipfile

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import Point, box

from chaski_gis import analisis, asesor, raster, server, web

UTM = "EPSG:32718"


# --------------------------------------------------------------------------------------------- datos de prueba
@pytest.fixture
def capas(tmp_path):
    # dos unidades de 1 km x 1 km en UTM 18S (100 ha cada una) y 5 puntos
    pol = gpd.GeoDataFrame(
        {"UNIDAD": ["Qh-al", "Ki-at"]}, geometry=[box(300000, 8600000, 301000, 8601000), box(301000, 8600000, 302000, 8601000)], crs=UTM
    )
    pts = gpd.GeoDataFrame(
        {"Estacion": [f"P{i}" for i in range(1, 6)], "Cu_ppm": [10, 20, 30, 400, 50]},
        geometry=[Point(300100, 8600100), Point(300500, 8600500), Point(300900, 8600900), Point(301500, 8600500), Point(305000, 8605000)],
        crs=UTM,
    )
    rp, rt = tmp_path / "geo.gpkg", tmp_path / "puntos.gpkg"
    pol.to_file(rp, driver="GPKG")
    pts.to_file(rt, driver="GPKG")
    return rp, rt


@pytest.fixture
def dem_plano(tmp_path):
    # plano que sube 0.1 m por metro hacia el este: pendiente atan(0.1) = 5.71°, mira al oeste (270°)
    x = np.arange(60) * 10.0
    z = np.tile(100 + 0.1 * x, (50, 1)).astype("float32")
    p = tmp_path / "dem.tif"
    with rasterio.open(
        p,
        "w",
        driver="GTiff",
        height=50,
        width=60,
        count=1,
        dtype="float32",
        crs=UTM,
        transform=from_origin(300000, 8600500, 10, 10),
        nodata=-9999,
    ) as w:
        w.write(z, 1)
    return p


# --------------------------------------------------------------------------------------------- geoprocesos
def test_medir_y_buffer(capas, tmp_path):
    pol, pts = capas
    r = analisis.geoproceso("medir", str(pol), salida=str(tmp_path / "medido.gpkg"))
    assert r["area_total_ha"] == pytest.approx(200, rel=1e-6)
    g = gpd.read_file(r["guardado"])
    assert list(g["area_ha"].round(3)) == [100.0, 100.0]
    b = analisis.geoproceso("buffer", str(pts), distancia=100, disolver=True, salida=str(tmp_path / "buf.gpkg"))
    assert b["elementos"] == 1


def test_contar_unir_disolver_recortar(capas, tmp_path):
    pol, pts = capas
    c = analisis.geoproceso("contar_en", str(pol), otra=str(pts), salida=str(tmp_path / "c.gpkg"))
    assert sorted(gpd.read_file(c["guardado"])["n_dentro"]) == [1, 3]
    u = analisis.geoproceso("unir_espacial", str(pts), otra=str(pol), salida=str(tmp_path / "u.gpkg"))
    g = gpd.read_file(u["guardado"])
    assert g.loc[g["Estacion"] == "P4", "UNIDAD"].iloc[0] == "Ki-at" and g["UNIDAD"].isna().sum() == 1
    d = analisis.geoproceso("disolver", str(pol), salida=str(tmp_path / "d.gpkg"))
    assert d["elementos"] == 1
    r = analisis.geoproceso("recortar", str(pts), otra=str(pol), salida=str(tmp_path / "r.gpkg"))
    assert r["elementos"] == 4
    with pytest.raises(ValueError):
        analisis.geoproceso("magia", str(pol))


def test_crear_poligono_desde_vertices(tmp_path):
    r = analisis.crear(
        "poligono",
        [[300000, 8600000], [301000, 8600000], [301000, 8601000], [300000, 8601000]],
        crs=UTM,
        atributos={"nombre": "Concesión A"},
        salida=str(tmp_path / "conc.gpkg"),
    )
    assert r["area_ha"] == pytest.approx(100)


# --------------------------------------------------------------------------------------------- formatos
def test_convertir_kmz_gpx_csv(capas, tmp_path):
    _, pts = capas
    kmz = analisis.convertir(str(pts), "kmz", salida=str(tmp_path / "pts.kmz"))
    assert zipfile.ZipFile(kmz["guardado"]).namelist() == ["doc.kml"]
    vuelta = analisis.leer_capa(kmz["guardado"])
    assert len(vuelta) == 5 and vuelta.crs.to_epsg() == 4326
    gpx = analisis.convertir(str(pts), "gpx", salida=str(tmp_path / "pts.gpx"))
    assert len(gpd.read_file(gpx["guardado"], layer="waypoints")) == 5
    csv = analisis.convertir(str(pts), "csv", salida=str(tmp_path / "pts.csv"))
    t = pd.read_csv(csv["guardado"])
    assert {"x", "y", "lon", "lat"} <= set(t.columns)
    dxf = analisis.convertir(str(pts), "dxf", salida=str(tmp_path / "pts.dxf"))
    assert dxf["elementos"] == 5


# --------------------------------------------------------------------------------------------- coordenadas
def test_coordenadas_gms_y_utm():
    r = analisis.coordenadas(["12°03'45\"S 77°02'30\"W"])
    p = r["puntos"][0]
    assert p["lat"] == pytest.approx(-12.0625, abs=1e-6) and p["lon"] == pytest.approx(-77.0416667, abs=1e-6)
    assert p["crs_xy"] == "EPSG:32718"
    ida = analisis.coordenadas([[p["x"], p["y"]]], de_crs="EPSG:32718")["puntos"][0]
    assert ida["lat"] == pytest.approx(p["lat"], abs=1e-6)
    assert "12°03'45.00\"S" in p["gms"]
    lat_lon = analisis.coordenadas(["-12.0625, -77.0416667"])["puntos"][0]
    assert lat_lon["lon"] == pytest.approx(-77.0416667, abs=1e-6)


# --------------------------------------------------------------------------------------------- estadísticas y gráficos
def test_estadisticas_y_grafico(capas, tmp_path):
    pol, pts = capas
    e = analisis.estadisticas(str(pol), por="UNIDAD")
    assert {g["UNIDAD"]: g["area_pct"] for g in e["por_grupo"]} == {"Qh-al": 50.0, "Ki-at": 50.0}
    g = analisis.grafico(str(pol), tipo="barras_h", por="UNIDAD", y="area_ha", salida=str(tmp_path / "areas.png"))
    assert (tmp_path / "areas.png").stat().st_size > 5000 and g["tipo"] == "barras_h"
    h = analisis.grafico(str(pts), tipo="histograma", x="Cu_ppm", salida=str(tmp_path / "hist.png"))
    assert h["guardado"].endswith(".png")


# --------------------------------------------------------------------------------------------- raster
def test_terreno_plano_conocido(dem_plano, tmp_path):
    r = raster.terreno(str(dem_plano), ["pendiente", "orientacion", "sombreado", "rugosidad"], carpeta=str(tmp_path))
    assert r["pendiente"]["mediana"] == pytest.approx(math.degrees(math.atan(0.1)), abs=0.01)
    assert r["orientacion"]["mediana"] == pytest.approx(270, abs=0.5)
    with rasterio.open(r["archivos"]["sombreado"]) as s:
        assert s.dtypes[0] == "uint8"


def test_reclasificar_y_estadisticas(dem_plano, capas, tmp_path):
    r = raster.reclasificar(str(dem_plano), limites=[100, 120, 140, 160], salida=str(tmp_path / "cl.tif"))
    assert len(r["clases"]) == 3 and sum(c["porcentaje"] for c in r["clases"]) == pytest.approx(100, abs=0.1)
    assert sum(c["area_ha"] for c in r["clases"]) == pytest.approx(60 * 50 * 100 / 1e4, rel=1e-6)
    n = raster.reclasificar(str(dem_plano), metodo="naturales", clases=4, salida=str(tmp_path / "nat.tif"))
    assert len(n["clases"]) == 4
    zonas = gpd.GeoDataFrame(
        {"z": ["oeste", "este"]}, geometry=[box(300000, 8600000, 300300, 8600500), box(300300, 8600000, 300600, 8600500)], crs=UTM
    )
    zp = tmp_path / "zonas.gpkg"
    zonas.to_file(zp, driver="GPKG")
    e = raster.estadisticas(str(dem_plano), zonas=str(zp), campo="z", salida=str(tmp_path / "ze.gpkg"))
    t = gpd.read_file(e["guardado"]).set_index("z")
    assert t.loc["este", "r_media"] > t.loc["oeste", "r_media"]


def test_indices_y_recorte(tmp_path):
    perfil = dict(driver="GTiff", height=20, width=20, count=1, dtype="float32", crs=UTM, transform=from_origin(300000, 8600200, 10, 10))
    rojo, nir = tmp_path / "red.tif", tmp_path / "nir.tif"
    with rasterio.open(rojo, "w", **perfil) as w:
        w.write(np.full((20, 20), 1000, "float32"), 1)
    with rasterio.open(nir, "w", **perfil) as w:
        w.write(np.full((20, 20), 3000, "float32"), 1)
    r = raster.indice("ndvi", bandas={"red": str(rojo), "nir": str(nir)}, salida=str(tmp_path / "ndvi.tif"))
    assert r["estadisticas"]["media"] == pytest.approx(0.5)
    with pytest.raises(ValueError):
        raster.indice("arcillas", bandas={"red": str(rojo)})
    c = raster.recortar(str(nir), crs_salida="EPSG:4326", salida=str(tmp_path / "geo.tif"))
    assert c["crs"] == "EPSG:4326"


def test_perfil_con_geologia(dem_plano, capas, tmp_path):
    pol, _ = capas
    r = raster.perfil(
        str(dem_plano),
        puntos=[[300005, 8600250], [300595, 8600250]],
        crs=UTM,
        geologia=str(pol),
        campo_geologia="UNIDAD",
        salida=str(tmp_path / "perfil"),
    )
    assert r["longitud_km"] == pytest.approx(0.59, abs=0.01)
    assert r["desnivel_m"] == pytest.approx(59, abs=2)
    assert r["unidades_cortadas"][0]["unidad"] == "Qh-al"
    assert (tmp_path / "perfil.png").exists() and (tmp_path / "perfil.csv").exists()


# --------------------------------------------------------------------------------------------- asesor
def test_flujos_usan_herramientas_y_fuentes_que_existen():
    nombres = set(server._nombres_herramientas())
    fuentes = {f["id"] for f in web.catalogo()}
    for f in asesor.flujos():
        for paso in f["pasos"]:
            faltan = set(paso["herramientas"]) - nombres
            assert not faltan, f"{f['id']}: herramientas que no existen {faltan}"
        assert set(f.get("fuentes", [])) <= fuentes, f"{f['id']}: fuentes que no existen"
    ideas = asesor.ideas(maximo=100)["ideas"]
    ids = {f["id"] for f in asesor.flujos()}
    assert all(i["flujo"] in ids for i in ideas)


@pytest.mark.parametrize(
    ("objetivo", "esperado"),
    [
        ("quiero un mapa de pendientes de mi zona", "pendientes"),
        ("delimitar la cuenca del río Chillón", "cuenca"),
        ("ver alteración hidrotermal con imágenes", "alteracion_hidrotermal"),
        ("pasar mis puntos del GPS a un mapa", "estaciones_campo"),
        ("susceptibilidad a huaicos", "susceptibilidad"),
        ("mapa geológico de Cañete", "mapa_geologico"),
    ],
)
def test_recomendar_entiende_el_objetivo(objetivo, esperado):
    r = asesor.recomendar(objetivo)
    assert r["encontrado"] and r["planes"][0]["flujo"] == esperado


def test_recomendar_filtra_programa_ideas_y_consejos():
    r = asesor.recomendar("mapa geológico", programa="QGIS")
    assert not any(h.startswith("arcgis_") for p in r["planes"][0]["pasos"] for h in p["herramientas"])
    assert not asesor.recomendar("xyzzy plugh")["encontrado"]
    assert all(i["tema"] == "mineria" for i in asesor.ideas("mineria")["ideas"])
    assert "Jenks" in asesor.consejo("clases")["consejo"]
    assert asesor.consejo()["temas"]
    cap = server.chaski_capacidades()
    assert cap["total_herramientas"] >= 75 and cap["no_hace_aun"]


def test_geocodificar_arma_bbox(monkeypatch):
    class Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return [
                {
                    "display_name": "Cañete, Lima, Perú",
                    "category": "boundary",
                    "type": "administrative",
                    "lat": "-13.08",
                    "lon": "-76.39",
                    "boundingbox": ["-13.3", "-12.9", "-76.6", "-76.2"],
                }
            ]

    class Cliente:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url, params=None):
            assert params["countrycodes"] == "pe"
            return Resp()

    monkeypatch.setattr(web, "_cliente", lambda timeout=30: Cliente())
    r = web.geocodificar("Cañete")
    assert r["lugares"][0]["bbox"] == [-76.6, -13.3, -76.2, -12.9]
    assert r["lugares"][0]["utm_sugerido"] == "EPSG:32718"


# --------------------------------------------------------------------------------------------- sección geológica
def test_buzamiento_aparente_y_rumbo():
    from chaski_gis.seccion import buzamiento_aparente, rumbo_texto

    assert buzamiento_aparente(45, 90, 90) == (pytest.approx(45), 1)  # capa que baja hacia A'
    assert buzamiento_aparente(45, 270, 90) == (pytest.approx(45), -1)  # baja hacia A
    ap, _ = buzamiento_aparente(45, 150, 90)  # 60° oblicua: tan(ap) = tan(45) * cos(60)
    assert ap == pytest.approx(math.degrees(math.atan(0.5)), abs=0.01)
    assert rumbo_texto(45) == "N 45° E" and rumbo_texto(200) == "S 20° O"


def test_seccion_geologica_con_medidas_y_falla(dem_plano, capas, tmp_path):
    from chaski_gis import seccion

    pol, _ = capas
    est = gpd.GeoDataFrame({"buz": [45.0], "dir_buz": [90.0]}, geometry=[Point(300290, 8600260)], crs=UTM)
    ep = tmp_path / "estructuras.gpkg"
    est.to_file(ep, driver="GPKG")
    from shapely.geometry import LineString

    fl = gpd.GeoDataFrame({"nombre": ["Falla Prueba"]}, geometry=[LineString([(300450, 8600000), (300450, 8600500)])], crs=UTM)
    fp = tmp_path / "fallas.gpkg"
    fl.to_file(fp, driver="GPKG")
    # las dos unidades de 'capas' se tocan en x = 301000; la sección cruza ese contacto
    poligono = gpd.GeoDataFrame(
        {"UNIDAD": ["Js-chi", "Ki-at"]}, geometry=[box(300000, 8600000, 300300, 8600500), box(300300, 8600000, 300600, 8600500)], crs=UTM
    )
    gp = tmp_path / "geo2.gpkg"
    poligono.to_file(gp, driver="GPKG")
    r = seccion.seccion(
        str(dem_plano),
        [[300010, 8600250], [300590, 8600250]],
        str(gp),
        "UNIDAD",
        crs=UTM,
        estructuras=str(ep),
        fallas=str(fp),
        salida=str(tmp_path / "sec"),
    )
    assert r["rumbo"] == "N 90° E" and r["contactos"] == 1 and r["medidas_usadas"] == 1
    t = pd.read_csv(r["csv"])
    assert t.loc[0, "buzamiento_aparente"] == pytest.approx(45) and t.loc[0, "baja_hacia"] == "A'"
    assert r["fallas_cortadas"][0]["nombre"] == "Falla Prueba"
    assert (tmp_path / "sec.png").exists() and (tmp_path / "sec.svg").exists()
    sin = seccion.seccion(str(dem_plano), [[300010, 8600250], [300590, 8600250]], str(gp), "UNIDAD", crs=UTM, salida=str(tmp_path / "sec2"))
    assert "aviso" in sin
    con_unidad = seccion.seccion(
        str(dem_plano),
        [[300010, 8600250], [300590, 8600250]],
        str(gp),
        "UNIDAD",
        crs=UTM,
        buzamientos={"Ki-at": [30, 270]},
        salida=str(tmp_path / "sec3"),
    )
    assert pd.read_csv(con_unidad["csv"]).loc[0, "baja_hacia"] == "A"
    assert seccion.familia("KP-to/gd") == "intrusivo" and seccion.familia("Ki-sa") == "K" and seccion.es_cobertura("Qh-al")


def test_seccion_columna_estratigrafica_y_convenciones(dem_plano, tmp_path):
    from shapely.geometry import LineString

    from chaski_gis import seccion

    assert seccion.direccion_grados("NE") == 45 and seccion.direccion_grados("SO") == 225 and seccion.direccion_grados(300) == 300
    assert seccion.trama("Caliza") == "+" and seccion.trama("Arenisca cuarzosa") == ".." and seccion.trama("Granodiorita") == "x"
    campos = ("TIPO", "CINEMATICA")
    assert seccion.tipo_falla({"TIPO": 1101, "CINEMATICA": None}, campos)[0] == "inversa"
    assert seccion.tipo_falla({"TIPO": 1125, "CINEMATICA": "Nx"}, campos)[0] == "normal"
    assert seccion.tipo_pliegue({"TIPO": 1225}, ["TIPO"]) == "Sinclinal"
    # dos unidades en superficie; con la columna, la más antigua (que no aflora) aparece en profundidad
    geo = gpd.GeoDataFrame(
        {"UNIDAD": ["Ki-jo", "Ki-vi"], "COLOR_OFICIAL": ["#9aff6d", "#3dc400"], "LITO1": ["Caliza", "Arenisca"]},
        geometry=[box(300000, 8600000, 300300, 8600500), box(300300, 8600000, 300600, 8600500)],
        crs=UTM,
    )
    gp = tmp_path / "geo.gpkg"
    geo.to_file(gp, driver="GPKG")
    est = gpd.GeoDataFrame({"buz": [20.0], "dir_buz": ["E"]}, geometry=[Point(300290, 8600260)], crs=UTM)
    ep = tmp_path / "est.gpkg"
    est.to_file(ep, driver="GPKG")
    pl = gpd.GeoDataFrame({"TIPO": [1201]}, geometry=[LineString([(300150, 8600000), (300150, 8600500)])], crs=UTM)
    pp = tmp_path / "pl.gpkg"
    pl.to_file(pp, driver="GPKG")
    r = seccion.seccion(
        str(dem_plano),
        [[300010, 8600250], [300590, 8600250]],
        str(gp),
        "UNIDAD",
        crs=UTM,
        estructuras=str(ep),
        pliegues=str(pp),
        columna=["Ki-jo", "Ki-vi", "Ki-mas-antigua"],
        espesores={"Ki-jo": 50, "Ki-vi": 50},
        salida=str(tmp_path / "sec"),
    )
    assert [c["unidad"] for c in r["columna_usada"]] == ["Ki-jo", "Ki-vi"]
    assert r["pliegues_cortados"][0]["tipo"] == "Anticlinal" and r["medidas_usadas"] == 1
    assert (tmp_path / "sec.png").exists()


def test_crear_puntos_con_coordenadas_en_texto(tmp_path):
    """Algunos modelos mandan las coordenadas como texto: antes los puntos quedaban en (7, 8)."""
    import geopandas as gpd

    from chaski_gis.analisis import crear

    r = crear("puntos", ["780500, 9201000", "785200 9206300", [790100, 9209800]], "EPSG:32717", salida=str(tmp_path / "p.gpkg"))
    g = gpd.read_file(tmp_path / "p.gpkg")
    assert r["elementos"] == 3 and g.geometry.x.tolist() == [780500, 785200, 790100]
    assert g.geometry.y.tolist() == [9201000, 9206300, 9209800]
