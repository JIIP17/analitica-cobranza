"""Equipo · Auditoría SOLO LECTURA: campañas 2026 de la cartera 19 (abril 746 → noviembre 801) vs asignación del banco
(reparto_202604_cartera_r.csv). Réplica de lectura (usuario_lectura), sesión READ ONLY. En pantalla solo conteos;
detalle con PII solo en esta carpeta."""
import re, time, unicodedata
from pathlib import Path
import pandas as pd, pymysql
from dotenv import dotenv_values

CARP = Path(r"C:\Users\usuario\Downloads\validacion_reparto_202604\auditoria_2026")
CAMP = [746, 757, 768, 776, 785, 789, 797, 801]
MES = {746: "Abr", 757: "May", 768: "Jun", 776: "Jul", 785: "Ago", 789: "Sep", 797: "Oct", 801: "Nov"}
t0 = time.time()

# ---------- Banco ----------
b = pd.read_csv(r"C:\Users\usuario\Downloads\reparto_202604_cartera_r.csv", dtype=str, keep_default_na=False)
b["op"] = b.nroperacion_empresa.str.strip()
b["doc_b"] = b.Numero_Documento.str.strip().str.lstrip("'")
b["fc_b"] = pd.to_datetime(b.Fecha_Compra.str.strip(), format="%d/%m/%Y").dt.strftime("%Y-%m-%d")
for col in ["Deuda_Total", "Capital", "Dias_Mora"]:
    b[col + "_n"] = pd.to_numeric(b[col], errors="coerce")
print(f"Banco: {len(b):,} ops · Periodo {b.Periodo.value_counts().to_dict()} · Moneda {b.Moneda.value_counts().to_dict()} · Tipo_Documento {b.Tipo_Documento.value_counts().to_dict()}")

# ---------- BD ----------
e = dotenv_values(r"C:\Users\usuario\Desktop\EMPRESA\Analista\Scripts\.env")
con = pymysql.connect(host=e["DB_HOST"], user=e["DB_USER"], password=e["DB_PASSWORD"], database=e.get("DB_NAME", "bd_crm"),
                      port=int(e.get("DB_PORT", "3306")), connect_timeout=20, read_timeout=1200)
cols = ["idObligacion", "Campana_id", "op", "moneda", "producto", "capital", "deuda_total", "dias_mora", "fecha_asignacion",
        "cosecha", "Deudor_id", "tipo_doc", "documento", "ap", "am", "n1", "n2", "razon"]
partes = []
with con.cursor() as c:
    c.execute("SET SESSION TRANSACTION READ ONLY")
    for cid in CAMP:
        t = time.time()
        c.execute("SELECT o.idObligacion, o.Campana_id, o.nrooperacion, o.moneda, o.producto, o.capital, o.deuda_total, o.dias_mora, "
                  "o.fecha_asignacion, IFNULL(o.cosecha,''), o.Deudor_id, d.tipo_doc, d.documento, d.ApellidoPaterno, d.ApellidoMaterno, "
                  "d.PrimerNombre, d.SegundoNombre, d.razon_social FROM obligacion o LEFT JOIN deudor d ON d.idDeudor = o.Deudor_id "
                  "WHERE o.Campana_id = %s AND o.eliminado = 0", (cid,))
        partes.append(pd.DataFrame(c.fetchall(), columns=cols))
        print(f"  BD {cid} {MES[cid]}: {len(partes[-1]):,} filas ({time.time()-t:.0f} s)")
    c.execute("SELECT NroOperacion, Moneda, FechComp, IFNULL(Cosecha,''), IFNULL(Portafolio,''), FechCast, IFNULL(Producto,'') "
              "FROM obligacioncartera WHERE Cartera_id = 19")
    oc = pd.DataFrame(c.fetchall(), columns=["op", "oc_moneda", "FechComp", "oc_cosecha", "oc_portafolio", "FechCast", "oc_producto"])
con.close()
bd = pd.concat(partes, ignore_index=True)
bd["op"] = bd.op.astype(str).str.strip()
oc["op"] = oc.op.astype(str).str.strip()
oc["fc"] = pd.to_datetime(oc.FechComp, errors="coerce").dt.strftime("%Y-%m-%d")
bd.to_parquet(CARP / "_bd_obligacion_2026.parquet", index=False)


def norm(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().upper()
    return set(t for t in re.split(r"[^A-Z]+", s) if t)


m = bd.merge(b[["op", "doc_b", "Tipo_Documento", "Nombre_Cliente", "Moneda", "Cartera", "fc_b", "Nombre_Portafolio",
                "Deuda_Total_n", "Capital_n", "Dias_Mora_n"]], on="op", how="left", indicator=True)
m["en_banco"] = m._merge == "both"
m = m.merge(oc[["op", "oc_moneda", "fc", "oc_cosecha", "oc_portafolio", "FechCast"]], on="op", how="left", indicator="m_oc")
m["con_ficha"] = m.m_oc == "both"

print("\nValores de moneda · BD obligacion:", bd.moneda.value_counts(dropna=False).head(5).to_dict(),
      "· ficha:", oc.oc_moneda.value_counts(dropna=False).head(5).to_dict())
print("tipo_doc BD:", bd.tipo_doc.value_counts(dropna=False).head(5).to_dict())

filas = []
for cid in CAMP:
    x = m[m.Campana_id == cid]; y = x[x.en_banco]
    doc_ok = (y.documento.astype(str).str.strip() == y.doc_b)
    nom_bd = (y.ap.fillna("") + " " + y.am.fillna("") + " " + y.n1.fillna("") + " " + y.n2.fillna("") + " " + y.razon.fillna("")).map(norm)
    nom_b = y.Nombre_Cliente.map(norm)
    nom_ok = [a == bb for a, bb in zip(nom_bd, nom_b)]
    nom_parc = [(a != bb) and len(a & bb) >= 2 for a, bb in zip(nom_bd, nom_b)]
    r = {"campana": cid, "mes": MES[cid], "filas_bd": len(x), "en_banco": int(x.en_banco.sum()), "no_en_banco": int((~x.en_banco).sum()),
         "sin_deudor": int(x.documento.isna().sum()), "sin_ficha_oc19": int((~x.con_ficha).sum()),
         "cosecha_igual": int((y.cosecha.str.strip() == y.Cartera).sum()), "cosecha_vacia": int((x.cosecha.str.strip() == "").sum()),
         "fechcomp_igual": int((y.fc == y.fc_b).sum()), "fechcomp_vacia": int((x.con_ficha & x.fc.isna()).sum()),
         "doc_igual": int(doc_ok.sum()), "doc_distinto": int((~doc_ok).sum()),
         "nombre_igual": int(sum(nom_ok)), "nombre_parecido": int(sum(nom_parc)),
         "nombre_distinto": int(len(y) - sum(nom_ok) - sum(nom_parc)),
         "moneda_vacia": int((x.moneda.fillna("").str.strip() == "").sum()),
         "producto_vacio": int((x.producto.fillna("").str.strip() == "").sum()),
         "capital_vacio_o_0": int((x.capital.fillna(0) == 0).sum()), "deuda_vacia_o_0": int((x.deuda_total.fillna(0) == 0).sum()),
         "fecha_asig_vacia": int(x.fecha_asignacion.isna().sum()),
         "portafolio_ficha_vacio": int((x.con_ficha & (x.oc_portafolio == "")).sum()),
         "cosecha_ficha_vacia": int((x.con_ficha & (x.oc_cosecha == "")).sum()),
         "fechcast_vacia": int((x.con_ficha & x.FechCast.isna()).sum())}
    if cid == 746:
        r["deuda_abr_igual(±1)"] = int(((y.deuda_total - y.Deuda_Total_n).abs() <= 1).sum())
        r["capital_abr_igual(±1)"] = int(((y.capital - y.Capital_n).abs() <= 1).sum())
        r["diasmora_abr_igual"] = int((y.dias_mora == y.Dias_Mora_n).sum())
    filas.append(r)
res = pd.DataFrame(filas).set_index("campana")
res.to_csv(CARP / "auditoria_por_campana.csv")
pd.set_option("display.width", 250)
print("\n" + res.T.to_string())

# Cobertura de la asignación: ops del banco por campaña
ops_por_camp = {cid: set(m.loc[(m.Campana_id == cid) & m.en_banco, "op"]) for cid in CAMP}
todas = set().union(*ops_por_camp.values())
print(f"\nAsignación del banco: {len(b):,} ops · en alguna campaña 2026: {len(todas):,} · en ninguna: {len(b)-len(todas):,}")
print("  ops del banco en abril que siguen en noviembre:", len(ops_por_camp[746] & ops_por_camp[801]),
      "· salieron entre abril y noviembre:", len(ops_por_camp[746] - ops_por_camp[801]),
      "· en noviembre pero no en abril:", len(ops_por_camp[801] - ops_por_camp[746]))
# Detalle de diferencias (PII, solo en carpeta)
m[m.en_banco & (m.documento.astype(str).str.strip() != m.doc_b)][["Campana_id", "op", "documento", "doc_b"]] \
    .to_csv(CARP / "detalle_doc_distinto.csv", index=False)
m[~m.en_banco][["Campana_id", "op", "cosecha"]].to_csv(CARP / "detalle_no_en_banco.csv", index=False)
print(f"Tiempo {time.time()-t0:.0f} s")
