# -*- coding: utf-8 -*-
"""
entrenar_a2_v1.py · Proyecto Cartera_A (cartera 57) · ANALISIS-009 (A2 v1) / ANALISIS-010 · Equipo
Entrena el modelo v1 con el protocolo fijo del plan §12 (OK de Analista del 20-oct: entrenar ya; AS audita al final).
- Datos: panel_Equipo\\panel_dia1_v2.csv, solo filas del día 1, universo del día 5 y etiqueta cerrada (mayo–setiembre).
- X: solo las 36 variables de lista_variables_A2_v1.txt. Etiqueta: pago_objetivo; métrica principal: % del recaudo
  objetivo en los 500 primeros (P1); secundaria: AUC y Brier.
- Pliegue de evaluación: entrena mayo–junio, ajusta con julio, prueba setiembre (una sola vez).
- Modelo de producción: entrena mayo–agosto, ajusta y calibra con setiembre; sin reentrenar (plan §12.1).
- Candidatos: regresión logística (C 0.01–100) y XGBoost (30 combinaciones de la grilla fija, semilla 42); dos órdenes:
  probabilidad y probabilidad × capital. Se elige con el mes de ajuste. Líneas base: puntaje simple (el del Docker hoy),
  solo capital y azar.
Uso: python -B entrenar_a2_v1.py <ruta Proyecto_Cartera_A>
"""
import itertools
import json
import os
import sys
import time

import joblib
import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, OrdinalEncoder, StandardScaler
from xgboost import XGBClassifier

BASE = sys.argv[1]
APP = os.path.join(BASE, "app_modelo_cartera_a")
OUT = os.path.join(BASE, "modelo_Equipo")
sys.path.insert(0, APP)
from cartera_a import config as C  # noqa: E402
from cartera_a.extraer import desde_csv  # noqa: E402
from cartera_a.puntaje import preparar_X, puntaje_simple  # noqa: E402
from cartera_a.variables import variables_noche  # noqa: E402

inicio = time.perf_counter()
lineas = []
def log(*p):
    s = " ".join(str(x) for x in p); print(s, flush=True); lineas.append(s)

VARS = C.VARIABLES_A2_V1
lista = [x.strip() for x in open(os.path.join(BASE, "panel_Equipo", "lista_variables_A2_v1.txt"), encoding="utf-8") if x.strip() and not x.startswith("#")]
assert lista == VARS, "La lista de la app no es la lista cerrada A2 v1"
p = pd.read_csv(os.path.join(BASE, "panel_Equipo", "panel_dia1_v2.csv"), dtype=str, encoding="utf-8-sig")
p = p[(p.tipo_entrada == "dia1") & (p.en_universo_eval == "1") & (p.etiqueta_cerrada == "1")].copy()
p["y"] = p.pago_objetivo.astype(int)
p["rec"] = p.recaudo_objetivo_soles.astype(float)
p["cap"] = pd.to_numeric(p.capital_soles, errors="coerce").fillna(0)
log("Filas para entrenar y evaluar:", len(p), "| pagan por campaña:", p.groupby("campana_id").y.sum().to_dict())

NUM = [c for c in VARS if c != "cosecha_principal"]
def pipe_lr(Cv):
    pre = ColumnTransformer([
        ("num", Pipeline([("imp", SimpleImputer(strategy="median", add_indicator=True)), ("esc", StandardScaler())]), NUM),
        ("cat", OneHotEncoder(handle_unknown="ignore", min_frequency=20), ["cosecha_principal"])])
    return Pipeline([("tipos", FunctionTransformer(preparar_X)), ("pre", pre),
                     ("m", LogisticRegression(C=Cv, max_iter=2000, random_state=42))])
def pipe_xgb(h):
    pre = ColumnTransformer([("num", "passthrough", NUM),
                             ("cat", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1), ["cosecha_principal"])])
    return Pipeline([("tipos", FunctionTransformer(preparar_X)), ("pre", pre),
                     ("m", XGBClassifier(max_depth=h[0], learning_rate=h[1], n_estimators=h[2], min_child_weight=h[3],
                                         subsample=h[4], colsample_bytree=h[5], random_state=42, n_jobs=2,
                                         eval_metric="logloss", tree_method="hist"))])
grilla = list(itertools.product([2, 3, 4], [0.03, 0.05, 0.1], [100, 200, 400], [1, 5, 10], [0.7, 0.9], [0.7, 0.9]))
rng = np.random.default_rng(42)
xgb_h = [grilla[i] for i in sorted(rng.choice(len(grilla), 30, replace=False))]
CANDIDATOS = [("LR", c, lambda c=c: pipe_lr(c)) for c in [0.01, 0.1, 1, 10, 100]] + \
             [("XGB", h, lambda h=h: pipe_xgb(h)) for h in xgb_h]

def captura(df, puntaje, n=C.P1_FIJO):
    orden = df.assign(s=puntaje).sort_values("s", ascending=False, kind="mergesort")
    return 100 * orden.rec.head(n).sum() / df.rec.sum()

def puntuar(m, df, orden):
    prob = m.predict_proba(df[VARS])[:, 1]
    return prob * df.cap.values if orden == "prob_x_capital" else prob, prob

def elegir(entreno, ajuste):
    res = []
    for tipo, h, hacer in CANDIDATOS:
        m = hacer().fit(entreno[VARS], entreno.y)
        for orden in ("prob", "prob_x_capital"):
            s, prob = puntuar(m, ajuste, orden)
            res.append(dict(tipo=tipo, h=str(h), orden=orden, captura=captura(ajuste, s), auc=roc_auc_score(ajuste.y, prob)))
    r = pd.DataFrame(res).sort_values(["captura", "auc"], ascending=False)
    return r

# Puntaje simple (el del Docker hoy) en el día 1 de cada campaña, con el código de la app
simple = {}
for camp, ini in [("754", "2026-05-01"), ("764", "2026-06-01"), ("777", "2026-07-01"), ("782", "2026-08-01"), ("788", "2026-09-01")]:
    corte = pd.Timestamp(ini) + pd.Timedelta(hours=23, minutes=59, seconds=59)
    t, _ = variables_noche(desde_csv(os.path.join(BASE, "datos_Agente_Ejecutor"), corte), corte)
    s, _ = puntaje_simple(t, camp)
    simple.update({(camp, d): v for d, v in zip(t.deudor_id, s)})
p["simple"] = [simple.get((c, d), np.nan) for c, d in zip(p.campana_id, p.deudor_id)]

# ── Pliegue de evaluación: entrena mayo–junio, ajusta julio, prueba setiembre
ent, aju, pru = p[p.campana_id.isin(["754", "764"])], p[p.campana_id == "777"], p[p.campana_id == "788"]
r = elegir(ent, aju)
log("\nPliegue de evaluación · 5 mejores en julio (ajuste):\n" + r.head(5).to_string(index=False))
mejor = r.iloc[0]
hacer = [c for c in CANDIDATOS if c[0] == mejor.tipo and str(c[1]) == mejor.h][0][2]
m_eval = hacer().fit(ent[VARS], ent.y)
s_pru, prob_pru = puntuar(m_eval, pru, mejor.orden)
cap_modelo = captura(pru, s_pru)
cap_simple = captura(pru, pru.simple.values)
cap_capital = captura(pru, pru.cap.values)
cap_azar = 100 * C.P1_FIJO / len(pru)
# Bootstrap por deudor de la diferencia modelo − simple (2,000, semilla 42)
b = np.random.default_rng(42)
idx = np.arange(len(pru)); difs = []
for _ in range(2000):
    i = b.choice(idx, len(idx), replace=True)
    x = pru.iloc[i]
    if x.rec.sum() == 0: continue
    difs.append(captura(x, s_pru[i]) - captura(x, x.simple.values))
lo, hi = np.percentile(difs, [2.5, 97.5])
log(f"\nSETIEMBRE (prueba, una sola vez) · % del recaudo en P1 (500): modelo {cap_modelo:.1f} | puntaje simple {cap_simple:.1f} | "
    f"solo capital {cap_capital:.1f} | azar {cap_azar:.1f}")
log(f"Diferencia modelo − simple: {cap_modelo - cap_simple:+.1f} puntos (IC 95% {lo:+.1f} a {hi:+.1f}) · AUC {roc_auc_score(pru.y, prob_pru):.3f} · "
    f"Brier {brier_score_loss(pru.y, prob_pru):.4f} · pagadores {int(pru.y.sum())} de {len(pru)}")
for n in (500, 1000, 2000):
    log(f"  primeros {n}: modelo {captura(pru, s_pru, n):.1f} | simple {captura(pru, pru.simple.values, n):.1f} | capital {captura(pru, pru.cap.values, n):.1f}")

# ── Modelo de producción: entrena mayo–agosto, ajusta y calibra con setiembre (sin reentrenar)
ent2, aju2 = p[p.campana_id.isin(["754", "764", "777", "782"])], p[p.campana_id == "788"]
r2 = elegir(ent2, aju2)
log("\nProducción · 5 mejores en setiembre (ajuste):\n" + r2.head(5).to_string(index=False))
mp = r2.iloc[0]
hacer2 = [c for c in CANDIDATOS if c[0] == mp.tipo and str(c[1]) == mp.h][0][2]
base_m = hacer2().fit(ent2[VARS], ent2.y)
cal = CalibratedClassifierCV(base_m, method="sigmoid", cv="prefit").fit(aju2[VARS], aju2.y)
prob_aju = cal.predict_proba(aju2[VARS])[:, 1]
log(f"Calibrado con setiembre: probabilidad media {prob_aju.mean():.4f} frente a tasa real {aju2.y.mean():.4f}")
version = f"A2v1-{mp.tipo}-{pd.Timestamp.now():%Y%m%d}"
art = {"pipeline": cal, "variables": VARS, "version": version, "orden": mp.orden,
       "descripcion": f"{mp.tipo} {mp.h}; entrenado mayo–agosto, calibrado con setiembre; orden {mp.orden}; sin auditar por AS",
       "evaluacion_setiembre": {"captura_p1_modelo": round(cap_modelo, 1), "captura_p1_simple": round(cap_simple, 1)}}
os.makedirs(os.path.join(APP, "modelo"), exist_ok=True)
ruta = os.path.join(APP, "modelo", "modelo_cartera_a.joblib")
joblib.dump(art, ruta)
joblib.dump(art, os.path.join(OUT, f"modelo_cartera_a_{version}.joblib"))
r.to_csv(os.path.join(OUT, "seleccion_pliegue_evaluacion.csv"), index=False)
r2.to_csv(os.path.join(OUT, "seleccion_produccion.csv"), index=False)
log(f"\nModelo guardado: {ruta} · versión {version} · {time.perf_counter() - inicio:.0f} s")
open(os.path.join(OUT, "resumen_entrenamiento_a2_v1.txt"), "w", encoding="utf-8").write("\n".join(lineas) + "\n")
