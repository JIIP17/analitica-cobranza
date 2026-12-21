import os, sys, json
from datetime import datetime
import pandas as pd

from app.config.formats_loader import load_format
from app.validation.header_normalizer import normalize
from app.io.excel_reader import open_excel
from app.io.s3_reader import download_to_temp
from app.core.errors import ExcelFileNotFound, ExcelDecryptError, ExcelOpenError, S3ReadError
from app.core.results import make_result, write_result_json, write_errors_csv

# Procesadores
from app.processors.asignacion import process_asignacion_full
from app.processors.pagos import process_pagos
from app.processors.ivr_proveedor_ivr1 import run_ivr_proveedor_ivr1
from app.processors.dataset_deudas import build_dataset_deudas
from app.processors.correo_masivo import run_correo_masivo

def validate_minimal(xls: pd.ExcelFile, spec: dict) -> (bool, list):
    msgs, ok = [], True
    sheets_spec = spec.get("sheets", {})
    for sheet_canonico, sheet_def in sheets_spec.items():
        required = sheet_def.get("required", True)
        aliases = [normalize(a) for a in sheet_def.get("aliases", [])]
        present = any(normalize(n) in aliases for n in xls.sheet_names)
        if required and not present:
            ok = False
            msgs.append(f"Hoja requerida ausente: {sheet_canonico}")
    return ok, msgs


def main():
    run_id = datetime.utcnow().strftime("%Y%m%dT%H%M%S%fZ")

    # === 1) STEP_INPUT
    step_input_raw = os.getenv("STEP_INPUT", "{}")
    try:
        step_input = json.loads(step_input_raw)
    except json.JSONDecodeError:
        print("[ERROR] STEP_INPUT no es JSON válido", file=sys.stderr)
        sys.exit(2)

    tipo = step_input.get("type")
    bucket = step_input.get("bucket")
    key = step_input.get("key")
    campana_id = step_input.get("CAMPANA_ID") or os.getenv("CAMPANA_ID")
    out_dir = os.getenv("OUT_DIR", "/out")

    print(f"[INFO] Cargador-cartera_b iniciado. run_id={run_id}")
    print(f"[INFO] STEP_INPUT: {json.dumps(step_input, ensure_ascii=False)}")

    temp_path, meta_pwd, tag_pwd = None, None, None
    source_info, warnings, row_errors, artifacts = {}, [], [], {}

    try:
        # 🚩 Procesos sin archivo
        if tipo in ("IVR_PROVEEDOR_IVR1", "DatasetDeudas", "CorreoMasivo"):
            if not campana_id:
                print(f"[ERROR] CAMPANA_ID es requerido en {tipo}", file=sys.stderr)
                sys.exit(12)

            if tipo == "IVR_PROVEEDOR_IVR1":
                out_path = run_ivr_proveedor_ivr1(int(campana_id), out_dir)
            elif tipo == "DatasetDeudas":
                out_path = build_dataset_deudas(int(campana_id), out_dir)
            else:  # CorreoMasivo
                out_path = run_correo_masivo(int(campana_id), out_dir)

            result = {
                "run_id": run_id,
                "status": "OK",
                "CAMPANA_ID": int(campana_id),
                "artifact": out_path
            }
            print(json.dumps(result, indent=2, ensure_ascii=False))
            sys.exit(0)

        # 🚩 Procesos con archivo
        if not bucket or not key:
            print("[ERROR] Falta bucket/key en STEP_INPUT", file=sys.stderr)
            sys.exit(1)

        s3_uri = f"s3://{bucket}/{key}"
        temp_path, info = download_to_temp(s3_uri, region=os.getenv("AWS_DEFAULT_REGION"))
        meta_pwd = info.get("meta_password")
        tag_pwd = info.get("tag_password")
        target_path = temp_path
        source_info = {"mode": "s3", "bucket": bucket, "key": key}

        env_pattern = os.getenv("EXCEL_PASSWORD_PATTERN")
        step_pwd = step_input.get("config", {}).get("password") or os.getenv("STEP_PASSWORD")
        if not os.getenv("EXCEL_PASSWORD") and not step_pwd:
            step_pwd = meta_pwd or tag_pwd

        xls = open_excel(target_path, step_password=step_pwd,
                         env_password_pattern=env_pattern, allow_empty=True)

        fmt_name = "asignacion" if tipo == "Asignacion" else "pagos"
        spec = load_format(fmt_name)
        ok, vmsgs = validate_minimal(xls, spec)
        warnings.extend(vmsgs)

        if tipo == "Asignacion":
            if not campana_id:
                print("[ERROR] CAMPANA_ID es requerido en Asignacion", file=sys.stderr)
                sys.exit(2)

            res = process_asignacion_full(
                xls, spec,
                campana_id=int(campana_id),
                out_dir=out_dir,
                ingresado_por=1
            )
            counts = res["counts"]
            warnings.extend(res.get("warnings", []))
            artifacts = res.get("artifacts", {})

            if os.getenv("IVR_PROVEEDOR_IVR1_AUTO", "0") == "1":
                try:
                    ivr_artifact = run_ivr_proveedor_ivr1(int(campana_id), out_dir)
                    warnings.append(f"IVR_PROVEEDOR_IVR1 ejecutado automáticamente → {ivr_artifact}")
                except Exception as e:
                    warnings.append(f"[IVR_PROVEEDOR_IVR1_AUTO] Error: {str(e)}")

        elif tipo == "Pagos":
            counts, row_errors, p_warnings = process_pagos(xls, spec)
            warnings.extend(p_warnings)

        else:
            print(f"[ERROR] Tipo no soportado: {tipo}", file=sys.stderr)
            sys.exit(3)

        result = make_result(
            run_id=run_id,
            proc_type=tipo,
            source=source_info,
            counts=counts,
            warnings=warnings,
            row_errors_count=len(row_errors),
            out_dir=out_dir,
            extra={
                "pwd_from": "env" if os.getenv("EXCEL_PASSWORD")
                             else ("hint" if (meta_pwd or tag_pwd)
                                   else ("step" if step_pwd
                                         else ("pattern" if env_pattern else "none"))),
                "artifacts": artifacts
            }
        )

        write_errors_csv(row_errors, out_dir)
        write_result_json(result, out_dir)

        print(json.dumps(result, ensure_ascii=False, indent=2))

        if not ok:
            sys.exit(3)
        if len(row_errors) > 0:
            sys.exit(10)
        sys.exit(0)

    except S3ReadError as e:
        print(f"[ERROR] {e}", file=sys.stderr); sys.exit(7)
    except ExcelFileNotFound as e:
        print(f"[ERROR] {e}", file=sys.stderr); sys.exit(4)
    except ExcelDecryptError as e:
        print(f"[ERROR] {e}", file=sys.stderr); sys.exit(5)
    except ExcelOpenError as e:
        print(f"[ERROR] {e}", file=sys.stderr); sys.exit(6)
    finally:
        if temp_path and os.path.isfile(temp_path):
            try:
                os.remove(temp_path)
            except: pass


if __name__ == "__main__":
    main()
