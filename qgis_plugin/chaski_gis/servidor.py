# Chaski GIS by AndeanX. Copyright (C) 2026 Team AndeanX. GPLv2+.
"""Canal local entre QGIS y el servidor MCP: JSON por líneas sobre TCP, solo en 127.0.0.1 y con clave.

Usa QTcpServer, así cada orden se ejecuta en el hilo principal de QGIS (seguro para tocar capas y mapa)."""

import hmac
import json
import os
import secrets
import traceback
from pathlib import Path

from qgis.PyQt.QtCore import QObject
from qgis.PyQt.QtNetwork import QHostAddress, QTcpServer

CARPETA = Path(os.environ.get("CHASKI_CONEXION", Path.home() / ".chaski_gis"))
MAX_BYTES = 64 * 1024 * 1024


def datos_conexion(puerto):
    CARPETA.mkdir(parents=True, exist_ok=True)
    f = CARPETA / "conexion.json"
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    if not d.get("token"):
        d["token"] = secrets.token_urlsafe(24)
    d["puerto"] = int(puerto)
    f.write_text(json.dumps(d), encoding="utf-8")
    return d


class ServidorChaski(QObject):
    def __init__(self, despachar, puerto=9878, parent=None):
        super().__init__(parent)
        self.despachar = despachar
        self.puerto = int(puerto)
        self.srv = QTcpServer(self)
        self.srv.newConnection.connect(self._nueva)
        self.buffers = {}
        self.token = None

    def iniciar(self):
        self.token = datos_conexion(self.puerto)["token"]
        if not self.srv.listen(QHostAddress("127.0.0.1"), self.puerto):
            raise RuntimeError(f"No se pudo abrir el puerto {self.puerto}: {self.srv.errorString()}")

    def activo(self):
        return self.srv.isListening()

    def detener(self):
        for s in list(self.buffers):
            s.abort()
        self.buffers.clear()
        self.srv.close()

    def _nueva(self):
        while self.srv.hasPendingConnections():
            s = self.srv.nextPendingConnection()
            self.buffers[s] = b""
            s.readyRead.connect(lambda s=s: self._leer(s))
            s.disconnected.connect(lambda s=s: self._fin(s))

    def _fin(self, s):
        self.buffers.pop(s, None)
        s.deleteLater()

    def _leer(self, s):
        if s not in self.buffers:
            return
        self.buffers[s] += bytes(s.readAll())
        if len(self.buffers[s]) > MAX_BYTES:
            s.abort()
            return
        while b"\n" in self.buffers.get(s, b""):
            linea, resto = self.buffers[s].split(b"\n", 1)
            self.buffers[s] = resto
            self._procesar(s, linea)

    def _procesar(self, s, linea):
        ident = None
        try:
            msg = json.loads(linea.decode("utf-8"))
            ident = msg.get("id")
            if not hmac.compare_digest(str(msg.get("token", "")), str(self.token)):
                raise PermissionError("Clave incorrecta")
            res = {"id": ident, "ok": True, "resultado": self.despachar(msg["cmd"], msg.get("args") or {})}
        except Exception as e:  # noqa: BLE001
            res = {"id": ident, "ok": False, "error": f"{type(e).__name__}: {e}", "detalle": traceback.format_exc()[-2500:]}
        s.write((json.dumps(res, ensure_ascii=False, default=str) + "\n").encode("utf-8"))
        s.flush()
