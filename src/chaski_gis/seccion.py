"""Sección geológica interpretativa A-A': topografía del DEM, unidades que corta en superficie, contactos y fallas
proyectados en profundidad con el buzamiento aparente de tus datos estructurales (o de los que indiques por unidad).

Los depósitos cuaternarios van como un manto delgado sobre la roca (no se proyectan en profundidad) y los contactos de
roca que quedan bajo ellos se dibujan como inferidos. Colores por edad del código de la unidad (o los tuyos).
Sale un PNG, un SVG editable (Illustrator, Inkscape) y un CSV con cada contacto. Es una interpretación: revisa los
contactos con tu criterio y tus datos de campo.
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
) -> dict:
    import geopandas as gpd
    import matplotlib
    import pandas as pd
    import rasterio
    from shapely.geometry import LineString

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import ListedColormap
    from matplotlib.patches import Patch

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
    color = {u: (colores or {}).get(u) or ("#e5e5e5" if u == "Sin unidad" else por_edad[u]) for u in nombres}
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
        for _, f in e.iterrows():
            dmin = f.geometry.distance(sec)
            if dmin > ancho_banda:
                continue
            try:
                buz = float(f[cb])
                dd = float(f[cd]) if cd else (float(f[cr]) + 90) % 360  # rumbo con la regla de la mano derecha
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
        cfn = _campo(fl.columns, ["nombre", "name", "descrip", "tipo"])
        for _, f in fl.iterrows():
            inter = f.geometry.intersection(sec)
            if inter.is_empty:
                continue
            for p in getattr(inter, "geoms", [inter]):
                if p.geom_type != "Point":
                    continue
                x = sec.project(p)
                con_buz = cfb and cfd and f[cfb] == f[cfb] and f[cfd] == f[cfd]
                ap, sentido = buzamiento_aparente(float(f[cfb]), float(f[cfd]), az) if con_buz else (90.0, 1)
                cortes_falla.append(
                    {
                        "x": x,
                        "z": float(np.interp(x, dist, cota)),
                        "aparente": ap,
                        "sentido": sentido,
                        "nombre": str(f[cfn]) if cfn else "Falla",
                    }
                )

    # ---------------------------------------------------------------- malla distancia x cota
    zmax, zmin = float(cota.max()), float(cota.min())
    prof = float(profundidad) if profundidad else float(max(300.0, min(3000.0, round(max(largo * 0.06, (zmax - zmin) * 1.5), -2))))
    zbase = zmin - prof
    nx, nz = 900, 360
    X = np.linspace(0, largo, nx)
    Z = np.linspace(zbase, zmax, nz)
    if secuencia:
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
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "axes.spines.top": False, "axes.spines.right": False})
    ztop = zmax + (zmax - zbase) * 0.12
    ancho_ax = 11.5
    alto_ax = min(6.5, max(1.6, ancho_ax * (ztop - zbase) * exageracion / largo))
    exag_real = alto_ax * largo / (ancho_ax * (ztop - zbase))
    fig, ax = plt.subplots(figsize=(13, alto_ax + 2.4), dpi=200)
    ax.imshow(
        np.ma.masked_invalid(cod),
        extent=[0, largo / 1000, zbase, zmax],
        origin="lower",
        cmap=ListedColormap([color[u] for u in nombres]),
        vmin=-0.5,
        vmax=len(nombres) - 0.5,
        aspect="auto",
        interpolation="nearest",
        alpha=0.95,
    )
    for c in contactos:
        zz = np.array([c["z"], zbase])
        punteado = c["origen"].startswith("sin dato") or "inferido" in c["origen"]
        ax.plot(_borde(c, zz) / 1000, zz, color="#1c1c1c", linewidth=0.7, linestyle="--" if punteado else "-")
    for f in cortes_falla:
        zz = np.array([f["z"], zbase])
        ax.plot(_borde(f, zz) / 1000, zz, color="#c1121f", linewidth=2.2)
        ax.annotate(
            "F", (f["x"] / 1000, f["z"]), xytext=(0, 10), textcoords="offset points", ha="center", color="#c1121f", fontweight="bold"
        )
    ax.plot(dist / 1000, cota, color="#111111", linewidth=1.5)
    for d0, d1, u in tramos:
        if (d1 - d0) / largo > 0.06 and u not in cubre:
            xm = (d0 + d1) / 2
            zt = float(np.interp(xm, dist, cota))
            ax.text(
                xm / 1000,
                zt - (zt - zbase) * 0.35,
                u,
                ha="center",
                va="center",
                fontsize=8,
                fontweight="bold",
                color="#1a1a1a",
                bbox={"boxstyle": "round,pad=0.2", "fc": "white", "ec": "none", "alpha": 0.65},
            )
    for m in medidas:
        zt = float(np.interp(m["x"], dist, cota))
        largo_simbolo = largo * 0.012
        dx = m["sentido"] * largo_simbolo * math.cos(math.radians(m["aparente"]))
        dz = -largo_simbolo * math.sin(math.radians(m["aparente"])) * exag_real
        ax.plot([m["x"] / 1000, (m["x"] + dx) / 1000], [zt, zt + dz], color="#003566", linewidth=1.6)
        ax.annotate(
            f"{m['buz']:.0f}°", (m["x"] / 1000, zt), xytext=(0, 6), textcoords="offset points", ha="center", fontsize=7, color="#003566"
        )
    ax.set_xlim(0, largo / 1000)
    ax.set_ylim(zbase, ztop)
    ax.set_xlabel("Distancia (km)")
    ax.set_ylabel("Cota (m s.n.m.)")
    ax.grid(alpha=0.2)
    ax.annotate("A", (0, cota[0]), xytext=(2, 10), textcoords="offset points", fontweight="bold", fontsize=12)
    ax.annotate("A'", (largo / 1000, cota[-1]), xytext=(-2, 10), textcoords="offset points", fontweight="bold", fontsize=12, ha="right")
    ax.set_title(titulo or "Sección geológica A-A'", loc="left", fontweight="bold", pad=16)
    ax.text(
        1.0,
        1.015,
        f"Rumbo {rumbo_texto(az)}    Exageración vertical {exag_real:.1f}x",
        transform=ax.transAxes,
        ha="right",
        fontsize=8,
        color="#444444",
    )
    leyenda = [Patch(color=color[u], label=u) for u in nombres if u != "Sin unidad"][:18]
    if cortes_falla:
        leyenda.append(Patch(color="#c1121f", label="Falla"))
    ax.legend(handles=leyenda, loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=min(6, len(leyenda)), frameon=False, fontsize=7)
    fig.text(
        0.01,
        0.008,
        "Sección interpretativa: contactos proyectados con el buzamiento aparente; los punteados son inferidos o sin dato.",
        fontsize=6.5,
        color="#666666",
    )
    fig.tight_layout()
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
        "fallas_cortadas": [{"distancia_m": round(f["x"], 1), "nombre": f["nombre"]} for f in cortes_falla],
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
