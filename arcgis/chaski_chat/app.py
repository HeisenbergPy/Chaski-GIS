# Chaski GIS by AndeanX. Copyright (C) 2026 Team AndeanX. GPLv2+.
"""Ventana de chat de Chaski GIS para ArcGIS Pro y ArcMap.

ArcGIS no permite paneles propios en Python, así que el chat es una ventana aparte: este programa levanta un servidor
local (solo 127.0.0.1, con una clave por sesión) y abre la página en Edge o Chrome en modo aplicación, sin barra de
direcciones. El motor es el mismo del chat de QGIS (paquete chat, solo biblioteca estándar), así que corre con el
Python que ya trae ArcGIS Pro, sin instalar nada.

Uso:  python app.py --abrir     abre la ventana; si ya hay una abierta, le pasa el proyecto nuevo y la muestra
      python app.py --sin-ventana --puerto 0     solo el servidor (pruebas)

El botón «Abrir chat de Chaski GIS» de la caja de herramientas (Chaski GIS.pyt) escribe el contexto del proyecto
abierto en ~/.chaski_gis/arcgis/contexto.json y llama a este programa con --abrir."""

from __future__ import annotations

import argparse
import importlib
import importlib.util
import json
import os
import queue
import re
import secrets
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

AQUI = Path(__file__).resolve().parent


# ------------------------------------------------------------------------------------------------ el motor
def _cargar_motor():
    """El paquete chat va junto a este archivo en el ZIP; en el repositorio se toma el del complemento de QGIS."""
    if "chaski_motor" in sys.modules:
        return sys.modules["chaski_motor"]
    for carpeta in (AQUI / "chat", AQUI.parent.parent / "qgis_plugin" / "chaski_gis" / "chat"):
        if (carpeta / "__init__.py").is_file():
            spec = importlib.util.spec_from_file_location(
                "chaski_motor", carpeta / "__init__.py", submodule_search_locations=[str(carpeta)]
            )
            m = importlib.util.module_from_spec(spec)
            sys.modules["chaski_motor"] = m
            spec.loader.exec_module(m)
            for sub in ("entorno", "uso", "cliente_mcp", "herramientas", "proveedores", "agente", "agentes_cli"):
                setattr(m, sub, importlib.import_module(f"chaski_motor.{sub}"))
            return m
    raise RuntimeError("No encontré el motor del chat (carpeta chat junto a app.py)")


M = _cargar_motor()
E, H, P, U = M.entorno, M.herramientas, M.proveedores, M.uso
Agente, AgenteCLI = M.agente.Agente, M.agentes_cli.AgenteCLI

CARPETA = E.CARPETA / "arcgis"
WEB = AQUI / "web"
INACTIVO = 15 * 60  # sin ventana conectada ni trabajo pendiente durante este tiempo, el programa se cierra solo

REGLAS = """Eres el asistente de Chaski GIS by AndeanX para ArcGIS Pro y ArcMap. Trabajas con herramientas reales sobre
los proyectos (.aprx, .mxd) y los datos de la PC del usuario.
- Responde en el idioma del usuario (español por defecto), breve y claro, sin relleno.
- Usa las herramientas en lugar de explicar cómo hacerlo a mano, salvo que te pidan la explicación.
- Aquí no hay QGIS abierto: trabaja con arcgis_* y, cuando convenga, con datos_*, raster_* y web_*. No uses qgis_*.
- Las herramientas arcgis_* leen la versión GUARDADA del proyecto y dejan los cambios en una copia (termina en
  _chaski). Al final di el nombre de la copia: el usuario la abre para verla. Si dice que no ves sus últimos cambios,
  pídele que guarde el proyecto (Ctrl+S) y vuelva a pulsar el botón de Chaski en ArcGIS.
- Con un .mxd trabaja en ArcMap (programa="arcmap"); con un .aprx, en ArcGIS Pro (programa="pro"). En ArcMap no hay
  simbología, etiquetas, orden de capas ni layouts nuevos: dilo y ofrece lo que sí se puede.
- Antes de un trabajo largo, di en una línea qué vas a hacer. Al final, resume qué hiciste y dónde quedó cada archivo.
- Después de cambiar un layout, revísalo con arcgis_ver_layout y corrige lo que falle.
- No inventes datos, rutas, capas ni fuentes: si algo no existe, dilo y ofrece opciones. Cita la fuente de los datos.
- Nunca sobrescribas datos del usuario: los resultados van a archivos nuevos.
- Si un pedido necesita herramientas que no tienes cargadas, actívalas con chaski_activar_herramientas."""

OPCIONES = [
    ("Con tu suscripción", [("cli:claude_code", "Claude Code (Claude Pro/Max)"), ("cli:codex", "Codex (ChatGPT)")]),
    (
        "Gratis",
        [
            ("api:gemini", "Google Gemini"),
            ("api:groq", "Groq"),
            ("api:openrouter", "OpenRouter (modelos :free)"),
            ("api:github", "GitHub Models"),
            ("api:mistral", "Mistral"),
            ("cli:gemini_cli", "Gemini CLI (cuenta de Google)"),
        ],
    ),
    (
        "En tu PC, sin internet",
        [("api:ollama", "Ollama"), ("api:lmstudio", "LM Studio"), ("api:personalizado", "Otro compatible con OpenAI")],
    ),
    ("Pago por uso (API)", [("api:anthropic", "Claude"), ("api:openai", "OpenAI"), ("api:deepseek", "DeepSeek")]),
]

EJEMPLOS = {
    "pro": [
        ("Proyecto", "¿Qué mapas, capas y layouts tiene mi proyecto?"),
        ("Geoproceso", "Haz un buffer de 200 m a las fallas y guárdalo en una capa nueva"),
        ("Simbología", "Colorea la geología por unidad y agrégala a mi mapa"),
        ("Relieve", "Baja el DEM de Copernicus de mi zona y calcula las pendientes"),
        ("Mapa", "Exporta mi layout en PDF a 300 dpi y muéstrame cómo quedó"),
    ],
    "arcmap": [
        ("Proyecto", "¿Qué capas y marcos de datos tiene mi mapa?"),
        ("Geoproceso", "Recorta la geología con mi área de estudio y guárdala en un archivo nuevo"),
        ("Datos", "Agrega a mi mapa las fallas recortadas"),
        ("Textos", "Cambia el título del layout por «Mapa geológico de Cajamarca»"),
        ("Mapa", "Exporta el layout en PDF y muéstrame cómo quedó"),
    ],
}

EXTENSIONES_ABRIBLES = {
    ".aprx",
    ".mxd",
    ".pdf",
    ".png",
    ".jpg",
    ".jpeg",
    ".tif",
    ".tiff",
    ".svg",
    ".csv",
    ".xlsx",
    ".txt",
    ".lyrx",
    ".pagx",
}
_RUTA = re.compile(r"[A-Za-z]:[\\/][^\"'<>|*?\n\r]+?\.[A-Za-z0-9]{2,5}(?=[\"'\s,;)\]}]|$)")


# ------------------------------------------------------------------------------------------------ ajustes
def _leer_json(ruta: Path, defecto):
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return defecto


def _escribir_json(ruta: Path, datos):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, ruta)


def ajustes_de_qgis(ini: Path | None = None) -> dict:
    """Lo que el usuario ya eligió en el chat de QGIS (agente, modelos, claves, modo): así no lo repite aquí.
    Lee la sección [chaski_gis] del .ini del perfil de QGIS 4 (o 3). Las claves no salen de esta PC."""
    candidatos = [ini] if ini else []
    appdata = Path(os.environ.get("APPDATA", ""))
    for v in ("QGIS4", "QGIS3"):
        candidatos.append(appdata / "QGIS" / v / "profiles" / "default" / "QGIS" / f"{v}.ini")
    for f in candidatos:
        try:
            lineas = f.read_text(encoding="utf-8", errors="replace").splitlines()
        except (OSError, TypeError):
            continue
        dentro, salida = False, {}
        for linea in lineas:
            if linea.startswith("["):
                dentro = linea.strip() == "[chaski_gis]"
                continue
            if not dentro or "=" not in linea or not linea.startswith("chat\\"):
                continue
            k, v = linea.split("=", 1)
            k = k[len("chat\\") :].replace("\\", "/").replace("%3A", ":")
            v = v.strip()
            if len(v) > 1 and v[0] == v[-1] == '"':
                v = v[1:-1].replace('\\"', '"').replace("\\\\", "\\")
            if v.startswith("@"):  # valores con tipo de Qt (listas, bytes): no hacen falta aquí
                continue
            salida[k] = v
        if salida:
            return salida
    return {}


class Ajustes:
    def __init__(self, ruta: Path | None = None):
        self.ruta = ruta or CARPETA / "ajustes.json"
        self.datos = _leer_json(self.ruta, None)
        if self.datos is None:  # primera vez: se parte de lo que ya está configurado en QGIS
            self.datos = {
                k: v
                for k, v in ajustes_de_qgis().items()
                if k.split("/")[0]
                in ("agente", "modelo", "clave", "base", "modelos", "modo_herramientas", "permisos", "comando", "max_pasos")
            }
            self.guardar()

    def get(self, k, defecto=None):
        v = self.datos.get(k)
        if v in (None, ""):
            return defecto
        if isinstance(defecto, bool):
            return v is True or str(v).lower() == "true"
        if isinstance(defecto, int) and not isinstance(defecto, bool):
            try:
                return int(v)
            except (TypeError, ValueError):
                return defecto
        return v

    def set(self, k, v):
        self.datos[k] = v

    def guardar(self):
        try:
            _escribir_json(self.ruta, self.datos)
        except OSError:
            pass


# ---------------------------------------------------------------------------------------------- contexto
def leer_contexto(ruta: Path | None = None) -> dict:
    return _leer_json(ruta or CARPETA / "contexto.json", {}) or {}


def nota_contexto(ctx: dict, max_capas: int = 30) -> str:
    """Resumen del proyecto abierto en ArcGIS para el modelo: ruta, mapa activo, capas con su origen y layouts."""
    if not ctx.get("proyecto"):
        if ctx.get("programa"):
            return f"{nombre_programa(ctx)} está abierto pero el proyecto no está guardado: pídele al usuario que lo guarde."
        return "No hay un proyecto de ArcGIS conectado: trabaja con las rutas que dé el usuario."
    capas = []
    for c in (ctx.get("capas") or [])[:max_capas]:
        fuente = (c.get("fuente") or "")[:180]
        capas.append(f"{c.get('nombre')} ({c.get('tipo', '?')})" + (f" = {fuente}" if fuente else ""))
    resto = len(ctx.get("capas") or []) - max_capas
    partes = [
        f"Proyecto abierto en {nombre_programa(ctx)}: {ctx['proyecto']} (programa='{ctx.get('programa', 'pro')}')",
        f"mapa activo «{ctx.get('mapa') or '?'}»" + (f", {ctx['crs']}" if ctx.get("crs") else ""),
        "capas: " + ("; ".join(capas) or "ninguna") + (f" y {resto} más" if resto > 0 else ""),
        "layouts: " + (", ".join(ctx.get("layouts") or []) or "ninguno"),
    ]
    if ctx.get("gdb"):
        partes.append(f"geodatabase: {ctx['gdb']}")
    return "; ".join(partes) + ". Las herramientas arcgis_* leen la versión guardada del proyecto."


def nombre_programa(ctx: dict) -> str:
    return {"pro": "ArcGIS Pro", "arcmap": "ArcMap"}.get(ctx.get("programa") or "", "ArcGIS")


def rutas_en(texto: str) -> list[str]:
    """Archivos que existen y se mencionan en un resultado (para los botones Abrir y Carpeta)."""
    vistos = []
    for r in _RUTA.findall((texto or "").replace("\\\\", "\\")):
        r = r.strip().rstrip(".")
        if r not in vistos and os.path.exists(r):
            vistos.append(r)
    return vistos[:8]


# --------------------------------------------------------------------------------------------------- la app
class App:
    def __init__(self, ajustes: Ajustes | None = None, fuente=None, ruta_contexto: Path | None = None):
        self.ajustes = ajustes or Ajustes()
        self.ruta_contexto = ruta_contexto or CARPETA / "contexto.json"
        self.ctx = leer_contexto(self.ruta_contexto)
        self.fuente = fuente  # en pruebas se pasa una fuente falsa
        self._fuente_fija = fuente is not None
        self.motor = None
        self.firma = None
        self.historia: list[dict] = []
        self.clientes: list[queue.Queue] = []
        self.candado = threading.RLock()
        self.permisos: dict[str, dict] = {}
        self.medidor = U.Medidor()
        self.rutas: set[str] = set()
        self.t_inicio = 0.0
        self.ocupado = False
        self.ultimo_contacto = time.time()
        self.mostrar_ventana = None  # función que abre la ventana (la pone main)

    # ---------------------------------------------------------------------------------------------- eventos
    def emitir(self, tipo: str, guardar: bool = True, **datos):
        ev = {"tipo": tipo, **datos}
        with self.candado:
            if guardar:
                self.historia.append(ev)
                del self.historia[:-400]
            for q in list(self.clientes):
                q.put(ev)

    def suscribir(self) -> queue.Queue:
        q = queue.Queue()
        with self.candado:
            for ev in self.historia:
                q.put(ev)
            if self.ocupado:
                q.put({"tipo": "ocupado", "desde": self.t_inicio})
            self.clientes.append(q)
            self.ultimo_contacto = time.time()
        return q

    def desuscribir(self, q):
        with self.candado:
            if q in self.clientes:
                self.clientes.remove(q)
            self.ultimo_contacto = time.time()

    def _del_motor(self, tipo, d):
        """Eventos del agente (en su hilo) -> ventana."""
        d = dict(d or {})
        if tipo == "estado":
            self.emitir("estado", guardar=False, texto=d.get("texto", ""))
        elif tipo == "resultado":
            rutas = rutas_en(d.get("texto", ""))
            self.rutas.update(rutas)
            d["rutas"] = rutas
            d["texto"] = (d.get("texto") or "")[:6000]
            self.emitir("resultado", **d)
        elif tipo == "uso":
            self.medidor.sumar(d)
            self.emitir("uso", guardar=False, **self.foto_uso())
        elif tipo == "modelo":
            self.ajustes.set(f"modelo/{self.agente()}", d.get("modelo", ""))
            self.ajustes.guardar()
            self.emitir("modelo", guardar=False, modelo=d.get("modelo", ""))
        elif tipo == "fin":
            uso = d.get("uso") or {}
            tokens = uso.get("total_tokens") or (uso.get("input_tokens", 0) + uso.get("output_tokens", 0))
            self.ocupado = False
            self.ultimo_contacto = time.time()
            self.emitir("fin", segundos=round(time.monotonic() - self.t_inicio), tokens=tokens)
        else:
            self.emitir(tipo, **d)

    def foto_uso(self) -> dict:
        m = self.medidor
        return {"libre": m.libre(), "contexto": m.fraccion_contexto(), "plan": m.fraccion_plan(), "filas": U.filas(m), "pie": U.pie(m)}

    # ---------------------------------------------------------------------------------------------- estado
    def agente(self) -> str:
        a = self.ajustes.get("agente", "")
        validos = [c for _, items in OPCIONES for c, _ in items]
        if a not in validos:
            a = "cli:claude_code" if E.buscar_programa("claude") else "api:gemini"
        return a

    def modelos(self, a: str) -> list[str]:
        tipo, ident = a.split(":", 1)
        lista = list(E.AGENTES_CLI[ident]["modelos"]) if tipo == "cli" else list(P.PROVEEDORES[ident].modelos)
        if a == "cli:codex":
            lista = M.agentes_cli.modelos_codex()
        extra = [x for x in (self.ajustes.get(f"modelos/{a}", "") or "").split("|") if x]
        return list(dict.fromkeys(lista + extra))

    def modelo(self, a: str) -> str:
        tipo = a.split(":", 1)[0]
        lista = self.modelos(a)
        return self.ajustes.get(f"modelo/{a}", "" if tipo == "cli" else (lista[0] if lista else ""))

    def pie(self) -> str:
        a = self.agente()
        tipo, ident = a.split(":", 1)
        if tipo == "cli":
            info = E.AGENTES_CLI[ident]
            return (
                f"{info['nombre']} · servidor completo"
                if E.buscar_programa(info["programa"])
                else f"No encontré «{info['programa']}» instalado"
            )
        prov = P.PROVEEDORES[ident]
        falta = prov.requiere_clave and not P.clave_de(prov, self.ajustes.get(f"clave/{ident}", ""))
        return f"{prov.nombre} · modo {self.ajustes.get('modo_herramientas', 'ligero')}" + (" · falta la clave (Ajustes)" if falta else "")

    def estado(self) -> dict:
        a = self.agente()
        ctx = self.ctx
        return {
            "version": M.VERSION,
            "programa": ctx.get("programa") or "",
            "nombre_programa": nombre_programa(ctx),
            "proyecto": ctx.get("proyecto") or "",
            "proyecto_nombre": Path(ctx["proyecto"]).stem if ctx.get("proyecto") else "",
            "mapa": ctx.get("mapa") or "",
            "capas": len(ctx.get("capas") or []),
            "actualizado": ctx.get("hora"),
            "opciones": [{"grupo": g, "items": [{"id": c, "nombre": n} for c, n in items]} for g, items in OPCIONES],
            "agente": a,
            "modelos": self.modelos(a),
            "modelo": self.modelo(a),
            "pie": self.pie(),
            "ejemplos": [{"tipo": t, "texto": x} for t, x in EJEMPLOS.get(ctx.get("programa") or "pro", EJEMPLOS["pro"])],
            "ocupado": self.ocupado,
            "uso": self.foto_uso(),
            "ajustes": {
                "modo_herramientas": self.ajustes.get("modo_herramientas", "ligero"),
                "permisos": self.ajustes.get("permisos", "cambios"),
                "max_pasos": self.ajustes.get("max_pasos", 30),
            },
            "proveedores": [
                {
                    "id": pid,
                    "nombre": p.nombre,
                    "gratis": p.gratis,
                    "requiere_clave": p.requiere_clave,
                    "tiene_clave": bool(P.clave_de(p, self.ajustes.get(f"clave/{pid}", ""))),
                    "url_clave": p.url_clave,
                    "nota": p.nota,
                    "editable_base": p.editable_base,
                    "base": self.ajustes.get(f"base/{pid}", "") or p.base,
                }
                for pid, p in P.PROVEEDORES.items()
            ],
            "agentes_cli": [
                {
                    "id": k,
                    "nombre": v["nombre"],
                    "instalado": bool(E.buscar_programa(v["programa"])),
                    "instalar": v["instalar"],
                    "nota": v["nota"],
                }
                for k, v in E.AGENTES_CLI.items()
            ],
        }

    # --------------------------------------------------------------------------------------------- acciones
    def seleccionar(self, agente: str | None = None, modelo: str | None = None):
        if agente and agente != self.agente():
            self.ajustes.set("agente", agente)
            self.medidor.reiniciar(todo=True)
            self.emitir("uso", guardar=False, **self.foto_uso())
        if modelo is not None:
            self.ajustes.set(f"modelo/{self.agente()}", modelo.strip())
        self.ajustes.guardar()
        return self.estado()

    def guardar_ajustes(self, d: dict):
        for pid, clave in (d.get("claves") or {}).items():
            if pid in P.PROVEEDORES and isinstance(clave, str):
                self.ajustes.set(f"clave/{pid}", clave.strip())
        for pid, base in (d.get("bases") or {}).items():
            if pid in P.PROVEEDORES and isinstance(base, str):
                self.ajustes.set(f"base/{pid}", "" if base.strip() == P.PROVEEDORES[pid].base else base.strip())
        for k in ("modo_herramientas", "permisos"):
            if d.get(k):
                self.ajustes.set(k, d[k])
        if d.get("max_pasos"):
            self.ajustes.set("max_pasos", int(d["max_pasos"]))
        self.ajustes.guardar()
        self.firma = None  # el próximo mensaje usa los ajustes nuevos
        return self.estado()

    def listar_modelos(self, pid: str | None = None, clave: str | None = None) -> dict:
        a = self.agente()
        pid = pid or a.split(":", 1)[1]
        prov = P.PROVEEDORES[pid]
        lista = P.listar_modelos(
            prov,
            P.clave_de(prov, clave if clave is not None else self.ajustes.get(f"clave/{pid}", "")),
            self.ajustes.get(f"base/{pid}", None) or None,
        )
        self.ajustes.set(f"modelos/api:{pid}", "|".join(lista[:200]))
        self.ajustes.guardar()
        return {"modelos": lista, "estado": self.estado()}

    def _fuente(self):
        if self.fuente is not None:
            return self.fuente
        s = E.comando_servidor(self.ajustes.get("comando", ""))
        if not s:
            raise RuntimeError(
                "Para trabajar con ArcGIS hace falta el servidor de Chaski GIS: instala uv (https://docs.astral.sh/uv) "
                "o define su comando en el chat de QGIS (Ajustes → Servidor)."
            )
        self.fuente = H.ServidorMCP(s["comando"], s["env"], s["origen"])
        return self.fuente

    def _preparar(self):
        a = self.agente()
        tipo, ident = a.split(":", 1)
        modelo = self.modelo(a).strip()
        if tipo == "cli":
            info = E.AGENTES_CLI[ident]
            exe = E.buscar_programa(info["programa"])
            if not exe:
                raise RuntimeError(f"No encontré {info['nombre']} en esta PC. {info['nota']} Más información: {info['instalar']}")
            servidor = E.comando_servidor(self.ajustes.get("comando", ""))
            if not servidor:
                raise RuntimeError("Los agentes de terminal necesitan el servidor de Chaski GIS: instala uv (https://docs.astral.sh/uv).")
            firma = (a, modelo, exe, tuple(servidor["comando"]))
            if self.firma != firma:
                self.motor = AgenteCLI(ident, exe, servidor, self._del_motor, modelo, reglas=REGLAS, carpeta=CARPETA / "agentes")
                self.firma = firma
            return self.motor
        prov = P.PROVEEDORES[ident]
        if not modelo:
            raise RuntimeError("Elige o escribe un modelo.")
        clave = P.clave_de(prov, self.ajustes.get(f"clave/{ident}", ""))
        if prov.requiere_clave and not clave:
            raise RuntimeError(
                f"Falta la clave de {prov.nombre}. Ábrela en Ajustes (es gratis en {prov.url_clave})."
                if prov.gratis == "si"
                else f"Falta la clave de {prov.nombre} (Ajustes)."
            )
        fuente = self._fuente()
        modo = self.ajustes.get("modo_herramientas", "ligero")
        firma = (
            a,
            modelo,
            modo,
            self.ajustes.get("permisos", "cambios"),
            self.ajustes.get("max_pasos", 30),
            clave,
            self.ajustes.get(f"base/{ident}", ""),
            id(fuente),
        )
        if self.firma != firma:
            anterior = self.motor if isinstance(self.motor, Agente) else None
            self.motor = Agente(
                prov,
                modelo,
                fuente,
                self._del_motor,
                clave=clave,
                base=self.ajustes.get(f"base/{ident}", None) or None,
                modo=modo,
                permisos=self.ajustes.get("permisos", "cambios"),
                aprobar=self.aprobar,
                max_pasos=self.ajustes.get("max_pasos", 30),
                reglas=REGLAS,
                grupos=("arcgis", "chaski"),
                nota_contexto=lambda: nota_contexto(self.ctx),
            )
            if anterior is not None:  # cambiar de modelo no borra la conversación
                self.motor.historial = anterior.historial
                self.motor.activos = anterior.activos
            self.firma = firma
        return self.motor

    def enviar(self, texto: str) -> dict:
        texto = (texto or "").strip()
        if not texto:
            return {"ok": False, "error": "Escribe un pedido."}
        if self.ocupado:
            return {"ok": False, "error": "Todavía estoy trabajando en el pedido anterior."}
        try:
            motor = self._preparar()
        except RuntimeError as e:
            self.emitir("error", texto=str(e))
            return {"ok": False, "error": str(e)}
        self.ctx = leer_contexto(self.ruta_contexto) or self.ctx
        self.ocupado = True
        self.t_inicio = time.monotonic()
        self.emitir("usuario", texto=texto)
        self.emitir("ocupado", guardar=False, desde=self.t_inicio)
        para_motor = texto
        if isinstance(motor, AgenteCLI):  # los agentes de terminal no reciben el contexto por otra vía
            para_motor = f"{texto}\n\n[Contexto actual] {nota_contexto(self.ctx)}"
        threading.Thread(target=self._trabajo, args=(motor, para_motor), daemon=True).start()
        return {"ok": True}

    def _trabajo(self, motor, texto):
        if isinstance(motor, Agente):
            try:
                motor.fuente.iniciar(lambda t: self.emitir("estado", guardar=False, texto=t))
            except Exception as e:  # noqa: BLE001
                self.emitir("error", texto=f"No pude arrancar el servidor de Chaski GIS: {e}")
                self._del_motor("fin", {"uso": {}})
                return
        motor.enviar(texto)

    def detener(self):
        if self.motor is not None and getattr(self.motor, "ocupado", False):
            self.motor.cancelar()
            self.emitir("estado", guardar=False, texto="Deteniendo…")

    def nuevo(self):
        self.detener()
        if self.motor is not None:
            self.motor.reiniciar()
        with self.candado:
            self.historia.clear()
        self.medidor.reiniciar()
        self.rutas.clear()
        self.emitir("nuevo", guardar=False)
        self.emitir("uso", guardar=False, **self.foto_uso())

    def aprobar(self, nombre, argumentos):
        """Se llama desde el hilo del agente: muestra la pregunta en la ventana y espera la respuesta."""
        ident = secrets.token_hex(4)
        espera = {"evento": threading.Event(), "decision": "no"}
        self.permisos[ident] = espera
        self.emitir("permiso", id=ident, nombre=nombre, argumentos=argumentos)
        while not espera["evento"].wait(0.3):
            if self.motor is None or self.motor.cancelado():
                break
        self.permisos.pop(ident, None)
        self.emitir("permiso_resuelto", id=ident, decision=espera["decision"])
        return espera["decision"]

    def responder_permiso(self, ident: str, decision: str):
        espera = self.permisos.get(ident)
        if espera and decision in ("si", "siempre", "no"):
            espera["decision"] = decision
            espera["evento"].set()

    def abrir(self, ruta: str, carpeta: bool = False) -> dict:
        """Abre un archivo que apareció en un resultado (o su carpeta). Solo rutas vistas y tipos conocidos."""
        if ruta not in self.rutas or not os.path.exists(ruta):
            return {"ok": False, "error": "Esa ruta no salió de este chat."}
        if carpeta:
            subprocess.Popen(["explorer", "/select,", os.path.normpath(ruta)])
        elif Path(ruta).suffix.lower() in EXTENSIONES_ABRIBLES or os.path.isdir(ruta):
            os.startfile(ruta)  # noqa: S606 (abre con el programa del usuario: ArcGIS, el visor de PDF...)
        else:
            subprocess.Popen(["explorer", "/select,", os.path.normpath(ruta)])
        return {"ok": True}

    def actualizar_contexto(self):
        self.ctx = leer_contexto(self.ruta_contexto) or self.ctx
        self.emitir(
            "contexto",
            guardar=False,
            **{
                k: v
                for k, v in self.estado().items()
                if k in ("programa", "nombre_programa", "proyecto", "proyecto_nombre", "mapa", "capas", "actualizado", "ejemplos")
            },
        )

    def cerrar(self):
        try:
            if self.motor is not None:
                self.motor.cancelar()
            if self.fuente is not None and not self._fuente_fija:
                self.fuente.cerrar()
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------------------------------------- servidor web
def crear_servidor(app: App, puerto: int = 0, token: str | None = None) -> ThreadingHTTPServer:
    token = token or secrets.token_urlsafe(18)

    class Manejador(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        # ---------------------------------------------------------------------------------------- ayudas
        def _host_valido(self) -> bool:
            host = (self.headers.get("Host") or "").lower()
            puerto_real = self.server.server_address[1]
            return host in (f"127.0.0.1:{puerto_real}", f"localhost:{puerto_real}")

        def _token_valido(self, q) -> bool:
            dado = self.headers.get("X-Chaski") or (q.get("t") or [""])[0]
            return secrets.compare_digest(dado, token)

        def _enviar(self, codigo, cuerpo: bytes, tipo="application/json; charset=utf-8", extra=None):
            self.send_response(codigo)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(cuerpo)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(cuerpo)

        def _json(self, datos, codigo=200):
            self._enviar(codigo, json.dumps(datos, ensure_ascii=False, default=str).encode("utf-8"))

        # ---------------------------------------------------------------------------------------- GET
        def do_GET(self):  # noqa: N802
            if not self._host_valido():
                return self._enviar(403, b"{}")
            u = urlparse(self.path)
            q = parse_qs(u.query)
            if u.path == "/icono.png":
                for f in (AQUI / "icono.png", AQUI.parent.parent / "qgis_plugin" / "chaski_gis" / "icono.png"):
                    if f.is_file():
                        return self._enviar(200, f.read_bytes(), "image/png", {"Cache-Control": "max-age=86400"})
                return self._enviar(404, b"")
            if not self._token_valido(q):
                return self._enviar(403, "Abre el chat desde el botón de Chaski GIS en ArcGIS.".encode(), "text/plain; charset=utf-8")
            if u.path == "/":
                html = (WEB / "index.html").read_text(encoding="utf-8")
                politica = "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'"
                return self._enviar(200, html.encode("utf-8"), "text/html; charset=utf-8", {"Content-Security-Policy": politica})
            if u.path == "/api/estado":
                return self._json(app.estado())
            if u.path == "/api/hola":
                return self._json({"ok": True, "clientes": len(app.clientes), "ocupado": app.ocupado})
            if u.path == "/api/eventos":
                return self._eventos()
            if u.path == "/api/historia":  # la conversación de una vez (capturas de prueba, sin conexión abierta)
                with app.candado:
                    return self._json(list(app.historia))
            return self._enviar(404, b"{}")

        def _eventos(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            q = app.suscribir()
            try:
                while True:
                    try:
                        ev = q.get(timeout=15)
                        linea = "data: " + json.dumps(ev, ensure_ascii=False, default=str) + "\n\n"
                    except queue.Empty:
                        linea = ": sigo aquí\n\n"
                    self.wfile.write(linea.encode("utf-8"))
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                pass
            finally:
                app.desuscribir(q)
                self.close_connection = True

        # ---------------------------------------------------------------------------------------- POST
        def do_POST(self):  # noqa: N802
            u = urlparse(self.path)
            if not self._host_valido() or not self._token_valido(parse_qs(u.query)):
                return self._enviar(403, b"{}")
            try:
                largo = int(self.headers.get("Content-Length") or 0)
                d = json.loads(self.rfile.read(largo).decode("utf-8") or "{}") if largo else {}
            except ValueError:
                return self._json({"ok": False, "error": "JSON inválido"}, 400)
            try:
                r = self._accion(u.path, d)
            except Exception as e:  # noqa: BLE001
                return self._json({"ok": False, "error": f"{type(e).__name__}: {e}"}, 200)
            return self._json(r if r is not None else {"ok": True})

        def _accion(self, ruta, d):
            if ruta == "/api/enviar":
                return app.enviar(d.get("texto", ""))
            if ruta == "/api/detener":
                return app.detener()
            if ruta == "/api/nuevo":
                return app.nuevo()
            if ruta == "/api/seleccion":
                return app.seleccionar(d.get("agente"), d.get("modelo"))
            if ruta == "/api/ajustes":
                return app.guardar_ajustes(d)
            if ruta == "/api/modelos":
                return app.listar_modelos(d.get("pid"), d.get("clave"))
            if ruta == "/api/permiso":
                return app.responder_permiso(d.get("id", ""), d.get("decision", "no"))
            if ruta == "/api/abrir":
                return app.abrir(d.get("ruta", ""), bool(d.get("carpeta")))
            if ruta == "/api/contexto":
                return app.actualizar_contexto()
            if ruta == "/api/mostrar":
                app.actualizar_contexto()
                if not app.clientes and app.mostrar_ventana:
                    app.mostrar_ventana()
                return {"ok": True}
            return {"ok": False, "error": "acción desconocida"}

    srv = ThreadingHTTPServer(("127.0.0.1", puerto), Manejador)
    srv.daemon_threads = True
    srv.token = token
    return srv


# ---------------------------------------------------------------------------------------------- la ventana
def buscar_navegador() -> str | None:
    """Edge viene con Windows 10 y 11; si no, Chrome. Ambos abren la página como una ventana de aplicación."""
    base = [
        os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
        os.environ.get("ProgramFiles", r"C:\Program Files"),
        os.environ.get("LOCALAPPDATA", ""),
    ]
    for raiz in base:
        for rel in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
            p = Path(raiz) / rel
            if raiz and p.is_file():
                return str(p)
    return None


def area_de_trabajo() -> tuple[int, int, int, int]:
    """(izquierda, arriba, derecha, abajo) del escritorio sin la barra de tareas, en píxeles lógicos."""
    try:
        import ctypes
        from ctypes import wintypes

        r = wintypes.RECT()
        ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)
        return r.left, r.top, r.right, r.bottom
    except Exception:  # noqa: BLE001
        return 0, 0, 1366, 728


def abrir_ventana(url: str):
    nav = buscar_navegador()
    if not nav:
        import webbrowser

        webbrowser.open(url)
        return
    izq, arriba, der, abajo = area_de_trabajo()
    ancho = 480
    alto = max(560, min(1000, abajo - arriba - 24))
    args = [
        nav,
        f"--app={url}",
        f"--user-data-dir={CARPETA / 'navegador'}",  # perfil propio: ventana aparte, sin mezclarse con el navegador del usuario
        "--no-first-run",
        "--no-default-browser-check",
        f"--window-size={ancho},{alto}",
        f"--window-position={max(izq, der - ancho - 12)},{arriba + 12}",
    ]
    subprocess.Popen(args, creationflags=getattr(subprocess, "DETACHED_PROCESS", 0), close_fds=True)


def _instancia_viva() -> dict | None:
    info = _leer_json(CARPETA / "ventana.json", None)
    if not info:
        return None
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{info['puerto']}/api/hola", headers={"X-Chaski": info["token"]})
        with urllib.request.urlopen(req, timeout=2) as r:
            json.loads(r.read().decode("utf-8"))
        return info
    except Exception:  # noqa: BLE001
        return None


def _avisar_instancia(info: dict):
    req = urllib.request.Request(
        f"http://127.0.0.1:{info['puerto']}/api/mostrar",
        data=b"{}",
        method="POST",
        headers={"X-Chaski": info["token"], "Content-Type": "application/json"},
    )
    urllib.request.urlopen(req, timeout=5).read()


def main(argv=None):
    a = argparse.ArgumentParser(description="Ventana de chat de Chaski GIS para ArcGIS")
    a.add_argument("--abrir", action="store_true", help="abre la ventana (o muestra la que ya está abierta)")
    a.add_argument("--sin-ventana", action="store_true")
    a.add_argument("--puerto", type=int, default=0)
    args = a.parse_args(argv)
    CARPETA.mkdir(parents=True, exist_ok=True)
    if sys.stdout is None or sys.stderr is None:  # pythonw: sin consola, los mensajes van a un registro
        registro = open(CARPETA / "ventana.log", "a", encoding="utf-8", buffering=1)  # noqa: SIM115
        sys.stdout = sys.stdout or registro
        sys.stderr = sys.stderr or registro
    viva = _instancia_viva()
    if viva:
        _avisar_instancia(viva)
        return 0
    app = App()
    srv = crear_servidor(app, args.puerto)
    puerto = srv.server_address[1]
    _escribir_json(CARPETA / "ventana.json", {"puerto": puerto, "token": srv.token, "pid": os.getpid()})
    url = f"http://127.0.0.1:{puerto}/?t={srv.token}"
    app.mostrar_ventana = lambda: abrir_ventana(url)
    print(f"Chaski GIS: chat de ArcGIS en {url.split('?')[0]}", flush=True)
    if args.abrir and not args.sin_ventana:
        app.mostrar_ventana()

    def vigilar():
        while True:
            time.sleep(20)
            sin_nadie = not app.clientes and not app.ocupado
            if sin_nadie and time.time() - app.ultimo_contacto > INACTIVO:
                srv.shutdown()
                return

    threading.Thread(target=vigilar, daemon=True).start()
    try:
        srv.serve_forever(poll_interval=0.5)
    finally:
        app.cerrar()
        info = _leer_json(CARPETA / "ventana.json", {})
        if info.get("pid") == os.getpid():
            try:
                (CARPETA / "ventana.json").unlink()
            except OSError:
                pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
