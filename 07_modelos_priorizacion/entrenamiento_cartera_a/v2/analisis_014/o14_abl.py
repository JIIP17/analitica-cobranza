src=open("o14_exp.py").read().split("out=[]")[0]
exec(src)
TEL=["tel_total","tel_celular","tel_fijo","tel_origen_banco","tel_origen_busqueda","tel_origen_gestion","tel_origen_otro","tel_dias_desde_ultimo"]
GES=["tel_con_cd_hist","tel_con_ci_hist","pct_tel_nunca_contestados","gest_tel_intentos","gest_tel_mejor_ranking","gest_cont_manana","gest_cont_tarde","gest_cont_noche","busq_total","busq_exito","busq_sin_exito","gest_wa_total","gest_wa_respuestas","gest_sms_total","gest_correo_total"]
OTR=["correo_total","n_carteras_empresa","n_obligaciones_empresa","tipo_doc_dni","edad"]
grp={"solo_TEL(tabla telefono)":TEL,"solo_GESTION":GES,"solo_OTROS":OTR,"seguro_sin_TEL":GES+OTR,"WA":["gest_wa_total","gest_wa_respuestas"],"tel_origen":["tel_origen_banco","tel_origen_busqueda","tel_origen_gestion","tel_origen_otro"]}
for nm,ex in grp.items():
    r=[]
    for tr,te in fp:
        a=p[p.campana_id.isin(tr)]; b=p[p.campana_id==te]; I=(b.Tipo_InicioGestion==0).values
        pr=clf2(ex).fit(a,a.y).predict_proba(b)[:,1]; s=pr*b.cap.fillna(0).clip(lower=1).values**0.25
        r.append((captura(b,s),roc_auc_score(b.y,pr),roc_auc_score(b.y[I],pr[I])))
    print(nm, np.round(np.mean(r,axis=0),3), [round(x[0],1) for x in r])
m=clf2(CONT_SAFE).fit(p[p.campana_id.isin(["754","764","777"])],p[p.campana_id.isin(["754","764","777"])].y)
names=NUM+CONT_SAFE+["cosecha_principal"]; g=m.named_steps["m"].get_booster().get_score(importance_type="gain")
imp=sorted(((names[int(k[1:])],v) for k,v in g.items()),key=lambda x:-x[1])[:15]; print([ (n,round(v,1)) for n,v in imp])
