"""Asesor de Chaski GIS: recomienda cómo hacer un trabajo (paso a paso con las herramientas de Chaski), propone ideas de
proyectos y da consejos de cartografía para elegir clases, colores, escala, proyección o formatos de entrega.

Todo sale de catálogos editables (catalogo/flujos.yaml e ideas.yaml), sin conexión a internet.
"""

from __future__ import annotations

import functools
import re
import unicodedata
from pathlib import Path

import yaml

CARPETA = Path(__file__).with_name("catalogo")


@functools.lru_cache(maxsize=1)
def flujos() -> list[dict]:
    return yaml.safe_load((CARPETA / "flujos.yaml").read_text(encoding="utf-8"))["flujos"]


@functools.lru_cache(maxsize=1)
def _ideas_y_consejos() -> dict:
    return yaml.safe_load((CARPETA / "ideas.yaml").read_text(encoding="utf-8"))


def _limpio(t: str) -> str:
    t = unicodedata.normalize("NFKD", t.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9 ]+", " ", t)


def _puntaje(flujo: dict, texto: str) -> float:
    t = f" {_limpio(texto)} "
    p = 0.0
    for w in flujo.get("palabras", []):
        w = _limpio(w).strip()
        if not w:
            continue
        if f" {w} " in t:
            p += 2 + 0.5 * w.count(" ")
        elif w in t:
            p += 1
    for w in _limpio(flujo["titulo"]).split():
        if len(w) > 4 and f" {w} " in t:
            p += 0.5
    return p


def recomendar(objetivo: str, programa: str | None = None, datos: list[str] | None = None, maximo: int = 2) -> dict:
    """Plan de trabajo para un objetivo dicho con tus palabras. Devuelve los flujos que mejor encajan con sus pasos,
    las herramientas de Chaski de cada paso, las fuentes de datos, cómo hacer el mapa y errores a evitar."""
    from . import web

    if not objetivo or not objetivo.strip():
        raise ValueError("Cuéntame qué quieres lograr (p. ej. 'mapa de pendientes de mi microcuenca')")
    ranking = sorted(((f, _puntaje(f, objetivo)) for f in flujos()), key=lambda x: -x[1])
    elegidos = [f for f, p in ranking if p > 0][: max(1, maximo)]
    if not elegidos:
        return {
            "encontrado": False,
            "mensaje": "No tengo un flujo armado para eso; puedo combinar herramientas. Estos son los temas que domino:",
            "temas": [{"id": f["id"], "titulo": f["titulo"], "para": f["para"]} for f in flujos()],
            "siguiente": "Usa chaski_capacidades para ver todo lo que puedo hacer o cuéntame más del objetivo",
        }
    prog = (programa or "").lower()
    fuentes = {x["id"]: x for x in web.catalogo()}
    planes = []
    for f in elegidos:
        pasos = []
        for i, s in enumerate(f["pasos"], start=1):
            h = list(s["herramientas"])
            if "qgis" in prog:
                h = [x for x in h if not x.startswith("arcgis_")] or h
            elif "arc" in prog or "pro" in prog:
                h = [x for x in h if not x.startswith("qgis_")] or h
            paso = {"n": i, "hacer": s["hacer"], "herramientas": h}
            if s.get("nota"):
                paso["nota"] = s["nota"]
            pasos.append(paso)
        planes.append(
            {
                "flujo": f["id"],
                "titulo": f["titulo"],
                "para": f["para"],
                "fuentes": [
                    {"id": k, "nombre": fuentes[k]["nombre"], "licencia": fuentes[k].get("licencia")}
                    for k in f.get("fuentes", [])
                    if k in fuentes
                ],
                "pasos": pasos,
                "mapa": f.get("mapa", {}),
                "consejos": f.get("consejos", []),
                "errores_comunes": f.get("errores", []),
            }
        )
    r = {"encontrado": True, "objetivo": objetivo, "planes": planes}
    if datos:
        r["tus_datos"] = [{"ruta": d, "sugerencia": "revísalo primero con datos_leer (columnas, CRS, extensión)"} for d in datos]
    r["siguiente"] = "Propón el plan al usuario, pregunta lo que falte (zona, escala, programa) y ejecútalo paso a paso"
    return r


def ideas(tema: str | None = None, nivel: str | None = None, maximo: int = 8) -> dict:
    """Ideas de proyectos o tesis con su pregunta, producto y el flujo para hacerlas."""
    todas = _ideas_y_consejos()["ideas"]
    sel = todas
    if tema:
        t = _limpio(tema)
        sel = [i for i in sel if _limpio(i["tema"]) in t or t in _limpio(i["tema"]) or t in _limpio(i["titulo"] + " " + i["pregunta"])]
    if nivel:
        sel = [i for i in sel if i["nivel"] == _limpio(nivel).strip()]
    if not sel:
        sel = todas
    temas = sorted({i["tema"] for i in todas})
    return {
        "ideas": sel[: max(1, maximo)],
        "temas_disponibles": temas,
        "niveles": ["basico", "intermedio", "avanzado"],
        "siguiente": "Para la que elija el usuario, arma el paso a paso con chaski_recomendar (usa el flujo indicado)",
    }


def consejo(tema: str | None = None) -> dict:
    """Consejos de cartografía para decidir bien."""
    c = _ideas_y_consejos()["consejos"]
    if not tema:
        return {"temas": list(c), "uso": "chaski_consejo(tema='clasificacion')"}
    t = _limpio(tema).strip()
    alias = {
        "clases": "clasificacion",
        "paleta": "colores",
        "color": "colores",
        "crs": "proyeccion",
        "utm": "proyeccion",
        "coordenadas": "proyeccion",
        "formato": "entrega",
        "formatos": "entrega",
        "satelite": "imagenes",
        "imagen": "imagenes",
        "plantilla": "layout",
        "lamina": "layout",
        "idw": "interpolacion",
        "kriging": "interpolacion",
        "errores": "calidad",
    }
    clave = next((k for k in c if _limpio(k) == t), None) or alias.get(t) or next((k for k in c if t in _limpio(k)), None)
    if not clave:
        return {"temas": list(c), "aviso": f"No tengo consejos de '{tema}'"}
    return {"tema": clave, "consejo": c[clave]}


def capacidades(herramientas: list[str]) -> dict:
    """Qué puede hacer Chaski GIS (por grupo), qué no y por dónde empezar."""
    grupos = {
        "chaski_": "Asesor y estado: recomendaciones paso a paso, ideas de proyectos, consejos, diagnóstico",
        "datos_": (
            "Tus archivos sin abrir programas: leer, unir tablas, geoprocesos, crear capas, convertir formatos, "
            "coordenadas, estadísticas y gráficos"
        ),
        "raster_": (
            "Rasters sin abrir programas: pendiente, sombreado, índices espectrales, recorte, reclasificación, "
            "estadísticas por zonas, perfiles, secciones geológicas con buzamientos, cuencas con morfometría e "
            "interpolación (IDW y kriging con validación cruzada)"
        ),
        "web_": (
            "Datos de internet: catálogo del Perú y el mundo, servicios ArcGIS REST y WMS, Sentinel-2, Landsat, DEM, "
            "cobertura, OpenStreetMap, ubicar lugares"
        ),
        "qgis_": "QGIS en vivo: cargar, estilos, etiquetas, cualquier algoritmo de Processing (GDAL, GRASS, SAGA), layouts y exportación",
        "arcgis_": "ArcGIS Pro y ArcMap: cualquier herramienta de arcpy, proyectos .aprx, estilos, layouts con plantilla y exportación",
        "estilo_": "Tu perfil privado de estilo (plantillas y simbologías)",
    }
    por_grupo = {g: {"para": d, "herramientas": sorted(h for h in herramientas if h.startswith(g))} for g, d in grupos.items()}
    return {
        "total_herramientas": len(herramientas),
        "grupos": por_grupo,
        "flujos_que_sabe_recomendar": [f["titulo"] for f in flujos()],
        "no_hace_aun": [
            "Modelamiento geológico 3D o de recursos (Leapfrog, Datamine); sí prepara los datos para esos programas",
            "Nubes de puntos LiDAR pesadas (clasificar, MDT desde LAS): solo a través de algoritmos de QGIS (PDAL) si están instalados",
            "Imágenes comerciales de pago (Maxar, Planet) o datos con cuenta privada: necesita que el usuario las descargue",
            "Google Earth Engine: puede proponer el script, pero no lo ejecuta",
            "Digitalizar a mano sobre la imagen: crea capas desde coordenadas o archivos; el trazo fino es mejor hacerlo en QGIS",
            "No reemplaza el criterio profesional: los resultados (susceptibilidad, anomalías) hay que validarlos en campo",
        ],
        "por_donde_empezar": [
            "chaski_recomendar(objetivo='...') arma el paso a paso de un trabajo",
            "chaski_ideas(tema='mineria') propone proyectos con su pregunta y producto",
            "chaski_consejo(tema='colores') ayuda a decidir clases, colores, escala o formatos",
            "web_geocodificar(lugar='Cañete') ubica la zona y sugiere la UTM",
        ],
    }
