"""Genera el esquema de arquitectura del README (recursos/flujo.png y flujo-oscuro.png).

Se dibuja en SVG y Chrome lo exporta a PNG con fondo transparente (al doble de resolución). Los números salen del
propio servidor, así el esquema no queda desactualizado: correr este script en cada versión nueva.

Uso: python scripts/diagramas.py   (necesita Google Chrome)
"""

import asyncio
import base64
import os
import subprocess
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
RECURSOS = RAIZ / "recursos"
CHROME = next(
    (
        c
        for c in (
            os.environ.get("CHROME", ""),
            r"C:/Program Files/Google/Chrome/Application/chrome.exe",
            r"C:/Program Files (x86)/Google/Chrome/Application/chrome.exe",
        )
        if c and Path(c).is_file()
    ),
    "chrome",
)
W, H = 1400, 690
MORADO, TURQUESA = "#701fed", "#0e9f8e"


def conteo() -> dict:
    sys.path.insert(0, str(RAIZ / "src"))
    from chaski_gis.server import mcp

    r: dict[str, int] = {}
    for t in asyncio.run(mcp.list_tools()):
        g = t.name.split("_", 1)[0]
        r[g] = r.get(g, 0) + 1
    return r


def destinos(n: dict) -> list[tuple]:
    return [
        ("QGIS 3.28 a 4.x", "En vivo: capas, Processing, simbología, layouts y revisión visual", "#4c9a2a", "qgis_*", n["qgis"]),
        ("ArcGIS Pro y ArcMap", "arcpy persistente: geoprocesos, .aprx, .mxd y layouts sobre copias", "#0e9f8e", "arcgis_*", n["arcgis"]),
        ("Tus datos", "SHP, GPKG, GDB, Excel, KML y DXF: unir, convertir y geoprocesar", "#f2a93b", "datos_*", n["datos"]),
        ("Ráster sin programas", "Pendiente, índices espectrales, perfiles y secciones geológicas", "#c2477a", "raster_*", n["raster"]),
        ("La web", "INGEMMET, IGN, ANA, SENAMHI, Copernicus, Sentinel-2 y OSM", "#d65a31", "web_*", n["web"]),
        ("Asesor", "Paso a paso de 17 trabajos SIG, ideas de proyectos y consejos", MORADO, "chaski_*", n["chaski"]),
    ]


def svg(oscuro: bool, n: dict, icono: str) -> str:
    tinta, suave, tarjeta, borde = ("#f4f2fa", "#a9a3b8", "#161b26", "#2a3142") if oscuro else ("#171c2a", "#5d5870", "#ffffff", "#e6e2ef")
    total = sum(n.values())
    cx, cy, r = 585, 345, 118

    # entradas (izquierda)
    entradas = [
        (
            150,
            "Chat dentro de QGIS",
            "complemento de Chaski GIS",
            ["Gemini · Groq · OpenRouter", "GitHub Models · Mistral", "Ollama · LM Studio (en tu PC)", "Claude · OpenAI · DeepSeek"],
            "canal local",
        ),
        (
            390,
            "Clientes MCP",
            "stdio o HTTP local",
            ["Claude Desktop · Claude Code", "Codex · Gemini CLI", "Cursor · VS Code · Windsurf"],
            "MCP",
        ),
    ]
    izq = ""
    for y, titulo, sub, lineas, etiqueta in entradas:
        alto = 92 + 24 * len(lineas)
        medio = y + alto / 2
        izq += f'''
    <rect x="30" y="{y}" width="320" height="{alto}" rx="18" fill="{tarjeta}" stroke="{borde}"/>
    <rect x="30" y="{y}" width="8" height="{alto}" rx="4" fill="url(#g)"/>
    <text x="60" y="{y + 38}" font-size="23" font-weight="700" fill="{tinta}">{titulo}</text>
    <text x="60" y="{y + 63}" font-size="14.5" fill="{suave}">{sub}</text>'''
        for i, linea in enumerate(lineas):
            izq += f'''
    <text x="60" y="{y + 96 + 24 * i}" font-size="15.5" fill="{tinta}" opacity=".88">{linea}</text>'''
        izq += f'''
    <path d="M 350 {medio} C 410 {medio}, 400 {cy}, {cx - r - 6} {cy}" stroke="url(#g)" stroke-width="3.5" fill="none" stroke-linecap="round"/>
    <text x="400" y="{medio - 10 if medio < cy else medio + 22}" font-size="13.5" fill="{suave}" text-anchor="middle"
      font-family="Cascadia Mono, Consolas, monospace">{etiqueta}</text>'''

    # destinos (derecha)
    der = ""
    y0, paso, alto = 40, 102, 84
    for i, (t, d, c, pref, k) in enumerate(destinos(n)):
        y = y0 + i * paso
        m = y + alto / 2
        der += f'''
    <path d="M {cx + r + 4} {cy} C {cx + r + 90} {cy}, {cx + r + 60} {m}, 818 {m}" stroke="{c}" stroke-width="3" fill="none" stroke-linecap="round" opacity=".9"/>
    <circle cx="818" cy="{m}" r="5" fill="{c}"/>
    <rect x="830" y="{y}" width="540" height="{alto}" rx="16" fill="{tarjeta}" stroke="{borde}"/>
    <rect x="830" y="{y}" width="8" height="{alto}" rx="4" fill="{c}"/>
    <text x="858" y="{y + 35}" font-size="22" font-weight="700" fill="{tinta}">{t}</text>
    <text x="1350" y="{y + 35}" font-size="15" fill="{c}" text-anchor="end" font-family="Cascadia Mono, Consolas, monospace" font-weight="700">{pref}</text>
    <text x="1350" y="{y + 62}" font-size="14" fill="{suave}" text-anchor="end">{k}</text>
    <text x="858" y="{y + 62}" font-size="15.5" fill="{suave}">{d}</text>'''

    return f'''<svg width="{W}" height="{H}" xmlns="http://www.w3.org/2000/svg" font-family="Bahnschrift, Segoe UI, sans-serif">
    <defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{MORADO}"/><stop offset="1" stop-color="{TURQUESA}"/></linearGradient>
    <linearGradient id="anillo" gradientUnits="userSpaceOnUse" x1="{cx - r}" y1="0" x2="{cx + r}" y2="0"><stop offset="0" stop-color="{MORADO}"/><stop offset="1" stop-color="{TURQUESA}"/></linearGradient></defs>
    <text x="190" y="110" font-size="16" fill="{suave}" text-anchor="middle" font-style="italic">"baja la geología de mi zona y arma el A3"</text>
    {izq}
    <circle cx="{cx}" cy="{cy}" r="{r}" fill="{tarjeta}" stroke="url(#anillo)" stroke-width="4"/>
    <image href="data:image/png;base64,{icono}" x="{cx - 72}" y="{cy - 96}" width="144" height="144"/>
    <text x="{cx}" y="{cy + 74}" font-size="22" font-weight="700" fill="{tinta}" text-anchor="middle">Chaski GIS</text>
    <text x="{cx}" y="{cy + r + 38}" font-size="16" fill="{tinta}" text-anchor="middle" font-weight="700">{total} herramientas · {len(n)} grupos</text>
    <text x="{cx}" y="{cy + r + 62}" font-size="15" fill="{suave}" text-anchor="middle">nunca sobrescribe tus datos</text>
    <text x="{cx}" y="{cy + r + 84}" font-size="15" fill="{suave}" text-anchor="middle">cada descarga cita su fuente</text>
    {der}</svg>'''


def main():
    n = conteo()
    icono = base64.b64encode((RECURSOS / "icono.png").read_bytes()).decode()
    with tempfile.TemporaryDirectory() as tmp:
        for nombre, oscuro in (("flujo", False), ("flujo-oscuro", True)):
            f = Path(tmp) / f"{nombre}.html"
            f.write_text(f'<html><body style="margin:0;background:transparent">{svg(oscuro, n, icono)}</body></html>', encoding="utf-8")
            salida = RECURSOS / f"{nombre}.png"
            subprocess.run(
                [
                    CHROME,
                    "--headless=new",
                    "--disable-gpu",
                    "--hide-scrollbars",
                    "--default-background-color=00000000",
                    "--force-device-scale-factor=2",
                    f"--window-size={W},{H}",
                    f"--screenshot={salida}",
                    f.as_uri(),
                ],
                capture_output=True,
                timeout=120,
            )
            print(salida, salida.stat().st_size)


if __name__ == "__main__":
    main()
