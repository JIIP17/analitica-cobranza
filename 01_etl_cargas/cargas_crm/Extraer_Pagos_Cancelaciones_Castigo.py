import pandas as pd
from db_config import get_engine, get_data_root
import os

FECHA_INICIO = "2026-07-22"
FECHA_FIN = "2026-09-06"
CARTERA_ID = 50

def get_reporte_pagos(cartera_id, fecha_inicio, fecha_fin):
    engine = get_engine()
    
    # 1. Obtenemos DNIs con tipificaciones 1111 o 1112 en el rango
    query_dnis = f"""
    SELECT DISTINCT d.documento
    FROM gestion g
    INNER JOIN campana c ON c.idCampana = g.Campana_id
    INNER JOIN deudor d ON d.idDeudor = g.Deudor_id
    INNER JOIN resultado r ON r.idResultado = g.Resultado_id
    WHERE g.eliminado = 0
      AND c.Cartera_id = {cartera_id}
      AND g.fecha_gestion >= '{fecha_inicio} 00:00:00'
      AND g.fecha_gestion <= '{fecha_fin} 23:59:59'
      AND r.codigo IN (1111, 1112)
    """
    df_dnis = pd.read_sql(query_dnis, engine)
    
    if df_dnis.empty:
        return pd.DataFrame()
        
    dnis_list = tuple(df_dnis['documento'].astype(str).tolist())
    docs_sql = f"({', '.join(repr(str(d)) for d in dnis_list)})"
    
    # 2. Obtenemos los pagos de esos DNIs. 
    # Extraemos todos los pagos que hayan hecho en ese mismo periodo.
    query_pagos = f"""
    SELECT
        d.documento AS DNI,
        p.fecha_pago AS FECHA,
        CASE 
            WHEN p.moneda = 'D' THEN ROUND(p.monto * p.tipo_cambio, 2)
            ELSE p.monto
        END AS PAGO
    FROM pago p
    INNER JOIN campana ca ON ca.idCampana = p.Campana_id
    INNER JOIN deudor d ON p.Deudor_id = d.idDeudor
    WHERE ca.Cartera_id = {cartera_id}
      AND d.documento IN {docs_sql}
      AND p.fecha_pago >= '{fecha_inicio}'
      AND p.fecha_pago <= '{fecha_fin}'
      AND p.eliminado = 0
    ORDER BY p.fecha_pago ASC
    """
    df_pagos = pd.read_sql(query_pagos, engine)
    return df_pagos

if __name__ == "__main__":
    print(f"Generando reporte de Pagos y Cancelaciones para Cartera {CARTERA_ID}...")
    df = get_reporte_pagos(CARTERA_ID, FECHA_INICIO, FECHA_FIN)
    
    if not df.empty:
        ruta_salida = os.path.join(get_data_root(), "Negociaciones", "Reporte_Pagos_1111_1112.csv")
        df.to_csv(ruta_salida, index=False, encoding="utf-8-sig")
        print(f"Reporte generado exitosamente con {len(df)} registros.")
        print(f"Ruta: {ruta_salida}")
    else:
        print("No se encontraron pagos para los clientes con tipificaciones 1111 y 1112 en el rango especificado.")
