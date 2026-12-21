"""
════════════════════════════════════════════════════════════════════════════════
CLASIFICADOR PREDICTIVO DE CLIENTES - CARTERA_B PERÚ V5.8 ESTÁNDAR
════════════════════════════════════════════════════════════════════════════════

VERSIÓN: 5.8 - ESTÁNDAR (12 MESES COMPORTAMIENTO + REINGRESO 6 MESES)
FECHA: Febrero 2026

OBJETIVO:
- Mantener un estándar estable para usar hoy y dentro de 1 año sin retocar reglas.

CAMBIOS CLAVE V5.8:
- Historial por comportamiento: 12 meses calendario (no 180 días)
- Reingreso: si tuvo episodios previos pero gap ≥ 6 meses → "X. REINGRESO"
- "X. SIN HISTORIAL" solo si NO existe ningún episodio previo en toda la data
- No se usan columnas CD_R ni PDP

CATEGORÍAS:
X. SIN HISTORIAL   : Primera vez real (sin episodios previos en toda la data)
X. REINGRESO       : Tenía historial pero volvió tras gap largo (≥6 meses)
1. AUTOPAGO
2. RECORDATORIO
3. LÍMITE
4. ALTO RIESGO
5. NO CONTENIBLE
"""

import pandas as pd
import numpy as np
import warnings
from typing import Dict, Tuple

warnings.filterwarnings("ignore")

# ══════════════════════════════════════════════════════════════════════════════
# CONFIGURACIÓN ESTÁNDAR (SIN RETOQUES EN EL TIEMPO)
# ══════════════════════════════════════════════════════════════════════════════

RUTA_DATOS = "episodios_completos.csv"

VENTANA_COMPORTAMIENTO_MESES = 12   # comportamiento / métricas históricas
REINGRESO_MESES = 6                 # gap para marcar reingreso


# ══════════════════════════════════════════════════════════════════════════════
# UMBRALES POR PRODUCTO (estáticos)
# recordatorio_max_std: solo aplica si hay >=3 pagos contenidos con día
# recordatorio_max_dias: promedio máximo para considerar recordatorio (no tardío)
# ══════════════════════════════════════════════════════════════════════════════

UMBRALES_POR_PRODUCTO = {
    "CRÉDITO HIPOTECARIO": {
        "autopago_min": 80,
        "autopago_max_dias": 9,
        "recordatorio_min": 65,
        "limite_min": 50,
        "alto_riesgo_min": 30,
        "no_contenible_max": 30,
        "min_episodios_nc": 2,
        "recordatorio_max_std": 6.5,
        "recordatorio_max_dias": 13,
    },
    "CRÉDITO MIVIVIENDA": {
        "autopago_min": 80,
        "autopago_max_dias": 9,
        "recordatorio_min": 70,
        "limite_min": 55,
        "alto_riesgo_min": 35,
        "no_contenible_max": 30,
        "min_episodios_nc": 2,
        "recordatorio_max_std": 6.5,
        "recordatorio_max_dias": 13,
    },
    "CRÉDITO PERSONAL": {
        "autopago_min": 80,
        "autopago_max_dias": 9,
        "recordatorio_min": 65,
        "limite_min": 50,
        "alto_riesgo_min": 30,
        "no_contenible_max": 30,
        "min_episodios_nc": 2,
        "recordatorio_max_std": 6.5,
        "recordatorio_max_dias": 13,
    },
    "PRESTAMOS POR CONVENIOS": {
        "autopago_min": 70,
        "autopago_max_dias": 8,
        "recordatorio_min": 60,
        "limite_min": 45,
        "alto_riesgo_min": 25,
        "no_contenible_max": 25,
        "min_episodios_nc": 2,
        "recordatorio_max_std": 7.0,
        "recordatorio_max_dias": 13,
    },
    "TARJETA DE CRÉDITO": {
        "autopago_min": 80,
        "autopago_max_dias": 9,
        "recordatorio_min": 70,
        "limite_min": 55,
        "alto_riesgo_min": 35,
        "no_contenible_max": 15,
        "min_episodios_nc": 3,
        "recordatorio_max_std": 6.0,
        "recordatorio_max_dias": 12,
    },
    "DEFAULT": {
        "autopago_min": 80,
        "autopago_max_dias": 9,
        "recordatorio_min": 65,
        "limite_min": 50,
        "alto_riesgo_min": 30,
        "no_contenible_max": 30,
        "min_episodios_nc": 2,
        "recordatorio_max_std": 6.5,
        "recordatorio_max_dias": 13,
    },
}


# ══════════════════════════════════════════════════════════════════════════════
# AUXILIARES
# ══════════════════════════════════════════════════════════════════════════════

def detectar_encoding(ruta_archivo: str) -> str:
    encodings = ["utf-8", "latin-1", "iso-8859-1", "cp1252", "utf-8-sig"]
    for enc in encodings:
        try:
            pd.read_csv(ruta_archivo, encoding=enc, nrows=5)
            return enc
        except Exception:
            continue
    return "latin-1"


def parsear_fecha(fecha_str):
    if pd.isna(fecha_str) or str(fecha_str).strip() == "":
        return pd.NaT
    s = str(fecha_str).strip()
    formatos = [
        "%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d", "%d-%m-%Y", "%m/%d/%Y",
        "%d/%m/%Y %H:%M:%S", "%Y-%m-%d %H:%M:%S",
    ]
    for fmt in formatos:
        try:
            return pd.to_datetime(s, format=fmt)
        except Exception:
            continue
    try:
        return pd.to_datetime(s, dayfirst=True)
    except Exception:
        return pd.NaT


def obtener_umbrales(producto: str) -> Dict:
    return UMBRALES_POR_PRODUCTO.get(producto, UMBRALES_POR_PRODUCTO["DEFAULT"])


def mostrar_umbrales_configurados():
    print("\n" + "=" * 100)
    print("📊 CONFIGURACIÓN ESTÁNDAR (V5.8): 12M COMPORTAMIENTO + REINGRESO 6M")
    print("=" * 100)
    print(f"Ventana comportamiento: {VENTANA_COMPORTAMIENTO_MESES} meses calendario")
    print(f"Reingreso: gap ≥ {REINGRESO_MESES} meses calendario\n")

    for producto in sorted(UMBRALES_POR_PRODUCTO.keys()):
        if producto == "DEFAULT":
            continue
        u = UMBRALES_POR_PRODUCTO[producto]
        print(f"📦 {producto}")
        print(f"   {'─' * 80}")
        print("   X. SIN HISTORIAL : primera vez real (sin episodios previos en toda la data)")
        print(f"   X. REINGRESO     : gap ≥ {REINGRESO_MESES} meses sin episodios + tenía historial")
        print(f"   1. AUTOPAGO      : ≥{u['autopago_min']}% cont + (rápido/racha/mejora)")
        print(f"   2. RECORDATORIO  : {u['recordatorio_min']}-{u['autopago_min']}% cont + estable (día≤{u['recordatorio_max_dias']})")
        print(f"   3. LÍMITE        : {u['limite_min']}-{u['recordatorio_min']}% cont o inestable/tardío/deterioro")
        print(f"   4. ALTO RIESGO   : {u['alto_riesgo_min']}-{u['limite_min']}% cont o deterioro severo")
        print(f"   5. NO CONTENIBLE : <{u['no_contenible_max']}% cont (≥{u['min_episodios_nc']} eps previos)")
        print()


# ══════════════════════════════════════════════════════════════════════════════
# MÉTRICAS (usando ventana de 12 meses calendario)
# ══════════════════════════════════════════════════════════════════════════════

def calcular_metricas_historicas_v58(prev_12m: pd.DataFrame) -> Dict:
    if len(prev_12m) == 0:
        return {
            "n_episodios": 0,
            "pct_contenidos": 0.0,
            "n_contenidos": 0,
            "n_contenidos_con_dia": 0,
            "promedio_dias": 0.0,
            "std_dias": 0.0,
            "tendencia_dias": 0.0,
            "mejora_contencion": 0.0,
            "ultimos_pct_contencion": 0.0,
            "ultimos_promedio_dias": 0.0,
            "ultimos_todos_contenido": False,
            "ultimos_todos_no_cont": False,
            "deterioro_moderado": False,
            "deterioro_severo": False,
            "comportamiento_erratico": False,
        }

    prev_12m = prev_12m.sort_values("Fecha_Inicio_Parsed")
    n_episodios = len(prev_12m)

    n_contenidos = int((prev_12m["Resultado"] == "CONTENIDO").sum())
    pct_contenidos = (n_contenidos / n_episodios) * 100

    eps_contenidos = prev_12m[prev_12m["Resultado"] == "CONTENIDO"]
    dias_mora = eps_contenidos["Dia_Mora_Final"].dropna()
    n_contenidos_con_dia = int(len(dias_mora))

    promedio_dias = float(dias_mora.mean()) if n_contenidos_con_dia > 0 else 0.0
    std_dias = float(dias_mora.std()) if n_contenidos_con_dia > 1 else 0.0

    tendencia_dias = 0.0
    if n_contenidos_con_dia >= 3:
        x = np.arange(n_contenidos_con_dia)
        y = dias_mora.values
        tendencia_dias = float(np.polyfit(x, y, 1)[0])

    mejora_contencion = 0.0
    if n_episodios >= 4:
        mitad = n_episodios // 2
        primeros = prev_12m.head(mitad)
        ultimos = prev_12m.tail(mitad)
        pct_pri = (primeros["Resultado"] == "CONTENIDO").sum() / len(primeros) * 100
        pct_ult = (ultimos["Resultado"] == "CONTENIDO").sum() / len(ultimos) * 100
        mejora_contencion = float(pct_ult - pct_pri)

    n_ult = min(3, n_episodios)
    ultimos_eps = prev_12m.tail(n_ult)
    ultimos_pct_contencion = (ultimos_eps["Resultado"] == "CONTENIDO").sum() / len(ultimos_eps) * 100

    ult_cont = ultimos_eps[ultimos_eps["Resultado"] == "CONTENIDO"]
    ultimos_promedio_dias = float(ult_cont["Dia_Mora_Final"].dropna().mean()) if len(ult_cont) > 0 else 0.0

    ultimos_todos_contenido = (ultimos_pct_contencion == 100)
    ultimos_todos_no_cont = (ultimos_pct_contencion == 0)

    deterioro_moderado = (n_contenidos_con_dia >= 3 and tendencia_dias >= 1.0) or (n_episodios >= 4 and mejora_contencion < -20)
    deterioro_severo = (n_contenidos_con_dia >= 3 and tendencia_dias >= 2.0) or (n_episodios >= 4 and mejora_contencion < -30)

    comportamiento_erratico = (n_contenidos_con_dia >= 3 and std_dias > 6)

    return {
        "n_episodios": int(n_episodios),
        "pct_contenidos": float(pct_contenidos),
        "n_contenidos": int(n_contenidos),
        "n_contenidos_con_dia": int(n_contenidos_con_dia),
        "promedio_dias": float(promedio_dias),
        "std_dias": float(std_dias),
        "tendencia_dias": float(tendencia_dias),
        "mejora_contencion": float(mejora_contencion),
        "ultimos_pct_contencion": float(ultimos_pct_contencion),
        "ultimos_promedio_dias": float(ultimos_promedio_dias),
        "ultimos_todos_contenido": bool(ultimos_todos_contenido),
        "ultimos_todos_no_cont": bool(ultimos_todos_no_cont),
        "deterioro_moderado": bool(deterioro_moderado),
        "deterioro_severo": bool(deterioro_severo),
        "comportamiento_erratico": bool(comportamiento_erratico),
    }


# ══════════════════════════════════════════════════════════════════════════════
# CLASIFICACIÓN
# ══════════════════════════════════════════════════════════════════════════════

def clasificar_episodio_v58(
    metricas_12m: Dict,
    producto: str,
    tiene_historial_total: bool,
    es_reingreso: bool,
    gap_reingreso_detalle: str
) -> Tuple[str, str]:

    u = obtener_umbrales(producto)

    # X. SIN HISTORIAL: primera vez real en toda la data
    if not tiene_historial_total:
        return ("X. SIN HISTORIAL", "Primera Mora - Sin episodios previos en toda la data")

    # X. REINGRESO: tenía historial pero volvió tras gap largo
    if es_reingreso:
        return ("X. REINGRESO", f"Reingreso tras gap largo ({gap_reingreso_detalle})")

    # desde aquí: clasificación normal usando ventana de 12 meses
    n_ep = metricas_12m["n_episodios"]
    pct = metricas_12m["pct_contenidos"]
    prom = metricas_12m["promedio_dias"]
    std = metricas_12m["std_dias"]
    n_dias = metricas_12m["n_contenidos_con_dia"]

    mejora = metricas_12m["mejora_contencion"]
    det_mod = metricas_12m["deterioro_moderado"]
    det_sev = metricas_12m["deterioro_severo"]
    err = metricas_12m["comportamiento_erratico"]
    ult3_cont = metricas_12m["ultimos_todos_contenido"]
    ult3_no = metricas_12m["ultimos_todos_no_cont"]

    # Overrides
    if ult3_no and n_ep >= 3:
        return ("5. NO CONTENIBLE", "Últimos 3 Episodios NO Contenidos (12M)")

    if det_sev and pct < u["autopago_min"]:
        return ("4. ALTO RIESGO", "Deterioro Severo Reciente (12M)")

    # 5. NO CONTENIBLE
    if pct < u["no_contenible_max"] and n_ep >= u["min_episodios_nc"]:
        return ("5. NO CONTENIBLE", f"{pct:.0f}% Contención (12M, {n_ep} eps)")

    if pct < u["no_contenible_max"] and n_ep < u["min_episodios_nc"]:
        return ("4. ALTO RIESGO", f"{pct:.0f}% Cont - Pocos Episodios (12M, {n_ep})")

    # 4. ALTO RIESGO por rango
    if u["alto_riesgo_min"] <= pct < u["limite_min"]:
        return ("4. ALTO RIESGO", f"{pct:.0f}% Contención (12M)")

    # estabilidad recordatorio
    max_std = u.get("recordatorio_max_std", 6.5)
    max_dias = u.get("recordatorio_max_dias", 13)

    std_ok = True if n_dias < 3 else (std <= max_std)
    estable = (not det_mod) and (not err) and std_ok
    no_tarde = (prom <= max_dias)

    # 3. LÍMITE (por rango o señales)
    en_rango_lim = (u["limite_min"] <= pct < u["recordatorio_min"])
    if en_rango_lim or ((det_mod or err) and pct < u["autopago_min"]):
        sen = []
        if det_mod:
            sen.append("Deterioro")
        if err:
            sen.append(f"Errático sd {std:.1f}")
        if prom >= 11:
            sen.append(f"Día {prom:.0f}")
        det = f"{pct:.0f}% Cont"
        if sen:
            det += " + " + ", ".join(sen)
        return ("3. LÍMITE", det)

    # 2. RECORDATORIO
    if u["recordatorio_min"] <= pct < u["autopago_min"]:
        if estable and no_tarde:
            suf = f" (sd {std:.1f})" if n_dias >= 3 else ""
            return ("2. RECORDATORIO", f"{pct:.0f}% Cont ESTABLE, día {prom:.0f}{suf}")
        razones = []
        if not estable:
            razones.append("Inestable")
        if not no_tarde:
            razones.append(f"Tarde día {prom:.0f}")
        return ("3. LÍMITE", f"{pct:.0f}% Cont + " + ", ".join(razones))

    # 1. AUTOPAGO
    if pct >= u["autopago_min"]:
        paga_rapido = (prom <= u["autopago_max_dias"])
        racha = (n_ep >= 3 and ult3_cont)
        mejorando = (n_ep >= 4 and mejora > 20)

        if paga_rapido or racha or mejorando:
            if paga_rapido:
                return ("1. AUTOPAGO", f"{pct:.0f}% Cont + Rápido (día {prom:.0f})")
            if racha:
                return ("1. AUTOPAGO", f"{pct:.0f}% Cont + Racha 3 Contenidos")
            return ("1. AUTOPAGO", f"{pct:.0f}% Cont + Mejorando")

        # % alto pero no autopago fuerte
        if estable and no_tarde:
            return ("2. RECORDATORIO", f"{pct:.0f}% Cont alto pero NO autopago; estable día {prom:.0f}")
        return ("3. LÍMITE", f"{pct:.0f}% Cont alto pero inestable/tardío (día {prom:.0f})")

    return ("3. LÍMITE", f"{pct:.0f}% Cont (fallback)")


# ══════════════════════════════════════════════════════════════════════════════
# PROCESAR DATASET
# ══════════════════════════════════════════════════════════════════════════════

def procesar_dataset_completo_v58(ruta_archivo: str) -> pd.DataFrame:
    print("\n" + "=" * 100)
    print("CLASIFICADOR PREDICTIVO V5.8 - ESTÁNDAR 12M + REINGRESO 6M (SIN CD_R / PDP)")
    print("=" * 100)

    mostrar_umbrales_configurados()

    encoding = detectar_encoding(ruta_archivo)
    df = pd.read_csv(ruta_archivo, encoding=encoding)
    print(f"📂 Datos cargados: {len(df):,} registros")

    df["Fecha_Inicio_Parsed"] = df["Fecha_Inicio"].apply(parsear_fecha)
    df["Fecha_Fin_Parsed"] = df["Fecha_Fin"].apply(parsear_fecha)

    df_valido = df[df["Fecha_Inicio_Parsed"].notna() & df["Fecha_Fin_Parsed"].notna()].copy()
    df_valido = df_valido.sort_values(["CUENTA", "Fecha_Inicio_Parsed"])

    print(f"   Episodios válidos: {len(df_valido):,}")
    print(f"   Cuentas únicas: {df_valido['CUENTA'].nunique():,}")

    # columnas salida
    df_valido["Categoria_Predictiva"] = ""
    df_valido["Detalle_Clasificacion"] = ""
    df_valido["N_Episodios_Previos_12M"] = 0
    df_valido["Pct_Contencion_12M"] = 0.0
    df_valido["Promedio_Dias_12M"] = 0.0
    df_valido["Std_Dias_12M"] = 0.0
    df_valido["N_Contenidos_12M"] = 0
    df_valido["N_Contenidos_con_Dia_12M"] = 0
    df_valido["Tiene_Deterioro_12M"] = False
    df_valido["Es_Erratico_12M"] = False
    df_valido["Es_Reingreso"] = False

    cuentas = df_valido["CUENTA"].unique()
    total = len(cuentas)

    print("\n" + "=" * 100)
    print("🎯 CLASIFICANDO EPISODIOS...")
    print("=" * 100 + "\n")

    for i, cuenta in enumerate(cuentas, 1):
        eps = df_valido[df_valido["CUENTA"] == cuenta].copy().sort_values("Fecha_Inicio_Parsed")

        for idx_ep in eps.index:
            ep = eps.loc[idx_ep]
            ini = ep["Fecha_Inicio_Parsed"]
            prod = ep.get("Grupo_Producto", "")

            # historial total previo (sin límite de ventana)
            prev_total = eps[
                (eps["Fecha_Fin_Parsed"] < ini)
                & (eps["Resultado"].isin(["CONTENIDO", "NO CONTENIDO"]))
            ].copy()

            tiene_historial_total = (len(prev_total) > 0)

            # reingreso: existe historial pero último episodio terminó antes de (ini - 6 meses)
            es_reingreso = False
            gap_detalle = ""
            if tiene_historial_total:
                last_fin = prev_total["Fecha_Fin_Parsed"].max()
                corte_reingreso = ini - pd.DateOffset(months=REINGRESO_MESES)
                if last_fin < corte_reingreso:
                    es_reingreso = True
                    gap_dias = (ini - last_fin).days
                    gap_detalle = f"{gap_dias} días (~{REINGRESO_MESES}+ meses)"
            
            # ventana de comportamiento 12 meses calendario (si no hay data suficiente, usa lo disponible)
            corte_12m = ini - pd.DateOffset(months=VENTANA_COMPORTAMIENTO_MESES)
            prev_12m = prev_total[prev_total["Fecha_Fin_Parsed"] >= corte_12m].copy()

            m12 = calcular_metricas_historicas_v58(prev_12m)
            cat, det = clasificar_episodio_v58(
                metricas_12m=m12,
                producto=prod,
                tiene_historial_total=tiene_historial_total,
                es_reingreso=es_reingreso,
                gap_reingreso_detalle=gap_detalle
            )

            df_valido.at[idx_ep, "Categoria_Predictiva"] = cat
            df_valido.at[idx_ep, "Detalle_Clasificacion"] = det
            df_valido.at[idx_ep, "Es_Reingreso"] = es_reingreso

            # métricas 12M (aunque sea reingreso, quedan como referencia)
            df_valido.at[idx_ep, "N_Episodios_Previos_12M"] = m12["n_episodios"]
            df_valido.at[idx_ep, "Pct_Contencion_12M"] = round(m12["pct_contenidos"], 1)
            df_valido.at[idx_ep, "Promedio_Dias_12M"] = round(m12["promedio_dias"], 1)
            df_valido.at[idx_ep, "Std_Dias_12M"] = round(m12["std_dias"], 1)
            df_valido.at[idx_ep, "N_Contenidos_12M"] = m12["n_contenidos"]
            df_valido.at[idx_ep, "N_Contenidos_con_Dia_12M"] = m12["n_contenidos_con_dia"]
            df_valido.at[idx_ep, "Tiene_Deterioro_12M"] = bool(m12["deterioro_moderado"])
            df_valido.at[idx_ep, "Es_Erratico_12M"] = bool(m12["comportamiento_erratico"])

        if i % 100 == 0 or i == total:
            print(f"   Procesadas: {i:,}/{total:,} cuentas ({(i/total)*100:.1f}%)", end="\r")

    print("\n\n✅ Clasificación completada\n")

    # Guardar
    columnas_eliminar = [
        col for col in df_valido.columns
        if col.startswith("_") or col in ["Fecha_Inicio_Parsed", "Fecha_Fin_Parsed"]
    ]
    df_resultado = df_valido.drop(columns=columnas_eliminar, errors="ignore")

    ruta_salida = ruta_archivo.replace(".csv", "_CLASIFICADO_V5.8_ESTANDAR.csv")
    df_resultado.to_csv(ruta_salida, index=False, encoding="utf-8-sig")
    print(f"✅ Archivo guardado: {ruta_salida}")

    return df_resultado


if __name__ == "__main__":
    try:
        procesar_dataset_completo_v58(RUTA_DATOS)
    except FileNotFoundError:
        print(f"\n❌ ERROR: No se encontró el archivo '{RUTA_DATOS}'")
    except Exception as e:
        print(f"\n❌ ERROR: {str(e)}")
        import traceback
        traceback.print_exc()
