"""Rutas y ajustes. Todo se puede cambiar con variables de entorno, sin tocar el código."""

import json
import os
from pathlib import Path

from . import __version__

# Carpeta donde el complemento de QGIS deja el puerto y la clave de conexión (solo en esta computadora)
CARPETA_CONEXION = Path(os.environ.get("CHASKI_CONEXION", Path.home() / ".chaski_gis"))
USER_AGENT = f"ChaskiGIS/{__version__} (by AndeanX)"


def carpeta_descargas() -> Path:
    """Carpeta por defecto para lo que se baja de la web (CHASKI_DESCARGAS para cambiarla)."""
    p = Path(os.environ.get("CHASKI_DESCARGAS", Path.home() / "Documents" / "Chaski_GIS" / "descargas"))
    p.mkdir(parents=True, exist_ok=True)
    return p


def perfil_estilo() -> Path | None:
    """Carpeta privada con plantillas y estilos propios (CHASKI_PERFIL). No forma parte del repositorio."""
    v = os.environ.get("CHASKI_PERFIL")
    return Path(v) if v and Path(v).is_dir() else None


def conexion_qgis() -> dict | None:
    f = CARPETA_CONEXION / "conexion.json"
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def credenciales(nombre: str) -> str | None:
    """Claves gratuitas que cada usuario pone en su propia PC (variables de entorno o ~/.chaski_gis/claves.json)."""
    v = os.environ.get(nombre)
    if v:
        return v
    try:
        return json.loads((CARPETA_CONEXION / "claves.json").read_text(encoding="utf-8")).get(nombre)
    except (OSError, ValueError):
        return None
