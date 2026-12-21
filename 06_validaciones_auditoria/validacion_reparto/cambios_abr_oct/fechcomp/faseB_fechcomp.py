"""Equipo · TAREA-086 · FechComp abr–oct · Fase B: escribe obligacioncartera.FechComp (Cartera_id=19)
según cambios_fechacompra_abr_oct.csv.

  (sin flags)     SIMULACIÓN (lee la principal en sesión READ ONLY)
  --ejecutar      ESCRIBE con DB_WRITE_URL (solo con el «sí» de Analista)
  --max-lotes N   corta tras N lotes escritos
  --pausa S       segundos entre lotes (2 de noche, 5 de día)

Solo cambia FechComp. Cada UPDATE: Cartera_id=19 + FechComp <=> actual (seguro) + NroOperacion IN (≤500).
Relee antes de cada lote (reanudable). Para ante error, filas ≠ esperadas, candado de la noche o DETENER.txt.
"""
import argparse, datetime, os, sys, time
from pathlib import Path
from zoneinfo import ZoneInfo
import pandas as pd, pymysql
from dotenv import dotenv_values
from sqlalchemy.engine import make_url

CARP = Path(r"C:\Users\usuario\Downloads\validacion_reparto_202604\cambios_abr_oct\fechcomp")
LISTA = CARP / "cambios_fechacompra_abr_oct.csv"
EXCL = CARP / "excluidas_faseB_fechcomp.csv"
DETENER = CARP / "DETENER.txt"
CANDADO = Path(os.environ.get("LOCALAPPDATA", "")) / "EMPRESA" / "prioridades_noche" / "prioridades_noche.lock"
TAM = 500
LOG = None


def log(m):
    l = f"{datetime.datetime.now(ZoneInfo('America/Lima')):%Y-%m-%d %H:%M:%S} {m}"
    print(l, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(l + "\n")


def conectar(escritura):
    u = make_url(dotenv_values(r"C:\Users\usuario\Desktop\EMPRESA\Analista\cargador-cartera_b-activa\.env.local")["DB_WRITE_URL"])
    con = pymysql.connect(host=u.host, user=u.username, password=u.password, database=u.database or "bd_crm",
                          port=int(u.port or 3306), connect_timeout=20, read_timeout=300, write_timeout=300, autocommit=True)
    if not escritura:
        with con.cursor() as c:
            c.execute("SET SESSION TRANSACTION READ ONLY")
    return con


def a_txt(v):
    return "" if v is None else str(v)[:10]


def main():
    global LOG
    ap = argparse.ArgumentParser()
    ap.add_argument("--ejecutar", action="store_true")
    ap.add_argument("--max-lotes", type=int)
    ap.add_argument("--pausa", type=float)
    a = ap.parse_args()
    LOG = CARP / f"registro_faseB_fechcomp_{'ejecucion' if a.ejecutar else 'simulacion'}_{time.strftime('%Y%m%d_%H%M%S')}.log"
    L = pd.read_csv(LISTA, dtype=str, keep_default_na=False)
    de_dia = 6 <= datetime.datetime.now(ZoneInfo("America/Lima")).hour < 20
    pausa = a.pausa if a.pausa is not None else (5.0 if de_dia else 2.0)
    log(f"Inicio {'EJECUCIÓN' if a.ejecutar else 'SIMULACIÓN'} · {len(L):,} filas · pausa {pausa}s · max_lotes={a.max_lotes}")
    if a.ejecutar and (DETENER.exists() or CANDADO.exists()):
        log("NO ARRANCA: DETENER.txt o candado de la noche"); sys.exit(3)

    con = conectar(a.ejecutar)
    lotes = filas = 0
    cont = {"pendiente": 0, "ya_hecha": 0, "otro": 0}
    t0 = time.time()
    try:
        grupos = sorted(L.groupby(["FechComp_actual", "FechComp_nueva"]), key=lambda kv: -len(kv[1]))
        for (actual, nueva), g in grupos:
            ops = g["NroOperacion"].tolist()
            for i in range(0, len(ops), TAM):
                if a.ejecutar and (DETENER.exists() or CANDADO.exists()):
                    log(f"DETENIDO antes del lote: {'DETENER.txt' if DETENER.exists() else 'candado de la noche'}. "
                        f"{lotes} lotes / {filas:,} filas. Reanudable."); return 3
                trozo = ops[i:i + TAM]
                ph = ",".join(["%s"] * len(trozo))
                with con.cursor() as c:
                    c.execute(f"SELECT NroOperacion, FechComp FROM obligacioncartera "
                              f"WHERE Cartera_id = 19 AND NroOperacion IN ({ph})", trozo)
                    bd = {str(k).strip(): a_txt(v) for k, v in c.fetchall()}
                pend = [k for k in trozo if k in bd and bd[k] == actual]
                hechas = [k for k in trozo if bd.get(k) == nueva]
                raras = [k for k in trozo if k not in pend and k not in hechas]
                cont["pendiente"] += len(pend); cont["ya_hecha"] += len(hechas); cont["otro"] += len(raras)
                if raras and a.ejecutar:
                    pd.DataFrame({"NroOperacion": raras, "esperada": actual, "bd": [bd.get(k, "<sin fila>") for k in raras]}) \
                        .to_csv(EXCL, mode="a", header=not EXCL.exists(), index=False)
                    log(f"  aviso: {len(raras)} con otro valor o sin fila → excluidas (no se tocan)")
                if not a.ejecutar or not pend:
                    continue
                ph2 = ",".join(["%s"] * len(pend))
                t = time.time()
                with con.cursor() as c:
                    n = c.execute(f"UPDATE obligacioncartera SET FechComp = %s WHERE Cartera_id = 19 "
                                  f"AND FechComp <=> %s AND NroOperacion IN ({ph2})",
                                  [nueva, None if actual == "" else actual, *pend])
                lotes += 1; filas += n
                log(f"  lote {lotes}: [{actual or '(vacía)'} → {nueva}] {n}/{len(pend)} en {time.time()-t:.1f} s · acumulado {filas:,}")
                if n != len(pend):
                    log(f"DETENIDO: cambió {n} y se esperaban {len(pend)}."); return 2
                if a.max_lotes and lotes >= a.max_lotes:
                    log(f"FIN del lote de prueba ({lotes} lotes, {filas:,} filas)."); return 0
                time.sleep(pausa)
        if a.ejecutar:
            log(f"TERMINADO: {lotes} lotes, {filas:,} filas en {(time.time()-t0)/60:.1f} min.")
        else:
            log(f"SIMULACIÓN: {cont}")
        return 0
    except Exception as e:
        log(f"DETENIDO por error: {type(e).__name__}: {e}. {lotes} lotes / {filas:,} filas. Reanudable."); return 1
    finally:
        try: con.close()
        except Exception: pass


if __name__ == "__main__":
    sys.exit(main())
