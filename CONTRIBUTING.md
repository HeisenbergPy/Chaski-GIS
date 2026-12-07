# Contribuir a Chaski GIS

Gracias por querer mejorar Chaski GIS. Estas pautas mantienen el proyecto confiable para quienes trabajan con datos
reales.

## Antes de empezar

- Para errores, abre un issue con la plantilla *Reportar un error* e incluye la salida de `chaski-gis diagnostico`.
- Para ideas grandes (una herramienta nueva, otra fuente de datos), abre primero un issue con la plantilla *Proponer
  una mejora* para acordar el enfoque.

## Entorno de desarrollo

```bash
git clone https://github.com/HeisenbergPy/Chaski-GIS.git
cd Chaski-GIS
uv venv --python 3.12
uv pip install -e ".[pruebas]"
```

## Reglas del proyecto

1. **Nunca sobrescribir datos del usuario.** Todo resultado va a un archivo nuevo (`seguridad.ruta_libre`) y los
   proyectos se guardan en copia.
2. **Cada herramienta lleva título y tipo** (`lee`, `lee_web`, `crea`, `crea_web` o `cambia`) en el decorador
   `@herramienta`, y una descripción corta en español que diga qué hace y qué devuelve.
3. **Cada descarga deja su nota de fuente** (`*_fuente.txt`) con URL, fecha y licencia.
4. **`arcgis_trabajador.py` debe seguir funcionando en Python 2.7** (ArcMap): sin f-strings ni anotaciones de tipo.
5. **El complemento de QGIS debe funcionar en QGIS 3.28 a 4.x**: usa `_enum` para las constantes que cambiaron de
   lugar en Qt6.
6. Mensajes de error en español claro, que digan qué hacer.

## Antes de abrir un pull request

```bash
uvx ruff check src pruebas qgis_plugin docs
uvx ruff format src pruebas qgis_plugin docs
.venv/Scripts/python -m pytest
```

Si tocaste el complemento de QGIS, corre también la prueba de integración descrita en el README. Agrega pruebas para
todo comportamiento nuevo y una línea en `CHANGELOG.md`.

## Licencia de las contribuciones

Al contribuir aceptas que tu aporte se publique bajo la licencia del componente que modificas: Apache 2.0 para el
servidor y GPL v2 o posterior para el complemento de QGIS.
