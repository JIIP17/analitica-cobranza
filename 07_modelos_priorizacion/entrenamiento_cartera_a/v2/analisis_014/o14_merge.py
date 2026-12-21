import pandas as pd, numpy as np
p=pd.read_pickle("p.pkl")
U="/mnt/user-data/uploads/Proyecto_Cartera_A/datos_Agente_Ejecutor/analisis014/"
v=pd.read_csv(U+"variables_contactabilidad.csv"); e=pd.read_csv(U+"etiquetas.csv")
for d in (v,e): d["campana_id"]=d.campana_id.astype(str); d["deudor_id"]=d.deudor_id.astype(int)
p["deudor_id"]=p.deudor_id.astype(int)
print(v.groupby("campana_id").size().to_dict(), "dup", v.duplicated(["campana_id","deudor_id"]).sum())
m=p.merge(v,on=["campana_id","deudor_id"],how="left",suffixes=("","_Agente_Ejecutor"),indicator=True).merge(e,on=["campana_id","deudor_id"],how="left")
print(m._merge.value_counts().to_dict())
print("tipo coincide:", pd.crosstab(m.Tipo_InicioGestion, m.tipo_Agente_Ejecutor))
print("pago y vs pago_mes:", pd.crosstab(m.y, m.pago_mes))
print("ivr>0 por camp:", m.groupby("campana_id").ivr_llamadas.apply(lambda s:(s>0).mean()).to_dict())
print(v[v.campana_id=="793"].ivr_llamadas.gt(0).mean())
m.drop(columns="_merge").to_pickle("p14.pkl")
