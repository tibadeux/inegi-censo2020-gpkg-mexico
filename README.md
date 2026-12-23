# inegi-censo2020-gpkg-mexico
# Censo 2020 de México en GeoPackage (INEGI + Python)

Pipeline en Python que descarga automáticamente desde los servidores oficiales del **INEGI** los microdatos urbanos del **Censo de Población y Vivienda 2020 (RESAGEBURB)** y el **Marco Geoestadístico Nacional 2020**, limpia las 222 variables censales, reproyecta las geometrías a `EPSG:6372` y construye un único archivo **`mexico_censo2020.gpkg`** listo para abrir en QGIS, ArcGIS Pro o GeoPandas.

## ¿Qué resuelve este script?

Trabajar con el Censo 2020 a escala nacional suele requerir descargar manualmente 64 archivos comprimidos, unir tablas por estado y resolver errores de tipo de dato en las columnas numéricas (asteriscos `*` por confidencialidad, `N/A`, `N/D` y pérdida de ceros a la izquierda en `CVEGEO`).

Este script automatiza todo el flujo en una sola ejecución:

1. **Autoinstala dependencias faltantes** (`geopandas`, `pandas`, `pyogrio`) en el intérprete actual.
2. **Descarga y valida** los archivos `.zip` oficiales del INEGI para las 32 entidades federativas (con reintentos y soporte para reanudar si se interrumpe la conexión).
3. **Extracción selectiva:** conserva únicamente el CSV censal (`RESAGEBURB`) y los shapefiles de AGEB urbana (`*a.shp`) y manzana (`*m.shp`), descartando capas innecesarias para ahorrar espacio en disco.
4. **Limpieza estadística:**
   - Excluye filas de totales agregados (`AGEB == '0000'`).
   - Construye la clave oficial **`CVEGEO` como texto** conservando ceros a la izquierda (13 caracteres para AGEB urbana, 16 para manzana).
   - Convierte todas las columnas numéricas a partir de `POBTOT` a tipo numérico real (`float64` para los 7 promedios/razones decimales e `int64` para el resto), reemplazando `*`, `N/A`, `N/D` y vacíos por el valor centinela **`-9999`**.
5. **Procesamiento eficiente en RAM:** reproyecta a **`EPSG:6372`** (ITRF2008 / CCL México), une por `CVEGEO` y escribe estado por estado en el GeoPackage usando `pyogrio`, liberando memoria al terminar cada entidad.

## Requisitos

- **Python 3.8 o superior** (Windows, macOS o Linux).
- **Conexión a internet estable** para descargar los datos oficiales del INEGI.
- **Espacio libre en disco:**
  - Prueba rápida (3 estados): ~1–2 GB libres.
  - Corrida nacional completa (32 estados): **15–20 GB libres** recomendados (menos si activas `BORRAR_INTERMEDIOS = True`).
- **Librerías de Python:** `geopandas`, `pandas` y `pyogrio` *(el script verifica e instala automáticamente las que falten al iniciar)*.

## Cómo usarlo

### 1. Clona o descarga el repositorio

```bash
git clone [https://github.com/tibadeux/inegi-censo2020-gpkg-mexico.git](https://github.com/tibadeux/inegi-censo2020-gpkg-mexico.git)
cd inegi-censo2020-gpkg-mexico
```

### 2. Ejecuta el script

Para construir la base **nacional completa (32 estados)**:

```bash
python build_mexico_censo2020_gpkg.py
```

*(Si deseas hacer primero una prueba rápida de 2–3 minutos, ejecuta `build_peninsula_censo2020_gpkg.py` para Campeche, Quintana Roo y Yucatán; los archivos descargados se reutilizan automáticamente cuando corras el script nacional.)*

### 3. Opciones configurables dentro del script

En la sección `2. CONFIGURACIÓN GENERAL` puedes ajustar:

- `BORRAR_ZIPS = True`: elimina cada `.zip` inmediatamente después de extraer los archivos necesarios.
- `BORRAR_INTERMEDIOS = False`: cámbialo a `True` si deseas borrar también los CSV y shapefiles de cada estado tras anexarlos al GeoPackage y quedarte únicamente con `mexico_censo2020.gpkg`.
- `CENTINELA_NULO = -9999`: valor numérico asignado a celdas confidenciales o sin dato (`*`, `N/A`, `N/D`).

## Estructura generada

Al ejecutarse, el script crea automáticamente la carpeta `censo_2020/` en el mismo directorio:

```text
censo_2020/
├── 00_zips_inegi/          # Descargas temporales (.zip)
├── 01_censo_csv/           # Tablas RESAGEBURB por entidad
├── 02_mgn_shapes/          # Shapefiles extraídos (AGEB y manzana por estado)
└── mexico_censo2020.gpkg   # GeoPackage nacional listo para QGIS
    ├── agebs_censo2020     # Polígonos de AGEBs urbanas (CVEGEO: 13 dígitos)
    └── manzanas_censo2020  # Polígonos de manzanas urbanas (CVEGEO: 16 dígitos)
```

> **Nota para análisis en QGIS / Python:** Al calcular sumas, promedios o estadísticas descriptivas sobre cualquier variable censal, filtra previamente los registros con valor `-9999` (por ejemplo, `"POBTOT" >= 0`) para no distorsionar los resultados con los datos reservados por confidencialidad del INEGI.

## Fuentes de datos oficiales

- **INEGI (2020).** *Principales resultados por AGEB y manzana urbana. Censo de Población y Vivienda 2020.*
- **INEGI (2020).** *Marco Geoestadístico. Censo de Población y Vivienda 2020* (Catálogo `889463807469`).

## Autor

**Gerardo Daniel López Montejo**  
Universidad Autónoma del Estado de Quintana Roo (UQROO)  
[Sitio web](https://tibadeux.github.io) · [LinkedIn](https://www.linkedin.com/in/gerardo-daniel-lopez-montejo/)
