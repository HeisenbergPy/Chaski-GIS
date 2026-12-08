"""Lo común a todas las herramientas: cómo se anuncian (título y si leen o escriben), registro de cada orden en un
archivo de log y, si el usuario lo pide, límite de carpetas donde Chaski GIS puede leer y escribir."""

from __future__ import annotations

import functools
import logging
import os
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

from mcp.types import ToolAnnotations

from .config import CARPETA_CONEXION, carpeta_descargas

# ----------------------------------------------------------------------------------------------------- log
ARCHIVO_LOG = Path(os.environ.get("CHASKI_LOG", CARPETA_CONEXION / "chaski_gis.log"))
log = logging.getLogger("chaski_gis")


def _preparar_log():
    if log.handlers:
        return
    log.setLevel(logging.INFO)
    try:
        ARCHIVO_LOG.parent.mkdir(parents=True, exist_ok=True)
        h = RotatingFileHandler(ARCHIVO_LOG, maxBytes=2_000_000, backupCount=3, encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        log.addHandler(h)
    except OSError:
        log.addHandler(logging.NullHandler())  # sin permiso de escritura: se trabaja igual, sin log
    log.propagate = False  # nunca al stdout: ese canal es del protocolo MCP


_preparar_log()
for _ruidoso in ("httpx", "httpcore", "rasterio", "fiona", "pyogrio"):
    logging.getLogger(_ruidoso).setLevel(logging.WARNING)  # sin una línea por cada petición web

# ------------------------------------------------------------------------------------- carpetas permitidas
PARAMETROS_RUTA = (
    "ruta",
    "ruta_a",
    "ruta_b",
    "ruta_capa",
    "ruta_tabla",
    "ruta_copia",
    "rutas",
    "salida",
    "carpeta",
    "aprx",
    "plantilla",
    "archivo_estilo",
    "otra",
    "dem",
    "ruta_linea",
    "geologia",
    "zonas",
    "capa_corte",
    "datos",
    "bandas",
    "estructuras",
    "fallas",
    "mascara",
)


def carpetas_permitidas() -> list[Path] | None:
    """CHASKI_CARPETAS='D:/Proyectos;E:/Datos' limita el trabajo a esas carpetas (más la de descargas).
    Sin la variable, se permite toda la PC (como cualquier programa GIS)."""
    v = os.environ.get("CHASKI_CARPETAS", "").strip()
    if not v:
        return None
    return [Path(x.strip()).expanduser().resolve() for x in v.split(";") if x.strip()] + [carpeta_descargas().resolve()]


def verificar_rutas(argumentos: dict):
    permitidas = carpetas_permitidas()
    if permitidas is None:
        return
    for k in PARAMETROS_RUTA:
        v = argumentos.get(k)
        if isinstance(v, dict):
            v = list(v.values())
        for r in v if isinstance(v, (list, tuple)) else [v]:
            if not r or not isinstance(r, str) or "://" in r:
                continue
            p = Path(r).expanduser().resolve()
            if not any(p == c or p.is_relative_to(c) for c in permitidas):
                raise PermissionError(
                    f"'{r}' está fuera de las carpetas permitidas (CHASKI_CARPETAS): {'; '.join(str(c) for c in permitidas)}"
                )


# --------------------------------------------------------------------------------------------- anuncios
# lee: solo consulta. crea: escribe archivos nuevos o cambia el proyecto abierto, sin borrar nada.
# cambia: puede quitar o reemplazar algo (siempre con resguardo). web: además consulta internet.
TIPOS = {
    "lee": ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False),
    "lee_web": ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=True),
    "crea": ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False),
    "crea_web": ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True),
    "cambia": ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False),
}


def _resumen(argumentos: dict) -> str:
    partes = []
    for k, v in argumentos.items():
        if k == "codigo":
            v = f"<{len(str(v))} caracteres>"
        t = str(v)
        partes.append(f"{k}={t[:80]}{'...' if len(t) > 80 else ''}")
    return ", ".join(partes)


GRUPOS = ("chaski", "qgis", "arcgis", "datos", "raster", "web", "estilo")


def grupos_activos() -> set[str]:
    """CHASKI_GRUPOS='qgis,web' publica solo esos grupos (el asesor chaski_* va siempre). Sirve para modelos con
    poco contexto o clientes que solo usan una parte. Sin la variable se publican todas las herramientas."""
    v = os.environ.get("CHASKI_GRUPOS", "").strip().lower()
    if not v or v in ("todos", "todas", "all"):
        return set(GRUPOS)
    return {g.strip() for g in v.replace(";", ",").split(",") if g.strip()} | {"chaski"}


def registrador(mcp):
    """Devuelve el decorador @herramienta(titulo, tipo) para registrar funciones en el servidor MCP."""
    activos = grupos_activos()

    def herramienta(titulo: str, tipo: str):
        anot = TIPOS[tipo].model_copy(update={"title": titulo})

        def decorar(fn):
            if fn.__name__.split("_", 1)[0] not in activos:
                return fn  # grupo no publicado: la función sigue existiendo para uso interno

            @functools.wraps(fn)
            def envoltura(*args, **kwargs):
                t0 = time.perf_counter()
                try:
                    verificar_rutas(kwargs)
                    r = fn(*args, **kwargs)
                    log.info("%s ok %.1fs | %s", fn.__name__, time.perf_counter() - t0, _resumen(kwargs))
                    return r
                except Exception as e:
                    log.warning(
                        "%s ERROR %.1fs | %s | %s: %s", fn.__name__, time.perf_counter() - t0, _resumen(kwargs), type(e).__name__, e
                    )
                    raise

            return mcp.tool(title=titulo, annotations=anot)(envoltura)

        return decorar

    return herramienta


# ------------------------------------------------------------------------------------------ ahorro de tokens
# Cada cliente (Claude, Codex, Gemini, el chat de QGIS) lee la lista de herramientas en cada mensaje y cada resultado
# se queda en la conversación. Por eso los esquemas van sin lo que pydantic agrega solo (títulos repetidos,
# "anyOf con null", "default": null) y los resultados en JSON compacto (sin sangría: ~40 % menos de tokens).
def esquema_compacto(esq):
    """Mismo esquema, sin títulos automáticos ni alternativas nulas. Lo que aceptan las herramientas no cambia: la
    validación la hace pydantic con la firma de la función, no con este texto."""
    if isinstance(esq, list):
        return [esquema_compacto(x) for x in esq]
    if not isinstance(esq, dict):
        return esq
    for clave in ("anyOf", "oneOf"):
        opciones = esq.get(clave)
        if isinstance(opciones, list):
            utiles = [o for o in opciones if not (isinstance(o, dict) and o.get("type") == "null")]
            if utiles and len(utiles) < len(opciones):
                resto = {k: v for k, v in esq.items() if k != clave}
                if len(utiles) == 1:
                    return esquema_compacto({**utiles[0], **resto})
                return esquema_compacto({**resto, clave: utiles})
    r = {}
    for k, v in esq.items():
        if k == "title" or (k == "default" and v is None):
            continue
        if k in ("properties", "$defs", "definitions") and isinstance(v, dict):
            r[k] = {nombre: esquema_compacto(sub) for nombre, sub in v.items()}  # los nombres de campo se conservan
        else:
            r[k] = esquema_compacto(v)
    return r


def _a_json(o):
    if hasattr(o, "item"):  # escalares de numpy
        return o.item()
    if hasattr(o, "tolist"):
        return o.tolist()
    return str(o)


def resultado_compacto(r):
    """dict o lista -> JSON en una línea (tildes tal cual). Imágenes, textos y contenidos MCP pasan sin cambios."""
    import json

    contenidos = ("Image", "TextContent", "ImageContent")
    if isinstance(r, (dict, list)) and not any(type(x).__name__ in contenidos for x in (r if isinstance(r, list) else [])):
        return json.dumps(r, ensure_ascii=False, separators=(",", ":"), default=_a_json)
    return r


def compactar(mcp) -> None:
    """Aplica el ahorro de tokens a todas las herramientas ya registradas (llamar al final del servidor)."""
    for t in mcp._tool_manager.list_tools():
        t.parameters = esquema_compacto(t.parameters)
        if getattr(t.fn, "_chaski_compacta", False):
            continue
        fn = t.fn

        @functools.wraps(fn)
        def compacta(*args, _fn=fn, **kwargs):
            return resultado_compacto(_fn(*args, **kwargs))

        compacta._chaski_compacta = True
        t.fn = compacta
