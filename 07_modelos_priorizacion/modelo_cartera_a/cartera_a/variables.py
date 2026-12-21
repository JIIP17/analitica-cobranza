# -*- coding: utf-8 -*-
"""
Variables de la noche: las mismas definiciones del panel A1 v2 (`panel_Equipo\\panel_a1_lib.py`, lista A2 v1), con el corte
de esa noche para todos los clientes en la lista. `pruebas/prueba_consistencia_panel.py` comprueba que, con el corte
del día 1, dan lo mismo que `panel_dia1_v2.csv`.
Diferencia a propósito: el capital de una obligación sin carga (altas) es el de `obligacion` esa misma noche; la foto
de la noche lo guarda, así que queda su versión de ese momento (regla 8 del manifiesto: se controla contra la carga).
"""
import numpy as np
import pandas as pd

from . import config as C


def tramo_capital(valor):
    etiquetas, previo = [], 0
    for i, c in enumerate(C.CORTES_CAPITAL, start=1):
        etiquetas.append(f"{i}.- [{previo if previo == 0 else previo + 1} - {c}]")
        previo = c
    etiquetas.append(f"{len(C.CORTES_CAPITAL) + 1}.- [+{C.CORTES_CAPITAL[-1]}]")
    t = pd.cut(valor, bins=[-np.inf] + C.CORTES_CAPITAL + [np.inf], labels=etiquetas)
    return t.astype(object).where(valor.notna(), "0.- [Sin Capital]")


def monedas(f):
    """Moneda válida de cada operación (regla 9) y operaciones en cuarentena (cambio real S↔D o sin moneda válida).
    Igual que el panel: solo campañas de la cartera 57 (obligacion y carga de cada mes), no el linaje anterior."""
    oh = f["ops_hist"]
    oh = oh[oh.Cartera_id.astype(str) == str(C.CARTERA)]
    mon = pd.concat([oh[["clave_op", "moneda"]], f["carga_monedas"][["clave_op", "moneda"]], f["carga"][["clave_op", "moneda"]]])
    mon["m"] = mon.moneda.fillna("").astype(str).str.strip().str.upper()
    validas = mon[mon.m.isin(C.MONEDAS_VALIDAS)].groupby("clave_op").m.unique()
    unica = {k: (v[0] if len(v) == 1 else None) for k, v in validas.items()}
    cuarentena = {k for k, v in unica.items() if v is None} | (set(mon.clave_op.dropna()) - set(unica))
    no_validas = int(mon[~mon.m.isin(C.MONEDAS_VALIDAS)].clave_op.nunique())
    return unica, cuarentena, no_validas


def variables_noche(f, corte):
    """Devuelve (tabla por deudor, info para los controles)."""
    cid, S = f["campana"]
    S, corte = pd.Timestamp(S), pd.Timestamp(corte)
    m0, m1 = S.to_period("M"), S.to_period("M") - 1
    unica, ops_cuar, no_validas = monedas(f)
    info = {"campana": cid, "inicio_campana": S.strftime("%Y-%m-%d"), "corte": corte.strftime("%Y-%m-%d %H:%M:%S"),
            "operaciones_en_cuarentena": len(ops_cuar), "operaciones_con_moneda_no_valida": no_validas}

    # Obligaciones vivas esa noche y su capital
    carga = f["carga"].copy()
    info["carga_repetida"] = int(carga.clave_op.duplicated().sum())
    carga = carga.drop_duplicates("clave_op")
    for col in ["capital", "deuda_total", "deuda_vencida", "monto_campania", "monto_camp_min", "dias_mora"]:
        carga[col] = pd.to_numeric(carga[col], errors="coerce")
    m = carga.moneda.fillna("").astype(str).str.strip().str.upper()
    carga["moneda_ok"] = m.where(m.isin(C.MONEDAS_VALIDAS), carga.clave_op.map(unica))
    factor = np.where(carga.moneda_ok == "D", C.TC, 1.0)
    for col in ["capital", "deuda_total", "deuda_vencida", "monto_campania", "monto_camp_min"]:
        carga[col + "_soles"] = carga[col] * factor
    ob = f["oblig"].copy()
    ob["freg"] = pd.to_datetime(ob.fecha_registro)
    ob["fret"] = pd.to_datetime(ob.fecha_retiro, errors="coerce").where(ob.retirado.astype(str) == "1")
    ob = ob.merge(carga[["clave_op", "capital", "capital_soles", "deuda_total_soles", "deuda_vencida_soles", "monto_campania_soles",
                         "monto_camp_min_soles", "dias_mora", "desc_campania"]], on="clave_op", how="left", validate="many_to_one")
    viv = ob[(ob.freg <= corte) & ~(ob.fret <= corte)].copy()
    mon_ob = viv.clave_op.map(unica).fillna(viv.moneda.fillna("").astype(str).str.strip().str.upper())
    cap_noche = pd.to_numeric(viv.Capital, errors="coerce") * np.where(mon_ob == "D", C.TC, 1.0)
    viv["fuente_capital"] = np.where(viv.capital_soles.notna(), "carga", "obligacion_noche")
    viv["cap"] = viv.capital_soles.where(viv.capital_soles.notna(), cap_noche)
    con_carga = viv[viv.capital.notna()]
    razon = pd.to_numeric(con_carga.Capital, errors="coerce") / con_carga.capital
    info.update(obligaciones_vivas=len(viv), obligaciones_sin_carga=int((viv.fuente_capital != "carga").sum()),
                dia1_sin_carga=int(((viv.freg <= S + pd.Timedelta(hours=23, minutes=59, seconds=59)) & (viv.fuente_capital != "carga")).sum()),
                capital_obligacion_distinto_de_carga=int(((razon - 1).abs() > 0.01).sum()),
                capital_obligacion_distinto_de_carga_en_dolares=int((((razon - 1).abs() > 0.01) & (con_carga.clave_op.map(unica) == "D")).sum()))
    agg = viv.groupby("deudor_id").agg(
        n_obligaciones=("freg", "size"), capital_soles=("cap", lambda s: s.sum(min_count=1)),
        capital_desde_obligacion=("fuente_capital", lambda s: int((s != "carga").sum())),
        deuda_total_carga=("deuda_total_soles", lambda s: s.sum(min_count=1)),
        deuda_vencida_carga=("deuda_vencida_soles", lambda s: s.sum(min_count=1)),
        oferta_carga=("monto_campania_soles", lambda s: s.sum(min_count=1)),
        oferta_min_carga=("monto_camp_min_soles", lambda s: s.sum(min_count=1)),
        mora_max_carga=("dias_mora", "max"),
        llegada=("freg", "min"))
    principal = viv.sort_values(["cap", "clave_op"], ascending=[False, True]).drop_duplicates("deudor_id").set_index("deudor_id")
    agg["cosecha_principal"] = principal.cosecha
    t = agg.reset_index()
    t["tramo_capital"] = tramo_capital(t.capital_soles)
    d = t.deudor_id
    ids = set(d)

    # Antigüedad (linaje incluido)
    oh = f["ops_hist"].copy()
    oh["ini_camp"] = pd.to_datetime(oh.fecha_inicio)
    h = viv[["deudor_id", "clave_op"]].dropna().drop_duplicates().merge(oh[["clave_op", "ini_camp"]], on="clave_op")
    prim = h[h.ini_camp <= corte].groupby("deudor_id").ini_camp.min()
    t["antiguedad_meses"] = d.map(prim).pipe(
        lambda s: ((S.to_period("M") - s.dt.to_period("M")).apply(lambda x: x.n if pd.notna(x) else np.nan)))

    # Gestiones humanas disponibles al corte (sin 1111/1112)
    g = f["gest"]
    info["gestiones_sin_codigo"] = int(g.codigo.isna().sum())
    g = g[g.codigo.notna() & ~g.codigo.isin(C.CODIGOS_AUTOMATICOS) & g.deudor_id.isin(ids)].copy()
    g["cod"] = g.codigo.astype(int)
    g["g_dt"] = pd.to_datetime(g.fecha_gestion.str[:10] + " " + g.hora_gestion.fillna("00:00:00"))
    g["avail"] = np.maximum(g.g_dt, pd.to_datetime(g.fecha_registro))
    g["mes_g"] = g.g_dt.dt.to_period("M")
    g["idg"] = pd.to_numeric(g.idGestion)
    gx = g[g.avail <= corte]
    en_m1 = gx[gx.mes_g == m1]
    cdx = gx[gx.cod.between(*C.CD)]
    mes_actual = gx[gx.g_dt >= S]
    t["mejor_cod_m1"] = d.map(en_m1.groupby("deudor_id").cod.min()).fillna(C.SIN_GESTION).astype(int)
    t["mejor_cod_m2_m6"] = d.map(gx[(gx.mes_g < m1) & (gx.mes_g >= m1 - 5)].groupby("deudor_id").cod.min()).fillna(C.SIN_GESTION).astype(int)
    t["mejor_cod_hist"] = d.map(gx[gx.mes_g < m0].groupby("deudor_id").cod.min()).fillna(C.SIN_GESTION).astype(int)
    t["fue_cpp_m1"] = t.mejor_cod_m1.between(*C.CPP).astype(int)
    t["fue_cpp_m2_m6"] = t.mejor_cod_m2_m6.between(*C.CPP).astype(int)
    t["cd_m1"] = t.mejor_cod_m1.between(*C.CD).astype(int)
    t["meses_con_cd_6m"] = d.map(cdx[(cdx.mes_g < m0) & (cdx.mes_g >= m0 - 6)].groupby("deudor_id").mes_g.nunique()).fillna(0).astype(int)
    t["dias_desde_ultimo_cd"] = (corte - d.map(cdx.groupby("deudor_id").g_dt.max())).dt.days
    t["intentos_m1"] = d.map(en_m1.groupby("deudor_id").size()).fillna(0).astype(int)
    t["contactos_cd_m1"] = d.map(en_m1[en_m1.cod.between(*C.CD)].groupby("deudor_id").size()).fillna(0).astype(int)
    t["tasa_contacto_m1"] = (t.contactos_cd_m1 / t.intentos_m1).where(t.intentos_m1 > 0)
    t["intentos_3m"] = d.map(gx[(gx.mes_g < m0) & (gx.mes_g >= m0 - 3)].groupby("deudor_id").size()).fillna(0).astype(int)
    t["ultimo_cod_m1"] = d.map(en_m1.sort_values(["g_dt", "idg"]).groupby("deudor_id").cod.last()).fillna(C.SIN_GESTION).astype(int)
    t["gestiones_mes_hasta_corte"] = d.map(mes_actual.groupby("deudor_id").size()).fillna(0).astype(int)
    t["mejor_cod_mes_hasta_corte"] = d.map(mes_actual.groupby("deudor_id").cod.min()).fillna(C.SIN_GESTION).astype(int)

    # Antecedentes de pago: solo por fecha de registro (regla 10); sin cuarentena
    pg = f["pagos"].copy()
    pg["preg"] = pd.to_datetime(pg.fecha_registro)
    pg["p_dt"] = pd.to_datetime(pg.fecha_pago_con_hora, errors="coerce").fillna(pd.to_datetime(pg.fecha_pago, errors="coerce"))
    pg["soles"] = pd.to_numeric(pg.monto_soles_tc35, errors="coerce")
    pg["cuarentena"] = pg.idPago.isin(C.PAGOS_CUARENTENA) | pg.clave_op.isin(ops_cuar)
    info["pagos_sin_fecha"] = int(pg.p_dt.isna().sum())
    px = pg[~pg.cuarentena & pg.deudor_id.isin(ids) & (pg.preg <= corte)]
    t["pago_alguna_vez"] = d.isin(px.deudor_id).astype(int)
    t["n_pagos_hist"] = d.map(px.groupby("deudor_id").size()).fillna(0).astype(int)
    t["dias_desde_ultimo_registro_pago"] = (corte - d.map(px.groupby("deudor_id").preg.max())).dt.days
    t["pago_registrado_m1"] = d.isin(px[px.preg.dt.to_period("M") == m1].deudor_id).astype(int)
    t["pago_registrado_mes_hasta_corte"] = d.isin(px[px.preg >= S].deudor_id).astype(int)

    # Compromisos y negociaciones: solo existencia y registro
    for nombre, tabla, pref in (("compromisos", "comp", "compromiso"), ("negociaciones", "neg", "negociacion")):
        x = f[tabla].copy()
        x["freg"] = pd.to_datetime(x.fecha_registro)
        x = x[x.deudor_id.isin(ids) & (x.freg <= corte)]
        t[f"n_{nombre}_hist"] = d.map(x.groupby("deudor_id").size()).fillna(0).astype(int)
        t[f"n_{nombre}_m1"] = d.map(x[x.freg.dt.to_period("M") == m1].groupby("deudor_id").size()).fillna(0).astype(int)
        sufijo = "ultimo_compromiso" if pref == "compromiso" else "ultima_negociacion"
        t[f"dias_desde_{sufijo}"] = (corte - d.map(x.groupby("deudor_id").freg.max())).dt.days

    # Para el puntaje simple (mismas reglas de la simulación v2) y para la lista
    conocido = np.maximum(pg.p_dt, pg.preg)
    pm = pg[(pg.campana_id == cid) & ~pg.cuarentena & (conocido <= corte)]
    t["ya_pago_mes"] = d.isin(pm.deudor_id).astype(int)
    gh = g[g.avail < S]
    mes_h = gh.g_dt.dt.to_period("M")
    best_m1 = gh[mes_h == m1].groupby("deudor_id").cod.min()
    best_m26 = gh[(mes_h < m1) & (mes_h >= m1 - 5)].groupby("deudor_id").cod.min()
    best_all = gh.groupby("deudor_id").cod.min()
    ph = pg[~pg.cuarentena & pg.deudor_id.isin(ids) & (conocido < S)]
    mes_p = ph.p_dt.dt.to_period("M")
    pago_m1, pago_m26 = set(ph[mes_p == m1].deudor_id), set(ph[(mes_p < m1) & (mes_p >= m1 - 5)].deudor_id)
    t["s_hist_cpp1"] = ((d.map(best_m1) <= C.CPP[1]).fillna(False) | d.isin(pago_m1)).astype(int)
    t["s_hist_cpp2"] = ((t.s_hist_cpp1 == 0) & ((d.map(best_m26) <= C.CPP[1]).fillna(False) | d.isin(pago_m26))).astype(int)
    ba = d.map(best_all)
    t["s_hist_cd"] = (ba <= C.CD[1]).fillna(False).astype(int)
    gm = mes_actual
    t["s_mes_pp"] = d.isin(gm[gm.cod.between(1114, 1117)].deudor_id).astype(int)
    t["s_mes_cpp"] = d.isin(gm[gm.cod.between(1118, 1119)].deudor_id).astype(int)
    t["s_mes_cd"] = (d.isin(gm[gm.cod.between(*C.CD)].deudor_id) & (t.s_mes_pp == 0) & (t.s_mes_cpp == 0)).astype(int)
    t["s_hist_ind"] = (ba.between(1125, 1132).fillna(False) | d.isin(gm[gm.cod.between(1125, 1132)].deudor_id)).astype(int)
    t["s_sin_contacto_mes"] = d.map(gm[gm.cod >= 1133].groupby("deudor_id").size()).fillna(0).astype(int)
    t["llegada"] = t.llegada.dt.strftime("%Y-%m-%d %H:%M:%S")
    info["clientes"] = len(t)
    info["clientes_que_ya_pagaron"] = int(t.ya_pago_mes.sum())
    return t, info
