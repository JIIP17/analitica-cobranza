import sys; sys.path.insert(0,".")
exec(open("busqueda.py").read().split("grid=")[0])
import joblib
h=(3,0.03,200,5,0.9)
tr=p[p.campana_id.isin(["754","764","777","782","788"])]
m=clf(h).fit(tr[VARS],tr.y)
art={"pipeline":m,"variables":list(VARS),"version":"A2v2-XGB-20261022","orden":"prob_x_capital","exponente_capital":0.25,
     "descripcion":"XGB (3, 0.03, 200, 5, 0.9, 0.9) sin calibrar; entrenado mayo–setiembre (N filas); orden probabilidad × capital^0.25. "
                   "Elegido por evaluación móvil (jul, ago, set): % del recaudo en P1 promedio 73.2 vs prob 68.0, prob×capital 69.0. "
                   "Probabilidad sin calibrar: sirve para ordenar, no como % exacto. Analista 22-oct: el modelo pasa a ordenar; sin auditar por AS.",
     "evaluacion_movil":{"P1_jul":92.8,"P1_ago":69.2,"P1_set":57.5}}
joblib.dump(art,"/mnt/user-data/outputs/modelo_cartera_a.joblib")
x=joblib.load("/mnt/user-data/outputs/modelo_cartera_a.joblib"); print(x["version"], x["pipeline"].predict_proba(tr[VARS].head(3))[:,1])
