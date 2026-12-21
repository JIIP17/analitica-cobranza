# =============================================================================
# 00_motor_priorizacion.py  —  MOTOR DE PRIORIZACION v2.2
# -----------------------------------------------------------------------------
# Reemplaza a la v1 desde el 03-10-2026 (respaldo en
# _to_delete/00_motor_priorizacion.py.bak_20261003). Misma entrada y misma salida
# que la v1: telefono_manejo_scoring.csv con p_pago, p_contacto, valor_esperado y
# Cuadrante_Cobranza (mismos textos que lee el dashboard), mas p_negociacion,
# valor_negociacion, En_Seguimiento y Cuadrante_Motivo.
# Corre cada cartera por separado (CARTERA_B = 50, CARTERA_C = 19), con sus modelos.
# Validacion: informes "Motor CARTERA_B Mes a Mes" y "Motor Cartera_C Mes a Mes"
# (copias en CARTERA_B/_Analisis_Motor_Mayo_Setiembre y CARTERA_C/_Analisis_Motor_Junio_Setiembre).
#
# QUE CAMBIA RESPECTO A LA v1 (y por que; ver el informe de mayo-setiembre):
#  1) Entrena con la FOTO DE INICIO de cada mes, no con la del ultimo dia.
#     En agosto Tipo_InicioGestion cambio a mitad de mes en N cuentas
#     (Ilocalizado -> Seguimiento / Prob. Pago / Convenio) despues de gestionarlas:
#     la foto de cierre mete el resultado de la gestion en las variables.
#  2) Etiquetas del MES COMPLETO: une los Pagos de todas las carpetas del mes
#     (la ultima carpeta puede cortar antes de fin de mes).
#  3) Faltantes como NaN (XGBoost los maneja). La v1 hacia fillna(0): una Edad
#     faltante valia "0 años". El 08-09 llego la edad de N cuentas y el p_pago
#     cambio en 589 (496 cambiaron de cuadrante) sin que nada real cambiara.
#  4) Historia del cliente (mes anterior): pago, negociacion, alarma, mejor
#     codigo, gestiones, meses en cartera y meses con pago. Mas la alcanzabilidad
#     historica de sus telefonos (MejorEstadoContacto por telefono).
#  5) Sin scale_pos_weight: probabilidades calibradas. En la v1 el p_pago salia
#     2 a 4 veces mas alto que la tasa real (setiembre: 81 esperados, 24 reales).
#  6) p_contacto se entrena SOLO con cuentas gestionadas (condicionado a la
#     exposicion, igual que 03_scoring_telefonos). La v1 aprendia "a quien
#     llamamos": entre las cuentas llamadas su AUC fue 0.48-0.53 en setiembre.
#  7) Nuevo p_negociacion (codigos 1111-1115, 1117, 1119): pasa 3 veces mas que
#     el pago, es la antesala de la alarma y del pago, y ordena los cuadrantes.
#  8) valor_esperado = p_pago x monto_campania (la v1 usaba TotalDeuda).
#  9) Seguimiento: la cuenta con negociacion activa o alarma pendiente se marca
#     En_Seguimiento=1 y va a P1. La alarma nace de la gestion; el modelo se
#     usa para ordenar el resto (cuentas frias) y generar nuevas negociaciones.
# 10) Reporte honesto: mide el ultimo MES CERRADO fuera de tiempo, con numero
#     de eventos, intervalo de confianza y comparacion contra la regla simple
#     por Tipo_InicioGestion. Guarda el modelo y su version.
# 11) Se retira el uplift: en CARTERA_B nunca se activo (no hay pagos sin gestion en
#     el control) y P4 siempre salio de la regla de contactabilidad.
#
# 12) Carteras grandes (Cartera_C: millones de filas por dia): lee por
#     lotes solo las columnas necesarias (con pyarrow si esta instalado) y guarda
#     cada foto ya procesada en <carpeta de la cartera>/_cache_motor. Las fotos de
#     dias pasados no cambian: la corrida diaria solo lee la carpeta nueva. El
#     cache se limpia solo (borra las fotos que la corrida ya no usa).
# 13) Entrenamiento con submuestreo de negativos (con peso) por encima de 300 mil
#     filas: mismas probabilidades calibradas, varias veces mas rapido.
# 14) telefono_manejo_scoring.csv se escribe por lotes: no carga el archivo
#     completo en memoria.
# 15) Cuadrantes por valor de negociacion (p_negociacion x monto): P1 = 20% de
#     mayor valor, P2 = 20-40%, P3 = 40-70%, P4 = 30% de menor valor (mas la capa
#     de seguimiento a P1). La v2.0 cruzaba el valor con p_contacto, pero ese
#     p_contacto (condicionado a gestion) no sirve para cuentas nunca gestionadas:
#     en Cartera_C (98% sin gestion en el mes) dejaba 20-29% de las
#     negociaciones nuevas en P4. Con el corte por valor, P1 junta 72-83% de las
#     negociaciones nuevas de Cartera_C y lo mismo o mas que antes en CARTERA_B.
# 16) Tope de cuentas en P1 por cartera (P1_MAX_CUENTAS). Cartera_C: 20,000, la
#     capacidad de la estrategia semanal del predictivo (el 20% eran decenas de miles). En el
#     backtest jul-set las 20 mil de mayor valor juntan 66% de las negociaciones
#     nuevas y 59% de los pagos del mes (las 10 mil, 55% y 51%). El resto del 20%
#     superior pasa a P2. CARTERA_B sigue con el 20%.
# 17) v2.2 - Montos corregidos en las fotos (TAREA-041). Hasta el 07-10-2026
#     telefonos1.py repetia cada obligacion de Cartera_C tantas veces como filas
#     tiene en obligacioncartera (x2, x3 o x4, desde fines de junio) y, hasta el
#     16-09, pasaba los dolares a soles con 3.4: el modelo aprendia con montos
#     inflados y mezclados. Si la carpeta de la cartera trae correccion_montos.csv
#     (nrooperacion, k y montos de la BD), cada foto queda como la da hoy
#     telefonos1.py con MAX: una sola vez y en moneda de origen. Se decide por lote
#     si la foto venia inflada; las fotos ya corregidas no cambian. Sin ese archivo
#     (CARTERA_B) no se toca nada. Prueba del 07-10 (validacion setiembre, fuera de
#     tiempo): AUC pago 0.812 -> 0.888, negociacion 0.879 -> 0.893.
#
# Pruebas sin tocar las carpetas del dia:
#   MOTOR_OUT_DIR=<carpeta>   escribe todas las salidas ahi
#   MOTOR_HASTA=2026-09-03    simula correr ese dia (ignora carpetas posteriores)
#   MOTOR_CACHE_DIR=<carpeta> usa otra carpeta para el cache de fotos
#   MOTOR_SIN_TELEFONOS=1     no escribe telefono_manejo_scoring.csv
# =============================================================================
CARTERAS_GLOBALES = "19,50"
# OJO run_pipeline: master_strategy.py, 00_motor_priorizacion.py y 03_scoring_telefonos.py tienen cada uno su CARTERAS_GLOBALES; si los dejas distintos, el motor/03 se detienen con error claro (ANALISIS-020 H5).

import os
import re
import sys
import csv
import gc
import json
import hashlib
from datetime import datetime

import numpy as np
import pandas as pd
import xgboost as xgb
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import cartera_config as cfgmod
try:                                    # opcional: lectura de CSV mucho mas rapida
    import pyarrow as pa
    import pyarrow.csv as pacsv
except Exception:
    pa = None

VERSION = "v2.2"
PATRON_FECHA = re.compile(r"Estrategia (\d{2}-\d{2})")
OUT_DIR = (os.environ.get("MOTOR_OUT_DIR") or "").strip() or None
HASTA = pd.Timestamp(os.environ["MOTOR_HASTA"]) if os.environ.get("MOTOR_HASTA") else None
# TAREA-070: la corrida nocturna pasa EMPRESA_FECHA_NOCHE; la foto del dia es la de esa noche aunque ya exista una carpeta
# posterior (p. ej. corrida de dia de hoy). A diferencia de MOTOR_HASTA, el cache se sigue limpiando.
NOCHE = pd.Timestamp(os.environ["EMPRESA_FECHA_NOCHE"]) if (os.environ.get("EMPRESA_FECHA_NOCHE") or "").strip() else None

NEGOCIACION = {1111, 1112, 1113, 1114, 1115, 1117, 1119}
ORD_CODIGO = {1111: 9, 1112: 9, 1113: 8, 1115: 8, 1114: 7, 1119: 7, 1117: 6, 1118: 5,
              1122: 4, 1123: 4, 1124: 4, 1125: 3, 1126: 3, 1127: 3, 1128: 3,
              1131: 2, 1132: 1, 1133: 1, 1134: 1}
EST_ORD = {"Contacto Directo": 5, "Contacto Indirecto": 4, "Por Determinar": 3,
           "Sin Contacto": 2, "Sin Gestión": 1}
SEGUIMIENTO_A_P1 = True        # cuentas en negociacion o con alarma pendiente -> P1
UMBRAL_INICIO_MES = 0.85       # la foto de inicio debe tener >= 85% de los clientes del cierre
MIN_POSITIVOS = 5              # por debajo, el sub-modelo usa una tasa constante
MIN_EVENTOS_REPORTE = 10       # por debajo, el AUC se marca como no confiable
XGB_PARAMS = dict(n_estimators=300, max_depth=3, learning_rate=0.05, subsample=0.8,
                  colsample_bytree=0.8, min_child_weight=3, reg_lambda=5.0,
                  random_state=42, n_jobs=-1, eval_metric="logloss")
LOTE_FILAS = 300_000                   # lectura por lotes: memoria acotada en carteras grandes
MAX_FILAS_ENTRENAMIENTO = 300_000      # por encima: submuestreo de negativos con peso
CACHE_DIR = (os.environ.get("MOTOR_CACHE_DIR") or "").strip() or None
CACHE_VERSION = "foto-v2.2"            # cambiarla invalida el cache si cambia leer_foto (v2.2: montos corregidos)
SIN_TELEFONOS = (os.environ.get("MOTOR_SIN_TELEFONOS") or "").strip() == "1"
NA_TEXTOS = ["", "#N/A", "#N/A N/A", "#NA", "-1.#IND", "-1.#QNAN", "-NaN", "-nan", "1.#IND", "1.#QNAN",
             "<NA>", "N/A", "NA", "NULL", "NaN", "None", "n/a", "nan", "null"]   # mismos faltantes que pandas

_COLS = {"idObligacion", "Doc_Cartera", "Documento", "TotalCapital", "TotalDeuda", "Sueldo",
         "monto_campania", "NroGestiones", "Edad", "fecha_vencimiento", "FechaCompra",
         "MejorCodigo", "IdSegmento", "producto", "Tipo_InicioGestion", "plan_regulador",
         "PLAZO", "ORIGEN", "cosecha", "Cartera", "idCartera", "anio_castigo",
         "Numero", "MejorEstadoContacto", "NroGest_CallTel",
         "nrooperacion", "moneda"}                  # para corregir montos (TAREA-041)
NUM_EXTRA = ["anio_castigo", "tel_n", "tel_est_max", "tel_con_contacto", "tel_validos", "tel_registros_log"]
HIST = ["h_en_cartera", "h_pago", "h_monto_log", "h_mejor_codigo", "h_negociacion", "h_contacto",
        "h_gestiones", "h_alarma", "h_meses_cartera", "h_meses_pago"]


# ----------------------------------------------------------------------------- lectura
def _hallar(folder, prefijos):
    import glob
    for pre in prefijos:
        for ext in (".csv", ".xlsx"):
            f = os.path.join(folder, pre + ext)
            if os.path.exists(f):
                return f
    for pre in prefijos:
        hits = glob.glob(os.path.join(folder, pre + "*.csv")) + glob.glob(os.path.join(folder, pre + "*.xlsx"))
        if hits:
            return sorted(hits)[0]
    return None


def _encabezado(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return next(csv.reader(f))


def _lotes(path, need=None, motor="auto"):
    """Recorre el archivo por lotes (DataFrames de texto, faltantes = NaN) con solo las columnas pedidas."""
    if path.lower().endswith(".xlsx"):
        df = pd.read_excel(path, dtype=str)
        yield df[[c for c in df.columns if c in need]] if need else df
        return
    cols = [c for c in _encabezado(path) if need is None or c in need]
    if motor != "pandas" and pa is not None:
        conv = pacsv.ConvertOptions(include_columns=cols, column_types={c: pa.string() for c in cols},
                                    null_values=NA_TEXTOS, strings_can_be_null=True)
        lector = pacsv.open_csv(path, read_options=pacsv.ReadOptions(block_size=32 << 20), convert_options=conv)
        for b in lector:
            df = b.to_pandas()
            yield df.where(df.notna(), np.nan)
        return
    for ch in pd.read_csv(path, dtype=str, encoding="utf-8-sig", usecols=cols, chunksize=LOTE_FILAS):
        yield ch


def _recorrer(path, need, fn):
    """Aplica fn a los lotes del archivo. Si la lectura rapida falla, repite todo con pandas."""
    try:
        return fn(_lotes(path, need, "auto"))
    except Exception as e:
        if pa is None:
            raise
        print(f"    [Aviso] lectura rapida fallo en {os.path.basename(path)} ({str(e)[:90]}); repito con pandas")
        return fn(_lotes(path, need, "pandas"))


def _leer(path, need=None):
    """Lectura completa: solo para archivos chicos (Pagos, Alarmas)."""
    if path.lower().endswith(".xlsx"):
        df = pd.read_excel(path, dtype=str)
        return df[[c for c in df.columns if c in need]] if need else df
    if need:
        return pd.read_csv(path, dtype=str, low_memory=False, encoding="utf-8-sig", usecols=lambda c: c in need)
    return pd.read_csv(path, dtype=str, low_memory=False, encoding="utf-8-sig")


def descubrir_cohortes(base_dir):
    """(fecha, carpeta) de cada 'Estrategia DD-MM' con telefono_manejo. Respeta MOTOR_HASTA."""
    out = []
    for root, _, _ in os.walk(base_dir):
        m = PATRON_FECHA.search(os.path.basename(root))
        if not m or _hallar(root, ["telefono_manejo", "telefono_manejo_scoring_tel"]) is None:
            continue
        try:
            anio = datetime.fromtimestamp(os.path.getmtime(root)).year
            fecha = datetime.strptime(f"{m.group(1)}-{anio}", "%d-%m-%Y")
        except ValueError:
            continue
        if HASTA is not None and pd.Timestamp(fecha) > HASTA:
            continue
        if NOCHE is not None and pd.Timestamp(fecha) > NOCHE:
            continue
        out.append((fecha, root))
    out.sort(key=lambda t: (t[0], t[1]))
    return out


def _filtrar_cartera(df, cfg):
    if "Documento" in df.columns and "Doc_Cartera" not in df.columns:
        df = df.rename(columns={"Documento": "Doc_Cartera"})
    df["Doc_Cartera"] = df["Doc_Cartera"].astype(str).str.strip()
    mask = None
    if "idCartera" in df.columns and cfg.get("id_cartera"):
        idc = df["idCartera"].astype(str).str.replace(r"\.0$", "", regex=True).str.strip()
        if (idc == cfg["id_cartera"]).any():
            mask = idc == cfg["id_cartera"]
    if mask is None and "Cartera" in df.columns and cfg.get("cartera_kw"):
        mask = df["Cartera"].astype(str).str.strip().str.lower().str.contains(cfg["cartera_kw"], na=False)
    return df[mask] if mask is not None else df


_CACHE = {}
_USADOS = set()


# ----------------------------------------------------------------------------- cache en disco
def _cache_carpeta(cfg):
    return CACHE_DIR or os.path.join(cfg["dir"], "_cache_motor")


def _cache_ruta(cfg, path, tipo, extra=""):
    """Archivo de cache para (archivo fuente, tamano, fecha de modificacion). None si no se puede."""
    try:
        st = os.stat(path)
        carpeta = _cache_carpeta(cfg)
        os.makedirs(carpeta, exist_ok=True)
    except OSError:
        return None
    firma = f"{CACHE_VERSION}|{tipo}|{os.path.abspath(path)}|{st.st_size}|{int(st.st_mtime)}|{extra}"
    ruta = os.path.join(carpeta, f"{tipo}_{cfg.get('id_cartera', 'x')}_{hashlib.md5(firma.encode('utf-8')).hexdigest()[:20]}.pkl.gz")
    _USADOS.add(os.path.abspath(ruta))
    return ruta


def _cache_leer(ruta):
    if ruta and os.path.exists(ruta):
        try:
            return pd.read_pickle(ruta)
        except Exception:
            pass
    return None


def _cache_guardar(ruta, obj):
    if not ruta:
        return
    try:
        pd.to_pickle(obj, ruta + ".tmp", compression="gzip")
        os.replace(ruta + ".tmp", ruta)
    except Exception as e:
        print(f"    [Aviso] no se pudo guardar el cache ({e})")


def _podar_cache(cfg):
    """Borra las fotos de esta cartera que la corrida ya no uso (dias intermedios viejos)."""
    carpeta = _cache_carpeta(cfg)
    if not os.path.isdir(carpeta):
        return
    pref = (f"foto_{cfg.get('id_cartera', 'x')}_", f"ncli_{cfg.get('id_cartera', 'x')}_")
    for f in os.listdir(carpeta):
        p = os.path.abspath(os.path.join(carpeta, f))
        if f.startswith(pref) and p not in _USADOS:
            try:
                os.remove(p)
            except OSError:
                pass


# ----------------------------------------------------------------------------- fotos
def n_clientes(folder, cfg):
    key = ("n", folder)
    if key in _CACHE:
        return _CACHE[key]
    path = _hallar(folder, ["telefono_manejo", "telefono_manejo_scoring_tel"])
    ruta = _cache_ruta(cfg, path, "ncli", f"{cfg.get('id_cartera')}|{cfg.get('cartera_kw')}")
    n = _cache_leer(ruta)
    if n is None:
        def fn(lotes):
            docs = set()
            for df in lotes:
                docs.update(_filtrar_cartera(df, cfg)["Doc_Cartera"].unique().tolist())
            return len(docs)
        n = _recorrer(path, {"Doc_Cartera", "Documento", "Cartera", "idCartera"}, fn)
        _cache_guardar(ruta, n)
    _CACHE[key] = n
    return n


OBL_COLS = ["Doc_Cartera", "idObligacion", "TotalCapital", "TotalDeuda", "Sueldo", "monto_campania", "NroGestiones",
            "Edad", "anio_castigo", "fecha_vencimiento", "FechaCompra", "MejorCodigo", "IdSegmento", "producto",
            "Tipo_InicioGestion", "plan_regulador", "PLAZO", "ORIGEN", "cosecha"]


# ----------------------------------------------------------------------------- montos (TAREA-041)
TC_VIEJO = 3.4   # NO es una conversion: deshace lo que hacia telefonos1.py antes del 16-09 (la regla EMPRESA es 3.5)
_REF_MONTOS = {}


def _ref_montos(cfg):
    """correccion_montos.csv de la carpeta de la cartera (nrooperacion, k, capital_real, deuda_real), o None."""
    ruta = os.path.join(cfg["dir"], "correccion_montos.csv")
    if ruta not in _REF_MONTOS:
        ref = None
        if os.path.exists(ruta):
            ref = pd.read_csv(ruta, dtype={"nrooperacion": str}, encoding="utf-8-sig")
            ref["nrooperacion"] = ref["nrooperacion"].str.strip()
            ref = ref.drop_duplicates("nrooperacion").set_index("nrooperacion")
            print(f"[Info] Montos corregidos con {ruta} ({len(ref):,} operaciones)")
        _REF_MONTOS[ruta] = ref
    return _REF_MONTOS[ruta]


def corregir_montos(df, ref, tol=0.02):
    """Deja TotalCapital y TotalDeuda de un lote como los da hoy telefonos1.py: una vez y en moneda de origen.
    Compara con los montos de la BD (ref) para saber si el lote venia x k (obligacion repetida por
    obligacioncartera) y si traia los dolares x 3.4; despues corrige igual todas las filas del lote."""
    nro = df["nrooperacion"].astype(str).str.strip()
    dol = df["moneda"].astype(str).str.strip().str.upper().str.startswith("D")
    kk = nro.map(ref["k"]).fillna(1.0).astype(float)
    deuda = pd.to_numeric(df["TotalDeuda"], errors="coerce")
    capital = pd.to_numeric(df["TotalCapital"], errors="coerce")
    ref_d, ref_c = nro.map(ref["deuda_real"]), nro.map(ref["capital_real"])
    usa_d = ref_d.gt(0)
    x, r = deuda.where(usa_d, capital), ref_d.where(usa_d, ref_c)
    cuadra = lambda c: r.gt(0) & x.notna() & ((x / c - r).abs() <= tol * r)
    m = kk.gt(1) & ~dol
    con_k = int((cuadra(kk) & m).sum()) > int((cuadra(1.0) & m).sum())
    div_k = kk if con_k else 1.0
    con_34 = int((cuadra(div_k * TC_VIEJO) & dol).sum()) > int((cuadra(div_k) & dol).sum())
    div = div_k * np.where(dol & con_34, TC_VIEJO, 1.0)
    out = df.copy()
    out["TotalDeuda"] = deuda / div
    out["TotalCapital"] = capital / div
    return out


def _construir_foto(fecha, path, cfg):
    """Tabla a nivel CLIENTE con variables (sin rellenar faltantes) y estado de gestion."""
    ref = _ref_montos(cfg)

    def fn(lotes):
        tel, obl, presentes = [], [], None
        for df in lotes:
            if presentes is None:
                presentes = set(df.columns)
            df = _filtrar_cartera(df, cfg).copy()
            if df.empty:
                continue
            if ref is not None and {"nrooperacion", "moneda"} <= set(df.columns):
                df = corregir_montos(df, ref)
            for c in OBL_COLS + ["Numero", "MejorEstadoContacto", "NroGest_CallTel"]:
                if c not in df.columns:
                    df[c] = np.nan
            # telefonos (historicos): una fila por telefono
            tel.append(pd.DataFrame({"Doc_Cartera": df["Doc_Cartera"].values, "Numero": df["Numero"].values,
                                     "_est": df["MejorEstadoContacto"].map(EST_ORD).values,
                                     "_calls": pd.to_numeric(df["NroGest_CallTel"], errors="coerce").values}))
            # obligaciones: una fila por (cliente, obligacion) antes de sumar montos
            if df["idObligacion"].notna().any():
                df = df.drop_duplicates(subset=["Doc_Cartera", "idObligacion"])
            obl.append(df[OBL_COLS])
        return tel, obl, (presentes or set())
    tel, obl, presentes = _recorrer(path, _COLS, fn)

    # ---- telefonos: alcanzabilidad por cliente
    t = pd.concat(tel, ignore_index=True) if tel else pd.DataFrame(columns=["Doc_Cartera", "Numero", "_est", "_calls"])
    del tel
    t["_est"] = pd.to_numeric(t["_est"], errors="coerce")
    t["_c4"] = (t["_est"] >= 4).astype(int)
    t["_c2"] = (t["_est"] >= 2).astype(int)
    tel = t.groupby("Doc_Cartera").agg(tel_n=("Numero", "nunique"), tel_est_max=("_est", "max"),
                                       tel_con_contacto=("_c4", "sum"), tel_validos=("_c2", "sum"),
                                       tel_registros=("_calls", "sum"))
    tel["tel_registros_log"] = np.log1p(tel.pop("tel_registros"))
    del t

    # ---- obligaciones
    df = pd.concat(obl, ignore_index=True) if obl else pd.DataFrame(columns=OBL_COLS)
    del obl
    gc.collect()
    if df["idObligacion"].notna().any():
        df = df.drop_duplicates(subset=["Doc_Cartera", "idObligacion"])
    for c in ["TotalCapital", "TotalDeuda", "Sueldo", "monto_campania", "NroGestiones", "Edad", "anio_castigo"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    # Edad 0 o sueldo 0 son faltantes, no valores
    df.loc[df["Edad"] <= 0, "Edad"] = np.nan
    df.loc[df["Sueldo"] <= 0, "Sueldo"] = np.nan
    df["fvenc"] = pd.to_datetime(df["fecha_vencimiento"], errors="coerce")
    df["fcompra"] = pd.to_datetime(df["FechaCompra"], errors="coerce")
    df["mejorcod"] = pd.to_numeric(df["MejorCodigo"], errors="coerce")

    seg = df["IdSegmento"].astype(str).str.replace(r"\.0$", "", regex=True).str.strip()
    def _num(x):
        try:
            return float(x)
        except (ValueError, TypeError):
            return float("inf")
    codigos = sorted([c for c in seg.unique() if c not in ("0", "nan", "")], key=_num)
    dyn = {c: e for c, e in zip(codigos[:3], ["Convenio", "CPP1", "CPP_M2"])}
    mseg = seg.map(dyn)
    df["Segmento"] = np.where(mseg.notna(), mseg, np.where(seg.isin(["0", "nan", ""]), "SinAsignar", "Otro"))

    cat_cols = cfgmod.CAT_COMUNES + [c for c in cfg["cat_extra"] if c in presentes]
    for c in cat_cols:
        if c != "Segmento" and c not in presentes:
            df[c] = "NA"
    spec = {"Sueldo": ("Sueldo", "max"), "Edad": ("Edad", "max"), "NroGestiones": ("NroGestiones", "max"),
            "fvenc": ("fvenc", "min"), "fcompra": ("fcompra", "min"), "mejorcod": ("mejorcod", "min"),
            "anio_castigo": ("anio_castigo", "max")}
    for c in cat_cols:
        spec[c] = (c, "first")
    gb = df.groupby("Doc_Cartera")
    g = gb.agg(**spec)
    for c in ["TotalCapital", "TotalDeuda", "monto_campania"]:
        g[c] = gb[c].sum(min_count=1)          # NaN si el cliente no tenia ningun monto
    del df, gb
    g = g.join(tel, how="left").reset_index()
    g["Ratio_Deuda_Sueldo"] = g["TotalDeuda"] / g["Sueldo"]
    g["Dias_Desde_Castigo"] = (pd.Timestamp(fecha) - pd.to_datetime(g["fvenc"])).dt.days
    g["Dias_Desde_Compra"] = (pd.Timestamp(fecha) - pd.to_datetime(g["fcompra"])).dt.days
    g["negociando"] = g["mejorcod"].isin(NEGOCIACION).astype(int)
    g["contactado"] = g["mejorcod"].isin(cfgmod.CONTACTO_EFECTIVO).astype(int)
    g["gestionado"] = (g["NroGestiones"].fillna(0) > 0).astype(int)
    return g, cat_cols


def leer_foto(fecha, folder, cfg):
    """Foto a nivel cliente de una carpeta (memoria -> cache en disco -> lectura del archivo)."""
    key = ("foto", folder)
    if key in _CACHE:
        return _CACHE[key]
    path = _hallar(folder, ["telefono_manejo", "telefono_manejo_scoring_tel"])
    ruta = _cache_ruta(cfg, path, "foto", f"{pd.Timestamp(fecha).date()}|{cfg.get('id_cartera')}|"
                                          f"{cfg.get('cartera_kw')}|{','.join(cfg['cat_extra'])}")
    obj = _cache_leer(ruta)
    if obj is None:
        obj = _construir_foto(fecha, path, cfg)
        _cache_guardar(ruta, obj)
    _CACHE[key] = obj
    return obj


def _union(folders, prefijos):
    frames = []
    for f in folders:
        p = _hallar(f, prefijos)
        if p is not None:
            try:
                frames.append(_leer(p))
            except Exception as e:
                print(f"    [Aviso] {p}: {e}")
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def pagos_del_mes(folders, anio, mes):
    """Pagos del mes completo (une todas las carpetas del mes; Pagos es acumulado)."""
    p = _union(folders, ["Pagos", "PagosCartera_A"])
    if p.empty or "documento" not in p.columns:
        return pd.DataFrame(columns=["fecha", "monto"])
    p["documento"] = p["documento"].astype(str).str.strip()
    p["fecha"] = pd.to_datetime(p["fecha_pago"].astype(str).str[:10], errors="coerce")
    cm = "total_monto" if "total_monto" in p.columns else "monto"
    p["monto"] = pd.to_numeric(p[cm], errors="coerce").fillna(0)
    p = p[(p["fecha"].dt.year == anio) & (p["fecha"].dt.month == mes)]
    p = p.drop_duplicates(subset=["documento", "fecha", "monto"])
    return p.groupby("documento").agg(fecha=("fecha", "min"), monto=("monto", "sum"))


def alarmas_de(folders):
    a = _union(folders, ["Alarmas"])
    if a.empty or "Documento" not in a.columns:
        return set()
    return set(a["Documento"].astype(str).str.strip())


# ----------------------------------------------------------------------------- panel
def meses_disponibles(cohortes, cfg):
    """{(anio, mes): {'carpetas': [...], 'inicio': (fecha, carpeta), 'cierre': (fecha, carpeta)}}"""
    by = {}
    for fecha, folder in cohortes:
        by.setdefault((fecha.year, fecha.month), []).append((fecha, folder))
    out = {}
    for k, lst in sorted(by.items()):
        lst.sort(key=lambda t: (t[0], t[1]))
        cierre = lst[-1]
        n_fin = n_clientes(cierre[1], cfg)
        inicio = cierre
        for fecha, folder in lst:
            if fecha.day >= 2 and n_clientes(folder, cfg) >= UMBRAL_INICIO_MES * n_fin:
                inicio = (fecha, folder)
                break
        out[k] = {"carpetas": [f for _, f in lst], "inicio": inicio, "cierre": cierre}
    return out


def agregar_historia(g, k, meses, cfg, cache_hist):
    """Variables del cliente en el mes anterior (NaN si no hay mes anterior en los datos)."""
    previos = [m for m in meses if m < k]
    if not previos:
        for c in HIST:
            g[c] = np.nan
        return g
    pk = previos[-1]
    if pk not in cache_hist:
        fin, _ = leer_foto(*meses[pk]["cierre"], cfg)
        pag = pagos_del_mes(meses[pk]["carpetas"], *pk)
        ala = alarmas_de(meses[pk]["carpetas"])
        cache_hist[pk] = (fin.set_index("Doc_Cartera"), pag, ala)
    fin, pag, ala = cache_hist[pk]
    idx = g["Doc_Cartera"]
    g["h_en_cartera"] = idx.isin(fin.index).astype(float).values
    g["h_pago"] = idx.isin(pag.index).astype(float).values
    g["h_monto_log"] = np.log1p(idx.map(pag["monto"]).fillna(0).astype(float)).values
    g["h_mejor_codigo"] = idx.map(fin["mejorcod"].map(ORD_CODIGO)).fillna(0).astype(float).values
    g["h_negociacion"] = idx.map(fin["negociando"]).fillna(0).astype(float).values
    g["h_contacto"] = idx.map(fin["contactado"]).fillna(0).astype(float).values
    g["h_gestiones"] = idx.map(fin["NroGestiones"]).fillna(0).astype(float).values
    g["h_alarma"] = idx.isin(ala).astype(float).values
    meses_cartera = np.zeros(len(g)); meses_pago = np.zeros(len(g))
    for m in previos:
        if ("hm", m) not in cache_hist:
            f_m, _ = leer_foto(*meses[m]["cierre"], cfg)
            cache_hist[("hm", m)] = (set(f_m["Doc_Cartera"]), set(pagos_del_mes(meses[m]["carpetas"], *m).index))
        en, pg = cache_hist[("hm", m)]
        meses_cartera += idx.isin(en).values; meses_pago += idx.isin(pg).values
    g["h_meses_cartera"] = meses_cartera; g["h_meses_pago"] = meses_pago
    return g


def construir_panel(meses, mes_actual, cfg):
    """Filas de entrenamiento: una por cliente y mes cerrado (foto de inicio + etiquetas del mes)."""
    frames, cache_hist, cat_cols = [], {}, None
    for k, info in meses.items():
        if k >= mes_actual:
            continue
        f_ini, c_ini = info["inicio"]
        ini, cat_cols = leer_foto(f_ini, c_ini, cfg)
        fin, _ = leer_foto(*info["cierre"], cfg)
        g = ini.copy()
        pag = pagos_del_mes(info["carpetas"], *k)
        fpago = g["Doc_Cartera"].map(pag["fecha"])
        g["y_pago"] = (fpago > pd.Timestamp(f_ini)).astype(float)
        g.loc[fpago <= pd.Timestamp(f_ini), "y_pago"] = np.nan            # ya pago antes de la foto
        fin_i = fin.set_index("Doc_Cartera")
        neg_fin = g["Doc_Cartera"].map(fin_i["negociando"])
        g["y_neg"] = ((g["negociando"] == 0) & (neg_fin == 1)).astype(float)
        g.loc[(g["negociando"] == 1) | neg_fin.isna(), "y_neg"] = np.nan    # ya negociaba o salio de la base
        g["T"] = g["Doc_Cartera"].map(fin_i["gestionado"]).fillna(0)
        g["y_cont"] = g["Doc_Cartera"].map(fin_i["contactado"]).fillna(0)
        g = agregar_historia(g, k, meses, cfg, cache_hist)
        g["Periodo"] = pd.Timestamp(f_ini)
        frames.append(g)
        print(f"  {k[0]}-{k[1]:02d}: foto {f_ini.date()} | {len(g):,} clientes | pagos={int(np.nansum(g['y_pago']))} "
              f"| negociaciones nuevas={int(np.nansum(g['y_neg']))} | gestionados={int(g['T'].sum())}")
    return (pd.concat(frames, ignore_index=True) if frames else None), cat_cols, cache_hist


MAX_NIVELES = 40     # categorias con mas niveles: quedan los 40 mas frecuentes, el resto va a "Otros"
_NIVELES = {}


def matriz(df, cat_cols, columnas=None):
    """Variables numericas (con NaN) + dummies. Si se pasan 'columnas', alinea a ellas."""
    num = [c for c in cfgmod.NUM_COMUNES + NUM_EXTRA + HIST if c in df.columns]
    X = df[num].apply(pd.to_numeric, errors="coerce").replace([np.inf, -np.inf], np.nan).astype(np.float32)
    C = df[cat_cols].astype(str)
    if columnas is None:                      # entrenamiento: fija los niveles de cada categoria
        _NIVELES.clear()
        for c in cat_cols:
            vc = C[c].value_counts()
            if len(vc) > MAX_NIVELES:
                _NIVELES[c] = set(vc.index[:MAX_NIVELES])
    for c, keep in _NIVELES.items():          # niveles raros -> "Otros" (Cartera_C: 663 productos)
        if c in C.columns:
            C[c] = C[c].where(C[c].isin(keep), "Otros")
    D = pd.get_dummies(C, columns=cat_cols, dummy_na=False, dtype=np.float32)
    X = pd.concat([X, D], axis=1).astype(np.float32)
    X.columns = [re.sub(r"[\[\]<>,]", "_", str(c)) for c in X.columns]
    if columnas is not None:
        X = X.reindex(columns=columnas, fill_value=0.0)
    return X


# ----------------------------------------------------------------------------- modelos y metricas
def entrenar(X, y):
    y = np.asarray(y)
    if y.sum() < MIN_POSITIVOS or len(np.unique(y)) < 2:
        return None, float(np.mean(y)) if len(y) else 0.0
    w = None
    if len(y) > MAX_FILAS_ENTRENAMIENTO:
        # eventos raros + muchas filas: todos los positivos y una muestra de negativos
        # con peso 1/tasa -> mismo modelo calibrado, mucho mas rapido
        pos, neg = np.where(y == 1)[0], np.where(y == 0)[0]
        k = max(MAX_FILAS_ENTRENAMIENTO - len(pos), 1)
        if k < len(neg):
            keep = np.sort(np.r_[pos, np.random.default_rng(42).choice(neg, k, replace=False)])
            w = np.where(y[keep] == 1, 1.0, len(neg) / k)
            X = X.iloc[keep] if hasattr(X, "iloc") else X[keep]
            y = y[keep]
    m = xgb.XGBClassifier(**XGB_PARAMS)
    m.fit(X, y, sample_weight=w)
    return m, None


def predecir(modelo, prior, X):
    return modelo.predict_proba(X)[:, 1] if modelo is not None else np.full(len(X), prior)


def auc(y, s):
    y = np.asarray(y, int); s = np.asarray(s, float)
    n1 = y.sum(); n0 = len(y) - n1
    if n1 == 0 or n0 == 0:
        return float("nan")
    r = pd.Series(s).rank().values
    return float((r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def auc_ic(y, s, B=500, seed=7):
    y = np.asarray(y, int); s = np.asarray(s, float)
    pos, neg = np.where(y == 1)[0], np.where(y == 0)[0]
    if len(pos) < 2:
        return (float("nan"), float("nan"))
    rng = np.random.default_rng(seed); vals = []
    for _ in range(B):
        i = np.r_[rng.choice(pos, len(pos)), rng.choice(neg, len(neg))]
        vals.append(auc(y[i], s[i]))
    return tuple(np.nanpercentile(vals, [2.5, 97.5]))


def captura(y, s, k=0.20):
    y = np.asarray(y); s = np.asarray(s)
    top = np.argsort(-s)[:max(1, int(len(s) * k))]
    return float(y[top].sum() / max(y.sum(), 1))


def regla_tipo(df):
    return df["Tipo_InicioGestion"].map({"Convenio": 3, "Prob. Pago": 2, "Seguimiento": 1}).fillna(0).values


CORTES_CUADRANTE = (0.20, 0.40, 0.70)   # P1 = 20% de mayor valor, P2 = 20-40%, P3 = 40-70%, P4 = ultimo 30%
# Tope de cuentas en P1 por cartera = capacidad de la estrategia semanal del predictivo.
# Cartera_C (N cuentas): el 20% eran decenas de miles, mas de lo que entra en una semana.
# Backtest jul-set (foto de inicio de mes), % de lo que pasa en el mes que cae en P1:
#   10 mil cuentas -> 55% de las negociaciones nuevas y 51% de los pagos
#   20 mil cuentas -> 66% y 59%      el 20% completo -> 77% y 69%
# Las que salen del P1 por el tope pasan a P2. Cartera sin tope (CARTERA_B): 20% superior.
# Para usar 10 mil, cambia el numero aqui.
P1_MAX_CUENTAS = {"CARTERA_C": 20000}


def asignar_cuadrantes(df, p1_max=None):
    """Triage por valor de negociacion (p_negociacion x monto) + capa de seguimiento.
    p1_max: tope de cuentas en P1 (incluye las de seguimiento); None = el 20% superior."""
    C = cfgmod.CUADRANTES
    val = pd.Series(np.asarray(df["valor_negociacion"], dtype=float)).fillna(0)
    r = val.rank(ascending=False, pct=True, method="first").values
    c1, c2, c3 = CORTES_CUADRANTE
    seg = (df["En_Seguimiento"].values == 1) if SEGUIMIENTO_A_P1 else np.zeros(len(df), dtype=bool)
    en_p1 = r <= c1
    txt_p1, txt_p2 = "valor de negociacion alto (20% superior)", "valor medio-alto (20-40%)"
    if p1_max:
        # puesto por valor sin contar las de seguimiento, que entran al P1 de todas formas
        pos = val.where(~seg, -np.inf).rank(ascending=False, method="first").values
        en_p1 = en_p1 & (pos <= max(int(p1_max) - int(seg.sum()), 0))
        txt_p1 = f"valor de negociacion alto (las {int(p1_max):,} de mayor valor)"
        txt_p2 = "valor medio-alto (despues del P1, hasta el 40%)"
    cond = [val.values <= 0, en_p1, r <= c2, r <= c3]
    q = np.select(cond, [C["P4"], C["P1"], C["P2"], C["P3"]], default=C["P4"])
    mot = np.select(cond, ["sin valor", txt_p1, txt_p2, "valor medio (40-70%)"], default="valor bajo (30% inferior)")
    if SEGUIMIENTO_A_P1:
        q = np.where(seg, C["P1"], q)
        mot = np.where(seg, "en seguimiento (negociacion o alarma)", mot)
    return q, mot


def _escribir_telefonos(path, scored, salida):
    """telefono_manejo del dia completo + columnas del motor, escrito por lotes."""
    s2 = scored.rename(columns={"Doc_Cartera": "_k"})
    tmp = salida + ".tmp"

    def fn(lotes):
        n = 0
        with open(tmp, "w", encoding="utf-8-sig", newline="") as fh:
            primero = True
            for base in lotes:
                idc = "Doc_Cartera" if "Doc_Cartera" in base.columns else "Documento"
                base["_k"] = base[idc].astype(str).str.strip()
                base = base.merge(s2, on="_k", how="left").drop(columns=["_k"])
                base.to_csv(fh, index=False, header=primero)
                primero = False
                n += len(base)
        return n
    n = _recorrer(path, None, fn)
    os.replace(tmp, salida)
    return n


# ----------------------------------------------------------------------------- corrida
def correr_cartera(nombre):
    cfg = cfgmod.CARTERAS[nombre]
    _USADOS.clear()
    print("=" * 70)
    print(f"MOTOR DE PRIORIZACION {VERSION} — CARTERA: {nombre}")
    print("=" * 70)
    cohortes = descubrir_cohortes(cfg["dir"])
    if not cohortes:
        print("[Error] No hay carpetas 'Estrategia DD-MM'."); return
    # La foto del dia debe ser telefono_manejo.csv recien extraido (nombre exacto), nunca
    # el _scoring_tel de una corrida anterior. Se valida ANTES de leer o entrenar (ANALISIS-020 H5).
    if not SIN_TELEFONOS and not os.path.isfile(os.path.join(cohortes[-1][1], "telefono_manejo.csv")):
        raise FileNotFoundError(
            f"No se encontro telefono_manejo.csv en '{cohortes[-1][1]}'. Corre master_strategy primero.")
    meses = meses_disponibles(cohortes, cfg)
    hoy_fecha, hoy_folder = cohortes[-1]
    mes_actual = (hoy_fecha.year, hoy_fecha.month)
    cerrados = [k for k in meses if k < mes_actual]
    print(f"Meses cerrados para entrenar: {', '.join(f'{a}-{m:02d}' for a, m in cerrados)} | hoy: {hoy_fecha.date()}")
    if not cerrados:
        print("[Error] Se necesita al menos un mes cerrado."); return

    panel, cat_cols, cache_hist = construir_panel(meses, mes_actual, cfg)
    X = matriz(panel, cat_cols); cols = list(X.columns)

    # ---- validacion honesta: ultimo mes cerrado fuera de tiempo
    val = {}
    if len(cerrados) >= 2:
        ult = pd.Timestamp(meses[cerrados[-1]]["inicio"][0])
        tr, te = panel["Periodo"] < ult, panel["Periodo"] == ult
        for tgt, sub in [("y_pago", None), ("y_neg", None)]:
            mtr = tr & panel[tgt].notna(); mte = te & panel[tgt].notna()
            mod, pri = entrenar(X[mtr], panel.loc[mtr, tgt].astype(int))
            p = predecir(mod, pri, X[mte]); y = panel.loc[mte, tgt].astype(int).values
            val[tgt] = dict(eventos=int(y.sum()), n=int(mte.sum()), auc=auc(y, p), ic=auc_ic(y, p),
                            captura20=captura(y, p), esperados=float(p.sum()),
                            auc_regla=auc(y, regla_tipo(panel[mte])))
        print(f"[Validacion {cerrados[-1][0]}-{cerrados[-1][1]:02d}] " +
              " | ".join(f"{t}: AUC {v['auc']:.3f} ({v['eventos']} eventos) regla {v['auc_regla']:.3f}" for t, v in val.items()))

    # ---- modelos finales con todos los meses cerrados
    m_pago, pr_pago = entrenar(X[panel["y_pago"].notna()], panel.loc[panel["y_pago"].notna(), "y_pago"].astype(int))
    m_neg, pr_neg = entrenar(X[panel["y_neg"].notna()], panel.loc[panel["y_neg"].notna(), "y_neg"].astype(int))
    gest = panel["T"] == 1
    m_cont, pr_cont = entrenar(X[gest], panel.loc[gest, "y_cont"].astype(int))
    del X
    gc.collect()

    # ---- scoring de hoy
    hoy, _ = leer_foto(hoy_fecha, hoy_folder, cfg)
    hoy = agregar_historia(hoy.copy(), mes_actual, meses, cfg, cache_hist)
    Xh = matriz(hoy, cat_cols, cols)
    hoy["p_pago"] = predecir(m_pago, pr_pago, Xh)
    hoy["p_negociacion"] = predecir(m_neg, pr_neg, Xh)
    hoy["p_contacto"] = predecir(m_cont, pr_cont, Xh)
    monto = hoy["monto_campania"].where(hoy["monto_campania"] > 0, hoy["TotalDeuda"])
    hoy["valor_esperado"] = hoy["p_pago"] * monto.fillna(0)
    hoy["valor_negociacion"] = hoy["p_negociacion"] * monto.fillna(0)
    alarmas_hoy = alarmas_de([hoy_folder])
    hoy["En_Seguimiento"] = ((hoy["negociando"] == 1) | hoy["Doc_Cartera"].isin(alarmas_hoy)).astype(int)
    hoy["Cuadrante_Cobranza"], hoy["Cuadrante_Motivo"] = asignar_cuadrantes(hoy, P1_MAX_CUENTAS.get(nombre))
    print("\n=== DISTRIBUCION DE CUADRANTES ===")
    print(hoy["Cuadrante_Cobranza"].value_counts().to_string())
    print(f"En seguimiento: {int(hoy['En_Seguimiento'].sum())} cuentas")

    # ---- salidas
    destino = OUT_DIR or hoy_folder
    os.makedirs(destino, exist_ok=True)
    score_cols = ["p_pago", "p_negociacion", "p_contacto", "valor_esperado", "valor_negociacion",
                  "En_Seguimiento", "Cuadrante_Cobranza", "Cuadrante_Motivo"]
    scored = hoy[["Doc_Cartera"] + score_cols].drop_duplicates("Doc_Cartera")
    scored.to_csv(os.path.join(OUT_DIR or cfg["dir"], f"scoring_motor_{nombre}.csv"), index=False, encoding="utf-8-sig")
    if SIN_TELEFONOS:
        print("[Info] MOTOR_SIN_TELEFONOS=1: no se escribe telefono_manejo_scoring.csv")
    else:
        # Solo el nombre exacto: _hallar hace glob "telefono_manejo*" y podria tomar
        # telefono_manejo_scoring_tel.csv de una corrida anterior (ANALISIS-020 H5).
        p_tel = os.path.join(hoy_folder, "telefono_manejo.csv")
        if not os.path.isfile(p_tel):
            raise FileNotFoundError(
                f"No se encontro telefono_manejo.csv en '{hoy_folder}'. Corre master_strategy primero.")
        try:
            n = _escribir_telefonos(p_tel, scored,
                                    os.path.join(destino, "telefono_manejo_scoring.csv"))
            print(f"telefono_manejo_scoring.csv: {n:,} filas")
        except Exception as e:
            print(f"[Aviso] No se pudo generar telefono_manejo_scoring.csv: {e}")

    # modelo + metadatos (version)
    meta = dict(version=VERSION, cartera=nombre, generado=datetime.now().isoformat(timespec="seconds"),
                hoy=str(hoy_fecha.date()), meses_entrenamiento=[f"{a}-{m:02d}" for a, m in cerrados],
                n_filas=int(len(panel)), variables=cols, validacion=val)
    if m_pago is not None:
        m_pago.save_model(os.path.join(destino, f"modelo_pago_{nombre}.json"))
    if m_neg is not None:
        m_neg.save_model(os.path.join(destino, f"modelo_negociacion_{nombre}.json"))
    with open(os.path.join(destino, f"modelo_meta_{nombre}.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1, default=str)

    # importancia y curva de ganancia del ultimo mes cerrado
    try:
        if m_neg is not None:
            imp = pd.Series(m_neg.feature_importances_, index=cols).sort_values().tail(20)
            plt.figure(figsize=(9, 6)); plt.barh(imp.index, imp.values, color="teal")
            plt.title(f"Importancia de variables - {nombre} (p_negociacion)"); plt.tight_layout()
            plt.savefig(os.path.join(destino, f"motor_importancia_{nombre}.png"), dpi=150); plt.close()
    except Exception as e:
        print(f"[Aviso] grafica: {e}")

    # reporte
    def linea(t, v):
        if not v:
            return f"  {t}: sin validacion (se necesitan 2 meses cerrados)\n"
        aviso = "" if v["eventos"] >= MIN_EVENTOS_REPORTE else "   << POCOS EVENTOS: no confiable"
        lo, hi = v["ic"]
        return (f"  {t}: AUC {v['auc']:.3f} (IC95% {lo:.2f}-{hi:.2f}) | eventos {v['eventos']} de {v['n']:,}"
                f" | captura top20% {v['captura20']:.0%} | esperados {v['esperados']:.1f}"
                f" | regla Tipo_InicioGestion AUC {v['auc_regla']:.3f}{aviso}\n")
    rep = os.path.join(destino, f"reporte_motor_{nombre}.txt")
    with open(rep, "w", encoding="utf-8") as f:
        f.write(f"REPORTE DEL MOTOR DE PRIORIZACION {VERSION} - {nombre}\n" + "=" * 60 + "\n")
        f.write(f"Fecha scoreada : {hoy_fecha.date()}  ({len(hoy):,} clientes)\n")
        f.write(f"Entrenamiento  : {', '.join(meta['meses_entrenamiento'])} (foto de inicio de cada mes, {len(panel):,} filas)\n\n")
        ult = f"{cerrados[-1][0]}-{cerrados[-1][1]:02d}" if len(cerrados) >= 2 else "-"
        f.write(f"VALIDACION FUERA DE TIEMPO (ultimo mes cerrado: {ult}, mes completo)\n")
        f.write(linea("Pago        ", val.get("y_pago")))
        f.write(linea("Negociacion ", val.get("y_neg")))
        f.write("\nDISTRIBUCION DE CUADRANTES:\n" + hoy["Cuadrante_Cobranza"].value_counts().to_string() + "\n")
        f.write(f"\nEn seguimiento (negociacion activa o alarma pendiente): {int(hoy['En_Seguimiento'].sum())} -> P1\n")
        f.write(f"Suma de p_pago (pagadores esperados en el mes): {hoy['p_pago'].sum():.1f}\n")
        f.write("\nNOTA: con pocos eventos el AUC tiene intervalos amplios. Se mide el ultimo mes\n"
                "cerrado, no el mes en curso: con pagos acumulados de pocos dias el AUC no informa.\n")
    if HASTA is None:                         # en simulaciones (MOTOR_HASTA) no se limpia el cache
        _podar_cache(cfg)
    print(f"[OK] Salidas en: {destino}")
    return hoy


def main():
    if len(sys.argv) > 1:
        carteras = [c.strip().upper() for c in sys.argv[1:]]
    else:
        carteras = []
        for c_id in CARTERAS_GLOBALES.split(","):
            c_id = c_id.strip()
            for n, cfg in cfgmod.CARTERAS.items():
                if c_id and cfg.get("id_cartera") == c_id:
                    carteras.append(n)
    fallidas = []
    for c in carteras:
        if c not in cfgmod.CARTERAS:
            print(f"[Aviso] Cartera desconocida: {c}"); continue
        if cfgmod.CARTERAS[c].get("excluir_motor"):
            print(f"[Omitida] {c}: {cfgmod.CARTERAS[c].get('motivo_exclusion', '')}"); continue
        try:
            correr_cartera(c)
        except FileNotFoundError as e:
            print(f"[Error] Cartera {c}: {e}")
            fallidas.append(c)
        except Exception as e:
            import traceback; traceback.print_exc()
            print(f"[Error] Cartera {c}: {e}")
            fallidas.append(c)
    if fallidas:
        # Codigo 1: run_pipeline se detiene y no corre el 03 sobre una carpeta incompleta (H5).
        sys.exit(1)


if __name__ == "__main__":
    main()
