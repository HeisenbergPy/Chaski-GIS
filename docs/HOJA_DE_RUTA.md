# Hoja de ruta de Chaski GIS by AndeanX

## Hecho (v0.1, diciembre de 2026)
- Servidor MCP con 54 herramientas: datos locales, datos web, QGIS en vivo, ArcGIS Pro y ArcMap 10.x.
- Complemento de QGIS probado en QGIS 3.44 y 4.2 (Qt5 y Qt6), con leyendas que se ajustan solas.
- Trabajador arcpy persistente para ArcGIS Pro (Python 3) y ArcMap (Python 2.7): se reinicia solo si se cae y corta
  las órdenes que se cuelgan.
- Catálogo de fuentes del Perú y del mundo, con nota de fuente en cada descarga y revisión semanal automática.
- Diagnóstico, recetas guiadas, anotaciones de lectura y escritura, carpetas permitidas y registro de órdenes.
- QGIS sin ventana (zoom y vista), CRS del proyecto sin código libre, sombreados suaves y ejemplo de la Cordillera Blanca.

## Hecho (v0.2, diciembre de 2026)
- 77 herramientas en siete grupos.
- Asesor: chaski_recomendar (paso a paso de 17 tipos de trabajo), chaski_ideas (proyectos y tesis), chaski_consejo
  (clases, colores, escala, proyección, formatos) y chaski_capacidades (qué hace y qué no).
- Sin programas abiertos: geoprocesos vectoriales, crear capas desde coordenadas, KML, KMZ, GPX y DXF, conversión de
  coordenadas (GMS y UTM), estadísticas y gráficos, terreno, índices espectrales, reclasificación, estadísticas por
  zonas y perfiles topográficos con la geología debajo.
- ArcGIS Pro arma proyectos completos con plantilla .pagx; QGIS con mapas de ubicación y detalle en el layout.
- Perfil de estilo privado con plantillas A3 para QGIS y ArcGIS Pro.

## Siguiente
- Cuencas sin programas abiertos (relleno de depresiones, dirección y acumulación de flujo).
- Interpolación (IDW y kriging) sin programas abiertos.
- ArcGIS Pro: complemento .NET para controlar el mapa abierto.
- Más fuentes: CHIRPS y GPM por API, Landsat firmado, Sentinel-1, MapBiomas Perú y más servicios de GEOCATMIN.
- Instalador de un clic, publicación en el repositorio oficial de complementos de QGIS y en PyPI.
