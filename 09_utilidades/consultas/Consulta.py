import os
import pandas as pd
from db_config import get_engine
from db_config import get_data_root

# 1. Configurar conexión a la base de datos
engine = get_engine()

# 2. Escribir la consulta exacta que construimos
query = """
SELECT
    d.documento AS Doc_Cartera,
    o.idObligacion,
    o.cosecha,
    o.campana_id,
    o.monto_campania,
    o.fecha_vencimiento,
    o.Operador_id
FROM obligacion o
INNER JOIN deudor d ON o.Deudor_id = d.idDeudor
WHERE d.documento = '80000001';
"""

print("Conectando a la base de datos y ejecutando la consulta...")

# 3. Leer los datos directamente a un DataFrame de Pandas usando el engine
df = pd.read_sql(query, engine)

# 4. Exportar a Excel en la ruta exacta que indicaste
_data_root = get_data_root()
ruta_destino = os.path.join(_data_root, 'reporte_80000001.csv')
df.to_csv(ruta_destino, index=False, encoding="utf-8-sig")

print(f"¡Exportación exitosa! Se guardaron {len(df)} registros en el archivo Excel.")