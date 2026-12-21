"""Equipo · TAREA-086 · FechComp abr–oct · Fase A (SOLO LECTURA).
obligacioncartera.FechComp (Cartera_id=19) de las operaciones del banco que están en campañas 746–797 y NO en la 801,
con FechComp vacía o distinta a Fecha_Compra del banco. Lee la principal en sesión READ ONLY. Imprime solo conteos."""
import hashlib, time
from pathlib import Path
import pandas as pd, pymysql
from dotenv import dotenv_values
from sqlalchemy.engine import make_url

CARP = Path(r"C:\Users\usuario\Downloads\validacion_reparto_202604\cambios_abr_oct\fechcomp")
CSV = Path(r"C:\Users\usuario\Downloads\reparto_202604_cartera_r.csv")
EXT = Path(r"C:\Users\usuario\Downloads\validacion_reparto_202604\cambios_abr_oct\_extraccion_obligacion_746_801.parquet")


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest().upper()


sha_antes = sha(CSV)
banco = pd.read_csv(CSV, dtype=str, keep_default_na=False, usecols=["nroperacion_empresa", "Fecha_Compra"])
banco["NroOperacion"] = banco.nroperacion_empresa.str.strip()
banco["FechComp_nueva"] = pd.to_datetime(banco.Fecha_Compra.str.strip(), format="%d/%m/%Y").dt.strftime("%Y-%m-%d")

ext = pd.read_parquet(EXT, columns=["Campana_id", "nrooperacion"])
ops801 = set(ext.loc[ext.Campana_id == 801, "nrooperacion"])
opsAO = set(ext.loc[ext.Campana_id != 801, "nrooperacion"]) - ops801

u = make_url(dotenv_values(r"C:\Users\usuario\Desktop\EMPRESA\Analista\cargador-cartera_b-activa\.env.local")["DB_WRITE_URL"])
con = pymysql.connect(host=u.host, user=u.username, password=u.password, database=u.database or "bd_crm",
                      port=int(u.port or 3306), connect_timeout=20, read_timeout=600)
with con.cursor() as c:
    c.execute("SET SESSION TRANSACTION READ ONLY")
    c.execute("SELECT NroOperacion, FechComp FROM obligacioncartera WHERE Cartera_id = 19")
    oc = pd.DataFrame(c.fetchall(), columns=["NroOperacion", "FechComp"])
con.close()
oc["NroOperacion"] = oc.NroOperacion.astype(str).str.strip()
oc["FechComp_actual"] = pd.to_datetime(oc.FechComp, errors="coerce").dt.strftime("%Y-%m-%d").fillna("")

m = banco[banco.NroOperacion.isin(opsAO)].merge(oc[["NroOperacion", "FechComp_actual"]], on="NroOperacion", how="inner")
m = m[m.FechComp_actual != m.FechComp_nueva].copy()
m["tipo"] = m.FechComp_actual.map(lambda v: "VACIA" if v == "" else "DISTINTA")
m.insert(0, "Cartera_id", 19)
out = m[["Cartera_id", "NroOperacion", "FechComp_actual", "FechComp_nueva", "Fecha_Compra", "tipo"]] \
    .rename(columns={"Fecha_Compra": "Fecha_Compra_archivo"}).sort_values("NroOperacion")
rc = CARP / "cambios_fechacompra_abr_oct.csv"
out.to_csv(rc, index=False)
ts = time.strftime("%Y%m%d_%H%M%S")
rr = CARP / f"respaldo_fechacompra_abr_oct_{ts}.csv"
out[["Cartera_id", "NroOperacion", "FechComp_actual"]].to_csv(rr, index=False)

print(f"Cambios: {len(out):,} · {out.tipo.value_counts().to_dict()}")
d = out[out.tipo == "DISTINTA"]
print("Distintas (actual → nueva):", list(zip(d.FechComp_actual, d.FechComp_nueva)))
print("Fechas nuevas distintas:", out.FechComp_nueva.nunique(), "· por año:",
      out.FechComp_nueva.str[:4].value_counts().sort_index().to_dict())
print("Lotes de 500:", -(-len(out) // 500))
sha_desp = sha(CSV)
with open(CARP / "RESUMEN.txt", "w", encoding="utf-8") as f:
    f.write("Fase A FechComp abr-oct (SOLO LECTURA) - Equipo 2026-11-20. obligacioncartera.FechComp, Cartera_id=19.\n")
    f.write("Alcance: ops del banco en campañas 746-797 y no en 801, con FechComp vacía o distinta. NADA se escribió.\n")
    f.write(f"CSV banco SHA-256 antes/después: {sha_antes} / {sha_desp}\n")
    f.write(f"Cambios {len(out):,}: {out.tipo.value_counts().to_dict()}\n")
    f.write(f"Por año de compra: {out.FechComp_nueva.str[:4].value_counts().sort_index().to_dict()}\n")
    f.write(f"{rc.name} SHA-256 {sha(rc)}\n{rr.name} SHA-256 {sha(rr)}\n")
print("CSV banco sin cambios:", sha_antes == sha_desp, "·", rc.name, sha(rc)[:8], "·", rr.name, sha(rr)[:8])
