"""Reglas de seguridad: nunca sobrescribir y descomprimir sin sorpresas."""

import zipfile

import pytest

from chaski_gis.seguridad import extension_permitida, extraer_zip, ruta_libre


def test_ruta_libre_no_pisa(tmp_path):
    f = tmp_path / "dem.tif"
    assert ruta_libre(f) == f
    f.write_bytes(b"x")
    assert ruta_libre(f).name == "dem_1.tif"
    (tmp_path / "dem_1.tif").write_bytes(b"x")
    assert ruta_libre(f).name == "dem_2.tif"
    assert ruta_libre(f, sobrescribir=True) == f


def test_ruta_libre_shapefile_con_companeros(tmp_path):
    (tmp_path / "rios.dbf").write_bytes(b"x")  # basta un archivo compañero para considerarlo ocupado
    assert ruta_libre(tmp_path / "rios.shp").name == "rios_1.shp"


def test_ruta_libre_crea_carpeta(tmp_path):
    destino = ruta_libre(tmp_path / "nueva" / "sub" / "capa.gpkg")
    assert destino.parent.is_dir()


@pytest.mark.parametrize(
    "nombre,ok",
    [
        ("geologia.zip", True),
        ("dem.TIF", True),
        ("datos.geojson", True),
        ("tabla.xlsx", True),
        ("virus.exe", False),
        ("script.py", False),
        ("mapa.tif.exe", False),
        ("sin_extension", False),
        ("x.js", False),
    ],
)
def test_extension_permitida(nombre, ok):
    assert extension_permitida(nombre) is ok


def test_extraer_zip_bloquea_rutas_y_programas(tmp_path):
    z = tmp_path / "paquete.zip"
    with zipfile.ZipFile(z, "w") as w:
        w.writestr("capa.shp", b"shp")
        w.writestr("sub/tabla.csv", b"a,b")
        w.writestr("../fuera.csv", b"no")
        w.writestr("../destino2/vecina.csv", b"no")  # carpeta hermana con el mismo prefijo
        w.writestr("instalar.exe", b"MZ")
    destino = tmp_path / "destino"
    r = extraer_zip(z, destino)
    assert (destino / "capa.shp").exists() and (destino / "sub" / "tabla.csv").exists()
    assert not (tmp_path / "fuera.csv").exists() and not (tmp_path / "destino2").exists()
    assert not (destino / "instalar.exe").exists()
    assert "se saltaron 3" in r[-1]


def test_extraer_zip_no_pisa(tmp_path):
    z = tmp_path / "p.zip"
    with zipfile.ZipFile(z, "w") as w:
        w.writestr("a.csv", b"nuevo")
    destino = tmp_path / "d"
    destino.mkdir()
    (destino / "a.csv").write_bytes(b"original")
    extraer_zip(z, destino)
    assert (destino / "a.csv").read_bytes() == b"original"


def test_extraer_zip_tope(tmp_path):
    z = tmp_path / "grande.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as w:
        w.writestr("ceros.csv", b"0" * 3_000_000)
    with pytest.raises(RuntimeError, match="límite"):
        extraer_zip(z, tmp_path / "d", max_mb=1)
