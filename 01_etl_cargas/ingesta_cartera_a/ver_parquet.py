# -*- coding: utf-8 -*-
"""
ver_parquet.py
───────────────────────────────────────────────────────────────────────────────
Lector rápido de parquet. Muestra columnas, tipos, nulos y las primeras filas.

USO
  python ver_parquet.py                       consolidado_telefonos.parquet
  python ver_parquet.py <archivo o carpeta>   cualquier otro
  python ver_parquet.py <ruta> -n 20          20 filas en vez de 5
  python ver_parquet.py <ruta> --excel        exporta una muestra a Excel

  # La capa cruda son varias particiones; se puede leer una o todas:
  python ver_parquet.py "_CAPA_CRUDA/canal=PREDICTIVO"
  python ver_parquet.py "_CAPA_CRUDA"

REQUISITOS
  pip install pandas pyarrow
───────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

# Ruta por defecto: el consolidado. Ajustar si está en otro lado.
BASE = Path(r"C:\Users\usuario\OneDrive - EMPRESA_SAC\CARTERA_A\Envio-Gestiones")
RUTA_DEFECTO = BASE / "_CONSOLIDADO" / "consolidado_telefonos.parquet"


def leer(ruta: Path) -> pd.DataFrame:
    """Lee un parquet suelto o todas las particiones de una carpeta."""
    if ruta.is_file():
        return pd.read_parquet(ruta)

    archivos = sorted(ruta.rglob("*.parquet"))
    if not archivos:
        raise FileNotFoundError(f"Sin archivos .parquet en {ruta}")
    print(f"  Leyendo {len(archivos)} partición(es)...")
    return pd.concat([pd.read_parquet(f) for f in archivos], ignore_index=True)


def main() -> int:
    ap = argparse.ArgumentParser(description="Ver contenido de un parquet")
    ap.add_argument("ruta", nargs="?", type=Path, default=RUTA_DEFECTO)
    ap.add_argument("-n", "--filas", type=int, default=5)
    ap.add_argument("--excel", action="store_true",
                    help="Exporta la muestra a un .xlsx al lado del parquet")
    args = ap.parse_args()

    if not args.ruta.exists():
        print(f"❌ No existe: {args.ruta}")
        return 1

    print("=" * 78)
    print(f"  {args.ruta}")
    print("=" * 78)

    df = leer(args.ruta)

    print(f"\n  Filas: {len(df):,}    Columnas: {len(df.columns)}    "
          f"Memoria: {df.memory_usage(deep=True).sum()/1024**2:.1f} MB")

    # ── COLUMNAS ──
    print("\n" + "─" * 78)
    print("  COLUMNAS")
    print("─" * 78)
    info = pd.DataFrame({
        "columna": df.columns,
        "tipo": [str(t) for t in df.dtypes],
        "nulos": df.isna().sum().values,
        "%_nulos": (100 * df.isna().mean()).round(1).values,
        "distintos": [df[c].nunique(dropna=True) for c in df.columns],
    })
    print(info.to_string(index=False))

    # ── PRIMERAS FILAS ──
    print("\n" + "─" * 78)
    print(f"  PRIMERAS {args.filas} FILAS")
    print("─" * 78)
    with pd.option_context("display.max_columns", None,
                           "display.width", 250,
                           "display.max_colwidth", 22):
        print(df.head(args.filas).to_string(index=False))

    # ── CATEGÓRICAS ──
    # Columnas con pocos valores distintos: útil para ver estados y códigos.
    cats = [c for c in df.columns
            if 1 <= df[c].nunique(dropna=True) <= 15 and df[c].notna().any()]
    if cats:
        print("\n" + "─" * 78)
        print("  VALORES DE COLUMNAS CATEGÓRICAS")
        print("─" * 78)
        for c in cats[:12]:
            vc = df[c].value_counts(dropna=False).head(8)
            valores = " · ".join(f"{k}: {v:,}" for k, v in vc.items())
            print(f"  {c}\n      {valores}")

    # ── FECHAS ──
    fechas = [c for c in df.columns if "datetime" in str(df[c].dtype)]
    if fechas:
        print("\n" + "─" * 78)
        print("  RANGO DE FECHAS")
        print("─" * 78)
        for c in fechas:
            if df[c].notna().any():
                print(f"  {c:<22} {df[c].min():%Y-%m-%d}  →  {df[c].max():%Y-%m-%d}")

    if args.excel:
        destino = args.ruta.with_suffix("") if args.ruta.is_file() else args.ruta
        destino = Path(str(destino) + "_muestra.xlsx")
        df.head(1000).to_excel(destino, index=False)
        print(f"\n  📄 Muestra (1.000 filas) → {destino}")

    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
