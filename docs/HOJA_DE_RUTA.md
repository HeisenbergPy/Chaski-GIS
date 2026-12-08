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
- 78 herramientas en siete grupos.
- Asesor: chaski_recomendar (paso a paso de 17 tipos de trabajo), chaski_ideas (proyectos y tesis), chaski_consejo
  (clases, colores, escala, proyección, formatos) y chaski_capacidades (qué hace y qué no).
- Sin programas abiertos: geoprocesos vectoriales, crear capas desde coordenadas, KML, KMZ, GPX y DXF, conversión de
  coordenadas (GMS y UTM), estadísticas y gráficos, terreno, índices espectrales, reclasificación, estadísticas por
  zonas y perfiles topográficos con la geología debajo.
- ArcGIS Pro arma proyectos completos con plantilla .pagx; QGIS con mapas de ubicación y detalle en el layout.
- Perfil de estilo privado con plantillas A3 para QGIS y ArcGIS Pro.

## Hecho (v0.3, diciembre de 2026)
- Chat dentro de QGIS (Qt5 y Qt6): Gemini, Groq, OpenRouter, GitHub Models, Mistral, Ollama, LM Studio, Claude,
  OpenAI, DeepSeek, cualquier servicio compatible con OpenAI y los agentes Claude Code, Codex y Gemini CLI.
- Modo ligero para modelos gratuitos, reintentos ante límites de uso, permisos en pantalla y modo QGIS directo sin
  servidor.
- chaski-gis configurar (Claude Desktop, Claude Code, Codex, Gemini CLI, Cursor, VS Code, Windsurf, LM Studio),
  transporte HTTP local y filtro de grupos de herramientas (CHASKI_GRUPOS).

## Hecho (v0.4 y v0.5, diciembre de 2026)
- Chat en ArcGIS Pro y ArcMap con el mismo motor del chat de QGIS e indicador de uso de tokens.
- Ahorro de tokens: esquemas y resultados compactos, vistas previas en JPEG y caché de instrucciones con Claude por API.
- Cuencas sin programas abiertos (relleno Priority-Flood, D8, acumulación, orden de Strahler y morfometría).
- Interpolación sin programas abiertos: IDW y kriging ordinario con semivariograma y validación cruzada.

## Siguiente
- Chat: respuestas en vivo (streaming), adjuntar imágenes y archivos desde el panel, historial de conversaciones.
- Puntos de restauración del proyecto de QGIS antes de cada cambio del agente.
- Varias instancias de QGIS abiertas a la vez.
- ArcGIS Pro: complemento .NET para controlar el mapa abierto.
- Más fuentes: CHIRPS y GPM por API, Landsat firmado, Sentinel-1, MapBiomas Perú y más servicios de GEOCATMIN.
- Instalador de un clic, publicación en el repositorio oficial de complementos de QGIS y en PyPI.
- Probar Gemini CLI en Windows (el adaptador sigue el formato documentado, pero aún no se probó en una PC real).
