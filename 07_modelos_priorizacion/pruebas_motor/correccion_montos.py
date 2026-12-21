# correccion_montos.py - TAREA-041, opcion B (Equipo, 2026-10-07)
# Deshace, en las fotos viejas de Cartera_C, lo que inflaba TotalCapital y TotalDeuda:
#   - x k: la obligacion repetida k veces por el JOIN con obligacioncartera (SUM en telefonos1.py), y
#   - x 3.4: dolares pasados a soles dentro de la consulta (telefonos1.py antes del 16-set).
# Deja los montos como los da hoy telefonos1.py con MAX: una vez y en moneda de origen.
import numpy as np
import pandas as pd

TC_VIEJO = 3.4   # el que usaba telefonos1.py antes del 16-set (commit 3cbf8d9)


def cargar_k(ruta):
    """k_real_CARTERA_C.csv: nrooperacion, k, moneda, capital_real, deuda_real (montos de la BD, moneda de origen)."""
    K = pd.read_csv(ruta, dtype={"nrooperacion": str, "moneda": str}, encoding="utf-8-sig")
    K["nrooperacion"] = K["nrooperacion"].str.strip()
    return K.set_index("nrooperacion")


def corregir_montos(df, K, tol=0.02):
    """Corrige TotalCapital y TotalDeuda de un lote de telefono_manejo (necesita nrooperacion y moneda).
    Por fila prueba los divisores k, 3.4k, 1 y 3.4, y se queda con el que lleva el monto al de la BD
    (tolerancia 2 %). Si la obligacion no esta en K o su monto cambio, usa lo que se aplico a la mayoria del lote."""
    nro = df["nrooperacion"].astype(str).str.strip()
    dol = df["moneda"].astype(str).str.strip().str.upper().str.startswith("D")
    k = nro.map(K["k"])
    kk = k.fillna(1.0).astype(float)
    deuda = pd.to_numeric(df["TotalDeuda"], errors="coerce")
    capital = pd.to_numeric(df["TotalCapital"], errors="coerce")
    ref_d, ref_c = nro.map(K["deuda_real"]), nro.map(K["capital_real"])
    usa_d = ref_d.gt(0)
    x = deuda.where(usa_d, capital)
    ref = ref_d.where(usa_d, ref_c)
    uno = pd.Series(1.0, index=df.index)
    div = pd.Series(np.nan, index=df.index)
    for c in (kk, kk * TC_VIEJO, uno, uno * TC_VIEJO):
        ok = div.isna() & ref.gt(0) & x.notna() & ((x / c - ref).abs() <= tol * ref)
        div[ok] = c[ok]
    con = div.notna()
    m_k = con & kk.gt(1)
    m_d = con & dol
    usa_k = (div[m_k] == kk[m_k]) | (div[m_k] == kk[m_k] * TC_VIEJO)
    usa_34 = (div[m_d] == TC_VIEJO) | (div[m_d] == kk[m_d] * TC_VIEJO)
    frac_k = float(usa_k.mean()) if len(usa_k) else 0.0
    frac_34 = float(usa_34.mean()) if len(usa_34) else 0.0
    defecto = (kk if frac_k > 0.5 else uno) * np.where(dol & (frac_34 > 0.5), TC_VIEJO, 1.0)
    div = div.fillna(defecto)
    out = df.copy()
    out["TotalDeuda"] = deuda / div
    out["TotalCapital"] = capital / div
    stats = dict(filas=len(df), con_referencia=int(con.sum()), frac_k=round(frac_k, 4), frac_34=round(frac_34, 4))
    return out, stats
