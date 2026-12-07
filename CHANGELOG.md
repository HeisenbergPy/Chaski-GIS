# Novedades de Chaski GIS by AndeanX

## 0.1.1 (diciembre de 2026)

**Instalar el complemento de QGIS:** descarga `chaski_gis_qgis_v0.1.1.zip` de esta página y, en QGIS, entra a
*Complementos > Administrar e instalar > Instalar a partir de ZIP*.

### Mejoras
- Plantillas propias más completas: `qgis_crear_layout` acepta solo el nombre de una plantilla del perfil privado,
  filtra y ordena la leyenda con `leyenda`, llena el texto `sistema` y ajusta la escala y la grilla de la plantilla a
  la zona. Sin `capa_extension`, el layout usa la última vista pedida con `qgis_zoom`.
- `qgis_etiquetas` permite elegir la letra (`letra`, `negrita`).
- `qgis_estilo` permite elegir la forma de los puntos (`forma`: circulo, cuadrado, rombo, triangulo, estrella o cruz).
- El sombreado usa luz desde varias direcciones: relieve más legible, sin laderas negras.
- `qgis_proyecto` cambia el sistema de coordenadas del proyecto (`accion="crs"`), sin necesidad de código libre.
- `qgis_zoom` y `qgis_ver_mapa` funcionan también con QGIS sin ventana (servidores y pruebas automáticas).
- Los DEM y sombreados se dibujan con remuestreo bilineal: sin escalones ni rayas al acercar.
- En la simbología categorizada, los valores vacíos van en gris como "Sin dato", al final de la leyenda.
- En capas de puntos, `grosor` define el tamaño del símbolo y el borde queda fino.
- Las coordenadas superiores de la grilla ya no chocan con el subtítulo del layout.
- Ejemplo reproducible de la Cordillera Blanca en `docs/demo/cordillera_blanca.py`.
- README renovado, guía para contribuir, política de seguridad, `CITATION.cff` y plantillas de issues.

## 0.1.0 (diciembre de 2026)

Primera versión pública (diciembre de 2026).

**Instalar el complemento de QGIS:** descarga `chaski_gis_qgis_v0.1.0.zip` de esta página y, en QGIS, entra a
*Complementos > Administrar e instalar > Instalar a partir de ZIP*.

**Instalar el servidor MCP en Claude Code:**

```bash
claude mcp add chaski-gis -s user -- uvx --from git+https://github.com/HeisenbergPy/Chaski-GIS chaski-gis
```

### Qué trae
- 54 herramientas en cinco grupos: tus datos, la web, QGIS en vivo, ArcGIS Pro y ArcMap, y diagnóstico.
- Complemento de QGIS para 3.28 a 4.x (probado en 3.44 y 4.2): Processing, simbología, etiquetas y layouts con leyenda
  que se ajusta sola.
- ArcGIS Pro (Python 3) y ArcMap 10.x (Python 2.7) con un trabajador arcpy persistente: se reinicia si se cae, corta
  las órdenes colgadas y se cierra solo tras 15 minutos sin uso para liberar la licencia.
- Descargas recortadas a tu zona de INGEMMET, IGN, ANA, SENAMHI, CENEPRED, Copernicus DEM, Sentinel-2, WorldCover y
  OpenStreetMap (con varios servidores de respaldo), cada una con su nota de fuente.
- Recetas guiadas (`mapa_de_mi_zona`, `unir_tablas`, `datos_de_mi_zona`) y recursos (`chaski://fuentes`, `chaski://guia`).
- Herramientas marcadas como de solo lectura o de escritura, carpetas permitidas opcionales y registro de cada orden.
- Nunca sobrescribe datos ni proyectos.
