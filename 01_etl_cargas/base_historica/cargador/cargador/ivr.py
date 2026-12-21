# -*- coding: utf-8 -*-
"""
Carga del IVR (fase 1, diseño ANALISIS-008 v0.8). Por archivo y en una sola transacción:
1. Huella SHA-256 del contenido: si ya está en ht_archivo, el archivo se omite (nada entra dos veces).
2. Cabecera: la primera de las 15 primeras líneas que tenga al menos 3 columnas del formato IVR de ht_formato.
3. Cruda (raw_ivr): cada fila tal cual, en texto, con el SHA-256 de la línea original.
4. Evento (ht_evento): documento como texto (8 dígitos si tenía 7 o menos: se repara el cero, nunca se recorta),
   número normalizado (solo dígitos, sin 51), fecha y hora, duración y la tipificación de la primera regla de
   map_tipif_ht que calza (versión vigente). Lo que no se puede normalizar va a ht_archivo_rechazo con su motivo; la
   fila sigue en la cruda.
5. Atribución: por obligación (Codigo cliente = idObligacion de la copia de Crm_Sistema) y, lo que quede, por documento y
   número en la campaña vigente en la fecha; si calza con más de una campaña no se adivina (SIN_ATRIBUIR).
Los registros y el resumen no llevan DNI, nombres ni números: solo conteos y nombres de archivo.
"""
import csv
import hashlib
import io
import json
import os
import re
import time
import unicodedata
from collections import Counter
from datetime import datetime

import pandas as pd
from sqlalchemy import text

from . import VERSION

CANAL = "IVR"
CRM_SX = 1
MAX_LINEAS_CABECERA = 15
REQUERIDAS = ("numero marcado", "estado", "fecha de inicio", "hora de inicio")
EXTENSIONES = (".csv", ".txt", ".xlsx", ".xls")
FORMATOS_FECHA = ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%d-%m-%Y %H:%M:%S")


# ───────────────────────────────────────────── utilidades
def norm(s):
    """Para comparar nombres y estados como lo hace MySQL (utf8mb4_unicode_ci): sin tildes, sin mayúsculas, sin espacios extra."""
    s = unicodedata.normalize("NFKD", str(s or "")).replace("﻿", "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return " ".join(s.casefold().split())


def firma(columnas):
    """Como gen_sql.py de ANALISIS-008: SHA-256 de las columnas en minúscula, unidas con «|»."""
    return hashlib.sha256("|".join(str(c).strip().lower() for c in columnas).encode()).hexdigest()


def sha256_archivo(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _vacio(v):
    if v is None:
        return True
    if not isinstance(v, (str, bytes)):
        try:
            if pd.isna(v):
                return True
        except (TypeError, ValueError):
            pass
    return str(v).strip() == ""


def _t(v):
    return None if _vacio(v) else str(v).strip()


def decodificar(b):
    if b[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return b.decode("utf-16"), "utf-16"
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return b.decode(enc), enc
        except UnicodeDecodeError:
            pass
    return b.decode("latin-1"), "latin-1"


# ───────────────────────────────────────────── lectura del archivo (filas de texto)
def leer_filas(ruta, formatos):
    """Devuelve (formato, cabecera_original, filas, meta) o (None, None, None, meta) si no es un reporte de IVR.
    filas = lista de (campos, línea_original). meta trae codificación, separador, línea de cabecera y líneas vacías."""
    meta = {"codificacion": None, "separador": None, "linea_cabecera": None, "lineas_vacias": 0, "hoja": None}
    conocidas = {}
    for f in formatos:
        for nombre, destino in f["columnas"]:
            conocidas[norm(nombre)] = destino
    ext = os.path.splitext(ruta)[1].lower()
    if ext in (".xlsx", ".xls"):
        hojas = pd.read_excel(ruta, header=None, dtype=str, sheet_name=None)
        for hoja, df in hojas.items():
            filas_txt = [[("" if _vacio(x) else re.sub(r"^(\d{4}-\d{2}-\d{2}) 00:00:00$", r"\1", str(x))) for x in fila]
                         for fila in df.itertuples(index=False)]
            for i, campos in enumerate(filas_txt[:MAX_LINEAS_CABECERA]):
                if sum(norm(c) in conocidas for c in campos) >= 3:
                    meta.update(codificacion="xlsx", linea_cabecera=i, hoja=str(hoja))
                    cab = [c for c in campos]
                    while cab and cab[-1] == "":
                        cab.pop()
                    datos = []
                    for campos_d in filas_txt[i + 1:]:
                        if all(c.strip() == "" for c in campos_d):
                            meta["lineas_vacias"] += 1
                            continue
                        datos.append((campos_d, "\t".join(campos_d)))
                    return _elegir_formato(cab, formatos), cab, datos, meta
        return None, None, None, meta
    with open(ruta, "rb") as fh:
        contenido, enc = decodificar(fh.read())
    meta["codificacion"] = enc
    lineas = contenido.splitlines()
    for i, linea in enumerate(lineas[:MAX_LINEAS_CABECERA]):
        for sep in (",", ";", "\t", "|"):
            campos = next(csv.reader([linea], delimiter=sep))
            if sum(norm(c) in conocidas for c in campos) >= 3:
                meta.update(separador=sep, linea_cabecera=i)
                datos = []
                for l in lineas[i + 1:]:
                    if l.replace(sep, "").strip() == "":
                        meta["lineas_vacias"] += 1
                        continue
                    datos.append((next(csv.reader([l], delimiter=sep)), l))
                return _elegir_formato(campos, formatos), campos, datos, meta
    return None, None, None, meta


def _elegir_formato(cabecera, formatos):
    """El formato con la misma firma; si no hay, el que comparte más columnas (la diferencia queda anotada)."""
    fi = firma(cabecera)
    for f in formatos:
        if f["firma_cabecera"] == fi:
            return dict(f, firma_igual=True)
    nombres = {norm(c) for c in cabecera}
    mejor = max(formatos, key=lambda f: len(nombres & {norm(n) for n, _ in f["columnas"]}))
    return dict(mejor, firma_igual=False)


# ───────────────────────────────────────────── normalización (misma lógica que el SQL de ejemplo de ANALISIS-008)
def documento(v):
    s = _t(v)
    if s is None:
        return None, None
    if re.fullmatch(r"\d{1,7}", s):
        return s.zfill(8), None          # reparar el cero perdido (regla 20-empresa-datos); nunca recortar
    if len(s) > 14:
        return None, "DOC_LARGO"
    return s, None


def numero(v):
    s = _t(v)
    if s is None:
        return None
    d = re.sub(r"\D", "", s)
    if re.fullmatch(r"51\d{9}", d):
        d = d[2:]
    return d or None


def fecha_hora(fecha, hora):
    f, h = _t(fecha), _t(hora)
    if f is None:
        return None
    if re.match(r"^\d{4}-\d{2}-\d{2}", f):          # Excel: «2026-08-03 00:00:00»
        f = f[:10]
    if h is None:
        h = "00:00:00"
    if re.match(r"^\d{4}-\d{2}-\d{2} ", h):          # hora con fecha pegada
        h = h[11:]
    h = h.split(".")[0]
    for fmt in FORMATOS_FECHA:
        try:
            return datetime.strptime(f"{f} {h}", fmt)
        except ValueError:
            pass
    return None


def duracion(v, formato):
    s = _t(v)
    if s is None:
        return None
    if re.fullmatch(r"\d+", s):
        n = int(s)
    else:
        m = re.fullmatch(r"(\d+):(\d{1,2}):(\d{1,2})", s) or re.fullmatch(r"()(\d+):(\d{1,2})", s)
        if not m:
            return None
        h = int(m.group(1) or 0)
        n = h * 3600 + int(m.group(2)) * 60 + int(m.group(3))
    return n if n <= 65535 else None


def operador(destino):
    s = _t(destino)
    if s is None:
        return None
    o = s.split(" - ")[-1].strip().upper()
    return o if len(o) <= 12 else None


# ───────────────────────────────────────────── lectura de catálogos de la base
def cargar_formatos(con):
    filas = con.execute(text("""SELECT formato_id, proveedor_id, codigo, tipo_archivo, linea_cabecera, separador, firma_cabecera,
                                       columnas, formato_fecha, formato_duracion
                                FROM ht_formato WHERE canal = :c"""), {"c": CANAL}).mappings().all()
    res = []
    for f in filas:
        d = dict(f)
        d["columnas"] = json.loads(d["columnas"]) if isinstance(d["columnas"], str) else d["columnas"]
        res.append(d)
    if not res:
        raise RuntimeError("No hay formatos IVR en ht_formato (¿se instaló la base?)")
    return res


def cargar_reglas(con):
    v = con.execute(text("""SELECT MAX(version) FROM map_tipif_ht WHERE canal = :c AND vigente_desde <= CURDATE()
                            AND (vigente_hasta IS NULL OR vigente_hasta >= CURDATE())"""), {"c": CANAL}).scalar()
    reglas = con.execute(text("""SELECT regla_id, proveedor_id, formato_id, estado_crudo, causa_q850, digito, intento_cero, prioridad, codigo_ht
                                 FROM map_tipif_ht WHERE canal = :c AND version = :v ORDER BY prioridad, regla_id"""),
                         {"c": CANAL, "v": v}).mappings().all()
    if not reglas:
        raise RuntimeError("No hay reglas IVR vigentes en map_tipif_ht")
    return v, [dict(r) for r in reglas]


def tipificar(ev, reglas):
    for r in reglas:
        if r["proveedor_id"] is not None and r["proveedor_id"] != ev["proveedor_id"]:
            continue
        if r["formato_id"] is not None and r["formato_id"] != ev["formato_id"]:
            continue
        if r["estado_crudo"] is not None and norm(r["estado_crudo"]) != norm(ev["estado_crudo"]):
            continue
        if r["causa_q850"] is not None and r["causa_q850"] != ev["causa_q850"]:
            continue
        if r["digito"] is not None and norm(r["digito"]) != norm(ev["digito"] or ""):
            continue
        if r["intento_cero"] is not None and bool(r["intento_cero"]) != (ev["n_intentos"] == 0):
            continue
        return r["codigo_ht"], r["regla_id"]
    return None, None


def largos(con, tabla):
    return {c: n for c, n in con.execute(text("""SELECT column_name, character_maximum_length FROM information_schema.columns
        WHERE table_schema = DATABASE() AND table_name = :t AND character_maximum_length IS NOT NULL"""), {"t": tabla}).all()}


# ───────────────────────────────────────────── carga de un archivo
def cargar_archivo(motor, ruta, ruta_rel, formatos, reglas, version_reglas, q850, cargado_por, log):
    inicio = time.time()
    nombre = os.path.basename(ruta)
    res = {"archivo": ruta_rel, "estado": None, "formato": None, "filas_leidas": 0, "crudas": 0, "eventos": 0,
           "rechazos": {}, "atribucion": {}, "codigos_ht": {}, "anomalias": {}, "fecha_min": None, "fecha_max": None,
           "observacion": None}
    try:
        formato, cabecera, filas, meta = leer_filas(ruta, formatos)
    except Exception as e:
        res.update(estado="ERROR_LECTURA", observacion=f"{type(e).__name__}: {str(e)[:200]}")
        return res
    if formato is None:
        res["estado"] = "NO_ES_IVR"
        return res
    faltan = [c for c in REQUERIDAS if c not in {norm(x) for x in cabecera}]
    if faltan:
        res.update(estado="RECHAZADO_COLUMNAS", formato=formato["codigo"], observacion=f"faltan columnas: {faltan}")
        return res
    sha = sha256_archivo(ruta)
    with motor.begin() as con:
        previo = con.execute(text("SELECT archivo_id, nombre_archivo FROM ht_archivo WHERE sha256 = :s"), {"s": sha}).first()
        if previo:
            res.update(estado="OMITIDO_YA_CARGADO", formato=formato["codigo"],
                       observacion=f"mismo contenido que archivo_id {previo[0]} ({previo[1]})")
            return res
        lar = largos(con, "raw_ivr")
        destino_de = {norm(n): d for n, d in formato["columnas"]}
        pos = [(i, destino_de.get(norm(c)), c) for i, c in enumerate(cabecera)]
        m = re.search(r"(20\d{2})(\d{2})(\d{2})", nombre)
        try:
            fecha_nombre = datetime.strptime("".join(m.groups()), "%Y%m%d").date() if m else None
        except ValueError:
            fecha_nombre = None
        obs = []
        if not formato["firma_igual"]:
            obs.append(f"cabecera distinta a {formato['codigo']} (firma {firma(cabecera)[:12]})")
        if meta["lineas_vacias"]:
            obs.append(f"líneas vacías omitidas: {meta['lineas_vacias']}")
        archivo_id = con.execute(text("""
            INSERT INTO ht_archivo (formato_id, nombre_archivo, ruta_origen, sha256, bytes, fecha_nombre, filas_leidas, estado,
                                    version_cargador, cargado_por, observacion)
            VALUES (:f, :n, :r, :s, :b, :fn, :fl, 'REGISTRADO', :v, :u, :o)"""),
            {"f": formato["formato_id"], "n": nombre[:255], "r": os.path.dirname(ruta_rel)[:500] or None, "s": sha,
             "b": os.path.getsize(ruta), "fn": fecha_nombre, "fl": len(filas), "v": VERSION, "u": cargado_por[:40],
             "o": ("; ".join(obs))[:500] or None}).lastrowid

        crudas, eventos, rechazos = [], [], []
        anom = Counter()
        vistos = {}
        for nro, (campos, linea) in enumerate(filas, start=1):
            fila = {"archivo_id": archivo_id, "nro_fila": nro, "hash_fila": hashlib.sha256(linea.encode("utf-8")).hexdigest()}
            for c in ("id_campana_ivr", "nombre_campana", "numero_marcado", "digito_marcado", "codigo_cliente", "nombre_cliente",
                      "campo_1", "campo_2", "segundos_hablados", "estado", "codigo_isdn", "destino", "fecha_inicio", "hora_inicio",
                      "codigo_identificador"):
                fila[c] = None
            extras = {}
            val = {}
            for i, dest, original in pos:
                v = campos[i] if i < len(campos) else None
                if dest is None or dest == "extras":
                    if not _vacio(v):
                        extras[original] = v
                    continue
                v = None if v is None else str(v)
                if v is not None and v.strip() == "":
                    v = ""
                val[dest] = v
                if v is not None and dest in lar and len(v) > lar[dest]:
                    extras.setdefault("_demasiado_largo", {})[dest] = v
                    v = None
                fila[dest] = v
            sobrantes = campos[len(cabecera):]
            if any(not _vacio(x) for x in sobrantes):
                extras["_campos_sobrantes"] = [x for x in sobrantes]
            fila["extras"] = json.dumps(extras, ensure_ascii=False) if extras else None
            crudas.append(fila)

            # → evento
            if "_campos_sobrantes" in extras or (len(campos) < len(cabecera)
                                                and any(val.get(d) is None for d in ("numero_marcado", "fecha_inicio"))):
                rechazos.append((nro, "COLUMNAS", f"la fila trae {len(campos)} campos y la cabecera {len(cabecera)}"))
                continue
            fh = fecha_hora(val.get("fecha_inicio"), val.get("hora_inicio"))
            if fh is None:
                rechazos.append((nro, "FECHA_ILEGIBLE", f"fecha «{(fila['fecha_inicio'] or '')[:12]}» hora «{(fila['hora_inicio'] or '')[:10]}»"))
                continue
            num = numero(val.get("numero_marcado"))
            if num is None or len(num) > 11:
                rechazos.append((nro, "NUMERO_INVALIDO", "sin dígitos" if num is None else f"número con {len(num)} dígitos"))
                continue
            doc, a_doc = documento(val.get("nombre_cliente"))
            est = val.get("estado") or ""
            isdn = _t(val.get("codigo_isdn"))
            causa = int(isdn) if isdn and re.fullmatch(r"\d{1,5}", isdn) else None
            a = []
            if causa is not None and causa not in q850:
                a.append("Q850_NO_CATALOGADA")
                causa = None
            cc = _t(val.get("codigo_cliente"))
            if cc and re.search(r"[^0-9]", cc):
                a.append("CODIGO_CLIENTE_TEXTO")
            if a_doc:
                a.append(a_doc)
            if norm(est) != norm("Llamada contestada"):
                dig = None
            else:
                dig = (_t(val.get("digito_marcado")) or "N")[:2]
            idp = _t(val.get("codigo_identificador"))
            clave = (idp, num, fh) if idp else (None, num, fh, _t(val.get("id_campana_ivr")))
            if clave in vistos:
                rechazos.append((nro, "DUPLICADO", f"misma llamada que la fila {vistos[clave]} del mismo archivo"))
                continue
            vistos[clave] = nro
            ev = {"canal": CANAL, "proveedor_id": formato["proveedor_id"], "formato_id": formato["formato_id"], "archivo_id": archivo_id,
                  "nro_fila": nro, "crm_sx": CRM_SX, "documento": doc, "numero": num, "operador": operador(val.get("destino")), "fecha_hora": fh,
                  "n_intentos": 1, "estado_crudo": est[:40], "causa_q850": causa, "duracion_seg": duracion(val.get("segundos_hablados"), formato["formato_duracion"]),
                  "digito": dig, "id_proveedor": (idp or None) and idp[:40],
                  "obligacion_id": int(cc) if cc and re.fullmatch(r"\d{8}", cc) else None,
                  "anomalia": (";".join(a))[:40] or None}
            ev["codigo_ht"], ev["regla_id"] = tipificar(ev, reglas)
            if ev["codigo_ht"] is None:
                rechazos.append((nro, "OTRO", "ninguna regla de tipificación calza (falta la red de seguridad 4999)"))
                continue
            for x in a:
                anom[x] += 1
            eventos.append(ev)

        # Duplicados con archivos ya cargados (misma llamada en dos archivos distintos)
        if eventos:
            fmin = min(e["fecha_hora"] for e in eventos)
            fmax = max(e["fecha_hora"] for e in eventos)
            existentes = con.execute(text("""SELECT id_proveedor, numero, fecha_hora, archivo_id, nro_fila FROM ht_evento
                WHERE canal = :c AND fecha_hora BETWEEN :a AND :b AND archivo_id <> :id"""),
                {"c": CANAL, "a": fmin, "b": fmax, "id": archivo_id}).all()
            ya = {}
            for idp, num, fh, aid, nf in existentes:
                ya[(idp, num, fh)] = (aid, nf)
            limpios = []
            for e in eventos:
                k = (e["id_proveedor"], e["numero"], e["fecha_hora"])
                if k in ya:
                    aid, nf = ya[k]
                    rechazos.append((e["nro_fila"], "DUPLICADO", f"misma llamada que el archivo_id {aid}, fila {nf}"))
                else:
                    limpios.append(e)
            eventos = limpios

        # Escritura
        cols_c = list(crudas[0]) if crudas else []
        if crudas:
            con.execute(text(f"INSERT INTO raw_ivr ({', '.join(cols_c)}) VALUES ({', '.join(':' + c for c in cols_c)})"), crudas)
        cols_e = ["canal", "proveedor_id", "archivo_id", "nro_fila", "crm_sx", "documento", "numero", "operador", "fecha_hora", "n_intentos",
                  "estado_crudo", "causa_q850", "duracion_seg", "digito", "id_proveedor", "obligacion_id", "codigo_ht", "regla_id", "anomalia"]
        if eventos:
            filas_e = [{c: e[c] for c in cols_e} for e in eventos]
            for i in range(0, len(filas_e), 2000):
                con.execute(text(f"""INSERT INTO ht_evento ({', '.join(cols_e)}, metodo_atribucion)
                                     VALUES ({', '.join(':' + c for c in cols_e)}, 'SIN_ATRIBUIR')"""), filas_e[i:i + 2000])
        if rechazos:
            con.execute(text("INSERT INTO ht_archivo_rechazo (archivo_id, nro_fila, motivo, detalle) VALUES (:a, :n, :m, :d)"),
                        [{"a": archivo_id, "n": n, "m": mo, "d": d[:255]} for n, mo, d in rechazos])

        # Atribución (6.3): por obligación y, lo que quede, por documento y número en la campaña vigente en la fecha
        con.execute(text("""
            UPDATE ht_evento e
            JOIN crm_obligacion_mes o ON o.crm_sx = e.crm_sx AND o.obligacion_id = e.obligacion_id
            JOIN crm_campana c ON c.crm_sx = o.crm_sx AND c.campana_id = o.campana_id
            SET e.campana_id = o.campana_id, e.deudor_id = o.deudor_id, e.cartera_id = c.cartera_id, e.metodo_atribucion = 'ID_OBLIGACION'
            WHERE e.archivo_id = :a AND e.obligacion_id IS NOT NULL"""), {"a": archivo_id})
        con.execute(text("""
            UPDATE ht_evento e
            JOIN (
                SELECT e2.evento_id, MIN(o.campana_id) AS campana_id, MIN(d.deudor_id) AS deudor_id,
                       MIN(c.cartera_id) AS cartera_id, MIN(t.telefono_id) AS telefono_id
                FROM ht_evento e2
                JOIN crm_deudor d         ON d.crm_sx = e2.crm_sx AND d.documento = e2.documento
                JOIN crm_telefono t       ON t.crm_sx = d.crm_sx AND t.deudor_id = d.deudor_id AND t.numero_norm = e2.numero
                JOIN crm_obligacion_mes o ON o.crm_sx = d.crm_sx AND o.deudor_id = d.deudor_id
                JOIN crm_campana c        ON c.crm_sx = o.crm_sx AND c.campana_id = o.campana_id
                                         AND e2.fecha BETWEEN c.fecha_inicio AND c.fecha_fin
                WHERE e2.archivo_id = :a AND e2.metodo_atribucion = 'SIN_ATRIBUIR'
                GROUP BY e2.evento_id
                HAVING COUNT(DISTINCT o.campana_id) = 1 AND COUNT(DISTINCT d.deudor_id) = 1
            ) u ON u.evento_id = e.evento_id
            SET e.campana_id = u.campana_id, e.deudor_id = u.deudor_id, e.cartera_id = u.cartera_id,
                e.telefono_id = u.telefono_id, e.metodo_atribucion = 'DOC_NUMERO'"""), {"a": archivo_id})
        con.execute(text("""
            UPDATE ht_evento e
            JOIN (SELECT t.crm_sx, t.deudor_id, t.numero_norm, MIN(t.telefono_id) AS tid
                  FROM crm_telefono t
                  WHERE t.numero_norm IS NOT NULL
                    AND t.deudor_id IN (SELECT DISTINCT deudor_id FROM ht_evento WHERE archivo_id = :a AND deudor_id IS NOT NULL)
                  GROUP BY t.crm_sx, t.deudor_id, t.numero_norm HAVING COUNT(*) = 1) t
              ON t.crm_sx = e.crm_sx AND t.deudor_id = e.deudor_id AND t.numero_norm = e.numero
            SET e.telefono_id = t.tid
            WHERE e.archivo_id = :a AND e.telefono_id IS NULL"""), {"a": archivo_id})

        # Cierre del archivo
        rango = con.execute(text("SELECT MIN(fecha_hora), MAX(fecha_hora) FROM ht_evento WHERE archivo_id = :a"), {"a": archivo_id}).first()
        alerta = int(bool(fecha_nombre and rango[0] and not (rango[0].date() <= fecha_nombre <= rango[1].date())))
        con.execute(text("""UPDATE ht_archivo SET fecha_min = :fmin, fecha_max = :fmax, filas_cargadas = :fc, filas_rechazadas = :fr,
                                   estado = 'CARGADO', alerta_fechas = :al, cargado_en = NOW() WHERE archivo_id = :a"""),
                    {"fmin": rango[0], "fmax": rango[1], "fc": len(crudas), "fr": len(rechazos), "al": alerta, "a": archivo_id})
        atr = dict(con.execute(text("SELECT metodo_atribucion, COUNT(*) FROM ht_evento WHERE archivo_id = :a GROUP BY metodo_atribucion"),
                               {"a": archivo_id}).all())
        cod = dict(con.execute(text("SELECT codigo_ht, COUNT(*) FROM ht_evento WHERE archivo_id = :a GROUP BY codigo_ht"),
                               {"a": archivo_id}).all())
    res.update(estado="CARGADO", formato=formato["codigo"], archivo_id=archivo_id, filas_leidas=len(filas), crudas=len(crudas),
               eventos=len(eventos), rechazos=dict(Counter(m for _, m, _ in rechazos)), atribucion=atr,
               codigos_ht={str(k): v for k, v in cod.items()}, anomalias=dict(anom),
               fecha_min=str(rango[0]) if rango[0] else None, fecha_max=str(rango[1]) if rango[1] else None,
               alerta_fechas=alerta, segundos=round(time.time() - inicio, 1), observacion="; ".join(obs) or None)
    log(f"✅ {ruta_rel}: {len(crudas)} filas · {len(eventos)} eventos · rechazos {res['rechazos'] or 0} · atribución {atr}")
    return res


def buscar_archivos(carpeta):
    for raiz, _, archivos in os.walk(carpeta):
        if os.path.basename(raiz).lower() == "errores":
            continue
        for a in sorted(archivos):
            if a.lower().endswith(EXTENSIONES) and not a.startswith("~$"):
                yield os.path.join(raiz, a)


def cargar_carpeta(motor, carpeta, cargado_por, log):
    with motor.connect() as con:
        formatos = cargar_formatos(con)
        version, reglas = cargar_reglas(con)
        q850 = {r[0] for r in con.execute(text("SELECT causa FROM cat_q850")).all()}
    log(f"Formatos IVR: {[f['codigo'] for f in formatos]} · reglas versión {version} ({len(reglas)})")
    resultados = []
    for ruta in buscar_archivos(carpeta):
        rel = os.path.relpath(ruta, carpeta)
        try:
            r = cargar_archivo(motor, ruta, rel, formatos, reglas, version, q850, cargado_por, log)
        except Exception as e:  # la transacción del archivo ya se deshizo; se sigue con el siguiente
            r = {"archivo": rel, "estado": "ERROR", "observacion": f"{type(e).__name__}: {str(e)[:300]}"}
            log(f"❌ {rel}: {r['observacion']}")
        resultados.append(r)
    return resultados
