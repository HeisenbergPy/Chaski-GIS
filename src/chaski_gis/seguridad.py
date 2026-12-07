"""Reglas de seguridad: nunca sobrescribir, descargas solo de datos y descompresión sin sorpresas."""

import zipfile
from pathlib import Path

EXT_DATOS = {
    ".tif",
    ".tiff",
    ".img",
    ".vrt",
    ".asc",
    ".jp2",
    ".nc",
    ".nc4",
    ".hdf",
    ".h5",
    ".he5",
    ".grib",
    ".grb2",
    ".bil",
    ".hgt",
    ".shp",
    ".shx",
    ".dbf",
    ".prj",
    ".cpg",
    ".sbn",
    ".sbx",
    ".qix",
    ".xml",
    ".gpkg",
    ".geojson",
    ".json",
    ".kml",
    ".kmz",
    ".gml",
    ".fgb",
    ".csv",
    ".txt",
    ".xlsx",
    ".xls",
    ".ods",
    ".zip",
    ".gz",
    ".tar",
    ".7z",
    ".las",
    ".laz",
    ".pdf",
    ".png",
    ".jpg",
    ".jpeg",
    ".tfw",
    ".jgw",
    ".pgw",
    ".aux",
    ".ovr",
    ".dem",
    ".gdbtable",
    ".gdbtablx",
    ".gdbindexes",
    ".atx",
    ".spx",
    ".freelist",
    ".horizon",
    ".lyr",
    ".lyrx",
    ".qml",
    ".sld",
    ".qgz",
    ".qgs",
    ".qpt",
    ".md",
}
EXT_PELIGROSAS = {
    ".exe",
    ".bat",
    ".cmd",
    ".ps1",
    ".vbs",
    ".js",
    ".jse",
    ".msi",
    ".scr",
    ".dll",
    ".com",
    ".lnk",
    ".jar",
    ".py",
    ".pyw",
    ".sh",
    ".hta",
    ".reg",
    ".cpl",
    ".wsf",
    ".pif",
    ".gadget",
    ".msc",
}
COMPANERAS_SHP = [".shp", ".shx", ".dbf", ".prj", ".cpg", ".sbn", ".sbx", ".qix", ".shp.xml"]


def ruta_libre(ruta: str | Path, sobrescribir: bool = False) -> Path:
    """Devuelve la ruta pedida o, si ya existe, una libre (nombre_1, nombre_2...). Nunca pisa un archivo."""
    p = Path(ruta).expanduser()
    p.parent.mkdir(parents=True, exist_ok=True)
    if sobrescribir:
        return p

    def ocupado(q: Path) -> bool:
        if q.suffix.lower() == ".shp":
            return any(q.with_suffix(e).exists() for e in (".shp", ".dbf", ".shx"))
        return q.exists()

    if not ocupado(p):
        return p
    i = 1
    while ocupado(p.with_name(f"{p.stem}_{i}{p.suffix}")):
        i += 1
    return p.with_name(f"{p.stem}_{i}{p.suffix}")


def extension_permitida(nombre: str) -> bool:
    n = nombre.lower()
    return not any(n.endswith(e) for e in EXT_PELIGROSAS) and any(n.endswith(e) for e in EXT_DATOS)


def extraer_zip(zip_path: Path, destino: Path, max_mb: float = 20000) -> list[str]:
    """Extrae solo archivos de datos, sin rutas absolutas ni '..', con tope de tamaño, y avisa de lo que se saltó."""
    destino = Path(destino).resolve()
    destino.mkdir(parents=True, exist_ok=True)
    extraidos, saltados = [], []
    with zipfile.ZipFile(zip_path) as z:
        total = sum(i.file_size for i in z.infolist())
        if total > max_mb * 1e6:
            raise RuntimeError(f"El ZIP se descomprime en {total / 1e6:.0f} MB (límite {max_mb:.0f} MB); no se extrajo")
        for info in z.infolist():
            if info.is_dir():
                continue
            nombre = info.filename.replace("\\", "/")
            final = (destino / nombre).resolve()
            if not final.is_relative_to(destino) or final == destino or not extension_permitida(nombre):
                saltados.append(nombre)
                continue
            if final.exists():  # nunca se pisa; la carpeta de destino debería ser nueva
                saltados.append(nombre + " (ya existía)")
                continue
            final.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, open(final, "wb") as dst:
                while chunk := src.read(1 << 20):
                    dst.write(chunk)
            extraidos.append(str(final))
    if saltados:
        extraidos.append(f"(se saltaron {len(saltados)} archivos que no son datos o salían de la carpeta: {', '.join(saltados[:5])})")
    return extraidos
