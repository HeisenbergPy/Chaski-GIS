# Chaski GIS by AndeanX. Copyright (C) 2026 Team AndeanX. GPLv2+.
"""De dónde salen las herramientas del chat.

ServidorMCP   el servidor Chaski GIS completo (80 herramientas: QGIS, ArcGIS, datos, ráster, web y asesor).
QGISDirecto   sin instalar nada más: las herramientas de QGIS hablan directo con el complemento (catálogo fijo).

Para los modelos gratis (pocos tokens por minuto) existe el modo ligero: al inicio solo van QGIS y el asesor, y el
agente activa otros grupos cuando los necesita con la herramienta chaski_activar_herramientas."""

from __future__ import annotations

import base64
import json
import os
import socket
import tempfile
import uuid
from pathlib import Path

from .cliente_mcp import ClienteMCP, ErrorMCP
from .entorno import conexion_qgis

GRUPOS = {
    "qgis": "QGIS abierto: cargar capas, simbología, etiquetas, Processing, layouts y exportación",
    "chaski": "asesor: recomendaciones paso a paso, ideas, consejos de cartografía y estado",
    "web": "datos de internet: INGEMMET, IGN, ANA, Sentinel-2, DEM, OpenStreetMap, geocodificar y descargar",
    "datos": "archivos de la PC sin abrir programas: leer, unir tablas, geoprocesos, convertir, coordenadas, gráficos",
    "raster": "rásters sin abrir programas: pendiente, índices, recortar, reclasificar, perfiles, secciones, cuencas e interpolación",
    "arcgis": "ArcGIS Pro y ArcMap: geoprocesamiento, proyectos, simbología, layouts y exportación",
    "estilo": "perfil de estilo propio (plantillas y colores del usuario)",
}
LIGERO = ("qgis", "chaski")
META = "chaski_activar_herramientas"


def grupo(nombre: str) -> str:
    return nombre.split("_", 1)[0]


# ------------------------------------------------------------------------------------------- esquemas limpios
_PERMITIDAS = {"type", "description", "properties", "required", "items", "enum", "minimum", "maximum"}


def limpiar_esquema(esq: dict, defs: dict | None = None) -> dict:
    """Esquema JSON que aceptan todos los proveedores (Gemini y Groq son estrictos): sin $ref, sin anyOf con null,
    sin títulos ni additionalProperties; el valor por defecto pasa a la descripción."""
    if not isinstance(esq, dict):
        return {"type": "string"}
    defs = {**(defs or {}), **esq.get("$defs", {}), **esq.get("definitions", {})}
    if "$ref" in esq:
        destino = defs.get(esq["$ref"].split("/")[-1], {})
        return limpiar_esquema({**destino, **{k: v for k, v in esq.items() if k != "$ref"}}, defs)
    for clave in ("anyOf", "oneOf"):
        if clave in esq:
            opciones = [o for o in esq[clave] if not (isinstance(o, dict) and o.get("type") == "null")]
            base = opciones[0] if opciones else {"type": "string"}
            resto = {k: v for k, v in esq.items() if k != clave}
            return limpiar_esquema({**base, **resto}, defs)
    r = {}
    tipo = esq.get("type")
    if isinstance(tipo, list):
        tipo = next((t for t in tipo if t != "null"), "string")
    if tipo:
        r["type"] = tipo
    desc = esq.get("description", "")
    if "default" in esq and esq["default"] is not None:
        desc = f"{desc} (por defecto: {json.dumps(esq['default'], ensure_ascii=False)})".strip()
    if desc:
        r["description"] = desc
    for k in ("enum", "minimum", "maximum"):
        if k in esq:
            r[k] = esq[k]
    if tipo == "object" or "properties" in esq:
        r["type"] = "object"
        props = {k: limpiar_esquema(v, defs) for k, v in (esq.get("properties") or {}).items()}
        if props or "properties" in esq:
            r["properties"] = props
        req = [k for k in esq.get("required", []) if k in props]
        if req:
            r["required"] = req
    if tipo == "array" or "items" in esq:
        r["type"] = "array"
        r["items"] = limpiar_esquema(esq.get("items") or {"type": "string"}, defs)
    return {k: v for k, v in r.items() if k in _PERMITIDAS}


def descripcion_corta(texto: str, limite: int = 220) -> str:
    texto = " ".join((texto or "").split())
    if len(texto) <= limite:
        return texto
    corte = texto[:limite]
    punto = corte.rfind(". ")
    return (corte[: punto + 1] if punto > 60 else corte.rstrip() + "…").strip()


def preparar(herramienta_mcp: dict, compacta: bool = False) -> dict:
    """Herramienta MCP -> formato neutro {name, description, parameters, anotaciones}."""
    desc = herramienta_mcp.get("description") or herramienta_mcp.get("title") or herramienta_mcp["name"]
    return {
        "name": herramienta_mcp["name"],
        "description": descripcion_corta(desc) if compacta else " ".join(desc.split()),
        "parameters": limpiar_esquema(herramienta_mcp.get("inputSchema") or {"type": "object", "properties": {}}),
        "anotaciones": herramienta_mcp.get("annotations") or {},
    }


def herramienta_meta(disponibles: set[str]) -> dict:
    lista = "; ".join(f"{g} = {GRUPOS.get(g, g)}" for g in sorted(disponibles))
    return {
        "name": META,
        "description": "Activa más grupos de herramientas de Chaski GIS cuando el pedido los necesite. Grupos: " + lista,
        "parameters": {
            "type": "object",
            "properties": {"grupos": {"type": "array", "items": {"type": "string", "enum": sorted(disponibles)}}},
            "required": ["grupos"],
        },
        "anotaciones": {"readOnlyHint": True},
    }


# ------------------------------------------------------------------------------------- resultado normalizado
def normalizar(resultado_mcp: dict, max_texto: int = 8000) -> dict:
    """Resultado MCP -> {'texto': str, 'imagenes': [{'mime', 'data'}], 'error': bool}."""
    textos, imagenes = [], []
    for c in resultado_mcp.get("content") or []:
        if c.get("type") == "text":
            textos.append(c.get("text", ""))
        elif c.get("type") == "image" and c.get("data"):
            imagenes.append({"mime": c.get("mimeType", "image/png"), "data": c["data"]})
        elif c.get("type") == "resource":
            textos.append(json.dumps(c.get("resource", {}), ensure_ascii=False)[:2000])
    texto = "\n".join(textos).strip()
    if not texto and resultado_mcp.get("structuredContent") is not None:
        texto = json.dumps(resultado_mcp["structuredContent"], ensure_ascii=False)
    if len(texto) > max_texto:
        texto = texto[:max_texto] + f"\n[… recortado: {len(texto) - max_texto} caracteres más]"
    if not texto and imagenes:
        texto = "(imagen adjunta)"
    return {"texto": texto or "(sin contenido)", "imagenes": imagenes, "error": bool(resultado_mcp.get("isError"))}


# ---------------------------------------------------------------------------------------------- las fuentes
class Fuente:
    """Interfaz común. nombre: para mostrar; completo: si tiene todas las herramientas."""

    nombre = ""
    completo = False
    instrucciones = ""

    def iniciar(self, avisar=None): ...

    def lista(self) -> list[dict]:
        raise NotImplementedError

    def llamar(self, nombre: str, argumentos: dict, timeout: float = 1800) -> dict:
        raise NotImplementedError

    def cerrar(self): ...


class ServidorMCP(Fuente):
    completo = True

    def __init__(self, comando: list[str], env: dict | None = None, origen: str = ""):
        self.cliente = ClienteMCP(comando, env)
        self.origen = origen
        self._lista: list[dict] = []

    @property
    def nombre(self):
        v = self.cliente.info.get("version", "")
        return f"servidor Chaski GIS {v}".strip()

    def iniciar(self, avisar=None):
        if self.cliente.vivo() and self._lista:
            return
        if avisar:
            avisar("Arrancando el servidor de Chaski GIS (la primera vez puede tardar unos minutos)…")
        self.cliente.iniciar()
        self.instrucciones = self.cliente.instrucciones
        self._lista = self.cliente.herramientas()

    def lista(self):
        return self._lista

    def llamar(self, nombre, argumentos, timeout=1800):
        if not self.cliente.vivo():  # se cayó: se levanta de nuevo una vez
            self._lista = []
            self.iniciar()
        return self.cliente.llamar(nombre, argumentos, timeout)

    def cerrar(self):
        self.cliente.cerrar()


class QGISDirecto(Fuente):
    """Las herramientas qgis_* sin el servidor: mismo nombre y parámetros, enviadas al canal local del complemento."""

    nombre = "QGIS directo"

    def __init__(self, catalogo: Path | None = None):
        f = catalogo or Path(__file__).with_name("catalogo_qgis.json")
        datos = json.loads(f.read_text(encoding="utf-8"))
        self._lista = datos["herramientas"]
        self._por_nombre = {h["name"]: h for h in self._lista}
        self.instrucciones = datos.get("instrucciones", "")

    def lista(self):
        return [{k: v for k, v in h.items() if k in ("name", "title", "description", "inputSchema", "annotations")} for h in self._lista]

    def llamar(self, nombre, argumentos, timeout=1800):
        h = self._por_nombre.get(nombre)
        if not h:
            texto = f"'{nombre}' necesita el servidor completo de Chaski GIS (ahora estás en modo QGIS directo)."
            return {"content": [{"type": "text", "text": texto}], "isError": True}
        argumentos = dict(argumentos or {})
        nitida = bool(argumentos.pop("nitida", False))  # solo decide el tamaño de la vista previa, no va a QGIS
        args = {h["args"].get(k, k): v for k, v in argumentos.items() if v is not None}
        png = None
        if h.get("imagen"):
            png = str(Path(tempfile.gettempdir()) / f"chaski_chat_{uuid.uuid4().hex[:8]}.png")
            args.update({k: (png if v == "$PNG" else v) for k, v in h.get("fijos", {}).items()})
        else:
            args.update(h.get("fijos", {}))
        try:
            r = orden_qgis(h["cmd"], args, timeout)
        except Exception as e:  # noqa: BLE001
            return {"content": [{"type": "text", "text": f"{type(e).__name__}: {e}"}], "isError": True}
        if png:
            try:
                mime, datos = imagen_ligera(png, 1600 if nitida else 1200)
            finally:
                try:
                    os.remove(png)
                except OSError:
                    pass
            return {"content": [{"type": "image", "data": datos, "mimeType": mime}], "isError": False}
        texto = json.dumps(r, ensure_ascii=False, separators=(",", ":"), default=str)
        return {"content": [{"type": "text", "text": texto}], "isError": False}


def imagen_ligera(ruta: str, lado: int = 1200) -> tuple[str, str]:
    """PNG -> JPEG de 1200 px de lado mayor en base64 (unas 4 veces menos tokens que un PNG grande). Usa Pillow si
    está; si no, QImage (seguro fuera del hilo principal); si ninguno está, manda el archivo tal cual."""
    try:
        import io

        from PIL import Image

        with Image.open(ruta) as im:
            im.load()
            fondo = Image.new("RGB", im.size, "white")
            fondo.paste(im.convert("RGBA"), mask=im.convert("RGBA").getchannel("A"))
            fondo.thumbnail((lado, lado), Image.LANCZOS)
            b = io.BytesIO()
            fondo.save(b, "JPEG", quality=82, optimize=True)
        return "image/jpeg", base64.b64encode(b.getvalue()).decode()
    except ImportError:
        pass
    try:
        from qgis.PyQt.QtCore import QBuffer, QByteArray, QIODevice, Qt
        from qgis.PyQt.QtGui import QColor, QImage, QPainter

        im = QImage(ruta)
        if not im.isNull():
            if max(im.width(), im.height()) > lado:
                modo = getattr(Qt, "SmoothTransformation", None) or Qt.TransformationMode.SmoothTransformation
                aspecto = getattr(Qt, "KeepAspectRatio", None) or Qt.AspectRatioMode.KeepAspectRatio
                im = im.scaled(lado, lado, aspecto, modo)
            formato = getattr(QImage, "Format_RGB32", None) or QImage.Format.Format_RGB32
            lienzo = QImage(im.size(), formato)
            lienzo.fill(QColor("white"))
            pintor = QPainter(lienzo)
            pintor.drawImage(0, 0, im)
            pintor.end()
            ba = QByteArray()
            buf = QBuffer(ba)
            buf.open(getattr(QIODevice, "WriteOnly", None) or QIODevice.OpenModeFlag.WriteOnly)
            lienzo.save(buf, "JPG", 82)
            return "image/jpeg", base64.b64encode(bytes(ba)).decode()
    except Exception:  # noqa: BLE001
        pass
    return "image/png", base64.b64encode(Path(ruta).read_bytes()).decode()


def orden_qgis(cmd: str, args: dict, timeout: float = 1800):
    """Envía una orden al canal local del complemento (como lo hace el servidor). Se usa desde un hilo de trabajo:
    QGIS la ejecuta en su hilo principal y responde por el socket."""
    conf = conexion_qgis()
    if not conf:
        raise ErrorMCP("QGIS no está conectado: abre el chat de Chaski GIS o pulsa su botón")
    with socket.create_connection(("127.0.0.1", int(conf["puerto"])), timeout=5) as s:
        s.settimeout(timeout)
        msg = {"token": conf["token"], "id": uuid.uuid4().hex[:8], "cmd": cmd, "args": args}
        s.sendall((json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8"))
        buf = bytearray()
        while not buf.endswith(b"\n"):
            parte = s.recv(1 << 16)
            if not parte:
                break
            buf += parte
    if not buf:
        raise ErrorMCP("QGIS cerró la conexión sin responder")
    r = json.loads(buf.decode("utf-8"))
    if not r.get("ok"):
        raise RuntimeError(r.get("error", "Error en QGIS"))
    return r["resultado"]


def contexto_qgis(max_capas: int = 25) -> str:
    """Resumen corto del proyecto abierto para que el modelo sepa con qué trabaja (nombres de capas y CRS)."""
    try:
        p = orden_qgis("proyecto", {}, timeout=10)
        capas = orden_qgis("capas", {}, timeout=10)  # en el orden del árbol de capas
    except Exception:  # noqa: BLE001
        return ""
    nombres = []
    for c in capas[:max_capas]:
        tipo = c.get("geometria") if c.get("tipo") == "vector" else c.get("tipo")
        nombres.append(f"{c.get('nombre')} ({tipo}, {c.get('crs', '')})")
    extra = f" y {len(capas) - max_capas} más" if len(capas) > max_capas else ""
    layouts = ", ".join(p.get("layouts") or []) or "ninguno"
    return (
        f"Proyecto de QGIS: {p.get('archivo', '(sin guardar)')}; CRS {p.get('crs', '?')}; "
        f"capas (de arriba abajo): {'; '.join(nombres) or 'ninguna'}{extra}; layouts: {layouts}."
    )
