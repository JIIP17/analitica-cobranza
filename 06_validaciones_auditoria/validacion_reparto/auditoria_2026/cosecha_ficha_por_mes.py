"""Equipo · SOLO LECTURA: obligacioncartera.Cosecha (Cartera_id=19) vs Nombre_Portafolio del banco, por campaña 2026 (746–801).
obligacioncartera tiene una fila por operación (no por campaña): el conteo por mes es sobre las ops de cada campaña."""
import re
from pathlib import Path
import pandas as pd, pymysql
from dotenv import dotenv_values

CARP = Path(r"C:\Users\usuario\Downloads\validacion_reparto_202604\auditoria_2026")
MES = {746: "Abr", 757: "May", 768: "Jun", 776: "Jul", 785: "Ago", 789: "Sep", 797: "Oct", 801: "Nov"}
bd = pd.read_parquet(CARP / "_bd_obligacion_2026.parquet", columns=["Campana_id", "op"])
b = pd.read_csv(r"C:\Users\usuario\Downloads\reparto_202604_cartera_r.csv", dtype=str, keep_default_na=False,
                usecols=["nroperacion_empresa", "Nombre_Portafolio"])
b["op"] = b.nroperacion_empresa.str.strip(); b["port_b"] = b.Nombre_Portafolio
e = dotenv_values(r"C:\Users\usuario\Desktop\EMPRESA\Analista\Scripts\.env")
con = pymysql.connect(host=e["DB_HOST"], user=e["DB_USER"], password=e["DB_PASSWORD"], database=e.get("DB_NAME", "bd_crm"),
                      port=int(e.get("DB_PORT", "3306")), connect_timeout=20, read_timeout=600)
with con.cursor() as c:
    c.execute("SET SESSION TRANSACTION READ ONLY")
    c.execute("SELECT NroOperacion, Cosecha FROM obligacioncartera WHERE Cartera_id = 19")
    oc = pd.DataFrame(c.fetchall(), columns=["op", "cos_bd"])
con.close()
oc["op"] = oc.op.astype(str).str.strip()
norm = lambda s: re.sub(r"\s+", " ", str(s).replace("\xa0", " ")).strip().upper()

m = bd.merge(b[["op", "port_b"]], on="op", how="left").merge(oc, on="op", how="left", indicator=True)
def est(r):
    if pd.isna(r.port_b): return "no_en_banco"
    if r._merge == "left_only": return "sin_ficha"
    if r.cos_bd is None or str(r.cos_bd).strip() == "": return "VACIA"
    if str(r.cos_bd).strip() == r.port_b.strip(): return "IGUAL"
    if norm(r.cos_bd) == norm(r.port_b): return "IGUAL_salvo_espacios"
    return "DISTINTA"
m["estado"] = m.apply(est, axis=1)
t = pd.crosstab(m.Campana_id.map(lambda x: f"{x} {MES[x]}"), m.estado, margins=True, margins_name="Total filas")
print(t.to_string())
u = m.drop_duplicates("op")
print("\nOperaciones ÚNICAS (lo que se escribiría, una vez por operación):", u.estado.value_counts().to_dict())
d = u[u.estado == "DISTINTA"]
print("\nDISTINTAS · pares BD → banco (top 12):")
print(d.groupby(["cos_bd", "port_b"]).size().sort_values(ascending=False).head(12).to_string())
v = u[u.estado == "VACIA"]
print("\nVACÍAS · nombre del banco que iría (top 8):", v.port_b.value_counts().head(8).to_dict())
m.to_csv(CARP / "cosecha_ficha_por_mes_detalle.csv", index=False)
