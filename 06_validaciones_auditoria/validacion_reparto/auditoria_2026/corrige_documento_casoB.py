"""Equipo · TAREA-086 · corrige deudor.documento de 3 empresas (RUC mal escrito) con el RUC del banco. Analista «si» 2026-11-20.
Respaldo previo; seguro: solo si el documento sigue igual y el RUC nuevo no existe en otro deudor."""
import time
import pandas as pd, pymysql
from dotenv import dotenv_values
from sqlalchemy.engine import make_url

CAMBIOS = [(1263853, "2000000000001", "20000000000"),
           (1264267, "20000000000001", "20000000000"),
           (398245, "20000000000002", "20000000000")]
CARP = r"C:\Users\usuario\Downloads\validacion_reparto_202604\auditoria_2026"
u = make_url(dotenv_values(r"C:\Users\usuario\Desktop\EMPRESA\Analista\cargador-cartera_b-activa\.env.local")["DB_WRITE_URL"])
con = pymysql.connect(host=u.host, user=u.username, password=u.password, database=u.database or "bd_crm",
                      port=int(u.port or 3306), connect_timeout=20, read_timeout=60, autocommit=True)
c = con.cursor()
ids = [x[0] for x in CAMBIOS]
c.execute(f"SELECT idDeudor, tipo_doc, documento FROM deudor WHERE idDeudor IN ({','.join(['%s']*3)})", ids)
resp = pd.DataFrame(c.fetchall(), columns=["idDeudor", "tipo_doc", "documento"])
ruta = f"{CARP}\\respaldo_documento_casoB_{time.strftime('%Y%m%d_%H%M%S')}.csv"
resp.to_csv(ruta, index=False)
print("Respaldo:", ruta.split("\\")[-1], "·", resp.values.tolist())
for idd, viejo, nuevo in CAMBIOS:
    c.execute("SELECT COUNT(*) FROM deudor WHERE documento = %s AND idDeudor <> %s", (nuevo, idd))
    if c.fetchone()[0]:
        print(f"  {idd}: NO se cambia, el RUC {nuevo} ya existe en otro deudor"); continue
    n = c.execute("UPDATE deudor SET documento = %s WHERE idDeudor = %s AND documento = %s", (nuevo, idd, viejo))
    print(f"  {idd}: {viejo} → {nuevo} · filas {n}")
c.execute(f"SELECT idDeudor, tipo_doc, documento FROM deudor WHERE idDeudor IN ({','.join(['%s']*3)})", ids)
print("Verificación (principal):", c.fetchall())
con.close()
