"""Puentes: elección de programa, QGIS sin conexión y el trabajador arcpy persistente (con un arcpy simulado, así
corre en cualquier PC sin ArcGIS)."""

import json
import sys
import textwrap

import pytest

from chaski_gis import puentes

ARCPY_FALSO = textwrap.dedent('''
    import time, os

    class _Env(object):
        overwriteOutput = True
        workspace = None

    env = _Env()

    def GetInstallInfo():
        return {"ProductName": "Falso", "Version": "0.0"}

    def ProductInfo():
        return "ArcInfo"

    def CheckExtension(e):
        return "Available"

    def ListTools(patron="*"):
        return ["Buffer_analysis", "Slope_sa", "Dormir_prueba"]

    def GetMessages():
        return "ok"

    class _Res(object):
        outputCount = 1
        def __init__(self, v): self.v = v
        def getOutput(self, i): return self.v

    def Dormir(segundos):
        """Dormir(segundos) herramienta de prueba"""
        time.sleep(segundos)
        return _Res("despierto")

    def Morir():
        os._exit(3)

    def Ruidosa():
        print("arcpy imprimió esto y no debe romper la respuesta")
        return _Res("bien")
''')


@pytest.fixture()
def trabajador(tmp_path, monkeypatch):
    (tmp_path / "arcpy.py").write_text(ARCPY_FALSO, encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    t = puentes.Trabajador("ArcGIS de prueba", lambda: sys.executable)
    yield t
    t.cerrar()


def test_trabajador_persistente(trabajador):
    assert trabajador.llamar("estado")["producto"] == "Falso"
    pid = trabajador.proc.pid
    assert trabajador.llamar("herramienta", nombre="Ruidosa")["salidas"] == ["bien"]
    assert trabajador.llamar("buscar", texto="slope")["herramientas"] == ["Slope_sa"]
    assert trabajador.proc.pid == pid, "debe reutilizar el mismo proceso"


def test_trabajador_sobrevive_errores(trabajador):
    with pytest.raises(RuntimeError, match="AttributeError"):
        trabajador.llamar("herramienta", nombre="NoExiste")
    assert trabajador.llamar("ping")["ok"] is True


def test_trabajador_se_reinicia_si_muere(trabajador):
    trabajador.llamar("ping")
    with pytest.raises(RuntimeError, match="se cerró"):
        trabajador.llamar("herramienta", nombre="Morir")
    assert trabajador.llamar("ping")["ok"] is True  # arranca otro proceso solo


def test_trabajador_corta_ordenes_colgadas(trabajador):
    trabajador.llamar("ping")
    with pytest.raises(TimeoutError):
        trabajador.llamar("herramienta", timeout=2, nombre="Dormir", parametros=[30])
    assert trabajador.llamar("herramienta", nombre="Dormir", parametros=[0])["salidas"] == ["despierto"]


def test_codigo_libre_bloqueado(trabajador, monkeypatch):
    monkeypatch.delenv("CHASKI_PERMITIR_PYTHON", raising=False)
    with pytest.raises(RuntimeError, match="desactivado"):
        trabajador.llamar("python", codigo="resultado = 1")


def test_programa_para():
    assert puentes.programa_para("D:/mapas/x.MXD", None) == "arcmap"
    assert puentes.programa_para(None, "ArcGIS Pro") == "pro"
    assert puentes.programa_para("x.aprx", "arcmap") == "arcmap"
    with pytest.raises(ValueError):
        puentes.programa_para(None, "qgis")


def test_qgis_sin_conexion(tmp_path, monkeypatch):
    monkeypatch.setattr("chaski_gis.puentes.conexion_qgis", lambda: None)
    with pytest.raises(puentes.QGISNoConectado, match="abre QGIS"):
        puentes.qgis("ping")
    monkeypatch.setattr("chaski_gis.puentes.conexion_qgis", lambda: {"puerto": 1, "token": "x"})
    with pytest.raises(puentes.QGISNoConectado, match="no responde"):
        puentes.qgis("ping")


def test_trabajador_compatible_con_python2():
    """El trabajador también corre en ArcMap (Python 2.7): no debe usar f-strings ni anotaciones."""
    import ast
    import pathlib

    codigo = (pathlib.Path(puentes.__file__).with_name("arcgis_trabajador.py")).read_text(encoding="utf-8")
    arbol = ast.parse(codigo)
    assert not [n for n in ast.walk(arbol) if isinstance(n, ast.JoinedStr)], "f-strings no existen en Python 2.7"
    assert not [
        n
        for n in ast.walk(arbol)
        if isinstance(n, (ast.AnnAssign,)) or (isinstance(n, ast.FunctionDef) and (n.returns or any(a.annotation for a in n.args.args)))
    ]
    assert "nonlocal" not in codigo and ":=" not in codigo
    json.dumps({"ok": True})


def test_trabajador_se_cierra_si_no_se_usa(tmp_path, monkeypatch):
    import time

    (tmp_path / "arcpy.py").write_text(ARCPY_FALSO, encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    monkeypatch.setenv("CHASKI_ARCGIS_INACTIVO", str(2 / 60))  # 2 segundos
    t = puentes.Trabajador("ArcGIS de prueba", lambda: sys.executable)
    try:
        t.llamar("ping")
        assert t.vivo()
        for _ in range(20):
            if not t.vivo():
                break
            time.sleep(0.5)
        assert not t.vivo(), "debió cerrarse solo para liberar la licencia"
        assert t.llamar("ping")["ok"] is True  # y vuelve a abrir cuando se necesita
    finally:
        t.cerrar()
