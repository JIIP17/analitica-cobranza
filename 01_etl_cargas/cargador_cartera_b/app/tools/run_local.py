import argparse, os, json, re, sys
import pandas as pd
from datetime import datetime

from app.config.formats_loader import load_format
from app.validation.header_normalizer import normalize
from app.io.excel_reader import open_excel
from app.io.s3_reader import download_to_temp
from app.core.errors import ExcelFileNotFound, ExcelDecryptError, ExcelOpenError, S3ReadError
from app.core.results import make_result, write_result_json, write_errors_csv

# Procesadores
from app.processors.asignacion import process_asignacion_full
from app.db.campana import resolver_campana, CampanaError
from app.processors.pagos import process_pagos
from app.processors.ivr_proveedor_ivr1 import run_ivr_proveedor_ivr1
from app.processors.dataset_deudas import build_dataset_deudas
from app.processors.correo_masivo import run_correo_masivo

def validate_minimal(xls: pd.ExcelFile, spec: dict) -> (bool, list):
    """Valida que al menos existan las hojas requeridas."""
    msgs = []
    ok = True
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
    ap = argparse.ArgumentParser()
    ap.add_argument("--type", required=True,
                    choices=["Asignacion", "Pagos", "IVR_PROVEEDOR_IVR1", "DatasetDeudas", "CorreoMasivo"])
    ap.add_argument("--file", help="Ruta local del .xlsx (si aplica)")
    ap.add_argument("--s3-uri", help="s3://bucket/key del .xlsx (si aplica)")
    ap.add_argument("--region", help="AWS region", default=os.getenv("AWS_DEFAULT_REGION"))
    ap.add_argument("--step-password", help="Password puntual (simula STEP_INPUT.config.password)")
    ap.add_argument("--out-dir", help="Directorio de salida", default=os.getenv("OUT_DIR", "/out"))
    ap.add_argument("--campana-id", type=int,
                    help="Campana_id (si se omite se usa ENV CAMPANA_ID)")
    args = ap.parse_args()

    proc_type = args.type
    temp_path = None
    meta_pwd, tag_pwd = None, None
    source_info = {}
    warnings, row_errors, artifacts = [], [], {}

    try:
        # 🚩 Procesos que NO requieren archivo
        if proc_type in ("IVR_PROVEEDOR_IVR1", "DatasetDeudas","CorreoMasivo"):
            campana_id = args.campana_id or os.getenv("CAMPANA_ID")
            if not campana_id:
                print(f"[ERROR] CAMPANA_ID es requerido en {proc_type}")
                sys.exit(12)

            if proc_type == "IVR_PROVEEDOR_IVR1":
                out_path = run_ivr_proveedor_ivr1(int(campana_id), args.out_dir)
            elif proc_type == "DatasetDeudas":
                out_path = build_dataset_deudas(int(campana_id), args.out_dir)
            else:  # CorreoMasivo
                out_path = run_correo_masivo(int(campana_id), args.out_dir)

            result = {
                "status": "OK",
                "CAMPANA_ID": int(campana_id),
                "artifact": out_path
            }
            print(json.dumps(result, indent=2, ensure_ascii=False))
            sys.exit(0)

        # 🚩 Procesos que SÍ requieren archivo
        if not args.file and not args.s3_uri:
            print("[ERROR] Debe proporcionar --file o --s3-uri")
            sys.exit(1)

        # === 1) Obtener archivo
        if args.s3_uri:
            temp_path, info = download_to_temp(args.s3_uri, region=args.region)
            meta_pwd = info.get("meta_password")
            tag_pwd = info.get("tag_password")
            target_path = temp_path
            source_info = {"mode": "s3", "bucket": info["bucket"], "key": info["key"]}
        else:
            target_path = args.file
            source_info = {"mode": "local", "file": target_path}

        # === 2) Resolver password
        env_pattern = os.getenv("EXCEL_PASSWORD_PATTERN")
        step_pwd = args.step_password or os.getenv("STEP_PASSWORD")
        if not os.getenv("EXCEL_PASSWORD") and not step_pwd:
            step_pwd = meta_pwd or tag_pwd

        # === 3) Abrir Excel
        xls = open_excel(target_path, step_password=step_pwd,
                         env_password_pattern=env_pattern, allow_empty=True)

        # === 4) Cargar spec + validación mínima
        fmt_name = "asignacion" if proc_type == "Asignacion" else "pagos"
        spec = load_format(fmt_name)
        ok, vmsgs = validate_minimal(xls, spec)
        warnings.extend(vmsgs)

        # === 5) Despachar procesador
        if proc_type == "Asignacion":
            # La campana ya no es un dato que se cree a ciegas. Si no se pasa, se resuelve
            # desde la BD; si se pasa y no es la activa, se ABORTA. Cargar en la campana
            # equivocada mezcla meses y el upsert puede retirar obligaciones vivas.
            _c = args.campana_id or os.getenv("CAMPANA_ID") or ""
            _c = str(_c).strip()
            campana_pedida = int(_c) if _c.isdigit() and int(_c) > 0 else None
            cartera_id = int(os.getenv("CARTERA_ID", "44"))
            try:
                campana_id, _avisos = resolver_campana(cartera_id, campana_pedida)
            except CampanaError as e:
                print("[ERROR] {}".format(e))
                sys.exit(6)
            except Exception as e:
                print("[ERROR] No se pudo verificar la campana contra la BD: {}".format(e))
                sys.exit(6)
            warnings.extend(_avisos)
            print("  Campana destino: {} (cartera {})".format(campana_id, cartera_id), flush=True)

            # La fecha que anuncia el nombre del archivo, para contrastarla contra la
            # `Fecha Proceso` de adentro. Acepta "Activa_20260916.xlsx" y el nombre
            # original del banco ("... Activa 20260916_EMPRESA.xlsx").
            fecha_esperada = None
            if args.file:
                _m = re.search(r"(20\d{2})[-_ ]?(\d{2})[-_ ]?(\d{2})", os.path.basename(args.file))
                if _m:
                    fecha_esperada = "-".join(_m.groups())

            res = process_asignacion_full(
                xls, spec,
                campana_id=int(campana_id),
                out_dir=args.out_dir,
                ingresado_por=1,
                fecha_esperada=fecha_esperada,
            )
            counts = res["counts"]
            warnings.extend(res.get("warnings", []))
            artifacts = res.get("artifacts", {})

            # Hook: auto IVR si corresponde
            if os.getenv("IVR_PROVEEDOR_IVR1_AUTO", "0") == "1":
                try:
                    ivr_artifact = run_ivr_proveedor_ivr1(int(campana_id), args.out_dir)
                    warnings.append(f"IVR_PROVEEDOR_IVR1 ejecutado automáticamente → {ivr_artifact}")
                except Exception as e:
                    warnings.append(f"[IVR_PROVEEDOR_IVR1_AUTO] Error: {str(e)}")

        elif proc_type == "Pagos":
            counts, row_errors, p_warnings = process_pagos(xls, spec)
            warnings.extend(p_warnings)

        # === 6) Preparar artefactos comunes
        run_id = datetime.utcnow().strftime("%Y%m%dT%H%M%S%fZ")
        result = make_result(
            run_id=run_id,
            proc_type=proc_type,
            source=source_info,
            counts=counts,
            warnings=warnings,
            row_errors_count=len(row_errors),
            out_dir=args.out_dir,
            extra={
                "pwd_from": "env" if os.getenv("EXCEL_PASSWORD")
                             else ("hint" if (meta_pwd or tag_pwd)
                                   else ("step" if args.step_password
                                         else ("pattern" if env_pattern else "none"))),
                "artifacts": artifacts,
                "campana_id": (int(campana_id) if proc_type == "Asignacion" else None),
            }
        )

        # === 7) Guardar artefactos
        write_errors_csv(row_errors, args.out_dir)
        write_result_json(result, args.out_dir)

        # === 8) Salida bonita
        print(json.dumps(result, ensure_ascii=False, indent=2))

        # === 9) Exit codes
        if not ok:
            sys.exit(3)
        if len(row_errors) > 0:
            sys.exit(10)
        sys.exit(0)

    except S3ReadError as e:
        print(f"[ERROR] {e}"); sys.exit(7)
    except ExcelFileNotFound as e:
        print(f"[ERROR] {e}"); sys.exit(4)
    except ExcelDecryptError as e:
        print(f"[ERROR] {e}"); sys.exit(5)
    except ExcelOpenError as e:
        print(f"[ERROR] {e}"); sys.exit(6)
    finally:
        if temp_path and os.path.isfile(temp_path):
            try:
                os.remove(temp_path)
            except:
                pass


if __name__ == "__main__":
    main()
