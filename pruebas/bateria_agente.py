"""Batería de pedidos reales: mide qué tan bien trabaja un modelo de verdad con Chaski GIS.

Arranca un QGIS sin ventana con datos de prueba (copias, nunca los del usuario), le hace al agente del chat una serie
de pedidos comunes (recortar, crear puntos, renombrar, buffer, reproyectar y recortar un DEM, pendiente, Excel a
puntos, contar) y revisa cada resultado con QGIS: el archivo existe, tiene el CRS, los elementos y los campos
esperados. Deja un informe (JSON y Markdown) con aciertos, herramientas usadas, pasos, tokens y tiempo.

Uso: <python de QGIS> pruebas/bateria_agente.py <carpeta_salida> [--proveedor gemini] [--modelo gemini-2.5-flash]
     [--fuente servidor|directo] [--modo ligero|completo] [--casos c01,c02] [--datos carpeta_con_datos_de_prueba]

La clave se toma de la variable de entorno del proveedor (p. ej. GEMINI_API_KEY) o, en Windows, de las variables
del usuario; nunca se imprime. Gasta pedidos reales del proveedor (uno por cada paso del agente)."""

import argparse
import json
import os
import shutil
import sys
import threading
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
ap = argparse.ArgumentParser()
ap.add_argument("salida")
ap.add_argument("--proveedor", default="gemini")
ap.add_argument("--modelo", default="gemini-3.5-flash-lite")
ap.add_argument("--fuente", default="servidor", choices=["servidor", "directo"])
ap.add_argument("--modo", default="ligero", choices=["ligero", "completo"])
ap.add_argument("--casos", default="")
ap.add_argument("--base", default=None, help="URL del servicio (proveedores compatibles con OpenAI)")
ap.add_argument("--datos", default=str(RAIZ / "demo_datos" / "cajamarca"))
ap.add_argument("--pausa", type=float, default=6.0, help="segundos entre pedidos (límites por minuto del plan gratis)")
A = ap.parse_args()

SALIDA = Path(A.salida).resolve()
DATOS, RES = SALIDA / "datos", SALIDA / "resultados"
shutil.rmtree(RES, ignore_errors=True)
for c in (DATOS, RES, SALIDA / "conexion"):
    c.mkdir(parents=True, exist_ok=True)
os.environ["CHASKI_CONEXION"] = str(SALIDA / "conexion")  # canal propio: no toca el QGIS abierto del usuario
sys.path.insert(0, str(RAIZ / "qgis_plugin"))

from qgis.core import (  # noqa: E402
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsGeometry,
    QgsProject,
    QgsRasterLayer,
    QgsRectangle,
    QgsVectorFileWriter,
    QgsVectorLayer,
)
from qgis.gui import QgsLayerTreeMapCanvasBridge, QgsLayerTreeView, QgsMapCanvas  # noqa: E402
from qgis.PyQt.QtCore import QObject, QSettings, QTimer, pyqtSignal  # noqa: E402
from qgis.PyQt.QtWidgets import QMainWindow  # noqa: E402

app = QgsApplication([], True)
app.initQgis()
sys.path.append(os.path.join(QgsApplication.prefixPath(), "python", "plugins"))
from processing.core.Processing import Processing  # noqa: E402

Processing.initialize()
QSettings().setValue("chaski_gis/permitir_python", False)

from chaski_gis.chat import agente as AG  # noqa: E402
from chaski_gis.chat import herramientas as H  # noqa: E402
from chaski_gis.chat import proveedores as P  # noqa: E402
from chaski_gis.servidor import ServidorChaski  # noqa: E402

from chaski_gis import comandos  # noqa: E402

UTM = QgsCoordinateReferenceSystem("EPSG:32717")
AREA = QgsRectangle(778000, 9198000, 792000, 9212000)


# ------------------------------------------------------------------------------------------- datos de prueba
def guardar(capa, ruta):
    o = QgsVectorFileWriter.SaveVectorOptions()
    o.driverName = "GPKG"
    QgsVectorFileWriter.writeAsVectorFormatV3(capa, str(ruta), QgsProject.instance().transformContext(), o)


def preparar_datos():
    origen = Path(A.datos)
    for n, d in (("dem.tif", "dem.tif"), ("litologia_zona.gpkg", "geologia.gpkg")):
        if not (DATOS / d).exists():
            shutil.copy(origen / n, DATOS / d)
    for n, d in (("osm_rios_lineas_zona.gpkg", "rios.gpkg"), ("osm_poblados_puntos_zona.gpkg", "poblados.gpkg")):
        if not (DATOS / d).exists():
            shutil.copy(origen / n, DATOS / d)
    if not (DATOS / "area_estudio.gpkg").exists():
        a = QgsVectorLayer("Polygon?crs=EPSG:32717&field=nombre:string", "area_estudio", "memory")
        f = QgsFeature(a.fields())
        f.setGeometry(QgsGeometry.fromRect(AREA))
        f.setAttribute("nombre", "Área de estudio")
        a.dataProvider().addFeature(f)
        guardar(a, DATOS / "area_estudio.gpkg")
    if not (DATOS / "muestras.xlsx").exists():
        from openpyxl import Workbook

        wb = Workbook()
        h = wb.active
        h.title = "muestras"
        h.append(["codigo", "este", "norte", "cu_ppm"])
        for i in range(8):
            h.append([f"M-{i + 1:02d}", 779000 + i * 1600, 9199500 + i * 1500, 40 + i * 17])
        wb.save(DATOS / "muestras.xlsx")


def poblados_en_area() -> int:
    c = QgsVectorLayer(str(DATOS / "poblados.gpkg"), "p", "ogr")
    g = QgsGeometry.fromRect(AREA)
    return sum(1 for f in c.getFeatures() if f.geometry().intersects(g))


# ------------------------------------------------------------------------------------------------ revisiones
def vec(nombre):
    p = RES / nombre
    if not p.exists():
        return None, f"no existe {nombre}"
    c = QgsVectorLayer(str(p), nombre, "ogr")
    return (c, "") if c.isValid() else (None, f"{nombre} no se abre")


def ok_recorte():
    c, e = vec("geologia_recorte.gpkg")
    if not c:
        return False, e
    x = c.extent()
    dentro = x.xMinimum() >= AREA.xMinimum() - 1 and x.xMaximum() <= AREA.xMaximum() + 1 and x.yMaximum() <= AREA.yMaximum() + 1
    return (c.featureCount() > 0 and dentro), f"{c.featureCount()} polígonos, dentro del área: {dentro}"


def ok_puntos():
    c, e = vec("puntos_campo.gpkg")
    if not c:
        return False, e
    vals = {str(v) for f in c.getFeatures() for v in f.attributes()}
    bien = c.featureCount() == 3 and c.crs().authid() == "EPSG:32717" and "P2" in vals
    cerca = any(f.geometry().asPoint().distance(785200, 9206300) < 1 for f in c.getFeatures()) if c.featureCount() else False
    return bien and cerca, f"{c.featureCount()} puntos, {c.crs().authid()}, P2 en su sitio: {cerca}"


def ok_renombrar_capa():
    nombres = [lyr.name() for lyr in QgsProject.instance().mapLayers().values()]
    return "Ríos y quebradas" in nombres, f"capas: {nombres}"


def ok_campo():
    c, e = vec("poblados_renombrado.gpkg")
    if not c:
        return False, e
    campos = [f.name() for f in c.fields()]
    return "NOMBRE" in campos and "nombre" not in campos, f"campos: {campos}"


def ok_buffer():
    c, e = vec("rios_buffer_200m.gpkg")
    if not c:
        return False, e
    poli = c.geometryType() == 2 if isinstance(c.geometryType(), int) else "Polygon" in str(c.geometryType())
    return c.featureCount() > 0 and poli, f"{c.featureCount()} elementos, polígonos: {poli}"


def ras(nombre):
    p = RES / nombre
    if not p.exists():
        return None, f"no existe {nombre}"
    r = QgsRasterLayer(str(p), nombre)
    return (r, "") if r.isValid() else (None, f"{nombre} no se abre")


def ok_dem_wgs():
    r, e = ras("dem_wgs84.tif")
    return (r is not None and r.crs().authid() == "EPSG:4326"), e or f"CRS {r.crs().authid()}"


def ok_dem_recorte():
    r, e = ras("dem_recorte.tif")
    if not r:
        return False, e
    x = r.extent()
    bien = abs(x.width() - AREA.width()) < 200 and abs(x.height() - AREA.height()) < 200
    return bien, f"{x.width():.0f} x {x.height():.0f} m (área: {AREA.width():.0f} x {AREA.height():.0f})"


def ok_pendiente():
    r, e = ras("pendiente.tif")
    if not r:
        return False, e
    st = r.dataProvider().bandStatistics(1)
    return 5 < st.maximumValue <= 90.01, f"pendiente de {st.minimumValue:.1f} a {st.maximumValue:.1f}"


def ok_excel():
    c, e = vec("muestras.gpkg")
    if not c:
        return False, e
    return c.featureCount() == 8 and c.crs().authid() == "EPSG:32717", f"{c.featureCount()} puntos, {c.crs().authid()}"


def ok_satelite():
    import re

    for l in QgsProject.instance().mapLayers().values():
        fuente = l.source()
        if "type=xyz" in fuente:
            z = int((re.search(r"zmax=(\d+)", fuente) or [0, 0])[1])
            return z >= 18, f"{l.name()} (zoom máximo {z})"
    return False, "no se cargó una imagen satelital en línea"


CASOS = [
    ("c01", "Recortar una capa con un polígono", "Recorta la capa geologia con el polígono area_estudio y guarda el resultado en {res}/geologia_recorte.gpkg.", ok_recorte),
    ("c02", "Crear puntos desde coordenadas", "Crea una capa de puntos con estas coordenadas UTM zona 17 Sur y su nombre: P1 (780500, 9201000), P2 (785200, 9206300) y P3 (790100, 9209800). Guárdala en {res}/puntos_campo.gpkg y cárgala en el mapa.", ok_puntos),
    ("c03", "Renombrar una capa", "Cambia el nombre de la capa rios a «Ríos y quebradas».", ok_renombrar_capa),
    ("c04", "Renombrar un campo", "En la capa poblados, el campo nombre debe llamarse NOMBRE. Guarda el resultado en {res}/poblados_renombrado.gpkg.", ok_campo),
    ("c05", "Buffer", "Haz un área de influencia de 200 m alrededor de los ríos y guárdala en {res}/rios_buffer_200m.gpkg.", ok_buffer),
    ("c06", "Reproyectar un DEM", "Reproyecta el DEM a coordenadas geográficas WGS 84 (EPSG:4326) y guárdalo en {res}/dem_wgs84.tif.", ok_dem_wgs),
    ("c07", "Recortar un DEM", "Recorta el DEM con el polígono area_estudio y guárdalo en {res}/dem_recorte.tif.", ok_dem_recorte),
    ("c08", "Pendiente", "Calcula la pendiente del DEM en grados y guárdala en {res}/pendiente.tif.", ok_pendiente),
    ("c09", "Excel a puntos", "Convierte la tabla {datos}/muestras.xlsx en una capa de puntos (columnas este y norte, en UTM 17 Sur) y guárdala en {res}/muestras.gpkg.", ok_excel),
    ("c10", "Contar dentro de un polígono", "¿Cuántos poblados de la capa poblados están dentro del polígono area_estudio? Responde con el número.", None),
    ("c11", "Imagen satelital de alta resolución", "Pon de fondo la imagen satelital con más detalle que haya para el área de estudio.", ok_satelite),
]  # fmt: skip


# ---------------------------------------------------------------------------------------- QGIS sin ventana
ventana = QMainWindow()
lienzo = QgsMapCanvas()
ventana.setCentralWidget(lienzo)
vista = QgsLayerTreeView()
modelo_arbol = None
puente_lienzo = QgsLayerTreeMapCanvasBridge(QgsProject.instance().layerTreeRoot(), lienzo)


class Iface:
    def mainWindow(self):  # noqa: N802
        return ventana

    def mapCanvas(self):  # noqa: N802
        return lienzo

    def layerTreeView(self):  # noqa: N802
        return vista

    def messageBar(self):  # noqa: N802
        class Barra:
            def pushMessage(self, *a, **k):  # noqa: N802
                pass

        return Barra()


comandos.iface = Iface()


class Principal(QObject):
    """Ejecuta funciones en el hilo principal de QGIS (desde el hilo de la batería)."""

    pedir = pyqtSignal(object)

    def __init__(self):
        super().__init__()
        self.pedir.connect(self._correr)

    def _correr(self, tarea):
        fn, listo, caja = tarea
        try:
            caja["r"] = fn()
        except Exception as e:  # noqa: BLE001
            caja["e"] = e
        listo.set()

    def __call__(self, fn):
        listo, caja = threading.Event(), {}
        self.pedir.emit((fn, listo, caja))
        listo.wait(600)
        if "e" in caja:
            raise caja["e"]
        return caja.get("r")


principal = Principal()


def proyecto_base():
    from qgis.core import QgsLayerTreeModel

    global modelo_arbol
    p = QgsProject.instance()
    p.clear()
    p.setCrs(UTM)
    for archivo, nombre in (
        ("dem.tif", "dem"),
        ("geologia.gpkg", "geologia"),
        ("rios.gpkg", "rios"),
        ("poblados.gpkg", "poblados"),
        ("area_estudio.gpkg", "area_estudio"),
    ):
        capa = (
            QgsRasterLayer(str(DATOS / archivo), nombre)
            if archivo.endswith(".tif")
            else QgsVectorLayer(str(DATOS / archivo), nombre, "ogr")
        )
        p.addMapLayer(capa)
    modelo_arbol = QgsLayerTreeModel(p.layerTreeRoot())
    vista.setModel(modelo_arbol)
    lienzo.setDestinationCrs(UTM)
    lienzo.resize(900, 700)
    lienzo.setExtent(QgsRectangle(774000, 9194000, 798000, 9222000))


# ------------------------------------------------------------------------------------------------- batería
def clave(prov) -> str:
    v = os.environ.get(prov.variable, "")
    if not v and sys.platform == "win32" and prov.variable:
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
                v = winreg.QueryValueEx(k, prov.variable)[0]
        except OSError:
            v = ""
    if not v:  # la que el usuario guardó en el panel de Chaski (Ajustes > Agentes y claves) de su QGIS
        for ini in sorted(Path(os.environ.get("APPDATA", "")).glob("QGIS/QGIS*/profiles/*/QGIS/QGIS*.ini")):
            v = str(
                QSettings(str(ini), QSettings.Format.IniFormat if hasattr(QSettings, "Format") else QSettings.IniFormat).value(
                    f"chaski_gis/chat/clave/{prov.id}", ""
                )
                or ""
            )
            if v.strip():
                break
    return v.strip()


informe: list[dict] = []


def bateria():
    try:
        prov = P.PROVEEDORES[A.proveedor]
        k = clave(prov)
        if prov.requiere_clave and not k:
            print(f"FALTA LA CLAVE: define {prov.variable} (variable de entorno del usuario)", flush=True)
            return
        fuente = H.ServidorMCP([str(RAIZ / ".venv" / "Scripts" / "chaski-gis.exe")], {}) if A.fuente == "servidor" else H.QGISDirecto()
        fuente.iniciar()
        n_pob = principal(poblados_en_area)
        casos = [c for c in CASOS if not A.casos or c[0] in A.casos.split(",")]
        for i, (cid, titulo, pedido, revisar) in enumerate(casos):
            if i:
                time.sleep(A.pausa)
            principal(proyecto_base)
            texto = pedido.format(res=RES.as_posix(), datos=DATOS.as_posix())
            ev: list[tuple] = []
            ag = AG.Agente(
                prov,
                A.modelo,
                fuente,
                lambda t, d, ev=ev: ev.append((t, d)),
                clave=k,
                base=A.base,
                modo=A.modo,
                permisos="nunca",
                max_pasos=15,
            )
            t0 = time.time()
            ag.enviar(texto)
            seg = time.time() - t0
            herr = [d["nombre"] for t, d in ev if t == "herramienta"]
            fallos = [d["nombre"] for t, d in ev if t == "resultado" and d.get("error")]
            errores = [d["texto"] for t, d in ev if t == "error"]
            respuesta = " ".join(d["texto"] for t, d in ev if t == "texto")
            uso = next((d.get("uso") for t, d in ev if t == "fin"), {}) or {}
            if revisar:
                bien, detalle = principal(revisar)
            else:
                bien, detalle = str(n_pob) in respuesta, f"esperado {n_pob}"
            fila = {
                "caso": cid,
                "titulo": titulo,
                "ok": bool(bien),
                "detalle": detalle,
                "herramientas": herr,
                "herramientas_con_error": fallos,
                "errores": errores,
                "pasos": sum(1 for t, d in ev if t == "estado" and str(d.get("texto", "")).startswith("Pensando")),
                "tokens": uso.get("total_tokens") or (uso.get("input_tokens", 0) + uso.get("output_tokens", 0)),
                "segundos": round(seg, 1),
                "respuesta": respuesta[:600],
            }
            informe.append(fila)
            print(f"{cid} {'OK ' if bien else 'MAL'} {seg:5.1f}s  {titulo}: {detalle} | {', '.join(herr)}", flush=True)
        fuente.cerrar()
    except Exception as e:  # noqa: BLE001
        print("ERROR EN LA BATERÍA:", type(e).__name__, e, flush=True)
    finally:
        QTimer.singleShot(0, app.quit)


def escribir_informe():
    nombre = f"{A.proveedor}_{A.modelo.replace('/', '-')}_{A.fuente}_{A.modo}"
    (SALIDA / f"informe_{nombre}.json").write_text(json.dumps(informe, ensure_ascii=False, indent=1), encoding="utf-8")
    n = sum(f["ok"] for f in informe)
    lineas = [
        f"# Batería de Chaski GIS: {A.proveedor} / {A.modelo} ({A.fuente}, modo {A.modo})",
        "",
        f"Aciertos: {n} de {len(informe)}",
        "",
        "| Caso | Pedido | Resultado | Herramientas | Pasos | Tokens | Segundos |",
        "|---|---|---|---|---|---|---|",
    ]
    for f in informe:
        lineas.append(
            f"| {f['caso']} | {f['titulo']} | {'bien' if f['ok'] else 'MAL: ' + f['detalle']} | {', '.join(f['herramientas'])} | "
            f"{f['pasos']} | {f['tokens']} | {f['segundos']} |"
        )
    (SALIDA / f"informe_{nombre}.md").write_text("\n".join(lineas) + "\n", encoding="utf-8")
    print(f"ACIERTOS: {n} de {len(informe)}", flush=True)


preparar_datos()
srv = ServidorChaski(comandos.despachar, 9894)
srv.iniciar()
threading.Thread(target=bateria, daemon=True).start()
app.exec() if hasattr(app, "exec") else app.exec_()
srv.detener()
escribir_informe()
