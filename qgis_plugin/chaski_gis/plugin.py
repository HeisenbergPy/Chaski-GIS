# Chaski GIS by AndeanX. Copyright (C) 2026 Team AndeanX. GPLv2+.
"""Botón y menú del complemento: conectar o desconectar, conectar al abrir QGIS y permitir código Python."""
import os

from qgis.core import Qgis
from qgis.PyQt.QtCore import QSettings
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction, QMessageBox

from . import comandos
from .servidor import CARPETA, ServidorChaski

CLAVE = "chaski_gis/"


def _nivel(n):
    """Qgis.MessageLevel.Success en QGIS 4; Qgis.Success en QGIS 3."""
    try:
        return getattr(Qgis.MessageLevel, n)
    except AttributeError:
        return getattr(Qgis, n)


def _bool(v):
    return v is True or str(v).lower() == "true"


class ChaskiPlugin:
    def __init__(self, iface):
        self.iface = iface
        comandos.iface = iface
        self.servidor = None
        self.acciones = []

    # ----------------------------------------------------------------------------------------------- interfaz
    def initGui(self):  # noqa: N802
        icono = QIcon(os.path.join(os.path.dirname(__file__), "icono.png"))
        self.boton = QAction(icono, "Chaski GIS: conectar con Claude", self.iface.mainWindow())
        self.boton.setCheckable(True)
        self.boton.toggled.connect(self._alternar)
        self.iface.addToolBarIcon(self.boton)
        self.iface.addPluginToMenu("Chaski GIS", self.boton)

        self.auto = QAction("Conectar al abrir QGIS", self.iface.mainWindow())
        self.auto.setCheckable(True)
        self.auto.setChecked(_bool(QSettings().value(CLAVE + "auto", False)))
        self.auto.toggled.connect(lambda v: QSettings().setValue(CLAVE + "auto", bool(v)))

        self.py = QAction("Permitir código Python (avanzado)", self.iface.mainWindow())
        self.py.setCheckable(True)
        self.py.setChecked(_bool(QSettings().value(CLAVE + "permitir_python", False)))
        self.py.toggled.connect(self._permitir_python)

        self.acerca = QAction("Acerca de Chaski GIS", self.iface.mainWindow())
        self.acerca.triggered.connect(self._acerca)
        for a in (self.auto, self.py, self.acerca):
            self.iface.addPluginToMenu("Chaski GIS", a)
        self.acciones = [self.boton, self.auto, self.py, self.acerca]
        if self.auto.isChecked():
            self.boton.setChecked(True)

    def unload(self):
        self._detener()
        for a in self.acciones:
            self.iface.removePluginMenu("Chaski GIS", a)
        self.iface.removeToolBarIcon(self.boton)

    # ------------------------------------------------------------------------------------------------ acciones
    def _alternar(self, activo):
        if activo:
            try:
                puerto = int(QSettings().value(CLAVE + "puerto", 9878))
                self.servidor = ServidorChaski(comandos.despachar, puerto)
                self.servidor.iniciar()
                self._aviso(f"Conectado: Claude ya puede trabajar en este QGIS (puerto {puerto})", _nivel("Success"))
                self.boton.setText("Chaski GIS: desconectar")
            except Exception as e:  # noqa: BLE001
                self.servidor = None
                self.boton.blockSignals(True)
                self.boton.setChecked(False)
                self.boton.blockSignals(False)
                self._aviso(f"No se pudo conectar: {e}", _nivel("Critical"))
        else:
            self._detener()
            self._aviso("Desconectado", _nivel("Info"))
            self.boton.setText("Chaski GIS: conectar con Claude")

    def _detener(self):
        if self.servidor:
            self.servidor.detener()
            self.servidor = None

    def _permitir_python(self, v):
        if v:
            r = QMessageBox.question(self.iface.mainWindow(), "Chaski GIS",
                                     "Esto permite que el asistente ejecute código Python dentro de QGIS.\n"
                                     "Actívalo solo si confías en lo que le pides. ¿Activar?")
            try:
                si = QMessageBox.StandardButton.Yes
            except AttributeError:
                si = QMessageBox.Yes
            if r != si:
                self.py.blockSignals(True)
                self.py.setChecked(False)
                self.py.blockSignals(False)
                return
        QSettings().setValue(CLAVE + "permitir_python", bool(v))

    def _acerca(self):
        QMessageBox.information(self.iface.mainWindow(), "Chaski GIS by AndeanX",
                                f"Chaski GIS {comandos.VERSION}\nby AndeanX\n\n"
                                "El chaski era el mensajero del Tawantinsuyu: llevaba la información de un lugar a otro.\n"
                                "Este complemento conecta QGIS con el asistente a través del servidor MCP de Chaski GIS.\n\n"
                                f"Conexión local (solo esta PC): {CARPETA / 'conexion.json'}\n"
                                "Licencia GPLv2+. Copyright 2026 Team AndeanX.")

    def _aviso(self, texto, nivel):
        self.iface.messageBar().pushMessage("Chaski GIS", texto, level=nivel, duration=6)
