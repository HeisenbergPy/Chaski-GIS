<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="recursos/banner-animado-oscuro.webp">
    <img src="recursos/banner-animado.webp" alt="Chaski GIS by AndeanX" width="720">
  </picture>
</p>

<h3 align="center">Servidor MCP para hacer SIG desde el chat: QGIS, ArcGIS Pro, ArcMap y datos abiertos del Perú</h3>

<p align="center">
  <a href="https://github.com/HeisenbergPy/Chaski-GIS/actions/workflows/pruebas.yml"><img src="https://github.com/HeisenbergPy/Chaski-GIS/actions/workflows/pruebas.yml/badge.svg" alt="Pruebas"></a>
  <a href="https://github.com/HeisenbergPy/Chaski-GIS/releases"><img src="https://img.shields.io/github/v/release/HeisenbergPy/Chaski-GIS?color=8b3dff&label=versi%C3%B3n" alt="Versión"></a>
  <img src="https://img.shields.io/badge/MCP-servidor-701fed" alt="MCP">
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/QGIS-3.28%20a%204.x-589632?logo=qgis&logoColor=white" alt="QGIS">
  <img src="https://img.shields.io/badge/ArcGIS%20Pro-3.x-0e9f8e" alt="ArcGIS Pro">
  <img src="https://img.shields.io/badge/ArcMap-10.x-3a6ea5" alt="ArcMap">
  <a href="LICENSE"><img src="https://img.shields.io/badge/licencia-Apache%202.0-f2a93b" alt="Licencia"></a>
</p>

<p align="center">
  <a href="#3-chat-dentro-de-qgis"><b>Chat en QGIS</b></a>&emsp;|&emsp;
  <a href="#4-instalación"><b>Instalación</b></a>&emsp;|&emsp;
  <a href="#2-ejemplo-real"><b>Ejemplo</b></a>&emsp;|&emsp;
  <a href="#5-herramientas"><b>Herramientas</b></a>&emsp;|&emsp;
  <a href="#7-seguridad"><b>Seguridad</b></a>&emsp;|&emsp;
  <a href="CHANGELOG.md"><b>Novedades</b></a>&emsp;|&emsp;
  <a href="https://andeanx.netlify.app"><b>AndeanX</b></a>
</p>

---

**Chaski GIS** conecta a Claude, ChatGPT, Gemini y otros modelos de IA (directamente desde un chat dentro de QGIS o
desde cualquier cliente compatible con el Model Context Protocol) con los programas y los datos que usa un
profesional SIG. Escribes lo que necesitas en lenguaje natural y Chaski lo ejecuta con
herramientas reales: descarga capas oficiales recortadas a tu zona, procesa en QGIS o con arcpy, arma el layout y lo
exporta, sin modificar nunca tus archivos originales.

> **In English.** Chaski GIS is an MCP server that lets an AI assistant work with QGIS (live, through a local plugin),
> ArcGIS Pro and ArcMap 10.x (through a persistent arcpy worker), your local geodata and public web sources: INGEMMET,
> IGN, ANA, SENAMHI, CENEPRED, Copernicus DEM, Sentinel-2, ESA WorldCover and OpenStreetMap. It also works without
> any GIS open (geoprocessing, format and coordinate conversion, terrain, spectral indices, geological cross-sections
> that project contacts and faults at depth with apparent dip from field measurements) and
> acts as an advisor: step-by-step plans for 17 kinds of GIS work, project ideas and cartographic advice. The QGIS
> plugin includes its own chat panel that works with free models (Gemini, Groq, OpenRouter, GitHub Models, Mistral,
> Ollama, LM Studio), paid APIs (Claude, OpenAI, DeepSeek) and agent CLIs (Claude Code, Codex, Gemini CLI). Every result
> is written to a new file and every download carries a citation note. Built by [Team AndeanX](https://andeanx.netlify.app) in Peru.

# **1. Por qué Chaski GIS**

---
El chaski era el mensajero del Tawantinsuyu: llevaba la información por el Qhapaq Ñan, de un extremo a otro del
territorio. Chaski GIS cumple ese papel entre tu asistente de IA, tus programas SIG, los archivos de tu computadora y
los servicios geográficos públicos.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="recursos/flujo-oscuro.png">
    <img src="recursos/flujo.png" alt="Arquitectura de Chaski GIS" width="880">
  </picture>
</p>

| | |
|---|---|
| **Chat dentro de QGIS** | Un panel al costado del mapa para conversar con Gemini, Groq, OpenRouter, GitHub Models, Mistral, Ollama, Claude, OpenAI, Claude Code, Codex o Gemini CLI, con varias opciones gratuitas. |
| **Te asesora** | Dile qué quieres lograr y arma el paso a paso con fuentes, herramientas y tipo de mapa; propone ideas de proyectos y te ayuda a decidir clases, colores, escala y formatos. |
| **Sin abrir programas** | Geoprocesos, KML, KMZ, GPX y DXF, coordenadas GMS y UTM, gráficos, pendiente, NDVI, razones de bandas, perfiles y secciones geológicas con buzamientos directamente sobre tus archivos. |
| **Tres programas, un solo lenguaje** | QGIS 3 y 4 en vivo, ArcGIS Pro (Python 3) y ArcMap 10.x (Python 2.7). Un `.mxd` se envía solo a ArcMap. |
| **Datos oficiales del Perú** | Consulta directa a GEOCATMIN, IDEP, SNIRH, SENAMHI y SIGRID, recortada a tu zona y guardada en SHP o TIF. |
| **Datos globales** | Copernicus DEM, Sentinel-2, Landsat, WorldCover y OpenStreetMap, sin descargar escenas completas. |
| **Uniones confiables** | Antes de unir tablas reporta coincidencias, faltantes y duplicados; trata `"001"` y `1` como la misma clave. |
| **Revisión visual** | Devuelve al chat la imagen del mapa o del layout para corregirlo antes de exportar. |
| **Rendimiento** | arcpy queda cargado: la primera orden tarda unos 20 s y las siguientes menos de 1 s. Se libera solo tras 15 min sin uso. |
| **Trazabilidad** | Cada descarga deja un `*_fuente.txt` con URL, fecha y licencia; cada orden queda en un registro local. |

# **2. Ejemplo real**

---
Un mapa geológico de la Cordillera Blanca, pedido por pedido, como se lo pedirías a un colega. Cada frase activó
herramientas de Chaski en QGIS, con datos reales de INGEMMET, Copernicus y OpenStreetMap; los tiempos son los
medidos.

<p align="center">
  <img src="recursos/demo.jpg" alt="El mapa de la Cordillera Blanca armándose pedido por pedido" width="900">
</p>

**Con tu estilo.** Al final basta un pedido más: *ármalo con mi estilo*. Chaski toma la plantilla de tu perfil
privado y entrega el layout con tu diseño, tus colores y tu logo. Este es el estilo de los mapas de AndeanX: marco y
coordenadas en azul, rosa de los vientos, escala en kilómetros y simbología ordenada.

<table align="center">
  <tr>
    <td align="center" width="50%">
      <img src="recursos/estilo-andeanx.jpg" alt="Mapa geológico de la Cordillera Blanca con el estilo AndeanX" width="400">
    </td>
    <td align="center" width="50%">
      <a href="https://github.com/HeisenbergPy/Chaski-GIS/releases/latest/download/chaski-gis-lanzamiento.mp4">
        <img src="recursos/video.webp" alt="Video de lanzamiento de Chaski GIS" width="300">
      </a><br>
      <sub><a href="https://github.com/HeisenbergPy/Chaski-GIS/releases/latest/download/chaski-gis-lanzamiento.mp4">Ver el video completo (1:29, con sonido)</a></sub>
    </td>
  </tr>
</table>

**En QGIS y ArcGIS Pro a la vez.** El mismo pedido arma el mismo mapa en los dos programas: costa de Cañete con imagen
Sentinel-2, relieve, geología 50k de INGEMMET con los colores de un informe de campo, estaciones desde un Excel propio,
mapa de ubicación y detalle satelital. A la izquierda lo exporta QGIS; a la derecha, ArcGIS Pro.

<p align="center">
  <img src="recursos/canete-qgis-pro.jpg" alt="El mismo mapa A3 exportado por QGIS y por ArcGIS Pro" width="900">
</p>

**Secciones geológicas de un punto a otro.** Pídele *hazme una sección geológica de A a B* y Chaski baja el relieve
y la geología, corta las unidades, proyecta cada contacto en profundidad con el buzamiento aparente de tus medidas de
campo (o del que le indiques por unidad), marca las fallas que cruza, deja los depósitos cuaternarios como un manto
delgado y entrega PNG, SVG editable y la tabla de contactos. En este ejemplo los buzamientos son ilustrativos.

<p align="center">
  <img src="recursos/seccion-geologica.jpg" alt="Sección geológica A-A' en Cañete generada por Chaski GIS" width="900">
</p>

Tus plantillas nunca se suben al repositorio: viven en tu carpeta `CHASKI_PERFIL` y se piden por su nombre
(sección [8](#8-configuración)). El ejemplo se puede reproducir con
[`docs/demo/cordillera_blanca.py`](docs/demo/cordillera_blanca.py).

# **3. Chat dentro de QGIS**

---
El complemento de QGIS trae su propio chat. Al pulsar el botón de Chaski GIS en la barra de herramientas se abre un
panel al costado del mapa: escribes el pedido, eliges el agente y el modelo, y ves cada herramienta que se ejecuta, las
vistas del mapa y la respuesta, sin salir de QGIS.

<p align="center">
  <img src="recursos/chat-qgis.png" alt="Panel de chat de Chaski GIS dentro de QGIS 4.2" width="380"><br>
  <sub>Claude Code (modelo haiku) trabajando dentro de QGIS 4.2 con las herramientas de Chaski GIS.</sub>
</p>

**Agentes y modelos.** Se cambian desde el mismo panel; la lista de modelos se pide al proveedor con el botón de
actualizar, así que los modelos nuevos aparecen sin esperar una versión de Chaski GIS.

| Opción | Costo | Qué necesitas |
|---|---|---|
| Google Gemini | Gratis, con límite diario | Clave de [Google AI Studio](https://aistudio.google.com/apikey) |
| Groq | Gratis, con límite por minuto | Clave de [console.groq.com](https://console.groq.com/keys) |
| OpenRouter | Gratis con los modelos `:free` | Clave de [openrouter.ai](https://openrouter.ai/keys) |
| GitHub Models | Gratis con tu cuenta de GitHub | Token con el permiso *models* |
| Mistral | Plan gratuito *Experiment* | Clave de [console.mistral.ai](https://console.mistral.ai/api-keys) |
| Gemini CLI | Gratis con tu cuenta de Google | Node.js y `npm i -g @google/gemini-cli` |
| Ollama o LM Studio | Gratis, en tu PC y sin internet | Una PC con memoria suficiente para el modelo |
| Claude Code | Incluido en tu plan de Claude | [Claude Code](https://claude.com/claude-code) instalado |
| Codex | Según tu plan de ChatGPT | [Codex](https://developers.openai.com/codex) instalado |
| Claude, OpenAI o DeepSeek por API | Pago por uso | Clave de la API |

Los planes web de ChatGPT y Claude (gratis o de pago) no incluyen acceso por API. Para empezar sin pagar, la opción
más simple es Gemini con una clave de Google AI Studio.

**Pensado para modelos gratuitos.** En el modo ligero, el chat empieza solo con las herramientas de QGIS y del asesor
(unos 4 000 tokens en lugar de unos 11 000) y el agente activa los grupos web, datos, ráster o ArcGIS cuando el pedido
los necesita. Ante un límite de uso (429) o un servicio saturado reintenta solo, respetando el tiempo que indica el
proveedor; si el modelo no acepta imágenes, sigue sin las capturas del mapa; y recorta los resultados viejos del
historial para no agotar el contexto. Los errores se explican en el panel: clave inválida, modelo inexistente, modelo
sin herramientas o servidor local apagado.

**Control.** Antes de una herramienta que quita o reemplaza algo, o que ejecuta código, el chat pide permiso en el
mismo panel (se puede ajustar). El botón *Detener* corta el trabajo en cualquier momento y cada herramienta se puede
desplegar para ver sus argumentos y su resultado. Las claves se guardan en el perfil de QGIS de tu equipo (o en
variables de entorno como `GEMINI_API_KEY`) y solo se envían al proveedor correspondiente.

**Con o sin el servidor.** Si el servidor de Chaski GIS está instalado (o si hay `uv` para descargarlo), el chat usa
las 78 herramientas. Si no, trabaja en modo *QGIS directo* con las 24 herramientas de QGIS, sin instalar nada más.

**Conectar otros programas.** Para usar Chaski GIS en Claude Desktop, Claude Code, Codex, Gemini CLI, Cursor, VS Code,
Windsurf o LM Studio, basta un comando (o la pestaña *Usar en otros programas* de los ajustes del chat). Agrega Chaski
GIS a la configuración de cada programa sin borrar los demás servidores y guarda una copia `.bak-chaski` del archivo:

```bash
chaski-gis configurar lista              # qué programas hay en esta PC
chaski-gis configurar claude-desktop     # o codex, gemini, cursor, vscode, windsurf, lmstudio, todos
chaski-gis --http --puerto 8765          # para clientes que se conectan por HTTP (solo en esta PC)
```

# **4. Instalación**

---
<p align="center">
  <a href="https://github.com/HeisenbergPy/Chaski-GIS/releases/latest/download/chaski-gis-instalacion.mp4">
    <img src="recursos/instalacion.jpg" alt="Video de instalación de Chaski GIS paso a paso" width="640">
  </a><br>
  <sub><a href="https://github.com/HeisenbergPy/Chaski-GIS/releases/latest/download/chaski-gis-instalacion.mp4">Mira la instalación completa (2:13): requisitos, servidor, complemento de QGIS, verificación y un mapa de prueba</a></sub>
</p>

**Requisitos**

| Componente | Versión | Necesario para |
|---|---|---|
| Windows | 10 u 11 | Todo (ArcGIS solo existe en Windows) |
| [uv](https://docs.astral.sh/uv/) | 0.5 o superior | Instalar y ejecutar el servidor (`winget install astral-sh.uv`) |
| Agente de IA | El chat de QGIS (incluido), Claude Code, Claude Desktop u otro cliente MCP | Conversar con Chaski |
| QGIS | 3.28 a 4.x | Herramientas `qgis_*` |
| ArcGIS Pro o ArcMap | 3.x o 10.x, con licencia | Herramientas `arcgis_*` |

uv instala Python 3.12 y todas las librerías; GDAL viene incluido en `pyogrio` y `rasterio`.

**Paso 1. Servidor MCP.** En Claude Code, un solo comando lo registra para todos tus proyectos:

```bash
claude mcp add chaski-gis -s user -- uvx --from git+https://github.com/HeisenbergPy/Chaski-GIS chaski-gis
```

<details>
<summary>Claude Desktop y otros clientes</summary>

Ejecuta `uvx --from git+https://github.com/HeisenbergPy/Chaski-GIS chaski-gis configurar claude-desktop` (o `codex`,
`gemini`, `cursor`, `vscode`, `windsurf`, `lmstudio`) y reinicia la aplicación. También puedes agregarlo a mano en
`claude_desktop_config.json` (o en el archivo de configuración de tu cliente):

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

</details>

**Paso 2. Complemento de QGIS.** Descarga el archivo `chaski_gis_qgis_v*.zip` de la última versión en
[Releases](https://github.com/HeisenbergPy/Chaski-GIS/releases) e instálalo en *Complementos > Administrar e instalar
complementos > Instalar a partir de ZIP*. El botón de Chaski GIS en la barra de herramientas abre el chat (sección
[3](#3-chat-dentro-de-qgis)). Para que un agente externo, como Claude Desktop, trabaje en QGIS, usa *Complementos >
Chaski GIS > Conectar con agentes externos*; en el mismo menú puedes activar *Conectar al abrir QGIS*.

**Paso 3. ArcGIS Pro y ArcMap.** No requieren configuración: Chaski localiza `propy.bat` de ArcGIS Pro y el Python de
ArcMap en `C:\Python27\ArcGIS10.x`. Para rutas distintas, usa `CHASKI_ARCGIS_PYTHON` o `CHASKI_ARCMAP_PYTHON`.

**Paso 4. Verificación.** Pide a tu asistente *"haz un diagnóstico de Chaski GIS"* o ejecuta:

```bash
uvx --from git+https://github.com/HeisenbergPy/Chaski-GIS chaski-gis diagnostico
```

El diagnóstico revisa la conexión con QGIS y la versión del complemento, ArcGIS Pro y ArcMap, las carpetas de trabajo
y las fuentes web, y dice qué corregir.

<details>
<summary>Instalación para desarrollo</summary>

```bash
git clone https://github.com/HeisenbergPy/Chaski-GIS.git
cd Chaski-GIS
uv venv --python 3.12
uv pip install -e ".[pruebas]"
claude mcp add chaski-gis -s user -- "C:/ruta/a/Chaski-GIS/.venv/Scripts/chaski-gis.exe"
```

El complemento también puede copiarse desde [`qgis_plugin/chaski_gis`](qgis_plugin/chaski_gis) a
`%APPDATA%\QGIS\QGIS3\profiles\default\python\plugins` (o `QGIS4` en QGIS 4).

</details>

# **5. Herramientas**

---
78 herramientas en siete grupos. Cada una declara si solo lee, si crea archivos nuevos o si puede modificar algo, para
que el cliente pida confirmación solo cuando corresponde.

| Grupo | N.º | Ejemplos de pedidos |
|---|---:|---|
| **Asesor** `chaski_*` | 6 | "¿cómo hago un mapa de susceptibilidad?", "dame ideas de tesis de minería", "¿cuántas clases uso?" |
| **Datos locales** `datos_*` | 13 | "¿Qué hay en D:\Proyecto?", "une el Excel del censo a los distritos por ubigeo", "convierte mis estaciones (Excel en UTM) a puntos" |
| **Raster sin programas** `raster_*` | 6 | "pendiente media por unidad geológica", "NDVI de esta imagen", "perfil A-A' con la geología" |
| **Web** `web_*` | 11 | "baja la geología 50k de esta zona", "busca Sentinel-2 de mayo sin nubes", "baja el DEM en UTM 17 Sur", "trae los ríos de OpenStreetMap" |
| **QGIS en vivo** `qgis_*` | 24 | "carga el WMS de SENAMHI", "calcula la pendiente", "colorea la litología por unidad", "arma un A4 con leyenda y grilla y expórtalo" |
| **ArcGIS Pro y ArcMap** `arcgis_*` | 16 | "Buffer de 200 m a las fallas", "arma el proyecto en Pro con mi plantilla", "colorea la geología por unidad y expórtalo" |
| **Estilo** `estilo_*` | 1 | Tu perfil de estilo privado (plantillas y simbologías) |

<details>
<summary><b>Referencia completa</b></summary>

| Herramienta | Descripción |
|---|---|
| `chaski_estado` | Versión, conexión con QGIS, ArcGIS Pro y ArcMap detectados, carpetas y perfil |
| `chaski_diagnostico` | Revisión completa de la instalación con la lista de problemas y su solución |
| `chaski_recomendar` | Paso a paso para lo que quieres lograr: fuentes, herramientas, tipo de mapa y errores comunes |
| `chaski_ideas`, `chaski_consejo`, `chaski_capacidades` | Ideas de proyectos, consejos para decidir y lo que hace (y no) |
| `estilo_perfil` | Plantillas y estilos del perfil privado |
| `datos_explorar` | Inventario de datos geográficos de una carpeta |
| `datos_leer` | Campos, filas, CRS, extensión y muestra de un archivo |
| `datos_comparar_claves` | Coincidencias, faltantes y duplicados entre dos tablas |
| `datos_unir` | Unión de una tabla a una capa por campo clave |
| `datos_actualizar` | Actualización de valores desde otra tabla (todos o solo los vacíos) |
| `datos_tabla_a_puntos` | Excel o CSV con coordenadas a capa de puntos |
| `datos_reproyectar` | Cambio de sistema de coordenadas |
| `datos_geoproceso` | Buffer, recortar, intersectar, unión espacial, contar en polígonos, disolver, medir y más |
| `datos_crear` | Puntos, líneas o polígonos desde coordenadas (vértices de una concesión, punto de salida) |
| `datos_convertir` | SHP, GPKG, GeoJSON, KML, KMZ, GPX, DXF, CSV y Excel |
| `datos_coordenadas` | Grados, grados-minutos-segundos y UTM, en los dos sentidos |
| `datos_estadisticas`, `datos_grafico` | Totales por grupo (ha, %, km) y gráficos PNG para informes |
| `raster_terreno` | Pendiente, orientación, sombreado y rugosidad desde el DEM |
| `raster_indice` | NDVI, NDWI, NBR, SAVI, EVI y razones de bandas para óxidos de hierro y arcillas |
| `raster_recortar`, `raster_reclasificar` | Recorte, reproyección y clases con hectáreas por clase |
| `raster_estadisticas`, `raster_perfil` | Estadísticas por polígono y perfil A-A' con la geología que corta |
| `raster_seccion_geologica` | Sección geológica A-A': contactos y fallas en profundidad con el buzamiento aparente de tus medidas; PNG, SVG y CSV |
| `web_geocodificar` | Ubica un lugar por su nombre: bbox en grados y zona UTM |
| `web_buscar_fuentes` | Catálogo de fuentes por tema y región |
| `web_explorar_arcgis` | Servicios, capas y campos de un servidor ArcGIS REST |
| `web_descargar_arcgis` | Descarga de una capa ArcGIS REST recortada y filtrada |
| `web_capas_wms` | Capas de un servicio WMS |
| `web_buscar_imagenes` | Escenas Sentinel-2 o Landsat ordenadas por nubosidad |
| `web_descargar_imagen` | Recorte de bandas y compuesto multibanda |
| `web_dem` | DEM Copernicus de 30 m, opcionalmente reproyectado |
| `web_cobertura` | Cobertura del suelo ESA WorldCover de 10 m |
| `web_osm` | Vías, ríos, lagunas, poblados, minas y más de OpenStreetMap |
| `web_descargar_archivo` | Descarga segura de un archivo de datos con descompresión |
| `qgis_estado`, `qgis_capas`, `qgis_info_capa` | Proyecto, capas y detalle de cada capa |
| `qgis_cargar`, `qgis_cargar_servicio` | Archivos y servicios WMS, WFS, XYZ y ArcGIS REST |
| `qgis_atributos`, `qgis_valores`, `qgis_seleccionar` | Atributos, valores únicos y selección por expresión |
| `qgis_actualizar_campo` | Calculadora de campos, en una copia por defecto |
| `qgis_buscar_algoritmos`, `qgis_ayuda_algoritmo`, `qgis_algoritmo` | Cualquier algoritmo de Processing: QGIS, GDAL, GRASS y SAGA |
| `qgis_estilo`, `qgis_etiquetas` | Simbología simple, categorizada, graduada, ráster y sombreado; etiquetas |
| `qgis_zoom`, `qgis_organizar` | Vista, orden, nombre y visibilidad de capas |
| `qgis_guardar_capa` | Exportación a SHP, GPKG, GeoJSON, KML, XLSX, CSV, DXF o TIF |
| `qgis_ver_mapa`, `qgis_ver_layout` | Imagen del mapa o del layout para revisión |
| `qgis_crear_layout`, `qgis_exportar_layout` | Layout con título, leyenda, escala, norte y grilla, o con plantilla `.qpt` (con mapas de ubicación y detalle) |
| `qgis_abrir_layout` | Abre el layout en el diseñador de QGIS para seguir editándolo a mano |
| `qgis_proyecto` | Guardar como, guardar, abrir, cambiar el CRS y el color de fondo del proyecto |
| `qgis_python` | PyQGIS libre (desactivado por defecto) |
| `arcgis_estado`, `arcgis_proyecto`, `arcgis_describir` | Licencia y extensiones, contenido de `.aprx` y `.mxd`, descripción de datos |
| `arcgis_buscar_herramientas`, `arcgis_ayuda`, `arcgis_herramienta` | Cualquier herramienta de arcpy, incluida Spatial Analyst |
| `arcgis_agregar_capas`, `arcgis_cambiar_textos` | Capas y textos del layout, siempre en una copia |
| `arcgis_exportar_layout`, `arcgis_ver_layout` | Exportación a PDF, PNG, JPG o TIF y vista previa |
| `arcgis_crear_proyecto` | Proyecto `.aprx` nuevo en ArcGIS Pro, con su geodatabase y el CRS pedido |
| `arcgis_estilo`, `arcgis_etiquetas` | Simbología simple, por valores únicos, ráster estirado o desde un `.lyrx`; etiquetas (en una copia) |
| `arcgis_organizar` | Visibilidad, nombre, orden y quitar capas en Pro (en una copia) |
| `arcgis_crear_layout` | Layout desde una plantilla `.pagx` del perfil: mapa principal, ubicación y detalle, leyenda y textos |
| `arcgis_python` | arcpy libre (desactivado por defecto) |

</details>

**Recetas y recursos.** Las recetas `plan_de_trabajo`, `elegir_idea`, `perfil_geologico`, `mapa_de_mi_zona`,
`unir_tablas` y `datos_de_mi_zona` guían al asistente por los
trabajos más frecuentes. Los recursos `chaski://fuentes` (catálogo) y `chaski://guia` (convenciones de zona y UTM)
le dan contexto sin gastar llamadas.

# **6. Fuentes de datos**

---
| Fuente | Contenido | Acceso | Licencia |
|---|---|---|---|
| GEOCATMIN (INGEMMET) | Geología 50k y 100k, fallas, geoquímica, catastro minero, peligros | ArcGIS REST | Pública, con cita |
| IGN (IDEP) | Cartografía base, hidrografía, curvas de nivel, vías, centros poblados | ArcGIS REST | Pública, con cita |
| ANA (SNIRH) | Cuencas, ríos, lagunas, estaciones | ArcGIS REST | Pública, con cita |
| SENAMHI | Precipitación, temperatura, heladas | WMS | Pública, con cita |
| CENEPRED (SIGRID) | Peligro, vulnerabilidad y riesgo | ArcGIS REST | Pública, con cita |
| Copernicus DEM GLO-30 | Elevación mundial de 30 m | COG en AWS | Libre con atribución |
| Sentinel-2 L2A | Imágenes de 10 m | STAC (Earth Search) | Libre con atribución |
| ESA WorldCover | Cobertura del suelo de 10 m | STAC (Planetary Computer) | CC BY 4.0 |
| Planetary Computer | Landsat, Sentinel-1, MODIS, NASADEM y más | STAC | Según la colección |
| OpenStreetMap | Vías, ríos, poblados, minas, servicios | Overpass, con servidores de respaldo | ODbL |
| Portales de descarga | GEO GPS Perú, INEI, MINAM, CHIRPS, NASA Earthdata, USGS, Copernicus Data Space, OpenTopography, Natural Earth | Guía de descarga | Según el portal |

El catálogo vive en [`src/chaski_gis/catalogo/fuentes.yaml`](src/chaski_gis/catalogo/fuentes.yaml). Un flujo de
GitHub Actions comprueba cada semana que los servicios sigan respondiendo.

# **7. Seguridad**

---
- **Sin sobrescritura.** Cada resultado se guarda en un archivo nuevo (`_unido`, `_actualizado`, `_1`) y los cambios
  en proyectos `.qgz`, `.aprx` y `.mxd` se guardan en una copia.
- **Canal local.** El complemento de QGIS escucha solo en `127.0.0.1` y exige una clave generada en cada conexión.
- **Descargas controladas.** Solo se aceptan formatos de datos; los ZIP se extraen sin rutas que salgan de la carpeta
  de destino y con un límite de tamaño.
- **Carpetas permitidas.** Con `CHASKI_CARPETAS`, Chaski solo lee y escribe dentro de las carpetas indicadas.
- **Código libre desactivado.** `qgis_python` y `arcgis_python` se habilitan a mano desde el menú del complemento o con
  `CHASKI_PERMITIR_PYTHON=1`.
- **Chat con permisos.** El chat pide confirmación antes de herramientas que quitan, reemplazan o ejecutan código, y
  las claves de los proveedores se guardan solo en el perfil de QGIS de tu equipo.
- **Sin telemetría.** Nada se envía a servidores propios. El registro de órdenes queda en tu equipo
  (`~/.chaski_gis/chaski_gis.log`).

Para reportar una vulnerabilidad, consulta [`SECURITY.md`](SECURITY.md).

# **8. Configuración**

---
| Variable | Uso |
|---|---|
| `CHASKI_DESCARGAS` | Carpeta de descargas (por defecto `Documentos\Chaski_GIS\descargas`) |
| `CHASKI_CARPETAS` | Carpetas permitidas, separadas por `;` (sin definir: sin restricción) |
| `CHASKI_PERFIL` | Carpeta del perfil de estilo privado: plantillas `.qpt` y `.pagx`, estilos `.qml` y `.lyrx` |
| `CHASKI_PERMITIR_PYTHON` | `1` para permitir código arcpy libre |
| `CHASKI_GRUPOS` | Publica solo algunos grupos de herramientas (p. ej. `qgis,web`), para modelos con poco contexto |
| `CHASKI_ARCGIS_INACTIVO` | Minutos sin uso antes de liberar la licencia de ArcGIS (por defecto 15) |
| `CHASKI_ARCGIS_PYTHON` | Ruta a `propy.bat` si ArcGIS Pro está en otra ubicación |
| `CHASKI_ARCMAP_PYTHON` | Ruta al `python.exe` de ArcMap si no está en `C:\Python27` |
| `CHASKI_LOG` | Archivo del registro de órdenes |
| `EARTHDATA_TOKEN`, `OPENTOPOGRAPHY_KEY` | Claves gratuitas propias (también en `~/.chaski_gis/claves.json`) |

**Perfil de estilo privado.** El código es abierto, tus plantillas no tienen por qué serlo. Guárdalas fuera del
repositorio y apunta `CHASKI_PERFIL` a esa carpeta; `qgis_crear_layout` las usa con el parámetro `plantilla`. En una
plantilla `.qpt`, los elementos con id `titulo`, `subtitulo`, `autor`, `fuente` y `sistema` se completan
automáticamente; la leyenda muestra solo las capas pedidas y la escala y la grilla se ajustan a la zona. La plantilla
se puede pedir por su nombre (`plantilla="mi_a4_vertical"`) y `estilo_perfil` lista las que tienes.

# **9. Arquitectura y pruebas**

---
```
src/chaski_gis/          Servidor MCP
  server.py              78 herramientas, recetas, recursos y línea de comandos
  nucleo.py              Registro, anotaciones y carpetas permitidas
  locales.py             Lectura, comparación, unión y conversión de datos locales
  web.py                 Catálogo, ArcGIS REST, WMS, STAC, DEM, WorldCover, OSM y descargas
  puentes.py             Canal con QGIS y trabajadores arcpy persistentes
  arcgis_trabajador.py   Se ejecuta dentro de ArcGIS Pro (Python 3) o ArcMap (Python 2.7)
  seguridad.py           Rutas libres, descargas y extracción segura
  clientes.py            chaski-gis configurar: conexión con Claude Desktop, Codex, Gemini CLI, Cursor y otros
qgis_plugin/chaski_gis/  Complemento de QGIS (GPL v2+)
  panel.py               Panel de chat y ajustes (Qt5 y Qt6)
  chat/                  Agente, proveedores de IA, cliente MCP, agentes de terminal y catálogo de QGIS directo
scripts/                 Generador del catálogo de QGIS directo
pruebas/                 Pruebas automáticas y arnés de QGIS sin interfaz
docs/                    Hoja de ruta y ejemplo de la Cordillera Blanca
```

Las pruebas automáticas cubren datos locales, seguridad, servicios web, el registro de herramientas, una sesión
completa por el protocolo MCP, el trabajador arcpy (con un arcpy simulado, para que corran en cualquier equipo) y el
chat: proveedores simulados con el formato de OpenAI y de Anthropic contra el servidor real, reintentos, permisos,
modo ligero, modelos sin visión y la configuración de clientes.
GitHub Actions revisa el estilo con ruff y ejecuta las pruebas en cada cambio.

```bash
.venv/Scripts/python -m pytest
```

La prueba de integración con QGIS levanta QGIS sin interfaz y ejecuta 32 órdenes reales:

```bash
set CHASKI_CONEXION=%TEMP%\chaski_prueba
"C:\Program Files\QGIS 3.44\bin\python-qgis-ltr.bat" pruebas/qgis_arnes.py 9881
.venv/Scripts/python pruebas/probar_qgis.py <carpeta_datos> <carpeta_salida>
```

El panel de chat se prueba dentro de QGIS con un proveedor simulado y el canal local real:

```bash
"C:\Program Files\QGIS 3.44\bin\python-qgis-ltr.bat" pruebas/probar_panel.py <carpeta_salida>
```

Probado en Windows 11 con QGIS 3.44 y 4.2, ArcGIS Pro 3.6 y ArcMap 10.8. Lo que viene está en la
[hoja de ruta](docs/HOJA_DE_RUTA.md).

# **10. Contribuir y citar**

---
Las contribuciones son bienvenidas: nuevas fuentes de datos, herramientas y correcciones. Revisa
[`CONTRIBUTING.md`](CONTRIBUTING.md) antes de abrir un pull request y usa las plantillas de
[issues](https://github.com/HeisenbergPy/Chaski-GIS/issues) para reportar errores o proponer mejoras.

Si Chaski GIS te sirvió en una tesis, un informe o una publicación, puedes citarlo con el botón *Cite this repository*
de GitHub (archivo [`CITATION.cff`](CITATION.cff)).

# **11. Licencia**

---
**Chaski GIS by AndeanX**, creado por Team AndeanX. Copyright 2026 Team AndeanX.

- Servidor MCP: [Apache 2.0](LICENSE). Al usarlo, modificarlo o redistribuirlo, conserva el aviso de
  [`NOTICE`](NOTICE) y el crédito "Chaski GIS by AndeanX".
- Complemento de QGIS: GNU GPL v2 o posterior, como exige QGIS ([`LICENSE`](qgis_plugin/chaski_gis/LICENSE)).
- "Chaski GIS", "AndeanX" y sus logotipos son marcas de AndeanX y no están cubiertos por la licencia del código.
- Los datos descargados conservan la licencia de cada proveedor.

<p align="center">
  <a href="https://andeanx.netlify.app"><img src="https://img.shields.io/badge/AndeanX-andeanx.netlify.app-701fed?style=for-the-badge" alt="Sitio de AndeanX"></a>
</p>
<p align="center"><sub>Hecho en Perú por <a href="https://andeanx.netlify.app">Team AndeanX</a></sub></p>
