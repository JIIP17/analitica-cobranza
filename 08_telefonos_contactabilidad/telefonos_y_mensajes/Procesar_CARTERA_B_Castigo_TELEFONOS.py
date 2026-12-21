import pandas as pd
import os
import sys
import re
import io
import msoffcrypto
from datetime import datetime

# ==========================================
# 1. CONFIGURACIÓN INICIAL
# ==========================================
print("--- PROCESADOR DE TELÉFONOS CARTERA_B CASTIGO ---")

# Acepta la ruta como argumento (para lanzarlo desde un .bat) o la pide por consola.
if len(sys.argv) > 1:
    ruta_archivo = sys.argv[1].strip().strip('"').strip("'")
else:
    ruta_archivo = input("Ruta del Excel de Asignación (arrastra el archivo aquí): ").strip().strip('"').strip("'")

# Validar si el archivo realmente existe antes de continuar
if not os.path.exists(ruta_archivo):
    print(f"Error: El archivo en la ruta '{ruta_archivo}' no existe. Verifica e intenta de nuevo.")
    sys.exit(1)

# ==========================================
# 2. DESENCRIPTAR Y LEER EL EXCEL
# ==========================================
print(f"\nDesencriptando archivo: {os.path.basename(ruta_archivo)}...")
hoy = datetime.now()
mes_pasado = (hoy.replace(day=1) - pd.Timedelta(days=1))
passwords_dinamicas = [f"CARTERA_B{hoy.strftime('%Y%m')}", f"CARTERA_B{mes_pasado.strftime('%Y%m')}"]

dec = io.BytesIO()
desencriptado = False
try:
    with open(ruta_archivo, 'rb') as f:
        msf = msoffcrypto.OfficeFile(f)
        for pwd in passwords_dinamicas:
            try:
                dec = io.BytesIO()  # buffer limpio: una clave fallida deja basura en el anterior
                msf.load_key(password=pwd)
                msf.decrypt(dec)
                dec.seek(0)
                desencriptado = True
                print(f"Contraseña aceptada automáticamente ({pwd}).")
                break
            except Exception:
                continue
                
    if not desencriptado:
        print(f"Error: No se pudo desencriptar con las contraseñas automáticas: {passwords_dinamicas}")
        sys.exit(1)
    
    # Buscar la pestaña sin importar si tiene tilde o mayúsculas
    xls = pd.ExcelFile(dec)
    hojas = [h for h in xls.sheet_names if 'demogr' in h.lower()]
    if not hojas:
        print(f"Error: No hay pestaña 'Demográfico'. Pestañas halladas: {xls.sheet_names}")
        sys.exit(1)
        
    hoja_real = hojas[0]
    print(f"Leyendo datos de la pestaña '{hoja_real}'...")
    df_raw = pd.read_excel(xls, sheet_name=hoja_real, dtype={'NRO DOCUMENTO': str})
    
except Exception as e:
    print(f"Error al procesar el archivo Excel: {e}")
    sys.exit(1)

if 'NRO DOCUMENTO' not in df_raw.columns or 'Telefonos' not in df_raw.columns:
    print(f"No se encontraron las columnas requeridas ('NRO DOCUMENTO' y 'Telefonos') en la hoja '{hoja_real}'.")
    sys.exit(1)

# ==========================================
# 3. PROCESAMIENTO DE DATOS
# ==========================================
print("Procesando teléfonos...")
fecha_actual = datetime.now().strftime('%Y-%m-%d')
filas_procesadas = []

# Iterar sobre las filas y extraer teléfonos
for idx, row in df_raw.iterrows():
    doc = str(row['NRO DOCUMENTO']).strip() if pd.notna(row['NRO DOCUMENTO']) else ''
    if not doc:
        continue
    
    # Estandarizar tipo de documento
    tipo_doc = 'DNI' if len(doc) == 8 else 'OTRO'
    
    tels_str = str(row['Telefonos']) if pd.notna(row['Telefonos']) else ''
    
    # Buscar todos los pares: numero y estado. Ejemplo: 900000003 (BUENO)
    # Expresión regular: (\d+) captura los números, \s* ignora espacios, \(([^)]+)\) captura el estado entre paréntesis.
    coincidencias = re.findall(r'(\d+)\s*\(([^)]+)\)', tels_str)
    
    for numero, estado in coincidencias:
        numero = numero.strip()
        estado = estado.strip().upper()
        
        # Limpiar prefijo 51 si lo tuviera (para normalizar a 9 dígitos si es celular)
        if len(numero) == 11 and numero.startswith('51'):
            numero = numero[2:]
            
        # Determinar TIPO: celular si empieza con 9 y tiene 9 dígitos, si no FIJO.
        tipo_tel = 'CELULAR' if re.match(r'^9\d{8}$', numero) else 'FIJO'
        
        filas_procesadas.append({
            'TIPO_DOC': tipo_doc,
            'DOCUMENTO': doc,
            'TIPO': tipo_tel,
            'CODIGOPAIS': '51',
            'CODIGOCIUDAD': '',
            'NUMEROFINAL': numero,
            'NUMERO': numero,
            'PROCEDENCIA': 'ASIGNACION',
            'PROVEEDOR': 'ASIGNACION',
            'OPERADOR_TELEFONIA': 'DESCONOCIDO',
            'FECHA_ACTUALIZACION': fecha_actual,
            'CONTACTO': '',
            'OBSERVACION': estado,
            'TIPO_CTO_BUSQUEDA': 1
        })

if not filas_procesadas:
    print("No se encontró ningún teléfono válido para extraer.")
    sys.exit(1)

df_final = pd.DataFrame(filas_procesadas)

# ==========================================
# 4. CREACIÓN DEL DATAFRAME FINAL
# ==========================================
# Generar ID incremental
df_final.insert(0, 'ID', range(1, len(df_final) + 1))

# Asegurar orden exacto de columnas de PROVEEDOR_TEL
columnas_finales = [
    'ID', 'TIPO_DOC', 'DOCUMENTO', 'TIPO', 'CODIGOPAIS', 'CODIGOCIUDAD', 
    'NUMEROFINAL', 'NUMERO', 'PROCEDENCIA', 'PROVEEDOR', 'OPERADOR_TELEFONIA', 
    'FECHA_ACTUALIZACION', 'CONTACTO', 'OBSERVACION', 'TIPO_CTO_BUSQUEDA'
]
df_final = df_final[columnas_finales]

# ==========================================
# 5. EXPORTAR A CSV
# ==========================================
directorio = os.path.dirname(ruta_archivo)
nombre_salida = os.path.join(directorio, 'Importar_Telefonos_CARTERA_B_castigo.csv')

# Parámetros calcados para PROVEEDOR_TEL
_OPCIONES_CSV = dict(index=False, sep=',', encoding='utf-8-sig', lineterminator='\r\n')

df_final.to_csv(nombre_salida, **_OPCIONES_CSV)
total = len(df_final)
print(f"\nArchivo completo ({total:,} números extraídos):\n   {nombre_salida}")
print("\nRecuerda: No lo abras y guardes en Excel antes de subirlo, ya que Excel podría cambiar el formato de las fechas.")
