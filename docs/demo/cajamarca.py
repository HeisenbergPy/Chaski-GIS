"""Ejemplo completo: mapa geológico y sección A-A' al este de Cajamarca con las herramientas de Chaski GIS.

Hace lo mismo que el agente cuando le pides "baja la geología 50k de INGEMMET al este de Cajamarca con sus fallas,
pliegues y buzamientos, el DEM y los ríos; arma un mapa A3 y una sección geológica de A a A'": baja los datos con sus
colores oficiales, arma la sección con la columna estratigráfica y el layout A3 en QGIS.

Uso (con QGIS abierto y Chaski GIS conectado):
    python docs/demo/cajamarca.py C:/ruta/a/una/carpeta_vacia
"""

import sys
import time
from pathlib import Path

from chaski_gis import server as chaski

carpeta = Path(sys.argv[1] if len(sys.argv) > 1 else "cajamarca")
datos = carpeta / "datos"
datos.mkdir(parents=True, exist_ok=True)
ZONA = [-78.62, -7.30, -78.28, -7.03]  # oeste, sur, este, norte (grados)
UTM = "EPSG:32717"
GEO50K = "https://geocatmin.ingemmet.gob.pe/arcgis/rest/services/SERV_GEOLOGIA_50K_INTEGRADA/MapServer"
A, B = [786000, 9194000], [789000, 9222500]  # extremos de la sección en UTM 17 Sur


def paso(nombre, orden):
    t = time.time()
    resultado = orden()
    print(f"{nombre:<34} {time.time() - t:6.1f} s")
    return resultado


# 1. Datos de la web, recortados a la zona; la litología trae la columna COLOR_OFICIAL del servicio
for capa, nombre in ((7, "litologia"), (2, "fallas"), (3, "pliegues"), (0, "buzamientos")):
    paso(
        f"INGEMMET 50k: {nombre}",
        lambda capa=capa, nombre=nombre: chaski.web_descargar_arcgis(f"{GEO50K}/{capa}", ZONA, salida=str(datos / f"{nombre}.gpkg")),
    )
paso("DEM Copernicus 30 m", lambda: chaski.web_dem(ZONA, salida=str(datos / "dem.tif"), crs_salida=UTM))
for tema in ("rios", "poblados"):
    paso(f"OpenStreetMap: {tema}", lambda tema=tema: chaski.web_osm(ZONA, tema, carpeta=str(datos)))

# 2. Sección geológica A-A' (orden de la columna de la más joven a la más antigua; espesores de la capa de INGEMMET)
seccion = paso(
    "Sección A-A'",
    lambda: chaski.raster_seccion_geologica(
        str(datos / "dem.tif"),
        [A, B],
        str(datos / "litologia.gpkg"),
        "ETIQUETA",
        crs=UTM,
        estructuras=str(datos / "buzamientos.gpkg"),
        fallas=str(datos / "fallas.gpkg"),
        pliegues=str(datos / "pliegues.gpkg"),
        lugares=[str(datos / "osm_rios_lineas.shp"), str(datos / "osm_poblados_puntos.shp")],
        ancho_banda=1500,
        columna=[
            "Nm-sjE2",
            "Nm-sjE3",
            "Ks-ce3",
            "Ks-ca3",
            "Ks-qm2",
            "Ks-qu2",
            "Ks-yu3",
            "Ki-pt3",
            "Ki-chu3",
            "Ki-i3",
            "Ki-f3",
            "Ki-ca3",
            "Ki-s3",
            "Ki-chi3",
        ],  # fmt: skip
        titulo="Sección geológica A-A' al este de Cajamarca",
        fuente="INGEMMET, Geología 50k integrada (GEOCATMIN); Copernicus DEM GLO-30; OpenStreetMap",
        salida=str(carpeta / "seccion_A-A"),
    ),
)

# 3. Mapa en QGIS: relieve, geología con sus colores oficiales, estructuras y la línea de la sección
chaski.datos_crear("linea", [A, B], crs=UTM, atributos={"nombre": "Sección A-A'"}, salida=str(datos / "seccion_linea.gpkg"))
chaski.datos_crear("puntos", [A, B], crs=UTM, atributos=[{"nombre": "A"}, {"nombre": "A'"}], salida=str(datos / "seccion_extremos.gpkg"))
paso("Proyecto en UTM 17 Sur", lambda: chaski.qgis_proyecto("crs", crs=UTM))
capas = [
    ("dem.tif", "Relieve", {"tipo": "sombreado", "opacidad": 0.6}),
    # sin colores: toma los oficiales de INGEMMET (columna COLOR_OFICIAL)
    ("litologia.gpkg", "Geología 50k (INGEMMET)",
     {"tipo": "categorizado", "campo": "ETIQUETA", "color_borde": "#5a5a5a", "grosor": 0.1, "opacidad": 0.8, "modo": "multiplicar"}),
    ("osm_rios_lineas.shp", "Ríos y quebradas", {"tipo": "simple", "color": "#2b7bb9", "grosor": 0.25}),
    ("pliegues.gpkg", "Ejes de pliegues", {"tipo": "simple", "color": "#6a1b9a", "grosor": 0.45}),
    ("fallas.gpkg", "Fallas", {"tipo": "simple", "color": "#c1121f", "grosor": 0.6}),
    ("seccion_linea.gpkg", "Sección A-A'", {"tipo": "simple", "color": "#000000", "grosor": 0.8}),
    ("seccion_extremos.gpkg", "Extremos", {"tipo": "simple", "color": "#000000", "forma": "cuadrado"}),
]  # fmt: skip
for archivo, nombre, estilo in capas:
    paso(
        f"Capa: {nombre}",
        lambda archivo=archivo, nombre=nombre, estilo=estilo: (
            chaski.qgis_cargar(str(datos / archivo), nombre=nombre),
            chaski.qgis_estilo(nombre, **estilo),
        ),
    )
paso("Rótulos A y A'", lambda: chaski.qgis_etiquetas("Extremos", "nombre", tamano=12, negrita=True))
paso("Encuadre", lambda: chaski.qgis_zoom(bbox=[774500, 9194200, 798000, 9222200], crs=UTM))
paso(
    "Layout A3",
    lambda: chaski.qgis_crear_layout(
        "Cajamarca",
        "Mapa geológico al este de Cajamarca",
        tamano="A3",
        subtitulo="Cajamarca, Perú",
        autor="Team AndeanX con Chaski GIS",
        fuente="INGEMMET, Geología 50k integrada (GEOCATMIN); Copernicus DEM GLO-30; OpenStreetMap",
        leyenda=["Sección A-A'", "Fallas", "Ejes de pliegues", "Ríos y quebradas", "Geología 50k (INGEMMET)"],
    ),
)
r = paso("Exportar PDF", lambda: chaski.qgis_exportar_layout("Cajamarca", str(carpeta / "mapa_cajamarca.pdf")))
print("Listo:", r["guardado"], "y", seccion["png"])
