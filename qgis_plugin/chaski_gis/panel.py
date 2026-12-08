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

from qgis.PyQt.QtCore import QObject, QPoint, QRectF, QSettings, Qt, QTimer, pyqtSignal
from qgis.PyQt.QtGui import QBrush, QColor, QConicalGradient, QFont, QPainter, QPen, QPixmap, QTextDocument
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
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QProgressBar,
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
from .chat import uso as U
from .chat.agente import Agente
from .chat.agentes_cli import AgenteCLI, modelos_codex

CLAVE = "chaski_gis/chat/"
CARPETA = os.path.dirname(__file__)
MORADO = "#701fed"
FLECHA = os.path.join(CARPETA, "recursos", "flecha.svg").replace("\\", "/")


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


def md_a_html(texto: str, enlace: str = "") -> str:
    doc = QTextDocument()
    try:
        doc.setMarkdown(texto)
        cuerpo = doc.toHtml()
    except AttributeError:  # Qt muy antiguo: texto plano
        cuerpo = texto.replace("&", "&amp;").replace("<", "&lt;").replace("\n", "<br>")
    if enlace:  # los enlaces con el color del tema (el azul por defecto no se lee sobre negro)
        cuerpo = cuerpo.replace("<a href=", f'<a style="color:{enlace};text-decoration:none" href=')
    return cuerpo


def es_oscuro(widget) -> bool:
    return widget.palette().color(widget.backgroundRole()).lightness() < 128


def tema(oscuro: bool) -> dict:
    """Colores del chat. El oscuro (por defecto) es negro con degradados y el morado de AndeanX; el claro se usa solo
    si el usuario elige seguir el tema de QGIS y QGIS está en claro."""
    if oscuro:
        return {"fondo": "#08080b", "fondo_alto": "#14111d", "superficie": "#100f15", "superficie_alta": "#17151f",
                "borde": "#25222f", "borde_suave": "#1b1924", "tinta": "#edebf4", "suave": "#8d899b", "tenue": "#5f5b6d",
                "acento": "#ab8dff", "morado": "#7c3aed", "morado2": "#4c22c0", "ok": "#3ddc97", "rojo": "#f87171",
                "rojo2": "#b42323", "ambar": "#fbbf24", "plan": "#2dd4bf", "plan2": "#0f8f9c", "codigo": "#0b0a0f",
                "aviso_fondo": "#111018", "error_fondo": "#1d1014", "velo": "rgba(255,255,255,7)",
                "velo2": "rgba(255,255,255,13)", "halo": "rgba(124,58,237,72)", "pista": "rgba(255,255,255,24)",
                "brillo": (124, 58, 237, 130), "sombra": (0, 0, 0, 190)}  # fmt: skip
    return {"fondo": "#f5f3fa", "fondo_alto": "#ece6fb", "superficie": "#ffffff", "superficie_alta": "#ffffff",
            "borde": "#e0daef", "borde_suave": "#ebe6f5", "tinta": "#1b1824", "suave": "#6b6680", "tenue": "#9a95ab",
            "acento": "#701fed", "morado": "#701fed", "morado2": "#4c22c0", "ok": "#1f9d61", "rojo": "#d64541",
            "rojo2": "#a8302d", "ambar": "#d98a00", "plan": "#0e9f8e", "plan2": "#0b6f80", "codigo": "#f7f5fc",
            "aviso_fondo": "#f1edfb", "error_fondo": "#fdecec", "velo": "rgba(112,31,237,6)",
            "velo2": "rgba(112,31,237,12)", "halo": "rgba(112,31,237,34)", "pista": "rgba(0,0,0,22)",
            "brillo": (112, 31, 237, 80), "sombra": (40, 20, 80, 70)}  # fmt: skip


def hoja_de_estilo(t: dict) -> str:
    return f"""
    QWidget#chaskiRaiz {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t["fondo_alto"]}, stop:0.32 {t["fondo"]},
                          stop:1 {t["fondo"]}); }}
    QWidget#chaskiRaiz QLabel {{ color:{t["tinta"]}; }}
    QToolTip {{ background:{t["superficie_alta"]}; color:{t["tinta"]}; border:1px solid {t["borde"]}; padding:6px 8px; }}
    QFrame#chaskiCab {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {t["halo"]}, stop:0.55 transparent,
                        stop:1 transparent); border:none; border-bottom:1px solid {t["borde_suave"]}; }}
    QFrame#chaskiBarra, QWidget#chaskiAbajo {{ background:transparent; border:none; }}
    QWidget#chaskiContenido, QScrollArea#chaskiScroll {{ background:transparent; border:none; }}
    QWidget#chaskiRaiz QLabel#chip {{ background:{t["velo"]}; border:1px solid {t["borde"]}; border-radius:10px; padding:3px 10px;
                   font-size:11px; color:{t["suave"]}; }}
    QComboBox {{ background:{t["superficie"]}; color:{t["tinta"]}; border:1px solid {t["borde"]}; border-radius:9px;
                 padding:5px 9px; min-height:20px; }}
    QComboBox:hover, QComboBox:focus {{ border:1px solid {t["morado"]}; }}
    QComboBox::drop-down {{ border:none; width:20px; }}
    QComboBox::down-arrow {{ image:url({FLECHA}); width:10px; height:6px; margin-right:8px; }}
    QComboBox QLineEdit {{ background:transparent; color:{t["tinta"]}; border:none; selection-background-color:{t["morado"]}; }}
    QComboBox QAbstractItemView {{ background:{t["superficie_alta"]}; color:{t["tinta"]}; border:1px solid {t["borde"]};
                                   selection-background-color:{t["morado"]}; selection-color:white; outline:none; padding:4px; }}
    QToolButton {{ border:none; border-radius:8px; padding:5px; color:{t["suave"]}; }}
    QToolButton:hover {{ background:{t["velo2"]}; }}
    QFrame#bienvenida {{ background: qradialgradient(cx:0.5, cy:0, radius:1.15, fx:0.5, fy:0, stop:0 {t["halo"]},
                         stop:0.62 {t["superficie"]}, stop:1 {t["superficie"]}); border:1px solid {t["borde"]}; border-radius:16px; }}
    QWidget#chaskiRaiz QLabel#suave {{ color:{t["suave"]}; font-size:11px; }}
    QWidget#chaskiRaiz QLabel#pie {{ color:{t["tenue"]}; font-size:10px; }}
    QWidget#chaskiRaiz QLabel#estado {{ color:{t["suave"]}; font-size:11px; padding-left:6px; }}
    QFrame#ejemplo {{ background:{t["velo"]}; border:1px solid {t["borde_suave"]}; border-radius:11px; }}
    QFrame#ejemplo:hover {{ border:1px solid {t["morado"]}; background:{t["velo2"]}; }}
    QWidget#chaskiRaiz QLabel#etiqueta {{ color:{t["acento"]}; font-size:9px; font-weight:700; letter-spacing:1px; }}
    QWidget#chaskiRaiz QLabel#msgUsuario {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {t["morado"]},
                         stop:1 {t["morado2"]}); color:white; border-radius:15px; border-bottom-right-radius:5px;
                         padding:9px 13px; font-size:12px; }}
    QFrame#msgAgente {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t["superficie_alta"]}, stop:1 {t["superficie"]});
                        border:1px solid {t["borde_suave"]}; border-radius:15px; border-top-left-radius:5px; }}
    QFrame#herramienta {{ background:{t["velo"]}; border:1px solid {t["borde_suave"]}; border-radius:10px; }}
    QFrame#herramienta[fallo="true"] {{ border:1px solid {t["rojo"]}; }}
    QPlainTextEdit#detalle {{ background:{t["codigo"]}; color:{t["tinta"]}; border:1px solid {t["borde_suave"]}; border-radius:8px;
                              font-family:Consolas,monospace; font-size:11px; }}
    QWidget#chaskiRaiz QLabel#aviso {{ background:{t["aviso_fondo"]}; color:{t["suave"]}; border-left:2px solid {t["acento"]};
                    border-radius:8px; padding:7px 11px; font-size:11px; }}
    QWidget#chaskiRaiz QLabel#error {{ background:{t["error_fondo"]}; color:{t["rojo"]}; border-left:2px solid {t["rojo"]};
                    border-radius:8px; padding:7px 11px; font-size:11px; }}
    QWidget#chaskiRaiz QLabel#imagen {{ border:1px solid {t["borde"]}; border-radius:12px; padding:3px; background:{t["superficie"]}; }}
    QFrame#permiso {{ background:{t["superficie_alta"]}; border:1px solid {t["morado"]}; border-radius:14px; }}
    QPushButton#primario {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {t["morado"]}, stop:1 {t["morado2"]});
                            color:white; border:none; border-radius:9px; padding:6px 14px; font-weight:600; }}
    QPushButton#secundario {{ background:transparent; color:{t["tinta"]}; border:1px solid {t["borde"]}; border-radius:9px;
                              padding:6px 14px; }}
    QPushButton#secundario:hover {{ background:{t["velo2"]}; }}
    QPushButton#primario:disabled, QPushButton#secundario:disabled {{ color:{t["tenue"]}; background:{t["velo"]}; }}
    QFrame#cajaEntrada {{ background:{t["superficie"]}; border:1px solid {t["borde"]}; border-radius:18px; }}
    QFrame#cajaEntrada[foco="true"] {{ border:1px solid {t["morado"]}; }}
    QPlainTextEdit#entrada {{ background:transparent; border:none; color:{t["tinta"]}; font-size:12px;
                              selection-background-color:{t["morado"]}; selection-color:white; }}
    QPushButton#enviar {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {t["morado"]}, stop:1 {t["morado2"]});
                          color:white; border:none; border-radius:17px; min-width:34px; max-width:34px; min-height:34px;
                          max-height:34px; padding:0; font-size:16px; font-weight:800; }}
    QPushButton#enviar:hover {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {t["acento"]}, stop:1 {t["morado"]}); }}
    QPushButton#enviar[detener="true"] {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {t["rojo"]},
                                          stop:1 {t["rojo2"]}); font-size:12px; }}
    QPushButton#enviar:disabled {{ background:{t["borde"]}; color:{t["tenue"]}; }}
    QScrollBar:vertical {{ background:transparent; width:8px; margin:2px; }}
    QScrollBar::handle:vertical {{ background:{t["pista"]}; border-radius:3px; min-height:30px; }}
    QScrollBar::handle:vertical:hover {{ background:{t["tenue"]}; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height:0; }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background:none; }}
    """


def hoja_tarjeta(t: dict) -> str:
    return f"""
    QFrame#tarjetaUso {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t["superficie_alta"]}, stop:1 {t["superficie"]});
                        border:1px solid {t["borde"]}; border-radius:14px; }}
    QFrame#tarjetaUso QLabel {{ background:transparent; color:{t["tinta"]}; }}
    QFrame#tarjetaUso QLabel#tTitulo {{ font-size:11px; font-weight:600; }}
    QFrame#tarjetaUso QLabel#tValor {{ font-size:10px; color:{t["suave"]}; }}
    QFrame#tarjetaUso QLabel#tCabeza {{ font-size:10px; font-weight:700; letter-spacing:1.5px; color:{t["acento"]}; }}
    QFrame#tarjetaUso QLabel#tPie {{ font-size:10px; color:{t["tenue"]}; }}
    QFrame#tarjetaUso QFrame#linea {{ background:{t["borde_suave"]}; border:none; max-height:1px; min-height:1px; }}
    """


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
    foco = pyqtSignal(bool)

    def focusInEvent(self, ev):  # noqa: N802
        self.foco.emit(True)
        super().focusInEvent(ev)

    def focusOutEvent(self, ev):  # noqa: N802
        self.foco.emit(False)
        super().focusOutEvent(ev)

    def keyPressEvent(self, ev):  # noqa: N802
        enter = ev.key() in (_e(Qt, "Key.Key_Return"), _e(Qt, "Key.Key_Enter"))
        if enter and not (ev.modifiers() & _e(Qt, "KeyboardModifier.ShiftModifier")):
            self.enviar.emit()
            return
        super().keyPressEvent(ev)


class Tarjeta(QFrame):
    """Recuadro que se puede pulsar (crece con su texto, a diferencia de un botón)."""

    clicked = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setCursor(_e(Qt, "CursorShape.PointingHandCursor"))
        self.setAttribute(_e(Qt, "WidgetAttribute.WA_Hover"), True)

    def mouseReleaseEvent(self, ev):  # noqa: N802
        self.clicked.emit()
        super().mouseReleaseEvent(ev)


class Imagen(QLabel):
    def __init__(self, pixmap: QPixmap, ancho: int):
        super().__init__()
        self.original = pixmap
        self.setPixmap(pixmap.scaledToWidth(min(ancho, pixmap.width()), _e(Qt, "TransformationMode.SmoothTransformation")))
        self.setCursor(_e(Qt, "CursorShape.PointingHandCursor"))
        self.setToolTip("Clic para ver en grande")
        self.setObjectName("imagen")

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


def _qcolor(c) -> QColor:
    """'#rrggbb', 'rgba(r,g,b,a)' o una tupla -> QColor."""
    if isinstance(c, tuple):
        return QColor(*c)
    if c.startswith("rgba("):
        return QColor(*[int(float(x)) for x in c[5:-1].split(",")])
    return QColor(c)


class Anillo(QWidget):
    """Indicador de uso en la esquina: anillo exterior = memoria del chat; interior = plan o límite del proveedor.
    En el centro, lo que queda de lo más limitante. Solo informativo."""

    pulsado = pyqtSignal()

    def __init__(self, t: dict):
        super().__init__()
        self.t = t
        self.contexto = self.plan = self.libre = None
        self.setFixedSize(42, 42)
        self.setCursor(_e(Qt, "CursorShape.PointingHandCursor"))
        self.setToolTip("Uso de tokens: aparece después del primer pedido. Clic para ver el detalle.")

    def fijar(self, contexto, plan, libre, ayuda: str):
        self.contexto, self.plan, self.libre = contexto, plan, libre
        self.setToolTip(ayuda)
        self.update()

    def mouseReleaseEvent(self, ev):  # noqa: N802
        self.pulsado.emit()
        super().mouseReleaseEvent(ev)

    def _arco(self, p, rect, fraccion, ancho, c1, c2):
        pista = QPen(_qcolor(self.t["pista"]), ancho)
        p.setPen(pista)
        p.drawEllipse(rect)
        if not fraccion:
            return
        grad = QConicalGradient(rect.center(), 90)
        grad.setColorAt(0.0, _qcolor(c2))  # el arco avanza en sentido horario desde arriba: empieza en c1
        grad.setColorAt(1.0, _qcolor(c1))
        lapiz = QPen(QBrush(grad), ancho)
        lapiz.setCapStyle(_e(Qt, "PenCapStyle.RoundCap"))
        p.setPen(lapiz)
        p.drawArc(rect, 90 * 16, -max(8, int(min(1.0, fraccion) * 360 * 16)))

    def paintEvent(self, _ev):  # noqa: N802
        t = self.t
        p = QPainter(self)
        p.setRenderHint(_e(QPainter, "RenderHint.Antialiasing"))
        p.setBrush(_qcolor(t["velo"]))
        p.setPen(_e(Qt, "PenStyle.NoPen"))
        exterior = QRectF(3.5, 3.5, self.width() - 7, self.height() - 7)
        p.drawEllipse(exterior)
        p.setBrush(_e(Qt, "BrushStyle.NoBrush"))
        self._arco(p, exterior, self.contexto, 3.2, t["acento"], t["morado"])
        if self.plan is not None:
            self._arco(p, exterior.adjusted(5.5, 5.5, -5.5, -5.5), self.plan, 2.2, t["plan"], t["plan2"])
        if self.libre is None:
            texto, color = "—", t["tenue"]
        else:
            texto = f"{round(100 * self.libre)}"
            color = t["rojo"] if self.libre < 0.15 else t["ambar"] if self.libre < 0.4 else t["tinta"]
        f = QFont(self.font())
        f.setPixelSize(10 if len(texto) < 3 else 9)
        f.setBold(True)
        p.setFont(f)
        p.setPen(_qcolor(color))
        p.drawText(QRectF(0, -1, self.width(), self.height()), int(_e(Qt, "AlignmentFlag.AlignCenter")), texto)
        p.end()


class TarjetaUso(QFrame):
    """Detalle del uso que aparece al pulsar el anillo (se cierra al hacer clic fuera)."""

    def __init__(self, padre, t: dict, medidor: U.Medidor):
        super().__init__(padre, _e(Qt, "WindowType.Popup") | _e(Qt, "WindowType.FramelessWindowHint"))
        self.setAttribute(_e(Qt, "WidgetAttribute.WA_TranslucentBackground"), True)
        self.setAttribute(_e(Qt, "WidgetAttribute.WA_DeleteOnClose"), True)
        fuera = QVBoxLayout(self)
        fuera.setContentsMargins(14, 10, 14, 18)  # espacio para la sombra difusa
        caja = QFrame()
        caja.setObjectName("tarjetaUso")
        caja.setStyleSheet(hoja_tarjeta(t))
        caja.setFixedWidth(300)
        sombra = QGraphicsDropShadowEffect(caja)
        sombra.setBlurRadius(34)
        sombra.setOffset(0, 8)
        sombra.setColor(QColor(*t["sombra"]))
        caja.setGraphicsEffect(sombra)
        fuera.addWidget(caja)
        v = QVBoxLayout(caja)
        v.setContentsMargins(16, 14, 16, 14)
        v.setSpacing(6)
        cabeza = QLabel("USO DE TOKENS")
        cabeza.setObjectName("tCabeza")
        v.addWidget(cabeza)
        filas = U.filas(medidor)
        if not filas:
            l = QLabel("Aún no hay datos. Aparecen después del primer pedido de este chat.")
            l.setObjectName("tValor")
            l.setWordWrap(True)
            v.addWidget(l)
        for f in filas:
            v.addSpacing(4)
            h = QHBoxLayout()
            titulo = QLabel(f["titulo"])
            titulo.setObjectName("tTitulo")
            h.addWidget(titulo)
            h.addStretch()
            v.addLayout(h)
            v.addWidget(self._barra(t, f["fraccion"], f["tipo"]))
            detalle = QLabel(f["detalle"])
            detalle.setObjectName("tValor")
            detalle.setWordWrap(True)
            v.addWidget(detalle)
        linea = QFrame()
        linea.setObjectName("linea")
        v.addSpacing(6)
        v.addWidget(linea)
        texto_pie = U.pie(medidor)
        nota = (texto_pie + "\n" if texto_pie else "") + (
            "Solo informativo: no corta el trabajo. Un chat nuevo vacía la memoria; el plan se renueva solo."
        )
        pie = QLabel(nota)
        pie.setObjectName("tPie")
        pie.setWordWrap(True)
        v.addWidget(pie)

    @staticmethod
    def _barra(t, fraccion, tipo):
        b = QProgressBar()
        b.setRange(0, 1000)
        b.setValue(int(1000 * min(1.0, max(0.0, fraccion))))
        b.setTextVisible(False)
        b.setFixedHeight(5)
        if fraccion >= 0.85:
            c1, c2 = t["rojo"], t["rojo2"]
        elif fraccion >= 0.6:
            c1, c2 = t["ambar"], t["ambar"]
        elif tipo == "plan":
            c1, c2 = t["plan2"], t["plan"]
        else:
            c1, c2 = t["morado"], t["acento"]
        b.setStyleSheet(
            f"QProgressBar {{ background:{t['pista']}; border:none; border-radius:2px; }}"
            f"QProgressBar::chunk {{ border-radius:2px; background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {c1}, stop:1 {c2}); }}"
        )
        return b

    def mostrar_bajo(self, ancla: QWidget):
        self.adjustSize()
        punto = ancla.mapToGlobal(QPoint(ancla.width(), ancla.height()))
        self.move(punto.x() - self.width() + 10, punto.y() - 4)
        self.show()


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
        self.medidor = U.Medidor()
        self._construir()
        self._cargar_seleccion()

    # ---------------------------------------------------------------------------------------------- interfaz
    def _oscuro(self) -> bool:
        return ajuste("apariencia", "oscuro") == "oscuro" or es_oscuro(self)

    def _construir(self):
        self.t = tema(self._oscuro())
        t = self.t
        raiz = QWidget()
        raiz.setObjectName("chaskiRaiz")
        raiz.setStyleSheet(hoja_de_estilo(t))
        self.raiz = raiz
        lay = QVBoxLayout(raiz)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # cabecera con la marca
        cabecera = QFrame()
        cabecera.setObjectName("chaskiCab")
        cab = QHBoxLayout(cabecera)
        cab.setContentsMargins(12, 9, 8, 9)
        cab.setSpacing(8)
        logo = QLabel()
        logo.setPixmap(
            QPixmap(os.path.join(CARPETA, "icono.png")).scaled(
                28, 28, _e(Qt, "AspectRatioMode.KeepAspectRatio"), _e(Qt, "TransformationMode.SmoothTransformation")
            )
        )
        self.titulo = QLabel()
        self._pintar_titulo()
        cab.addWidget(logo)
        cab.addWidget(self.titulo)
        cab.addStretch()
        self.lbl_qgis = QLabel()
        self.lbl_qgis.setObjectName("chip")
        self.lbl_qgis.setToolTip("Canal local entre el chat y este QGIS")
        cab.addWidget(self.lbl_qgis, 0, _e(Qt, "AlignmentFlag.AlignVCenter"))
        self.b_nuevo = self._boton("mActionNewMap.svg", "Nuevo chat", self.nuevo_chat)
        self.b_ajustes = self._boton("mActionOptions.svg", "Ajustes del chat", self.abrir_ajustes)
        cab.addWidget(self.b_nuevo)
        cab.addWidget(self.b_ajustes)
        self.anillo = Anillo(t)
        self.anillo.pulsado.connect(self._ver_uso)
        cab.addWidget(self.anillo)
        lay.addWidget(cabecera)

        # agente y modelo
        barra = QFrame()
        barra.setObjectName("chaskiBarra")
        sel = QHBoxLayout(barra)
        sel.setContentsMargins(10, 8, 8, 8)
        sel.setSpacing(6)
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
        lay.addWidget(barra)
        self.c_agente.currentIndexChanged.connect(self._agente_cambiado)
        self.c_modelo.currentTextChanged.connect(lambda txt: guardar(f"modelo/{self.agente_actual()}", txt))

        # conversación
        self.scroll = QScrollArea()
        self.scroll.setObjectName("chaskiScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(_e(QFrame, "Shape.NoFrame"))
        self.contenido = QWidget()
        self.contenido.setObjectName("chaskiContenido")
        self.lista = QVBoxLayout(self.contenido)
        self.lista.setContentsMargins(12, 12, 12, 8)
        self.lista.setSpacing(10)
        self.lista.addStretch()
        self.scroll.setWidget(self.contenido)
        self.scroll.viewport().setAutoFillBackground(False)  # deja ver el degradado del fondo
        self.contenido.setAutoFillBackground(False)
        lay.addWidget(self.scroll, 1)

        # escritura
        abajo = QWidget()
        abajo.setObjectName("chaskiAbajo")
        va = QVBoxLayout(abajo)
        va.setContentsMargins(12, 4, 12, 14)
        va.setSpacing(5)
        self.lbl_estado = QLabel()
        self.lbl_estado.setObjectName("estado")
        va.addWidget(self.lbl_estado)
        self.caja_entrada = QFrame()
        self.caja_entrada.setObjectName("cajaEntrada")
        vc = QVBoxLayout(self.caja_entrada)
        vc.setContentsMargins(12, 8, 8, 8)
        vc.setSpacing(4)
        self.entrada = Entrada()
        self.entrada.setObjectName("entrada")
        self.entrada.setPlaceholderText("Pide algo, por ejemplo: «recorta la geología con mi área de estudio»")
        self.entrada.setMaximumHeight(72)
        self.entrada.setMinimumHeight(40)
        self.entrada.enviar.connect(self.enviar)
        self.entrada.foco.connect(self._foco_entrada)
        vc.addWidget(self.entrada)
        pie = QHBoxLayout()
        pie.setSpacing(6)
        self.lbl_pie = QLabel()
        self.lbl_pie.setObjectName("pie")
        self.lbl_pie.setWordWrap(True)
        self.b_enviar = QPushButton("↑")
        self.b_enviar.setObjectName("enviar")
        self.b_enviar.setCursor(_e(Qt, "CursorShape.PointingHandCursor"))
        self.b_enviar.setToolTip("Enviar (Enter) · Shift+Enter salta de línea")
        self.b_enviar.clicked.connect(self._boton_enviar)
        pie.addWidget(self.lbl_pie, 1)
        pie.addWidget(self.b_enviar, 0, _e(Qt, "AlignmentFlag.AlignBottom"))
        vc.addLayout(pie)
        va.addWidget(self.caja_entrada)
        lay.addWidget(abajo)
        self.setWidget(raiz)
        self._bienvenida()

    def _pintar_titulo(self):
        t = self.t
        self.titulo.setText(
            f"<span style='font-size:15px;font-weight:700;color:{t['tinta']}'>Chaski</span>"
            f"<span style='font-size:15px;font-weight:700;color:{t['acento']}'> GIS</span>"
            f"<br><span style='font-size:9px;color:{t['tenue']};letter-spacing:2px'>BY ANDEANX</span>"
        )

    def aplicar_tema(self):
        """Vuelve a pintar el chat con la apariencia elegida (los mensajes ya escritos conservan sus colores)."""
        self.t = tema(self._oscuro())
        self.raiz.setStyleSheet(hoja_de_estilo(self.t))
        self.anillo.t = self.t
        self.anillo.update()
        self._pintar_titulo()
        self._actualizar_pie()

    def _foco_entrada(self, activo):
        """Al escribir, la caja se enciende con un halo difuso morado."""
        self._marcar(self.caja_entrada, "foco", activo)
        if activo:
            halo = QGraphicsDropShadowEffect(self.caja_entrada)
            halo.setBlurRadius(28)
            halo.setOffset(0, 0)
            halo.setColor(QColor(*self.t["brillo"]))
            self.caja_entrada.setGraphicsEffect(halo)
        else:
            self.caja_entrada.setGraphicsEffect(None)

    # ------------------------------------------------------------------------------------------------- uso
    def _actualizar_medidor(self):
        m = self.medidor
        libre, fc, fp = m.libre(), m.fraccion_contexto(), m.fraccion_plan()
        if libre is None:
            ayuda = "Uso de tokens: aparece después del primer pedido. Clic para ver el detalle."
        else:
            partes = [f"Queda {U.porcentaje(libre)}"]
            if fc is not None:
                partes.append(f"memoria del chat {U.porcentaje(fc)} usada")
            if fp is not None:
                partes.append(f"plan {U.porcentaje(fp)} usado")
            ayuda = " · ".join(partes) + ". Clic para ver el detalle."
        self.anillo.fijar(fc, fp, libre, ayuda)

    def _ver_uso(self):
        TarjetaUso(self, self.t, self.medidor).mostrar_bajo(self.anillo)

    def _marcar(self, w, propiedad, valor):
        """Cambia una propiedad que usa la hoja de estilo (foco, detener...) y repinta."""
        w.setProperty(propiedad, bool(valor))
        w.style().unpolish(w)
        w.style().polish(w)

    def _boton(self, icono, ayuda, accion):
        from qgis.core import QgsApplication

        b = QToolButton()
        b.setIcon(QgsApplication.getThemeIcon("/" + icono))
        b.setToolTip(ayuda)
        b.setAutoRaise(True)
        b.setCursor(_e(Qt, "CursorShape.PointingHandCursor"))
        b.clicked.connect(accion)
        return b

    def _bienvenida(self):
        t = self.t
        ejemplos = [
            ("Datos", "¿Qué capas tengo y en qué sistema de coordenadas están?"),
            ("Geoproceso", "Recorta la geología con mi área de estudio y guárdala en un archivo nuevo"),
            ("Relieve", "Baja el DEM de Copernicus de mi zona y haz un mapa de pendientes"),
            ("Imagen", "Pon de fondo la imagen satelital con más detalle para mi zona"),
            ("Mapa", "Arma un mapa A3 con la leyenda ordenada y expórtalo en PDF"),
        ]
        caja = QFrame()
        caja.setObjectName("bienvenida")
        v = QVBoxLayout(caja)
        v.setContentsMargins(16, 16, 16, 14)
        v.setSpacing(8)
        icono = QLabel()
        icono.setPixmap(
            QPixmap(os.path.join(CARPETA, "icono.png")).scaled(
                44, 44, _e(Qt, "AspectRatioMode.KeepAspectRatio"), _e(Qt, "TransformationMode.SmoothTransformation")
            )
        )
        v.addWidget(icono)
        hola = QLabel(f"<span style='font-size:17px;font-weight:700;color:{t['tinta']}'>¿Qué hacemos hoy en QGIS?</span>")
        v.addWidget(hola)
        texto = QLabel(
            "Pídelo como se lo pedirías a un colega. El agente carga datos, aplica simbología, ejecuta Processing, "
            "arma el layout y revisa el resultado."
        )
        texto.setWordWrap(True)
        texto.setObjectName("suave")
        v.addWidget(texto)
        v.addSpacing(4)
        self._ejemplos = [e for _, e in ejemplos]
        for i, (tipo, ejemplo) in enumerate(ejemplos):
            b = Tarjeta()
            b.setObjectName("ejemplo")
            h = QHBoxLayout(b)
            h.setContentsMargins(10, 7, 10, 7)
            etiqueta = QLabel(tipo.upper())
            etiqueta.setObjectName("etiqueta")
            etiqueta.setFixedWidth(74)
            frase = QLabel(ejemplo)
            frase.setWordWrap(True)
            for w in (etiqueta, frase):
                w.setAttribute(_e(Qt, "WidgetAttribute.WA_TransparentForMouseEvents"), True)
            h.addWidget(etiqueta)
            h.addWidget(frase, 1)
            b.clicked.connect(lambda _=False, i=i: self._enlace_bienvenida(f"ej:{i}"))
            v.addWidget(b)
        nota = QLabel(
            f"Para empezar gratis elige <b>Google Gemini</b> y pega tu clave de Google AI Studio en "
            f"<a href='ajustes' style='color:{t['acento']};text-decoration:none'><b>Ajustes</b></a>."
        )
        nota.setWordWrap(True)
        nota.setObjectName("suave")
        nota.setTextFormat(_e(Qt, "TextFormat.RichText"))
        nota.linkActivated.connect(self._enlace_bienvenida)
        v.addSpacing(2)
        v.addWidget(nota)
        self.bienvenida = caja
        self._agregar(caja)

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
        if ajuste("agente", "") != a:
            self.medidor.reiniciar(todo=True)  # otro agente: otro plan y otra memoria
            self._actualizar_medidor()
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
        color = self.t["ok"] if conectado else self.t["rojo"]
        self.lbl_qgis.setText(f"<span style='color:{color}'>●</span> QGIS {'conectado' if conectado else 'sin conectar'}")
        self.lbl_pie.setText(nota)

    # ---------------------------------------------------------------------------------------------- mensajes
    def _agregar(self, w, derecha=False):
        if derecha:
            fila = QWidget()
            h = QHBoxLayout(fila)
            h.setContentsMargins(36, 0, 0, 0)
            h.addStretch()
            h.addWidget(w)
            w = fila
        self.lista.insertWidget(self.lista.count() - 1, w)
        QTimer.singleShot(30, lambda: self.scroll.verticalScrollBar().setValue(self.scroll.verticalScrollBar().maximum()))
        return w

    def _burbuja_usuario(self, texto):
        l = QLabel(_escapar(texto).replace("\n", "<br>"))
        l.setObjectName("msgUsuario")
        l.setWordWrap(True)
        l.setTextFormat(_e(Qt, "TextFormat.RichText"))
        l.setTextInteractionFlags(_e(Qt, "TextInteractionFlag.TextSelectableByMouse"))
        self._agregar(l, derecha=True)

    def _burbuja_agente(self, texto):
        t = self.t
        caja = QFrame()
        caja.setObjectName("msgAgente")
        v = QVBoxLayout(caja)
        v.setContentsMargins(12, 9, 12, 10)
        v.setSpacing(4)
        quien = QLabel(
            f"<span style='color:{t['acento']};font-size:8px'>◆</span>&nbsp;"
            f"<span style='color:{t['suave']};font-weight:700;font-size:10px;letter-spacing:2px'>CHASKI</span>"
        )
        v.addWidget(quien)
        l = QLabel()
        l.setObjectName("cuerpo")
        l.setWordWrap(True)
        l.setTextFormat(_e(Qt, "TextFormat.RichText"))
        l.setOpenExternalLinks(True)
        l.setTextInteractionFlags(_e(Qt, "TextInteractionFlag.TextBrowserInteraction"))
        l.texto_crudo = texto
        l.setText(md_a_html(texto, t["acento"]))
        v.addWidget(l)
        self._agregar(caja)
        self.ultimo_texto = l
        return l

    def _aviso(self, texto, error=False):
        l = QLabel(texto)
        l.setObjectName("error" if error else "aviso")
        l.setWordWrap(True)
        l.setTextInteractionFlags(_e(Qt, "TextInteractionFlag.TextSelectableByMouse"))
        self._agregar(l)

    def _fila_herramienta(self, ident, nombre, argumentos):
        t = self.t
        caja = QFrame()
        caja.setObjectName("herramienta")
        v = QVBoxLayout(caja)
        v.setContentsMargins(10, 6, 6, 6)
        v.setSpacing(4)
        h = QHBoxLayout()
        h.setSpacing(8)
        marca = QLabel(f"<span style='color:{t['ambar']};font-size:13px'>◌</span>")
        marca.setFixedWidth(14)
        resumen = ", ".join(f"{k}={json.dumps(val, ensure_ascii=False)[:40]}" for k, val in list((argumentos or {}).items())[:3])
        texto = QLabel(
            f"<span style='font-family:Consolas,monospace;font-size:11px;font-weight:700;color:{t['tinta']}'>{nombre}</span>"
            + (
                f"<br><span style='font-family:Consolas,monospace;font-size:10px;color:{t['suave']}'>{_escapar(resumen)}</span>"
                if resumen
                else ""
            )
        )
        texto.setWordWrap(True)
        tiempo = QLabel()
        tiempo.setObjectName("pie")
        mas = QToolButton()
        mas.setText("▸")
        mas.setAutoRaise(True)
        mas.setCursor(_e(Qt, "CursorShape.PointingHandCursor"))
        mas.setToolTip("Ver argumentos y resultado")
        detalle = QPlainTextEdit(json.dumps(argumentos, ensure_ascii=False, indent=1))
        detalle.setObjectName("detalle")
        detalle.setReadOnly(True)
        detalle.setMaximumHeight(150)
        detalle.hide()
        mas.clicked.connect(lambda: (detalle.setVisible(not detalle.isVisible()), mas.setText("▾" if detalle.isVisible() else "▸")))
        h.addWidget(marca)
        h.addWidget(texto, 1)
        h.addWidget(tiempo)
        h.addWidget(mas)
        v.addLayout(h)
        v.addWidget(detalle)
        self._agregar(caja)
        self.herramientas_ui[ident] = (marca, detalle, nombre, tiempo, caja)

    def _resultado(self, d):
        t = self.t
        fila = self.herramientas_ui.get(d.get("id"))
        if fila:
            marca, detalle, _nombre, tiempo, caja = fila
            ok = not d.get("error")
            seg = d.get("segundos") or 0
            marca.setText(f"<span style='color:{t['ok'] if ok else t['rojo']};font-size:13px;font-weight:700'>{'✓' if ok else '✕'}</span>")
            tiempo.setText(f"{seg:.1f} s" if seg else "")
            detalle.setPlainText(detalle.toPlainText() + "\n\n→ " + (d.get("texto") or "")[:6000])
            if not ok:
                self._marcar(caja, "fallo", True)
                detalle.show()
        for img in d.get("imagenes") or []:
            pm = QPixmap()
            pm.loadFromData(base64.b64decode(img["data"]))
            if not pm.isNull():
                self._agregar(Imagen(pm, max(220, self.scroll.viewport().width() - 40)))

    def _pedir_permiso(self, d):
        caja = QFrame()
        caja.setObjectName("permiso")
        v = QVBoxLayout(caja)
        v.setContentsMargins(12, 10, 12, 10)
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
            b.setObjectName("primario" if valor == "si" else "secundario")
            b.setCursor(_e(Qt, "CursorShape.PointingHandCursor"))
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
        self.b_enviar.setText("■")
        self.b_enviar.setToolTip("Detener")
        self._marcar(self.b_enviar, "detener", True)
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
                self.ultimo_texto.setText(md_a_html(self.ultimo_texto.texto_crudo, self.t["acento"]))
        elif tipo == "herramienta":
            self.ultimo_texto = None
            self._fila_herramienta(d.get("id"), d.get("nombre", ""), d.get("argumentos") or {})
        elif tipo == "resultado":
            self._resultado(d)
        elif tipo == "permiso":
            self._pedir_permiso(d)
        elif tipo == "uso":
            self.medidor.sumar(d)
            self._actualizar_medidor()
        elif tipo == "aviso":
            self._aviso(d["texto"])
        elif tipo == "modelo":  # el agente cambió solo de modelo (el elegido no estaba disponible)
            self.c_modelo.setCurrentText(d["modelo"])
        elif tipo == "error":
            self._aviso(d["texto"], error=True)
        elif tipo == "fin":
            self.reloj.stop()
            self.estado_texto = ""
            uso = d.get("uso") or {}
            tokens = uso.get("total_tokens") or (uso.get("input_tokens", 0) + uso.get("output_tokens", 0))
            seg = time.monotonic() - self.t_inicio
            self.lbl_estado.setText(f"Listo en {seg:.0f} s" + (f" · {tokens:,} tokens".replace(",", " ") if tokens else ""))
            self.b_enviar.setText("↑")
            self.b_enviar.setToolTip("Enviar (Enter) · Shift+Enter salta de línea")
            self._marcar(self.b_enviar, "detener", False)
            self.b_enviar.setEnabled(True)
            self._actualizar_pie()
            try:
                self.iface.mapCanvas().refresh()
            except Exception:  # noqa: BLE001
                pass

    def _tic(self):
        if self.reloj.isActive():
            seg = time.monotonic() - self.t_inicio
            puntos = "•" * (1 + int(seg * 2) % 3)
            self.lbl_estado.setText(
                f"<span style='color:{self.t['acento']}'>{puntos}</span>  {_escapar(self.estado_texto or 'Trabajando…')}  "
                f"<span style='color:{self.t['suave']}'>{seg:.0f} s</span>"
            )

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
        self.medidor.reiniciar()  # la memoria se vacía; el plan es de la cuenta y se conserva
        self._actualizar_medidor()

    def abrir_ajustes(self):
        d = DialogoAjustes(self)
        if d.exec() if hasattr(d, "exec") else d.exec_():
            self.motor_firma = None  # el próximo mensaje usa los ajustes nuevos
            self.aplicar_tema()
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
        self.c_apariencia = QComboBox()
        self.c_apariencia.addItem("Oscuro (recomendado)", "oscuro")
        self.c_apariencia.addItem("Según el tema de QGIS", "qgis")
        self.c_apariencia.setCurrentIndex(max(0, self.c_apariencia.findData(ajuste("apariencia", "oscuro"))))
        f.addRow("Apariencia", self.c_apariencia)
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
        guardar("apariencia", self.c_apariencia.currentData())
        self.accept()
