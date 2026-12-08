"""Capturas de la ventana de chat para ArcGIS sin ArcGIS ni red: proveedor simulado, herramientas falsas y Edge sin
ventana (--headless). Sirve para revisar el diseño.

Uso: python pruebas/probar_ventana_arcgis.py <carpeta_salida>
     (usa su propio canal en <carpeta_salida>/conexion: no toca los ajustes ni la ventana del usuario)"""

import base64
import importlib.util
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SALIDA = Path(sys.argv[1]).resolve()
SALIDA.mkdir(parents=True, exist_ok=True)
os.environ["CHASKI_CONEXION"] = str(SALIDA / "conexion")
RAIZ = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("chaski_ventana", RAIZ / "arcgis" / "chaski_chat" / "app.py")
V = importlib.util.module_from_spec(spec)
spec.loader.exec_module(V)

COPIA = SALIDA / "Mapa_Estaciones_chaski.aprx"
COPIA.write_text("x")
PDF = SALIDA / "Mapa_Estaciones_chaski.pdf"
PDF.write_text("x")
PNG = (RAIZ / "recursos" / "canete-qgis-pro.jpg").read_bytes() if (RAIZ / "recursos" / "canete-qgis-pro.jpg").is_file() else b""

APRX = {"aprx": "D:/MASTERGIS/Mapa_Estaciones.aprx"}
RESPUESTAS = [
    {"content": "Reviso tu proyecto y aplico la simbología.", "tool_calls": [("t1", "arcgis_proyecto", APRX)]},
    {"content": None, "tool_calls": [("t2", "arcgis_estilo", {"capa": "Geología 50k", "tipo": "valores_unicos", "campo": "UNIDAD"})]},
    {"content": None, "tool_calls": [("t3", "arcgis_exportar_layout", {"layout": "Mapa de estaciones", "formato": "pdf", "dpi": 300})]},
    {
        "content": "Listo. Coloreé **Geología 50k** por unidad y exporté el layout:\n\n"
        "- copia del proyecto: `Mapa_Estaciones_chaski.aprx`\n- PDF a 300 dpi: `Mapa_Estaciones_chaski.pdf`\n\n"
        "Abre la copia con el botón **Abrir** para verla en ArcGIS Pro.",
        "tool_calls": [],
    },
]


class Proveedor(BaseHTTPRequestHandler):
    n = 0

    def log_message(self, *a):
        pass

    def do_POST(self):  # noqa: N802
        self.rfile.read(int(self.headers["Content-Length"]))
        r = RESPUESTAS.pop(0)
        Proveedor.n += 1
        msg = {"role": "assistant", "content": r["content"]}
        if r["tool_calls"]:
            msg["tool_calls"] = [
                {"id": i, "type": "function", "function": {"name": n, "arguments": json.dumps(a)}} for i, n, a in r["tool_calls"]
            ]
        uso = {"prompt_tokens": 60000 * Proveedor.n, "completion_tokens": 500}
        datos = json.dumps({"choices": [{"message": msg}], "usage": uso}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(datos)))
        self.send_header("x-ratelimit-limit-requests", "30")
        self.send_header("x-ratelimit-remaining-requests", str(30 - 3 * Proveedor.n))
        self.end_headers()
        self.wfile.write(datos)


class Fuente:
    completo = True
    instrucciones = ""
    nombre = "falsa"

    def iniciar(self, avisar=None):
        pass

    def lista(self):
        def h(n, ro=True):
            return {"name": n, "description": n, "annotations": {"readOnlyHint": ro}, "inputSchema": {"type": "object", "properties": {}}}

        return [h("arcgis_proyecto"), h("arcgis_estilo", False), h("arcgis_exportar_layout", False), h("chaski_estado")]

    def llamar(self, nombre, argumentos, timeout=1800):
        time.sleep(0.3)
        if nombre == "arcgis_estilo":
            return {"content": [{"type": "text", "text": json.dumps({"capa": "Geología 50k", "copia_guardada": str(COPIA)})}]}
        if nombre == "arcgis_exportar_layout":
            c = [{"type": "text", "text": json.dumps({"exportado": str(PDF)})}]
            if PNG:
                c.append({"type": "image", "data": base64.b64encode(PNG).decode(), "mimeType": "image/jpeg"})
            return {"content": c}
        datos = {"mapas": ["Detalle playa Jahuay", "Estaciones"], "layouts": ["Mapa de estaciones"]}
        return {"content": [{"type": "text", "text": json.dumps(datos)}]}

    def cerrar(self):
        pass


def captura(url, nombre, alto=900):
    nav = V.buscar_navegador()
    destino = SALIDA / nombre
    subprocess.run(
        [nav, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--user-data-dir={SALIDA / 'nav'}", f"--window-size=480,{alto}",
         "--virtual-time-budget=4000", f"--screenshot={destino}", url],
        timeout=90, capture_output=True,
    )  # fmt: skip
    return destino.is_file()


prov = ThreadingHTTPServer(("127.0.0.1", 0), Proveedor)
threading.Thread(target=prov.serve_forever, daemon=True).start()
carpeta = SALIDA / "conexion" / "arcgis"
carpeta.mkdir(parents=True, exist_ok=True)
(carpeta / "ajustes.json").write_text(
    json.dumps(
        {
            "agente": "api:personalizado",
            "modelo/api:personalizado": "simulado-1",
            "base/personalizado": f"http://127.0.0.1:{prov.server_address[1]}/v1/",
        }
    ),
    encoding="utf-8",
)
ctx = {
    "programa": "pro",
    "proyecto": r"D:\MASTERGIS\Mapa_Estaciones_Canete_Chincha.aprx",
    "mapa": "Detalle playa Jahuay",
    "crs": "WGS_1984_UTM_Zone_18S (EPSG:32718)",
    "capas": [{"nombre": f"Capa {i}", "tipo": "vector", "fuente": ""} for i in range(22)],
    "layouts": ["Mapa de estaciones"],
    "hora": time.time(),
}
(carpeta / "contexto.json").write_text(json.dumps(ctx), encoding="utf-8")
app = V.App(fuente=Fuente())
srv = V.crear_servidor(app, 0)
threading.Thread(target=srv.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{srv.server_address[1]}/?t={srv.token}"
fallas = []
if not captura(url + "&captura=1", "ventana_bienvenida.png"):
    fallas.append("sin captura de bienvenida")
app.enviar("Colorea la geología por unidad y exporta mi layout en PDF a 300 dpi")
for _ in range(100):
    if not app.ocupado:
        break
    time.sleep(0.2)
tipos = [e["tipo"] for e in app.historia]
for t in ("usuario", "herramienta", "resultado", "texto", "fin"):
    if t not in tipos:
        fallas.append(f"falta el evento {t}")
if not any(e.get("rutas") for e in app.historia if e["tipo"] == "resultado"):
    fallas.append("los archivos no se detectaron")
if not captura(url + "&captura=1", "ventana_chat.png", 1400):
    fallas.append("sin captura del chat")
print("FALLAS:", fallas or "ninguna", flush=True)
srv.shutdown()
prov.shutdown()
sys.exit(1 if fallas else 0)
