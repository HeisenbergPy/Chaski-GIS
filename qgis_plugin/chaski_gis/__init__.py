# Chaski GIS by AndeanX. Copyright (C) 2026 Team AndeanX.
# Este complemento es software libre: puedes redistribuirlo y modificarlo bajo la GNU GPL v2 o posterior.


def classFactory(iface):  # noqa: N802 (nombre exigido por QGIS)
    from .plugin import ChaskiPlugin

    return ChaskiPlugin(iface)
