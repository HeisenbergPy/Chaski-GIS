"""Prueba por el protocolo MCP real (stdio), como lo usa Claude: arranca el servidor, lista y llama herramientas."""

import asyncio
import json
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def _conversar(tmp_path):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-c", "from chaski_gis.server import main; main()"],
        env={"CHASKI_CONEXION": str(tmp_path / "conexion"), "CHASKI_DESCARGAS": str(tmp_path / "descargas"), "PATH": ""},
    )
    async with stdio_client(params) as (leer, escribir), ClientSession(leer, escribir) as s:
        info = await s.initialize()
        herramientas = (await s.list_tools()).tools
        estado = await s.call_tool("chaski_estado", {})
        fuentes = await s.call_tool("web_buscar_fuentes", {"tema": "geologia"})
        error = await s.call_tool("datos_leer", {"ruta": str(tmp_path / "no_existe.shp")})
        guia = await s.read_resource("chaski://guia")
        receta = await s.get_prompt("unir_tablas", {"capa": "distritos.shp", "tabla": "censo.xlsx"})
        return info, herramientas, estado, fuentes, error, guia, receta


def test_conversacion_mcp(tmp_path):
    info, herramientas, estado, fuentes, error, guia, receta = asyncio.run(_conversar(tmp_path))
    assert info.serverInfo.name == "Chaski GIS by AndeanX"
    assert len(herramientas) >= 54
    assert not estado.isError and json.loads(estado.content[0].text)["credito"] == "Chaski GIS by AndeanX"
    assert json.loads(fuentes.content[0].text)["fuentes"][0]["id"] == "geocatmin"
    assert error.isError  # un archivo que no existe vuelve como error legible, sin tumbar el servidor
    assert "EPSG:32717" in guia.contents[0].text
    assert "datos_comparar_claves" in receta.messages[0].content.text
