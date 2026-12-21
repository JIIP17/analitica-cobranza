import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from db_config import get_engine
import time
import sys
import os

# ─────────────────────────────────────────────
# RECEPCIÓN DE ARGUMENTOS DESDE EL MAESTRO
# ─────────────────────────────────────────────
try:
    ruta_destino = sys.argv[1]
    carteras_str = sys.argv[2] # Recibe "57,50"
    # Convierte el string en una tupla de enteros: (57, 50)
    CARTERAS = tuple(map(int, carteras_str.split(',')))
except IndexError:
    print("❌ Error: Faltan argumentos. Ejecuta este script desde Cartera_A_master_strategy.py.")
    sys.exit(1)

# --- Seguro anti-errores para SQL ---
filtro_carteras = f"({', '.join(map(str, CARTERAS))})"
fecha_inicio_mes = datetime.today().replace(day=1).strftime('%Y-%m-%d')

# ─────────────────────────────────────────────
#### FUNCION QUE TRAE LOS PAGOS DEL MES
def cartera_a_pagos(filtro_sql):
    engine = get_engine()
    query = f'''
SELECT
    p.fecha_pago,
    d.documento AS documento,
    p.monto,
    p.moneda,
    p.tipo_cambio,
    CASE 
        WHEN p.moneda = 'D' THEN ROUND(p.monto * p.tipo_cambio)
        ELSE p.monto
    END AS total_monto,
    ca.idCampana,
    c.nombre AS Cartera
FROM pago AS p
INNER JOIN campana AS ca
    ON ca.idCampana = p.Campana_id
INNER JOIN cartera AS c
    ON c.idCartera = ca.Cartera_id
INNER JOIN deudor AS d
    ON p.Deudor_id = d.idDeudor
WHERE c.idCartera IN {filtro_sql}
  AND p.fecha_pago >= '{fecha_inicio_mes}'
  AND p.eliminado = 0
ORDER BY p.fecha_pago ASC;
    '''
    df = pd.read_sql(query, engine) 
    return df

# Ejecutamos la función pasándole el filtro dinámico
df = cartera_a_pagos(filtro_carteras)

# Recibir la ruta desde el argumento
try:
    ruta_destino = sys.argv[1]
except IndexError:
    print("❌ Error: No se proporcionó la ruta de destino.")
    sys.exit(1)

# Nombre del archivo
nombre_salida = "Pagos.csv"

# Construir la ruta completa
ruta_completa = os.path.join(ruta_destino, nombre_salida)

# Guardar el archivo en la carpeta dinámica
df.to_csv(ruta_completa, index=False, encoding="utf-8-sig")

print(f"✅ Archivo generado en: {ruta_completa}")
print(f"Archivo exportado exitosamente como: {nombre_salida}")