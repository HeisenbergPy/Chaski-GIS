"""Arnés de prueba: levanta QGIS sin ventana con el canal de Chaski GIS para probar las órdenes de verdad.

Uso: <python de QGIS> pruebas/qgis_arnes.py <puerto>   (CHASKI_CONEXION apunta a una carpeta de prueba)
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "qgis_plugin"))

from qgis.core import QgsApplication  # noqa: E402
from qgis.PyQt.QtCore import QTimer  # noqa: E402

app = QgsApplication([], False)
app.initQgis()
sys.path.append(os.path.join(QgsApplication.prefixPath(), "python", "plugins"))
from processing.core.Processing import Processing  # noqa: E402

Processing.initialize()

from chaski_gis.servidor import ServidorChaski  # noqa: E402

from chaski_gis import comandos  # noqa: E402


def salir():
    QTimer.singleShot(200, app.quit)
    return "adios"


comandos.ORDENES["salir"] = salir
srv = ServidorChaski(comandos.despachar, int(sys.argv[1]))
srv.iniciar()
print("LISTO", flush=True)
QTimer.singleShot(15 * 60 * 1000, app.quit)
(app.exec if hasattr(app, "exec") else app.exec_)()
srv.detener()
app.exitQgis()
