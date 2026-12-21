# -*- coding: utf-8 -*-
"""
validar_carga.py · Base HT (bd_historico) de Cartera_A · ANALISIS-016 · Equipo · 26-oct-2026 · v1.3.0 (ANALISIS-022: V3 contra la versión vigente de las reglas; antes v1.2.0, AS §2c: H2 y H5)

Validación independiente de la carga del IVR (dictamen de Revision: plan v2, hallazgos 1, 2, 3 y 7; ANALISIS-016 §2).

Qué lee (y nada más):
  - bd_historico con la cuenta ht_lectura (solo SELECT y SHOW VIEW) y la sesión en transaction_read_only = ON; el script solo
    manda SELECT (guardia propia) y, para los permisos, la orden fija SHOW GRANTS.
  - La cuenta ht_carga se usa solo para SHOW GRANTS (sus propios permisos), también con la sesión en solo lectura.
  - bd_crm: solo SELECT con la guardia del cargador (cargador.bd.leer_crm_sistema) y SHOW GRANTS de su cuenta.
  - La carpeta de los IVR, montada de solo lectura, para comparar huellas.
Qué escribe: solo la carpeta nueva <salidas>/corrida_<id>/ (CSV y un JSON AGREGADOS; no reemplaza corridas anteriores).
Las salidas no llevan nombres de archivo, DNI, teléfonos, nombres de personas, cuentas ni claves; los textos que vienen de
la fuente pasan por listas permitidas. Los errores se informan por etapa, tipo y código numérico, sin el mensaje original.
Antes de terminar, el script revisa sus propias salidas (números de 7 o más dígitos y valores de conexión).

Estados (y código de salida): OK 0 · REVISAR 2 · NO_COMPROBADO 3 (alguna comprobación no se pudo hacer) · ERROR 1.
Se corre dentro de la imagen del cargador con validar_carga.ps1 (no a mano).
"""
import argparse
import csv
import hashlib
import json
import os
import re
import sys
import time
import unicodedata
from datetime import datetime
from urllib.parse import quote_plus

from sqlalchemy import create_engine, text

sys.path.insert(0, "/app")  # el paquete del cargador está en /app dentro de la imagen

VERSION = "1.3.0"
CANAL = "IVR"
CARTERA = 57
EXTENSIONES = (".csv", ".txt", ".xlsx", ".xls")
_SOLO_SELECT = re.compile(r"^\s*(select|with)\b", re.I)
_PROHIBIDAS = re.compile(r"\b(insert|update|delete|drop|create|alter|truncate|replace|grant|revoke|call|load|lock|into|"
                         r"outfile|dumpfile|sleep|benchmark|handler)\b", re.I)
ESCRITURA = {"INSERT", "UPDATE", "DELETE", "CREATE", "DROP", "ALTER", "INDEX", "CREATE VIEW", "TRIGGER", "EVENT", "CREATE ROUTINE",
             "ALTER ROUTINE", "EXECUTE", "FILE", "SUPER", "GRANT OPTION", "REFERENCES", "LOCK TABLES", "CREATE TEMPORARY TABLES",
             "RELOAD", "SHUTDOWN", "CREATE USER", "CREATE TABLESPACE", "ALL", "ALL PRIVILEGES", "DROP ROLE", "CREATE ROLE"}
PERMITIDOS_LECTURA = {"USAGE", "SELECT", "SHOW VIEW", "SHOW DATABASES"}  # lo demás: escritura (REVISAR) o no entendido (NO_COMPROBADO)
ESPERADOS_HT = {"lectura": {"SELECT", "SHOW VIEW"},
                "carga": {"SELECT", "INSERT", "UPDATE", "DELETE", "CREATE TEMPORARY TABLES"}}
ANOMALIAS_CONOCIDAS = {"Q850_NO_CATALOGADA", "CODIGO_CLIENTE_TEXTO", "DOC_LARGO"}
DIGITOS_CONOCIDOS = {"N", "-1"} | {str(i) for i in range(10)}


def log(*p):
    print(f"[{datetime.now():%Y-%m-%d %H:%M:%S}]", *p, flush=True)


def error_seguro(etapa, e):
    """Etapa, tipo y código numérico del error; nunca el mensaje (puede traer valores, rutas o SQL)."""
    cod = None
    for x in (getattr(e, "orig", None), e):
        a = getattr(x, "args", None)
        if a and isinstance(a[0], int):
            cod = a[0]
            break
    return {"etapa": etapa, "tipo": type(e).__name__, "codigo": cod}


# ───────────────────────────────────────────── conexiones de solo lectura
def motor(usuario_var, clave_var):
    v = os.environ
    url = (f"mysql+pymysql://{quote_plus(v[usuario_var])}:{quote_plus(v[clave_var])}@{v.get('HT_HOST', 'mysql')}:"
           f"{v.get('HT_PORT', '3306')}/{v.get('HT_DB', 'bd_historico')}?charset=utf8mb4")
    return create_engine(url, pool_pre_ping=True, connect_args={
        "init_command": "SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci, time_zone = '-05:00', SESSION transaction_read_only = ON"})


def q(con, sql, params=None):
    limpia = re.sub(r"--[^\n]*", " ", sql)
    if not _SOLO_SELECT.match(limpia) or _PROHIBIDAS.search(limpia) or ";" in limpia:
        raise PermissionError("consulta rechazada")
    return [dict(r) for r in con.execute(text(sql), params or {}).mappings().all()]


def show_grants(con):
    """Orden fija y de solo lectura: los permisos de la cuenta conectada."""
    return [str(list(r)[0]) for r in con.execute(text("SHOW GRANTS")).all()]


def entero(v):
    return None if v is None else int(v)


# ───────────────────────────────────────────── normalización propia (escrita aparte de la del cargador)
def norm(s):
    if s is None:
        return ""
    s = unicodedata.normalize("NFKD", str(s))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return " ".join(s.lower().split())


def texto(v):
    if v is None:
        return None
    s = str(v).strip()
    return s or None


def doc_desde_cruda(v):
    """Regla 20-empresa-datos: DNI como texto; con 1 a 7 dígitos se repara el cero; más de 14 caracteres no es documento."""
    s = texto(v)
    if s is None:
        return None
    if re.fullmatch(r"\d{1,7}", s):
        return s.zfill(8)
    if len(s) > 14:
        return None
    return s


def num_desde_cruda(v):
    s = texto(v)
    if s is None:
        return None
    d = re.sub(r"\D", "", s)
    if re.fullmatch(r"51\d{9}", d):
        d = d[2:]
    return d or None


def obligacion_desde_cruda(v):
    s = texto(v)
    return int(s) if s and re.fullmatch(r"\d{8}", s) else None


def fecha_desde_cruda(f, h):
    f, h = texto(f), texto(h)
    if f is None:
        return None
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", f)
    if m:
        a, me, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        m = re.fullmatch(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})(?:\s+(\d{1,2}:\d{2}(?::\d{2})?))?", f)
        if not m:
            return None
        d, me, a = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if m.group(4) and h is None:
            h = m.group(4)
    hh = h or "00:00:00"
    mh = re.search(r"(\d{1,2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?\s*$", hh)
    if not mh:
        return None
    try:
        return datetime(a, me, d, int(mh.group(1)), int(mh.group(2)), int(mh.group(3) or 0))
    except ValueError:
        return None


def causa_desde_cruda(v, catalogo):
    s = texto(v)
    if s is None:
        return None, "VACIA"
    if not re.fullmatch(r"\d{1,5}", s):
        return None, "NO_NUMERICA"
    n = int(s)
    return (n, str(n)) if n in catalogo else (None, "Q850_DESCONOCIDA")


def digito_desde_cruda(estado, dig):
    if norm(estado) != norm("Llamada contestada"):
        return None
    return (texto(dig) or "N")[:2]


def etiqueta_digito(d):
    return "(sin dígito)" if d is None else (d if d in DIGITOS_CONOCIDOS else "OTRO")


def etiqueta_anomalia(a):
    if not a:
        return ""
    return ";".join(sorted(x if x in ANOMALIAS_CONOCIDAS else "OTRA" for x in a.split(";") if x))


def recalcular(entrada, reglas):
    for r in reglas:
        if r["proveedor_id"] is not None and r["proveedor_id"] != entrada["proveedor_id"]:
            continue
        if r["formato_id"] is not None and r["formato_id"] != entrada["formato_id"]:
            continue
        if r["estado_crudo"] is not None and norm(r["estado_crudo"]) != norm(entrada["estado"]):
            continue
        if r["causa_q850"] is not None and (entrada["causa"] is None or int(r["causa_q850"]) != int(entrada["causa"])):
            continue
        if r["digito"] is not None and norm(r["digito"]) != norm(entrada["digito"]):
            continue
        if r["intento_cero"] is not None and bool(r["intento_cero"]) != (entrada["n_intentos"] == 0):
            continue
        return r["codigo_ht"], r["regla_id"]
    return None, None


# ───────────────────────────────────────────── salidas
class Salidas:
    def __init__(self, carpeta):
        self.carpeta = carpeta
        self.archivos = []

    def csv(self, nombre, filas, columnas):
        ruta = os.path.join(self.carpeta, nombre)
        with open(ruta, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, fieldnames=columnas, extrasaction="ignore")
            w.writeheader()
            for f in filas:
                w.writerow({k: ("" if f.get(k) is None else f.get(k)) for k in columnas})
        self.archivos.append(ruta)


def autocomprobar(archivos, excluir):
    """Busca en las salidas números de 7 o más dígitos y los valores de conexión (cuentas, claves, servidores)."""
    sensibles = [s for s in (os.environ.get(k) for k in ("HT_LECTURA_USER", "HT_LECTURA_PASSWORD", "HT_CARGA_USER",
                                                           "HT_CARGA_PASSWORD")) if s and len(s) >= 4]
    try:
        from cargador.bd import _valores_crm_sistema
        v = _valores_crm_sistema()
        sensibles += [str(v[k]) for k in ("DB_HOST", "DB_USER", "DB_PASSWORD") if v.get(k) and len(str(v[k])) >= 4]
    except Exception:
        pass
    malos = []
    for ruta in archivos:
        if ruta.endswith(".csv"):       # las columnas de huella (hexadecimal) no se miran: no son datos de personas
            with open(ruta, encoding="utf-8-sig", newline="") as fh:
                t = "\n".join(",".join(v for k, v in fila.items() if not (k or "").startswith("sha256"))
                              for fila in csv.DictReader(fh))
        else:
            t = open(ruta, encoding="utf-8-sig").read()
        for x in excluir:
            t = t.replace(x, "")
        if re.search(r"\d{7,}", t) or any(s in t for s in sensibles):
            malos.append(ruta)
    for ruta in malos:  # se retira el contenido (no se borra el archivo): queda la constancia
        with open(ruta, "w", encoding="utf-8") as fh:
            fh.write("contenido retirado por la autocomprobación de validar_carga.py\n")
    return [os.path.basename(m) for m in malos]


# ───────────────────────────────────────────── comprobaciones
def v0_carpeta(con, carpeta, sal):
    if not carpeta or not os.path.isdir(carpeta):
        return "NO_COMPROBADO", {"carpeta_montada": False}
    base = {r["sha256"]: r for r in q(con, "SELECT archivo_id, sha256, estado FROM ht_archivo")}
    filas = []
    for raiz, dirs, archivos in os.walk(carpeta):
        dirs[:] = sorted(d for d in dirs if d.lower() != "errores")  # «Errores» y todo lo que tenga adentro se ignoran
        for a in sorted(archivos):
            if not a.lower().endswith(EXTENSIONES) or a.startswith("~$"):
                continue
            h = hashlib.sha256()
            with open(os.path.join(raiz, a), "rb") as fh:
                for b in iter(lambda: fh.read(1 << 20), b""):
                    h.update(b)
            sha = h.hexdigest()
            r = base.get(sha)
            filas.append({"origen": "carpeta", "sha256_12": sha[:12], "extension": os.path.splitext(a)[1].lower(),
                          "en_base": "SI" if r else "NO", "archivo_id": r and r["archivo_id"], "estado_en_base": r and r["estado"]})
    vistos = {f["sha256_12"] for f in filas}
    solo_base = [r for s, r in base.items() if s[:12] not in vistos]
    for r in solo_base:
        filas.append({"origen": "solo_en_base", "sha256_12": r["sha256"][:12], "extension": "", "en_base": "SI",
                      "archivo_id": r["archivo_id"], "estado_en_base": r["estado"]})
    sal.csv("v0_archivos_carpeta_vs_base.csv", filas, ["origen", "sha256_12", "extension", "en_base", "archivo_id", "estado_en_base"])
    res = {"carpeta_montada": True, "archivos_en_carpeta": len(vistos), "en_base": sum(f["en_base"] == "SI" and f["origen"] == "carpeta" for f in filas),
           "no_estan_en_base": sum(f["en_base"] == "NO" for f in filas), "en_base_y_no_en_carpeta": len(solo_base)}
    return ("REVISAR" if res["no_estan_en_base"] or res["en_base_y_no_en_carpeta"] else "OK"), res


SQL_V1 = """
SELECT a.archivo_id, a.estado, a.filas_leidas, a.filas_cargadas, a.filas_rechazadas,
  (SELECT COUNT(*) FROM raw_ivr r WHERE r.archivo_id = a.archivo_id) AS crudas,
  (SELECT COUNT(*) FROM ht_evento e WHERE e.archivo_id = a.archivo_id) AS eventos,
  (SELECT COUNT(DISTINCT e.nro_fila) FROM ht_evento e WHERE e.archivo_id = a.archivo_id) AS eventos_filas_distintas,
  (SELECT COUNT(*) FROM ht_archivo_rechazo x WHERE x.archivo_id = a.archivo_id) AS rechazos,
  (SELECT COUNT(*) FROM raw_ivr r WHERE r.archivo_id = a.archivo_id
      AND NOT EXISTS (SELECT 1 FROM ht_evento e WHERE e.archivo_id = r.archivo_id AND e.nro_fila = r.nro_fila)
      AND NOT EXISTS (SELECT 1 FROM ht_archivo_rechazo x WHERE x.archivo_id = r.archivo_id AND x.nro_fila = r.nro_fila)) AS crudas_sin_destino,
  (SELECT COUNT(*) FROM raw_ivr r WHERE r.archivo_id = a.archivo_id
      AND EXISTS (SELECT 1 FROM ht_evento e WHERE e.archivo_id = r.archivo_id AND e.nro_fila = r.nro_fila)
      AND EXISTS (SELECT 1 FROM ht_archivo_rechazo x WHERE x.archivo_id = r.archivo_id AND x.nro_fila = r.nro_fila)) AS crudas_con_dos_destinos,
  (SELECT COUNT(*) FROM ht_evento e WHERE e.archivo_id = a.archivo_id
      AND NOT EXISTS (SELECT 1 FROM raw_ivr r WHERE r.archivo_id = e.archivo_id AND r.nro_fila = e.nro_fila)) AS eventos_sin_cruda,
  (SELECT COUNT(*) FROM ht_archivo_rechazo x WHERE x.archivo_id = a.archivo_id
      AND NOT EXISTS (SELECT 1 FROM raw_ivr r WHERE r.archivo_id = x.archivo_id AND r.nro_fila = x.nro_fila)) AS rechazos_sin_cruda
FROM ht_archivo a ORDER BY a.archivo_id"""


def v1_completitud(con, sal):
    filas = q(con, SQL_V1)
    for f in filas:
        for k in list(f):
            if k != "estado":
                f[k] = entero(f[k])
        f["ok"] = "SI" if (f["estado"] == "CARGADO" and f["filas_leidas"] == f["crudas"] == f["eventos"] + f["rechazos"]
                           and f["filas_cargadas"] == f["crudas"] and f["filas_rechazadas"] == f["rechazos"]
                           and f["eventos"] == f["eventos_filas_distintas"] and not f["crudas_sin_destino"]
                           and not f["crudas_con_dos_destinos"] and not f["eventos_sin_cruda"] and not f["rechazos_sin_cruda"]) else "NO"
    sal.csv("v1_completitud_por_archivo.csv", filas, ["archivo_id", "estado", "filas_leidas", "filas_cargadas", "filas_rechazadas",
            "crudas", "eventos", "eventos_filas_distintas", "rechazos", "crudas_sin_destino", "crudas_con_dos_destinos",
            "eventos_sin_cruda", "rechazos_sin_cruda", "ok"])
    malos = sum(f["ok"] == "NO" for f in filas)
    res = {"archivos": len(filas), "archivos_no_ok": malos, "crudas": sum(f["crudas"] for f in filas),
           "eventos": sum(f["eventos"] for f in filas), "rechazos": sum(f["rechazos"] for f in filas)}
    return ("REVISAR" if malos or not filas else "OK"), res


SQL_CRUDA = """
SELECT r.archivo_id, r.nro_fila, r.nombre_cliente, r.numero_marcado, r.codigo_cliente, r.fecha_inicio, r.hora_inicio, r.estado,
       r.digito_marcado, r.codigo_isdn, r.extras,
       e.documento, e.numero, e.obligacion_id, e.fecha_hora, e.estado_crudo, e.digito, e.causa_q850, e.n_intentos, e.proveedor_id,
       e.codigo_ht, e.regla_id, e.metodo_atribucion, a.formato_id
FROM raw_ivr r
JOIN ht_evento e ON e.archivo_id = r.archivo_id AND e.nro_fila = r.nro_fila
JOIN ht_archivo a ON a.archivo_id = r.archivo_id
WHERE e.canal = :canal AND r.archivo_id = :a"""


def v2v3_desde_cruda(con, sal):
    """Rehace desde raw_ivr, por fila, lo que el cargador puso en ht_evento (normalización y tipificación)."""
    catalogo = {entero(r["causa"]) for r in q(con, "SELECT causa FROM cat_q850")}
    reglas_todas = q(con, """SELECT regla_id, version, proveedor_id, formato_id, estado_crudo, causa_q850, digito, intento_cero,
                                    prioridad, codigo_ht FROM map_tipif_ht WHERE canal = :canal ORDER BY version, prioridad, regla_id""",
                     {"canal": CANAL})
    versiones = sorted({r["version"] for r in reglas_todas})
    # v1.3.0 (ANALISIS-022): con varias versiones se compara contra la vigente más alta, con la misma regla del cargador
    # (vigente_desde <= hoy y sin vigente_hasta vencido). Si no hay ninguna vigente, NO_COMPROBADO como antes.
    vigentes = q(con, """SELECT MAX(version) AS v FROM map_tipif_ht WHERE canal = :canal AND vigente_desde <= CURDATE()
                         AND (vigente_hasta IS NULL OR vigente_hasta >= CURDATE())""", {"canal": CANAL})
    version_esperada = vigentes[0]["v"] if vigentes and vigentes[0]["v"] is not None else None
    reglas = [r for r in reglas_todas if r["version"] == version_esperada] if version_esperada is not None else []
    estados_conocidos = {norm(r["estado_crudo"]): r["estado_crudo"] for r in reglas_todas if r["estado_crudo"]}
    nombres = {r["codigo"]: r["nombre"] for r in q(con, "SELECT codigo, nombre FROM cat_tipif_ht")}
    docs_57 = {r["documento"] for r in q(con, "SELECT documento FROM crm_deudor WHERE documento IS NOT NULL")}
    difs = {k: 0 for k in ("documento", "numero", "obligacion", "fecha_hora", "estado", "digito", "causa_q850",
                           "fecha_cruda_ilegible", "numero_crudo_invalido")}
    matriz, universo = {}, {}
    filas_total = 0
    for (aid,) in [(r["archivo_id"],) for r in q(con, "SELECT archivo_id FROM ht_archivo ORDER BY archivo_id")]:
        for r in q(con, SQL_CRUDA, {"canal": CANAL, "a": aid}):
            filas_total += 1
            largos = {}
            if r["extras"]:
                try:
                    largos = (json.loads(r["extras"]) or {}).get("_demasiado_largo", {}) or {}
                except (ValueError, TypeError):
                    largos = {}

            def crudo(col):
                return r[col] if r[col] is not None else largos.get(col)

            doc = doc_desde_cruda(crudo("nombre_cliente"))
            num = num_desde_cruda(crudo("numero_marcado"))
            obl = obligacion_desde_cruda(crudo("codigo_cliente"))
            fh = fecha_desde_cruda(crudo("fecha_inicio"), crudo("hora_inicio"))
            est = crudo("estado") or ""
            dig = digito_desde_cruda(est, crudo("digito_marcado"))
            causa, etq_causa = causa_desde_cruda(crudo("codigo_isdn"), catalogo)
            difs["documento"] += doc != r["documento"]
            difs["numero"] += num != r["numero"]
            difs["numero_crudo_invalido"] += num is None or len(num) > 11
            difs["obligacion"] += obl != entero(r["obligacion_id"])
            difs["fecha_cruda_ilegible"] += fh is None
            difs["fecha_hora"] += fh is None or r["fecha_hora"] is None or fh != r["fecha_hora"].replace(microsecond=0)
            difs["estado"] += norm(est) != norm(r["estado_crudo"])
            difs["digito"] += (dig or None) != (r["digito"] or None)
            difs["causa_q850"] += causa != entero(r["causa_q850"])
            cod, regla = recalcular({"proveedor_id": r["proveedor_id"], "formato_id": r["formato_id"], "estado": est, "causa": causa,
                                     "digito": dig, "n_intentos": 1}, reglas) if reglas else (None, None)
            k = (r["formato_id"], estados_conocidos.get(norm(est), "(vacío)" if not norm(est) else "OTRO_ESTADO"), etiqueta_digito(dig),
                 etq_causa, cod, regla, entero(r["codigo_ht"]), entero(r["regla_id"]))
            matriz[k] = matriz.get(k, 0) + 1
            u = ("SI" if doc in docs_57 else "NO", r["metodo_atribucion"])
            universo[u] = universo.get(u, 0) + 1
    filas_m = []
    no_coinciden = 0
    for (fmt, est, dig, causa, cod, regla, cod_g, regla_g), n in sorted(matriz.items(), key=lambda x: (str(x[0][6]), str(x[0]))):
        ok = cod == cod_g and regla == regla_g
        no_coinciden += 0 if ok else n
        filas_m.append({"formato_id": fmt, "estado": est, "digito": dig, "causa_q850": causa, "version_reglas": version_esperada,
                        "codigo_desde_cruda": cod, "regla_desde_cruda": regla, "codigo_guardado": cod_g, "regla_guardada": regla_g,
                        "nombre_codigo_catalogo": nombres.get(cod_g), "coincide": "SI" if ok else "NO", "eventos": n})
    sal.csv("v3_tipificacion_desde_cruda.csv", filas_m, ["formato_id", "estado", "digito", "causa_q850", "version_reglas",
            "codigo_desde_cruda", "regla_desde_cruda", "codigo_guardado", "regla_guardada", "nombre_codigo_catalogo", "coincide", "eventos"])
    sal.csv("v2_normalizacion_desde_cruda.csv", [{"campo": k, "filas_distintas": v} for k, v in difs.items()], ["campo", "filas_distintas"])
    sal.csv("v2_universo_analisis011.csv", [{"documento_en_la_57": a, "metodo": m, "eventos": n} for (a, m), n in sorted(universo.items())],
            ["documento_en_la_57", "metodo", "eventos"])
    por_codigo = {}
    for f in filas_m:
        por_codigo[str(f["codigo_guardado"])] = por_codigo.get(str(f["codigo_guardado"]), 0) + f["eventos"]
    copia = {r["tabla_origen"]: str(r["ejecutado_en"]) for r in q(con, "SELECT tabla_origen, ejecutado_en FROM ht_copia_crm")}
    res2 = {"filas_comparadas": filas_total, "diferencias_por_campo": difs, "copia_crm_usada": copia,
            "nota_universo": "documento_en_la_57 usa la copia CRM de la fecha indicada, no la foto de ANALISIS-011",
            "universo_analisis011": {f"{a}|{m}": n for (a, m), n in sorted(universo.items())}}
    res3 = {"version_reglas_esperada": version_esperada, "versiones_en_catalogo": versiones, "combinaciones": len(filas_m),
            "eventos": sum(f["eventos"] for f in filas_m), "eventos_que_no_coinciden_con_la_cruda": no_coinciden,
            "eventos_4999": por_codigo.get("4999", 0), "por_codigo": por_codigo}
    e2 = "REVISAR" if any(difs[k] for k in difs) else "OK"
    e3 = "NO_COMPROBADO" if version_esperada is None else ("REVISAR" if no_coinciden or res3["eventos_4999"] else "OK")
    return e2, res2, e3, res3


SQL_V2_REL = """
SELECT e.metodo_atribucion AS metodo, COUNT(*) AS eventos,
  SUM(e.metodo_atribucion <> 'SIN_ATRIBUIR' AND e.campana_id IS NULL) AS atribuido_sin_campana,
  SUM(e.metodo_atribucion <> 'SIN_ATRIBUIR' AND e.deudor_id IS NULL) AS atribuido_sin_deudor,
  SUM(e.metodo_atribucion <> 'SIN_ATRIBUIR' AND e.cartera_id IS NULL) AS atribuido_sin_cartera,
  SUM(e.metodo_atribucion = 'SIN_ATRIBUIR' AND (e.campana_id IS NOT NULL OR e.deudor_id IS NOT NULL OR e.cartera_id IS NOT NULL)) AS sin_atribuir_con_ids,
  SUM(e.metodo_atribucion = 'ID_OBLIGACION' AND o.obligacion_id IS NULL) AS obligacion_no_esta_en_copia,
  SUM(e.metodo_atribucion = 'ID_OBLIGACION' AND o.obligacion_id IS NOT NULL AND (e.campana_id IS NULL OR o.campana_id <> e.campana_id)) AS campana_distinta_a_la_de_la_obligacion,
  SUM(e.metodo_atribucion = 'ID_OBLIGACION' AND o.obligacion_id IS NOT NULL AND (e.deudor_id IS NULL OR o.deudor_id <> e.deudor_id)) AS deudor_distinto_al_de_la_obligacion,
  SUM(e.campana_id IS NOT NULL AND c.campana_id IS NULL) AS campana_no_esta_en_copia,
  SUM(c.campana_id IS NOT NULL AND (e.cartera_id IS NULL OR c.cartera_id <> e.cartera_id)) AS cartera_distinta_a_la_de_la_campana,
  SUM(e.campana_id IS NOT NULL AND (e.cartera_id IS NULL OR e.cartera_id <> 57)) AS cartera_no_57,
  SUM(c.campana_id IS NOT NULL AND (c.fecha_inicio IS NULL OR c.fecha_fin IS NULL)) AS fecha_no_comprobable,
  SUM(c.campana_id IS NOT NULL AND c.fecha_inicio IS NOT NULL AND c.fecha_fin IS NOT NULL AND e.fecha BETWEEN c.fecha_inicio AND c.fecha_fin) AS fecha_dentro_de_la_campana,
  SUM(c.campana_id IS NOT NULL AND c.fecha_inicio IS NOT NULL AND c.fecha_fin IS NOT NULL AND NOT (e.fecha BETWEEN c.fecha_inicio AND c.fecha_fin)) AS fecha_fuera_de_la_campana,
  SUM(e.deudor_id IS NOT NULL AND d.deudor_id IS NULL) AS deudor_no_esta_en_copia,
  SUM(d.deudor_id IS NOT NULL AND e.documento IS NOT NULL AND d.documento = e.documento) AS documento_igual,
  SUM(d.deudor_id IS NOT NULL AND e.documento IS NOT NULL AND d.documento <> e.documento) AS documento_distinto,
  SUM(e.deudor_id IS NOT NULL AND e.documento IS NULL) AS documento_vacio_en_la_llamada,
  SUM(e.telefono_id IS NOT NULL AND t.telefono_id IS NULL) AS telefono_id_no_esta_en_copia,
  SUM(t.telefono_id IS NOT NULL AND (e.deudor_id IS NULL OR t.deudor_id <> e.deudor_id)) AS telefono_id_de_otro_deudor,
  SUM(t.telefono_id IS NOT NULL AND (t.numero_norm IS NULL OR t.numero_norm <> e.numero)) AS telefono_id_con_otro_numero,
  SUM(e.deudor_id IS NOT NULL AND e.telefono_id IS NULL) AS sin_telefono_id,
  SUM(e.deudor_id IS NOT NULL AND e.telefono_id IS NULL AND EXISTS (SELECT 1 FROM crm_telefono t2 WHERE t2.crm_sx = e.crm_sx
      AND t2.deudor_id = e.deudor_id AND t2.numero_norm = e.numero)) AS sin_telefono_id_con_candidato,
  SUM(e.telefono_id IS NOT NULL AND (SELECT COUNT(*) FROM crm_telefono t3 WHERE t3.crm_sx = e.crm_sx AND t3.deudor_id = e.deudor_id
      AND t3.numero_norm = e.numero) > 1) AS telefono_id_elegido_entre_varios,
  SUM(e.deudor_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM crm_telefono t4 WHERE t4.crm_sx = e.crm_sx AND t4.deudor_id = e.deudor_id
      AND t4.numero_norm = e.numero)) AS numero_no_es_del_deudor
FROM ht_evento e
LEFT JOIN crm_obligacion_mes o ON o.crm_sx = e.crm_sx AND o.obligacion_id = e.obligacion_id
LEFT JOIN crm_campana c ON c.crm_sx = e.crm_sx AND c.campana_id = e.campana_id
LEFT JOIN crm_deudor d ON d.crm_sx = e.crm_sx AND d.deudor_id = e.deudor_id
LEFT JOIN crm_telefono t ON t.crm_sx = e.crm_sx AND t.telefono_id = e.telefono_id
WHERE e.canal = :canal
GROUP BY e.metodo_atribucion ORDER BY e.metodo_atribucion"""

SQL_V2_DOCNUM = """
SELECT COUNT(*) AS con_candidatos,
       COALESCE(SUM(campanas = 1 AND deudores = 1 AND campana_evento IS NOT NULL AND deudor_evento IS NOT NULL
                    AND campana_unica = campana_evento AND deudor_unico = deudor_evento), 0) AS unico_y_coincide,
       COALESCE(SUM(campanas <> 1 OR deudores <> 1), 0) AS no_unico,
       COALESCE(SUM(campanas = 1 AND deudores = 1 AND campana_evento IS NOT NULL AND deudor_evento IS NOT NULL
                    AND (campana_unica <> campana_evento OR deudor_unico <> deudor_evento)), 0) AS unico_pero_distinto,
       COALESCE(SUM(campanas = 1 AND deudores = 1 AND (campana_evento IS NULL OR deudor_evento IS NULL)), 0) AS unico_con_id_vacio_en_el_evento
FROM (SELECT e.evento_id, e.campana_id AS campana_evento, e.deudor_id AS deudor_evento,
             COUNT(DISTINCT o.campana_id) AS campanas, COUNT(DISTINCT d.deudor_id) AS deudores,
             MIN(o.campana_id) AS campana_unica, MIN(d.deudor_id) AS deudor_unico
      FROM ht_evento e
      JOIN crm_deudor d         ON d.crm_sx = e.crm_sx AND d.documento = e.documento
      JOIN crm_telefono t       ON t.crm_sx = d.crm_sx AND t.deudor_id = d.deudor_id AND t.numero_norm = e.numero
      JOIN crm_obligacion_mes o ON o.crm_sx = d.crm_sx AND o.deudor_id = d.deudor_id
      JOIN crm_campana c        ON c.crm_sx = o.crm_sx AND c.campana_id = o.campana_id AND e.fecha BETWEEN c.fecha_inicio AND c.fecha_fin
      WHERE e.canal = :canal AND e.metodo_atribucion = 'DOC_NUMERO'
      GROUP BY e.evento_id, e.campana_id, e.deudor_id) x"""

SQL_V2_MOTIVOS = """
SELECT motivo, COUNT(*) AS eventos FROM (
  SELECT CASE
    WHEN o.obligacion_id IS NOT NULL THEN 'obligacion_en_la_copia_pero_sin_campana'
    WHEN e.obligacion_id IS NOT NULL AND e.documento IS NULL THEN 'codigo_cliente_no_esta_en_la_copia_y_sin_documento'
    WHEN e.documento IS NULL THEN 'sin_codigo_cliente_valido_ni_documento'
    WHEN d.deudor_id IS NULL THEN 'documento_no_esta_en_la_copia_de_la_57'
    WHEN NOT EXISTS (SELECT 1 FROM crm_telefono t WHERE t.crm_sx = d.crm_sx AND t.deudor_id = d.deudor_id AND t.numero_norm = e.numero)
      THEN 'numero_no_es_del_deudor'
    WHEN NOT EXISTS (SELECT 1 FROM crm_obligacion_mes o2 JOIN crm_campana c2 ON c2.crm_sx = o2.crm_sx AND c2.campana_id = o2.campana_id
                     WHERE o2.crm_sx = d.crm_sx AND o2.deudor_id = d.deudor_id AND e.fecha BETWEEN c2.fecha_inicio AND c2.fecha_fin)
      THEN 'sin_campana_vigente_en_la_fecha'
    ELSE 'ambiguo_varias_campanas_o_deudores' END AS motivo
  FROM ht_evento e
  LEFT JOIN crm_obligacion_mes o ON o.crm_sx = e.crm_sx AND o.obligacion_id = e.obligacion_id
  LEFT JOIN crm_deudor d ON d.crm_sx = e.crm_sx AND d.documento = e.documento
  WHERE e.canal = :canal AND e.metodo_atribucion = 'SIN_ATRIBUIR') x
GROUP BY motivo ORDER BY motivo"""

SQL_V2_FUERA = """
SELECT CASE WHEN e.fecha > c.fecha_fin THEN 'despues_del_fin' ELSE 'antes_del_inicio' END AS lado,
       GREATEST(DATEDIFF(e.fecha, c.fecha_fin), DATEDIFF(c.fecha_inicio, e.fecha)) AS dias, COUNT(*) AS eventos
FROM ht_evento e JOIN crm_campana c ON c.crm_sx = e.crm_sx AND c.campana_id = e.campana_id
WHERE e.canal = :canal AND c.fecha_inicio IS NOT NULL AND c.fecha_fin IS NOT NULL AND (e.fecha < c.fecha_inicio OR e.fecha > c.fecha_fin)
GROUP BY 1, 2 ORDER BY 1, 2"""

REVISAR_V2 = ("atribuido_sin_campana", "atribuido_sin_deudor", "atribuido_sin_cartera", "sin_atribuir_con_ids",
              "obligacion_no_esta_en_copia", "campana_distinta_a_la_de_la_obligacion", "deudor_distinto_al_de_la_obligacion",
              "campana_no_esta_en_copia", "cartera_distinta_a_la_de_la_campana", "cartera_no_57", "fecha_no_comprobable",
              "fecha_fuera_de_la_campana", "deudor_no_esta_en_copia", "documento_distinto", "documento_vacio_en_la_llamada",
              "telefono_id_no_esta_en_copia", "telefono_id_de_otro_deudor", "telefono_id_con_otro_numero",
              "sin_telefono_id_con_candidato", "telefono_id_elegido_entre_varios", "numero_no_es_del_deudor")


def v2_relaciones(con, sal):
    filas = q(con, SQL_V2_REL, {"canal": CANAL})
    for f in filas:
        for k in list(f):
            if k != "metodo":
                f[k] = entero(f[k]) or 0
    sal.csv("v2_relaciones_por_metodo.csv", filas, ["metodo", "eventos"] + list(REVISAR_V2) +
            ["fecha_dentro_de_la_campana", "documento_igual", "sin_telefono_id"])
    dn = {k: entero(v) or 0 for k, v in q(con, SQL_V2_DOCNUM, {"canal": CANAL})[0].items()}
    total_dn = sum(f["eventos"] for f in filas if f["metodo"] == "DOC_NUMERO")
    dn["doc_numero_total"] = total_dn
    dn["sin_candidato"] = total_dn - dn["con_candidatos"]
    dn["cuadra"] = "SI" if (dn["unico_y_coincide"] + dn["no_unico"] + dn["unico_pero_distinto"] + dn["unico_con_id_vacio_en_el_evento"]
                            == dn["con_candidatos"]) else "NO"
    sal.csv("v2_doc_numero_unicidad.csv", [dn], ["doc_numero_total", "con_candidatos", "unico_y_coincide", "no_unico",
                                                 "unico_pero_distinto", "unico_con_id_vacio_en_el_evento", "sin_candidato", "cuadra"])
    motivos = q(con, SQL_V2_MOTIVOS, {"canal": CANAL})
    sal.csv("v2_sin_atribuir_por_motivo.csv", motivos, ["motivo", "eventos"])
    sal.csv("v2_fecha_fuera_de_campana.csv", q(con, SQL_V2_FUERA, {"canal": CANAL}), ["lado", "dias", "eventos"])
    sumas = {k: sum(f[k] for f in filas) for k in REVISAR_V2}  # cada contador ya filtra su método; SIN_ATRIBUIR solo suma en sin_atribuir_con_ids
    sumas = {k: (v if k in ("atribuido_sin_campana", "atribuido_sin_deudor", "atribuido_sin_cartera", "sin_atribuir_con_ids",
                            "obligacion_no_esta_en_copia", "campana_distinta_a_la_de_la_obligacion", "deudor_distinto_al_de_la_obligacion")
                 else sum(f[k] for f in filas if f["metodo"] != "SIN_ATRIBUIR")) for k, v in sumas.items()}
    res = {"por_metodo": {f["metodo"]: f["eventos"] for f in filas}, "en_atribuidos": sumas, "doc_numero": dn,
           "sin_atribuir_por_motivo": {m["motivo"]: entero(m["eventos"]) for m in motivos}}
    revisar = (any(sumas.values()) or dn["no_unico"] or dn["unico_pero_distinto"] or dn["unico_con_id_vacio_en_el_evento"]
               or dn["sin_candidato"] or dn["cuadra"] != "SI")
    return ("REVISAR" if revisar else "OK"), res


SQL_V4 = """
SELECT COUNT(*) AS grupos, COALESCE(SUM(n), 0) AS eventos,
       COALESCE(SUM(archivos > 1), 0) AS grupos_entre_archivos,
       COALESCE(SUM(ids_nulos > 0), 0) AS grupos_con_id_vacio,
       COALESCE(SUM(ids_nulos = 0 AND ids_distintos = n), 0) AS grupos_con_ids_distintos,
       COALESCE(SUM(ids_nulos = 0 AND ids_distintos < n), 0) AS grupos_con_id_repetido,
       COALESCE(SUM(campanas_ivr > 1), 0) AS grupos_con_campanas_ivr_distintas
FROM (SELECT e.numero, e.fecha_hora, COUNT(*) AS n, COUNT(DISTINCT e.archivo_id) AS archivos,
             SUM(e.id_proveedor IS NULL) AS ids_nulos, COUNT(DISTINCT e.id_proveedor) AS ids_distintos,
             COUNT(DISTINCT r.id_campana_ivr) AS campanas_ivr
      FROM ht_evento e JOIN raw_ivr r ON r.archivo_id = e.archivo_id AND r.nro_fila = e.nro_fila
      WHERE e.canal = :canal GROUP BY e.numero, e.fecha_hora HAVING COUNT(*) > 1) g"""


def v4_coincidencias(con, sal):
    f = {k: entero(v) or 0 for k, v in q(con, SQL_V4, {"canal": CANAL})[0].items()}
    rech = q(con, "SELECT motivo, COUNT(*) AS filas FROM ht_archivo_rechazo GROUP BY motivo ORDER BY motivo")
    sal.csv("v4_mismo_numero_y_hora.csv", [f], list(f))
    sal.csv("v4_rechazos_por_motivo.csv", rech, ["motivo", "filas"])
    f["rechazos_por_motivo"] = {r["motivo"]: entero(r["filas"]) for r in rech}
    return ("REVISAR" if f["grupos"] else "OK"), f


def evaluar_grants(lineas, esperados=None, solo_lectura=False):
    """Devuelve (estado, filas) sin la cuenta ni el servidor: ámbito y privilegios."""
    filas, roles, estado, con_bd_historico = [], 0, "OK", False
    no_entendido = False
    for l in lineas:
        if re.match(r"^REVOKE ", l, re.I):   # revocación parcial: quita permisos, no agrega
            filas.append({"ambito": "(revocación parcial)", "privilegios": "(informativo)"})
            continue
        m = re.match(r"^GRANT (.+?) ON (.+?) TO ", l)
        if not m:
            roles += 1          # GRANT `rol` TO …: los permisos del rol no se ven aquí
            filas.append({"ambito": "(rol)", "privilegios": "(no se expanden)"})
            continue
        lista = re.sub(r"\([^)]*\)", "", m.group(1))  # SELECT (`col1`, `col2`) → SELECT
        privs = {p.strip().upper() for p in lista.split(",") if p.strip()}
        if re.search(r"\bWITH GRANT OPTION\b", l, re.I):
            privs.add("GRANT OPTION")         # puede delegar sus permisos
        ambito = m.group(2).replace("`", "")
        filas.append({"ambito": ambito, "privilegios": ", ".join(sorted(privs))})
        if solo_lectura and (privs - PERMITIDOS_LECTURA - ESCRITURA):
            no_entendido = True
        if ambito == "*.*" and privs - {"USAGE"}:
            if solo_lectura and privs & ESCRITURA:
                estado = "REVISAR"
            elif esperados is not None:
                estado = "REVISAR"
        elif esperados is not None:
            con_bd_historico = con_bd_historico or ambito.lower() == "bd_historico.*"
            if ambito.lower() == "bd_historico.*" and privs != esperados:
                estado = "REVISAR"
            elif ambito.lower() != "bd_historico.*" and ambito != "*.*":
                estado = "REVISAR"
        elif solo_lectura and privs & ESCRITURA:
            estado = "REVISAR"
    if no_entendido and estado == "OK":
        estado = "NO_COMPROBADO"    # privilegio que no está en la lista permitida ni en la de escritura
    if esperados is not None and lineas and not con_bd_historico and estado == "OK":
        estado = "REVISAR"          # la cuenta no tiene sus permisos sobre bd_historico
    if roles and estado == "OK":
        estado = "NO_COMPROBADO"
    if not lineas:
        estado = "NO_COMPROBADO"
    return estado, filas


def v5_seguridad(con, motor_carga, motor_crm_sx, sal):
    res, estados, filas = {}, [], []
    res["sesion_ht_solo_lectura"] = entero(q(con, "SELECT @@transaction_read_only AS ro")[0]["ro"]) == 1
    estados.append("OK" if res["sesion_ht_solo_lectura"] else "REVISAR")
    for cuenta, obtener, kw in (("lectura", lambda: show_grants(con), {"esperados": ESPERADOS_HT["lectura"]}),
                                ("carga", None, {"esperados": ESPERADOS_HT["carga"]}),
                                ("crm_sistema", None, {"solo_lectura": True})):
        try:
            if cuenta == "carga":
                with motor_carga.connect() as c2:
                    lineas = show_grants(c2)
            elif cuenta == "crm_sistema":
                with motor_crm_sx.connect() as c3:
                    lineas = show_grants(c3)
            else:
                lineas = obtener()
            est, f = evaluar_grants(lineas, **kw)
        except Exception as e:
            est, f = "NO_COMPROBADO", [{"ambito": "(error)", "privilegios": json.dumps(error_seguro(f"permisos {cuenta}", e))}]
        res[f"permisos_{cuenta}"] = est
        estados.append(est)
        filas += [dict(x, cuenta=cuenta, evaluacion=est) for x in f]
    sal.csv("v5_permisos.csv", filas, ["cuenta", "ambito", "privilegios", "evaluacion"])
    obs = q(con, "SELECT observacion FROM ht_archivo WHERE observacion IS NOT NULL")
    det = q(con, "SELECT detalle FROM ht_archivo_rechazo WHERE detalle IS NOT NULL")
    res["observaciones_con_numeros_largos"] = sum(bool(re.search(r"\d{7,}", r["observacion"])) for r in obs)
    res["detalles_de_rechazo_con_numeros_largos"] = sum(bool(re.search(r"\d{7,}", r["detalle"])) for r in det)
    res["observaciones_con_texto_sql"] = sum(bool(re.search(r"\[SQL:|\[parameters:", r["observacion"])) for r in obs)
    res["archivos_de_carpetas_errores"] = entero(q(con, """SELECT COUNT(*) AS n FROM ht_archivo
        WHERE LOWER(COALESCE(ruta_origen, '')) LIKE '%errores%'""")[0]["n"])
    if (res["observaciones_con_numeros_largos"] or res["detalles_de_rechazo_con_numeros_largos"]
            or res["observaciones_con_texto_sql"] or res["archivos_de_carpetas_errores"]):
        estados.append("REVISAR")
    est = "NO_COMPROBADO" if "NO_COMPROBADO" in estados else ("REVISAR" if "REVISAR" in estados else "OK")
    return est, res


COLS_TEL = [("tipo_cto_busqueda", "TipoCtoBusqueda"), ("origen_id", "Origen_id"), ("proveedor_origen_id", "ProveedorOrigen_id"),
            ("operador_origen_id", "OperadorTelfOrigen_id"), ("timbra", "Timbra"), ("valido_call", "ValidoCall"),
            ("nro_gest_calltel", "NroGest_CallTel"), ("mejor_gestion_id", "Mejor_ges_id"), ("fecha_registro", "fecha_registro")]


def v6_vacios(con, motor_crm_sx, sal):
    from cargador.bd import leer_crm_sistema
    copias = {r["tabla_origen"]: str(r["ejecutado_en"]) for r in q(con, "SELECT tabla_origen, ejecutado_en FROM ht_copia_crm")}
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    filas = []
    d = q(con, "SELECT COUNT(*) AS n, SUM(tipo_inicio_gestion IS NULL) AS nulos FROM crm_obligacion_mes")[0]
    o = leer_crm_sistema(motor_crm_sx, f"""
        SELECT COUNT(*) AS n, SUM(o.Tipo_InicioGestion IS NULL) AS nulos,
               SUM(o.Tipo_InicioGestion IS NOT NULL AND CAST(o.Tipo_InicioGestion AS CHAR) NOT REGEXP '^-?[0-9]+$') AS no_enteros
        FROM obligacion o JOIN campana c ON c.idCampana = o.Campana_id
        WHERE c.Cartera_id = {CARTERA} AND o.idObligacion IS NOT NULL AND o.Deudor_id IS NOT NULL""").iloc[0]
    filas.append({"tabla": "crm_obligacion_mes", "columna": "tipo_inicio_gestion", "copia_hecha": copias.get("obligacion"),
                  "crm_sistema_consultado": ahora, "filas_copia": entero(d["n"]), "vacios_copia": entero(d["nulos"]) or 0,
                  "filas_crm_sistema": int(o["n"]), "vacios_crm_sistema": int(o["nulos"] or 0), "no_enteros_crm_sistema": int(o["no_enteros"] or 0)})
    sel_d = ", ".join(f"SUM({c} IS NULL) AS {c}" for c, _ in COLS_TEL)
    d = q(con, f"SELECT COUNT(*) AS n, {sel_d} FROM crm_telefono")[0]
    sel_o = ", ".join((f"SUM(t.{s} IS NULL) AS {c}" if c == "fecha_registro" else
                       f"SUM(t.{s} IS NULL) AS {c}, SUM(t.{s} IS NOT NULL AND CAST(t.{s} AS CHAR) NOT REGEXP '^-?[0-9]+$') AS {c}_ne")
                      for c, s in COLS_TEL)
    o = leer_crm_sistema(motor_crm_sx, f"""
        SELECT COUNT(*) AS n, {sel_o}
        FROM telefono t
        WHERE t.Deudor_id IN (SELECT DISTINCT o.Deudor_id FROM obligacion o JOIN campana c ON c.idCampana = o.Campana_id
                              WHERE c.Cartera_id = {CARTERA})
          AND t.idTelefono IS NOT NULL AND t.numero IS NOT NULL AND TRIM(t.numero) <> '' AND CHAR_LENGTH(TRIM(t.numero)) <= 11""").iloc[0]
    for c, s in COLS_TEL:
        filas.append({"tabla": "crm_telefono", "columna": c, "copia_hecha": copias.get("telefono"), "crm_sistema_consultado": ahora,
                      "filas_copia": entero(d["n"]), "vacios_copia": entero(d[c]) or 0, "filas_crm_sistema": int(o["n"]),
                      "vacios_crm_sistema": int(o[c] or 0), "no_enteros_crm_sistema": (int(o[c + "_ne"] or 0) if c != "fecha_registro" else None)})
    for f in filas:
        f["diferencia_vacios"] = f["vacios_copia"] - (f["vacios_crm_sistema"] + (f["no_enteros_crm_sistema"] or 0))
        f["diferencia_filas"] = f["filas_copia"] - f["filas_crm_sistema"]
    sal.csv("v6_vacios_crm_sistema_vs_copia.csv", filas, ["tabla", "columna", "copia_hecha", "crm_sistema_consultado", "filas_copia",
            "vacios_copia", "filas_crm_sistema", "vacios_crm_sistema", "no_enteros_crm_sistema", "diferencia_vacios", "diferencia_filas"])
    res = {f["columna"]: {"diferencia_vacios": f["diferencia_vacios"], "diferencia_filas": f["diferencia_filas"]} for f in filas}
    res["copia_hecha"] = copias
    revisar = any(f["diferencia_vacios"] or f["diferencia_filas"] for f in filas)
    return ("REVISAR" if revisar else "OK"), res


# ───────────────────────────────────────────── principal
def main(argv=None):
    ap = argparse.ArgumentParser(description="Validación independiente de la carga del IVR (solo lectura)")
    ap.add_argument("--salidas", required=True)
    ap.add_argument("--corrida", default=datetime.now().strftime("%Y-%m-%d_%H-%M-%S"))
    ap.add_argument("--carpeta", default="/datos/ivr")
    a = ap.parse_args(argv)
    if not re.fullmatch(r"[0-9A-Za-z_-]{1,40}", a.corrida):
        print("identificador de corrida no válido", flush=True)
        return 1
    carpeta = os.path.join(a.salidas, f"corrida_{a.corrida}")
    os.makedirs(carpeta, exist_ok=False)  # nunca se reemplaza una corrida anterior
    sal = Salidas(carpeta)
    inicio = time.time()
    with open(os.path.abspath(__file__), "rb") as fh:
        huella = hashlib.sha256(fh.read()).hexdigest()
    res = {"orden": "ANALISIS-016", "version": VERSION, "sha256_script": huella, "corrida": a.corrida,
           "inicio": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "comprobaciones": {}, "errores": []}
    try:
        lectura = motor("HT_LECTURA_USER", "HT_LECTURA_PASSWORD")
        carga = motor("HT_CARGA_USER", "HT_CARGA_PASSWORD")
        from cargador.bd import motor_crm_sistema
        crm_sx = motor_crm_sistema()
        with lectura.connect() as con:
            res["mysql_ht"] = q(con, "SELECT VERSION() AS v")[0]["v"]
            pasos = [("v0_carpeta", lambda: v0_carpeta(con, a.carpeta, sal)),
                     ("v1_completitud", lambda: v1_completitud(con, sal)),
                     ("v2v3_desde_cruda", lambda: v2v3_desde_cruda(con, sal)),
                     ("v2_relaciones", lambda: v2_relaciones(con, sal)),
                     ("v4_mismo_numero_y_hora", lambda: v4_coincidencias(con, sal)),
                     ("v5_seguridad", lambda: v5_seguridad(con, carga, crm_sx, sal)),
                     ("v6_vacios", lambda: v6_vacios(con, crm_sx, sal))]
            for nombre, fn in pasos:
                log(nombre)
                try:
                    r = fn()
                    if nombre == "v2v3_desde_cruda":
                        res["comprobaciones"]["v2_normalizacion_desde_cruda"] = {"estado": r[0], **r[1]}
                        res["comprobaciones"]["v3_tipificacion_desde_cruda"] = {"estado": r[2], **r[3]}
                    else:
                        res["comprobaciones"][nombre] = {"estado": r[0], **r[1]}
                except Exception as e:
                    err = error_seguro(nombre, e)
                    res["errores"].append(err)
                    res["comprobaciones"][nombre] = {"estado": "NO_COMPROBADO", "error": err}
        estados = [c["estado"] for c in res["comprobaciones"].values()]
        res["estado"] = "NO_COMPROBADO" if "NO_COMPROBADO" in estados else ("REVISAR" if "REVISAR" in estados else "OK")
    except Exception as e:
        res["errores"].append(error_seguro("conexion", e))
        res["estado"] = "ERROR"
    res["para_revisar"] = [f"{k}: {v['estado']}" for k, v in res["comprobaciones"].items() if v["estado"] != "OK"]
    res["segundos"] = round(time.time() - inicio, 1)
    ruta_res = os.path.join(carpeta, "resumen_analisis016.json")
    with open(ruta_res, "w", encoding="utf-8") as fh:
        json.dump(res, fh, ensure_ascii=False, indent=2, default=str)
    retirados = autocomprobar(sal.archivos + [ruta_res], excluir=[huella])
    if retirados:
        res["salidas_retiradas_por_autocomprobacion"] = retirados
        res["estado"] = "REVISAR" if res["estado"] == "OK" else res["estado"]
        with open(ruta_res, "w", encoding="utf-8") as fh:
            json.dump({k: res[k] for k in ("orden", "version", "corrida", "estado", "salidas_retiradas_por_autocomprobacion",
                                           "segundos")}, fh, ensure_ascii=False, indent=2, default=str)
    codigo = {"OK": 0, "REVISAR": 2, "NO_COMPROBADO": 3}.get(res["estado"], 1)
    log(f"Estado {res['estado']} · código {codigo} · {res['segundos']} s · corrida_{a.corrida}")
    for p in res["para_revisar"]:
        log("  -", p)
    return codigo


if __name__ == "__main__":
    sys.exit(main())
