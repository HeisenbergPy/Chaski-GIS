"""Ventana de chat para ArcGIS (arcgis/chaski_chat/app.py) sin ArcGIS: proveedor simulado y herramientas falsas.

Se prueba el servidor local de verdad (HTTP, clave, eventos SSE), el contexto del proyecto, los archivos con botón
Abrir, el indicador de uso y que los ajustes de QGIS se reutilizan."""

import importlib.util
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
APP = RAIZ / "arcgis" / "chaski_chat" / "app.py"


@pytest.fixture(scope="module")
def V(tmp_path_factory):
    antes = os.environ.get("CHASKI_CONEXION")
    os.environ["CHASKI_CONEXION"] = str(tmp_path_factory.mktemp("conexion"))  # nada toca la carpeta real del usuario
    try:
        spec = importlib.util.spec_from_file_location("chaski_ventana", APP)
        m = importlib.util.module_from_spec(spec)
        sys.modules["chaski_ventana"] = m
        spec.loader.exec_module(m)
    finally:
        if antes is None:
            os.environ.pop("CHASKI_CONEXION", None)
        else:
            os.environ["CHASKI_CONEXION"] = antes
    return m


# ------------------------------------------------------------------------------------------ piezas falsas
class Fuente:
    completo = True
    instrucciones = ""
    nombre = "falsa"

    def __init__(self, archivo):
        self.archivo = archivo
        self.llamadas = []

    def iniciar(self, avisar=None):
        pass

    def lista(self):
        return [
            {"name": "arcgis_proyecto", "description": "Contenido de un .aprx", "annotations": {"readOnlyHint": True},
             "inputSchema": {"type": "object", "properties": {"aprx": {"type": "string"}}}},
            {"name": "chaski_estado", "description": "Estado", "annotations": {"readOnlyHint": True},
             "inputSchema": {"type": "object", "properties": {}}},
            {"name": "web_osm", "description": "OSM", "inputSchema": {"type": "object", "properties": {}}},
        ]  # fmt: skip

    def llamar(self, nombre, argumentos, timeout=1800):
        self.llamadas.append((nombre, argumentos))
        texto = json.dumps({"mapas": ["Mapa"], "copia_guardada": str(self.archivo)})
        return {"content": [{"type": "text", "text": texto}], "isError": False}

    def cerrar(self):
        pass


def _proveedor(respuestas, recibido):
    class Manejador(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):  # noqa: N802
            recibido.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            msg = respuestas.pop(0)
            datos = json.dumps({"choices": [{"message": msg}], "usage": {"prompt_tokens": 9000, "completion_tokens": 120}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(datos)))
            self.end_headers()
            self.wfile.write(datos)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Manejador)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def _pedir(url, token=None, datos=None, host=None):
    req = urllib.request.Request(url, data=None if datos is None else json.dumps(datos).encode(), method="GET" if datos is None else "POST")
    if token:
        req.add_header("X-Chaski", token)
    if host:
        req.add_header("Host", host)
    req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode("utf-8"))


# --------------------------------------------------------------------------------------------- pruebas
def test_contexto_y_rutas(V, tmp_path):
    ctx = {"programa": "pro", "proyecto": r"D:\mapas\cajamarca.aprx", "mapa": "Mapa", "crs": "WGS 1984 UTM Zone 17S (EPSG:32717)",
           "capas": [{"nombre": "Fallas", "tipo": "vector", "fuente": r"D:\datos\fallas.shp"}], "layouts": ["A3"]}  # fmt: skip
    nota = V.nota_contexto(ctx)
    assert "ArcGIS Pro" in nota and "programa='pro'" in nota and r"D:\datos\fallas.shp" in nota and "A3" in nota
    assert "guarde" in V.nota_contexto({"programa": "arcmap"})
    f = tmp_path / "mapa_chaski.aprx"
    f.write_text("x")
    texto = json.dumps({"copia_guardada": str(f), "otra": r"C:\\no\\existe.pdf"})
    assert V.rutas_en(texto) == [str(f)]


def test_ajustes_de_qgis(V, tmp_path):
    ini = tmp_path / "QGIS4.ini"
    ini.write_text(
        "[otra]\nchat\\agente=nada\n[chaski_gis]\nchat\\agente=cli:claude_code\nchat\\clave\\gemini=abc123\n"
        "chat\\modelo\\api%3Agemini=gemini-3.5-flash-lite\nchat\\modelos\\api%3Agemini=@Invalid()\npermitir_python=true\n",
        encoding="utf-8",
    )
    d = V.ajustes_de_qgis(ini)
    assert d["agente"] == "cli:claude_code" and d["clave/gemini"] == "abc123" and d["modelo/api:gemini"] == "gemini-3.5-flash-lite"
    assert "modelos/api:gemini" not in d and "permitir_python" not in d


def test_ventana_de_punta_a_punta(V, tmp_path):
    copia = tmp_path / "cajamarca_chaski.aprx"
    copia.write_text("x")
    recibido = []
    llamada = {"id": "t1", "type": "function", "function": {"name": "arcgis_proyecto", "arguments": json.dumps({"aprx": "D:/x.aprx"})}}
    respuestas = [
        {"role": "assistant", "content": "Reviso tu proyecto.", "tool_calls": [llamada]},
        {"role": "assistant", "content": "Listo: tu proyecto tiene **1 mapa**."},
    ]
    prov = _proveedor(respuestas, recibido)
    (tmp_path / "ajustes.json").write_text(
        json.dumps(
            {
                "agente": "api:personalizado",
                "modelo/api:personalizado": "simulado",
                "base/personalizado": f"http://127.0.0.1:{prov.server_address[1]}/v1/",
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "contexto.json").write_text(
        json.dumps({"programa": "pro", "proyecto": r"D:\mapas\cajamarca.aprx", "mapa": "Mapa", "capas": []}), encoding="utf-8"
    )
    fuente = Fuente(copia)
    app = V.App(ajustes=V.Ajustes(tmp_path / "ajustes.json"), fuente=fuente, ruta_contexto=tmp_path / "contexto.json")
    srv = V.crear_servidor(app, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        # sin clave o con otro Host no se entra
        with pytest.raises(urllib.error.HTTPError):
            _pedir(base + "/api/estado")
        with pytest.raises(urllib.error.HTTPError):
            _pedir(base + "/api/estado", srv.token, host="evil.example:80")
        e = _pedir(base + "/api/estado", srv.token)
        assert e["programa"] == "pro" and e["proyecto_nombre"] == "cajamarca" and e["agente"] == "api:personalizado"
        assert e["ejemplos"] and e["opciones"][0]["items"]

        eventos, listo = [], threading.Event()

        def escuchar():
            req = urllib.request.Request(base + f"/api/eventos?t={srv.token}")
            with urllib.request.urlopen(req, timeout=30) as r:
                for linea in r:
                    if linea.startswith(b"data: "):
                        ev = json.loads(linea[6:])
                        eventos.append(ev)
                        if ev["tipo"] == "fin":
                            listo.set()
                            return

        threading.Thread(target=escuchar, daemon=True).start()
        time.sleep(0.3)
        assert _pedir(base + "/api/enviar", srv.token, {"texto": "¿Qué tiene mi proyecto?"})["ok"]
        assert listo.wait(20), [e["tipo"] for e in eventos]
        tipos = [e["tipo"] for e in eventos]
        for t in ("usuario", "herramienta", "resultado", "texto", "uso", "fin"):
            assert t in tipos, tipos
        res = next(e for e in eventos if e["tipo"] == "resultado")
        assert res["rutas"] == [str(copia)]
        uso = [e for e in eventos if e["tipo"] == "uso"][-1]
        assert uso["libre"] is not None and uso["filas"][0]["titulo"] == "Memoria del chat"
        # el modelo recibió las reglas de ArcGIS, el contexto del proyecto y solo los grupos arcgis y chaski
        sistema = recibido[0]["messages"][0]["content"]
        assert "ArcGIS Pro y ArcMap" in sistema
        assert r"D:\mapas\cajamarca.aprx" in recibido[0]["messages"][-1]["content"]
        nombres = {t["function"]["name"] for t in recibido[0]["tools"]}
        assert {"arcgis_proyecto", "chaski_estado", "chaski_activar_herramientas"} <= nombres and "web_osm" not in nombres
        assert fuente.llamadas == [("arcgis_proyecto", {"aprx": "D:/x.aprx"})]
        # solo se abren archivos que salieron en el chat
        assert not _pedir(base + "/api/abrir", srv.token, {"ruta": r"C:\Windows\notepad.exe"})["ok"]
        # chat nuevo: la conversación se vacía
        _pedir(base + "/api/nuevo", srv.token, {})
        assert app.historia == [] and app.motor.historial == []
    finally:
        srv.shutdown()
        prov.shutdown()
