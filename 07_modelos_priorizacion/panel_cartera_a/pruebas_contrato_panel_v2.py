# -*- coding: utf-8 -*-
"""
pruebas_contrato_panel_v2.py · Proyecto Cartera_A (cartera 57) · ANALISIS-009 / TAREA-046 · panel A1 v2
Casos controlados que DEBEN fallar (RS4-02 y R4-04): si un control no detecta su caso, la prueba falla. También
comprueba que el panel sin alterar pasa. Trabaja en memoria con copias de las fuentes; no escribe nada salvo el
resumen `pruebas_contrato_panel_v2.txt`. No imprime identificadores.

Uso:     python pruebas_contrato_panel_v2.py [ruta_Proyecto_Cartera_A]
"""
# ───────────────────────────────────────────── 1. imports
import copy
import os
import sys
import time

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import panel_a1_lib as L  # noqa: E402

# ───────────────────────────────────────────── 2. argumentos
inicio = time.perf_counter()
BASE = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE, "panel_Equipo")
resultados = []


def registrar(caso, esperado, detectado, detalle):
    ok = detectado == esperado
    resultados.append(dict(caso=caso, esperado="falla" if esperado else "pasa", obtenido="falla" if detectado else "pasa",
                           prueba="OK" if ok else "NO", detalle=detalle))


# ───────────────────────────────────────────── 3. base
f = L.cargar_fuentes(BASE)
ops_cuar = L.ops_en_cuarentena(f)
_, _, no_validas = L.monedas_operacion(f)
panel, usados, _ = L.armar_panel(f, ops_cuar=ops_cuar)
fallas = L.validar_panel(panel, usados, f, ops_cuar=ops_cuar)
registrar("T0 panel sin alterar", False, bool(fallas), "; ".join(fallas)[:200])
corte = panel.set_index(["campana_id", "deudor_id"]).corte

# T1 · pago en cuarentena: el mismo panel, validado con las N operaciones en cuarentena, debe fallar
fallas = L.validar_panel(panel, usados, f, ops_cuar=ops_cuar | no_validas)
registrar("T1 pago en cuarentena dentro de la etiqueta o los antecedentes", True, bool(fallas), "; ".join(fallas)[:200])

# T2 · pago registrado después del corte: se corre el registro de un pago usado y se valida el mismo panel
f2 = copy.deepcopy(f)
u = usados["pagos_hist"][~usados["pagos_hist"].idPago.str.startswith("borrado_")].iloc[0]
nuevo = (corte[(u.campana_id, u.deudor_id)] + pd.Timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
f2["pagos"].loc[f2["pagos"].idPago == u.idPago, "fecha_registro"] = nuevo
fallas = L.validar_panel(panel, usados, f2, ops_cuar=ops_cuar)
registrar("T2 pago de antecedentes registrado después del corte", True, bool(fallas), "; ".join(fallas)[:200])

# T3 · gestión registrada después del corte
f3 = copy.deepcopy(f)
u = usados["gestiones"].iloc[0]
nuevo = (corte[(u.campana_id, u.deudor_id)] + pd.Timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
f3["gest"].loc[f3["gest"].idGestion == u.idGestion, "fecha_registro"] = nuevo
fallas = L.validar_panel(panel, usados, f3, ops_cuar=ops_cuar)
registrar("T3 gestión usada registrada después del corte", True, bool(fallas), "; ".join(fallas)[:200])

# T4 · carga faltante: se quita la carga de una obligación del día 1 y se vuelve a armar
f4 = copy.deepcopy(f)
uo = usados["obligaciones"].merge(panel[["campana_id", "deudor_id", "tipo_entrada"]], on=["campana_id", "deudor_id"])
u = uo[(uo.tipo_entrada == "dia1") & (uo.fuente_capital == "carga")].iloc[0]
f4["carga"] = f4["carga"][~((f4["carga"].campana_id == u.campana_id) & (f4["carga"].op_key == u.op_key))]
p4, u4, _ = L.armar_panel(f4, ops_cuar=ops_cuar)
fallas = L.validar_panel(p4, u4, f4, ops_cuar=ops_cuar)
registrar("T4 obligación del día 1 sin carga", True, bool(fallas), "; ".join(fallas)[:200])

# T5 · duplicación al unir: una fila repetida en la carga debe detener el armado
f5 = copy.deepcopy(f)
f5["carga"] = pd.concat([f5["carga"], f5["carga"].iloc[[0]]], ignore_index=True)
try:
    L.armar_panel(f5, ops_cuar=ops_cuar)
    registrar("T5 carga duplicada al unir", True, False, "el armado no se detuvo")
except ValueError as e:
    registrar("T5 carga duplicada al unir", True, True, str(e))

# T6 · resultado en X: la lista de variables no puede tener etiquetas, filtros ni controles
roles = L.leer(os.path.join(OUT, "roles_panel_v2.csv"))
lista = [x.strip() for x in open(os.path.join(OUT, "lista_variables_A2_v1.txt"), encoding="utf-8") if x.strip() and not x.startswith("#")]
registrar("T6a lista cerrada tal como está", False, bool(L.validar_lista(lista, roles)), "")
for col in ("recaudo_objetivo_soles", "recaudo_antes_lista_soles", "en_universo_eval", "lm_listas_previas"):
    fl = L.validar_lista(lista + [col], roles)
    registrar(f"T6 {col} dentro de X", True, bool(fl), "; ".join(fl))

# T7 · etiqueta no cerrada: un conjunto de entrenamiento con octubre debe fallar
ent = panel[(panel.en_universo_eval == 1) & panel.campana_id.isin(["754", "764", "777"])]
registrar("T7a entrenamiento mayo–julio", False, bool(L.validar_entrenamiento(ent)), "")
ent_mal = panel[(panel.en_universo_eval == 1) & panel.campana_id.isin(["777", "793"])]
fl = L.validar_entrenamiento(ent_mal)
registrar("T7 entrenamiento con octubre (etiqueta no cerrada)", True, bool(fl), "; ".join(fl))

# T8 · alteración de la prueba: la huella del conjunto de setiembre cambia si se toca un valor
prueba = panel[(panel.campana_id == "788") & (panel.en_universo_eval == 1)][["deudor_id", "recaudo_objetivo_soles"] + lista]
h = L.huella(prueba)
alterada = prueba.copy()
alterada.iloc[0, alterada.columns.get_loc("recaudo_objetivo_soles")] += 1
registrar("T8 conjunto de prueba alterado", True, L.huella(alterada) != h, f"huella de setiembre {h[:12]}")

# T9 · panel alterado: una variable o la etiqueta cambiadas a mano deben fallar
p9 = panel.copy()
p9.loc[p9.index[0], "n_pagos_hist"] += 1
fl = L.validar_panel(p9, usados, f, ops_cuar=ops_cuar)
registrar("T9a n_pagos_hist alterado", True, bool(fl), "; ".join(fl)[:200])
p9 = panel.copy()
i = p9.index[(p9.campana_id == "788")][0]
p9.loc[i, "recaudo_objetivo_soles"] += 100
fl = L.validar_panel(p9, usados, f, ops_cuar=ops_cuar)
registrar("T9b etiqueta alterada", True, bool(fl), "; ".join(fl)[:200])

# T10 · lista manual del mismo mes usada en la variable 25
u10 = {k: v.copy() for k, v in usados.items()}
em = f["listas"].reset_index(drop=True)
fila = int(em.index[em.campana_id == "793"][0])
dd = em.loc[fila, "deudor_id"]
if ((panel.campana_id == "793") & (panel.deudor_id == dd)).any():
    u10["listas"] = pd.concat([u10["listas"], pd.DataFrame({"campana_panel": ["793"], "deudor_id": [dd], "fila_lista": [fila]})], ignore_index=True)
    fl = L.validar_panel(panel, u10, f, ops_cuar=ops_cuar)
    registrar("T10 lista del mismo mes en la variable 25", True, bool(fl), "; ".join(fl)[:200])

# ───────────────────────────────────────────── 4. guardado
res = pd.DataFrame(resultados)
texto = res.to_string(index=False)
print(texto)
todas = bool((res.prueba == "OK").all())
with open(os.path.join(OUT, "pruebas_contrato_panel_v2.txt"), "w", encoding="utf-8-sig") as fh:
    fh.write(texto + "\n\n" + ("Todas las pruebas dieron lo esperado." if todas else "HAY PRUEBAS QUE NO DIERON LO ESPERADO.") + "\n")

# ───────────────────────────────────────────── 5. resultado
print("✅ Todas las pruebas dieron lo esperado" if todas else "❌ Hay pruebas que no dieron lo esperado")
print(f"⏱️ {time.perf_counter() - inicio:.1f} s")
