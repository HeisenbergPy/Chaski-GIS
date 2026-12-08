# Chaski GIS by AndeanX. Copyright (C) 2026 Team AndeanX. GPLv2+.
"""Modelos de IA por API, sin bibliotecas externas (urllib).

Casi todos hablan el formato de OpenAI (chat/completions con tools): Gemini (por su capa compatible), Groq,
OpenRouter, GitHub Models, Mistral, DeepSeek, Ollama, LM Studio y OpenAI. Claude usa su propia API (Messages).

La conversación se guarda en un formato neutro (el de OpenAI) y cada adaptador la traduce. Los modelos y sus nombres
cambian seguido: la lista se pide al proveedor (listar_modelos) y los valores de aquí son solo sugerencias."""

from __future__ import annotations

import json
import os
import ssl
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from . import VERSION
from . import uso as U

AGENTE_HTTP = f"ChaskiGIS/{VERSION} (QGIS; by AndeanX)"


@dataclass
class Proveedor:
    id: str
    nombre: str
    tipo: str  # "openai" o "anthropic"
    base: str
    gratis: str  # "si", "local" o "no"
    nota: str
    url_clave: str = ""
    variable: str = ""  # variable de entorno con la clave
    modelos: list[str] = field(default_factory=list)
    requiere_clave: bool = True
    editable_base: bool = False


PROVEEDORES = {
    p.id: p
    for p in (
        Proveedor(
            "gemini",
            "Google Gemini",
            "openai",
            "https://generativelanguage.googleapis.com/v1beta/openai/",
            "si",
            "Clave gratis en Google AI Studio (con límite diario). Buena opción para empezar.",
            "https://aistudio.google.com/apikey",
            "GEMINI_API_KEY",
            ["gemini-3.5-flash-lite", "gemini-flash-latest", "gemini-flash-lite-latest", "gemini-3.5-flash"],
        ),
        Proveedor(
            "groq",
            "Groq",
            "openai",
            "https://api.groq.com/openai/v1/",
            "si",
            "Clave gratis y muy rápido; el plan gratis permite pocos tokens por minuto (usa el modo ligero).",
            "https://console.groq.com/keys",
            "GROQ_API_KEY",
            ["openai/gpt-oss-120b", "llama-3.3-70b-versatile", "qwen/qwen3-32b"],
        ),
        Proveedor(
            "openrouter",
            "OpenRouter",
            "openai",
            "https://openrouter.ai/api/v1/",
            "si",
            "Una clave para cientos de modelos; los que terminan en ':free' son gratis (con límites).",
            "https://openrouter.ai/keys",
            "OPENROUTER_API_KEY",
            ["openai/gpt-oss-120b:free", "deepseek/deepseek-chat-v3.1:free", "qwen/qwen3-coder:free"],
        ),
        Proveedor(
            "github",
            "GitHub Models",
            "openai",
            "https://models.github.ai/inference/",
            "si",
            "Gratis con tu cuenta de GitHub: crea un token con el permiso 'models'.",
            "https://github.com/settings/personal-access-tokens/new",
            "GITHUB_TOKEN",
            ["openai/gpt-4.1-mini", "openai/gpt-4.1", "openai/gpt-4o-mini"],
        ),
        Proveedor(
            "mistral",
            "Mistral",
            "openai",
            "https://api.mistral.ai/v1/",
            "si",
            "Plan gratuito 'Experiment' con clave (pide verificar el teléfono).",
            "https://console.mistral.ai/api-keys",
            "MISTRAL_API_KEY",
            ["mistral-medium-latest", "mistral-small-latest", "mistral-large-latest"],
        ),
        Proveedor(
            "ollama",
            "Ollama (en tu PC)",
            "openai",
            "http://localhost:11434/v1/",
            "local",
            "Gratis y sin internet: corre el modelo en tu computadora (necesita una buena PC). Usa modelos con "
            "herramientas, por ejemplo qwen3 o llama3.1.",
            "https://ollama.com/download",
            "",
            ["qwen3:8b", "llama3.1:8b", "mistral-small3.2"],
            requiere_clave=False,
            editable_base=True,
        ),
        Proveedor(
            "lmstudio",
            "LM Studio (en tu PC)",
            "openai",
            "http://localhost:1234/v1/",
            "local",
            "Gratis y sin internet, con interfaz para bajar modelos. Activa el servidor local de LM Studio.",
            "https://lmstudio.ai",
            "",
            [],
            requiere_clave=False,
            editable_base=True,
        ),
        Proveedor(
            "openai",
            "OpenAI (ChatGPT por API)",
            "openai",
            "https://api.openai.com/v1/",
            "no",
            "De pago por uso. La suscripción de ChatGPT (gratis o Plus) no incluye la API; para usar tu cuenta de "
            "ChatGPT elige el agente Codex.",
            "https://platform.openai.com/api-keys",
            "OPENAI_API_KEY",
            ["gpt-5-mini", "gpt-5", "gpt-4.1-mini"],
        ),
        Proveedor(
            "anthropic",
            "Claude (API de Anthropic)",
            "anthropic",
            "https://api.anthropic.com/v1/",
            "no",
            "De pago por uso. La suscripción de Claude (Pro o Max) se usa con el agente Claude Code.",
            "https://platform.claude.com/settings/keys",
            "ANTHROPIC_API_KEY",
            ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"],
        ),
        Proveedor(
            "deepseek",
            "DeepSeek",
            "openai",
            "https://api.deepseek.com/v1/",
            "no",
            "De pago, muy barato.",
            "https://platform.deepseek.com/api_keys",
            "DEEPSEEK_API_KEY",
            ["deepseek-chat"],
        ),
        Proveedor(
            "personalizado",
            "Otro (compatible con OpenAI)",
            "openai",
            "http://localhost:8000/v1/",
            "local",
            "Cualquier servicio compatible con la API de OpenAI (vLLM, llama.cpp, Azure, etc.). Escribe su dirección.",
            "",
            "",
            [],
            requiere_clave=False,
            editable_base=True,
        ),
    )
}


class ErrorProveedor(RuntimeError):
    def __init__(self, mensaje: str, codigo: int = 0, detalle: str = ""):
        super().__init__(mensaje)
        self.codigo = codigo
        self.detalle = detalle


# --------------------------------------------------------------------------------------------------- HTTP
def _contexto_ssl():
    ctx = ssl.create_default_context()
    try:  # en Windows se usan además los certificados del sistema (redes con proxy corporativo)
        ctx.load_default_certs()
    except Exception:  # noqa: BLE001
        pass
    return ctx


def _http(metodo, url, cabeceras, cuerpo=None, timeout=180):
    datos = json.dumps(cuerpo).encode("utf-8") if cuerpo is not None else None
    req = urllib.request.Request(url, data=datos, method=metodo)
    req.add_header("User-Agent", AGENTE_HTTP)
    if datos is not None:
        req.add_header("Content-Type", "application/json")
    for k, v in cabeceras.items():
        req.add_header(k, v)
    ctx = _contexto_ssl() if url.startswith("https") else None
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
        datos = json.loads(r.read().decode("utf-8") or "{}")
        limites = U.limites_de_cabeceras(r.headers)
    if limites and isinstance(datos, dict):
        datos["_limites"] = limites  # límites de uso que informa el proveedor (para el indicador del chat)
    return datos


def _mensaje_error(prov: Proveedor, codigo: int, cuerpo: str, modelo: str) -> str:
    try:
        d = json.loads(cuerpo)
        e = d.get("error", d)
        texto = e.get("message") if isinstance(e, dict) else str(e)
        if isinstance(d, list) and d:
            texto = d[0].get("error", {}).get("message", cuerpo)
    except (ValueError, AttributeError):
        texto = cuerpo[:300]
    texto = (texto or "").strip()
    if codigo in (401, 403):
        return f"{prov.nombre} rechazó la clave ({codigo}). Revisa que esté bien copiada en Ajustes. {texto}"
    if codigo == 404:
        return f"{prov.nombre} no encuentra el modelo '{modelo}'. Actualiza la lista de modelos. {texto}"
    if codigo == 429:
        return f"{prov.nombre}: se acabó el límite gratis por ahora (429). Espera un poco o elige otro modelo. {texto}"
    if codigo == 413 or "too large" in texto.lower() or "context" in texto.lower() and "length" in texto.lower():
        return f"La conversación es muy larga para este modelo ({codigo}). Empieza un chat nuevo o usa el modo ligero. {texto}"
    if "tool" in texto.lower() and ("support" in texto.lower() or "not available" in texto.lower()):
        return f"El modelo '{modelo}' no puede usar herramientas. Elige otro modelo. {texto}"
    return f"{prov.nombre} respondió con error {codigo}: {texto}"


def solicitar(prov, metodo, url, cabeceras, cuerpo=None, modelo="", timeout=180, avisar=None, cancelado=None, intentos=4):
    """Pide algo con reintentos en límites (429) y saturación (5xx/529), respetando Retry-After."""
    for intento in range(intentos):
        try:
            return _http(metodo, url, cabeceras, cuerpo, timeout)
        except urllib.error.HTTPError as e:
            cuerpo_err = e.read().decode("utf-8", errors="replace")
            reintentar = e.code in (429, 500, 502, 503, 504, 529) and intento < intentos - 1
            if not reintentar:
                raise ErrorProveedor(_mensaje_error(prov, e.code, cuerpo_err, modelo), e.code, cuerpo_err) from None
            try:
                espera = float(e.headers.get("retry-after") or 0)
            except ValueError:
                espera = 0
            espera = min(max(espera, 2 * 2**intento), 45)
            if avisar:
                motivo = "límite de uso" if e.code == 429 else "servicio saturado"
                avisar(f"{prov.nombre}: {motivo}; reintento en {espera:.0f} s…")
            fin = time.monotonic() + espera
            while time.monotonic() < fin:
                if cancelado and cancelado():
                    raise ErrorProveedor("Cancelado") from None
                time.sleep(0.2)
        except urllib.error.URLError as e:
            if prov.requiere_clave is False and "localhost" in url:
                raise ErrorProveedor(f"No hay nada escuchando en {prov.base}: abre {prov.nombre} primero.") from None
            if intento == intentos - 1:
                raise ErrorProveedor(f"Sin conexión con {prov.nombre}: {e.reason}") from None
            time.sleep(2)
        except TimeoutError:
            if intento == intentos - 1:
                raise ErrorProveedor(f"{prov.nombre} tardó demasiado en responder") from None
    raise ErrorProveedor(f"{prov.nombre} no respondió")


def _base(prov: Proveedor, base: str | None) -> str:
    b = (base or prov.base).strip()
    return b if b.endswith("/") else b + "/"


def clave_de(prov: Proveedor, guardada: str | None) -> str:
    return (guardada or "").strip() or (os.environ.get(prov.variable, "") if prov.variable else "")


def _cabeceras(prov: Proveedor, clave: str) -> dict:
    if prov.tipo == "anthropic":
        return {"x-api-key": clave, "anthropic-version": "2026-10-21"}
    c = {"Authorization": f"Bearer {clave}"} if clave else {}
    if prov.id == "openrouter":
        c.update({"HTTP-Referer": "https://github.com/HeisenbergPy/Chaski-GIS", "X-Title": "Chaski GIS"})
    return c


# ------------------------------------------------------------------------------------------ lista de modelos
_FUERA = (
    "embed",
    "tts",
    "whisper",
    "audio",
    "realtime",
    "transcribe",
    "image",
    "imagen",
    "veo",
    "dall",
    "moderation",
    "guard",
    "aqa",
    "search",
    "learnlm",
    "gemma-3n",
    "live",
    "computer-use",
    "codex-mini",
)


def listar_modelos(prov: Proveedor, clave: str = "", base: str | None = None, timeout: float = 20) -> list[str]:
    """Modelos que sirven para chatear con herramientas (los gratis primero en OpenRouter)."""
    b = _base(prov, base)
    if prov.id == "github":
        datos = _http("GET", "https://models.github.ai/catalog/models", _cabeceras(prov, clave), timeout=timeout)
        return [m["id"] for m in datos if "tool-calling" in (m.get("capabilities") or [])]
    datos = _http("GET", b + "models", _cabeceras(prov, clave), timeout=timeout)
    filas = datos.get("data", datos if isinstance(datos, list) else [])
    for m in filas:  # ventana de contexto que informa el proveedor (OpenRouter, Groq, Mistral...)
        if isinstance(m, dict):
            v = m.get("context_length") or m.get("context_window") or m.get("max_context_length")
            if v:
                U.registrar(str(m.get("id", "")).removeprefix("models/"), v)
    if prov.id == "openrouter":
        con_tools = [m for m in filas if "tools" in (m.get("supported_parameters") or [])]
        gratis = [m["id"] for m in con_tools if m["id"].endswith(":free")]
        return gratis + sorted(m["id"] for m in con_tools if not m["id"].endswith(":free"))
    ids = []
    for m in filas:
        i = str(m.get("id", "")).removeprefix("models/")
        if not i or any(x in i.lower() for x in _FUERA):
            continue
        if prov.id == "mistral" and not (m.get("capabilities") or {}).get("function_calling", True):
            continue
        if prov.id == "openai" and not i.startswith(("gpt-", "o3", "o4", "o1")):
            continue
        if prov.id == "gemini" and "gemini" not in i:
            continue
        ids.append(i)
    return sorted(set(ids), key=lambda x: (x not in prov.modelos, prov.modelos.index(x) if x in prov.modelos else 0, x))


# --------------------------------------------------------------------------------------------- traducciones
def _a_openai(mensajes: list[dict], sistema: str, vision: bool) -> list[dict]:
    salida = [{"role": "system", "content": sistema}] if sistema else []
    imagenes_pendientes = []

    def soltar():
        if imagenes_pendientes and vision:
            partes = [{"type": "text", "text": "Imágenes devueltas por las herramientas:"}]
            partes += [{"type": "image_url", "image_url": {"url": f"data:{i['mime']};base64,{i['data']}"}} for i in imagenes_pendientes]
            salida.append({"role": "user", "content": partes})
        imagenes_pendientes.clear()

    for m in mensajes:
        if m["role"] != "tool":
            soltar()
        if m["role"] == "user":
            if m.get("imagenes") and vision:
                partes = [{"type": "text", "text": m["content"]}]
                partes += [{"type": "image_url", "image_url": {"url": f"data:{i['mime']};base64,{i['data']}"}} for i in m["imagenes"]]
                salida.append({"role": "user", "content": partes})
            else:
                salida.append({"role": "user", "content": m["content"]})
        elif m["role"] == "assistant":
            a = {"role": "assistant", "content": m.get("content") or ""}
            if m.get("tool_calls"):
                a["tool_calls"] = m["tool_calls"]
                if not a["content"]:
                    a["content"] = None
            salida.append(a)
        elif m["role"] == "tool":
            salida.append({"role": "tool", "tool_call_id": m["tool_call_id"], "content": m["content"]})
            imagenes_pendientes.extend(m.get("imagenes") or [])
    soltar()
    return salida


def _a_anthropic(mensajes: list[dict], vision: bool) -> list[dict]:
    salida: list[dict] = []

    def agregar(rol, bloques):
        if salida and salida[-1]["role"] == rol:
            salida[-1]["content"].extend(bloques)
        else:
            salida.append({"role": rol, "content": list(bloques)})

    def img(i):
        return {"type": "image", "source": {"type": "base64", "media_type": i["mime"], "data": i["data"]}}

    for m in mensajes:
        if m["role"] == "user":
            bloques = [{"type": "text", "text": m["content"] or "."}]
            if vision:
                bloques += [img(i) for i in m.get("imagenes") or []]
            agregar("user", bloques)
        elif m["role"] == "assistant":
            if m.get("crudo_anthropic"):
                agregar("assistant", m["crudo_anthropic"])
                continue
            bloques = [{"type": "text", "text": m["content"]}] if m.get("content") else []
            for tc in m.get("tool_calls") or []:
                try:
                    entrada = json.loads(tc["function"].get("arguments") or "{}")
                except ValueError:
                    entrada = {}
                bloques.append({"type": "tool_use", "id": tc["id"], "name": tc["function"]["name"], "input": entrada})
            agregar("assistant", bloques or [{"type": "text", "text": "."}])
        elif m["role"] == "tool":
            contenido = [{"type": "text", "text": m["content"]}]
            if vision:
                contenido += [img(i) for i in m.get("imagenes") or []]
            bloque = {"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": contenido}
            if m.get("error"):
                bloque["is_error"] = True
            agregar("user", [bloque])
    return salida


# ---------------------------------------------------------------------------------------------- completar
FALLBACK_CLAUDE = {"claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-fable-5-1", "claude-opus-5"}


def completar(
    prov: Proveedor,
    clave: str,
    modelo: str,
    sistema: str,
    mensajes: list[dict],
    herramientas: list[dict],
    base: str | None = None,
    vision: bool = True,
    avisar=None,
    cancelado=None,
    timeout: float = 300,
) -> dict:
    """Una vuelta del modelo. Devuelve un mensaje neutro de asistente:
    {'role': 'assistant', 'content': str, 'tool_calls': [...], 'fin': str, 'uso': {...}}."""
    if prov.requiere_clave and not clave:
        raise ErrorProveedor(f"Falta la clave de {prov.nombre}. Ponla en Ajustes ({prov.url_clave}).")
    b = _base(prov, base)
    if prov.tipo == "anthropic":
        return _completar_anthropic(prov, clave, modelo, sistema, mensajes, herramientas, b, vision, avisar, cancelado, timeout)
    cuerpo = {"model": modelo, "messages": _a_openai(mensajes, sistema, vision)}
    if herramientas:
        cuerpo["tools"] = [
            {
                "type": "function",
                "function": {
                    "name": h["name"],
                    "description": h["description"],
                    **({"parameters": h["parameters"]} if h["parameters"].get("properties") else {}),
                },
            }
            for h in herramientas
        ]
        cuerpo["tool_choice"] = "auto"
    r = solicitar(prov, "POST", b + "chat/completions", _cabeceras(prov, clave), cuerpo, modelo, timeout, avisar, cancelado)
    if not r.get("choices"):
        raise ErrorProveedor(f"{prov.nombre} no devolvió respuesta: {json.dumps(r)[:300]}")
    eleccion = r["choices"][0]
    msg = eleccion.get("message") or {}
    llamadas = []
    for i, tc in enumerate(msg.get("tool_calls") or []):
        tc = {k: v for k, v in tc.items() if v is not None}
        tc.setdefault("id", f"llamada_{int(time.time() * 1000)}_{i}")
        tc.setdefault("type", "function")
        fn = tc.get("function") or {}
        if isinstance(fn.get("arguments"), dict):  # algunos servidores locales mandan un objeto
            fn["arguments"] = json.dumps(fn["arguments"], ensure_ascii=False)
        tc["function"] = {**fn, "arguments": fn.get("arguments") or "{}"}
        llamadas.append(tc)
    texto = msg.get("content") or ""
    if isinstance(texto, list):
        texto = "".join(p.get("text", "") for p in texto if isinstance(p, dict))
    return {
        "role": "assistant",
        "content": texto,
        "tool_calls": llamadas,
        "fin": eleccion.get("finish_reason", ""),
        "uso": r.get("usage", {}),
        "limites": r.get("_limites", {}),
    }


def _completar_anthropic(prov, clave, modelo, sistema, mensajes, herramientas, b, vision, avisar, cancelado, timeout):
    # Caché de instrucciones: herramientas + sistema llevan una marca fija y la conversación una automática que avanza
    # sola. En cada vuelta del agente se relee lo ya enviado a ~1/10 del precio en vez de pagarlo entero.
    cuerpo = {
        "model": modelo,
        "max_tokens": 16000,
        "system": [{"type": "text", "text": sistema, "cache_control": {"type": "ephemeral"}}],
        "messages": _a_anthropic(mensajes, vision),
        "cache_control": {"type": "ephemeral"},
    }
    if herramientas:
        cuerpo["tools"] = [{"name": h["name"], "description": h["description"], "input_schema": h["parameters"]} for h in herramientas]
    cab = _cabeceras(prov, clave)
    if modelo in FALLBACK_CLAUDE:  # si el modelo declina por seguridad, la API pasa sola a uno de respaldo
        cab["anthropic-beta"] = "server-side-fallback-2026-07-01"
        cuerpo["fallbacks"] = "default"
    r = solicitar(prov, "POST", b + "messages", cab, cuerpo, modelo, timeout, avisar, cancelado)
    texto, llamadas = [], []
    for bl in r.get("content") or []:
        if bl.get("type") == "text":
            texto.append(bl.get("text", ""))
        elif bl.get("type") == "tool_use":
            llamadas.append(
                {
                    "id": bl["id"],
                    "type": "function",
                    "function": {"name": bl["name"], "arguments": json.dumps(bl.get("input") or {}, ensure_ascii=False)},
                }
            )
    fin = r.get("stop_reason", "")
    if fin == "refusal":
        texto.append("\n(El modelo declinó este pedido por sus reglas de seguridad.)")
    return {
        "role": "assistant",
        "content": "\n".join(t for t in texto if t),
        "tool_calls": llamadas,
        "crudo_anthropic": r.get("content") or [],
        "fin": fin,
        "uso": r.get("usage", {}),
        "limites": r.get("_limites", {}),
    }
