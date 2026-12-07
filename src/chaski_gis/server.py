"""Servidor MCP de Chaski GIS by AndeanX.

Herramientas agrupadas por prefijo:
  datos_*   tus archivos (SHP, GPKG, GDB, Excel, CSV, TIF): explorar, leer, comparar, unir, actualizar
  web_*     datos de internet: catálogo, servicios del Perú (INGEMMET, IGN, ANA...), Sentinel-2, DEM, OSM, descargas
  qgis_*    QGIS abierto, en vivo (requiere el complemento Chaski GIS activo)
  arcgis_*  ArcGIS Pro (arcpy.mp) y ArcMap 10.x (arcpy.mapping): geoprocesamiento, proyectos .aprx/.mxd y layouts,
            siempre sobre copias
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP, Image

from . import CREDITO, __version__, locales, puentes, web
from .config import carpeta_descargas, conexion_qgis, perfil_estilo

INSTRUCCIONES = f"""{CREDITO} v{__version__}. Conecta con QGIS, ArcGIS Pro, ArcMap, los datos de la PC y datos geográficos de la web.
Reglas: nunca sobrescribir datos del usuario (los resultados van a archivos nuevos); antes de unir tablas, usa
datos_comparar_claves; para datos que no tiene el usuario, busca primero con web_buscar_fuentes y ofrece opciones
(fuente, resolución, fecha, licencia) antes de descargar; cita la fuente (cada descarga deja un *_fuente.txt).
Las zonas (bbox) van en grados: [oeste, sur, este, norte]. Para el Perú, UTM 17S = EPSG:32717, 18S = 32718, 19S = 32719.
Después de cambiar algo en QGIS, usa qgis_ver_mapa para revisar el resultado. Las herramientas arcgis_* sirven para
ArcGIS Pro y ArcMap 10.x (parámetro programa; un .mxd siempre va a ArcMap)."""

mcp = FastMCP("Chaski GIS by AndeanX", instructions=INSTRUCCIONES)


def _tmp_png(nombre: str) -> str:
    return str(Path(tempfile.gettempdir()) / f"chaski_{nombre}_{os.getpid()}.png")


# ================================================================================================== general
@mcp.tool()
def chaski_estado() -> dict:
    """Estado de Chaski GIS: versión, si QGIS está conectado, si hay ArcGIS Pro o ArcMap, carpetas y perfil de estilo."""
    r: dict[str, Any] = {"version": __version__, "credito": CREDITO, "descargas": str(carpeta_descargas())}
    try:
        r["qgis"] = puentes.qgis("ping", timeout=5)
    except Exception as e:  # noqa: BLE001
        r["qgis"] = f"no conectado ({e})"
    r["qgis_instalado"] = puentes.qgis_instalado()
    r["arcgis"] = puentes.arcgis_disponible()
    p = perfil_estilo()
    r["perfil_estilo"] = str(p) if p else "ninguno (se usa el estilo neutro)"
    r["codigo_libre"] = "activado" if os.environ.get("CHASKI_PERMITIR_PYTHON") == "1" else "desactivado"
    return r


@mcp.tool()
def estilo_perfil() -> dict:
    """Plantillas de layout (.qpt, .pagx) y estilos (.qml, .sld, .lyrx, .stylx) del perfil privado (CHASKI_PERFIL)."""
    p = perfil_estilo()
    if not p:
        return {"perfil": None, "nota": "Define CHASKI_PERFIL con la carpeta de tus plantillas para usar tu propio diseño"}
    out: dict[str, list] = {}
    for f in p.rglob("*"):
        if f.suffix.lower() in {".qpt", ".pagx", ".qml", ".sld", ".lyrx", ".stylx", ".md", ".yaml"}:
            out.setdefault(f.suffix.lower(), []).append(str(f))
    return {"perfil": str(p), "archivos": out}


# ================================================================================================== datos locales
@mcp.tool()
def datos_explorar(carpeta: str, recursivo: bool = True, maximo: int = 400) -> dict:
    """Lista los datos geográficos de una carpeta: vectores, raster, tablas, geodatabases y proyectos."""
    return locales.explorar(carpeta, recursivo, maximo)


@mcp.tool()
def datos_leer(ruta: str, capa: str | None = None, hoja: str | None = None, filas: int = 10) -> dict:
    """Resumen de un archivo (SHP, GPKG, GDB, GeoJSON, KML, Excel, CSV, DBF, TIF): campos, filas, CRS, extensión y muestra."""
    return locales.leer(ruta, capa, hoja, filas)


@mcp.tool()
def datos_comparar_claves(ruta_a: str, campo_a: str, ruta_b: str, campo_b: str, capa_a: str | None = None, hoja_a: str | None = None,
                          capa_b: str | None = None, hoja_b: str | None = None, normalizar_claves: bool = True,
                          quitar_ceros: bool = False) -> dict:
    """Antes de unir dos tablas o capas: cuántas claves coinciden, cuáles faltan y si hay repetidas."""
    return locales.comparar_claves(ruta_a, campo_a, ruta_b, campo_b, capa_a, hoja_a, capa_b, hoja_b, normalizar_claves, quitar_ceros)


@mcp.tool()
def datos_unir(ruta_capa: str, campo: str, ruta_tabla: str, campo_tabla: str, campos: list[str] | None = None,
               salida: str | None = None, capa: str | None = None, hoja: str | None = None, capa_tabla: str | None = None,
               hoja_tabla: str | None = None, normalizar_claves: bool = True, quitar_ceros: bool = False, prefijo: str = "",
               solo_coincidentes: bool = False) -> dict:
    """Une campos de una tabla (Excel, CSV, DBF u otra capa) a una capa por un campo clave. Guarda un archivo nuevo."""
    return locales.unir(ruta_capa, campo, ruta_tabla, campo_tabla, campos, salida, capa, hoja, capa_tabla, hoja_tabla,
                        normalizar_claves, quitar_ceros, prefijo, solo_coincidentes)


@mcp.tool()
def datos_actualizar(ruta_capa: str, campo: str, ruta_tabla: str, campo_tabla: str, columnas: dict[str, str], salida: str | None = None,
                     capa: str | None = None, hoja: str | None = None, capa_tabla: str | None = None, hoja_tabla: str | None = None,
                     solo_vacios: bool = False, normalizar_claves: bool = True, quitar_ceros: bool = False) -> dict:
    """Actualiza valores de una capa con los de otra tabla. columnas = {campo_destino: campo_origen}. Guarda un archivo nuevo."""
    return locales.actualizar(ruta_capa, campo, ruta_tabla, campo_tabla, columnas, salida, capa, hoja, capa_tabla, hoja_tabla,
                              solo_vacios, normalizar_claves, quitar_ceros)


@mcp.tool()
def datos_tabla_a_puntos(ruta_tabla: str, x: str, y: str, crs: str = "EPSG:4326", salida: str | None = None, hoja: str | None = None) -> dict:
    """Convierte un Excel o CSV con coordenadas en una capa de puntos (p. ej. estaciones de campo, en UTM: EPSG:32717)."""
    return locales.tabla_a_puntos(ruta_tabla, x, y, crs, salida, hoja)


@mcp.tool()
def datos_reproyectar(ruta: str, crs: str, salida: str | None = None, capa: str | None = None) -> dict:
    """Reproyecta una capa vectorial a otro sistema (p. ej. EPSG:32717). Guarda un archivo nuevo."""
    return locales.reproyectar(ruta, crs, salida, capa)


# ================================================================================================== web
@mcp.tool()
def web_buscar_fuentes(tema: str | None = None, region: str | None = None) -> dict:
    """Catálogo de fuentes de datos (Perú y mundo) por tema: geología, ríos, cuencas, DEM, lluvia, imágenes, riesgo..."""
    return web.buscar_fuentes(tema, region)


@mcp.tool()
def web_explorar_arcgis(url: str) -> dict:
    """Explora un servidor ArcGIS REST (GEOCATMIN, IGN, ANA, CENEPRED u otro): carpetas, servicios, capas y campos."""
    return web.explorar_arcgis(url)


@mcp.tool()
def web_descargar_arcgis(url_capa: str, bbox: list[float] | None = None, donde: str = "1=1", campos: str = "*",
                         salida: str | None = None, carpeta: str | None = None, maximo: int = 200000) -> dict:
    """Descarga una capa de un servicio ArcGIS REST recortada a tu zona (bbox en grados) y filtrada (donde, SQL)."""
    return web.descargar_arcgis(url_capa, bbox, donde, campos, salida, carpeta, maximo)


@mcp.tool()
def web_capas_wms(url: str) -> dict:
    """Lista las capas de un servicio WMS (p. ej. SENAMHI) para cargarlas en QGIS con qgis_cargar_servicio."""
    return web.capas_wms(url)


@mcp.tool()
def web_buscar_imagenes(bbox: list[float], fecha_inicio: str, fecha_fin: str, nubes_max: float = 20,
                        coleccion: str = "sentinel-2-c1-l2a", limite: int = 10, catalogo_stac: str = "earth-search") -> dict:
    """Busca escenas satelitales de tu zona (Sentinel-2 por defecto; catalogo_stac='planetary' para Landsat y otras)."""
    return web.buscar_imagenes(bbox, fecha_inicio, fecha_fin, nubes_max, coleccion, limite, catalogo_stac)


@mcp.tool()
def web_descargar_imagen(item_id: str, bbox: list[float], bandas: list[str] | None = None, coleccion: str = "sentinel-2-c1-l2a",
                         catalogo_stac: str = "earth-search", carpeta: str | None = None, compuesto: bool = True) -> dict:
    """Descarga solo tu zona de las bandas pedidas de una escena (p. ej. red, green, blue, nir, swir16, swir22)."""
    return web.descargar_imagen(item_id, bbox, bandas, coleccion, catalogo_stac, carpeta, compuesto)


@mcp.tool()
def web_dem(bbox: list[float], salida: str | None = None, carpeta: str | None = None, crs_salida: str | None = None) -> dict:
    """DEM Copernicus 30 m de tu zona, gratis y sin cuenta; con crs_salida lo reproyecta (p. ej. EPSG:32717)."""
    return web.dem_copernicus(bbox, salida, carpeta, crs_salida)


@mcp.tool()
def web_cobertura(bbox: list[float], salida: str | None = None, carpeta: str | None = None) -> dict:
    """Cobertura del suelo ESA WorldCover 10 m (el año más reciente) de tu zona."""
    return web.cobertura_worldcover(bbox, salida, carpeta)


@mcp.tool()
def web_osm(bbox: list[float], tema: str | None = None, etiqueta: str | None = None, carpeta: str | None = None) -> dict:
    """OpenStreetMap de tu zona: tema (vias, rios, lagos, poblados, edificios, minas, ferrocarril, colegios, salud,
    puentes, cumbres, lineas_electricas) o etiqueta 'clave=valor'."""
    return web.descargar_osm(bbox, tema, etiqueta, carpeta)


@mcp.tool()
def web_descargar_archivo(url: str, carpeta: str | None = None, nombre: str | None = None, descomprimir: bool = True,
                          max_mb: float = 3000) -> dict:
    """Descarga un archivo de datos de una URL (TIF, ZIP, GPKG, CSV, NetCDF...), lo descomprime y anota la fuente."""
    return web.descargar_archivo(url, carpeta, nombre, descomprimir, max_mb)


# ================================================================================================== QGIS
@mcp.tool()
def qgis_estado() -> dict:
    """Proyecto abierto en QGIS: ruta, CRS, capas, layouts y extensión visible."""
    return puentes.qgis("proyecto")


@mcp.tool()
def qgis_capas() -> list:
    """Capas del proyecto de QGIS con tipo, fuente, CRS y cantidad de elementos."""
    return puentes.qgis("capas")


@mcp.tool()
def qgis_cargar(ruta: str, nombre: str | None = None, capa: str | None = None, hoja: str | None = None, x: str | None = None,
                y: str | None = None, crs: str | None = None, grupo: str | None = None) -> dict:
    """Carga un archivo en QGIS: SHP, GPKG/GDB (capa), TIF, Excel (hoja), CSV (con x/y para puntos), KML, GeoJSON..."""
    return puentes.qgis("cargar_capa", ruta=ruta, nombre=nombre, capa=capa, hoja=hoja, x=x, y=y, crs=crs, grupo=grupo)


@mcp.tool()
def qgis_cargar_servicio(tipo: str, url: str, capa: str | None = None, nombre: str | None = None, crs: str | None = None,
                         grupo: str | None = None) -> dict:
    """Agrega un servicio web: tipo = wms, wfs, xyz, arcgis_feature (capa vectorial) o arcgis_map (imagen)."""
    return puentes.qgis("cargar_servicio", tipo=tipo, url=url, capa=capa, nombre=nombre, crs=crs, grupo=grupo)


@mcp.tool()
def qgis_info_capa(capa: str) -> dict:
    """Detalle de una capa de QGIS: campos, tipo de geometría, CRS, extensión, estadísticas de bandas."""
    return puentes.qgis("info_capa", capa=capa)


@mcp.tool()
def qgis_atributos(capa: str, limite: int = 50, filtro: str | None = None, campos: list[str] | None = None,
                   solo_seleccion: bool = False) -> dict:
    """Lee la tabla de atributos (con filtro opcional en expresión QGIS, p. ej. "area_ha" > 10)."""
    return puentes.qgis("atributos", capa=capa, limite=limite, filtro=filtro, campos=campos, solo_seleccion=solo_seleccion)


@mcp.tool()
def qgis_valores(capa: str, campo: str, limite: int = 200) -> dict:
    """Valores únicos de un campo con su conteo, o estadísticas si es numérico."""
    return puentes.qgis("valores", capa=capa, campo=campo, limite=limite)


@mcp.tool()
def qgis_seleccionar(capa: str, expresion: str) -> dict:
    """Selecciona elementos con una expresión QGIS (p. ej. "litologia" LIKE '%granito%')."""
    return puentes.qgis("seleccionar", capa=capa, expresion=expresion)


@mcp.tool()
def qgis_actualizar_campo(capa: str, campo: str, expresion: str, filtro: str | None = None, tipo: str = "decimal",
                          en_copia: bool = True, ruta_copia: str | None = None) -> dict:
    """Calculadora de campos: crea o actualiza un campo con una expresión (p. ej. $area/10000). Por defecto en una copia."""
    return puentes.qgis("actualizar_campo", capa=capa, campo=campo, expresion=expresion, filtro=filtro, tipo=tipo,
                        en_copia=en_copia, ruta_copia=ruta_copia)


@mcp.tool()
def qgis_buscar_algoritmos(texto: str, limite: int = 40) -> list:
    """Busca entre todos los algoritmos de Processing (QGIS, GDAL, GRASS, SAGA...) por palabras."""
    return puentes.qgis("buscar_algoritmos", texto=texto, limite=limite)


@mcp.tool()
def qgis_ayuda_algoritmo(algoritmo: str) -> dict:
    """Parámetros de un algoritmo de Processing (nombre, tipo, opciones, si es opcional) y su descripción."""
    return puentes.qgis("ayuda_algoritmo", algoritmo=algoritmo)


@mcp.tool()
def qgis_algoritmo(algoritmo: str, parametros: dict, cargar: bool = True, nombre: str | None = None) -> dict:
    """Ejecuta cualquier algoritmo de Processing (p. ej. native:buffer, gdal:slope, native:clip). Las capas se pasan por
    nombre; las salidas sin ruta quedan temporales y se cargan al mapa."""
    return puentes.qgis("ejecutar_algoritmo", algoritmo=algoritmo, parametros=parametros, cargar=cargar, nombre=nombre)


@mcp.tool()
def qgis_estilo(capa: str, tipo: str = "simple", campo: str | None = None, color: str | None = None, color_borde: str | None = None,
                grosor: float | None = None, opacidad: float | None = None, rampa: str | None = None, clases: int = 5,
                metodo: str = "jenks", cortes: list[float] | None = None, colores: dict[str, str] | None = None,
                invertir: bool = False, archivo_estilo: str | None = None) -> dict:
    """Simbología: tipo = simple, categorizado, graduado, raster_color, sombreado o archivo (.qml/.sld).
    rampa = nombre de rampa de QGIS (Spectral, Viridis, RdYlGn, Blues...); colores = {valor: '#hex'} para categorías."""
    return puentes.qgis("estilo", capa=capa, tipo=tipo, campo=campo, color=color, color_borde=color_borde, grosor=grosor,
                        opacidad=opacidad, rampa=rampa, clases=clases, metodo=metodo, cortes=cortes, colores=colores,
                        invertir=invertir, archivo_estilo=archivo_estilo)


@mcp.tool()
def qgis_etiquetas(capa: str, campo: str, tamano: float = 9, color: str = "#222222", halo: bool = True, activar: bool = True) -> dict:
    """Activa o quita etiquetas de una capa con un campo o una expresión."""
    return puentes.qgis("etiquetas", capa=capa, campo=campo, tamano=tamano, color=color, halo=halo, activar=activar)


@mcp.tool()
def qgis_zoom(capa: str | None = None, bbox: list[float] | None = None, crs: str = "EPSG:4326") -> dict:
    """Acerca el mapa a una capa o a una zona."""
    return puentes.qgis("zoom", capa=capa, bbox=bbox, crs=crs)


@mcp.tool()
def qgis_organizar(capa: str, visible: bool | None = None, posicion: int | None = None, quitar: bool = False,
                   renombrar: str | None = None) -> dict:
    """Muestra u oculta, mueve (0 = arriba), renombra o quita una capa del proyecto (el archivo no se borra)."""
    return puentes.qgis("organizar", capa=capa, visible=visible, posicion=posicion, quitar=quitar, renombrar=renombrar)


@mcp.tool()
def qgis_guardar_capa(capa: str, ruta: str, crs: str | None = None, solo_seleccion: bool = False, cargar: bool = True) -> dict:
    """Exporta una capa a archivo (SHP, GPKG, GeoJSON, KML, XLSX, CSV, DXF o TIF), opcionalmente reproyectada."""
    return puentes.qgis("guardar_capa", capa=capa, ruta=ruta, crs=crs, solo_seleccion=solo_seleccion, cargar=cargar)


@mcp.tool()
def qgis_ver_mapa(ancho: int = 1400) -> Image:
    """Captura el mapa visible en QGIS para revisarlo."""
    r = puentes.qgis("exportar_vista", ruta=_tmp_png("mapa"), ancho=ancho)
    return Image(path=r["guardado"])


@mcp.tool()
def qgis_crear_layout(nombre: str, titulo: str, capa_extension: str | None = None, tamano: str = "A4", orientacion: str = "horizontal",
                      subtitulo: str | None = None, autor: str | None = None, fuente: str | None = None, plantilla: str | None = None,
                      leyenda: list[str] | None = None, grilla: bool = True, escala: float | None = None) -> dict:
    """Crea un layout con mapa, título, leyenda, escala, norte y grilla. Con 'plantilla' (.qpt) usa tu diseño propio."""
    return puentes.qgis("crear_layout", nombre=nombre, titulo=titulo, capa_extension=capa_extension, tamano=tamano,
                        orientacion=orientacion, subtitulo=subtitulo, autor=autor, fuente=fuente, plantilla=plantilla,
                        leyenda=leyenda, grilla=grilla, escala=escala)


@mcp.tool()
def qgis_exportar_layout(nombre: str, ruta: str, dpi: int = 300) -> dict:
    """Exporta un layout a PDF, PNG, JPG, TIF o SVG (nunca sobrescribe)."""
    return puentes.qgis("exportar_layout", nombre=nombre, ruta=ruta, dpi=dpi)


@mcp.tool()
def qgis_ver_layout(nombre: str, dpi: int = 60) -> Image:
    """Vista previa de un layout como imagen, para revisarlo antes de exportarlo."""
    r = puentes.qgis("exportar_layout", nombre=nombre, ruta=_tmp_png("layout"), dpi=dpi, sobrescribir=True)
    return Image(path=r["guardado"])


@mcp.tool()
def qgis_proyecto(accion: str, ruta: str | None = None, forzar: bool = False) -> dict:
    """accion = guardar_como (copia nueva), guardar (sobre el actual, solo con forzar=True) o abrir (otro proyecto)."""
    return puentes.qgis("proyecto_archivo", accion=accion, ruta=ruta, forzar=forzar)


@mcp.tool()
def qgis_python(codigo: str) -> dict:
    """Ejecuta código PyQGIS dentro de QGIS (iface, project, processing disponibles; deja un valor en 'resultado').
    Viene desactivado: el usuario lo activa en el menú del complemento."""
    return puentes.qgis("ejecutar_python", codigo=codigo)


# ================================================================================================== ArcGIS Pro y ArcMap
# programa: "pro" (ArcGIS Pro) o "arcmap" (ArcMap 10.x). Si no se indica: .mxd -> ArcMap; lo demás -> Pro si está instalado.
PROGRAMA = "programa: 'pro' (ArcGIS Pro) o 'arcmap' (ArcMap 10.x); vacío = automático (.mxd va a ArcMap)."


@mcp.tool()
def arcgis_estado(programa: str | None = None) -> dict:
    """Versión, licencia y extensiones de ArcGIS Pro o ArcMap en esta PC. La primera llamada tarda unos 20 s
    (carga arcpy); las siguientes son inmediatas."""
    return puentes.arcgis("estado", timeout=300, programa=programa)


@mcp.tool()
def arcgis_proyecto(aprx: str, programa: str | None = None) -> dict:
    """Contenido de un proyecto .aprx (Pro) o .mxd (ArcMap): mapas o marcos de datos, capas con su fuente, layouts
    y textos del layout."""
    return puentes.arcgis("proyecto", aprx=aprx, programa=programa)


@mcp.tool()
def arcgis_describir(ruta: str, programa: str | None = None) -> dict:
    """Describe un dato con arcpy (clase de entidad, GDB, raster, tabla, carpeta): tipo, CRS, campos, extensión."""
    return puentes.arcgis("describir", ruta=ruta, programa=programa)


@mcp.tool()
def arcgis_buscar_herramientas(texto: str, programa: str | None = None) -> dict:
    """Busca herramientas de geoprocesamiento por nombre (p. ej. 'slope', 'buffer', 'zonal')."""
    return puentes.arcgis("buscar", texto=texto, programa=programa)


@mcp.tool()
def arcgis_ayuda(herramienta: str, programa: str | None = None) -> dict:
    """Sintaxis y parámetros de una herramienta de arcpy (p. ej. 'analysis.Buffer', 'sa.Slope')."""
    return puentes.arcgis("ayuda", nombre=herramienta, programa=programa)


@mcp.tool()
def arcgis_herramienta(herramienta: str, parametros: dict | list, extensiones: list[str] | None = None,
                       salida: str | None = None, programa: str | None = None) -> dict:
    """Ejecuta una herramienta de arcpy por nombre ('analysis.Buffer', 'management.Clip', 'sa.Slope'...).
    parametros como dict (por nombre) o lista (en orden). extensiones: ['Spatial'] para Spatial Analyst.
    salida: ruta donde guardar el raster que devuelven las herramientas sa.*. Nunca sobrescribe datos."""
    return puentes.arcgis("herramienta", nombre=herramienta, parametros=parametros, extensiones=extensiones,
                          salida=salida, programa=programa)


@mcp.tool()
def arcgis_agregar_capas(aprx: str, rutas: list[str], mapa: str | None = None, salida: str | None = None,
                         programa: str | None = None) -> dict:
    """Agrega datos a un mapa (.aprx) o marco de datos (.mxd) y guarda una COPIA del proyecto (el original queda
    intacto). mapa: nombre del mapa o marco de datos (vacío = el primero)."""
    return puentes.arcgis("agregar_capas", aprx=aprx, rutas=rutas, mapa=mapa, salida=salida, programa=programa)


@mcp.tool()
def arcgis_cambiar_textos(aprx: str, textos: dict[str, str], layout: str | None = None, salida: str | None = None,
                          programa: str | None = None) -> dict:
    """Cambia textos del layout (título, autor, fecha...) en un .aprx o .mxd y guarda una COPIA.
    textos = {nombre del elemento o su texto actual completo: texto nuevo}; los textos actuales salen en arcgis_proyecto."""
    return puentes.arcgis("cambiar_textos", aprx=aprx, textos=textos, layout=layout, salida=salida, programa=programa)


@mcp.tool()
def arcgis_exportar_layout(aprx: str, salida: str, layout: str | None = None, dpi: int = 300,
                           programa: str | None = None) -> dict:
    """Exporta un layout de un .aprx (o la página de un .mxd) a PDF, PNG, JPG o TIF. Si el archivo existe, crea
    uno nuevo con sufijo."""
    return puentes.arcgis("exportar_layout", aprx=aprx, layout=layout, salida=salida, dpi=dpi, programa=programa)


@mcp.tool()
def arcgis_ver_layout(aprx: str, layout: str | None = None, programa: str | None = None) -> Image:
    """Vista previa (PNG a 110 ppp) de un layout de .aprx o de la página de un .mxd, para revisarlo en el chat."""
    destino = _tmp_png("arcgis_layout")
    if os.path.exists(destino):
        os.remove(destino)
    r = puentes.arcgis("exportar_layout", aprx=aprx, layout=layout, salida=destino, dpi=110, programa=programa)
    return Image(path=r["guardado"])


@mcp.tool()
def arcgis_python(codigo: str, programa: str | None = None) -> dict:
    """Ejecuta código arcpy (deja el valor en 'resultado'). Desactivado salvo CHASKI_PERMITIR_PYTHON=1.
    En ArcMap el código es Python 2.7."""
    return puentes.arcgis("python", codigo=codigo, programa=programa)


def main():
    mcp.run()


if __name__ == "__main__":
    main()
