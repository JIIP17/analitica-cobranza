# -*- coding: utf-8 -*-
"""
panel_a1_lib.py · Proyecto Cartera_A (cartera 57) · ANALISIS-009 / TAREA-046 · fase A1, panel v2
Funciones para armar el panel del día 1 y para comprobarlo por un camino aparte. Las usan `armar_panel_a1_v2.py`
(arma, valida y guarda) y `pruebas_contrato_panel_v2.py` (casos que deben fallar). No entrena nada.

Cambios frente a la v1 (respuesta a RS4 y AS4, `reviews/ANALISIS-009.md` §19):
- Capital de las altas sin carga: archivo de compra del banco (valor fijo), nunca el valor actual de `obligacion` (R4-02).
- Antecedentes de pago solo por fecha de registro, sin la fecha de pago ni la campaña actuales (R4-05, RS4-04).
- Cuarentena por pago y por operación, con su monto aparte (R4-01). Una moneda no válida en la casilla (por ejemplo un
  dígito) se toma de las demás campañas de la misma operación: no es un cambio de moneda.
- Desempate fijo del último código: hora y luego `idGestion` (R4-08, RS4-06).
- Devuelve los insumos usados por fila, para que `validar_panel` los compruebe contra las fuentes (R4-04, RS4-02).
Los números de operación del puente y del archivo de compra solo se usan en memoria y no salen de aquí.
"""
# ───────────────────────────────────────────── 1. imports
import hashlib
import os

import numpy as np
import pandas as pd

# ───────────────────────────────────────────── 2. configuración
CAMPANAS = {"754": "2026-05-01", "764": "2026-06-01", "777": "2026-07-01",
            "782": "2026-08-01", "788": "2026-09-01", "793": "2026-10-01"}
CORTE_DATOS = pd.Timestamp("2026-10-19 13:02:44")
TC = 3.5
CORTES_CAPITAL = [500, 1000, 3000, 5000, 15000]           # telefonos1.py (castigo)
PAGOS_CUARENTENA = {"360622"}                              # pago a nombre de un deudor distinto del dueño (Agente_Ejecutor ronda 3)
OPS_CUARENTENA_EXTRA = set()                               # operaciones puestas a mano en cuarentena (hoy ninguna)
CARGAS_ANULADAS = {"764"}                                  # Analista, 19-oct: carga del 3-jun fuera
CD, CPP = (1113, 1124), (1113, 1119)
MONEDAS_VALIDAS = {"S", "D"}
LM_COLS = ["lm_listas_previas", "lm_listas_m1", "lm_listas_gestionado", "lm_intentos_previos", "lm_dias_desde_ultima_lista"]


# ───────────────────────────────────────────── 3. utilidades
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


def huella(df):
    """SHA-256 de una tabla ordenada: sirve para congelar un conjunto de prueba y notar si alguien lo cambia."""
    d = df.sort_values(list(df.columns)).reset_index(drop=True)
    return hashlib.sha256(d.to_csv(index=False).encode("utf-8")).hexdigest()


# ───────────────────────────────────────────── 4. fuentes
def cargar_fuentes(base):
    r1 = os.path.join(base, "datos_Agente_Ejecutor")
    r2, r3, r4 = (os.path.join(r1, r) for r in ("ronda2", "ronda3", "ronda4"))
    return {
        "B": leer(os.path.join(r1, "obligaciones_campana.csv"),
                  usecols=["idObligacion", "campana_id", "deudor_id", "cosecha", "moneda", "fecha_registro", "retirado", "fecha_retiro"]),
        "puente": leer(os.path.join(r2, "puente_operacion.csv"),
                       usecols=["op_key", "nrooperacion", "idObligacion", "campana_id", "deudor_id", "moneda"]),
        "carga": leer(os.path.join(r4, "obligaciontemporal_57.csv")).rename(columns={"Campana_id": "campana_id"}),
        "elim": leer(os.path.join(r4, "eliminadas_detalle.csv")),
        "gest": leer(os.path.join(r2, "gestiones_v2.csv"),
                     usecols=["idGestion", "deudor_id", "fecha_gestion", "hora_gestion", "fecha_registro", "codigo", "automatica_confirmada"]),
        "pagos": leer(os.path.join(r1, "pagos.csv"),
                      usecols=["idPago", "deudor_id", "nrooperacion", "campana_id", "fecha_pago", "fecha_pago_con_hora", "fecha_registro",
                               "monto_soles_tc35", "moneda"]),
        "pagos_borrados": leer(os.path.join(r3, "eliminadas.csv")),
        "comp": leer(os.path.join(r3, "compromisos_v2.csv"), usecols=["idCompromiso", "deudor_id", "fecha_registro"]),
        "neg": leer(os.path.join(r3, "negociaciones_v2.csv"), usecols=["idNegociacion", "deudor_id", "fecha_registro"]),
        "campanas": leer(os.path.join(r1, "campanas.csv"), usecols=["idCampana", "fecha_inicio"]),
        "listas": leer(os.path.join(r4, "exposicion_manual_57.csv"),
                       usecols=["id_estrategia", "campana_id", "deudor_id", "fecha_inicio", "gestionado", "intentos", "fecha_registro",
                                "fecha_modificacion", "creado_post_corte"]),
        "compra": leer(os.path.join(r1, "capital_compra.csv"), usecols=["nrooperacion", "capital_compra"]),
    }


def monedas_operacion(f):
    """Moneda válida (S o D) de cada operación según el puente y la carga de las campañas de la 57.
    Devuelve (moneda_unica, sin_moneda, ops_con_valor_no_valido): moneda_unica[op] es None si cambia de verdad entre S y D."""
    cids = set(CAMPANAS)
    todo = pd.concat([f["puente"][f["puente"].campana_id.isin(cids)][["op_key", "moneda"]],
                      f["carga"][f["carga"].campana_id.isin(cids)][["op_key", "moneda"]]])
    todo["moneda"] = todo.moneda.fillna("").str.strip().str.upper()
    validas = todo[todo.moneda.isin(MONEDAS_VALIDAS)].groupby("op_key").moneda.unique()
    unica = {k: (v[0] if len(v) == 1 else None) for k, v in validas.items()}
    sin_moneda = set(todo.op_key) - set(unica)
    no_validas = set(todo[~todo.moneda.isin(MONEDAS_VALIDAS)].op_key)
    return unica, sin_moneda, no_validas


def ops_en_cuarentena(f):
    """Operaciones en cuarentena: cambian de verdad entre S y D, no tienen ninguna moneda válida, o se agregaron a mano."""
    unica, sin_moneda, _ = monedas_operacion(f)
    return {k for k, v in unica.items() if v is None} | sin_moneda | set(OPS_CUARENTENA_EXTRA)


# ───────────────────────────────────────────── 5. panel
def armar_panel(f, ops_cuar=None, pagos_cuar=None):
    """Arma el panel. Devuelve (panel, usados, controles); `usados` trae los insumos de cada fila para el validador."""
    ops_cuar = ops_en_cuarentena(f) if ops_cuar is None else set(ops_cuar)
    pagos_cuar = set(PAGOS_CUARENTENA) if pagos_cuar is None else set(pagos_cuar)
    unica, _, _ = monedas_operacion(f)
    nro2key = f["puente"].drop_duplicates("nrooperacion").set_index("nrooperacion").op_key

    B = f["B"].merge(f["puente"][["op_key", "idObligacion", "campana_id"]], on=["idObligacion", "campana_id"],
                     how="left", validate="one_to_one")
    B["freg"] = pd.to_datetime(B.fecha_registro)
    B["fret"] = pd.to_datetime(B.fecha_retiro, errors="coerce").where(B.retirado == "1")

    carga = f["carga"].copy()
    if carga.duplicated(["campana_id", "op_key"]).any():
        raise ValueError("La carga tiene más de una fila por campaña y operación")
    for col in ["capital", "deuda_total", "deuda_vencida", "monto_campania", "monto_camp_min", "dias_mora"]:
        carga[col] = pd.to_numeric(carga[col], errors="coerce")
    mon = carga.moneda.fillna("").str.strip().str.upper()
    carga["moneda_ok"] = mon.where(mon.isin(MONEDAS_VALIDAS), carga.op_key.map(unica))
    factor = np.where(carga.moneda_ok == "D", TC, 1.0)
    for col in ["capital", "deuda_total", "deuda_vencida", "monto_campania", "monto_camp_min"]:
        carga[col + "_soles"] = carga[col] * factor
    carga["freg_carga"] = pd.to_datetime(carga.fecha_registro)
    cols_carga = ["capital_soles", "deuda_total_soles", "deuda_vencida_soles", "monto_campania_soles", "monto_camp_min_soles",
                  "dias_mora", "desc_campania", "freg_carga"]

    compra = f["compra"].copy()
    if compra.nrooperacion.duplicated().any():
        raise ValueError("El archivo de compra repite operaciones")
    compra["op_key"] = compra.nrooperacion.map(nro2key)
    compra = compra.dropna(subset=["op_key"]).drop(columns=["nrooperacion"])
    compra["cap_compra"] = pd.to_numeric(compra.capital_compra, errors="coerce")
    compra = compra[compra.cap_compra.notna()]
    compra["cap_compra_soles"] = compra.cap_compra * np.where(compra.op_key.map(unica) == "D", TC, 1.0)
    compra = compra[["op_key", "cap_compra_soles"]]

    elim = f["elim"].copy()
    elim["freg"] = pd.to_datetime(elim.fecha_registro)
    elim["fret"] = pd.to_datetime(elim.fecha_modificacion)

    g = f["gest"]
    g = g[(g.automatica_confirmada == "0") & ~g.codigo.isin(["1111", "1112"])].copy()
    g["cod"] = g.codigo.astype(int)
    g["g_dt"] = pd.to_datetime(g.fecha_gestion.str[:10] + " " + g.hora_gestion.fillna("00:00:00"))
    g["avail"] = np.maximum(g.g_dt, pd.to_datetime(g.fecha_registro))
    g["mes_g"] = g.g_dt.dt.to_period("M")
    g["idg"] = pd.to_numeric(g.idGestion)

    pg = f["pagos"].copy()
    pg["op_key"] = pg.nrooperacion.map(nro2key)
    pg = pg.drop(columns=["nrooperacion"])
    pg["p_dt"] = pd.to_datetime(pg.fecha_pago_con_hora, errors="coerce").fillna(pd.to_datetime(pg.fecha_pago))
    pg["preg"] = pd.to_datetime(pg.fecha_registro)
    pg["soles"] = pd.to_numeric(pg.monto_soles_tc35)
    pg["cuarentena"] = pg.idPago.isin(pagos_cuar) | pg.op_key.isin(ops_cuar)
    pb = f["pagos_borrados"]
    pb = pb[pb.tipo_entidad == "PAGO_ELIMINADO_DETALLE"]
    pg_b = pd.DataFrame({"idPago": "borrado_" + pb.id_entidad.str.replace("PAGO_", "", regex=False).values,
                         "deudor_id": pb.deudor_id.values, "op_key": pb.op_key.values,
                         "preg": pd.to_datetime(pb.min_fecha_modificacion.values),
                         "borrado": pd.to_datetime(pb.max_fecha_modificacion.values)})
    pg_b["cuarentena"] = pg_b.op_key.isin(ops_cuar)
    hist = pd.concat([pg.assign(borrado=pd.NaT)[["idPago", "deudor_id", "preg", "borrado", "cuarentena"]],
                      pg_b[["idPago", "deudor_id", "preg", "borrado", "cuarentena"]]], ignore_index=True)
    hist = hist[~hist.cuarentena]

    co = f["comp"].copy()
    co["freg"] = pd.to_datetime(co.fecha_registro)
    ne = f["neg"].copy()
    ne["freg"] = pd.to_datetime(ne.fecha_registro)
    pu_all = f["puente"][["op_key", "campana_id"]].merge(
        f["campanas"].rename(columns={"idCampana": "campana_id"}), on="campana_id", how="left")
    pu_all["ini_camp"] = pd.to_datetime(pu_all.fecha_inicio)

    em = f["listas"].copy()
    em["fila_lista"] = np.arange(len(em))
    em_post = int((em.creado_post_corte == "1").sum())
    em = em[em.creado_post_corte == "0"].copy()
    em["freg"] = pd.to_datetime(em.fecha_registro)
    em["fini"] = pd.to_datetime(em.fecha_inicio)
    em["gest"] = pd.to_numeric(em.gestionado).fillna(0).astype(int)
    em["intentos"] = pd.to_numeric(em.intentos).fillna(0).astype(int)

    filas, controles = [], []
    usados = {k: [] for k in ("obligaciones", "gestiones", "pagos_hist", "pagos_etiqueta", "compromisos", "negociaciones", "listas")}
    for camp, ini in CAMPANAS.items():
        S = pd.Timestamp(ini)
        t0, t5 = fin_dia(S), fin_dia(S + pd.Timedelta(days=4))
        foto = fin_dia(S + pd.offsets.MonthEnd(0) + pd.Timedelta(days=5))
        cerrada = foto <= CORTE_DATOS
        lim_pagos = min(foto, CORTE_DATOS)

        ob = B[B.campana_id == camp].copy()
        if camp not in CARGAS_ANULADAS:
            ob = pd.concat([ob, elim[elim.campana_id == camp]], ignore_index=True)
        ob = ob.merge(carga[["campana_id", "op_key"] + cols_carga], on=["campana_id", "op_key"], how="left", validate="many_to_one")
        ob = ob.merge(compra, on="op_key", how="left", validate="many_to_one")
        primera = ob.groupby("deudor_id").freg.min()
        dia1_ids = set(primera[primera <= t0].index)
        nuevos = primera[(primera > t0) & (primera <= t5)]
        corte = pd.concat([pd.Series(t0, index=sorted(dia1_ids)), nuevos.map(fin_dia)])
        tipo = pd.Series("dia1", index=corte.index).where(corte.index.isin(dia1_ids), "alta_dias_2_5")
        vivas5 = ob[(ob.freg <= t5) & ~(ob.fret <= t5)]
        base = pd.DataFrame({"campana_id": camp, "mes": S.strftime("%Y-%m"), "deudor_id": corte.index, "corte": corte.values,
                             "tipo_entrada": tipo.values})
        base["en_universo_eval"] = base.deudor_id.isin(set(vivas5.deudor_id)).astype(int)
        d = base.deudor_id

        # Obligaciones visibles al corte; capital de la carga y, solo si no hay carga, del archivo de compra
        oc = ob.merge(base[["deudor_id", "corte"]], on="deudor_id")
        oc = oc[(oc.freg <= oc.corte) & ~(oc.fret <= oc.corte)].copy()
        oc["fuente_capital"] = np.where(oc.capital_soles.notna(), "carga", np.where(oc.cap_compra_soles.notna(), "compra", "sin_fuente"))
        oc["cap"] = oc.capital_soles.where(oc.capital_soles.notna(), oc.cap_compra_soles)
        oc["op_cuarentena"] = oc.op_key.isin(ops_cuar)
        agg = oc.groupby("deudor_id").agg(
            n_obligaciones=("freg", "size"), capital_soles=("cap", lambda s: s.sum(min_count=1)),
            capital_desde_compra=("fuente_capital", lambda s: int((s == "compra").sum())),
            capital_sin_fuente=("fuente_capital", lambda s: int((s == "sin_fuente").sum())),
            tiene_op_cuarentena=("op_cuarentena", lambda s: int(s.any())),
            deuda_total_carga=("deuda_total_soles", lambda s: s.sum(min_count=1)),
            deuda_vencida_carga=("deuda_vencida_soles", lambda s: s.sum(min_count=1)),
            oferta_carga=("monto_campania_soles", lambda s: s.sum(min_count=1)),
            oferta_min_carga=("monto_camp_min_soles", lambda s: s.sum(min_count=1)),
            mora_max_carga=("dias_mora", "max"))
        principal = oc.sort_values(["cap", "op_key"], ascending=[False, True]).drop_duplicates("deudor_id").set_index("deudor_id")
        agg["cosecha_principal"] = principal.cosecha
        agg["descuento_texto_principal"] = principal.desc_campania
        base = base.merge(agg, left_on="deudor_id", right_index=True, how="left")
        base["tramo_capital"] = tramo_capital(base.capital_soles)
        d = base.deudor_id
        usados["obligaciones"].append(oc.assign(campana_id=camp)[["campana_id", "deudor_id", "op_key", "fuente_capital"]])

        # Antigüedad
        ops = oc[["deudor_id", "op_key"]].dropna().drop_duplicates()
        hist_ops = ops.merge(pu_all[["op_key", "ini_camp"]], on="op_key").merge(base[["deudor_id", "corte"]], on="deudor_id")
        hist_ops = hist_ops[hist_ops.ini_camp <= hist_ops.corte]
        prim = hist_ops.groupby("deudor_id").ini_camp.min()
        base["antiguedad_meses"] = d.map(prim).pipe(
            lambda s: ((S.to_period("M") - s.dt.to_period("M")).apply(lambda x: x.n if pd.notna(x) else np.nan)))

        # Gestiones humanas disponibles al corte (sin 1111/1112)
        gx = g.merge(base[["deudor_id", "corte"]], on="deudor_id")
        gx = gx[gx.avail <= gx.corte]
        usados["gestiones"].append(gx.assign(campana_id=camp)[["campana_id", "deudor_id", "idGestion"]])
        m0, m1 = S.to_period("M"), S.to_period("M") - 1
        en_m1 = gx[gx.mes_g == m1]
        best_m1 = en_m1.groupby("deudor_id").cod.min()
        best_m26 = gx[(gx.mes_g < m1) & (gx.mes_g >= m1 - 5)].groupby("deudor_id").cod.min()
        best_hist = gx[gx.mes_g < m0].groupby("deudor_id").cod.min()
        ult_m1 = en_m1.sort_values(["g_dt", "idg"]).groupby("deudor_id").cod.last()
        cdx = gx[gx.cod.between(*CD)]
        meses_cd = cdx[(cdx.mes_g < m0) & (cdx.mes_g >= m0 - 6)].groupby("deudor_id").mes_g.nunique()
        ult_cd = cdx.groupby("deudor_id").g_dt.max()
        mes_actual = gx[gx.g_dt >= S]
        base["mejor_cod_m1"] = d.map(best_m1).fillna(1157).astype(int)
        base["mejor_cod_m2_m6"] = d.map(best_m26).fillna(1157).astype(int)
        base["mejor_cod_hist"] = d.map(best_hist).fillna(1157).astype(int)
        base["fue_cpp_m1"] = base.mejor_cod_m1.between(*CPP).astype(int)
        base["fue_cpp_m2_m6"] = base.mejor_cod_m2_m6.between(*CPP).astype(int)
        base["cd_m1"] = base.mejor_cod_m1.between(*CD).astype(int)
        base["meses_con_cd_6m"] = d.map(meses_cd).fillna(0).astype(int)
        base["dias_desde_ultimo_cd"] = (base.corte - d.map(ult_cd)).dt.days
        base["intentos_m1"] = d.map(en_m1.groupby("deudor_id").size()).fillna(0).astype(int)
        base["contactos_cd_m1"] = d.map(en_m1[en_m1.cod.between(*CD)].groupby("deudor_id").size()).fillna(0).astype(int)
        base["tasa_contacto_m1"] = (base.contactos_cd_m1 / base.intentos_m1).where(base.intentos_m1 > 0)
        base["intentos_3m"] = d.map(gx[(gx.mes_g < m0) & (gx.mes_g >= m0 - 3)].groupby("deudor_id").size()).fillna(0).astype(int)
        base["ultimo_cod_m1"] = d.map(ult_m1).fillna(1157).astype(int)
        base["gestiones_mes_hasta_corte"] = d.map(mes_actual.groupby("deudor_id").size()).fillna(0).astype(int)
        base["mejor_cod_mes_hasta_corte"] = d.map(mes_actual.groupby("deudor_id").cod.min()).fillna(1157).astype(int)

        # Antecedentes de pago: solo por fecha de registro; los borrados cuentan mientras existieron; sin cuarentena
        px = hist.merge(base[["deudor_id", "corte"]], on="deudor_id")
        px = px[(px.preg <= px.corte) & ~(px.borrado <= px.corte)]
        usados["pagos_hist"].append(px.assign(campana_id=camp)[["campana_id", "deudor_id", "idPago"]])
        base["pago_alguna_vez"] = d.isin(px.deudor_id).astype(int)
        base["n_pagos_hist"] = d.map(px.groupby("deudor_id").size()).fillna(0).astype(int)
        base["dias_desde_ultimo_registro_pago"] = (base.corte - d.map(px.groupby("deudor_id").preg.max())).dt.days
        base["pago_registrado_m1"] = d.isin(px[px.preg.dt.to_period("M") == m1].deudor_id).astype(int)
        base["pago_registrado_mes_hasta_corte"] = d.isin(px[px.preg >= S].deudor_id).astype(int)

        # Compromisos y negociaciones: solo existencia y registro
        cx = co.merge(base[["deudor_id", "corte"]], on="deudor_id")
        cx = cx[cx.freg <= cx.corte]
        usados["compromisos"].append(cx.assign(campana_id=camp)[["campana_id", "deudor_id", "idCompromiso"]])
        base["n_compromisos_hist"] = d.map(cx.groupby("deudor_id").size()).fillna(0).astype(int)
        base["n_compromisos_m1"] = d.map(cx[cx.freg.dt.to_period("M") == m1].groupby("deudor_id").size()).fillna(0).astype(int)
        base["dias_desde_ultimo_compromiso"] = (base.corte - d.map(cx.groupby("deudor_id").freg.max())).dt.days
        nx = ne.merge(base[["deudor_id", "corte"]], on="deudor_id")
        nx = nx[nx.freg <= nx.corte]
        usados["negociaciones"].append(nx.assign(campana_id=camp)[["campana_id", "deudor_id", "idNegociacion"]])
        base["n_negociaciones_hist"] = d.map(nx.groupby("deudor_id").size()).fillna(0).astype(int)
        base["n_negociaciones_m1"] = d.map(nx[nx.freg.dt.to_period("M") == m1].groupby("deudor_id").size()).fillna(0).astype(int)
        base["dias_desde_ultima_negociacion"] = (base.corte - d.map(nx.groupby("deudor_id").freg.max())).dt.days

        # Variable 25 (en estudio; fuera de la lista de A2 v1): listas de campañas anteriores, registradas e iniciadas al corte
        previas = [c for c in CAMPANAS if c < camp]
        lp = em[em.campana_id.isin(previas)].merge(base[["deudor_id", "corte"]], on="deudor_id")
        lx = lp[(lp.freg <= lp.corte) & (lp.fini <= lp.corte)]
        usados["listas"].append(lx.assign(campana_panel=camp)[["campana_panel", "deudor_id", "fila_lista"]])
        sin_dato = not em.campana_id.isin(previas).any()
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

        # Etiquetas (reglas de Analista): pagos de la campaña M en Crm_Sistema registrados hasta la foto; cuarentena aparte
        pm_all = pg[(pg.campana_id == camp) & (pg.preg <= lim_pagos)]
        cuar = pm_all[pm_all.cuarentena].merge(base[["deudor_id", "corte"]], on="deudor_id", how="left")
        pm = pm_all[~pm_all.cuarentena].merge(base[["deudor_id", "corte"]], on="deudor_id", how="left")
        fuera = pm[pm.corte.isna()]
        pm = pm[pm.corte.notna()]
        despues = pm[pm.p_dt > pm.corte]
        antes = pm[pm.p_dt <= pm.corte]
        usados["pagos_etiqueta"].append(pd.concat([despues.assign(parte="objetivo"), antes.assign(parte="antes")])
                                        .assign(campana_id=camp)[["campana_id", "deudor_id", "idPago", "parte"]])
        base["recaudo_objetivo_soles"] = d.map(despues.groupby("deudor_id").soles.sum()).fillna(0).round(2)
        base["pago_objetivo"] = (base.recaudo_objetivo_soles > 0).astype(int)
        base["recaudo_antes_lista_soles"] = d.map(antes.groupby("deudor_id").soles.sum()).fillna(0).round(2)
        cuar_desp = cuar[cuar.corte.notna() & (cuar.p_dt > cuar.corte)]
        base["recaudo_cuarentena_soles"] = d.map(cuar_desp.groupby("deudor_id").soles.sum()).fillna(0).round(2)
        base["etiqueta_cerrada"] = int(cerrada)
        filas.append(base)

        controles.append(dict(
            campana=camp, filas=len(base), dia1=int((base.tipo_entrada == "dia1").sum()),
            altas_dias_2_5=int((base.tipo_entrada == "alta_dias_2_5").sum()), en_universo_eval=int(base.en_universo_eval.sum()),
            pagos_campana=round(pm_all.soles.sum(), 2), objetivo=round(base.recaudo_objetivo_soles.sum(), 2),
            antes_lista=round(base.recaudo_antes_lista_soles.sum(), 2), fuera_del_panel=round(fuera.soles.sum(), 2),
            cuarentena=round(cuar.soles.sum(), 2), pagos_sin_fecha=int(pm.p_dt.isna().sum()),
            capital_desde_compra=int(base.capital_desde_compra.fillna(0).sum()), capital_sin_fuente=int(base.capital_sin_fuente.fillna(0).sum()),
            filas_con_op_cuarentena=int(base.tiene_op_cuarentena.fillna(0).sum()), etiqueta_cerrada=cerrada,
            lm_sin_dato=bool(sin_dato), lm_filas_usadas=len(lx), lm_excluidas_registro_posterior=int(len(lp) - len(lx))))

    panel = pd.concat(filas, ignore_index=True)
    usados = {k: pd.concat(v, ignore_index=True) for k, v in usados.items()}
    ctrl = pd.DataFrame(controles)
    ctrl.attrs["listas_creadas_post_corte_excluidas"] = em_post
    return panel, usados, ctrl


# ───────────────────────────────────────────── 6. validación por un camino aparte
def validar_panel(panel, usados, f, ops_cuar=None, pagos_cuar=None):
    """Comprueba el panel contra las fuentes, sin usar las tablas intermedias del armado. Devuelve la lista de fallas."""
    ops_cuar = ops_en_cuarentena(f) if ops_cuar is None else set(ops_cuar)
    pagos_cuar = set(PAGOS_CUARENTENA) if pagos_cuar is None else set(pagos_cuar)
    fallas = []
    clave = ["campana_id", "deudor_id"]
    p = panel.copy()
    p["corte_ts"] = pd.to_datetime(p.corte)
    if p.duplicated(clave).any():
        fallas.append(f"filas repetidas por campaña y deudor: {int(p.duplicated(clave).sum())}")
    cortes = p[clave + ["corte_ts"]]

    # 1. Cada insumo usado cumple el corte de su fila, con los valores de la fuente original
    g = f["gest"].copy()
    g["avail"] = np.maximum(pd.to_datetime(g.fecha_gestion.str[:10] + " " + g.hora_gestion.fillna("00:00:00")), pd.to_datetime(g.fecha_registro))
    ug = usados["gestiones"].merge(g[["idGestion", "avail", "codigo", "automatica_confirmada"]], on="idGestion", how="left").merge(cortes, on=clave)
    if ug.avail.isna().any():
        fallas.append(f"gestiones usadas que no están en la fuente: {int(ug.avail.isna().sum())}")
    if (ug.avail > ug.corte_ts).any():
        fallas.append(f"gestiones usadas posteriores al corte de su fila: {int((ug.avail > ug.corte_ts).sum())}")
    if (ug.codigo.isin(["1111", "1112"]) | (ug.automatica_confirmada != "0")).any():
        fallas.append("gestiones automáticas o 1111/1112 usadas")
    pg = f["pagos"].copy()
    nro2key = f["puente"].drop_duplicates("nrooperacion").set_index("nrooperacion").op_key
    pg["op_key"] = pg.nrooperacion.map(nro2key)
    pg = pg.drop(columns=["nrooperacion"])
    pg["preg"] = pd.to_datetime(pg.fecha_registro)
    pg["p_dt"] = pd.to_datetime(pg.fecha_pago_con_hora, errors="coerce").fillna(pd.to_datetime(pg.fecha_pago))
    pg["soles"] = pd.to_numeric(pg.monto_soles_tc35)
    pg["cuar"] = pg.idPago.isin(pagos_cuar) | pg.op_key.isin(ops_cuar)
    uh = usados["pagos_hist"]
    uh_vivos = uh[~uh.idPago.str.startswith("borrado_")].merge(pg[["idPago", "preg", "cuar"]], on="idPago", how="left").merge(cortes, on=clave)
    if uh_vivos.preg.isna().any():
        fallas.append(f"pagos de antecedentes que no están en la fuente: {int(uh_vivos.preg.isna().sum())}")
    if (uh_vivos.preg > uh_vivos.corte_ts).any():
        fallas.append(f"pagos de antecedentes registrados después del corte: {int((uh_vivos.preg > uh_vivos.corte_ts).sum())}")
    if uh_vivos.cuar.fillna(False).any():
        fallas.append(f"pagos en cuarentena usados como antecedentes: {int(uh_vivos.cuar.fillna(False).sum())}")
    for nombre, tabla, idcol in (("compromisos", "comp", "idCompromiso"), ("negociaciones", "neg", "idNegociacion")):
        fu = f[tabla][[idcol, "fecha_registro"]].copy()
        fu["freg"] = pd.to_datetime(fu.fecha_registro)
        u = usados[nombre].merge(fu[[idcol, "freg"]], on=idcol, how="left").merge(cortes, on=clave)
        if (u.freg > u.corte_ts).any() or u.freg.isna().any():
            fallas.append(f"{nombre} usados posteriores al corte o sin fuente: {int((u.freg > u.corte_ts).sum() + u.freg.isna().sum())}")
    em = f["listas"].copy()
    em["fila_lista"] = np.arange(len(em))
    ul = usados["listas"].merge(em, on="fila_lista", how="left", suffixes=("", "_fuente"))
    ul = ul.merge(cortes.rename(columns={"campana_id": "campana_panel"}), on=["campana_panel", "deudor_id"])
    malas = ((pd.to_datetime(ul.fecha_registro) > ul.corte_ts) | (pd.to_datetime(ul.fecha_inicio) > ul.corte_ts)
             | (ul.creado_post_corte != "0") | (ul.campana_id >= ul.campana_panel))
    if malas.any():
        fallas.append(f"filas de listas manuales que no cumplen las reglas de la variable 25: {int(malas.sum())}")

    # 2. Capital: toda obligación del día 1 tiene carga; las demás, compra; nunca el valor actual de obligacion
    uo = usados["obligaciones"].merge(p[clave + ["tipo_entrada"]], on=clave)
    sin_carga_dia1 = uo[(uo.tipo_entrada == "dia1") & (uo.fuente_capital != "carga")]
    if len(sin_carga_dia1):
        fallas.append(f"obligaciones del día 1 sin carga: {len(sin_carga_dia1)}")
    if (uo.fuente_capital == "sin_fuente").any():
        fallas.append(f"obligaciones sin fuente de capital con versión: {int((uo.fuente_capital == 'sin_fuente').sum())}")

    # 3. Recálculo independiente de variables y de la etiqueta, desde las fuentes
    g_h = g[(g.automatica_confirmada == "0") & ~g.codigo.isin(["1111", "1112"])]
    for camp, grupo in p.groupby("campana_id"):
        S = pd.Timestamp(CAMPANAS[camp])
        m1 = S.to_period("M") - 1
        foto = fin_dia(S + pd.offsets.MonthEnd(0) + pd.Timedelta(days=5))
        x = g_h.merge(grupo[["deudor_id", "corte_ts"]], on="deudor_id")
        x = x[(x.avail <= x.corte_ts)]
        mes = pd.to_datetime(x.fecha_gestion.str[:10] + " " + x.hora_gestion.fillna("00:00:00")).dt.to_period("M")
        intentos = x[mes == m1].groupby("deudor_id").size()
        dif = (grupo.deudor_id.map(intentos).fillna(0).astype(int).values != grupo.intentos_m1.astype(int).values).sum()
        if dif:
            fallas.append(f"{camp}: intentos_m1 distinto del recálculo en {dif} filas")
        y = pg[~pg.cuar].merge(grupo[["deudor_id", "corte_ts"]], on="deudor_id")
        y = y[y.preg <= y.corte_ts]
        n_vivos = y.groupby("deudor_id").size()
        n_panel = grupo.set_index("deudor_id").n_pagos_hist.astype(int)
        pbr = f["pagos_borrados"]
        pbr = pbr[pbr.tipo_entidad == "PAGO_ELIMINADO_DETALLE"]
        pbr = pbr.assign(preg=pd.to_datetime(pbr.min_fecha_modificacion), borrado=pd.to_datetime(pbr.max_fecha_modificacion))
        bb = pbr[~pbr.op_key.isin(ops_cuar)].merge(grupo[["deudor_id", "corte_ts"]], on="deudor_id")
        bb = bb[(bb.preg <= bb.corte_ts) & ~(bb.borrado <= bb.corte_ts)]
        borr = bb.groupby("deudor_id").size()
        esperado = grupo.deudor_id.map(n_vivos).fillna(0).astype(int) + grupo.deudor_id.map(borr).fillna(0).astype(int)
        dif = (esperado.values != n_panel.reindex(grupo.deudor_id).values).sum()
        if dif:
            fallas.append(f"{camp}: n_pagos_hist distinto del recálculo en {dif} filas")
        z = pg[(pg.campana_id == camp) & (pg.preg <= min(foto, CORTE_DATOS))]
        if z.p_dt.isna().any():
            fallas.append(f"{camp}: pagos sin fecha de pago")
        zz = z[~z.cuar].merge(grupo[["deudor_id", "corte_ts"]], on="deudor_id")
        obj = zz[zz.p_dt > zz.corte_ts].groupby("deudor_id").soles.sum()
        dif = (np.abs(grupo.deudor_id.map(obj).fillna(0).values - grupo.recaudo_objetivo_soles.astype(float).values) > 0.01).sum()
        if dif:
            fallas.append(f"{camp}: etiqueta distinta del recálculo en {dif} filas")
        ue = usados["pagos_etiqueta"]
        if ue[(ue.campana_id == camp)].idPago.isin(set(z[z.cuar].idPago)).any():
            fallas.append(f"{camp}: pagos en cuarentena dentro de la etiqueta")
        fuera = z[~z.cuar & ~z.deudor_id.isin(set(grupo.deudor_id))].soles.sum()
        total = z.soles.sum()
        partes = grupo.recaudo_objetivo_soles.astype(float).sum() + grupo.recaudo_antes_lista_soles.astype(float).sum() + fuera + z[z.cuar].soles.sum()
        if abs(total - partes) > 0.05:
            fallas.append(f"{camp}: el recaudo de la campaña no cuadra (diferencia S/ {total - partes:,.2f})")
    return fallas


# ───────────────────────────────────────────── 7. roles, lista cerrada y conjuntos de entrenamiento
def validar_lista(lista, roles):
    """La lista de variables de A2 solo puede tener columnas con rol «variable»."""
    r = roles.set_index("columna").rol
    fallas = [f"columna sin rol: {c}" for c in lista if c not in r.index]
    fallas += [f"columna que no es variable en la lista: {c} ({r[c]})" for c in lista if c in r.index and r[c] != "variable"]
    return fallas


def validar_entrenamiento(df):
    """Un conjunto para entrenar o evaluar solo puede tener filas del universo del día 5 con etiqueta cerrada."""
    fallas = []
    if (df.etiqueta_cerrada.astype(int) != 1).any():
        fallas.append(f"filas con etiqueta no cerrada: {int((df.etiqueta_cerrada.astype(int) != 1).sum())}")
    if (df.en_universo_eval.astype(int) != 1).any():
        fallas.append(f"filas fuera del universo del día 5: {int((df.en_universo_eval.astype(int) != 1).sum())}")
    return fallas
