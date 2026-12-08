"""Datos de la web: catálogo de fuentes, servicios ArcGIS REST y WMS, imágenes satelitales (STAC), DEM, OpenStreetMap
y descargas seguras. Todo recortado a tu zona y guardado en formatos de trabajo (SHP, GPKG, TIF)."""

from __future__ import annotations

import contextlib
import datetime as dt
import io
import json
import math
import time
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlparse

import httpx
import yaml

from .config import USER_AGENT, carpeta_descargas
from .seguridad import extension_permitida, extraer_zip, ruta_libre

CABECERAS = {"User-Agent": USER_AGENT}
EARTH_SEARCH = "https://earth-search.aws.element84.com/v1"
PLANETARY = "https://planetarycomputer.microsoft.com/api/stac/v1"
OVERPASS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]
_OVERPASS_CACHE: dict = {}


def overpass_vivos(espera: float = 8) -> list[str]:
    """Prueba los servidores Overpass a la vez con una consulta mínima y los ordena por rapidez (cache de 10 min).
    Así no se espera minutos a un servidor caído antes de pasar al siguiente."""
    from concurrent.futures import ThreadPoolExecutor

    if _OVERPASS_CACHE.get("hasta", 0) > time.time():
        return _OVERPASS_CACHE["lista"]

    def probar(url):
        t0 = time.time()
        try:
            with _cliente(espera) as c:
                r = c.post(url, data={"data": "[out:json][timeout:5];node(1);out ids;"})
            return (time.time() - t0, url) if r.status_code == 200 and r.text.lstrip().startswith("{") else None
        except httpx.HTTPError:
            return None

    with ThreadPoolExecutor(len(OVERPASS)) as ex:
        vivos = sorted(x for x in ex.map(probar, OVERPASS) if x)
    lista = [u for _, u in vivos] or list(OVERPASS)  # si ninguno respondió a tiempo, se intenta igual en orden
    _OVERPASS_CACHE.update(lista=lista, hasta=time.time() + 600)
    return lista


def _ssl():
    """Usa los certificados del sistema (como el navegador): algunos servidores del Estado tienen la cadena incompleta."""
    try:
        import ssl

        import truststore

        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except Exception:  # noqa: BLE001
        return True


def _cliente(timeout: float | httpx.Timeout = 60) -> httpx.Client:
    return httpx.Client(headers=CABECERAS, timeout=timeout, follow_redirects=True, verify=_ssl())


def _sin_tildes(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()


def _bbox(bbox) -> tuple[float, float, float, float]:
    """Acepta [oeste, sur, este, norte] en grados (EPSG:4326), como lista o texto 'o,s,e,n'."""
    ayuda = "bbox debe ir en grados: [oeste, sur, este, norte], p. ej. [-79.2, -7.4, -78.3, -6.9]"
    try:
        if isinstance(bbox, str):
            bbox = [float(x) for x in bbox.replace(";", ",").replace("[", "").replace("]", "").split(",")]
        w, s, e, n = map(float, bbox)
    except (TypeError, ValueError):
        raise ValueError(ayuda) from None
    if w > e:
        w, e = e, w
    if s > n:
        s, n = n, s
    if not all(-180 <= x <= 180 for x in (w, e)) or not all(-90 <= y <= 90 for y in (s, n)):
        raise ValueError(ayuda + " (¿pasaste coordenadas UTM? usa grados)")
    if e - w <= 0 or n - s <= 0:
        raise ValueError("La zona no tiene área: oeste debe ser distinto de este y sur distinto de norte")
    return w, s, e, n


def _json(r: httpx.Response, que: str = "El servidor") -> dict:
    """Lee JSON y, si el servidor devolvió una página de error, lo dice claro."""
    try:
        return r.json()
    except ValueError:
        texto = " ".join(r.text.split())[:200]
        raise RuntimeError(f"{que} no devolvió datos (HTTP {r.status_code}): {texto}") from None


def _nombre_archivo(texto: str, largo: int = 40) -> str:
    """Nombre seguro para archivos: sin tildes, sin espacios ni símbolos."""
    import re

    return re.sub(r"[^a-z0-9_.-]+", "_", _sin_tildes(str(texto))).strip("._")[:largo] or "capa"


def _carpeta(carpeta: str | None) -> Path:
    p = Path(carpeta).expanduser() if carpeta else carpeta_descargas()
    p.mkdir(parents=True, exist_ok=True)
    return p


def _nota_fuente(archivo: Path, fuente: str, url: str, extra: dict | None = None):
    """Deja junto al dato un .txt con la fuente y la fecha de descarga, listo para citar en el informe."""
    t = [
        f"Archivo: {archivo.name}",
        f"Fuente: {fuente}",
        f"URL: {url}",
        f"Descargado: {dt.datetime.now():%Y-%m-%d %H:%M}",
        "Obtenido con Chaski GIS by AndeanX",
    ]
    for k, v in (extra or {}).items():
        t.append(f"{k}: {v}")
    archivo.with_name(archivo.stem + "_fuente.txt").write_text("\n".join(t), encoding="utf-8")


# ------------------------------------------------------------------------------------------------ catálogo
def catalogo() -> list[dict]:
    return yaml.safe_load((Path(__file__).parent / "catalogo" / "fuentes.yaml").read_text(encoding="utf-8"))["fuentes"]


def buscar_fuentes(tema: str | None = None, region: str | None = None) -> dict:
    """Busca en el catálogo de fuentes por tema (geología, ríos, DEM, lluvia...) y región (peru, mundo)."""
    fs = catalogo()
    if tema:
        palabras = _sin_tildes(tema).split()

        def puntaje(f):
            texto = _sin_tildes(" ".join([f["nombre"], f.get("descripcion", ""), " ".join(f.get("temas", []))]))
            return sum(p in texto for p in palabras)

        fs = [f for f in fs if puntaje(f) > 0]
        fs.sort(key=puntaje, reverse=True)
    if region:
        fs = [f for f in fs if _sin_tildes(region) in _sin_tildes(" ".join(f.get("region", [])))]
    return {
        "fuentes": fs,
        "total": len(fs),
        "nota": "Si no aparece lo que buscas, búscalo en la web y descárgalo con web_descargar_archivo o explora su servicio",
    }


# ------------------------------------------------------------------------------------------- ArcGIS REST
def explorar_arcgis(url: str) -> dict:
    """Recorre un servidor ArcGIS REST: carpetas, servicios, capas y campos."""
    url = url.rstrip("/")
    with _cliente() as c:
        d = _json(c.get(url, params={"f": "json"}), "El servidor ArcGIS")
    if "error" in d:
        raise RuntimeError(f"El servidor respondió: {d['error']}")
    base = url.split("/rest/services")[0] + "/rest/services"
    if "folders" in d or "services" in d:
        return {
            "tipo": "carpeta",
            "carpetas": [f"{base}/{f}" for f in d.get("folders", [])],
            "servicios": [
                {"nombre": s["name"], "tipo": s["type"], "url": f"{base}/{s['name']}/{s['type']}"} for s in d.get("services", [])
            ],
        }
    if "layers" in d:
        return {
            "tipo": "servicio",
            "descripcion": (d.get("serviceDescription") or d.get("description") or "")[:500],
            "crs": (d.get("spatialReference") or {}).get("latestWkid") or (d.get("spatialReference") or {}).get("wkid"),
            "capas": [
                {
                    "id": l["id"],
                    "nombre": l["name"],
                    "geometria": l.get("geometryType"),
                    "url": f"{url}/{l['id']}",
                    "subcapas": l.get("subLayerIds"),
                }
                for l in d.get("layers", [])
            ],
            "tablas": [{"id": t["id"], "nombre": t["name"], "url": f"{url}/{t['id']}"} for t in d.get("tables", [])],
        }
    if "fields" in d or "type" in d:
        return {
            "tipo": "capa",
            "nombre": d.get("name"),
            "geometria": d.get("geometryType"),
            "max_registros": d.get("maxRecordCount"),
            "capacidades": d.get("capabilities"),
            "descripcion": (d.get("description") or "")[:500],
            "campos": [
                {"nombre": f["name"], "alias": f.get("alias"), "tipo": f["type"].replace("esriFieldType", "")}
                for f in d.get("fields") or []
            ],
            "extension": d.get("extent"),
            "derechos": d.get("copyrightText"),
        }
    return {"tipo": "desconocido", "respuesta": {k: d[k] for k in list(d)[:20]}}


def _esri_a_geojson(f: dict, tipo: str) -> dict:
    g = f.get("geometry") or {}
    if "x" in g:
        geom = {"type": "Point", "coordinates": [g["x"], g["y"]]}
    elif "points" in g:
        geom = {"type": "MultiPoint", "coordinates": g["points"]}
    elif "paths" in g:
        geom = {"type": "MultiLineString", "coordinates": g["paths"]}
    elif "rings" in g:
        from shapely.geometry import LinearRing, MultiPolygon, Polygon, mapping

        exteriores, huecos = [], []
        for r in g["rings"]:
            if len(r) < 4:
                continue  # anillo degenerado
            (exteriores if not LinearRing(r).is_ccw else huecos).append(r)  # en Esri el exterior va en sentido horario
        if not exteriores:  # servidor con la orientación invertida
            exteriores, huecos = huecos, []
        polys = [Polygon(e) for e in exteriores]
        for h in huecos:
            for i, p in enumerate(polys):
                if p.contains(Polygon(h).representative_point()):
                    polys[i] = Polygon(p.exterior.coords, [*map(lambda x: x.coords, p.interiors), h])
                    break
        geom = None if not polys else mapping(MultiPolygon(polys)) if len(polys) > 1 else mapping(polys[0])
    else:
        geom = None
    return {"type": "Feature", "properties": f.get("attributes", {}), "geometry": geom}


def descargar_arcgis(
    url_capa: str,
    bbox=None,
    donde: str = "1=1",
    campos: str = "*",
    salida: str | None = None,
    carpeta: str | None = None,
    maximo: int = 200000,
) -> dict:
    """Descarga una capa de un servicio ArcGIS REST (MapServer o FeatureServer), filtrada por zona y atributos."""
    import geopandas as gpd

    url_capa = url_capa.rstrip("/")
    with _cliente(120) as c:
        info = _json(c.get(url_capa, params={"f": "json"}), "El servicio ArcGIS")
        if "error" in info:
            raise RuntimeError(info["error"])
        lote = int(info.get("maxRecordCount") or 1000)
        q = {"where": donde or "1=1", "outFields": campos, "returnGeometry": "true", "outSR": "4326", "f": "json"}
        if bbox:
            w, s, e, n = _bbox(bbox)
            q.update(
                {
                    "geometry": f"{w},{s},{e},{n}",
                    "geometryType": "esriGeometryEnvelope",
                    "inSR": "4326",
                    "spatialRel": "esriSpatialRelIntersects",
                }
            )
        ids = _json(c.post(f"{url_capa}/query", data={**q, "returnIdsOnly": "true"}), "La consulta")
        if "error" in ids:
            raise RuntimeError(f"Consulta rechazada: {ids['error']}")
        oid = ids.get("objectIdFieldName") or "OBJECTID"
        todos = sorted(ids.get("objectIds") or [])
        if not todos:
            return {"elementos": 0, "aviso": "No hay elementos en esa zona o con ese filtro"}
        if len(todos) > maximo:
            raise RuntimeError(f"Son {len(todos)} elementos (más de {maximo}); reduce la zona o filtra con 'donde', o sube 'maximo'")
        base_q = {k: v for k, v in q.items() if k not in ("geometry", "geometryType", "inSR", "spatialRel", "where")}

        def pedir(parte: list[int], intento: int = 0) -> list[dict]:
            """Pide un lote; si el servidor falla, reintenta y luego parte el lote en dos (geometrías pesadas)."""
            try:
                r = _json(c.post(f"{url_capa}/query", data={**base_q, "objectIds": ",".join(map(str, parte))}), "El servicio")
                if "error" in r:
                    raise RuntimeError(r["error"])
                return r.get("features", [])
            except (httpx.HTTPError, RuntimeError):
                if intento < 2:
                    time.sleep(2 * (intento + 1))
                    return pedir(parte, intento + 1)
                if len(parte) > 1:
                    m = len(parte) // 2
                    return pedir(parte[:m]) + pedir(parte[m:])
                raise

        feats = []
        for i in range(0, len(todos), min(lote, 1000)):
            feats += [_esri_a_geojson(f, info.get("geometryType")) for f in pedir(todos[i : i + min(lote, 1000)])]
    gdf = gpd.GeoDataFrame.from_features(feats, crs="EPSG:4326")
    oficiales = _colores_oficiales(info, gdf)
    from .locales import guardar

    destino = salida or str(_carpeta(carpeta) / f"{_nombre_archivo(info.get('name', 'capa'))}.shp")
    g = guardar(gdf, destino)
    _nota_fuente(
        Path(g["guardado"]),
        info.get("copyrightText") or urlparse(url_capa).netloc,
        url_capa,
        {"Filtro": donde, "Zona (oeste, sur, este, norte)": bbox, "Elementos": len(gdf)},
    )
    r = {**g, "elementos": len(gdf), "campo_id": oid, "crs": "EPSG:4326"}
    if oficiales:
        r["colores_oficiales"] = (
            f"Columna COLOR_OFICIAL con el color de relleno del servicio, según {oficiales} "
            "(úsala en qgis_estilo o en la sección geológica)"
        )
    return r


def _color_de_trama(datos_b64: str) -> str:
    """Color más frecuente (el fondo) de la imagen de un relleno con trama de ArcGIS."""
    import base64
    from collections import Counter

    from PIL import Image

    im = Image.open(io.BytesIO(base64.b64decode(datos_b64))).convert("RGBA")
    px = [p[:3] for p in im.getdata() if p[3] > 200]
    r, g, b = Counter(px).most_common(1)[0][0]
    return f"#{r:02x}{g:02x}{b:02x}"


def _colores_oficiales(info: dict, gdf) -> str | None:
    """Si el servicio pinta la capa por valores únicos de un campo, copia ese color de relleno a COLOR_OFICIAL.
    Así la simbología oficial (por ejemplo la de GEOCATMIN) viaja con los datos."""
    r = (info.get("drawingInfo") or {}).get("renderer") or {}
    campo = r.get("field1")
    if r.get("type") != "uniqueValue" or not campo or r.get("field2") or campo not in gdf.columns:
        return None
    tabla = {}
    for u in r.get("uniqueValueInfos") or []:
        sim = u.get("symbol") or {}
        c = sim.get("color")
        if c and len(c) >= 3:
            tabla[str(u.get("value"))] = "#{:02x}{:02x}{:02x}".format(*[int(v) for v in c[:3]])
        elif sim.get("imageData"):  # relleno con trama: el color de fondo de la imagen
            with contextlib.suppress(Exception):
                tabla[str(u.get("value"))] = _color_de_trama(sim["imageData"])
    if not tabla:
        return None
    gdf["COLOR_OFICIAL"] = [tabla.get(str(v).split(".")[0] if isinstance(v, float) else str(v)) for v in gdf[campo]]
    return campo if gdf["COLOR_OFICIAL"].notna().any() else None


# ------------------------------------------------------------------------------------------------- WMS/WFS
def capas_wms(url: str) -> dict:
    """Lista las capas de un servicio WMS (nombre técnico y título) para luego cargarlas en QGIS."""
    sep = "&" if "?" in url else "?"
    with _cliente() as c:
        x = c.get(f"{url}{sep}service=WMS&request=GetCapabilities").text
    raiz = ET.fromstring(x.encode("utf-8") if isinstance(x, str) else x)
    capas = []
    for l in raiz.iter():
        if l.tag.endswith("Layer"):
            nombre = next((h.text for h in l if h.tag.endswith("Name")), None)
            titulo = next((h.text for h in l if h.tag.endswith("Title")), None)
            if nombre:
                capas.append({"nombre": nombre, "titulo": titulo})
    return {"url": url, "capas": capas[:500], "total": len(capas)}


# --------------------------------------------------------------------------------------- imágenes (STAC)
_SAS: dict = {}


def _firmar_planetary(href: str, coleccion: str, cache: dict = _SAS) -> str:
    tok = cache.get(coleccion)
    if not tok or tok[1] < time.time():
        with _cliente() as c:
            d = _json(c.get(f"https://planetarycomputer.microsoft.com/api/sas/v1/token/{coleccion}"), "Planetary Computer")
        cache[coleccion] = tok = (d["token"], time.time() + 1800)
    return f"{href}?{tok[0]}"


def buscar_imagenes(
    bbox,
    fecha_inicio: str,
    fecha_fin: str,
    nubes_max: float = 20,
    coleccion: str = "sentinel-2-c1-l2a",
    limite: int = 10,
    catalogo_stac: str = "earth-search",
) -> dict:
    """Busca escenas satelitales (Sentinel-2 por defecto) que cubran tu zona, ordenadas por menos nubes."""
    base = PLANETARY if catalogo_stac == "planetary" else EARTH_SEARCH
    cuerpo = {
        "collections": [coleccion],
        "bbox": list(_bbox(bbox)),
        "datetime": f"{fecha_inicio}T00:00:00Z/{fecha_fin}T23:59:59Z",
        "limit": min(int(limite) * 3, 100),
    }
    if nubes_max is not None and nubes_max < 100:
        cuerpo["query"] = {"eo:cloud_cover": {"lt": nubes_max}}
    with _cliente() as c:
        r = c.post(f"{base}/search", json=cuerpo)
        if r.status_code >= 400:
            raise RuntimeError(f"El catálogo de imágenes respondió {r.status_code}: {r.text[:200]}")
        items = _json(r, "El catálogo de imágenes").get("features", [])
    items.sort(key=lambda i: i["properties"].get("eo:cloud_cover", 0))
    return {
        "catalogo": catalogo_stac,
        "coleccion": coleccion,
        "escenas": [
            {
                "id": i["id"],
                "fecha": i["properties"].get("datetime", "")[:10],
                "nubes_%": round(i["properties"].get("eo:cloud_cover", -1), 1),
                "satelite": i["properties"].get("platform"),
                "bandas": sorted(k for k, a in i["assets"].items() if "image" in (a.get("type") or "")),
            }
            for i in items[:limite]
        ],
    }


def _item(coleccion: str, item_id: str, catalogo_stac: str) -> dict:
    base = PLANETARY if catalogo_stac == "planetary" else EARTH_SEARCH
    with _cliente() as c:
        r = c.get(f"{base}/collections/{coleccion}/items/{item_id}")
        if r.status_code == 404:
            raise KeyError(f"No existe la escena '{item_id}' en {coleccion}; búscala con web_buscar_imagenes")
        r.raise_for_status()
        return _json(r, "El catálogo de imágenes")


def descargar_imagen(
    item_id: str,
    bbox,
    bandas: list[str] | None = None,
    coleccion: str = "sentinel-2-c1-l2a",
    catalogo_stac: str = "earth-search",
    carpeta: str | None = None,
    compuesto: bool = True,
) -> dict:
    """Descarga SOLO tu zona de las bandas pedidas (lee los COG por partes) y arma un compuesto multibanda."""
    import numpy as np
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.warp import transform_bounds
    from rasterio.windows import from_bounds

    bandas = bandas or ["red", "green", "blue", "nir"]
    it = _item(coleccion, item_id, catalogo_stac)
    w, s, e, n = _bbox(bbox)
    dest = _carpeta(carpeta) / item_id
    dest.mkdir(parents=True, exist_ok=True)
    salidas, pila, perfil, forma = [], [], None, None
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", AWS_NO_SIGN_REQUEST="YES", GDAL_HTTP_MAX_RETRY="3"):
        for b in bandas:
            if b not in it["assets"]:
                raise KeyError(f"La banda '{b}' no existe. Disponibles: {sorted(it['assets'])}")
            href = it["assets"][b]["href"]
            if catalogo_stac == "planetary":
                href = _firmar_planetary(href, coleccion)
            with rasterio.open(href) as src:
                caja = transform_bounds("EPSG:4326", src.crs, w, s, e, n, densify_pts=21)
                ven = from_bounds(*caja, transform=src.transform).round_offsets().round_lengths()
                indices = list(range(1, src.count + 1))  # 'visual' (color verdadero) trae 3 bandas en un solo archivo
                if forma is None:
                    datos = src.read(indices, window=ven, boundless=True, fill_value=0)
                    forma = datos.shape[1:]
                    perfil = src.profile.copy()
                    perfil.update(
                        driver="GTiff",
                        width=forma[1],
                        height=forma[0],
                        transform=src.window_transform(ven),
                        count=1,
                        compress="deflate",
                        tiled=True,
                        blockxsize=256,
                        blockysize=256,
                    )
                    perfil.pop("photometric", None)
                else:
                    datos = src.read(
                        indices, window=ven, out_shape=(len(indices), *forma), boundless=True, fill_value=0, resampling=Resampling.bilinear
                    )
            f = ruta_libre(dest / f"{item_id}_{b}.tif")
            extra = {"photometric": "RGB"} if len(datos) == 3 and datos.dtype == np.uint8 else {}
            with rasterio.open(f, "w", **{**perfil, "count": len(datos), "dtype": datos.dtype, **extra}) as out:
                out.write(datos)
            salidas.append(str(f))
            pila.extend(datos)
    res = {"bandas": salidas, "crs": str(perfil["crs"]), "tamano_px": list(forma[::-1])}
    if compuesto and len(pila) > 1:
        tipo = np.result_type(*[p.dtype for p in pila])
        f = ruta_libre(dest / f"{item_id}_compuesto_{'-'.join(bandas)}.tif")
        with rasterio.open(f, "w", **{**perfil, "count": len(pila), "dtype": tipo}) as out:
            for i, p in enumerate(pila, 1):
                out.write(p.astype(tipo), i)
                if len(pila) == len(bandas):
                    out.set_band_description(i, bandas[i - 1])
        res["compuesto"] = str(f)
    _nota_fuente(
        Path(salidas[0]),
        f"{coleccion} ({catalogo_stac})",
        f"{item_id}",
        {"Fecha": it["properties"].get("datetime"), "Nubes %": it["properties"].get("eo:cloud_cover"), "Bandas": ", ".join(bandas)},
    )
    return res


# ----------------------------------------------------------------------------------------------------- DEM
def dem_copernicus(bbox, salida: str | None = None, carpeta: str | None = None, crs_salida: str | None = None) -> dict:
    """DEM Copernicus GLO-30 (30 m, mundial y gratuito) recortado a tu zona; opcionalmente reproyectado (p. ej. EPSG:32717)."""
    import rasterio
    from rasterio.merge import merge

    w, s, e, n = _bbox(bbox)
    if (e - w) * (n - s) > 16:
        raise ValueError("Zona muy grande para descargar de una vez (más de 16 grados²); divídela")
    urls = []
    for lat in range(math.floor(s), math.ceil(n)):
        for lon in range(math.floor(w), math.ceil(e)):
            ns, ew = ("N" if lat >= 0 else "S"), ("E" if lon >= 0 else "W")
            nombre = f"Copernicus_DSM_COG_10_{ns}{abs(lat):02d}_00_{ew}{abs(lon):03d}_00_DEM"
            urls.append(f"https://copernicus-dem-30m.s3.amazonaws.com/{nombre}/{nombre}.tif")
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", AWS_NO_SIGN_REQUEST="YES", GDAL_HTTP_MAX_RETRY="3"):
        fuentes = []
        for u in urls:
            try:
                fuentes.append(rasterio.open(u))
            except rasterio.errors.RasterioIOError:
                pass  # mar abierto: no hay mosaico
        if not fuentes:
            raise RuntimeError("No hay datos del DEM en esa zona")
        datos, trans = merge(fuentes, bounds=(w, s, e, n))
        perfil = fuentes[0].profile.copy()
        for f in fuentes:
            f.close()
    nodata = perfil.get("nodata")
    if nodata is None:
        nodata = -9999.0
    perfil.update(
        driver="GTiff",
        height=datos.shape[1],
        width=datos.shape[2],
        transform=trans,
        compress="deflate",
        tiled=True,
        blockxsize=256,
        blockysize=256,
        nodata=nodata,
    )
    destino = ruta_libre(salida or _carpeta(carpeta) / "dem_copernicus_30m.tif")
    if crs_salida:
        import numpy as np
        from rasterio.warp import Resampling, calculate_default_transform, reproject

        t2, w2, h2 = calculate_default_transform(perfil["crs"], crs_salida, datos.shape[2], datos.shape[1], w, s, e, n, resolution=30)
        out = np.full((1, h2, w2), nodata, dtype=datos.dtype)
        reproject(
            datos,
            out,
            src_transform=trans,
            src_crs=perfil["crs"],
            dst_transform=t2,
            dst_crs=crs_salida,
            resampling=Resampling.bilinear,
            src_nodata=nodata,
            dst_nodata=nodata,
        )
        perfil.update(crs=crs_salida, transform=t2, width=w2, height=h2)
        datos = out
    with rasterio.open(destino, "w", **perfil) as o:
        o.write(datos)
    _nota_fuente(
        destino,
        "Copernicus DEM GLO-30, ESA (© DLR e.V. 2010-2014 y © Airbus Defence and Space GmbH 2014-2018)",
        "https://registry.opendata.aws/copernicus-dem/",
        {"Zona": [w, s, e, n], "CRS": str(perfil["crs"])},
    )
    return {
        "guardado": str(destino),
        "mosaicos": len(urls),
        "crs": str(perfil["crs"]),
        "tamano_px": [int(perfil["width"]), int(perfil["height"])],
    }


NOMINATIM = "https://nominatim.openstreetmap.org/search"


def geocodificar(lugar: str, pais: str | None = "pe", limite: int = 5) -> dict:
    """Ubica un lugar por su nombre (distrito, ciudad, río, cerro, mina...) con OpenStreetMap (Nominatim): da sus
    coordenadas, su bbox en grados para las demás herramientas y la zona UTM sugerida."""
    from .locales import utm_sugerido

    if not lugar or not lugar.strip():
        raise ValueError("Falta el nombre del lugar")
    params = {"q": lugar, "format": "jsonv2", "limit": max(1, min(int(limite), 10)), "accept-language": "es"}
    if pais:
        params["countrycodes"] = pais
    with _cliente(30) as c:
        r = c.get(NOMINATIM, params=params)
        r.raise_for_status()
        datos = r.json()
    if not datos and pais:
        return {"lugares": [], "aviso": f"No encontré '{lugar}' en {pais.upper()}; prueba con pais=None o un nombre más completo"}
    lugares = []
    for d in datos:
        lat, lon = float(d["lat"]), float(d["lon"])
        s, n, o, e = (float(x) for x in d.get("boundingbox", [lat, lat, lon, lon]))
        lugares.append(
            {
                "nombre": d.get("display_name"),
                "tipo": f"{d.get('category', '')}/{d.get('type', '')}",
                "lon": round(lon, 6),
                "lat": round(lat, 6),
                "bbox": [round(o, 5), round(s, 5), round(e, 5), round(n, 5)],
                "utm_sugerido": utm_sugerido(lon, lat),
            }
        )
    return {
        "lugares": lugares,
        "fuente": "OpenStreetMap (Nominatim), datos ODbL",
        "uso": "pasa 'bbox' a web_dem, web_osm o web_descargar_arcgis",
    }


def cobertura_worldcover(bbox, salida: str | None = None, carpeta: str | None = None) -> dict:
    """Cobertura del suelo ESA WorldCover 10 m (el año más reciente) recortada a tu zona."""
    import rasterio
    from rasterio.merge import merge

    w, s, e, n = _bbox(bbox)
    with _cliente() as c:
        r = c.post(f"{PLANETARY}/search", json={"collections": ["esa-worldcover"], "bbox": [w, s, e, n], "limit": 20})
        r.raise_for_status()
        todos = _json(r, "Planetary Computer")["features"]
        anio = max((i["properties"].get("start_datetime") or i["properties"].get("datetime") or "")[:4] for i in todos) if todos else ""
        items = [i for i in todos if (i["properties"].get("start_datetime") or i["properties"].get("datetime") or "")[:4] == anio]
    if not items:
        raise RuntimeError("No hay WorldCover para esa zona")
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR"):
        fuentes = [rasterio.open(_firmar_planetary(i["assets"]["map"]["href"], "esa-worldcover")) for i in items]
        datos, trans = merge(fuentes, bounds=(w, s, e, n))
        perfil = fuentes[0].profile.copy()
        for f in fuentes:
            f.close()
    perfil.update(driver="GTiff", height=datos.shape[1], width=datos.shape[2], transform=trans, compress="deflate")
    destino = ruta_libre(salida or _carpeta(carpeta) / f"worldcover_{anio}_10m.tif")
    with rasterio.open(destino, "w", **perfil) as o:
        o.write(datos)
    _nota_fuente(
        destino,
        f"ESA WorldCover 10 m {anio} (CC BY 4.0)",
        "https://esa-worldcover.org",
        {
            "Clases": "10 árboles, 20 arbustos, 30 pastos, 40 cultivos, 50 urbano, 60 suelo desnudo, 70 nieve, 80 agua, "
            "90 humedal, 95 manglar, 100 musgo"
        },
    )
    return {
        "guardado": str(destino),
        "clases": {
            10: "Árboles",
            20: "Arbustos",
            30: "Pastizal",
            40: "Cultivos",
            50: "Urbano",
            60: "Suelo desnudo o poca vegetación",
            70: "Nieve y hielo",
            80: "Agua",
            90: "Humedal",
            95: "Manglar",
            100: "Musgos y líquenes",
        },
    }


# ----------------------------------------------------------------------------------------- OpenStreetMap
TEMAS_OSM = {
    "vias": ['way["highway"]'],
    "rios": ['way["waterway"]'],
    "lagos": ['way["natural"="water"]'],
    "poblados": ['node["place"~"city|town|village|hamlet|locality"]'],
    "edificios": ['way["building"]'],
    "minas": ['way["landuse"="quarry"]', 'node["man_made"~"mineshaft|adit"]', 'way["industrial"="mine"]', 'node["historic"="mine"]'],
    "ferrocarril": ['way["railway"]'],
    "colegios": ['node["amenity"="school"]', 'way["amenity"="school"]'],
    "salud": ['node["amenity"~"hospital|clinic|doctors"]', 'way["amenity"~"hospital|clinic"]'],
    "puentes": ['way["bridge"]'],
    "cumbres": ['node["natural"~"peak|volcano"]'],
    "lineas_electricas": ['way["power"="line"]'],
}
POLIGONALES = ("building", "natural", "landuse", "amenity", "area", "leisure", "industrial")


def _motivo_overpass(r: httpx.Response) -> str:
    """Overpass a veces responde 200 con una página HTML de error: se extrae el mensaje legible."""
    import re

    m = re.search(r"<strong[^>]*>(.*?)</strong>\s*(.*?)</p>", r.text, re.S)
    texto = " ".join(" ".join(m.groups()).split()) if m else " ".join(re.sub(r"<[^>]+>", " ", r.text).split())
    return f"HTTP {r.status_code} {texto[:120]}"


def descargar_osm(bbox, tema: str | None = None, etiqueta: str | None = None, carpeta: str | None = None) -> dict:
    """Descarga datos de OpenStreetMap de tu zona por tema (vias, rios, poblados, minas...) o por etiqueta 'clave=valor'."""
    import geopandas as gpd
    from shapely.geometry import LineString, Point, Polygon

    w, s, e, n = _bbox(bbox)
    if tema:
        if tema not in TEMAS_OSM:
            raise KeyError(f"Temas: {sorted(TEMAS_OSM)}; o usa etiqueta='clave=valor'")
        consultas = TEMAS_OSM[tema]
    elif etiqueta:
        k, _, v = etiqueta.replace('"', "").replace("'", "").partition("=")
        f = f'["{k.strip()}"="{v.strip()}"]' if v else f'["{k.strip()}"]'
        consultas = [f"node{f}", f"way{f}"]
    else:
        raise ValueError("Indica 'tema' o 'etiqueta'")
    q = f"[out:json][timeout:180];({''.join(f'{c}({s},{w},{n},{e});' for c in consultas)});out geom;"
    datos, errores = None, []
    vivos = overpass_vivos()
    orden = vivos + [u for u in OVERPASS if u not in vivos]
    with _cliente(httpx.Timeout(200, connect=10)) as c:
        for _ronda in range(2):  # los servidores saturados suelen liberarse en segundos
            for url in orden:
                try:
                    r = c.post(url, data={"data": q})
                    if r.status_code == 200 and r.text.lstrip().startswith("{"):
                        datos = r.json()
                        break
                    errores.append(f"{urlparse(url).netloc}: {_motivo_overpass(r)}")
                except httpx.HTTPError as ex:
                    errores.append(f"{urlparse(url).netloc}: {type(ex).__name__}")
            if datos is not None:
                break
            time.sleep(5)
    if datos is None:
        _OVERPASS_CACHE.clear()
        raise RuntimeError(
            "Los servidores de OpenStreetMap (Overpass) están saturados o caídos ahora: "
            + "; ".join(errores[-4:])
            + ". Intenta en unos minutos o con una zona menor"
        )
    if datos.get("remark"):  # Overpass avisa así cuando corta la consulta por tiempo o memoria
        raise RuntimeError(f"Overpass cortó la consulta: {datos['remark'][:200]}. Usa una zona menor")
    pts, lin, pol = [], [], []
    for el in datos.get("elements", []):
        tags = {k[:60]: str(v)[:250] for k, v in (el.get("tags") or {}).items()}
        props = {
            "osm_id": el["id"],
            "nombre": tags.get("name"),
            **{
                k: tags.get(k)
                for k in (
                    "highway",
                    "waterway",
                    "place",
                    "natural",
                    "landuse",
                    "building",
                    "amenity",
                    "railway",
                    "man_made",
                    "industrial",
                    "power",
                    "ele",
                    "surface",
                )
                if k in tags
            },
        }
        if el["type"] == "node":
            pts.append({**props, "geometry": Point(el["lon"], el["lat"])})
        elif el["type"] == "way" and el.get("geometry"):
            xy = [(g["lon"], g["lat"]) for g in el["geometry"]]
            cerrado = len(xy) >= 4 and xy[0] == xy[-1]
            if cerrado and any(k in tags for k in POLIGONALES) and "highway" not in tags:
                pol.append({**props, "geometry": Polygon(xy)})
            elif len(xy) >= 2:
                lin.append({**props, "geometry": LineString(xy)})
    from .locales import guardar

    base = _carpeta(carpeta)
    nombre = _nombre_archivo(tema or etiqueta, 30)
    res = {}
    for grupo, filas in (("puntos", pts), ("lineas", lin), ("poligonos", pol)):
        if filas:
            g = guardar(gpd.GeoDataFrame(filas, crs="EPSG:4326"), str(base / f"osm_{nombre}_{grupo}.shp"))
            _nota_fuente(Path(g["guardado"]), "© colaboradores de OpenStreetMap (ODbL)", "https://www.openstreetmap.org/copyright")
            res[grupo] = {"archivo": g["guardado"], "elementos": len(filas)}
    return res or {"aviso": "No se encontraron elementos de ese tema en la zona"}


# ------------------------------------------------------------------------------------------- descarga simple
def descargar_archivo(
    url: str, carpeta: str | None = None, nombre: str | None = None, descomprimir: bool = True, max_mb: float = 3000
) -> dict:
    """Descarga un archivo de datos (TIF, ZIP de shapefile, GPKG, CSV, NetCDF...). Bloquea programas y scripts."""
    destino_dir = _carpeta(carpeta)
    with _cliente(600) as c, c.stream("GET", url) as r:
        r.raise_for_status()
        cd = r.headers.get("content-disposition", "")
        sugerido = cd.split("filename=")[-1].strip('"; ') if "filename=" in cd else Path(urlparse(str(r.url)).path).name
        n = Path((nombre or sugerido or "descarga").replace("\\", "/")).name  # nunca rutas dentro del nombre
        if "filename*=" in cd and not nombre:
            from urllib.parse import unquote

            n = Path(unquote(cd.split("filename*=")[-1].split("''")[-1].strip('"; '))).name or n
        if not extension_permitida(n):
            raise PermissionError(f"'{n}' no parece un archivo de datos; por seguridad no se descarga")
        tam = int(r.headers.get("content-length") or 0)
        if tam and tam > max_mb * 1e6:
            raise RuntimeError(f"Pesa {tam / 1e6:.0f} MB (límite {max_mb} MB); sube 'max_mb' si de verdad lo necesitas")
        f = ruta_libre(destino_dir / n)
        total = 0
        with open(f, "wb") as o:
            for chunk in r.iter_bytes(1 << 20):
                total += len(chunk)
                if total > max_mb * 1e6:
                    o.close()
                    f.unlink(missing_ok=True)
                    raise RuntimeError(f"Se pasó de {max_mb} MB; descarga cancelada")
                o.write(chunk)
    res = {"guardado": str(f), "mb": round(total / 1e6, 2)}
    if descomprimir and f.suffix.lower() == ".zip":
        carpeta_zip = f.with_suffix("")
        i = 1
        while carpeta_zip.exists():
            carpeta_zip = f.with_name(f"{f.stem}_{i}")
            i += 1
        res["extraidos"] = extraer_zip(f, carpeta_zip)[:200]
    _nota_fuente(f, urlparse(url).netloc, url)
    return res


def probar_fuentes(timeout: float = 20) -> list[dict]:
    """Revisa que los servicios del catálogo respondan (útil para la revisión automática semanal)."""
    out = []
    with _cliente(timeout) as c:
        for f in catalogo():
            u = f.get("prueba") or f.get("url")
            if f["id"] == "openstreetmap":  # hay varios servidores: basta con que uno responda
                _OVERPASS_CACHE.clear()
                vivos = overpass_vivos()
                out.append({"fuente": f["id"], "estado": 200 if vivos != list(OVERPASS) or _OVERPASS_CACHE.get("lista") else 0})
                continue
            if not u:
                continue
            try:
                r = c.get(u)
                out.append({"fuente": f["id"], "estado": r.status_code})
            except httpx.HTTPError as e:
                out.append({"fuente": f["id"], "estado": f"error: {type(e).__name__}"})
    return out


def a_json(x) -> str:
    return json.dumps(x, ensure_ascii=False, default=str)
