# -*- coding: utf-8 -*-
"""
Extracción de la noche. Dos fuentes con la misma salida:
- «bd»: bd_crm, solo SELECT (lo normal en producción).
- «csv»: los CSV de Agente_Ejecutor en `Proyecto_Cartera_A\\datos_Agente_Ejecutor` (prueba en seco sin base).
`clave_op` es la clave de la operación: el número de operación en «bd» y el `op_key` en «csv». Nunca sale a un archivo.
"""
import os

import pandas as pd

from . import config as C
from .bd import leer_sql

FECHA = "%Y-%m-%d %H:%i:%s"


# ───────────────────────────────────────────── campaña de la noche
def campanas_candidatas(campanas, corte):
    """Campañas de la 57 vigentes en la fecha del corte (no eliminadas): el filtro con que se elige la campaña de la noche."""
    c = campanas[(campanas.Cartera_id.astype(str) == str(C.CARTERA)) & (campanas.eliminado.astype(str) == "0")].copy()
    c["ini"] = pd.to_datetime(c.fecha_inicio)
    c["fin"] = pd.to_datetime(c.fecha_fin) + pd.Timedelta(hours=23, minutes=59, seconds=59)
    return c[(c.ini <= corte) & (c.fin >= corte)]


def campana_de_la_noche(campanas, corte):
    """Campaña de la 57 vigente en la fecha del corte (no eliminada; si hay varias, la activa y la más reciente)."""
    c = campanas_candidatas(campanas, corte)
    if c.empty:
        return None
    c = c.sort_values(["activo", "ini", "idCampana"], ascending=[False, False, False])
    fila = c.iloc[0]
    return str(fila.idCampana), pd.Timestamp(fila.fecha_inicio)


# ───────────────────────────────────────────── fuente: base de datos
def desde_bd(motor, corte):
    p = {"corte": corte.strftime("%Y-%m-%d %H:%M:%S")}
    campanas = leer_sql(motor, """
        SELECT c.idCampana, c.Cartera_id, DATE_FORMAT(c.fecha_inicio, '%Y-%m-%d') AS fecha_inicio,
               DATE_FORMAT(c.fecha_fin, '%Y-%m-%d') AS fecha_fin, c.activo, c.eliminado
        FROM campana c
        WHERE """ + C.FILTRO_LINAJE)
    camp = campana_de_la_noche(campanas, corte)
    if camp is None:
        return None
    p["camp"] = camp[0]
    sub_deudores = "(SELECT o2.Deudor_id FROM obligacion o2 WHERE o2.Campana_id = :camp AND o2.eliminado = 0)"
    f = {"campanas": campanas, "campana": camp}
    f["oblig"] = leer_sql(motor, f"""
        SELECT o.idObligacion, o.Deudor_id AS deudor_id, o.Campana_id AS campana_id, o.nrooperacion AS clave_op,
               o.cosecha, o.moneda, o.capital AS Capital, o.Tipo_InicioGestion,
               DATE_FORMAT(o.fecha_registro, '{FECHA}') AS fecha_registro, o.retirado,
               CASE WHEN o.retirado = 1 THEN DATE_FORMAT(o.fecha_modificacion, '{FECHA}') END AS fecha_retiro
        FROM obligacion o
        WHERE o.Campana_id = :camp AND o.eliminado = 0""", p)
    f["carga"] = leer_sql(motor, f"""
        SELECT t.nrooperacion AS clave_op, t.moneda, t.capital, t.deuda_total, t.deuda_vencida, t.monto_campania,
               t.monto_camp_min, t.dias_mora, t.desc_campania, DATE_FORMAT(t.fecha_registro, '{FECHA}') AS fecha_registro
        FROM obligaciontemporal t
        WHERE t.Campana_id = :camp""", p)
    f["ops_hist"] = leer_sql(motor, f"""
        SELECT o.nrooperacion AS clave_op, o.Campana_id AS campana_id, c.Cartera_id, o.moneda,
               DATE_FORMAT(c.fecha_inicio, '%Y-%m-%d') AS fecha_inicio
        FROM obligacion o JOIN campana c ON c.idCampana = o.Campana_id
        WHERE {C.FILTRO_LINAJE} AND c.eliminado = 0 AND o.eliminado = 0
          AND o.nrooperacion IN (SELECT o3.nrooperacion FROM obligacion o3 WHERE o3.Campana_id = :camp AND o3.eliminado = 0)""", p)
    f["carga_monedas"] = leer_sql(motor, f"""
        SELECT t.nrooperacion AS clave_op, t.Campana_id AS campana_id, t.moneda
        FROM obligaciontemporal t JOIN campana c ON c.idCampana = t.Campana_id
        WHERE c.Cartera_id = {C.CARTERA} AND c.eliminado = 0
          AND t.nrooperacion IN (SELECT o4.nrooperacion FROM obligacion o4 WHERE o4.Campana_id = :camp AND o4.eliminado = 0)""", p)
    f["gest"] = leer_sql(motor, f"""
        SELECT g.idGestion, g.Deudor_id AS deudor_id, DATE_FORMAT(g.fecha_gestion, '%Y-%m-%d') AS fecha_gestion,
               TIME_FORMAT(g.hora_inicio, '%H:%i:%s') AS hora_gestion, DATE_FORMAT(g.fecha_registro, '{FECHA}') AS fecha_registro,
               r.codigo
        FROM gestion g
        JOIN campana c ON c.idCampana = g.Campana_id
        LEFT JOIN resultado r ON r.idResultado = g.Resultado_id
        WHERE {C.FILTRO_LINAJE} AND c.eliminado = 0 AND g.eliminado = 0
          AND g.fecha_registro <= :corte AND g.Deudor_id IN {sub_deudores}""", p)
    f["pagos"] = leer_sql(motor, f"""
        SELECT pa.idPago, pa.Deudor_id AS deudor_id, pa.nrooperacion AS clave_op, pa.Campana_id AS campana_id,
               DATE_FORMAT(pa.fecha_pago, '%Y-%m-%d') AS fecha_pago,
               CONCAT(DATE_FORMAT(pa.fecha_pago, '%Y-%m-%d'), ' ', COALESCE(TIME_FORMAT(pa.hora_pago, '%H:%i:%s'), '00:00:00')) AS fecha_pago_con_hora,
               DATE_FORMAT(pa.fecha_registro, '{FECHA}') AS fecha_registro,
               ROUND(CASE WHEN pa.moneda IN ('DO', 'D', '$') THEN pa.monto * {C.TC} ELSE pa.monto END, 2) AS monto_soles_tc35
        FROM pago pa JOIN campana c ON c.idCampana = pa.Campana_id
        WHERE {C.FILTRO_LINAJE} AND c.eliminado = 0 AND pa.eliminado = 0
          AND pa.fecha_registro <= :corte AND pa.Deudor_id IN {sub_deudores}""", p)
    f["comp"] = leer_sql(motor, f"""
        SELECT com.idCompromiso, com.Deudor_id AS deudor_id, DATE_FORMAT(com.fecha_registro, '{FECHA}') AS fecha_registro
        FROM compromiso com JOIN campana c ON c.idCampana = com.Campana_id
        WHERE {C.FILTRO_LINAJE} AND c.eliminado = 0 AND com.eliminado = 0
          AND com.fecha_registro <= :corte AND com.Deudor_id IN {sub_deudores}""", p)
    f["neg"] = leer_sql(motor, f"""
        SELECT neg.idNegociacion, neg.Deudor_id AS deudor_id, DATE_FORMAT(neg.fecha_registro, '{FECHA}') AS fecha_registro
        FROM negociacion neg JOIN campana c ON c.idCampana = neg.Campana_id
        WHERE {C.FILTRO_LINAJE} AND c.eliminado = 0 AND neg.eliminado = 0
          AND neg.fecha_registro <= :corte AND neg.Deudor_id IN {sub_deudores}""", p)
    return f


# ───────────────────────────────────────────── fuente: CSV de Agente_Ejecutor (prueba en seco)
def desde_csv(carpeta, corte):
    leer = lambda *r, **kw: pd.read_csv(os.path.join(carpeta, *r), dtype=str, encoding="utf-8-sig", **kw)
    campanas = leer("campanas.csv")
    camp = campana_de_la_noche(campanas, corte)
    if camp is None:
        return None
    cid = camp[0]
    pu = leer("ronda2", "puente_operacion.csv", usecols=["op_key", "nrooperacion", "campana_id", "moneda"])
    nro2key = pu.drop_duplicates("nrooperacion").set_index("nrooperacion").op_key
    B = leer("obligaciones_campana.csv", usecols=["idObligacion", "deudor_id", "campana_id", "nrooperacion", "cosecha", "moneda",
                                                 "Capital", "fecha_registro", "retirado", "fecha_retiro"])
    ob = B[B.campana_id == cid].copy()
    ob["clave_op"] = ob.nrooperacion.map(nro2key)
    ob = ob.drop(columns=["nrooperacion"])
    deudores = set(ob.deudor_id)
    carga = leer("ronda4", "obligaciontemporal_57.csv").rename(columns={"Campana_id": "campana_id", "op_key": "clave_op"})
    carga = carga[carga.campana_id == cid][["clave_op", "moneda", "capital", "deuda_total", "deuda_vencida", "monto_campania",
                                            "monto_camp_min", "dias_mora", "desc_campania", "fecha_registro"]]
    ops_hist = pu[pu.op_key.isin(set(ob.clave_op))].merge(
        campanas.rename(columns={"idCampana": "campana_id"})[["campana_id", "Cartera_id", "fecha_inicio"]], on="campana_id", how="left")
    ops_hist = ops_hist.rename(columns={"op_key": "clave_op"})[["clave_op", "campana_id", "Cartera_id", "moneda", "fecha_inicio"]]
    todas = leer("ronda4", "obligaciontemporal_57.csv", usecols=["Campana_id", "op_key", "moneda"])
    carga_monedas = todas.rename(columns={"Campana_id": "campana_id", "op_key": "clave_op"})
    carga_monedas = carga_monedas[carga_monedas.clave_op.isin(set(ob.clave_op))]
    lim = corte.strftime("%Y-%m-%d %H:%M:%S")
    g = leer("ronda2", "gestiones_v2.csv", usecols=["idGestion", "deudor_id", "fecha_gestion", "hora_gestion", "fecha_registro", "codigo"])
    g = g[g.deudor_id.isin(deudores) & (g.fecha_registro <= lim)]
    pg = leer("pagos.csv", usecols=["idPago", "deudor_id", "nrooperacion", "campana_id", "fecha_pago", "fecha_pago_con_hora",
                                    "fecha_registro", "monto_soles_tc35"])
    pg = pg[pg.deudor_id.isin(deudores) & (pg.fecha_registro <= lim)].copy()
    pg["clave_op"] = pg.nrooperacion.map(nro2key)
    pg = pg.drop(columns=["nrooperacion"])
    co = leer("ronda3", "compromisos_v2.csv", usecols=["idCompromiso", "deudor_id", "fecha_registro"])
    ne = leer("ronda3", "negociaciones_v2.csv", usecols=["idNegociacion", "deudor_id", "fecha_registro"])
    return {"campanas": campanas, "campana": camp, "oblig": ob, "carga": carga, "ops_hist": ops_hist, "carga_monedas": carga_monedas,
            "gest": g, "pagos": pg,
            "comp": co[co.deudor_id.isin(deudores) & (co.fecha_registro <= lim)],
            "neg": ne[ne.deudor_id.isin(deudores) & (ne.fecha_registro <= lim)]}
