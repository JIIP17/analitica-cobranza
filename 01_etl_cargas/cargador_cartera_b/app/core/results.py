import os, json, csv
from datetime import datetime
from typing import Any, Dict, List, Optional

def now_utc():
    return datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")

def make_result(
    run_id: str,
    proc_type: str,               # "Asignacion" | "Pagos"
    source: Dict[str, Any],       # {"mode":"local"|"s3", "file":"/path" ...} o {"bucket": "...", "key":"..."}
    counts: Dict[str, int],       # {"ASIGNACION": 1234, "TELEFONO": 999, ...}
    warnings: List[str],
    row_errors_count: int,
    out_dir: str,
    extra: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    severity = "OK"
    if row_errors_count > 0:
        severity = "WARN"
    # si en el futuro decides “errores críticos” → severity = "ERROR"

    artifacts = {
        "result_json": os.path.join(out_dir, "result.json").replace("\\", "/"),
        "errors_csv": os.path.join(out_dir, "errors.csv").replace("\\", "/")
    }

    return {
        "run_id": run_id,
        "timestamp_utc": now_utc(),
        "type": proc_type,
        "severity": severity,
        "source": source,
        "counts": counts,
        "warnings": warnings,
        "row_errors": {
            "count": row_errors_count,
            "csv_path": artifacts["errors_csv"]
        },
        "artifacts": artifacts,
        "extra": extra or {}
    }

def write_result_json(result: Dict[str, Any], out_dir: str):
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "result.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    return path

def write_errors_csv(rows: List[Dict[str, Any]], out_dir: str):
    """rows: lista de dicts con el detalle fila a fila (vacía si no hay errores)."""
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "errors.csv")
    if not rows:
        # crear CSV con headers mínimos vacíos para evitar 'archivo no encontrado'
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=["sheet","row","issue","detail"])
            writer.writeheader()
        return path

    # unificar headers
    headers = set()
    for r in rows:
        headers.update(r.keys())
    headers = list(headers)

    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        for r in rows:
            writer.writerow(r)
    return path
