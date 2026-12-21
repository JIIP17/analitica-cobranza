# -*- coding: utf-8 -*-
"""
armar_panel_a1_v2.py · Proyecto Cartera_A (cartera 57) · ANALISIS-009 / TAREA-046 · fase A1, panel v2
Arma el panel del día 1 con `panel_a1_lib.py`, lo comprueba por un camino aparte y solo lo guarda si no hay fallas.
Responde a la revisión sustituta (RS4, §17) y al dictamen de Revision (AS4, §18): capital de las altas desde el archivo de
compra, antecedentes de pago solo por registro, cuarentena explícita, desempate fijo, roles de columnas y lista cerrada
de variables para A2. No entrena nada. Los casos que deben fallar están en `pruebas_contrato_panel_v2.py`.

Uso:     python armar_panel_a1_v2.py [ruta_Proyecto_Cartera_A]
Salida:  panel_Equipo/panel_dia1_v2.csv, controles_panel_v2.txt, roles_panel_v2.csv y lista_variables_A2_v1.txt
"""
# ───────────────────────────────────────────── 1. imports
import hashlib
import os
import sys
import time

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import panel_a1_lib as L  # noqa: E402

# ───────────────────────────────────────────── 2. argumentos
inicio = time.perf_counter()
BASE = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE, "panel_Equipo")
lineas = []

# ───────────────────────────────────────────── 3. roles (lista cerrada; RS4-05 y R4-04)
VARIABLES_A2_V1 = [
    "n_obligaciones", "capital_soles", "tramo_capital", "cosecha_principal", "antiguedad_meses",
    "deuda_total_carga", "deuda_vencida_carga", "oferta_carga", "oferta_min_carga", "mora_max_carga",
    "mejor_cod_m1", "mejor_cod_m2_m6", "mejor_cod_hist", "fue_cpp_m1", "fue_cpp_m2_m6", "cd_m1", "meses_con_cd_6m",
    "dias_desde_ultimo_cd", "intentos_m1", "contactos_cd_m1", "tasa_contacto_m1", "intentos_3m", "ultimo_cod_m1",
    "gestiones_mes_hasta_corte", "mejor_cod_mes_hasta_corte",
    "pago_alguna_vez", "n_pagos_hist", "dias_desde_ultimo_registro_pago", "pago_registrado_m1", "pago_registrado_mes_hasta_corte",
    "n_compromisos_hist", "n_compromisos_m1", "dias_desde_ultimo_compromiso",
    "n_negociaciones_hist", "n_negociaciones_m1", "dias_desde_ultima_negociacion"]
ROL = {
    "campana_id": "id", "mes": "id", "deudor_id": "id", "corte": "corte",
    "tipo_entrada": "segmento", "en_universo_eval": "filtro", "etiqueta_cerrada": "filtro", "tiene_op_cuarentena": "filtro",
    "recaudo_objetivo_soles": "etiqueta", "pago_objetivo": "etiqueta",
    "recaudo_antes_lista_soles": "control", "recaudo_cuarentena_soles": "control", "capital_desde_compra": "control",
    "capital_sin_fuente": "control", "lm_sin_dato": "control",
    "descuento_texto_principal": "en_estudio", "lm_listas_previas": "en_estudio", "lm_listas_m1": "en_estudio",
    "lm_listas_gestionado": "en_estudio", "lm_intentos_previos": "en_estudio", "lm_dias_desde_ultima_lista": "en_estudio"}
FALTANTES = {
    "dias_desde_ultimo_cd": "vacío = nunca", "dias_desde_ultimo_registro_pago": "vacío = nunca",
    "dias_desde_ultimo_compromiso": "vacío = nunca", "dias_desde_ultima_negociacion": "vacío = nunca",
    "tasa_contacto_m1": "vacío = sin intentos en M-1", "antiguedad_meses": "vacío = sin campaña anterior conocida",
    "deuda_total_carga": "vacío solo en altas sin carga", "deuda_vencida_carga": "vacío solo en altas sin carga",
    "oferta_carga": "vacío solo en altas sin carga", "oferta_min_carga": "vacío solo en altas sin carga",
    "mora_max_carga": "vacío solo en altas sin carga", "capital_soles": "vacío = sin fuente con versión (hoy ninguno)"}


def log(*partes):
    texto = " ".join(str(p) for p in partes)
    print(texto)
    lineas.append(texto)


# ───────────────────────────────────────────── 4. armado y validación
f = L.cargar_fuentes(BASE)
unica, sin_moneda, no_validas = L.monedas_operacion(f)
ops_cuar = L.ops_en_cuarentena(f)
panel, usados, ctrl = L.armar_panel(f, ops_cuar=ops_cuar)
fallas = L.validar_panel(panel, usados, f, ops_cuar=ops_cuar)
if fallas:
    print("❌ El panel no pasó la validación; no se guarda:")
    for x in fallas:
        print("   -", x)
    sys.exit(1)

roles = pd.DataFrame({"columna": panel.columns})
roles["rol"] = roles.columna.map(ROL).fillna("variable")
roles.loc[roles.columna.isin(VARIABLES_A2_V1), "rol"] = "variable"
roles["en_lista_A2_v1"] = roles.columna.isin(VARIABLES_A2_V1).astype(int)
roles["faltantes"] = roles.columna.map(FALTANTES).fillna("")
falla_lista = L.validar_lista(VARIABLES_A2_V1, roles)
sin_rol_definido = [c for c in panel.columns if c not in ROL and c not in VARIABLES_A2_V1]
if falla_lista or sin_rol_definido:
    print("❌ Lista de variables o roles incompletos:", falla_lista, sin_rol_definido)
    sys.exit(1)

# ───────────────────────────────────────────── 5. sensibilidades (descriptivo, no es entrenamiento)
# 5.1 Si las N operaciones con un valor no válido en la casilla de moneda siguieran en cuarentena
p10, _, c10 = L.armar_panel(f, ops_cuar=ops_cuar | no_validas)
sens = ctrl[["campana", "objetivo", "antes_lista"]].merge(
    c10[["campana", "objetivo", "antes_lista", "cuarentena", "filas_con_op_cuarentena"]], on="campana", suffixes=("", "_con_10_en_cuarentena"))
sens["pagadores"] = panel.groupby("campana_id").pago_objetivo.sum().values
sens["pagadores_con_10_en_cuarentena"] = p10.groupby("campana_id").pago_objetivo.sum().values
# 5.2 Pagos de antecedentes modificados después del corte de su fila (no se usa para el panel: solo se mide)
pm = L.leer(os.path.join(BASE, "datos_Agente_Ejecutor", "ronda4", "pagos_modificados.csv"), usecols=["idPago", "fecha_modificacion"])
uh = usados["pagos_hist"].merge(pm, on="idPago", how="inner").merge(
    panel[["campana_id", "deudor_id", "corte"]], on=["campana_id", "deudor_id"])
mod_despues = uh[pd.to_datetime(uh.fecha_modificacion) > uh.corte]

# ───────────────────────────────────────────── 6. guardado
panel_out = panel.copy()
panel_out["corte"] = panel_out.corte.dt.strftime("%Y-%m-%d %H:%M:%S")
panel_out.to_csv(os.path.join(OUT, "panel_dia1_v2.csv"), index=False, encoding="utf-8-sig")
roles.to_csv(os.path.join(OUT, "roles_panel_v2.csv"), index=False, encoding="utf-8-sig")
with open(os.path.join(OUT, "lista_variables_A2_v1.txt"), "w", encoding="utf-8") as fh:
    fh.write("# Lista cerrada de variables para A2 v1 (panel v2). Todo lo demás queda fuera de X.\n")
    fh.write("\n".join(VARIABLES_A2_V1) + "\n")
sha_lista = hashlib.sha256(open(os.path.join(OUT, "lista_variables_A2_v1.txt"), "rb").read()).hexdigest()

log("Panel A1 v2 (versión de trabajo; sin entrenar):", len(panel), "filas,", panel.shape[1], "columnas")
log("Validación por un camino aparte: 0 fallas (contrato de cada insumo usado, capital con versión, cuarentena, recálculo de",
    "intentos_m1, n_pagos_hist y la etiqueta, y cuadre del recaudo). Los casos que deben fallar: pruebas_contrato_panel_v2.py")
log(ctrl.drop(columns=[c for c in ctrl.columns if c.startswith("lm_")]).to_string(index=False))
log("")
log(f"Moneda: {len(no_validas)} operaciones tienen un valor no válido en la casilla de moneda (no S ni D) en alguna campaña;"
    f" su moneda válida es única en las demás, así que no cambian de moneda. Operaciones en cuarentena: {len(ops_cuar)};"
    f" pagos en cuarentena: {sorted(L.PAGOS_CUARENTENA)}.")
log("Sensibilidad (si esas N operaciones siguieran en cuarentena):")
log(sens.to_string(index=False))
log("")
log(f"Pagos usados como antecedentes y modificados después del corte de su fila: {len(mod_despues)} pago-filas, "
    f"{mod_despues.idPago.nunique()} pagos, {mod_despues[['campana_id', 'deudor_id']].drop_duplicates().shape[0]} filas (solo se mide).")
log("")
log("Variable 25 (en estudio, fuera de la lista de A2 v1). Filas de listas creadas después del corte común, excluidas:",
    ctrl.attrs.get("listas_creadas_post_corte_excluidas"))
log(ctrl[["campana"] + [c for c in ctrl.columns if c.startswith("lm_")]].to_string(index=False))
log("")
log("Roles:", roles.rol.value_counts().to_dict(), "| variables en la lista de A2 v1:", len(VARIABLES_A2_V1),
    "| SHA-256 de la lista:", sha_lista)
v1_ruta = os.path.join(OUT, "panel_dia1_v1.csv")
if os.path.exists(v1_ruta):
    v1 = L.leer(v1_ruta)
    v2 = L.leer(os.path.join(OUT, "panel_dia1_v2.csv"))
    comunes = [c for c in v1.columns if c in v2.columns and c not in ("campana_id", "deudor_id")]
    m = v1.merge(v2, on=["campana_id", "deudor_id"], suffixes=("_v1", "_v2"))
    cambios = {}
    for c in comunes:
        a = pd.to_numeric(m[c + "_v1"], errors="coerce")
        b = pd.to_numeric(m[c + "_v2"], errors="coerce")
        if a.notna().any() or b.notna().any():
            n = int((((a - b).abs() > 0.011) | (a.isna() != b.isna())).sum())
        else:
            n = int((m[c + "_v1"].fillna("") != m[c + "_v2"].fillna("")).sum())
        if n:
            cambios[c] = n
    log("Frente a la v1: filas", len(v1), "y", len(v2), "| columnas con cambios (más de 1 centavo):", cambios,
        "| columnas nuevas:", [c for c in v2.columns if c not in v1.columns], "| quitadas:", [c for c in v1.columns if c not in v2.columns])
with open(os.path.join(OUT, "controles_panel_v2.txt"), "w", encoding="utf-8-sig") as fh:
    fh.write("\n".join(lineas) + "\n")

# ───────────────────────────────────────────── 7. resultado
print(f"✅ Listo: {os.path.join(OUT, 'panel_dia1_v2.csv')}")
print(f"⏱️ {time.perf_counter() - inicio:.1f} s")
