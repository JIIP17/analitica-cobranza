# =============================================================================
# 03_scoring_telefonos.py  —  SCORING DE TELEFONOS v2 (alcanzabilidad)
# -----------------------------------------------------------------------------
# v2 (03-10-2026): RETROALIMENTACION DE HERRAMIENTAS ALTERNAS (HT).
#   Respaldo de la v1 en _to_delete/03_scoring_telefonos.py.bak_20261003.
#   La v1 solo aprendia de las gestiones de asesor en la BD (MejorEstadoContacto).
#   En Cartera_C casi todo lo marca el IVR y esos resultados no vuelven a la BD:
#   entre el 01-08 y el 01-10 solo N de millones de telefonos cambiaron
#   de escalon mientras el IVR marco N numeros. Al 01-10, N clientes
#   tenian como Rank 1 un numero que el IVR ya habia reportado invalido.
#   Ahora lee los reportes de reporte_gestiones_hibrido.py
#   (Reportes_Automatizados, subcarpetas incluidas, ultimos 90 dias) y por numero:
#     - El IVR contesto -> los escalones 4-6 (apagado, no ingresa, virgen) suben a
#       "3. Linea viva". Backtest (reglas al 31-08, resultados de setiembre): en
#       los N clientes donde ese numero paso a Rank 1, contesto el IVR 53.6%
#       contra 28.0% del Rank 1 anterior.
#     - Invalido (IVR "revisar numero" o asesor "Numero No Valido") sin respuesta
#       despues -> se anota en Estado_HT y el numero NO se mueve. Se probo bajarlo
#       al fondo (HT_ESPERA_INVALIDOS) y empeoraba: el siguiente numero del cliente
#       contesto el IVR 1.4% contra 5.0% del invalido. El problema de esos clientes
#       es que no tienen otro numero bueno: salen en la lista nueva.
#   Nuevas salidas: columna Estado_HT en telefono_manejo_scoring_tel.csv y
#   clientes_sin_telefono_vivo_<CARTERA>.csv (Rank 1 invalido por IVR y ningun
#   numero con señal de vida: para buscarles numero nuevo, por cuadrante y deuda).
#   El modelo p_alcance no cambia: se entrena igual que en la v1, con la BD.
#
# DIFERENCIA CONCEPTUAL CON EL MOTOR DE CLIENTES:
#   00_motor_priorizacion.py  ->  "¿este cliente va a PAGAR?"
#   este script               ->  "¿en este telefono CONTESTA UN HUMANO?"
#   No son la misma pregunta y no se ordenan igual. Un titular que dice
#   "insolvente" (1121) o "no me comprometo" (1123) es un TELEFONO EXCELENTE:
#   la linea funciona y contesta la persona correcta. Que no quiera pagar es
#   problema del otro modelo. Un 1128 (fallecido) tambien es buen telefono:
#   alguien contesto e informo, y el caso es gestionable via desgravamen.
#
# DOS REGLAS METODOLOGICAS QUE EL SCRIPT APLICA SOLO (no son opinion mia):
#   1) TEST DE CONTAMINACION: si una categoria casi no aparece en telefonos
#      virgenes, es CONSECUENCIA del contacto y no lo predice. Se excluye.
#      (asi se cayo el uso de Contacto='CONYUGE', 'AVAL', etc.)
#   2) CONDICIONAR POR EXPOSICION: toda tasa se mide SOLO sobre telefonos que
#      si fueron marcados. Las tasas crudas mienten porque el ~86% nunca se
#      marco. (asi se cayo la acusacion de que tipoCtobusqueda 8+ era basura)
#
# COLUMNAS QUE **NO** SE USAN Y POR QUE:
#   NroGest_CallTel : no cuenta llamadas de asesora, es un acumulado historico
#                     de todo canal (mediana 10x mayor que NroGestiones, max 249).
#                     Solo se usa como FLAG binario tiene_registro.
#   NroGestiones    : nivel cliente y 98% vacio -> no distingue entre los
#                     telefonos de un mismo cliente.
#   MejorCodigo     : nivel cliente. No aplica a telefonos.
#
# FLUJO DE EJECUCION: run_pipeline.py corre master_strategy.py ->
#   00_motor_priorizacion.py -> este script. El dashboard_masivo lee
#   telefono_manejo_scoring_tel.csv (cuadrantes del motor + Score_Numero + Rank).
#
# Uso:
#   python 03_scoring_telefonos.py                (carteras de CARTERAS_GLOBALES)
#   python 03_scoring_telefonos.py CARTERA_C     (o CARTERA_B, CARTERA_B_ACTIVA, CARTERA_H)
#   python 03_scoring_telefonos.py "C:\...\Estrategia 27-07 (19-Cartera_C Masiva)"
#   opciones: --sin-ht (comportamiento v1)  --sin-historico  (--full no hace nada)
#   pruebas : TEL_HT_DIR=<carpeta de reportes HT>  TEL_HT_CACHE_DIR=<carpeta cache>
# =============================================================================

# Define aquí los IDs de las carteras (sin espacios). EJP: "19" o "50"
# Si lo dejas vacío (""), el script te preguntará en la consola.
CARTERAS_GLOBALES = "19,50"
# OJO run_pipeline: master_strategy.py, 00_motor_priorizacion.py y 03_scoring_telefonos.py tienen cada uno su CARTERAS_GLOBALES; si los dejas distintos, el motor/03 se detienen con error claro (ANALISIS-020 H5).
# Si alli queda vacio (""), el script te preguntara en la consola.

import os
import re
import sys
import glob
import argparse
import fnmatch
import hashlib
import unicodedata
from datetime import datetime

import numpy as np
import pandas as pd

try:
    import cartera_config as cfgmod
except Exception:
    cfgmod = None

try:
    import xgboost as xgb
    _HAS_XGB = True
except ImportError:
    _HAS_XGB = False

PATRON_FECHA = re.compile(r"Estrategia (\d{2}-\d{2})")

# ─── Columnas minimas que se leen (a N M filas leer las 46 cuesta ~7 GB) ──────
COLS_TEL = ["Doc_Cartera", "Documento", "Numero", "Contacto", "tipoCtobusqueda",
            "MejorEstadoContacto", "MejorCodigoGestion", "NroGest_CallTel",
            "plan_regulador", "idTelefono"]
COLS_CLI = ["Cuadrante_Cobranza", "p_pago", "p_contacto", "valor_esperado",
            "NombreDeudor", "TotalDeuda", "Cartera", "idCartera", "Mes"]

# ─── Escalera de ALCANZABILIDAD (no de intencion de pago) ────────────────────
# Guiada por MejorEstadoContacto, que es la agrupacion NATIVA de la BD
# (tabla contactabilidad). Asi las familias 2xxx/3xxx entran solas y no hay que
# mantener listas de codigos a mano que cambian.
TIERS = {
    1: "1. Titular contesta",            # Contacto Directo  (incl. 1120/1121/1123)
    2: "2. Tercero contesta",            # Contacto Indirecto (incl. 1128 fallecido)
    3: "3. Linea viva, no identificada", # Por Determinar (1131/1132)
    4: "4. Apagado",                     # Sin Contacto + 1133
    5: "5. No ingresa / ocupado",        # Sin Contacto + 1134/2123
    6: "6. Virgen (sin dato)",           # Sin Gestion / 1162
    7: "7. Invalido por IVR (en espera)", # v2: IVR/asesor invalido, sin contacto en la BD
}
# Banda de score por tier. Dentro de cada banda se ordena por p_alcance.
# Virgen va ARRIBA de apagado a proposito: "sin evidencia" es mejor apuesta
# que "evidencia negativa confirmada".
BANDAS = {1: (85, 100), 2: (70, 85), 3: (55, 70), 6: (20, 55), 4: (10, 20), 5: (5, 10), 7: (0, 5)}

# ─── Normalizacion de 'Contacto' ──────────────────────────────────────────────
MAP_CONTACTO = [
    ("TITULAR",    ["TITULAR"]),
    ("CONYUGE",    ["CONYUG", "ESPOS"]),
    ("FAMILIAR",   ["HERMAN", "HIJO", "HIJA", "PADRE", "MADRE", "FAMILIAR",
                    "PRIMO", "TIO", "SOBRIN", "NIETO", "CUNAD", "SUEGR", "ABUEL"]),
    ("LEGAL_AVAL", ["AVAL", "GARANTE", "LEGAL", "ENCARGAD", "EMPRESA",
                    "TRABAJO", "LABORAL", "OFICINA"]),
]

# ─── Grupos de tipoCtobusqueda segun el catalogo oficial ─────────────────────
# El valor 0 va SEPARADO de 1 porque se comporta distinto por cartera:
#   Cartera_C: tc=0 alcanza 7.7% vs tc=1 20.0%  -> 0 es el peor
#   CARTERA_B:        tc=0 alcanza 47.5% vs tc=1 19.3% -> 0 es el mejor (pocos numeros)
# Hardcodear "0 = sospechoso" habria penalizado en CARTERA_B justo a los mejores numeros.
# El script aprende por cartera si tc=0 rinde mal (aprender_origen_pobre).
def grupo_tc(v):
    if pd.isna(v):
        return "SIN_CLASIFICAR"
    try:
        v = int(v)
    except (ValueError, TypeError):
        return "SIN_CLASIFICAR"
    if v == 0:
        return "CERO"          # puede ser excelente (CARTERA_B) o malo (Cartera_C)
    if v == 1:
        return "TITULAR"
    if v in (2, 3, 4, 5, 6):
        return "RELACIONADO"
    if v == 7:
        return "TERCERO"
    return "OTROS_8MAS"


# =============================================================================
# UTILIDADES
# =============================================================================

def _norm(s):
    if pd.isna(s):
        return ""
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", re.sub(r"[^A-Za-z ]", " ", s)).strip().upper()


def cat_contacto(s):
    t = _norm(s)
    if t == "":
        return "VACIO"
    if len(t) <= 2:
        return "BASURA"
    for etiqueta, claves in MAP_CONTACTO:
        if any(k in t for k in claves):
            return etiqueta
    if len(t.split()) >= 2:
        return "NOMBRE_PROPIO"
    return "OTRO"


def _map_uniques(serie, fn):
    """Aplica fn solo sobre los valores distintos y mapea.
    En N M filas con N valores distintos baja de segundos a milisegundos."""
    s = serie.astype("string")
    mapa = {v: fn(v) for v in s.dropna().unique()}
    return s.map(mapa).fillna(fn(None))


def _hallar(folder, prefijos):
    for pre in prefijos:
        for ext in (".csv", ".xlsx"):
            f = os.path.join(folder, pre + ext)
            if os.path.exists(f):
                return f
    for pre in prefijos:
        hits = (glob.glob(os.path.join(folder, pre + "*.csv"))
                + glob.glob(os.path.join(folder, pre + "*.xlsx")))
        if hits:
            return hits[0]
    return None


def _leer(path, cols=None):
    """Lee solo las columnas necesarias. Usa dtypes eficientes (clave a N M filas)."""
    if path.lower().endswith(".xlsx"):
        df = pd.read_excel(path, dtype=str)
        return df[[c for c in df.columns if cols is None or c in cols]]
    cabecera = pd.read_csv(path, nrows=0, encoding="utf-8-sig").columns.tolist()
    usar = cabecera if cols is None else [c for c in cabecera if c in cols]
    # idTelefono se lee como string para to_numeric posterior; numeros y texto como string;
    # categoricas del modelo como category para ahorrar RAM.
    tipos = {}
    for c in usar:
        if c in ("Numero", "Doc_Cartera", "Documento", "Contacto", "idTelefono"):
            tipos[c] = "string"
        else:
            tipos[c] = "category"
    return pd.read_csv(path, usecols=usar, dtype=tipos, encoding="utf-8-sig")


def descubrir_cohortes(base_dir):
    # TAREA-070: con EMPRESA_FECHA_NOCHE (corrida nocturna) se ignoran las carpetas posteriores a esa noche.
    noche = (os.environ.get("EMPRESA_FECHA_NOCHE") or "").strip()
    noche = datetime.strptime(noche, "%Y-%m-%d") if noche else None
    out = []
    for root, _, _ in os.walk(base_dir):
        m = PATRON_FECHA.search(os.path.basename(root))
        if not m or _hallar(root, ["telefono_manejo", "telefono_manejo_scoring_tel"]) is None:
            continue
        try:
            anio = datetime.fromtimestamp(os.path.getmtime(root)).year
            fecha = datetime.strptime(f"{m.group(1)}-{anio}", "%d-%m-%Y")
            if noche is not None and fecha > noche:
                continue
            out.append((fecha, root))
        except ValueError:
            continue
    por_mes = {}
    for fecha, folder in out:
        k = (fecha.year, fecha.month)
        if k not in por_mes or fecha > por_mes[k][0]:
            por_mes[k] = (fecha, folder)
    return sorted(por_mes.values(), key=lambda t: t[0])


# =============================================================================
# 1. TABLA A NIVEL TELEFONO
# =============================================================================

def nivel_telefono(df):
    """
    Colapsa el DataFrame a 1 fila por (Doc_Cartera, Numero) y construye features.
    Solo conserva celulares peruanos con formato 9XXXXXXXX.

    Retorna el DataFrame colapsado mas dos flags en t.attrs:
      descartados    : numeros descartados por formato invalido
      orden_estable  : True si idTelefono existe y permite orden reproducible
    """
    d = df.copy()
    if "Doc_Cartera" not in d.columns and "Documento" in d.columns:
        d = d.rename(columns={"Documento": "Doc_Cartera"})
    for c in COLS_TEL:
        if c not in d.columns:
            d[c] = np.nan

    d["Doc_Cartera"] = d["Doc_Cartera"].astype("string").str.strip()
    d["Numero"]      = d["Numero"].astype("string").str.strip()
    n0          = len(d)
    d           = d[d["Numero"].str.match(r"^9\d{8}$", na=False)]
    descartados = n0 - len(d)

    d["_cod"] = pd.to_numeric(d["MejorCodigoGestion"], errors="coerce")
    d["_est"] = _map_uniques(d["MejorEstadoContacto"], _norm)
    d["_reg"] = (pd.to_numeric(d["NroGest_CallTel"], errors="coerce").fillna(0) > 0).astype(int)

    # orden de carga: idTelefono si existe (estable entre corridas), si no filas.
    # NOTA: telefonos1.py necesita tener idTelefono en el SELECT para que esto funcione.
    # Sin ORDER BY en la consulta SQL el orden de filas no es reproducible.
    idt = pd.to_numeric(d["idTelefono"], errors="coerce")
    orden_estable = bool(idt.notna().any())
    d["_ord"] = idt if orden_estable else pd.Series(np.arange(len(d)), index=d.index)

    t = (d.groupby(["Doc_Cartera", "Numero"], as_index=False)
          .agg(cod=("_cod", "min"),
               est=("_est", "first"),
               tiene_registro=("_reg", "max"),
               orden_carga=("_ord", "min"),
               n_obligaciones=("_ord", "size"),
               Contacto=("Contacto", "first"),
               tipoCtobusqueda=("tipoCtobusqueda", "first"),
               plan_regulador=("plan_regulador", "first")))

    # Guardar metadatos en attrs (se accede inmediatamente despues, antes de operaciones
    # que podrian perderlos)
    t.attrs["descartados"]   = descartados
    t.attrs["orden_estable"] = orden_estable

    # --- tier de alcanzabilidad, guiado por la agrupacion nativa de la BD ---
    est = t["est"].fillna("")
    cod = t["cod"]
    t["tier"] = np.select(
        [est.eq("CONTACTO DIRECTO"),
         est.eq("CONTACTO INDIRECTO"),
         est.eq("POR DETERMINAR"),
         est.eq("SIN CONTACTO") & cod.eq(1133),
         est.eq("SIN CONTACTO"),
         est.eq("SIN GESTION") | cod.eq(1162)],
        [1, 2, 3, 4, 5, 6], default=5
    ).astype(int)
    t["tier_desc"] = t["tier"].map(TIERS)
    t["virgen"]    = (t["tier"] == 6).astype(int)
    t["alcanzado"] = t["tier"].isin([1, 2]).astype(int)

    # --- atributos de carga (disponibles tambien en los virgenes) ---
    t["cc"]       = _map_uniques(t["Contacto"], cat_contacto)
    t["tc_grupo"] = pd.to_numeric(t["tipoCtobusqueda"], errors="coerce").map(grupo_tc)
    t["n_dni_mismo_numero"] = t.groupby("Numero")["Doc_Cartera"].transform("nunique")
    t["tel_por_cliente"]    = t.groupby("Doc_Cartera")["Numero"].transform("size")
    t["orden_en_cliente"]   = t.groupby("Doc_Cartera")["orden_carga"].rank(method="first")
    t["prefijo"]            = t["Numero"].str[:3].astype(str)

    # --- deteccion de basura estructural (100% vectorizado) ---
    # Requiere numpy >= 1.20 para sliding_window_view.
    try:
        numeros_str = "".join(t["Numero"].tolist())    # concatena todos (9 chars cada uno)
        dig = (np.frombuffer(numeros_str.encode("ascii"), dtype=np.uint8)
                 .reshape(len(t), 9) - 48)
        vent = np.lib.stride_tricks.sliding_window_view
        pocos = ((1 + (np.diff(np.sort(dig, axis=1), axis=1) != 0).sum(1)) <= 3)
        rep   = vent(np.diff(dig, axis=1) == 0, 5, axis=1).all(2).any(1)
        seq   = vent(np.diff(dig, axis=1) == 1, 5, axis=1).all(2).any(1)
        tope  = t["tel_por_cliente"].quantile(0.99)
        t["basura_estructural"] = (
            pd.Series(pocos | rep | seq, index=t.index)
            | (t["n_dni_mismo_numero"] >= 5)
            | (t["tel_por_cliente"] > max(tope, 100))
        ).astype(int)
    except Exception:
        # Fallback para numpy < 1.20: solo los criterios de conteo
        tope = t["tel_por_cliente"].quantile(0.99)
        t["basura_estructural"] = (
            (t["n_dni_mismo_numero"] >= 5)
            | (t["tel_por_cliente"] > max(tope, 100))
        ).astype(int)

    return t


# =============================================================================
# 2. LOS DOS TESTS METODOLOGICOS
# =============================================================================

FEATURES_CAT     = ["cc", "tc_grupo", "prefijo", "plan_regulador"]
UMBRAL_FEATURE   = 0.05    # si las cat. contaminadas pesan >5% de los MARCADOS
                           # se descarta la feature completa (el hueco tambien informa)
RATIO_CONTAMINADA = 0.70   # <70% de la virginidad de la base
MARGEN_CONTAMINADA = 0.15  # 15 pts por debajo de la base (basta que uno dispare)
MIN_N_CATEGORIA   = 100    # marcados minimos para juzgar una categoria
MIN_MARCADOS_POR_CAT = 50  # para que una categoria entre como dummy al modelo


def test_contaminacion(t, col, ratio=RATIO_CONTAMINADA, margen=MARGEN_CONTAMINADA):
    """
    Una categoria contaminada casi no aparece en virgenes -> es consecuencia del
    contacto (o de la seleccion para gestion), no lo predice.

    Se usan DOS criterios; basta que uno dispare:
      - absoluto (base - 15 pts): atrapa plan_regulador POSTPAGO en Cartera_C
        (64.0% vs base 86.5%), que el relativo deja pasar (0.74 > 0.70).
      - relativo (70% de la base): en CARTERA_B (base 37.8%) el absoluto quedaria en
        22.8% y no atraparia casi nada.
    """
    base = t["virgen"].mean()
    g = t.groupby(col, observed=True).agg(
        n=("Numero", "size"),
        pct_virgen=("virgen", "mean"),
        marcados=("virgen", lambda s: int((s == 0).sum()))
    )
    g["ratio_vs_base"] = (g["pct_virgen"] / base).round(2) if base > 0 else np.nan
    g["por_ratio"]    = g["ratio_vs_base"] < ratio
    g["por_margen"]   = g["pct_virgen"] < (base - margen)
    g["contaminada"]  = g["por_ratio"] | g["por_margen"]
    g["veredicto"]    = np.where(g["contaminada"], "CONTAMINADA (no usar)", "usable")
    return g, set(g.index[~g["contaminada"]])


def test_senal(t, col, alpha=0.01):
    """
    Chi-cuadrado entre la categoria y 'alcanzado', solo sobre marcados.
    Si la feature no discrimina estadisticamente, no entra al modelo.
    """
    try:
        from scipy.stats import chi2_contingency
    except ImportError:
        return True, np.nan
    m  = t[t["virgen"] == 0]
    vc = m[col].value_counts()
    cats = vc[vc >= MIN_MARCADOS_POR_CAT].index
    if len(cats) < 2:
        return False, np.nan
    tab = pd.crosstab(
        m.loc[m[col].isin(cats), col].astype(str),
        m.loc[m[col].isin(cats), "alcanzado"]
    )
    if tab.shape[0] < 2 or tab.shape[1] < 2:
        return False, np.nan
    try:
        _, pv, _, _ = chi2_contingency(tab)
    except Exception:
        return True, np.nan
    return bool(pv < alpha), float(pv)


def filtrar_features(t, margen=MARGEN_CONTAMINADA):
    """
    Aplica los dos tests a todas las features candidatas y decide cuales
    entran al modelo de p_alcance.
    """
    n_marc = max(int((t["virgen"] == 0).sum()), 1)
    reporte, usables, descartadas = {}, {}, []
    for col in FEATURES_CAT:
        if col not in t.columns:
            continue
        rep, ok = test_contaminacion(t, col, margen)
        peso = rep.loc[rep["contaminada"], "marcados"].sum() / n_marc
        rep.attrs["peso_contaminado"] = peso
        reporte[col] = rep
        if peso > UMBRAL_FEATURE:
            descartadas.append((col, f"contaminada ({peso:.1%} de los marcados)"))
            continue
        hay_senal, pv = test_senal(t, col)
        if not hay_senal:
            descartadas.append((col, "sin senal discriminante"
                                + (f" (chi2 p={pv:.3f})" if pd.notna(pv) else "")))
            continue
        usables[col] = ok
    return reporte, usables, descartadas


def tasa_condicionada(t, col):
    """Tasa de alcance SOLO sobre telefonos ya marcados (elimina sesgo de exposicion)."""
    g = t[t["virgen"] == 0]
    if g.empty:
        return pd.DataFrame()
    r = g.groupby(col, observed=True).agg(
        marcados=("Numero", "size"),
        pct_alcanzado=("alcanzado", "mean")
    )
    return r.sort_values("pct_alcanzado", ascending=False)


# =============================================================================
# 3. p_alcance: "si lo marco, ¿contesta un humano?"
#    Entrenado SOLO sobre marcados (condicionado por exposicion) y SOLO con
#    atributos de carga que pasaron el test de contaminacion.
# =============================================================================

def _matriz(t, usables, cats_ref=None):
    """Construye la matriz de features para el modelo de alcanzabilidad."""
    num = ["n_dni_mismo_numero", "tel_por_cliente", "orden_en_cliente",
           "n_obligaciones", "basura_estructural"]
    X = t[num].astype(float).copy()
    X["tel_por_cliente"] = X["tel_por_cliente"].clip(upper=40)
    cats = {}
    for col in usables:
        serie = t[col].astype("string").fillna("VACIO")
        serie = serie.where(serie.isin(usables[col]), "VACIO")
        s = serie.astype(str)
        if cats_ref and col in cats_ref:
            top = cats_ref[col]
        else:
            vc  = s.value_counts()
            top = list(vc[vc >= MIN_MARCADOS_POR_CAT].head(15).index)
            if len(top) < 2:
                continue
        cats[col] = top
        s = s.where(s.isin(top), "OTRO")
        d = pd.get_dummies(s, prefix=col)
        for v in top + ["OTRO"]:
            if f"{col}_{v}" not in d.columns:
                d[f"{col}_{v}"] = 0
        X = pd.concat([X, d[[f"{col}_{v}" for v in top + ["OTRO"]]]], axis=1)
    X.columns = [re.sub(r"[\[\]<>,\s]", "_", str(c)) for c in X.columns]
    return X.replace([np.inf, -np.inf], np.nan).fillna(0).astype("float32"), cats


def p_alcance(t, usables):
    """
    Devuelve (p, metodo, base [, importancias]) segun la calidad de la data.
    Siempre 3 elementos; el 4to (importancias XGBoost) es opcional.
    """
    marcados = t[t["virgen"] == 0]
    base     = float(marcados["alcanzado"].mean()) if len(marcados) else 0.0

    # Heuristica cuando hay pocos marcados: atributos de carga sin modelo
    if len(marcados) < 500 or marcados["alcanzado"].sum() < 50:
        h = (t["cc"].eq("TITULAR").astype(float) * 3
             + t["cc"].eq("FAMILIAR").astype(float) * 2
             - t["basura_estructural"].astype(float) * 3
             - t["orden_en_cliente"].astype(float) / 100.0)
        return h.rank(pct=True).values, "heuristica (pocos marcados)", base

    Xtr, cats = _matriz(marcados, usables)
    ytr       = marcados["alcanzado"].values
    Xall, _   = _matriz(t, usables, cats_ref=cats)
    Xall      = Xall.reindex(columns=Xtr.columns, fill_value=0)

    # Fallback sin XGBoost: target encoding suavizado
    if not _HAS_XGB:
        p = np.zeros(len(t))
        for c in ["cc", "tc_grupo", "prefijo"]:
            g   = pd.DataFrame({"k": marcados[c].astype(str), "y": ytr}).groupby("k")["y"].agg(["mean", "count"])
            enc = (g["mean"] * g["count"] + base * 50) / (g["count"] + 50)
            p  += t[c].astype(str).map(enc).fillna(base).values
        return p / 3, "target-encoding (sin xgboost)", base

    pos = max(int(ytr.sum()), 1)
    m = xgb.XGBClassifier(
        n_estimators=300, max_depth=5, learning_rate=0.07,
        subsample=0.9, colsample_bytree=0.9,
        scale_pos_weight=(len(ytr) - pos) / pos,
        random_state=42, n_jobs=-1, eval_metric="logloss"
    )
    m.fit(Xtr, ytr)
    imp = (pd.Series(m.feature_importances_, index=Xtr.columns)
           .sort_values(ascending=False).head(12))
    return (m.predict_proba(Xall)[:, 1],
            f"XGBoost sobre {len(marcados):,} marcados",
            base,
            imp)


# =============================================================================
# 4. SCORE EN BANDAS + RANKING
# =============================================================================

def calcular_score(t, p):
    """
    Asigna score_telefono (0-100) usando el sistema de bandas por tier.
    Dentro de cada banda, el orden lo da p_alcance (score exacto continuo).
    Los tiers malos (apagado, no ingresa) van en las bandas bajas aunque
    el modelo les de p_alcance alto.
    """
    t = t.copy()
    t["p_alcance"] = p
    score = np.zeros(len(t), dtype=float)
    for tier, (lo, hi) in BANDAS.items():
        m = (t["tier"] == tier).values
        if not m.any():
            continue
        pos      = pd.Series(t.loc[m, "p_alcance"].values).rank(pct=True).values
        score[m] = lo + pos * (hi - lo)
    t["_score_exacto"]  = score
    t["score_telefono"] = np.round(score, 1)
    return t


# ─── Cascada de desempate ─────────────────────────────────────────────────────
# Cuando dos telefonos del mismo cliente empatan en score_telefono (redondeado),
# se aplican estos criterios EN ORDEN hasta que uno gane.
# El ultimo (Numero) garantiza que la lista sea IDENTICA entre corridas.
DESEMPATE = [
    ("_score_exacto",      False),  # 1) score sin redondear (elimina la mayoria)
    ("tier",               True),   # 2) mejor tier (1 es mejor)
    ("_cc_rank",           True),   # 3) TITULAR(0) > FAMILIAR(1) > resto(2)
    ("_tc_cero",           True),   # 4) penalizar tc=0 si la cartera lo aprende como malo
    ("n_dni_mismo_numero", True),   # 5) numero exclusivo antes que compartido
    ("orden_en_cliente",   True),   # 6) orden de carga en la BD
    ("Numero",             True),   # 7) determinismo final: lista estable entre corridas
]


def rankear(t):
    """
    Asigna rank_telefono (1..N) por cliente, unico y DETERMINISTA.

    Columnas adicionales:
      rank_empate : rank con method='min' sobre score redondeado.
                    Si dos telefonos tienen el mismo score visible, comparten
                    el mismo rank_empate (ej: 1 y 1 -> el siguiente es 3, no 2).
      empate      : 1 si este telefono esta empatado visualmente con otro del cliente.
    """
    t = t.copy()
    t["_cc_rank"] = t["cc"].map({"TITULAR": 0, "FAMILIAR": 1}).fillna(2)
    # BUG FIX: la version original usaba "CERO_SOSPECHOSO" que nunca existe.
    # grupo_tc() devuelve "CERO" (no asumimos que es malo; lo aprende aprender_origen_pobre).
    t["_tc_cero"] = t["tc_grupo"].eq("CERO").astype(int)

    cols = [c for c, _ in DESEMPATE if c in t.columns]
    asc  = [a for c, a in DESEMPATE if c in t.columns]
    t    = t.sort_values(["Doc_Cartera"] + cols, ascending=[True] + asc)

    # v2: los numeros en espera por IVR (escalon 7) no reciben Rank; el resto del
    # cliente se numera 1..N sin ellos (en el dashboard salen con Rank vacio).
    valido = t["tier"].ne(7)
    tv = t[valido]
    t["rank_telefono"] = np.nan
    t.loc[valido, "rank_telefono"] = tv.groupby("Doc_Cartera").cumcount() + 1
    t["rank_empate"] = np.nan
    t.loc[valido, "rank_empate"] = (tv.groupby("Doc_Cartera")["score_telefono"]
                                    .rank(method="min", ascending=False))
    t["empate"] = 0
    t.loc[valido, "empate"] = (tv.groupby(["Doc_Cartera", "score_telefono"])["Numero"]
                               .transform("size") > 1).astype(int)
    return t.drop(columns=["_cc_rank", "_tc_cero"])


# =============================================================================
# 5. VEREDICTO POR NUMERO (sustento para limpiar la BD)
# =============================================================================

RATIO_ORIGEN_POBRE = 0.50    # categoria con <50% de la tasa base = origen pobre
FLAGS_BASE = {
    "flag_basura_estruc": "patron sintetico / carga masiva anomala",
    "flag_compartido":    "numero compartido por 5+ DNI",
}


def aprender_origen_pobre(t):
    """
    Aprende POR CARTERA que categorias de origen rinden mal.
    Solo juzga categorias con suficientes marcados, mide condicionado a exposicion.
    En Cartera_C detecta tipoCtobusqueda=0; en CARTERA_B no detecta nada (correcto).
    """
    m = t[t["virgen"] == 0]
    if m.empty:
        return {}, 0.0
    base  = m["alcanzado"].mean()
    malas = {}
    for col in ["tc_grupo", "cc"]:
        g   = m.groupby(col, observed=True).agg(marcados=("alcanzado", "size"),
                                                tasa=("alcanzado", "mean"))
        g   = g[g["marcados"] >= MIN_N_CATEGORIA]
        sel = list(g.index[g["tasa"] < base * RATIO_ORIGEN_POBRE])
        if sel:
            malas[col] = sel
    return malas, base


def ejes(t, malas):
    """
    Clasifica cada telefono en ejes INDEPENDIENTES (no un solo score circular).
      eje_alcanzabilidad : descriptivo (sale del tier, no del modelo)
      flag_origen_pobre  : aprendido de esta cartera
      flag_basura_estruc : patron sintetico o carga anomala
      flag_compartido    : numero compartido por 5+ DNI
      veredicto_numero   : etiqueta de conveniencia para la asesora
    """
    t = t.copy()
    t["eje_alcanzabilidad"] = np.select(
        [t["tier"].isin([1, 2]), t["tier"].eq(3), t["tier"].isin([4, 5]), t["tier"].eq(7)],
        ["ALCANZADO", "LINEA_VIVA", "SIN_CONTACTO_TECNICO", "INVALIDO_IVR"], default="VIRGEN"
    )
    op = pd.Series(False, index=t.index)
    for col, cats in malas.items():
        op |= t[col].isin(cats)
    t["flag_origen_pobre"]  = op.astype(int)
    t["flag_basura_estruc"] = t["basura_estructural"].astype(int)
    t["flag_compartido"]    = (t["n_dni_mismo_numero"] >= 5).astype(int)
    t["veredicto_numero"]   = np.select(
        [t["flag_basura_estruc"].eq(1),
         t["eje_alcanzabilidad"].eq("INVALIDO_IVR"),
         t["eje_alcanzabilidad"].eq("ALCANZADO"),
         t["eje_alcanzabilidad"].eq("LINEA_VIVA"),
         t["flag_origen_pobre"].eq(1),
         t["eje_alcanzabilidad"].eq("SIN_CONTACTO_TECNICO")],
        ["BASURA_ESTRUCTURAL", "INVALIDO_IVR", "VALIDADO", "LINEA_VIVA",
         "BAJA_CALIDAD_ORIGEN", "SIN_CONTACTO_TECNICO"],
        default="SIN_EVIDENCIA"
    )
    return t


def motivo(t):
    """
    Descripcion legible del score para cada telefono.
    BUG FIX: version original mezclaba numpy arrays y pandas Series en cadena
    de np.where, lo que era fragil. Ahora se construye con logica explícita.
    """
    resultado = []
    tier_vals  = t["tier_desc"].tolist()
    cc_vals    = t["cc"].tolist()
    tc_vals    = t["tc_grupo"].tolist()
    ndni_vals  = t["n_dni_mismo_numero"].tolist()
    basu_vals  = t["basura_estructural"].tolist()
    for i in range(len(t)):
        partes = [str(tier_vals[i])]
        if cc_vals[i] == "TITULAR":
            partes.append("Contacto=TITULAR")
        # BUG FIX: la version original buscaba "CERO_SOSPECHOSO" que nunca existe.
        # grupo_tc() devuelve "CERO". La nota es informativa, no peyorativa.
        if tc_vals[i] == "CERO":
            partes.append("tipoCtobusqueda=0 (verificar: titular en CARTERA_B / virgen en Cartera_C)")
        if ndni_vals[i] >= 5:
            partes.append(f"compartido por {int(ndni_vals[i])} DNI")
        if basu_vals[i] == 1:
            partes.append("patron/carga anomala")
        resultado.append(" | ".join(partes))
    return pd.Series(resultado, index=t.index)


# =============================================================================
# 6. HISTORICO DE SNAPSHOTS
# =============================================================================

def actualizar_historico(t, base_dir, nombre, snapshot):
    """
    Persiste el veredicto de cada numero mes a mes.
    El historico va a nivel NUMERO (no cliente-numero): la alcanzabilidad es
    una propiedad de la LINEA. Sin este dedup, un numero compartido por N DNI
    aparece N veces y la racha cuenta filas en vez de meses.
    """
    path = os.path.join(base_dir, f"historico_telefonos_{nombre}.csv")
    nuevo = (t[["Numero", "Doc_Cartera", "tier", "veredicto_numero",
                "tiene_registro", "p_alcance"]]
             .sort_values("tier")
             .drop_duplicates("Numero", keep="first").copy())
    nuevo.insert(0, "snapshot", snapshot)
    nuevo["p_alcance"] = nuevo["p_alcance"].round(4)

    if os.path.exists(path):
        viejo = pd.read_csv(path, dtype={"Doc_Cartera": str, "Numero": str})
        hist  = pd.concat([viejo[viejo["snapshot"] != snapshot], nuevo],
                          ignore_index=True)
    else:
        hist = nuevo
    hist.to_csv(path, index=False, encoding="utf-8-sig")

    # Consolidado: cuantos meses lleva el numero en el mismo veredicto.
    # Vectorizado: con groupby.apply sobre cientos de miles de numeros tardaria ~216 s.
    hist = hist.drop_duplicates(["snapshot", "Numero"], keep="first")
    h    = hist.sort_values(["Numero", "snapshot"]).copy()
    g    = h.groupby("Numero")
    cons = pd.DataFrame({
        "meses_observado":      g["snapshot"].nunique(),
        "veredicto_actual":     g["veredicto_numero"].last(),
        "veredictos_distintos": g["veredicto_numero"].nunique(),
        "nunca_gestionado":     g["tiene_registro"].max().eq(0).astype(int),
    })
    h["_rev"] = g.cumcount(ascending=False)
    mismatch  = h["veredicto_numero"].ne(g["veredicto_numero"].transform("last"))
    n_por_num = g.size()
    primer_cambio = h.loc[mismatch].groupby("Numero")["_rev"].min()
    cons["meses_en_veredicto_actual"] = (primer_cambio.reindex(n_por_num.index)
                                         .fillna(n_por_num).astype(int))
    cons = cons.reset_index()
    cons.to_csv(os.path.join(base_dir, f"historico_consolidado_{nombre}.csv"),
                index=False, encoding="utf-8-sig")
    return path, hist["snapshot"].nunique(), cons


MESES_PARA_PURGAR = 3


def penalizacion_medida(t, flags):
    """Cuanto peor rinde cada flag vs la base, condicionado a exposicion."""
    m = t[t["virgen"] == 0]
    if m.empty:
        return {}
    base = m["alcanzado"].mean()
    out  = {}
    for flag in flags:
        if flag not in m.columns:
            continue
        con = m.loc[m[flag] == 1, "alcanzado"]
        out[flag] = (np.nan if len(con) < MIN_N_CATEGORIA
                     else round(float(np.clip(1 - con.mean() / base, -1, 1)), 3))
    return out


def sustento_limpieza(t, cons, folder, nombre, flags):
    """
    Compara cada criterio CONTRA SU COMPLEMENTO, solo entre telefonos marcados.
    Es la unica comparacion sin sesgo de exposicion y defendible ante jefatura.
    """
    m     = t[t["virgen"] == 0]
    meses = None
    if cons is not None and not cons.empty:
        meses = cons.set_index("Numero")["meses_en_veredicto_actual"]
    filas = []
    for flag, desc in flags.items():
        if flag not in t.columns:
            continue
        con, sin = m[m[flag] == 1], m[m[flag] == 0]
        if len(con) < MIN_N_CATEGORIA:
            filas.append({
                "criterio": flag, "descripcion": desc,
                "numeros_en_base": int(t[flag].sum()),
                "pct_de_la_base": round(t[flag].mean() * 100, 2),
                "marcados": len(con),
                "pct_alcance_CON_flag": np.nan, "pct_alcance_SIN_flag": np.nan,
                "veces_peor": np.nan,
                f"purgables_({MESES_PARA_PURGAR}m_evidencia)": 0,
                "nota": f"muestra insuficiente (<{MIN_N_CATEGORIA} marcados)"
            })
            continue
        r_con = con["alcanzado"].mean() * 100
        r_sin = sin["alcanzado"].mean() * 100 if len(sin) else np.nan
        purg  = np.nan
        if meses is not None:
            afectados = t.loc[t[flag] == 1, "Numero"]
            purg = int((afectados.map(meses).fillna(0) >= MESES_PARA_PURGAR).sum())
        filas.append({
            "criterio": flag, "descripcion": desc,
            "numeros_en_base": int(t[flag].sum()),
            "pct_de_la_base": round(t[flag].mean() * 100, 2),
            "marcados": len(con),
            "pct_alcance_CON_flag": round(r_con, 2) if pd.notna(r_con) else np.nan,
            "pct_alcance_SIN_flag": round(r_sin, 2) if pd.notna(r_sin) else np.nan,
            "veces_peor": round(r_sin / r_con, 1) if (pd.notna(r_con) and r_con > 0) else np.nan,
            f"purgables_({MESES_PARA_PURGAR}m_evidencia)": purg,
            "nota": "",
        })
    g = pd.DataFrame(filas).sort_values("pct_alcance_CON_flag")
    p = os.path.join(folder, f"sustento_limpieza_{nombre}.csv")
    g.to_csv(p, index=False, encoding="utf-8-sig")
    return g, p


# =============================================================================
# 6b. RETROALIMENTACION DE HERRAMIENTAS ALTERNAS (HT)  —  v2
#     Lee los reportes que genera reporte_gestiones_hibrido.py y ajusta la
#     escalera de cada NUMERO con lo que el IVR (y el asesor) ya probaron.
# =============================================================================

HT_VENTANA_DIAS  = 90                   # dias de reportes HT que se leen hacia atras
HT_ENFRIAR_DIAS  = 60                   # dias que un numero invalido queda en espera (sin Rank)
HT_PATRON        = "*gestiones_*.xlsx"  # Cartera_C_Gestiones_... / Reportes_Gestiones_...
HT_CACHE_VERSION = 1
HT_COLS          = ["Numero", "Fecha_Gestion", "Canal", "Resultado_Interaccion", "Observacion"]
HT_SIN_HISTORIAL = (4, 5, 6)            # escalones que el IVR puede mover (sin contacto en la BD)
# "Errores" guarda reportes con errores: se excluye de todo análisis (Analista, 2026-10-03).
HT_EXCLUIR_CARPETAS = {"errores"}
# Invalidos al fondo y sin Rank por HT_ENFRIAR_DIAS. APAGADO a proposito: en el backtest
# (reglas al 31-08, resultados de setiembre) el siguiente numero de esos clientes contesto
# el IVR 1.4% contra 5.0% del numero invalido; mover el Rank 1 empeoraba. Esos clientes
# salen en clientes_sin_telefono_vivo_<CARTERA>.csv para buscarles numero nuevo.
HT_ESPERA_INVALIDOS = False


def _ht_dir():
    """Carpeta de reportes HT: Reportes_Automatizados junto a las carteras (o TEL_HT_DIR)."""
    d = (os.environ.get("TEL_HT_DIR") or "").strip()
    if d:
        return d
    root = getattr(cfgmod, "DATA_ROOT", None) if cfgmod else None
    return os.path.join(root, "Reportes_Automatizados") if root else None


def _txt_norm(serie):
    """minusculas, sin tildes y sin espacios extremos (se calcula sobre valores unicos)."""
    s = serie.astype("string").fillna("")
    mapa = {v: unicodedata.normalize("NFKD", v).encode("ascii", "ignore").decode().lower().strip()
            for v in s.unique()}
    return s.map(mapa)


def _numero_norm(serie):
    s = (serie.astype("string").fillna("").str.strip()
              .str.replace(r"\.0$", "", regex=True).str.replace(r"\D", "", regex=True))
    return s.where(~(s.str.len().eq(11) & s.str.startswith("51")), s.str.slice(2))


def _rango_archivo(nombre):
    """Rango de fechas del nombre: ..._Gestiones_DDMMAAAA_al_DDMMAAAA_... o ..._Gestiones_DDMMAAAA_..."""
    m = re.search(r"Gestiones_(\d{8})(?:_al_(\d{8}))?", nombre, flags=re.IGNORECASE)
    if not m:
        return None
    try:
        ini = datetime.strptime(m.group(1), "%d%m%Y")
        fin = datetime.strptime(m.group(2), "%d%m%Y") if m.group(2) else ini
    except ValueError:
        return None
    return pd.Timestamp(ini), pd.Timestamp(fin)


def _fechas_ht(serie, rango):
    """Fecha_Gestion viene como yy/mm/dd (y algun archivo como dd/mm/yy): se elige el
    formato cuyas fechas caen dentro del rango que dice el nombre del archivo."""
    s = serie.astype("string").fillna("").str.strip().str.slice(0, 19)
    cands = [pd.to_datetime(s, format=f, errors="coerce")
             for f in ("%y/%m/%d", "%d/%m/%y", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d/%m/%Y")]
    if rango:
        lo, hi = rango[0] - pd.Timedelta(days=1), rango[1] + pd.Timedelta(days=1)
    else:
        lo, hi = pd.Timestamp("2024-01-01"), pd.Timestamp(datetime.now()) + pd.Timedelta(days=1)
    mejor = max(cands, key=lambda c: int(c.between(lo, hi).sum()))
    return mejor.where(mejor.between(lo, hi)).dt.normalize()


def _clasificar_ht(df):
    """Evento por fila. Solo lo que informa si la LINEA funciona:
      IVR_INVALIDO    : IVR 'revisar numero' (sale como 'Numero No Valido')
      IVR_CONTESTO    : IVR 'llamada contestada' (sale como 'No Contesta' + 'IVR contestado...')
      ASESOR_CONTACTO : gestion de asesor con contacto directo o indirecto
      ASESOR_INVALIDO : gestion de asesor 'Numero No Valido'
    SMS, WhatsApp y los no contesta / buzon del predictivo no dicen si la linea sirve."""
    canal = _txt_norm(df["Canal"])
    obs   = _txt_norm(df["Observacion"])
    res   = _txt_norm(df["Resultado_Interaccion"])
    llamada = canal.str.contains("llamada", regex=False)
    return np.select(
        [~llamada,
         obs.str.startswith("revisar numero"),
         obs.str.startswith("ivr contestado") | obs.str.startswith("llamada contestada"),
         obs.str.startswith("buzon") | obs.isin(["no responde", "abandonada"]),
         res.str.startswith("contacto"),
         res.str.contains("no valido", regex=False)],
        ["", "IVR_INVALIDO", "IVR_CONTESTO", "", "ASESOR_CONTACTO", "ASESOR_INVALIDO"],
        default="")


def _leer_archivo_ht(path):
    """Devuelve (eventos, formato_ok). Prueba calamine (rapido) y si no, openpyxl."""
    df = None
    for motor in ("calamine", None):
        try:
            df = (pd.read_excel(path, dtype=str, engine=motor) if motor
                  else pd.read_excel(path, dtype=str))
            break
        except Exception:
            df = None
    vacio = pd.DataFrame({"Numero": pd.Series(dtype="string"),
                          "fecha": pd.Series(dtype="datetime64[ns]"),
                          "evento": pd.Series(dtype="string")})
    if df is None or not set(HT_COLS).issubset(df.columns):
        return vacio, False
    ev = _clasificar_ht(df)
    sel = ev != ""
    if not sel.any():
        return vacio, True
    d = df.loc[sel]
    out = pd.DataFrame({
        "Numero": _numero_norm(d["Numero"]).values,
        "fecha":  _fechas_ht(d["Fecha_Gestion"], _rango_archivo(os.path.basename(path))).values,
        "evento": ev[sel],
    })
    out = out[out["Numero"].str.match(r"^9\d{8}$", na=False) & out["fecha"].notna()]
    out["evento"] = out["evento"].astype("string")
    return out.drop_duplicates().reset_index(drop=True), True


def cargar_eventos_ht(fecha_corte):
    """Eventos HT de los ultimos HT_VENTANA_DIAS hasta fecha_corte, con cache por archivo
    (Reportes_Automatizados\\_cache_ht): la corrida diaria solo lee los reportes nuevos."""
    base = _ht_dir()
    if not base or not os.path.isdir(base):
        return None, f"no existe la carpeta de reportes HT ({base})"
    desde = fecha_corte - pd.Timedelta(days=HT_VENTANA_DIAS)
    archivos = []
    for root, dirs, files in os.walk(base, followlinks=True):
        dirs[:] = [x for x in dirs if not x.startswith("_")
                   and x.lower() not in HT_EXCLUIR_CARPETAS]
        for f in files:
            if f.startswith("~$") or not fnmatch.fnmatch(f.lower(), HT_PATRON):
                continue
            r = _rango_archivo(f)
            if r and (r[1] < desde or r[0] > fecha_corte):
                continue
            archivos.append(os.path.join(root, f))
    if not archivos:
        return None, f"no hay reportes HT entre {desde.date()} y {fecha_corte.date()} en {base}"

    cache_dir = (os.environ.get("TEL_HT_CACHE_DIR") or "").strip() or os.path.join(base, "_cache_ht")
    try:
        os.makedirs(cache_dir, exist_ok=True)
    except OSError:
        cache_dir = None
    partes, leidos, raros, vistos = [], 0, [], set()
    for p in sorted(archivos):
        st = os.stat(p)
        clave = hashlib.md5(f"{HT_CACHE_VERSION}|{os.path.basename(p).lower()}|{st.st_size}|{int(st.st_mtime)}"
                            .encode("utf-8")).hexdigest()[:16]
        if clave in vistos:                                       # mismo archivo copiado en dos carpetas
            continue
        vistos.add(clave)
        cp = os.path.join(cache_dir, f"ht_{clave}.pkl") if cache_dir else None
        d = None
        if cp and os.path.exists(cp):
            try:
                d, ok = pd.read_pickle(cp)
            except Exception:
                d = None
        if d is None:
            d, ok = _leer_archivo_ht(p)
            leidos += 1
            if cp:
                try:
                    pd.to_pickle((d, ok), cp)
                except Exception:
                    pass
        if not ok:
            raros.append(os.path.basename(p))
        if len(d):
            partes.append(d)
    if cache_dir:                                                 # cache de archivos que ya no estan
        for f in os.listdir(cache_dir):
            if f.startswith("ht_") and f.endswith(".pkl") and f[3:-4] not in vistos:
                try:
                    os.remove(os.path.join(cache_dir, f))
                except OSError:
                    pass
    info = f"{len(vistos)} reportes ({leidos} leidos, {len(vistos) - leidos} desde cache)"
    if raros:
        info += f"; {len(raros)} con otro formato (ignorados): {', '.join(raros[:3])}"
    if not partes:
        return None, info + "; sin eventos de llamada"
    ev = pd.concat(partes, ignore_index=True).drop_duplicates()
    ev = ev[(ev["fecha"] >= desde) & (ev["fecha"] <= fecha_corte)]
    return ev, info


def resumen_ht(ev):
    """Por numero: ultima fecha y dias distintos de cada evento."""
    g = ev.groupby(["Numero", "evento"], observed=True)["fecha"].agg(["max", "nunique"]).unstack("evento")
    r = pd.DataFrame(index=g.index)

    def col(k, e):
        return g[(k, e)] if (k, e) in g.columns else pd.Series(np.nan, index=g.index)
    r["ult_ivr_inv"]  = pd.to_datetime(col("max", "IVR_INVALIDO"))
    r["ult_ivr_vivo"] = pd.to_datetime(col("max", "IVR_CONTESTO"))
    r["n_ivr_inv"]    = col("nunique", "IVR_INVALIDO").fillna(0).astype(int)
    r["n_ivr_vivo"]   = col("nunique", "IVR_CONTESTO").fillna(0).astype(int)
    r["ult_inv"]  = pd.concat([r["ult_ivr_inv"], pd.to_datetime(col("max", "ASESOR_INVALIDO"))], axis=1).max(axis=1)
    r["ult_vida"] = pd.concat([r["ult_ivr_vivo"], pd.to_datetime(col("max", "ASESOR_CONTACTO"))], axis=1).max(axis=1)
    return r


def aplicar_ht(t, r, fecha_corte):
    """
    Ajusta la escalera con la evidencia HT (medido en Cartera_C, ago-set 2026):
      * el IVR contesto (o hubo contacto de asesor) y no hubo invalido despues
        -> los escalones 4-6 suben a "3. Linea viva". En el backtest, donde ese
        numero paso a Rank 1, contesto el IVR 53.6% en setiembre contra 28.0% del
        Rank 1 anterior (N clientes).
      * invalido (IVR "revisar numero" o asesor "Numero No Valido") sin respuesta
        despues -> se anota en Estado_HT y el numero NO se mueve (ver
        HT_ESPERA_INVALIDOS). Con el interruptor encendido, los invalidos sin
        historial de contacto (escalones 4-6) pasan a 7: al fondo y sin Rank.
    Modifica t en el lugar (sin copiar: en Cartera_C son millones de filas).
    """
    num = t["Numero"].astype(str)
    ult_inv  = pd.to_datetime(num.map(r["ult_inv"]))
    ult_vida = pd.to_datetime(num.map(r["ult_vida"]))
    ult_vivo = pd.to_datetime(num.map(r["ult_ivr_vivo"]))
    n_inv    = num.map(r["n_ivr_inv"]).fillna(0).astype(int)
    hay_inv  = ult_inv.notna() & (ult_vida.isna() | (ult_inv > ult_vida))
    vigente  = hay_inv & ((fecha_corte - ult_inv).dt.days <= HT_ENFRIAR_DIAS)
    sin_hist = t["tier_bd"].isin(HT_SIN_HISTORIAL)
    espera   = (vigente & sin_hist) if HT_ESPERA_INVALIDOS else pd.Series(False, index=t.index)
    vida     = ult_vida.notna() & (ult_inv.isna() | (ult_vida >= ult_inv))
    a_viva   = vida & ult_vivo.notna() & sin_hist
    t.loc[espera.values, "tier"] = 7
    t.loc[a_viva.values, "tier"] = 3
    t["tier_desc"] = t["tier"].map(TIERS)

    def dm(s):
        return s.dt.strftime("%d-%m").fillna("")
    veces = np.where(n_inv > 1, " (" + n_inv.astype(str) + " dias)", "")
    hasta = ult_inv + pd.Timedelta(days=HT_ENFRIAR_DIAS)
    t["Estado_HT"] = np.select(
        [espera.values, (hay_inv & sin_hist).values, hay_inv.values, (vida & ult_vivo.notna()).values],
        [("IVR invalido " + dm(ult_inv) + veces + "; en espera hasta " + dm(hasta)).values,
         ("IVR invalido " + dm(ult_inv) + veces).values,
         ("IVR invalido " + dm(ult_inv) + veces + "; tuvo contacto antes").values,
         ("IVR contesto " + dm(ult_vivo)).values],
        default="")
    t["_inv"] = hay_inv.values
    t["_ult_inv"] = ult_inv.values
    return t, {"con_ht": int(num.isin(r.index).sum()),
               "inv_sin_hist": int((hay_inv & sin_hist).sum()), "inv_con_hist": int((hay_inv & ~sin_hist).sum()),
               "espera": int(espera.sum()), "a_viva": int(a_viva.sum()),
               "vivo_con_hist": int((vida & ult_vivo.notna() & ~sin_hist).sum())}


# =============================================================================
# RESOLUCION DE ENTRADA
# =============================================================================

def resolver(arg):
    """
    Devuelve (nombre, carpeta_actual, base_dir).
    base_dir es donde se guarda el historico (directorio padre de la carpeta campaña).
    Si no se pasa argumento, pregunta interactivamente (igual que el motor).
    """
    if arg and os.path.isdir(arg):
        m   = re.search(r"\((\d+)-(.+?)\)", os.path.basename(arg.rstrip("\\/")))
        nom = re.sub(r"[^A-Za-z0-9_-]+", "-", m.group(2) if m else "CARTERA").strip("-")
        return nom, arg, os.path.dirname(arg.rstrip("\\/"))
    # Sin argumento -> preguntar al usuario
    if not arg:
        if cfgmod is None:
            print("[Error] No se encontro cartera_config.py. Pasa la ruta directa como argumento.")
            return None, None, None
        disp = list(getattr(cfgmod, "CARTERAS", {}).keys())
        if not disp:
            print("[Error] No hay carteras definidas en cartera_config.py.")
            return None, None, None
        print("Carteras disponibles:", ", ".join(disp))
        sel = input("¿Que cartera proceso? (ENTER para cancelar): ").strip().upper()
        if not sel:
            print("Cancelado.")
            return None, None, None
        arg = sel

    nombre = arg.strip().upper()
    if cfgmod is None or nombre not in getattr(cfgmod, "CARTERAS", {}):
        print(f"[Error] '{arg}' no resuelve. Pasa el nombre (CARTERA_B / CARTERA_C / CARTERA_H)\n"
              f"  o la ruta de la carpeta 'Estrategia DD-MM (...)'.")
        return None, None, None
    base = cfgmod.CARTERAS[nombre]["dir"]
    coh  = descubrir_cohortes(base)
    if not coh:
        print("[Error] No hay carpetas 'Estrategia DD-MM' con telefono_manejo ni telefono_manejo_scoring_tel.")
        return nombre, None, None
    return nombre, coh[-1][1], base


# =============================================================================
# MAIN
# =============================================================================


def _verificar_y_limpiar_intermedios(folder):
    """
    FASE 1 - ANALISIS-020:
    Al terminar el scoring diario, verifica que telefono_manejo_scoring_tel.csv
    se haya escrito completo y con el mismo numero de filas que telefono_manejo.csv.
    Solo si ambas condiciones se cumplen estrictamente, elimina los archivos intermedios
    (telefono_manejo.csv y telefono_manejo_scoring.csv) para que al final del dia solo
    quede el archivo final telefono_manejo_scoring_tel.csv.
    """
    p_final = os.path.join(folder, "telefono_manejo_scoring_tel.csv")
    p_orig = os.path.join(folder, "telefono_manejo.csv")
    p_sc = os.path.join(folder, "telefono_manejo_scoring.csv")

    if not os.path.exists(p_final):
        print(f"  [Aviso] Limpieza omitida: no existe {p_final}")
        return

    if os.path.getsize(p_final) == 0:
        print(f"  [Aviso] Limpieza omitida: {p_final} esta vacio (0 bytes)")
        return

    def _contar_lineas(ruta):
        with open(ruta, "rb") as f:
            return sum(chunk.count(b"\n") for chunk in iter(lambda: f.read(1024 * 1024), b""))

    lineas_final = _contar_lineas(p_final)
    if lineas_final <= 1:
        print(f"  [Aviso] Limpieza omitida: {p_final} no contiene datos suficientes ({lineas_final} lineas)")
        return

    if os.path.exists(p_orig):
        lineas_orig = _contar_lineas(p_orig)
        if lineas_orig != lineas_final:
            print(f"  [Alerta] Limpieza abortada: filas no coinciden "
                  f"(original: {lineas_orig:,} vs final: {lineas_final:,}). Se conservan intermedios.")
            return

        try:
            os.remove(p_orig)
            print(f"  [Limpieza] Eliminado intermedio: telefono_manejo.csv ({lineas_orig:,} filas validadas)")
        except Exception as e:
            print(f"  [Error] No se pudo eliminar {p_orig}: {e}")

    if os.path.exists(p_sc):
        try:
            os.remove(p_sc)
            print(f"  [Limpieza] Eliminado intermedio: telefono_manejo_scoring.csv")
        except Exception as e:
            print(f"  [Error] No se pudo eliminar {p_sc}: {e}")

    print(f"  [OK] Pipeline finalizado: archivo unico conservado -> telefono_manejo_scoring_tel.csv ({lineas_final:,} filas)")


def procesar_cartera(arg_str, a):


    nombre, folder, base_dir = resolver(arg_str)
    if folder is None:
        return

    # Solo nombres exactos, sin glob: "telefono_manejo_scoring*" encontraria
    # telefono_manejo_scoring_tel.csv, que nunca es entrada del 03 (ANALISIS-020 H5).
    f_in = None
    for _nom in ("telefono_manejo_scoring.csv", "telefono_manejo.csv"):
        if os.path.isfile(os.path.join(folder, _nom)):
            f_in = os.path.join(folder, _nom)
            break
    if f_in is None:
        print(f"[Error] No hay telefono_manejo_scoring.csv ni telefono_manejo.csv en '{folder}'. "
              f"Corre el motor primero (00_motor_priorizacion.py).")
        return False

    print("=" * 78)
    print(f"ALCANZABILIDAD DE TELEFONOS — {nombre}")
    print("=" * 78)
    print(f"Carpeta : {folder}\nBase    : {os.path.basename(f_in)}")

    df = _leer(f_in, cols=set(COLS_TEL) | set(COLS_CLI))
    t  = nivel_telefono(df)
    if t.empty:
        print("[Error] No quedaron telefonos validos (formato 9XXXXXXXX).")
        return

    # Leer attrs INMEDIATAMENTE despues de nivel_telefono (antes de cualquier op)
    descartados   = t.attrs["descartados"]
    orden_estable = t.attrs["orden_estable"]

    # snapshot en formato YYYY-MM (ordenable cronologicamente)
    mfec = PATRON_FECHA.search(os.path.basename(folder.rstrip("\\/")))
    if mfec:
        anio     = datetime.fromtimestamp(os.path.getmtime(folder)).year
        snapshot = f"{anio}-{mfec.group(1).split('-')[1]}"
    else:
        snapshot = datetime.now().strftime("%Y-%m")
    try:
        fecha_corte = (pd.Timestamp(datetime.strptime(f"{mfec.group(1)}-{anio}", "%d-%m-%Y"))
                       if mfec else pd.Timestamp(datetime.now().date()))
    except ValueError:
        fecha_corte = pd.Timestamp(datetime.now().date())
    etiqueta = (str(df["Mes"].dropna().iloc[0])
                if "Mes" in df.columns and df["Mes"].notna().any() else snapshot)

    n_clientes = t["Doc_Cartera"].nunique()
    print(f"\nTelefonos unicos : {len(t):,}   (descartados por formato: {descartados:,})")
    print(f"Clientes         : {n_clientes:,} | promedio "
          f"{len(t)/max(n_clientes,1):.1f} tel/cliente | max {int(t['tel_por_cliente'].max())}")
    print(f"Snapshot         : {snapshot}  ({etiqueta})")

    if not orden_estable:
        print("\n[Aviso] Sin idTelefono: el orden de carga no es reproducible entre corridas.")
        print("        Agrega telefono.idTelefono al SELECT de telefonos1.py (ya esta en el codigo).")

    # --- Escalera de alcanzabilidad ---
    print("\n=== ESCALERA DE ALCANZABILIDAD ===")
    esc = t.groupby("tier_desc").agg(n=("Numero", "size"))
    esc["%"] = (esc["n"] / len(t) * 100).round(2)
    print(esc.to_string())

    # --- Test 1: Contaminacion ---
    print(f"\n=== TEST 1: CONTAMINACION (base virgen = {t['virgen'].mean():.1%}; "
          f"contaminada si su virginidad cae por debajo del {RATIO_CONTAMINADA:.0%} de esa base) ===")
    reporte, usables, descartadas_feat = filtrar_features(t)
    for col, rep in reporte.items():
        print(f"\n-- {col} --  ({len(rep)} categorias | "
              f"peso contaminado entre marcados: {rep.attrs['peso_contaminado']:.1%})")
        if len(rep) <= 12:
            print(rep.assign(pct_virgen=(rep["pct_virgen"] * 100).round(1))
                     .drop(columns=["veredicto"]).to_string())
        else:
            cont = rep[rep["contaminada"]]
            print(f"   contaminadas: {len(cont)} de {len(rep)}"
                  + (f" -> {list(cont.index[:6])}" if len(cont) else " (ninguna)"))
    if descartadas_feat:
        print("\n[FEATURES DESCARTADAS COMPLETAS]")
        for col, razon in descartadas_feat:
            print(f"  {col}: {razon}")
    print(f"-> entran al modelo: {sorted(usables)}")

    # --- Test 2: Tasa condicionada ---
    print("\n=== TEST 2: TASA CONDICIONADA A EXPOSICION (solo marcados) ===")
    for col in ["cc", "tc_grupo"]:
        r = tasa_condicionada(t, col)
        print(f"\n-- {col} --")
        print(r.assign(pct_alcanzado=(r["pct_alcanzado"] * 100).round(2)).to_string())

    # --- Modelo de p_alcance ---
    res    = p_alcance(t, usables)
    p, metodo, base_alc = res[0], res[1], res[2]
    print(f"\n=== p_alcance: {metodo} | tasa base entre marcados: {base_alc:.2%} ===")
    if len(res) > 3 and res[3] is not None:
        print("Features mas importantes:")
        print(res[3].round(4).to_string())

    # --- v2: retroalimentacion de herramientas alternas (IVR / asesor) ---
    t["tier_bd"]   = t["tier"]
    t["Estado_HT"] = ""
    ht_ok = False
    if a.sin_ht:
        print("\n=== HERRAMIENTAS ALTERNAS: desactivado (--sin-ht) ===")
    else:
        print(f"\n=== HERRAMIENTAS ALTERNAS (IVR): ultimos {HT_VENTANA_DIAS} dias hasta {fecha_corte.date()} ===")
        ev, info = cargar_eventos_ht(fecha_corte)
        print(f"  {info}")
        if ev is not None and len(ev):
            t, st = aplicar_ht(t, resumen_ht(ev), fecha_corte)
            ht_ok = True
            print(f"  numeros de esta cartera con resultado IVR/asesor : {st['con_ht']:,}")
            print(f"  -> contestaron el IVR y suben a '3. Linea viva'  : {st['a_viva']:,}")
            print(f"  -> invalidos sin historial de contacto           : {st['inv_sin_hist']:,}"
                  + (f"  (en espera {HT_ENFRIAR_DIAS} dias, sin Rank: {st['espera']:,})" if HT_ESPERA_INVALIDOS
                     else "  (se anotan en Estado_HT, no se mueven)"))
            print(f"  -> invalidos con historial de contacto           : {st['inv_con_hist']:,}  (se mantienen)")

    # --- Score ---
    t = calcular_score(t, p)

    # --- Origen pobre aprendido por cartera ---
    malas, base_marc = aprender_origen_pobre(t)
    flags = dict(FLAGS_BASE)
    if malas:
        desc = "; ".join(f"{c} en {v}" for c, v in malas.items())
        flags["flag_origen_pobre"] = f"categorias de mal rendimiento APRENDIDAS: {desc}"
    print("\n=== ORIGEN POBRE: aprendido de esta cartera, no asumido ===")
    if malas:
        print(f"  tasa base entre marcados: {base_marc:.2%} | umbral "
              f"({RATIO_ORIGEN_POBRE:.0%}): {base_marc*RATIO_ORIGEN_POBRE:.2%}")
        for c, v in malas.items():
            print(f"  {c}: {v}")
    else:
        print(f"  Ninguna categoria con >={MIN_N_CATEGORIA} marcados rinde por debajo del "
              f"{RATIO_ORIGEN_POBRE:.0%} de la base ({base_marc:.2%}).")
        print("  -> en esta cartera NO hay bloque de mal origen identificable.")

    # --- Ejes, motivo, ranking ---
    t = ejes(t, malas)
    if "flag_origen_pobre" not in t.columns:
        t["flag_origen_pobre"] = 0
    t["motivo_telefono"] = motivo(t)
    t = rankear(t)
    if ht_ok and t["tier"].ne(t["tier_bd"]).any():
        tb = (t[["Doc_Cartera", "Numero", "tier_bd", "cc", "tc_grupo",
                 "n_dni_mismo_numero", "orden_en_cliente", "p_alcance"]]
              .rename(columns={"tier_bd": "tier"}))
        tb = rankear(calcular_score(tb, tb["p_alcance"].values))
        r1_bd = tb.loc[tb["rank_telefono"].eq(1), ["Doc_Cartera", "Numero"]]
        r1_ht = t.loc[t["rank_telefono"].eq(1), ["Doc_Cartera", "Numero"]]
        cmp = r1_bd.merge(r1_ht, on="Doc_Cartera", how="left", suffixes=("_bd", "_ht"))
        sin_r1 = int(cmp["Numero_ht"].isna().sum())
        cambia = int((cmp["Numero_bd"] != cmp["Numero_ht"]).sum())
        print(f"  Rank 1 distinto al de la v1 en {cambia:,} clientes"
              + (f" ({sin_r1:,} sin ningun celular fuera de espera)" if HT_ESPERA_INVALIDOS else ""))
        del tb, r1_bd, r1_ht, cmp

    # --- Control de penalizaciones ---
    pen = penalizacion_medida(t, flags)
    print("\n=== CONTROL: penalizacion que la data justifica por flag ===")
    for k, v in pen.items():
        nota = ("(no corresponde penalizar)" if pd.notna(v) and v <= 0.05 else "")
        print(f"  {k:25s}  {str(v) if pd.notna(v) else 'muestra insuficiente':>22}  {nota}")

    # --- Veredicto por numero ---
    print("\n=== VEREDICTO POR NUMERO (etiqueta descriptiva) ===")
    v = t.groupby("veredicto_numero").agg(n=("Numero", "size"))
    v["%"] = (v["n"] / len(t) * 100).round(2)
    print(v.sort_values("n", ascending=False).to_string())

    # --- Diagnostico de empates ---
    piv = (t.loc[t["rank_telefono"].notna() & (t["rank_telefono"] <= 2)]
            .assign(r=lambda d: d["rank_telefono"].astype(int))
            .pivot_table(index="Doc_Cartera", columns="r",
                         values="score_telefono", aggfunc="first"))
    if 1 in piv.columns and 2 in piv.columns:
        tot = int(piv[2].notna().sum())
        emp = int((piv[1] == piv[2]).sum())
        print(f"\nEmpate visible rank 1 vs 2 : {emp:,} de {tot:,} clientes ({emp/max(tot,1):.1%})")
        print(f"  -> desempatados por cascada: "
              + " > ".join(c for c, _ in DESEMPATE[1:]))

    # =========================================================================
    # SALIDA UNICA: base original + Score_Numero + Clasificacion_Numero
    # =========================================================================
    # Re-leer la base original completa para no perder ninguna columna (para el dashboard)
    df_original = pd.read_csv(f_in, dtype=str)
    if "Doc_Cartera" not in df_original.columns and "Documento" in df_original.columns:
        df_original = df_original.rename(columns={"Documento": "Doc_Cartera"})
    df_original["Doc_Cartera"] = df_original["Doc_Cartera"].astype("string").str.strip()

    cols_merge = ["Doc_Cartera", "Numero", "score_telefono", "rank_telefono", "Estado_HT"]
    

    out = df_original.merge(
        t[cols_merge],
        on=["Doc_Cartera", "Numero"],
        how="left"
    ).rename(columns={
        "score_telefono": "Score_Numero",
        "rank_telefono":  "Rank",
    })

    out["Rank"] = pd.to_numeric(out["Rank"], errors="coerce").round().astype("Int64")
    out["Estado_HT"] = out["Estado_HT"].fillna("")

    p1 = os.path.join(folder, "telefono_manejo_scoring_tel.csv")
    # Mover NUEVO al final si existe
    if "NUEVO" in out.columns:
        cols = [c for c in out.columns if c != "NUEVO"] + ["NUEVO"]
        out = out[cols]
    
    out.to_csv(p1, index=False, encoding="utf-8-sig")

    print(f"\n{'='*70}")
    print(f"[OK] {p1}")
    print(f"     Columnas agregadas al archivo original:")
    print(f"       Score_Numero -> puntaje 0-100 (mayor = mejor telefono)")
    print(f"       Rank         -> 1 = mejor, 2 = segundo, etc. (vacio = no marcar: en espera o no es celular)")
    print(f"       Estado_HT    -> lo que dijo el IVR del numero (vacio = sin resultado en {HT_VENTANA_DIAS} dias)")

    # v2: clientes sin ningun numero con señal de vida y con el Rank 1 invalido por IVR
    #     (o sin Rank 1 si HT_ESPERA_INVALIDOS esta encendido): hay que buscarles numero.
    if ht_ok:
        g = (t.assign(_r1inv=t["rank_telefono"].eq(1) & t["_inv"],
                      _vida=t["tier"].isin([1, 2, 3]),
                      _r1=t["rank_telefono"].eq(1),
                      _i=t["_inv"].astype(int))
              .groupby("Doc_Cartera")
              .agg(celulares=("Numero", "size"), invalidos_ivr=("_i", "sum"),
                   r1_invalido=("_r1inv", "max"), con_vida=("_vida", "max"), con_r1=("_r1", "max")))
        sv = g[(g["r1_invalido"] | ~g["con_r1"]) & ~g["con_vida"] & g["invalidos_ivr"].gt(0)]
        sv = sv[["celulares", "invalidos_ivr"]].reset_index()
        if len(sv):
            idc = "Doc_Cartera" if "Doc_Cartera" in df.columns else "Documento"
            extra = [c for c in ("Cuadrante_Cobranza", "TotalDeuda") if c in df.columns]
            cli = (df[[idc] + extra].rename(columns={idc: "Doc_Cartera"})
                     .assign(Doc_Cartera=lambda d: d["Doc_Cartera"].astype("string").str.strip())
                     .drop_duplicates("Doc_Cartera"))
            sv = sv.merge(cli, on="Doc_Cartera", how="left")
            ult = t.loc[t["_inv"]].groupby("Doc_Cartera")["_ult_inv"].max()
            sv["ultimo_invalido"] = sv["Doc_Cartera"].map(ult).dt.strftime("%Y-%m-%d")
            claves, asc = [], []                                  # P1 primero, mayor deuda primero
            if "Cuadrante_Cobranza" in sv.columns:
                claves.append("Cuadrante_Cobranza"); asc.append(True)
            if "TotalDeuda" in sv.columns:
                sv["_deuda"] = pd.to_numeric(sv["TotalDeuda"], errors="coerce")
                claves.append("_deuda"); asc.append(False)
            if claves:
                sv = sv.sort_values(claves, ascending=asc)
            sv = sv.drop(columns=["_deuda"], errors="ignore")
            p_sv = os.path.join(folder, f"clientes_sin_telefono_vivo_{nombre}.csv")
            sv.to_csv(p_sv, index=False, encoding="utf-8-sig")
            print(f"\n[OK] {p_sv}")
            print(f"     -> {len(sv):,} clientes con el Rank 1 invalido por IVR y ningun numero con señal de vida")
            if "Cuadrante_Cobranza" in sv.columns:
                # TAREA-083: el cuadrante viene como "P1" (o "Prioridad 1: ..." en fotos de antes)
                q = ("P" + sv["Cuadrante_Cobranza"].astype(str).str.extract(r"(?i)^\s*(?:Prioridad\s*|P)(\d)", expand=False)).value_counts().sort_index()
                print("        " + " | ".join(f"{k}: {v:,}" for k, v in q.items()))

    # Historico de snapshots
    cons = pd.DataFrame()
    if not a.sin_historico and base_dir:
        ph, nsnap, cons = actualizar_historico(t, base_dir, nombre, snapshot)
        print(f"\nHistorico: {nsnap} snapshot(s) acumulado(s) -> {ph}")
        if nsnap == 1:
            print("  Con 1 solo mes la persistencia aun no prueba nada.\n"
                  "  A partir del 3er mes puedes sustentar la purga de numeros muertos.")

    # Salida 3: sustento para limpieza de BD
    g, p3 = sustento_limpieza(t, cons, folder, nombre, flags)
    print("\n=== SUSTENTO PARA LIMPIEZA (cada criterio vs su complemento, solo marcados) ===")
    print(g.to_string(index=False))
    if cons.empty or (not cons.empty and cons["meses_observado"].max() < MESES_PARA_PURGAR):
        print(f"\n  Con menos de {MESES_PARA_PURGAR} snapshots ningun numero es purgable todavia.")

    if p3:
        print(f"\n[OK] {p3}")
        print(f"     -> Sustento de limpieza de BD (comparacion condicionada a exposicion)")


    print(f"\nListo. rank_telefono = 1 es el MEJOR telefono de cada cliente.")
    print(f"Puedes llamar al rank 1, o a los ranks 1-2, o 1-3 segun tu capacidad del dia.")

    # FASE 1 - ANALISIS-020: Limpieza segura de intermedios tras completar y verificar el scoring final
    _verificar_y_limpiar_intermedios(folder)


def main():
    ap = argparse.ArgumentParser(
        description="Scoring de alcanzabilidad de telefonos (complemento del motor)"
    )
    ap.add_argument("cartera", nargs="?", default=None,
                    help="Nombre de cartera (CARTERA_B / CARTERA_C / CARTERA_H) o ruta de carpeta")
    ap.add_argument("--full", action="store_true",
                    help="Sin efecto (se acepta por compatibilidad)")
    ap.add_argument("--sin-ht", action="store_true",
                    help="No usa los reportes de herramientas alternas (comportamiento v1)")
    ap.add_argument("--sin-historico", action="store_true",
                    help="Omite la actualizacion del historico de snapshots")
    a = ap.parse_args()
    targets = []
    if a.cartera:
        targets = [a.cartera]
    elif cfgmod and CARTERAS_GLOBALES.strip():
        for c_id in CARTERAS_GLOBALES.split(","):
            c_id = c_id.strip()
            if not c_id: continue
            found = False
            for n, cfg in getattr(cfgmod, "CARTERAS", {}).items():
                if cfg.get("id_cartera") == c_id:
                    targets.append(n)
                    found = True
                    break
            if not found:
                print(f"[Error] No se encontro cartera con ID '{c_id}'")
    
    if not targets:
        targets = [None]
        
    fallidas = 0
    for i, t in enumerate(targets):
        if i > 0: print("\n" + "="*80 + "\n")
        if procesar_cartera(t, a) is False:
            fallidas += 1
    if fallidas:
        sys.exit(1)   # run_pipeline lo reporta como fallo (H5)


if __name__ == "__main__":
    main()
