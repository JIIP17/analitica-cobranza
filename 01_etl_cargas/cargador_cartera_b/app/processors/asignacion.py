# app/processors/asignacion.py

import os
import pandas as pd
from typing import Dict, List, TypedDict, Optional, Tuple
from app.validation.header_normalizer import normalize
from app.business.asignacion_rules import load_asignacion_df, transform_asignacion_deudor, load_sheet_df, limpiar_documento_texto, normaliza_celular, normaliza_email
from app.db.upsert_deudor import upsert_deudor
from app.db.upsert_obligacion import upsert_obligaciones_and_flag_missing
from app.db.upsert_telefono import upsert_telefonos_batch
from app.db.upsert_correo import upsert_correos_batch
from app.processors.ivr_proveedor_ivr1 import run_ivr_proveedor_ivr1

# (LEGACY) Conteo simple (lo dejamos igual para compatibilidad)
SHEETS_CANON = ["ASIGNACION", "TELEFONO", "CORREO"]

def process_asignacion(xls: pd.ExcelFile, spec: dict) -> Tuple[Dict[str, int], List[dict], List[str]]:
    counts: Dict[str, int] = {}
    row_errors: List[dict] = []
    warnings: List[str] = []

    sheets_spec = spec.get("sheets", {})
    aliases_per_sheet = {
        canon: [normalize(a) for a in sheets_spec.get(canon, {}).get("aliases", [])]
        for canon in sheets_spec.keys()
    }

    for sheet_name in xls.sheet_names:
        n = normalize(sheet_name)
        found = None
        for canon, aliases in aliases_per_sheet.items():
            if n in aliases:
                found = canon
                break
        if found and found in SHEETS_CANON:
            df = pd.read_excel(xls, sheet_name=sheet_name)
            counts[found] = int(len(df))

    for canon in SHEETS_CANON:
        if canon not in counts and sheets_spec.get(canon, {}).get("required", True) is False:
            warnings.append(f"Hoja opcional no presente: {canon}")

    return counts, row_errors, warnings


# ====== Processor oficial (tu lógica) ======
from app.business.asignacion_rules import load_asignacion_df, transform_asignacion_deudor
from app.db.upsert_deudor import upsert_deudor
from app.db.upsert_obligacion import upsert_obligaciones_and_flag_missing

class AsignacionResult(TypedDict, total=False):
    counts: Dict[str, int]
    warnings: List[str]
    artifacts: Dict[str, str]
    df_deudor: pd.DataFrame      # tipo_doc, documento, razon_social, sexo, IdDeudor
    df_full: pd.DataFrame        # TODO: original + transformadas + IdDeudor + idObligacion

def _ensure_out_dir(out_dir: str) -> str:
    out = out_dir or "/out"
    os.makedirs(out, exist_ok=True)
    return out

def _save_excel(df: pd.DataFrame, out_dir: str, filename: str) -> str:
    path = os.path.join(_ensure_out_dir(out_dir), filename)
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="ASIGNACION")
    return path

def _alarma_fecha_proceso(df_raw: pd.DataFrame, fecha_esperada: Optional[str]) -> List[str]:
    """Compara la `Fecha Proceso` del archivo contra la fecha que anuncia su nombre.

    CARTERA_B Activa se carga A DIARIO y el nombre del archivo trae la fecha. Si se carga el de
    otro dia -- un rename mal hecho, o un archivo viejo que quedo en Downloads -- hoy no
    lo nota nadie: la corrida sale en verde igual. Con una ventana de 14 dias de mora,
    cargar el dia equivocado mueve clientes de tramo. Esto lo deja escrito en result.json.
    No aborta: solo avisa. (Equipo 2026-09-16)
    """
    avisos: List[str] = []
    if "fecha_proceso" not in df_raw.columns:
        return ["[fecha] El archivo no trae columna `Fecha Proceso`: no se pudo verificar."]

    # format="mixed" es obligatorio: sin el, pandas 2.x deduce UN formato de la primera
    # fila y manda a NaT todo lo que no calce. Justo el caso de un archivo con fechas
    # mezcladas -- el que esta alarma existe para detectar -- quedaria invisible.
    serie = df_raw["fecha_proceso"]
    try:
        parsed = pd.to_datetime(serie, errors="coerce", format="mixed", dayfirst=True)
    except (TypeError, ValueError):
        parsed = pd.to_datetime(serie, errors="coerce", dayfirst=True)

    n_total = int(len(serie))
    n_nat = int(parsed.isna().sum())
    if n_total and n_nat and n_nat / n_total > 0.10:
        avisos.append(
            "[fecha] {} de {} filas tienen `Fecha Proceso` ilegible. Revisa el formato.".format(n_nat, n_total)
        )

    fechas = parsed.dt.date.dropna().unique()
    if len(fechas) == 0:
        return avisos + ["[fecha] `Fecha Proceso` vacia o ilegible en todo el archivo: no se pudo verificar."]
    if len(fechas) > 1:
        avisos.append(
            "[fecha] El archivo trae {} fechas de proceso distintas ({}). Normalmente es una sola.".format(
                len(fechas), ", ".join(str(f) for f in sorted(fechas)[:5]))
        )
    if fecha_esperada:
        try:
            esperada = pd.to_datetime(fecha_esperada).date()
        except Exception:
            esperada = None
        if esperada is not None and esperada not in set(fechas):
            avisos.append(
                "[fecha] ATENCION: el nombre del archivo dice {} pero su `Fecha Proceso` es {}. "
                "Verifica que sea el archivo del dia antes de dar la carga por buena.".format(
                    esperada, ", ".join(str(f) for f in sorted(fechas)))
            )
    return avisos


def process_asignacion_full(
    xls: pd.ExcelFile,
    spec: dict,
    *,
    campana_id: Optional[int] = None,
    out_dir: Optional[str] = None,
    ingresado_por: int = 1,
    fecha_esperada: Optional[str] = None,
) -> AsignacionResult:
    warnings: List[str] = []
    if campana_id is None:
        v = os.getenv("CAMPANA_ID")
        if v and v.isdigit(): campana_id = int(v)
    if campana_id is None:
        raise RuntimeError("campana_id es requerido (pásalo como parámetro o define ENV CAMPANA_ID).")

    # === 1) ASIGNACION → Deudor + Obligación
    df_raw = load_asignacion_df(xls)
    warnings.extend(_alarma_fecha_proceso(df_raw, fecha_esperada))
    df_deudor_base, df_full = transform_asignacion_deudor(df_raw)
    df_upserted = upsert_deudor(df_deudor_base, ingresado_por=ingresado_por)
    df_full = df_full.merge(df_upserted[["documento", "IdDeudor"]], on="documento", how="left")

    df_full, stats_obl, retired_count = upsert_obligaciones_and_flag_missing(
        df_full,
        campana_id=campana_id,
        defaults={"Gestor_id": 0, "Operador_id": 216, "activo": 1, "retirado": 0},
    )
    cols = [c for c in df_full.columns if c not in ("IdDeudor", "idObligacion")] + ["IdDeudor", "idObligacion"]
    df_full = df_full[cols]

    # artefacto principal
    excel_asig = _save_excel(df_full, out_dir or "/out", "asignacion_upsert.xlsx")

    counts = {
        "deudor_transform": int(len(df_deudor_base)),
        "deudor_upserted": int(len(df_upserted)),
        "oblig_upserted": int(stats_obl.get("oblig_upserted", 0)),
        "oblig_retired": int(retired_count),
    }

    # === 2) TELÉFONO (opcional)
    df_tel = load_sheet_df(xls, "TELEFONO")
    tel_upserted = 0
    tel_missing = pd.DataFrame()
    tel_invalid = pd.DataFrame()
    if df_tel is None:
        warnings.append("Hoja TELEFONO no presente; se omite.")
    else:
        # limpiar documento y conservar texto
        df_tel["nro_documento"] = df_tel.get("nro_documento").map(limpiar_documento_texto)
        # join para traer IdDeudor
        tel_join = df_tel.merge(
            df_full[["nro_documento","IdDeudor"]].drop_duplicates(),
            on="nro_documento", how="left"
        )
        # normalizar celulares y filtrar válidos
        tel_join["numero_norm"] = tel_join.get("nro_telefono").map(normaliza_celular)
        tel_valid = tel_join[(tel_join["IdDeudor"].notna()) & (tel_join["numero_norm"].notna())].copy()
        tel_missing = tel_join[tel_join["IdDeudor"].isna()].copy()
        tel_invalid = tel_join[(tel_join["IdDeudor"].notna()) & (tel_join["numero_norm"].isna())].copy()

        if not tel_valid.empty:
            df_up = pd.DataFrame({
                "Deudor_id": tel_valid["IdDeudor"].astype(int),
                "numero": tel_valid["numero_norm"],
                "observacion": tel_valid.get("tipo_telefono"),
            })
            tel_upserted, tel_with_id = upsert_telefonos_batch(df_up)
            counts["tel_upserted"] = tel_upserted
        else:
            counts["tel_upserted"] = 0

        # exportar rechazados
        if not tel_missing.empty:
            _save_excel(tel_missing, out_dir or "/out", "telefonos_sin_deudor.xlsx")
        if not tel_invalid.empty:
            _save_excel(tel_invalid, out_dir or "/out", "telefonos_invalidos.xlsx")

    # === 3) CORREO (opcional)
    df_mail = load_sheet_df(xls, "CORREO")
    mail_upserted = 0
    mail_missing = pd.DataFrame()
    mail_invalid = pd.DataFrame()
    if df_mail is None:
        warnings.append("Hoja CORREO no presente; se omite.")
    else:
        df_mail["nro_documento"] = df_mail.get("nro_documento").map(limpiar_documento_texto)
        mail_join = df_mail.merge(
            df_full[["nro_documento","IdDeudor"]].drop_duplicates(),
            on="nro_documento", how="left"
        )
        # normalizar emails
        mail_join["mail_norm"] = mail_join.get("correo_electronico").map(normaliza_email)
        mail_valid = mail_join[(mail_join["IdDeudor"].notna()) & (mail_join["mail_norm"].notna())].copy()
        mail_missing = mail_join[mail_join["IdDeudor"].isna()].copy()
        mail_invalid = mail_join[(mail_join["IdDeudor"].notna()) & (mail_join["mail_norm"].isna())].copy()

        if not mail_valid.empty:
            df_up = pd.DataFrame({
                "Deudor_id": mail_valid["IdDeudor"].astype(int),
                "direccion_correo": mail_valid["mail_norm"],
                "solicitud_credito": 1,
                "tipo": "ASIGNACION",
                "origen": "BANCO CARTERA_B",
                "ingresado_por": 1,
            })
            mail_upserted, mail_with_id = upsert_correos_batch(df_up)
            counts["mail_upserted"] = mail_upserted
        else:
            counts["mail_upserted"] = 0

        if not mail_missing.empty:
            _save_excel(mail_missing, out_dir or "/out", "correos_sin_deudor.xlsx")
        if not mail_invalid.empty:
            _save_excel(mail_invalid, out_dir or "/out", "correos_invalidos.xlsx")

    artifacts = {
        "asignacion_excel": excel_asig,
    }
    if not tel_missing.empty: artifacts["telefonos_sin_deudor"] = os.path.join(out_dir or "/out", "telefonos_sin_deudor.xlsx")
    if not tel_invalid.empty: artifacts["telefonos_invalidos"] = os.path.join(out_dir or "/out", "telefonos_invalidos.xlsx")
    if not mail_missing.empty: artifacts["correos_sin_deudor"] = os.path.join(out_dir or "/out", "correos_sin_deudor.xlsx")
    if not mail_invalid.empty: artifacts["correos_invalidos"] = os.path.join(out_dir or "/out", "correos_invalidos.xlsx")
    
    try:
        ivr_auto = os.getenv("IVR_PROVEEDOR_IVR1_AUTO","0")
        if ivr_auto == "1":
            ivr_excel = run_ivr_proveedor_ivr1(campana_id, out_dir or "/out")
            artifacts["ivr_proveedor_ivr1"] = ivr_excel
    except Exception as e:
        warnings.append(f"IVR_PROVEEDOR_IVR1 fallo: {e}")

    return AsignacionResult(
        counts=counts,
        warnings=warnings,
        artifacts=artifacts,
        df_deudor=df_upserted,   # (mantenemos por compat)
        df_full=df_full,
    )
