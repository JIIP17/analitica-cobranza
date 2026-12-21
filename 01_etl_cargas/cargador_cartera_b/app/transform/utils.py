import re
import pandas as pd
from datetime import datetime

def strip_str(s):
    if s is None or (isinstance(s, float) and pd.isna(s)):
        return None
    return str(s).strip()

def to_int(x):
    try:
        if pd.isna(x) or x == "":
            return None
        return int(float(str(x).replace(",","").replace(" ","")))
    except Exception:
        return None

def to_float(x):
    try:
        if pd.isna(x) or x == "":
            return None
        return float(str(x).replace(",","").replace(" ",""))
    except Exception:
        return None

def to_date(x):
    if pd.isna(x) or x == "" or x is None:
        return None
    # pandas ya convierte muchos formatos automáticamente,
    # pero reforzamos con to_datetime(errors='coerce')
    try:
        v = pd.to_datetime(x, errors="coerce")
        if pd.isna(v):
            return None
        return v.date().isoformat()
    except Exception:
        return None

def normalize_doc(doc):
    s = strip_str(doc)
    if not s:
        return None
    return re.sub(r"\D", "", s)  # dejar solo dígitos

def select_and_order(df: pd.DataFrame, cols: list):
    # asegura columnas y orden
    for c in cols:
        if c not in df.columns:
            df[c] = None
    return df[cols]
