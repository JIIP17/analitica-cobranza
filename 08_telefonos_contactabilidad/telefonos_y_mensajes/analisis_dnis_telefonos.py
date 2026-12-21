import os
import sys
import time

# Configuración segura de codificación para terminales Windows
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

import pandas as pd
from db_config import get_engine

# ─────────────────────────────────────────────────────────────────────────────
# CONFIGURACIÓN Y CONSTANTES
_DESKTOP = os.path.join(os.path.expanduser("~"), "Desktop")
RUTA_DEFECTO = os.environ.get("EMPRESA_ANALISIS_EXCEL", os.path.join(_DESKTOP, "SIN GESTION AL 17.08.2026 - EMPRESA.xlsx"))
CARPETA_DESCARGAS = os.path.join(os.path.expanduser("~"), "Downloads")
RUTA_SALIDA_XLSX = os.path.join(CARPETA_DESCARGAS, "Analisis_DNI_Telefonos.xlsx")
RUTA_SALIDA_CSV = os.path.join(CARPETA_DESCARGAS, "Analisis_DNI_Telefonos.csv")

POSIBLES_COLUMNAS_DOC = [
    "numero_documento",
    "documento",
    "dni",
    "doc_cartera",
    "nro_documento",
    "nrodocumento",
    "num_doc",
    "doc"
]

# ─────────────────────────────────────────────────────────────────────────────
# 1. FUNCIONES DE LECTURA Y VALIDACIÓN DE ARCHIVOS
# ─────────────────────────────────────────────────────────────────────────────
def obtener_ruta_archivo() -> str:
    """Obtiene la ruta del archivo desde argumentos o solicita al usuario."""
    if len(sys.argv) > 1:
        ruta = sys.argv[1].strip().strip('"').strip("'")
        print(f"[*] Archivo recibido por parametro: {ruta}")
        return ruta

    print("\n" + "=" * 70)
    print("  ANALISIS DE DNI, TELEFONOS, ESTADOS Y CORREOS — EMPRESA")
    print("=" * 70)
    print(f"Ruta por defecto sugerida:\n  {RUTA_DEFECTO}\n")
    ingreso = input("-> Ingresa la ruta del archivo Excel o CSV (presiona Enter para usar por defecto): ").strip()
    ingreso = ingreso.strip('"').strip("'")

    if not ingreso:
        ruta = RUTA_DEFECTO
    else:
        ruta = ingreso

    return ruta


def cargar_archivo_dnis(ruta_archivo: str) -> tuple[pd.DataFrame, str]:
    """Lee el archivo asegurando tipo texto para conservar ceros a la izquierda."""
    if not os.path.exists(ruta_archivo):
        print(f"[!] Error: El archivo no existe en la ruta:\n   {ruta_archivo}")
        sys.exit(1)

    print(f"\n-> Leyendo archivo: {os.path.basename(ruta_archivo)}...")
    _, ext = os.path.splitext(ruta_archivo)
    ext = ext.lower()

    try:
        if ext in [".xlsx", ".xls"]:
            df = pd.read_excel(ruta_archivo, dtype=str)
        elif ext == ".csv":
            try:
                df = pd.read_csv(ruta_archivo, dtype=str, encoding="utf-8-sig")
            except Exception:
                df = pd.read_csv(ruta_archivo, dtype=str, encoding="latin1")
        else:
            print(f"[!] Error: Formato no soportado ({ext}). Debe ser .xlsx, .xls o .csv.")
            sys.exit(1)
    except Exception as e:
        print(f"[!] Error al leer el archivo: {e}")
        sys.exit(1)

    # Identificar columna de documento
    col_encontrada = None
    for col in df.columns:
        col_clean = str(col).strip().lower().replace(" ", "_")
        if col_clean in POSIBLES_COLUMNAS_DOC:
            col_encontrada = col
            break

    if not col_encontrada:
        print("\n[!] No se detecto automaticamente la columna de DNI/Documento.")
        print(f"Columnas disponibles: {df.columns.tolist()}")
        col_encontrada = input("-> Escribe el nombre exacto de la columna que contiene los DNIs: ").strip()
        if col_encontrada not in df.columns:
            print(f"[!] La columna '{col_encontrada}' no existe en el archivo.")
            sys.exit(1)

    print(f"[OK] Columna seleccionada: '{col_encontrada}' | Total filas leidas: {len(df):,}")
    return df, col_encontrada


# ─────────────────────────────────────────────────────────────────────────────
# 2. CONSULTA Y CRUCE CON BASE DE DATOS (bd_crm)
# ─────────────────────────────────────────────────────────────────────────────
def consultar_base_datos(engine, dnis_unicos: list[str]) -> pd.DataFrame:
    """Consulta teléfonos, última gestión, resultado y correo para cada DNI."""
    chunk_size = 1000
    total_dnis = len(dnis_unicos)
    dfs = []

    print(f"\n-> Consultando base de datos para {total_dnis:,} DNIs unicos...")
    _t0 = time.perf_counter()

    for i in range(0, total_dnis, chunk_size):
        chunk = dnis_unicos[i:i + chunk_size]
        chunk_escaped = [d.replace("'", "''") for d in chunk]
        filtro_in = "('" + "', '".join(chunk_escaped) + "')"

        query = f"""
        SELECT 
            d.documento AS DNI,
            t.idTelefono,
            t.numero AS Telefono,
            t.activo AS tel_activo,
            t.Ultimo_ges_id,
            IFNULL(r_ult.descripcion, IF(t.idTelefono IS NOT NULL, 'Sin Gestión', NULL)) AS Estado_Telefono,
            (SELECT cc.direccion_correo 
             FROM correo cc 
             WHERE cc.Deudor_id = d.idDeudor 
               AND cc.activo = 1 
               AND cc.eliminado = 0 
             ORDER BY cc.idCorreo DESC LIMIT 1) AS Correo
        FROM deudor d
        LEFT JOIN telefono t 
            ON t.Deudor_id = d.idDeudor 
           AND t.eliminado = 0
        LEFT JOIN gestion g_ult 
            ON g_ult.idGestion = t.Ultimo_ges_id
        LEFT JOIN resultado r_ult 
            ON r_ult.idResultado = g_ult.Resultado_id
        WHERE d.documento IN {filtro_in}
        ORDER BY d.documento, t.numero
        """
        df_chunk = pd.read_sql(query, engine)
        dfs.append(df_chunk)

    df_db = pd.concat(dfs, ignore_index=True) if dfs else pd.DataFrame()
    print(f"[OK] Consulta finalizada en {time.perf_counter() - _t0:.2f}s ({len(df_db):,} registros obtenidos)")
    return df_db


# ─────────────────────────────────────────────────────────────────────────────
# 3. TRANSFORMACIÓN Y FORMATEO
# ─────────────────────────────────────────────────────────────────────────────
def procesar_datos(dnis_unicos: list[str], df_db: pd.DataFrame) -> pd.DataFrame:
    """Estructura las columnas requeridas garantizando la presencia de todos los DNIs."""
    df_base = pd.DataFrame({"DNI": dnis_unicos})

    if df_db.empty:
        df_final = df_base.copy()
        df_final["Telefono"] = ""
        df_final["Estado_Telefono"] = ""
        df_final["Activo"] = ""
        df_final["Correo"] = ""
        return df_final

    # Normalizar DNI de la base para cruce exacto
    df_db["DNI"] = df_db["DNI"].astype(str).str.strip().str.replace(r"\.0$", "", regex=True)

    # Cruce LEFT JOIN con la base original para no perder ningún DNI
    df_final = df_base.merge(df_db, on="DNI", how="left")

    # Formatear columna Activo
    def definir_activo(row):
        if pd.isna(row.get("idTelefono")) or row.get("idTelefono") is None or str(row.get("Telefono", "")).strip() == "":
            return ""
        if row.get("tel_activo") == 1:
            return "ACTIVO"
        elif row.get("tel_activo") == 0:
            return "INACTIVO"
        return ""

    df_final["Activo"] = df_final.apply(definir_activo, axis=1)

    # Limpieza de nulos
    df_final["Telefono"] = df_final["Telefono"].fillna("").astype(str).str.strip()
    df_final["Telefono"] = df_final["Telefono"].replace("None", "")
    df_final["Estado_Telefono"] = df_final["Estado_Telefono"].fillna("").astype(str).str.strip()
    df_final["Estado_Telefono"] = df_final["Estado_Telefono"].replace("None", "")
    df_final["Correo"] = df_final["Correo"].fillna("").astype(str).str.strip()
    df_final["Correo"] = df_final["Correo"].replace("None", "")

    # Orden final exacto de columnas
    columnas_orden = ["DNI", "Telefono", "Estado_Telefono", "Activo", "Correo"]
    return df_final[columnas_orden]


# ─────────────────────────────────────────────────────────────────────────────
# 4. PIPELINE PRINCIPAL
# ─────────────────────────────────────────────────────────────────────────────
def main():
    t_inicio = time.perf_counter()

    # 1. Obtener ruta y leer archivo
    ruta_archivo = obtener_ruta_archivo()
    df_input, col_doc = cargar_archivo_dnis(ruta_archivo)

    # 2. Extraer y limpiar DNIs únicos conservando ceros a la izquierda
    serie_dnis = df_input[col_doc].dropna().astype(str).str.replace(r"\.0$", "", regex=True).str.strip()
    dnis_unicos = [d for d in serie_dnis.unique() if d and d.lower() != "nan"]

    if not dnis_unicos:
        print("[!] Error: No se encontraron DNIs validos en la columna especificada.")
        return

    print(f"[*] Total DNIs unicos a procesar: {len(dnis_unicos):,}")

    # 3. Conexión y consulta a base de datos
    engine = get_engine()
    df_db = consultar_base_datos(engine, dnis_unicos)

    # 4. Procesamiento y armado de columnas
    df_resultado = procesar_datos(dnis_unicos, df_db)

    # 5. Resumen de resultados en consola
    con_tel = df_resultado[df_resultado["Telefono"] != ""]["DNI"].nunique()
    sin_tel = len(dnis_unicos) - con_tel
    con_correo = df_resultado[df_resultado["Correo"] != ""]["DNI"].nunique()

    print("\n" + "─" * 50)
    print("RESUMEN DEL ANALISIS:")
    print(f"   • Total DNIs analizados:       {len(dnis_unicos):,}")
    print(f"   • DNIs con telefonos en BD:    {con_tel:,}")
    print(f"   • DNIs sin telefonos en BD:    {sin_tel:,}")
    print(f"   • DNIs con correo en BD:       {con_correo:,}")
    print(f"   • Total filas generadas:       {len(df_resultado):,}")
    print("─" * 50)

    # 6. Exportación de archivos
    print("\nGuardando archivos de salida...")
    os.makedirs(CARPETA_DESCARGAS, exist_ok=True)

    # Exportar Excel (.xlsx)
    df_resultado.to_excel(RUTA_SALIDA_XLSX, index=False)
    print(f"[OK] Excel generado: {RUTA_SALIDA_XLSX}")

    # Exportar CSV (.csv utf-8-sig)
    df_resultado.to_csv(RUTA_SALIDA_CSV, index=False, encoding="utf-8-sig")
    print(f"[OK] CSV generado:   {RUTA_SALIDA_CSV}")

    t_total = time.perf_counter() - t_inicio
    print(f"\nProceso completado exitosamente en {t_total:.2f} segundos.")


if __name__ == "__main__":
    main()
