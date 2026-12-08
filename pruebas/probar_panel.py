"""Prueba del chat dentro de QGIS (sin ventana): proveedor simulado + canal local real + captura del panel.

Uso: <python de QGIS> pruebas/probar_panel.py <carpeta_salida>
     (usa su propio canal en <carpeta_salida>/conexion; el panel no aparece en pantalla)

El modelo simulado pide qgis_capas y qgis_ver_mapa en modo QGIS directo: así se prueba el hilo del agente, el
canal local (las órdenes corren en el hilo principal de QGIS), las imágenes en el chat y el permiso en pantalla."""

import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# canal propio dentro de la carpeta de salida: nunca reescribir el conexion.json del QGIS abierto del usuario
os.environ.setdefault("CHASKI_CONEXION", os.path.join(os.path.abspath(sys.argv[1]), "conexion"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "qgis_plugin"))

from qgis.core import QgsApplication, QgsFeature, QgsGeometry, QgsPointXY, QgsProject, QgsVectorLayer  # noqa: E402
from qgis.gui import QgsMapCanvas  # noqa: E402
from qgis.PyQt.QtCore import QSettings, Qt, QTimer  # noqa: E402
from qgis.PyQt.QtWidgets import QMainWindow  # noqa: E402

app = QgsApplication([], True)
app.initQgis()
salida = sys.argv[1]
os.makedirs(salida, exist_ok=True)
QSettings().setValue("chaski_gis/permitir_python", False)

# ------------------------------------------------------------------------------------- proveedor simulado
RESPUESTAS = [
    {"content": "Reviso tus capas.", "tool_calls": [("t1", "qgis_capas", {})]},
    {"content": None, "tool_calls": [("t2", "qgis_ver_mapa", {"ancho": 500})]},
    {"content": None, "tool_calls": [("t3", "qgis_python", {"codigo": "print(1)"})]},
    {"content": "Listo. Tienes **1 capa**: `puntos` (EPSG:4326).\n\n- revisé la vista del mapa\n- no ejecuté código", "tool_calls": []},
]
recibido = []


class Manejador(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):  # noqa: N802
        recibido.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        r = RESPUESTAS.pop(0)
        msg = {"role": "assistant", "content": r["content"]}
        if r["tool_calls"]:
            msg["tool_calls"] = [
                {"id": i, "type": "function", "function": {"name": n, "arguments": json.dumps(a)}} for i, n, a in r["tool_calls"]
            ]
        uso = {"prompt_tokens": 30000 * len(recibido), "completion_tokens": 400, "total_tokens": 30000 * len(recibido) + 400}
        datos = json.dumps({"choices": [{"message": msg}], "usage": uso}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("x-ratelimit-limit-requests", "30")  # límites como los informa Groq
        self.send_header("x-ratelimit-remaining-requests", str(30 - len(recibido)))
        self.send_header("x-ratelimit-reset-requests", "2s")
        self.send_header("Content-Length", str(len(datos)))
        self.end_headers()
        self.wfile.write(datos)


http = ThreadingHTTPServer(("127.0.0.1", 0), Manejador)
threading.Thread(target=http.serve_forever, daemon=True).start()

# ---------------------------------------------------------------------------------------------- QGIS falso
capa = QgsVectorLayer("Point?crs=EPSG:4326&field=nombre:string", "puntos", "memory")
prov = capa.dataProvider()
for i, (x, y) in enumerate([(-77.0, -12.0), (-76.5, -12.4), (-76.2, -11.8), (-75.9, -12.2)]):
    f = QgsFeature(capa.fields())
    f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(x, y)))
    f.setAttribute("nombre", f"P{i + 1}")
    prov.addFeature(f)
capa.updateExtents()
capa.renderer().symbol().setSize(4)
QgsProject.instance().addMapLayer(capa)
ventana = QMainWindow()
lienzo = QgsMapCanvas()
lienzo.setLayers([capa])
lienzo.setDestinationCrs(capa.crs())
lienzo.resize(600, 400)
lienzo.setExtent(capa.extent().buffered(0.3))
ventana.setCentralWidget(lienzo)


class Iface:
    def mainWindow(self):  # noqa: N802
        return ventana

    def mapCanvas(self):  # noqa: N802
        return lienzo

    def messageBar(self):  # noqa: N802
        class Barra:
            def pushMessage(self, *a, **k):  # noqa: N802
                print("BARRA", a)

        return Barra()


from chaski_gis.panel import PanelChat  # noqa: E402
from chaski_gis.servidor import ServidorChaski  # noqa: E402

from chaski_gis import comandos  # noqa: E402

comandos.iface = Iface()
srv = None


def asegurar():
    global srv
    if srv is None:
        srv = ServidorChaski(comandos.despachar, 9893)
        srv.iniciar()


for k, v in {
    "agente": "api:personalizado",
    "modelo/api:personalizado": "simulado-1",
    "base/personalizado": f"http://127.0.0.1:{http.server_address[1]}/v1/",
    "servidor": "directo",
    "contexto": True,
    "permisos": "cambios",
}.items():
    QSettings().setValue("chaski_gis/chat/" + k, v)

panel = PanelChat(Iface(), asegurar)
panel.resize(430, 900)
try:  # se dibuja de verdad (fuentes reales) pero sin aparecer en la pantalla del usuario
    panel.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
except AttributeError:
    panel.setAttribute(Qt.WA_DontShowOnScreen, True)
panel.show()
fallas = []


def revisar():
    """Se llama cuando aparece el permiso: se niega, y al terminar se revisa todo."""
    from qgis.PyQt.QtWidgets import QPushButton

    botones = [b for b in panel.contenido.findChildren(QPushButton) if b.text() == "No"]
    if not botones:
        QTimer.singleShot(200, revisar)
        return
    panel.grab().save(os.path.join(salida, "panel_permiso.png"))
    botones[0].click()
    QTimer.singleShot(200, esperar_fin)


def esperar_fin():
    if panel.motor is None or panel.motor.ocupado:
        QTimer.singleShot(200, esperar_fin)
        return
    QTimer.singleShot(400, terminar)


def terminar():
    panel.grab().save(os.path.join(salida, "panel_chat.png"))
    nombres = [t["function"]["name"] for t in recibido[0]["tools"]]
    if not ("qgis_capas" in nombres and len(nombres) == 24):
        fallas.append(f"herramientas enviadas: {len(nombres)}")
    if "puntos" not in recibido[0]["messages"][-1]["content"]:
        fallas.append("el contexto del proyecto no llegó al modelo")
    tools = [m for m in recibido[1]["messages"] if m["role"] == "tool"]
    if not tools or "puntos" not in tools[0]["content"]:
        fallas.append("qgis_capas no devolvió la capa")
    if not any(isinstance(m.get("content"), list) for m in recibido[2]["messages"]):
        fallas.append("la imagen del mapa no llegó al modelo")
    ultimo = [m for m in recibido[3]["messages"] if m["role"] == "tool"][-1]
    if "no autorizó" not in ultimo["content"]:
        fallas.append("el permiso negado no se respetó")
    if "Listo en" not in panel.lbl_estado.text():
        fallas.append("estado final: " + panel.lbl_estado.text())
    m = panel.medidor
    if m.contexto != 120400 or m.limites.get("solicitudes", {}).get("restan") != 26 or panel.anillo.libre is None:
        fallas.append(f"indicador de uso: contexto={m.contexto} limites={m.limites} libre={panel.anillo.libre}")
    from chaski_gis.panel import TarjetaUso

    tarjeta = TarjetaUso(panel, panel.t, m)
    tarjeta.adjustSize()
    tarjeta.grab().save(os.path.join(salida, "panel_uso.png"))
    tarjeta.close()
    try:
        from chaski_gis.panel import DialogoAjustes

        d = DialogoAjustes(panel)
        d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen if hasattr(Qt, "WidgetAttribute") else Qt.WA_DontShowOnScreen, True)
        d.show()
        d.grab().save(os.path.join(salida, "ajustes_agentes.png"))
        d.findChild(type(d.l_prov)).setCurrentRow(len(d.claves) + 6)
        d.grab().save(os.path.join(salida, "ajustes_agente_cli.png"))
        from qgis.PyQt.QtWidgets import QTabWidget

        tabs = d.findChild(QTabWidget)
        for i, nombre in ((1, "servidor"), (2, "comportamiento"), (3, "otros")):
            tabs.setCurrentIndex(i)
            d.grab().save(os.path.join(salida, f"ajustes_{nombre}.png"))
        d.reject()
    except Exception as e:  # noqa: BLE001
        fallas.append(f"ajustes: {type(e).__name__}: {e}")
    print("FALLAS:", fallas or "ninguna", flush=True)
    QSettings().remove("chaski_gis")  # la prueba no deja ajustes guardados
    panel.cerrar_todo()
    if srv:
        srv.detener()
    http.shutdown()
    app.exit(1 if fallas else 0)


def empezar():
    panel.grab().save(os.path.join(salida, "panel_bienvenida.png"))
    panel.entrada.setPlainText("¿Qué capas tengo?")
    panel.enviar()
    QTimer.singleShot(300, revisar)


QTimer.singleShot(500, empezar)
QTimer.singleShot(120000, lambda: (print("TIEMPO AGOTADO"), app.exit(2)))
codigo = (app.exec if hasattr(app, "exec") else app.exec_)()
sys.exit(codigo)
