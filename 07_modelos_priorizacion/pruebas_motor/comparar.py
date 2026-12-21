# test_motor\comparar.py - TAREA-041: BASE vs MAX (y BASE vs la prueba anterior)
import os, pandas as pd
P = r"C:\Users\usuario\Desktop\EMPRESA\Analista\test_motor"
def leer(ruta):
    return pd.read_csv(ruta, dtype={"Doc_Cartera": str}, encoding="utf-8-sig").set_index("Doc_Cartera")
b = leer(os.path.join(P, "salida_base", "scoring_motor_CARTERA_C.csv"))
m = leer(os.path.join(P, "salida_max", "scoring_motor_CARTERA_C.csv"))
a = leer(os.path.join(P, "scoring_motor_CARTERA_C.csv"))          # prueba anterior (foto de produccion)
print("BASE vs prueba anterior | max |dif| p_negociacion:", (b["p_negociacion"] - a["p_negociacion"]).abs().max())
j = b.join(m, lsuffix="_base", rsuffix="_max", how="inner")
cambia = j["Cuadrante_Cobranza_base"] != j["Cuadrante_Cobranza_max"]
print(f"clientes BASE {len(b):,} | MAX {len(m):,} | en ambos {len(j):,} | cambian de cuadrante: {int(cambia.sum()):,}")
print(pd.crosstab(j["Cuadrante_Cobranza_base"], j["Cuadrante_Cobranza_max"], margins=True).to_string())
d = (j["p_negociacion_max"] - j["p_negociacion_base"]).abs()
print(f"p_negociacion |dif|: max {d.max():.6f} | media {d.mean():.6f} | clientes con |dif| > 0.001: {int((d > 0.001).sum()):,}")
