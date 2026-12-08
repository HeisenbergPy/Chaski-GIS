"""Sección geológica interpretativa A-A': topografía del DEM, unidades que corta en superficie, contactos y fallas
proyectados en profundidad con el buzamiento aparente de tus datos estructurales (o de los que indiques por unidad).

Los depósitos cuaternarios van como un manto delgado sobre la roca (no se proyectan en profundidad) y los contactos de
roca que quedan bajo ellos se dibujan como inferidos. Colores por edad del código de la unidad (o los tuyos).
Sale un PNG, un SVG editable (Illustrator, Inkscape) y un CSV con cada contacto. Es una interpretación: revisa los
contactos con tu criterio y tus datos de campo.

La lámina sigue las convenciones de las secciones estructurales publicadas (boletines de INGEMMET; FGDC-STD-013-2006
del USGS para contactos y fallas): colores oficiales si la capa los trae (COLOR_OFICIAL de GEOCATMIN), tramas por
litología, leyenda por edad agrupada por sistema, fallas con su cinemática (medias flechas o rumbo), ejes de pliegues,
ríos y poblados que cruza, cotas a ambos lados, nivel del mar y escala gráfica.
"""

from __future__ import annotations

import math
import re
from pathlib import Path

import numpy as np

from .analisis import a_metros, leer_capa
from .locales import guardar
from .seguridad import ruta_libre

FAMILIAS = {
    "Q": ["#fff3b0", "#ffe066", "#f6d55c", "#fcefb4", "#f9dc5c"],
    "N": ["#f9c74f", "#f8b84e", "#f3a712"],
    "P": ["#f8961e", "#f3722c", "#e76f51"],
    "K": ["#90be6d", "#43aa8b", "#a7c957", "#6a994e", "#52b788"],
    "J": ["#4d908e", "#577590", "#6d9dc5", "#277da1"],
    "T": ["#9d4edd", "#c77dff"],
    "intrusivo": ["#e5989b", "#d62828", "#f28482", "#c9184a", "#ff8fa3"],
    "otro": ["#bdb2ff", "#a0c4ff", "#caffbf", "#ffd6a5"],
}
INTRUSIVOS = {"gd", "gr", "tn", "to", "di", "mgr", "mzgr", "mzg", "grd", "gb", "ad", "da", "cmz", "sy", "mz", "tdi", "gdi", "dio"}


def familia(codigo: str) -> str:
    """Familia de edad o tipo según el código de la unidad (Q, N, P, K, J, T, intrusivo u otro)."""
    c = (codigo or "").strip()
    if c.startswith("Q"):
        return "Q"
    fichas = {re.sub(r"[^a-z]", "", t) for t in re.split(r"[-/_ ]", c.lower())[1:]}
    if fichas & INTRUSIVOS:
        return "intrusivo"
    for k in ("N", "P", "K", "J", "T"):
        if c.startswith(k):
            return k
    return "otro"


def es_cobertura(codigo: str) -> bool:
    """Depósitos cuaternarios: van como un manto delgado sobre la roca."""
    return familia(codigo) == "Q"


def color_por_edad(nombres: list[str]) -> dict[str, str]:
    usados: dict[str, int] = {}
    out = {}
    for u in nombres:
        fam = familia(u)
        k = usados.get(fam, 0)
        out[u] = FAMILIAS[fam][k % len(FAMILIAS[fam])]
        usados[fam] = k + 1
    return out


def azimut(p0, p1) -> float:
    return (math.degrees(math.atan2(p1[0] - p0[0], p1[1] - p0[1])) + 360) % 360


def rumbo_texto(az: float) -> str:
    """Azimut a notación de cuadrante: 45 -> 'N 45° E', 200 -> 'S 20° O'."""
    a = az % 360
    if a <= 90:
        return f"N {a:.0f}° E"
    if a <= 180:
        return f"S {180 - a:.0f}° E"
    if a <= 270:
        return f"S {a - 180:.0f}° O"
    return f"N {360 - a:.0f}° O"


def buzamiento_aparente(buz: float, dir_buz: float, az_seccion: float) -> tuple[float, int]:
    """Buzamiento aparente en el plano de la sección y su sentido (+1 baja hacia A', -1 baja hacia A)."""
    comp = math.cos(math.radians(dir_buz - az_seccion))
    ap = math.degrees(math.atan(math.tan(math.radians(min(float(buz), 89.9))) * abs(comp)))
    return max(ap, 1.0), (1 if comp >= 0 else -1)


def _campo(cols, nombres):
    bajas = {c.lower(): c for c in cols}
    return next((bajas[n] for n in nombres if n in bajas), None)


def _borde(c: dict, z):
    """Posición del contacto (o falla) a la cota z, siguiendo su buzamiento aparente."""
    if c["aparente"] >= 89.5:
        return c["x"] + 0 * np.asarray(z, dtype=float)
    return c["x"] + c["sentido"] * (c["z"] - np.asarray(z, dtype=float)) / math.tan(math.radians(c["aparente"]))


CARDINALES = {
    "N": 0, "NNE": 22.5, "NE": 45, "ENE": 67.5, "E": 90, "ESE": 112.5, "SE": 135, "SSE": 157.5, "S": 180,
    "SSO": 202.5, "SSW": 202.5, "SO": 225, "SW": 225, "OSO": 247.5, "WSW": 247.5, "O": 270, "W": 270,
    "ONO": 292.5, "WNW": 292.5, "NO": 315, "NW": 315, "NNO": 337.5, "NNW": 337.5,
}  # fmt: skip
VERGENCIAS = {"1": 0, "2": 45, "3": 90, "4": 135, "5": 180, "6": 225, "7": 270, "8": 315}  # dominio de GEOCATMIN
SISTEMAS = {"Q": "Cuaternario", "N": "Neógeno", "P": "Paleógeno", "K": "Cretácico", "J": "Jurásico", "T": "Triásico"}
ORDEN_FAMILIAS = ["Q", "N", "P", "K", "J", "T", "otro", "intrusivo"]
# trama por litología (palabras clave sin tildes, en orden de prioridad)
TRAMAS = [
    (("granit", "granodior", "tonalit", "diorit", "monzon", "gabro", "intrusiv", "porfido", "sienit"), "x"),
    (("conglomer", "brecha", "bloque", "grava", "canto"), "o"),
    (("caliza", "calcare", "marga", "dolomi"), "+"),
    (("arenisca", "cuarcita", "arena"), ".."),
    (("lutita", "limo", "arcill", "pizarra", "marga"), "--"),
    (("toba", "piroclast", "volcanoclast", "ignimbrit", "lapilli"), "\\\\"),
    (("andesit", "dacit", "riolit", "basalt", "lava", "volcan"), "//"),
    (("esquisto", "gneis", "filita", "metamorf"), "~"),
]


def direccion_grados(v) -> float | None:
    """Dirección de buzamiento en grados: acepta números o puntos cardinales (E, NE, SO, NNW...)."""
    if v is None or v != v:
        return None
    with __import__("contextlib").suppress(TypeError, ValueError):
        return float(v) % 360
    t = re.sub(r"[^A-Z]", "", str(v).upper())
    return float(CARDINALES[t]) if t in CARDINALES else None


def trama(litologia: str | None) -> str:
    t = _llano(litologia)
    for claves, patron in TRAMAS:
        if any(k in t for k in claves):
            return "" if patron == "~" else patron
    return ""


def _llano(x) -> str:
    import unicodedata

    t = "" if x is None or x != x else str(x)
    return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn")


def tipo_falla(f, campos) -> tuple[str, float]:
    """Cinemática ('inversa', 'normal', 'dextral', 'sinestral' o '') y buzamiento típico para dibujarla."""
    ctipo, ccin = campos
    cin = _llano(f[ccin]) if ccin else ""
    cod = None
    if ctipo:
        with __import__("contextlib").suppress(TypeError, ValueError):
            cod = int(float(f[ctipo]))
    texto = _llano(f[ctipo]) if ctipo else ""
    if cin.startswith("i") or "invers" in texto or (cod and 1101 <= cod <= 1108):
        return "inversa", 35.0 if (cod and 1105 <= cod <= 1108) or "bajo" in texto else 60.0
    if cin.startswith("n") or "normal" in texto or (cod and 1109 <= cod <= 1116):
        return "normal", 40.0 if (cod and 1113 <= cod <= 1116) or "bajo" in texto else 70.0
    if cin.startswith("d") or "dextral" in texto or (cod and 1117 <= cod <= 1120):
        return "dextral", 85.0
    if cin.startswith("s") or "sinestral" in texto or (cod and 1121 <= cod <= 1124):
        return "sinestral", 85.0
    return "", 80.0


def tipo_pliegue(f, campos) -> str:
    for c in campos:
        if not c:
            continue
        t = _llano(f[c])
        if "anticl" in t:
            return "Anticlinal"
        if "sincl" in t:
            return "Sinclinal"
        with __import__("contextlib").suppress(TypeError, ValueError):
            k = int(float(f[c]))
            if 1201 <= k <= 1224:
                return "Anticlinal"
            if 1225 <= k <= 1248:
                return "Sinclinal"
    return ""


def _paso_redondo(x: float) -> float:
    e = 10 ** math.floor(math.log10(max(x, 1e-9)))
    return next(k * e for k in (1, 2, 2.5, 5, 10) if x <= k * e)


def _cardinal(a: float) -> str:
    nombres = ["N", "NE", "E", "SE", "S", "SO", "O", "NO"]
    return nombres[int(((a % 360) + 22.5) // 45) % 8]


def _campo_buzamiento(medidas, buzamientos, tramos, cubre, az, largo):
    """Buzamiento aparente con signo (+ baja hacia A') a lo largo de la sección, suavizado: (x, grados) o None.
    Entre un flanco y otro pasa por cero: así se dibujan los pliegues."""
    xs, th = [], []
    for m in medidas:
        xs.append(m["x"])
        th.append(m["sentido"] * m["aparente"])
    if buzamientos:  # el buzamiento indicado por unidad vale en el centro de cada afloramiento sin medidas cerca
        for d0, d1, u in tramos:
            if u in buzamientos and u not in cubre:
                xm = (d0 + d1) / 2
                if not any(abs(x - xm) < largo * 0.05 for x in xs):
                    ap, sentido = buzamiento_aparente(buzamientos[u][0], buzamientos[u][1], az)
                    xs.append(xm)
                    th.append(sentido * ap)
    if not xs:
        return None
    xs, th = np.asarray(xs, float), np.asarray(th, float)
    malla = np.linspace(0, largo, 600)
    if len(xs) == 1:
        return malla, np.full_like(malla, th[0])
    sigma = max(400.0, largo / 60)
    w = np.exp(-0.5 * ((malla[:, None] - xs[None, :]) / sigma) ** 2) + 1e-12
    # se promedia la pendiente (tangente) y no el ángulo: en la charnela de un pliegue se acerca a 0
    t = (w * np.tan(np.radians(np.clip(th, -85, 85)))).sum(1) / w.sum(1)
    return malla, np.degrees(np.arctan(t))


def _columna(nombres, cubre, ficha, columna, espesores):
    """Columna estratigráfica de la más joven a la más antigua: [(unidad, techo, base)] en metros de espesor acumulado.
    Orden: el indicado o por edad (máxima y luego mínima); espesor: el indicado, el de la capa o 300 m supuestos."""
    capas = [u for u in nombres if u not in cubre and u != "Sin unidad" and familia(u) != "intrusivo"]
    if columna:
        capas = [u for u in columna if u in capas] + [u for u in capas if u not in columna]
    else:

        def edad(u):
            f = ficha.get(u) or {}
            e = f.get("edad") if f.get("edad") is not None else ORDEN_FAMILIAS.index(familia(u)) * 100.0
            return (e, f.get("edad_min") or 0.0)

        capas.sort(key=edad)
    pila, techo, supuestos = [], 0.0, []
    for u in capas:
        e = (espesores or {}).get(u) or (ficha.get(u) or {}).get("espesor")
        if not e:
            e = 300.0
            supuestos.append(u)
        pila.append((u, techo, techo + float(e)))
        techo += float(e)
    return pila, supuestos


def _malla_estratigrafica(X, Z, dist, cota, tramos, cubre, nombres, campo, largo, pila):
    """Unidad de cada celda (z, x) con la columna estratigráfica: la geología de superficie fija la posición en la
    columna (S) y, bajando una altura h, se atraviesa h·cos(buzamiento) de espesor (capas paralelas). Así aparecen en
    profundidad las unidades más antiguas aunque no afloren en la línea. Los intrusivos bajan como cuerpos verticales."""
    pos = {u: (t, b) for u, t, b in pila}
    roca = [[d0, d1, u] for d0, d1, u in tramos if u not in cubre and u != "Sin unidad"]
    # se unen los afloramientos muy angostos al vecino (ruido del mapa)
    minimo = max(150.0, largo * 0.004)
    while len(roca) > 1:
        k = min(range(len(roca)), key=lambda q: roca[q][1] - roca[q][0])
        if roca[k][1] - roca[k][0] >= minimo:
            break
        v = k - 1 if k > 0 and (k == len(roca) - 1 or roca[k - 1][1] - roca[k - 1][0] >= roca[k + 1][1] - roca[k + 1][0]) else k + 1
        roca[v][0], roca[v][1] = min(roca[v][0], roca[k][0]), max(roca[v][1], roca[k][1])
        del roca[k]
        fusion = [roca[0]]
        for t in roca[1:]:
            if t[2] == fusion[-1][2]:
                fusion[-1][1] = t[1]
            else:
                fusion.append(t)
        roca = fusion
    # posición estratigráfica en superficie: exacta en los contactos y lineal dentro de cada afloramiento
    xs_s, ss = [], []
    capas = [t for t in roca if t[2] in pos]
    for k, (d0, d1, u) in enumerate(capas):
        techo, base = pos[u]
        bordes = []
        for vecino in (capas[k - 1] if k > 0 else None, capas[k + 1] if k + 1 < len(capas) else None):
            if vecino is None:
                bordes.append(None)
                continue
            tv, bv = pos[vecino[2]]
            bordes.append(base if tv >= base else techo if bv <= techo else (techo + base) / 2)
        izq, der = bordes
        medio = (techo + base) / 2
        if izq is None and der is None:
            izq = der = medio
        izq = medio if izq is None else izq
        der = medio if der is None else der
        if izq == der:  # mismo borde a ambos lados (charnela dentro de la unidad): se adentra hasta el medio
            xs_s += [d0, (d0 + d1) / 2, d1]
            ss += [izq, medio, der]
        else:
            xs_s += [d0, d1]
            ss += [izq, der]
    topo = np.interp(X, dist, cota)
    th = np.interp(X, *campo)
    S = np.interp(X, xs_s, ss) if xs_s else np.zeros_like(X)
    paso = X[1] - X[0]
    r = max(1, int(round(max(120.0, largo * 0.004) / paso)))  # suaviza los saltos bruscos de posición
    nucleo = np.exp(-0.5 * (np.arange(-3 * r, 3 * r + 1) / r) ** 2)
    S = np.convolve(np.pad(S, 3 * r, mode="edge"), nucleo / nucleo.sum(), mode="valid")
    D = S[None, :] + (topo[None, :] - Z[:, None]) * np.cos(np.radians(th))[None, :]
    cod = np.full(D.shape, np.nan)
    techos = np.array([t for _, t, _ in pila])
    bases = np.array([b for _, _, b in pila])
    if len(pila):
        k = np.searchsorted(bases, D, side="right")
        idx = np.array([nombres.index(u) for u, _, _ in pila] + [-1])
        cod = idx[np.clip(k, 0, len(pila))].astype(float)
        if (k >= len(pila)).any():
            if "Más antiguo, sin datos" not in nombres:
                nombres.append("Más antiguo, sin datos")
            cod[k >= len(pila)] = nombres.index("Más antiguo, sin datos")
        cod[D < techos[0]] = idx[0]
    # intrusivos: cuerpos verticales bajo su afloramiento
    for d0, d1, u in roca:
        if familia(u) == "intrusivo":
            cod[:, (X >= d0) & (X <= d1)] = nombres.index(u)
    return cod


def _rumbo_local(linea, punto) -> float:
    """Rumbo (0-180) de una línea cerca de un punto."""
    d = linea.project(punto)
    a, b = linea.interpolate(max(0.0, d - 50)), linea.interpolate(min(linea.length, d + 50))
    return azimut((a.x, a.y), (b.x, b.y)) % 180


def _perpendicular_mas_cercana(rumbo: float, hacia: float) -> float:
    """De las dos direcciones perpendiculares al rumbo, la más cercana a 'hacia'."""
    op = [(rumbo + 90) % 360, (rumbo + 270) % 360]
    return min(op, key=lambda d: abs((d - hacia + 180) % 360 - 180))


def seccion(
    dem: str,
    puntos: list[list[float]],
    geologia: str,
    campo_geologia: str,
    crs: str = "EPSG:4326",
    estructuras: str | None = None,
    campo_buzamiento: str | None = None,
    campo_direccion: str | None = None,
    campo_rumbo: str | None = None,
    buzamientos: dict[str, list[float]] | None = None,
    fallas: str | None = None,
    ancho_banda: float = 1000.0,
    profundidad: float | None = None,
    exageracion: float = 1.0,
    colores: dict[str, str] | None = None,
    titulo: str | None = None,
    salida: str | None = None,
    cobertura: list[str] | None = None,
    espesor_cobertura: float = 40.0,
    pliegues: str | None = None,
    lugares: list[str] | None = None,
    campo_litologia: str | None = None,
    campo_nombre: str | None = None,
    fuente: str | None = None,
    columna: list[str] | None = None,
    espesores: dict[str, float] | None = None,
) -> dict:
    import geopandas as gpd
    import matplotlib
    import pandas as pd
    import rasterio
    from shapely.geometry import LineString

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import ListedColormap

    if not puntos or len(puntos) != 2:
        raise ValueError("Indica los extremos de la sección: puntos = [[x, y] de A, [x, y] de A'] (en crs)")
    linea = gpd.GeoDataFrame(geometry=[LineString([(float(x), float(y)) for x, y, *_ in puntos])], crs=crs)
    lm, crs_m = a_metros(linea)
    sec = lm.geometry.iloc[0]
    az = azimut(sec.coords[0], sec.coords[-1])
    largo = sec.length
    n = 500
    dist = np.linspace(0, largo, n)
    pts = gpd.GeoSeries([sec.interpolate(d) for d in dist], crs=crs_m)

    # ---------------------------------------------------------------- topografía
    with rasterio.open(Path(dem).expanduser()) as src:
        muestras = list(src.sample([(p.x, p.y) for p in pts.to_crs(src.crs)], masked=True))
        cota = np.array([np.nan if np.ma.is_masked(v[0]) else float(v[0]) for v in muestras])
        if src.nodata is not None:
            cota = np.where(cota == src.nodata, np.nan, cota)
    if not np.isfinite(cota).any():
        raise ValueError("La sección cae fuera del DEM")
    cota = np.where(np.isfinite(cota), cota, np.nanmin(cota))

    # ---------------------------------------------------------------- unidades en superficie
    geo = leer_capa(geologia).to_crs(crs_m)
    if campo_geologia not in geo.columns:
        raise KeyError(f"No existe '{campo_geologia}'. Campos: {[c for c in geo.columns if c != 'geometry']}")
    j = gpd.sjoin(gpd.GeoDataFrame(geometry=pts, crs=crs_m), geo[[campo_geologia, "geometry"]], how="left", predicate="within")
    j = j[~j.index.duplicated(keep="first")]
    unidad = [str(u) if u is not None and u == u else "Sin unidad" for u in j[campo_geologia].tolist()]
    tramos = []  # (desde, hasta, unidad)
    ini = 0
    for i in range(1, n + 1):
        if i == n or unidad[i] != unidad[ini]:
            tramos.append((float(dist[ini]), float(dist[min(i, n - 1)]), unidad[ini]))
            ini = i
    nombres = list(dict.fromkeys(t[2] for t in tramos))
    por_edad = color_por_edad(nombres)
    # lo que dice la capa de cada unidad: color oficial, nombre, litología y edad
    cols = list(geo.columns)
    c_lito = campo_litologia or _campo(cols, ["lito1", "litologia", "litología", "lithology", "lito"])
    c_nom = campo_nombre or _campo(cols, ["unidad", "nombre", "formacion", "formación", "name"])
    if c_nom == campo_geologia:
        c_nom = None
    c_color = _campo(cols, ["color_oficial"])
    c_edad = _campo(cols, ["e_max_ma", "edad_ma", "edad_max"])
    c_sis = _campo(cols, ["sistema_max", "sistema"])
    c_esp = [c for c in (_campo(cols, ["grosor_m"]), _campo(cols, ["grosor_i"]), _campo(cols, ["espesor", "espesor_m", "potencia"])) if c]
    c_emin = _campo(cols, ["e_min_ma", "edad_min"])
    ficha: dict[str, dict] = {}
    for u, grupo in geo.groupby(campo_geologia):

        def moda(c, g=grupo):
            if not c:
                return None
            v = g[c].dropna()
            return v.mode().iloc[0] if len(v) else None

        edad = None
        if c_edad:
            with __import__("contextlib").suppress(TypeError, ValueError):
                edad = float(grupo[c_edad].astype(float).median())
        esp = None
        for c in c_esp:
            v = pd.to_numeric(grupo[c].astype(str).str.extract(r"(\d+(?:[.,]\d+)?)")[0].str.replace(",", "."), errors="coerce")
            if v.notna().any():
                esp = float(v.median())
                break
        edad_min = None
        if c_emin:
            with __import__("contextlib").suppress(TypeError, ValueError):
                edad_min = float(grupo[c_emin].astype(float).median())
        ficha[str(u)] = {"color": moda(c_color), "nombre": moda(c_nom), "lito": moda(c_lito), "edad": edad, "edad_min": edad_min,
                         "sistema": moda(c_sis), "espesor": esp}  # fmt: skip
    color = {
        u: (colores or {}).get(u) or (ficha.get(u) or {}).get("color") or ("#e5e5e5" if u == "Sin unidad" else por_edad[u]) for u in nombres
    }
    cubre = set(cobertura) if cobertura is not None else {u for u in nombres if es_cobertura(u) or u == "Sin unidad"}

    # ---------------------------------------------------------------- datos estructurales cerca de la línea
    medidas = []
    if estructuras:
        e = leer_capa(estructuras).to_crs(crs_m)
        cb = campo_buzamiento or _campo(e.columns, ["buzamiento", "buz", "dip", "buzam"])
        cd = campo_direccion or _campo(e.columns, ["direccion", "dir_buz", "dip_dir", "dipdir", "azimut", "az_buz", "direccion_buzamiento"])
        cr = campo_rumbo or _campo(e.columns, ["rumbo", "strike"])
        if not cb or not (cd or cr):
            raise KeyError(
                f"Indica campo_buzamiento y campo_direccion (o campo_rumbo). Campos: {[c for c in e.columns if c != 'geometry']}"
            )
        c_tipo = _campo(e.columns, ["tipo_dato_estructural", "tipo_dato", "tipo_estructura"])
        for _, f in e.iterrows():
            dmin = f.geometry.distance(sec)
            if dmin > ancho_banda:
                continue
            if c_tipo:  # GEOCATMIN: 201-207 son estratos; diaclasas, diques y fallas no sirven para los contactos
                with __import__("contextlib").suppress(TypeError, ValueError):
                    if not 201 <= int(float(f[c_tipo])) <= 207:
                        continue
            try:
                buz = float(f[cb])
                dd = direccion_grados(f[cd]) if cd else (float(f[cr]) + 90) % 360  # rumbo con la regla de la mano derecha
                if dd is None:
                    continue
            except (TypeError, ValueError):
                continue
            ap, sentido = buzamiento_aparente(buz, dd, az)
            medidas.append({"x": sec.project(f.geometry), "buz": buz, "dir": dd, "aparente": ap, "sentido": sentido})

    def buz_para(x, u_izq, u_der):
        if medidas:
            m = min(medidas, key=lambda q: abs(q["x"] - x))
            if abs(m["x"] - x) <= max(ancho_banda * 3, largo * 0.15):
                return m["aparente"], m["sentido"], f"medida a {abs(m['x'] - x):.0f} m"
        for u in (u_der, u_izq):
            if buzamientos and u in buzamientos:
                ap, sentido = buzamiento_aparente(buzamientos[u][0], buzamientos[u][1], az)
                return ap, sentido, f"indicado para {u}"
        return 90.0, 1, "sin dato (vertical)"

    # ---------------------------------------------------------------- contactos de roca (la cobertura no se proyecta)
    roca = []
    hueco = None
    for d0, d1, u in tramos:
        if u in cubre:
            hueco = d0 if hueco is None else hueco
            continue
        roca.append({"d0": d0, "d1": d1, "u": u, "hueco": hueco})
        hueco = None
    contactos = []
    for k in range(1, len(roca)):
        r0, r1 = roca[k - 1], roca[k]
        if r0["u"] == r1["u"]:
            continue
        inferido = r1["hueco"] is not None
        x = (r0["d1"] + r1["d0"]) / 2 if inferido else r1["d0"]
        ap, sentido, origen = buz_para(x, r0["u"], r1["u"])
        contactos.append(
            {
                "x": x,
                "z": float(np.interp(x, dist, cota)),
                "aparente": ap,
                "sentido": sentido,
                "izq": r0["u"],
                "der": r1["u"],
                "origen": origen + (", inferido bajo cobertura" if inferido else ""),
            }
        )
    secuencia = ([roca[0]["u"]] + [c["der"] for c in contactos]) if roca else []

    # ---------------------------------------------------------------- fallas que corta
    cortes_falla = []
    if fallas:
        fl = leer_capa(fallas).to_crs(crs_m)
        cfb = _campo(fl.columns, ["buzamiento", "buz", "dip"])
        cfd = _campo(fl.columns, ["direccion", "dir_buz", "dip_dir", "azimut"])
        cfn = _campo(fl.columns, ["nombre", "name", "descrip"])
        campos_tipo = (_campo(fl.columns, ["tipo", "codi"]), _campo(fl.columns, ["cinematica", "cinemática", "movimiento"]))
        cfv = _campo(fl.columns, ["vergencia"])
        for _, f in fl.iterrows():
            inter = f.geometry.intersection(sec)
            if inter.is_empty:
                continue
            for p in getattr(inter, "geoms", [inter]):
                if p.geom_type != "Point":
                    continue
                x = sec.project(p)
                cin, buz_tipico = tipo_falla(f, campos_tipo)
                dd = direccion_grados(f[cfd]) if cfd else None
                con_buz = cfb and dd is not None and f[cfb] == f[cfb]
                if con_buz:
                    ap, sentido = buzamiento_aparente(float(f[cfb]), dd, az)
                    origen = "medido"
                else:
                    # sin buzamiento: el típico de su tipo; una falla inversa buza al lado contrario de su vergencia
                    rumbo = _rumbo_local(f.geometry, p)
                    v = VERGENCIAS.get(str(f[cfv]).split(".")[0]) if cfv else None
                    if v is not None and cin == "inversa":
                        dd = (v + 180) % 360
                    elif v is not None:
                        dd = v
                    else:
                        dd = (rumbo + 90) % 360
                    dd = _perpendicular_mas_cercana(rumbo, dd)
                    ap, sentido = buzamiento_aparente(buz_tipico, dd, az)
                    origen = "supuesto"
                nombre = str(f[cfn]) if cfn and f[cfn] == f[cfn] and str(f[cfn]).strip() not in ("", "None", "<Null>") else ""
                cortes_falla.append(
                    {
                        "x": x,
                        "z": float(np.interp(x, dist, cota)),
                        "aparente": ap,
                        "sentido": sentido,
                        "nombre": nombre or "Falla",
                        "tipo": cin,
                        "origen": origen,
                    }
                )

    # ---------------------------------------------------------------- ejes de pliegues que corta
    cortes_pliegue = []
    if pliegues:
        pl = leer_capa(pliegues).to_crs(crs_m)
        cpt = [_campo(pl.columns, ["tipo", "codi"]), _campo(pl.columns, ["descrip", "nombre_tipo"])]
        cpn = _campo(pl.columns, ["nombre", "name"])
        for _, f in pl.iterrows():
            inter = f.geometry.intersection(sec)
            for q in getattr(inter, "geoms", [inter]) if not inter.is_empty else []:
                if q.geom_type == "Point":
                    nom = str(f[cpn]) if cpn and f[cpn] == f[cpn] and str(f[cpn]).strip() not in ("", "None", "<Null>") else ""
                    cortes_pliegue.append({"x": sec.project(q), "tipo": tipo_pliegue(f, cpt) or "Pliegue", "nombre": nom})

    # ---------------------------------------------------------------- ríos, poblados y cerros que cruza (arriba del perfil)
    rotulos = []
    for ruta in lugares or []:
        lg = leer_capa(ruta).to_crs(crs_m)
        cn = _campo(lg.columns, ["name", "nombre", "nombre_rio", "nomb_rio", "toponimo", "nom_ccpp"])
        if not cn:
            continue
        for _, f in lg.iterrows():
            nom = f[cn]
            if nom is None or nom != nom or not str(nom).strip():
                continue
            g = f.geometry
            if g.geom_type in ("Point", "MultiPoint"):
                if g.distance(sec) <= ancho_banda:
                    rotulos.append((sec.project(g.centroid), str(nom)))
            else:
                inter = g.intersection(sec)
                for q in getattr(inter, "geoms", [inter]) if not inter.is_empty else []:
                    if q.geom_type == "Point":
                        rotulos.append((sec.project(q), str(nom)))
    rotulos.sort()
    elegidos: list[tuple[float, str]] = []
    for x, nom in rotulos:  # sin amontonar: al menos 3 % del largo entre rótulos y sin repetir nombres seguidos
        if x < largo * 0.025 or x > largo * 0.975:
            continue
        if elegidos and (x - elegidos[-1][0] < largo * 0.03 or nom == elegidos[-1][1]):
            continue
        elegidos.append((x, nom))

    # ---------------------------------------------------------------- malla distancia x cota
    zmax, zmin = float(cota.max()), float(cota.min())
    prof = float(profundidad) if profundidad else float(max(300.0, min(3000.0, round(max(largo * 0.06, (zmax - zmin) * 1.5), -2))))
    zbase = zmin - prof
    nx, nz = 1400, 520
    X = np.linspace(0, largo, nx)
    Z = np.linspace(zbase, zmax, nz)
    campo_buz = _campo_buzamiento(medidas, buzamientos, tramos, cubre, az, largo)
    pila, supuestos = [], []
    if secuencia and campo_buz is not None:
        # dominios de buzamiento: cada punto en profundidad toma la unidad del afloramiento del que sale la capa,
        # siguiendo el buzamiento (aparente, con signo) interpolado a lo largo de la sección
        pila, supuestos = _columna(nombres, cubre, ficha, columna, espesores)
        cod = _malla_estratigrafica(X, Z, dist, cota, tramos, cubre, nombres, campo_buz, largo, pila)
        if "Más antiguo, sin datos" in nombres:
            color["Más antiguo, sin datos"] = "#d9d9d9"
        for c in contactos:
            th = float(np.interp(c["x"], *campo_buz))
            c["aparente"], c["sentido"] = max(abs(th), 1.0), (1 if th >= 0 else -1)
            if not c["origen"].startswith("medida"):
                c["origen"] = "interpolado entre medidas" + (", inferido bajo cobertura" if "inferido" in c["origen"] else "")
    elif secuencia:
        idx = np.zeros((nz, nx), dtype=int)
        for c in contactos:
            idx += X[None, :] > _borde(c, Z)[:, None]
        cod = np.array([nombres.index(u) for u in secuencia], dtype=float)[np.clip(idx, 0, len(secuencia) - 1)]
    else:  # toda la línea está cubierta: roca desconocida debajo
        nombres.append("Roca sin datos")
        color["Roca sin datos"] = "#d9d9d9"
        cod = np.full((nz, nx), float(len(nombres) - 1))
    topo_x = np.interp(X, dist, cota)
    esp = float(espesor_cobertura) * max(1.0, (zmax - zbase) / 1500)
    sup = [next((u for d0, d1, u in tramos if d0 <= x <= d1), tramos[-1][2]) for x in X]
    for k, u in enumerate(sup):
        if u in cubre:
            cod[(Z <= topo_x[k]) & (Z >= topo_x[k] - esp), k] = nombres.index(u)
    cod[Z[:, None] > topo_x[None, :]] = np.nan

    # ---------------------------------------------------------------- dibujo (la exageración se respeta)
    from matplotlib.lines import Line2D
    from matplotlib.patches import Rectangle

    plt.rcParams.update(
        {
            "font.family": ["Arial", "DejaVu Sans"],
            "font.size": 9,
            "hatch.color": "#3a3a3a",
            "hatch.linewidth": 0.35,
            "axes.linewidth": 0.9,
            "svg.fonttype": "none",  # textos editables en el SVG
        }
    )
    tinta, gris, rojo, azul = "#111111", "#555555", "#b5121b", "#0b3d91"
    ztop = zmax + (zmax - zbase) * 0.22
    ancho_ax = 13.0
    alto_ax = min(6.2, max(1.8, ancho_ax * (ztop - zbase) * exageracion / largo))
    exag_real = alto_ax * largo / (ancho_ax * (ztop - zbase))
    unidades = [u for u in nombres if u != "Sin unidad"]

    def clave_edad(u):
        f_ = ficha.get(u) or {}
        fam = familia(u)
        return (fam == "intrusivo", f_["edad"] if f_.get("edad") is not None else ORDEN_FAMILIAS.index(fam) * 100.0, u)

    def grupo_de(u):
        f_ = ficha.get(u) or {}
        return "Rocas intrusivas" if familia(u) == "intrusivo" else (f_.get("sistema") or SISTEMAS.get(familia(u), "Otras"))

    entradas = []
    for u in sorted(unidades, key=clave_edad):
        if not any(e[0] == "h" and e[1] == grupo_de(u) for e in entradas):
            entradas.append(("h", grupo_de(u)))
        entradas.append(("u", u))
    filas_col = max(1, math.ceil(len(entradas) / 3))
    for _ in range(3):
        k = 0
        while k < len(entradas):
            if entradas[k][0] == "h" and (k % filas_col) == filas_col - 1:
                entradas.insert(k, ("vacio", ""))
            k += 1
        nuevas = max(1, math.ceil(len(entradas) / 3))
        if nuevas == filas_col:
            break
        filas_col = nuevas
        entradas = [e for e in entradas if e[0] != "vacio"]
    alto_ley = 0.5 + 0.2 * filas_col
    W_fig, H_fig = 16.5, alto_ax + alto_ley + 2.3
    fig = plt.figure(figsize=(W_fig, H_fig), dpi=200)
    izq, abajo = 1.15 / W_fig, (alto_ley + 1.0) / H_fig
    ax = fig.add_axes([izq, abajo, ancho_ax / W_fig, alto_ax / H_fig])
    km = X / 1000
    ax.imshow(
        np.ma.masked_invalid(cod),
        extent=[0, largo / 1000, zbase, zmax],
        origin="lower",
        cmap=ListedColormap([color[u] for u in nombres]),
        vmin=-0.5,
        vmax=len(nombres) - 0.5,
        aspect="auto",
        interpolation="nearest",
        zorder=1,
    )
    # tramas por litología (contorno de cada unidad en la malla)
    tramas = {u: trama((ficha.get(u) or {}).get("lito") or u) for u in nombres}
    for k, u in enumerate(nombres):
        if not tramas.get(u):
            continue
        mascara = np.where(np.isfinite(cod) & (cod == k), 1.0, 0.0)
        if mascara.any():
            ax.contourf(km, Z, mascara, levels=[0.5, 1.5], colors="none", hatches=[tramas[u]], zorder=2)
    # contactos: los bordes entre unidades de la malla
    if campo_buz is not None:
        for k in range(len(nombres)):
            mascara = np.where(np.isfinite(cod) & (cod == k), 1.0, 0.0)
            if mascara.any() and mascara.min() == 0:
                ax.contour(km, Z, mascara, levels=[0.5], colors=tinta, linewidths=0.55, zorder=3)
    else:  # sin buzamientos: verticales y discontinuos (FGDC: inferidos)
        for c in contactos:
            zz = np.array([c["z"], zbase])
            punteado = c["origen"].startswith("sin dato") or "inferido" in c["origen"]
            ax.plot(_borde(c, zz) / 1000, zz, color=tinta, linewidth=0.7, linestyle=(0, (5, 3)) if punteado else "-", zorder=3)
    # fallas: trazo grueso, medias flechas (inversa/normal) o símbolos de rumbo
    for f in cortes_falla:
        zz = np.linspace(f["z"], zbase, 40)
        xx = _borde(f, zz) / 1000
        ax.plot(xx, zz, color=rojo, linewidth=2.0, linestyle="-" if f["origen"] == "medido" else (0, (8, 3)), zorder=4)
        d = largo / 1000 * 0.009
        if f["tipo"] in ("inversa", "normal"):
            arriba = f["tipo"] == "inversa"  # el bloque colgante sube en una inversa y baja en una normal
            for lado in (1, -1):
                colgante = lado == f["sentido"]
                sube = arriba if colgante else not arriba
                i0, i1 = (26, 18) if sube else (18, 26)
                ax.annotate(
                    "",
                    xy=(xx[i1] + lado * d, zz[i1]),
                    xytext=(xx[i0] + lado * d, zz[i0]),
                    arrowprops={"arrowstyle": "-|>", "color": rojo, "lw": 1.1, "shrinkA": 0, "shrinkB": 0},
                    zorder=5,
                )
        elif f["tipo"] in ("dextral", "sinestral"):
            # vista hacia la sección: en una dextral el bloque de A' se aleja y el de A se acerca
            aleja_derecha = f["tipo"] == "dextral"
            zm = zz[10]
            for lado in (1, -1):
                se_aleja = (lado == 1) == aleja_derecha
                x0 = float(np.interp(zm, zz[::-1], xx[::-1])) + lado * d * 1.4
                ax.plot(x0, zm, marker="o", ms=7, mfc="white", mec=rojo, mew=1.1, zorder=5)
                ax.plot(x0, zm, marker="x" if se_aleja else ".", ms=4.5 if se_aleja else 4, color=rojo, mew=1.1, zorder=6)
    ax.fill_between(dist / 1000, cota, ztop, color="white", zorder=6)
    ax.plot(dist / 1000, cota, color=tinta, linewidth=1.4, zorder=7)
    # nivel del mar
    if zbase < 0 < ztop:
        ax.axhline(0, color=azul, linewidth=0.6, linestyle=(0, (6, 3)), zorder=3)
        ax.text(largo / 1000 * 0.005, 0, " Nivel del mar", va="bottom", fontsize=7, color=azul, zorder=8)
    # ejes de pliegues: traza axial y flechas que se abren (anticlinal) o se cierran (sinclinal)
    for p_ in cortes_pliegue:
        xk, zt = p_["x"] / 1000, float(np.interp(p_["x"], dist, cota))
        ax.plot([xk, xk], [zt, zt - (zt - zbase) * 0.45], color="#6a1b9a", linewidth=1.0, linestyle=(0, (2, 2)), zorder=4)
        y = zt + (ztop - zmax) * 0.28
        d = largo / 1000 * 0.012
        abre = p_["tipo"] == "Anticlinal"
        for lado in (1, -1):
            ax.annotate(
                "",
                xy=(xk + lado * d * (1.0 if abre else 0.15), y),
                xytext=(xk + lado * d * (0.15 if abre else 1.0), y),
                arrowprops={"arrowstyle": "-|>", "color": "#6a1b9a", "lw": 1.0},
                zorder=8,
            )
    # códigos de las unidades dentro de la sección (donde cada una es más gruesa)
    cubiertas = set(cubre) | {"Sin unidad"}
    puestos: list[tuple[float, float]] = []
    for k, u in enumerate(nombres):
        if u in cubiertas:
            continue
        m = np.isfinite(cod) & (cod == k)
        n_col = m.sum(0)
        if n_col.max() < 6:
            continue
        n_col[: int(nx * 0.05)] = 0  # nada pegado a los bordes
        n_col[int(nx * 0.95) :] = 0
        for tramo_x in (slice(0, nx // 2), slice(nx // 2, nx)) if m.sum() > nx * 10 else (slice(0, nx),):
            sub = n_col[tramo_x]
            if sub.max() < 6:
                continue
            c = (tramo_x.start or 0) + int(np.argmax(sub))
            zz = Z[m[:, c]]
            zc = float(np.median(zz))
            if any(abs(km[c] - a_) < largo / 1000 * 0.06 and abs(zc - b_) < (ztop - zbase) * 0.07 for a_, b_ in puestos):
                continue
            puestos.append((km[c], zc))
            ax.text(km[c], zc, u, ha="center", va="center", fontsize=7.3, fontweight="bold", color=tinta,
                    zorder=8, bbox={"boxstyle": "square,pad=0.12", "fc": "white", "ec": "none", "alpha": 0.78})  # fmt: skip
    # medidas de buzamiento sobre el perfil
    rotulados: list[float] = []
    for m in medidas:
        zt = float(np.interp(m["x"], dist, cota))
        ls = largo * 0.011
        dx = m["sentido"] * ls * math.cos(math.radians(m["aparente"]))
        dz = -ls * math.sin(math.radians(m["aparente"])) * exag_real
        ax.plot([(m["x"] - dx) / 1000, (m["x"] + dx) / 1000], [zt - dz, zt + dz], color=azul, linewidth=1.3, zorder=8)
        if all(abs(m["x"] - x_) > largo * 0.02 for x_ in rotulados):
            rotulados.append(m["x"])
            ax.text(m["x"] / 1000, zt + (ztop - zmax) * 0.08, f"{m['buz']:.0f}°", ha="center", fontsize=6.5, color=azul, zorder=8)
    # fallas: nombre arriba
    for f in cortes_falla:
        ax.text(f["x"] / 1000, f["z"] + (ztop - zmax) * 0.08, "F" if f["nombre"] == "Falla" else f["nombre"], ha="center",
                fontsize=7, color=rojo, fontweight="bold", zorder=8)  # fmt: skip
    # ríos, poblados y cerros: rótulo vertical con su marca
    for x, nom in elegidos:
        zt = float(np.interp(x, dist, cota))
        y0 = zt + (ztop - zmax) * 0.32
        ax.plot([x / 1000, x / 1000], [zt + (ztop - zmax) * 0.03, y0 - (ztop - zmax) * 0.04], color=gris, linewidth=0.5, zorder=8)
        ax.text(x / 1000, y0, nom, rotation=90, ha="center", va="bottom", fontsize=6.5, color=gris, fontstyle="italic", zorder=8)
    # marco, cotas a ambos lados y distancia
    ax.set_xlim(0, largo / 1000)
    ax.set_ylim(zbase, ztop)
    paso_z = _paso_redondo((ztop - zbase) / 6)
    ticks = np.arange(math.ceil(zbase / paso_z) * paso_z, zmax + paso_z * 0.5, paso_z)
    ax.set_yticks(ticks)
    ax.tick_params(direction="in", length=4, labelsize=8, right=True, labelright=True, top=False)
    ax.set_ylabel("Cota (m s. n. m.)", fontsize=8.5)
    ax.set_xlabel("Distancia (km)", fontsize=8.5)
    for lado in ("top", "right", "left", "bottom"):
        ax.spines[lado].set_visible(True)
    # extremos A y A' con su orientación
    ori_a, ori_b = _cardinal((az + 180) % 360), _cardinal(az)
    for x, letra, ori, ha in ((0, "A", ori_a, "left"), (largo / 1000, "A'", ori_b, "right")):
        ax.text(x, ztop, f" {letra} ", ha=ha, va="bottom", fontsize=13, fontweight="bold", color="white",
                bbox={"boxstyle": "square,pad=0.25", "fc": tinta, "ec": tinta}, zorder=9)  # fmt: skip
        ax.text(x + (0.045 if ha == "left" else -0.045) * largo / 1000, ztop, ori, ha=ha, va="bottom", fontsize=10,
                fontweight="bold", color=tinta)  # fmt: skip
    # título
    fig.text(izq, 1 - 0.38 / H_fig, titulo or "Sección geológica A-A'", fontsize=15, fontweight="bold", color=tinta, va="top")
    fig.text(izq, 1 - 0.72 / H_fig, f"Rumbo {rumbo_texto(az)}     Longitud {largo / 1000:.1f} km     Exageración vertical "
             f"{exag_real:.1f}x".replace(".", ","), fontsize=9, color=gris, va="top")  # fmt: skip
    # escala gráfica (debajo del eje, a la derecha)
    paso_km = _paso_redondo(largo / 1000 / 16)
    tramo = paso_km * 1000 / largo * ancho_ax / W_fig
    xe, ye = izq + ancho_ax / W_fig - 4 * tramo, abajo - 0.66 / H_fig
    for i in range(4):
        fig.patches.append(Rectangle((xe + i * tramo, ye), tramo, 0.065 / H_fig, transform=fig.transFigure,
                                     fc=tinta if i % 2 == 0 else "white", ec=tinta, lw=0.7))  # fmt: skip
    for i in range(5):
        fig.text(xe + i * tramo, ye + 0.09 / H_fig, f"{i * paso_km:g}".replace(".", ","), ha="center", fontsize=7)
    fig.text(xe + 4 * tramo + 0.005, ye, "km", fontsize=7, va="bottom")
    # leyenda de unidades por edad, agrupada por sistema, y leyenda de símbolos
    y_ley = (alto_ley + 0.2) / H_fig
    fig.text(izq, y_ley, "UNIDADES", fontsize=9, fontweight="bold", color=tinta)
    col_w, fila = 0.255, 0.2 / H_fig
    for k, (tipo, v) in enumerate(entradas):
        col, fil = divmod(k, filas_col)
        x0 = izq + col * col_w
        y0 = y_ley - (fil + 1) * fila - 0.06 / H_fig
        if tipo == "vacio":
            continue
        if tipo == "h":
            fig.text(x0, y0 + fila * 0.2, str(v).upper(), fontsize=6.8, color=gris, fontweight="bold")
            continue
        u, f_ = v, ficha.get(v) or {}
        fig.patches.append(Rectangle((x0, y0), 0.028, fila * 0.72, transform=fig.transFigure, fc=color[u], ec=tinta, lw=0.6,
                                     hatch=tramas.get(u) or None))  # fmt: skip
        fig.text(x0 + 0.033, y0 + fila * 0.36, u, fontsize=7.3, fontweight="bold", va="center")
        descr = ", ".join(str(t) for t in (f_.get("nombre"), f_.get("lito")) if t and str(t) not in ("nan", "<Null>", "NN"))
        fig.text(x0 + 0.072, y0 + fila * 0.36, descr if len(descr) <= 70 else descr[:68] + "…", fontsize=6.4, color="#333333",
                 va="center")  # fmt: skip
    simbolos = [
        (Line2D([], [], color=tinta, lw=0.8), "Contacto"),
        (Line2D([], [], color=tinta, lw=0.8, ls=(0, (5, 3))), "Contacto inferido o sin dato"),
    ]
    if cortes_falla:
        simbolos.append((Line2D([], [], color=rojo, lw=2), "Falla (discontinua: buzamiento supuesto)"))
    if cortes_pliegue:
        simbolos.append((Line2D([], [], color="#6a1b9a", lw=1, ls=(0, (2, 2))), "Traza axial de pliegue"))
    if medidas:
        simbolos.append((Line2D([], [], color=azul, lw=1.3), "Buzamiento medido (aparente)"))
    fig.legend(handles=[h for h, _ in simbolos], labels=[t for _, t in simbolos], loc="upper left", frameon=False, fontsize=7,
               bbox_to_anchor=(izq + 3 * col_w - 0.005, y_ley + 0.02 / H_fig), title="SÍMBOLOS",
               title_fontproperties={"weight": "bold", "size": 8.5}, alignment="left")  # fmt: skip
    pie = "Sección interpretativa: contactos y fallas proyectados con el buzamiento aparente."
    if fuente:
        pie = f"Fuente: {fuente}.   " + pie
    fig.text(izq, 0.18 / H_fig, pie, fontsize=6.5, color=gris)
    fig.text(1 - 0.35 / W_fig, 0.18 / H_fig, "Chaski GIS by AndeanX", fontsize=6.5, color=gris, ha="right", fontstyle="italic")
    base = str(Path(salida or Path(dem).expanduser().with_name(f"{Path(dem).stem}_seccion")).with_suffix(""))
    png = ruta_libre(base + ".png")
    fig.savefig(png, dpi=200)
    svg = ruta_libre(base + ".svg")
    fig.savefig(svg)
    plt.close(fig)

    tabla = pd.DataFrame(
        [
            {
                "distancia_m": round(c["x"], 1),
                "cota_m": round(c["z"], 1),
                "unidad_izquierda": c["izq"],
                "unidad_derecha": c["der"],
                "buzamiento_aparente": round(c["aparente"], 1),
                "baja_hacia": "A'" if c["sentido"] > 0 else "A",
                "origen": c["origen"],
            }
            for c in contactos
        ],
        columns=["distancia_m", "cota_m", "unidad_izquierda", "unidad_derecha", "buzamiento_aparente", "baja_hacia", "origen"],
    )
    csv = guardar(tabla, base + "_contactos.csv")["guardado"]
    r = {
        "png": str(png),
        "svg": str(svg),
        "csv": csv,
        "longitud_km": round(largo / 1000, 3),
        "rumbo": rumbo_texto(az),
        "azimut": round(az, 1),
        "unidades": [u for u in nombres if u != "Sin unidad"],
        "cobertura": sorted(cubre & set(nombres) - {"Sin unidad"}),
        "contactos": len(contactos),
        "fallas_cortadas": [
            {"distancia_m": round(f["x"], 1), "nombre": f["nombre"], "tipo": f["tipo"] or "sin cinemática", "buzamiento": f["origen"]}
            for f in cortes_falla
        ],
        "pliegues_cortados": [{"distancia_m": round(p_["x"], 1), "tipo": p_["tipo"]} for p_ in cortes_pliegue],
        "lugares_rotulados": [n for _, n in elegidos],
        "columna_usada": [{"unidad": u, "espesor_m": round(b - t)} for u, t, b in (pila if campo_buz is not None and secuencia else [])],
        "espesor_supuesto_300m": supuestos if campo_buz is not None and secuencia else [],
        "medidas_usadas": len(medidas),
        "profundidad_m": prof,
        "exageracion_vertical": round(exag_real, 2),
    }
    if exag_real < exageracion * 0.95:
        r["aviso_exageracion"] = f"Para que entre en la lámina, la exageración quedó en {exag_real:.1f}x"
    sin_dato = sum(1 for c in contactos if c["origen"].startswith("sin dato"))
    if sin_dato:
        r["aviso"] = (
            f"{sin_dato} contactos sin buzamiento: se dibujaron verticales y punteados. Pásame tus medidas (estructuras) "
            "o un buzamiento por unidad (buzamientos={'unidad': [buz, dirección]})"
        )
    return r
