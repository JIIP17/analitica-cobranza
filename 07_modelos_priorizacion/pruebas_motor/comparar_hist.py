# test_motor\comparar_hist.py - TAREA-041, opcion B: BASE (produccion) vs MAX (solo hoy corregido) vs HIST (todo corregido)
import json, os
import pandas as pd

P = r"C:\Users\usuario\Desktop\EMPRESA\Analista\test_motor"
CORRIDAS = [("BASE", "salida_base"), ("MAX", "salida_max"), ("HIST", "salida_hist")]

def leer(c):
    return pd.read_csv(os.path.join(P, c, "scoring_motor_CARTERA_C.csv"), dtype={"Doc_Cartera": str},
                       encoding="utf-8-sig").set_index("Doc_Cartera")

print("VALIDACION FUERA DE TIEMPO (setiembre): AUC | eventos | captura top 20%")
for nom, c in CORRIDAS:
    v = json.load(open(os.path.join(P, c, "modelo_meta_CARTERA_C.json"), encoding="utf-8"))["validacion"]
    print(f"  {nom:5s}", " | ".join(f"{t}: AUC {x['auc']:.3f} (IC {x['ic'][0]:.2f}-{x['ic'][1]:.2f}) eventos {x['eventos']} captura {x['captura20']:.0%}"
                                     for t, x in v.items()))

S = {nom: leer(c) for nom, c in CORRIDAS}
ab = lambda s: s.str.extract(r"Prioridad (\d)")[0].radd("P")
for x, y in [("BASE", "HIST"), ("MAX", "HIST"), ("BASE", "MAX")]:
    j = S[x].join(S[y], lsuffix="_x", rsuffix="_y", how="inner")
    ch = j["Cuadrante_Cobranza_x"] != j["Cuadrante_Cobranza_y"]
    p1x, p1y = ab(j["Cuadrante_Cobranza_x"]) == "P1", ab(j["Cuadrante_Cobranza_y"]) == "P1"
    print(f"\n{x} vs {y}: clientes {len(j):,} | cambian de cuadrante {int(ch.sum()):,} ({ch.mean():.1%}) | "
          f"P1 en ambos {int((p1x & p1y).sum()):,} de {int(p1x.sum()):,}")
    print(pd.crosstab(ab(j["Cuadrante_Cobranza_x"]).rename(x), ab(j["Cuadrante_Cobranza_y"]).rename(y), margins=True).to_string())
