# Chaski GIS by AndeanX. Copyright (C) 2026 Team AndeanX. GPLv2+.
"""Panel de chat de Chaski GIS dentro de QGIS (QGIS 3.28+ y QGIS 4 / Qt6).

El agente corre en un hilo aparte; todo lo que pasa llega aquí como eventos y se pinta en el hilo principal.
Las herramientas de QGIS se ejecutan en el hilo principal a través del canal local del complemento."""

from __future__ import annotations

import base64
import json
import os
import subprocess
import threading
import time

from qgis.PyQt.QtCore import QObject, QSettings, Qt, QTimer, pyqtSignal
from qgis.PyQt.QtGui import QFont, QPixmap, QTextDocument
from qgis.PyQt.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDockWidget,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .chat import entorno as E
from .chat import herramientas as H
from .chat import proveedores as P
from .chat.agente import Agente
from .chat.agentes_cli import AgenteCLI, modelos_codex

CLAVE = "chaski_gis/chat/"
CARPETA = os.path.dirname(__file__)
MORADO = "#701fed"


def _e(clase, ruta):
    """Enums de Qt5 y Qt6: _e(Qt, 'AlignmentFlag.AlignRight')."""
    obj = clase
    try:
        for p in ruta.split("."):
            obj = getattr(obj, p)
        return obj
    except AttributeError:
        return getattr(clase, ruta.split(".")[-1])


def ajuste(nombre, defecto=None):
    v = QSettings().value(CLAVE + nombre, defecto)
    if isinstance(defecto, bool):
        return v is True or str(v).lower() == "true"
    if isinstance(defecto, int) and not isinstance(defecto, bool):
        try:
            return int(v)
        except (TypeError, ValueError):
            return defecto
    return v if v is not None else defecto


def guardar(nombre, valor):
    QSettings().setValue(CLAVE + nombre, valor)


def clave_proveedor(pid):
    return P.clave_de(P.PROVEEDORES[pid], ajuste(f"clave/{pid}", ""))


def md_a_html(texto: str) -> str:
    doc = QTextDocument()
    try:
        doc.setMarkdown(texto)
        cuerpo = doc.toHtml()
    except AttributeError:  # Qt muy antiguo: texto plano
        cuerpo = texto.replace("&", "&amp;").replace("<", "&lt;").replace("\n", "<br>")
    return cuerpo


def es_oscuro(widget) -> bool:
    return widget.palette().color(widget.backgroundRole()).lightness() < 128


# ================================================================================================ opciones
OPCIONES = [
    (
        "Gratis",
        [
            ("api:gemini", "Google Gemini"),
            ("api:groq", "Groq"),
            ("api:openrouter", "OpenRouter (modelos :free)"),
            ("api:github", "GitHub Models"),
            ("api:mistral", "Mistral"),
            ("cli:gemini_cli", "Gemini CLI (cuenta de Google)"),
        ],
    ),
    (
        "En tu PC, sin internet",
        [("api:ollama", "Ollama"), ("api:lmstudio", "LM Studio"), ("api:personalizado", "Otro compatible con OpenAI")],
    ),
    ("Con tu suscripción", [("cli:claude_code", "Claude Code (Claude Pro/Max)"), ("cli:codex", "Codex (ChatGPT)")]),
    ("Pago por uso (API)", [("api:anthropic", "Claude"), ("api:openai", "OpenAI"), ("api:deepseek", "DeepSeek")]),
]


class Emisor(QObject):
    evento = pyqtSignal(str, object)


class Entrada(QPlainTextEdit):
    enviar = pyqtSignal()

    def keyPressEvent(self, ev):  # noqa: N802
        enter = ev.key() in (_e(Qt, "Key.Key_Return"), _e(Qt, "Key.Key_Enter"))
        if enter and not (ev.modifiers() & _e(Qt, "KeyboardModifier.ShiftModifier")):
            self.enviar.emit()
            return
        super().keyPressEvent(ev)


class Imagen(QLabel):
    def __init__(self, pixmap: QPixmap, ancho: int):
        super().__init__()
        self.original = pixmap
        self.setPixmap(pixmap.scaledToWidth(min(ancho, pixmap.width()), _e(Qt, "TransformationMode.SmoothTransformation")))
        self.setCursor(_e(Qt, "CursorShape.PointingHandCursor"))
        self.setToolTip("Clic para ver en grande")

    def mousePressEvent(self, _ev):  # noqa: N802
        d = QDialog(self.window())
        d.setWindowTitle("Chaski GIS: vista")
        lay = QVBoxLayout(d)
        lbl = QLabel()
        pantalla = QApplication.primaryScreen().availableGeometry()
        lbl.setPixmap(
            self.original.scaled(
                int(pantalla.width() * 0.8),
                int(pantalla.height() * 0.8),
                _e(Qt, "AspectRatioMode.KeepAspectRatio"),
                _e(Qt, "TransformationMode.SmoothTransformation"),
            )
        )
        lay.addWidget(lbl)
        d.exec() if hasattr(d, "exec") else d.exec_()


# ================================================================================================== panel
class PanelChat(QDockWidget):
    def __init__(self, iface, asegurar_conexion):
        super().__init__("Chaski GIS")
        self.iface = iface
        self.asegurar_conexion = asegurar_conexion
        self.setObjectName("ChaskiGISChat")
        self.emisor = Emisor()
        self.emisor.evento.connect(self._evento)
        self.motor = None
        self.motor_firma = None
        self.fuente = None
        self.fuente_firma = None
        self.herramientas_ui = {}
        self.ultimo_texto = None
        self.t_inicio = 0.0
        self.reloj = QTimer(self)
        self.reloj.timeout.connect(self._tic)
        self.estado_texto = ""
        self._construir()
        self._cargar_seleccion()

    # ---------------------------------------------------------------------------------------------- interfaz
    def _construir(self):
        raiz = QWidget()
        lay = QVBoxLayout(raiz)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(6)

        cab = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(
            QPixmap(os.path.join(CARPETA, "icono.png")).scaled(
                22, 22, _e(Qt, "AspectRatioMode.KeepAspectRatio"), _e(Qt, "TransformationMode.SmoothTransformation")
            )
        )
        titulo = QLabel("<b>Chaski GIS</b> <span style='color:#8d8996'>by AndeanX</span>")
        cab.addWidget(logo)
        cab.addWidget(titulo)
        cab.addStretch()
        self.lbl_qgis = QLabel()
        self.lbl_qgis.setToolTip("Canal local entre el chat y este QGIS")
        cab.addWidget(self.lbl_qgis)
        self.b_nuevo = self._boton("mActionNewMap.svg", "Nuevo chat", self.nuevo_chat)
        self.b_ajustes = self._boton("mActionOptions.svg", "Ajustes del chat", self.abrir_ajustes)
        cab.addWidget(self.b_nuevo)
        cab.addWidget(self.b_ajustes)
        lay.addLayout(cab)

        sel = QHBoxLayout()
        self.c_agente = QComboBox()
        self.c_agente.setToolTip("Agente o proveedor de IA")
        for grupo, items in OPCIONES:
            self.c_agente.addItem(grupo)
            i = self.c_agente.count() - 1
            m = self.c_agente.model().item(i)
            m.setEnabled(False)
            f = QFont()
            f.setBold(True)
            m.setFont(f)
            for clave, nombre in items:
                self.c_agente.addItem("   " + nombre, clave)
        self.c_modelo = QComboBox()
        self.c_modelo.setEditable(True)
        self.c_modelo.setToolTip("Modelo (puedes escribir otro)")
        self.c_modelo.setSizePolicy(_e(QSizePolicy, "Policy.Expanding"), _e(QSizePolicy, "Policy.Fixed"))
        self.b_modelos = self._boton("mActionRefresh.svg", "Pedir la lista de modelos al proveedor", self.actualizar_modelos)
        sel.addWidget(self.c_agente, 3)
        sel.addWidget(self.c_modelo, 3)
        sel.addWidget(self.b_modelos)
        lay.addLayout(sel)
        self.c_agente.currentIndexChanged.connect(self._agente_cambiado)
        self.c_modelo.currentTextChanged.connect(lambda t: guardar(f"modelo/{self.agente_actual()}", t))

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(_e(QFrame, "Shape.NoFrame"))
        self.contenido = QWidget()
        self.lista = QVBoxLayout(self.contenido)
        self.lista.setContentsMargins(2, 2, 2, 2)
        self.lista.setSpacing(8)
        self.lista.addStretch()
        self.scroll.setWidget(self.contenido)
        lay.addWidget(self.scroll, 1)

        self.lbl_estado = QLabel()
        self.lbl_estado.setStyleSheet("color:#8d8996; font-size:11px;")
        lay.addWidget(self.lbl_estado)

        self.entrada = Entrada()
        self.entrada.setPlaceholderText(
            "Pide algo: «carga el DEM de mi carpeta y haz un mapa de pendientes»  (Enter envía, Shift+Enter salta línea)"
        )
        self.entrada.setMaximumHeight(92)
        self.entrada.enviar.connect(self.enviar)
        lay.addWidget(self.entrada)

        pie = QHBoxLayout()
        self.lbl_pie = QLabel()
        self.lbl_pie.setStyleSheet("color:#8d8996; font-size:11px;")
        self.lbl_pie.setWordWrap(True)
        self.b_enviar = QPushButton("Enviar")
        self.b_enviar.setStyleSheet(
            f"QPushButton{{background:{MORADO};color:white;border:none;padding:5px 14px;border-radius:4px;font-weight:600}}"
            "QPushButton:disabled{background:#b9a6e8}"
        )
        self.b_enviar.clicked.connect(self._boton_enviar)
        pie.addWidget(self.lbl_pie, 1)
        pie.addWidget(self.b_enviar)
        lay.addLayout(pie)
        self.setWidget(raiz)
        self._bienvenida()

    def _boton(self, icono, ayuda, accion):
        from qgis.core import QgsApplication

        b = QToolButton()
        b.setIcon(QgsApplication.getThemeIcon("/" + icono))
        b.setToolTip(ayuda)
        b.setAutoRaise(True)
        b.clicked.connect(accion)
        return b

    def _bienvenida(self):
        ejemplos = [
            "¿Qué capas tengo y en qué sistema de coordenadas están?",
            "Baja el DEM de Copernicus de la cuenca del río Cañete y haz un sombreado",
            "Haz un mapa geológico de mi zona con la leyenda ordenada y expórtalo en PDF A4",
        ]
        enlaces = "<br>".join(f"<a href='ej:{i}' style='color:{MORADO};text-decoration:none'>→ {t}</a>" for i, t in enumerate(ejemplos))
        texto = (
            "<p style='margin:0'><b>Hola.</b> Pídele a Chaski GIS lo que necesites en QGIS: el agente carga datos, aplica "
            "simbología, ejecuta Processing, arma el layout y revisa el resultado.</p>"
            f"<p style='margin:8px 0 0 0'>{enlaces}</p>"
            "<p style='margin:8px 0 0 0;color:#8d8996'>Para empezar gratis: elige <b>Google Gemini</b> y pega tu clave de "
            "Google AI Studio en <a href='ajustes' style='color:#701fed'>Ajustes</a>.</p>"
        )
        self.bienvenida = QLabel(texto)
        self.bienvenida.setWordWrap(True)
        self.bienvenida.setTextFormat(_e(Qt, "TextFormat.RichText"))
        self.bienvenida.linkActivated.connect(self._enlace_bienvenida)
        self.bienvenida.setStyleSheet("padding:8px;")
        self._ejemplos = ejemplos
        self._agregar(self.bienvenida)

    def _enlace_bienvenida(self, enlace):
        if enlace == "ajustes":
            self.abrir_ajustes()
        elif enlace.startswith("ej:"):
            self.entrada.setPlainText(self._ejemplos[int(enlace[3:])])
            self.entrada.setFocus()

    # ------------------------------------------------------------------------------------- selección de agente
    def agente_actual(self) -> str:
        return self.c_agente.currentData() or "api:gemini"

    def _cargar_seleccion(self):
        guardado = ajuste("agente", "")
        if not guardado:
            guardado = "cli:claude_code" if E.buscar_programa("claude") else "api:gemini"
        i = self.c_agente.findData(guardado)
        self.c_agente.setCurrentIndex(i if i >= 0 else self.c_agente.findData("api:gemini"))
        self._agente_cambiado()

    def _agente_cambiado(self, *_):
        a = self.agente_actual()
        guardar("agente", a)
        tipo, ident = a.split(":", 1)
        modelos = E.AGENTES_CLI[ident]["modelos"] if tipo == "cli" else P.PROVEEDORES[ident].modelos
        if a == "cli:codex":
            modelos = modelos_codex()
        extra = [m for m in (ajuste(f"modelos/{a}", "") or "").split("|") if m]
        self.c_modelo.blockSignals(True)
        self.c_modelo.clear()
        if tipo == "cli":
            self.c_modelo.addItem("")  # el modelo por defecto del agente
        for m in dict.fromkeys(modelos + extra):
            self.c_modelo.addItem(m)
        self.c_modelo.setCurrentText(ajuste(f"modelo/{a}", modelos[0] if modelos else ""))
        self.c_modelo.blockSignals(False)
        self.b_modelos.setEnabled(tipo == "api")
        self._actualizar_pie()

    def actualizar_modelos(self):
        a = self.agente_actual()
        tipo, pid = a.split(":", 1)
        if tipo != "api":
            return
        prov = P.PROVEEDORES[pid]
        QApplication.setOverrideCursor(_e(Qt, "CursorShape.WaitCursor"))
        try:
            lista = P.listar_modelos(prov, clave_proveedor(pid), ajuste(f"base/{pid}", None))
        except Exception as e:  # noqa: BLE001
            QApplication.restoreOverrideCursor()
            self._aviso(f"No pude pedir la lista de modelos a {prov.nombre}: {e}", error=True)
            return
        QApplication.restoreOverrideCursor()
        actual = self.c_modelo.currentText()
        guardar(f"modelos/{a}", "|".join(lista[:200]))
        self._agente_cambiado()
        self.c_modelo.setCurrentText(actual if actual in lista or not lista else lista[0])
        self._aviso(f"{prov.nombre}: {len(lista)} modelos con herramientas.")

    def _actualizar_pie(self):
        a = self.agente_actual()
        tipo, ident = a.split(":", 1)
        if tipo == "cli":
            exe = E.buscar_programa(E.AGENTES_CLI[ident]["programa"])
            nota = "78 herramientas (servidor completo)" if exe else f"no encontré «{E.AGENTES_CLI[ident]['programa']}» instalado"
        else:
            prov = P.PROVEEDORES[ident]
            falta = prov.requiere_clave and not clave_proveedor(ident)
            modo = ajuste("modo_herramientas", "ligero")
            fuente = {"directo": "QGIS directo"}.get(ajuste("servidor", "auto"), "servidor Chaski GIS")
            nota = (fuente if fuente == "QGIS directo" else f"{fuente} · modo {modo}") + (" · falta la clave (Ajustes)" if falta else "")
        conectado = E.conexion_qgis() is not None
        self.lbl_qgis.setText(f"<span style='color:{'#2e9e5b' if conectado else '#c0392b'}'>●</span> QGIS")
        self.lbl_pie.setText(nota)

    # ---------------------------------------------------------------------------------------------- mensajes
    def _agregar(self, w, derecha=False):
        if derecha:
            fila = QWidget()
            h = QHBoxLayout(fila)
            h.setContentsMargins(40, 0, 0, 0)
            h.addStretch()
            h.addWidget(w)
            w = fila
        self.lista.insertWidget(self.lista.count() - 1, w)
        QTimer.singleShot(30, lambda: self.scroll.verticalScrollBar().setValue(self.scroll.verticalScrollBar().maximum()))
        return w

    def _burbuja_usuario(self, texto):
        oscuro = es_oscuro(self)
        l = QLabel(texto)
        l.setWordWrap(True)
        l.setTextInteractionFlags(_e(Qt, "TextInteractionFlag.TextSelectableByMouse"))
        fondo = "#3a2d5c" if oscuro else "#efe8fd"
        l.setStyleSheet(f"background:{fondo}; border-radius:8px; padding:7px 10px;")
        self._agregar(l, derecha=True)

    def _burbuja_agente(self, texto):
        l = QLabel()
        l.setWordWrap(True)
        l.setTextFormat(_e(Qt, "TextFormat.RichText"))
        l.setOpenExternalLinks(True)
        l.setTextInteractionFlags(_e(Qt, "TextInteractionFlag.TextBrowserInteraction"))
        l.texto_crudo = texto
        l.setText(md_a_html(texto))
        l.setStyleSheet("padding:2px 4px;")
        self._agregar(l)
        self.ultimo_texto = l
        return l

    def _aviso(self, texto, error=False):
        l = QLabel(texto)
        l.setWordWrap(True)
        l.setTextInteractionFlags(_e(Qt, "TextInteractionFlag.TextSelectableByMouse"))
        color = "#c0392b" if error else "#8d8996"
        borde = f"border-left:3px solid {color}; padding:4px 8px;"
        l.setStyleSheet(f"color:{color if error else ''}; {borde} font-size:12px;")
        self._agregar(l)

    def _fila_herramienta(self, ident, nombre, argumentos):
        caja = QFrame()
        v = QVBoxLayout(caja)
        v.setContentsMargins(4, 0, 0, 0)
        v.setSpacing(2)
        h = QHBoxLayout()
        h.setSpacing(6)
        marca = QLabel("<span style='color:#d89b1d'>●</span>")
        resumen = ", ".join(f"{k}={json.dumps(val, ensure_ascii=False)[:40]}" for k, val in list((argumentos or {}).items())[:3])
        texto = QLabel(
            f"<span style='font-family:Consolas,monospace;font-size:11px'><b>{nombre}</b> "
            f"<span style='color:#8d8996'>{_escapar(resumen)}</span></span>"
        )
        texto.setWordWrap(True)
        mas = QToolButton()
        mas.setText("▸")
        mas.setAutoRaise(True)
        detalle = QPlainTextEdit(json.dumps(argumentos, ensure_ascii=False, indent=1))
        detalle.setReadOnly(True)
        detalle.setMaximumHeight(140)
        detalle.setStyleSheet("font-family:Consolas,monospace;font-size:11px;")
        detalle.hide()
        mas.clicked.connect(lambda: (detalle.setVisible(not detalle.isVisible()), mas.setText("▾" if detalle.isVisible() else "▸")))
        h.addWidget(marca)
        h.addWidget(texto, 1)
        h.addWidget(mas)
        v.addLayout(h)
        v.addWidget(detalle)
        self._agregar(caja)
        self.herramientas_ui[ident] = (marca, detalle, nombre)

    def _resultado(self, d):
        fila = self.herramientas_ui.get(d.get("id"))
        if fila:
            marca, detalle, _nombre = fila
            ok = not d.get("error")
            seg = d.get("segundos") or 0
            marca.setText(f"<span style='color:{'#2e9e5b' if ok else '#c0392b'}'>{'✓' if ok else '✕'}</span>")
            marca.setToolTip(f"{seg:.1f} s" if seg else "")
            detalle.setPlainText(detalle.toPlainText() + "\n\n→ " + (d.get("texto") or "")[:6000])
            if not ok:
                detalle.show()
        for img in d.get("imagenes") or []:
            pm = QPixmap()
            pm.loadFromData(base64.b64decode(img["data"]))
            if not pm.isNull():
                self._agregar(Imagen(pm, max(220, self.scroll.viewport().width() - 30)))

    def _pedir_permiso(self, d):
        caja = QFrame()
        caja.setStyleSheet(f"QFrame{{border:1px solid {MORADO}; border-radius:6px;}} QLabel{{border:none}}")
        v = QVBoxLayout(caja)
        args = json.dumps(d["argumentos"], ensure_ascii=False)
        l = QLabel(
            f"<b>¿Permitir {d['nombre']}?</b><br><span style='font-family:Consolas,monospace;font-size:11px'>{_escapar(args[:400])}</span>"
        )
        l.setWordWrap(True)
        v.addWidget(l)
        h = QHBoxLayout()
        botones = []
        for texto, valor in (("Permitir", "si"), ("Siempre en este chat", "siempre"), ("No", "no")):
            b = QPushButton(texto)
            botones.append(b)

            def decidir(_=False, valor=valor, texto=texto):
                d["respuesta"]["decision"] = valor
                d["respuesta"]["evento"].set()
                for x in botones:
                    x.setEnabled(False)
                l.setText(l.text() + f"<br><i>{texto}</i>")

            b.clicked.connect(decidir)
            h.addWidget(b)
        h.addStretch()
        v.addLayout(h)
        self._agregar(caja)

    # -------------------------------------------------------------------------------------------- conversación
    def _boton_enviar(self):
        if self.motor is not None and getattr(self.motor, "ocupado", False):
            self.motor.cancelar()
            self.b_enviar.setEnabled(False)
            self.lbl_estado.setText("Deteniendo…")
        else:
            self.enviar()

    def enviar(self):
        texto = self.entrada.toPlainText().strip()
        if not texto or (self.motor is not None and getattr(self.motor, "ocupado", False)):
            return
        try:
            self.asegurar_conexion()
        except Exception as e:  # noqa: BLE001
            self._aviso(f"No pude conectar con este QGIS: {e}", error=True)
            return
        try:
            motor = self._preparar_motor()
        except RuntimeError as e:
            self._aviso(str(e), error=True)
            return
        if self.bienvenida is not None:
            self.bienvenida.hide()
        self.entrada.clear()
        self._burbuja_usuario(texto)
        self.b_enviar.setText("Detener")
        self.t_inicio = time.monotonic()
        self.reloj.start(500)
        self.ultimo_texto = None
        threading.Thread(target=self._trabajo, args=(motor, texto), daemon=True).start()

    def _trabajo(self, motor, texto):
        if isinstance(motor, Agente) and isinstance(motor.fuente, H.ServidorMCP):
            try:
                motor.fuente.iniciar(lambda t: self.emisor.evento.emit("estado", {"texto": t}))
            except Exception as e:  # noqa: BLE001
                if ajuste("servidor", "auto") == "auto":
                    motor.fuente = H.QGISDirecto()
                    self.fuente = motor.fuente
                    self.emisor.evento.emit(
                        "aviso",
                        {
                            "texto": f"No pude arrancar el servidor completo ({str(e)[:300]}). "
                            "Sigo en modo QGIS directo (solo herramientas de QGIS). "
                            "Revisa Ajustes → Servidor."
                        },
                    )
                else:
                    self.emisor.evento.emit("error", {"texto": f"No pude arrancar el servidor de Chaski GIS: {e}"})
                    self.emisor.evento.emit("fin", {"uso": {}})
                    return
        motor.enviar(texto)

    def _preparar_motor(self):
        a = self.agente_actual()
        tipo, ident = a.split(":", 1)
        modelo = self.c_modelo.currentText().strip()
        if tipo == "cli":
            exe = E.buscar_programa(E.AGENTES_CLI[ident]["programa"])
            if not exe:
                info = E.AGENTES_CLI[ident]
                raise RuntimeError(f"No encontré {info['nombre']} en esta PC. {info['nota']} Más información: {info['instalar']}")
            servidor = E.comando_servidor(ajuste("comando", ""))
            if not servidor:
                raise RuntimeError(
                    "Los agentes de terminal necesitan el servidor de Chaski GIS: instala uv "
                    "(https://docs.astral.sh/uv) o define el comando en Ajustes → Servidor."
                )
            firma = (a, modelo, exe, tuple(servidor["comando"]))
            if self.motor_firma != firma:
                self.motor = AgenteCLI(ident, exe, servidor, self._emitir, modelo)
                self.motor_firma = firma
            return self.motor
        prov = P.PROVEEDORES[ident]
        if not modelo:
            raise RuntimeError("Elige o escribe un modelo.")
        clave = clave_proveedor(ident)
        if prov.requiere_clave and not clave:
            raise RuntimeError(
                f"Falta la clave de {prov.nombre}. Ábrela en Ajustes (es gratis en {prov.url_clave})."
                if prov.gratis == "si"
                else f"Falta la clave de {prov.nombre} (Ajustes)."
            )
        fuente = self._fuente()
        anterior = self.motor if isinstance(self.motor, Agente) else None
        firma = (
            a,
            modelo,
            ajuste("modo_herramientas", "ligero"),
            ajuste("permisos", "cambios"),
            ajuste("imagenes", True),
            ajuste("contexto", True),
            ajuste("max_pasos", 30),
            ajuste(f"base/{ident}", ""),
            clave,
            id(fuente),
        )
        if self.motor_firma != firma:
            self.motor = Agente(
                prov,
                modelo,
                fuente,
                self._emitir,
                clave=clave,
                base=ajuste(f"base/{ident}", None) or None,
                modo=ajuste("modo_herramientas", "ligero"),
                permisos=ajuste("permisos", "cambios"),
                aprobar=self._aprobar,
                vision=ajuste("imagenes", True),
                contexto=ajuste("contexto", True),
                max_pasos=ajuste("max_pasos", 30),
            )
            if anterior is not None:  # cambiar de modelo no borra la conversación
                self.motor.historial = anterior.historial
                self.motor.activos = anterior.activos
            self.motor_firma = firma
        return self.motor

    def _fuente(self):
        modo = ajuste("servidor", "auto")
        firma = (modo, ajuste("comando", ""))
        if self.fuente is not None and self.fuente_firma == firma:
            return self.fuente
        if self.fuente is not None:
            self.fuente.cerrar()
        if modo == "directo":
            self.fuente = H.QGISDirecto()
        else:
            s = E.comando_servidor(ajuste("comando", "") if modo == "propio" else None)
            self.fuente = H.ServidorMCP(s["comando"], s["env"], s["origen"]) if s else H.QGISDirecto()
            if not s:
                self._aviso(
                    "No encontré el servidor de Chaski GIS ni uv: trabajo en modo QGIS directo (24 herramientas de QGIS). "
                    "Para tener las 78 (web, ráster, datos, ArcGIS), instala uv: https://docs.astral.sh/uv"
                )
        self.fuente_firma = firma
        return self.fuente

    def _emitir(self, tipo, datos):
        self.emisor.evento.emit(tipo, datos)

    def _aprobar(self, nombre, argumentos):
        """Se llama desde el hilo del agente: muestra la pregunta y espera la respuesta del usuario."""
        respuesta = {"evento": threading.Event(), "decision": "no"}
        self.emisor.evento.emit("permiso", {"nombre": nombre, "argumentos": argumentos, "respuesta": respuesta})
        while not respuesta["evento"].wait(0.3):
            if self.motor is None or self.motor.cancelado():
                return "no"
        return respuesta["decision"]

    def _evento(self, tipo, d):
        if tipo == "estado":
            self.estado_texto = d.get("texto", "")
            self._tic()
        elif tipo == "texto":
            self._burbuja_agente(d["texto"])
        elif tipo == "texto_parcial":
            if self.ultimo_texto is None:
                self._burbuja_agente(d["texto"])
            else:
                self.ultimo_texto.texto_crudo += d["texto"]
                self.ultimo_texto.setText(md_a_html(self.ultimo_texto.texto_crudo))
        elif tipo == "herramienta":
            self.ultimo_texto = None
            self._fila_herramienta(d.get("id"), d.get("nombre", ""), d.get("argumentos") or {})
        elif tipo == "resultado":
            self._resultado(d)
        elif tipo == "permiso":
            self._pedir_permiso(d)
        elif tipo == "aviso":
            self._aviso(d["texto"])
        elif tipo == "error":
            self._aviso(d["texto"], error=True)
        elif tipo == "fin":
            self.reloj.stop()
            self.estado_texto = ""
            uso = d.get("uso") or {}
            tokens = uso.get("total_tokens") or (uso.get("input_tokens", 0) + uso.get("output_tokens", 0))
            seg = time.monotonic() - self.t_inicio
            self.lbl_estado.setText(f"Listo en {seg:.0f} s" + (f" · {tokens:,} tokens".replace(",", " ") if tokens else ""))
            self.b_enviar.setText("Enviar")
            self.b_enviar.setEnabled(True)
            self._actualizar_pie()
            try:
                self.iface.mapCanvas().refresh()
            except Exception:  # noqa: BLE001
                pass

    def _tic(self):
        if self.reloj.isActive():
            seg = time.monotonic() - self.t_inicio
            self.lbl_estado.setText(f"{self.estado_texto or 'Trabajando…'}  {seg:.0f} s")

    def nuevo_chat(self):
        if self.motor is not None:
            if getattr(self.motor, "ocupado", False):
                self.motor.cancelar()
            self.motor.reiniciar()
        while self.lista.count() > 1:
            w = self.lista.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.herramientas_ui.clear()
        self.bienvenida = None
        self._bienvenida()
        self.lbl_estado.clear()

    def abrir_ajustes(self):
        d = DialogoAjustes(self)
        if d.exec() if hasattr(d, "exec") else d.exec_():
            self.motor_firma = None  # el próximo mensaje usa los ajustes nuevos
            self._agente_cambiado()

    def cerrar_todo(self):
        if self.motor is not None:
            self.motor.cancelar()
        if self.fuente is not None:
            self.fuente.cerrar()

    def closeEvent(self, ev):  # noqa: N802
        super().closeEvent(ev)


def _escapar(t: str) -> str:
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# ================================================================================================ ajustes
class DialogoAjustes(QDialog):
    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel
        self.setWindowTitle("Chaski GIS: ajustes del chat")
        self.resize(680, 520)
        lay = QVBoxLayout(self)
        tabs = QTabWidget()
        tabs.addTab(self._tab_agentes(), "Agentes y claves")
        tabs.addTab(self._tab_servidor(), "Servidor")
        tabs.addTab(self._tab_comportamiento(), "Comportamiento")
        tabs.addTab(self._tab_otros(), "Usar en otros programas")
        lay.addWidget(tabs)
        botones = QDialogButtonBox(_e(QDialogButtonBox, "StandardButton.Save") | _e(QDialogButtonBox, "StandardButton.Cancel"))
        botones.accepted.connect(self._guardar)
        botones.rejected.connect(self.reject)
        lay.addWidget(botones)

    # ------------------------------------------------------------------------------------------------ agentes
    def _tab_agentes(self):
        w = QWidget()
        h = QHBoxLayout(w)
        self.l_prov = QListWidget()
        self.l_prov.setFixedWidth(230)
        self.pila = QStackedWidget()
        self.claves, self.bases = {}, {}
        for pid, p in P.PROVEEDORES.items():
            etiqueta = {"si": "gratis", "local": "en tu PC", "no": "pago"}[p.gratis]
            it = QListWidgetItem(f"{p.nombre}  ·  {etiqueta}")
            self.l_prov.addItem(it)
            pag = QWidget()
            f = QFormLayout(pag)
            nota = QLabel(f"<b>{p.nombre}</b><br>{p.nota}" + (f"<br><a href='{p.url_clave}'>{p.url_clave}</a>" if p.url_clave else ""))
            nota.setWordWrap(True)
            nota.setOpenExternalLinks(True)
            f.addRow(nota)
            if p.requiere_clave:
                e = QLineEdit(ajuste(f"clave/{pid}", ""))
                e.setEchoMode(_e(QLineEdit, "EchoMode.Password"))
                e.setPlaceholderText(f"pega tu clave aquí (o define {p.variable})" if p.variable else "clave")
                f.addRow("Clave", e)
                self.claves[pid] = e
            if p.editable_base:
                b = QLineEdit(ajuste(f"base/{pid}", "") or p.base)
                f.addRow("Dirección", b)
                self.bases[pid] = b
            probar = QPushButton("Probar conexión")
            res = QLabel()
            res.setWordWrap(True)
            probar.clicked.connect(lambda _=False, pid=pid, res=res: self._probar(pid, res))
            f.addRow(probar, res)
            f.addRow(
                QLabel(
                    "<span style='color:#8d8996'>La clave se guarda en tu perfil de QGIS, solo en esta PC. "
                    "Nunca se envía a otro sitio que no sea el proveedor.</span>"
                )
            )
            self.pila.addWidget(pag)
        for info in E.AGENTES_CLI.values():
            exe = E.buscar_programa(info["programa"])
            self.l_prov.addItem(QListWidgetItem(f"{info['nombre']}  ·  agente"))
            pag = QWidget()
            f = QFormLayout(pag)
            estado = f"Encontrado: {exe}" if exe else f"No está instalado. <a href='{info['instalar']}'>{info['instalar']}</a>"
            nota = QLabel(
                f"<b>{info['nombre']}</b><br>{info['nota']}<br><br>{estado}<br><br>"
                "Corre aparte y usa las 78 herramientas del servidor Chaski GIS. No necesita clave aquí: "
                "inicia sesión una vez en su propia terminal."
            )
            nota.setWordWrap(True)
            nota.setOpenExternalLinks(True)
            f.addRow(nota)
            self.pila.addWidget(pag)
        self.l_prov.currentRowChanged.connect(self.pila.setCurrentIndex)
        self.l_prov.setCurrentRow(0)
        h.addWidget(self.l_prov)
        h.addWidget(self.pila, 1)
        return w

    def _probar(self, pid, etiqueta):
        p = P.PROVEEDORES[pid]
        clave = self.claves[pid].text().strip() if pid in self.claves else ""
        base = self.bases[pid].text().strip() if pid in self.bases else None
        QApplication.setOverrideCursor(_e(Qt, "CursorShape.WaitCursor"))
        try:
            modelos = P.listar_modelos(p, P.clave_de(p, clave), base)
            etiqueta.setText(f"<span style='color:#2e9e5b'>Conectado: {len(modelos)} modelos con herramientas.</span>")
            guardar(f"modelos/api:{pid}", "|".join(modelos[:200]))
        except Exception as e:  # noqa: BLE001
            etiqueta.setText(f"<span style='color:#c0392b'>{_escapar(str(e))[:300]}</span>")
        finally:
            QApplication.restoreOverrideCursor()

    # ----------------------------------------------------------------------------------------------- servidor
    def _tab_servidor(self):
        w = QWidget()
        v = QVBoxLayout(w)
        detectado = E.comando_servidor()
        texto = (
            f"Detectado: <code>{_escapar(' '.join(detectado['comando']))}</code> ({detectado['origen']})"
            if detectado
            else "No encontré el servidor ni uv en esta PC."
        )
        info = QLabel(
            "El <b>servidor Chaski GIS</b> trae las 78 herramientas (QGIS, web, datos, ráster, ArcGIS y asesor). "
            "Sin él, el chat trabaja en <b>modo QGIS directo</b> con las 24 herramientas de QGIS.<br><br>" + texto
        )
        info.setWordWrap(True)
        v.addWidget(info)
        self.g_srv = QButtonGroup(self)
        modo = ajuste("servidor", "auto")
        for valor, etiqueta in (
            ("auto", "Automático (recomendado): el servidor si está; si no, QGIS directo"),
            ("propio", "Usar este comando:"),
            ("directo", "Solo QGIS directo (no arrancar el servidor)"),
        ):
            r = QRadioButton(etiqueta)
            r.setChecked(modo == valor)
            r.valor = valor
            self.g_srv.addButton(r)
            v.addWidget(r)
        self.e_comando = QLineEdit(ajuste("comando", ""))
        self.e_comando.setPlaceholderText('p. ej. "C:/ruta/Chaski-GIS/.venv/Scripts/chaski-gis.exe"')
        v.addWidget(self.e_comando)
        probar = QPushButton("Probar servidor")
        self.l_srv = QLabel()
        self.l_srv.setWordWrap(True)
        probar.clicked.connect(self._probar_servidor)
        v.addWidget(probar)
        v.addWidget(self.l_srv)
        v.addStretch()
        return w

    def _probar_servidor(self):
        s = E.comando_servidor(self.e_comando.text().strip() or None)
        if not s:
            self.l_srv.setText("No hay comando: instala uv (https://docs.astral.sh/uv) o escribe la ruta de chaski-gis.")
            return
        QApplication.setOverrideCursor(_e(Qt, "CursorShape.WaitCursor"))
        f = H.ServidorMCP(s["comando"], s["env"])
        try:
            f.iniciar()
            grupos = {}
            for x in f.lista():
                grupos[H.grupo(x["name"])] = grupos.get(H.grupo(x["name"]), 0) + 1
            self.l_srv.setText(
                f"<span style='color:#2e9e5b'>Funciona: {f.nombre}, {len(f.lista())} herramientas "
                f"({', '.join(f'{g} {n}' for g, n in grupos.items())}).</span>"
            )
        except Exception as e:  # noqa: BLE001
            self.l_srv.setText(f"<span style='color:#c0392b'>{_escapar(str(e))[:600]}</span>")
        finally:
            f.cerrar()
            QApplication.restoreOverrideCursor()

    # ------------------------------------------------------------------------------------------ comportamiento
    def _tab_comportamiento(self):
        w = QWidget()
        f = QFormLayout(w)
        self.c_modo = QComboBox()
        self.c_modo.addItem("Ligero: QGIS y asesor; el agente activa lo demás si lo necesita (ideal para modelos gratis)", "ligero")
        self.c_modo.addItem("Completo: todas las herramientas desde el inicio (modelos grandes o de pago)", "completo")
        self.c_modo.setCurrentIndex(max(0, self.c_modo.findData(ajuste("modo_herramientas", "ligero"))))
        f.addRow("Herramientas", self.c_modo)
        self.c_perm = QComboBox()
        self.c_perm.addItem("Preguntar antes de quitar, reemplazar o ejecutar código", "cambios")
        self.c_perm.addItem("Preguntar antes de cualquier cambio", "siempre")
        self.c_perm.addItem("No preguntar (confío en el agente)", "nunca")
        self.c_perm.setCurrentIndex(max(0, self.c_perm.findData(ajuste("permisos", "cambios"))))
        f.addRow("Permisos", self.c_perm)
        self.s_pasos = QSpinBox()
        self.s_pasos.setRange(5, 100)
        self.s_pasos.setValue(ajuste("max_pasos", 30))
        f.addRow("Pasos por pedido", self.s_pasos)
        self.k_img = QCheckBox("Mostrar al modelo las capturas del mapa (necesita un modelo con visión)")
        self.k_img.setChecked(ajuste("imagenes", True))
        f.addRow(self.k_img)
        self.k_ctx = QCheckBox("Contarle al modelo qué capas y CRS tiene el proyecto en cada pedido")
        self.k_ctx.setChecked(ajuste("contexto", True))
        f.addRow(self.k_ctx)
        return w

    # ------------------------------------------------------------------------------------------ otros programas
    def _tab_otros(self):
        w = QWidget()
        v = QVBoxLayout(w)
        info = QLabel(
            "Conecta Chaski GIS con el agente que ya usas fuera de QGIS. Se agrega a su configuración sin "
            "borrar lo que ya tienes (queda una copia .bak-chaski). Luego reinicia ese programa."
        )
        info.setWordWrap(True)
        v.addWidget(info)
        fila = QHBoxLayout()
        for clave, nombre in (
            ("claude-desktop", "Claude Desktop"),
            ("claude-code", "Claude Code"),
            ("codex", "Codex"),
            ("gemini", "Gemini CLI"),
            ("cursor", "Cursor"),
            ("vscode", "VS Code"),
            ("lmstudio", "LM Studio"),
        ):
            b = QPushButton(nombre)
            b.clicked.connect(lambda _=False, c=clave: self._configurar(c))
            fila.addWidget(b)
            if fila.count() == 4:
                v.addLayout(fila)
                fila = QHBoxLayout()
        v.addLayout(fila)
        self.t_otros = QPlainTextEdit()
        self.t_otros.setReadOnly(True)
        v.addWidget(self.t_otros, 1)
        return w

    def _configurar(self, cliente):
        s = E.comando_servidor(ajuste("comando", ""))
        if not s:
            self.t_otros.setPlainText("Necesito el servidor de Chaski GIS: instala uv (https://docs.astral.sh/uv).")
            return
        QApplication.setOverrideCursor(_e(Qt, "CursorShape.WaitCursor"))
        try:
            r = subprocess.run(
                s["comando"] + ["configurar", cliente],
                capture_output=True,
                timeout=600,
                env=E.entorno_limpio(s["env"]),
                creationflags=E.SIN_VENTANA,
            )
            salida = (r.stdout + r.stderr).decode("utf-8", "replace").strip()
            self.t_otros.setPlainText(salida or f"Terminó con código {r.returncode}")
        except Exception as e:  # noqa: BLE001
            self.t_otros.setPlainText(f"No se pudo: {e}")
        finally:
            QApplication.restoreOverrideCursor()

    # ------------------------------------------------------------------------------------------------ guardar
    def _guardar(self):
        for pid, e in self.claves.items():
            guardar(f"clave/{pid}", e.text().strip())
        for pid, e in self.bases.items():
            texto = e.text().strip()
            guardar(f"base/{pid}", "" if texto == P.PROVEEDORES[pid].base else texto)
        boton = self.g_srv.checkedButton()
        guardar("servidor", boton.valor if boton else "auto")
        guardar("comando", self.e_comando.text().strip())
        guardar("modo_herramientas", self.c_modo.currentData())
        guardar("permisos", self.c_perm.currentData())
        guardar("max_pasos", self.s_pasos.value())
        guardar("imagenes", self.k_img.isChecked())
        guardar("contexto", self.k_ctx.isChecked())
        self.accept()

