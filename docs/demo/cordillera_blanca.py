"""Ejemplo completo: mapa geológico de la Cordillera Blanca con las herramientas de Chaski GIS.

Hace lo mismo que Claude cuando le pides "baja la geología 50k de INGEMMET de la Cordillera Blanca, el DEM y los ríos,
y arma un mapa A4 en QGIS": baja los datos recortados a la zona, los carga en QGIS, les da estilo, arma el layout y lo
exporta. Es el ejemplo del README y del video de lanzamiento.

Uso (con QGIS abierto y Chaski GIS conectado):
    python docs/demo/cordillera_blanca.py C:/ruta/a/una/carpeta_vacia
"""

import sys
import time
from pathlib import Path

from chaski_gis import server as chaski

carpeta = Path(sys.argv[1] if len(sys.argv) > 1 else "cordillera_blanca")
datos = carpeta / "datos"
datos.mkdir(parents=True, exist_ok=True)
ZONA = [-77.66, -9.56, -77.36, -9.30]  # oeste, sur, este, norte (grados)
GEOCATMIN = "https://geocatmin.ingemmet.gob.pe/arcgis/rest/services"


def paso(nombre, orden):
    t = time.time()
    resultado = orden()
    print(f"{nombre:<34} {time.time() - t:6.1f} s")
    return resultado


# 1. Datos de la web, recortados a la zona y con su nota de fuente
paso(
    "Geología 50k (INGEMMET)",
    lambda: chaski.web_descargar_arcgis(
        f"{GEOCATMIN}/SERV_GEOLOGIA_50K_INTEGRADA/MapServer/7", ZONA, salida=str(datos / "geologia_50k.shp")
    ),
)
paso(
    "Fallas (INGEMMET)",
    lambda: chaski.web_descargar_arcgis(f"{GEOCATMIN}/SERV_GEOLOGIA_FALLAS/MapServer/0", ZONA, salida=str(datos / "fallas.shp")),
)
paso("DEM Copernicus 30 m", lambda: chaski.web_dem(ZONA, salida=str(datos / "dem.tif"), crs_salida="EPSG:32718"))
for tema in ("rios", "lagos", "poblados"):
    paso(f"OpenStreetMap: {tema}", lambda tema=tema: chaski.web_osm(ZONA, tema, carpeta=str(datos)))

# 2. Mapa en QGIS
paso("Proyecto en UTM 18 Sur", lambda: chaski.qgis_proyecto("crs", crs="EPSG:32718"))
paso(
    "Relieve sombreado", lambda: (chaski.qgis_cargar(str(datos / "dem.tif"), nombre="Relieve"), chaski.qgis_estilo("Relieve", "sombreado"))
)
paso(
    "Geología por tipo de roca",
    lambda: (
        chaski.qgis_cargar(str(datos / "geologia_50k.shp"), nombre="Geología"),
        chaski.qgis_estilo(
            "Geología",
            "categorizado",
            campo="TIPO_UNIDA",
            opacidad=0.66,
            colores={
                "Sedimento": "#f3e2a0",
                "Sedimentaria": "#6fb3a8",
                "Volcánica": "#e9724c",
                "Plutónica": "#c8577e",
                "Subvolcánica": "#f2a541",
                "Sin denominación": "#e6f1fb",
            },
        ),
    ),
)
paso(
    "Agua y fallas",
    lambda: (
        chaski.qgis_cargar(str(datos / "osm_lagos_poligonos.shp"), nombre="Lagunas"),
        chaski.qgis_estilo("Lagunas", "simple", color="#2b7bd6", color_borde="#0f4c9c", grosor=0.2),
        chaski.qgis_cargar(str(datos / "osm_rios_lineas.shp"), nombre="Ríos"),
        chaski.qgis_estilo("Ríos", "simple", color="#3d8fe0", grosor=0.45),
        chaski.qgis_cargar(str(datos / "fallas.shp"), nombre="Fallas"),
        chaski.qgis_estilo("Fallas", "simple", color="#c0262d", grosor=0.9),
    ),
)
paso(
    "Poblados con nombre",
    lambda: (
        chaski.qgis_cargar(str(datos / "osm_poblados_puntos.shp"), nombre="Todos los poblados"),
        chaski.qgis_seleccionar("Todos los poblados", "\"place\" IN ('city','town','village') AND \"nombre\" IS NOT NULL"),
        chaski.qgis_guardar_capa("Todos los poblados", str(datos / "poblados.shp"), solo_seleccion=True),
        chaski.qgis_organizar("Todos los poblados", quitar=True),
        chaski.qgis_organizar("poblados", renombrar="Poblados"),
        chaski.qgis_estilo("Poblados", "simple", color="#1d1a22", color_borde="#ffffff", grosor=2.4),
        chaski.qgis_etiquetas("Poblados", "nombre", tamano=9),
    ),
)
paso(
    "Layout A4",
    lambda: chaski.qgis_crear_layout(
        "Cordillera Blanca",
        "Geología de la Cordillera Blanca",
        capa_extension="Relieve",
        orientacion="vertical",
        subtitulo="Huaraz, Áncash",
        autor="Chaski GIS by AndeanX",
        fuente="INGEMMET (geología 50k y fallas), Copernicus DEM 30 m, OpenStreetMap",
        leyenda=["Geología", "Fallas", "Ríos", "Lagunas", "Poblados"],
    ),
)
r = paso("Exportar PDF", lambda: chaski.qgis_exportar_layout("Cordillera Blanca", str(carpeta / "mapa_cordillera_blanca.pdf")))
print("Listo:", r["guardado"])
