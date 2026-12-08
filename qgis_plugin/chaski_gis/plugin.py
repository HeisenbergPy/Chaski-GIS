# Chaski GIS by AndeanX. Copyright (C) 2026 Team AndeanX. GPLv2+.
"""Botón y menú del complemento.

El botón de la barra abre el chat de Chaski GIS al costado del mapa. El canal local (para que el chat, Claude Desktop,
Claude Code u otro agente trabajen en este QGIS) se abre solo al usar el chat, o desde el menú."""

import os

from qgis.core import Qgis
from qgis.PyQt.QtCore import QSettings, Qt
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
        self.panel = None
        self.acciones = []

    # ----------------------------------------------------------------------------------------------- interfaz
    def initGui(self):  # noqa: N802
        icono = QIcon(os.path.join(os.path.dirname(__file__), "icono.png"))
        self.chat = QAction(icono, "Chaski GIS: chat", self.iface.mainWindow())
        self.chat.setCheckable(True)
        self.chat.setToolTip("Abre el chat de Chaski GIS: pídele a la IA que trabaje en este QGIS")
        self.chat.toggled.connect(self._mostrar_chat)
        self.iface.addToolBarIcon(self.chat)
        self.iface.addPluginToMenu("Chaski GIS", self.chat)

        self.boton = QAction("Conectar con agentes externos (Claude Desktop, Claude Code, Codex...)", self.iface.mainWindow())
        self.boton.setCheckable(True)
        self.boton.toggled.connect(self._alternar)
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
        self.acciones = [self.chat, self.boton, self.auto, self.py, self.acerca]
        if self.auto.isChecked():
            self.boton.setChecked(True)
        if _bool(QSettings().value(CLAVE + "chat_abierto", False)):
            self.chat.setChecked(True)

    def unload(self):
        if self.panel is not None:
            try:
                self.panel.cerrar_todo()
            except Exception:  # noqa: BLE001
                pass
            self.iface.removeDockWidget(self.panel)
            self.panel.deleteLater()
            self.panel = None
        self._detener()
        for a in self.acciones:
            self.iface.removePluginMenu("Chaski GIS", a)
        self.iface.removeToolBarIcon(self.chat)

    # --------------------------------------------------------------------------------------------------- chat
    def _mostrar_chat(self, visible):
        QSettings().setValue(CLAVE + "chat_abierto", bool(visible))
        if visible and self.panel is None:
            try:
                from .panel import PanelChat

                self.panel = PanelChat(self.iface, self.asegurar_conexion)
            except Exception as e:  # noqa: BLE001
                self.chat.blockSignals(True)
                self.chat.setChecked(False)
                self.chat.blockSignals(False)
                self._aviso(f"No se pudo abrir el chat: {e}", _nivel("Critical"))
                return
            try:
                derecha = Qt.DockWidgetArea.RightDockWidgetArea
            except AttributeError:
                derecha = Qt.RightDockWidgetArea
            self.iface.addDockWidget(derecha, self.panel)
            self.panel.visibilityChanged.connect(self._chat_visible)
        if self.panel is not None:
            self.panel.setVisible(visible)
            if visible:
                self.panel.raise_()
                self.panel.entrada.setFocus()

    def _chat_visible(self, visible):
        if self.chat.isChecked() != visible and not self.iface.mainWindow().isMinimized():
            self.chat.blockSignals(True)
            self.chat.setChecked(visible)
            self.chat.blockSignals(False)
            QSettings().setValue(CLAVE + "chat_abierto", bool(visible))

    def asegurar_conexion(self):
        """El chat necesita el canal local abierto: lo abre si está cerrado (sin tocar el ajuste de inicio)."""
        if self.servidor is None:
            self.boton.setChecked(True)
        if self.servidor is None:
            raise RuntimeError("no se pudo abrir el canal local (mira el mensaje en la barra de QGIS)")

    # ------------------------------------------------------------------------------------------------ acciones
    def _alternar(self, activo):
        if activo:
            try:
                puerto = int(QSettings().value(CLAVE + "puerto", 9878))
                self.servidor = ServidorChaski(comandos.despachar, puerto)
                self.servidor.iniciar()
                self._aviso(f"Conectado: los agentes de IA ya pueden trabajar en este QGIS (puerto {puerto})", _nivel("Success"))
            except Exception as e:  # noqa: BLE001
                self.servidor = None
                self.boton.blockSignals(True)
                self.boton.setChecked(False)
                self.boton.blockSignals(False)
                self._aviso(f"No se pudo conectar: {e}", _nivel("Critical"))
        else:
            self._detener()
            self._aviso("Desconectado", _nivel("Info"))

    def _detener(self):
        if self.servidor:
            self.servidor.detener()
            self.servidor = None

    def _permitir_python(self, v):
        if v:
            r = QMessageBox.question(
                self.iface.mainWindow(),
                "Chaski GIS",
                "Esto permite que el asistente ejecute código Python dentro de QGIS.\n"
                "Actívalo solo si confías en lo que le pides. ¿Activar?",
            )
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
        QMessageBox.information(
            self.iface.mainWindow(),
            "Chaski GIS by AndeanX",
            f"Chaski GIS {comandos.VERSION}\nby AndeanX\n\n"
            "El chaski era el mensajero del Tawantinsuyu: llevaba la información de un lugar a otro.\n"
            "Trae un chat con IA dentro de QGIS (Gemini, Groq, OpenRouter, GitHub Models, Mistral, Ollama, LM Studio,\n"
            "Claude, OpenAI, Claude Code, Codex y Gemini CLI) y conecta QGIS con el servidor MCP de Chaski GIS.\n\n"
            f"Conexión local (solo esta PC): {CARPETA / 'conexion.json'}\n"
            "Licencia GPLv2+. Copyright 2026 Team AndeanX.",
        )

    def _aviso(self, texto, nivel):
        self.iface.messageBar().pushMessage("Chaski GIS", texto, level=nivel, duration=6)
