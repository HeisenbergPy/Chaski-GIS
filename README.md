# **Chaski GIS by AndeanX**

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="recursos/banner-oscuro.png">
    <img src="recursos/banner.png" alt="Chaski GIS by AndeanX" width="760">
  </picture>
</p>

[![Pruebas](https://github.com/HeisenbergPy/Chaski-GIS/actions/workflows/pruebas.yml/badge.svg)](https://github.com/HeisenbergPy/Chaski-GIS/actions/workflows/pruebas.yml)
![MCP](https://img.shields.io/badge/MCP-servidor-701fed)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![QGIS](https://img.shields.io/badge/QGIS-3.28%20a%204.x-589632?logo=qgis&logoColor=white)
![ArcGIS Pro](https://img.shields.io/badge/ArcGIS%20Pro-3.x-0e9f8e)
![ArcMap](https://img.shields.io/badge/ArcMap-10.x-3a6ea5)
![uv](https://img.shields.io/badge/entorno-uv-de5fe9)
![Licencia](https://img.shields.io/badge/licencia-Apache%202.0-f2a93b)

**Desarrollado por:** Team AndeanX<br>
**Versión:** 0.1.0 (diciembre de 2026), probada en Windows 11 con QGIS 3.44 y 4.2, ArcGIS Pro 3.6 y ArcMap 10.8<br>
**Novedades:** [`CHANGELOG.md`](CHANGELOG.md)

> **In English.** Chaski GIS is an MCP (Model Context Protocol) server that lets you work with QGIS, ArcGIS Pro,
> ArcMap 10.x, your local geodata and public web data sources from a chat with Claude. It drives a live QGIS session
> through a local plugin (Processing, styling, layouts, export), runs any arcpy tool in ArcGIS Pro or ArcMap through a
> persistent worker, joins and updates tables and layers on your disk, and downloads data clipped to your area from
> INGEMMET, IGN, ANA, SENAMHI, Copernicus DEM, Sentinel-2, ESA WorldCover and OpenStreetMap. It never overwrites your
> files: every result is a new file and every download carries a citation note. Built by Team AndeanX in Peru.

# **1. Qué es**

---
El chaski era el mensajero del Tawantinsuyu: corría por el Qhapaq Ñan llevando información de un lugar a otro.
Chaski GIS hace lo mismo entre Claude, tus programas GIS, los archivos de tu computadora y los servicios geográficos
de la web. Le pides en el chat lo que necesitas ("baja la geología 50k de mi zona y haz un mapa A4") y Chaski lo
ejecuta en QGIS, ArcGIS Pro o ArcMap, con datos reales y sin tocar tus originales.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="recursos/flujo-oscuro.png">
    <img src="recursos/flujo.png" alt="Cómo se conecta Chaski GIS" width="900">
  </picture>
</p>

# **2. Qué puede hacer**

---
| Grupo | Herramientas | Lo que le puedes pedir |
|---|---:|---|
| **Tus datos** (`datos_*`) | 7 | "¿Qué datos hay en D:\Proyecto?", "une el Excel del censo a los distritos por el código", "actualiza la población con esta tabla solo donde esté vacía", "convierte mis estaciones de campo (Excel en UTM) a puntos" |
| **La web** (`web_*`) | 10 | "baja la geología 50k de INGEMMET de esta zona", "¿qué fuentes hay de lluvia?", "busca imágenes Sentinel-2 de mayo sin nubes", "baja el DEM de 30 m en UTM 17S", "trae los ríos y vías de OpenStreetMap" |
| **QGIS en vivo** (`qgis_*`) | 23 | "carga el WMS de SENAMHI", "saca la pendiente del DEM", "colorea la litología por unidad", "arma un layout A4 con leyenda, escala, norte y grilla y expórtalo en PDF" |
| **ArcGIS Pro y ArcMap** (`arcgis_*`) | 11 | "corre un Buffer de 200 m a las fallas", "¿qué capas tiene este .mxd?", "cámbiale el título al layout y expórtalo", "agrega estas capas al .aprx en una copia" |
| **General** | 3 | estado, diagnóstico completo de la instalación y tu perfil de estilo privado |

Lo que distingue a Chaski GIS:

- **Une tablas sin sorpresas.** Antes de unir, `datos_comparar_claves` te dice cuántos códigos coinciden, cuáles
  faltan y cuáles están repetidos, y entiende que `"001"` y `1` son la misma clave.
- **Datos del Perú a un pedido de distancia.** Consulta directamente los servicios de INGEMMET, IGN, ANA, SENAMHI y
  CENEPRED, recorta a tu zona y guarda en SHP o TIF. Si algo no está en el catálogo, te propone dónde buscarlo.
- **Imágenes sin bajar escenas enteras.** De Sentinel-2 o Landsat lee solo el recorte de tu zona y arma el compuesto.
- **Mapas que se revisan solos.** `qgis_ver_mapa`, `qgis_ver_layout` y `arcgis_ver_layout` devuelven la imagen al chat
  para corregir antes de exportar; la leyenda se ajusta sola al espacio del layout.
- **ArcMap también.** Los mismos comandos `arcgis_*` funcionan en ArcGIS Pro (Python 3) y en ArcMap 10.x (Python 2.7);
  un `.mxd` va solo a ArcMap.
- **Rápido.** arcpy se carga una vez y queda listo: la primera orden tarda unos 20 s y las siguientes, menos de un segundo.
  Si pasan 15 minutos sin usarlo, se cierra solo y libera la licencia.
- **Recetas guiadas.** `mapa_de_mi_zona`, `unir_tablas` y `datos_de_mi_zona` llevan a Claude paso a paso por los
  trabajos más comunes; el catálogo de fuentes y una guía rápida están disponibles como recursos (`chaski://fuentes`,
  `chaski://guia`).
- **Claro con tus permisos.** Cada herramienta avisa si solo lee, si crea archivos nuevos o si puede quitar algo, para
  que Claude pida confirmación solo cuando corresponde.

<details>
<summary><b>Las 54 herramientas</b></summary>

| Herramienta | Qué hace |
|---|---|
| `chaski_estado` | Versión, conexión con QGIS, ArcGIS Pro y ArcMap encontrados, carpetas y perfil |
| `chaski_diagnostico` | Revisa la instalación completa y dice qué arreglar |
| `estilo_perfil` | Plantillas y estilos de tu perfil privado |
| `datos_explorar` | Datos geográficos de una carpeta: vectores, rásteres, tablas, geodatabases y proyectos |
| `datos_leer` | Campos, filas, CRS, extensión y muestra de un archivo |
| `datos_comparar_claves` | Coincidencias, faltantes y repetidos entre dos tablas antes de unirlas |
| `datos_unir` | Une campos de una tabla a una capa por un campo clave |
| `datos_actualizar` | Actualiza valores de una capa con otra tabla (todo o solo lo vacío) |
| `datos_tabla_a_puntos` | Excel o CSV con coordenadas a capa de puntos |
| `datos_reproyectar` | Cambia el sistema de coordenadas de una capa |
| `web_buscar_fuentes` | Catálogo de fuentes por tema y región |
| `web_explorar_arcgis` | Recorre un servidor ArcGIS REST: servicios, capas y campos |
| `web_descargar_arcgis` | Descarga una capa ArcGIS REST recortada y filtrada |
| `web_capas_wms` | Capas de un servicio WMS |
| `web_buscar_imagenes` | Escenas Sentinel-2 o Landsat de tu zona, ordenadas por nubes |
| `web_descargar_imagen` | Recorte de las bandas de una escena y compuesto multibanda |
| `web_dem` | DEM Copernicus de 30 m, opcionalmente en UTM |
| `web_cobertura` | Cobertura del suelo ESA WorldCover de 10 m |
| `web_osm` | Vías, ríos, poblados, minas y más de OpenStreetMap |
| `web_descargar_archivo` | Descarga segura de un archivo de datos y lo descomprime |
| `qgis_estado`, `qgis_capas`, `qgis_info_capa` | Proyecto, capas y detalle de cada capa |
| `qgis_cargar`, `qgis_cargar_servicio` | Archivos y servicios WMS, WFS, XYZ y ArcGIS REST |
| `qgis_atributos`, `qgis_valores`, `qgis_seleccionar` | Tabla de atributos, valores únicos y selección por expresión |
| `qgis_actualizar_campo` | Calculadora de campos (en una copia por defecto) |
| `qgis_buscar_algoritmos`, `qgis_ayuda_algoritmo`, `qgis_algoritmo` | Cualquier algoritmo de Processing: QGIS, GDAL, GRASS y SAGA |
| `qgis_estilo`, `qgis_etiquetas` | Simbología simple, categorizada, graduada, de ráster y sombreado, y etiquetas |
| `qgis_zoom`, `qgis_organizar` | Navegar, ordenar, renombrar y quitar capas |
| `qgis_guardar_capa` | Exporta una capa a SHP, GPKG, GeoJSON, KML, XLSX, CSV, DXF o TIF |
| `qgis_ver_mapa`, `qgis_ver_layout` | Imagen del mapa o del layout para revisarlo en el chat |
| `qgis_crear_layout`, `qgis_exportar_layout` | Layout con mapa, título, leyenda, escala, norte y grilla, o con tu plantilla `.qpt` |
| `qgis_proyecto` | Guardar como, guardar (con permiso) o abrir proyectos |
| `qgis_python` | Código PyQGIS (desactivado hasta que lo actives) |
| `arcgis_estado`, `arcgis_proyecto`, `arcgis_describir` | Licencia y extensiones, contenido de `.aprx` y `.mxd`, descripción de datos |
| `arcgis_buscar_herramientas`, `arcgis_ayuda`, `arcgis_herramienta` | Cualquier herramienta de arcpy, incluidas las de Spatial Analyst |
| `arcgis_agregar_capas`, `arcgis_cambiar_textos` | Capas y textos del layout, siempre en una copia del proyecto |
| `arcgis_exportar_layout`, `arcgis_ver_layout` | Exporta a PDF, PNG, JPG o TIF, o muestra una vista previa |
| `arcgis_python` | Código arcpy (desactivado hasta que lo actives) |

</details>

# **3. Instalación**

---
Se necesita Windows y [uv](https://docs.astral.sh/uv/) (`winget install astral-sh.uv`). uv instala Python 3.12 y las
librerías; GDAL viene dentro de `pyogrio` y `rasterio`, así que no hay que instalar nada aparte.

**1. Servidor MCP.** Primero descarga todo una vez (tarda un par de minutos, luego queda en caché):

```bash
uvx --from git+https://github.com/HeisenbergPy/Chaski-GIS chaski-gis --version
```

Y regístralo en **Claude Code** para todos tus proyectos:

```bash
claude mcp add chaski-gis -s user -- uvx --from git+https://github.com/HeisenbergPy/Chaski-GIS chaski-gis
```

En **Claude Desktop**, agrégalo en `claude_desktop_config.json` y reinicia la app:

```json
{
  "mcpServers": {
    "chaski-gis": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/HeisenbergPy/Chaski-GIS", "chaski-gis"]
    }
  }
}
```

**2. Complemento de QGIS.** Descarga `chaski_gis_qgis_v0.1.0.zip` de la página de
[Releases](https://github.com/HeisenbergPy/Chaski-GIS/releases) y, en QGIS, entra a *Complementos > Administrar e
instalar > Instalar a partir de ZIP*. Luego pulsa el botón de Chaski GIS en la barra; en su menú puedes marcar
*Conectar al abrir QGIS*.

**3. ArcGIS Pro y ArcMap.** No necesitan nada extra: Chaski GIS encuentra el Python de ArcGIS Pro (`propy.bat`) y el de
ArcMap (`C:\Python27\ArcGIS10.x`). Si están en otra ruta, usa `CHASKI_ARCGIS_PYTHON` o `CHASKI_ARCMAP_PYTHON`.

**4. Comprobar.** Pídele a Claude *"haz un diagnóstico de Chaski GIS"* o corre en la terminal:

```bash
uvx --from git+https://github.com/HeisenbergPy/Chaski-GIS chaski-gis diagnostico
```

<details>
<summary><b>Instalar desde el código (para desarrollar)</b></summary>

```bash
git clone https://github.com/HeisenbergPy/Chaski-GIS.git
cd Chaski-GIS
uv venv --python 3.12
uv pip install -e ".[pruebas]"
claude mcp add chaski-gis -s user -- "C:/ruta/a/Chaski-GIS/.venv/Scripts/chaski-gis.exe"
```

El complemento se puede copiar directo de [`qgis_plugin/chaski_gis`](qgis_plugin/chaski_gis) a
`%APPDATA%\QGIS\QGIS3\profiles\default\python\plugins` (o `QGIS4` en QGIS 4).

</details>

# **4. Seguridad**

---
- **Nunca sobrescribe tus datos.** Cada resultado es un archivo nuevo (`_unido`, `_actualizado`, `_1`...) y los cambios
  a proyectos `.qgz`, `.aprx` y `.mxd` se guardan en una copia.
- **El canal con QGIS no sale de tu PC.** Escucha solo en 127.0.0.1 y pide una clave que se crea al conectar.
- **Descargas limpias.** Solo se aceptan formatos de datos (nada de programas ni scripts), los ZIP se extraen sin
  rutas que salgan de la carpeta y con un tope de tamaño.
- **Carpetas permitidas (opcional).** Con `CHASKI_CARPETAS` Chaski GIS solo lee y escribe en las carpetas que indiques.
- **Código libre apagado.** `qgis_python` y `arcgis_python` vienen desactivados; se activan a mano en el menú del
  complemento o con `CHASKI_PERMITIR_PYTHON=1`.
- **Sin telemetría.** Chaski GIS no envía nada a ningún servidor propio. Cada orden queda anotada solo en tu PC, en
  `~/.chaski_gis/chaski_gis.log`.

# **5. Configuración**

---
| Variable | Para qué |
|---|---|
| `CHASKI_DESCARGAS` | Carpeta de descargas (por defecto `Documentos\Chaski_GIS\descargas`) |
| `CHASKI_PERFIL` | Carpeta con tu perfil de estilo privado: plantillas `.qpt` y `.pagx`, estilos `.qml` y `.lyrx` |
| `CHASKI_CARPETAS` | Carpetas donde se permite leer y escribir, separadas por `;` (sin definir: toda la PC) |
| `CHASKI_PERMITIR_PYTHON` | `1` para permitir código arcpy libre |
| `CHASKI_ARCGIS_INACTIVO` | Minutos sin uso antes de cerrar arcpy y liberar la licencia (por defecto 15) |
| `CHASKI_ARCGIS_PYTHON` | Ruta a `propy.bat` si ArcGIS Pro no está en la ruta normal |
| `CHASKI_ARCMAP_PYTHON` | Ruta al `python.exe` de ArcMap si no está en `C:\Python27` |
| `CHASKI_LOG` | Archivo del registro de órdenes (por defecto `~/.chaski_gis/chaski_gis.log`) |
| `EARTHDATA_TOKEN`, `OPENTOPOGRAPHY_KEY` | Claves gratuitas propias (también en `~/.chaski_gis/claves.json`) |

**Tu diseño es tuyo.** El código es abierto, pero las plantillas de tus mapas no tienen por qué serlo. Guárdalas en una
carpeta fuera del repositorio y apúntala con `CHASKI_PERFIL`: `qgis_crear_layout` las usa con el parámetro
`plantilla`. En las plantillas `.qpt`, los elementos con id `titulo`, `subtitulo`, `autor` y `fuente` se llenan solos.

# **6. Fuentes de datos**

---
Cada descarga deja junto al archivo un `*_fuente.txt` con la fuente, la URL, la fecha y la licencia, listo para citar.

| Fuente | Qué tiene | Acceso | Licencia |
|---|---|---|---|
| GEOCATMIN (INGEMMET) | Geología 50k y 100k, fallas, geoquímica, catastro minero, peligros | ArcGIS REST | Datos públicos, citar la fuente |
| IGN (IDEP) | Cartografía base, ríos, curvas de nivel, vías, centros poblados | ArcGIS REST | Datos públicos, citar la fuente |
| ANA (SNIRH) | Cuencas, ríos, lagunas, estaciones | ArcGIS REST | Datos públicos, citar la fuente |
| SENAMHI | Precipitación, temperatura, heladas | WMS | Datos públicos, citar la fuente |
| CENEPRED (SIGRID) | Peligros, vulnerabilidad y riesgo | ArcGIS REST | Datos públicos, citar la fuente |
| Copernicus DEM GLO-30 | Elevación de 30 m mundial | COG en AWS | Uso libre con atribución |
| Sentinel-2 L2A | Imágenes de 10 m | STAC (Earth Search) | Uso libre con atribución |
| ESA WorldCover | Cobertura del suelo de 10 m | STAC (Planetary Computer) | CC BY 4.0 |
| Microsoft Planetary Computer | Landsat, Sentinel-1, MODIS, NASADEM y más | STAC | Según cada colección |
| OpenStreetMap | Vías, ríos, poblados, minas, servicios | Overpass | ODbL |
| Portales | GEO GPS Perú, INEI, MINAM, CHIRPS, NASA Earthdata, USGS, Copernicus Data Space, OpenTopography, Natural Earth | Enlaces y guía de descarga | Según cada portal |

El catálogo está en [`src/chaski_gis/catalogo/fuentes.yaml`](src/chaski_gis/catalogo/fuentes.yaml) y se revisa cada
semana en GitHub Actions para saber si algún servicio dejó de responder.

# **7. Estructura**

---
```
src/chaski_gis/        servidor MCP
  server.py            las 54 herramientas, recetas y recursos
  nucleo.py            anuncios de cada herramienta, registro y carpetas permitidas
  locales.py           tus datos: leer, comparar, unir, actualizar, convertir
  web.py               catálogo, ArcGIS REST, WMS, STAC, DEM, WorldCover, OSM y descargas
  puentes.py           conexión con QGIS y trabajadores arcpy persistentes
  arcgis_trabajador.py corre dentro de ArcGIS Pro (Python 3) o ArcMap (Python 2.7)
  seguridad.py         nunca sobrescribir, descargas y ZIP seguros
  catalogo/            fuentes de datos
qgis_plugin/chaski_gis complemento de QGIS (canal local, órdenes y layouts)
pruebas/               pruebas automáticas y arnés de QGIS sin ventana
recursos/              imágenes de este README
docs/                  hoja de ruta
```

# **8. Pruebas**

---
```bash
uv pip install pytest
.venv/Scripts/python -m pytest pruebas
```

Las pruebas automáticas cubren los datos locales, las reglas de seguridad, la lectura de servicios, el registro de
herramientas, una conversación completa por el protocolo MCP y el trabajador arcpy (con un arcpy simulado, así corren
en cualquier PC). GitHub Actions revisa el estilo del código y corre las pruebas en cada cambio, y cada lunes
comprueba que las fuentes de datos sigan respondiendo.

La prueba de punta a punta con QGIS levanta QGIS sin ventana y ejecuta 32 órdenes reales (carga, Processing, estilos,
calculadora, layout, exportación y bloqueos de seguridad):

```bash
set CHASKI_CONEXION=%TEMP%\chaski_prueba
"C:\Program Files\QGIS 3.44\bin\python-qgis-ltr.bat" pruebas/qgis_arnes.py 9881
.venv/Scripts/python pruebas/probar_qgis.py <carpeta_datos> <carpeta_salida>
```

# **9. Hoja de ruta**

---
Lo que viene está en [`docs/HOJA_DE_RUTA.md`](docs/HOJA_DE_RUTA.md): más fuentes del Perú, control del mapa abierto en
ArcGIS Pro, instalador de un clic y publicación en el repositorio oficial de complementos de QGIS.

# **10. Créditos y licencia**

---
**Chaski GIS by AndeanX**, creado por Team AndeanX. Copyright 2026 Team AndeanX.

- El servidor MCP tiene [licencia Apache 2.0](LICENSE). Si lo usas, modificas o redistribuyes, conserva el aviso de
  [`NOTICE`](NOTICE) y el crédito "Chaski GIS by AndeanX".
- El complemento de QGIS tiene licencia GNU GPL v2 o posterior, como exige QGIS ([`qgis_plugin/chaski_gis/LICENSE`](qgis_plugin/chaski_gis/LICENSE)).
- "Chaski GIS", "AndeanX" y sus logos son marcas de AndeanX; la licencia del código no permite usarlos como propios.
- Los datos descargados mantienen la licencia de cada proveedor: cita siempre la fuente.
