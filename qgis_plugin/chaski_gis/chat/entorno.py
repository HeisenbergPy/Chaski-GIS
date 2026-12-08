# Chaski GIS by AndeanX. Copyright (C) 2026 Team AndeanX. GPLv2+.
"""Dónde está cada cosa: el servidor Chaski GIS, los agentes de línea de comandos y la conexión con QGIS.

QGIS arranca con su propio Python (PYTHONHOME, PYTHONPATH, PROJ_LIB, GDAL_DATA...). Si esas variables pasan a otro
programa Python, este se rompe de formas raras (pydantic_core no encontrado, proj.db de otra versión). Por eso todo
proceso que se lanza desde el chat usa entorno_limpio()."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
from pathlib import Path

from . import VERSION

REPO = "https://github.com/HeisenbergPy/Chaski-GIS"
CARPETA = Path(os.environ.get("CHASKI_CONEXION", Path.home() / ".chaski_gis"))
SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # en Windows, que no aparezcan consolas negras

# variables del Python y del GDAL/PROJ de QGIS que no deben heredar otros programas
VARIABLES_DE_QGIS = (
    "PYTHONHOME",
    "PYTHONPATH",
    "PYTHONSTARTUP",
    "PYTHONEXECUTABLE",
    "VIRTUAL_ENV",
    "CONDA_PREFIX",
    "GDAL_DATA",
    "GDAL_DRIVER_PATH",
    "PROJ_LIB",
    "PROJ_DATA",
    "QT_PLUGIN_PATH",
    "OSGEO4W_ROOT",
)


def entorno_limpio(extra: dict | None = None) -> dict:
    env = {k: v for k, v in os.environ.items() if k.upper() not in VARIABLES_DE_QGIS}
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    rutas = [str(Path.home() / ".local" / "bin"), str(Path(os.environ.get("APPDATA", "")) / "npm")]
    env["PATH"] = os.pathsep.join([env.get("PATH", "")] + [r for r in rutas if r not in env.get("PATH", "")])
    for k, v in (extra or {}).items():
        if v is not None:
            env[str(k)] = str(v)
    return env


def buscar_programa(nombre: str) -> str | None:
    """Busca un ejecutable en el PATH y en las carpetas donde lo dejan uv y npm (QGIS no siempre las tiene en PATH)."""
    p = shutil.which(nombre)
    if p:
        return p
    candidatos = []
    for base in (Path.home() / ".local" / "bin", Path(os.environ.get("APPDATA", "")) / "npm", Path.home() / ".cargo" / "bin"):
        for ext in (".exe", ".cmd", ".bat", "") if os.name == "nt" else ("",):
            candidatos.append(base / f"{nombre}{ext}")
    for c in candidatos:
        if c.is_file():
            return str(c)
    if os.name == "nt":  # instalado con winget: queda en Links o dentro de su carpeta de paquete con otro nombre
        winget = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet"
        for c in [winget / "Links" / f"{nombre}.exe", *sorted(winget.glob(f"Packages/*/{nombre}.exe"))]:
            if c.is_file():
                return str(c)
        for c in sorted(winget.glob(f"Packages/*/{nombre}-x86_64*.exe")) + sorted(winget.glob(f"Packages/*/{nombre}-aarch64*.exe")):
            return str(c)
    return None


def partir_comando(texto: str) -> list[str]:
    """Convierte 'C:/ruta con espacios/chaski-gis.exe --algo' en lista, respetando comillas también en Windows."""
    partes = shlex.split(texto, posix=os.name != "nt")
    return [p[1:-1] if len(p) > 1 and p[0] == p[-1] and p[0] in "\"'" else p for p in partes]


def _desde_claude() -> tuple[list[str], dict] | None:
    """Si el usuario ya registró chaski-gis en Claude Code, se usa ese mismo comando (con su perfil y variables)."""
    try:
        conf = json.loads((Path.home() / ".claude.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    s = (conf.get("mcpServers") or {}).get("chaski-gis")
    if not s or not s.get("command"):
        return None
    cmd = [s["command"], *(s.get("args") or [])]
    if not (Path(cmd[0]).is_file() or buscar_programa(cmd[0])):
        return None
    return cmd, dict(s.get("env") or {})


def comando_servidor(propio: str | None = None) -> dict | None:
    """Comando para arrancar el servidor MCP de Chaski GIS: {'comando': [...], 'env': {...}, 'origen': texto}.

    Orden: el que puso el usuario, el que ya usa Claude Code, chaski-gis instalado, y por último uvx (lo descarga
    la primera vez, fijado a la misma versión del complemento para que siempre coincidan)."""
    if propio and propio.strip():
        return {"comando": partir_comando(propio), "env": {}, "origen": "comando propio"}
    d = _desde_claude()
    if d:
        return {"comando": d[0], "env": d[1], "origen": "el mismo que usa Claude Code"}
    exe = buscar_programa("chaski-gis")
    if exe:
        return {"comando": [exe], "env": {}, "origen": "chaski-gis instalado"}
    uvx = buscar_programa("uvx")
    if uvx:
        return {
            "comando": [uvx, "--from", f"git+{REPO}@v{VERSION}", "chaski-gis"],
            "env": {},
            "origen": f"uvx (Chaski GIS v{VERSION} desde GitHub)",
        }
    return None


def conexion_qgis() -> dict | None:
    try:
        return json.loads((CARPETA / "conexion.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------------------------------- agentes de terminal
AGENTES_CLI = {
    "claude_code": {
        "nombre": "Claude Code",
        "programa": "claude",
        "instalar": "https://claude.com/claude-code",
        "nota": "Usa tu cuenta de Claude (plan Pro o Max) o una clave de API. Funciona con las 78 herramientas.",
        "modelos": ["sonnet", "opus", "haiku"],
    },
    "codex": {
        "nombre": "Codex (OpenAI)",
        "programa": "codex",
        "instalar": "https://developers.openai.com/codex",
        "nota": "Usa tu cuenta de ChatGPT (según tu plan) o una clave de API de OpenAI. Se instala con: npm i -g @openai/codex",
        "modelos": [],
    },
    "gemini_cli": {
        "nombre": "Gemini CLI (Google)",
        "programa": "gemini",
        "instalar": "https://github.com/google-gemini/gemini-cli",
        "nota": "Gratis con tu cuenta de Google. Se instala con: npm i -g @google/gemini-cli (necesita Node.js).",
        "modelos": ["auto", "pro", "flash", "flash-lite"],
    },
}


def agentes_instalados() -> dict:
    return {k: buscar_programa(v["programa"]) for k, v in AGENTES_CLI.items()}
