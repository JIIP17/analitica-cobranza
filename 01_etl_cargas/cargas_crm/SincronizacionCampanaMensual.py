# ==========================================
# SISTEMA CRM_SISTEMA - INICIO DE MES
# Versión integrada: Selección de cartera +
# Consulta directa a BD + Generación de plantillas + Bajas (Eliminar)
# Incluye lógica específica para CARTERA_B, Cartera_Q y Cartera_A
# ==========================================

import datetime
import io
import os
import re
import msoffcrypto
import numpy as np
import pandas as pd
import unicodedata
from sqlalchemy import text
from db_config import get_engine

# ==========================================
# CONEXIÓN A BASE DE DATOS CRM_SISTEMA
# ==========================================
_ENGINE = get_engine(charset="utf8mb4", pool_pre_ping=True)

# ==========================================
# CONFIGURACIÓN GLOBAL DE CARTERAS
# ==========================================

_NOMBRES_CARTERAS = {
    50: "CARTERA_B-Castigo",
    57: "Cartera_A",
    58: "Cartera_Q"
}

_PREFIJOS_CARTERAS = {
    50: "CARTERA_B",
    57: "CARTERA_A",
    58: "IVC"
}

_MAPEO_ALIAS = {
    'Tipo_Documento': ['Tipo_Documento', 'TIPO_DOC', 'tipo_doc', 'TIPDOC'],
    'Numero_Documento': ['Numero_Documento', 'DOCUMENTO', 'documento', 'Numero_Documento_LIMPIO'],
    'Operacion': ['Operacion', 'operacion', 'NROOPERACION', 'nro_operacion', 'id_obligacion', 'obligacion_id'],
    'Codigo_Bantotal': ['Codigo_Bantotal', 'codigo_bantotal', 'NROCUENTA', 'cuenta', 'nro_cuenta', 'operacion'],
    'Moneda': ['Moneda', 'moneda', 'id_moneda'],
    'Capital_Original': ['Capital_Original', 'capital_original', 'capital', 'CAPITAL', 'monto_original'],
    'Total_Castigado': ['Total_Castigado.1', 'Total_Castigado', 'total_castigado', 'deuda_total', 'DEUDA_TOTAL', 'saldo_deuda'],
    'Fecha_Proceso': ['Fecha_Proceso', 'fecha_proceso', 'FECHA_ASIGNACION', 'fecha_registro'],
    'Fecha_Castigo': ['Fecha_Castigo', 'fecha_castigo', 'FECHA_VENCIMIENTO', 'fecha_castigo'],
    'Producto': ['Producto', 'producto'],
    'Nombre_Cliente': ['Nombre_Cliente', 'nombre_cliente', 'CLIENTE', 'NOMBRES', 'cliente', 'NOMBRE', 'nombre', 'nombre_deudor', 'NOMBRE_DEUDOR'],
    'Capital_Actual': ['Capital_Actual', 'capital_actual', 'CAPITAL_ACTUAL']
}

# ==========================================
# ENCABEZADOS OFICIALES DE PLANTILLAS CRM_SISTEMA
# (deben coincidir EXACTAMENTE con lo que espera el sistema)
# ==========================================

COLUMNAS_TERCERO = [
    "ID", "NROOPERACION", "OPERACION", "TIPO_DOC", "DOCUMENTO", "CLIENTE",
    "PRODUCTO", "MONEDA", "CAPITAL", "DEUDA_TOTAL", "DEUDA_VENCIDA",
    "MONTO_CAMPANA", "DESC_CAMPANA", "DIAS_MORA", "FECHA_VENCIMIENTO",
    "NROCUOTA", "PLAZO", "SEGMENTO", "FECH_ASIGNACION"
]

COLUMNAS_ACTUALIZACION = [
    "ID", "NROOPERACION", "OPERACION", "PRODUCTO", "MONEDA", "CAPITAL",
    "DEUDA_TOTAL", "DEUDA_VENCIDA", "MONTO_CAMPANA", "DESC_CAMPANA",
    "MONTO_CAMP_MIN", "DESC_CAMP_MIN",              # antes: MONTO_CAMP_MAX / DESC_CAMP_MAX
    "DIAS_MORA", "FECHA_VENCIMIENTO", "NROCUOTA", "PLAZO", "ORIGEN",
    "COSECHA", "SEGMENTO", "SEGMENTO_ID", "PRIORIDAD",
    "ESTRATEGIA1", "ESTRATEGIA2", "ESTRATEGIA3",    # antes: ESTRATEGIA_1 / _2 / _3
    "FECH_ASIGNACION", "ID_OPERADOR", "ACTIVO", "RETIRADO", "MONTO_ESTUDIO",
    "TIENE_PAGO", "FECHA_PAGO", "MONTO_PAGO", "MONTO_NEGOCIACION",
    "TIPO_COMISION_ID"                              # antes: TIPO_COMISION
]

# ==========================================
# UTILIDADES GENERALES
# ==========================================

def _columnas_tabla(nombre_tabla):
    """Devuelve el set de columnas reales de una tabla (para detectar nombres opcionales)."""
    try:
        with _ENGINE.connect() as conn:
            df_cols = pd.read_sql(text(f"SELECT * FROM {nombre_tabla} LIMIT 0"), conn)
        return set(df_cols.columns)
    except Exception:
        return set()


def _primera_columna_existente(columnas, candidatas):
    for c in candidatas:
        if c in columnas:
            return c
    return None


def filtrar_historicos_omitidos(df_nuevos, id_cartera):
    """
    Busca gestiones con resultado 1111 (Cancelado) / 1128 (Fallecido) para los DNI nuevos.

    CORRECCION (bug historico): antes la consulta barria el historico GLOBAL de la BD
    sin distinguir cartera, por lo que una gestion 1111 de OTRA cartera (ej. Cartera_H)
    bloqueaba silenciosamente la asignacion de la cartera actual.

    Ahora la gestion solo BLOQUEA cuando pertenece a la cartera que se esta procesando
    (gestion.Cartera_id). Las gestiones de otras carteras se reportan como ANTECEDENTE
    informativo y NO bloquean.

    Retorna: (df_nuevos_filtrado, df_fallecidos, df_reporte_omitidos)
    """
    columnas_origen = df_nuevos.columns

    if df_nuevos.empty:
        return df_nuevos, pd.DataFrame(columns=columnas_origen), pd.DataFrame()

    documentos = df_nuevos["Numero_Documento_LIMPIO"].dropna().unique().tolist()
    if not documentos:
        return df_nuevos, pd.DataFrame(columns=columnas_origen), pd.DataFrame()

    id_cartera = int(id_cartera)

    # --- Deteccion de columnas opcionales (nombres varian segun version de la BD) ---
    col_obs = _primera_columna_existente(
        _columnas_tabla("gestion"),
        ["observacion", "observaciones", "comentario", "comentarios", "glosa", "detalle", "nota"]
    )
    select_obs = f", g.{col_obs} AS observacion" if col_obs else ", '' AS observacion"

    col_desc = _primera_columna_existente(
        _columnas_tabla("resultado"),
        ["descripcion", "nombre", "detalle", "resultado"]
    )
    select_desc = f", r.{col_desc} AS resultado" if col_desc else ", '' AS resultado"

    chunk_size = 1000
    registros = []

    for i in range(0, len(documentos), chunk_size):
        chunk = documentos[i:i+chunk_size]
        docs_str = ",".join(f"'{str(x)}'" for x in chunk)

        # OJO: la consulta NO filtra por cartera a proposito. Se traen todas las
        # gestiones 1111/1128 para poder distinguir "bloqueante" de "antecedente".
        query = f"""
            SELECT d.documento, r.codigo{select_desc},
                   g.Cartera_id, g.Campana_id, g.fecha_gestion{select_obs}
            FROM gestion g
            INNER JOIN deudor d ON d.idDeudor = g.Deudor_id
            INNER JOIN resultado r ON r.idResultado = g.Resultado_id
            WHERE g.eliminado = 0
              AND r.codigo IN ('1128', '1111')
              AND d.documento IN ({docs_str})
        """
        with _ENGINE.connect() as conn:
            df_f = pd.read_sql(text(query), conn)
        if not df_f.empty:
            registros.append(df_f)

    if not registros:
        print("\n    ✅ Ningun cliente nuevo tiene gestiones 1111/1128 registradas.")
        return df_nuevos, pd.DataFrame(columns=columnas_origen), pd.DataFrame()

    df_gest = pd.concat(registros, ignore_index=True)
    df_gest["documento"] = df_gest["documento"].astype(str).str.strip()
    df_gest["codigo"] = df_gest["codigo"].astype(str).str.strip()
    df_gest["Cartera_id"] = pd.to_numeric(df_gest["Cartera_id"], errors="coerce").astype("Int64")
    df_gest["Campana_id"] = pd.to_numeric(df_gest["Campana_id"], errors="coerce").astype("Int64")

    # --- CLAVE: solo bloquea si la gestion es de la cartera que se esta procesando ---
    df_gest["bloquea"] = df_gest["Cartera_id"] == id_cartera

    omitidos_1111 = set(df_gest[df_gest["bloquea"] & (df_gest["codigo"] == "1111")]["documento"])
    omitidos_1128 = set(df_gest[df_gest["bloquea"] & (df_gest["codigo"] == "1128")]["documento"])
    omitidos_totales = omitidos_1111.union(omitidos_1128)

    # --- Reporte de auditoria: cruza la gestion con los datos que mando el banco ---
    datos_cliente = pd.DataFrame({
        "documento": df_nuevos["Numero_Documento_LIMPIO"].astype(str).str.strip(),
        "cliente": obtener_columna(df_nuevos, "Nombre_Cliente"),
        "operacion": obtener_columna(df_nuevos, "Operacion"),
        "capital_actual": obtener_columna(df_nuevos, "Capital_Actual"),
        "deuda_total": obtener_columna(df_nuevos, "Total_Castigado"),
    }).drop_duplicates(subset="documento")

    df_reporte = df_gest.merge(datos_cliente, on="documento", how="left")
    df_reporte["estado"] = np.where(df_reporte["bloquea"], "OMITIDO (no se carga)", "ANTECEDENTE (si se carga)")
    df_reporte["cartera_procesada"] = id_cartera
    df_reporte = df_reporte.sort_values(["bloquea", "documento"], ascending=[False, True]).reset_index(drop=True)

    # --- Impresion en pantalla: separada y explicita ---
    def _t(valor, ancho=0):
        s = "" if pd.isna(valor) else str(valor).strip()
        if ancho:
            s = s[:ancho].ljust(ancho)
        return s

    nombre_cart = _NOMBRES_CARTERAS.get(id_cartera, f"ID {id_cartera}")
    bloq_rep = df_reporte[df_reporte["bloquea"]]
    ante_rep = df_reporte[~df_reporte["bloquea"]]

    print()
    if bloq_rep.empty:
        print(f"    ✅ Sin omitidos: ningun DNI nuevo tiene gestion 1111/1128 en {nombre_cart}.")
    else:
        print(f"    ⚠️ OMITIDOS EN ESTA CARTERA ({nombre_cart}) - BLOQUEADOS, NO se cargan: {bloq_rep['documento'].nunique()}")
        for _, f in bloq_rep.iterrows():
            print(f"       {_t(f['documento'], 10)} | {_t(f['cliente'], 36)} | "
                  f"{_t(f['codigo'], 5)} {_t(f['resultado'], 20)} | {_t(f['fecha_gestion'], 10)} | "
                  f"Camp. {_t(f['Campana_id'], 5)} | Cap.Act {_t(f['capital_actual'])}")

    if not ante_rep.empty:
        print(f"\n    ℹ️ ANTECEDENTES EN OTRAS CARTERAS (informativo, SI se cargan): {ante_rep['documento'].nunique()}")
        for _, f in ante_rep.iterrows():
            print(f"       {_t(f['documento'], 10)} | {_t(f['codigo'], 5)} en Cartera {_t(f['Cartera_id'], 4)} | "
                  f"{_t(f['fecha_gestion'], 10)} -> se procesa normal")

    # --- Aplicacion del filtro ---
    if omitidos_totales:
        df_fallecidos = df_nuevos[df_nuevos["Numero_Documento_LIMPIO"].isin(omitidos_1128)].copy()
        df_nuevos = df_nuevos[~df_nuevos["Numero_Documento_LIMPIO"].isin(omitidos_totales)].copy()
        df_nuevos.reset_index(drop=True, inplace=True)
        df_fallecidos.reset_index(drop=True, inplace=True)
    else:
        df_fallecidos = pd.DataFrame(columns=columnas_origen)

    return df_nuevos, df_fallecidos, df_reporte


def guardar_reporte_omitidos(df_reporte, carpeta_destino, id_cartera):
    """Deja siempre en disco el CSV de omitidos/antecedentes para auditoria."""
    if df_reporte is None or df_reporte.empty:
        return None
    if not carpeta_destino or not os.path.isdir(carpeta_destino):
        carpeta_destino = os.getcwd()

    prefijo = _PREFIJOS_CARTERAS.get(int(id_cartera), "OTRO")
    fecha_hoy = datetime.datetime.now().strftime("%Y-%m-%d")
    ruta = os.path.join(carpeta_destino, f"Omitidos-{prefijo}-{fecha_hoy}.csv")

    orden = ["estado", "documento", "cliente", "operacion", "capital_actual", "deuda_total",
             "codigo", "resultado", "fecha_gestion", "Cartera_id", "Campana_id",
             "observacion", "cartera_procesada"]
    columnas = [c for c in orden if c in df_reporte.columns]
    df_reporte[columnas].to_csv(ruta, index=False, sep=',', encoding='utf-8-sig')
    print(f"\n    -> Detalle de omitidos/antecedentes guardado en: {os.path.basename(ruta)}")
    return ruta


def limpiar_documentos(serie):
    s = serie.astype(str).str.strip()
    valores_invalidos = {'nan', 'NaN', 'None', ''}
    s = s.where(~s.isin(valores_invalidos), np.nan)
    s = s.str.replace(r"\.0$", "", regex=True)
    s = s.str.replace(" ", "", regex=False)
    es_incompleto = s.str.isdigit() & (s.str.len() < 8)
    s = s.where(~es_incompleto, s.str.zfill(8))
    return s

def obtener_columna(df, col_name):
    if col_name in _MAPEO_ALIAS:
        for alias in _MAPEO_ALIAS[col_name]:
            if alias in df.columns:
                return df[alias]
    if col_name in df.columns:
        return df[col_name]
    for c in df.columns:
        if c.lower() == col_name.lower():
            return df[c]
    return pd.Series([''] * len(df), index=df.index)

def obtener_columna_flexible(df, posibles_nombres):
    for nombre in posibles_nombres:
        if nombre in df.columns:
            return df[nombre]
    return pd.Series([''] * len(df), index=df.index)

def mapear_moneda(m):
    m = str(m).strip().upper()
    if m in ['PEN', 'S', 'S/', '1']: return 'S'
    elif m in ['USD', 'D', '$', '2']: return 'D'
    return ''

# --- NUEVA FUNCIÓN PARA ESTANDARIZAR PRODUCTOS ---
def normalizar_producto(serie):
    def quitar_tildes(texto):
        if pd.isna(texto) or texto == 'nan' or texto == 'None':
            return ''
        texto = str(texto).strip().upper()
        # Normaliza y elimina los caracteres de tipo "Marca No Espaciada" (tildes)
        return ''.join(c for c in unicodedata.normalize('NFD', texto) if unicodedata.category(c) != 'Mn')
    return serie.apply(quitar_tildes)

# ---- UTILIDADES ESPECÍFICAS PARA CARTERA_A ----
def clasificar_tipo_doc(doc_limpio):
    doc_str = str(doc_limpio).strip()
    if len(doc_str) == 8 and doc_str.isdigit(): return 'DNI'
    else: return 'OTRO'

def mapear_moneda_cod_ax(m):
    val = str(m).strip().upper()
    if 'SOL' in val or val == 'S': return 'S'
    elif 'DOL' in val or val == 'D': return 'D'
    return ''

def mapear_cosecha(c):
    val = str(c).strip().upper()
    diccionario_cosechas = {
        'COD_DDQP001': 'COD_DQ01', 'COD_DDQP002': 'COD_DQ02',
        'CARTERA_E001': 'CARTERA_E01', 'CARTERA_E002': 'CARTERA_E02',
        'CARTERA_E003': 'CARTERA_E03', 'CARTERA_E004': 'CARTERA_E04',
        'COD_FB002': 'COD_FP02'
    }
    return diccionario_cosechas.get(val, val)

def extraer_porcentaje_oferta(texto):
    texto = str(texto).strip()
    if texto in ['nan', 'None', '']: return ''
    match = re.search(r'(\d{1,3})%', texto)
    if match: return match.group(0)
    return ''

def porcentaje_a_decimal(texto_porcentaje):
    if not texto_porcentaje: return 0.0
    num = texto_porcentaje.replace('%', '').strip()
    try: return float(num) / 100.0
    except: return 0.0

# ==========================================
# PASO 1: SELECCIÓN DE CARTERA
# ==========================================

def seleccionar_cartera():
    print("\n" + "=" * 40)
    print("      SISTEMA DE EXTRACCIÓN CRM_SISTEMA      ")
    print("=" * 40)
    for id_cartera, nombre in _NOMBRES_CARTERAS.items():
        print(f"  [{id_cartera}] - {nombre}")
    print("=" * 40)

    while True:
        try:
            opcion = int(input("Seleccione el ID de la cartera a consultar: "))
            if opcion in _NOMBRES_CARTERAS:
                return opcion
            print(f"❌ ID {opcion} no válido.")
        except ValueError:
            print("❌ Ingrese un número entero.")

# ==========================================
# PASO 2: CONSULTA DIRECTA A LA BASE DE DATOS
# ==========================================

def consultar_crm_sistema(id_cartera):
    print("\n" + "=" * 50)
    print("1. CONSULTANDO BASE DE DATOS CRM_SISTEMA...")
    query = f"""
        SELECT obligacion.*, DEUDOR.TIPO_DOC,
        DEUDOR.DOCUMENTO, DEUDOR.razon_social AS NOMBRE_DEUDOR, campana.idCampana
        FROM obligacion
        INNER JOIN DEUDOR ON obligacion.Deudor_id = DEUDOR.idDeudor
        INNER JOIN campana ON obligacion.campana_id = campana.idCampana
        INNER JOIN cartera ON campana.cartera_id = cartera.idCartera
        WHERE cartera.idCartera = {id_cartera}
          AND (obligacion.eliminado = 0 OR obligacion.eliminado IS NULL)
          AND obligacion.activo = 1
          AND (obligacion.retirado = 0 OR obligacion.retirado IS NULL)
          AND campana.idCampana = (
              SELECT idCampana
              FROM campana
              WHERE cartera_id = {id_cartera}
                AND (eliminado IS NULL OR eliminado != 1)
              ORDER BY idCampana DESC
              LIMIT 1 OFFSET 0
          )
    """
    with _ENGINE.connect() as conn:
        df = pd.read_sql(text(query), conn, dtype=str)

    if df.empty: raise ValueError(f"La consulta no retornó registros para la cartera ID {id_cartera}.")
    if "DOCUMENTO" not in df.columns: raise ValueError("La BD no retornó la columna 'DOCUMENTO'.")

    df["Numero_Documento_LIMPIO"] = limpiar_documentos(df["DOCUMENTO"])
    df = df.dropna(subset=["Numero_Documento_LIMPIO"])
    print(f"    ✅ Registros obtenidos de Crm_Sistema: {len(df)}")
    return df

# ==========================================
# PASO 3: LECTURAS DEL BANCO SEGÚN CARTERA
# ==========================================

def leer_banco_cartera_b():
    print("\n" + "=" * 50)
    print("2. LEYENDO ARCHIVO DEL BANCO CARTERA_B...")
    ruta_banco = input("Ingrese la ruta del archivo del Banco (.xlsx): ").strip().strip('"')
    password = input("Ingrese la contraseña del archivo del Banco (Si no tiene, presione Enter): ")

    with open(ruta_banco, "rb") as f:
        office_file = msoffcrypto.OfficeFile(f)
        if office_file.is_encrypted():
            print("   -> El archivo está encriptado. Procediendo a desencriptar...")
            archivo_desencriptado = io.BytesIO()
            office_file.load_key(password=password)
            office_file.decrypt(archivo_desencriptado)
            excel_file = pd.ExcelFile(archivo_desencriptado, engine="openpyxl")
            sheet_to_read = "Data" if "Data" in excel_file.sheet_names else excel_file.sheet_names[0]
            df_banco = pd.read_excel(excel_file, sheet_name=sheet_to_read, dtype=str)
        else:
            print("   -> El archivo no requiere contraseña. Leyendo directamente...")
            excel_file = pd.ExcelFile(ruta_banco, engine="openpyxl")
            sheet_to_read = "Data" if "Data" in excel_file.sheet_names else excel_file.sheet_names[0]
            df_banco = pd.read_excel(excel_file, sheet_name=sheet_to_read, dtype=str)
    if "Numero_Documento" not in df_banco.columns:
        raise ValueError("No se encontró la columna 'Numero_Documento' en el banco CARTERA_B.")

    df_banco["Numero_Documento_LIMPIO"] = limpiar_documentos(df_banco["Numero_Documento"])
    df_banco = df_banco.dropna(subset=["Numero_Documento_LIMPIO"])
    print(f"    ✅ Registros leídos del banco: {len(df_banco)}")
    return df_banco, os.path.dirname(ruta_banco)

def leer_banco_cartera_a():
    print("\n" + "=" * 50)
    print("2. LEYENDO ARCHIVO DEL BANCO CARTERA_A (Hoja1)...")
    ruta_banco = input("Ingrese la ruta del archivo del Banco - Cartera_A (.xlsx): ").strip().strip('"')
    password = input("Ingrese la contraseña del archivo del Banco (Si no tiene, presione Enter): ")

    with open(ruta_banco, "rb") as f:
        office_file = msoffcrypto.OfficeFile(f)
        if office_file.is_encrypted():
            print("   -> El archivo está encriptado. Procediendo a desencriptar...")
            archivo_desencriptado = io.BytesIO()
            office_file.load_key(password=password)
            office_file.decrypt(archivo_desencriptado)
            df_banco = pd.read_excel(archivo_desencriptado, sheet_name="Hoja1", engine="openpyxl", dtype=str)
        else:
            print("   -> El archivo no requiere contraseña. Leyendo directamente...")
            df_banco = pd.read_excel(ruta_banco, sheet_name="Hoja1", engine="openpyxl", dtype=str)

    df_banco.columns = df_banco.columns.str.strip()
    col_documento = obtener_columna_flexible(df_banco, ["Documento", "DOCUMENTO", "Numero_Documento"])
    
    if col_documento.eq('').all():
        raise ValueError("No se encontró la columna 'Documento' en el archivo del Banco Cartera_A.")

    df_banco["Numero_Documento_LIMPIO"] = limpiar_documentos(col_documento)
    df_banco = df_banco.dropna(subset=["Numero_Documento_LIMPIO"])
    print(f"    ✅ Registros leídos del banco: {len(df_banco)}")
    return df_banco, os.path.dirname(ruta_banco)

# ==========================================
# PASO 4: COMPARACIÓN
# ==========================================

def comparar_bases(df_crm_sistema, df_banco, id_cartera):
    print("\n" + "=" * 50)
    print("3. COMPARANDO BASES DE DATOS (CRUCE MAESTRO - FULL SYNC)...")
    documentos_crm_sistema = set(df_crm_sistema["Numero_Documento_LIMPIO"].tolist())
    documentos_banco = set(df_banco["Numero_Documento_LIMPIO"].tolist())

    # 1. ALTAS (NUEVOS)
    clientes_nuevos_df = df_banco[~df_banco["Numero_Documento_LIMPIO"].isin(documentos_crm_sistema)].copy()
    clientes_nuevos_df.reset_index(drop=True, inplace=True)
    clientes_nuevos_df, clientes_fallecidos_df, df_reporte_omitidos = filtrar_historicos_omitidos(
        clientes_nuevos_df, id_cartera
    )

    # 2. BAJAS (ELIMINAR)
    clientes_eliminar_df = df_crm_sistema[~df_crm_sistema["Numero_Documento_LIMPIO"].isin(documentos_banco)].copy()
    clientes_eliminar_df.reset_index(drop=True, inplace=True)

    # 3. ACTUALIZAR (MATCH)
    clientes_actualizar_df = df_banco[df_banco["Numero_Documento_LIMPIO"].isin(documentos_crm_sistema)].copy()
    clientes_actualizar_df.reset_index(drop=True, inplace=True)

    print(f"\n=========================================")
    print(f" 📊 RESULTADOS DE COMPARACIÓN:")
    print(f"    -> CANTIDAD DE CLIENTES NUEVOS : {len(clientes_nuevos_df)}")
    print(f"    -> CANTIDAD DE CLIENTES A ACTUALIZAR   : {len(clientes_actualizar_df)}")
    print(f"    -> CANTIDAD DE CLIENTES A BAJA         : {len(clientes_eliminar_df)}")
    print(f"    -> CANTIDAD DE CLIENTES FALLECIDOS     : {len(clientes_fallecidos_df)}")
    print(f"=========================================\n")
    return clientes_nuevos_df, clientes_eliminar_df, clientes_fallecidos_df, clientes_actualizar_df, df_reporte_omitidos

# ==========================================
# PASO 5: MÓDULOS DE GENERACIÓN (CARTERA_B)
# ==========================================

def preparar_variables_compartidas(df, id_cartera):
    moneda_mapped = obtener_columna(df, 'Moneda').apply(mapear_moneda)
    operacion_str = (obtener_columna(df, 'Operacion').astype(str).str.replace(r'\.0$', '', regex=True).str.replace('nan', '', case=False).str.strip())
    
    if id_cartera == 58: nrooperacion_final = operacion_str
    else: nrooperacion_final = operacion_str + '_' + moneda_mapped
        
    nrocuenta_final = obtener_columna(df, 'Codigo_Bantotal')
    # dayfirst=True: el banco manda dd/mm/yy ('03/08/26' = 3 de agosto). Sin este flag
    # pandas lo interpretaba como 8 de marzo. No afecta a las fechas en formato ISO.
    fecha_proceso_dt  = pd.to_datetime(obtener_columna(df, 'Fecha_Proceso'), format='mixed', errors='coerce', dayfirst=True)
    fecha_proceso_str = fecha_proceso_dt.dt.strftime('%Y-%m-%d')
    fecha_castigo_dt  = pd.to_datetime(obtener_columna(df, 'Fecha_Castigo'), format='mixed', errors='coerce', dayfirst=True)
    fecha_castigo_str = fecha_castigo_dt.dt.strftime('%Y-%m-%d')

    # Modificado a pedido: Ahora se extrae de Capital_Actual en lugar de Capital_Original
    capital_num = pd.to_numeric(obtener_columna(df, 'Capital_Actual'), errors='coerce').fillna(0)
    deuda_num   = pd.to_numeric(obtener_columna(df, 'Total_Castigado'),  errors='coerce').fillna(0)
    anio_castigo = fecha_castigo_dt.dt.year.fillna(0).astype(int)
    dias_mora_calc = (pd.Timestamp.now() - fecha_castigo_dt).dt.days.fillna(0).astype(int)

    return {
        "moneda_mapped": moneda_mapped, "nrooperacion_final": nrooperacion_final,
        "nrocuenta_final": nrocuenta_final, "fecha_proceso_str": fecha_proceso_str,
        "fecha_castigo_str": fecha_castigo_str, "capital_num": capital_num,
        "deuda_num": deuda_num, "anio_castigo": anio_castigo, "dias_mora_calc": dias_mora_calc,
    }

def obtener_porcentaje_campana(anio):
    if anio == 0: return 0.0
    if anio <= 2022: return 0.80
    elif anio == 2023: return 0.70
    elif anio == 2024: return 0.50
    elif anio >= 2025: return 0.40
    return 0.0

def calcular_plazo(anio, capital):
    if anio == 0: return ""
    if anio >= 2025: return "-"
    dsct_pct = 0
    if   anio == 2024: dsct_pct = 0.15
    elif anio in [2022, 2023]: dsct_pct = 0.30
    elif anio == 2021: dsct_pct = 0.40
    elif 2015 <= anio <= 2020: dsct_pct = 0.50
    elif 2010 <= anio <= 2014: dsct_pct = 0.60
    if dsct_pct == 0: return "-"
    return f"DSCT FRAC: {int(dsct_pct*100)}% CUOTA: {capital * (1 - dsct_pct):.1f}"

def _construir_set_archivos(df_nuevos, vars, carpeta_destino, nombre_entidad, suffix=""):
    n = len(df_nuevos)
#     fill_rojo_192 = PatternFill(start_color="C00000", end_color="C00000", fill_type="solid")
#     fill_amarillo = PatternFill(start_color="FFFF00", end_color="FFFF00", fill_type="solid")
#     fill_blanco   = PatternFill(start_color="FFFFFF", end_color="FFFFFF", fill_type="solid")
#     fill_verde    = PatternFill(start_color="A9D08E", end_color="A9D08E", fill_type="solid")
#     fill_verde_osc = PatternFill(start_color="00B050", end_color="00B050", fill_type="solid")
#     font_blanca   = Font(color="FFFFFF", bold=True)
#     font_negra    = Font(color="000000", bold=True)
#     borde_delgado = Border(left=Side(style='thin'), right=Side(style='thin'), top=Side(style='thin'), bottom=Side(style='thin'))

    porcentajes_array = vars["anio_castigo"].apply(obtener_porcentaje_campana)
    monto_campana_calc = (vars["capital_num"] * (1 - porcentajes_array)).round(2)
    desc_campana_txt = porcentajes_array.apply(lambda x: f"{int(x*100)}%" if x > 0 else "")
    plazo_calc = pd.Series([calcular_plazo(a, c) for a, c in zip(vars["anio_castigo"], vars["capital_num"])], index=df_nuevos.index)

    # ARCHIVO 1
    print(f"-> Generando: 'PrimeroCr-Im_{suffix}.csv'")
    df1 = pd.DataFrame()
    df1['ID']                  = range(1, n + 1)
    df1['NROOPERACION']        = vars["nrooperacion_final"]
    df1['NROCUENTA']           = vars["nrocuenta_final"]
    df1['TIPDOC']              = obtener_columna(df_nuevos, 'Tipo_Documento')
    df1['DOCUMENTO']           = obtener_columna(df_nuevos, 'Numero_Documento')
    df1['NOMBRES']             = obtener_columna(df_nuevos, 'Nombre_Cliente')
    df1['MONEDA']              = vars["moneda_mapped"]
    df1['CAPITAL_INICIAL']     = vars["capital_num"]
    df1['DEUDA_TOTAL_INICIAL'] = vars["deuda_num"]
    df1['FECHA_ASIGNACION']    = vars["fecha_proceso_str"]
    ruta1 = os.path.join(carpeta_destino, f"PrimeroCr-Im_{suffix}.csv")
    df1.to_csv(ruta1, index=False, sep=',', encoding='utf-8-sig')
#     wb1 = openpyxl.load_workbook(ruta1);
#     for cell in wb1.active[1]: cell.fill = fill_verde
#     wb1.save(ruta1)

    # ARCHIVO 2
    print(f"-> Generando: 'SegundoCr-Ac_{suffix}.csv'")
    columnas_segundo = ["ID", "NROOPERACION", "NROCUENTA", "MONEDA", "CAPITAL_INICIAL", "DEUDATOTAL_INICIAL", "TOTAL_INTERESES", "TASA_INTERES", "TOTAL_PAGOS", "CAPITAL_ACTUAL", "DEUDATOTAL_ACTUAL", "PRODUCTO", "CAT_PRODUCTO", "FECHVENC", "FECHCAST", "SITUACION", "SEGURO", "ULTFECHPAGO", "MONTULTPAGO", "FECH_DESEMB", "MONT_DESEM", "GARANTIA", "PLAZO", "NROCUOTAS", "CUOTASPAG", "CUOTASVENC", "AGENCIA", "FECHCOMP", "COSECHA", "ENTIDAD", "PORTAFOLIO", "DOCAVAL", "NOMAVAL", "DOCCONYUGE", "NOMCONYUGE", "FECHASIG", "DIR_LEGAL", "DIST_LEGAL", "PROV_LEGAL", "DEP_LEGAL", "ID_UBIGEO", "MEJORGEST_CALL", "ULTGEST_CALL", "MEJORGEST_CAMPO", "ULTGEST_CAMPO", "MEJORGEST_COURIER", "NROGEST_CALL", "NROGESTCALL_CD", "NROGESTCALL_CI", "NROGESTCALL_CNE", "NROGEST_CAMPO", "NROGEST_COURIER", "NROGEST_SMS", "NROGEST_EMAIL", "ESTADO_TEL", "NROTEL", "NROTEL_ACTIVO", "NROTEL_INACTIVO", "ACTIVO", "MOTIVO_RETIRO", "OBSERVACION_RETIRO", "ELIMINADO"]
    df2 = pd.DataFrame(columns=columnas_segundo)
    df2['NROOPERACION'] = vars["nrooperacion_final"]; df2['NROCUENTA'] = vars["nrocuenta_final"]
    df2['MONEDA'] = vars["moneda_mapped"]; df2['CAPITAL_INICIAL'] = vars["capital_num"]
    df2['DEUDATOTAL_INICIAL'] = vars["deuda_num"];
    df2['CAPITAL_ACTUAL'] = obtener_columna(df_nuevos, 'Capital_Actual')
    df2['DEUDATOTAL_ACTUAL'] = vars["deuda_num"]
    # -- APLICANDO LA ESTANDARIZACIÓN DEL PRODUCTO AQUÍ --
    df2['PRODUCTO'] = normalizar_producto(obtener_columna(df_nuevos, 'Producto'))
    df2['FECHCAST'] = vars["fecha_castigo_str"];
    df2['COSECHA'] = nombre_entidad
    df2['ENTIDAD'] = nombre_entidad; df2['PORTAFOLIO'] = nombre_entidad;
    df2['FECHASIG'] = vars["fecha_proceso_str"]
    ruta2 = os.path.join(carpeta_destino, f"SegundoCr-Ac_{suffix}.csv")
    df2.to_csv(ruta2, index=False, sep=',', encoding='utf-8-sig')
#     wb2 = openpyxl.load_workbook(ruta2);
#     ws2 = wb2.active
#     col_rojas_seg = ["NROOPERACION", "NROCUENTA", "DOCAVAL", "NOMAVAL", "DOCCONYUGE", "NOMCONYUGE"]
#     col_blancas_seg = ["CAPITAL_INICIAL", "DEUDATOTAL_INICIAL", "TOTAL_INTERESES", "TASA_INTERES", "CAT_PRODUCTO", "FECHVENC", "SITUACION", "SEGURO", "FECH_DESEMB", "MONT_DESEM", "GARANTIA", "PLAZO", "NROCUOTAS", "CUOTASPAG", "CUOTASVENC", "AGENCIA", "FECHASIG"]
#     for col_idx, col_name in enumerate(columnas_segundo, 1):
#         cell = ws2.cell(row=1, column=col_idx)
#         if col_name in col_rojas_seg: cell.fill, cell.font = fill_rojo_192, font_blanca
#         elif col_name in col_blancas_seg or (col_idx - 1) >= columnas_segundo.index("ID_UBIGEO"): cell.fill, cell.font = fill_blanco, font_negra
#         else: cell.fill, cell.font = fill_amarillo, font_negra
#     wb2.save(ruta2)

    # ARCHIVO 3
    print(f"-> Generando: 'TerceroCm-Im_{suffix}.csv'")
    columnas_tercero = COLUMNAS_TERCERO
    df3 = pd.DataFrame(columns=columnas_tercero)
    df3['ID'] = range(1, n + 1);
    df3['NROOPERACION'] = vars["nrooperacion_final"]; df3['OPERACION'] = vars["nrocuenta_final"]
    df3['TIPO_DOC'] = obtener_columna(df_nuevos, 'Tipo_Documento');
    df3['DOCUMENTO'] = obtener_columna(df_nuevos, 'Numero_Documento')
    df3['CLIENTE'] = obtener_columna(df_nuevos, 'Nombre_Cliente');
    # -- APLICANDO LA ESTANDARIZACIÓN DEL PRODUCTO AQUÍ --
    df3['PRODUCTO'] = normalizar_producto(obtener_columna(df_nuevos, 'Producto'))
    df3['MONEDA'] = vars["moneda_mapped"]; df3['CAPITAL'] = vars["capital_num"];
    df3['DEUDA_TOTAL'] = vars["deuda_num"]
    df3['MONTO_CAMPANA'] = monto_campana_calc; df3['DESC_CAMPANA'] = desc_campana_txt;
    df3['DIAS_MORA'] = vars["dias_mora_calc"]
    df3['FECHA_VENCIMIENTO'] = vars["fecha_castigo_str"]; df3['PLAZO'] = plazo_calc;
    df3['FECH_ASIGNACION'] = vars["fecha_proceso_str"]
    ruta3 = os.path.join(carpeta_destino, f"TerceroCm-Im_{suffix}.csv")
    df3.to_csv(ruta3, index=False, sep=',', encoding='utf-8-sig')
#     wb3 = openpyxl.load_workbook(ruta3);
#     ws3 = wb3.active
#     for row in ws3.iter_rows(min_row=1, max_row=ws3.max_row, min_col=1, max_col=ws3.max_column):
#         for cell in row: cell.border = borde_delgado
#     for col_idx, col_name in enumerate(columnas_tercero, 1):
#         cell = ws3.cell(row=1, column=col_idx)
#         if col_name in ["NROOPERACION", "OPERACION", "TIPO_DOC", "DOCUMENTO", "CLIENTE"]: cell.fill, cell.font = fill_rojo_192, font_blanca
#         else: cell.fill, cell.font = fill_amarillo, font_negra
#     wb3.save(ruta3)

    # ARCHIVO 4
    print(f"-> Generando: 'CuartoCm-Ac_{suffix}.csv'")
    columnas_cuarto = COLUMNAS_ACTUALIZACION
    df4 = pd.DataFrame(columns=columnas_cuarto)
    df4['ID'] = range(1, n + 1);
    df4['NROOPERACION'] = vars["nrooperacion_final"]; df4['OPERACION'] = vars["nrocuenta_final"]
    # -- APLICANDO LA ESTANDARIZACIÓN DEL PRODUCTO AQUÍ --
    df4['PRODUCTO'] = normalizar_producto(obtener_columna(df_nuevos, 'Producto'));
    df4['MONEDA'] = vars["moneda_mapped"]
    df4['CAPITAL'] = vars["capital_num"]; df4['DEUDA_TOTAL'] = vars["deuda_num"];
    df4['MONTO_CAMPANA'] = monto_campana_calc
    df4['DESC_CAMPANA'] = desc_campana_txt; df4['DIAS_MORA'] = vars["dias_mora_calc"];
    df4['FECHA_VENCIMIENTO'] = vars["fecha_castigo_str"]
    df4['PLAZO'] = plazo_calc
    if suffix == "Actualizar":
        df4['SEGMENTO_ID'] = ""; df4['ID_OPERADOR'] = ""; df4['ACTIVO'] = ""
    else:
        df4['SEGMENTO_ID'] = 0; df4['ID_OPERADOR'] = 230; df4['ACTIVO'] = 1
    ruta4 = os.path.join(carpeta_destino, f"CuartoCm-Ac_{suffix}.csv")
    df4.to_csv(ruta4, index=False, sep=',', encoding='utf-8-sig')
#     wb4 = openpyxl.load_workbook(ruta4);
#     ws4 = wb4.active
#     for row in ws4.iter_rows(min_row=1, max_row=ws4.max_row, min_col=1, max_col=ws4.max_column):
#         for cell in row: cell.border = borde_delgado
#     for col_idx, col_name in enumerate(columnas_cuarto, 1):
#         cell = ws4.cell(row=1, column=col_idx)
#         if col_name in ["NROOPERACION", "OPERACION"]: cell.fill, cell.font = fill_rojo_192, font_blanca
#         elif col_name == "TIPO_COMISION_ID": cell.fill, cell.font = fill_verde_osc, font_blanca
#         else: cell.fill, cell.font = fill_amarillo, font_negra
#     wb4.save(ruta4)

def generar_archivo_eliminar(df_eliminar, vars, carpeta_destino):
    print("\n-> Generando: 'Eliminar.csv'")
    n = len(df_eliminar)
#     fill_rojo_192 = PatternFill(start_color="C00000", end_color="C00000", fill_type="solid")
#     fill_amarillo = PatternFill(start_color="FFFF00", end_color="FFFF00", fill_type="solid")
#     fill_verde_osc = PatternFill(start_color="00B050", end_color="00B050", fill_type="solid")
#     font_blanca = Font(color="FFFFFF", bold=True);
#     font_negra = Font(color="000000", bold=True)
#     borde_delgado = Border(left=Side(style='thin'), right=Side(style='thin'), top=Side(style='thin'), bottom=Side(style='thin'))

    porcentajes_array = vars["anio_castigo"].apply(obtener_porcentaje_campana)
    monto_campana_calc = (vars["capital_num"] * (1 - porcentajes_array)).round(2)
    desc_campana_txt = porcentajes_array.apply(lambda x: f"{int(x*100)}%" if x > 0 else "")
    plazo_calc = pd.Series([calcular_plazo(a, c) for a, c in zip(vars["anio_castigo"], vars["capital_num"])], index=df_eliminar.index)

    columnas_cuarto = COLUMNAS_ACTUALIZACION
    df_elim = pd.DataFrame(columns=columnas_cuarto)
    df_elim['ID'] = range(1, n + 1); df_elim['NROOPERACION'] = df_eliminar["nrooperacion"];
    df_elim['OPERACION'] = df_eliminar["operacion"]
    # -- APLICANDO LA ESTANDARIZACIÓN DEL PRODUCTO AQUÍ --
    df_elim['PRODUCTO'] = normalizar_producto(obtener_columna(df_eliminar, 'Producto')); df_elim['MONEDA'] = vars["moneda_mapped"]
    df_elim['CAPITAL'] = vars["capital_num"];
    df_elim['DEUDA_TOTAL'] = vars["deuda_num"]; df_elim['MONTO_CAMPANA'] = monto_campana_calc
    df_elim['DESC_CAMPANA'] = desc_campana_txt; df_elim['DIAS_MORA'] = vars["dias_mora_calc"];
    df_elim['FECHA_VENCIMIENTO'] = vars["fecha_castigo_str"]
    df_elim['PLAZO'] = plazo_calc; df_elim['SEGMENTO_ID'] = 0;
    df_elim['ID_OPERADOR'] = 230
    df_elim['ACTIVO'] = 0; df_elim['RETIRADO'] = 1

    ruta_elim = os.path.join(carpeta_destino, "Eliminar.csv")
    df_elim.to_csv(ruta_elim, index=False, sep=',', encoding='utf-8-sig')
#     wb = openpyxl.load_workbook(ruta_elim);
#     ws = wb.active
#     for row in ws.iter_rows(min_row=1, max_row=ws.max_row, min_col=1, max_col=ws.max_column):
#         for cell in row: cell.border = borde_delgado
#     for col_idx, col_name in enumerate(columnas_cuarto, 1):
#         cell = ws.cell(row=1, column=col_idx)
#         if col_name in ["NROOPERACION", "OPERACION"]: cell.fill, cell.font = fill_rojo_192, font_blanca
#         elif col_name == "TIPO_COMISION_ID": cell.fill, cell.font = fill_verde_osc, font_blanca
#         else: cell.fill, cell.font = fill_amarillo, font_negra
#     wb.save(ruta_elim)

def generar_plantillas_cartera_b(df_nuevos, vars, carpeta_destino, suffix=""): _construir_set_archivos(df_nuevos, vars, carpeta_destino, "Banco CARTERA_B", suffix)
def generar_plantillas_ivc(df_nuevos, vars, carpeta_destino, suffix=""): _construir_set_archivos(df_nuevos, vars, carpeta_destino, "Cartera_Q", suffix)

# ==========================================
# MÓDULOS DE GENERACIÓN EXCLUSIVOS: CARTERA_A (COD_AX)
# ==========================================

def generar_plantillas_cartera_a(df_nuevos, carpeta_destino, suffix=""):
    n = len(df_nuevos)
#     fill_rojo_192 = PatternFill(start_color="C00000", end_color="C00000", fill_type="solid")
#     fill_amarillo = PatternFill(start_color="FFFF00", end_color="FFFF00", fill_type="solid")
#     fill_blanco = PatternFill(start_color="FFFFFF", end_color="FFFFFF", fill_type="solid")
#     fill_verde = PatternFill(start_color="A9D08E", end_color="A9D08E", fill_type="solid")
#     fill_verde_oscuro = PatternFill(start_color="00B050", end_color="00B050", fill_type="solid")
#     font_blanca = Font(color="FFFFFF", bold=True);
#     font_negra = Font(color="000000", bold=True)
#     borde_delgado = Border(left=Side(style='thin'), right=Side(style='thin'), top=Side(style='thin'), bottom=Side(style='thin'))

    # Pre-cálculo variables Cartera_A
    moneda_serie = obtener_columna_flexible(df_nuevos, ["Moneda", "MONEDA"])
    moneda_mapped = moneda_serie.apply(mapear_moneda_cod_ax)
    operacion_serie = obtener_columna_flexible(df_nuevos, ["Codigo Operacion", "Codigo Operación", "CODIGO OPERACION"])
    nrooperacion_final = operacion_serie.astype(str).str.replace(r'\.0$', '', regex=True).str.replace('nan', '', case=False).str.strip()
    
    nrocuenta_final = df_nuevos["Numero_Documento_LIMPIO"]
    nombres_final = obtener_columna_flexible(df_nuevos, ["Apellidos y Nombres", "APELLIDOS Y NOMBRES"])
    
    # -- APLICANDO LA ESTANDARIZACIÓN DEL PRODUCTO AQUÍ --
    producto_val = normalizar_producto(obtener_columna_flexible(df_nuevos, ["Producto", "PRODUCTO"]))
    
    entidad_val = obtener_columna_flexible(df_nuevos, ["Entidad", "ENTIDAD"])
    
    # Modificado a pedido: Se prioriza Capital_Actual
    capital_inicial_val = pd.to_numeric(obtener_columna_flexible(df_nuevos, ["Capital_Actual", "Capital_actual", "CAPITAL_ACTUAL", "Capital en Moneda Operacion", "Capital en Moneda Operación"]), errors='coerce').fillna(0)
    deuda_total_val = pd.to_numeric(obtener_columna_flexible(df_nuevos, ["Deuda en Moneda Operacion", "Deuda en Moneda Operación"]), errors='coerce').fillna(0)

    hoy = datetime.datetime.today()
    primer_dia_mes_guiones = hoy.replace(day=1).strftime('%Y-%m-%d')
    primer_dia_mes_barras = hoy.replace(day=1).strftime('%Y-%m-%d')

    fecha_castigo_serie = obtener_columna_flexible(df_nuevos, ["fecha atraso consolidado", "FECHA ATRASO CONSOLIDADO"])
    fecha_castigo_dt = pd.to_datetime(fecha_castigo_serie, format='mixed', errors='coerce')
    fecha_castigo_slashes = fecha_castigo_dt.dt.strftime('%Y-%m-%d')
    fecha_castigo_barras_old = fecha_castigo_dt.dt.strftime('%d-%m-%Y')
    
    fecha_atraso_serie = obtener_columna_flexible(df_nuevos, ["fecha atraso consolidado", "fecha atraso", "FECHA ATRASO CONSOLIDADO"])
    fecha_atraso_dt = pd.to_datetime(fecha_atraso_serie, format='mixed', errors='coerce')
    fecha_atraso_slashes = fecha_atraso_dt.dt.strftime('%Y-%m-%d')

    cosecha_mapped = obtener_columna_flexible(df_nuevos, ["Cartera", "CARTERA"]).apply(mapear_cosecha)

    oferta1_serie = obtener_columna_flexible(df_nuevos, ["Oferta_1", "OFERTA_1"])
    desc_campana_txt = oferta1_serie.apply(extraer_porcentaje_oferta)
    capital_soles_val = pd.to_numeric(obtener_columna_flexible(df_nuevos, ["Capital en soles", "CAPITAL EN SOLES"]), errors='coerce').fillna(0)
    porcentaje_decimal = desc_campana_txt.apply(porcentaje_a_decimal)
    monto_campana_calc = (capital_soles_val * (1 - porcentaje_decimal)).round(2)

    # ARCHIVO 1: Cartera_A
    print(f"-> Generando: 'PrimeroCr-Im_Cartera_A_{suffix}.csv'")
    df_primero_c = pd.DataFrame()
    df_primero_c['ID'] = range(1, n + 1)
    df_primero_c['NROOPERACION'] = nrooperacion_final
    df_primero_c['NROCUENTA'] = nrocuenta_final
    df_primero_c['TIPDOC'] = df_nuevos["Numero_Documento_LIMPIO"].apply(clasificar_tipo_doc)
    df_primero_c['DOCUMENTO'] = df_nuevos["Numero_Documento_LIMPIO"]
    df_primero_c['NOMBRES'] = nombres_final
    df_primero_c['MONEDA'] = moneda_mapped
    df_primero_c['CAPITAL_INICIAL'] = capital_inicial_val
    df_primero_c['DEUDA_TOTAL_INICIAL'] = deuda_total_val
    df_primero_c['FECHA_ASIGNACION'] = primer_dia_mes_guiones
    ruta_primero = os.path.join(carpeta_destino, f"PrimeroCr-Im_Cartera_A_{suffix}.csv")
    df_primero_c.to_csv(ruta_primero, index=False, sep=',', encoding='utf-8-sig')
#     wb1 = openpyxl.load_workbook(ruta_primero);
#     ws1 = wb1.active
#     for cell in ws1[1]: cell.fill = fill_verde
#     wb1.save(ruta_primero)

    # ARCHIVO 2: Cartera_A
    print(f"-> Generando: 'SegundoCr-Ac_Cartera_A_{suffix}.csv'")
    columnas_segundo = ["ID", "NROOPERACION", "NROCUENTA", "MONEDA", "CAPITAL_INICIAL", "DEUDATOTAL_INICIAL", "TOTAL_INTERESES", "TASA_INTERES", "TOTAL_PAGOS", "CAPITAL_ACTUAL", "DEUDATOTAL_ACTUAL", "PRODUCTO", "CAT_PRODUCTO", "FECHVENC", "FECHCAST", "SITUACION", "SEGURO", "ULTFECHPAGO", "MONTULTPAGO", "FECH_DESEMB", "MONT_DESEM", "GARANTIA", "PLAZO", "NROCUOTAS", "CUOTASPAG", "CUOTASVENC", "AGENCIA", "FECHCOMP", "COSECHA", "ENTIDAD", "PORTAFOLIO", "DOCAVAL", "NOMAVAL", "DOCCONYUGE", "NOMCONYUGE", "FECHASIG", "DIR_LEGAL", "DIST_LEGAL", "PROV_LEGAL", "DEP_LEGAL", "ID_UBIGEO", "MEJORGEST_CALL", "ULTGEST_CALL", "MEJORGEST_CAMPO", "ULTGEST_CAMPO", "MEJORGEST_COURIER", "NROGEST_CALL", "NROGESTCALL_CD", "NROGESTCALL_CI", "NROGESTCALL_CNE", "NROGEST_CAMPO", "NROGEST_COURIER", "NROGEST_SMS", "NROGEST_EMAIL", "ESTADO_TEL", "NROTEL", "NROTEL_ACTIVO", "NROTEL_INACTIVO", "ACTIVO", "MOTIVO_RETIRO", "OBSERVACION_RETIRO", "ELIMINADO"]
    df_segundo = pd.DataFrame(columns=columnas_segundo)
    df_segundo['NROOPERACION'] = nrooperacion_final; df_segundo['NROCUENTA'] = nrocuenta_final
    df_segundo['MONEDA'] = moneda_mapped;
    df_segundo['CAPITAL_INICIAL'] = capital_inicial_val
    df_segundo['DEUDATOTAL_INICIAL'] = deuda_total_val; df_segundo['CAPITAL_ACTUAL'] = capital_inicial_val
    df_segundo['DEUDATOTAL_ACTUAL'] = deuda_total_val;
    df_segundo['PRODUCTO'] = producto_val
    df_segundo['FECHCAST'] = fecha_castigo_barras_old; df_segundo['COSECHA'] = cosecha_mapped
    df_segundo['ENTIDAD'] = entidad_val;
    df_segundo['PORTAFOLIO'] = "Cartera_A"; df_segundo['FECHASIG'] = primer_dia_mes_barras
    ruta_segundo = os.path.join(carpeta_destino, f"SegundoCr-Ac_Cartera_A_{suffix}.csv")
    df_segundo.to_csv(ruta_segundo, index=False, sep=',', encoding='utf-8-sig')
#     wb2 = openpyxl.load_workbook(ruta_segundo);
#     ws2 = wb2.active
#     col_rojas = ["NROOPERACION", "NROCUENTA", "DOCAVAL", "NOMAVAL", "DOCCONYUGE", "NOMCONYUGE"]
#     col_blancas_izq = ["CAPITAL_INICIAL", "DEUDATOTAL_INICIAL", "TOTAL_INTERESES", "TASA_INTERES", "CAT_PRODUCTO", "FECHVENC", "SITUACION", "SEGURO", "FECH_DESEMB", "MONT_DESEM", "GARANTIA", "PLAZO", "NROCUOTAS", "CUOTASPAG", "CUOTASVENC", "AGENCIA", "FECHASIG"]
#     for col_idx, col_name in enumerate(columnas_segundo, 1):
#         cell = ws2.cell(row=1, column=col_idx)
#         if col_name in col_rojas: cell.fill, cell.font = fill_rojo_192, font_blanca
#         elif col_name in col_blancas_izq or (col_idx - 1) >= columnas_segundo.index("ID_UBIGEO"): cell.fill, cell.font = fill_blanco, font_negra
#         else: cell.fill, cell.font = fill_amarillo, font_negra
#     wb2.save(ruta_segundo)

    # ARCHIVO 3: Cartera_A
    print(f"-> Generando: 'TerceroCm-Im_Cartera_A_{suffix}.csv'")
    columnas_tercero = COLUMNAS_TERCERO
    df_tercero = pd.DataFrame(columns=columnas_tercero)
    df_tercero['ID'] = range(1, n + 1);
    df_tercero['NROOPERACION'] = nrooperacion_final; df_tercero['OPERACION'] = nrocuenta_final
    df_tercero['TIPO_DOC'] = df_nuevos["Numero_Documento_LIMPIO"].apply(clasificar_tipo_doc)
    df_tercero['DOCUMENTO'] = df_nuevos["Numero_Documento_LIMPIO"];
    df_tercero['CLIENTE'] = nombres_final
    df_tercero['PRODUCTO'] = producto_val; df_tercero['MONEDA'] = moneda_mapped
    df_tercero['CAPITAL'] = capital_inicial_val;
    df_tercero['DEUDA_TOTAL'] = deuda_total_val
    df_tercero['DESC_CAMPANA'] = desc_campana_txt; df_tercero['MONTO_CAMPANA'] = monto_campana_calc
    df_tercero['FECHA_VENCIMIENTO'] = fecha_atraso_slashes
    df_tercero['DIAS_MORA'] = (pd.Timestamp.now() - fecha_atraso_dt).dt.days.fillna(0).astype(int)
    
    of2 = obtener_columna_flexible(df_nuevos, ["Oferta_2", "OFERTA_2"]).astype(str).replace(['nan', 'None', ''], np.nan)
    of3 = obtener_columna_flexible(df_nuevos, ["Oferta_3", "OFERTA_3"]).astype(str).replace(['nan', 'None', ''], np.nan)
    of4 = obtener_columna_flexible(df_nuevos, ["Oferta_4", "OFERTA_4"]).astype(str).replace(['nan', 'None', ''], np.nan)
    
    def concatenar_ofertas(row):
        ofertas = [x for x in [row['of2'], row['of3'], row['of4']] if pd.notna(x) and str(x).strip() != '']
        if not ofertas: return "-" 
        return " | ".join(ofertas)
    
    temp_ofertas = pd.DataFrame({'of2': of2, 'of3': of3, 'of4': of4})
    df_tercero['PLAZO'] = temp_ofertas.apply(concatenar_ofertas, axis=1)
    df_tercero['FECH_ASIGNACION'] = primer_dia_mes_barras
    ruta_tercero = os.path.join(carpeta_destino, f"TerceroCm-Im_Cartera_A_{suffix}.csv")
    df_tercero.to_csv(ruta_tercero, index=False, sep=',', encoding='utf-8-sig')
#     wb3 = openpyxl.load_workbook(ruta_tercero);
#     ws3 = wb3.active
#     col_rojas_tercero = ["NROOPERACION", "OPERACION", "TIPO_DOC", "DOCUMENTO", "CLIENTE"]
#     for row in ws3.iter_rows(min_row=1, max_row=ws3.max_row, min_col=1, max_col=ws3.max_column):
#         for cell in row: cell.border = borde_delgado
#     for col_idx, col_name in enumerate(columnas_tercero, 1):
#         cell = ws3.cell(row=1, column=col_idx)
#         if col_name in col_rojas_tercero: cell.fill, cell.font = fill_rojo_192, font_blanca
#         else: cell.fill, cell.font = fill_amarillo, font_negra
#     wb3.save(ruta_tercero)

    # ARCHIVO 4: Cartera_A
    print(f"-> Generando: 'CuartoCm-Ac_Cartera_A_{suffix}.csv'")
    columnas_cuarto = COLUMNAS_ACTUALIZACION
    df_cuarto = pd.DataFrame(columns=columnas_cuarto)
    df_cuarto['ID'] = range(1, n + 1);
    df_cuarto['NROOPERACION'] = nrooperacion_final
    df_cuarto['OPERACION'] = nrocuenta_final; df_cuarto['PRODUCTO'] = producto_val
    df_cuarto['MONEDA'] = moneda_mapped;
    df_cuarto['CAPITAL'] = capital_inicial_val
    df_cuarto['DEUDA_TOTAL'] = deuda_total_val; df_cuarto['MONTO_CAMPANA'] = monto_campana_calc
    df_cuarto['DESC_CAMPANA'] = desc_campana_txt;
    df_cuarto['FECHA_VENCIMIENTO'] = fecha_castigo_slashes
    df_cuarto['DIAS_MORA'] = (pd.Timestamp.now() - fecha_castigo_dt).dt.days.fillna(0).astype(int)
    if suffix == "Actualizar":
        df_cuarto['SEGMENTO_ID'] = ""; df_cuarto['ID_OPERADOR'] = ""; df_cuarto['ACTIVO'] = ""
    else:
        df_cuarto['SEGMENTO_ID'] = ""; df_cuarto['ID_OPERADOR'] = 210; df_cuarto['ACTIVO'] = 1
    ruta_cuarto = os.path.join(carpeta_destino, f"CuartoCm-Ac_Cartera_A_{suffix}.csv")
    df_cuarto.to_csv(ruta_cuarto, index=False, sep=',', encoding='utf-8-sig')
#     wb4 = openpyxl.load_workbook(ruta_cuarto);
#     ws4 = wb4.active
#     for row in ws4.iter_rows(min_row=1, max_row=ws4.max_row, min_col=1, max_col=ws4.max_column):
#         for cell in row: cell.border = borde_delgado
#     for col_idx, col_name in enumerate(columnas_cuarto, 1):
#         cell = ws4.cell(row=1, column=col_idx)
#         if col_name in ["NROOPERACION", "OPERACION"]: cell.fill, cell.font = fill_rojo_192, font_blanca
#         elif col_name in ["TIPO_COMISION_ID"]: cell.fill, cell.font = fill_verde_oscuro, font_blanca
#         else: cell.fill, cell.font = fill_amarillo, font_negra
#     wb4.save(ruta_cuarto)


# --- GENERADOR DE ELIMINAR CARTERA_A TOTALMENTE RECONSTRUIDO ---
def generar_archivo_eliminar_cartera_a(df_eliminar, carpeta_destino):
    print("\n-> Generando: 'Eliminar-Cartera_A.csv'")
    n = len(df_eliminar)
    
#     fill_rojo_192 = PatternFill(start_color="C00000", end_color="C00000", fill_type="solid")
#     fill_amarillo = PatternFill(start_color="FFFF00", end_color="FFFF00", fill_type="solid")
#     fill_verde_osc = PatternFill(start_color="00B050", end_color="00B050", fill_type="solid")
#     font_blanca = Font(color="FFFFFF", bold=True)
#     font_negra = Font(color="000000", bold=True)
#     borde_delgado = Border(left=Side(style='thin'), right=Side(style='thin'), top=Side(style='thin'), bottom=Side(style='thin'))

    # Matriz completa de 34 columnas (constante global)
    columnas_cuarto = COLUMNAS_ACTUALIZACION
    
    df_elim = pd.DataFrame(columns=columnas_cuarto)
    df_elim['ID'] = range(1, n + 1)
    
    # Extraemos directamente de Crm_Sistema (df_eliminar)
    df_elim['NROOPERACION'] = df_eliminar['nrooperacion'] # Sin S o D
    df_elim['OPERACION'] = df_eliminar['DOCUMENTO'] 
    
    # Producto normalizado a Mayúsculas y Sin Tildes
    df_elim['PRODUCTO'] = normalizar_producto(df_eliminar['producto'])
    
    df_elim['MONEDA'] = df_eliminar['moneda']
    df_elim['CAPITAL'] = df_eliminar['capital']
    df_elim['DEUDA_TOTAL'] = df_eliminar['deuda_total']
    df_elim['MONTO_CAMPANA'] = df_eliminar['monto_campania']
    df_elim['DESC_CAMPANA'] = df_eliminar['desc_campania']
    df_elim['DIAS_MORA'] = df_eliminar['dias_mora']
    df_elim['FECHA_VENCIMIENTO'] = df_eliminar['fecha_vencimiento']
    df_elim['PLAZO'] = df_eliminar['plazo']
    
    # Reglas estrictas de baja (Eliminar) para Cartera_A
    df_elim['SEGMENTO_ID'] = ""
    df_elim['ID_OPERADOR'] = 210
    df_elim['ACTIVO'] = 0
    df_elim['RETIRADO'] = 1

    ruta_eliminar = os.path.join(carpeta_destino, "Eliminar-Cartera_A.csv")
    df_elim.to_csv(ruta_eliminar, index=False, sep=',', encoding='utf-8-sig')
    
    # Aplicación visual del formato idéntico a Cuarto-Plantilla
#     wb = openpyxl.load_workbook(ruta_eliminar)
#     ws = wb.active
#     for row in ws.iter_rows(min_row=1, max_row=ws.max_row, min_col=1, max_col=ws.max_column):
#         for cell in row: cell.border = borde_delgado
        
#     for col_idx, col_name in enumerate(columnas_cuarto, 1):
#         cell = ws.cell(row=1, column=col_idx)
#         if col_name in ["NROOPERACION", "OPERACION"]: cell.fill, cell.font = fill_rojo_192, font_blanca
#         elif col_name == "TIPO_COMISION_ID": cell.fill, cell.font = fill_verde_osc, font_blanca
#         else: cell.fill, cell.font = fill_amarillo, font_negra
        
#     wb.save(ruta_eliminar)

# ==========================================
# DESPACHADOR CENTRAL DE MOLDES
# ==========================================

def despachar_generacion(id_cartera, df_nuevos, vars_nuevos, df_actualizar, vars_actualizar, df_eliminar, vars_eliminar, df_fallecidos, vars_fallecidos, carpeta_destino):
    print("\n" + "=" * 50)
    print("4. GENERANDO PLANTILLAS CRM_SISTEMA...")
    # Generar Altas
    if len(df_nuevos) > 0:
        print("\n--- GENERANDO ARCHIVOS DE NUEVOS ---")
        if id_cartera == 50: generar_plantillas_cartera_b(df_nuevos, vars_nuevos, carpeta_destino, suffix="Nuevos")
        elif id_cartera == 57: generar_plantillas_cartera_a(df_nuevos, carpeta_destino, suffix="Nuevos")
        elif id_cartera == 58: generar_plantillas_ivc(df_nuevos, vars_nuevos, carpeta_destino, suffix="Nuevos")
        
    # Generar Actualizaciones
    if len(df_actualizar) > 0:
        print("\n--- GENERANDO ARCHIVOS DE ACTUALIZACIONES ---")
        if id_cartera == 50: generar_plantillas_cartera_b(df_actualizar, vars_actualizar, carpeta_destino, suffix="Actualizar")
        elif id_cartera == 57: generar_plantillas_cartera_a(df_actualizar, carpeta_destino, suffix="Actualizar")
        elif id_cartera == 58: generar_plantillas_ivc(df_actualizar, vars_actualizar, carpeta_destino, suffix="Actualizar")
    
    # Generar Altas Fallecidos
    if len(df_fallecidos) > 0:
        print("\n--- GENERANDO ARCHIVOS DE FALLECIDOS ---")
        if id_cartera == 50: _construir_set_archivos(df_fallecidos, vars_fallecidos, carpeta_destino, "Banco CARTERA_B", suffix="Fallecidos")
        elif id_cartera == 57: generar_plantillas_cartera_a(df_fallecidos, carpeta_destino, suffix="Fallecidos")
        elif id_cartera == 58: _construir_set_archivos(df_fallecidos, vars_fallecidos, carpeta_destino, "Cartera_Q", suffix="Fallecidos")
        
    # Generar Bajas
    if len(df_eliminar) > 0:
        print("\n--- GENERANDO ARCHIVO DE BAJAS (ELIMINAR) ---")
        if id_cartera == 57: generar_archivo_eliminar_cartera_a(df_eliminar, carpeta_destino)
        else: generar_archivo_eliminar(df_eliminar, vars_eliminar, carpeta_destino)
        
    print(f"\n✅ ¡Proceso completado con éxito! Revisa la carpeta:\n   {carpeta_destino}")

# ==========================================
# FLUJO PRINCIPAL
# ==========================================

if __name__ == "__main__":
    try:
        id_seleccionado = seleccionar_cartera()
        
        # PASO 1: Descargar Crm_Sistema
        df_crm_sistema = consultar_crm_sistema(id_seleccionado)
        
        # PASO 2: Leer archivo de Excel enviado por el Banco
        if id_seleccionado == 50:
            df_banco, carpeta_destino = leer_banco_cartera_b()
        elif id_seleccionado == 58:
            df_banco, carpeta_destino = leer_banco_cartera_b()
        elif id_seleccionado == 57:
            df_banco, carpeta_destino = leer_banco_cartera_a()
        else:
            print("\n" + "=" * 50)
            print("2. LEYENDO ARCHIVO DEL BANCO...")
            ruta_banco = input("Ingrese la ruta del archivo del Banco (.xls o .xlsx): ").strip().strip('"')
            df_banco = pd.read_excel(ruta_banco, dtype=str)
            if "Numero_Documento" not in df_banco.columns: raise ValueError("No se encontró 'Numero_Documento'.")
            df_banco["Numero_Documento_LIMPIO"] = limpiar_documentos(df_banco["Numero_Documento"])
            df_banco = df_banco.dropna(subset=["Numero_Documento_LIMPIO"])
            carpeta_destino = os.path.dirname(ruta_banco)
            print(f"    ✅ Registros leídos del banco: {len(df_banco)}")

                # PASO 4: Cruce de Bases de Datos
        df_nuevos, df_eliminar, df_fallecidos, df_actualizar, df_reporte_omitidos = comparar_bases(
            df_crm_sistema, df_banco, id_seleccionado
        )

        # PASO 5: Generación Estructurada
        if len(df_nuevos) > 0 or len(df_eliminar) > 0 or len(df_fallecidos) > 0 or len(df_actualizar) > 0:
            fecha_hoy_carpeta = datetime.datetime.now().strftime("%Y-%m-%d")
            prefijo_cartera = _PREFIJOS_CARTERAS.get(id_seleccionado, "OTRO")
            nombre_carpeta = f"Sincronizacion-{prefijo_cartera}-{fecha_hoy_carpeta}"
            
            carpeta_destino = os.path.join(carpeta_destino, nombre_carpeta)
            os.makedirs(carpeta_destino, exist_ok=True)
            print(f"\n-> Carpeta de destino asignada: {nombre_carpeta}\n")

            # Reporte de auditoria de omitidos / antecedentes
            guardar_reporte_omitidos(df_reporte_omitidos, carpeta_destino, id_seleccionado)


            vars_nuevos = preparar_variables_compartidas(df_nuevos, id_seleccionado) if len(df_nuevos) > 0 else {}
            vars_actualizar = preparar_variables_compartidas(df_actualizar, id_seleccionado) if len(df_actualizar) > 0 else {}
            vars_eliminar = preparar_variables_compartidas(df_eliminar, id_seleccionado) if len(df_eliminar) > 0 else {}
            vars_fallecidos = preparar_variables_compartidas(df_fallecidos, id_seleccionado) if len(df_fallecidos) > 0 else {}

            despachar_generacion(id_seleccionado, df_nuevos, vars_nuevos, df_actualizar, vars_actualizar, df_eliminar, vars_eliminar, df_fallecidos, vars_fallecidos, carpeta_destino)
        else:
            # Aun sin cambios, el reporte de omitidos se guarda junto al Excel del banco
            guardar_reporte_omitidos(df_reporte_omitidos, carpeta_destino, id_seleccionado)
            print("Cero cambios detectados (No hay clientes nuevos, a actualizar, ni bajas registradas).")
    except Exception as e:
        import traceback
        traceback.print_exc()
        print(f"\nOcurrio un error inesperado: {e}")
