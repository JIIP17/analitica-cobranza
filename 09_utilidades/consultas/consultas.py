import pandas as pd
from db_config import get_engine

# Conexión
engine = get_engine()

# Consulta
query = """
SELECT 
    COLUMN_NAME AS Field,
    COLUMN_TYPE AS Type,
    IS_NULLABLE AS `Null`
FROM INFORMATION_SCHEMA.COLUMNS
WHERE TABLE_NAME = 'persona';
"""

# Leer resultados
df = pd.read_sql(query, engine)

# Mostrar en terminal
print(df)

# Exportar
#df.to_csv("deudor_columnas.csv", index=False, encoding="utf-8-sig")

print("Archivo exportado correctamente.")