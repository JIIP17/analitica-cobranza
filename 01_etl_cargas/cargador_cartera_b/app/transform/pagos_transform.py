import pandas as pd
from typing import Tuple, List
from app.validation.header_normalizer import normalize
from app.models.canonical import PAGO_COLS
from app.transform.utils import strip_str, to_int, to_float, to_date, normalize_doc, select_and_order

def _map_headers(df: pd.DataFrame, req_map: dict) -> pd.DataFrame:
    from app.validation.header_normalizer import normalize
    norm_cols = {normalize(c): c for c in df.columns if isinstance(c, str)}
    mapped = {}
    for canon, aliases in req_map.items():
        candidates = [normalize(canon)] + [normalize(a) for a in (aliases or [])]
        found = next((norm_cols[a] for a in candidates if a in norm_cols), None)
        if found:
            mapped[found] = canon
    return df.rename(columns=mapped)

def transform_pagos(xls: pd.ExcelFile, spec: dict) -> Tuple[pd.DataFrame, List[str]]:
    warnings: List[str] = []
    sheets = spec.get("sheets", {})
    act_alias = [normalize(a) for a in sheets["ACTIVA"]["aliases"]]
    act_name = next((n for n in xls.sheet_names if normalize(n) in act_alias), None)

    if not act_name:
        warnings.append("No se encontró hoja ACTIVA de Pagos.")
        return pd.DataFrame(columns=PAGO_COLS), warnings

    raw = pd.read_excel(xls, sheet_name=act_name)
    df_m = _map_headers(raw, sheets["ACTIVA"]["required_headers"])

    df = pd.DataFrame({
        "documento": df_m.get("nro_documento", pd.Series()).map(normalize_doc),
        "cuenta": df_m.get("cuenta_bt").map(strip_str),
        "operacion": df_m.get("operacion").map(strip_str),
        "fecha_pago": df_m.get("fecha_pago").map(to_date),
        "capital": df_m.get("capital").map(to_float),
        "interes": df_m.get("interes").map(to_float),
        "mora": df_m.get("mora").map(to_float),
        "comision": df_m.get("comision").map(to_float),
        "otros_pagos": df_m.get("otros_pagos").map(to_float),
        "total_pagos": df_m.get("total_pagos").map(to_float),
        "moneda": df_m.get("moneda").map(strip_str),
        "referencia": (df_m.get("trx_numero") or df_m.get("trx_relacion") or df_m.get("referencia")),
        "tipo_pagos": df_m.get("tipo_pagos").map(strip_str),
        "solarizado": df_m.get("solarizado").map(to_float),
        "dias_pago": df_m.get("dias_pago").map(to_int),
    })

    df = select_and_order(df, PAGO_COLS).dropna(subset=["documento","cuenta","fecha_pago"], how="any").reset_index(drop=True)
    return df, warnings
