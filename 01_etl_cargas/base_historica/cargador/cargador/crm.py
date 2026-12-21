# -*- coding: utf-8 -*-
"""
Copia mínima de Crm_Sistema a bd_historico para atribuir el IVR (diseño ANALISIS-008 v0.8, capa 2): campañas de la 57, sus
obligaciones, sus deudores (solo id y documento, sin nombres) y los teléfonos de esos deudores.
Solo SELECT sobre bd_crm. En bd_historico se reemplaza fila por fila (INSERT … ON DUPLICATE KEY UPDATE).
"""
import re
import time
from datetime import date, datetime

import pandas as pd
from sqlalchemy import text

from .bd import leer_crm_sistema, lista_params

CRM_SX = 1
CARTERA = 57
LOTE_IDS = 1000


def _nulo(v):
    """None, NaN o NaT (pandas devuelve NaT para un DATETIME vacío, y NaT pasa por datetime)."""
    if v is None:
        return True
    if isinstance(v, (str, bytes)):
        return False
    try:
        return bool(pd.isna(v))
    except (TypeError, ValueError):
        return False


def _ahora():
    return datetime.now().replace(microsecond=0)


def _txt(v):
    if _nulo(v):
        return None
    s = str(v).strip()
    return s if s != "" else None


def _ent(v):
    if _nulo(v):
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        s = str(v).strip()
        return int(s) if re.fullmatch(r"-?\d+", s) else None


def _num(v):
    if _nulo(v):
        return None
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return None


def _fecha(v):
    if _nulo(v):
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v).strip()[:10]
    for f in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(s, f).date()
        except ValueError:
            pass
    return None


def _fechahora(v):
    if _nulo(v):
        return None
    if isinstance(v, datetime):
        return v
    try:
        return pd.Timestamp(str(v)).to_pydatetime()
    except (ValueError, TypeError):
        return None


def numero_norm(numero):
    """Como en los reportes: solo dígitos y sin 51; vacío si el número trae letras (D35)."""
    s = _txt(numero)
    if s is None or re.search(r"[A-Za-z]", s):
        return None
    d = re.sub(r"\D", "", s)
    if re.fullmatch(r"51\d{9}", d):
        d = d[2:]
    return d if d and len(d) <= 11 else None


def _upsert(con, tabla, columnas, filas, clave):
    if not filas:
        return 0
    ph = ", ".join(f":{c}" for c in columnas)
    act = ", ".join(f"{c} = VALUES({c})" for c in columnas if c not in clave)
    sql = text(f"INSERT INTO {tabla} ({', '.join(columnas)}) VALUES ({ph}) ON DUPLICATE KEY UPDATE {act}")
    for i in range(0, len(filas), 1000):
        con.execute(sql, filas[i:i + 1000])
    return len(filas)


def _control(con, tabla, filas, estado, inicio, mensaje=None):
    con.execute(text("""
        INSERT INTO ht_copia_crm (crm_sx, tabla_origen, ultimo_id, ultima_fecha, filas_ultima, estado, ejecutado_en, duracion_seg, mensaje)
        VALUES (:crm_sx, :t, NULL, :f, :n, :e, :ini, :d, :m)
        ON DUPLICATE KEY UPDATE ultima_fecha = VALUES(ultima_fecha), filas_ultima = VALUES(filas_ultima), estado = VALUES(estado),
                                ejecutado_en = VALUES(ejecutado_en), duracion_seg = VALUES(duracion_seg), mensaje = VALUES(mensaje)"""),
                {"crm_sx": CRM_SX, "t": tabla, "f": _ahora(), "n": filas, "e": estado, "ini": inicio,
                 "d": int(time.time() - inicio.timestamp()), "m": (mensaje or "")[:255] or None})


def copiar_crm(motor_crm_sx, motor_ht, log):
    """Copia la 57 completa (todas sus campañas). Devuelve un resumen sin datos personales."""
    res = {}
    ahora = _ahora()
    # 1. Campañas de la cartera 57
    ini = _ahora()
    camp = leer_crm_sistema(motor_crm_sx, """
        SELECT c.idCampana, c.Cartera_id, c.nombre, c.fecha_inicio, c.fecha_fin, c.activo, c.eliminado
        FROM campana c WHERE c.Cartera_id = :cart""", {"cart": CARTERA})
    filas = [{"crm_sx": CRM_SX, "campana_id": _ent(r.idCampana), "cartera_id": _ent(r.Cartera_id), "nombre": _txt(r.nombre) or "",
              "fecha_inicio": _fecha(r.fecha_inicio), "fecha_fin": _fecha(r.fecha_fin), "activo": _ent(r.activo),
              "eliminado": _ent(r.eliminado), "copiado_en": ahora} for r in camp.itertuples()]
    with motor_ht.begin() as con:
        res["campanas"] = _upsert(con, "crm_campana", list(filas[0]) if filas else [], filas, {"crm_sx", "campana_id"})
        _control(con, "campana", res["campanas"], "OK", ini)
    log(f"Copia de Crm_Sistema · campañas de la {CARTERA}: {res['campanas']}")
    ids_camp = sorted({f["campana_id"] for f in filas})

    # 2. Obligaciones de esas campañas (una fila por obligación y campaña)
    ini = _ahora()
    obl_filas, deudores = [], set()
    sin_tipo = 0
    for cid in ids_camp:
        ob = leer_crm_sistema(motor_crm_sx, """
            SELECT o.idObligacion, o.Campana_id, o.Deudor_id, o.nrooperacion, o.producto, o.moneda, o.capital, o.deuda_total,
                   o.deuda_vencida, o.monto_campania, o.desc_campania, o.IdSegmento, o.cosecha, o.fecha_vencimiento,
                   o.Tipo_InicioGestion, o.activo, o.eliminado, o.retirado
            FROM obligacion o WHERE o.Campana_id = :c""", {"c": cid})
        for r in ob.itertuples():
            tipo = _ent(r.Tipo_InicioGestion)
            sin_tipo += tipo is None
            mon = _txt(r.moneda)
            obl_filas.append({
                "crm_sx": CRM_SX, "obligacion_id": _ent(r.idObligacion), "campana_id": _ent(r.Campana_id), "deudor_id": _ent(r.Deudor_id),
                "nro_operacion": _txt(r.nrooperacion), "producto": (_txt(r.producto) or None) and " ".join(str(r.producto).split())[:255],
                "moneda": (mon[:1].upper() if mon else None), "capital": _num(r.capital), "deuda_total": _num(r.deuda_total),
                "deuda_vencida": _num(r.deuda_vencida), "monto_campania": _num(r.monto_campania),
                "desc_campania": (_txt(r.desc_campania) or None) and str(r.desc_campania).strip()[:100],
                "id_segmento": _ent(r.IdSegmento) or 0, "cosecha": _txt(r.cosecha), "fecha_vencimiento": _fecha(r.fecha_vencimiento),
                "tipo_inicio_gestion": tipo, "activo": _ent(r.activo), "eliminado": _ent(r.eliminado), "retirado": _ent(r.retirado),
                "copiado_en": ahora})
            if _ent(r.Deudor_id) is not None:
                deudores.add(_ent(r.Deudor_id))
    obl_filas = [f for f in obl_filas if f["obligacion_id"] is not None and f["deudor_id"] is not None and f["campana_id"] is not None]
    with motor_ht.begin() as con:
        res["obligaciones"] = _upsert(con, "crm_obligacion_mes", list(obl_filas[0]) if obl_filas else [], obl_filas, {"crm_sx", "obligacion_id"})
        _control(con, "obligacion", res["obligaciones"], "OK", ini, f"sin Tipo_InicioGestion: {sin_tipo}" if sin_tipo else None)
    res["obligaciones_sin_tipo_inicio"] = sin_tipo
    log(f"Copia de Crm_Sistema · obligaciones: {res['obligaciones']} (sin Tipo_InicioGestion: {sin_tipo})")

    # 3. Deudores (id y documento como TEXTO; sin nombres)
    ini = _ahora()
    ids = sorted(deudores)
    deu_filas, sin_doc = [], 0
    for i in range(0, len(ids), LOTE_IDS):
        en, p = lista_params("d", ids[i:i + LOTE_IDS])
        de = leer_crm_sistema(motor_crm_sx, f"""
            SELECT d.idDeudor, d.documento, d.tipo_doc, d.activo, d.fallecido FROM deudor d WHERE d.idDeudor IN ({en})""", p)
        for r in de.itertuples():
            doc = _txt(r.documento)
            if doc is None:
                sin_doc += 1
                continue
            deu_filas.append({"crm_sx": CRM_SX, "deudor_id": _ent(r.idDeudor), "documento": doc[:14], "tipo_doc": (_txt(r.tipo_doc) or None) and str(r.tipo_doc)[:10],
                              "activo": _ent(r.activo), "fallecido": _ent(r.fallecido) or 0, "copiado_en": ahora})
    with motor_ht.begin() as con:
        res["deudores"] = _upsert(con, "crm_deudor", list(deu_filas[0]) if deu_filas else [], deu_filas, {"crm_sx", "deudor_id"})
        _control(con, "deudor", res["deudores"], "OK", ini, f"sin documento: {sin_doc}" if sin_doc else None)
    res["deudores_sin_documento"] = sin_doc
    log(f"Copia de Crm_Sistema · deudores: {res['deudores']} (sin documento: {sin_doc})")

    # 4. Teléfonos de esos deudores
    ini = _ahora()
    tel_filas, omitidos = [], 0
    for i in range(0, len(ids), LOTE_IDS):
        en, p = lista_params("d", ids[i:i + LOTE_IDS])
        te = leer_crm_sistema(motor_crm_sx, f"""
            SELECT t.idTelefono, t.Deudor_id, t.numero, t.TipoCtoBusqueda, t.Origen_id, t.ProveedorOrigen_id, t.OperadorTelfOrigen_id,
                   t.plan_regulador, t.Timbra, t.ValidoCall, t.NroGest_CallTel, t.Mejor_ges_id, t.activo, t.eliminado, t.fecha_registro
            FROM telefono t WHERE t.Deudor_id IN ({en})""", p)
        for r in te.itertuples():
            num = _txt(r.numero)
            if num is None or len(num) > 11 or _ent(r.idTelefono) is None:
                omitidos += 1
                continue
            tel_filas.append({
                "crm_sx": CRM_SX, "telefono_id": _ent(r.idTelefono), "deudor_id": _ent(r.Deudor_id), "numero": num, "numero_norm": numero_norm(num),
                "tipo_cto_busqueda": _ent(r.TipoCtoBusqueda), "origen_id": _ent(r.Origen_id), "proveedor_origen_id": _ent(r.ProveedorOrigen_id),
                "operador_origen_id": _ent(r.OperadorTelfOrigen_id), "plan_regulador": (_txt(r.plan_regulador) or None) and str(r.plan_regulador)[:40],
                "observacion_cat": None, "timbra": _ent(r.Timbra), "valido_call": _ent(r.ValidoCall), "nro_gest_calltel": _ent(r.NroGest_CallTel),
                "mejor_gestion_id": _ent(r.Mejor_ges_id), "activo": _ent(r.activo), "eliminado": _ent(r.eliminado),
                "fecha_registro": _fechahora(r.fecha_registro), "copiado_en": ahora})
    with motor_ht.begin() as con:
        res["telefonos"] = _upsert(con, "crm_telefono", list(tel_filas[0]) if tel_filas else [], tel_filas, {"crm_sx", "telefono_id"})
        _control(con, "telefono", res["telefonos"], "OK", ini, f"omitidos (sin número o más de 11 caracteres): {omitidos}" if omitidos else None)
    res["telefonos_omitidos"] = omitidos
    log(f"Copia de Crm_Sistema · teléfonos: {res['telefonos']} (omitidos: {omitidos})")
    return res
