import pandas as pd, numpy as np
from sklearn.metrics import roc_auc_score
exec(open("o14_exp.py").read().split("from sklearn.pipeline")[0].split("exec(")[0])
p=pd.read_pickle("p14.pkl"); p["tipo_doc_dni"]=(p.tipo_doc=="DNI").astype(float)
exec(open("o14_exp.py").read().split("CONT_SAFE")[0].split('p["tipo_doc_dni"]')[1].split("\n",1)[1])
rows=[]
for c in CONT_ALL:
    r={"var":c}
    for t in ["754","764","777","782","788"]:
        b=p[p.campana_id==t]; x=b[c].astype(float).fillna(-999)
        r[t]=round(roc_auc_score(b.y,x),3)
        bi=b[b.Tipo_InicioGestion==0]; r["iloc"+t]=round(roc_auc_score(bi.y,bi[c].astype(float).fillna(-999)),3)
    rows.append(r)
d=pd.DataFrame(rows); d["dev"]=(d[["777","782","788"]]-.5).abs().mean(axis=1); print(d.sort_values("dev",ascending=False).head(14).to_string())
