import argparse, os
import pandas as pd

from app.config.formats_loader import load_format
from app.validation.header_normalizer import normalize
from app.io.excel_reader import open_excel
from app.io.s3_reader import download_to_temp
from app.core.errors import ExcelFileNotFound, ExcelDecryptError, ExcelOpenError, S3ReadError

def find_target_sheet(excel, sheet_spec: dict):
    aliases = [normalize(a) for a in sheet_spec.get("aliases", [])]
    for sheet_name in excel.sheet_names:
        if normalize(sheet_name) in aliases:
            return sheet_name
    return None

def validate_headers(df: pd.DataFrame, required_map: dict) -> list:
    cols_norm = {normalize(c): c for c in df.columns if isinstance(c, str)}
    missing = []
    for canonico, sinonimos in required_map.items():
        needed = [normalize(x) for x in ([canonico] + (sinonimos or []))]
        if not any(n in cols_norm for n in needed):
            missing.append(canonico)
    return missing

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--type", required=True, choices=["Asignacion","Pagos"], help="Tipo de archivo a validar")
    ap.add_argument("--file", help="Ruta del .xlsx local")
    ap.add_argument("--s3-uri", help="s3://bucket/key del .xlsx")
    ap.add_argument("--region", help="AWS region (ej. us-east-1)")
    ap.add_argument("--step-password", help="Password puntual (simula STEP_INPUT.config.password)", default=None)
    args = ap.parse_args()

    if not args.file and not args.s3_uri:
        print("[ERROR] Debe proporcionar --file o --s3-uri")
        exit(1)

    temp_path = None
    meta_pwd = None
    tag_pwd = None
    try:
        if args.s3_uri:
            temp_path, info = download_to_temp(args.s3_uri, region=args.region)
            meta_pwd = info.get("meta_password")
            tag_pwd = info.get("tag_password")
            target_path = temp_path
        else:
            target_path = args.file

        env_pattern = os.getenv("EXCEL_PASSWORD_PATTERN")
        step_pwd = args.step_password or os.getenv("STEP_PASSWORD")

        # Si no hay EXCEL_PASSWORD ni STEP_PASSWORD explícitos, usar meta/tag como candidato
        if not os.getenv("EXCEL_PASSWORD") and not step_pwd:
            step_pwd = meta_pwd or tag_pwd

        xls = open_excel(target_path, step_password=step_pwd, env_password_pattern=env_pattern, allow_empty=True)
    except S3ReadError as e:
        print(f"[ERROR] {e}"); exit(7)
    except ExcelFileNotFound as e:
        print(f"[ERROR] {e}"); exit(4)
    except ExcelDecryptError as e:
        print(f"[ERROR] {e}  Sugerencia: EXCEL_PASSWORD (Secret), --step-password, metadata/tag S3, o patrón EXCEL_PASSWORD_PATTERN."); exit(5)
    except ExcelOpenError as e:
        print(f"[ERROR] {e}"); exit(6)
    finally:
        if temp_path and os.path.isfile(temp_path):
            try: os.remove(temp_path)
            except: pass

    fmt_name = "asignacion" if args.type == "Asignacion" else "pagos"
    spec = load_format(fmt_name)

    sheets_spec = spec.get("sheets", {})
    all_missing = {}
    found_any = False

    for sheet_canonico, sheet_def in sheets_spec.items():
        required = sheet_def.get("required", True)
        target = find_target_sheet(xls, sheet_def)

        if target is None:
            if required:
                all_missing[sheet_canonico] = "__missing_sheet__"
            else:
                print(f"[WARN] Hoja opcional ausente: {sheet_canonico}")
            continue

        found_any = True
        df = pd.read_excel(xls, sheet_name=target, nrows=1)
        required_map = sheet_def.get("required_headers", {}) or {}
        missing_cols = validate_headers(df, required_map)
        if missing_cols:
            if required:
                all_missing[sheet_canonico] = missing_cols
            else:
                print(f"[WARN] Hoja opcional {sheet_canonico} con columnas faltantes: {missing_cols}")

    if not found_any:
        print(f"[ERROR] No se detectaron hojas esperadas para {args.type}. Revise aliases en YAML.")
        exit(2)

    if any(v for v in all_missing.values()):
        print("[VALIDATION] Hay faltantes de esquema:")
        for hoja, faltantes in all_missing.items():
            if faltantes == "__missing_sheet__":
                print(f"  - Hoja requerida ausente: {hoja}")
            else:
                print(f"  - Hoja {hoja}: faltan columnas {faltantes}")
        exit(3)
    else:
        print("[VALIDATION] OK: Hojas y encabezados requeridos encontrados.")

if __name__ == "__main__":
    main()
