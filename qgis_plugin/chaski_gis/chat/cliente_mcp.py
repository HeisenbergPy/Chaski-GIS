# Chaski GIS by AndeanX. Copyright (C) 2026 Team AndeanX. GPLv2+.
"""Cliente MCP mínimo por stdio (JSON-RPC 2.0, un mensaje por línea), sin dependencias.

Arranca el servidor Chaski GIS como proceso hijo, hace el saludo (initialize), lista herramientas y las llama.
Si el servidor se cae, la próxima llamada lo vuelve a levantar. Los errores del proceso (stderr) se guardan para
explicarle al usuario qué pasó."""

from __future__ import annotations

import collections
import itertools
import json
import subprocess
import threading
import time

from . import VERSION
from .entorno import SIN_VENTANA, entorno_limpio

PROTOCOLO = "2025-06-18"


class ErrorMCP(RuntimeError):
    pass


class ClienteMCP:
    def __init__(self, comando: list[str], env: dict | None = None, cwd: str | None = None):
        self.comando = list(comando)
        self.env_extra = dict(env or {})
        self.cwd = cwd
        self.proc: subprocess.Popen | None = None
        self.pendientes: dict[int, dict] = {}
        self.ids = itertools.count(1)
        self.cerrojo = threading.Lock()
        self.stderr = collections.deque(maxlen=200)
        self.info: dict = {}
        self.instrucciones = ""

    # ------------------------------------------------------------------------------------------ ciclo de vida
    def vivo(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def iniciar(self, timeout: float = 600):
        """timeout largo: la primera vez uvx descarga e instala dependencias (puede tardar varios minutos)."""
        self.cerrar()
        self.stderr.clear()
        try:
            self.proc = subprocess.Popen(
                self.comando,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=entorno_limpio(self.env_extra),
                cwd=self.cwd,
                creationflags=SIN_VENTANA,
            )
        except OSError as e:
            raise ErrorMCP(f"No pude arrancar el servidor ({self.comando[0]}): {e}") from e
        threading.Thread(target=self._leer_salida, args=(self.proc,), daemon=True).start()
        threading.Thread(target=self._leer_errores, args=(self.proc,), daemon=True).start()
        r = self._pedir(
            "initialize",
            {"protocolVersion": PROTOCOLO, "capabilities": {}, "clientInfo": {"name": "Chaski GIS (chat de QGIS)", "version": VERSION}},
            timeout,
        )
        self.info = r.get("serverInfo") or {}
        self.instrucciones = r.get("instructions") or ""
        self._enviar({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return r

    def cerrar(self):
        p, self.proc = self.proc, None
        if p is None:
            return
        try:
            p.stdin.close()
        except OSError:
            pass
        try:
            p.terminate()
            p.wait(timeout=3)
        except Exception:  # noqa: BLE001
            try:
                p.kill()
            except OSError:
                pass
        for espera in list(self.pendientes.values()):
            espera["error"] = {"message": "el servidor se cerró"}
            espera["evento"].set()

    def ultimo_error(self, lineas: int = 12) -> str:
        return "\n".join(list(self.stderr)[-lineas:])

    # ------------------------------------------------------------------------------------------- operaciones
    def herramientas(self, timeout: float = 120) -> list[dict]:
        todas, cursor = [], None
        while True:
            r = self._pedir("tools/list", {"cursor": cursor} if cursor else {}, timeout)
            todas += r.get("tools") or []
            cursor = r.get("nextCursor")
            if not cursor:
                return todas

    def llamar(self, nombre: str, argumentos: dict, timeout: float = 1800) -> dict:
        """Devuelve el resultado MCP: {'content': [...], 'isError': bool}."""
        return self._pedir("tools/call", {"name": nombre, "arguments": argumentos or {}}, timeout)

    # ------------------------------------------------------------------------------------------------ interno
    def _enviar(self, msg: dict):
        if not self.vivo():
            raise ErrorMCP("El servidor de Chaski GIS no está corriendo." + self._pista())
        datos = (json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8")
        with self.cerrojo:
            try:
                self.proc.stdin.write(datos)
                self.proc.stdin.flush()
            except OSError as e:
                raise ErrorMCP(f"Se perdió la conexión con el servidor: {e}" + self._pista()) from e

    def _pedir(self, metodo: str, params: dict, timeout: float) -> dict:
        ident = next(self.ids)
        espera = {"evento": threading.Event(), "resultado": None, "error": None}
        self.pendientes[ident] = espera
        try:
            self._enviar({"jsonrpc": "2.0", "id": ident, "method": metodo, "params": params})
            limite = time.monotonic() + timeout
            while not espera["evento"].wait(0.25):
                if not self.vivo():
                    raise ErrorMCP("El servidor de Chaski GIS se cerró." + self._pista())
                if time.monotonic() > limite:
                    try:
                        self._enviar({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": ident}})
                    except ErrorMCP:
                        pass
                    raise ErrorMCP(f"El servidor no respondió '{metodo}' en {timeout:.0f} s")
            if espera["error"]:
                raise ErrorMCP(str(espera["error"].get("message") or espera["error"]))
            return espera["resultado"] or {}
        finally:
            self.pendientes.pop(ident, None)

    def _pista(self) -> str:
        t = self.ultimo_error(6)
        return f"\nÚltimos mensajes del servidor:\n{t}" if t else ""

    def _leer_salida(self, proc):
        for linea in iter(proc.stdout.readline, b""):
            try:
                msg = json.loads(linea.decode("utf-8", errors="replace"))
            except ValueError:
                self.stderr.append(linea.decode("utf-8", errors="replace").rstrip())
                continue
            if not isinstance(msg, dict):
                continue
            if "id" in msg and ("result" in msg or "error" in msg) and "method" not in msg:
                espera = self.pendientes.get(msg["id"])
                if espera:
                    espera["resultado"], espera["error"] = msg.get("result"), msg.get("error")
                    espera["evento"].set()
            elif "id" in msg and "method" in msg:
                self._responder_peticion(msg)
            # las notificaciones (logs, progreso) se ignoran

    def _responder_peticion(self, msg: dict):
        """Peticiones que hace el servidor al cliente (ping, roots). Lo demás se rechaza con educación."""
        if msg["method"] == "ping":
            r = {"jsonrpc": "2.0", "id": msg["id"], "result": {}}
        elif msg["method"] == "roots/list":
            r = {"jsonrpc": "2.0", "id": msg["id"], "result": {"roots": []}}
        else:
            r = {"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": "No disponible en el chat de QGIS"}}
        try:
            self._enviar(r)
        except ErrorMCP:
            pass

    def _leer_errores(self, proc):
        for linea in iter(proc.stderr.readline, b""):
            self.stderr.append(linea.decode("utf-8", errors="replace").rstrip())
