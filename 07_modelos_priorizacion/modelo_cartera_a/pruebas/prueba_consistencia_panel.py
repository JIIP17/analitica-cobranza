# -*- coding: utf-8 -*-
"""
Prueba de consistencia: con el corte del día 1, las 36 variables de la app deben ser iguales a las del panel A1 v2
(`panel_Equipo\\panel_dia1_v2.csv`), que es con lo que se entrena. Lee los CSV de Agente_Ejecutor (sin base). Solo imprime conteos.

Uso:  python -B pruebas/prueba_consistencia_panel.py <ruta Proyecto_Cartera_A>
"""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from cartera_a import config as C  # noqa: E402
from cartera_a.extraer import desde_csv  # noqa: E402
from cartera_a.variables import variables_noche  # noqa: E402

BASE = sys.argv[1]
panel = pd.read_csv(os.path.join(BASE, "panel_Equipo", "panel_dia1_v2.csv"), dtype=str, encoding="utf-8-sig")
# Pagos borrados (el panel los cuenta mientras existieron; una corrida real no los ve si ya se borraron antes de la noche)
borr = pd.read_csv(os.path.join(BASE, "datos_Agente_Ejecutor", "ronda3", "eliminadas.csv"), dtype=str, encoding="utf-8-sig")
con_borrados = set(borr[borr.tipo_entidad == "PAGO_ELIMINADO_DETALLE"].deudor_id)
total_dif = 0
for camp, ini in [("754", "2026-05-01"), ("764", "2026-06-01"), ("777", "2026-07-01"), ("782", "2026-08-01"), ("788", "2026-09-01"), ("793", "2026-10-01")]:
    corte = pd.Timestamp(ini) + pd.Timedelta(hours=23, minutes=59, seconds=59)
    f = desde_csv(os.path.join(BASE, "datos_Agente_Ejecutor"), corte)
    t, info = variables_noche(f, corte)
    p = panel[(panel.campana_id == camp) & (panel.tipo_entrada == "dia1")]
    m = p.merge(t.astype(str).replace({"nan": ""}), on="deudor_id", how="outer", suffixes=("_panel", "_app"), indicator=True)
    solo_panel, solo_app = int((m._merge == "left_only").sum()), int((m._merge == "right_only").sum())
    m = m[m._merge == "both"]
    difs = {}
    filas_dif = set()
    for c in C.VARIABLES_A2_V1:
        a = m[c + "_panel"].fillna("")
        b = m[c + "_app"].fillna("")
        an, bn = pd.to_numeric(a.replace("", np.nan), errors="coerce"), pd.to_numeric(b.replace("", np.nan), errors="coerce")
        if an.notna().any() or bn.notna().any():
            malas = ((an - bn).abs() > 1e-6) | (an.isna() != bn.isna())
        else:
            malas = a != b
        if malas.any():
            difs[c] = int(malas.sum())
            filas_dif |= set(m[malas].deudor_id)
    explicadas = len(filas_dif & con_borrados)
    total_dif += len(filas_dif - con_borrados)
    print(f"{camp}: filas panel día 1 {len(p)} | app {len(t)} | solo panel {solo_panel} | solo app {solo_app} | "
          f"columnas con diferencias {difs} | filas distintas {len(filas_dif)} (por pagos borrados: {explicadas})")
print("✅ Consistente" if total_dif == 0 else f"❌ {total_dif} filas con diferencias sin explicar")
