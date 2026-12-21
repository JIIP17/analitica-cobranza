from typing import Dict, List, Tuple
import pandas as pd
from sqlalchemy import text
from app.db.conn import get_write_engine

def _to_int(x):
    try:
        if x is None or (hasattr(x, "__len__") and len(str(x)) == 0):
            return None
        return int(float(str(x).replace(",", "")))
    except Exception:
        return None

def _to_num(x):
    try:
        if x is None or (hasattr(x, "__len__") and len(str(x)) == 0):
            return None
        return float(str(x).replace(",", ""))
    except Exception:
        return None

def _to_date(x):
    import pandas as pd
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return None
    try:
        d = pd.to_datetime(x, errors="coerce")
        if pd.isna(d):
            return None
        return d.date().isoformat()
    except Exception:
        return None

def _rows_from_df(df_full: pd.DataFrame, campana_id: int, defaults: Dict) -> List[Dict]:
    out: List[Dict] = []
    for _, r in df_full.iterrows():
        deudor_id = r.get("IdDeudor")
        nroop = r.get("NROOPERACION_CRM_SX")
        if pd.isna(deudor_id) or deudor_id is None or not nroop:
            continue
        out.append({
            "Campana_id": int(campana_id),
            "Deudor_id": int(deudor_id),
            "Gestor_id": int(defaults.get("Gestor_id", 0)),
            "Operador_id": int(defaults.get("Operador_id", 216)),
            "nrooperacion": str(nroop),
            "operacion": (r.get("cuenta") if r.get("cuenta") is not None else None),
            "producto": (r.get("grupo_producto") if r.get("grupo_producto") is not None else None),
            "moneda": (r.get("MONEDA_CRM_SX") if r.get("MONEDA_CRM_SX") is not None else None),
            "capital": _to_num(r.get("saldo_capital_actual_mo")),
            # deuda_total va en MONEDA DE ORIGEN, igual que capital y deuda_vencida.
            # No usar `total_deuda_solarizado`: ese ya se guarda en monto_asignado (soles).
            # Faltaba en el INSERT -> era NULL en el 100% de la 44 (TAREA-019/031, Equipo 2026-09-16).
            "deuda_total": _to_num(r.get("total_deuda")),
            "deuda_vencida": _to_num(r.get("DEUDA_VENCIDA_CRM_SX")),
            "dias_mora": _to_int(r.get("dias_mora")),
            "nro_cuota": _to_int(r.get("cuotas_vencidas")),
            "fecha_asignacion": _to_date(r.get("fecha_proceso")),
            "estrategia1": str(r.get("dias_mora")) if r.get("dias_mora") is not None else None,
            "monto_asignado": _to_num(r.get("total_deuda_solarizado")),
            "activo": int(defaults.get("activo", 1)),
            "retirado": int(defaults.get("retirado", 0)),
        })
    return out

def upsert_obligaciones_and_flag_missing(
    df_full: pd.DataFrame,
    campana_id: int,
    *,
    defaults: Dict = {"Gestor_id": 0, "Operador_id": 216, "activo": 1, "retirado": 0},
    consider_eliminado: bool = False,   # ponlo True si tienes columna 'eliminado' y quieres filtrar
) -> Tuple[pd.DataFrame, Dict[str, int], int]:
    """
    Upsert masivo por lotes + resolución de idObligacion con SELECT IN.
    Marcado de retirados mediante LEFT JOIN contra una tabla temporal con TODOS los nrooperacion presentes.
    """
    rows = _rows_from_df(df_full, campana_id, defaults)
    df_out = df_full.copy()

    if not rows:
        # No vino nada en el Excel -> retira todo lo activo de la campaña
        where_extra = " AND o.eliminado=0" if consider_eliminado else ""
        with get_write_engine().begin() as cx:
            q = text(f"UPDATE Obligacion o SET o.activo=0, o.retirado=1 WHERE o.Campana_id=:c AND o.activo=1{where_extra}")
            res = cx.execute(q, {"c": int(campana_id)})
        df_out["idObligacion"] = None
        return df_out, {"oblig_upserted": 0}, int(res.rowcount or 0)

    # Deduplicar por (Campana_id, nrooperacion)
    seen = set()
    uniq_rows = []
    for r in rows:
        k = (r["Campana_id"], r["nrooperacion"])
        if k in seen:
            continue
        seen.add(k)
        uniq_rows.append(r)
    rows = uniq_rows

    BATCH = 300
    insert_tpl = """
    INSERT INTO Obligacion (
      Campana_id, Deudor_id, Gestor_id, Operador_id, nrooperacion,
      operacion, producto, moneda, capital, deuda_total, deuda_vencida, dias_mora, nro_cuota,
      fecha_asignacion, estrategia1, monto_asignado, activo, retirado
    ) VALUES {values}
    ON DUPLICATE KEY UPDATE
      Deudor_id      = VALUES(Deudor_id),
      Gestor_id      = Gestor_id,
      Operador_id    = Operador_id,
      operacion      = VALUES(operacion),
      producto       = VALUES(producto),
      moneda         = VALUES(moneda),
      capital        = VALUES(capital),
      deuda_total    = VALUES(deuda_total),
      deuda_vencida  = VALUES(deuda_vencida),
      dias_mora      = VALUES(dias_mora),
      nro_cuota      = VALUES(nro_cuota),
      fecha_asignacion = fecha_asignacion,  -- no cambiar en update
      estrategia1    = VALUES(estrategia1),
      monto_asignado = VALUES(monto_asignado),
      activo         = VALUES(activo),
      retirado       = VALUES(retirado)
    """

    nroops = [r["nrooperacion"] for r in rows]
    id_map = {}

    with get_write_engine().begin() as cx:
        # 1) UPSERT por lotes (multi-VALUES)
        for i in range(0, len(rows), BATCH):
            chunk = rows[i : i + BATCH]
            values_clause = ",".join([
                "(:C{0}, :D{0}, :G{0}, :O{0}, :N{0}, :op{0}, :pr{0}, :m{0}, :cap{0}, :dt{0}, :deu{0}, :dm{0}, :nc{0}, :fa{0}, :e1{0}, :ma{0}, :act{0}, :ret{0})".format(j)
                for j in range(len(chunk))
            ])
            q = text(insert_tpl.format(values=values_clause))
            params = {}
            for j, r in enumerate(chunk):
                params.update({
                    f"C{j}": r["Campana_id"],
                    f"D{j}": r["Deudor_id"],
                    f"G{j}": r["Gestor_id"],
                    f"O{j}": r["Operador_id"],
                    f"N{j}": r["nrooperacion"],
                    f"op{j}": r["operacion"],
                    f"pr{j}": r["producto"],
                    f"m{j}": r["moneda"],
                    f"cap{j}": r["capital"],
                    f"dt{j}": r["deuda_total"],
                    f"deu{j}": r["deuda_vencida"],
                    f"dm{j}": r["dias_mora"],
                    f"nc{j}": r["nro_cuota"],
                    f"fa{j}": r["fecha_asignacion"],
                    f"e1{j}": r["estrategia1"],
                    f"ma{j}": r["monto_asignado"],
                    f"act{j}": r["activo"],
                    f"ret{j}": r["retirado"],
                })
            cx.execute(q, params)

        # 2) Resolver idObligacion por set (IN) en lotes
        for i in range(0, len(nroops), BATCH):
            chunk = nroops[i : i + BATCH]
            in_params = {f"n{j}": chunk[j] for j in range(len(chunk))}
            wh = ",".join([f":n{j}" for j in range(len(chunk))])
            sel = text(f"""
                SELECT nrooperacion, idObligacion
                FROM Obligacion
                WHERE Campana_id = :c AND nrooperacion IN ({wh})
            """)
            in_params["c"] = int(campana_id)
            for nro, ido in cx.execute(sel, in_params).fetchall():
                id_map[str(nro)] = int(ido)

        # 3) Retirar con tabla temporal y LEFT JOIN (una sola pasada)
        cx.execute(text("CREATE TEMPORARY TABLE IF NOT EXISTS tmp_present (nrooperacion VARCHAR(64) PRIMARY KEY) ENGINE=Memory"))
        try:
            # limpiar por si quedó algo
            cx.execute(text("TRUNCATE TABLE tmp_present"))

            # insertar presentes (en lotes)
            for i in range(0, len(nroops), BATCH):
                chunk = nroops[i : i + BATCH]
                values_clause = ",".join([f"(:n{j})" for j in range(len(chunk))])
                ins = text(f"INSERT INTO tmp_present (nrooperacion) VALUES {values_clause}")
                cx.execute(ins, {f"n{j}": chunk[j] for j in range(len(chunk))})

            where_extra = " AND o.eliminado=0" if consider_eliminado else ""
            upd = text(f"""
                UPDATE Obligacion o
                LEFT JOIN tmp_present p
                  ON p.nrooperacion = o.nrooperacion
                 AND o.Campana_id = :c
                SET o.activo = 0, o.retirado = 1
                WHERE o.Campana_id = :c
                  AND o.activo = 1
                  {where_extra}
                  AND p.nrooperacion IS NULL
            """)
            res = cx.execute(upd, {"c": int(campana_id)})
            retired_count = int(res.rowcount or 0)
        finally:
            # temp table se borra al cerrar conexión, pero limpiamos igual
            try: cx.execute(text("DROP TEMPORARY TABLE IF EXISTS tmp_present"))
            except: pass

    # 4) Unir idObligacion a df_full
    df_out["idObligacion"] = [id_map.get(str(x)) for x in df_out.get("NROOPERACION_CRM_SX", [])]
    cols = [c for c in df_out.columns if c != "idObligacion"] + ["idObligacion"]
    df_out = df_out[cols]

    stats = {"oblig_upserted": len(id_map)}
    return df_out, stats, retired_count

