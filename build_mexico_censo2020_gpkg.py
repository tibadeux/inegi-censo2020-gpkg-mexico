# -*- coding: utf-8 -*-
"""
Pipeline nacional automático: Censo 2020 (RESAGEBURB) + Marco Geoestadístico 2020 (INEGI)
Procesa las 32 entidades federativas de México estado por estado.

Instala automáticamente las dependencias faltantes (geopandas, pandas, pyogrio),
crea `censo_2020/` con sus subcarpetas, descarga, extrae, limpia (-9999),
reproyecta a EPSG:6372 y genera un solo GeoPackage:
  censo_2020/
  ├── 00_zips_inegi/
  ├── 01_censo_csv/
  ├── 02_mgn_shapes/
  └── mexico_censo2020.gpkg
        ├── agebs_censo2020     (CVEGEO 13 dígitos, texto)
        └── manzanas_censo2020  (CVEGEO 16 dígitos, texto)
"""

# =============================================================================
# 0. AUTOINSTALACIÓN DE DEPENDENCIAS FALTANTES (ANTES DE CUALQUIER IMPORT)
# =============================================================================
import importlib.util
import subprocess
import sys

_DEPENDENCIAS = ["geopandas", "pandas", "pyogrio"]
_FALTANTES = [p for p in _DEPENDENCIAS if importlib.util.find_spec(p) is None]
if _FALTANTES:
    print(f"[Setup] Instalando dependencias faltantes: {', '.join(_FALTANTES)}...")
    subprocess.check_call([sys.executable, "-m", "pip", "install", *_FALTANTES])
    print("[Setup] Instalación completada.\n")

# =============================================================================
# 1. IMPORTACIONES
# =============================================================================
import gc
import shutil
import ssl
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import geopandas as gpd
import pandas as pd

# =============================================================================
# 2. CONFIGURACIÓN GENERAL (32 ESTADOS DE MÉXICO)
# =============================================================================
BASE_DIR = Path(__file__).resolve().parent
DIR_PROYECTO = BASE_DIR / "censo_2020"
DIR_ZIPS = DIR_PROYECTO / "00_zips_inegi"
DIR_CENSO = DIR_PROYECTO / "01_censo_csv"
DIR_MGN = DIR_PROYECTO / "02_mgn_shapes"
GPKG_SALIDA = DIR_PROYECTO / "mexico_censo2020.gpkg"

ESTADOS_MGN: Dict[str, str] = {
    "01": "01_aguascalientes.zip",
    "02": "02_bajacalifornia.zip",
    "03": "03_bajacaliforniasur.zip",
    "04": "04_campeche.zip",
    "05": "05_coahuiladezaragoza.zip",
    "06": "06_colima.zip",
    "07": "07_chiapas.zip",
    "08": "08_chihuahua.zip",
    "09": "09_ciudaddemexico.zip",
    "10": "10_durango.zip",
    "11": "11_guanajuato.zip",
    "12": "12_guerrero.zip",
    "13": "13_hidalgo.zip",
    "14": "14_jalisco.zip",
    "15": "15_mexico.zip",
    "16": "16_michoacandeocampo.zip",
    "17": "17_morelos.zip",
    "18": "18_nayarit.zip",
    "19": "19_nuevoleon.zip",
    "20": "20_oaxaca.zip",
    "21": "21_puebla.zip",
    "22": "22_queretaro.zip",
    "23": "23_quintanaroo.zip",
    "24": "24_sanluispotosi.zip",
    "25": "25_sinaloa.zip",
    "26": "26_sonora.zip",
    "27": "27_tabasco.zip",
    "28": "28_tamaulipas.zip",
    "29": "29_tlaxcala.zip",
    "30": "30_veracruzignaciodelallave.zip",
    "31": "31_yucatan.zip",
    "32": "32_zacatecas.zip",
}

CRS_DESTINO = "EPSG:6372"  # ITRF2008 / CCL México (oficial INEGI)
CENTINELA_NULO = -9999

# True = elimina los .zip tras extraer CSV y capas a/m (ahorra varios GB en disco)
BORRAR_ZIPS = True
# True = también elimina los CSV y SHP extraídos de cada estado tras anexarlo al GPKG
BORRAR_INTERMEDIOS = False

COLS_DECIMALES = {
    "REL_H_M",
    "PROM_HNV",
    "GRAPROES",
    "GRAPROES_F",
    "GRAPROES_M",
    "PROM_OCUP",
    "PRO_OCUP_C",
}

# URLs oficiales de INEGI (datosabiertos para Censo 2020 y bvinegi para MGN 2020)
BASE_URL_CENSO = (
    "https://www.inegi.org.mx/contenidos/programas/ccpv/2020/"
    "datosabiertos/ageb_manzana/"
)
BASE_URL_MGN = (
    "https://www.inegi.org.mx/contenidos/productos/prod_serv/contenidos/"
    "espanol/bvinegi/productos/geografia/marcogeo/889463807469/"
)

HEADERS_HTTP = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    )
}


# =============================================================================
# 3. UTILIDADES DE DESCARGA Y EXTRACCIÓN SELECTIVA
# =============================================================================
def inicializar_carpetas() -> None:
    """Crea la carpeta principal `censo_2020` y sus subcarpetas."""
    for carpeta in (DIR_PROYECTO, DIR_ZIPS, DIR_CENSO, DIR_MGN):
        carpeta.mkdir(parents=True, exist_ok=True)


def descargar_zip(
    urls_candidatas: List[str],
    destino: Path,
    reintentos: int = 3,
    timeout: int = 180,
) -> Path:
    """Descarga un ZIP por bloques, verifica que sea un ZIP válido y reintenta si falla."""
    destino.parent.mkdir(parents=True, exist_ok=True)

    if destino.exists():
        if zipfile.is_zipfile(destino):
            print(f"    [OK] ZIP válido ya existe: {destino.name}")
            return destino
        print(f"    [Aviso] Eliminando archivo corrupto previo: {destino.name}")
        destino.unlink()

    tmp_path = destino.with_suffix(destino.suffix + ".part")
    ssl_ctx = ssl.create_default_context()
    ultimo_error: Optional[Exception] = None

    for url in urls_candidatas:
        for intento in range(1, reintentos + 1):
            try:
                print(f"    [Descargando] {url} (intento {intento}/{reintentos})")
                req = urllib.request.Request(url, headers=HEADERS_HTTP)
                with urllib.request.urlopen(req, timeout=timeout, context=ssl_ctx) as resp:
                    total = resp.headers.get("Content-Length")
                    total_mb = int(total) / (1024 * 1024) if total else None
                    descargado = 0
                    bloque = 1024 * 1024  # 1 MB

                    with open(tmp_path, "wb") as f_out:
                        while True:
                            chunk = resp.read(bloque)
                            if not chunk:
                                break
                            f_out.write(chunk)
                            descargado += len(chunk)
                            mb_actual = descargado / (1024 * 1024)
                            if total_mb:
                                pct = (mb_actual / total_mb) * 100
                                print(
                                    f"\r      -> {mb_actual:6.1f} / {total_mb:6.1f} MB ({pct:5.1f}%)",
                                    end="",
                                    flush=True,
                                )
                            else:
                                print(f"\r      -> {mb_actual:6.1f} MB", end="", flush=True)
                    print()

                if not zipfile.is_zipfile(tmp_path):
                    raise ValueError(
                        "El servidor no devolvió un archivo ZIP válido (posible página de error)."
                    )

                tmp_path.replace(destino)
                return destino

            except urllib.error.HTTPError as e:
                ultimo_error = e
                if e.code == 404:
                    print(f"    [404] No encontrado en {url}, probando alternativa...")
                    break
                print(f"    [HTTP {e.code}] Reintentando en 5s...")
                time.sleep(5)
            except ValueError as e:
                ultimo_error = e
                print(f"    [Inválido] {e} Probando alternativa...")
                break
            except Exception as e:
                ultimo_error = e
                print(f"    [Error de red] {e}. Reintentando en 5s...")
                time.sleep(5)
            finally:
                if tmp_path.exists():
                    tmp_path.unlink()

    raise RuntimeError(f"No se pudo descargar {destino.name}. Último error: {ultimo_error}")


def asegurar_censo_csv(cod: str) -> Path:
    """Descarga y extrae únicamente el CSV RESAGEBURB del estado `cod`."""
    csv_destino = DIR_CENSO / f"RESAGEBURB_{cod}CSV20.csv"
    if csv_destino.exists() and csv_destino.stat().st_size > 10_000:
        print(f"  [Censo {cod}] CSV listo: {csv_destino.name}")
        return csv_destino

    zip_path = DIR_ZIPS / f"censo_{cod}_csv.zip"
    urls = [
        f"{BASE_URL_CENSO}ageb_mza_urbana_{cod}_cpv2020_csv.zip",
        f"{BASE_URL_CENSO}RESAGEBURB_{cod}_2020_csv.zip",
    ]
    descargar_zip(urls, zip_path)

    with zipfile.ZipFile(zip_path, "r") as zf:
        csv_miembros = [
            m
            for m in zf.namelist()
            if m.lower().endswith(".csv")
            and "diccionario" not in m.lower()
            and "descriptor" not in m.lower()
            and not Path(m).name.startswith(".")
        ]
        if not csv_miembros:
            raise FileNotFoundError(f"No se encontró CSV censal dentro de {zip_path.name}")

        miembro_datos = max(csv_miembros, key=lambda m: zf.getinfo(m).file_size)
        with zf.open(miembro_datos) as src, open(csv_destino, "wb") as dst:
            shutil.copyfileobj(src, dst)
        print(f"    [Extraído] {csv_destino.name}")

    if BORRAR_ZIPS and zip_path.exists():
        zip_path.unlink()

    return csv_destino


def asegurar_mgn_shapes(cod: str) -> Tuple[Path, Path]:
    """Descarga y extrae solo los shapefiles `{cod}a.*` (AGEB) y `{cod}m.*` (Manzana)."""
    dir_edo = DIR_MGN / cod
    dir_edo.mkdir(parents=True, exist_ok=True)
    shp_ageb = dir_edo / f"{cod}a.shp"
    shp_mza = dir_edo / f"{cod}m.shp"

    if shp_ageb.exists() and shp_mza.exists():
        print(f"  [MGN {cod}] Shapefiles listos: {shp_ageb.name}, {shp_mza.name}")
        return shp_ageb, shp_mza

    zip_nombre = ESTADOS_MGN[cod]
    zip_path = DIR_ZIPS / zip_nombre
    urls = [f"{BASE_URL_MGN}{zip_nombre}"]
    descargar_zip(urls, zip_path)

    prefijos_validos = (f"{cod}a.", f"{cod}m.")
    ext_validas = {".shp", ".shx", ".dbf", ".prj", ".cpg"}

    extraidos = 0
    with zipfile.ZipFile(zip_path, "r") as zf:
        for miembro in zf.namelist():
            nombre = Path(miembro).name.lower()
            sufijo = Path(nombre).suffix
            if nombre.startswith(prefijos_validos) and sufijo in ext_validas:
                destino = dir_edo / nombre
                with zf.open(miembro) as src, open(destino, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                extraidos += 1

    if not (shp_ageb.exists() and shp_mza.exists()):
        raise FileNotFoundError(
            f"No se encontraron {cod}a.shp y/o {cod}m.shp dentro de {zip_nombre}"
        )
    print(f"    [Extraídos] {extraidos} archivos shapefile ({cod}a y {cod}m)")

    if BORRAR_ZIPS and zip_path.exists():
        zip_path.unlink()

    return shp_ageb, shp_mza


# =============================================================================
# 4. LIMPIEZA CENSAL Y CONSTRUCCIÓN DE CVEGEO
# =============================================================================
def limpiar_resageburb(csv_path: Path) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Lee el CSV censal, separa AGEBs y Manzanas urbanas y limpia columnas numéricas."""
    try:
        df = pd.read_csv(csv_path, dtype=str, encoding="utf-8-sig", low_memory=False)
    except UnicodeDecodeError:
        df = pd.read_csv(csv_path, dtype=str, encoding="latin-1", low_memory=False)

    df.columns = [c.strip() for c in df.columns]

    df["ENTIDAD"] = df["ENTIDAD"].str.strip().str.zfill(2)
    df["MUN"] = df["MUN"].str.strip().str.zfill(3)
    df["LOC"] = df["LOC"].str.strip().str.zfill(4)
    df["AGEB"] = df["AGEB"].str.strip().str.zfill(4)
    df["MZA"] = df["MZA"].str.strip().str.zfill(3)

    # Descartar filas de totales (entidad, municipio, localidad)
    df = df[df["AGEB"] != "0000"].copy()

    # Limpieza numérica a partir de POBTOT (reemplaza *, N/A, N/D y vacíos por -9999)
    idx_pobtot = df.columns.get_loc("POBTOT")
    cols_numericas = list(df.columns[idx_pobtot:])

    for col in cols_numericas:
        serie = pd.to_numeric(df[col], errors="coerce").fillna(CENTINELA_NULO)
        if col in COLS_DECIMALES:
            df[col] = serie.astype("float64")
        else:
            df[col] = serie.round().astype("int64")

    # Separar AGEBs urbanas (MZA == '000') y Manzanas urbanas (MZA != '000')
    df_ageb = df[df["MZA"] == "000"].copy()
    df_ageb.insert(
        0,
        "CVEGEO",
        df_ageb["ENTIDAD"] + df_ageb["MUN"] + df_ageb["LOC"] + df_ageb["AGEB"],
    )

    df_mza = df[df["MZA"] != "000"].copy()
    df_mza.insert(
        0,
        "CVEGEO",
        df_mza["ENTIDAD"]
        + df_mza["MUN"]
        + df_mza["LOC"]
        + df_mza["AGEB"]
        + df_mza["MZA"],
    )

    return df_ageb, df_mza


# =============================================================================
# 5. UNIÓN ESPACIAL Y ESCRITURA INCREMENTAL EN GEOPACKAGE
# =============================================================================
def unir_y_guardar_capa(
    shp_path: Path,
    df_censo: pd.DataFrame,
    capa_gpkg: str,
    es_primero: bool,
) -> int:
    """Lee el shapefile, reproyecta a EPSG:6372, une por CVEGEO y escribe al GPKG."""
    gdf = gpd.read_file(shp_path, engine="pyogrio")
    gdf["CVEGEO"] = gdf["CVEGEO"].astype(str).str.strip()
    gdf = gdf[["CVEGEO", "geometry"]].copy()

    if gdf.crs is None:
        gdf = gdf.set_crs(CRS_DESTINO)
    elif gdf.crs.to_string() != CRS_DESTINO:
        gdf = gdf.to_crs(CRS_DESTINO)

    gdf_unido = gdf.merge(df_censo, on="CVEGEO", how="inner")

    modo = "w" if es_primero else "a"
    gdf_unido.to_file(
        GPKG_SALIDA,
        layer=capa_gpkg,
        driver="GPKG",
        engine="pyogrio",
        mode=modo,
    )
    total = len(gdf_unido)

    del gdf, gdf_unido
    gc.collect()
    return total


# =============================================================================
# 6. EJECUCIÓN PRINCIPAL (32 ESTADOS DE MÉXICO)
# =============================================================================
def main() -> None:
    inicio = time.time()
    inicializar_carpetas()

    print("=" * 72)
    print("CONSTRUCCIÓN NACIONAL: mexico_censo2020.gpkg (INEGI 2020)")
    print(f"Carpeta raíz     : {DIR_PROYECTO}")
    print(f"Entidades        : {len(ESTADOS_MGN)} (01 a 32)")
    print(f"GeoPackage salida: {GPKG_SALIDA}")
    print("=" * 72)

    if GPKG_SALIDA.exists():
        GPKG_SALIDA.unlink()

    primera_ageb = True
    primera_mza = True
    total_agebs = 0
    total_mzas = 0

    for cod, zip_nombre in ESTADOS_MGN.items():
        t_edo = time.time()
        print(f"\n>>> Entidad {cod}/32 ({zip_nombre.replace('.zip', '')})")

        csv_path = asegurar_censo_csv(cod)
        shp_ageb, shp_mza = asegurar_mgn_shapes(cod)

        df_ageb, df_mza = limpiar_resageburb(csv_path)

        n_ageb = unir_y_guardar_capa(shp_ageb, df_ageb, "agebs_censo2020", primera_ageb)
        primera_ageb = False
        total_agebs += n_ageb

        n_mza = unir_y_guardar_capa(shp_mza, df_mza, "manzanas_censo2020", primera_mza)
        primera_mza = False
        total_mzas += n_mza

        print(
            f"  [OK {cod}] AGEBs: {n_ageb:,} | Manzanas: {n_mza:,} "
            f"({time.time() - t_edo:.1f}s)"
        )

        del df_ageb, df_mza
        gc.collect()

        if BORRAR_INTERMEDIOS:
            if csv_path.exists():
                csv_path.unlink()
            shutil.rmtree(DIR_MGN / cod, ignore_errors=True)

    mins = (time.time() - inicio) / 60
    print("\n" + "=" * 72)
    print(f"PROCESO NACIONAL TERMINADO en {mins:.1f} minutos")
    print(f"Archivo generado : {GPKG_SALIDA}")
    print(f"Total AGEBs      : {total_agebs:,}")
    print(f"Total Manzanas   : {total_mzas:,}")
    print("=" * 72)


if __name__ == "__main__":
    main()