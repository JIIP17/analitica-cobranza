# -*- coding: utf-8 -*-
"""
simular_rotacion_prioridades.py · Proyecto Cartera_A (cartera 57) · ANALISIS-009 / TAREA-046
Simulación descriptiva pedida por Analista (19-oct): cuánto cambian las prioridades P1–P4 de un día al otro si la lista se
recalcula cada noche, cada semana o se deja fija la del día 1, y cuánto del recaudo queda en P1 en cada caso.
NO es el modelo de recaudo ni una evaluación contra Crm_Sistema: usa un puntaje simple y transparente, solo con datos
ocurridos y registrados hasta la noche de cada día. Solo lee los CSV de datos_Agente_Ejecutor; guarda agregados.

Uso:     python simular_rotacion_prioridades.py [ruta_Proyecto_Cartera_A]
Salida:  simulacion_Equipo/rotacion_resumen.csv, rotacion_diaria.csv y resumen_simulacion.txt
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
R2 = os.path.join(R1, "ronda2")
OUT = os.path.join(BASE, "simulacion_Equipo")
CAMPANAS = {"782": "2026-08-01", "788": "2026-09-01", "793": "2026-10-01"}
CORTE_DATOS = pd.Timestamp("2026-10-19 13:02:44")   # corte de las extracciones de Agente_Ejecutor
P1_FIJO = 500                                       # P1 = 500 clientes (Analista, P13)
PCT_P2, PCT_P3 = 0.20, 0.30                         # P2 = 20% siguiente, P3 = 30% siguiente, P4 = resto
DECAIMIENTO = 0.8                                   # rotación: el capital pesa 0.8 ^ (intentos sin contacto en el mes)
NOCHES_SEMANA = {1, 8, 15, 22, 29}
OPCIONES = {                                        # nombre: (noches en que se recalcula, puntaje)
    "1_fija_dia1": ({1}, "B"),
    "2_semanal": (NOCHES_SEMANA, "B"),
    "3_diaria": (None, "B"),                        # None = todas las noches
    "4_diaria_sin_rotacion": (None, "A"),
}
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
    """Nivel de prioridad (1 = mejor). Etapas acumuladas de Analista (plan 4.1), sin 1111/1112."""
    n = np.full(len(df), 8)
    reglas = [
        (df.hist_ind, 7),
        (df.hist_cd, 6),
        (df.mes_cd, 5),
        (df.hist_cpp2, 4),
        (df.hist_cpp1, 3),
        (df.mes_cpp, 2),
        (df.mes_pp, 1),
    ]
    for cond, valor in reglas:          # de peor a mejor: la última condición que se cumple gana
        n = np.where(cond.values, valor, n)
    return n


def grupos(orden):
    """Asigna P1–P4 a una lista ya ordenada (índice = deudor)."""
    n = len(orden)
    r = np.arange(n)
    c1, c2 = P1_FIJO, P1_FIJO + round(PCT_P2 * n)
    c3 = c2 + round(PCT_P3 * n)
    g = np.where(r < c1, 1, np.where(r < c2, 2, np.where(r < c3, 3, 4)))
    return pd.Series(g, index=orden)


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
pg = pg[pg.idPago != "360622"]                      # cuarentena (manifiesto §4, regla 5)

B = leer(os.path.join(R1, "obligaciones_campana.csv"),
         usecols=["campana_id", "deudor_id", "Capital_soles", "fecha_registro", "retirado", "fecha_retiro"])

rng = np.random.default_rng(SEMILLA)
resumen, diaria = [], []
for camp, ini in CAMPANAS.items():
    S = pd.Timestamp(ini)
    fin_mes = S + pd.offsets.MonthEnd(0)
    ultima = fin_mes.day if CORTE_DATOS >= fin_mes + pd.Timedelta(days=1) else (CORTE_DATOS.normalize() - S).days

    def noche(d):
        return S + pd.Timedelta(days=d) - pd.Timedelta(seconds=1)

    # Universo: cargados hasta el día 5 y no retirados del todo hasta el día 5 (regla de Analista)
    ob = B[B.campana_id == camp].copy()
    ob["freg"] = pd.to_datetime(ob.fecha_registro)
    ob["fret"] = pd.to_datetime(ob.fecha_retiro, errors="coerce")
    ob["cap"] = pd.to_numeric(ob.Capital_soles, errors="coerce").fillna(0)
    ob = ob[ob.freg <= noche(5)]
    dd = ob.groupby("deudor_id").agg(entra=("freg", "min"), cap=("cap", "sum"), n_obl=("freg", "size"),
                                     n_ret=("retirado", lambda s: int((s == "1").sum())), fret_max=("fret", "max"))
    dd["retiro"] = dd.fret_max.where(dd.n_ret == dd.n_obl)
    dd = dd[~(dd.retiro <= noche(5))]
    dd["noche_entra"] = np.maximum(1, (dd.entra.dt.normalize() - S).dt.days + 1)
    dd["azar"] = rng.random(len(dd))
    ids = set(dd.index)

    # Historia anterior al mes (solo lo disponible antes del inicio)
    m1 = (S - pd.Timedelta(days=1)).to_period("M")
    gh = g[g.deudor_id.isin(ids) & (g.avail < S)]
    mes_g = gh.g_dt.dt.to_period("M")
    best_m1 = gh[mes_g == m1].groupby("deudor_id").cod.min()
    best_m26 = gh[(mes_g < m1) & (mes_g >= m1 - 5)].groupby("deudor_id").cod.min()
    best_all = gh.groupby("deudor_id").cod.min()
    ph = pg[pg.deudor_id.isin(ids) & (pg.preg < S)]
    mes_p = ph.p_dt.dt.to_period("M")
    pago_m1 = set(ph[mes_p == m1].deudor_id)
    pago_m26 = set(ph[(mes_p < m1) & (mes_p >= m1 - 5)].deudor_id)
    h = pd.DataFrame(index=dd.index)
    h["hist_cpp1"] = (best_m1.reindex(h.index) <= 1119).fillna(False) | h.index.isin(pago_m1)
    h["hist_cpp2"] = ~h.hist_cpp1 & ((best_m26.reindex(h.index) <= 1119).fillna(False) | h.index.isin(pago_m26))
    ba = best_all.reindex(h.index)
    h["hist_cd"] = (ba <= 1124).fillna(False)
    h["hist_ind"] = ba.between(1125, 1132).fillna(False)

    gm = g[g.deudor_id.isin(ids) & (g.g_dt >= S) & (g.g_dt <= fin_mes + pd.Timedelta(days=1))]
    pm = pg[(pg.campana_id == camp) & pg.deudor_id.isin(ids)].copy()

    # Puntajes de cada noche
    puntajes, activos = {}, {}
    for n in range(1, ultima + 1):
        c = noche(n)
        pagados = set(pm.loc[pm.preg <= c, "deudor_id"])
        act = dd[(dd.noche_entra <= n) & ~(dd.retiro <= c) & ~dd.index.isin(pagados)]
        x = gm[gm.avail <= c]
        fl = x.groupby("deudor_id")[["es_pp", "es_cpp", "es_cd", "es_ind"]].max()
        sc = x.groupby("deudor_id").es_sc.sum()
        f = h.loc[act.index].join(fl.rename(columns={"es_pp": "mes_pp", "es_cpp": "mes_cpp", "es_cd": "mes_cd", "es_ind": "mes_ind"}))
        f = f.fillna(False)
        f["mes_cd"] = f.mes_cd & ~f.mes_pp & ~f.mes_cpp
        f["hist_ind"] = f.hist_ind | f.mes_ind
        niv = nivel(f)
        nsc = sc.reindex(act.index).fillna(0).values
        peso_a = act.cap.values
        peso_b = act.cap.values * DECAIMIENTO ** nsc
        base = (9 - niv) * 1e12 + act.azar.values
        puntajes[n] = {"A": pd.Series(base + peso_a, index=act.index), "B": pd.Series(base + peso_b, index=act.index)}
        activos[n] = (act.index, pagados)

    # Primer pago del mes de cada cliente, posterior a su entrada a la lista
    pm = pm.join(dd[["noche_entra"]], on="deudor_id")
    pm["corte_entrada"] = pm.noche_entra.map(noche)
    eleg = pm[(pm.p_dt > pm.corte_entrada) & (pm.p_dt <= noche(ultima))]
    por_cliente = eleg.groupby("deudor_id").agg(primer=("p_dt", "min"), soles=("soles", "sum"))
    por_cliente["dia"] = (por_cliente.primer.dt.normalize() - S).dt.days + 1

    for nombre, (noches_ref, tipo) in OPCIONES.items():
        guardado, listas = {}, {}
        for n in range(1, ultima + 1):
            idx, _ = activos[n]
            pts = puntajes[n][tipo]
            refrescar = noches_ref is None or n in noches_ref
            for dlr in idx:
                if refrescar or dlr not in guardado:
                    guardado[dlr] = pts[dlr]
            orden = pd.Series({dlr: guardado[dlr] for dlr in idx}).sort_values(ascending=False).index
            listas[n] = grupos(orden)
        # Rotación de P1 y cambios de grupo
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
            _, pagados_n = activos[n]
            ret_n = set(dd.index[dd.retiro <= noche(n)])
            comunes = prev.index.intersection(listas[n].index)
            cambio = (prev.loc[comunes] != listas[n].loc[comunes]).mean()
            diaria.append(dict(campana=camp, opcion=nombre, noche=n, activos=len(listas[n]),
                               p1_cambia_pct=round(100 * len(salen) / max(len(p1_prev), 1), 2),
                               salen_por_pago=len(salen & pagados_n), salen_por_retiro=len(salen & ret_n),
                               salen_desplazados=len(salen - pagados_n - ret_n),
                               cambia_de_grupo_pct=round(100 * cambio, 2)))
        # Captura: ¿estaba en P1 (o P1+P2) la noche anterior a su primer pago?
        cap1 = cap12 = azar = 0.0
        pagadores_p1 = 0
        for dlr, r in por_cliente.iterrows():
            t = int(r.dia)
            lista = listas.get(t - 1)
            if lista is None or dlr not in lista.index:
                continue
            gr = lista[dlr]
            cap1 += r.soles if gr == 1 else 0
            cap12 += r.soles if gr <= 2 else 0
            pagadores_p1 += int(gr == 1)
            azar += r.soles * min(1.0, P1_FIJO / len(lista))
        tot = por_cliente.soles.sum()
        dia_op = pd.DataFrame([z for z in diaria if z["campana"] == camp and z["opcion"] == nombre])
        resumen.append(dict(
            campana=camp, opcion=nombre, noches=ultima, clientes_universo=len(dd),
            p1_cambia_pct_prom=round(dia_op.p1_cambia_pct.mean(), 1),
            p1_cambia_pct_mediana=round(dia_op.p1_cambia_pct.median(), 1),
            p1_cambia_pct_max=round(dia_op.p1_cambia_pct.max(), 1),
            salen_p1_por_pago_prom=round(dia_op.salen_por_pago.mean(), 1),
            salen_p1_desplazados_prom=round(dia_op.salen_desplazados.mean(), 1),
            cambia_de_grupo_pct_prom=round(dia_op.cambia_de_grupo_pct.mean(), 1),
            clientes_distintos_en_p1=len(en_p1),
            noches_en_p1_prom=round(np.mean(list(en_p1.values())), 1),
            clientes_que_pagan=len(por_cliente), recaudo_soles=round(tot, 2),
            pagadores_en_p1=pagadores_p1,
            captura_p1_pct=round(100 * cap1 / tot, 1) if tot else None,
            captura_p1p2_pct=round(100 * cap12 / tot, 1) if tot else None,
            captura_p1_al_azar_pct=round(100 * azar / tot, 1) if tot else None))
    # Racha más larga sin pagos en el mes (por fecha de pago, campaña de la 57)
    dias_pago = set((pm.p_dt.dt.normalize() - S).dt.days + 1)
    racha = mejor = 0
    for d in range(1, ultima + 1):
        racha = 0 if d in dias_pago else racha + 1
        mejor = max(mejor, racha)
    log(f"{camp}: noches simuladas {ultima} | clientes {len(dd)} | racha más larga sin ningún pago: {mejor} días")

# ───────────────────────────────────────────── 6. guardado
res = pd.DataFrame(resumen)
res.to_csv(os.path.join(OUT, "rotacion_resumen.csv"), index=False, encoding="utf-8-sig")
pd.DataFrame(diaria).to_csv(os.path.join(OUT, "rotacion_diaria.csv"), index=False, encoding="utf-8-sig")
log(res.to_string())
with open(os.path.join(OUT, "resumen_simulacion.txt"), "w", encoding="utf-8-sig") as fh:
    fh.write("\n".join(lineas) + "\n")

# ───────────────────────────────────────────── 7. resultado
print(f"✅ Listo: {OUT}")
print(f"⏱️ {time.perf_counter() - inicio:.1f} s")
