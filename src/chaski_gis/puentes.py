"""Puentes hacia los programas de escritorio.

QGIS: se conecta al complemento "Chaski GIS" que corre dentro de QGIS (solo 127.0.0.1, con clave).
ArcGIS Pro y ArcMap 10.x: un trabajador arcpy persistente por programa (carga arcpy una sola vez, se reinicia solo si
se cae y se corta si una orden se pasa del tiempo). Trabaja sobre archivos y copias de los proyectos.
"""

from __future__ import annotations

import atexit
import json
import os
import queue
import shutil
import socket
import subprocess
import threading
import time
import uuid
from pathlib import Path

from .config import conexion_qgis

MARCA = "@@CHASKI@@"


class QGISNoConectado(RuntimeError):
    pass


def qgis(cmd: str, timeout: float = 1800, **args):
    conf = conexion_qgis()
    if not conf:
        raise QGISNoConectado("QGIS no está conectado: abre QGIS y pulsa el botón de Chaski GIS (complemento) para conectarlo")
    try:
        s = socket.create_connection(("127.0.0.1", int(conf["puerto"])), timeout=5)
    except OSError:
        raise QGISNoConectado("QGIS no responde: ábrelo y activa Chaski GIS con su botón en la barra de herramientas") from None
    with s:
        s.settimeout(timeout)
        msg = {"token": conf["token"], "id": uuid.uuid4().hex[:8], "cmd": cmd, "args": {k: v for k, v in args.items() if v is not None}}
        s.sendall((json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8"))
        buf = bytearray()
        try:
            while not buf.endswith(b"\n"):
                parte = s.recv(1 << 16)
                if not parte:
                    break
                buf += parte
        except TimeoutError:
            raise TimeoutError(f"QGIS no terminó '{cmd}' en {timeout:.0f} s (sigue trabajando; revisa QGIS)") from None
    if not buf:
        raise QGISNoConectado("QGIS cerró la conexión sin responder (¿se cerró QGIS o se desactivó Chaski?)")
    r = json.loads(buf.decode("utf-8"))
    if not r.get("ok"):
        raise RuntimeError(r.get("error", "Error en QGIS"))
    return r["resultado"]


# --------------------------------------------------------------------------------------- ArcGIS Pro y ArcMap
def ruta_arcgis_pro() -> Path | None:
    """Python de ArcGIS Pro (propy.bat) o CHASKI_ARCGIS_PYTHON."""
    v = os.environ.get("CHASKI_ARCGIS_PYTHON")
    if v and Path(v).exists():
        return Path(v)
    for base in (os.environ.get("ProgramFiles", r"C:\Program Files"), r"C:\Program Files"):
        p = Path(base) / "ArcGIS" / "Pro" / "bin" / "Python" / "Scripts" / "propy.bat"
        if p.exists():
            return p
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\ESRI\ArcGISPro") as k:
            p = Path(winreg.QueryValueEx(k, "InstallDir")[0]) / "bin" / "Python" / "Scripts" / "propy.bat"
            if p.exists():
                return p
    except OSError:
        pass
    return None


def ruta_arcmap() -> Path | None:
    """Python 2.7 de ArcMap 10.x (C:\\Python27\\ArcGIS10.x) o CHASKI_ARCMAP_PYTHON. Prefiere el de 64 bits si existe."""
    v = os.environ.get("CHASKI_ARCMAP_PYTHON")
    if v and Path(v).exists():
        return Path(v)
    raiz = Path(r"C:\Python27")
    if not raiz.is_dir():
        return None
    cand = sorted(raiz.glob("ArcGISx64*/python.exe"), reverse=True) + sorted(raiz.glob("ArcGIS10*/python.exe"), reverse=True)
    return cand[0] if cand else None


def ruta_arcgis() -> Path | None:  # compatibilidad
    return ruta_arcgis_pro()


class Trabajador:
    """Proceso arcpy de larga vida. Una orden a la vez; respuestas marcadas para separarlas de lo que imprima arcpy."""

    def __init__(self, nombre: str, localizar):
        self.nombre, self.localizar = nombre, localizar
        self.proc: subprocess.Popen | None = None
        self.cola: queue.Queue = queue.Queue()
        self.ruido: list[str] = []
        self.candado = threading.Lock()
        self.ultimo_uso = 0.0
        # sin uso por un rato se cierra solo: libera la licencia de ArcGIS y la memoria (CHASKI_ARCGIS_INACTIVO, minutos)
        self.inactivo_max = float(os.environ.get("CHASKI_ARCGIS_INACTIVO", "15")) * 60
        threading.Thread(target=self._vigilar, daemon=True).start()

    def _vigilar(self):
        while True:
            time.sleep(min(30, max(1, self.inactivo_max / 4)))
            if self.vivo() and time.time() - self.ultimo_uso > self.inactivo_max and self.candado.acquire(blocking=False):
                try:
                    self.cerrar()
                finally:
                    self.candado.release()

    def _iniciar(self, espera: float = 240):
        py = self.localizar()
        if not py:
            raise RuntimeError(f"No encontré {self.nombre} en esta PC")
        script = str(Path(__file__).with_name("arcgis_trabajador.py"))
        cmd = [str(py), "-u", script, "--servidor"]
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        self.proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.cola = queue.Queue()
        self.ruido = []
        threading.Thread(target=self._leer, args=(self.proc, self.cola), daemon=True).start()
        r = self._esperar(espera)
        if not r.get("listo"):
            raise RuntimeError(f"{self.nombre} no arrancó: {r}")

    def _leer(self, proc, cola):
        for crudo in iter(proc.stdout.readline, b""):
            linea = crudo.decode("utf-8", "replace").rstrip("\r\n")
            if linea.startswith(MARCA):
                try:
                    cola.put(json.loads(linea[len(MARCA) :]))
                except ValueError:
                    cola.put({"ok": False, "error": f"Respuesta ilegible: {linea[:300]}"})
            elif linea.strip():
                self.ruido = (self.ruido + [linea])[-40:]
        cola.put(None)  # el proceso terminó

    def _esperar(self, timeout: float):
        try:
            r = self.cola.get(timeout=timeout)
        except queue.Empty:
            self.cerrar()
            raise TimeoutError(f"{self.nombre} no respondió en {timeout:.0f} s; se reinició el trabajador") from None
        if r is None:
            self.proc = None
            raise RuntimeError(f"{self.nombre} se cerró inesperadamente. Últimas líneas: {' | '.join(self.ruido[-5:])}")
        return r

    def vivo(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def llamar(self, cmd: str, timeout: float = 3600, **args):
        with self.candado:
            self.ultimo_uso = time.time()
            for intento in (1, 2):
                if not self.vivo():
                    self._iniciar()
                ident = uuid.uuid4().hex[:8]
                try:
                    self.proc.stdin.write((json.dumps({"id": ident, "cmd": cmd, "args": args}, ensure_ascii=True) + "\n").encode("utf-8"))
                    self.proc.stdin.flush()
                except OSError:
                    self.proc = None
                    if intento == 2:
                        raise
                    continue  # el proceso murió entre órdenes: se reinicia una vez
                r = self._esperar(timeout)
                self.ultimo_uso = time.time()
                if not r.get("ok"):
                    raise RuntimeError(r.get("error", f"Error en {self.nombre}"))
                return r["resultado"]

    def cerrar(self):
        p, self.proc = self.proc, None
        if p and p.poll() is None:
            try:
                p.stdin.write(b'{"cmd": "salir"}\n')
                p.stdin.flush()
                p.wait(5)
            except Exception:  # noqa: BLE001
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)


TRABAJADORES = {"pro": Trabajador("ArcGIS Pro", ruta_arcgis_pro), "arcmap": Trabajador("ArcMap", ruta_arcmap)}


@atexit.register
def _cerrar_todos():
    for t in TRABAJADORES.values():
        t.cerrar()


def programa_para(ruta: str | None, programa: str | None) -> str:
    """Elige el programa: el que se pide, o por la extensión (.mxd = ArcMap), o el que esté instalado."""
    if programa:
        p = programa.lower().replace(" ", "")
        if p in ("pro", "arcgispro"):
            return "pro"
        if p in ("arcmap", "map", "desktop", "arcgisdesktop", "10.8"):
            return "arcmap"
        raise ValueError("programa: 'pro' o 'arcmap'")
    if ruta and str(ruta).lower().endswith(".mxd"):
        return "arcmap"
    return "pro" if ruta_arcgis_pro() else "arcmap"


def arcgis(cmd: str, timeout: float = 3600, programa: str | None = None, **args):
    return TRABAJADORES[programa_para(args.get("aprx"), programa)].llamar(cmd, timeout, **args)


def arcgis_disponible() -> dict:
    return {"pro": str(ruta_arcgis_pro() or "no encontrado"), "arcmap": str(ruta_arcmap() or "no encontrado")}


def qgis_instalado() -> list[str]:
    raiz = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
    return (
        sorted(p.name for p in raiz.glob("QGIS*"))
        + (["OSGeo4W"] if Path(r"C:\OSGeo4W").exists() else [])
        + ([shutil.which("qgis")] if shutil.which("qgis") else [])
    )
