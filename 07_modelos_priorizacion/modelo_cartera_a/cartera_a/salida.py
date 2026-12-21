# -*- coding: utf-8 -*-
"""Archivos de la noche. La foto de cada noche no se sobrescribe nunca."""
import json
import os

import pandas as pd

COLS_LISTA = ["fecha_corte", "campana_id", "deudor_id", "grupo", "prioridad", "posicion", "tipo_puntaje", "puntaje",
              "probabilidad_pago", "nivel_simple", "ya_pago_mes", "n_obligaciones", "capital_soles", "tramo_capital",
              "cosecha_principal", "llegada", "version_codigo", "modelo_sha"]


def carpetas(base, modo, corte, sufijo="", estructura="antigua"):
    # TAREA-085 (Analista, 18-11-2026): la oficial va a OneDrive como Cartera_C y CARTERA_B (base = BD_HISTORICO_Cartera_A\ESTRATEGIA_DIARIA):
    # AAAA-MM\Estrategia DD-MM (57-Cartera_A)\ con la foto dentro (la tarde en su subcarpeta tarde\) y la memoria del
    # modelo (grupos) en _control\estado\. Las pruebas siguen con la estructura antigua (no van a OneDrive).
    if estructura == "mensual" and modo == "oficial":
        dia = pd.Timestamp(corte)
        d = os.path.join(base, dia.strftime("%Y-%m"), f"Estrategia {dia:%d-%m} (57-Cartera_A)")
        if sufijo:
            d = os.path.join(d, sufijo.strip("_"))
        estado = os.path.join(base, "_control", "estado")
        for x in (d, estado):
            os.makedirs(x, exist_ok=True)
        return d, d, estado
    noche = pd.Timestamp(corte).strftime("%Y-%m-%d") + sufijo
    d = os.path.join(base, modo, noche)
    fotos = os.path.join(base, modo, "fotos")
    estado = os.path.join(base, modo, "estado")
    for x in (d, fotos, estado):
        os.makedirs(x, exist_ok=True)
    return d, fotos, estado


def escribir(dir_noche, dir_fotos, campana, corte, lista, detalle, foto, alertas, sufijo=""):
    noche = pd.Timestamp(corte).strftime("%Y-%m-%d") + sufijo
    nombre = f"{campana}_{noche}"
    cols = COLS_LISTA + [c for c in ("prioridad_reglas",) if c in lista.columns]  # comparativo al final (22-oct)
    lista[cols].to_csv(os.path.join(dir_noche, f"lista_prioridades_{nombre}.csv"), index=False, encoding="utf-8-sig")
    lista[cols].to_excel(os.path.join(dir_noche, f"lista_prioridades_{nombre}.xlsx"), index=False)
    detalle.to_csv(os.path.join(dir_noche, f"detalle_obligaciones_{nombre}.csv"), index=False, encoding="utf-8-sig")
    ruta_foto = os.path.join(dir_fotos, f"foto_{nombre}.csv")
    if os.path.exists(ruta_foto):
        ruta_foto = os.path.join(dir_fotos, f"foto_{nombre}_repeticion_{pd.Timestamp.now():%H%M%S}.csv")
        alertas.append("Ya había una foto de esta noche: la nueva se guardó aparte, sin sobrescribir la primera")
    foto.to_csv(ruta_foto, index=False, encoding="utf-8-sig")
    return ruta_foto


def resultado(dir_noche, datos, lineas):
    with open(os.path.join(dir_noche, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(datos, fh, ensure_ascii=False, indent=2, default=str)
    with open(os.path.join(dir_noche, "log.txt"), "a", encoding="utf-8") as fh:
        fh.write("\n".join(lineas) + "\n")
