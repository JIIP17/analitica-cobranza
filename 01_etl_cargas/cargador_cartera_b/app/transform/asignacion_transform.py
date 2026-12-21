import pandas as pd
from typing import Dict, Tuple, List
from app.validation.header_normalizer import normalize
from app.models.canonical import DEUDOR_COLS, OBLIGACION_COLS, TELEFONO_COLS, CORREO_COLS
from app.transform.utils import strip_str, to_int, to_float, to_date, normalize_doc, select_and_order

def _map_headers(df: pd.DataFrame, req_map: dict) -> pd.DataFrame:
    """
    req_map: {canonico: [sinonimos...]}
    Mapea la primer columna encontrada (por normalización) al nombre canónico.
    """
    norm_cols = {normalize(c): c for c in df.columns if isinstance(c, str)}
    mapped = {}
    for canon, aliases in req_map.items():
        candidates = [normalize(canon)] + [normalize(a) for a in (aliases or [])]
        found = next((norm_cols[a] for a in candidates if a in norm_cols), None)
        if found:
            mapped[found] = canon
    return df.rename(columns=mapped)

def transform_asignacion(xls: pd.ExcelFile, spec: dict) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, List[str]]:
    """
    Devuelve (df_deudor, df_obligacion, df_telefonos, warnings).
    CORREO se retorna por separado con otra función para simetría.
    """
    warnings: List[str] = []
    sheets = spec.get("sheets", {})

    # ASIGNACION
    asig_alias = [normalize(a) for a in sheets["ASIGNACION"]["aliases"]]
    asig_name = next((n for n in xls.sheet_names if normalize(n) in asig_alias), None)
    df_asig = pd.DataFrame()
    if asig_name:
        raw_asig = pd.read_excel(xls, sheet_name=asig_name)
        df_asig = _map_headers(raw_asig, sheets["ASIGNACION"]["required_headers"])
        # Campos canónicos mínimos para deudor y obligación
        df_deudor = pd.DataFrame({
            "documento": df_asig.get("nro_documento", pd.Series()).map(normalize_doc),
            "tipo_documento": df_asig.get("tipo_documento"),
            "nombre": df_asig.get("nombre_cliente").map(strip_str),
            "genero": df_asig.get("genero"),
            "segmento_sbs": df_asig.get("segmento_sbs"),
            "calif_sbs_envio": df_asig.get("calif_sbs_envio"),
            "calif_interna_envio": df_asig.get("calif_interna_envio"),
        })
        df_deudor = select_and_order(df_deudor, DEUDOR_COLS).drop_duplicates(subset=["documento"]).reset_index(drop=True)

        df_obl = pd.DataFrame({
            "documento": df_asig.get("nro_documento", pd.Series()).map(normalize_doc),
            "cuenta": df_asig.get("cuenta").map(strip_str),
            "operacion": df_asig.get("operacion").map(strip_str),
            "producto": df_asig.get("producto").map(strip_str),
            "grupo_producto": df_asig.get("grupo_producto").map(strip_str),
            "moneda": df_asig.get("moneda").map(strip_str),
            "monto_desembolsado": df_asig.get("monto_desembolsado").map(to_float),
            "saldo_capital_mo": df_asig.get("saldo_capital_actual_mo").map(to_float),
            "saldo_capital_mn": df_asig.get("saldo_capital_actual_mn").map(to_float),
            "cuotas_vencidas": df_asig.get("cuotas_vencidas").map(to_int),
            "monto_total_cuotas_vencidas": df_asig.get("monto_total_cuotas_vencidas").map(to_float),
            "dias_mora": df_asig.get("dias_mora").map(to_int),
            "fecha_vencimiento": df_asig.get("fecha_vencimiento").map(to_date),
            "fecha_asignacion": df_asig.get("fecha_asignacion").map(to_date),
            "total_deuda": df_asig.get("total_deuda").map(to_float),
            "total_deuda_solarizado": df_asig.get("total_deuda_solarizado").map(to_float),
            "prioridad_gestion": df_asig.get("prioridad_gestion").map(strip_str),
            "ciclo_mora_asignacion": df_asig.get("ciclo_mora_asignacion").map(strip_str),
        })
        df_obl = select_and_order(df_obl, OBLIGACION_COLS).dropna(subset=["documento","cuenta"], how="any").reset_index(drop=True)
    else:
        warnings.append("Hoja ASIGNACION no encontrada; no se generarán deudor/obligación.")
        df_deudor = pd.DataFrame(columns=DEUDOR_COLS)
        df_obl = pd.DataFrame(columns=OBLIGACION_COLS)

    # TELEFONO
    df_tel = pd.DataFrame(columns=TELEFONO_COLS)
    if "TELEFONO" in sheets:
        tel_alias = [normalize(a) for a in sheets["TELEFONO"]["aliases"]]
        tel_name = next((n for n in xls.sheet_names if normalize(n) in tel_alias), None)
        if tel_name:
            raw_tel = pd.read_excel(xls, sheet_name=tel_name)
            df_tel_m = _map_headers(raw_tel, sheets["TELEFONO"]["required_headers"])
            df_tel = pd.DataFrame({
                "documento": df_tel_m.get("nro_documento", pd.Series()).map(normalize_doc),
                "cuenta": df_tel_m.get("cuenta").map(strip_str),
                "asignacion": df_tel_m.get("asignacion").map(strip_str),
                "nro_telefono": df_tel_m.get("nro_telefono").map(strip_str),
                "tipo_telefono": df_tel_m.get("tipo_telefono").map(strip_str),
                "tipo_numero": df_tel_m.get("tipo_numero").map(strip_str),
                "secuencia": df_tel_m.get("secuencia").map(to_int),
            })
            df_tel = select_and_order(df_tel, TELEFONO_COLS)
        else:
            warnings.append("Hoja TELEFONO no encontrada (opcional).")

    # CORREO: lo transformamos en módulo separado por simetría
    return df_deudor, df_obl, df_tel, warnings

def transform_correos(xls: pd.ExcelFile, spec: dict) -> (pd.DataFrame, list):
    warnings: List[str] = []
    sheets = spec.get("sheets", {})
    df_cor = pd.DataFrame(columns=CORREO_COLS)
    if "CORREO" in sheets:
        cor_alias = [normalize(a) for a in sheets["CORREO"]["aliases"]]
        cor_name = next((n for n in xls.sheet_names if normalize(n) in cor_alias), None)
        if cor_name:
            raw_cor = pd.read_excel(xls, sheet_name=cor_name)
            df_cor_m = _map_headers(raw_cor, sheets["CORREO"]["required_headers"])
            df_cor = pd.DataFrame({
                "documento": df_cor_m.get("nro_documento", pd.Series()).map(normalize_doc),
                "cuenta": df_cor_m.get("cuenta").map(strip_str),
                "asignacion": df_cor_m.get("asignacion").map(strip_str),
                "correo_electronico": df_cor_m.get("correo_electronico").map(strip_str),
                "secuencia": df_cor_m.get("secuencia").map(to_int),
            })
            df_cor = select_and_order(df_cor, CORREO_COLS)
        else:
            warnings.append("Hoja CORREO no encontrada (opcional).")
    return df_cor, warnings
