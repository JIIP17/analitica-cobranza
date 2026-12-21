"""Equipo: verificación SOLO SELECT en la PRINCIPAL (clave de escritura, sesión READ ONLY), todas las campañas de la lista."""
import time
import pandas as pd, pymysql
from dotenv import dotenv_values
from sqlalchemy.engine import make_url

L = pd.read_csv(r"C:\Users\usuario\Downloads\validacion_reparto_202604\cambios_abr_oct\cambios_cosecha_abr_oct.csv",
                dtype={"idObligacion": "int64", "Campana_id": "int64"}, keep_default_na=False,
                converters={"cosecha_actual": str, "cosecha_nueva": str})
u = make_url(dotenv_values(r"C:\Users\usuario\Desktop\EMPRESA\Analista\cargador-cartera_b-activa\.env.local")["DB_WRITE_URL"])
t = time.time()
con = pymysql.connect(host=u.host, user=u.username, password=u.password, database=u.database or "bd_crm",
                      port=int(u.port or 3306), connect_timeout=20, read_timeout=300)
print(f"Conectado a la principal en {time.time()-t:.1f} s")
tot = dict(hechas=0, pendientes=0, otro=0, noexiste=0)
with con.cursor() as c:
    c.execute("SET SESSION TRANSACTION READ ONLY")
    for cid in [797, 789, 785, 776, 768, 757, 746]:
        x = L[L.Campana_id == cid]
        c.execute("SELECT idObligacion, IFNULL(cosecha,'') FROM obligacion WHERE Campana_id = %s", (cid,))
        bd = dict(c.fetchall())
        act = x.idObligacion.map(bd)
        h = int((act == x.cosecha_nueva).sum()); p = int((act == x.cosecha_actual).sum())
        n = int(act.isna().sum()); o = len(x) - h - p - n
        tot["hechas"] += h; tot["pendientes"] += p; tot["otro"] += o; tot["noexiste"] += n
        print(f"  {cid}: lista {len(x):,} · hechas {h:,} · pendientes {p:,} · otro valor {o:,} · no existen {n:,}")
con.close()
print("TOTAL", tot)
