# -*- coding: utf-8 -*-
"""
simular_rotacion_prioridades_v3.py · Proyecto Cartera_A (cartera 57) · ANALISIS-009 / TAREA-046
Versión 3: igual que la v2, pero el capital de las obligaciones sin carga sale del archivo de compra (R4-02, §18).
Donde no hay compra (CARTERA_G01 en mayo y CARTERA_E06 en setiembre) hay dos variantes: «compra_o_B» usa el valor actual de B
(como la v2) y «compra_o_cero» lo deja sin dato (capital 0, al final de la lista). Así se mide cuánto depende la
simulación del capital sin versión.
Versión 2 de la simulación descriptiva de rotación de prioridades, corregida según R3-03 (ANALISIS-009 §13):
  - la lista de cada noche usa solo las obligaciones cargadas y no retiradas hasta esa noche (las altas entran el día
    que llegan; los retiros se aplican cuando se conocen, con la fecha aproximada de retiro);
  - el capital sale de la carga de inicio de mes (obligaciontemporal) y, para las altas posteriores, del valor de B;
  - un cliente sale de la lista cuando su pago ocurrió y se registró hasta esa noche;
  - la población que se evalúa (lista al cierre del día 5, regla de Analista) se aplica después, sin cambiar las listas;
  - cubre mayo a octubre (octubre parcial) e incluye en mayo las obligaciones borradas después del día 5; la carga
    anulada de junio (3-jun) queda fuera por decisión de Analista.
NO es el modelo ni una evaluación contra Crm_Sistema: es un puntaje simple y transparente. Solo lee CSV; guarda agregados.

Uso:     python simular_rotacion_prioridades_v3.py [ruta_Proyecto_Cartera_A] [compra_o_B | compra_o_cero]
Salida:  simulacion_Equipo/rotacion_resumen_v3_<variante>.csv, rotacion_diaria_v3_<variante>.csv y resumen_simulacion_v3_<variante>.txt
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
VARIANTE = sys.argv[2] if len(sys.argv) > 2 else "compra_o_B"
if VARIANTE not in ("compra_o_B", "compra_o_cero"):
    sys.exit("Variante no válida: use compra_o_B o compra_o_cero")

# ───────────────────────────────────────────── 3. configuración
R1 = os.path.join(BASE, "datos_Agente_Ejecutor")
R2, R4 = os.path.join(R1, "ronda2"), os.path.join(R1, "ronda4")
OUT = os.path.join(BASE, "simulacion_Equipo")
CAMPANAS = {"754": "2026-05-01", "764": "2026-06-01", "777": "2026-07-01",
            "782": "2026-08-01", "788": "2026-09-01", "793": "2026-10-01"}
CORTE_DATOS = pd.Timestamp("2026-10-19 13:02:44")
TC = 3.5
P1_FIJO, PCT_P2, PCT_P3 = 500, 0.20, 0.30
DECAIMIENTO = 0.8
NOCHES_SEMANA = {1, 8, 15, 22, 29}
OPCIONES = {
    "1_fija_dia1_con_relleno": ({1}, "B"),
    "2_semanal": (NOCHES_SEMANA, "B"),
    "3_diaria": (None, "B"),
    "4_diaria_sin_rotacion": (None, "A"),
}
CUARENTENA_PAGOS = {"360622"}
CARGAS_ANULADAS = {"764"}   # Analista (19-oct): la carga del 3-jun (N obligaciones borradas) queda fuera
SEMILLA = 42
lineas = []


# ───────────────────────────────────────────── 4. funciones
def log(*partes):
    texto = " ".join(str(p) for p in partes)
    print(texto)
    lineas.append(texto)


def leer(ruta, **kw):
    return pd.read_csv(ruta, dtype=str, encoding="utf-8-sig", **kw)


def nivel(df):
    n = np.full(len(df), 8)
    for cond, valor in [(df.hist_ind, 7), (df.hist_cd, 6), (df.mes_cd, 5), (df.hist_cpp2, 4),
                        (df.hist_cpp1, 3), (df.mes_cpp, 2), (df.mes_pp, 1)]:
        n = np.where(cond.values, valor, n)
    return n


def grupos(orden):
    n = len(orden)
    r = np.arange(n)
    c1, c2 = P1_FIJO, P1_FIJO + round(PCT_P2 * n)
    c3 = c2 + round(PCT_P3 * n)
    return pd.Series(np.where(r < c1, 1, np.where(r < c2, 2, np.where(r < c3, 3, 4))), index=orden)


# ───────────────────────────────────────────── 5. ejecución
g = leer(os.path.join(R2, "gestiones_v2.csv"),
         usecols=["deudor_id", "fecha_gestion", "hora_gestion", "fecha_registro", "codigo", "automatica_confirmada"])
g = g[(g.automatica_confirmada == "0") & ~g.codigo.isin(["1111", "1112"])].copy()
g["cod"] = g.codigo.astype(int)
g["g_dt"] = pd.to_datetime(g.fecha_gestion.str[:10] + " " + g.hora_gestion.fillna("00:00:00"))
g["avail"] = np.maximum(g.g_dt, pd.to_datetime(g.fecha_registro))
for col, (lo, hi) in {"es_pp": (1114, 1117), "es_cpp": (1118, 1119), "es_cd": (1113, 1124),
                      "es_ind": (1125, 1132), "es_sc": (1133, 9999)}.items():
    g[col] = g.cod.between(lo, hi)

pg = leer(os.path.join(R1, "pagos.csv"),
          usecols=["idPago", "deudor_id", "campana_id", "fecha_pago", "fecha_pago_con_hora", "fecha_registro", "monto_soles_tc35"])
pg["p_dt"] = pd.to_datetime(pg.fecha_pago_con_hora, errors="coerce").fillna(pd.to_datetime(pg.fecha_pago))
pg["preg"] = pd.to_datetime(pg.fecha_registro)
pg["soles"] = pd.to_numeric(pg.monto_soles_tc35)
pg["conocido"] = np.maximum(pg.p_dt, pg.preg)          # ocurrió y se registró
pg = pg[~pg.idPago.isin(CUARENTENA_PAGOS)]

B = leer(os.path.join(R1, "obligaciones_campana.csv"),
         usecols=["idObligacion", "campana_id", "deudor_id", "Capital_soles", "fecha_registro", "retirado", "fecha_retiro"])
pu = leer(os.path.join(R2, "puente_operacion.csv"), usecols=["op_key", "idObligacion", "campana_id"])
B = B.merge(pu, on=["idObligacion", "campana_id"], how="left", validate="one_to_one")
carga = leer(os.path.join(R4, "obligaciontemporal_57.csv"), usecols=["Campana_id", "op_key", "moneda", "capital"])
carga["cap_carga"] = pd.to_numeric(carga.capital, errors="coerce") * np.where(carga.moneda == "D", TC, 1.0)
carga = carga.rename(columns={"Campana_id": "campana_id"})[["campana_id", "op_key", "cap_carga"]].drop_duplicates(["campana_id", "op_key"])
elim = leer(os.path.join(R4, "eliminadas_detalle.csv"),
            usecols=["op_key", "deudor_id", "campana_id", "fecha_registro", "fecha_modificacion"])
# Archivo de compra: capital fijo por operación (el número de operación solo se usa en memoria)
pu_n = leer(os.path.join(R2, "puente_operacion.csv"), usecols=["op_key", "nrooperacion", "moneda"])
pu_n["m"] = pu_n.moneda.fillna("").str.strip().str.upper()
mon_ok = pu_n[pu_n.m.isin(["S", "D"])].groupby("op_key").m.agg(lambda s: s.iloc[0] if s.nunique() == 1 else None)
nro2key = pu_n.drop_duplicates("nrooperacion").set_index("nrooperacion").op_key
compra = leer(os.path.join(R1, "capital_compra.csv"), usecols=["nrooperacion", "capital_compra"])
compra["op_key"] = compra.nrooperacion.map(nro2key)
compra = compra.dropna(subset=["op_key"]).drop(columns=["nrooperacion"])
compra["cap_compra"] = pd.to_numeric(compra.capital_compra, errors="coerce") * np.where(compra.op_key.map(mon_ok) == "D", TC, 1.0)
compra = compra.dropna(subset=["cap_compra"])[["op_key", "cap_compra"]]

rng = np.random.default_rng(SEMILLA)
resumen, diaria = [], []
for camp, ini in CAMPANAS.items():
    S = pd.Timestamp(ini)
    fin_mes = S + pd.offsets.MonthEnd(0)
    ultima = fin_mes.day if CORTE_DATOS >= fin_mes + pd.Timedelta(days=1) else (CORTE_DATOS.normalize() - S).days

    def noche(d):
        return S + pd.Timedelta(days=d) - pd.Timedelta(seconds=1)

    # Obligaciones de la campaña con su fecha de llegada, retiro aproximado y capital
    ob = B[B.campana_id == camp].copy()
    ob["freg"] = pd.to_datetime(ob.fecha_registro)
    ob["fret"] = pd.to_datetime(ob.fecha_retiro, errors="coerce").where(ob.retirado == "1")
    ob = ob.merge(carga, on=["campana_id", "op_key"], how="left").merge(compra, on="op_key", how="left", validate="many_to_one")
    respaldo = pd.to_numeric(ob.Capital_soles, errors="coerce") if VARIANTE == "compra_o_B" else 0.0
    ob["cap"] = ob.cap_carga.fillna(ob.cap_compra).fillna(respaldo).fillna(0)
    ob["fuente_cap"] = np.where(ob.cap_carga.notna(), "carga", np.where(ob.cap_compra.notna(), "compra",
                                                                         "B" if VARIANTE == "compra_o_B" else "sin_dato"))
    # Mayo: obligaciones borradas después del día 5 (siguen en el universo; se retiran en su fecha aproximada).
    # Junio: la carga anulada del 3-jun no entra (Analista).
    e = elim[(elim.campana_id == camp) & (camp not in CARGAS_ANULADAS)].copy()
    if len(e):
        e["freg"] = pd.to_datetime(e.fecha_registro)
        e["fret"] = pd.to_datetime(e.fecha_modificacion)
        e = e.merge(carga, on=["campana_id", "op_key"], how="left")
        e["cap"] = e.cap_carga.fillna(0)
        e["fuente_cap"] = "carga"
        ob = pd.concat([ob, e[["deudor_id", "freg", "fret", "cap", "fuente_cap"]]], ignore_index=True)
    log(f"{camp}: obligaciones {len(ob)} | capital de la carga: {int((ob.fuente_cap == 'carga').sum())} | de la compra: "
        f"{int((ob.fuente_cap == 'compra').sum())} | de B: {int((ob.fuente_cap == 'B').sum())} | sin dato: {int((ob.fuente_cap == 'sin_dato').sum())}")

    deudores = ob.deudor_id.unique()
    azar = pd.Series(rng.random(len(deudores)), index=deudores)
    primera = ob.groupby("deudor_id").freg.min()
    noche_entra = np.maximum(1, (primera.dt.normalize() - S).dt.days + 1)

    # Universo que se evalúa: lista al cierre del día 5 (regla de Analista), con retiros aproximados
    c5 = noche(5)
    vivas5 = ob[(ob.freg <= c5) & ~(ob.fret <= c5)]
    eval_ids = set(vivas5.deudor_id)

    # Historia anterior al mes
    ids = set(deudores)
    m1 = (S - pd.Timedelta(days=1)).to_period("M")
    gh = g[g.deudor_id.isin(ids) & (g.avail < S)]
    mes_g = gh.g_dt.dt.to_period("M")
    best_m1 = gh[mes_g == m1].groupby("deudor_id").cod.min()
    best_m26 = gh[(mes_g < m1) & (mes_g >= m1 - 5)].groupby("deudor_id").cod.min()
    best_all = gh.groupby("deudor_id").cod.min()
    ph = pg[pg.deudor_id.isin(ids) & (pg.conocido < S)]
    mes_p = ph.p_dt.dt.to_period("M")
    pago_m1 = set(ph[mes_p == m1].deudor_id)
    pago_m26 = set(ph[(mes_p < m1) & (mes_p >= m1 - 5)].deudor_id)
    h = pd.DataFrame(index=pd.Index(deudores, name="deudor_id"))
    h["hist_cpp1"] = (best_m1.reindex(h.index) <= 1119).fillna(False).astype(bool) | h.index.isin(pago_m1)
    h["hist_cpp2"] = ~h.hist_cpp1 & ((best_m26.reindex(h.index) <= 1119).fillna(False).astype(bool) | h.index.isin(pago_m26))
    ba = best_all.reindex(h.index)
    h["hist_cd"] = (ba <= 1124).fillna(False).astype(bool)
    h["hist_ind"] = ba.between(1125, 1132).fillna(False).astype(bool)

    gm = g[g.deudor_id.isin(ids) & (g.g_dt >= S) & (g.g_dt <= fin_mes + pd.Timedelta(days=1))]
    pm = pg[(pg.campana_id == camp) & pg.deudor_id.isin(ids)].copy()

    puntajes, activos = {}, {}
    for n in range(1, ultima + 1):
        c = noche(n)
        vivas = ob[(ob.freg <= c) & ~(ob.fret <= c)]
        cap = vivas.groupby("deudor_id").cap.sum()
        pagados = set(pm.loc[pm.conocido <= c, "deudor_id"])
        idx = cap.index[~cap.index.isin(pagados)]
        x = gm[gm.avail <= c]
        fl = x.groupby("deudor_id")[["es_pp", "es_cpp", "es_cd", "es_ind"]].max()
        sc = x.groupby("deudor_id").es_sc.sum()
        f = h.loc[idx].join(fl.rename(columns={"es_pp": "mes_pp", "es_cpp": "mes_cpp", "es_cd": "mes_cd", "es_ind": "mes_ind"}))
        f = f.infer_objects(copy=False).fillna(False).astype(bool)
        f["mes_cd"] = f.mes_cd & ~f.mes_pp & ~f.mes_cpp
        f["hist_ind"] = f.hist_ind | f.mes_ind
        niv = nivel(f)
        nsc = sc.reindex(idx).fillna(0).values
        base = (9 - niv) * 1e12 + azar.reindex(idx).values
        capv = cap.reindex(idx).values
        puntajes[n] = {"A": pd.Series(base + capv, index=idx), "B": pd.Series(base + capv * DECAIMIENTO ** nsc, index=idx)}
        activos[n] = (idx, pagados, set(vivas.deudor_id))

    # Pagos que se evalúan: del universo del día 5, posteriores a la entrada del cliente a la lista
    pm = pm[pm.deudor_id.isin(eval_ids)].copy()
    pm["corte_entrada"] = pm.deudor_id.map(noche_entra).map(noche)
    eleg = pm[(pm.p_dt > pm.corte_entrada) & (pm.p_dt <= noche(ultima))].copy()
    eleg["dia"] = (eleg.p_dt.dt.normalize() - S).dt.days + 1
    por_cliente = eleg.groupby("deudor_id").agg(dia=("dia", "min"), soles=("soles", "sum"))

    for nombre, (noches_ref, tipo) in OPCIONES.items():
        guardado, listas = {}, {}
        for n in range(1, ultima + 1):
            idx, _, _ = activos[n]
            pts = puntajes[n][tipo]
            refrescar = noches_ref is None or n in noches_ref
            for dlr in idx:
                if refrescar or dlr not in guardado:
                    guardado[dlr] = pts[dlr]
            orden = pd.Series({dlr: guardado[dlr] for dlr in idx}).sort_values(ascending=False).index
            listas[n] = grupos(orden)
        en_p1 = {}
        for n in range(1, ultima + 1):
            p1 = set(listas[n][listas[n] == 1].index)
            for dlr in p1:
                en_p1[dlr] = en_p1.get(dlr, 0) + 1
            if n == 1:
                continue
            prev = listas[n - 1]
            p1_prev = set(prev[prev == 1].index)
            salen = p1_prev - p1
            _, pagados_n, vivos_n = activos[n]
            comunes = prev.index.intersection(listas[n].index)
            diaria.append(dict(campana=camp, opcion=nombre, noche=n, en_lista=len(listas[n]),
                               p1_cambia_pct=round(100 * len(salen) / max(len(p1_prev), 1), 2),
                               salen_por_pago=len(salen & pagados_n), salen_por_retiro=len(salen - pagados_n - vivos_n),
                               salen_desplazados=len((salen - pagados_n) & vivos_n),
                               cambia_de_prioridad_pct=round(100 * (prev.loc[comunes] != listas[n].loc[comunes]).mean(), 2)))
        cap_cli = cap_cli12 = azar_cli = 0.0
        for dlr, r in por_cliente.iterrows():
            lista = listas.get(int(r.dia) - 1)
            if lista is None or dlr not in lista.index:
                continue
            gr = lista[dlr]
            cap_cli += r.soles if gr == 1 else 0
            cap_cli12 += r.soles if gr <= 2 else 0
            azar_cli += r.soles * min(1.0, P1_FIJO / len(lista))
        cap_pago = 0.0
        for _, r in eleg.iterrows():
            lista = listas.get(int(r.dia) - 1)
            if lista is not None and r.deudor_id in lista.index and lista[r.deudor_id] == 1:
                cap_pago += r.soles
        tot = por_cliente.soles.sum()
        d_op = pd.DataFrame([z for z in diaria if z["campana"] == camp and z["opcion"] == nombre])
        resumen.append(dict(
            campana=camp, opcion=nombre, noches=ultima, clientes_evaluados=len(eval_ids),
            p1_cambia_pct_prom=round(d_op.p1_cambia_pct.mean(), 1), p1_cambia_pct_max=round(d_op.p1_cambia_pct.max(), 1),
            salen_p1_por_pago_prom=round(d_op.salen_por_pago.mean(), 1), salen_p1_desplazados_prom=round(d_op.salen_desplazados.mean(), 1),
            cambia_de_prioridad_pct_prom=round(d_op.cambia_de_prioridad_pct.mean(), 1),
            clientes_distintos_en_p1=len(en_p1), clientes_que_pagan=len(por_cliente), recaudo_soles=round(tot, 2),
            captura_p1_por_cliente_pct=round(100 * cap_cli / tot, 1) if tot else None,
            captura_p1_por_pago_pct=round(100 * cap_pago / tot, 1) if tot else None,
            captura_p1p2_por_cliente_pct=round(100 * cap_cli12 / tot, 1) if tot else None,
            captura_p1_al_azar_pct=round(100 * azar_cli / tot, 1) if tot else None))

# ───────────────────────────────────────────── 6. guardado
res = pd.DataFrame(resumen)
res.to_csv(os.path.join(OUT, f"rotacion_resumen_v3_{VARIANTE}.csv"), index=False, encoding="utf-8-sig")
pd.DataFrame(diaria).to_csv(os.path.join(OUT, f"rotacion_diaria_v3_{VARIANTE}.csv"), index=False, encoding="utf-8-sig")
log(res.to_string())
with open(os.path.join(OUT, f"resumen_simulacion_v3_{VARIANTE}.txt"), "w", encoding="utf-8-sig") as fh:
    fh.write("\n".join(lineas) + "\n")

# ───────────────────────────────────────────── 7. resultado
print(f"✅ Listo: {OUT}")
print(f"⏱️ {time.perf_counter() - inicio:.1f} s")
