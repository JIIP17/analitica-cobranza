# Top N de Ilocalizados (cartera 57) según el XGBoost en producción (A2v2-XGB-20261022).
# Uso: python top_ilocalizados_xgb.py "<carpeta Estrategia dd-mm (...)>" [N=30]
# Lee telefono_manejo.csv (prioridad y score_modelo vienen de obligacion, escritos por el modelo),
# filtra Tipo_InicioGestion = Ilocalizado, quita los que ya pagaron en el mes (PAGO_EN_EL_MES o en Pagos.csv)
# y ordena por score_modelo (100 = primero del orden XGBoost prob × capital^0.25). Sin regla de Ilocalizados.
# Salida: top<N>_ilocalizados_xgb_<fecha>.xlsx en la misma carpeta (hojas Clientes y Telefonos). Solo lectura de archivos.
import sys, os, re
import pandas as pd

carpeta = sys.argv[1]
N = int(sys.argv[2]) if len(sys.argv) > 2 else 30
lee = lambda f: pd.read_csv(os.path.join(carpeta, f), dtype=str, encoding="utf-8-sig")

t = lee("telefono_manejo.csv")
t = t[(t.Cartera == "Cartera_A") & (t.Tipo_InicioGestion == "Ilocalizado")].copy()
t["score"] = pd.to_numeric(t.score_modelo, errors="coerce")
pagos = lee("Pagos.csv"); pagos = pagos[pagos.Cartera == "Cartera_A"]
pagaron = set(pagos.documento)
alarmas = lee("Alarmas.csv"); alarmas = alarmas[alarmas.nombre == "Cartera_A"]
try:
    comp = lee([f for f in os.listdir(carpeta) if f.startswith("compromisos_")][0])
    con_comp = set(comp.Doc_Cartera)
except Exception:
    con_comp = set()

base = t[(t.prioridad != "PAGO_EN_EL_MES") & ~t.Doc_Cartera.isin(pagaron) & t.score.notna()]
cli = (base.groupby("Doc_Cartera")
       .agg(Cliente=("NombreDeudor", "first"), prioridad=("prioridad", "first"), score_modelo=("score", "first"),
            capital=("TotalCapital", lambda s: pd.to_numeric(s).max()), deuda=("TotalDeuda", lambda s: pd.to_numeric(s).max()),
            dscto_campania=("desc_campania", "first"), monto_campania=("monto_campania", "first"),
            cosecha=("cosecha", "first"), n_telefonos=("Numero", "nunique"),
            tel_con_contacto_directo=("MejorEstadoContacto", lambda s: (s == "Contacto Directo").sum()),
            ultima_gestion=("FechaUltimaGestion", "max"), asesor_id=("Operador_id", "first"))
       .reset_index().sort_values("score_modelo", ascending=False).head(N))
cli.insert(0, "puesto", range(1, len(cli) + 1))
cli["alarma_activa"] = cli.Doc_Cartera.isin(set(alarmas.Documento)).map({True: "Sí", False: ""})
cli["compromiso_mes"] = cli.Doc_Cartera.isin(con_comp).map({True: "Sí", False: ""})
tel = (base[base.Doc_Cartera.isin(cli.Doc_Cartera)]
       [["Doc_Cartera", "NombreDeudor", "Numero", "tipoCtobusqueda", "observacion", "MejorEstadoContacto",
         "MejorResultadoGestion", "Anio_telf", "plan_regulador"]].drop_duplicates(["Doc_Cartera", "Numero"]))
orden = {"Contacto Directo": 0, "Contacto Indirecto": 1, "Por Determinar": 2, "Sin Contacto": 3, "Sin Gestión": 4}
tel["_o"] = tel.MejorEstadoContacto.map(orden).fillna(9)
tel = (tel.merge(cli[["Doc_Cartera", "puesto"]]).sort_values(["puesto", "_o"]).drop(columns="_o"))

m = re.search(r"Estrategia (\d\d)-(\d\d)", carpeta)
fecha = f"2026-{m.group(2)}-{m.group(1)}" if m else "sin_fecha"
salida = os.path.join(carpeta, f"top{N}_ilocalizados_xgb_{fecha}.xlsx")
with pd.ExcelWriter(salida) as w:
    cli.to_excel(w, sheet_name="Clientes", index=False)
    tel.to_excel(w, sheet_name="Telefonos", index=False)
print(f"Ilocalizados en base: {t.Doc_Cartera.nunique()} · sin pago en el mes: {base.Doc_Cartera.nunique()} · top {len(cli)}")
print(cli.prioridad.value_counts().to_dict(), "score", cli.score_modelo.min(), "-", cli.score_modelo.max())
print("con alarma:", (cli.alarma_activa == "Sí").sum(), "· con compromiso:", (cli.compromiso_mes == "Sí").sum(),
      "· teléfonos:", len(tel), "· con CD en algún teléfono:", (cli.tel_con_contacto_directo > 0).sum())
print(salida)
