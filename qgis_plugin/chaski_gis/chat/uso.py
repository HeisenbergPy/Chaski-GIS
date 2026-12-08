# Chaski GIS by AndeanX. Copyright (C) 2026 Team AndeanX. GPLv2+.
"""Uso de tokens para el indicador del chat (solo informativo: nunca corta el trabajo).

Dos medidas distintas:
  contexto   cuánto ocupa la conversación en la memoria del modelo (la «ventana de contexto»). Se llena con cada
             pedido y se libera con un chat nuevo.
  plan       cuánto queda del límite de la cuenta: las ventanas de 5 horas y de la semana de Claude Code, o el
             límite por minuto que algunos proveedores informan en sus cabeceras (Groq, OpenAI, OpenRouter, Claude).

Los agentes mandan eventos «uso» con estas claves (todas opcionales):
  contexto, ventana, exacta, entrada, salida, modelo, planes, limites"""

from __future__ import annotations

import re
import time

# fragmento del nombre del modelo -> tokens de la ventana de contexto (lo más específico primero).
# Son valores publicados por cada proveedor; cuando el proveedor informa el suyo (Claude Code, Codex, la lista de
# modelos de OpenRouter o Groq) se usa ese y el indicador lo marca como exacto.
VENTANAS = (
    (r"claude-(opus|sonnet|haiku|fable)-5", 1_000_000),
    (r"claude", 200_000),
    (r"gemini-1\.5-pro", 2_097_152),
    (r"gemini", 1_048_576),
    (r"gpt-4\.1", 1_047_576),
    (r"gpt-4o", 128_000),
    (r"gpt-oss", 131_072),
    (r"gpt-5", 400_000),
    (r"gpt-6", 272_000),
    (r"\bo[134]\b|\bo[134]-", 200_000),
    (r"codestral", 256_000),
    (r"kimi", 262_144),
    (r"llama-4", 131_072),
    (r"llama|qwen|glm", 131_072),
    (r"deepseek|mistral|magistral|devstral", 128_000),
)
POR_DEFECTO = 128_000

# ventanas informadas por los propios proveedores durante esta sesión de QGIS
CONOCIDAS: dict[str, int] = {}

NOMBRES_PLAN = {
    "five_hour": "Plan · ventana de 5 horas",
    "seven_day": "Plan · semana",
    "seven_day_opus": "Plan · semana (Opus)",
    "seven_day_sonnet": "Plan · semana (Sonnet)",
}

DIAS = ("lun", "mar", "mié", "jue", "vie", "sáb", "dom")


def ventana(modelo: str) -> tuple[int, bool]:
    """(tokens, exacta) de la ventana de contexto de un modelo."""
    m = (modelo or "").lower().strip()
    if m in CONOCIDAS:
        return CONOCIDAS[m], True
    for patron, tokens in VENTANAS:
        if m and re.search(patron, m):
            return tokens, False
    return POR_DEFECTO, False


def registrar(modelo: str, tokens) -> None:
    try:
        tokens = int(tokens)
    except (TypeError, ValueError):
        return
    if modelo and tokens > 0:
        CONOCIDAS[modelo.lower().strip()] = tokens


def entrada(u: dict) -> int:
    """Tokens de entrada de una respuesta (formato OpenAI o Anthropic; lo leído de la caché también cuenta)."""
    u = u or {}
    base = u.get("prompt_tokens") or u.get("input_tokens") or 0
    return int(base + (u.get("cache_read_input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0))


def salida(u: dict) -> int:
    u = u or {}
    return int(u.get("completion_tokens") or u.get("output_tokens") or 0)


# ------------------------------------------------------------------------------------- límites de proveedores
def _entero(v):
    try:
        return int(float(str(v).strip()))
    except (TypeError, ValueError):
        return None


def limites_de_cabeceras(cab) -> dict:
    """Lee los límites de uso que informan las cabeceras HTTP (OpenAI, Groq, OpenRouter, Anthropic).
    Devuelve {'solicitudes': {'restan', 'total', 'reinicio'}, 'tokens': {...}} con lo que haya."""
    if cab is None:
        return {}
    salida_ = {}
    familias = {
        "solicitudes": (
            ("x-ratelimit-remaining-requests", "x-ratelimit-limit-requests", "x-ratelimit-reset-requests"),
            ("anthropic-ratelimit-requests-remaining", "anthropic-ratelimit-requests-limit", "anthropic-ratelimit-requests-reset"),
            ("x-ratelimit-remaining", "x-ratelimit-limit", "x-ratelimit-reset"),
        ),
        "tokens": (
            ("x-ratelimit-remaining-tokens", "x-ratelimit-limit-tokens", "x-ratelimit-reset-tokens"),
            ("anthropic-ratelimit-tokens-remaining", "anthropic-ratelimit-tokens-limit", "anthropic-ratelimit-tokens-reset"),
        ),
    }
    for nombre, opciones in familias.items():
        for restan, total, reinicio in opciones:
            r, t = _entero(cab.get(restan)), _entero(cab.get(total))
            if r is not None and t:
                salida_[nombre] = {"restan": max(0, r), "total": t, "reinicio": str(cab.get(reinicio) or "")}
                break
    return salida_


def planes_claude_code(info: dict) -> dict:
    """rate_limit_event de Claude Code -> {clave: {'usado': 0..1, 'reinicio': epoch, 'estado'}}."""
    info = info or {}
    ventanas = info.get("unifiedWindows") or {}
    planes = {}
    for clave, v in ventanas.items():
        if isinstance(v, dict) and v.get("utilization") is not None:
            planes[clave] = {"usado": float(v["utilization"]), "reinicio": v.get("resetsAt"), "estado": v.get("status", "")}
    if not planes and info.get("utilization") is not None:
        planes[info.get("rateLimitType") or "plan"] = {
            "usado": float(info["utilization"]),
            "reinicio": info.get("resetsAt"),
            "estado": info.get("status", ""),
        }
    return planes


# ---------------------------------------------------------------------------------------------- el medidor
class Medidor:
    """Junta los eventos «uso» de una conversación."""

    def __init__(self):
        self.planes: dict = {}
        self.limites: dict = {}
        self.reiniciar()

    def reiniciar(self, todo: bool = False):
        """Chat nuevo: la memoria se libera. El plan es de la cuenta, así que se conserva salvo con todo=True."""
        self.contexto = 0
        self.ventana = 0
        self.exacta = False
        self.entrada = 0
        self.salida = 0
        self.modelo = ""
        if todo:
            self.planes = {}
            self.limites = {}

    def sumar(self, d: dict):
        d = d or {}
        if d.get("modelo"):
            self.modelo = d["modelo"]
        if d.get("ventana"):
            self.ventana = int(d["ventana"])
            self.exacta = bool(d.get("exacta"))
        if d.get("contexto") is not None:
            self.contexto = int(d["contexto"])
        self.entrada += int(d.get("entrada") or 0)
        self.salida += int(d.get("salida") or 0)
        if d.get("planes"):
            self.planes.update(d["planes"])
        if d.get("limites"):
            self.limites = dict(d["limites"])

    # ------------------------------------------------------------------------------------------ lecturas
    def fraccion_contexto(self) -> float | None:
        if not self.ventana or not self.contexto:
            return None
        return min(1.0, self.contexto / self.ventana)

    def fraccion_plan(self) -> float | None:
        """Lo más gastado entre las ventanas del plan y los límites del proveedor (0 = nada, 1 = agotado)."""
        usados = [min(1.0, max(0.0, p["usado"])) for p in self.planes.values()]
        usados += [1 - v["restan"] / v["total"] for v in self.limites.values() if v.get("total")]
        return max(usados) if usados else None

    def libre(self) -> float | None:
        """Lo que queda de lo más limitante (contexto o plan)."""
        f = [x for x in (self.fraccion_contexto(), self.fraccion_plan()) if x is not None]
        return 1 - max(f) if f else None

    def hay_datos(self) -> bool:
        return bool(self.contexto or self.entrada or self.planes or self.limites)


# ------------------------------------------------------------------------------------------------ formato
def abreviar(n) -> str:
    """75 600 -> '76 k'; 1 000 000 -> '1 M'; 1 048 576 -> '1 M'; 2 500 000 -> '2,5 M'."""
    n = int(n or 0)
    if n >= 1_000_000:
        v = n / 1_000_000
        return (f"{v:.1f}".rstrip("0").rstrip(".") if v < 10 else f"{v:.0f}").replace(".", ",") + " M"
    if n >= 1_000:
        v = n / 1_000
        return (f"{v:.1f}".rstrip("0").rstrip(".") if v < 10 else f"{v:.0f}").replace(".", ",") + " k"
    return str(n)


def porcentaje(f: float) -> str:
    p = 100 * f
    return f"{p:.0f} %" if p >= 1 or p == 0 else "<1 %"


def cuando(epoch, ahora: float | None = None) -> str:
    """Hora local de un reinicio: 'hoy 14:30', 'mañana 09:00' o 'vie 10:00'."""
    try:
        epoch = float(epoch)
    except (TypeError, ValueError):
        return ""
    ahora = time.time() if ahora is None else ahora
    a, b = time.localtime(ahora), time.localtime(epoch)
    hora = time.strftime("%H:%M", b)
    medianoche = [time.mktime((x.tm_year, x.tm_mon, x.tm_mday, 0, 0, 0, 0, 0, -1)) for x in (a, b)]
    dias = (medianoche[1] - medianoche[0]) / 86400
    if round(dias) == 0:
        return f"hoy {hora}"
    if round(dias) == 1:
        return f"mañana {hora}"
    return f"{DIAS[b.tm_wday]} {b.tm_mday:02d} {hora}"


def _reinicio_texto(valor, ahora: float | None = None) -> str:
    """Reinicio de un límite de proveedor: '6m0s' (OpenAI, Groq), fecha ISO (Anthropic) o milisegundos (OpenRouter)."""
    v = str(valor or "").strip()
    if not v:
        return ""
    if re.fullmatch(r"[\d.]+(ms|s|m|h)([\d.]+(ms|s|m|h))*", v):
        return f"en {v}"
    if v.isdigit():
        n = int(v)
        return cuando(n / 1000 if n > 10**11 else n, ahora)
    try:
        from datetime import datetime

        return cuando(datetime.fromisoformat(v.replace("Z", "+00:00")).timestamp(), ahora)
    except ValueError:
        return ""


def filas(m: Medidor, ahora: float | None = None) -> list[dict]:
    """Lo que muestra la tarjeta del indicador: [{'titulo', 'detalle', 'fraccion', 'tipo'}] (fraccion = parte usada)."""
    salida_ = []
    fc = m.fraccion_contexto()
    if fc is not None:
        detalle = f"{abreviar(m.contexto)} de {abreviar(m.ventana)} · queda {porcentaje(1 - fc)}" + ("" if m.exacta else " (aprox.)")
        salida_.append({"titulo": "Memoria del chat", "detalle": detalle, "fraccion": fc, "tipo": "contexto"})
    for clave, p in sorted(m.planes.items(), key=lambda kv: (kv[0] != "five_hour", kv[0])):
        r = cuando(p.get("reinicio"), ahora)
        salida_.append(
            {
                "titulo": NOMBRES_PLAN.get(clave, "Plan · " + clave.replace("_", " ")),
                "detalle": f"usado {porcentaje(p['usado'])}" + (f" · se renueva {r}" if r else ""),
                "fraccion": min(1.0, max(0.0, p["usado"])),
                "tipo": "plan",
            }
        )
    for clave, v in m.limites.items():
        r = _reinicio_texto(v.get("reinicio"), ahora)
        salida_.append(
            {
                "titulo": "Proveedor · " + ("solicitudes" if clave == "solicitudes" else "tokens"),
                "detalle": f"quedan {abreviar(v['restan'])} de {abreviar(v['total'])}" + (f" · se renueva {r}" if r else ""),
                "fraccion": 1 - v["restan"] / v["total"],
                "tipo": "plan",
            }
        )
    return salida_


def pie(m: Medidor) -> str:
    total = m.entrada + m.salida
    partes = []
    if total:
        partes.append(f"Este chat: {abreviar(total)} tokens (entrada {abreviar(m.entrada)} · salida {abreviar(m.salida)})")
    if m.modelo:
        partes.append(f"Modelo: {m.modelo}")
    return "\n".join(partes)
