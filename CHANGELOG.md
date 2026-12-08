# Novedades de Chaski GIS by AndeanX

## 0.5.0 (diciembre de 2026)

**Instalar el complemento de QGIS:** descarga `chaski_gis_qgis_v0.5.0.zip` de esta página y, en QGIS, entra a
*Complementos > Administrar e instalar > Instalar a partir de ZIP*. Para ArcGIS, `chaski_gis_arcgis_v0.5.0.zip`.

### Menos tokens en cada mensaje
- Las definiciones de las 80 herramientas ocupan un tercio menos: se quitaron los títulos y las alternativas nulas
  que pydantic agrega solo a cada parámetro. Lo que acepta cada herramienta no cambia.
- Los resultados van en JSON compacto, sin sangría.
- `qgis_ver_mapa`, `qgis_ver_layout` y `arcgis_ver_layout` devuelven un JPEG de 1200 px de lado mayor en lugar de un
  PNG grande (unas cuatro veces menos tokens). Con `nitida=True` sale de 1600 px para leer textos pequeños. El modo
  QGIS directo del chat hace lo mismo.
- Chat con Claude por API: caché de instrucciones (herramientas y reglas con una marca fija y la conversación con una
  automática), así cada vuelta del agente relee lo ya enviado a una fracción del precio.
- Valores por defecto más cortos: `qgis_atributos` devuelve 25 filas, `qgis_buscar_algoritmos` 20 resultados y el
  chat recorta cada resultado a 8 000 caracteres.

### Cuencas sin programas abiertos
- `raster_cuenca`: rellena depresiones (Priority-Flood + ε, Barnes et al. 2014), calcula dirección D8 y acumulación,
  ajusta el punto de salida al cauce más cercano y delimita la cuenca. Entrega un GPKG con la cuenca, la salida y los
  cauces con su orden de Strahler, el raster de área acumulada en km², una figura y la morfometría: área, perímetro,
  compacidad de Gravelius, factor de forma de Horton, cotas, relieve, densidad de drenaje e integral hipsométrica,
  con una lectura breve de cada índice. Avisa si la cuenca toca el borde del DEM.
- En el DEM de 30 m de Cajamarca (1,4 millones de celdas) tarda unos 6 segundos.

### Interpolación sin programas abiertos
- `raster_interpolar`: kriging ordinario (semivariograma esférico, exponencial o gaussiano, elegido por el mejor
  ajuste) o IDW, con validación cruzada dejando uno fuera (RMSE, error medio y R²) para comparar métodos, raster de
  desviación del kriging y figura con el mapa y el semivariograma.
- Para geoquímica: interpola en log10 cuando los datos tienen fuerte sesgo, toma los valores `<LD` como la mitad del
  límite, promedia muestras repetidas en el mismo lugar y recorta a la envolvente de los puntos (o a una máscara) para
  no extrapolar.

## 0.4.0 (diciembre de 2026)

**Instalar en ArcGIS:** descarga `chaski_gis_arcgis_v0.4.0.zip`, descomprímelo en una carpeta fija y agrega
`Chaski GIS.pyt` como caja de herramientas (las instrucciones van en `LEEME.txt`). El complemento de QGIS sigue en
`chaski_gis_qgis_v0.4.0.zip`.

### Chat en ArcGIS Pro y ArcMap
- Nueva caja de herramientas `Chaski GIS.pyt` con la herramienta *Abrir chat de Chaski GIS*. Abre una ventana al
  costado de la pantalla con el mismo chat del complemento de QGIS: los mismos agentes (Claude Code, Codex, Gemini
  CLI y proveedores por API), el tema negro y el indicador de uso de tokens.
- Al pulsarla, la herramienta lee el proyecto abierto (mapa activo, capas con su origen, sistema de coordenadas y
  layouts) y se lo pasa al chat. Si la ventana ya está abierta, solo actualiza el proyecto.
- El chat trabaja con las herramientas `arcgis_*`, `datos_*`, `raster_*` y `web_*` sobre la versión guardada del
  proyecto y deja los cambios en una copia `_chaski`. Los archivos que produce aparecen con los botones *Abrir* y
  *Carpeta*, y las vistas previas del layout se amplían con un clic.
- Funciona en ArcGIS Pro 3.x y en ArcMap 10.x; en los dos casos la ventana corre con el Python de ArcGIS Pro. La
  primera vez reutiliza el agente, los modelos y las claves ya configurados en el chat de QGIS.
- La ventana usa Microsoft Edge (o Chrome) en modo aplicación y un servidor que solo escucha en la propia PC, con una
  clave por sesión. Se cierra sola tras 15 minutos sin uso.

### Motor del chat
- `Agente` y `AgenteCLI` aceptan reglas, grupos de herramientas y contexto propios, para usar el mismo motor fuera
  de QGIS.

## 0.3.3 (diciembre de 2026)

**Instalar el complemento de QGIS:** descarga `chaski_gis_qgis_v0.3.3.zip` de esta página y, en QGIS, entra a
*Complementos > Administrar e instalar > Instalar a partir de ZIP*.

### Indicador de uso de tokens
- En la esquina superior derecha del chat hay un anillo con lo que queda. El anillo exterior es la memoria del chat:
  cuánto ocupa la conversación en la ventana de contexto del modelo. El interior es el plan o el límite del
  proveedor. En el centro va el porcentaje libre de lo más limitante.
- Al pulsarlo se abre el detalle con barras: memoria usada de la ventana (p. ej. 76 k de 1 M), las ventanas de
  5 horas y de la semana de Claude Code con la hora en que se renuevan, y los límites por minuto que informan Groq,
  OpenAI, OpenRouter y Claude por API. Al pie, los tokens de entrada y salida del chat.
- Claude Code y Codex informan su ventana exacta; para el resto se usa la publicada por el proveedor o la que trae
  su lista de modelos, y se marca como aproximada. El indicador es solo informativo: no corta el trabajo.

### Chat
- Tema negro por defecto, con degradados y el morado de AndeanX: cabecera con brillo, tarjetas con fondo difuminado,
  mensajes con degradado, halo al escribir y botón redondo de envío. En *Ajustes > Comportamiento > Apariencia* se
  puede volver a seguir el tema de QGIS.
- Los enlaces de las respuestas usan el color del tema (el azul por defecto no se leía sobre negro).

## 0.3.2 (diciembre de 2026)

**Instalar el complemento de QGIS:** descarga `chaski_gis_qgis_v0.3.2.zip` de esta página y, en QGIS, entra a
*Complementos > Administrar e instalar > Instalar a partir de ZIP*.

### Imagen satelital de alta resolución
- `qgis_cargar_servicio` con `tipo="satelite"` carga Google, Google con nombres, Bing o Esri (World Imagery y
  Clarity). Con `capa="auto"` mide en la zona del mapa hasta qué zoom tiene imagen real cada servidor y carga el más
  nítido. En Puylucana (Cajamarca): Google llega al zoom 20 (≈0,15 m/píxel), Bing al 19 (≈0,3 m) y Esri al 17
  (≈1,2 m).
- Cada capa satelital se carga con el zoom máximo real del lugar. Antes todas iban con un tope fijo de 19 y, donde
  Esri no tiene imagen, al acercarse aparecían cuadros grises («Map data not yet available»).
- Las capas `xyz` aceptan `zmax`. El catálogo de fuentes incluye estas imágenes y su licencia: se pueden ver y usar
  en mapas con su crédito, pero no descargar en bloque.

### Chat
- Interfaz nueva, en tema claro u oscuro según QGIS: bienvenida con ejemplos que se pueden pulsar, burbujas, tarjetas
  de herramientas con estado y tiempo, avisos y caja de escritura con el botón Enviar.
- Si el modelo elegido ya no existe, agotó su cuota gratis o está saturado, el agente sigue con otro del mismo
  proveedor y avisa. Gemini usa `gemini-3.5-flash-lite` por defecto, porque `gemini-2.5-flash` ya no está disponible
  para claves nuevas.
- Batería de 11 pedidos reales (`pruebas/bateria_agente.py`): Gemini 3.5 Flash Lite, gratis, resuelve los 11. Los dos
  fallos que encontró (puntos y renombrar un campo) se corrigieron en esta versión.

### Robustez
- Una distancia en metros aplicada a una capa en grados (p. ej. un rectángulo de 10 000 sobre EPSG:4326) se detiene
  con una explicación, en vez de crear geometrías inválidas.
- Al poner una zona UTM que no corresponde al lugar de las capas (p. ej. 27S en Cajamarca) avisa cuál es la correcta.
- Rampas con nombres comunes que QGIS no trae: `terrain`, `elevacion`, `pendiente`, `ndvi`, `agua`, `jet`, `gray`...
- `datos_crear` acepta coordenadas escritas como texto ("780500, 9201000"); antes los puntos quedaban mal ubicados.
- Renombrar un campo cambiando solo mayúsculas (`nombre` a `NOMBRE`) ya funciona; QGIS lo tomaba como un campo repetido.
- La prueba de integración con QGIS se niega a correr contra un QGIS con un proyecto abierto.

## 0.3.1 (diciembre de 2026)

**Instalar el complemento de QGIS:** descarga `chaski_gis_qgis_v0.3.1.zip` de esta página y, en QGIS, entra a
*Complementos > Administrar e instalar > Instalar a partir de ZIP*.

### Secciones geológicas
- El subsuelo se arma con la columna estratigráfica: orden por edad (o `columna`, de la más joven a la más antigua) y
  espesores de la capa (`GROSOR_M`/`GROSOR_I` de INGEMMET) o de `espesores`. Las capas siguen el campo de buzamientos
  suavizado, así aparecen en profundidad las unidades que no afloran en la línea; los intrusivos bajan como cuerpos.
- Lámina al estilo de los boletines de INGEMMET y de la norma FGDC-STD-013-2006: colores oficiales, tramas por
  litología, leyenda ordenada por edad con el nombre de cada unidad, fallas con su cinemática (inversa, normal,
  dextral, sinestral) y su buzamiento supuesto según la vergencia, ejes de pliegues, ríos y poblados que cruza,
  ejes de cota a ambos lados, escala gráfica, rumbo, exageración vertical y fuente al pie.
- Lee tal cual las capas de GEOCATMIN: buzamientos con dirección en texto (NE, SO...), dominios de fallas y pliegues,
  y nombres vacíos `<Null>`.
- Nuevos parámetros de `raster_seccion_geologica`: `pliegues`, `lugares`, `campo_litologia`, `campo_nombre`, `fuente`,
  `columna` y `espesores`.

### Mapas
- Layout por defecto nuevo: marco y coordenadas UTM en azul a los cuatro lados, rosa de los vientos, escala gráfica en
  kilómetros y escala numérica redondeada, mapa de ubicación con el departamento resaltado, cintas de UBICACIÓN y
  SIMBOLOGÍA y membrete con autor, sistema y fuente.
- `web_descargar_arcgis` guarda los colores del servicio en la columna `COLOR_OFICIAL` (también los de rellenos con
  trama) y `qgis_estilo` categorizado los usa solos: la geología 50k sale con la simbología oficial de INGEMMET.

### Otros
- Nuevo ejemplo reproducible: [`docs/demo/cajamarca.py`](docs/demo/cajamarca.py) (mapa A3 y sección A-A').
- El chat avisa en español, una sola vez, cuando un agente llega al límite de uso de su plan.
- Imágenes del README rehechas y diagrama de arquitectura generado desde el servidor (`scripts/diagramas.py`).

## 0.3.0 (diciembre de 2026)

**Instalar el complemento de QGIS:** descarga `chaski_gis_qgis_v0.3.0.zip` de esta página y, en QGIS, entra a
*Complementos > Administrar e instalar > Instalar a partir de ZIP*.

### Chat dentro de QGIS (nuevo)
- El botón de Chaski GIS abre un panel de chat al costado del mapa: el pedido, cada herramienta que se ejecuta (con
  sus argumentos y su resultado), las vistas del mapa y la respuesta, sin salir de QGIS. Funciona en QGIS 3.28 a 4.x.
- Agentes y modelos que se cambian desde el panel: Google Gemini, Groq, OpenRouter, GitHub Models y Mistral (con
  opciones gratuitas), Ollama y LM Studio (en tu PC), Claude, OpenAI y DeepSeek por API, cualquier servicio compatible
  con OpenAI, y los agentes Claude Code, Codex y Gemini CLI con tu propia cuenta.
- La lista de modelos se pide al proveedor; en OpenRouter aparecen primero los gratuitos con herramientas.
- Modo ligero para modelos gratuitos: empieza con las herramientas de QGIS y del asesor y activa los demás grupos
  cuando el pedido los necesita.
- Reintentos ante límites de uso y servicios saturados; sigue sin imágenes si el modelo no tiene visión; errores
  explicados (clave, modelo, herramientas, servidor local apagado).
- Permiso en pantalla antes de herramientas que quitan, reemplazan o ejecutan código; botón para detener.
- Modo QGIS directo: sin el servidor instalado, el chat trabaja con las 24 herramientas de QGIS.
- Cada pedido lleva al modelo las capas y el CRS del proyecto abierto.

### Servidor
- `chaski-gis configurar <programa>`: conecta Chaski GIS con Claude Desktop, Claude Code, Codex, Gemini CLI, Cursor,
  VS Code, Windsurf o LM Studio sin borrar sus otros servidores (deja una copia `.bak-chaski`).
- `chaski-gis --http`: servidor MCP por HTTP, solo en esta PC.
- `chaski-gis herramientas`: herramientas por grupo y lo que ocupan en tokens.
- `CHASKI_GRUPOS`: publica solo algunos grupos de herramientas, para modelos con poco contexto.

## 0.2.1 (diciembre de 2026)

**Instalar el complemento de QGIS:** descarga `chaski_gis_qgis_v0.2.1.zip` de esta página y, en QGIS, entra a
*Complementos > Administrar e instalar > Instalar a partir de ZIP*.

- `raster_seccion_geologica` (nuevo): sección geológica interpretativa entre dos puntos. Proyecta cada contacto y cada
  falla en profundidad con el buzamiento aparente de tus medidas estructurales (o del que indiques por unidad), deja
  los depósitos cuaternarios como un manto delgado, marca como inferidos los contactos bajo cobertura, colorea por edad
  y entrega PNG, SVG editable y la tabla de contactos. El asesor la recomienda con el flujo *Sección geológica con
  buzamientos* y la receta `seccion_geologica`.
- `qgis_estilo` acepta una rampa de colores propia (`rampa='#2d6a4f,#f1e3c6,#8d6e63,#ffffff'`), p. ej. para tintas
  hipsométricas en el relieve.
- `qgis_organizar` pone capas en grupos del árbol de capas (`grupo='Ubicación'`), para entregar proyectos ordenados.
- `qgis_crear_layout` acepta `textos` para llenar el título, el autor y los demás campos de la plantilla en un paso.
- Una capa de un GeoPackage se carga con el nombre que le pidas.
- Ícono nuevo con el emblema oficial de Chaski GIS.
- Video de instalación paso a paso en el README.

## 0.2.0 (diciembre de 2026)

**Instalar el complemento de QGIS:** descarga `chaski_gis_qgis_v0.2.0.zip` de esta página y, en QGIS, entra a
*Complementos > Administrar e instalar > Instalar a partir de ZIP*.

### Asesor (nuevo)
- `chaski_recomendar`: dile qué quieres lograr con tus palabras y arma el paso a paso (fuentes, herramientas de cada
  paso, tipo de mapa, colores, escala y errores comunes). Sabe 17 tipos de trabajo: mapa de ubicación, geológico,
  relieve, pendientes, cuencas, susceptibilidad, inundación, vegetación, cambio de cobertura, alteración hidrotermal,
  catastro minero, datos de campo, perfiles, mapas censales, accesibilidad, línea base ambiental y geoquímica.
- `chaski_ideas`: proyectos y tesis por tema y nivel, con su pregunta y producto.
- `chaski_consejo`: ayuda a decidir clases, colores, proyección, escala, layout, leyenda, DEM, imágenes,
  normalización, interpolación, calidad de datos y formatos de entrega.
- `chaski_capacidades`: todo lo que hace por grupo y lo que todavía no hace.
- Recetas nuevas: `plan_de_trabajo`, `elegir_idea` y `perfil_geologico`.

### Sin abrir QGIS ni ArcGIS (nuevo)
- `datos_geoproceso`: buffer, recortar, intersectar, diferencia, unión espacial, contar puntos en polígonos,
  disolver, medir (ha, km, UTM), centroides, simplificar y envolvente.
- `datos_crear`: puntos, líneas o polígonos desde coordenadas (p. ej. vértices de una concesión).
- `datos_convertir`: SHP, GPKG, GeoJSON, KML, KMZ, GPX, DXF, CSV y Excel (lee KMZ y KML con carpetas).
- `datos_coordenadas`: grados, grados-minutos-segundos y UTM, en los dos sentidos.
- `datos_estadisticas` y `datos_grafico`: área por unidad, totales por grupo y gráficos PNG para informes.
- `raster_terreno`, `raster_indice` (NDVI, NDWI, NBR, SAVI, EVI y razones para óxidos de hierro y arcillas),
  `raster_recortar`, `raster_reclasificar` (con hectáreas por clase), `raster_estadisticas` (por polígono) y
  `raster_perfil` (perfil A-A' con las unidades geológicas que corta).
- `web_geocodificar`: ubica un lugar por su nombre y da su bbox y su zona UTM.

### Nuevo
- ArcGIS Pro arma proyectos completos: `arcgis_crear_proyecto`, `arcgis_estilo`, `arcgis_etiquetas`,
  `arcgis_organizar` y `arcgis_crear_layout` (plantilla `.pagx` del perfil con mapa principal, ubicación y detalle).
  Todo se guarda en copias del `.aprx`.
- `qgis_abrir_layout` abre el layout en el diseñador de QGIS para seguir editándolo a mano.
- `qgis_crear_layout` acepta `marcos`: capas, encuadre, escala, CRS, recuadro de ubicación y color de fondo por mapa.
- `qgis_cargar` convierte un Excel o CSV con columnas x/y en puntos; `qgis_estilo` permite el modo de mezcla
  (`modo="multiplicar"` para sombreados sobre la geología); `qgis_proyecto` cambia el color de fondo (`accion="fondo"`).

### Mejoras
- `web_descargar_imagen` guarda las tres bandas de la imagen en color verdadero (`visual`) de Sentinel-2.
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
