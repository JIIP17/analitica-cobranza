import os
import pandas as pd
from sqlalchemy import text
from app.db.conn import get_read_engine

def build_dataset_deudas_df(campana_id: int) -> pd.DataFrame:
    """
    Construye y retorna el DataFrame de deudas por deudor
    para una campaña. No exporta a Excel.
    """
    sql = text("""
        SELECT 
            obligacion.idObligacion,
            obligacion.Deudor_id,
            deudor.documento,
            deudor.razon_social AS nombre_deudor,
            deudor.sexo AS genero,
            obligacion.nrooperacion,
            obligacion.operacion,
            obligacion.producto,
            obligacion.dias_mora,
            obligacion.moneda,
            obligacion.deuda_vencida,
            obligacion.fecha_asignacion
        FROM obligacion
        INNER JOIN deudor ON deudor.idDeudor = obligacion.Deudor_id
        WHERE obligacion.Campana_id = :c
          AND obligacion.eliminado=0
          AND obligacion.retirado = 0
          AND obligacion.activo = 1
    """)

    with get_read_engine().begin() as cx:
        df = pd.read_sql(sql, cx, params={"c": campana_id})

    if df.empty:
        raise ValueError(f"No se encontraron obligaciones activas para Campana_id={campana_id}")

    # Helpers
    def join_productos(x):
        unique_vals = list(dict.fromkeys(x.dropna().astype(str)))
        if not unique_vals:
            return None
        if len(unique_vals) == 1:
            return unique_vals[0]
        return ", ".join(unique_vals[:-1]) + " y " + unique_vals[-1]

    def deuda_soles(x):
        return x.loc[x["moneda"] == "S", "deuda_vencida"].sum()

    def deuda_dolares(x):
        return x.loc[x["moneda"] == "D", "deuda_vencida"].sum()

    def tipo_deuda(x):
        tiene_s = any(x["moneda"] == "S")
        tiene_d = any(x["moneda"] == "D")
        if tiene_s and tiene_d:
            return "Ambos"
        elif tiene_s:
            return "Soles"
        elif tiene_d:
            return "Dolares"
        return None

    # Agrupación
    df_final = (
        df.groupby(["documento", "nombre_deudor", "genero"], as_index=False)
        .apply(lambda g: pd.Series({
            "FECHA_ASIGNACION": g["fecha_asignacion"].max(),
            "PRODUCTO_HT": join_productos(g["producto"]),
            "DIAS_MORA": g["dias_mora"].max(),
            "DEUDA_VENCIDA_SOLES": deuda_soles(g),
            "DEUDA_VENCIDA_DOLARES": deuda_dolares(g),
            "TIPO": tipo_deuda(g),
        }))
        .reset_index(drop=True)
    )

    # Reordenar
    df_final = df_final[
        ["documento", "nombre_deudor", "genero", "FECHA_ASIGNACION",
         "PRODUCTO_HT", "DIAS_MORA",
         "DEUDA_VENCIDA_SOLES", "DEUDA_VENCIDA_DOLARES", "TIPO"]
    ].rename(columns={
        "documento": "DOCUMENTO",
        "nombre_deudor": "NOMBRE_DEUDOR",
        "genero": "GENERO"
    })

    return df_final


def build_dataset_deudas(campana_id: int, out_dir: str) -> str:
    """
    Genera y exporta el dataset de deudas por deudor para una campaña.
    Retorna la ruta del archivo Excel.
    """
    df_final = build_dataset_deudas_df(campana_id)

    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f"dataset_deudas_{campana_id}.xlsx")
    df_final.to_excel(out_path, index=False)

    return out_path
