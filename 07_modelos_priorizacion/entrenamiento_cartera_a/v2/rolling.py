import sys; sys.path.insert(0,".")
exec(open("busqueda.py").read().split("grid=")[0])
h=(3,0.03,200,5,0.9)
folds=[(["754","764"],"777"),(["754","764","777"],"782"),(["754","764","777","782"],"788")]
rows=[]
for tr,te in folds:
    a=p[p.campana_id.isin(tr)]; b=p[p.campana_id==te]; I=(b.tipo=="Ilocalizado").values
    m=clf(h).fit(a[VARS],a.y); pr=m.predict_proba(b[VARS])[:,1]; cap=b.cap.fillna(0).clip(lower=1).values
    tw=twd((3,0.03,400,10,0.7),1.5).fit(a[VARS],a.rec).predict(b[VARS])
    for nm,s in (("prob",pr),("prob×cap^0.25",pr*cap**0.25),("prob×cap^0.5",pr*cap**0.5),("prob×cap^0.75",pr*cap**0.75),("prob×capital",pr*cap),("tweedie",tw),("solo capital",cap)):
        top=np.argsort(-s,kind="mergesort")[:500]
        rows.append(dict(prueba=te,estrategia=nm,P1=round(captura(b,s),1),top1000=round(captura(b,s,1000),1),iloc_P1=int(I[top].sum()),pagadores_P1=int(b.y.values[top].sum())))
r=pd.DataFrame(rows)
print(r.pivot(index="estrategia",columns="prueba",values="P1").assign(promedio=lambda d:d.mean(axis=1).round(1)).sort_values("promedio",ascending=False))
print(r.pivot(index="estrategia",columns="prueba",values="top1000").assign(promedio=lambda d:d.mean(axis=1).round(1)))
print(r.pivot(index="estrategia",columns="prueba",values="iloc_P1"))
print(r.pivot(index="estrategia",columns="prueba",values="pagadores_P1"))
r.to_csv("rolling.csv",index=False,encoding="utf-8-sig")
