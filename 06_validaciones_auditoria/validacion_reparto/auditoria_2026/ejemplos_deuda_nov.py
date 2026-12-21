"""Equipo · SOLO LECTURA (parquet de la auditoría + CSV del banco): deuda total de noviembre (801) vs banco. Ejemplos con DNI para Analista."""
from pathlib import Path
import pandas as pd

CARP = Path(r"C:\Users\usuario\Downloads\validacion_reparto_202604\auditoria_2026")
bd = pd.read_parquet(CARP / "_bd_obligacion_2026.parquet")
b = pd.read_csv(r"C:\Users\usuario\Downloads\reparto_202604_cartera_r.csv", dtype=str, keep_default_na=False,
                usecols=["nroperacion_empresa", "Numero_Documento", "Deuda_Total", "Capital", "Cartera"])
b["op"] = b.nroperacion_empresa.str.strip(); b["dni"] = b.Numero_Documento.str.lstrip("'")
b["deuda_banco"] = pd.to_numeric(b.Deuda_Total, errors="coerce"); b["capital_banco"] = pd.to_numeric(b.Capital, errors="coerce")
nov = bd[bd.Campana_id == 801][["op", "documento", "deuda_total", "capital", "fecha_asignacion"]].rename(
    columns={"deuda_total": "deuda_nov", "capital": "capital_nov"})
abr = bd[bd.Campana_id == 746][["op", "deuda_total"]].rename(columns={"deuda_total": "deuda_abr"})
m = nov.merge(b[["op", "dni", "deuda_banco", "capital_banco", "Cartera"]], on="op").merge(abr, on="op", how="left")
m["dif"] = (m.deuda_nov - m.deuda_banco).round(2)
m["grupo"] = pd.cut(m.dif, [-1e12, -1, 1, 1e12], labels=["BD_menor", "igual", "BD_mayor"])
m["asig"] = m.fecha_asignacion.astype(str)
print("Noviembre:", m.grupo.value_counts().to_dict())
print("Por fecha_asignacion:", pd.crosstab(m.asig, m.grupo).sort_values("BD_menor", ascending=False).head(5).to_dict("index"))
print("BD_menor · deuda_nov == capital_banco (±1):", int((((m.deuda_nov - m.capital_banco).abs() <= 1) & (m.grupo == "BD_menor")).sum()))
print("¿deuda nov igual a la de abril?:", int(((m.deuda_nov - m.deuda_abr).abs() <= 1).sum()), "de", len(m))
print("Diferencia (BD_menor) mediana:", m.loc[m.grupo == "BD_menor", "dif"].median())
cols = ["dni", "op", "Cartera", "asig", "deuda_nov", "deuda_abr", "deuda_banco", "capital_banco", "dif"]
ej = pd.concat([m[m.grupo == "BD_menor"].sort_values("dif").head(3),
                m[m.grupo == "BD_menor"].sample(4, random_state=1),
                m[m.grupo == "igual"].sample(2, random_state=1),
                m[m.grupo == "BD_mayor"].head(1)])
pd.set_option("display.width", 250)
print(ej[cols].to_string(index=False))
m[m.grupo != "igual"][cols].sort_values("dif").to_csv(CARP / "deuda_nov_distinta.csv", index=False)
