import pandas as pd, numpy as np, json
exec(open("regla_iloc.py").read().split("for k,v in F.items()")[0])
F.pop("Tuvo compromiso alguna vez")  # duplicado exacto de negociación en Ilocalizados (Revision)
for k,v in F.items(): I[k]=v.fillna(False).astype(int)
def puntos(d,tgt):
    out={}
    for k in F:
        a=(d[d[k]==1][tgt].sum()+0.5)/(d[k].sum()+1); b=(d[d[k]==0][tgt].sum()+0.5)/((d[k]==0).sum()+1)
        out[k]=round(float(np.clip(np.log(a/b),-2,2)),3)
    return out
wp=puntos(I,"y")                                # pago: may–set (todos cerrados)
wl=puntos(I[I.cd_sig.notna()],"cd_sig")         # contacto directo dentro del mes: may–ago
json.dump({"pago":wp,"contacto":wl,"factor_contacto":0.5,"entrenado":"pago may-set 2026; contacto may-ago 2026","n_iloc":int(len(I)),"pagan":int(I.y.sum())},open("/mnt/user-data/outputs/pesos_ilocalizados.json","w",encoding="utf-8"),ensure_ascii=False,indent=1)
print(pd.DataFrame({"pago":wp,"contacto":wl}).sort_values("pago"))
