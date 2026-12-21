import sys; sys.path.insert(0,".")
exec(open("busqueda.py").read().split("grid=")[0])
p=pd.read_pickle("p14.pkl")
p["tipo_doc_dni"]=(p.tipo_doc=="DNI").astype(float)
CONT_ALL=["tel_total","tel_activos","tel_validocall","tel_celular","tel_fijo","tel_origen_banco","tel_origen_busqueda","tel_origen_gestion","tel_origen_otro",
 "tel_con_cd_hist","tel_con_ci_hist","tel_dias_desde_ultimo","pct_tel_nunca_contestados","gest_tel_intentos","gest_tel_mejor_ranking",
 "gest_cont_manana","gest_cont_tarde","gest_cont_noche","busq_total","busq_exito","busq_sin_exito","gest_wa_total","gest_wa_respuestas",
 "gest_sms_total","gest_correo_total","correo_total","correo_activos","n_carteras_empresa","n_obligaciones_empresa","tipo_doc_dni","edad"]
CONT_SAFE=[c for c in CONT_ALL if c not in ("tel_activos","tel_validocall","correo_activos")]  # estado actual, no histórico
from sklearn.pipeline import Pipeline
def clf2(extra,h=(3,0.03,200,5,0.9)):
    num=NUM+extra
    pre2=ColumnTransformer([("num","passthrough",num),("cat",OrdinalEncoder(handle_unknown="use_encoded_value",unknown_value=-1),["cosecha_principal"])])
    def prep(X):
        Z=preparar_X(X[VARS]); 
        for c in extra: Z[c]=X[c].astype(float)
        return Z
    return Pipeline([("t",FunctionTransformer(prep)),("p",pre2),("m",XGBClassifier(max_depth=h[0],learning_rate=h[1],n_estimators=h[2],min_child_weight=h[3],subsample=h[4],colsample_bytree=0.9,random_state=42,n_jobs=4,eval_metric="logloss",tree_method="hist"))])
# M-2 para pago; M-1 para cd (etiqueta cierra fin de mes)
fp=[(["754"],"777"),(["754","764"],"782"),(["754","764","777"],"788")]
fc=[(["754","764"],"777"),(["754","764","777"],"782"),(["754","764","777","782"],"788")]
mods={"base":[],"+contact_seguro":CONT_SAFE,"+contact_todo":CONT_ALL}
out=[]; S={}
for nm,ex in mods.items():
    for (tr,te),(trc,_) in zip(fp,fc):
        a=p[p.campana_id.isin(tr)]; b=p[p.campana_id==te]; I=(b.Tipo_InicioGestion==0).values
        pr=clf2(ex).fit(a,a.y).predict_proba(b)[:,1]
        ac=p[p.campana_id.isin(trc)&p.cd_mes.notna()]
        pc=clf2(ex).fit(ac,ac.cd_mes.astype(int)).predict_proba(b)[:,1]
        cap=b.cap.fillna(0).clip(lower=1).values; s=pr*cap**0.25
        S[(nm,te)]=(b[["deudor_id","rec","y","cd_mes"]].assign(s=s,pc=pc,I=I))
        bi=b[I]; 
        out.append(dict(modelo=nm,prueba=te,P1=captura(b,s),AUC_pago=roc_auc_score(b.y,pr),AUC_pago_iloc=roc_auc_score(bi.y,pr[I]),
            P1_iloc_captura=captura(bi,s[I]),AUC_cd_iloc=roc_auc_score(bi.cd_mes,pc[I]),
            cd_top20_iloc=100*bi.cd_mes.values[np.argsort(-pc[I])[:int(.2*I.sum())]].mean(), cd_base_iloc=100*bi.cd_mes.mean()))
r=pd.DataFrame(out).round(3); print(r.to_string())
print(r.drop(columns="prueba").groupby("modelo").mean().round(3).to_string())
pd.to_pickle(S,"o14_scores.pkl"); r.to_csv("o14_resultados.csv",index=False,encoding="utf-8-sig")
# bootstrap pareado por deudor
rng=np.random.default_rng(7); B=500
def boot(m1,m2,fn):
    d=[]
    tests=["777","782","788"]
    ids=np.unique(np.concatenate([S[("base",t)].deudor_id.values for t in tests]))
    for _ in range(B):
        w=pd.Series(rng.poisson(1,len(ids)),index=ids)
        vals=[]
        for t in tests:
            x1=S[(m1,t)]; x2=S[(m2,t)]; ww=w.reindex(x1.deudor_id).fillna(0).values
            vals.append(fn(x2,ww)-fn(x1,ww))
        d.append(np.mean(vals))
    return np.percentile(d,[2.5,50,97.5]).round(2)
def p1(x,w):
    o=np.argsort(-x.s.values,kind="mergesort"); Equipo=np.cumsum(w[o]); k=o[Equipo<=500]
    return 100*(x.rec.values[k]*w[k]).sum()/(x.rec.values*w).sum()
def cdtop(x,w):
    I=x.I.values; pc=x.pc.values[I]; cd=x.cd_mes.values[I]; ww=w[I]; o=np.argsort(-pc); Equipo=np.cumsum(ww[o]); k=o[Equipo<=.2*ww.sum()]
    return 100*(cd[k]*ww[k]).sum()/ww[k].sum()
for m in ("+contact_seguro","+contact_todo"):
    print(m,"ΔP1 IC95",boot("base",m,p1),"Δ CD top20% iloc IC95",boot("base",m,cdtop))
