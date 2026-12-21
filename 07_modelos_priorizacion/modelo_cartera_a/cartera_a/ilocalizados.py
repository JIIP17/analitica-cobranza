# -*- coding: utf-8 -*-
"""Lista comparativa de Ilocalizados (Analista, 22-oct-2026). No cambia P1–P4 ni escribe en la base: solo genera un archivo.

Ilocalizado = obligacion.Tipo_InicioGestion = 0 (clasificación de Crm_Sistema al cargar la campaña). Cada criterio suma o
resta puntos según cuánto cambió, en mayo–setiembre 2026, la tasa de pago (y la de contacto directo dentro del mes)
de los Ilocalizados que lo cumplen frente a los que no (log del cociente de tasas, recortado a ±2). Puntaje final =
puntos de pago + 0.5 × puntos de contacto. Pesos en pesos_ilocalizados.json. Es exploratorio (auditoría AS 22-oct):
criterios con efectos marginales, sin validar en un mes futuro."""
import json
import os

import numpy as np
import pandas as pd

ALTA = {"COD_DQ03", "COD_FP02", "CARTERA_E04", "CARTERA_E03", "CARTERA_E05"}
BAJA = {"COD_DQ01", "CARTERA_G01", "CARTERA_E02", "COD_DQ02", "CARTERA_E01"}


def criterios(t):
    n = lambda c: pd.to_numeric(t[c], errors="coerce") if c in t else pd.Series(np.nan, index=t.index)
    hist, m1 = n("mejor_cod_hist"), n("mejor_cod_m1")
    ratio = n("oferta_carga") / n("deuda_total_carga")
    cos = t.get("cosecha_principal", pd.Series("", index=t.index)).astype(str)
    F = {
        "Entró a la cartera hace 3 meses o menos": n("antiguedad_meses") <= 3,
        "Antigüedad mayor a 12 meses": n("antiguedad_meses") > 12,
        "Hubo contacto directo alguna vez": hist <= 1124,
        "Solo contacto indirecto alguna vez": (hist > 1124) & (hist <= 1132),
        "Nunca gestionado (sin código)": hist.isna() | (hist == 1157),
        "Contacto directo en los últimos 6 meses": n("meses_con_cd_6m") > 0,
        "Último contacto directo hace 90 días o menos": n("dias_desde_ultimo_cd") <= 90,
        "Contacto indirecto el mes pasado": m1.between(1125, 1132),
        "Intentado el mes pasado (1 a 5 veces)": n("intentos_m1").between(1, 5),
        "Intentado más de 10 veces el mes pasado": n("intentos_m1") > 10,
        "Sin intentos en los últimos 3 meses": n("intentos_3m") == 0,
        "Ya gestionado este mes": n("gestiones_mes_hasta_corte") > 0,
        "Cosecha de alto pago (COD_DQ03, COD_FP02, CARTERA_E03-05)": cos.isin(ALTA),
        "Cosecha de bajo pago (COD_DQ01-02, CARTERA_G01, CARTERA_E01-02)": cos.isin(BAJA),
        "Mora de 6 meses a 2 años": n("mora_max_carga").between(181, 730),
        "Mora mayor a 4 años": n("mora_max_carga") > 1460,
        "Capital S/ 1,001 a 15,000": n("capital_soles").between(1001, 15000),
        "Capital mayor a S/ 15,000": n("capital_soles") > 15000,
        "Capital hasta S/ 1,000": n("capital_soles") <= 1000,
        "Oferta de pago 30 % de la deuda o menos": ratio <= 0.30,
        "Más de una operación": n("n_obligaciones") > 1,
        "Tuvo negociación alguna vez": n("n_negociaciones_hist") > 0,
    }
    return pd.DataFrame({k: v.fillna(False).astype(int) for k, v in F.items()}, index=t.index)


def lista_ilocalizados(lista, oblig, dir_noche, campana, corte, sufijo=""):
    if "Tipo_InicioGestion" not in oblig:
        return "Lista de Ilocalizados: la fuente no trae Tipo_InicioGestion; no se genera"
    w = json.load(open(os.path.join(os.path.dirname(__file__), "pesos_ilocalizados.json"), encoding="utf-8"))
    ob = oblig.copy()
    ob["cap"] = pd.to_numeric(ob.get("Capital"), errors="coerce").fillna(0)
    tipo = ob.sort_values("cap", ascending=False).groupby("deudor_id").Tipo_InicioGestion.first()
    t = lista[(lista.ya_pago_mes == 0)].copy()
    t["tipo_inicio_gestion"] = t.deudor_id.map(tipo)
    t = t[pd.to_numeric(t.tipo_inicio_gestion, errors="coerce") == 0]
    if t.empty:
        return "Lista de Ilocalizados: ningún cliente con Tipo_InicioGestion = 0"
    X = criterios(t)
    pp = sum(X[k] * w["pago"].get(k, 0.0) for k in X)
    pc = sum(X[k] * w["contacto"].get(k, 0.0) for k in X)
    t["puntos_pago"], t["puntos_contacto"] = pp.round(3), pc.round(3)
    t["puntaje_ilocalizado"] = (pp + w["factor_contacto"] * pc).round(3)
    t["criterios_que_suman"] = X.apply(lambda r: "; ".join(k for k in X if r[k] and (w["pago"].get(k, 0) + w["factor_contacto"] * w["contacto"].get(k, 0)) > 0), axis=1)
    t = t.sort_values(["puntaje_ilocalizado", "capital_soles"], ascending=[False, False], kind="mergesort")
    t["posicion_ilocalizado"] = np.arange(1, len(t) + 1)
    cols = ["fecha_corte", "campana_id", "deudor_id", "posicion_ilocalizado", "puntaje_ilocalizado", "puntos_pago", "puntos_contacto",
            "criterios_que_suman", "prioridad", "posicion", "probabilidad_pago", "capital_soles", "tramo_capital", "cosecha_principal"]
    nombre = f"{campana}_{corte:%Y-%m-%d}{sufijo}"
    t[[c for c in cols if c in t]].to_csv(os.path.join(dir_noche, f"lista_ilocalizados_{nombre}.csv"), index=False, encoding="utf-8-sig")
    return f"Lista de Ilocalizados: {len(t)} clientes · archivo lista_ilocalizados_{nombre}.csv"
