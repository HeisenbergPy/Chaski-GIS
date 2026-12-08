"""Prueba de punta a punta contra el arnés de QGIS. Uso: python pruebas/probar_qgis.py <carpeta_datos> <carpeta_salida>

La carpeta de datos debe tener litologia.shp, fallas.shp y dem_copernicus_30m.tif (los baja web_* en la prueba web)."""

import json
import os
import sys
import time

from chaski_gis.puentes import qgis

# esta prueba carga capas, crea layouts y guarda el proyecto: nunca contra el QGIS abierto del usuario
if not os.environ.get("CHASKI_CONEXION"):
    sys.exit("Define CHASKI_CONEXION con la carpeta del arnés (pruebas/qgis_arnes.py); sin eso se conectaría a tu QGIS.")
if qgis("ping").get("proyecto") not in (None, "", "(sin guardar)"):
    sys.exit("Ese QGIS tiene un proyecto abierto: no parece el arnés de prueba. Me detengo para no tocarlo.")

datos, salida = sys.argv[1], sys.argv[2]
os.makedirs(salida, exist_ok=True)
fallas = []


def paso(_t, cmd, esperar_error=None, **args):
    nombre_paso = _t
    t = time.time()
    try:
        r = qgis(cmd, **args)
        if esperar_error:
            fallas.append(nombre_paso)
            print(f"FALLA {nombre_paso}: se esperaba error {esperar_error}")
            return r
        print(f"OK    {nombre_paso} ({time.time() - t:.1f}s): {json.dumps(r, ensure_ascii=False, default=str)[:230]}")
        return r
    except Exception as e:  # noqa: BLE001
        if esperar_error and esperar_error in str(e):
            print(f"OK    {nombre_paso}: error esperado ({str(e)[:90]})")
        else:
            fallas.append(nombre_paso)
            print(f"FALLA {nombre_paso}: {str(e)[:700]}")


paso("ping", "ping")
paso("cargar litologia", "cargar_capa", ruta=os.path.join(datos, "litologia.shp"), grupo="Geología")
paso("cargar fallas", "cargar_capa", ruta=os.path.join(datos, "fallas.shp"), grupo="Geología")
paso("cargar dem", "cargar_capa", ruta=os.path.join(datos, "dem_copernicus_30m.tif"), nombre="DEM")
info = paso("info litologia", "info_capa", capa="litologia") or {}
texto = next(
    (c["nombre"] for c in info.get("campos", []) if c["tipo"].lower() in ("string", "text") and c["nombre"].upper() not in ("CODIUNIHOJ",)),
    None,
)
paso("info dem", "info_capa", capa="DEM")
paso("atributos", "atributos", capa="litologia", limite=3)
paso("valores", "valores", capa="litologia", campo=texto, limite=5)
paso("seleccionar", "seleccionar", capa="litologia", expresion="$id < 5")
paso("buscar algoritmos", "buscar_algoritmos", texto="slope", limite=5)
paso("ayuda buffer", "ayuda_algoritmo", algoritmo="native:buffer")
paso(
    "reproyectar fallas",
    "ejecutar_algoritmo",
    algoritmo="native:reprojectlayer",
    parametros={"INPUT": "fallas", "TARGET_CRS": "EPSG:32717"},
    nombre="fallas_utm",
)
paso(
    "buffer 200 m",
    "ejecutar_algoritmo",
    algoritmo="native:buffer",
    parametros={"INPUT": "fallas_utm", "DISTANCE": 200, "DISSOLVE": True},
    nombre="zona_falla_200m",
)
paso(
    "pendiente a archivo",
    "ejecutar_algoritmo",
    algoritmo="native:slope",
    parametros={"INPUT": "DEM", "OUTPUT": os.path.join(salida, "pendiente.tif")},
    nombre="Pendiente",
)
paso(
    "pendiente otra vez (no pisa)",
    "ejecutar_algoritmo",
    algoritmo="native:slope",
    parametros={"INPUT": "DEM", "OUTPUT": os.path.join(salida, "pendiente.tif")},
    cargar=False,
)
paso("estilo categorizado", "estilo", capa="litologia", tipo="categorizado", campo=texto, rampa="Spectral")
paso("estilo simple", "estilo", capa="zona_falla_200m", tipo="simple", color="#d65a31", opacidad=0.6)
paso("estilo dem color", "estilo", capa="DEM", tipo="raster_color", rampa="Viridis", clases=7)
paso(
    "estilo pendiente cortes", "estilo", capa="Pendiente", tipo="raster_color", rampa="RdYlGn", invertir=True, cortes=[0, 5, 15, 30, 45, 90]
)
paso("etiquetas", "etiquetas", capa="litologia", campo=texto)
paso("centroides", "ejecutar_algoritmo", algoritmo="native:centroids", parametros={"INPUT": "litologia"}, nombre="puntos")
paso("puntos en rombo", "estilo", capa="puntos", tipo="simple", color="#0b2e6e", color_borde="#ffffff", grosor=3, forma="rombo")
paso("forma no válida", "estilo", esperar_error="forma", capa="puntos", tipo="simple", forma="hexagono")
paso("etiquetas con letra", "etiquetas", capa="puntos", campo=texto, letra="Arial", negrita=True, tamano=8)
paso(
    "calculadora en copia",
    "actualizar_campo",
    capa="litologia",
    campo="area_km2",
    expresion="$area * 12321",
    ruta_copia=os.path.join(salida, "litologia_area.gpkg"),
)
paso("guardar capa utm", "guardar_capa", capa="litologia", ruta=os.path.join(salida, "litologia_utm.shp"), crs="EPSG:32717")
paso("organizar", "organizar", capa="DEM", posicion=0, renombrar="DEM Copernicus 30 m")
paso(
    "crear layout",
    "crear_layout",
    nombre="Mapa geológico",
    titulo="Mapa geológico de prueba",
    subtitulo="Cajamarca",
    capa_extension="litologia",
    tamano="A4",
    orientacion="horizontal",
    autor="Team AndeanX",
    fuente="INGEMMET, Copernicus",
)
paso("exportar layout png", "exportar_layout", nombre="Mapa geológico", ruta=os.path.join(salida, "layout.png"), dpi=80)
paso("exportar layout pdf", "exportar_layout", nombre="Mapa geológico", ruta=os.path.join(salida, "layout.pdf"), dpi=150)
paso("crs del proyecto", "proyecto_archivo", accion="crs", crs="EPSG:32717")
paso("crs no válido", "proyecto_archivo", esperar_error="no válido", accion="crs", crs="EPSG:999999")
paso("zoom sin ventana", "zoom", capa="litologia")
vista = paso("vista sin ventana", "exportar_vista", ruta=os.path.join(salida, "vista.png"), ancho=900) or {}
if not os.path.getsize(vista.get("guardado", os.devnull)):
    fallas.append("vista vacía")
    print("FALLA vista vacía")
paso("vista a 200 ppp", "exportar_vista", ruta=os.path.join(salida, "vista_200.png"), ancho=900, dpi=200)
# plantilla genérica de prueba (pruebas/datos): textos por id, leyenda filtrada y ordenada, escala y grilla ajustadas
paso(
    "layout desde plantilla",
    "crear_layout",
    nombre="Desde plantilla",
    titulo="Prueba con plantilla",
    plantilla=os.path.join(os.path.dirname(os.path.abspath(__file__)), "datos", "plantilla_prueba.qpt"),
    leyenda=["fallas", "litologia"],
)
paso("exportar layout de plantilla", "exportar_layout", nombre="Desde plantilla", ruta=os.path.join(salida, "plantilla.png"), dpi=60)
paso("python bloqueado", "ejecutar_python", esperar_error="desactivado", codigo="resultado = 1")
paso("guardar como", "proyecto_archivo", accion="guardar_como", ruta=os.path.join(salida, "prueba.qgz"))
paso("guardar encima (bloqueado)", "proyecto_archivo", accion="guardar", esperar_error="forzar")
paso("capas", "capas")
paso("ver layout", "exportar_layout", nombre="Mapa geológico", ruta=os.path.join(salida, "vista_layout.png"), dpi=70)
paso("salir", "salir")
print("\nRESULTADO:", "todo bien" if not fallas else f"{len(fallas)} fallas: {fallas}")
