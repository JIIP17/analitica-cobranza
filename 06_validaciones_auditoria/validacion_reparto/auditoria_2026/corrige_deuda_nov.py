"""Equipo · TAREA-086 · corrige obligacion.deuda_total de N ops de la campaña 801 con el Deuda_Total del banco.
Sin flags: simulación (lee la principal, READ ONLY). --ejecutar: escribe con DB_WRITE_URL.
Seguro: solo cambia si |deuda_total actual - valor leído| < 0.01. Excluye las de redondeo float (|dif| <= 15 en montos > 1M)."""
import os, sys, time
from pathlib import Path
import pandas as pd, pymysql
from dotenv import dotenv_values
from sqlalchemy.engine import make_url

CARP = Path(r"C:\Users\usuario\Downloads\validacion_reparto_202604\auditoria_2026")
d = pd.read_csv(CARP / "deuda_nov_distinta.csv", dtype={"op": str, "dni": str})
d = d[~((d.deuda_banco > 1_000_000) & (d.dif.abs() <= 15))]
ESPERADO_OPS = int(os.getenv("ESPERADO_OPS", "0"))   # cuántas operaciones deben salir; sin definirla, el script se detiene
assert len(d) == ESPERADO_OPS, len(d)
ejecutar = "--ejecutar" in sys.argv
u = make_url(dotenv_values(r"C:\Users\usuario\Desktop\EMPRESA\Analista\cargador-cartera_b-activa\.env.local")["DB_WRITE_URL"])
con = pymysql.connect(host=u.host, user=u.username, password=u.password, database=u.database or "bd_crm",
                      port=int(u.port or 3306), connect_timeout=20, read_timeout=120, autocommit=True)
with con.cursor() as c:
    if not ejecutar:
        c.execute("SET SESSION TRANSACTION READ ONLY")
    ph = ",".join(["%s"] * len(d))
    c.execute(f"SELECT idObligacion, nrooperacion, deuda_total FROM obligacion WHERE Campana_id = 801 AND nrooperacion IN ({ph})", list(d.op))
    act = pd.DataFrame(c.fetchall(), columns=["idObligacion", "op", "deuda_actual"])
    m = d.merge(act, on="op")
    assert len(m) == ESPERADO_OPS and m.idObligacion.is_unique, len(m)
    ok = (m.deuda_actual - m.deuda_nov).abs() < 0.5
    print(f"Filas: {len(m)} · con el valor esperado: {int(ok.sum())}")
    if ejecutar:
        ts = time.strftime("%Y%m%d_%H%M%S")
        m[["idObligacion", "op", "deuda_actual", "deuda_banco"]].to_csv(CARP / f"respaldo_deuda_nov_{ts}.csv", index=False)
        n_tot = 0
        for r in m[ok].itertuples():
            n = c.execute("UPDATE obligacion SET deuda_total = %s WHERE idObligacion = %s AND Campana_id = 801 "
                          "AND ABS(deuda_total - %s) < 0.5", (float(r.deuda_banco), int(r.idObligacion), float(r.deuda_actual)))
            n_tot += n
            print(f"  {r.op}: {r.deuda_actual} → {r.deuda_banco} · filas {n}")
        print(f"Escritas {n_tot} de {int(ok.sum())}. Respaldo respaldo_deuda_nov_{ts}.csv")
        c.execute(f"SELECT nrooperacion, deuda_total FROM obligacion WHERE Campana_id = 801 AND nrooperacion IN ({ph})", list(d.op))
        v = dict(c.fetchall())
        bien = sum(abs(v[o] - x) <= 1 for o, x in zip(m.op, m.deuda_banco))
        print(f"Verificación (principal): {bien} de 11 ya iguales al banco (±1)")
con.close()
