# -*- coding: utf-8 -*-
"""
Prueba de la tipificación IVR v2 (ANALISIS-022, Equipo, 29-oct-2026) con DATOS FALSOS en un MySQL DESECHABLE. Nunca contra la
base real. Se corre DESPUÉS de prueba_cargador.py, sobre la misma base desechable (usa sus datos y su Crm_Sistema falso).

Comprueba: carga bajo v1 de un archivo con 0, −1, vacío y otra tecla; instalación de 03 (dos veces); cálculo sin escribir;
rechazo con --esperado-cambios equivocado (sin cambios); aplicación; que solo cambian los códigos del 0 y del −1; que la
cruda y las demás columnas no cambian; segunda pasada sin cambios; carga nueva ya en v2; y la V3 del validador (v1.3.0)
contra la v2 sin diferencias.

Uso: python prueba_tipificacion_v2.py --servidor-desechable --puerto 3307 --root-clave ""
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile

import pymysql

ap = argparse.ArgumentParser()
ap.add_argument("--servidor-desechable", action="store_true", required=True)
ap.add_argument("--host", default="127.0.0.1")
ap.add_argument("--puerto", type=int, default=3307)
ap.add_argument("--root-clave", default="")
a = ap.parse_args()
if a.host not in ("127.0.0.1", "localhost"):
    sys.exit("Solo contra un MySQL desechable local")
AQUI = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(AQUI)
CARGADOR = os.path.join(BASE, "cargador")

raiz = pymysql.connect(host=a.host, port=a.puerto, user="root", password=a.root_clave, autocommit=True, charset="utf8mb4",
                       database="bd_historico")
cur = raiz.cursor()


def uno(sql, p=None):
    cur.execute(sql, p)
    return cur.fetchall()


fallas = []


def ok(cond, txt):
    print(("✅ " if cond else "❌ ") + txt)
    if not cond:
        fallas.append(txt)


ok(uno("SELECT COUNT(*) FROM ht_evento WHERE canal='IVR'")[0][0] > 0, "hay eventos de prueba_cargador.py")
ok(uno("SELECT COUNT(*) FROM map_tipif_ht WHERE canal='IVR' AND version=2")[0][0] == 0, "la v2 todavía no está instalada")

# ───────────── Archivo nuevo cargado con v1: 0, −1, vacío, otra tecla
CAB = ["ID-Campana", "Nombre campana", "Numero marcado", "Digito marcado", "Codigo cliente", "Nombre cliente", "Campo 1", "Campo 2",
       "Segundos hablados", "Estado", "Codigo ISDN", "Destino", "Fecha de inicio", "Hora de inicio", "Codigo-identificador"]


def fila(dig, hora, idp, cc="32000001", doc="01234567", est="Llamada contestada", isdn="16"):
    return ["301", "20261007 IVR PRUEBA V2", "987654321", dig, cc, doc, "", "", "0:00:20", est, isdn,
            "Peru - Mobile - Movistar", "07/10/2026", hora, idp]


def escribir(carpeta, nombre, filas):
    with open(os.path.join(carpeta, nombre), "w", encoding="utf-8", newline="") as fh:
        fh.write(",".join(CAB) + "\r\n" + "".join(",".join(r) + "\r\n" for r in filas))


tmp = tempfile.mkdtemp(prefix="ivr_v2_")
sal = tempfile.mkdtemp(prefix="sal_v2_")
escribir(tmp, "reporte-20261007 IVR PRUEBA V2.csv",
         [fila("0", "10:00:00", "V2-1"), fila("0", "10:01:00", "V2-2"), fila("-1", "10:02:00", "V2-3"),
          fila("", "10:03:00", "V2-4"), fila("7", "10:04:00", "V2-5"), fila("1", "10:05:00", "V2-6"),
          fila("", "10:06:00", "V2-7", est="Revisar numero", isdn="1")])

env_crm_sx = os.path.join(sal, "crm_sistema_prueba.env")
with open(env_crm_sx, "w") as fh:
    fh.write(f"DB_HOST={a.host}\nDB_PORT={a.puerto}\nDB_USER=crm_sx_lectura\nDB_PASSWORD=lecturaPrueba123\nDB_NAME=crm_sx_falso_prueba\n")
entorno = dict(os.environ, HT_HOST=a.host, HT_PORT=str(a.puerto), HT_USER="ht_carga", HT_PASSWORD="cargaPrueba123",
               CRM_SISTEMA_ENV=env_crm_sx, HT_CARGADO_POR="prueba_Equipo_v2", PYTHONPATH=CARGADOR)


def cargador(*args):
    p = subprocess.run([sys.executable, "-B", "-m", "cargador", "--salidas", sal, *args], env=entorno, capture_output=True, text=True)
    print(p.stdout[-2500:], p.stderr[-2500:])
    return p.returncode


def ultimo_json(prefijo):
    f = sorted(x for x in os.listdir(sal) if x.startswith(prefijo) and x.endswith(".json"))[-1]
    with open(os.path.join(sal, f), encoding="utf-8") as fh:
        return json.load(fh)


ok(cargador("ivr", "--carpeta", tmp, "--sin-copia-crm") == 0, "carga del archivo de prueba con la v1")
cod_v1 = dict(uno("""SELECT e.id_proveedor, e.codigo_ht FROM ht_evento e WHERE e.id_proveedor LIKE 'V2-%'"""))
ok(cod_v1 == {"V2-1": 4201, "V2-2": 4201, "V2-3": 4203, "V2-4": 4202, "V2-5": 4201, "V2-6": 4102, "V2-7": 4501},
   f"códigos v1 del archivo nuevo: {cod_v1}")

FIRMA = """SELECT COUNT(*), SUM(CRC32(CONCAT_WS('|', evento_id, canal, proveedor_id, archivo_id, nro_fila, IFNULL(cartera_id,''),
           IFNULL(campana_id,''), IFNULL(deudor_id,''), IFNULL(obligacion_id,''), IFNULL(telefono_id,''), IFNULL(documento,''), numero,
           fecha_hora, n_intentos, estado_crudo, IFNULL(causa_q850,''), IFNULL(duracion_seg,''), IFNULL(digito,''),
           IFNULL(id_proveedor,''), metodo_atribucion, IFNULL(anomalia,'')))) FROM ht_evento WHERE canal='IVR'"""
CRUDA = "SELECT COUNT(*), SUM(CRC32(hash_fila)) FROM raw_ivr"
firma_antes, cruda_antes = uno(FIRMA)[0], uno(CRUDA)[0]
todos_antes = dict(uno("SELECT evento_id, codigo_ht FROM ht_evento WHERE canal='IVR'"))
total = len(todos_antes)


# ───────────── Instalar 03 dos veces (no duplica)
def correr_sql(ruta):
    with open(ruta, encoding="utf-8") as fh:
        p = subprocess.run(["mysql", "-uroot", f"-h{a.host}", f"-P{a.puerto}", "--default-character-set=utf8mb4"],
                           stdin=fh, capture_output=True, text=True)
    print(p.stdout, p.stderr)
    return p.returncode


SQL3 = os.path.join(BASE, "sql", "03_tipificacion_ivr_v2.sql")
ok(correr_sql(SQL3) == 0 and correr_sql(SQL3) == 0, "03_tipificacion_ivr_v2.sql corre dos veces sin error")
reglas = uno("SELECT version, COUNT(*) FROM map_tipif_ht WHERE canal='IVR' GROUP BY version ORDER BY version")
ok(reglas == ((1, 12), (2, 13)), f"reglas IVR por versión (v1 12, v2 13, sin duplicar): {reglas}")
ok(uno("SELECT nivel, activo FROM cat_tipif_ht WHERE codigo=4104")[0] == ("N4", 1), "4104 existe en N4 y activo")
ok(uno("SELECT activo FROM cat_tipif_ht WHERE codigo=4203")[0][0] == 0, "4203 queda inactivo (histórico)")
ok(uno("SELECT COUNT(*) FROM map_tipif_ht WHERE canal<>'IVR' AND version=2")[0][0] == 0, "no se tocan las reglas de otros canales")
ok(uno(FIRMA)[0] == firma_antes and dict(uno("SELECT evento_id, codigo_ht FROM ht_evento WHERE canal='IVR'")) == todos_antes,
   "instalar 03 no cambia ningún evento")

# ───────────── Cálculo sin escribir
ok(cargador("retipificar", "--canal", "IVR") == 0, "retipificar sin --aplicar termina con código 0")
r = ultimo_json("retipificar_")["retipificar"]
ok(r["aplicado"] is False and r["version_reglas"] == 2 and r["eventos"] == total and r["sin_regla"] == 0,
   f"cálculo: versión {r['version_reglas']}, eventos {r['eventos']}, sin regla {r['sin_regla']}")
ok(r["filas_a_actualizar"] == total, f"todas las filas cambian de regla (v1→v2): {r['filas_a_actualizar']} de {total}")
cambios = {(t["de"], t["a"]): t["eventos"] for t in r["transiciones"] if t["de"] != t["a"]}
esperado = {(4201, 4202): 2, (4203, 4104): sum(1 for v in todos_antes.values() if v == 4203)}
ok(cambios == esperado, f"solo cambian 0 (4201→4202) y −1 (4203→4104): {cambios}")
ok(dict(uno("SELECT evento_id, codigo_ht FROM ht_evento WHERE canal='IVR'")) == todos_antes, "sin --aplicar no se escribió nada")

# ───────────── --esperado-cambios equivocado: no escribe
ok(cargador("retipificar", "--canal", "IVR", "--aplicar", "--esperado-cambios", str(total - 1)) == 1,
   "con --esperado-cambios equivocado termina con código 1")
ok(dict(uno("SELECT evento_id, codigo_ht FROM ht_evento WHERE canal='IVR'")) == todos_antes, "y no cambió nada")

# ───────────── Aplicar
ok(cargador("retipificar", "--canal", "IVR", "--aplicar", "--esperado-cambios", str(total)) == 0, "aplicar con el número correcto")
r = ultimo_json("retipificar_")["retipificar"]
ok(r["aplicado"] is True and r.get("filas_actualizadas") == total, f"aplicado: {r.get('filas_actualizadas')} filas")
cod_v2 = dict(uno("SELECT id_proveedor, codigo_ht FROM ht_evento WHERE id_proveedor LIKE 'V2-%'"))
ok(cod_v2 == {"V2-1": 4202, "V2-2": 4202, "V2-3": 4104, "V2-4": 4202, "V2-5": 4201, "V2-6": 4102, "V2-7": 4501},
   f"códigos v2 del archivo nuevo: {cod_v2}")
despues = dict(uno("SELECT evento_id, codigo_ht FROM ht_evento WHERE canal='IVR'"))
distintos = {(todos_antes[k], despues[k]) for k in despues if todos_antes[k] != despues[k]}
ok(distintos <= {(4201, 4202), (4203, 4104)}, f"ningún otro código cambió: {distintos}")
ok(uno("""SELECT COUNT(*) FROM ht_evento e JOIN map_tipif_ht m ON m.regla_id = e.regla_id
          WHERE e.canal='IVR' AND m.version <> 2""")[0][0] == 0, "todos los eventos IVR quedan con reglas v2")
ok(uno("SELECT COUNT(*) FROM ht_evento WHERE codigo_ht=4999")[0][0] == sum(1 for v in todos_antes.values() if v == 4999),
   "los 4999 no aumentan")
ok(uno(FIRMA)[0] == firma_antes, "las demás columnas de ht_evento no cambian")
ok(uno(CRUDA)[0] == cruda_antes, "la cruda (raw_ivr) no cambia")

# ───────────── Segunda pasada: nada que cambiar
ok(cargador("retipificar", "--canal", "IVR") == 0 and ultimo_json("retipificar_")["retipificar"]["filas_a_actualizar"] == 0,
   "segunda pasada: 0 filas a actualizar")

# ───────────── Carga nueva ya con v2
tmp2 = tempfile.mkdtemp(prefix="ivr_v2b_")
escribir(tmp2, "reporte-20261008 IVR PRUEBA V2B.csv",
         [fila("0", "11:00:00", "V2B-1"), fila("-1", "11:01:00", "V2B-2"), fila("", "11:02:00", "V2B-3")])
ok(cargador("ivr", "--carpeta", tmp2, "--sin-copia-crm") == 0, "carga nueva después de instalar la v2")
cod_b = dict(uno("SELECT id_proveedor, codigo_ht FROM ht_evento WHERE id_proveedor LIKE 'V2B-%'"))
ok(cod_b == {"V2B-1": 4202, "V2B-2": 4104, "V2B-3": 4202}, f"la carga nueva usa la v2: {cod_b}")

# ───────────── V3 del validador v1.3.0 contra la v2
sys.path.insert(0, os.path.join(BASE, "validacion"))
sys.path.insert(0, CARGADOR)
import validar_carga as V  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402

ok(V.VERSION == "1.3.0", f"validador {V.VERSION}")
motor = create_engine(f"mysql+pymysql://root:{a.root_clave}@{a.host}:{a.puerto}/bd_historico?charset=utf8mb4")
sv = tempfile.mkdtemp(prefix="val_v2_")
with motor.connect() as con:
    e2, r2, e3, r3 = V.v2v3_desde_cruda(con, V.Salidas(sv))
ok(r3["version_reglas_esperada"] == 2 and r3["versiones_en_catalogo"] == [1, 2], f"V3 compara contra la v2: {r3['version_reglas_esperada']}")
ok(r3["eventos_que_no_coinciden_con_la_cruda"] == 0, f"V3: 0 eventos distintos de lo recalculado desde la cruda ({r3['eventos']} eventos)")
ok(r3["por_codigo"].get("4203", 0) == 0 and r3["por_codigo"].get("4104", 0) > 0, f"V3 por código: {r3['por_codigo']}")

print("\nTODO OK" if not fallas else f"\n{len(fallas)} FALLAS")
sys.exit(1 if fallas else 0)
