"""Imágenes satelitales en línea (teselas XYZ) y el zoom hasta el que cada servidor tiene imagen real en una zona.

Cada servidor tiene un zoom máximo distinto según el lugar. Por ejemplo, en Puylucana (Cajamarca) Esri llega al zoom 17
(≈1,2 m/píxel), Bing al 19 (≈0,3 m) y Google al 20 (≈0,15 m). Pasado ese zoom, Esri devuelve un cuadro gris
(«Map data not yet available») y Bing una tesela marcada como vacía. Por eso se mide en la zona antes de cargar la capa
y se le pone a QGIS ese zoom como máximo: así QGIS amplía la última imagen real en vez de mostrar cuadros grises.

Solo usa la biblioteca estándar (lo importa el complemento de QGIS y lo prueban las pruebas sin QGIS).
"""

from __future__ import annotations

import math
import urllib.request
from concurrent.futures import ThreadPoolExecutor

# zmax: el zoom más alto que vale la pena pedir donde el servidor tiene su mejor imagen
SATELITES = {
    "google": {
        "nombre": "Google Satélite",
        "url": "https://mt1.google.com/vt/lyrs=s&x={x}&y={y}&z={z}",
        "zmax": 20,
        "credito": "Imágenes © Google",
    },
    "google_hibrido": {
        "nombre": "Google Satélite con nombres",
        "url": "https://mt1.google.com/vt/lyrs=y&x={x}&y={y}&z={z}",
        "zmax": 20,
        "credito": "Imágenes y nombres © Google",
    },
    "bing": {
        "nombre": "Bing Aerial",
        "url": "https://ecn.t1.tiles.virtualearth.net/tiles/a{q}.jpeg?g=14000",
        "zmax": 20,
        "credito": "Imágenes © Microsoft (Bing)",
    },
    "esri": {
        "nombre": "Esri World Imagery",
        "url": "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        "zmax": 20,
        "credito": "Esri, Maxar, Earthstar Geographics y colaboradores",
    },
    "esri_clarity": {
        "nombre": "Esri World Imagery (Clarity)",
        "url": "https://clarity.maptiles.arcgis.com/arcgis/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        "zmax": 20,
        "credito": "Esri, Maxar, Earthstar Geographics y colaboradores",
    },
}
# orden de preferencia cuando dos servidores llegan al mismo zoom
PREFERENCIA = ["google", "bing", "esri", "esri_clarity"]
AVISO = (
    "Las imágenes de Google, Bing y Esri se pueden ver y usar en mapas con su crédito (va en la fuente del mapa); "
    "sus términos no permiten descargarlas en bloque ni revenderlas."
)


def tesela(lon: float, lat: float, z: int) -> tuple[int, int]:
    n = 2**z
    lat = max(-85.0, min(85.0, lat))
    x = int((lon + 180.0) / 360.0 * n)
    y = int((1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * n)
    return min(x, n - 1), min(y, n - 1)


def quadkey(x: int, y: int, z: int) -> str:
    """Clave de Bing: un dígito por nivel."""
    return "".join(str((1 if x & (1 << (i - 1)) else 0) + (2 if y & (1 << (i - 1)) else 0)) for i in range(z, 0, -1))


def url_tesela(plantilla: str, x: int, y: int, z: int) -> str:
    return plantilla.replace("{x}", str(x)).replace("{y}", str(y)).replace("{z}", str(z)).replace("{q}", quadkey(x, y, z))


def metros_por_pixel(lat: float, z: int) -> float:
    return 156543.03392 * math.cos(math.radians(lat)) / 2**z


def hay_imagen(plantilla: str, lon: float, lat: float, z: int, timeout: float = 8.0) -> bool:
    """True si el servidor tiene imagen real en ese punto y zoom (no un cuadro gris ni una tesela vacía)."""
    x, y = tesela(lon, lat, z)
    pedido = urllib.request.Request(url_tesela(plantilla, x, y, z), headers={"User-Agent": "Mozilla/5.0 (QGIS; Chaski GIS)"})
    try:
        with urllib.request.urlopen(pedido, timeout=timeout) as r:
            if (r.headers.get("X-VE-Tile-Info") or "").lower() == "no-tile":
                return False
            return len(r.read()) > 3000  # el cuadro gris de Esri pesa ~2 KB; una imagen real, más de 5 KB
    except Exception:
        return False


def zoom_real(clave: str, lon: float, lat: float, desde: int = 15) -> int | None:
    """Zoom más alto con imagen real en el punto (None si el servidor no responde)."""
    s = SATELITES[clave]
    if not hay_imagen(s["url"], lon, lat, desde):
        return None
    z = desde
    while z < s["zmax"] and hay_imagen(s["url"], lon, lat, z + 1):
        z += 1
    return z


def comparar(lon: float, lat: float, claves: list[str] | None = None) -> dict[str, int | None]:
    """Zoom real de cada servidor en el punto, consultados a la vez."""
    claves = claves or PREFERENCIA
    with ThreadPoolExecutor(max_workers=len(claves)) as ex:
        return dict(zip(claves, ex.map(lambda c: zoom_real(c, lon, lat), claves), strict=True))


def elegir(zooms: dict[str, int | None]) -> str | None:
    """El servidor con más detalle; si empatan, el primero de PREFERENCIA."""
    validos = [(z, -PREFERENCIA.index(c) if c in PREFERENCIA else -99, c) for c, z in zooms.items() if z]
    return max(validos)[2] if validos else None
