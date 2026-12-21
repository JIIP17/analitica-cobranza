import pandas as pd, numpy as np, json
from sklearn.metrics import roc_auc_score
p=pd.read_pickle("p.pkl")
nxt={"754":"764","764":"777","777":"782","782":"788"}
q=p[["campana_id","deudor_id","mejor_cod_m1"]].copy(); q["cd_sig"]=(pd.to_numeric(q.mejor_cod_m1,errors="coerce")<=1124).astype(int)
p["camp_sig"]=p.campana_id.map(nxt)
p=p.merge(q.rename(columns={"campana_id":"camp_sig"})[["camp_sig","deudor_id","cd_sig"]],on=["camp_sig","deudor_id"],how="left")
I=p[p.tipo=="Ilocalizado"].copy()
n=lambda c: pd.to_numeric(I[c],errors="coerce")
hist=n("mejor_cod_hist"); m1=n("mejor_cod_m1"); u1=n("ultimo_cod_m1")
ratio_of=n("oferta_carga")/n("deuda_total_carga")
F={
 "Entró a la cartera hace 3 meses o menos": n("antiguedad_meses")<=3,
 "Antigüedad mayor a 12 meses": n("antiguedad_meses")>12,
 "Hubo contacto directo alguna vez": hist<=1124,
 "Solo contacto indirecto alguna vez": (hist>1124)&(hist<=1132),
 "Nunca gestionado (sin código)": hist.isna()|(hist==1157),
 "Contacto directo en los últimos 6 meses": n("meses_con_cd_6m")>0,
 "Último contacto directo hace 90 días o menos": n("dias_desde_ultimo_cd")<=90,
 "Contacto indirecto el mes pasado": m1.between(1125,1132),
 "Intentado el mes pasado (1 a 5 veces)": n("intentos_m1").between(1,5),
 "Intentado más de 10 veces el mes pasado": n("intentos_m1")>10,
 "Sin intentos en los últimos 3 meses": n("intentos_3m")==0,
 "Ya gestionado este mes": n("gestiones_mes_hasta_corte")>0,
 "Cosecha de alto pago (COD_DQ03, COD_FP02, CARTERA_E03-05)": I.cosecha_principal.isin(["COD_DQ03","COD_FP02","CARTERA_E04","CARTERA_E03","CARTERA_E05"]),
 "Cosecha de bajo pago (COD_DQ01-02, CARTERA_G01, CARTERA_E01-02)": I.cosecha_principal.isin(["COD_DQ01","CARTERA_G01","CARTERA_E02","COD_DQ02","CARTERA_E01"]),
 "Mora de 6 meses a 2 años": n("mora_max_carga").between(181,730),
 "Mora mayor a 4 años": n("mora_max_carga")>1460,
 "Capital S/ 1,001 a 15,000": n("capital_soles").between(1001,15000),
 "Capital mayor a S/ 15,000": n("capital_soles")>15000,
 "Capital hasta S/ 1,000": n("capital_soles")<=1000,
 "Oferta de pago 30 % de la deuda o menos": ratio_of<=0.30,
 "Más de una operación": n("n_obligaciones")>1,
 "Tuvo negociación alguna vez": n("n_negociaciones_hist")>0,
 "Tuvo compromiso alguna vez": n("n_compromisos_hist")>0,
}
for k,v in F.items(): I[k]=v.fillna(False).astype(int)
def puntos(d,tgt):
    out={}
    for k in F:
        a=(d[d[k]==1][tgt].sum()+0.5)/(d[k].sum()+1); b=(d[d[k]==0][tgt].sum()+0.5)/((d[k]==0).sum()+1)
        out[k]=float(np.clip(np.log(a/b),-2,2))
    return pd.Series(out)
def score(d,w): return sum(d[k]*w[k] for k in F)
res={}
# PAGO: entrena may-ago, prueba set
trp=I[I.campana_id.isin(["754","764","777","782"])]; tep=I[I.campana_id=="788"]
wp=puntos(trp,"y")
# LOCALIZACION: entrena may-jun-jul (sig = jun-jul-ago), prueba ago (sig = set)
trl=I[I.campana_id.isin(["754","764","777"])&I.cd_sig.notna()]; tel=I[(I.campana_id=="782")&I.cd_sig.notna()]
wl=puntos(trl,"cd_sig")
res["auc_pago_set"]={"regla_pago":roc_auc_score(tep.y,score(tep,wp)),"modelo":roc_auc_score(tep.y,tep.prob),"capital":roc_auc_score(tep.y,tep.cap.fillna(0))}
res["auc_local_ago"]={"regla_local":roc_auc_score(tel.cd_sig,score(tel,wl)),"modelo":roc_auc_score(tel.cd_sig,tel.prob),"capital":roc_auc_score(tel.cd_sig,tel.cap.fillna(0))}
# combinado (pago + localizacion) sobre setiembre
wc=wp+0.5*puntos(I[I.campana_id.isin(["754","764","777"])&I.cd_sig.notna()],"cd_sig")
sc=score(tep,wc); res["auc_pago_set"]["regla_combinada"]=roc_auc_score(tep.y,sc)
tot=tep.rec.sum(); cap={}
for nm,col in (("regla_combinada",sc),("regla_pago",score(tep,wp)),("modelo",tep.prob),("capital",tep.cap.fillna(0))):
    for N in (500,1000):
        top=tep.loc[col.sort_values(ascending=False,kind="mergesort").index[:N]]
        cap[f"{nm}_top{N}"]=(int(top.y.sum()),round(top.rec.sum()/tot*100,1))
res["captura_set"]=cap; res["base_set"]={"n":len(tep),"pagan":int(tep.y.sum())}
print(json.dumps(res,indent=1,default=float))
tab=pd.DataFrame({"pago":wp,"localizacion":puntos(I[I.campana_id.isin(["754","764","777","782"])&I.cd_sig.notna()],"cd_sig"),"clientes_%":[round(I[k].mean()*100,1) for k in F]}).round(2).sort_values("pago",ascending=False)
print(tab.to_string())
tab.to_csv("pesos_regla_ilocalizados.csv",encoding="utf-8-sig")
