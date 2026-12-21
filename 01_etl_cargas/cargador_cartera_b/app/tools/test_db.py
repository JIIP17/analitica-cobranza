import argparse, sys
from sqlalchemy import text
from app.db.conn import get_write_engine, get_read_engine

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["read","write","both"], default="both")
    args = ap.parse_args()

    try:
        if args.mode in ("write","both"):
            with get_write_engine().connect() as cx:
                v = cx.execute(text("SELECT 1")).scalar()
                print(f"[OK] WRITE SELECT 1 => {v}")
        if args.mode in ("read","both"):
            with get_read_engine().connect() as cx:
                v = cx.execute(text("SELECT 1")).scalar()
                print(f"[OK] READ  SELECT 1 => {v}")
    except Exception as e:
        print(f"[ERROR] Conexión falló: {e}")
        sys.exit(2)

if __name__ == "__main__":
    main()
