"""Genera el catálogo de herramientas de QGIS para el modo «QGIS directo» del chat (sin servidor).

Lee las herramientas qgis_* del servidor (nombre, descripción y parámetros) y, del código de server.py, a qué orden
del complemento llama cada una y cómo se llaman sus argumentos. Así el chat las usa igual sin el servidor.

Uso: python scripts/catalogo_qgis.py          (escribe qgis_plugin/chaski_gis/chat/catalogo_qgis.json)
     python scripts/catalogo_qgis.py --revisar (falla si el catálogo no está al día; lo usa la prueba)
"""

import ast
import asyncio
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
DESTINO = RAIZ / "qgis_plugin" / "chaski_gis" / "chat" / "catalogo_qgis.json"


def _llamadas() -> dict:
    """{herramienta: {'cmd', 'args': {parametro: argumento}, 'fijos': {...}, 'imagen': bool}} leyendo server.py."""
    arbol = ast.parse((RAIZ / "src" / "chaski_gis" / "server.py").read_text(encoding="utf-8"))
    r = {}
    for fn in arbol.body:
        if not isinstance(fn, ast.FunctionDef) or not fn.name.startswith("qgis_"):
            continue
        for nodo in ast.walk(fn):
            if (
                isinstance(nodo, ast.Call)
                and isinstance(nodo.func, ast.Attribute)
                and nodo.func.attr == "qgis"
                and nodo.args
                and isinstance(nodo.args[0], ast.Constant)
            ):
                args, fijos, imagen = {}, {}, False
                for k in nodo.keywords:
                    if isinstance(k.value, ast.Name):
                        args[k.value.id] = k.arg
                    elif isinstance(k.value, ast.Call) and getattr(k.value.func, "id", "") == "_tmp_png":
                        fijos[k.arg], imagen = "$PNG", True
                    elif isinstance(k.value, ast.Constant):
                        fijos[k.arg] = k.value.value
                r[fn.name] = {"cmd": nodo.args[0].value, "args": args, "fijos": fijos, "imagen": imagen}
                break
    return r


def generar() -> dict:
    sys.path.insert(0, str(RAIZ / "src"))
    from chaski_gis.server import INSTRUCCIONES, mcp

    llamadas = _llamadas()
    herramientas = []
    for t in asyncio.run(mcp.list_tools()):
        if t.name not in llamadas:
            continue
        herramientas.append(
            {
                "name": t.name,
                "title": t.title or (t.annotations.title if t.annotations else None),
                "description": t.description,
                "inputSchema": t.inputSchema,
                "annotations": t.annotations.model_dump(exclude_none=True) if t.annotations else {},
                **llamadas[t.name],
            }
        )
    return {"generado_con": "scripts/catalogo_qgis.py", "instrucciones": INSTRUCCIONES, "herramientas": herramientas}


if __name__ == "__main__":
    nuevo = json.dumps(generar(), ensure_ascii=False, indent=1)
    if "--revisar" in sys.argv:
        actual = DESTINO.read_text(encoding="utf-8") if DESTINO.exists() else ""
        if actual.strip() != nuevo.strip():
            sys.exit("El catálogo de QGIS directo no está al día: corre python scripts/catalogo_qgis.py")
        print("catálogo al día")
    else:
        DESTINO.write_text(nuevo + "\n", encoding="utf-8")
        print(f"{DESTINO} ({len(json.loads(nuevo)['herramientas'])} herramientas)")
