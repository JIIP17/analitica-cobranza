import sys
import os
import io
import time
import pandas as pd

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
if hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')

sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from db_config import get_engine

try:
    import msoffcrypto
except ImportError:
    msoffcrypto = None

# =============================================================================
# CONFIGURACIÓN
# =============================================================================
CARTERA_ID         = 44            # CARTERA_B - Activa
CAMPANA_NOMBRE     = None          # None = detecta automáticamente la campaña activa en BD
DEFAULT_PASSWORD   = "<OCULTO>"   # Contraseña por defecto para Excels protegidos de CARTERA_B
# =============================================================================

def cargar_excel(ruta_excel, password=None):
    """
    Carga un archivo Excel (protegido con contraseña o estándar) en un DataFrame.
    Detecta automáticamente la pestaña adecuada.
    """
    if not os.path.exists(ruta_excel):
        raise FileNotFoundError(f"No se encontró el archivo: {ruta_excel}")

    archivo_bytes = None
    xl = None

    # Intentar leer primero como archivo Excel estándar sin contraseña
    try:
        xl = pd.ExcelFile(ruta_excel)
    except Exception:
        # Si falló, intentar desencriptar en memoria con msoffcrypto
        if msoffcrypto is None:
            raise RuntimeError("El archivo parece estar protegido y 'msoffcrypto' no está instalado.")

        passwords_a_probar = [password] if password else []
        if DEFAULT_PASSWORD not in passwords_a_probar:
            passwords_a_probar.append(DEFAULT_PASSWORD)

        for pwd in passwords_a_probar:
            if not pwd:
                continue
            try:
                dec = io.BytesIO()
                with open(ruta_excel, "rb") as f:
                    office_file = msoffcrypto.OfficeFile(f)
                    office_file.load_key(password=pwd)
                    office_file.decrypt(dec)
                dec.seek(0)
                xl = pd.ExcelFile(dec)
                archivo_bytes = dec
                break
            except Exception:
                continue

        if archivo_bytes is None:
            pwd_input = input("🔒 El archivo está protegido. Ingrese la contraseña: ").strip()
            dec = io.BytesIO()
            with open(ruta_excel, "rb") as f:
                office_file = msoffcrypto.OfficeFile(f)
                office_file.load_key(password=pwd_input)
                office_file.decrypt(dec)
            dec.seek(0)
            xl = pd.ExcelFile(dec)
            archivo_bytes = dec

    # 1. Determinar la pestaña adecuada
    sheet_names = xl.sheet_names
    sheet_names_upper = [s.upper() for s in sheet_names]

    if "ASIGNACION" in sheet_names_upper:
        selected_sheet = sheet_names[sheet_names_upper.index("ASIGNACION")]
    elif "DATASET" in sheet_names_upper:
        selected_sheet = sheet_names[sheet_names_upper.index("DATASET")]
    else:
        selected_sheet = sheet_names[0]

    print(f"📄 Pestaña seleccionada: '{selected_sheet}' (de {sheet_names})")

    origen = archivo_bytes if archivo_bytes is not None else ruta_excel
    if archivo_bytes is not None:
        archivo_bytes.seek(0)

    df = pd.read_excel(origen, sheet_name=selected_sheet, dtype=str)
    return df, selected_sheet

def obtener_columnas_match(df):
    """
    Identifica de forma flexible la columna de cuenta/operación y la columna de prioridad.
    """
    col_cuenta = None
    col_prioridad = None

    # 1. Buscar columna de cuenta/operación para el match con la BD
    for col in df.columns:
        col_clean = str(col).strip().upper()
        if col_clean == "CUENTA":
            col_cuenta = col
            break
        elif col_clean in ("OPERACION", "OPERACIÓN"):
            col_cuenta = col
        elif col_cuenta is None and ("OPERACION" in col_clean or "OPERACI" in col_clean):
            col_cuenta = col

    # 2. Buscar columna de prioridad
    for col in df.columns:
        col_clean = str(col).strip().upper()
        if "PRIORIDAD" in col_clean:
            col_prioridad = col
            break

    if col_prioridad is None:
        for col in df.columns:
            col_clean = str(col).strip().upper()
            if "CATEGORIA" in col_clean or col_clean == "CATEGORIA_PREDICTIVA":
                col_prioridad = col
                break

    if col_cuenta is None:
        raise ValueError(f"No se encontró la columna de cuenta/operación en: {list(df.columns)}")
    if col_prioridad is None:
        raise ValueError(f"No se encontró la columna de prioridad en: {list(df.columns)}")

    return col_cuenta, col_prioridad

def main():
    t_inicio = time.perf_counter()
    engine = get_engine()

    # 1. Obtener la ruta del archivo Excel
    if len(sys.argv) > 1 and sys.argv[1].strip():
        ruta_excel = sys.argv[1].strip().strip('"').strip("'")
    else:
        ruta_excel = input("📁 Ingrese la ruta del archivo Excel: ").strip().strip('"').strip("'")

    if not ruta_excel or not os.path.exists(ruta_excel):
        print(f"❌ Error: La ruta no existe o es inválida: '{ruta_excel}'")
        sys.exit(1)

    # 2. Determinar la campaña a consultar
    campana_nombre = CAMPANA_NOMBRE
    if not campana_nombre:
        df_camp = pd.read_sql(
            f"SELECT nombre FROM campana WHERE Cartera_id = {CARTERA_ID} AND activo = 1 ORDER BY idCampana DESC LIMIT 1",
            engine
        )
        if not df_camp.empty:
            campana_nombre = df_camp.iloc[0]['nombre']
        else:
            campana_nombre = 'Agosto 2026'

    # 3. Consultar obligaciones de BD
    query = f"""
    SELECT o.nrooperacion, o.operacion
    FROM obligacion o
    INNER JOIN campana c ON o.campana_id = c.idCampana
    WHERE c.nombre = '{campana_nombre}' 
      AND c.Cartera_id = {CARTERA_ID}
      AND o.activo = 1
      AND o.eliminado = 0
    """
    df_db = pd.read_sql(query, engine)
    df_db['operacion'] = df_db['operacion'].astype(str).str.strip().str.replace(r"\.0$", "", regex=True)
    df_db['nrooperacion'] = df_db['nrooperacion'].astype(str).str.strip()
    print(f"📥 Cargadas {len(df_db):,} obligaciones de BD para '{campana_nombre}' (Cartera {CARTERA_ID}).")

    # 4. Leer el archivo Excel
    df_excel, sheet_name = cargar_excel(ruta_excel)
    col_cuenta, col_prioridad = obtener_columnas_match(df_excel)
    print(f"🔍 Cruce configurado: Columna Excel '{col_cuenta}' -> BD 'operacion' | Prioridad: '{col_prioridad}'")

    # Normalizar valores del Excel
    df_excel[col_cuenta] = df_excel[col_cuenta].astype(str).str.strip().str.replace(r"\.0$", "", regex=True)
    df_excel[col_prioridad] = df_excel[col_prioridad].astype(str).str.strip()

    # Deduplicar por cuenta para evitar multiplicar filas
    df_excel_dedup = df_excel[[col_cuenta, col_prioridad]].drop_duplicates(subset=[col_cuenta])
    print(f"📊 Registros únicos en Excel: {len(df_excel_dedup):,}")

    # 5. Cruzar (Inner Join)
    df_merged = pd.merge(df_db, df_excel_dedup, left_on='operacion', right_on=col_cuenta, how='inner')
    print(f"✅ Match exitoso en {len(df_merged):,} de {len(df_db):,} registros ({len(df_merged)/len(df_db)*100:.1f}%).")

    # 6. Preparar el DataFrame final con las 34 columnas requeridas
    columns_requested = [
        "ID", "NROOPERACION", "OPERACION", "PRODUCTO", "MONEDA", "CAPITAL", "DEUDA_TOTAL", 
        "DEUDA_VENCIDA", "MONTO_CAMPANA", "DESC_CAMPANA", "MONTO_CAMP_MIN", "DESC_CAMP_MIN", 
        "DIAS_MORA", "FECHA_VENCIMIENTO", "NROCUOTA", "PLAZO", "ORIGEN", "COSECHA", "SEGMENTO", 
        "SEGMENTO_ID", "PRIORIDAD", "ESTRATEGIA1", "ESTRATEGIA2", "ESTRATEGIA3", "FECH_ASIGNACION", 
        "ID_OPERADOR", "ACTIVO", "RETIRADO", "MONTO_ESTUDIO", "TIENE_PAGO", "FECHA_PAGO", 
        "MONTO_PAGO", "MONTO_NEGOCIACION", "TIPO_COMISION_ID"
    ]
    df_final = pd.DataFrame(columns=columns_requested)

    df_final['NROOPERACION'] = df_merged['nrooperacion']
    df_final['OPERACION'] = df_merged['operacion']
    df_final['PRIORIDAD'] = df_merged[col_prioridad]

    # 7. Determinar ruta de salida y exportar CSV
    if len(sys.argv) > 2 and sys.argv[2].strip():
        ruta_csv_destino = sys.argv[2].strip().strip('"').strip("'")
    else:
        dir_origen = os.path.dirname(os.path.abspath(ruta_excel))
        nombre_base = os.path.splitext(os.path.basename(ruta_excel))[0]
        ruta_csv_destino = os.path.join(dir_origen, f"prioridades_{nombre_base}.csv")

    df_final.to_csv(ruta_csv_destino, index=False, encoding="utf-8-sig")
    duracion = time.perf_counter() - t_inicio

    print(f"💾 Archivo generado en: {ruta_csv_destino}")
    print(f"⏱️ Tiempo total: {duracion:.2f}s")

if __name__ == "__main__":
    main()
