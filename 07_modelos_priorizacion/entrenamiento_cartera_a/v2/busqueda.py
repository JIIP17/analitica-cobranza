import sys, itertools, json; sys.path.insert(0,".")
import pandas as pd, numpy as np
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, OrdinalEncoder
from sklearn.metrics import roc_auc_score
from xgboost import XGBClassifier, XGBRegressor
from cartera_a.puntaje import preparar_X
from cartera_a import config as C
VARS=C.VARIABLES_A2_V1; NUM=[c for c in VARS if c!="cosecha_principal"]
p=pd.read_pickle("p.pkl")
def pre(): return ColumnTransformer([("num","passthrough",NUM),("cat",OrdinalEncoder(handle_unknown="use_encoded_value",unknown_value=-1),["cosecha_principal"])])
def clf(h): return Pipeline([("t",FunctionTransformer(preparar_X)),("p",pre()),("m",XGBClassifier(max_depth=h[0],learning_rate=h[1],n_estimators=h[2],min_child_weight=h[3],subsample=h[4],colsample_bytree=0.9,random_state=42,n_jobs=4,eval_metric="logloss",tree_method="hist"))])
def twd(h,vp): return Pipeline([("t",FunctionTransformer(preparar_X)),("p",pre()),("m",XGBRegressor(objective="reg:tweedie",tweedie_variance_power=vp,max_depth=h[0],learning_rate=h[1],n_estimators=h[2],min_child_weight=h[3],subsample=h[4],colsample_bytree=0.9,random_state=42,n_jobs=4,tree_method="hist"))])
def captura(df,s,n=500): return 100*df.rec.values[np.argsort(-np.asarray(s),kind="mergesort")[:n]].sum()/df.rec.sum()
grid=list(itertools.product([2,3,4],[0.03,0.05],[200,400],[5,10],[0.7,0.9]))
ent,aju,pru=p[p.campana_id.isin(["754","764"])],p[p.campana_id=="777"],p[p.campana_id=="788"]
res=[]
probs={}
for h in grid:
    m=clf(h).fit(ent[VARS],ent.y); pa=m.predict_proba(aju[VARS])[:,1]; probs[h]=m
    for nm,f in (("prob",lambda d,pr:pr),("prob×capital^0.25",lambda d,pr:pr*d.cap.fillna(0).clip(lower=1)**0.25),("prob×capital^0.5",lambda d,pr:pr*d.cap.fillna(0).clip(lower=1)**0.5),("prob×capital",lambda d,pr:pr*d.cap.fillna(0))):
        res.append(dict(estrategia=nm,h=h,captura=captura(aju,f(aju,pa)),auc=roc_auc_score(aju.y,pa)))
for h in grid[::2]:
    for vp in (1.3,1.5):
        m=twd(h,vp).fit(ent[VARS],ent.rec); sa=m.predict(aju[VARS])
        res.append(dict(estrategia=f"tweedie_recaudo_{vp}",h=h,captura=captura(aju,sa),auc=roc_auc_score(aju.y,sa)))
r=pd.DataFrame(res); best=r.sort_values(["captura","auc"],ascending=False).groupby("estrategia").head(1).sort_values("captura",ascending=False)
print("AJUSTE (julio):"); print(best.to_string(index=False))
out=[]
I=pru.tipo=="Ilocalizado"
for _,b in best.iterrows():
    h=b.h
    if b.estrategia.startswith("tweedie"):
        vp=float(b.estrategia.split("_")[-1]); m=twd(h,vp).fit(ent[VARS],ent.rec); s=m.predict(pru[VARS]); pr=s
    else:
        m=probs[h]; pr=m.predict_proba(pru[VARS])[:,1]
        s={"prob":pr,"prob×capital^0.25":pr*pru.cap.fillna(0).clip(lower=1)**0.25,"prob×capital^0.5":pr*pru.cap.fillna(0).clip(lower=1)**0.5,"prob×capital":pr*pru.cap.fillna(0)}[b.estrategia]
    out.append(dict(estrategia=b.estrategia,h=h,P1_500=round(captura(pru,s),1),top1000=round(captura(pru,s,1000),1),top2000=round(captura(pru,s,2000),1),auc=round(roc_auc_score(pru.y,s),3),auc_iloc=round(roc_auc_score(pru.y[I],np.asarray(s)[I.values]),3),iloc_en_P1=int(I.values[np.argsort(-np.asarray(s),kind="mergesort")[:500]].sum())))
o=pd.DataFrame(out).sort_values("P1_500",ascending=False); print("\nPRUEBA (setiembre, una vez):"); print(o.to_string(index=False))
print("referencias setiembre: puntaje simple P1 57.6 / top1000 69.9 / top2000 77.0 ; capital 34.3")
o.to_csv("busqueda_setiembre.csv",index=False,encoding="utf-8-sig"); best.to_csv("busqueda_ajuste_julio.csv",index=False,encoding="utf-8-sig")
