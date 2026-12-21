# app/db/upsert_telefono.py

from typing import Dict, List, Tuple
import pandas as pd
from sqlalchemy import text
from app.db.conn import get_write_engine

"""
Supuesto de tabla:
CREATE TABLE Telefono (
  idTelefono BIGINT AUTO_INCREMENT PRIMARY KEY,
  Deudor_id BIGINT NOT NULL,
  CodigoPais INT NOT NULL DEFAULT 51,
  numero VARCHAR(32) NOT NULL,
  NumeroFinal VARCHAR(32),
  Tipo VARCHAR(32) NOT NULL DEFAULT 'CELULAR',
  TipoCtoBusqueda INT NOT NULL DEFAULT 1,
  Solicitud_credito INT NOT NULL DEFAULT 1,
  Procedencia INT NOT NULL DEFAULT 1,
  ProveedorOrigen_id INT NOT NULL DEFAULT 28,
  observacion VARCHAR(255),
  ingresado_por INT NOT NULL DEFAULT 1,
  UNIQUE KEY u_deudor_num (Deudor_id, numero)
);
"""

def upsert_telefonos_batch(df_tel: pd.DataFrame) -> Tuple[int, pd.DataFrame]:
    """
    Recibe DF con columnas: Deudor_id, numero, observacion (opcional).
    Inserta/actualiza por lotes. Devuelve (upsert_count, df_tel_out_con_id).
    """
    if df_tel.empty:
        out = df_tel.copy()
        out["idTelefono"] = None
        return 0, out

    # deduplicar por clave
    df = df_tel.drop_duplicates(subset=["Deudor_id", "numero"], keep="last").reset_index(drop=True)

    rows = []
    for _, r in df.iterrows():
        rows.append({
            "Deudor_id": int(r["Deudor_id"]),
            "CodigoPais": 51,
            "numero": str(r["numero"]),
            "NumeroFinal": str(r["numero"]),
            "Tipo": "CELULAR",
            "TipoCtoBusqueda": 1,
            "Solicitud_credito": 1,
            "Procedencia": 1,
            "ProveedorOrigen_id": 28,
            "observacion": (r.get("observacion") if r.get("observacion") is not None else None),
            "ingresado_por": 1,
        })

    BATCH = 300
    insert_tpl = """
    INSERT INTO Telefono (
      Deudor_id, CodigoPais, numero, NumeroFinal, Tipo,
      TipoCtoBusqueda, Solicitud_credito, Procedencia, ProveedorOrigen_id,
      observacion, ingresado_por
    ) VALUES {values}
    ON DUPLICATE KEY UPDATE
      CodigoPais = VALUES(CodigoPais),
      NumeroFinal = VALUES(NumeroFinal),
      Tipo = VALUES(Tipo),
      TipoCtoBusqueda = VALUES(TipoCtoBusqueda),
      Solicitud_credito = VALUES(Solicitud_credito),
      Procedencia = VALUES(Procedencia),
      ProveedorOrigen_id = VALUES(ProveedorOrigen_id),
      observacion = VALUES(observacion),
      ingresado_por = VALUES(ingresado_por)
    """

    key_pairs = [(r["Deudor_id"], r["numero"]) for r in rows]
    id_map = {}
    with get_write_engine().begin() as cx:
        # upsert por lotes
        for i in range(0, len(rows), BATCH):
            chunk = rows[i:i+BATCH]
            values_clause = ",".join([
                "(:D{0}, :CP{0}, :N{0}, :NF{0}, :T{0}, :TB{0}, :SC{0}, :PR{0}, :PO{0}, :OBS{0}, :ING{0})".format(j)
                for j in range(len(chunk))
            ])
            q = text(insert_tpl.format(values=values_clause))
            params = {}
            for j, r in enumerate(chunk):
                params.update({
                    f"D{j}": r["Deudor_id"], f"CP{j}": r["CodigoPais"], f"N{j}": r["numero"],
                    f"NF{j}": r["NumeroFinal"], f"T{j}": r["Tipo"], f"TB{j}": r["TipoCtoBusqueda"],
                    f"SC{j}": r["Solicitud_credito"], f"PR{j}": r["Procedencia"], f"PO{j}": r["ProveedorOrigen_id"],
                    f"OBS{j}": r["observacion"], f"ING{j}": r["ingresado_por"],
                })
            cx.execute(q, params)

        # resolver ids en bloques
        for i in range(0, len(key_pairs), BATCH):
            chunk = key_pairs[i:i+BATCH]
            in_params = {f"d{j}": chunk[j][0] for j in range(len(chunk))}
            in_params.update({f"n{j}": chunk[j][1] for j in range(len(chunk))})
            where = " OR ".join([f"(Deudor_id=:d{j} AND numero=:n{j})" for j in range(len(chunk))])
            sel = text(f"SELECT idTelefono, Deudor_id, numero FROM Telefono WHERE {where}")
            for idt, did, num in cx.execute(sel, in_params).fetchall():
                id_map[(int(did), str(num))] = int(idt)

    out = df.copy()
    out["idTelefono"] = [id_map.get((int(r["Deudor_id"]), str(r["numero"]))) for _, r in out.iterrows()]
    return len(id_map), out
