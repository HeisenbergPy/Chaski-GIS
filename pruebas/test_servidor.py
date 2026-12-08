"""El servidor MCP: herramientas registradas, descripciones y respuestas sin programas abiertos."""

import asyncio

import pytest

from chaski_gis import server

GRUPOS = ("chaski_", "estilo_", "datos_", "raster_", "web_", "qgis_", "arcgis_")


def _herramientas():
    return asyncio.run(server.mcp.list_tools())


def test_herramientas_registradas():
    hs = _herramientas()
    nombres = [h.name for h in hs]
    assert len(nombres) == len(set(nombres)) and len(nombres) >= 50
    assert all(n.startswith(GRUPOS) for n in nombres)
    for h in hs:
        assert h.description and len(h.description) > 25, f"{h.name} necesita una descripción útil"


# herramientas que solo existen en ArcGIS Pro (trabajan sobre un .aprx): no eligen programa
SOLO_PRO = {"arcgis_crear_proyecto", "arcgis_estilo", "arcgis_etiquetas", "arcgis_organizar", "arcgis_crear_layout"}


def test_arcgis_acepta_programa():
    for h in _herramientas():
        if h.name.startswith("arcgis_") and h.name not in SOLO_PRO:
            assert "programa" in h.inputSchema["properties"], h.name


def test_solo_pro_registradas():
    nombres = {h.name for h in _herramientas()}
    assert SOLO_PRO <= nombres
    assert "qgis_abrir_layout" in nombres


def test_estado_sin_qgis(monkeypatch):
    monkeypatch.setattr("chaski_gis.puentes.conexion_qgis", lambda: None)
    r = server.chaski_estado()
    assert "no conectado" in r["qgis"] and r["credito"] == "Chaski GIS by AndeanX"
    assert set(r["arcgis"]) == {"pro", "arcmap"}


def test_anotaciones_y_titulos():
    hs = {h.name: h for h in _herramientas()}
    for h in hs.values():
        assert h.title and h.annotations is not None, h.name
    assert hs["datos_leer"].annotations.readOnlyHint is True
    assert hs["datos_unir"].annotations.destructiveHint is False  # crea archivos nuevos, no pisa
    assert hs["qgis_python"].annotations.destructiveHint is True
    assert hs["web_dem"].annotations.openWorldHint is True


def test_recetas_y_recursos():
    prompts = {p.name for p in asyncio.run(server.mcp.list_prompts())}
    assert {"mapa_de_mi_zona", "unir_tablas", "datos_de_mi_zona"} <= prompts
    recursos = {str(r.uri) for r in asyncio.run(server.mcp.list_resources())}
    assert {"chaski://fuentes", "chaski://guia"} <= recursos
    texto = server.receta_mapa("Cajamarca")
    assert "Cajamarca" in texto and "web_buscar_fuentes" in texto


def test_carpetas_permitidas(tmp_path, monkeypatch):
    import pytest

    permitida = tmp_path / "proyecto"
    permitida.mkdir()
    (permitida / "a.csv").write_text("x,y\n1,2\n", encoding="utf-8")
    monkeypatch.setenv("CHASKI_CARPETAS", str(permitida))
    monkeypatch.setenv("CHASKI_DESCARGAS", str(tmp_path / "descargas"))
    assert server.datos_leer(ruta=str(permitida / "a.csv"))["filas"] == 1
    with pytest.raises(PermissionError, match="fuera de las carpetas permitidas"):
        server.datos_leer(ruta=str(tmp_path / "otra" / "b.csv"))
    with pytest.raises(PermissionError):
        server.datos_explorar(carpeta=str(permitida / ".." / ".."))  # no se escapa con ".."


def test_cli_version(capsys, monkeypatch):
    monkeypatch.setattr("sys.argv", ["chaski-gis", "--version"])
    server.main()
    assert "Chaski GIS by AndeanX" in capsys.readouterr().out


def test_plantilla_por_nombre_del_perfil(tmp_path, monkeypatch):
    from chaski_gis import server

    (tmp_path / "sub").mkdir()
    q = tmp_path / "sub" / "Mi_A4.qpt"
    q.write_text("<Layout/>", encoding="utf-8")
    monkeypatch.setenv("CHASKI_PERFIL", str(tmp_path))
    assert server._plantilla("mi_a4", ".qpt") == str(q)
    assert server._plantilla(str(q), ".qpt") == str(q)
    assert server._plantilla(None, ".qpt") is None
    with pytest.raises(FileNotFoundError):
        server._plantilla("otra", ".qpt")


# ------------------------------------------------------------------------------------------ ahorro de tokens
def test_esquemas_compactos():
    """Sin títulos automáticos ni 'anyOf' con null: cada cliente relee esta lista en cada mensaje."""
    import json

    for h in _herramientas():
        texto = json.dumps(h.inputSchema)
        assert '"title"' not in texto, h.name
        assert '{"type": "null"}' not in texto, h.name
        assert '"default": null' not in texto, h.name


def test_opcional_sigue_aceptando_null():
    r = asyncio.run(server.mcp.call_tool("datos_coordenadas", {"puntos": [[-78.5, -7.15]], "a_crs": None}))
    texto = r[0].text if isinstance(r, list) else r[0][0].text
    assert "\n" not in texto and '"lat":-7.15' in texto  # JSON en una línea


def test_vista_previa_ligera(tmp_path):
    from PIL import Image as PIL

    png = tmp_path / "grande.png"
    PIL.new("RGBA", (2400, 1600), (120, 60, 200, 255)).save(png)
    img = server._imagen_ligera(str(png))
    assert img._format == "jpeg"
    with PIL.open(__import__("io").BytesIO(img.data)) as im:
        assert max(im.size) == 1200
    with PIL.open(__import__("io").BytesIO(server._imagen_ligera(str(png), nitida=True).data)) as im:
        assert max(im.size) == 1600
