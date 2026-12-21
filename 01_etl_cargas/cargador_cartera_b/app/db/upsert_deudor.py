from typing import List
import pandas as pd
from sqlalchemy import text
from app.db.conn import get_write_engine

# Nota: Mantenemos la misma firma pública.
def upsert_deudor(df_deudor: pd.DataFrame, ingresado_por: int = 1) -> pd.DataFrame:
    """
    Upsert masivo por lotes + resolución de IdDeudor vía SELECT IN (set-based).
    Mucho más rápido que execute() por fila.
    """
    df = df_deudor.copy()
    df = df.dropna(subset=["documento"]).reset_index(drop=True)

    if df.empty:
        df["IdDeudor"] = []
        return df

    # Deduplicar por documento para evitar doble trabajo en el mismo batch
    df = df.drop_duplicates(subset=["documento"], keep="last")

    # Preparar filas (tuplas) para multi-VALUES
    rows = list(
        zip(
            df["tipo_doc"].tolist(),
            df["documento"].tolist(),
            df["razon_social"].tolist(),
            df["sexo"].tolist(),
            [ingresado_por] * len(df),
        )
    )

    # Insert/Update por lotes
    BATCH = 300  # 200-500 es buen rango
    insert_tpl = """
    INSERT INTO Deudor (tipo_doc, documento, razon_social, sexo, ingresado_por)
    VALUES {values}
    ON DUPLICATE KEY UPDATE
      tipo_doc = VALUES(tipo_doc),
      razon_social = VALUES(razon_social),
      sexo = VALUES(sexo),
      ingresado_por = VALUES(ingresado_por)
    """
    # NOTA: no usamos LAST_INSERT_ID aquí; luego resolvemos IDs con un SELECT IN

    documentos = df["documento"].tolist()
    with get_write_engine().begin() as cx:
        for i in range(0, len(rows), BATCH):
            chunk = rows[i : i + BATCH]
            # Construir placeholders (%s) por fila
            values_clause = ",".join(["(:t{0}, :d{0}, :r{0}, :s{0}, :i{0})".format(j) for j in range(len(chunk))])
            q = text(insert_tpl.format(values=values_clause))
            params = {}
            for j, (tipo_doc, documento, razon_social, sexo, ing_por) in enumerate(chunk):
                params[f"t{j}"] = tipo_doc
                params[f"d{j}"] = documento
                params[f"r{j}"] = razon_social
                params[f"s{j}"] = sexo
                params[f"i{j}"] = ing_por
            cx.execute(q, params)

        # Resolver IdDeudor de una sola vez (en lotes para el IN)
        id_map = {}
        for i in range(0, len(documentos), BATCH):
            docs = documentos[i : i + BATCH]
            in_params = {f"d{j}": docs[j] for j in range(len(docs))}
            where_in = ",".join([f":d{j}" for j in range(len(docs))])
            sel = text(f"SELECT documento, IdDeudor FROM Deudor WHERE documento IN ({where_in})")
            for doc, idd in cx.execute(sel, in_params).fetchall():
                id_map[str(doc)] = int(idd)

    df["IdDeudor"] = [id_map.get(str(x)) for x in df["documento"].tolist()]
    return df
