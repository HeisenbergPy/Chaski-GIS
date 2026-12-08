"""Servidor MCP de Chaski GIS by AndeanX.

Herramientas agrupadas por prefijo:
  chaski_*  asesor y estado: recomendaciones paso a paso, ideas de proyectos, consejos de cartografía, diagnóstico
  datos_*   tus archivos (SHP, GPKG, GDB, KML, GPX, Excel, CSV): explorar, leer, unir, geoprocesos, convertir, coordenadas,
            estadísticas y gráficos
  raster_*  rasters sin abrir programas: terreno, índices, recorte, reclasificación, zonas, perfiles, cuencas e
            interpolación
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

from . import CREDITO, __version__, analisis, asesor, hidro, interpolacion, locales, puentes, raster, seccion, web
from .config import carpeta_descargas, conexion_qgis, perfil_estilo
from .nucleo import ARCHIVO_LOG, carpetas_permitidas, compactar, registrador

INSTRUCCIONES = f"""{CREDITO} v{__version__}. Conecta con QGIS, ArcGIS Pro, ArcMap, los datos de la PC y datos geográficos de la web.
Reglas: nunca sobrescribir datos del usuario (los resultados van a archivos nuevos); antes de unir tablas, usa
datos_comparar_claves; para datos que no tiene el usuario, busca primero con web_buscar_fuentes y ofrece opciones
(fuente, resolución, fecha, licencia) antes de descargar; cita la fuente (cada descarga deja un *_fuente.txt).
Las zonas (bbox) van en grados: [oeste, sur, este, norte]. Para el Perú, UTM 17S = EPSG:32717, 18S = 32718, 19S = 32719.
Después de cambiar algo en QGIS, usa qgis_ver_mapa para revisar el resultado. Las herramientas arcgis_* sirven para
ArcGIS Pro y ArcMap 10.x (parámetro programa; un .mxd siempre va a ArcMap).
Si el usuario no sabe por dónde empezar, pide ideas o una recomendación: chaski_recomendar (paso a paso), chaski_ideas
(proyectos) y chaski_consejo (clases, colores, escala, proyección, formatos). Ofrece opciones y recomienda una.
Sin QGIS ni ArcGIS abiertos también se puede trabajar: datos_* (geoprocesos, formatos, coordenadas, gráficos) y
raster_* (pendiente, índices, perfiles, cuencas, interpolación)."""


def _icono() -> list[Icon]:
    f = Path(__file__).with_name("icono.png")
    if not f.exists():
        return []
    return [Icon(src="data:image/png;base64," + base64.b64encode(f.read_bytes()).decode(), mimeType="image/png", sizes=["64x64"])]


mcp = FastMCP("Chaski GIS by AndeanX", instructions=INSTRUCCIONES, website_url="https://github.com/HeisenbergPy/Chaski-GIS", icons=_icono())
herramienta = registrador(mcp)


def _tmp_png(nombre: str) -> str:
    return str(Path(tempfile.gettempdir()) / f"chaski_{nombre}_{os.getpid()}.png")


def _imagen_ligera(ruta: str, nitida: bool = False) -> Image:
    """Vista previa para el modelo: JPEG de 1200 px de lado mayor (1600 si nitida). Un PNG de 1800 px ocupa unas
    4 veces más tokens y el modelo lo achica igual; para revisar un mapa basta con esto."""
    import io

    from PIL import Image as PIL

    with PIL.open(ruta) as im:
        im.load()
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            fondo = PIL.new("RGB", im.size, "white")
            fondo.paste(im, mask=im.getchannel("A"))
            im = fondo
        else:
            im = im.convert("RGB")
        lado = 1600 if nitida else 1200
        im.thumbnail((lado, lado), PIL.LANCZOS)
        b = io.BytesIO()
        im.save(b, "JPEG", quality=82, optimize=True)
    return Image(data=b.getvalue(), format="jpeg")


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


# ================================================================================================== asesor
def _nombres_herramientas() -> list[str]:
    try:
        return sorted(t.name for t in mcp._tool_manager.list_tools())
    except Exception:  # noqa: BLE001
        return []


@herramienta("Qué puede hacer Chaski GIS", "lee")
def chaski_capacidades() -> dict:
    """Todo lo que puede hacer Chaski GIS, por grupo, lo que todavía no hace y por dónde empezar."""
    return asesor.capacidades(_nombres_herramientas())


@herramienta("Recomendar cómo hacerlo", "lee")
def chaski_recomendar(objetivo: str, programa: str | None = None, datos: list[str] | None = None, maximo: int = 2) -> dict:
    """Arma el paso a paso para lo que quieres lograr, dicho con tus palabras (p. ej. 'mapa de pendientes de mi
    microcuenca', 'ver si hay alteración hidrotermal', 'cuenca del río Rímac'): fuentes de datos, herramientas de
    Chaski en cada paso, cómo hacer el mapa (tipo, colores, escala) y errores a evitar. programa = QGIS o ArcGIS."""
    return asesor.recomendar(objetivo, programa, datos, maximo)


@herramienta("Ideas de proyectos", "lee")
def chaski_ideas(tema: str | None = None, nivel: str | None = None, maximo: int = 8) -> dict:
    """Ideas de proyectos, tesis o servicios con su pregunta y producto (temas: geologia, mineria, hidrologia,
    riesgos, ambiente, urbano, agricultura, general; nivel: basico, intermedio, avanzado)."""
    return asesor.ideas(tema, nivel, maximo)


@herramienta("Consejo de cartografía", "lee")
def chaski_consejo(tema: str | None = None) -> dict:
    """Ayuda a decidir: clasificacion, colores, proyeccion, escala, layout, leyenda, dem, imagenes, normalizacion,
    interpolacion, calidad o entrega. Sin tema, lista los disponibles."""
    return asesor.consejo(tema)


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


@herramienta("Geoprocesar capas", "crea")
def datos_geoproceso(
    operacion: str,
    ruta: str,
    otra: str | None = None,
    distancia: float | None = None,
    campo: str | None = None,
    bbox: list[float] | None = None,
    tolerancia: float | None = None,
    disolver: bool = False,
    capa: str | None = None,
    capa_otra: str | None = None,
    salida: str | None = None,
) -> dict:
    """Geoprocesos sin abrir QGIS ni ArcGIS: buffer (distancia en m), recortar (con otra capa o bbox), intersectar,
    diferencia, unir_espacial, contar_en (p. ej. muestras por polígono), disolver (por campo), medir (área en ha,
    longitud, coordenadas UTM), centroides, simplificar o envolvente. Guarda un archivo nuevo."""
    return analisis.geoproceso(operacion, ruta, otra, distancia, campo, bbox, tolerancia, disolver, capa, capa_otra, salida)


@herramienta("Crear capa desde coordenadas", "crea")
def datos_crear(
    geometria: str, coordenadas: list, crs: str = "EPSG:4326", atributos: list[dict] | dict | None = None, salida: str | None = None
) -> dict:
    """Crea puntos, una línea o un polígono desde coordenadas (p. ej. los vértices UTM de una concesión, el punto de
    salida de una cuenca o la línea de un perfil). Para varios polígonos, una lista de listas de vértices."""
    return analisis.crear(geometria, coordenadas, crs, atributos, salida)


@herramienta("Convertir formato", "crea")
def datos_convertir(ruta: str, formato: str, salida: str | None = None, capa: str | None = None) -> dict:
    """Convierte una capa: shp, gpkg, geojson, kml o kmz (Google Earth), gpx (GPS), dxf (AutoCAD), csv o xlsx (con
    coordenadas). Lee también KMZ y KML con carpetas, y GPX de GPS o Avenza."""
    return analisis.convertir(ruta, formato, salida, capa)


@herramienta("Convertir coordenadas", "lee")
def datos_coordenadas(puntos: list, de_crs: str = "EPSG:4326", a_crs: str | None = None) -> dict:
    """Convierte coordenadas entre grados decimales, grados-minutos-segundos y UTM (o el sistema que pidas). puntos:
    [[este, norte], ...] o [[lon, lat], ...], o textos como '12°03'45"S 77°02'30"W' o '-12.06, -77.04' (lat, lon)."""
    return analisis.coordenadas(puntos, de_crs, a_crs)


@herramienta("Estadísticas de una tabla o capa", "lee")
def datos_estadisticas(
    ruta: str,
    campos: list[str] | None = None,
    por: str | None = None,
    capa: str | None = None,
    hoja: str | None = None,
    salida: str | None = None,
) -> dict:
    """Resumen numérico y, con 'por', totales por grupo (en polígonos: área en ha y %; en líneas: km). Con salida,
    guarda la tabla (xlsx o csv) para el informe."""
    return analisis.estadisticas(ruta, campos, por, capa, hoja, salida)


@herramienta("Gráfico para informe", "crea")
def datos_grafico(
    ruta: str,
    tipo: str = "barras",
    x: str | None = None,
    y: str | None = None,
    por: str | None = None,
    titulo: str | None = None,
    salida: str | None = None,
    capa: str | None = None,
    hoja: str | None = None,
) -> dict:
    """Gráfico PNG (barras, barras_h, torta, histograma, dispersion, linea o caja) desde una tabla o capa. Ej.: área
    por unidad geológica: tipo='barras_h', por='UNIDAD', y='area_ha'."""
    return analisis.grafico(ruta, tipo, x, y, por, titulo, salida, capa, hoja)


# ================================================================================================== raster
@herramienta("Terreno desde el DEM", "crea")
def raster_terreno(
    dem: str,
    productos: list[str] | None = None,
    z_factor: float = 1.0,
    azimut: float = 315.0,
    altura: float = 45.0,
    carpeta: str | None = None,
) -> dict:
    """Pendiente (grados), pendiente_pct, orientacion, sombreado y rugosidad desde un DEM, sin abrir programas."""
    return raster.terreno(dem, productos, z_factor, azimut, altura, carpeta)


@herramienta("Índice espectral", "crea")
def raster_indice(
    indice: str, bandas: dict[str, str] | None = None, ruta: str | None = None, orden: list[str] | None = None, salida: str | None = None
) -> dict:
    """NDVI, NDWI, MNDWI, NDBI, NDMI, NBR, SAVI, EVI, BSI y razones para geología (oxidos_hierro, arcillas, ferrosos).
    bandas = {'red': ruta, 'nir': ruta, ...} (como las baja web_descargar_imagen) o ruta multibanda + orden."""
    return raster.indice(indice, bandas, ruta, orden, salida)


@herramienta("Recortar o reproyectar raster", "crea")
def raster_recortar(
    ruta: str,
    bbox: list[float] | None = None,
    capa_corte: str | None = None,
    crs_salida: str | None = None,
    resolucion: float | None = None,
    salida: str | None = None,
) -> dict:
    """Recorta un raster con un bbox en grados o una capa de polígonos y, si se pide, lo reproyecta (p. ej. a
    EPSG:32718) o cambia su resolución."""
    return raster.recortar(ruta, bbox, capa_corte, crs_salida, resolucion, salida)


@herramienta("Reclasificar raster", "crea")
def raster_reclasificar(
    ruta: str,
    limites: list[float] | None = None,
    metodo: str = "naturales",
    clases: int = 5,
    etiquetas: list[str] | None = None,
    salida: str | None = None,
) -> dict:
    """Clases 1..n con cortes propios (p. ej. pendientes [0, 5, 15, 25, 45, 90]) o por método (naturales, cuantiles,
    iguales). Devuelve hectáreas y porcentaje de cada clase."""
    return raster.reclasificar(ruta, limites, metodo, clases, etiquetas, salida)


@herramienta("Estadísticas de raster por zonas", "crea")
def raster_estadisticas(ruta: str, zonas: str | None = None, campo: str | None = None, banda: int = 1, salida: str | None = None) -> dict:
    """Estadísticas del raster completo (con histograma) o por polígono (media, mín, máx, desviación), p. ej.
    pendiente media por unidad geológica o NDVI medio por parcela."""
    return raster.estadisticas(ruta, zonas, campo, banda, salida)


@herramienta("Perfil topográfico y geológico", "crea")
def raster_perfil(
    dem: str,
    puntos: list[list[float]] | None = None,
    crs: str = "EPSG:4326",
    ruta_linea: str | None = None,
    muestras: int = 400,
    geologia: str | None = None,
    campo_geologia: str | None = None,
    exageracion: float | None = None,
    titulo: str | None = None,
    salida: str | None = None,
) -> dict:
    """Perfil A-A' entre puntos (en crs) o a lo largo de una línea: CSV y gráfico PNG. Con una capa de geología y su
    campo, colorea debajo del perfil la unidad que corta en cada tramo y lista los tramos."""
    return raster.perfil(dem, puntos, crs, ruta_linea, muestras, geologia, campo_geologia, exageracion, titulo, salida)


@herramienta("Cuenca y red de drenaje", "crea")
def raster_cuenca(
    dem: str,
    salida_xy: list[float] | None = None,
    crs_punto: str = "EPSG:4326",
    umbral_km2: float | None = None,
    radio_ajuste_m: float = 300.0,
    carpeta: str | None = None,
) -> dict:
    """Cuenca desde el punto de salida [x, y] (en crs_punto; se ajusta al cauce más cercano): relleno, D8, acumulación,
    red de drenaje con orden de Strahler (GPKG), figura y morfometría (área, Kc, Kf, relieve, densidad de drenaje,
    integral hipsométrica). Sin punto: solo la red."""
    return hidro.cuenca(dem, salida_xy, crs_punto, umbral_km2, radio_ajuste_m, carpeta)


@herramienta("Interpolar puntos (IDW o kriging)", "crea")
def raster_interpolar(
    ruta: str,
    campo: str,
    metodo: str = "kriging",
    celda: float | None = None,
    vecinos: int | None = None,
    potencia: float = 2.0,
    modelo: str = "auto",
    log: bool | None = None,
    mascara: str | None = None,
    capa: str | None = None,
    salida: str | None = None,
) -> dict:
    """Superficie desde puntos: kriging ordinario (semivariograma auto, esferico, exponencial o gaussiano) o idw.
    Da validación cruzada (RMSE, R²) para comparar métodos, desviación del kriging y figura. log=None decide log10 por
    el sesgo; '<LD' vale LD/2. Recorta a la envolvente de los puntos o a mascara."""
    return interpolacion.interpolar(ruta, campo, metodo, celda, vecinos, potencia, modelo, log, mascara, capa, salida)


@herramienta("Sección geológica A-A'", "crea")
def raster_seccion_geologica(
    dem: str,
    puntos: list[list[float]],
    geologia: str,
    campo_geologia: str,
    crs: str = "EPSG:4326",
    estructuras: str | None = None,
    campo_buzamiento: str | None = None,
    campo_direccion: str | None = None,
    campo_rumbo: str | None = None,
    buzamientos: dict[str, list[float]] | None = None,
    fallas: str | None = None,
    ancho_banda: float = 1000.0,
    profundidad: float | None = None,
    exageracion: float = 1.0,
    colores: dict[str, str] | None = None,
    titulo: str | None = None,
    salida: str | None = None,
    cobertura: list[str] | None = None,
    pliegues: str | None = None,
    lugares: list[str] | None = None,
    campo_litologia: str | None = None,
    campo_nombre: str | None = None,
    fuente: str | None = None,
    columna: list[str] | None = None,
    espesores: dict[str, float] | None = None,
) -> dict:
    """Sección geológica interpretativa entre A y A' (puntos en crs): topografía, unidades que corta, contactos y
    fallas proyectados en profundidad con el BUZAMIENTO APARENTE. Los buzamientos salen de tus medidas (estructuras:
    capa de puntos con buzamiento y dirección de buzamiento, o rumbo con la regla de la mano derecha, dentro de
    ancho_banda metros de la línea) o de buzamientos = {'unidad': [buzamiento, dirección]}. Sin dato, el contacto va
    vertical y punteado. Los depósitos cuaternarios (o los de 'cobertura') van como manto delgado. exageracion = 1 para no
    deformar los buzamientos. Sale PNG, SVG editable y CSV de contactos.
    Lámina como las de los boletines: colores oficiales (COLOR_OFICIAL de GEOCATMIN), tramas por litología
    (campo_litologia), leyenda por edad con nombres (campo_nombre), fallas con su cinemática, ejes de pliegues
    (pliegues: capa de ejes), ríos y poblados que cruza (lugares: capas con nombre) y fuente al pie.
    Con buzamientos, el subsuelo se arma con la columna estratigráfica: orden por edad (o columna = [de la más joven a
    la más antigua]) y espesores de la capa (o espesores = {'unidad': m}); así aparecen las unidades que no afloran.
    Con GEOCATMIN, el campo de buzamientos sirve tal cual (la dirección puede venir como NE, SO...)."""
    return seccion.seccion(
        dem,
        puntos,
        geologia,
        campo_geologia,
        crs,
        estructuras,
        campo_buzamiento,
        campo_direccion,
        campo_rumbo,
        buzamientos,
        fallas,
        ancho_banda,
        profundidad,
        exageracion,
        colores,
        titulo,
        salida,
        cobertura,
        pliegues=pliegues,
        lugares=lugares,
        campo_litologia=campo_litologia,
        campo_nombre=campo_nombre,
        fuente=fuente,
        columna=columna,
        espesores=espesores,
    )


# ================================================================================================== web
@herramienta("Ubicar un lugar", "lee_web")
def web_geocodificar(lugar: str, pais: str | None = "pe", limite: int = 5) -> dict:
    """Ubica un lugar por su nombre (distrito, ciudad, río, cerro, mina) y da su bbox en grados y la zona UTM sugerida."""
    return web.geocodificar(lugar, pais, limite)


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
    """Carga un archivo en QGIS: SHP, GPKG/GDB (capa), TIF, Excel (hoja), CSV o Excel con x/y (puntos; crs de esas
    coordenadas, p. ej. EPSG:32718), KML, GeoJSON..."""
    return puentes.qgis("cargar_capa", ruta=ruta, nombre=nombre, capa=capa, hoja=hoja, x=x, y=y, crs=crs, grupo=grupo)


@herramienta("QGIS: cargar servicio web", "crea_web")
def qgis_cargar_servicio(
    tipo: str,
    url: str | None = None,
    capa: str | None = None,
    nombre: str | None = None,
    crs: str | None = None,
    grupo: str | None = None,
    zmax: int | None = None,
) -> dict:
    """Agrega un servicio web: tipo = satelite, wms, wfs, xyz, arcgis_feature (capa vectorial) o arcgis_map (imagen).

    Imagen satelital de alta resolución: tipo="satelite" (sin url) y capa = "auto" (recomendado), "google",
    "google_hibrido" (con nombres), "bing", "esri" o "esri_clarity". Con "auto" mide en la zona que se ve en el mapa
    hasta qué zoom tiene imagen real cada servidor (cambia por lugar: en zonas rurales del Perú Esri suele llegar al
    17 ≈1,2 m/píxel y Google o Bing al 19-20 ≈0,15-0,3 m), carga el más nítido con ese zoom como máximo y devuelve la
    comparación y el crédito, que debe ir en la fuente del mapa. Haz zoom a la zona antes de pedirla. En xyz, zmax
    es el zoom máximo del servidor (19 si no se indica)."""
    return puentes.qgis("cargar_servicio", tipo=tipo, url=url, capa=capa, nombre=nombre, crs=crs, grupo=grupo, zmax=zmax)


@herramienta("QGIS: detalle de capa", "lee")
def qgis_info_capa(capa: str) -> dict:
    """Detalle de una capa de QGIS: campos, tipo de geometría, CRS, extensión, estadísticas de bandas."""
    return puentes.qgis("info_capa", capa=capa)


@herramienta("QGIS: tabla de atributos", "lee")
def qgis_atributos(
    capa: str, limite: int = 25, filtro: str | None = None, campos: list[str] | None = None, solo_seleccion: bool = False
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
def qgis_buscar_algoritmos(texto: str, limite: int = 20) -> list:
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
    modo: str | None = None,
) -> dict:
    """Simbología: tipo = simple, categorizado, graduado, raster_color, sombreado o archivo (.qml/.sld).
    rampa = nombre de rampa de QGIS (Spectral, Viridis, RdYlGn, Blues...) o colores propios separados por comas
    ('#2d6a4f,#f1e3c6,#8d6e63,#ffffff', de menor a mayor); colores = {valor: '#hex'} para categorías,
    y la leyenda sigue ese orden. En puntos: grosor = tamaño en mm y forma = circulo, cuadrado, rombo, triangulo,
    estrella o cruz. modo = multiplicar (un sombreado sobre la geología), pantalla, superponer o normal."""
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
        modo=modo,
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
    capa: str,
    visible: bool | None = None,
    posicion: int | None = None,
    quitar: bool = False,
    renombrar: str | None = None,
    grupo: str | None = None,
) -> dict:
    """Muestra u oculta, mueve (0 = arriba), renombra o quita una capa del proyecto (el archivo no se borra). grupo =
    la pone en un grupo del árbol de capas (se crea si no existe), para dejar el proyecto ordenado."""
    return puentes.qgis("organizar", capa=capa, visible=visible, posicion=posicion, quitar=quitar, renombrar=renombrar, grupo=grupo)


@herramienta("QGIS: exportar capa", "crea")
def qgis_guardar_capa(capa: str, ruta: str, crs: str | None = None, solo_seleccion: bool = False, cargar: bool = True) -> dict:
    """Exporta una capa a archivo (SHP, GPKG, GeoJSON, KML, XLSX, CSV, DXF o TIF), opcionalmente reproyectada."""
    return puentes.qgis("guardar_capa", capa=capa, ruta=ruta, crs=crs, solo_seleccion=solo_seleccion, cargar=cargar)


@herramienta("QGIS: ver el mapa", "lee")
def qgis_ver_mapa(ancho: int = 1200, nitida: bool = False) -> Image:
    """Captura el mapa visible en QGIS para revisarlo (nitida=True solo si hay que leer textos pequeños)."""
    r = puentes.qgis("exportar_vista", ruta=_tmp_png("mapa"), ancho=ancho)
    return _imagen_ligera(r["guardado"], nitida)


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
    marcos: dict[str, dict] | None = None,
    textos: dict[str, str] | None = None,
) -> dict:
    """Crea un layout con mapa, título, leyenda, escala, norte y grilla. Con 'plantilla' (.qpt) usa tu diseño propio:
    una ruta o solo el nombre de una plantilla del perfil privado (CHASKI_PERFIL), por ejemplo 'mi_a4_vertical'.
    leyenda = capas que van en la leyenda, en ese orden.
    marcos (con plantilla): mapas secundarios por su id, p. ej. {"ubicacion": {"capas": ["Departamentos"],
    "capa": "Departamentos", "crs": "EPSG:4326", "muestra": "mapa"}, "detalle": {"capas": ["Imagen"], "bbox": [...],
    "escala": 30000}}. capas = las que se ven en ese mapa; muestra = dibuja como recuadro el encuadre de otro mapa;
    fondo = color de fondo del mapa (p. ej. '#bfe3f5' para el mar). textos = {id del texto en la plantilla: texto nuevo}."""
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
        marcos=marcos,
        textos=textos,
    )


@herramienta("QGIS: exportar layout", "crea")
def qgis_exportar_layout(nombre: str, ruta: str, dpi: int = 300) -> dict:
    """Exporta un layout a PDF, PNG, JPG, TIF o SVG (nunca sobrescribe)."""
    return puentes.qgis("exportar_layout", nombre=nombre, ruta=ruta, dpi=dpi)


@herramienta("QGIS: ver layout", "lee")
def qgis_ver_layout(nombre: str, dpi: int = 60, nitida: bool = False) -> Image:
    """Vista previa de un layout como imagen, para revisarlo antes de exportarlo (nitida=True para leer textos chicos)."""
    r = puentes.qgis("exportar_layout", nombre=nombre, ruta=_tmp_png("layout"), dpi=dpi, sobrescribir=True)
    return _imagen_ligera(r["guardado"], nitida)


@herramienta("QGIS: abrir layout en el diseñador", "lee")
def qgis_abrir_layout(nombre: str) -> dict:
    """Abre el layout en el diseñador de QGIS, para verlo y seguir editándolo a mano."""
    return puentes.qgis("abrir_layout", nombre=nombre)


@herramienta("QGIS: guardar o abrir proyecto", "cambia")
def qgis_proyecto(accion: str, ruta: str | None = None, forzar: bool = False, crs: str | None = None, color: str | None = None) -> dict:
    """accion = guardar_como (copia nueva), guardar (sobre el actual, solo con forzar=True), abrir (otro proyecto),
    crs (cambia el sistema de coordenadas del proyecto, p. ej. crs='EPSG:32718' para UTM 18 Sur)
    o fondo (color de fondo del mapa, p. ej. color='#bfe3f5' para que el mar se vea celeste)."""
    return puentes.qgis("proyecto_archivo", accion=accion, ruta=ruta, forzar=forzar, crs=crs, color=color)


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
def arcgis_ver_layout(aprx: str, layout: str | None = None, programa: str | None = None, nitida: bool = False) -> Image:
    """Vista previa de un layout de .aprx o de la página de un .mxd, para revisarlo en el chat (nitida=True para leer
    textos chicos)."""
    destino = _tmp_png("arcgis_layout")
    if os.path.exists(destino):
        os.remove(destino)
    r = puentes.arcgis("exportar_layout", aprx=aprx, layout=layout, salida=destino, dpi=110, programa=programa)
    return _imagen_ligera(r["guardado"], nitida)


@herramienta("ArcGIS Pro: crear proyecto", "crea")
def arcgis_crear_proyecto(
    ruta: str, mapa: str = "Mapa", crs: str | None = None, plantilla: str | None = None, fondo: str | None = None
) -> dict:
    """Crea un proyecto .aprx nuevo con un mapa vacío (sin mapa base), por ejemplo en crs='EPSG:32718'.
    plantilla: un .aprx propio para partir de él (por defecto, el proyecto en blanco de ArcGIS Pro);
    fondo: color de fondo del mapa (p. ej. '#bfe3f5' para que el mar se vea celeste)."""
    return puentes.arcgis("crear_proyecto", timeout=300, ruta=ruta, mapa=mapa, crs=crs, plantilla=plantilla, fondo=fondo, programa="pro")


@herramienta("ArcGIS Pro: simbología (copia)", "crea")
def arcgis_estilo(
    aprx: str,
    capa: str,
    tipo: str = "simple",
    campo: str | None = None,
    colores: dict[str, str] | None = None,
    color: str | None = None,
    color_borde: str | None = None,
    grosor: float | None = None,
    transparencia: int | None = None,
    archivo_estilo: str | None = None,
    rampa: str | None = None,
    modo: str | None = None,
    forma: str | None = None,
    mapa: str | None = None,
    salida: str | None = None,
) -> dict:
    """Simbología de una capa de un .aprx; guarda una COPIA. tipo = simple, valores_unicos (con campo y
    colores = {valor: '#hex'}), estirado (raster, con rampa) o archivo (.lyrx propio, en archivo_estilo o por su
    nombre en el perfil). grosor en mm; transparencia 0 a 100; modo = 'multiplicar' (sombreados sobre la geología);
    forma de puntos: circulo, cuadrado, rombo, triangulo, estrella o cruz."""
    archivo_estilo = _plantilla(archivo_estilo, ".lyrx")
    return puentes.arcgis(
        "estilo",
        aprx=aprx,
        capa=capa,
        tipo=tipo,
        campo=campo,
        colores=colores,
        color=color,
        color_borde=color_borde,
        grosor=grosor,
        transparencia=transparencia,
        archivo_estilo=archivo_estilo,
        rampa=rampa,
        modo=modo,
        forma=forma,
        mapa=mapa,
        salida=salida,
        programa="pro",
    )


@herramienta("ArcGIS Pro: etiquetas (copia)", "crea")
def arcgis_etiquetas(
    aprx: str,
    capa: str,
    campo: str,
    tamano: float = 9,
    color: str = "#222222",
    letra: str | None = None,
    negrita: bool = False,
    halo: bool = True,
    activar: bool = True,
    mapa: str | None = None,
    salida: str | None = None,
) -> dict:
    """Etiquetas de una capa de un .aprx con un campo, en la letra y tamaño pedidos; guarda una COPIA."""
    return puentes.arcgis(
        "etiquetas",
        aprx=aprx,
        capa=capa,
        campo=campo,
        tamano=tamano,
        color=color,
        letra=letra,
        negrita=negrita,
        halo=halo,
        activar=activar,
        mapa=mapa,
        salida=salida,
        programa="pro",
    )


@herramienta("ArcGIS Pro: ordenar capas (copia)", "crea")
def arcgis_organizar(
    aprx: str,
    capa: str,
    visible: bool | None = None,
    renombrar: str | None = None,
    quitar: bool = False,
    debajo_de: str | None = None,
    encima_de: str | None = None,
    mapa: str | None = None,
    salida: str | None = None,
) -> dict:
    """Mueve (debajo_de / encima_de otra capa), enciende o apaga, renombra o quita una capa; guarda una COPIA."""
    return puentes.arcgis(
        "organizar",
        aprx=aprx,
        capa=capa,
        visible=visible,
        renombrar=renombrar,
        quitar=quitar,
        debajo_de=debajo_de,
        encima_de=encima_de,
        mapa=mapa,
        salida=salida,
        programa="pro",
    )


@herramienta("ArcGIS Pro: layout desde plantilla (copia)", "crea")
def arcgis_crear_layout(
    aprx: str,
    plantilla: str,
    marcos: dict[str, dict] | None = None,
    textos: dict[str, str] | None = None,
    leyenda: list[str] | None = None,
    salida: str | None = None,
) -> dict:
    """Importa un layout de plantilla (.pagx, una ruta o su nombre en el perfil privado) y apunta cada marco de mapa:
    marcos = {"mapa": {"mapa": "Mapa", "capa": "Geología"}, "detalle": {"mapa": "Detalle", "bbox": [...],
    "escala": 10000, "muestra": "detalle", "fondo": "#bfe3f5"}}; textos = {nombre del elemento de texto: texto}
    ('sistema' se llena solo); leyenda = capas del
    mapa principal en ese orden. Los mapas vacíos de la plantilla se quitan. Guarda una COPIA del proyecto."""
    plantilla = _plantilla(plantilla, ".pagx")
    return puentes.arcgis(
        "crear_layout", aprx=aprx, plantilla=plantilla, marcos=marcos, textos=textos, leyenda=leyenda, salida=salida, programa="pro"
    )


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
- Asesor: chaski_recomendar (paso a paso de un trabajo), chaski_ideas (proyectos) y chaski_consejo (decisiones).
- Sin programas abiertos: datos_geoproceso, datos_convertir (KML, KMZ, GPX, DXF), datos_coordenadas, datos_grafico,
  raster_terreno, raster_indice, raster_reclasificar, raster_estadisticas, raster_perfil, raster_seccion_geologica,
  raster_cuenca y raster_interpolar.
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


@mcp.prompt(name="plan_de_trabajo", title="Plan paso a paso para un trabajo")
def receta_plan(objetivo: str, zona: str = "", programa: str = "QGIS") -> str:
    """Convierte una idea en un plan concreto con las herramientas de Chaski y lo ejecuta con tu visto bueno."""
    return f"""Quiero lograr esto: {objetivo}. Zona: {zona or "por definir"}. Programa: {programa}.
1. Usa chaski_recomendar con mi objetivo y ubica la zona con web_geocodificar si hace falta.
2. Muéstrame el plan en pasos cortos: datos y fuentes, qué hace cada herramienta, el tipo de mapa y lo que entregaré.
3. Pregúntame solo lo que falte (escala, tamaño de lámina, plantilla) y recomienda una opción en cada duda.
4. Con mi visto bueno, ejecútalo paso a paso, revisa cada resultado y al final dame la lista de archivos y las fuentes."""


@mcp.prompt(name="elegir_idea", title="Ayúdame a elegir un proyecto")
def receta_idea(tema: str = "", nivel: str = "", tiempo: str = "") -> str:
    """Propone ideas de proyecto, las compara y ayuda a elegir la mejor para ti."""
    detalle = (f" de {tema}" if tema else "") + (f", nivel {nivel}" if nivel else "") + (f", en {tiempo}" if tiempo else "")
    return f"""Quiero hacer un proyecto GIS{detalle}.
1. Usa chaski_ideas para proponerme de 3 a 5 ideas con su pregunta y producto.
2. Compáralas en una tabla corta: datos que necesitan, dificultad, tiempo y qué tan vistoso queda el resultado.
3. Recomiéndame una y explica por qué; si la acepto, arma el plan con chaski_recomendar."""


@mcp.prompt(name="seccion_geologica", title="Sección geológica A-A' con buzamientos")
def receta_seccion(zona: str, desde: str = "", hasta: str = "", datos_estructurales: str = "") -> str:
    """Sección geológica interpretativa con la geología de INGEMMET, fallas y tus buzamientos."""
    return f"""Haz una sección geológica en {zona}{f" de {desde}" if desde else ""}{f" a {hasta}" if hasta else ""}.
1. Ubica los extremos (web_geocodificar o mis coordenadas) y propón una línea perpendicular al rumbo de las capas si no
   te la doy; dime su rumbo y largo.
2. Baja el DEM (web_dem) y la geología 50k y las fallas de GEOCATMIN (web_descargar_arcgis) con margen.
3. Usa mis datos estructurales {datos_estructurales or "(si no tengo, pregúntame un buzamiento por unidad)"} y explica qué
   buzamiento aparente sale en cada contacto.
4. Corre raster_seccion_geologica con exageración 1 y dame el PNG, el SVG para editar y la tabla de contactos; avísame de
   los contactos sin dato y de cómo mejorarla."""


@mcp.prompt(name="perfil_geologico", title="Perfil topográfico y geológico A-A'")
def receta_perfil(zona: str, puntos: str = "") -> str:
    """Perfil con el DEM y la geología de INGEMMET, listo para el informe."""
    return f"""Haz un perfil topográfico y geológico en {zona}{f" entre {puntos}" if puntos else ""}.
1. Ubica la zona (web_geocodificar), baja el DEM (web_dem, en UTM) y la geología 50k de GEOCATMIN (web_descargar_arcgis).
2. Si no te doy puntos, propón un corte que cruce las unidades principales y pregúntame.
3. Corre raster_perfil con la geología y su campo de unidad; dime la exageración vertical usada.
4. Dame el gráfico, la tabla de tramos (unidad, desde, hasta) y la línea A-A' para el mapa."""


compactar(mcp)  # al final: todas las herramientas ya están registradas


def main():
    """chaski-gis                         inicia el servidor MCP por stdio (así lo llaman Claude, Codex, Gemini...)
    chaski-gis --http [--puerto 8765]  servidor MCP por HTTP, solo en esta PC (clientes que no usan stdio)
    chaski-gis configurar <agente>     conecta Chaski GIS con Claude Desktop, Claude Code, Codex, Gemini CLI, Cursor,
                                       VS Code, Windsurf o LM Studio (chaski-gis configurar lista: ver opciones)
    chaski-gis herramientas            herramientas por grupo y lo que ocupan en tokens
    chaski-gis --version               muestra la versión
    chaski-gis diagnostico             revisa la instalación desde la terminal

    Variable CHASKI_GRUPOS (p. ej. qgis,web): publica solo esos grupos, útil con modelos de poco contexto."""
    import sys

    args = sys.argv[1:]
    if args and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # tildes bien en cualquier consola
    if args and args[0] in ("configurar", "configure"):
        from . import clientes

        sys.exit(clientes.main(args[1:]))
    if args and args[0] in ("herramientas", "tools"):
        import asyncio
        import json

        grupos: dict[str, list] = {}
        for t in asyncio.run(mcp.list_tools()):
            tam = len(json.dumps({"n": t.name, "d": t.description, "p": t.inputSchema}, ensure_ascii=False)) // 3
            grupos.setdefault(t.name.split("_", 1)[0], []).append((t.name, tam))
        for g, lista in grupos.items():
            print(f"{g:8} {len(lista):3} herramientas  ~{sum(x[1] for x in lista):6} tokens  {', '.join(x[0] for x in lista)}")
        return
    if "--http" in args:
        mcp.settings.host = "127.0.0.1"  # solo esta PC: el servidor puede tocar tus archivos y programas
        mcp.settings.port = int(args[args.index("--puerto") + 1]) if "--puerto" in args else 8765
        mcp.run(transport="streamable-http")
        return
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
