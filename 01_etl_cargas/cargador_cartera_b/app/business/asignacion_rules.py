import pandas as pd
from datetime import datetime
import math
import re
from typing import Tuple, List
from app.validation.header_normalizer import normalize
from app.transform.utils import strip_str, to_float
from app.config.formats_loader import load_format

# ---- helpers de reglas ----
def map_tipo_documento(val: str) -> str | None:
    if not val: return None
    v = strip_str(val).lower()
    if "dni" in v: return "DNI"
    if "extran" in v: return "CEX"     # Carné Extranjería
    if "pasap" in v: return "PAS"      # Pasaporte
    if v == "carné extranjería" or v == "carne extranjeria": return "CEX"
    return None

def map_moneda(val) -> str | None:
    """Normaliza la moneda del archivo a 'S' (soles) o 'D' (dólares).

    Devuelve None si no se reconoce. OJO: la hoja se lee con `dtype=str`, así que
    una celda vacía llega como NaN (float), no como None -- la guarda de abajo es
    obligatoria: sin ella `strip_str(NaN)` devuelve None y el `.lower()` reventaba
    la importación completa con AttributeError (rev. Equipo 2026-09-16).
    """
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return None
    v = strip_str(val)
    if not v:
        return None
    v = v.lower()
    # Código numérico: 1 = soles, 2 = dólares. Excel puede entregarlos como "1.0"/"2.0".
    n = v.rstrip("0").rstrip(".") if "." in v else v
    if n == "1": return "S"
    if n == "2": return "D"
    if v == "s" or v.startswith(("sol", "pen", "s/")): return "S"
    if v == "d" or v.startswith(("dol", "dól", "usd", "us$")): return "D"
    return None

def map_genero(val: str) -> str | None:
    if not val: return None
    v = strip_str(val).lower()
    if v.startswith("m"): return "M"   # Masculino
    if v.startswith("f"): return "F"   # Femenino
    return None

def map_fecha_proceso(val) -> str | None:
    if pd.isna(val):
        return None
    
    # Si ya es datetime
    if isinstance(val, (pd.Timestamp, datetime)):
        return val.strftime("%Y-%m-%d")
    
    # Si es string, intentar parsear
    if isinstance(val, str):
        try:
            return pd.to_datetime(val).strftime("%Y-%m-%d")
        except Exception:
            return None
    
    return None

def limpiar_documento_texto(v) -> str | None:
    """Quita apóstrofe inicial pero conserva ceros a la izquierda. Mantiene tipo str."""
    if v is None or (isinstance(v, float) and pd.isna(v)): return None
    s = str(v)
    if s.startswith("'") or s.startswith("’"):
        s = s[1:]
    return s.strip()

# Padding de deuda vencida. El monto se entrega SIEMPRE en la moneda de origen:
# el equivalente en dólares se DERIVA del TC en vez de escribirse como literal.
#
# TC_USD_SOLES = 3.5 es la convención de EMPRESA: se usa SIEMPRE, aunque el banco mande
# otro. (En Activa_20260916.xlsx el banco usa 3.5 para Total Deuda y 3.375 para el
# capital; se ignora ese 3.375 a propósito.)
#
# 2.00 / 3.5 = 0.5714 -> 0.57, exactamente el valor que estaba hardcodeado antes:
# el número era correcto, solo le faltaba de dónde salía.
TC_USD_SOLES = 3.5
PADDING_SOLES = 2.0
PADDING_DOLARES = round(PADDING_SOLES / TC_USD_SOLES, 2)   # 0.57


def deuda_vencida_crm_sx(monto, moneda: str | None) -> float | None:
    """Deuda vencida con padding, redondeada hacia arriba, EN MONEDA DE ORIGEN.

    No solarizar aquí: aguas abajo el pipeline vuelve a convertir y se producía
    la doble conversión (5.14 USD -> ceil(5.14+2 soles)=8 -> x3.40 = 27.20).
    """
    x = to_float(monto)
    if x is None:
        return None
    if moneda not in ("S", "D"):
        # Moneda no reconocida: no se inventa el padding. La fila igual se descarta
        # después en el upsert (NROOPERACION_CRM_SX queda en None).
        return None
    if x <= 0:
        return 0.0
    padding = PADDING_SOLES if moneda == "S" else PADDING_DOLARES
    return float(math.ceil(x + padding))

def build_nrooperacion_crm_sx(operacion: str | None, moneda_crm_sx: str | None) -> str | None:
    if not operacion or not moneda_crm_sx: return None
    return f"{strip_str(operacion)}_{moneda_crm_sx}"

# ---- carga y mapeo de encabezados desde YAML ----
def load_asignacion_df(xls: pd.ExcelFile) -> pd.DataFrame:
    """
    Lee la hoja ASIGNACION como texto (dtype=str) y renombra columnas a canónicas vía YAML.
    Devuelve el DF con TODAS las columnas del libro (hoja ASIGNACION) ya mapeadas.
    """
    spec = load_format("asignacion")
    sheets = spec.get("sheets", {})
    asig_alias = [normalize(a) for a in sheets["ASIGNACION"]["aliases"]]
    sheet_name = next((n for n in xls.sheet_names if normalize(n) in asig_alias), None)
    if not sheet_name:
        raise RuntimeError("No se encontró la hoja ASIGNACION (ni alias).")

    # Forzar texto para no perder ceros a la izquierda en cualquier columna
    raw = pd.read_excel(xls, sheet_name=sheet_name, dtype=str)

    req_map = sheets["ASIGNACION"]["required_headers"]
    # construir mapa de columnas reales -> canónicas
    from app.validation.header_normalizer import normalize as norm
    norm_cols = {norm(c): c for c in raw.columns if isinstance(c, str)}
    mapped = {}
    for canon, aliases in req_map.items():
        candidates = [norm(canon)] + [norm(a) for a in (aliases or [])]
        found = next((norm_cols[a] for a in candidates if a in norm_cols), None)
        if found:
            mapped[found] = canon

    df = raw.rename(columns=mapped).copy()
    return df

# ---- transformaciones solicitadas para Deudor ----
def transform_asignacion_deudor(df_in: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Aplica reglas y produce:
      - df_deudor: columnas mínimas (tipo_doc, documento, razon_social, sexo) para upsert.
      - df_full:   TODAS las columnas de entrada (ya canónicas) + columnas transformadas,
                   listo para exportar a Excel y continuar con Obligación. (IdDeudor se añade después).
    """
    df = df_in.copy()

    # asegurar columnas base (si faltan, se crean vacías)
    # `fecha_proceso` faltaba en esta lista: si el Excel no trae esa cabecera,
    # `df.get("fecha_proceso")` devuelve None y el `.map()` de mas abajo revienta
    # con AttributeError (rev. Equipo 2026-09-16).
    for c in ["tipo_documento","moneda","operacion","nro_documento","nombre_cliente","genero","fecha_proceso","monto_total_cuotas_vencidas"]:
        if c not in df.columns:
            df[c] = None

    # Transformaciones
    df["TIPO_DOCUMENTO_CRM_SX"] = df["tipo_documento"].map(map_tipo_documento)
    df["MONEDA_CRM_SX"] = df["moneda"].map(map_moneda)
    # limpiar documento y mantener string
    df["nro_documento"] = df["nro_documento"].map(limpiar_documento_texto).astype("string").where(df["nro_documento"].notna(), None)
    df["Genero"] = df.get("genero").map(map_genero)
    df["fecha_proceso"] = df.get("fecha_proceso").map(map_fecha_proceso)
    df["DEUDA_VENCIDA_CRM_SX"] = df.apply(lambda r: deuda_vencida_crm_sx(r.get("monto_total_cuotas_vencidas"), r.get("MONEDA_CRM_SX")), axis=1)
    # NROOPERACION depende de MONEDA_CRM_SX (ya calculada)
    df["NROOPERACION_CRM_SX"] = df.apply(lambda r: build_nrooperacion_crm_sx(r.get("operacion"), r.get("MONEDA_CRM_SX")), axis=1)

    # Vista mínima para upsert de Deudor
    df_deudor = pd.DataFrame({
        "tipo_doc": df["TIPO_DOCUMENTO_CRM_SX"],
        "documento": df["nro_documento"],
        "razon_social": df["nombre_cliente"],
        "sexo": df["Genero"],
    })

    # df_full = TODAS las columnas originales (ya canónicas) + todas las transformadas
    transformed_cols = ["TIPO_DOCUMENTO_CRM_SX","MONEDA_CRM_SX","NROOPERACION_CRM_SX","DEUDA_VENCIDA_CRM_SX","Genero"]
    # Orden: [todas las originales] + [transformadas]  (IdDeudor se añadirá al final en el processor)
    original_cols = list(df_in.rename(columns={c: c for c in df.columns}).columns)  # mantener orden del archivo
    # aseguramos que 'nro_documento' y otros renombrados estén presentes en el orden final
    for must in ["nro_documento","nombre_cliente","tipo_documento","moneda","operacion","monto_total_cuotas_vencidas"]:
        if must not in original_cols and must in df.columns:
            original_cols.append(must)

    # construir df_full con originales + transformadas (sin duplicar)
    cols_full = []
    seen = set()
    for c in original_cols + transformed_cols:
        if c in df.columns and c not in seen:
            cols_full.append(c); seen.add(c)

    df_full = df[cols_full].copy()
    return df_deudor, df_full


EMAIL_RE = re.compile(r"^[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}$", re.IGNORECASE)

def load_sheet_df(xls: pd.ExcelFile, sheet_key: str) -> pd.DataFrame | None:
    """Carga una hoja adicional (TELÉFONO o CORREO) mapeando a canónicos vía YAML.
       Devuelve None si la hoja no existe (se omite silenciosamente)."""
    spec = load_format("asignacion")
    sheets = spec.get("sheets", {})
    if sheet_key not in sheets:
        return None
    aliases = [normalize(a) for a in sheets[sheet_key]["aliases"]]
    sheet_name = next((n for n in xls.sheet_names if normalize(n) in aliases), None)
    if not sheet_name:
        return None
    raw = pd.read_excel(xls, sheet_name=sheet_name, dtype=str)
    req_map = sheets[sheet_key]["required_headers"]
    from app.validation.header_normalizer import normalize as norm
    norm_cols = {norm(c): c for c in raw.columns if isinstance(c, str)}
    mapped = {}
    for canon, alias_list in req_map.items():
        candidates = [norm(canon)] + [norm(a) for a in (alias_list or [])]
        found = next((norm_cols[a] for a in candidates if a in norm_cols), None)
        if found:
            mapped[found] = canon
    df = raw.rename(columns=mapped).copy()
    return df

def limpiar_documento_texto(v) -> str | None:
    if v is None or (isinstance(v, float) and pd.isna(v)): return None
    s = str(v).strip()
    if s.startswith("'") or s.startswith("’"):
        s = s[1:]
    return s.strip()

def es_celular_peru(n: str) -> bool:
    if not n: return False
    s = re.sub(r"\D+", "", str(n))   # quita no dígitos por si acaso
    return len(s) == 9 and s.startswith("9")

def normaliza_celular(n: str) -> str | None:
    if not n: return None
    s = re.sub(r"\D+", "", str(n))
    return s if es_celular_peru(s) else None

def normaliza_email(x: str) -> str | None:
    if not x: return None
    s = str(x).strip().lower()
    return s if EMAIL_RE.match(s) else None