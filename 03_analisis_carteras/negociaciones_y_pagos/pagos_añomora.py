import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from db_config import get_engine
import time
import sys
import os
from db_config import get_data_root

# === CONFIGURACIÓN GLOBAL ===
# Carteras activas en Crm_Sistema (según BD):
#    1:  "Cartera_H"
#   19:  "Cartera_C Masiva"
#   31:  "Cartera_G"
#   39:  "Cartera_O"
#   44:  "CARTERA_B - Activa"
#   50:  "CARTERA_B - Castigo"
#   57:  "Cartera_A"
# Define aquí los IDs separados por coma (sin espacios). EJP: "50,57"
CARTERAS_GLOBALES = "1"
RUTA_DESTINO_GLOBALES = os.path.join(get_data_root(), "CARTERA_H")
# Periodo del reporte = el mes en que todavia se gestionaba la cartera.
# La antiguedad de mora se calcula hasta FECHA_FIN, NO hasta hoy: la cartera
# ya no se gestiona, asi que el numero debe quedar congelado en ese mes.
FECHA_INICIO = "2026-05-01"
FECHA_FIN = "2026-05-31"

# Mapa de nombres para el nombre de carpeta
_NOMBRES_CARTERAS = {
    1:  "Cartera_H",
    19: "Cartera_C Masiva",
    31: "Cartera_G",
    39: "Cartera_O",
    44: "CARTERA_B-Activa",
    50: "CARTERA_B-Castigo",
    57: "Cartera_A",
}


def parse_carteras_input(carteras_str: str):
    carteras_str = carteras_str.replace(' ', '')
    try:
        return tuple(map(int, carteras_str.split(',')))
    except ValueError:
        raise ValueError("Formato inválido. Debe usar IDs separados por coma, sin espacios. Ejemplo: 50,57")


def normalize_path(path: str):
    path = path.strip().strip('"').strip("'")
    if not path:
        return os.getcwd()
    path = os.path.expanduser(path)
    return os.path.abspath(path)


if len(sys.argv) >= 3:
    ruta_destino = normalize_path(sys.argv[1])
    carteras_str = sys.argv[2]
    CARTERAS = parse_carteras_input(carteras_str)
else:
    ruta_destino = normalize_path(RUTA_DESTINO_GLOBALES)
    CARTERAS = parse_carteras_input(CARTERAS_GLOBALES)

fecha_inicio = FECHA_INICIO
fecha_fin = FECHA_FIN

# --- Seguro anti-errores para SQL ---
filtro_carteras = f"({', '.join(map(str, CARTERAS))})"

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
    c.nombre AS Cartera,
    o.fecha_vencimiento
FROM pago AS p
INNER JOIN campana AS ca
    ON ca.idCampana = p.Campana_id
INNER JOIN cartera AS c
    ON c.idCartera = ca.Cartera_id
INNER JOIN deudor AS d
    ON p.Deudor_id = d.idDeudor
INNER JOIN obligacion as o
    ON p.Obligacion_id = o.idObligacion
WHERE c.idCartera IN {filtro_sql}
  AND p.fecha_pago BETWEEN '{fecha_inicio}' AND '{fecha_fin}'
  AND p.eliminado = 0
ORDER BY p.fecha_pago ASC;
    '''
    df = pd.read_sql(query, engine)
    return df

# Ejecutamos la función pasándole el filtro dinámico
df = cartera_a_pagos(filtro_carteras)

df['fecha_vencimiento'] = pd.to_datetime(df['fecha_vencimiento'])
# Fecha de corte = fin del periodo gestionado (NO 'today'). Con 'today' el mismo
# pago daba mas años de mora cada vez que se volvia a correr el reporte.
fecha_corte = pd.to_datetime(fecha_fin)
dias_mora = (fecha_corte - df['fecha_vencimiento']).dt.days

df['Años de Morosidada'] = (dias_mora // 365).astype(int)
df['Año mora por decimas'] = (dias_mora / 365).round(2)

# Nombre del archivo.
# NO usar "Pagos.csv": ese nombre es de pagos.py (pipeline) y con otro esquema.
# Si coinciden, este script pisa la salida del pipeline sin avisar.
nombre_salida = "Pagos_AnioMora.csv"

# Construir la ruta completa
ruta_completa = os.path.join(ruta_destino, nombre_salida)

# Crear directorio si no existe
os.makedirs(os.path.dirname(ruta_completa), exist_ok=True)

# Guardar el archivo en la carpeta dinámica
df.to_csv(ruta_completa, index=False, encoding="utf-8-sig")

print(f"✅ Archivo generado en: {ruta_completa}")
print(f"Archivo exportado exitosamente como: {nombre_salida}")