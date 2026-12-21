# =============================================================================
# score_telefono_bd.py — ranking de teléfonos de CARTERA_B y Cartera_C leído de Crm_Sistema (telefono.Score) (TAREA-076, plan C)
# -----------------------------------------------------------------------------
# Analista (2026-11-05): «que cuando mi equipo ejecute el master o el run, de frente descargue ese score y ya, no necesita
# correr nada». La noche de Analista corre el 03 de CARTERA_B y de Cartera_C y escribe en telefono.Score el score y el Rank de cada teléfono
# (05_escribir_score_telefono.py). Este script reemplaza al 03 en CARTERA_B y Cartera_C: lee telefono_manejo.csv de la carpeta del día
# (la que acaba de armar master_strategy), baja telefono.Score de esos teléfonos y deja telefono_manejo_scoring_tel.csv
# con las mismas columnas que el 03: Score_Numero, Rank y Estado_HT (vacío: lo del IVR solo lo ve la noche).
#   telefono.Score >= 1,000,000 -> Score_Numero = ((S−1e6)//100)/10 , Rank = 100 − (S−1e6) % 100
#   menor (0 o los valores viejos de Crm_Sistema, 1 a 17) -> sin Rank («no marcar» o teléfono que la noche no vio).
# El ranking es el de la última noche: los teléfonos nuevos de hoy salen sin Rank hasta la noche siguiente.
# Solo lee la BD (usuario de lectura del .env). Uso: python score_telefono_bd.py CARTERA_B
# Códigos: 0 ok · 1 error · 3 sin ranking de la noche (archivo igual creado, sin Rank): avisar a Analista.
# =============================================================================
import importlib
import os
import sys

import pandas as pd

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)

BASE = 1_000_000              # mismo valor que 05_escribir_score_telefono.py (noche de Analista)
LOTE = 1000
COBERTURA_MINIMA = 0.5        # si menos de la mitad de los teléfonos trae ranking de la noche, se avisa (código 3)


def decodificar(serie):
    v = pd.to_numeric(serie, errors="coerce").fillna(0).astype("int64")
    nuestro = v >= BASE
    r = (v - BASE).where(nuestro)
    score = (r // 100) / 10
    rank = (100 - r % 100).astype("Int64")
    return score.where(nuestro), rank.where(nuestro)


def leer_score(ids):
    from sqlalchemy import bindparam, text
    from db_config import get_engine
    q = text("SELECT idTelefono, Score FROM telefono WHERE idTelefono IN :ids").bindparams(bindparam("ids", expanding=True))
    partes = []
    with get_engine().connect() as con:
        for i in range(0, len(ids), LOTE):
            partes.append(pd.read_sql(q, con, params={"ids": ids[i:i + LOTE]}))
    df = pd.concat(partes, ignore_index=True) if partes else pd.DataFrame(columns=["idTelefono", "Score"])
    df["idTelefono"] = pd.to_numeric(df["idTelefono"], errors="coerce").astype("Int64")
    return df


def procesar(nombre, folder=None, leer=leer_score):
    s03 = importlib.import_module("03_scoring_telefonos")      # solo para ubicar la carpeta y el archivo, igual que el 03
    if folder is None:
        nombre, folder, _ = s03.resolver(nombre)
        if folder is None:
            return 1
    f_in = os.path.join(folder, "telefono_manejo.csv")      # exacto: no tomar un telefono_manejo_scoring_tel.csv viejo
    if not os.path.isfile(f_in):
        print(f"[Error] No encontré telefono_manejo.csv en {folder}")
        return 1
    df = pd.read_csv(f_in, dtype=str, encoding="utf-8-sig")
    if "idTelefono" not in df.columns:
        print("[Error] telefono_manejo.csv no trae idTelefono: no se puede cruzar con telefono.Score")
        return 1
    ids_s = pd.to_numeric(df["idTelefono"], errors="coerce").astype("Int64")
    ids = sorted({int(x) for x in ids_s.dropna()})
    print(f"→ {nombre}: {len(df):,} filas, {len(ids):,} teléfonos · bajando telefono.Score...")
    bd = leer(ids)
    mapa = dict(zip(bd["idTelefono"], bd["Score"]))
    score, rank = decodificar(ids_s.map(mapa))
    out = df.copy()
    out["Score_Numero"] = score.round(1)
    out["Rank"] = rank
    out["Estado_HT"] = ""
    if "NUEVO" in out.columns:
        out = out[[c for c in out.columns if c != "NUEVO"] + ["NUEVO"]]
    p1 = os.path.join(folder, "telefono_manejo_scoring_tel.csv")
    out.to_csv(p1, index=False, encoding="utf-8-sig")
    con_rank = int(out["Rank"].notna().sum())
    cobertura = con_rank / max(len(out), 1)
    r1 = int(out["Rank"].eq(1).sum())
    print(f"[OK] {p1}")
    print(f"     {con_rank:,} de {len(out):,} filas con Rank de la noche ({cobertura:.0%}) · {r1:,} filas en Rank 1")
    if cobertura < COBERTURA_MINIMA:
        print(f"⚠️ Menos del {COBERTURA_MINIMA:.0%} de los teléfonos trae el ranking de la noche. ¿Corrió la noche de Analista"
              f" y tiene permiso para escribir telefono.Score? Avisar a Analista. El archivo queda sin Rank para esos teléfonos.")
        return 3
    return 0


def main(argv=None):
    for f in (sys.stdout, sys.stderr):
        try:
            f.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    argv = sys.argv[1:] if argv is None else argv
    nombre = (argv[0] if argv else "CARTERA_B").strip().upper()
    try:
        return procesar(nombre)
    except Exception as e:
        import traceback
        traceback.print_exc()
        print(f"[Error] {nombre}: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
