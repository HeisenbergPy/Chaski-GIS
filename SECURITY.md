# Seguridad

## Versiones con soporte

| Versión | Soporte |
|---|---|
| 0.1.x | Sí |

## Reportar una vulnerabilidad

No abras un issue público. Usa el reporte privado de GitHub: pestaña **Security**, botón **Report a vulnerability**.
Describe el problema, cómo reproducirlo y su posible impacto. Responderemos en un plazo de siete días y te
mantendremos al tanto hasta publicar la corrección.

## Alcance

Nos interesan especialmente:

- Escritura o lectura fuera de las carpetas permitidas (`CHASKI_CARPETAS`) o sobrescritura de archivos del usuario.
- Extracción de ZIP con rutas que salgan del destino.
- Acceso al canal local del complemento de QGIS sin la clave de la sesión.
- Ejecución de código cuando `qgis_python` o `arcgis_python` están desactivados.
