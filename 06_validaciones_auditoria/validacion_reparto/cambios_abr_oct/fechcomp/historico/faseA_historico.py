"""Equipo · TAREA-086 · FechComp histórico · Fase A (SOLO LECTURA).
Todas las ops del banco con fila en obligacioncartera (Cartera_id=19) cuya FechComp esté vacía o distinta.
Además describe las ops sin fila (para decidir un INSERT). Lee la principal en sesión READ ONLY. Solo conteos en pantalla."""
import hashlib, time
from pathlib import Path
import pandas as pd, pymysql
from dotenv import dotenv_values
from sqlalchemy.engine import make_url

CARP = Path(r"C:\Users\usuario\Downloads\validacion_reparto_202604\cambios_abr_oct\fechcomp\historico")
CSV = Path(r"C:\Users\usuario\Downloads\reparto_202604_cartera_r.csv")


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest().upper()


sha_antes = sha(CSV)
banco = pd.read_csv(CSV, dtype=str, keep_default_na=False, usecols=["nroperacion_empresa", "Fecha_Compra", "Cartera", "Nombre_Portafolio"])
banco["NroOperacion"] = banco.nroperacion_empresa.str.strip()
banco["FechComp_nueva"] = pd.to_datetime(banco.Fecha_Compra.str.strip(), format="%d/%m/%Y").dt.strftime("%Y-%m-%d")

u = make_url(dotenv_values(r"C:\Users\usuario\Desktop\EMPRESA\Analista\cargador-cartera_b-activa\.env.local")["DB_WRITE_URL"])
con = pymysql.connect(host=u.host, user=u.username, password=u.password, database=u.database or "bd_crm",
                      port=int(u.port or 3306), connect_timeout=20, read_timeout=900)
with con.cursor() as c:
    c.execute("SET SESSION TRANSACTION READ ONLY")
    c.execute("SELECT NroOperacion, FechComp FROM obligacioncartera WHERE Cartera_id = 19")
    oc = pd.DataFrame(c.fetchall(), columns=["NroOperacion", "FechComp"])
    c.execute("SHOW COLUMNS FROM obligacioncartera")
    cols = c.fetchall()
    c.execute("SHOW TABLE STATUS LIKE 'obligacioncartera'")
    st = c.fetchone()
    # ops sin fila en la 19: ¿en qué carteras tienen fila? ¿están en obligacion de la 19?
    sin = sorted(set(banco.NroOperacion) - set(oc.NroOperacion.astype(str).str.strip()))
    otras, enoblig = {}, 0
    for i in range(0, len(sin), 2000):
        t = sin[i:i + 2000]; ph = ",".join(["%s"] * len(t))
        c.execute(f"SELECT Cartera_id, COUNT(DISTINCT NroOperacion) FROM obligacioncartera WHERE NroOperacion IN ({ph}) GROUP BY Cartera_id", t)
        for k, v in c.fetchall():
            otras[k] = otras.get(k, 0) + v
        c.execute(f"SELECT COUNT(DISTINCT o.nrooperacion) FROM obligacion o JOIN campana ca ON ca.idCampana = o.Campana_id "
                  f"WHERE ca.Cartera_id = 19 AND o.nrooperacion IN ({ph})", t)
        enoblig += int(c.fetchone()[0])
con.close()

oc["NroOperacion"] = oc.NroOperacion.astype(str).str.strip()
oc["FechComp_actual"] = pd.to_datetime(oc.FechComp, errors="coerce").dt.strftime("%Y-%m-%d").fillna("")
m = banco.merge(oc[["NroOperacion", "FechComp_actual"]], on="NroOperacion", how="inner")
m = m[m.FechComp_actual != m.FechComp_nueva].copy()
m["tipo"] = m.FechComp_actual.map(lambda v: "VACIA" if v == "" else "DISTINTA")
m.insert(0, "Cartera_id", 19)
out = m[["Cartera_id", "NroOperacion", "FechComp_actual", "FechComp_nueva", "Fecha_Compra", "tipo"]] \
    .rename(columns={"Fecha_Compra": "Fecha_Compra_archivo"}).sort_values("NroOperacion")
rc = CARP / "cambios_fechacompra_historico.csv"; out.to_csv(rc, index=False)
ts = time.strftime("%Y%m%d_%H%M%S")
rr = CARP / f"respaldo_fechacompra_historico_{ts}.csv"
out[["Cartera_id", "NroOperacion", "FechComp_actual"]].to_csv(rr, index=False)
banco[banco.NroOperacion.isin(sin)][["NroOperacion", "FechComp_nueva", "Cartera", "Nombre_Portafolio"]] \
    .to_csv(CARP / "sin_fila_oc19.csv", index=False)

print(f"Cambios: {len(out):,} · {out.tipo.value_counts().to_dict()} · lotes ≈{-(-len(out)//500)}")
print("Por año:", out.FechComp_nueva.str[:4].value_counts().sort_index().to_dict())
print(f"\nSin fila en la 19: {len(sin):,} · tienen fila en otras carteras: {otras} · aparecen en obligacion de la 19: {enoblig:,}")
print(f"Motor de obligacioncartera: {st[1]}")
print("Columnas de obligacioncartera (nombre, tipo, nulo, llave, defecto):")
for r in cols:
    print("  ", r[0], r[1], r[2], r[3], r[4])
print("CSV banco sin cambios:", sha_antes == sha(CSV), "·", rc.name, sha(rc)[:8], "·", rr.name, sha(rr)[:8])
