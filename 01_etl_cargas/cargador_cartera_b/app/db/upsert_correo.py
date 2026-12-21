# app/db/upsert_correo.py

from typing import Tuple
import pandas as pd
from sqlalchemy import text
from app.db.conn import get_write_engine

"""
Supuesto de tabla:
CREATE TABLE Correo (
  idCorreo BIGINT AUTO_INCREMENT PRIMARY KEY,
  Deudor_id BIGINT NOT NULL,
  direccion_correo VARCHAR(255) NOT NULL,
  solicitud_credito INT NOT NULL DEFAULT 1,
  tipo VARCHAR(64) NOT NULL DEFAULT 'ASIGNACION',
  origen VARCHAR(128) NOT NULL DEFAULT 'BANCO CARTERA_B',
  ingresado_por INT NOT NULL DEFAULT 1,
  UNIQUE KEY u_deudor_mail (Deudor_id, direccion_correo)
);
"""

def upsert_correos_batch(df_mail: pd.DataFrame) -> Tuple[int, pd.DataFrame]:
    """
    Recibe DF con columnas: Deudor_id, direccion_correo, tipo, origen, ingresado_por
    Inserta/actualiza por lotes. Devuelve (upsert_count, df_mail_out_con_id).
    """
    if df_mail.empty:
        out = df_mail.copy()
        out["idCorreo"] = None
        return 0, out

    df = df_mail.drop_duplicates(subset=["Deudor_id", "direccion_correo"], keep="last").reset_index(drop=True)

    rows = []
    for _, r in df.iterrows():
        rows.append({
            "Deudor_id": int(r["Deudor_id"]),
            "direccion_correo": str(r["direccion_correo"]),
            "solicitud_credito": int(r.get("solicitud_credito", 1)),
            "tipo": str(r.get("tipo", "ASIGNACION")),
            "origen": str(r.get("origen", "BANCO CARTERA_B")),
            "ingresado_por": int(r.get("ingresado_por", 1)),
        })

    BATCH = 300
    insert_tpl = """
    INSERT INTO Correo (Deudor_id, direccion_correo, solicitud_credito, tipo, origen, ingresado_por)
    VALUES {values}
    ON DUPLICATE KEY UPDATE
      solicitud_credito = VALUES(solicitud_credito),
      tipo = VALUES(tipo),
      origen = VALUES(origen),
      ingresado_por = VALUES(ingresado_por)
    """

    key_pairs = [(r["Deudor_id"], r["direccion_correo"]) for r in rows]
    id_map = {}
    with get_write_engine().begin() as cx:
        for i in range(0, len(rows), BATCH):
            chunk = rows[i:i+BATCH]
            values_clause = ",".join([
                "(:D{0}, :E{0}, :S{0}, :T{0}, :O{0}, :I{0})".format(j) for j in range(len(chunk))
            ])
            q = text(insert_tpl.format(values=values_clause))
            params = {}
            for j, r in enumerate(chunk):
                params.update({
                    f"D{j}": r["Deudor_id"], f"E{j}": r["direccion_correo"], f"S{j}": r["solicitud_credito"],
                    f"T{j}": r["tipo"], f"O{j}": r["origen"], f"I{j}": r["ingresado_por"],
                })
            cx.execute(q, params)

        # resolver ids
        for i in range(0, len(key_pairs), BATCH):
            chunk = key_pairs[i:i+BATCH]
            where = " OR ".join([f"(Deudor_id=:d{j} AND direccion_correo=:e{j})" for j in range(len(chunk))])
            sel = text(f"SELECT idCorreo, Deudor_id, direccion_correo FROM Correo WHERE {where}")
            in_params = {}
            for j, (did, mail) in enumerate(chunk):
                in_params[f"d{j}"] = int(did)
                in_params[f"e{j}"] = str(mail)
            for idc, did, mail in cx.execute(sel, in_params).fetchall():
                id_map[(int(did), str(mail))] = int(idc)

    out = df.copy()
    out["idCorreo"] = [id_map.get((int(r["Deudor_id"]), str(r["direccion_correo"]))) for _, r in out.iterrows()]
    return len(id_map), out
