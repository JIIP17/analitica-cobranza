import pandas as pd
from typing import Dict, List
from app.validation.header_normalizer import normalize

def process_pagos(xls: pd.ExcelFile, spec: dict) -> (Dict[str, int], List[dict], list):
    counts = {}
    row_errors: List[dict] = []
    warnings: List[str] = []

    sheets_spec = spec.get("sheets", {})
    # en tu YAML la hoja canónica es "ACTIVA" con aliases
    target_aliases = [normalize(a) for a in sheets_spec.get("ACTIVA", {}).get("aliases", [])]

    for sheet_name in xls.sheet_names:
        if normalize(sheet_name) in target_aliases:
            df = pd.read_excel(xls, sheet_name=sheet_name)
            counts["ACTIVA"] = int(len(df))
            break

    if "ACTIVA" not in counts:
        warnings.append("No se encontró la hoja ACTIVA ni sus alias; conteo=0.")

    return counts, row_errors, warnings
