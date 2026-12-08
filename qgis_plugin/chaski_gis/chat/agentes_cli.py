# Chaski GIS by AndeanX. Copyright (C) 2026 Team AndeanX. GPLv2+.
"""Agentes de terminal como motor del chat: Claude Code, Codex (OpenAI) y Gemini CLI (Google).

Cada mensaje lanza el agente en modo no interactivo con el servidor Chaski GIS conectado y solo con sus
herramientas (sin consola ni edición de archivos del agente), y se lee su salida JSON línea por línea. La sesión se
retoma en el mensaje siguiente para que recuerde la conversación.

El pedido del usuario siempre va por la entrada estándar, nunca como argumento: en Windows los agentes de npm son
archivos .cmd y cmd.exe interpretaría caracteres como & o | dentro del texto."""

from __future__ import annotations

import json
import subprocess
import threading
import time

from . import uso as U
from .agente import REGLAS as _REGLAS
from .entorno import AGENTES_CLI, CARPETA, SIN_VENTANA, entorno_limpio

# los agentes de terminal ya tienen todas las herramientas: sin la línea de activar grupos
REGLAS = "\n".join(x for x in _REGLAS.splitlines() if "chaski_activar_herramientas" not in x)

NOMBRE_MCP = "chaski-gis"


class ErrorAgente(RuntimeError):
    pass


class AgenteCLI:
    def __init__(self, tipo: str, ejecutable: str, servidor: dict, eventos, modelo: str = "", reglas: str | None = None, carpeta=None):
        if tipo not in AGENTES_CLI:
            raise ErrorAgente(f"Agente desconocido: {tipo}")
        self.tipo, self.exe, self.servidor, self.eventos, self.modelo = tipo, ejecutable, servidor, eventos, modelo
        # los agentes de terminal ya tienen todas las herramientas: sin la línea de activar grupos
        self.reglas = "\n".join(x for x in (reglas or REGLAS).splitlines() if "chaski_activar_herramientas" not in x)
        self.sesion: str | None = None
        self.proc: subprocess.Popen | None = None
        self._cancelado = False
        self.ocupado = False
        self.carpeta = (carpeta or CARPETA / "agentes") / tipo
        self.carpeta.mkdir(parents=True, exist_ok=True)

    # ----------------------------------------------------------------------------------------------- público
    def cancelar(self):
        self._cancelado = True
        p = self.proc
        if p and p.poll() is None:
            try:
                p.terminate()
            except OSError:
                pass

    def reiniciar(self):
        self.sesion = None

    def enviar(self, texto: str, imagenes=None):
        self._cancelado = False
        self._errores: set[str] = set()
        self._turno = {"input_tokens": 0, "output_tokens": 0}
        self.ocupado = True
        try:
            nombre = AGENTES_CLI[self.tipo]["nombre"]
            self._ev("estado", texto=f"{nombre} trabajando…")
            args = getattr(self, f"_args_{self.tipo}")()
            self._correr(args, texto)
        except ErrorAgente as e:
            self._ev("error", texto=str(e))
        except Exception as e:  # noqa: BLE001
            self._ev("error", texto=f"{type(e).__name__}: {e}")
        finally:
            self.ocupado = False
            self._ev("fin", uso=self._turno)

    # --------------------------------------------------------------------------------------------- comandos
    def _servidor_json(self) -> dict:
        c = self.servidor["comando"]
        return {"command": c[0], "args": c[1:], "env": self.servidor.get("env") or {}}

    def _args_claude_code(self) -> list[str]:
        conf = self.carpeta / "mcp.json"
        conf.write_text(json.dumps({"mcpServers": {NOMBRE_MCP: self._servidor_json()}}, ensure_ascii=False), encoding="utf-8")
        a = [
            self.exe,
            "-p",
            "--output-format",
            "stream-json",
            "--verbose",
            "--mcp-config",
            str(conf),
            "--strict-mcp-config",
            "--allowedTools",
            f"mcp__{NOMBRE_MCP}",
            "--tools",
            "",
            "--append-system-prompt",
            self.reglas,
        ]
        if self.modelo:
            a += ["--model", self.modelo]
        if self.sesion:
            a += ["--resume", self.sesion]
        return a

    def _args_codex(self) -> list[str]:
        s = self._servidor_json()
        env = "{" + ", ".join(f"{k} = {json.dumps(v)}" for k, v in s["env"].items()) + "}"
        a = [self.exe, "exec"] + (["resume", self.sesion] if self.sesion else [])
        ajustes = {
            f"mcp_servers.{NOMBRE_MCP}.command": json.dumps(s["command"]),
            f"mcp_servers.{NOMBRE_MCP}.args": json.dumps(s["args"]),
            f"mcp_servers.{NOMBRE_MCP}.env": env,
            f"mcp_servers.{NOMBRE_MCP}.startup_timeout_sec": "600",
            f"mcp_servers.{NOMBRE_MCP}.tool_timeout_sec": "1800",
            "sandbox_mode": '"read-only"',  # el agente no ejecuta comandos que cambien la PC: trabaja con Chaski GIS
            "approval_policy": '"never"',
            "developer_instructions": json.dumps(self.reglas, ensure_ascii=False),
        }
        a += ["--json", "--skip-git-repo-check"]
        for k, v in ajustes.items():
            a += ["-c", f"{k}={v}"]
        if self.modelo:
            a += ["-m", self.modelo]
        return a + ["-"]

    def _args_gemini_cli(self) -> list[str]:
        ajustes = self.carpeta / ".gemini"
        ajustes.mkdir(exist_ok=True)
        conf = {
            "mcpServers": {NOMBRE_MCP: {**self._servidor_json(), "trust": True, "timeout": 1800000}},
            # solo las herramientas de Chaski GIS: sin consola ni escritura de archivos del propio agente
            "tools": {"exclude": ["run_shell_command", "write_file", "replace"]},
            "excludeTools": ["run_shell_command", "write_file", "replace"],
        }
        (ajustes / "settings.json").write_text(json.dumps(conf, ensure_ascii=False, indent=2), encoding="utf-8")
        (self.carpeta / "GEMINI.md").write_text(self.reglas, encoding="utf-8")
        a = [self.exe, "--output-format", "stream-json", "--allowed-mcp-server-names", NOMBRE_MCP]
        if self.modelo:
            a += ["-m", self.modelo]
        if self.sesion:
            a += ["--resume", "latest"]
        return a

    # ------------------------------------------------------------------------------------------------ correr
    def _correr(self, args: list[str], texto: str):
        try:
            self.proc = subprocess.Popen(
                args,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=str(self.carpeta),
                env=entorno_limpio(),
                creationflags=SIN_VENTANA,
            )
        except OSError as e:
            raise ErrorAgente(f"No pude abrir {self.exe}: {e}") from e
        errores: list[str] = []
        threading.Thread(target=lambda: errores.extend(x.decode("utf-8", "replace") for x in self.proc.stderr), daemon=True).start()
        try:
            self.proc.stdin.write(texto.encode("utf-8"))
            self.proc.stdin.close()
        except OSError:
            pass
        lector = getattr(self, f"_leer_{self.tipo}")
        hubo_texto = False
        for linea in iter(self.proc.stdout.readline, b""):
            try:
                d = json.loads(linea.decode("utf-8", "replace"))
            except ValueError:
                continue
            if isinstance(d, dict):
                hubo_texto |= bool(lector(d))
        codigo = self.proc.wait()
        time.sleep(0.1)
        if self._cancelado:
            self._ev("estado", texto="Detenido")
        elif codigo != 0 and not hubo_texto and not self._errores:
            detalle = "".join(errores)[-800:].strip()
            raise ErrorAgente(f"{AGENTES_CLI[self.tipo]['nombre']} terminó con error ({codigo}). {detalle}")

    def _ev(self, tipo, **datos):
        try:
            self.eventos(tipo, datos)
        except Exception:  # noqa: BLE001
            pass

    def _uso(self, entrada: int = 0, salida: int = 0, contexto=None, modelo: str = "", ventana=None, exacta=False, **extra):
        """Evento «uso» para el indicador del chat (ver uso.py)."""
        modelo = modelo or self.modelo
        if not ventana:
            ventana, exacta = self._ventana(modelo)
        self._turno["input_tokens"] += entrada
        self._turno["output_tokens"] += salida
        self._ev("uso", entrada=entrada, salida=salida, contexto=contexto, modelo=modelo, ventana=ventana, exacta=exacta, **extra)

    def _ventana(self, modelo: str) -> tuple[int, bool]:
        if self.tipo == "codex":
            info = _info_codex(modelo)
            if info.get("context_window"):
                pct = info.get("effective_context_window_percent") or 100
                return int(info["context_window"] * pct / 100), True
            return 272_000, False
        if not modelo:  # el modelo por defecto del agente
            modelo = {"claude_code": "claude-opus-5-5", "gemini_cli": "gemini"}.get(self.tipo, "")
        return U.ventana(modelo)

    @staticmethod
    def _sin_prefijo(nombre: str) -> str:
        return nombre.removeprefix(f"mcp__{NOMBRE_MCP}__").removeprefix(f"{NOMBRE_MCP}__")

    # -------------------------------------------------------------------------------- lectura de cada agente
    def _leer_claude_code(self, d: dict) -> bool:
        t = d.get("type")
        if t == "system" and d.get("session_id"):
            self.sesion = d["session_id"]
        elif t == "rate_limit_event":
            planes = U.planes_claude_code(d.get("rate_limit_info"))
            if planes:
                self._ev("uso", planes=planes)
        elif t == "assistant":
            m = d.get("message") or {}
            if m.get("usage"):  # lo que ocupa la conversación en este momento (sin sumar: se repite por bloque)
                modelo = m.get("model") or self.modelo
                tokens, exacta = self._ventana(modelo)
                contexto = U.entrada(m["usage"]) + U.salida(m["usage"])
                self._ev("uso", contexto=contexto, modelo=modelo, ventana=tokens, exacta=exacta)
            for b in m.get("content") or []:
                if b.get("type") == "text" and b.get("text", "").strip():
                    if _es_limite(b["text"]):
                        self._error_unico(b["text"])
                    else:
                        self._ev("texto", texto=b["text"])
                elif b.get("type") == "tool_use":
                    self._ev("herramienta", id=b.get("id"), nombre=self._sin_prefijo(b.get("name", "")), argumentos=b.get("input") or {})
        elif t == "user":
            for b in (d.get("message") or {}).get("content") or []:
                if isinstance(b, dict) and b.get("type") == "tool_result":
                    textos, imgs = [], []
                    c = b.get("content")
                    for x in c if isinstance(c, list) else [{"type": "text", "text": str(c or "")}]:
                        if x.get("type") == "text":
                            textos.append(x.get("text", ""))
                        elif x.get("type") == "image":
                            src = x.get("source") or {}
                            imgs.append({"mime": src.get("media_type", "image/png"), "data": src.get("data", "")})
                    self._ev(
                        "resultado",
                        id=b.get("tool_use_id"),
                        nombre="",
                        texto="\n".join(textos),
                        imagenes=imgs,
                        error=bool(b.get("is_error")),
                        segundos=0,
                    )
        elif t == "result":
            self.sesion = d.get("session_id") or self.sesion
            modelos = d.get("modelUsage") or {}
            principal = max(
                modelos.items(),
                key=lambda kv: (kv[1].get("inputTokens") or 0) + (kv[1].get("cacheReadInputTokens") or 0),
                default=(None, {}),
            )
            if principal[0]:
                U.registrar(principal[0], principal[1].get("contextWindow"))
            if d.get("usage"):
                self._uso(U.entrada(d["usage"]), U.salida(d["usage"]), modelo=principal[0] or "")
            if d.get("is_error"):
                self._error_unico(str(d.get("result") or d.get("subtype")))
            return True
        return t == "assistant"

    def _leer_codex(self, d: dict) -> bool:
        t = d.get("type", "")
        if t == "thread.started":
            self.sesion = d.get("thread_id") or self.sesion
        elif t in ("item.started", "item.completed"):
            it = d.get("item") or {}
            tipo = it.get("type") or it.get("item_type")
            if tipo == "agent_message" and t == "item.completed":
                self._ev("texto", texto=it.get("text", ""))
                return True
            if tipo == "mcp_tool_call":
                if t == "item.started":
                    self._ev("herramienta", id=it.get("id"), nombre=it.get("tool", ""), argumentos=it.get("arguments") or {})
                else:
                    texto, imagenes = _contenido_mcp(it.get("result") or it.get("error") or "")
                    self._ev(
                        "resultado",
                        id=it.get("id"),
                        nombre=it.get("tool", ""),
                        texto=texto,
                        imagenes=imagenes,
                        error=it.get("status") == "failed" or bool(it.get("error")),
                        segundos=0,
                    )
        elif t == "turn.completed" and d.get("usage"):
            u = d["usage"]
            ent, sal = int(u.get("input_tokens") or 0), int(u.get("output_tokens") or 0)
            self._uso(ent, sal, contexto=ent + sal)  # estimado: Codex informa el total del turno
        elif t in ("turn.failed", "error"):
            self._error_unico(d.get("error") or d.get("message") or d)
        return False

    def _error_unico(self, e):
        """Los agentes repiten el mismo error en varios eventos: se muestra una sola vez y en limpio."""
        texto = e.get("message", str(e)) if isinstance(e, dict) else str(e)
        try:
            interno = json.loads(texto)
            texto = (interno.get("error") or {}).get("message") or texto
        except (ValueError, AttributeError):
            pass
        if _es_limite(texto):
            texto = f"Se acabó el límite de uso de tu plan ({texto.strip()}). Cambia de agente, por ejemplo a Gemini gratis, o espera."
        elif "newer version" in texto or "upgrade" in texto.lower():
            texto += " Actualiza el agente o elige otro modelo en la lista."
        if texto not in self._errores:
            self._errores.add(texto)
            self._ev("error", texto=texto)

    def _leer_gemini_cli(self, d: dict) -> bool:
        t = d.get("type", "")
        if t == "init":
            self.sesion = d.get("session_id") or "latest"
        elif t == "message" and d.get("role") in ("assistant", "model"):
            texto = d.get("content") or d.get("text") or ""
            if isinstance(texto, list):
                texto = "".join(x.get("text", "") for x in texto if isinstance(x, dict))
            if texto.strip():
                self._ev("texto_parcial" if d.get("delta") else "texto", texto=texto)
                return True
        elif t == "tool_use":
            self._ev(
                "herramienta",
                id=d.get("tool_id") or d.get("id"),
                nombre=self._sin_prefijo(d.get("tool_name") or d.get("name", "")),
                argumentos=d.get("parameters") or d.get("args") or {},
            )
        elif t == "tool_result":
            salida = d.get("output") or d.get("result") or ""
            self._ev(
                "resultado",
                id=d.get("tool_id") or d.get("id"),
                nombre="",
                texto=salida if isinstance(salida, str) else json.dumps(salida)[:4000],
                imagenes=[],
                error=d.get("status") == "error",
                segundos=0,
            )
        elif t == "result" and isinstance(d.get("stats"), dict):
            st = d["stats"]
            ent, sal = int(st.get("input_tokens") or 0), int(st.get("output_tokens") or 0)
            if ent or sal:
                self._uso(ent, sal, contexto=ent + sal)  # estimado: Gemini CLI informa el total del turno
        elif t == "error":
            self._error_unico(d.get("message") or d)
        return False


def _contenido_mcp(r) -> tuple[str, list]:
    """Resultado MCP que reporta el agente -> (texto, imágenes)."""
    if isinstance(r, str):
        return r, []
    textos, imagenes = [], []
    for c in r.get("content") or [] if isinstance(r, dict) else []:
        if c.get("type") == "text":
            textos.append(c.get("text", ""))
        elif c.get("type") == "image" and c.get("data"):
            imagenes.append({"mime": c.get("mimeType", "image/png"), "data": c["data"]})
    if not textos and isinstance(r, dict):
        textos.append(json.dumps(r.get("structured_content") or r.get("message") or r, ensure_ascii=False))
    return "\n".join(textos)[:6000], imagenes


def _modelos_cache_codex() -> list[dict]:
    from pathlib import Path

    try:
        d = json.loads((Path.home() / ".codex" / "models_cache.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    filas = d.get("models", []) if isinstance(d, dict) else d
    return [m for m in filas if isinstance(m, dict)]


def modelos_codex() -> list[str]:
    """Los modelos que la propia instalación de Codex conoce (cambian seguido: no se fijan aquí)."""
    ids = [m.get("slug") or m.get("id") for m in _modelos_cache_codex()]
    return [i for i in ids if i and "review" not in i and "reserve" not in i]


def _info_codex(modelo: str) -> dict:
    """Datos de un modelo de Codex (ventana de contexto); sin modelo, el primero de la lista (el recomendado)."""
    filas = _modelos_cache_codex()
    return next((m for m in filas if modelo and (m.get("slug") or m.get("id")) == modelo), filas[0] if filas and not modelo else {})


def _es_limite(texto: str) -> bool:
    t = texto.lower()
    return ("limit" in t and ("reset" in t or "hit your" in t)) or "usage limit" in t
