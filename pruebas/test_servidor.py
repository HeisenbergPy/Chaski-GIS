"""El servidor MCP: herramientas registradas, descripciones y respuestas sin programas abiertos."""
import asyncio

from chaski_gis import server

GRUPOS = ("chaski_", "estilo_", "datos_", "web_", "qgis_", "arcgis_")


def _herramientas():
    return asyncio.run(server.mcp.list_tools())


def test_herramientas_registradas():
    hs = _herramientas()
    nombres = [h.name for h in hs]
    assert len(nombres) == len(set(nombres)) and len(nombres) >= 50
    assert all(n.startswith(GRUPOS) for n in nombres)
    for h in hs:
        assert h.description and len(h.description) > 25, f"{h.name} necesita una descripción útil"


def test_arcgis_acepta_programa():
    for h in _herramientas():
        if h.name.startswith("arcgis_"):
            assert "programa" in h.inputSchema["properties"], h.name


def test_estado_sin_qgis(monkeypatch):
    monkeypatch.setattr("chaski_gis.puentes.conexion_qgis", lambda: None)
    r = server.chaski_estado()
    assert "no conectado" in r["qgis"] and r["credito"] == "Chaski GIS by AndeanX"
    assert set(r["arcgis"]) == {"pro", "arcmap"}
