"""Equipo · detalle SOLO LECTURA de la auditoría 2026 (moneda, documentos, nombres, montos, portafolio). Solo conteos en pantalla."""
import re, unicodedata
from pathlib import Path
import pandas as pd, pymysql
from dotenv import dotenv_values

CARP = Path(r"C:\Users\usuario\Downloads\validacion_reparto_202604\auditoria_2026")
bd = pd.read_parquet(CARP / "_bd_obligacion_2026.parquet")
b = pd.read_csv(r"C:\Users\usuario\Downloads\reparto_202604_cartera_r.csv", dtype=str, keep_default_na=False)
b["op"] = b.nroperacion_empresa.str.strip(); b["doc_b"] = b.Numero_Documento.str.strip().str.lstrip("'")
m = bd.merge(b, on="op", how="inner")

print("MONEDA (BD obligacion vs banco):"); print(pd.crosstab(m.moneda, m.Moneda).to_string())

d = m[m.documento.astype(str).str.strip() != m.doc_b]
def tipo(r):
    a, x = str(r.documento).strip(), r.doc_b
    if a.lstrip("0") == x.lstrip("0"): return "solo_ceros_izq"
    if len(a) != len(x): return f"largo_{len(a)}_vs_{len(x)}"
    return "otro_numero"
print("\nDOC distinto · ops únicas:", d.op.nunique(), "· tipo:", d.drop_duplicates("op").apply(tipo, axis=1).value_counts().to_dict(),
      "· tipo_doc BD/banco:", d.drop_duplicates("op").groupby(["tipo_doc", "Tipo_Documento"]).size().to_dict())

def norm(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().upper()
    return set(t for t in re.split(r"[^A-Z]+", s) if t)
a4 = m[m.Campana_id == 746].copy()
a4["nb"] = (a4.ap.fillna("") + " " + a4.am.fillna("") + " " + a4.n1.fillna("") + " " + a4.n2.fillna("") + " " + a4.razon.fillna("")).map(norm)
a4["nk"] = a4.Nombre_Cliente.map(norm)
a4["inter"] = [len(x & y) for x, y in zip(a4.nb, a4.nk)]
a4["doc_ok"] = a4.documento.astype(str).str.strip() == a4.doc_b
dist = a4[(a4.nb != a4.nk) & (a4.inter < 2)]
parc = a4[(a4.nb != a4.nk) & (a4.inter >= 2)]
print(f"\nNOMBRE abril · distinto {len(dist):,} (doc igual {int(dist.doc_ok.sum()):,}) · tokens en común: {dist.inter.value_counts().to_dict()}")
print("  BD sin nombre (vacío) entre los distintos:", int((dist.nb.map(len) == 0).sum()))
print("  parecidos: BD tiene MÁS palabras", int((parc.nb.map(len) > parc.nk.map(len)).sum()),
      "· MENOS", int((parc.nb.map(len) < parc.nk.map(len)).sum()), "· igual nº", int((parc.nb.map(len) == parc.nk.map(len)).sum()))

print("\nDIAS_MORA abril · BD:", a4.dias_mora.describe()[["min", "50%", "max"]].to_dict(), "· nulos", int(a4.dias_mora.isna().sum()),
      "· banco:", pd.to_numeric(a4.Dias_Mora, errors="coerce").describe()[["min", "50%", "max"]].to_dict())
dt = pd.to_numeric(a4.Deuda_Total, errors="coerce"); cp = pd.to_numeric(a4.Capital, errors="coerce")
dif = (a4.deuda_total - dt)
print("DEUDA abril · |dif|>1:", int((dif.abs() > 1).sum()), "· BD deuda == capital banco:", int(((a4.deuda_total - cp).abs() <= 1).sum()),
      "· BD mayor:", int((dif > 1).sum()), "· BD menor:", int((dif < -1).sum()))
for c in ["Al_Instante", "Cero_Seis", "Cero_Doce", "123", "Mora"]:
    v = pd.to_numeric(a4[c], errors="coerce")
    print(f"  ¿BD deuda == banco {c}?:", int(((a4.deuda_total - v).abs() <= 1).sum()))
print("FECHA_ASIGNACION abril (BD):", a4.fecha_asignacion.astype(str).value_counts().head(4).to_dict())

e = dotenv_values(r"C:\Users\usuario\Desktop\EMPRESA\Analista\Scripts\.env")
con = pymysql.connect(host=e["DB_HOST"], user=e["DB_USER"], password=e["DB_PASSWORD"], database=e.get("DB_NAME", "bd_crm"),
                      port=int(e.get("DB_PORT", "3306")), connect_timeout=20, read_timeout=900)
with con.cursor() as c:
    c.execute("SET SESSION TRANSACTION READ ONLY")
    c.execute("SELECT NroOperacion, IFNULL(Cosecha,''), IFNULL(Portafolio,''), Moneda FROM obligacioncartera WHERE Cartera_id = 19")
    oc = pd.DataFrame(c.fetchall(), columns=["op", "oc_cosecha", "oc_port", "oc_moneda"])
con.close()
oc["op"] = oc.op.astype(str).str.strip()
n = m[m.Campana_id == 801].merge(oc, on="op")
print("\nFICHA (nov) · Nombre_Portafolio banco top:", n.Nombre_Portafolio.value_counts().head(5).to_dict())
print("  ficha Cosecha top:", n.oc_cosecha.value_counts().head(5).to_dict())
print("  Nombre_Portafolio == ficha Cosecha:", int((n.Nombre_Portafolio.str.strip() == n.oc_cosecha.str.strip()).sum()),
      "· == ficha Portafolio:", int((n.Nombre_Portafolio.str.strip() == n.oc_port.str.strip()).sum()))
print("  moneda ficha vs banco:", pd.crosstab(n.oc_moneda, n.Moneda).to_dict())
pd.crosstab(n.Nombre_Portafolio, n.oc_cosecha.replace("", "(vacía)")).to_csv(CARP / "portafolio_banco_vs_cosecha_ficha_nov.csv")
