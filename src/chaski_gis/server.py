"""Servidor MCP de Chaski GIS by AndeanX.

Herramientas agrupadas por prefijo:
  datos_*   tus archivos (SHP, GPKG, GDB, Excel, CSV, TIF): explorar, leer, comparar, unir, actualizar
  web_*     datos de internet: catálogo, servicios del Perú (INGEMMET, IGN, ANA...), Sentinel-2, DEM, OSM, descargas
  qgis_*    QGIS abierto, en vivo (requiere el complemento Chaski GIS activo)
  arcgis_*  ArcGIS Pro (arcpy.mp) y ArcMap 10.x (arcpy.mapping): geoprocesamiento, proyectos .aprx/.mxd y layouts,
            siempre sobre copias
"""

from __future__ import annotations

import base64
import os
import tempfile
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP, Image
from mcp.types import Icon

from . import CREDITO, __version__, locales, puentes, web
from .config import carpeta_descargas, conexion_qgis, perfil_estilo
from .nucleo import ARCHIVO_LOG, carpetas_permitidas, registrador

INSTRUCCIONES = f"""{CREDITO} v{__version__}. Conecta con QGIS, ArcGIS Pro, ArcMap, los datos de la PC y datos geográficos de la web.
Reglas: nunca sobrescribir datos del usuario (los resultados van a archivos nuevos); antes de unir tablas, usa
datos_comparar_claves; para datos que no tiene el usuario, busca primero con web_buscar_fuentes y ofrece opciones
(fuente, resolución, fecha, licencia) antes de descargar; cita la fuente (cada descarga deja un *_fuente.txt).
Las zonas (bbox) van en grados: [oeste, sur, este, norte]. Para el Perú, UTM 17S = EPSG:32717, 18S = 32718, 19S = 32719.
Después de cambiar algo en QGIS, usa qgis_ver_mapa para revisar el resultado. Las herramientas arcgis_* sirven para
ArcGIS Pro y ArcMap 10.x (parámetro programa; un .mxd siempre va a ArcMap)."""


def _icono() -> list[Icon]:
    f = Path(__file__).with_name("icono.png")
    if not f.exists():
        return []
    return [Icon(src="data:image/png;base64," + base64.b64encode(f.read_bytes()).decode(), mimeType="image/png", sizes=["64x64"])]


mcp = FastMCP("Chaski GIS by AndeanX", instructions=INSTRUCCIONES, website_url="https://github.com/HeisenbergPy/Chaski-GIS", icons=_icono())
herramienta = registrador(mcp)


def _tmp_png(nombre: str) -> str:
    return str(Path(tempfile.gettempdir()) / f"chaski_{nombre}_{os.getpid()}.png")


# ================================================================================================== general
@herramienta("Estado de Chaski GIS", "lee")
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


@herramienta("Diagnóstico completo", "lee_web")
def chaski_diagnostico(probar_web: bool = True, probar_arcgis: bool = False) -> dict:
    """Revisa todo y dice qué arreglar: QGIS (conexión y versión del complemento), ArcGIS Pro y ArcMap, carpeta de
    descargas, carpetas permitidas, log y, si se pide, que las fuentes web respondan y que arcpy arranque."""
    import importlib.metadata as md
    import platform

    problemas: list[str] = []
    r: dict[str, Any] = {
        "version": __version__,
        "python": platform.python_version(),
        "mcp": md.version("mcp"),
        "sistema": f"{platform.system()} {platform.release()}",
        "log": str(ARCHIVO_LOG),
    }
    # descargas
    try:
        d = carpeta_descargas()
        prueba = d / ".chaski_prueba"
        prueba.write_text("ok", encoding="utf-8")
        prueba.unlink()
        r["descargas"] = f"{d} (se puede escribir)"
    except OSError as e:
        r["descargas"] = f"sin permiso: {e}"
        problemas.append("No se puede escribir en la carpeta de descargas: cambia CHASKI_DESCARGAS")
    c = carpetas_permitidas()
    r["carpetas_permitidas"] = [str(x) for x in c] if c else "todas (CHASKI_CARPETAS no está definida)"
    # QGIS
    r["qgis_instalado"] = puentes.qgis_instalado()
    conf = conexion_qgis()
    if not conf:
        r["qgis"] = "no conectado"
        problemas.append("QGIS no está conectado: abre QGIS, activa el complemento Chaski GIS y pulsa su botón")
    else:
        try:
            ping = puentes.qgis("ping", timeout=5)
            r["qgis"] = ping
            if ping.get("chaski_gis") != __version__:
                problemas.append(
                    f"El complemento de QGIS es la versión {ping.get('chaski_gis')} y el servidor la "
                    f"{__version__}: copia de nuevo la carpeta qgis_plugin/chaski_gis y reinicia QGIS"
                )
        except Exception as e:  # noqa: BLE001
            r["qgis"] = f"no responde ({e})"
            problemas.append("Hay una conexión guardada pero QGIS no responde: vuelve a pulsar el botón de Chaski en QGIS")
    if not r["qgis_instalado"]:
        problemas.append("No encontré QGIS instalado en Program Files ni OSGeo4W")
    # ArcGIS
    r["arcgis"] = puentes.arcgis_disponible()
    if probar_arcgis:
        for prog in ("pro", "arcmap"):
            if "no encontrado" in r["arcgis"][prog]:
                continue
            try:
                e = puentes.arcgis("estado", timeout=300, programa=prog)
                r["arcgis"][prog] = f"{e['producto']} {e['version']} ({e['licencia']}), arcpy listo"
            except Exception as ex:  # noqa: BLE001
                r["arcgis"][prog] = f"falla: {ex}"
                problemas.append(f"arcpy de {prog} no arrancó: {str(ex)[:200]}")
    # web
    if probar_web:
        caidas = [x for x in web.probar_fuentes(timeout=10) if x["estado"] != 200]
        r["fuentes_web"] = "todas responden" if not caidas else caidas
        if caidas:
            problemas.append("Algunas fuentes web no responden ahora (puede ser temporal): " + ", ".join(x["fuente"] for x in caidas))
    r["codigo_libre"] = "activado" if os.environ.get("CHASKI_PERMITIR_PYTHON") == "1" else "desactivado"
    r["problemas"] = problemas or ["ninguno: todo listo"]
    return r


@herramienta("Perfil de estilo privado", "lee")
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
@herramienta("Explorar carpeta de datos", "lee")
def datos_explorar(carpeta: str, recursivo: bool = True, maximo: int = 400) -> dict:
    """Lista los datos geográficos de una carpeta: vectores, raster, tablas, geodatabases y proyectos."""
    return locales.explorar(carpeta, recursivo, maximo)


@herramienta("Leer archivo de datos", "lee")
def datos_leer(ruta: str, capa: str | None = None, hoja: str | None = None, filas: int = 10) -> dict:
    """Resumen de un archivo (SHP, GPKG, GDB, GeoJSON, KML, Excel, CSV, DBF, TIF): campos, filas, CRS, extensión y muestra."""
    return locales.leer(ruta, capa, hoja, filas)


@herramienta("Comparar claves antes de unir", "lee")
def datos_comparar_claves(
    ruta_a: str,
    campo_a: str,
    ruta_b: str,
    campo_b: str,
    capa_a: str | None = None,
    hoja_a: str | None = None,
    capa_b: str | None = None,
    hoja_b: str | None = None,
    normalizar_claves: bool = True,
    quitar_ceros: bool = False,
) -> dict:
    """Antes de unir dos tablas o capas: cuántas claves coinciden, cuáles faltan y si hay repetidas."""
    return locales.comparar_claves(ruta_a, campo_a, ruta_b, campo_b, capa_a, hoja_a, capa_b, hoja_b, normalizar_claves, quitar_ceros)


@herramienta("Unir tabla a capa", "crea")
def datos_unir(
    ruta_capa: str,
    campo: str,
    ruta_tabla: str,
    campo_tabla: str,
    campos: list[str] | None = None,
    salida: str | None = None,
    capa: str | None = None,
    hoja: str | None = None,
    capa_tabla: str | None = None,
    hoja_tabla: str | None = None,
    normalizar_claves: bool = True,
    quitar_ceros: bool = False,
    prefijo: str = "",
    solo_coincidentes: bool = False,
) -> dict:
    """Une campos de una tabla (Excel, CSV, DBF u otra capa) a una capa por un campo clave. Guarda un archivo nuevo."""
    return locales.unir(
        ruta_capa,
        campo,
        ruta_tabla,
        campo_tabla,
        campos,
        salida,
        capa,
        hoja,
        capa_tabla,
        hoja_tabla,
        normalizar_claves,
        quitar_ceros,
        prefijo,
        solo_coincidentes,
    )


@herramienta("Actualizar campos desde otra tabla", "crea")
def datos_actualizar(
    ruta_capa: str,
    campo: str,
    ruta_tabla: str,
    campo_tabla: str,
    columnas: dict[str, str],
    salida: str | None = None,
    capa: str | None = None,
    hoja: str | None = None,
    capa_tabla: str | None = None,
    hoja_tabla: str | None = None,
    solo_vacios: bool = False,
    normalizar_claves: bool = True,
    quitar_ceros: bool = False,
) -> dict:
    """Actualiza valores de una capa con los de otra tabla. columnas = {campo_destino: campo_origen}. Guarda un archivo nuevo."""
    return locales.actualizar(
        ruta_capa,
        campo,
        ruta_tabla,
        campo_tabla,
        columnas,
        salida,
        capa,
        hoja,
        capa_tabla,
        hoja_tabla,
        solo_vacios,
        normalizar_claves,
        quitar_ceros,
    )


@herramienta("Tabla con coordenadas a puntos", "crea")
def datos_tabla_a_puntos(
    ruta_tabla: str, x: str, y: str, crs: str = "EPSG:4326", salida: str | None = None, hoja: str | None = None
) -> dict:
    """Convierte un Excel o CSV con coordenadas en una capa de puntos (p. ej. estaciones de campo, en UTM: EPSG:32717)."""
    return locales.tabla_a_puntos(ruta_tabla, x, y, crs, salida, hoja)


@herramienta("Reproyectar capa", "crea")
def datos_reproyectar(ruta: str, crs: str, salida: str | None = None, capa: str | None = None) -> dict:
    """Reproyecta una capa vectorial a otro sistema (p. ej. EPSG:32717). Guarda un archivo nuevo."""
    return locales.reproyectar(ruta, crs, salida, capa)


# ================================================================================================== web
@herramienta("Buscar fuentes de datos", "lee")
def web_buscar_fuentes(tema: str | None = None, region: str | None = None) -> dict:
    """Catálogo de fuentes de datos (Perú y mundo) por tema: geología, ríos, cuencas, DEM, lluvia, imágenes, riesgo..."""
    return web.buscar_fuentes(tema, region)


@herramienta("Explorar servicio ArcGIS REST", "lee_web")
def web_explorar_arcgis(url: str) -> dict:
    """Explora un servidor ArcGIS REST (GEOCATMIN, IGN, ANA, CENEPRED u otro): carpetas, servicios, capas y campos."""
    return web.explorar_arcgis(url)


@herramienta("Descargar capa ArcGIS REST", "crea_web")
def web_descargar_arcgis(
    url_capa: str,
    bbox: list[float] | None = None,
    donde: str = "1=1",
    campos: str = "*",
    salida: str | None = None,
    carpeta: str | None = None,
    maximo: int = 200000,
) -> dict:
    """Descarga una capa de un servicio ArcGIS REST recortada a tu zona (bbox en grados) y filtrada (donde, SQL)."""
    return web.descargar_arcgis(url_capa, bbox, donde, campos, salida, carpeta, maximo)


@herramienta("Capas de un WMS", "lee_web")
def web_capas_wms(url: str) -> dict:
    """Lista las capas de un servicio WMS (p. ej. SENAMHI) para cargarlas en QGIS con qgis_cargar_servicio."""
    return web.capas_wms(url)


@herramienta("Buscar imágenes satelitales", "lee_web")
def web_buscar_imagenes(
    bbox: list[float],
    fecha_inicio: str,
    fecha_fin: str,
    nubes_max: float = 20,
    coleccion: str = "sentinel-2-c1-l2a",
    limite: int = 10,
    catalogo_stac: str = "earth-search",
) -> dict:
    """Busca escenas satelitales de tu zona (Sentinel-2 por defecto; catalogo_stac='planetary' para Landsat y otras)."""
    return web.buscar_imagenes(bbox, fecha_inicio, fecha_fin, nubes_max, coleccion, limite, catalogo_stac)


@herramienta("Descargar imagen satelital", "crea_web")
def web_descargar_imagen(
    item_id: str,
    bbox: list[float],
    bandas: list[str] | None = None,
    coleccion: str = "sentinel-2-c1-l2a",
    catalogo_stac: str = "earth-search",
    carpeta: str | None = None,
    compuesto: bool = True,
) -> dict:
    """Descarga solo tu zona de las bandas pedidas de una escena (p. ej. red, green, blue, nir, swir16, swir22)."""
    return web.descargar_imagen(item_id, bbox, bandas, coleccion, catalogo_stac, carpeta, compuesto)


@herramienta("Descargar DEM de 30 m", "crea_web")
def web_dem(bbox: list[float], salida: str | None = None, carpeta: str | None = None, crs_salida: str | None = None) -> dict:
    """DEM Copernicus 30 m de tu zona, gratis y sin cuenta; con crs_salida lo reproyecta (p. ej. EPSG:32717)."""
    return web.dem_copernicus(bbox, salida, carpeta, crs_salida)


@herramienta("Descargar cobertura WorldCover", "crea_web")
def web_cobertura(bbox: list[float], salida: str | None = None, carpeta: str | None = None) -> dict:
    """Cobertura del suelo ESA WorldCover 10 m (el año más reciente) de tu zona."""
    return web.cobertura_worldcover(bbox, salida, carpeta)


@herramienta("Descargar OpenStreetMap", "crea_web")
def web_osm(bbox: list[float], tema: str | None = None, etiqueta: str | None = None, carpeta: str | None = None) -> dict:
    """OpenStreetMap de tu zona: tema (vias, rios, lagos, poblados, edificios, minas, ferrocarril, colegios, salud,
    puentes, cumbres, lineas_electricas) o etiqueta 'clave=valor'."""
    return web.descargar_osm(bbox, tema, etiqueta, carpeta)


@herramienta("Descargar archivo de datos", "crea_web")
def web_descargar_archivo(
    url: str, carpeta: str | None = None, nombre: str | None = None, descomprimir: bool = True, max_mb: float = 3000
) -> dict:
    """Descarga un archivo de datos de una URL (TIF, ZIP, GPKG, CSV, NetCDF...), lo descomprime y anota la fuente."""
    return web.descargar_archivo(url, carpeta, nombre, descomprimir, max_mb)


# ================================================================================================== QGIS
@herramienta("QGIS: proyecto abierto", "lee")
def qgis_estado() -> dict:
    """Proyecto abierto en QGIS: ruta, CRS, capas, layouts y extensión visible."""
    return puentes.qgis("proyecto")


@herramienta("QGIS: capas", "lee")
def qgis_capas() -> list:
    """Capas del proyecto de QGIS con tipo, fuente, CRS y cantidad de elementos."""
    return puentes.qgis("capas")


@herramienta("QGIS: cargar archivo", "crea")
def qgis_cargar(
    ruta: str,
    nombre: str | None = None,
    capa: str | None = None,
    hoja: str | None = None,
    x: str | None = None,
    y: str | None = None,
    crs: str | None = None,
    grupo: str | None = None,
) -> dict:
    """Carga un archivo en QGIS: SHP, GPKG/GDB (capa), TIF, Excel (hoja), CSV (con x/y para puntos), KML, GeoJSON..."""
    return puentes.qgis("cargar_capa", ruta=ruta, nombre=nombre, capa=capa, hoja=hoja, x=x, y=y, crs=crs, grupo=grupo)


@herramienta("QGIS: cargar servicio web", "crea_web")
def qgis_cargar_servicio(
    tipo: str, url: str, capa: str | None = None, nombre: str | None = None, crs: str | None = None, grupo: str | None = None
) -> dict:
    """Agrega un servicio web: tipo = wms, wfs, xyz, arcgis_feature (capa vectorial) o arcgis_map (imagen)."""
    return puentes.qgis("cargar_servicio", tipo=tipo, url=url, capa=capa, nombre=nombre, crs=crs, grupo=grupo)


@herramienta("QGIS: detalle de capa", "lee")
def qgis_info_capa(capa: str) -> dict:
    """Detalle de una capa de QGIS: campos, tipo de geometría, CRS, extensión, estadísticas de bandas."""
    return puentes.qgis("info_capa", capa=capa)


@herramienta("QGIS: tabla de atributos", "lee")
def qgis_atributos(
    capa: str, limite: int = 50, filtro: str | None = None, campos: list[str] | None = None, solo_seleccion: bool = False
) -> dict:
    """Lee la tabla de atributos (con filtro opcional en expresión QGIS, p. ej. "area_ha" > 10)."""
    return puentes.qgis("atributos", capa=capa, limite=limite, filtro=filtro, campos=campos, solo_seleccion=solo_seleccion)


@herramienta("QGIS: valores de un campo", "lee")
def qgis_valores(capa: str, campo: str, limite: int = 200) -> dict:
    """Valores únicos de un campo con su conteo, o estadísticas si es numérico."""
    return puentes.qgis("valores", capa=capa, campo=campo, limite=limite)


@herramienta("QGIS: seleccionar por expresión", "crea")
def qgis_seleccionar(capa: str, expresion: str) -> dict:
    """Selecciona elementos con una expresión QGIS (p. ej. "litologia" LIKE '%granito%')."""
    return puentes.qgis("seleccionar", capa=capa, expresion=expresion)


@herramienta("QGIS: calculadora de campos", "crea")
def qgis_actualizar_campo(
    capa: str,
    campo: str,
    expresion: str,
    filtro: str | None = None,
    tipo: str = "decimal",
    en_copia: bool = True,
    ruta_copia: str | None = None,
) -> dict:
    """Calculadora de campos: crea o actualiza un campo con una expresión (p. ej. $area/10000). Por defecto en una copia."""
    return puentes.qgis(
        "actualizar_campo", capa=capa, campo=campo, expresion=expresion, filtro=filtro, tipo=tipo, en_copia=en_copia, ruta_copia=ruta_copia
    )


@herramienta("QGIS: buscar algoritmos", "lee")
def qgis_buscar_algoritmos(texto: str, limite: int = 40) -> list:
    """Busca entre todos los algoritmos de Processing (QGIS, GDAL, GRASS, SAGA...) por palabras."""
    return puentes.qgis("buscar_algoritmos", texto=texto, limite=limite)


@herramienta("QGIS: ayuda de algoritmo", "lee")
def qgis_ayuda_algoritmo(algoritmo: str) -> dict:
    """Parámetros de un algoritmo de Processing (nombre, tipo, opciones, si es opcional) y su descripción."""
    return puentes.qgis("ayuda_algoritmo", algoritmo=algoritmo)


@herramienta("QGIS: ejecutar algoritmo", "crea")
def qgis_algoritmo(algoritmo: str, parametros: dict, cargar: bool = True, nombre: str | None = None) -> dict:
    """Ejecuta cualquier algoritmo de Processing (p. ej. native:buffer, gdal:slope, native:clip). Las capas se pasan por
    nombre; las salidas sin ruta quedan temporales y se cargan al mapa."""
    return puentes.qgis("ejecutar_algoritmo", algoritmo=algoritmo, parametros=parametros, cargar=cargar, nombre=nombre)


@herramienta("QGIS: simbología", "crea")
def qgis_estilo(
    capa: str,
    tipo: str = "simple",
    campo: str | None = None,
    color: str | None = None,
    color_borde: str | None = None,
    grosor: float | None = None,
    opacidad: float | None = None,
    rampa: str | None = None,
    clases: int = 5,
    metodo: str = "jenks",
    cortes: list[float] | None = None,
    colores: dict[str, str] | None = None,
    invertir: bool = False,
    archivo_estilo: str | None = None,
    forma: str | None = None,
) -> dict:
    """Simbología: tipo = simple, categorizado, graduado, raster_color, sombreado o archivo (.qml/.sld).
    rampa = nombre de rampa de QGIS (Spectral, Viridis, RdYlGn, Blues...); colores = {valor: '#hex'} para categorías.
    En puntos: grosor = tamaño en mm y forma = circulo, cuadrado, rombo, triangulo, estrella o cruz."""
    return puentes.qgis(
        "estilo",
        capa=capa,
        tipo=tipo,
        campo=campo,
        color=color,
        color_borde=color_borde,
        grosor=grosor,
        opacidad=opacidad,
        rampa=rampa,
        clases=clases,
        metodo=metodo,
        cortes=cortes,
        colores=colores,
        invertir=invertir,
        archivo_estilo=archivo_estilo,
        forma=forma,
    )


@herramienta("QGIS: etiquetas", "crea")
def qgis_etiquetas(
    capa: str,
    campo: str,
    tamano: float = 9,
    color: str = "#222222",
    halo: bool = True,
    activar: bool = True,
    letra: str | None = None,
    negrita: bool = False,
) -> dict:
    """Activa o quita etiquetas de una capa con un campo o una expresión. letra = nombre de la fuente
    (p. ej. 'BankGothic Md BT'); por defecto Arial."""
    return puentes.qgis(
        "etiquetas", capa=capa, campo=campo, tamano=tamano, color=color, halo=halo, activar=activar, letra=letra, negrita=negrita
    )


@herramienta("QGIS: acercar", "crea")
def qgis_zoom(capa: str | None = None, bbox: list[float] | None = None, crs: str = "EPSG:4326") -> dict:
    """Acerca el mapa a una capa o a una zona."""
    return puentes.qgis("zoom", capa=capa, bbox=bbox, crs=crs)


@herramienta("QGIS: organizar capas", "cambia")
def qgis_organizar(
    capa: str, visible: bool | None = None, posicion: int | None = None, quitar: bool = False, renombrar: str | None = None
) -> dict:
    """Muestra u oculta, mueve (0 = arriba), renombra o quita una capa del proyecto (el archivo no se borra)."""
    return puentes.qgis("organizar", capa=capa, visible=visible, posicion=posicion, quitar=quitar, renombrar=renombrar)


@herramienta("QGIS: exportar capa", "crea")
def qgis_guardar_capa(capa: str, ruta: str, crs: str | None = None, solo_seleccion: bool = False, cargar: bool = True) -> dict:
    """Exporta una capa a archivo (SHP, GPKG, GeoJSON, KML, XLSX, CSV, DXF o TIF), opcionalmente reproyectada."""
    return puentes.qgis("guardar_capa", capa=capa, ruta=ruta, crs=crs, solo_seleccion=solo_seleccion, cargar=cargar)


@herramienta("QGIS: ver el mapa", "lee")
def qgis_ver_mapa(ancho: int = 1400) -> Image:
    """Captura el mapa visible en QGIS para revisarlo."""
    r = puentes.qgis("exportar_vista", ruta=_tmp_png("mapa"), ancho=ancho)
    return Image(path=r["guardado"])


def _plantilla(nombre: str | None, ext: str) -> str | None:
    """Una plantilla por su ruta o por su nombre dentro del perfil privado."""
    if not nombre or Path(nombre).exists():
        return nombre
    perfil = perfil_estilo()
    if perfil:
        base = Path(nombre).stem.lower()
        for f in sorted(perfil.rglob(f"*{ext}")):
            if f.stem.lower() == base:
                return str(f)
    nota = "" if perfil else "; define CHASKI_PERFIL con tu carpeta de plantillas"
    raise FileNotFoundError(f"No encuentro la plantilla '{nombre}'{nota}")


@herramienta("QGIS: crear layout", "crea")
def qgis_crear_layout(
    nombre: str,
    titulo: str,
    capa_extension: str | None = None,
    tamano: str = "A4",
    orientacion: str = "horizontal",
    subtitulo: str | None = None,
    autor: str | None = None,
    fuente: str | None = None,
    plantilla: str | None = None,
    leyenda: list[str] | None = None,
    grilla: bool = True,
    escala: float | None = None,
) -> dict:
    """Crea un layout con mapa, título, leyenda, escala, norte y grilla. Con 'plantilla' (.qpt) usa tu diseño propio:
    una ruta o solo el nombre de una plantilla del perfil privado (CHASKI_PERFIL), por ejemplo 'mi_a4_vertical'.
    leyenda = capas que van en la leyenda, en ese orden."""
    plantilla = _plantilla(plantilla, ".qpt")
    return puentes.qgis(
        "crear_layout",
        nombre=nombre,
        titulo=titulo,
        capa_extension=capa_extension,
        tamano=tamano,
        orientacion=orientacion,
        subtitulo=subtitulo,
        autor=autor,
        fuente=fuente,
        plantilla=plantilla,
        leyenda=leyenda,
        grilla=grilla,
        escala=escala,
    )


@herramienta("QGIS: exportar layout", "crea")
def qgis_exportar_layout(nombre: str, ruta: str, dpi: int = 300) -> dict:
    """Exporta un layout a PDF, PNG, JPG, TIF o SVG (nunca sobrescribe)."""
    return puentes.qgis("exportar_layout", nombre=nombre, ruta=ruta, dpi=dpi)


@herramienta("QGIS: ver layout", "lee")
def qgis_ver_layout(nombre: str, dpi: int = 60) -> Image:
    """Vista previa de un layout como imagen, para revisarlo antes de exportarlo."""
    r = puentes.qgis("exportar_layout", nombre=nombre, ruta=_tmp_png("layout"), dpi=dpi, sobrescribir=True)
    return Image(path=r["guardado"])


@herramienta("QGIS: guardar o abrir proyecto", "cambia")
def qgis_proyecto(accion: str, ruta: str | None = None, forzar: bool = False, crs: str | None = None) -> dict:
    """accion = guardar_como (copia nueva), guardar (sobre el actual, solo con forzar=True), abrir (otro proyecto)
    o crs (cambia el sistema de coordenadas del proyecto, p. ej. crs='EPSG:32718' para UTM 18 Sur)."""
    return puentes.qgis("proyecto_archivo", accion=accion, ruta=ruta, forzar=forzar, crs=crs)


@herramienta("QGIS: código PyQGIS", "cambia")
def qgis_python(codigo: str) -> dict:
    """Ejecuta código PyQGIS dentro de QGIS (iface, project, processing disponibles; deja un valor en 'resultado').
    Viene desactivado: el usuario lo activa en el menú del complemento."""
    return puentes.qgis("ejecutar_python", codigo=codigo)


# ================================================================================================== ArcGIS Pro y ArcMap
# programa: "pro" (ArcGIS Pro) o "arcmap" (ArcMap 10.x). Si no se indica: .mxd -> ArcMap; lo demás -> Pro si está instalado.
PROGRAMA = "programa: 'pro' (ArcGIS Pro) o 'arcmap' (ArcMap 10.x); vacío = automático (.mxd va a ArcMap)."


@herramienta("ArcGIS: licencia y extensiones", "lee")
def arcgis_estado(programa: str | None = None) -> dict:
    """Versión, licencia y extensiones de ArcGIS Pro o ArcMap en esta PC. La primera llamada tarda unos 20 s
    (carga arcpy); las siguientes son inmediatas."""
    return puentes.arcgis("estado", timeout=300, programa=programa)


@herramienta("ArcGIS: contenido de .aprx o .mxd", "lee")
def arcgis_proyecto(aprx: str, programa: str | None = None) -> dict:
    """Contenido de un proyecto .aprx (Pro) o .mxd (ArcMap): mapas o marcos de datos, capas con su fuente, layouts
    y textos del layout."""
    return puentes.arcgis("proyecto", aprx=aprx, programa=programa)


@herramienta("ArcGIS: describir dato", "lee")
def arcgis_describir(ruta: str, programa: str | None = None) -> dict:
    """Describe un dato con arcpy (clase de entidad, GDB, raster, tabla, carpeta): tipo, CRS, campos, extensión."""
    return puentes.arcgis("describir", ruta=ruta, programa=programa)


@herramienta("ArcGIS: buscar herramientas", "lee")
def arcgis_buscar_herramientas(texto: str, programa: str | None = None) -> dict:
    """Busca herramientas de geoprocesamiento por nombre (p. ej. 'slope', 'buffer', 'zonal')."""
    return puentes.arcgis("buscar", texto=texto, programa=programa)


@herramienta("ArcGIS: ayuda de herramienta", "lee")
def arcgis_ayuda(herramienta: str, programa: str | None = None) -> dict:
    """Sintaxis y parámetros de una herramienta de arcpy (p. ej. 'analysis.Buffer', 'sa.Slope')."""
    return puentes.arcgis("ayuda", nombre=herramienta, programa=programa)


@herramienta("ArcGIS: ejecutar herramienta", "crea")
def arcgis_herramienta(
    herramienta: str, parametros: dict | list, extensiones: list[str] | None = None, salida: str | None = None, programa: str | None = None
) -> dict:
    """Ejecuta una herramienta de arcpy por nombre ('analysis.Buffer', 'management.Clip', 'sa.Slope'...).
    parametros como dict (por nombre) o lista (en orden). extensiones: ['Spatial'] para Spatial Analyst.
    salida: ruta donde guardar el raster que devuelven las herramientas sa.*. Nunca sobrescribe datos."""
    return puentes.arcgis(
        "herramienta", nombre=herramienta, parametros=parametros, extensiones=extensiones, salida=salida, programa=programa
    )


@herramienta("ArcGIS: agregar capas (copia)", "crea")
def arcgis_agregar_capas(
    aprx: str, rutas: list[str], mapa: str | None = None, salida: str | None = None, programa: str | None = None
) -> dict:
    """Agrega datos a un mapa (.aprx) o marco de datos (.mxd) y guarda una COPIA del proyecto (el original queda
    intacto). mapa: nombre del mapa o marco de datos (vacío = el primero)."""
    return puentes.arcgis("agregar_capas", aprx=aprx, rutas=rutas, mapa=mapa, salida=salida, programa=programa)


@herramienta("ArcGIS: cambiar textos (copia)", "crea")
def arcgis_cambiar_textos(
    aprx: str, textos: dict[str, str], layout: str | None = None, salida: str | None = None, programa: str | None = None
) -> dict:
    """Cambia textos del layout (título, autor, fecha...) en un .aprx o .mxd y guarda una COPIA.
    textos = {nombre del elemento o su texto actual completo: texto nuevo}; los textos actuales salen en arcgis_proyecto."""
    return puentes.arcgis("cambiar_textos", aprx=aprx, textos=textos, layout=layout, salida=salida, programa=programa)


@herramienta("ArcGIS: exportar layout", "crea")
def arcgis_exportar_layout(aprx: str, salida: str, layout: str | None = None, dpi: int = 300, programa: str | None = None) -> dict:
    """Exporta un layout de un .aprx (o la página de un .mxd) a PDF, PNG, JPG o TIF. Si el archivo existe, crea
    uno nuevo con sufijo."""
    return puentes.arcgis("exportar_layout", aprx=aprx, layout=layout, salida=salida, dpi=dpi, programa=programa)


@herramienta("ArcGIS: ver layout", "lee")
def arcgis_ver_layout(aprx: str, layout: str | None = None, programa: str | None = None) -> Image:
    """Vista previa (PNG a 110 ppp) de un layout de .aprx o de la página de un .mxd, para revisarlo en el chat."""
    destino = _tmp_png("arcgis_layout")
    if os.path.exists(destino):
        os.remove(destino)
    r = puentes.arcgis("exportar_layout", aprx=aprx, layout=layout, salida=destino, dpi=110, programa=programa)
    return Image(path=r["guardado"])


@herramienta("ArcGIS: código arcpy", "cambia")
def arcgis_python(codigo: str, programa: str | None = None) -> dict:
    """Ejecuta código arcpy (deja el valor en 'resultado'). Desactivado salvo CHASKI_PERMITIR_PYTHON=1.
    En ArcMap el código es Python 2.7."""
    return puentes.arcgis("python", codigo=codigo, programa=programa)


# ================================================================================================== recursos y recetas
@mcp.resource("chaski://fuentes", name="fuentes", title="Catálogo de fuentes de datos", mime_type="application/json")
def recurso_fuentes() -> str:
    """Todas las fuentes de datos que conoce Chaski GIS, con su acceso, temas y licencia."""
    return web.a_json(web.catalogo())


@mcp.resource("chaski://guia", name="guia", title="Guía rápida de Chaski GIS", mime_type="text/markdown")
def recurso_guia() -> str:
    """Convenciones de trabajo: zonas, sistemas de coordenadas del Perú y reglas."""
    return GUIA


GUIA = """# Guía rápida de Chaski GIS by AndeanX
- Zonas (bbox) en grados: [oeste, sur, este, norte]. Ejemplo Cajamarca: [-78.6, -7.25, -78.4, -7.05].
- UTM del Perú (WGS 84): zona 17S = EPSG:32717 (costa y sierra norte), 18S = EPSG:32718 (centro), 19S = EPSG:32719 (sur).
- Nunca se sobrescriben datos: los resultados son archivos nuevos y los proyectos se guardan en copias.
- Antes de unir tablas: datos_comparar_claves. Para datos que no tienes: web_buscar_fuentes y luego descargar.
- Cada descarga deja un *_fuente.txt para citar. Revisa los mapas con qgis_ver_mapa o qgis_ver_layout antes de exportar.
- ArcGIS: las herramientas arcgis_* sirven para Pro y ArcMap 10.x (un .mxd siempre va a ArcMap).
"""


@mcp.prompt(name="mapa_de_mi_zona", title="Mapa temático de una zona")
def receta_mapa(zona: str, tema: str = "geología", tamano: str = "A4", programa: str = "QGIS") -> str:
    """Receta completa: datos de la zona, simbología y layout listo para exportar."""
    return f"""Haz un mapa de {tema} de {zona} en {programa}, tamaño {tamano}.
1. Define la zona en grados [oeste, sur, este, norte] y el UTM que corresponde (17S, 18S o 19S).
2. Busca las fuentes con web_buscar_fuentes("{tema}") y dime qué opciones hay antes de descargar.
3. Descarga solo la zona (web_descargar_arcgis, web_dem, web_osm...) y cárgalo en {programa}.
4. Aplica una simbología clara (categorizada para unidades, rampa para valores) y etiquetas donde ayuden.
5. Crea el layout {tamano} con título, leyenda, escala, norte, grilla y fuentes; revísalo con la vista previa
   y corrige lo que se vea mal antes de exportar a PDF.
No sobrescribas nada y cita las fuentes en el pie del mapa."""


@mcp.prompt(name="unir_tablas", title="Unir una tabla a una capa sin errores")
def receta_unir(capa: str, tabla: str) -> str:
    """Compara las claves, explica lo que no coincide y une solo cuando todo está claro."""
    return f"""Quiero unir la tabla {tabla} a la capa {capa}.
1. Lee las dos con datos_leer y propón el campo clave de cada una.
2. Corre datos_comparar_claves (prueba con quitar_ceros si los códigos tienen ceros a la izquierda).
3. Muéstrame cuántas coinciden, cuáles faltan y cuáles están repetidas, y pregúntame qué hacer con ellas.
4. Une con datos_unir (o datos_actualizar si solo hay que completar valores) y dime dónde quedó el archivo nuevo."""


@mcp.prompt(name="datos_de_mi_zona", title="Qué datos hay para mi zona")
def receta_datos(zona: str, temas: str = "geología, ríos, vías, DEM e imágenes") -> str:
    """Inventario de datos disponibles para una zona, con opciones de descarga."""
    return f"""Para la zona {zona}, dime qué datos puedo conseguir de: {temas}.
Usa web_buscar_fuentes por tema y, para cada fuente, indica resolución o escala, fecha, formato y licencia.
Si te digo cuáles quiero, descárgalos recortados a la zona en una sola carpeta y dame la lista de archivos con su cita."""


def main():
    """chaski-gis              inicia el servidor MCP (así lo llama Claude)
    chaski-gis --version    muestra la versión
    chaski-gis diagnostico  revisa la instalación desde la terminal"""
    import sys

    args = sys.argv[1:]
    if args and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # tildes bien en cualquier consola
    if args and args[0] in ("--version", "-V", "version"):
        print(f"{CREDITO} {__version__}")
        return
    if args and args[0] in ("diagnostico", "diagnóstico", "--diagnostico"):
        import json

        r = chaski_diagnostico(probar_web="--sin-web" not in args, probar_arcgis="--arcgis" in args)
        print(json.dumps(r, ensure_ascii=False, indent=2, default=str))
        return
    if args and args[0] in ("--help", "-h", "ayuda"):
        print(main.__doc__)
        return
    mcp.run()


if __name__ == "__main__":
    main()
