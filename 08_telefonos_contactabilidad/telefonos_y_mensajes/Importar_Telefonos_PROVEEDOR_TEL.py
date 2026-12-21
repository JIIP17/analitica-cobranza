import pandas as pd
import os
import re
import sys
from pathlib import Path

from dotenv import load_dotenv
from db_config import get_engine

# ==========================================
# 0. ENTORNO — .env de esta misma carpeta
# ==========================================
# Este script NO se conecta a la base de datos: solo lee un Excel y escribe un CSV.
# Del .env únicamente necesita EMPRESA_DATA_ROOT, para proponer una carpeta por defecto.
_ENV_PATH = Path(__file__).resolve().parent / ".env"
load_dotenv(_ENV_PATH)

DATA_ROOT = os.environ.get("EMPRESA_DATA_ROOT")
if not DATA_ROOT:
    # Sin .env el script sigue funcionando: solo pierde la carpeta sugerida.
    DATA_ROOT = os.path.join(os.environ.get("USERPROFILE", os.path.expanduser("~")), "Desktop")
    print(f"⚠️  No se encontró EMPRESA_DATA_ROOT en {_ENV_PATH}. Se usará: {DATA_ROOT}")

# ==========================================
# 1. CONFIGURACIÓN INICIAL (Vía Terminal)
# ==========================================
print("--- PROCESADOR DE TELEFONOS A CSV ---")
print(f"Carpeta de datos: {DATA_ROOT}")

HOJA = 'TELEFONOS'
columna_fecha = 'FECHA_ACT'  # Reemplaza con el nombre real de tu columna de fecha si cambia

# Acepta la ruta como argumento (para lanzarlo desde un .bat) o la pide por consola.
if len(sys.argv) > 1:
    ruta_archivo = sys.argv[1].strip().strip('"').strip("'")
else:
    _entrada = input("Ruta del Excel (arrastra el archivo, o escribe solo el nombre "
                     "si está en la carpeta de datos): ").strip().strip('"').strip("'")
    # Si escribe solo el nombre del archivo, se busca dentro de EMPRESA_DATA_ROOT.
    ruta_archivo = _entrada if os.path.isabs(_entrada) else os.path.join(DATA_ROOT, _entrada)

# Validar si el archivo realmente existe antes de continuar
if not os.path.exists(ruta_archivo):
    print(f"❌ Error: El archivo en la ruta '{ruta_archivo}' no existe. Verifica e intenta de nuevo.")
    sys.exit(1)

_carteras_input = input("\n¿Filtrar por cartera? Ingresa los IDs separados por coma (ej. 50, 44). Para procesar TODO sin filtrar, presiona ENTER: ").strip()

# ==========================================
# 2. PROCESAMIENTO DE DATOS
# ==========================================
print("\nCargando y procesando datos...")

# Cargar el archivo Excel, hoja 'TELEFONOS' forzando DOCUMENTO como texto para no perder ceros a la izquierda
try:
    df = pd.read_excel(ruta_archivo, sheet_name=HOJA, dtype={'DOCUMENTO': str})
except ValueError:
    _hojas = pd.ExcelFile(ruta_archivo).sheet_names
    print(f"❌ El archivo no tiene una hoja llamada '{HOJA}'. Hojas disponibles: {_hojas}")
    sys.exit(1)

# Detectar formato automáticamente
if 'FECHA DATA' in df.columns or 'TIPO TELEFONO' in df.columns:
    formato = 'REBANCARIZA'
    columna_fecha = 'FECHA DATA'
    nombre_proveedor = 'ASIGNACION'
    nombre_procedencia = 'ASIGNACION'
    observacion_texto = 'REBANCARIZA'
    cols_requeridas = ('TIPO TELEFONO', 'TELEFONO', 'DOCUMENTO', columna_fecha)
else:
    formato = 'PROVEEDOR_TEL'
    columna_fecha = 'FECHA_ACT'
    nombre_proveedor = 'PROVEEDOR_TEL'
    nombre_procedencia = 'BUSQUEDA'
    observacion_texto = ''
    cols_requeridas = ('TIPO', 'TELEFONO', 'DOCUMENTO', columna_fecha)

# Validar columnas
_faltan = [c for c in cols_requeridas if c not in df.columns]
if _faltan:
    print(f"❌ Faltan columnas para el formato {formato} en la hoja '{HOJA}': {_faltan}")
    print(f"   Columnas encontradas: {list(df.columns)}")
    sys.exit(1)

_filas_origen = len(df)

# Filtrar celulares
df['TELEFONO_LIMPIO'] = df['TELEFONO'].astype(str).str.strip()
if formato == 'PROVEEDOR_TEL':
    df = df[df['TIPO'].astype(str).str.upper().str.strip() == 'CELULAR'].copy()
else:
    # Para Rebancariza: Es celular si la columna dice 'CELULAR' o si el número empieza con 9 y tiene 9 dígitos.
    es_cel_texto = df['TIPO TELEFONO'].astype(str).str.upper().str.strip() == 'CELULAR'
    es_cel_num = df['TELEFONO_LIMPIO'].str.match(r'^9\d{8}$')
    df = df[es_cel_texto | es_cel_num].copy()

print(f"  Formato detectado: {formato} | Filas leídas: {_filas_origen:,} | celulares: {len(df):,}")
if df.empty:
    print("❌ No quedó ninguna fila de celulares. Revisa el archivo de entrada.")
    sys.exit(1)

# Estandarizar 'DOCUMENTO' y asignar 'TIPO_DOC' antes del cruce
df['DOCUMENTO'] = df['DOCUMENTO'].astype(str).str.strip()
df['DOCUMENTO'] = df['DOCUMENTO'].apply(lambda x: x.split('.')[0] if '.' in x else x)
df['TIPO_DOC'] = df['DOCUMENTO'].apply(lambda x: 'DNI' if len(x) == 8 else 'OTRO')

# ==========================================
# 2.5 CRUCE CON BASE DE DATOS (Filtro Cartera)
# ==========================================
if _carteras_input:
    carteras_lista = [c.strip() for c in _carteras_input.split(',') if c.strip().isdigit()]
    if not carteras_lista:
        print("❌ No se ingresaron IDs de cartera válidos.")
        sys.exit(1)
        
    carteras_str = ",".join(carteras_lista)
    print(f"\nCruzando con BD para carteras: {carteras_str} (Campaña del mes actual)...")
    
    try:
        eng = get_engine()
        query = f"""
        SELECT DISTINCT d.documento, d.ruc
        FROM deudor d
        JOIN obligacion o ON o.Deudor_id = d.idDeudor
        JOIN campana c ON c.idCampana = o.Campana_id
        WHERE c.Cartera_id IN ({carteras_str})
        AND YEAR(c.fecha_inicio) = YEAR(CURRENT_DATE())
        AND MONTH(c.fecha_inicio) = MONTH(CURRENT_DATE())
        """
        df_docs = pd.read_sql(query, eng)
        
        docs_validos = set(df_docs['documento'].dropna().astype(str).str.strip())
        rucs_validos = set(df_docs['ruc'].dropna().astype(str).str.strip())
        documentos_bd = docs_validos.union(rucs_validos)
        
        _antes_cruce = len(df)
        df = df[df['DOCUMENTO'].isin(documentos_bd)].copy()
        
        print(f"  Celulares retenidos: {len(df):,} (se descartaron {_antes_cruce - len(df):,} de otras carteras)")
        if df.empty:
            print("❌ Ningún documento del Excel pertenece a las carteras ingresadas para este mes.")
            sys.exit(1)
            
    except Exception as e:
        print(f"❌ Error al conectar a la BD: {e}")
        sys.exit(1)

# Estandarizar 'TELEFONO'
def clean_telefono(tel):
    tel = str(tel).strip()
    # Si tiene 11 caracteres y empieza por 51, quitamos el 51
    if len(tel) == 11 and tel.startswith('51'):
        return tel[2:]
    return tel

df['NUMERO_ESTANDAR'] = df['TELEFONO'].apply(clean_telefono)

# Estandarizar 'ORIGEN' a MAYÚSCULAS para 'OPERADOR_TELEFONIA'
if formato == 'PROVEEDOR_TEL':
    if 'ORIGEN' in df.columns:
        df['OPERADOR_TELEFONIA'] = df['ORIGEN'].astype(str).str.strip().str.upper()
    else:
        df['OPERADOR_TELEFONIA'] = ''
else:
    # Para REBANCARIZA, fusionar 'ORIGEN DATA' y 'ORGIGEN DATA'
    s_origen = df['ORIGEN DATA'] if 'ORIGEN DATA' in df.columns else pd.Series(dtype=str)
    s_orgigen = df['ORGIGEN DATA'] if 'ORGIGEN DATA' in df.columns else pd.Series(dtype=str)
    
    # fillna() rellena los vacíos de la primera con los datos de la segunda
    df['OPERADOR_TELEFONIA'] = s_origen.fillna(s_orgigen).fillna('').astype(str).str.strip().str.upper()

def clean_operador(op):
    op = str(op).upper()
    if 'CLARO' in op: return 'CLARO'
    if 'MOVISTAR' in op: return 'MOVISTAR'
    if 'ENTEL' in op: return 'ENTEL'
    if 'BITEL' in op: return 'BITEL'
    return 'DESCONOCIDO'

df['OPERADOR_TELEFONIA'] = df['OPERADOR_TELEFONIA'].apply(clean_operador)

# Estandarizar FECHA
def clean_fecha(fecha):
    if pd.isna(fecha) or str(fecha).strip() == '':
        return ''
    
    # Si pandas lo leyó como fecha real, formateamos directo
    if isinstance(fecha, pd.Timestamp) or hasattr(fecha, 'strftime'):
        return fecha.strftime('%Y-%m-%d')
        
    # Si es texto, intentar parsearlo con pandas (soporta 1/05/2024)
    fecha_str = str(fecha).split(' ')[0] # Quitar horas si las hubiera
    try:
        # Si empieza con el año (ej. 2026-08-02), evitamos dayfirst para que no confunda mes y día
        if re.match(r'^\d{4}', fecha_str):
            return pd.to_datetime(fecha_str).strftime('%Y-%m-%d')
        return pd.to_datetime(fecha_str, dayfirst=True).strftime('%Y-%m-%d')
    except Exception:
        # Fallback para casos numéricos sin barras como 20240501
        fecha_limpia = re.sub(r'[-\/\s]', '', fecha_str)
        if len(fecha_limpia) >= 8:
            anio, mes, dia = fecha_limpia[:4], fecha_limpia[4:6], fecha_limpia[6:8]
            return f"{anio}-{mes}-{dia}"
        elif len(fecha_limpia) >= 6:
            anio, mes = fecha_limpia[:4], fecha_limpia[4:6]
            return f"{anio}-{mes}-01"
        return fecha_str

df['FECHA_ACTUALIZACION'] = df[columna_fecha].apply(clean_fecha)

# ==========================================
# 3. CREACIÓN DEL DATAFRAME FINAL
# ==========================================
# Generar ID incremental
df['ID'] = range(1, len(df) + 1)

# Asignar valores estáticos (Cambiados a string vacío en vez de None para mejor salida en CSV)
df['CODIGOPAIS'] = 51
df['CODIGOCIUDAD'] = ''
df['PROCEDENCIA'] = nombre_procedencia
df['PROVEEDOR'] = nombre_proveedor
df['TIPO_CTO_BUSQUEDA'] = 1
df['CONTACTO'] = ''
df['OBSERVACION'] = observacion_texto

# Crear el DataFrame final con el orden exacto de columnas solicitado
columnas_finales = [
    'ID', 'TIPO_DOC', 'DOCUMENTO', 'TIPO', 'CODIGOPAIS', 'CODIGOCIUDAD', 
    'NUMEROFINAL', 'NUMERO', 'PROCEDENCIA', 'PROVEEDOR', 'OPERADOR_TELEFONIA', 
    'FECHA_ACTUALIZACION', 'CONTACTO', 'OBSERVACION', 'TIPO_CTO_BUSQUEDA'
]

df_final = pd.DataFrame(columns=columnas_finales)

# Mapear los datos procesados al dataframe final
df_final['ID'] = df['ID']
df_final['TIPO_DOC'] = df['TIPO_DOC']
df_final['DOCUMENTO'] = df['DOCUMENTO']
df_final['TIPO'] = 'CELULAR'
df_final['CODIGOPAIS'] = df['CODIGOPAIS']
df_final['CODIGOCIUDAD'] = df['CODIGOCIUDAD']
df_final['NUMEROFINAL'] = df['NUMERO_ESTANDAR']
df_final['NUMERO'] = df['NUMERO_ESTANDAR']
df_final['PROCEDENCIA'] = df['PROCEDENCIA']
df_final['PROVEEDOR'] = df['PROVEEDOR']
df_final['OPERADOR_TELEFONIA'] = df['OPERADOR_TELEFONIA']
df_final['FECHA_ACTUALIZACION'] = df['FECHA_ACTUALIZACION']
df_final['CONTACTO'] = df['CONTACTO']
df_final['OBSERVACION'] = df['OBSERVACION']
df_final['TIPO_CTO_BUSQUEDA'] = df['TIPO_CTO_BUSQUEDA']

# ==========================================
# 4. EXPORTAR A CSV
# ==========================================
# Generar ruta de salida en la misma carpeta
directorio = os.path.dirname(ruta_archivo)
nombre_salida = os.path.join(directorio, 'resultado_telefonos.csv')

# Parámetros de escritura, calcados de un archivo que el importador SÍ aceptó
# (TELEFONOSACTVIA.csv, verificado byte a byte el 2026-08-10):
#   · encoding='utf-8-sig'  -> el archivo bueno SÍ lleva BOM. No se lo quites.
#   · sep=','               -> separador estándar.
#   · lineterminator='\r\n' -> fin de línea de Windows, explícito. En Windows es
#     lo que pandas hace por defecto, pero fijarlo evita que el archivo salga con
#     saltos de línea de Linux si algún día esto corre en otra máquina.
# Las fechas ya salen como texto 'YYYY-MM-DD' desde clean_fecha(), así que no
# hace falta date_format.
_OPCIONES_CSV = dict(index=False, sep=',', encoding='utf-8-sig', lineterminator='\r\n')

df_final.to_csv(nombre_salida, **_OPCIONES_CSV)
total = len(df_final)
print(f"\n✅ Archivo completo ({total:,} filas):\n   {nombre_salida}")

print("\n⚠️  No lo abras y guardes en Excel antes de subirlo: Excel reescribe las "
      "fechas como 1/05/2024 y vuelve a romper el archivo.")
