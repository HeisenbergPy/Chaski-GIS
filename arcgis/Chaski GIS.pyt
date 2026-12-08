# -*- coding: utf-8 -*-
# Chaski GIS by AndeanX. Copyright (C) 2026 Team AndeanX. GPLv2+.
"""Caja de herramientas de Chaski GIS para ArcGIS Pro y ArcMap 10.x.

«Abrir chat de Chaski GIS» lee el proyecto abierto (mapa activo, capas con su origen y layouts), lo deja en
~/.chaski_gis/arcgis/contexto.json y abre la ventana de chat (chaski_chat/app.py) con un Python 3: el de ArcGIS Pro
si está, o el que encuentre. Si la ventana ya está abierta, solo le pasa el proyecto actualizado.

Este archivo corre también en ArcMap (Python 2.7): nada de f-strings ni sintaxis moderna."""
from __future__ import print_function, unicode_literals

import io
import json
import os
import subprocess
import sys
import time

import arcpy

AQUI = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(AQUI, "chaski_chat", "app.py")
CARPETA = os.path.join(os.environ.get("CHASKI_CONEXION") or os.path.join(os.path.expanduser("~"), ".chaski_gis"), "arcgis")

# variables del Python de ArcGIS que no debe heredar otro Python
VARIABLES_FUERA = ("PYTHONHOME", "PYTHONPATH", "PYTHONSTARTUP", "PYTHONEXECUTABLE", "VIRTUAL_ENV", "CONDA_PREFIX",
                   "CONDA_DEFAULT_ENV", "GDAL_DATA", "GDAL_DRIVER_PATH", "PROJ_LIB", "PROJ_DATA")  # fmt: skip


class Toolbox(object):
    def __init__(self):
        self.label = "Chaski GIS"
        self.alias = "chaski"
        self.tools = [AbrirChat]


class AbrirChat(object):
    def __init__(self):
        self.label = "Abrir chat de Chaski GIS"
        self.description = (
            "Abre el chat de Chaski GIS by AndeanX al costado de la pantalla y le cuenta qué proyecto tienes abierto. "
            "Vuelve a pulsarlo después de guardar cambios para que el chat los conozca."
        )
        self.canRunInBackground = False  # en ArcMap, el proyecto abierto (CURRENT) solo se lee en primer plano

    def getParameterInfo(self):
        return []

    def isLicensed(self):
        return True

    def execute(self, parameters, messages):
        try:
            ctx = contexto_pro() if es_pro() else contexto_arcmap()
        except Exception as e:  # noqa: BLE001
            ctx = {"programa": "pro" if es_pro() else "arcmap", "proyecto": "", "error": str(e)}
            arcpy.AddWarning("No pude leer el proyecto abierto ({0}). El chat se abre igual.".format(e))
        guardar_contexto(ctx)
        if not ctx.get("proyecto"):
            arcpy.AddWarning("El proyecto no está guardado: guárdalo para que Chaski pueda trabajar con él.")
        python = python3()
        if not python:
            arcpy.AddError(
                "No encontré un Python 3 para abrir el chat. Instala ArcGIS Pro o uv (https://docs.astral.sh/uv) "
                "y vuelve a intentarlo."
            )
            return
        if not os.path.isfile(APP):
            arcpy.AddError("Falta {0}: vuelve a descomprimir la caja de herramientas completa.".format(APP))
            return
        version = ["-3"] if os.path.basename(python).lower() == "pyw.exe" else []
        subprocess.Popen([python] + version + [APP, "--abrir"], env=entorno_limpio(), cwd=AQUI, close_fds=True,
                         creationflags=0x00000008 | 0x00000200)  # fmt: skip  (sin consola y separado de ArcGIS)
        nombre = os.path.basename(ctx.get("proyecto") or "") or "sin proyecto"
        arcpy.AddMessage("Chat de Chaski GIS abierto con «{0}» ({1} capas).".format(nombre, len(ctx.get("capas") or [])))
        arcpy.AddMessage("Chaski lee la versión guardada del proyecto: guarda (Ctrl+S) antes de pedir.")


# ------------------------------------------------------------------------------------------------ contexto
def es_pro():
    return sys.version_info[0] >= 3


def _seguro(f, defecto=None):
    try:
        return f()
    except Exception:  # noqa: BLE001
        return defecto


def _capa(l):
    if _seguro(lambda: l.isGroupLayer, False):
        return None
    tipo = "vector" if _seguro(lambda: l.isFeatureLayer, False) else "raster" if _seguro(lambda: l.isRasterLayer, False) else "otra"
    if _seguro(lambda: l.isBasemapLayer, False):
        tipo = "mapa base"
    fuente = _seguro(lambda: l.dataSource, "") if _seguro(lambda: l.supports("DATASOURCE"), False) else ""
    return {"nombre": _seguro(lambda: l.longName, None) or _seguro(lambda: l.name, "?"), "tipo": tipo, "fuente": fuente or ""}


def _crs(sr):
    if sr is None:
        return ""
    nombre = _seguro(lambda: sr.name, "") or ""
    codigo = _seguro(lambda: sr.factoryCode, 0) or 0
    return "{0} (EPSG:{1})".format(nombre, codigo) if codigo else nombre


def contexto_pro(aprx=None):
    aprx = aprx or arcpy.mp.ArcGISProject("CURRENT")
    mapas = _seguro(aprx.listMaps, []) or []
    activo = _seguro(lambda: aprx.activeMap, None) or (mapas[0] if mapas else None)
    capas = [c for c in (_capa(l) for l in (_seguro(activo.listLayers, []) if activo else [])) if c]
    return {
        "programa": "pro",
        "proyecto": _seguro(lambda: aprx.filePath, "") or "",
        "mapa": _seguro(lambda: activo.name, "") if activo else "",
        "crs": _crs(_seguro(lambda: activo.spatialReference, None)) if activo else "",
        "mapas": [_seguro(lambda m=m: m.name, "?") for m in mapas],
        "capas": capas[:80],
        "layouts": [_seguro(lambda l=l: l.name, "?") for l in (_seguro(aprx.listLayouts, []) or [])],
        "gdb": _seguro(lambda: aprx.defaultGeodatabase, "") or "",
        "carpeta": _seguro(lambda: aprx.homeFolder, "") or "",
        "hora": time.time(),
    }


def contexto_arcmap(mxd=None):
    m = arcpy.mapping
    mxd = mxd or m.MapDocument("CURRENT")
    df = _seguro(lambda: mxd.activeDataFrame, None)
    marcos = _seguro(lambda: m.ListDataFrames(mxd), []) or []
    capas = [c for c in (_capa(l) for l in (_seguro(lambda: m.ListLayers(mxd, "", df), []) or [])) if c]
    return {
        "programa": "arcmap",
        "proyecto": _seguro(lambda: mxd.filePath, "") or "",
        "mapa": _seguro(lambda: df.name, "") if df else "",
        "crs": _crs(_seguro(lambda: df.spatialReference, None)) if df else "",
        "mapas": [_seguro(lambda d=d: d.name, "?") for d in marcos],
        "capas": capas[:80],
        "layouts": ["Layout"],
        "gdb": "",
        "carpeta": "",
        "hora": time.time(),
    }


def guardar_contexto(ctx):
    if not os.path.isdir(CARPETA):
        os.makedirs(CARPETA)
    texto = json.dumps(ctx, ensure_ascii=True, indent=1)
    with io.open(os.path.join(CARPETA, "contexto.json"), "w", encoding="utf-8") as f:
        f.write(texto if isinstance(texto, type("")) else texto.decode("utf-8"))


# ------------------------------------------------------------------------------------------------- Python 3
def python3():
    """El Python de la ventana de chat: el de ArcGIS Pro (sin consola), o el que haya en la PC."""
    candidatos = []
    if es_pro():
        candidatos += [os.path.join(sys.exec_prefix, "pythonw.exe"), os.path.join(sys.exec_prefix, "python.exe")]
    pro = _carpeta_pro()
    if pro:
        env = os.path.join(pro, "bin", "Python", "envs", "arcgispro-py3")
        candidatos += [os.path.join(env, "pythonw.exe"), os.path.join(env, "python.exe")]
    for c in candidatos:
        if os.path.isfile(c):
            return c
    for nombre in ("pyw.exe", "pythonw.exe"):
        ruta = _buscar(nombre)
        if ruta and _es_python3(ruta):
            return ruta
    return None


def _carpeta_pro():
    try:
        try:
            import winreg
        except ImportError:  # Python 2.7 (ArcMap)
            import _winreg as winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\ESRI\ArcGISPro") as k:
            return winreg.QueryValueEx(k, "InstallDir")[0]
    except Exception:  # noqa: BLE001
        defecto = r"C:\Program Files\ArcGIS\Pro"
        return defecto if os.path.isdir(defecto) else None


def _buscar(nombre):
    for carpeta in os.environ.get("PATH", "").split(os.pathsep):
        ruta = os.path.join(carpeta.strip('"'), nombre)
        if os.path.isfile(ruta):
            return ruta
    return None


def _es_python3(ruta):
    if os.path.basename(ruta).lower() == "pyw.exe":
        return True  # el lanzador de Windows elige el Python 3 más nuevo
    try:
        salida = subprocess.check_output([ruta.replace("pythonw", "python"), "-c", "import sys;print(sys.version_info[0])"])
        return salida.strip() == b"3"
    except Exception:  # noqa: BLE001
        return False


def entorno_limpio():
    env = dict((k, v) for k, v in os.environ.items() if k.upper() not in VARIABLES_FUERA)
    env["PYTHONUTF8"] = str("1")
    env["PYTHONIOENCODING"] = str("utf-8")
    if not es_pro():  # Python 2.7: el entorno de un proceso hijo debe ser de str de bytes
        env = dict((str(k), str(v)) for k, v in env.items())
    return env
