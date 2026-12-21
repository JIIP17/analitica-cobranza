# -*- coding: utf-8 -*-
"""
armar_panel_a1_v1.py · Proyecto Cartera_A (cartera 57) · ANALISIS-009 / TAREA-046 · fase A1, versión de trabajo v1
Arma el panel del día 1: una fila por campaña y deudor, con las variables ✅ del manifiesto v0.4
(`7mo_Manifiesto_Variables_Dia1.md`) calculadas solo con lo ocurrido y registrado hasta el corte de cada fila, y las
etiquetas según las reglas de Analista. No entrena nada.
v1 = v0 + variable 25 (listas manuales de meses anteriores, `exposicion_manual_57.csv` de la ronda 4 con la marca
`creado_post_corte` de la ronda 5): solo listas de campañas anteriores a M, registradas e iniciadas hasta el corte de
la fila y sin las filas creadas después del corte común de Agente_Ejecutor. Antes de agosto no hay listas previas: "sin dato" (NaN).
Al final compara las columnas de la v0 con `panel_dia1_v0.csv`: deben ser idénticas.

Corte de cada fila: fin del día 1 (23:59:59) para los clientes del día 1; fin del día de llegada para los que llegan
entre el día 2 y el 5. Las cargas posteriores al día 5 no entran (se evalúan aparte).

Uso:     python armar_panel_a1_v1.py [ruta_Proyecto_Cartera_A]
Salida:  panel_Equipo/panel_dia1_v1.csv y panel_Equipo/controles_panel_v1.txt
"""
# ───────────────────────────────────────────── 1. imports
import os
import sys
import time

import numpy as np
import pandas as pd

# ───────────────────────────────────────────── 2. argumentos
inicio = time.perf_counter()
BASE = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ───────────────────────────────────────────── 3. configuración
R1 = os.path.join(BASE, "datos_Agente_Ejecutor")
R2, R3, R4 = (os.path.join(R1, r) for r in ("ronda2", "ronda3", "ronda4"))
OUT = os.path.join(BASE, "panel_Equipo")
CAMPANAS = {"754": "2026-05-01", "764": "2026-06-01", "777": "2026-07-01",
            "782": "2026-08-01", "788": "2026-09-01", "793": "2026-10-01"}
CORTE_DATOS = pd.Timestamp("2026-10-19 13:02:44")
TC = 3.5
CORTES_CAPITAL = [500, 1000, 3000, 5000, 15000]           # telefonos1.py (castigo)
CUARENTENA_PAGOS = {"360622"}
CARGAS_ANULADAS = {"764"}                                  # Analista, 19-oct: carga del 3-jun fuera
CD, CPP = (1113, 1124), (1113, 1119)
lineas = []


# ───────────────────────────────────────────── 4. funciones
def log(*partes):
    texto = " ".join(str(p) for p in partes)
    print(texto)
    lineas.append(texto)


def leer(ruta, **kw):
    return pd.read_csv(ruta, dtype=str, encoding="utf-8-sig", **kw)


def fin_dia(fecha):
    return pd.Timestamp(fecha).normalize() + pd.Timedelta(hours=23, minutes=59, seconds=59)


def tramo_capital(valor):
    etiquetas, previo = [], 0
    for i, c in enumerate(CORTES_CAPITAL, start=1):
        etiquetas.append(f"{i}.- [{previo if previo == 0 else previo + 1} - {c}]")
        previo = c
    etiquetas.append(f"{len(CORTES_CAPITAL) + 1}.- [+{CORTES_CAPITAL[-1]}]")
    t = pd.cut(valor, bins=[-np.inf] + CORTES_CAPITAL + [np.inf], labels=etiquetas)
    return t.astype(object).where(valor.notna(), "0.- [Sin Capital]")


def mes(ts, k=0):
    return (ts.to_period("M") - k)


# ───────────────────────────────────────────── 5. ejecución
# Fuentes
B = leer(os.path.join(R1, "obligaciones_campana.csv"),
         usecols=["idObligacion", "campana_id", "deudor_id", "cosecha", "Capital_soles", "fecha_registro", "retirado", "fecha_retiro"])
pu = leer(os.path.join(R2, "puente_operacion.csv"), usecols=["op_key", "idObligacion", "campana_id"])
B = B.merge(pu, on=["idObligacion", "campana_id"], how="left", validate="one_to_one")
B["freg"] = pd.to_datetime(B.fecha_registro)
B["fret"] = pd.to_datetime(B.fecha_retiro, errors="coerce").where(B.retirado == "1")

carga = leer(os.path.join(R4, "obligaciontemporal_57.csv"))
carga = carga.rename(columns={"Campana_id": "campana_id"})
num = ["capital", "deuda_total", "deuda_vencida", "monto_campania", "monto_camp_min", "dias_mora"]
for col in num:
    carga[col] = pd.to_numeric(carga[col], errors="coerce")
factor = np.where(carga.moneda == "D", TC, 1.0)
for col in ["capital", "deuda_total", "deuda_vencida", "monto_campania", "monto_camp_min"]:
    carga[col + "_soles"] = carga[col] * factor
carga = carga.drop_duplicates(["campana_id", "op_key"])

elim = leer(os.path.join(R4, "eliminadas_detalle.csv"))
elim["freg"] = pd.to_datetime(elim.fecha_registro)
elim["fret"] = pd.to_datetime(elim.fecha_modificacion)

g = leer(os.path.join(R2, "gestiones_v2.csv"),
         usecols=["deudor_id", "fecha_gestion", "hora_gestion", "fecha_registro", "codigo", "automatica_confirmada"])
g = g[(g.automatica_confirmada == "0") & ~g.codigo.isin(["1111", "1112"])].copy()
g["cod"] = g.codigo.astype(int)
g["g_dt"] = pd.to_datetime(g.fecha_gestion.str[:10] + " " + g.hora_gestion.fillna("00:00:00"))
g["avail"] = np.maximum(g.g_dt, pd.to_datetime(g.fecha_registro))
g["mes_g"] = g.g_dt.dt.to_period("M")

pg = leer(os.path.join(R1, "pagos.csv"),
          usecols=["idPago", "deudor_id", "campana_id", "fecha_pago", "fecha_pago_con_hora", "fecha_registro", "monto_soles_tc35"])
pg["p_dt"] = pd.to_datetime(pg.fecha_pago_con_hora, errors="coerce").fillna(pd.to_datetime(pg.fecha_pago))
pg["preg"] = pd.to_datetime(pg.fecha_registro)
pg["soles"] = pd.to_numeric(pg.monto_soles_tc35)
pg["borrado"] = pd.NaT
el_p = leer(os.path.join(R3, "eliminadas.csv"))
el_p = el_p[el_p.tipo_entidad == "PAGO_ELIMINADO_DETALLE"]
pg_b = pd.DataFrame({"idPago": "borrado_" + el_p.op_key.values, "deudor_id": el_p.deudor_id.values, "campana_id": el_p.campana_id.values,
                     "preg": pd.to_datetime(el_p.min_fecha_modificacion.values), "borrado": pd.to_datetime(el_p.max_fecha_modificacion.values)})
pg_b["p_dt"] = pd.to_datetime(el_p.detalle.str.extract(r"fecha de pago (\d{4}-\d{2}-\d{2})")[0].values)
pg_b["soles"] = np.nan
pg_hist = pd.concat([pg[["idPago", "deudor_id", "campana_id", "p_dt", "preg", "borrado"]], pg_b[["idPago", "deudor_id", "campana_id", "p_dt", "preg", "borrado"]]],
                    ignore_index=True)

co = leer(os.path.join(R3, "compromisos_v2.csv"), usecols=["deudor_id", "fecha_registro"])
co["freg"] = pd.to_datetime(co.fecha_registro)
ne = leer(os.path.join(R3, "negociaciones_v2.csv"), usecols=["deudor_id", "fecha_registro"])
ne["freg"] = pd.to_datetime(ne.fecha_registro)
# Variable 25: listas manuales (ronda 4 de Agente_Ejecutor; marca creado_post_corte de la ronda 5). Sin teléfono.
em = leer(os.path.join(R4, "exposicion_manual_57.csv"),
          usecols=["id_estrategia", "campana_id", "deudor_id", "fecha_inicio", "gestionado", "intentos", "fecha_registro",
                   "fecha_modificacion", "creado_post_corte"])
em_post = int((em.creado_post_corte == "1").sum())
em = em[em.creado_post_corte == "0"].copy()
em["freg"] = pd.to_datetime(em.fecha_registro)
em["fmod"] = pd.to_datetime(em.fecha_modificacion, errors="coerce")
em["fini"] = pd.to_datetime(em.fecha_inicio)
em["gest"] = pd.to_numeric(em.gestionado).fillna(0).astype(int)
em["intentos"] = pd.to_numeric(em.intentos).fillna(0).astype(int)
LM_COLS = ["lm_listas_previas", "lm_listas_m1", "lm_listas_gestionado", "lm_intentos_previos", "lm_dias_desde_ultima_lista"]
campanas = leer(os.path.join(R1, "campanas.csv"), usecols=["idCampana", "fecha_inicio"])
pu_all = leer(os.path.join(R2, "puente_operacion.csv"), usecols=["op_key", "campana_id", "deudor_id"])
pu_all = pu_all.merge(campanas.rename(columns={"idCampana": "campana_id"}), on="campana_id", how="left")
pu_all["ini_camp"] = pd.to_datetime(pu_all.fecha_inicio)

filas = []
controles = []
for camp, ini in CAMPANAS.items():
    S = pd.Timestamp(ini)
    t0, t5 = fin_dia(S), fin_dia(S + pd.Timedelta(days=4))
    fin_mes = fin_dia(S + pd.offsets.MonthEnd(0))
    foto = fin_dia(S + pd.offsets.MonthEnd(0) + pd.Timedelta(days=5))     # foto del día 5 del mes siguiente
    cerrada = foto <= CORTE_DATOS

    ob = B[B.campana_id == camp].copy()
    ob = ob.merge(carga[["campana_id", "op_key", "capital_soles", "deuda_total_soles", "deuda_vencida_soles", "monto_campania_soles",
                         "monto_camp_min_soles", "dias_mora", "desc_campania"]], on=["campana_id", "op_key"], how="left")
    if camp not in CARGAS_ANULADAS:
        e = elim[elim.campana_id == camp].merge(carga[["campana_id", "op_key", "capital_soles", "deuda_total_soles", "deuda_vencida_soles",
                                                       "monto_campania_soles", "monto_camp_min_soles", "dias_mora", "desc_campania"]],
                                                on=["campana_id", "op_key"], how="left")
        ob = pd.concat([ob, e], ignore_index=True)
    # Entrada de cada deudor: día 1 o día de llegada entre el 2 y el 5
    primera = ob.groupby("deudor_id").freg.min()
    dia1_ids = set(primera[primera <= t0].index)
    nuevos = primera[(primera > t0) & (primera <= t5)]
    corte = pd.concat([pd.Series(t0, index=sorted(dia1_ids)), nuevos.map(fin_dia)])
    tipo = pd.Series("dia1", index=corte.index).where(corte.index.isin(dia1_ids), "alta_dias_2_5")
    # Universo que se evalúa: con alguna obligación viva al cierre del día 5 (retiros con fecha aproximada)
    vivas5 = ob[(ob.freg <= t5) & ~(ob.fret <= t5)]
    eval_ids = set(vivas5.deudor_id)

    base = pd.DataFrame({"campana_id": camp, "mes": S.strftime("%Y-%m"), "deudor_id": corte.index, "corte": corte.values,
                         "tipo_entrada": tipo.values})
    base["en_universo_eval"] = base.deudor_id.isin(eval_ids).astype(int)

    # Obligaciones visibles en el corte de cada deudor (registradas y no retiradas hasta su corte)
    oc = ob.merge(base[["deudor_id", "corte"]], on="deudor_id")
    oc = oc[(oc.freg <= oc.corte) & ~(oc.fret <= oc.corte)]
    oc["cap"] = oc.capital_soles.where(oc.capital_soles.notna(), pd.to_numeric(oc.Capital_soles, errors="coerce"))
    oc["fuente_cap"] = np.where(oc.capital_soles.notna(), "carga", "B")
    agg = oc.groupby("deudor_id").agg(n_obligaciones=("freg", "size"), capital_soles=("cap", "sum"),
                                      capital_desde_B=("fuente_cap", lambda s: int((s == "B").sum())),
                                      deuda_total_carga=("deuda_total_soles", lambda s: s.sum(min_count=1)),
                                      deuda_vencida_carga=("deuda_vencida_soles", lambda s: s.sum(min_count=1)),
                                      oferta_carga=("monto_campania_soles", lambda s: s.sum(min_count=1)),
                                      oferta_min_carga=("monto_camp_min_soles", lambda s: s.sum(min_count=1)),
                                      mora_max_carga=("dias_mora", "max"))
    principal = oc.sort_values("cap", ascending=False).drop_duplicates("deudor_id").set_index("deudor_id")
    agg["cosecha_principal"] = principal.cosecha
    agg["descuento_texto_principal"] = principal.desc_campania
    base = base.merge(agg, left_on="deudor_id", right_index=True, how="left")
    base["tramo_capital"] = tramo_capital(base.capital_soles)

    # Antigüedad: meses desde la primera campaña (linaje incluido) de sus operaciones, conocida al corte
    ops = oc[["deudor_id", "op_key"]].dropna().drop_duplicates()
    hist_ops = ops.merge(pu_all[["op_key", "ini_camp"]], on="op_key")
    hist_ops = hist_ops.merge(base[["deudor_id", "corte"]], on="deudor_id")
    hist_ops = hist_ops[hist_ops.ini_camp <= hist_ops.corte]
    prim = hist_ops.groupby("deudor_id").ini_camp.min()
    base["antiguedad_meses"] = base.deudor_id.map(prim).pipe(
        lambda s: ((S.to_period("M") - s.dt.to_period("M")).apply(lambda x: x.n if pd.notna(x) else np.nan)))

    # Gestiones humanas disponibles al corte (sin 1111/1112)
    gx = g.merge(base[["deudor_id", "corte"]], on="deudor_id")
    gx = gx[gx.avail <= gx.corte]
    m0, m1 = S.to_period("M"), S.to_period("M") - 1
    en = lambda per: gx[gx.mes_g == per]
    best_m1 = en(m1).groupby("deudor_id").cod.min()
    best_m26 = gx[(gx.mes_g < m1) & (gx.mes_g >= m1 - 5)].groupby("deudor_id").cod.min()
    best_hist = gx[gx.mes_g < m0].groupby("deudor_id").cod.min()
    ult_m1 = en(m1).sort_values("g_dt").groupby("deudor_id").cod.last()
    cdx = gx[gx.cod.between(*CD)]
    meses_cd = cdx[(cdx.mes_g < m0) & (cdx.mes_g >= m0 - 6)].groupby("deudor_id").mes_g.nunique()
    ult_cd = cdx.groupby("deudor_id").g_dt.max()
    intentos_m1 = en(m1).groupby("deudor_id").size()
    cd_m1 = en(m1)[en(m1).cod.between(*CD)].groupby("deudor_id").size()
    intentos_3m = gx[(gx.mes_g < m0) & (gx.mes_g >= m0 - 3)].groupby("deudor_id").size()
    mes_actual = gx[gx.g_dt >= S]
    gest_mes = mes_actual.groupby("deudor_id").size()
    best_mes = mes_actual.groupby("deudor_id").cod.min()
    d = base.deudor_id
    base["mejor_cod_m1"] = d.map(best_m1).fillna(1157).astype(int)
    base["mejor_cod_m2_m6"] = d.map(best_m26).fillna(1157).astype(int)
    base["mejor_cod_hist"] = d.map(best_hist).fillna(1157).astype(int)
    base["fue_cpp_m1"] = base.mejor_cod_m1.between(*CPP).astype(int)
    base["fue_cpp_m2_m6"] = base.mejor_cod_m2_m6.between(*CPP).astype(int)
    base["cd_m1"] = base.mejor_cod_m1.between(*CD).astype(int)
    base["meses_con_cd_6m"] = d.map(meses_cd).fillna(0).astype(int)
    base["dias_desde_ultimo_cd"] = (base.corte - d.map(ult_cd)).dt.days
    base["intentos_m1"] = d.map(intentos_m1).fillna(0).astype(int)
    base["contactos_cd_m1"] = d.map(cd_m1).fillna(0).astype(int)
    base["tasa_contacto_m1"] = (base.contactos_cd_m1 / base.intentos_m1).where(base.intentos_m1 > 0)
    base["intentos_3m"] = d.map(intentos_3m).fillna(0).astype(int)
    base["ultimo_cod_m1"] = d.map(ult_m1).fillna(1157).astype(int)
    base["gestiones_mes_hasta_corte"] = d.map(gest_mes).fillna(0).astype(int)
    base["mejor_cod_mes_hasta_corte"] = d.map(best_mes).fillna(1157).astype(int)

    # Pagos por fecha de registro (sin montos); los borrados cuentan mientras existieron
    px = pg_hist.merge(base[["deudor_id", "corte"]], on="deudor_id")
    px = px[(px.preg <= px.corte) & (px.p_dt <= px.corte) & ~(px.borrado <= px.corte)]
    base["pago_alguna_vez"] = d.isin(px.deudor_id).astype(int)
    base["n_pagos_hist"] = d.map(px.groupby("deudor_id").size()).fillna(0).astype(int)
    base["dias_desde_ultimo_registro_pago"] = (base.corte - d.map(px.groupby("deudor_id").preg.max())).dt.days
    base["pago_registrado_m1"] = d.isin(px[px.preg.dt.to_period("M") == m1].deudor_id).astype(int)
    base["pago_registrado_mes_hasta_corte"] = d.isin(px[(px.campana_id == camp)].deudor_id).astype(int)

    # Compromisos y negociaciones: solo existencia y registro
    cx = co.merge(base[["deudor_id", "corte"]], on="deudor_id")
    cx = cx[cx.freg <= cx.corte]
    base["n_compromisos_hist"] = d.map(cx.groupby("deudor_id").size()).fillna(0).astype(int)
    base["n_compromisos_m1"] = d.map(cx[cx.freg.dt.to_period("M") == m1].groupby("deudor_id").size()).fillna(0).astype(int)
    base["dias_desde_ultimo_compromiso"] = (base.corte - d.map(cx.groupby("deudor_id").freg.max())).dt.days
    nx = ne.merge(base[["deudor_id", "corte"]], on="deudor_id")
    nx = nx[nx.freg <= nx.corte]
    base["n_negociaciones_hist"] = d.map(nx.groupby("deudor_id").size()).fillna(0).astype(int)
    base["n_negociaciones_m1"] = d.map(nx[nx.freg.dt.to_period("M") == m1].groupby("deudor_id").size()).fillna(0).astype(int)
    base["dias_desde_ultima_negociacion"] = (base.corte - d.map(nx.groupby("deudor_id").freg.max())).dt.days

    # Variable 25: listas manuales de campañas anteriores a M, registradas e iniciadas hasta el corte de la fila
    previas = [c for c in CAMPANAS if c < camp]
    lp = em[em.campana_id.isin(previas)].merge(base[["deudor_id", "corte"]], on="deudor_id")
    lx = lp[(lp.freg <= lp.corte) & (lp.fini <= lp.corte)]
    sin_dato = lp.empty and not em.campana_id.isin(previas).any()
    base["lm_sin_dato"] = int(sin_dato)
    if sin_dato:
        for col in LM_COLS:
            base[col] = np.nan
    else:
        base["lm_listas_previas"] = d.map(lx.groupby("deudor_id").id_estrategia.nunique()).fillna(0).astype(int)
        base["lm_listas_m1"] = d.map(lx[lx.campana_id == previas[-1]].groupby("deudor_id").id_estrategia.nunique()).fillna(0).astype(int)
        base["lm_listas_gestionado"] = d.map(lx[lx.gest == 1].groupby("deudor_id").id_estrategia.nunique()).fillna(0).astype(int)
        base["lm_intentos_previos"] = d.map(lx.groupby("deudor_id").intentos.sum()).fillna(0).astype(int)
        base["lm_dias_desde_ultima_lista"] = (base.corte - d.map(lx.groupby("deudor_id").fini.max())).dt.days

    # Etiquetas (reglas de Analista): pagos de la campaña M en Crm_Sistema, registrados hasta la foto
    pm = pg[(pg.campana_id == camp) & ~pg.idPago.isin(CUARENTENA_PAGOS) & (pg.preg <= min(foto, CORTE_DATOS))]
    pm = pm.merge(base[["deudor_id", "corte"]], on="deudor_id", how="left")
    fuera = pm[pm.corte.isna()]
    pm = pm[pm.corte.notna()]
    despues = pm[pm.p_dt > pm.corte]
    antes = pm[pm.p_dt <= pm.corte]
    base["recaudo_objetivo_soles"] = d.map(despues.groupby("deudor_id").soles.sum()).fillna(0).round(2)
    base["pago_objetivo"] = (base.recaudo_objetivo_soles > 0).astype(int)
    base["recaudo_antes_lista_soles"] = d.map(antes.groupby("deudor_id").soles.sum()).fillna(0).round(2)
    base["etiqueta_cerrada"] = int(cerrada)
    filas.append(base)

    # Controles de la campaña
    tot_camp = pg[(pg.campana_id == camp) & (pg.preg <= min(foto, CORTE_DATOS))]
    cuarent = tot_camp[tot_camp.idPago.isin(CUARENTENA_PAGOS)].soles.sum()
    controles.append(dict(
        campana=camp, filas=len(base), dia1=int((base.tipo_entrada == "dia1").sum()), altas_dias_2_5=int((base.tipo_entrada == "alta_dias_2_5").sum()),
        en_universo_eval=int(base.en_universo_eval.sum()), filas_unicas=base.deudor_id.is_unique,
        recaudo_campana=round(tot_camp.soles.sum(), 2), objetivo=round(base.recaudo_objetivo_soles.sum(), 2),
        antes_lista=round(base.recaudo_antes_lista_soles.sum(), 2), fuera_del_panel=round(fuera.soles.sum(), 2),
        cuarentena=round(cuarent, 2),
        cuadra=bool(abs(tot_camp.soles.sum() - base.recaudo_objetivo_soles.sum() - base.recaudo_antes_lista_soles.sum() - fuera.soles.sum() - cuarent) < 0.05),
        gestiones_posteriores_al_corte=int((gx.avail > gx.corte).sum()), pagos_posteriores_al_corte=int((px.preg > px.corte).sum()),
        capital_desde_B=int(base.capital_desde_B.fillna(0).sum()), etiqueta_cerrada=cerrada,
        lm_sin_dato=bool(sin_dato), lm_filas_usadas=len(lx), lm_excluidas_registro_posterior=int(len(lp) - len(lx)),
        lm_usadas_modificadas_despues_del_corte=int((lx.fmod > lx.corte).sum()),
        lm_deudores_con_lista_previa=int((base.lm_listas_previas > 0).sum()) if not sin_dato else 0))

panel = pd.concat(filas, ignore_index=True)
panel["corte"] = panel.corte.dt.strftime("%Y-%m-%d %H:%M:%S")
ctrl = pd.DataFrame(controles)

# ───────────────────────────────────────────── 6. guardado
panel.to_csv(os.path.join(OUT, "panel_dia1_v1.csv"), index=False, encoding="utf-8-sig")
log("Panel A1 v1 (versión de trabajo; sin entrenar):", len(panel), "filas,", panel.shape[1], "columnas")
log(ctrl.drop(columns=[c for c in ctrl.columns if c.startswith("lm_")]).to_string(index=False))
log("")
log("Variable 25 (listas manuales). Filas de exposicion_manual_57 creadas después del corte común, excluidas:", em_post)
log(ctrl[["campana"] + [c for c in ctrl.columns if c.startswith("lm_")]].to_string(index=False))
log("Filas únicas por (campaña, deudor):", not panel.duplicated(["campana_id", "deudor_id"]).any())
log("Pagadores del objetivo por campaña:", panel.groupby("campana_id").pago_objetivo.sum().to_dict())
log("Nulos en variables de carga (altas sin carga):", int(panel.oferta_carga.isna().sum()))
# Descriptivo (no es entrenamiento): pago del objetivo según haya estado en una lista manual previa, meses cerrados
ev = panel[(panel.en_universo_eval == 1) & (panel.etiqueta_cerrada == 1) & (panel.lm_sin_dato == 0)].copy()
ev["en_lista_previa"] = (ev.lm_listas_previas > 0).map({True: "con lista previa", False: "sin lista previa"})
desc = ev.groupby(["campana_id", "en_lista_previa"]).agg(clientes=("deudor_id", "size"), pagan=("pago_objetivo", "sum"),
                                                        recaudo=("recaudo_objetivo_soles", "sum"))
desc["tasa_pago_%"] = (100 * desc.pagan / desc.clientes).round(2)
desc["recaudo"] = desc.recaudo.round(2)
log("")
log("Descriptivo de la variable 25 en meses cerrados (no es entrenamiento):")
log(desc.to_string())
# Las columnas de la v0 no deben cambiar
v0_ruta = os.path.join(OUT, "panel_dia1_v0.csv")
if os.path.exists(v0_ruta):
    v0 = leer(v0_ruta)
    v1 = leer(os.path.join(OUT, "panel_dia1_v1.csv"))
    comunes = list(v0.columns)
    iguales = (len(v0) == len(v1)) and all(c in v1.columns for c in comunes) and v0[comunes].fillna("").equals(v1[comunes].fillna(""))
    log("")
    log("Columnas de la v0 idénticas en la v1:", iguales, "| columnas nuevas:", [c for c in v1.columns if c not in comunes])
with open(os.path.join(OUT, "controles_panel_v1.txt"), "w", encoding="utf-8-sig") as fh:
    fh.write("\n".join(lineas) + "\n")

# ───────────────────────────────────────────── 7. resultado
print(f"✅ Listo: {os.path.join(OUT, 'panel_dia1_v1.csv')}")
print(f"⏱️ {time.perf_counter() - inicio:.1f} s")
