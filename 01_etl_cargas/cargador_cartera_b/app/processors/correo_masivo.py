import os
import pandas as pd
from sqlalchemy import text
from app.db.conn import get_read_engine
from app.processors.dataset_deudas import build_dataset_deudas_df


def run_correo_masivo(campana_id: int, out_dir: str) -> str:
    """
    Genera Excel de correos masivos para una campaña, cruzando
    la consulta SQL de correo con el DataSetDeudas.
    """

    # 1) Obtener dataset de deudas en memoria (DataFrame)
    df_deudas = build_dataset_deudas_df(campana_id)

    # 2) Consultar correos activos
    sql = text("""
    SELECT DISTINCT(correo.idCorreo) as IDCORREO,
           correo.deudor_id as DEUDOR_ID,
           deudor.documento as DOCUMENTO,
           correo.direccion_correo as CORREO,
           correo.solicitud_credito as SOLICITUD_CREDITO
    FROM correo
    INNER JOIN obligacion ON obligacion.Deudor_id = correo.Deudor_id
    INNER JOIN deudor ON deudor.idDeudor = correo.Deudor_id
    WHERE correo.eliminado=0
      AND correo.activo=1
      AND obligacion.campana_id=:camp
      AND obligacion.eliminado=0
      AND obligacion.retirado=0
      AND obligacion.activo=1
    """)
    with get_read_engine().begin() as cx:
        df_correo = pd.read_sql(sql, cx, params={"camp": int(campana_id)})

    if df_correo.empty:
        raise RuntimeError(f"No se encontraron correos activos para Campana_id={campana_id}")

    # 3) Normalizar DOCUMENTO como string para el join
    df_correo["DOCUMENTO"] = df_correo["DOCUMENTO"].astype(str).str.strip()
    df_deudas["DOCUMENTO"] = df_deudas["DOCUMENTO"].astype(str).str.strip()

    # 4) Hacer merge por DOCUMENTO
    df_final = df_correo.merge(
        df_deudas[
            ["DOCUMENTO", "NOMBRE_DEUDOR", "GENERO", "FECHA_ASIGNACION","PRODUCTO_HT",
             "DIAS_MORA", "DEUDA_VENCIDA_SOLES", "DEUDA_VENCIDA_DOLARES", "TIPO"]
        ],
        on="DOCUMENTO",
        how="inner"  # solo los que están en ambos lados
    )

    if df_final.empty:
        raise RuntimeError(f"Ningún DOCUMENTO de correo coincide con DatasetDeudas (Campana_id={campana_id})")

    # 5) Exportar Excel
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f"correo_masivo_{campana_id}.xlsx")
    df_final.to_excel(out_path, index=False)

    return out_path
