# Chaski GIS by AndeanX. Copyright (C) 2026 Team AndeanX. GPLv2+.
"""Chat de Chaski GIS dentro de QGIS.

Este paquete no depende de QGIS (solo de la biblioteca estándar de Python), así se puede probar fuera de QGIS:
  proveedores   modelos de IA por API (Gemini, Groq, OpenRouter, GitHub Models, Ollama, OpenAI, Claude...)
  cliente_mcp   cliente MCP mínimo por stdio para hablar con el servidor Chaski GIS
  herramientas  de dónde salen las herramientas: el servidor completo o el modo QGIS directo
  agente        el ciclo de conversación: pide al modelo, ejecuta herramientas y repite
  agentes_cli   Claude Code, Codex y Gemini CLI como agentes externos
  uso           tokens: memoria del modelo ocupada y límites del plan (para el indicador del chat)
  entorno       rutas, versión y cómo encontrar el servidor y los agentes instalados
La interfaz (Qt) está en ../panel.py.
"""

import re
from pathlib import Path


def _version() -> str:
    try:
        texto = (Path(__file__).resolve().parent.parent / "metadata.txt").read_text(encoding="utf-8")
        return re.search(r"^version=(.+)$", texto, re.M).group(1).strip()
    except (OSError, AttributeError):
        return "0"


VERSION = _version()
