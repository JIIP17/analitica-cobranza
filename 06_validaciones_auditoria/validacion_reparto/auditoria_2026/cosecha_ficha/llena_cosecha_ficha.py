"""Equipo · TAREA-086 · llena obligacioncartera.Cosecha VACÍA (Cartera_id=19) con Nombre_Portafolio del banco,
para las operaciones de las campañas 2026 (746–801). Analista «Sí, llenarlos» 2026-11-20.
  --lista       arma cambios_cosecha_ficha.csv y respaldo (solo lectura)
  (sin flags)   simulación (lee la principal, READ ONLY)
  --ejecutar    escribe con DB_WRITE_URL ; --max-lotes N ; --pausa S
Seguro: solo escribe si IFNULL(TRIM(Cosecha),'') = ''. Para ante error, filas ≠ esperadas, candado de la noche, DETENER.txt."""
import argparse, datetime, os, sys, time
from pathlib import Path
from zoneinfo import ZoneInfo
import pandas as pd, pymysql
from dotenv import dotenv_values
from sqlalchemy.engine import make_url

CARP = Path(r"C:\Users\usuario\Downloads\validacion_reparto_202604\auditoria_2026\cosecha_ficha")
DET = CARP.parent / "cosecha_ficha_por_mes_detalle.csv"
LISTA = CARP / "cambios_cosecha_ficha.csv"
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


def vacia(v):
    return v is None or str(v).strip() == ""


def main():
    global LOG
    ap = argparse.ArgumentParser()
    ap.add_argument("--lista", action="store_true"); ap.add_argument("--ejecutar", action="store_true")
    ap.add_argument("--max-lotes", type=int); ap.add_argument("--pausa", type=float, default=2.0)
    a = ap.parse_args()
    modo = "lista" if a.lista else ("ejecucion" if a.ejecutar else "simulacion")
    LOG = CARP / f"registro_{modo}_{time.strftime('%Y%m%d_%H%M%S')}.log"

    if a.lista:
        d = pd.read_csv(DET, dtype=str, keep_default_na=False)
        d = d[d.estado == "VACIA"].drop_duplicates("op")[["op", "port_b"]].rename(columns={"op": "NroOperacion", "port_b": "Cosecha_nueva"})
        d.insert(0, "Cartera_id", 19)
        con = conectar(False); act = {}
        ops = d.NroOperacion.tolist()
        with con.cursor() as c:
            for i in range(0, len(ops), 2000):
                t = ops[i:i + 2000]; ph = ",".join(["%s"] * len(t))
                c.execute(f"SELECT NroOperacion, Cosecha FROM obligacioncartera WHERE Cartera_id = 19 AND NroOperacion IN ({ph})", t)
                act.update({str(k).strip(): v for k, v in c.fetchall()})
        con.close()
        d["Cosecha_actual"] = d.NroOperacion.map(lambda k: act.get(k, "<sin fila>"))
        d["Cosecha_actual"] = d.Cosecha_actual.map(lambda v: "NULL" if v is None else v)
        ok = d.Cosecha_actual.map(lambda v: v == "NULL" or str(v).strip() == "")
        d = d[ok]
        d.to_csv(LISTA, index=False)
        d[["Cartera_id", "NroOperacion", "Cosecha_actual"]].to_csv(CARP / f"respaldo_cosecha_ficha_{time.strftime('%Y%m%d_%H%M%S')}.csv", index=False)
        log(f"Lista: {len(d):,} ops vacías (NULL {int((d.Cosecha_actual=='NULL').sum()):,}, texto vacío {int((d.Cosecha_actual!='NULL').sum()):,}) · "
            f"{d.Cosecha_nueva.nunique()} nombres distintos · lotes ≈{sum(-(-n//TAM) for n in d.groupby('Cosecha_nueva').size())}")
        return 0

    L = pd.read_csv(LISTA, dtype=str, keep_default_na=False)
    log(f"Inicio {modo.upper()} · {len(L):,} filas · pausa {a.pausa}s · max_lotes={a.max_lotes}")
    if a.ejecutar and (DETENER.exists() or CANDADO.exists()):
        log("NO ARRANCA: DETENER.txt o candado de la noche"); return 3
    con = conectar(a.ejecutar)
    lotes = filas = 0; cont = {"pendiente": 0, "ya_hecha": 0, "otro": 0}; t0 = time.time()
    try:
        for nueva, g in sorted(L.groupby("Cosecha_nueva"), key=lambda kv: -len(kv[1])):
            ops = g.NroOperacion.tolist()
            for i in range(0, len(ops), TAM):
                if a.ejecutar and (DETENER.exists() or CANDADO.exists()):
                    log(f"DETENIDO antes del lote ({'DETENER.txt' if DETENER.exists() else 'candado'}). {lotes} lotes / {filas:,}. Reanudable."); return 3
                t = ops[i:i + TAM]; ph = ",".join(["%s"] * len(t))
                with con.cursor() as c:
                    c.execute(f"SELECT NroOperacion, Cosecha FROM obligacioncartera WHERE Cartera_id = 19 AND NroOperacion IN ({ph})", t)
                    bd = {str(k).strip(): v for k, v in c.fetchall()}
                pend = [k for k in t if k in bd and vacia(bd[k])]
                hechas = [k for k in t if k in bd and not vacia(bd[k]) and str(bd[k]) == nueva]
                cont["pendiente"] += len(pend); cont["ya_hecha"] += len(hechas); cont["otro"] += len(t) - len(pend) - len(hechas)
                if len(t) - len(pend) - len(hechas):
                    log(f"  aviso: {len(t)-len(pend)-len(hechas)} con otro valor o sin fila (no se tocan)")
                if not a.ejecutar or not pend:
                    continue
                ph2 = ",".join(["%s"] * len(pend)); s = time.time()
                with con.cursor() as c:
                    n = c.execute(f"UPDATE obligacioncartera SET Cosecha = %s WHERE Cartera_id = 19 "
                                  f"AND IFNULL(TRIM(Cosecha),'') = '' AND NroOperacion IN ({ph2})", [nueva, *pend])
                lotes += 1; filas += n
                log(f"  lote {lotes}: → {nueva[:40]} {n}/{len(pend)} en {time.time()-s:.1f} s · acumulado {filas:,}")
                if n != len(pend):
                    log(f"DETENIDO: cambió {n}, se esperaban {len(pend)}."); return 2
                if a.max_lotes and lotes >= a.max_lotes:
                    log(f"FIN del lote de prueba ({filas:,} filas)."); return 0
                time.sleep(a.pausa)
        log(f"TERMINADO: {lotes} lotes, {filas:,} filas en {(time.time()-t0)/60:.1f} min." if a.ejecutar else f"SIMULACIÓN: {cont}")
        return 0
    except Exception as e:
        log(f"DETENIDO por error: {type(e).__name__}: {e}. {lotes} lotes / {filas:,}. Reanudable."); return 1
    finally:
        try: con.close()
        except Exception: pass


if __name__ == "__main__":
    sys.exit(main())
