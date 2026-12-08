"""Arma la caja de herramientas de Chaski GIS para ArcGIS Pro y ArcMap.

Resultado: la carpeta «Chaski GIS ArcGIS» (Chaski GIS.pyt, LEEME.txt y chaski_chat con la ventana y una copia del motor
del chat del complemento de QGIS) y su ZIP chaski_gis_arcgis_v<versión>.zip.

Uso:  python scripts/empaquetar_arcgis.py [carpeta_salida]          por defecto dist/
      python scripts/empaquetar_arcgis.py --instalar <carpeta>      además la copia ahí (reemplaza solo lo de Chaski)"""

import argparse
import re
import shutil
import sys
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PLUGIN = RAIZ / "qgis_plugin" / "chaski_gis"
NOMBRE = "Chaski GIS ArcGIS"

LEEME = """Chaski GIS by AndeanX {version} para ArcGIS Pro y ArcMap
=======================================================

Abre el chat de Chaski GIS desde ArcGIS: una ventana al costado de la pantalla que conoce el proyecto abierto.

INSTALAR (una sola vez)
1. Deja esta carpeta en un lugar fijo, por ejemplo Documentos\\Chaski_GIS\\ArcGIS.
2. ArcGIS Pro: en el panel Catálogo, clic derecho en «Cajas de herramientas» > «Agregar caja de herramientas»
   y elige «Chaski GIS.pyt».
   - Para tenerla en todos los proyectos: clic derecho en la caja > «Agregar a Favoritos»; luego, en la pestaña
     Favoritos, clic derecho > «Agregar a nuevos proyectos».
   - Para un botón de un clic: clic derecho en «Abrir chat de Chaski GIS» > «Agregar a la barra de herramientas
     de acceso rápido».
3. ArcMap: en ArcToolbox, clic derecho > «Agregar caja de herramientas» y elige «Chaski GIS.pyt».

USAR
- Pulsa «Abrir chat de Chaski GIS» (doble clic > Ejecutar). El chat se abre con tu proyecto ya leído.
- Chaski trabaja sobre la versión GUARDADA del proyecto y deja los cambios en una copia (_chaski), que abres con el
  botón «Abrir» del chat. Guarda con Ctrl+S antes de pedir y vuelve a pulsar el botón para actualizar el proyecto.

REQUISITOS
- ArcGIS Pro 3.x: su Python abre la ventana (también cuando se usa desde ArcMap 10.x).
- El servidor de Chaski GIS: instala uv (https://docs.astral.sh/uv); Chaski se descarga solo la primera vez.
- Microsoft Edge (viene con Windows 10 y 11) o Google Chrome.
- La primera vez se usan los mismos agentes y claves que ya configuraste en el chat de QGIS, si lo tienes.

https://github.com/HeisenbergPy/Chaski-GIS
"""


def version() -> str:
    return re.search(r"^version=(.+)$", (PLUGIN / "metadata.txt").read_text(encoding="utf-8"), re.M).group(1).strip()


def armar(destino: Path) -> Path:
    """Arma la carpeta en destino/«Chaski GIS ArcGIS» y devuelve su ruta."""
    v = version()
    carpeta = destino / NOMBRE
    if carpeta.exists():
        shutil.rmtree(carpeta)
    ventana = carpeta / "chaski_chat"
    ignorar = shutil.ignore_patterns("__pycache__", "*.pyc")
    shutil.copytree(RAIZ / "arcgis" / "chaski_chat", ventana, ignore=ignorar)
    shutil.copytree(PLUGIN / "chat", ventana / "chat", ignore=ignorar)
    shutil.copy2(PLUGIN / "metadata.txt", ventana / "metadata.txt")  # el motor toma de aquí su versión
    shutil.copy2(PLUGIN / "icono.png", ventana / "icono.png")
    shutil.copy2(RAIZ / "arcgis" / "Chaski GIS.pyt", carpeta / "Chaski GIS.pyt")
    (carpeta / "LEEME.txt").write_text(LEEME.format(version=v), encoding="utf-8")
    return carpeta


def comprimir(carpeta: Path, destino: Path) -> Path:
    zip_ = destino / f"chaski_gis_arcgis_v{version()}.zip"
    with zipfile.ZipFile(zip_, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(carpeta.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(carpeta.parent).as_posix())
    return zip_


def instalar(carpeta: Path, en: Path):
    """Copia la caja a su lugar fijo. Solo reemplaza lo que es de Chaski (la .pyt, el LEEME y chaski_chat)."""
    en.mkdir(parents=True, exist_ok=True)
    if (en / "chaski_chat").exists():
        shutil.rmtree(en / "chaski_chat")
    shutil.copytree(carpeta / "chaski_chat", en / "chaski_chat")
    for nombre in ("Chaski GIS.pyt", "LEEME.txt"):
        shutil.copy2(carpeta / nombre, en / nombre)


def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("salida", nargs="?", default=str(RAIZ / "dist"))
    a.add_argument("--instalar", help="carpeta donde dejar la caja de herramientas lista para usar")
    args = a.parse_args(argv)
    destino = Path(args.salida)
    destino.mkdir(parents=True, exist_ok=True)
    carpeta = armar(destino)
    zip_ = comprimir(carpeta, destino)
    print(zip_)
    if args.instalar:
        instalar(carpeta, Path(args.instalar))
        print("instalada en", args.instalar)
    return 0


if __name__ == "__main__":
    sys.exit(main())
