# -*- coding: utf-8 -*-
"""
Prueba del cargador del IVR con DATOS FALSOS, en un MySQL DESECHABLE (ANALISIS-015, Equipo). Nunca contra la base real ni el RDS.
Crea un Crm_Sistema falso (esquema crm_sx_falso_prueba), archivos de IVR falsos en una carpeta temporal, corre el cargador dos
veces y compara con lo esperado. Requiere un MySQL de prueba vacío con bd_historico instalado (01 y 02) y la clave de root.

Uso: python prueba_cargador.py --servidor-desechable --puerto 3307 --root-clave "" [--carpeta-cargador ../cargador]
"""
import argparse
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile

import pandas as pd
import pymysql

ap = argparse.ArgumentParser()
ap.add_argument("--servidor-desechable", action="store_true", required=True)
ap.add_argument("--host", default="127.0.0.1")
ap.add_argument("--puerto", type=int, default=3307)
ap.add_argument("--root-clave", default="")
ap.add_argument("--carpeta-cargador", default=os.path.join(os.path.dirname(__file__), "..", "cargador"))
a = ap.parse_args()
if a.host not in ("127.0.0.1", "localhost"):
    sys.exit("Solo contra un MySQL desechable local")

raiz = pymysql.connect(host=a.host, port=a.puerto, user="root", password=a.root_clave, autocommit=True, charset="utf8mb4")
cur = raiz.cursor()
cur.execute("SELECT COUNT(*) FROM bd_historico.ht_archivo")
if cur.fetchone()[0]:
    sys.exit("bd_historico ya tiene archivos: esta prueba es solo para una base desechable vacía")

# ───────────── Crm_Sistema falso (columnas que lee la copia + una columna de nombres que NO debe copiarse)
for s in [
    "DROP DATABASE IF EXISTS crm_sx_falso_prueba", "CREATE DATABASE crm_sx_falso_prueba", "USE crm_sx_falso_prueba",
    "CREATE TABLE campana (idCampana INT PRIMARY KEY, Cartera_id INT, nombre VARCHAR(255), fecha_inicio DATE, fecha_fin DATE, activo TINYINT, eliminado TINYINT)",
    "CREATE TABLE deudor (idDeudor INT PRIMARY KEY, documento VARCHAR(14) UNIQUE, tipo_doc VARCHAR(10), activo TINYINT, fallecido TINYINT, nombres VARCHAR(100))",
    """CREATE TABLE obligacion (idObligacion INT PRIMARY KEY, Campana_id INT, Deudor_id INT, nrooperacion VARCHAR(50), producto VARCHAR(255),
       moneda VARCHAR(5), capital FLOAT, deuda_total FLOAT, deuda_vencida FLOAT, monto_campania FLOAT, desc_campania VARCHAR(100), IdSegmento INT,
       cosecha VARCHAR(50), fecha_vencimiento VARCHAR(20), Tipo_InicioGestion INT, activo TINYINT, eliminado TINYINT, retirado TINYINT)""",
    """CREATE TABLE telefono (idTelefono INT PRIMARY KEY, Deudor_id INT, numero VARCHAR(20), TipoCtoBusqueda INT, Origen_id INT, ProveedorOrigen_id INT,
       OperadorTelfOrigen_id INT, plan_regulador VARCHAR(40), observacion VARCHAR(255), Timbra TINYINT, ValidoCall INT, NroGest_CallTel INT,
       Mejor_ges_id INT, activo TINYINT, eliminado TINYINT, fecha_registro DATETIME)""",
    """INSERT INTO campana VALUES (782,57,'Agosto 2026','2026-08-01','2026-08-31',0,0),(788,57,'Septiembre 2026','2026-09-01','2026-09-30',0,0),
       (793,57,'Octubre 2026','2026-10-01','2026-10-31',1,0),(790,19,'Cartera_C setiembre','2026-09-01','2026-09-30',0,0)""",
    """INSERT INTO deudor VALUES (1001,'01234567','DNI',1,0,'NOMBRE FALSO UNO'),(1002,'45678912','DNI',1,0,'NOMBRE FALSO DOS'),
       (1003,'20123456789','RUC',1,0,'EMPRESA FALSA'),(1004,'07654321','DNI',1,1,'FALLECIDO FALSO'),(2001,'99999999','DNI',1,0,'OTRA CARTERA')""",
    """INSERT INTO obligacion VALUES
       (30000001,782,1001,'OP1','Prestamo   personal','S',1500.5,2000,1800,900,'85%',10,'COD_DQ01','2026-08-31',0,1,0,0),
       (30000002,782,1002,'OP2','Tarjeta','D',300,350,300,100,'S/ 50.00',10,'CARTERA_E01','2026-08-31',2,1,0,0),
       (31000001,788,1001,'OP1','Prestamo personal','S',1500.5,2000,1800,900,'85%',11,'COD_DQ01','2026-09-30',0,1,0,0),
       (31000002,788,1002,'OP2','Tarjeta','D',300,350,300,100,'S/ 50.00',11,'CARTERA_E01','2026-09-30',1,1,0,0),
       (31000003,788,1003,'OP3','Pyme','S',15000,16000,15500,8000,'60%',11,'COD_IB01','no es fecha',NULL,1,0,0),
       (31000004,788,1004,'OP4','Prestamo','S',800,900,850,400,'80%',11,'COD_DQ03','2026-09-30',3,1,0,0),
       (32000001,793,1001,'OP1','Prestamo personal','S',1500.5,2000,1800,900,'85%',12,'COD_DQ01','2026-10-31',0,1,0,0),
       (32000002,793,1002,'OP2','Tarjeta','D',300,350,300,100,'S/ 50.00',12,'CARTERA_E01','2026-10-31',2,1,0,0),
       (32000003,793,1003,'OP3','Pyme','S',15000,16000,15500,8000,'60%',12,'COD_IB01','2026-10-31',0,1,0,0),
       (32000004,793,1004,'OP4','Prestamo','S',800,900,850,400,'80%',12,'COD_DQ03','2026-10-31',3,1,0,0),
       (39000001,790,2001,'OPX','Otro','S',100,100,100,50,'50%',1,'REF01','2026-09-30',0,1,0,0)""",
    """INSERT INTO telefono VALUES
       (5001,1001,'987654321',1,2,3,4,'PREPAGO','texto libre con un nombre',1,1,5,0,1,0,'2026-05-01 10:00:00'),
       (5002,1002,'51912345678',1,2,3,4,'POSTPAGO',NULL,1,1,2,0,1,0,'2026-05-01 10:00:00'),
       (5003,1003,'9A8765432',13,2,3,4,NULL,NULL,0,0,0,0,1,0,'2026-06-01 10:00:00'),
       (5004,1004,'965432100',1,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,1,0,NULL),
       (5005,1004,'0123456789012',1,2,3,4,NULL,NULL,0,0,0,0,1,0,'2026-06-01 10:00:00'),
       (5006,2001,'999888777',1,2,3,4,NULL,NULL,0,0,0,0,1,0,'2026-06-01 10:00:00')""",
    "DROP USER IF EXISTS 'crm_sx_lectura'@'%'", "CREATE USER 'crm_sx_lectura'@'%' IDENTIFIED BY 'lecturaPrueba123'",
    "GRANT SELECT ON crm_sx_falso_prueba.* TO 'crm_sx_lectura'@'%'",
    "DROP USER IF EXISTS 'ht_carga'@'%'", "CREATE USER 'ht_carga'@'%' IDENTIFIED BY 'cargaPrueba123'",
    "GRANT SELECT, INSERT, UPDATE, DELETE, CREATE TEMPORARY TABLES ON bd_historico.* TO 'ht_carga'@'%'",
]:
    cur.execute(s)

# ───────────── Archivos de IVR falsos
tmp = tempfile.mkdtemp(prefix="ivr_prueba_")
sal = tempfile.mkdtemp(prefix="salidas_prueba_")
CAB = ["ID-Campana", "Nombre campana", "Numero marcado", "Digito marcado", "Codigo cliente", "Nombre cliente", "Campo 1", "Campo 2",
       "Segundos hablados", "Estado", "Codigo ISDN", "Destino", "Fecha de inicio", "Hora de inicio", "Codigo-identificador"]
MOV = "Peru - Mobile - Movistar"


def fila(num, dig, cc, doc, seg, est, isdn, fecha, hora, idp, dest=MOV, camp="101", nom="20260803 IVR CAJ03 1"):
    return [camp, nom, num, dig, cc, doc, "", "", seg, est, isdn, dest, fecha, hora, idp]


f1 = [
    fila("51987654321", "1", "30000001", "01234567", "0:01:05", "Llamada contestada", "16", "3/08/2026", "10:15:00", "ID-0001"),
    fila("987654321", "", "30000002", "45678912", "0:00:20", "Llamada contestada", "16", "03/08/2026", "10:16:00", "ID-0002"),
    fila("987654321", "-1", "30000001", "01234567", "0:00:03", "Llamada contestada", "16", "03/08/2026", "10:17:00", "ID-0003"),
    fila("987654321", "5", "30000002", "45678912", "0:00:09", "Llamada contestada", "16", "03/08/2026", "10:18:00", "ID-0004"),
] + [fila("987654321", "", "30000001", "01234567", "0:00:00", "Revisar numero", c, "03/08/2026", f"11:0{i}:00", f"ID-01{i}")
     for i, c in enumerate(["19", "17", "18", "21", "38", "1", "22", "31"])] + [
    fila("987654321", "1", "Test de audio", "1234567", "0:00:30", "Llamada contestada", "16", "04/08/2026", "09:00:00", "ID-0201"),
    fila("900000000", "", "", "45678912", "0:00:10", "Llamada contestada", "16", "04/08/2026", "09:01:00", "ID-0202"),
    fila("999888777", "1", "39000001", "99999999", "0:00:10", "Llamada contestada", "16", "04/08/2026", "09:02:00", "ID-0203"),
]
assert len(f1) == 15
with open(os.path.join(tmp, "reporte-20260803 IVR CAJ03 1.csv"), "w", encoding="utf-8", newline="") as fh:
    fh.write(",".join(CAB) + "\r\n" + "".join(",".join(r) + "\r\n" for r in f1))
shutil.copy(os.path.join(tmp, "reporte-20260803 IVR CAJ03 1.csv"), os.path.join(tmp, "zz copia de reporte.csv"))

f3 = [
    fila("987654321", "1", "31000001", "01234567", "45", "Llamada contestada", "16", "01/09/2026", "09:00:00", "ID-1001", "Peru - Mobile - Claro", "201", "Campaña Sétimo"),
    fila("987654321", "1", "31000001", "01234567", "45", "Llamada contestada", "16", "31/02/2026", "09:00:00", "ID-1002", camp="201", nom="Campaña Sétimo"),
    fila("ABC", "1", "31000001", "01234567", "45", "Llamada contestada", "16", "01/09/2026", "09:05:00", "ID-1003", camp="201", nom="Campaña Sétimo"),
    fila("1234567890123", "1", "31000001", "01234567", "45", "Llamada contestada", "16", "01/09/2026", "09:06:00", "ID-1004", camp="201", nom="Campaña Sétimo"),
    fila("987654321", "1", "31000001", "01234567", "45", "Llamada contestada", "16", "01/09/2026", "09:07:00", "ID-1005", camp="201", nom="Campaña Sétimo") + ["sobra"],
    fila("987654321", "1", "31000001", "01234567", "45", "Llamada contestada", "16", "01/09/2026", "09:00:00", "ID-1001", "Peru - Mobile - Claro", "201", "Campaña Sétimo"),
    fila("51987654321", "1", "30000001", "01234567", "0:01:05", "Llamada contestada", "16", "3/08/2026", "10:15:00", "ID-0001"),
    fila("965432100", "", "Test de audio", "07654321", "12", "Llamada contestada", "16", "15/09/2026", "15:00:00", "ID-1008", camp="201", nom="Campaña Sétimo"),
    fila("987654321", "", "Test de audio", "01234567", "12", "Llamada contestada", "16", "31/10/2026", "15:00:00", "ID-1009", camp="201", nom="Campaña Sétimo"),
]
with open(os.path.join(tmp, "reporte-20260901 IVR CARTERA_E.csv"), "w", encoding="cp1252", newline="") as fh:
    fh.write("Reporte de campaña IVR\r\n\r\n" + ";".join(CAB) + "\r\n")
    for i, r in enumerate(f3):
        fh.write(";".join(r) + "\r\n")
        if i == 4:
            fh.write(";" * 14 + "\r\n")          # línea vacía con separadores
    fh.write("Total;9\r\n")

x = pd.DataFrame([fila("987654321", "1", "32000001", "01234567", "0:00:40", "Llamada contestada", "16", "05/10/2026", "11:00:00", "ID-2001"),
                  fila("965432100", "", "32000004", "07654321", "0:00:00", "Revisar numero", "19", "05/10/2026", "11:01:00", "ID-2002"),
                  fila("912345678", "1", "32000002", "45678912", "0:00:15", "Llamada contestada", "16", "x", "08:30:00", "ID-2003")], columns=CAB, dtype=object)
x.loc[2, "Fecha de inicio"] = dt.datetime(2026, 10, 6)
x.to_excel(os.path.join(tmp, "IVR octubre.xlsx"), index=False)
with open(os.path.join(tmp, "foto_diaria.csv"), "w", encoding="utf-8") as fh:
    fh.write("Doc_Cartera,Cartera,TotalCapital\n01234567,Cartera_A,1500\n")
os.makedirs(os.path.join(tmp, "Errores"))
shutil.copy(os.path.join(tmp, "reporte-20260803 IVR CAJ03 1.csv"), os.path.join(tmp, "Errores", "reporte-error.csv"))
with open(os.path.join(tmp, "reporte-sin-hora.csv"), "w", encoding="utf-8") as fh:
    fh.write(",".join(c for c in CAB if c != "Hora de inicio") + "\n")

# ───────────── Correr el cargador
env_crm_sx = os.path.join(sal, "crm_sistema_prueba.env")
with open(env_crm_sx, "w") as fh:
    fh.write(f"DB_HOST={a.host}\nDB_PORT={a.puerto}\nDB_USER=crm_sx_lectura\nDB_PASSWORD=lecturaPrueba123\nDB_NAME=crm_sx_falso_prueba\n"
             "DB_ESCRITURA_USER=no_debe_usarse\nDB_ESCRITURA_PASSWORD=no_debe_usarse\n")
entorno = dict(os.environ, HT_HOST=a.host, HT_PORT=str(a.puerto), HT_USER="ht_carga", HT_PASSWORD="cargaPrueba123",
               CRM_SISTEMA_ENV=env_crm_sx, HT_CARGADO_POR="prueba_Equipo", PYTHONPATH=os.path.abspath(a.carpeta_cargador))


def correr():
    p = subprocess.run([sys.executable, "-B", "-m", "cargador", "--salidas", sal, "ivr", "--carpeta", tmp], env=entorno,
                       capture_output=True, text=True)
    print(p.stdout[-3000:], p.stderr[-3000:])
    return p.returncode


fallas = []


def ok(cond, txt):
    print(("✅ " if cond else "❌ ") + txt)
    if not cond:
        fallas.append(txt)


ok(correr() == 0, "primera corrida con código 0")
q = lambda s: (cur.execute(s), cur.fetchall())[1]
estados = dict(q("SELECT nombre_archivo, estado FROM bd_historico.ht_archivo"))
ok(estados == {"reporte-20260803 IVR CAJ03 1.csv": "CARGADO", "reporte-20260901 IVR CARTERA_E.csv": "CARGADO", "IVR octubre.xlsx": "CARGADO"},
   f"se cargan 3 archivos (la copia, la foto, el de Errores y el sin hora no): {estados}")
crudas = dict(q("SELECT a.nombre_archivo, COUNT(*) FROM bd_historico.raw_ivr r JOIN bd_historico.ht_archivo a USING (archivo_id) GROUP BY 1"))
ok(crudas == {"reporte-20260803 IVR CAJ03 1.csv": 15, "reporte-20260901 IVR CARTERA_E.csv": 10, "IVR octubre.xlsx": 3}, f"filas crudas por archivo: {crudas}")
ev = dict(q("SELECT a.nombre_archivo, COUNT(*) FROM bd_historico.ht_evento e JOIN bd_historico.ht_archivo a USING (archivo_id) GROUP BY 1"))
ok(ev == {"reporte-20260803 IVR CAJ03 1.csv": 15, "reporte-20260901 IVR CARTERA_E.csv": 3, "IVR octubre.xlsx": 3}, f"eventos por archivo: {ev}")
rech = sorted(q("SELECT motivo, COUNT(*) FROM bd_historico.ht_archivo_rechazo GROUP BY 1"))
ok(rech == [("COLUMNAS", 2), ("DUPLICADO", 2), ("FECHA_ILEGIBLE", 1), ("NUMERO_INVALIDO", 2)], f"rechazos por motivo: {rech}")
ok(q("SELECT COUNT(*) FROM bd_historico.ht_archivo WHERE filas_cargadas + 0 <> filas_leidas OR filas_rechazadas + (SELECT COUNT(*) FROM bd_historico.ht_evento e WHERE e.archivo_id = ht_archivo.archivo_id) <> filas_leidas")[0][0] == 0,
   "filas leídas = crudas = eventos + rechazos, en cada archivo")
cod = dict(q("""SELECT r.nro_fila, e.codigo_ht FROM bd_historico.ht_evento e JOIN bd_historico.raw_ivr r USING (archivo_id, nro_fila)
                JOIN bd_historico.ht_archivo a USING (archivo_id) WHERE a.nombre_archivo LIKE 'reporte-20260803%'"""))
esperado = {1: 4102, 2: 4202, 3: 4203, 4: 4201, 5: 4301, 6: 4302, 7: 4303, 8: 4401, 9: 4402, 10: 4501, 11: 4501, 12: 4999, 13: 4102, 14: 4202, 15: 4102}
ok(cod == esperado, f"tipificación fila por fila: {cod}")
ok(q("SELECT anomalia FROM bd_historico.ht_evento e JOIN bd_historico.ht_archivo a USING (archivo_id) WHERE a.nombre_archivo LIKE 'reporte-20260803%' AND nro_fila = 12")[0][0] == "Q850_NO_CATALOGADA",
   "causa Q.850 31 (no catalogada) queda vacía, marcada y cae en 4999 (visible para revisar)")
atr = dict(q("SELECT metodo_atribucion, COUNT(*) FROM bd_historico.ht_evento GROUP BY 1"))
ok(atr == {"ID_OBLIGACION": 16, "DOC_NUMERO": 3, "SIN_ATRIBUIR": 2}, f"atribución: {atr}")
f13 = q("""SELECT e.documento, e.deudor_id, e.campana_id, e.telefono_id, e.anomalia, e.metodo_atribucion FROM bd_historico.ht_evento e
           JOIN bd_historico.ht_archivo a USING (archivo_id) WHERE a.nombre_archivo LIKE 'reporte-20260803%' AND e.nro_fila = 13""")[0]
ok(f13 == ("01234567", 1001, 782, 5001, "CODIGO_CLIENTE_TEXTO", "DOC_NUMERO"), f"«Test de audio» con DNI de 7 dígitos: cero reparado y atribuido por documento y número: {f13}")
f1r = q("""SELECT e.numero, e.operador, e.duracion_seg, e.fecha_hora, e.documento, e.campana_id, e.deudor_id, e.telefono_id FROM bd_historico.ht_evento e
           JOIN bd_historico.ht_archivo a USING (archivo_id) WHERE a.nombre_archivo LIKE 'reporte-20260803%' AND e.nro_fila = 1""")[0]
ok(f1r == ("987654321", "MOVISTAR", 65, dt.datetime(2026, 8, 3, 10, 15), "01234567", 782, 1001, 5001), f"fila 1 normalizada: {f1r}")
f3r = q("""SELECT e.nro_fila, e.duracion_seg, e.operador, e.campana_id, e.deudor_id, e.metodo_atribucion FROM bd_historico.ht_evento e
           JOIN bd_historico.ht_archivo a USING (archivo_id) WHERE a.nombre_archivo LIKE 'reporte-20260901%' ORDER BY 1""")
ok(list(f3r) == [(1, 45, "CLARO", 788, 1001, "ID_OBLIGACION"), (8, 12, "MOVISTAR", 788, 1004, "DOC_NUMERO"), (9, 12, "MOVISTAR", 793, 1001, "DOC_NUMERO")],
   f"archivo cp1252 con cabecera en la línea 3 y separador «;»: {f3r}")
ok(q("SELECT nombre_campana FROM bd_historico.raw_ivr r JOIN bd_historico.ht_archivo a USING (archivo_id) WHERE a.nombre_archivo LIKE 'reporte-20260901%' AND nro_fila = 1")[0][0] == "Campaña Sétimo",
   "acentos del archivo cp1252 guardados bien en la cruda")
xl = q("""SELECT e.fecha_hora, e.campana_id FROM bd_historico.ht_evento e JOIN bd_historico.ht_archivo a USING (archivo_id)
          WHERE a.nombre_archivo = 'IVR octubre.xlsx' ORDER BY e.nro_fila""")
ok(list(xl) == [(dt.datetime(2026, 10, 5, 11, 0), 793), (dt.datetime(2026, 10, 5, 11, 1), 793), (dt.datetime(2026, 10, 6, 8, 30), 793)], f"xlsx (con una fecha como celda de fecha): {xl}")
crm = dict(q("SELECT tabla_origen, filas_ultima FROM bd_historico.ht_copia_crm"))
ok(crm == {"campana": 3, "obligacion": 10, "deudor": 4, "telefono": 4}, f"copia de Crm_Sistema solo de la 57 (sin la cartera 19; teléfono de 13 caracteres omitido): {crm}")
ok(q("SELECT documento FROM bd_historico.crm_deudor WHERE deudor_id = 1001")[0][0] == "01234567", "documento copiado como texto, con su cero")
ok(q("SELECT COUNT(*) FROM information_schema.columns WHERE table_schema = 'bd_historico' AND table_name = 'crm_deudor' AND column_name LIKE '%nombre%'")[0][0] == 0,
   "crm_deudor no tiene nombres")
ok(dict(q("SELECT telefono_id, IFNULL(numero_norm, '-') FROM bd_historico.crm_telefono")) == {5001: "987654321", 5002: "912345678", 5003: "-", 5004: "965432100"},
   "teléfonos: 51 quitado, con letras queda vacío")
ok(q("SELECT IFNULL(tipo_inicio_gestion, -9) FROM bd_historico.crm_obligacion_mes WHERE obligacion_id = 31000003")[0][0] == -9, "Tipo_InicioGestion vacío se copia vacío (no se inventa)")
ok(q("SELECT COUNT(*) FROM bd_historico.crm_obligacion_mes WHERE fecha_vencimiento IS NULL")[0][0] == 1, "fecha_vencimiento ilegible queda vacía")

# segunda corrida: nada nuevo
n_antes = q("SELECT (SELECT COUNT(*) FROM bd_historico.raw_ivr), (SELECT COUNT(*) FROM bd_historico.ht_evento), (SELECT COUNT(*) FROM bd_historico.ht_archivo_rechazo)")[0]
ok(correr() == 0, "segunda corrida con código 0")
n_despues = q("SELECT (SELECT COUNT(*) FROM bd_historico.raw_ivr), (SELECT COUNT(*) FROM bd_historico.ht_evento), (SELECT COUNT(*) FROM bd_historico.ht_archivo_rechazo)")[0]
ok(n_antes == n_despues, f"volver a cargar no agrega nada: {n_antes} → {n_despues}")

# salidas sin datos personales
txt = ""
for f in os.listdir(sal):
    if f.startswith("carga_ivr_"):
        txt += open(os.path.join(sal, f), encoding="utf-8-sig").read()
ultimo = sorted(f for f in os.listdir(sal) if f.startswith("carga_ivr_") and f.endswith(".json"))[-1]
estados2 = {r["archivo"]: r["estado"] for r in json.load(open(os.path.join(sal, ultimo), encoding="utf-8"))["archivos"]}
ok(set(estados2.values()) == {"OMITIDO_YA_CARGADO", "NO_ES_IVR", "RECHAZADO_COLUMNAS"} and "Errores/reporte-error.csv" not in estados2,
   f"segunda corrida: {estados2}")
ok(not any(s in txt for s in ("01234567", "45678912", "987654321", "965432100", "07654321", "NOMBRE FALSO")), "los resúmenes no traen DNI, números ni nombres")

print(f"\n{'TODO OK' if not fallas else str(len(fallas)) + ' FALLAS'}")
shutil.rmtree(tmp)
shutil.rmtree(sal)
cur.execute("DROP DATABASE crm_sx_falso_prueba")
sys.exit(1 if fallas else 0)
