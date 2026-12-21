# app/processors/ivr_proveedor_ivr1.py

import os
import pandas as pd
from sqlalchemy import text
from app.db.conn import get_read_engine

def run_ivr_proveedor_ivr1(campana_id: int, out_dir: str = "/out") -> str:
    """
    Ejecuta query IVR_PROVEEDOR_IVR1 para la campaña dada y exporta un CSV
    con columnas: Numero, Codigo, Cliente, Campo1
      Numero  = celular a marcar (primera columna, obligatoria)
      Codigo  = idTelefono
      Cliente = documento del deudor
      Campo1  = campana_id
    Devuelve la ruta del CSV generado.
    """
    sql = text("""
    SELECT DISTINCT(t.idTelefono) as idtelefono,
           t.Deudor_id,
           d.documento,
           t.numero,
           o.campana_id
    FROM telefono t
    INNER JOIN obligacion o ON o.Deudor_id = t.Deudor_id
    INNER JOIN deudor d ON d.idDeudor = t.Deudor_id
    WHERE t.eliminado=0
      AND t.activo=1
      AND o.campana_id = :campana
      AND o.retirado = 0
      AND o.activo = 1
      AND o.dias_mora >= 1
      AND t.tipo = 'CELULAR'
      AND t.Deudor_id NOT IN (
          SELECT Deudor_id
          FROM pago
          WHERE campana_id = :campana
            AND fecha_pago >= DATE_SUB(CURDATE(), INTERVAL 7 DAY)
          UNION
          SELECT Deudor_id
          FROM gestion
          WHERE Cartera_id = 44
            AND Resultado_id IN (1,2,3,4,5)
            AND fecha_gestion >= CURDATE()
          UNION
          SELECT Deudor_id from pago_por_aplicar where fecha_envio>= DATE_SUB(CURDATE(), INTERVAL 7 DAY)
      )
    """)

    with get_read_engine().begin() as cx:
        rows = cx.execute(sql, {"campana": int(campana_id)}).fetchall()

    # Formato que espera la plataforma IVR (mismo criterio que dashboard_masivo):
    # la PRIMERA columna debe ser el numero, y es la unica obligatoria.
    COLS = ["Numero", "Codigo", "Cliente", "Campo1"]

    if not rows:
        df = pd.DataFrame(columns=COLS)
    else:
        df = pd.DataFrame(rows, columns=["idtelefono","deudor_id","documento","numero","campana_id"])

        # Todo va como texto: el CSV no debe perder ceros a la izquierda
        # (documentos con cero inicial, y fijos de provincia 0+cod_prov+num).
        df["Numero"]  = df["numero"].astype(str).str.strip()
        df["Codigo"]  = df["idtelefono"].astype(str).str.strip()
        df["Cliente"] = df["documento"].astype(str).str.strip()
        df["Campo1"]  = df["campana_id"].astype(str).str.strip()

        df = df[COLS]

    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f"ivr_proveedor_ivr1_{campana_id}.csv")
    # utf-8-sig = UTF-8 con BOM, para que Excel y la plataforma lean bien las
    # tildes. Mismo encoding que usa el dashboard.
    df.to_csv(out_path, index=False, encoding="utf-8-sig")
    return out_path
