# app/tools/process_asignacion_deudor.py

import argparse, os, json
from app.io.excel_reader import open_excel
from app.io.s3_reader import download_to_temp
from app.config.formats_loader import load_format
from app.processors.asignacion import process_asignacion_full

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file")
    ap.add_argument("--s3-uri")
    ap.add_argument("--region", default=os.getenv("AWS_DEFAULT_REGION"))
    ap.add_argument("--out-dir", default=os.getenv("OUT_DIR", "/out"))
    ap.add_argument("--ingresado-por", type=int, default=1)
    args = ap.parse_args()

    if not args.file and not args.s3_uri:
        print("[ERROR] Debe proporcionar --file o --s3-uri"); return

    temp_path = None
    try:
        if args.s3_uri:
            temp_path, _ = download_to_temp(args.s3_uri, region=args.region)
            path = temp_path
        else:
            path = args.file

        xls = open_excel(path, step_password=os.getenv("STEP_PASSWORD"), env_password_pattern=os.getenv("EXCEL_PASSWORD_PATTERN"), allow_empty=True)
        spec = load_format("asignacion")

        res = process_asignacion_full(
            xls,
            spec,
            out_dir=args.out_dir,
            ingresado_por=args.ingresado_por,
        )

        print(json.dumps({
            "counts": res["counts"],
            "warnings": res.get("warnings", []),
            "artifacts": res.get("artifacts", {}),
        }, ensure_ascii=False, indent=2))

    finally:
        if temp_path and os.path.isfile(temp_path):
            try: os.remove(temp_path)
            except: pass

if __name__ == "__main__":
    main()
