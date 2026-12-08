"""Pruebas del chat de QGIS sin QGIS: proveedores simulados (OpenAI y Anthropic) contra el servidor MCP real.

El paquete chat del complemento no depende de Qt ni de QGIS, así que se carga aparte con otro nombre
(el complemento también se llama chaski_gis y chocaría con el paquete del servidor)."""

import importlib.util
import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
CHAT = RAIZ / "qgis_plugin" / "chaski_gis" / "chat"


def _cargar_chat():
    if "chat_qgis" in sys.modules:
        return sys.modules["chat_qgis"]
    spec = importlib.util.spec_from_file_location("chat_qgis", CHAT / "__init__.py", submodule_search_locations=[str(CHAT)])
    m = importlib.util.module_from_spec(spec)
    sys.modules["chat_qgis"] = m
    spec.loader.exec_module(m)
    for sub in ("entorno", "cliente_mcp", "herramientas", "proveedores", "agente", "agentes_cli"):
        importlib.import_module(f"chat_qgis.{sub}")
    return m


chat = _cargar_chat()
H = sys.modules["chat_qgis.herramientas"]
P = sys.modules["chat_qgis.proveedores"]
A = sys.modules["chat_qgis.agente"]
CLI = sys.modules["chat_qgis.agentes_cli"]


# ------------------------------------------------------------------------------------------ servidor simulado
class Simulado:
    """Servidor HTTP que responde con una lista de respuestas en orden y guarda lo que recibió."""

    def __init__(self, respuestas):
        self.respuestas = list(respuestas)
        self.recibido = []
        sim = self

        class Manejador(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _responder(self, codigo, cuerpo, cabeceras=None):
                datos = json.dumps(cuerpo).encode()
                self.send_response(codigo)
                self.send_header("Content-Type", "application/json")
                for k, v in (cabeceras or {}).items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(datos)))
                self.end_headers()
                self.wfile.write(datos)

            def do_GET(self):  # noqa: N802
                sim.recibido.append({"ruta": self.path, "cabeceras": {k.lower(): v for k, v in self.headers.items()}})
                self._responder(200, {"data": [{"id": "modelo-a"}, {"id": "models/modelo-b"}, {"id": "text-embedding-x"}]})

            def do_POST(self):  # noqa: N802
                cuerpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                sim.recibido.append({"ruta": self.path, "cabeceras": {k.lower(): v for k, v in self.headers.items()}, "cuerpo": cuerpo})
                codigo, r, cab = sim.respuestas.pop(0)
                self._responder(codigo, r, cab)

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Manejador)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.http.server_address[1]}/v1/"

    def cerrar(self):
        self.http.shutdown()


def _openai(texto="", llamadas=None):
    msg = {"role": "assistant", "content": texto or None}
    if llamadas:
        msg["tool_calls"] = [
            {"id": f"c{i}", "type": "function", "function": {"name": n, "arguments": json.dumps(a)}} for i, (n, a) in enumerate(llamadas)
        ]
    return 200, {"choices": [{"message": msg, "finish_reason": "tool_calls" if llamadas else "stop"}], "usage": {"total_tokens": 10}}, {}


@pytest.fixture(scope="module")
def servidor_mcp(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("srv")
    env = {"CHASKI_CONEXION": str(tmp / "conexion"), "CHASKI_DESCARGAS": str(tmp / "descargas")}
    f = H.ServidorMCP([sys.executable, "-c", "from chaski_gis.server import main; main()"], env)
    f.iniciar()
    yield f
    f.cerrar()


def _agente(prov, base, fuente, **kw):
    eventos = []
    a = A.Agente(prov, "modelo-a", fuente, lambda t, d: eventos.append((t, d)), clave="clave-de-prueba", base=base, contexto=False, **kw)
    return a, eventos


# --------------------------------------------------------------------------------------------------- pruebas
def test_esquema_limpio_para_proveedores_estrictos():
    esq = {
        "type": "object",
        "title": "x",
        "additionalProperties": False,
        "$defs": {"Punto": {"type": "object", "properties": {"x": {"type": "number"}}}},
        "properties": {
            "ruta": {"anyOf": [{"type": "string"}, {"type": "null"}], "default": None, "title": "Ruta"},
            "zoom": {"type": "integer", "default": 3},
            "punto": {"$ref": "#/$defs/Punto"},
            "lista": {"type": ["array", "null"], "items": {"type": "string"}},
        },
        "required": ["ruta"],
    }
    r = H.limpiar_esquema(esq)
    texto = json.dumps(r)
    assert "$ref" not in texto and "anyOf" not in texto and "title" not in texto and "additionalProperties" not in texto
    assert r["properties"]["ruta"]["type"] == "string"
    assert "por defecto: 3" in r["properties"]["zoom"]["description"]
    assert r["properties"]["punto"]["properties"]["x"]["type"] == "number"
    assert r["properties"]["lista"]["type"] == "array"


def test_servidor_real_y_herramientas(servidor_mcp):
    nombres = {h["name"] for h in servidor_mcp.lista()}
    assert {"chaski_estado", "qgis_cargar", "web_dem", "raster_terreno", "datos_leer", "arcgis_herramienta"} <= nombres
    r = H.normalizar(servidor_mcp.llamar("chaski_estado", {}))
    assert not r["error"] and "Chaski GIS by AndeanX" in r["texto"]


def test_agente_openai_modo_ligero_y_activar_grupos(servidor_mcp):
    sim = Simulado(
        [
            _openai("Reviso el estado.", [("chaski_estado", {})]),
            _openai("", [(H.META, {"grupos": ["web"]})]),
            _openai("Listo: versión al día y herramientas web activas."),
        ]
    )
    try:
        a, eventos = _agente(P.PROVEEDORES["groq"], sim.base, servidor_mcp)
        a.enviar("¿qué versión tengo?")
    finally:
        sim.cerrar()
    primera = sim.recibido[0]["cuerpo"]
    nombres = [t["function"]["name"] for t in primera["tools"]]
    assert all(n.split("_")[0] in ("qgis", "chaski") for n in nombres if n != H.META) and H.META in nombres
    assert sim.recibido[0]["cabeceras"]["authorization"] == "Bearer clave-de-prueba"
    assert primera["messages"][0]["role"] == "system" and "Chaski GIS" in primera["messages"][0]["content"]
    # el resultado de la herramienta volvió al modelo con su id
    segunda = sim.recibido[1]["cuerpo"]["messages"]
    assert any(m["role"] == "tool" and m["tool_call_id"] == "c0" and "AndeanX" in m["content"] for m in segunda)
    # después de activar «web», la tercera vuelta ya lleva esas herramientas
    tercera = [t["function"]["name"] for t in sim.recibido[2]["cuerpo"]["tools"]]
    assert "web_dem" in tercera
    tipos = [t for t, _ in eventos]
    assert tipos.count("texto") == 2 and "herramienta" in tipos and tipos[-1] == "fin" and "error" not in tipos


def test_agente_anthropic_formato_nativo(servidor_mcp):
    bloques = [{"type": "text", "text": "Consulto."}, {"type": "tool_use", "id": "toolu_1", "name": "chaski_estado", "input": {}}]
    sim = Simulado(
        [
            (200, {"content": bloques, "stop_reason": "tool_use", "usage": {"input_tokens": 5, "output_tokens": 3}}, {}),
            (200, {"content": [{"type": "text", "text": "Versión 0.3."}], "stop_reason": "end_turn", "usage": {}}, {}),
        ]
    )
    try:
        a, eventos = _agente(P.PROVEEDORES["anthropic"], sim.base, servidor_mcp, modo="completo")
        a.modelo = "claude-opus-5-5"
        a.enviar("versión")
    finally:
        sim.cerrar()
    r1 = sim.recibido[0]
    assert r1["ruta"].endswith("/messages") and r1["cabeceras"]["x-api-key"] == "clave-de-prueba"
    assert r1["cabeceras"]["anthropic-version"] == "2026-10-21"
    assert "temperature" not in r1["cuerpo"] and r1["cuerpo"]["fallbacks"] == "default"
    assert all("input_schema" in t for t in r1["cuerpo"]["tools"]) and len(r1["cuerpo"]["tools"]) > 60
    mensajes = sim.recibido[1]["cuerpo"]["messages"]
    assert mensajes[1]["content"] == bloques  # el turno del asistente vuelve tal cual (con sus bloques)
    resultado = mensajes[2]["content"][0]
    assert resultado["type"] == "tool_result" and resultado["tool_use_id"] == "toolu_1"
    assert [d["texto"] for t, d in eventos if t == "texto"] == ["Consulto.", "Versión 0.3."]


def test_reintento_en_limite_y_error_legible():
    sim = Simulado(
        [
            (429, {"error": {"message": "rate limit"}}, {"Retry-After": "0"}),
            _openai("hola"),
            (401, {"error": {"message": "invalid api key"}}, {}),
        ]
    )
    prov = P.PROVEEDORES["openrouter"]
    avisos = []
    try:
        r = P.completar(prov, "k", "m", "", [{"role": "user", "content": "hola"}], [], base=sim.base, avisar=avisos.append)
        assert r["content"] == "hola" and avisos and "reintento" in avisos[0]
        with pytest.raises(P.ErrorProveedor) as e:
            P.completar(prov, "k", "m", "", [{"role": "user", "content": "hola"}], [], base=sim.base)
        assert e.value.codigo == 401 and "clave" in str(e.value)
    finally:
        sim.cerrar()


def test_permiso_antes_de_herramientas_delicadas(servidor_mcp):
    sim = Simulado([_openai("", [("qgis_python", {"codigo": "print(1)"})]), _openai("Entendido, no lo ejecuto.")])
    preguntas = []
    try:
        a, eventos = _agente(P.PROVEEDORES["groq"], sim.base, servidor_mcp, aprobar=lambda n, ar: preguntas.append(n) or "no")
        a.enviar("ejecuta código")
    finally:
        sim.cerrar()
    assert preguntas == ["qgis_python"]
    devuelto = [m for m in sim.recibido[1]["cuerpo"]["messages"] if m["role"] == "tool"][0]
    assert "no autorizó" in devuelto["content"]
    assert "herramienta" not in [t for t, _ in eventos]  # no se ejecutó


def test_argumentos_rotos_y_herramienta_inexistente(servidor_mcp):
    sim = Simulado(
        [
            (
                200,
                {
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": None,
                                "tool_calls": [
                                    {"id": "x1", "type": "function", "function": {"name": "chaski_estado", "arguments": "{malo"}},
                                    {"id": "x2", "type": "function", "function": {"name": "qgis_volar", "arguments": "{}"}},
                                ],
                            }
                        }
                    ]
                },
                {},
            ),
            _openai("Corrijo."),
        ]
    )
    try:
        a, eventos = _agente(P.PROVEEDORES["groq"], sim.base, servidor_mcp)
        a.enviar("x")
    finally:
        sim.cerrar()
    tools = {m["tool_call_id"]: m["content"] for m in sim.recibido[1]["cuerpo"]["messages"] if m["role"] == "tool"}
    assert "JSON inválidos" in tools["x1"] and "no existe" in tools["x2"]
    assert "error" not in [t for t, _ in eventos]


def test_modelo_sin_vision_sigue_sin_imagenes():
    class Fuente(H.Fuente):
        completo = True

        def lista(self):
            return [{"name": "qgis_ver_mapa", "description": "ver", "inputSchema": {"type": "object", "properties": {}}}]

        def llamar(self, nombre, argumentos, timeout=1800):
            return {"content": [{"type": "image", "data": "iVBORw0KGgo=", "mimeType": "image/png"}]}

    sim = Simulado(
        [
            _openai("", [("qgis_ver_mapa", {})]),
            (400, {"error": {"message": "image_url is not supported by this model"}}, {}),
            _openai("Sin imagen, pero listo."),
        ]
    )
    try:
        a, eventos = _agente(P.PROVEEDORES["groq"], sim.base, Fuente())
        a.enviar("mira el mapa")
    finally:
        sim.cerrar()
    assert any(isinstance(m.get("content"), list) for m in sim.recibido[1]["cuerpo"]["messages"])
    assert not any(isinstance(m.get("content"), list) for m in sim.recibido[2]["cuerpo"]["messages"])
    assert "aviso" in [t for t, _ in eventos] and "error" not in [t for t, _ in eventos]


def test_modelo_retirado_cambia_solo_a_otro_disponible():
    """Si el modelo elegido ya no existe (404), el agente sigue con otro del proveedor y avisa (pasó con Gemini 2.5)."""

    class Fuente(H.Fuente):
        def lista(self):
            return []

    sim = Simulado([(404, {"error": {"message": "This model is no longer available to new users"}}, {}), _openai("Listo.")])
    prov = P.Proveedor("prueba", "Prueba", "openai", sim.base, "si", "", modelos=["modelo-a", "modelo-nuevo"])
    try:
        a, eventos = _agente(prov, sim.base, Fuente())
        a.enviar("hola")
    finally:
        sim.cerrar()
    assert sim.recibido[0]["cuerpo"]["model"] == "modelo-a" and sim.recibido[-1]["cuerpo"]["model"] == "modelo-nuevo"
    assert ("modelo", {"modelo": "modelo-nuevo"}) in eventos and "error" not in [t for t, _ in eventos]
    assert any(t == "texto" and d["texto"] == "Listo." for t, d in eventos)


def test_listar_modelos_filtra_y_limpia():
    sim = Simulado([])
    try:
        ids = P.listar_modelos(P.PROVEEDORES["personalizado"], "", sim.base)
    finally:
        sim.cerrar()
    assert "modelo-a" in ids and "modelo-b" in ids and not any("embed" in i for i in ids)


def test_local_sin_servidor_da_mensaje_claro():
    with pytest.raises(P.ErrorProveedor) as e:
        P.completar(P.PROVEEDORES["ollama"], "", "qwen3", "", [{"role": "user", "content": "x"}], [], base="http://localhost:9/v1/")
    assert "Ollama" in str(e.value)


def test_catalogo_qgis_directo_al_dia():
    r = subprocess.run([sys.executable, str(RAIZ / "scripts" / "catalogo_qgis.py"), "--revisar"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr + r.stdout
    d = H.QGISDirecto()
    assert len(d.lista()) == 24 and all(h["name"].startswith("qgis_") for h in d.lista())
    r = H.normalizar(d.llamar("web_dem", {}))  # fuera del catálogo: error legible, no excepción
    assert r["error"] or "servidor completo" in r["texto"]


def test_codex_lee_eventos(tmp_path):
    eventos = []
    a = CLI.AgenteCLI("codex", "codex", {"comando": ["chaski-gis"], "env": {}}, lambda t, d: eventos.append((t, d)))
    a._errores = set()
    for linea in (
        {"type": "thread.started", "thread_id": "hilo-1"},
        {"type": "item.started", "item": {"id": "i1", "type": "mcp_tool_call", "tool": "chaski_estado", "arguments": {}}},
        {
            "type": "item.completed",
            "item": {
                "id": "i1",
                "type": "mcp_tool_call",
                "tool": "chaski_estado",
                "result": {"content": [{"type": "text", "text": "ok"}]},
                "status": "completed",
            },
        },
        {"type": "item.completed", "item": {"id": "i2", "type": "agent_message", "text": "Hecho."}},
        {"type": "error", "message": '{"error":{"message":"requires a newer version"}}'},
        {"type": "turn.failed", "error": {"message": '{"error":{"message":"requires a newer version"}}'}},
    ):
        a._leer_codex(linea)
    assert a.sesion == "hilo-1"
    assert ("resultado", "ok") in [(t, d.get("texto")) for t, d in eventos]
    errores = [d["texto"] for t, d in eventos if t == "error"]
    assert len(errores) == 1 and "Actualiza" in errores[0]
    args = a._args_codex()
    assert args[1] == "exec" and args[-1] == "-" and 'sandbox_mode="read-only"' in args
    a.sesion = "hilo-1"
    assert a._args_codex()[2:4] == ["resume", "hilo-1"]


def test_grupos_del_servidor(tmp_path):
    codigo = (
        "import asyncio; from chaski_gis.server import mcp; "
        "print(','.join(sorted({t.name.split('_')[0] for t in asyncio.run(mcp.list_tools())})))"
    )
    env = {**os.environ, "CHASKI_GRUPOS": "qgis", "CHASKI_CONEXION": str(tmp_path)}
    r = subprocess.run([sys.executable, "-c", codigo], capture_output=True, text=True, env=env)
    assert r.stdout.strip() == "chaski,qgis", r.stderr


def test_configurar_clientes_sin_romper_lo_existente(tmp_path, monkeypatch):
    from chaski_gis import clientes

    monkeypatch.setattr(clientes.Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setattr(clientes, "comando", lambda forzar_uvx=False: (["C:/x/chaski-gis.exe"], {"CHASKI_GRUPOS": "qgis"}))
    cursor = tmp_path / ".cursor" / "mcp.json"
    cursor.parent.mkdir()
    cursor.write_text(json.dumps({"mcpServers": {"otro": {"command": "otro"}}}), encoding="utf-8")
    clientes.configurar("cursor")
    d = json.loads(cursor.read_text(encoding="utf-8"))
    assert d["mcpServers"]["otro"] == {"command": "otro"} and d["mcpServers"]["chaski-gis"]["command"] == "C:/x/chaski-gis.exe"
    assert (cursor.parent / "mcp.json.bak-chaski").exists()

    codex = tmp_path / ".codex" / "config.toml"
    codex.parent.mkdir()
    codex.write_text('model = "x"\n\n[mcp_servers.chaski-gis]\ncommand = "viejo"\n\n[otra]\na = 1\n', encoding="utf-8")
    clientes.configurar("codex")
    texto = codex.read_text(encoding="utf-8")
    assert "viejo" not in texto and texto.count("[mcp_servers.chaski-gis]") == 1 and "[otra]" in texto and 'model = "x"' in texto

    dañado = tmp_path / ".gemini" / "settings.json"
    dañado.parent.mkdir()
    dañado.write_text("{ esto no es json", encoding="utf-8")
    with pytest.raises(RuntimeError):
        clientes.configurar("gemini")
    assert dañado.read_text(encoding="utf-8") == "{ esto no es json"  # no se tocó


# ------------------------------------------------------------------------------------------ uso de tokens
U = sys.modules["chat_qgis.uso"]


def test_ventanas_y_formato():
    assert U.ventana("gemini-3.5-flash-lite") == (1_048_576, False)
    assert U.ventana("claude-haiku-5-5")[0] == 1_000_000
    assert U.ventana("llama-3.3-70b-versatile")[0] == 131_072
    assert U.ventana("modelo-raro")[0] == U.POR_DEFECTO
    U.registrar("modelo-raro", 32768)
    assert U.ventana("modelo-raro") == (32768, True)
    assert U.abreviar(75596) == "76 k" and U.abreviar(1_000_000) == "1 M" and U.abreviar(2_500_000) == "2,5 M"
    assert U.abreviar(1500) == "1,5 k" and U.abreviar(950) == "950"


def test_limites_de_cabeceras():
    groq = {"x-ratelimit-remaining-requests": "28", "x-ratelimit-limit-requests": "30", "x-ratelimit-reset-requests": "2s",
            "x-ratelimit-remaining-tokens": "5800", "x-ratelimit-limit-tokens": "6000"}  # fmt: skip
    lim = U.limites_de_cabeceras(groq)
    assert lim["solicitudes"] == {"restan": 28, "total": 30, "reinicio": "2s"} and lim["tokens"]["total"] == 6000
    assert U.limites_de_cabeceras({}) == {} and U.limites_de_cabeceras(None) == {}


def test_medidor_y_filas():
    m = U.Medidor()
    assert m.libre() is None and U.filas(m) == []
    m.sumar({"contexto": 100_000, "ventana": 1_000_000, "exacta": True, "entrada": 90_000, "salida": 10_000, "modelo": "x"})
    m.sumar({"planes": {"five_hour": {"usado": 0.03, "reinicio": None}, "seven_day": {"usado": 0.61, "reinicio": None}}})
    assert abs(m.fraccion_contexto() - 0.1) < 1e-9 and m.fraccion_plan() == 0.61
    assert abs(m.libre() - 0.39) < 1e-9  # lo más limitante: la semana del plan
    filas = U.filas(m)
    assert [f["titulo"] for f in filas] == ["Memoria del chat", "Plan · ventana de 5 horas", "Plan · semana"]
    assert "100 k de 1 M" in filas[0]["detalle"] and "aprox" not in filas[0]["detalle"]
    assert "100 k tokens" in U.pie(m)
    m.reiniciar()  # chat nuevo: la memoria se vacía pero el plan sigue
    assert m.fraccion_contexto() is None and m.fraccion_plan() == 0.61
    m.reiniciar(todo=True)
    assert not m.hay_datos()


def test_cuando():
    import time as _t

    ahora = _t.mktime((2026, 12, 8, 10, 0, 0, 0, 0, -1))
    assert U.cuando(ahora + 3600, ahora) == "hoy 11:00"
    assert U.cuando(ahora + 86400, ahora) == "mañana 10:00"
    assert U.cuando("x", ahora) == ""


def test_claude_code_informa_uso_y_plan(tmp_path):
    eventos = []
    ag = CLI.AgenteCLI("claude_code", "claude", {"comando": ["x"]}, lambda t, d: eventos.append((t, d)))
    ag._errores, ag._turno = set(), {"input_tokens": 0, "output_tokens": 0}
    ventanas = {"five_hour": {"utilization": 0.03, "resetsAt": 1796767800}, "seven_day": {"utilization": 0.61, "resetsAt": 1796990400}}
    ag._leer_claude_code({"type": "rate_limit_event", "rate_limit_info": {"status": "allowed", "unifiedWindows": ventanas}})
    ag._leer_claude_code({"type": "assistant", "message": {"model": "claude-haiku-5-5", "content": [],
        "usage": {"input_tokens": 2, "cache_creation_input_tokens": 75596, "cache_read_input_tokens": 0, "output_tokens": 4}}})  # fmt: skip
    ag._leer_claude_code({"type": "result", "session_id": "s", "usage": {"input_tokens": 2, "cache_creation_input_tokens": 75596,
        "output_tokens": 4}, "modelUsage": {"claude-haiku-5-5": {"inputTokens": 2, "contextWindow": 1000000}}})  # fmt: skip
    usos = [d for t, d in eventos if t == "uso"]
    assert usos[0]["planes"]["seven_day"]["usado"] == 0.61
    assert usos[1]["contexto"] == 75602 and usos[1]["ventana"] == 1_000_000
    assert usos[2]["entrada"] == 75598 and usos[2]["exacta"] is True
    m = U.Medidor()
    for d in usos:
        m.sumar(d)
    assert m.entrada == 75598 and m.contexto == 75602 and round(m.libre(), 2) == 0.39


def test_codex_y_gemini_cli_informan_uso():
    for tipo, evento in (
        ("codex", {"type": "turn.completed", "usage": {"input_tokens": 5000, "cached_input_tokens": 3000, "output_tokens": 200}}),
        ("gemini_cli", {"type": "result", "stats": {"input_tokens": 5000, "output_tokens": 200, "total_tokens": 5200}}),
    ):
        eventos = []
        ag = CLI.AgenteCLI(tipo, tipo, {"comando": ["x"]}, lambda t, d, ev=eventos: ev.append((t, d)))
        ag._errores, ag._turno = set(), {"input_tokens": 0, "output_tokens": 0}
        getattr(ag, f"_leer_{tipo}")(evento)
        uso = next(d for t, d in eventos if t == "uso")
        assert uso["entrada"] == 5000 and uso["salida"] == 200 and uso["contexto"] == 5200 and uso["ventana"] > 0
        assert ag._turno == {"input_tokens": 5000, "output_tokens": 200}
