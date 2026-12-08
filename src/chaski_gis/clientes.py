"""Conecta Chaski GIS con los agentes de IA que usa cada persona, sin editar archivos a mano.

chaski-gis configurar claude-desktop   (o claude-code, codex, gemini, cursor, vscode, windsurf, lmstudio, todos)
chaski-gis configurar lista            qué agentes encontré en esta PC
chaski-gis configurar codex --mostrar  solo muestra lo que escribiría

Reglas: se mezcla con lo que ya hay (no se borran otros servidores), se guarda una copia .bak-chaski antes de cambiar
un archivo y, si el archivo existente está dañado, no se toca."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from . import __version__

NOMBRE = "chaski-gis"
REPO = "https://github.com/HeisenbergPy/Chaski-GIS"
VARIABLES = ("CHASKI_PERFIL", "CHASKI_DESCARGAS", "CHASKI_CARPETAS", "CHASKI_GRUPOS", "CHASKI_PERMITIR_PYTHON")


def comando(forzar_uvx: bool = False) -> tuple[list[str], dict]:
    """El comando para arrancar este mismo servidor: el ejecutable instalado o, si no hay, uvx fijado a esta versión."""
    exe = Path(sys.argv[0])
    if not forzar_uvx:
        for c in (exe, exe.with_suffix(".exe")):
            if c.name.lower().startswith("chaski-gis") and c.is_file():
                return [str(c.resolve())], _env()
        encontrado = shutil.which("chaski-gis")
        if encontrado:
            return [encontrado], _env()
    return ["uvx", "--from", f"git+{REPO}@v{__version__}", "chaski-gis"], _env()


def _env() -> dict:
    return {k: os.environ[k] for k in VARIABLES if os.environ.get(k)}


def _appdata() -> Path:
    return Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))


def _claude_desktop() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
    if os.name == "nt":
        tienda = sorted((Path(os.environ.get("LOCALAPPDATA", "")) / "Packages").glob("Claude_*"))
        for t in tienda:  # Claude instalado desde la Microsoft Store guarda su configuración en otra carpeta
            f = t / "LocalCache" / "Roaming" / "Claude"
            if f.is_dir():
                return f / "claude_desktop_config.json"
        return _appdata() / "Claude" / "claude_desktop_config.json"
    return Path.home() / ".config" / "Claude" / "claude_desktop_config.json"


def _vscode() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Code" / "User" / "mcp.json"
    if os.name == "nt":
        return _appdata() / "Code" / "User" / "mcp.json"
    return Path.home() / ".config" / "Code" / "User" / "mcp.json"


# cliente: (nombre para mostrar, archivo, clave de la lista de servidores, formato)
CLIENTES = {
    "claude-desktop": ("Claude Desktop", _claude_desktop, "mcpServers", "json"),
    "claude-code": ("Claude Code", lambda: Path.home() / ".claude.json", "mcpServers", "cli"),
    "codex": ("Codex (OpenAI)", lambda: Path.home() / ".codex" / "config.toml", "mcp_servers", "toml"),
    "gemini": ("Gemini CLI", lambda: Path.home() / ".gemini" / "settings.json", "mcpServers", "json"),
    "cursor": ("Cursor", lambda: Path.home() / ".cursor" / "mcp.json", "mcpServers", "json"),
    "vscode": ("VS Code (Copilot)", _vscode, "servers", "json"),
    "windsurf": ("Windsurf", lambda: Path.home() / ".codeium" / "windsurf" / "mcp_config.json", "mcpServers", "json"),
    "lmstudio": ("LM Studio", lambda: Path.home() / ".lmstudio" / "mcp.json", "mcpServers", "json"),
}


def _bloque(cliente: str, cmd: list[str], env: dict) -> dict:
    b = {"command": cmd[0], "args": cmd[1:]}
    if env:
        b["env"] = env
    if cliente == "vscode":
        b = {"type": "stdio", **b}
    if cliente == "gemini":
        b["timeout"] = 1800000
    return b


def _respaldo(f: Path):
    if f.exists():
        shutil.copy2(f, f.with_name(f.name + ".bak-chaski"))


def _toml(cmd: list[str], env: dict) -> str:
    lineas = [
        f"[mcp_servers.{NOMBRE}]",
        f"command = {json.dumps(cmd[0])}",
        f"args = {json.dumps(cmd[1:], ensure_ascii=False)}",
        "startup_timeout_sec = 600",
        "tool_timeout_sec = 1800",
    ]
    if env:
        lineas.append("env = { " + ", ".join(f"{k} = {json.dumps(v)}" for k, v in env.items()) + " }")
    return "\n".join(lineas) + "\n"


def configurar(cliente: str, mostrar: bool = False, forzar_uvx: bool = False) -> str:
    if cliente not in CLIENTES:
        raise ValueError(f"Cliente desconocido: {cliente}. Opciones: {', '.join(CLIENTES)}")
    nombre, ruta, clave, formato = CLIENTES[cliente]
    f = ruta()
    cmd, env = comando(forzar_uvx)
    if formato == "cli":
        claude = shutil.which("claude")
        args = ["mcp", "add", NOMBRE, "-s", "user"] + sum((["-e", f"{k}={v}"] for k, v in env.items()), []) + ["--", *cmd]
        if mostrar or not claude:
            return "claude " + " ".join(f'"{a}"' if " " in a else a for a in args) + ("" if claude else "   (no encontré claude)")
        subprocess.run([claude, "mcp", "remove", NOMBRE, "-s", "user"], capture_output=True)
        r = subprocess.run([claude, *args], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip() or r.stdout.strip())
        return f"{nombre}: listo (chaski-gis registrado para todos tus proyectos)"
    if formato == "toml":
        texto = f.read_text(encoding="utf-8") if f.exists() else ""
        bloque = _toml(cmd, env)
        patron = re.compile(rf"^\[mcp_servers\.(?:\"{NOMBRE}\"|{NOMBRE})\][^\[]*", re.M)
        nuevo = (
            patron.sub(bloque + "\n", texto) if patron.search(texto) else (texto.rstrip() + "\n\n" + bloque if texto.strip() else bloque)
        )
        if mostrar:
            return f"{f}:\n{bloque}"
        f.parent.mkdir(parents=True, exist_ok=True)
        _respaldo(f)
        f.write_text(nuevo, encoding="utf-8")
        return f"{nombre}: listo ({f})"
    datos = {}
    if f.exists() and f.read_text(encoding="utf-8").strip():
        try:
            datos = json.loads(f.read_text(encoding="utf-8"))
        except ValueError as e:
            raise RuntimeError(f"{f} tiene un error de formato ({e}); no lo toco. Corrígelo o bórralo y vuelve a intentar.") from None
    datos.setdefault(clave, {})[NOMBRE] = _bloque(cliente, cmd, env)
    if mostrar:
        return f"{f}:\n" + json.dumps({clave: {NOMBRE: datos[clave][NOMBRE]}}, ensure_ascii=False, indent=2)
    f.parent.mkdir(parents=True, exist_ok=True)
    _respaldo(f)
    f.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    return f"{nombre}: listo ({f}). Reinícialo para que cargue Chaski GIS."


def detectados() -> dict:
    """Qué agentes parecen instalados (por su programa o su carpeta de configuración)."""
    r = {}
    for k, (nombre, ruta, _c, _f) in CLIENTES.items():
        f = ruta()
        programa = {"claude-code": "claude", "codex": "codex", "gemini": "gemini", "cursor": "cursor", "vscode": "code"}.get(k)
        r[k] = {"nombre": nombre, "archivo": str(f), "instalado": f.parent.is_dir() or bool(programa and shutil.which(programa))}
    return r


def main(args: list[str]) -> int:
    mostrar, uvx = "--mostrar" in args, "--uvx" in args
    pedidos = [a for a in args if not a.startswith("--")]
    if not pedidos or pedidos[0] in ("lista", "detectar"):
        for k, d in detectados().items():
            print(f"{'✓' if d['instalado'] else '·'} {k:15} {d['nombre']:20} {d['archivo']}")
        print("\nUso: chaski-gis configurar <cliente> [--mostrar] [--uvx]   (o 'todos' para los que están instalados)")
        return 0
    elegidos = [k for k, d in detectados().items() if d["instalado"]] if pedidos[0] in ("todos", "all") else pedidos
    codigo = 0
    for c in elegidos:
        try:
            print(configurar(c, mostrar, uvx))
        except Exception as e:  # noqa: BLE001
            print(f"{c}: no se pudo ({e})")
            codigo = 1
    return codigo
