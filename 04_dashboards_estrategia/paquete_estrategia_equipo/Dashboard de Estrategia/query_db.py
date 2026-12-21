import sys
from pathlib import Path
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from db_config import get_engine

engine = get_engine()

query = """
SELECT ca.Cartera_id, o.desc_campania, COUNT(*) as count
FROM obligacion o
JOIN campana ca ON o.campana_id = ca.idCampana
WHERE ca.Cartera_id IN (1, 19, 50)
  AND o.activo = 1
  AND o.eliminado = 0
GROUP BY ca.Cartera_id, o.desc_campania
"""

df = pd.read_sql(query, engine)
print(df)
