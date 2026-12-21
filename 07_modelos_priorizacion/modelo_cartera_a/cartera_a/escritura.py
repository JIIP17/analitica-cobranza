# -*- coding: utf-8 -*-
"""
Escritura de puntajes en MySQL (tabla `scoring_cod_ax`). APAGADA: solo corre con `--escribir-mysql` y con
`CARTERA_A_PERMITIR_ESCRITURA=si` en el .env, con credenciales de escritura propias (DB_WRITE_*). Escribir en una base
requiere la autorización de Analista (ANALISIS-010). Solo agrega filas; nunca borra ni actualiza. La tabla la crea quien Analista
indique con `sql/crear_scoring_cod_ax.sql`.
"""
import os
from urllib.parse import quote_plus

import pandas as pd
from sqlalchemy import create_engine, text

COLS = ["fecha_corte", "campana_id", "deudor_id", "grupo", "prioridad", "posicion", "tipo_puntaje", "puntaje",
        "probabilidad_pago", "ya_pago_mes", "version_codigo", "modelo_sha"]


def permitida():
    return os.getenv("CARTERA_A_PERMITIR_ESCRITURA", "no").strip().lower() == "si"


def escribir_mysql(lista, campana, corte):
    if not permitida():
        raise PermissionError("Escritura apagada: falta CARTERA_A_PERMITIR_ESCRITURA=si (requiere la autorización de Analista)")
    req = lambda n: os.environ[n]
    url = (f"mysql+pymysql://{quote_plus(req('DB_WRITE_USER'))}:{quote_plus(req('DB_WRITE_PASSWORD'))}@{req('DB_WRITE_HOST')}:"
           f"{os.getenv('DB_WRITE_PORT', '3306')}/{req('DB_WRITE_NAME')}?charset=utf8mb4")
    motor = create_engine(url, pool_pre_ping=True)
    with motor.begin() as con:
        ya = con.execute(text("SELECT COUNT(*) FROM scoring_cod_ax WHERE fecha_corte = :f AND campana_id = :c"),
                         {"f": pd.Timestamp(corte).strftime("%Y-%m-%d %H:%M:%S"), "c": int(campana)}).scalar()
        if ya:
            return f"scoring_cod_ax ya tenía {ya} filas de esa noche: no se escribió de nuevo"
        lista[COLS].to_sql("scoring_cod_ax", con, if_exists="append", index=False)
    return f"scoring_cod_ax: {len(lista)} filas agregadas"


# ───────────────────────────── ANALISIS-012: prioridad y Score en obligacion (cartera 57, campaña vigente)
# Usuario propio `cartera_a_escritura` (Analista, 2026-10-20): SELECT en campana; en obligacion SELECT de Campana_id,
# Deudor_id, eliminado, prioridad, Score y UPDATE solo de prioridad y Score. Credenciales en el .env
# (DB_ESCRITURA_USER / DB_ESCRITURA_PASSWORD). DB_ESCRITURA_HOST = servidor principal (el DB_HOST de lectura es una
# réplica de solo lectura: error 1290); si falta, usa DB_HOST. Se activa con
# CARTERA_A_ESCRIBIR_OBLIGACION=si y la opción --escribir-obligacion.
import re

from . import config as C


def motor_escritura_obligacion():
    if os.getenv("CARTERA_A_ESCRIBIR_OBLIGACION", "no").strip().lower() != "si":
        raise PermissionError("Escritura en obligacion apagada: falta CARTERA_A_ESCRIBIR_OBLIGACION=si en el .env")
    req = lambda n: os.environ.get(n) or (_ for _ in ()).throw(RuntimeError(f"Falta la variable {n} en el .env"))
    url = (f"mysql+pymysql://{quote_plus(req('DB_ESCRITURA_USER'))}:{quote_plus(req('DB_ESCRITURA_PASSWORD'))}@"
           f"{os.getenv('DB_ESCRITURA_HOST') or req('DB_HOST')}:{os.getenv('DB_ESCRITURA_PORT') or os.getenv('DB_PORT', '3306')}/"
           f"{os.getenv('DB_NAME', 'bd_crm')}?charset=utf8mb4")
    return create_engine(url, pool_pre_ping=True)


_PROHIBIDAS_ESC = re.compile(r"\b(insert|delete|drop|create|alter|truncate|replace|grant|revoke|call|load|lock)\b", re.I)


def _ejecutar(con, sql, params):
    """Solo deja pasar UPDATE de obligacion (prioridad/Score) filtrado por la campaña :c."""
    s = " ".join(sql.split())
    if not (s.startswith("UPDATE obligacion SET prioridad = ") and " WHERE Campana_id = :c" in s) or _PROHIBIDAS_ESC.search(s) \
            or ";" in s:
        raise PermissionError("Sentencia rechazada: solo se permite actualizar prioridad/Score de la campaña indicada")
    return con.execute(text(sql), params).rowcount


def valores_obligacion(lista):
    """Una fila por deudor: prioridad (P1–P4 o PAGO_EN_EL_MES) y Score = 100 para el primero de la lista y baja hasta
    ~0 para el último (posición convertida a escala 0–100, dos decimales). Los que ya pagaron van sin Score."""
    x = lista[["deudor_id", "prioridad", "posicion"]].copy()
    x = x[x.prioridad.isin(C.ETIQUETAS_OBLIGACION)].drop_duplicates("deudor_id")
    pos = pd.to_numeric(x.posicion, errors="coerce")
    n = int(pos.notna().sum())
    x["score"] = (100 * (1 - (pos - 1) / max(n, 1))).round(2).map(lambda v: None if pd.isna(v) else f"{v:.2f}")
    x["deudor_id"] = x.deudor_id.astype(int)
    return x


def escribir_obligacion(lista, campana, dir_noche, motor_lect, motor_esc=None, leer=None, lote=500):
    """Respaldo → limpia la campaña → escribe por lotes → verifica. Si algo falla, restaura prioridad/Score desde el
    respaldo (obligacion es MyISAM: el rollback no deshace nada; Agente_Ejecutor, 22-oct). Devuelve un resumen para result.json."""
    if leer is None:
        from .bd import leer_sql as leer
    cid = int(campana)
    cart = leer(motor_lect, "SELECT Cartera_id FROM campana WHERE idCampana = :c", {"c": cid})
    if cart.empty or str(cart.iloc[0, 0]).split(".")[0] != str(C.CARTERA):
        raise PermissionError(f"La campaña {cid} no es de la cartera {C.CARTERA}: no se escribe nada")
    x = valores_obligacion(lista)
    # Respaldo de lo que había antes (con el usuario de lectura)
    resp = leer(motor_lect, "SELECT idObligacion, Deudor_id, eliminado, prioridad, Score FROM obligacion WHERE Campana_id = :c",
                {"c": cid})
    ruta_resp = os.path.join(dir_noche, f"respaldo_obligacion_{cid}_{pd.Timestamp.now():%Y%m%d_%H%M%S}.csv")
    resp.to_csv(ruta_resp, index=False, encoding="utf-8-sig")
    # leer_sql trae todo como texto: un NULL llega como «None»
    previos = int(resp.prioridad.map(lambda v: v is not None and str(v).strip() not in ("", "None", "nan")).sum())
    motor_esc = motor_esc or motor_escritura_obligacion()
    filas = 0
    try:
        _escribir_y_verificar(motor_esc, cid, x, lote)
    except Exception as e:
        # obligacion es MyISAM (Agente_Ejecutor, 22-oct): el ROLLBACK no deshace nada. Se restaura a mano desde el respaldo.
        try:
            with motor_esc.begin() as con:
                n, irreg = _restaurar(con, cid, resp, lote)
        except Exception as e2:
            raise RuntimeError(f"{e} · RESTAURACIÓN FALLIDA ({e2}): restaurar prioridad/Score a mano desde "
                               f"{os.path.basename(ruta_resp)}") from e
        raise RuntimeError(f"{e} · obligacion es MyISAM (sin rollback): se restauró desde {os.path.basename(ruta_resp)} "
                           f"({n} filas; {irreg} deudores con valores distintos entre operaciones)") from e
    filas, esperado, obtenido = _ULTIMO["filas"], _ULTIMO["esperado"], _ULTIMO["obtenido"]
    return {"campana": cid, "filas_actualizadas": filas, "filas_con_prioridad_antes": previos,
            "clientes_por_prioridad": esperado, "clientes_sin_prioridad": obtenido.get("", 0), "respaldo": os.path.basename(ruta_resp)}


_ULTIMO = {}


def _escribir_y_verificar(motor_esc, cid, x, lote):
    filas = 0
    with motor_esc.begin() as con:
        _ejecutar(con, "UPDATE obligacion SET prioridad = NULL, Score = NULL WHERE Campana_id = :c", {"c": cid})
        for p, grp in x.groupby("prioridad"):
            ids, sc = grp.deudor_id.tolist(), grp.score.tolist()
            for i in range(0, len(ids), lote):
                params, whens, inn = {"c": cid, "p": p}, [], []
                for j, (d, s) in enumerate(zip(ids[i:i + lote], sc[i:i + lote])):
                    params[f"d{j}"], params[f"s{j}"] = int(d), s
                    whens.append(f"WHEN :d{j} THEN :s{j}")
                    inn.append(f":d{j}")
                filas += _ejecutar(con, f"UPDATE obligacion SET prioridad = :p, Score = CASE Deudor_id {' '.join(whens)} END "
                                        f"WHERE Campana_id = :c AND eliminado = 0 AND Deudor_id IN ({', '.join(inn)})", params)
        ver = con.execute(text("SELECT prioridad, COUNT(DISTINCT Deudor_id) FROM obligacion WHERE Campana_id = :c AND eliminado = 0 "
                               "GROUP BY prioridad"), {"c": cid}).fetchall()
        obtenido = {("" if k is None else str(k)): int(v) for k, v in ver}
        esperado = {k: int(v) for k, v in x.prioridad.value_counts().items()}
        dif = {k: (v, obtenido.get(k, 0)) for k, v in esperado.items() if obtenido.get(k, 0) != v}
        if dif:
            raise RuntimeError(f"La verificación no cuadra (esperado, obtenido): {dif}")
    _ULTIMO.update(filas=filas, esperado=esperado, obtenido=obtenido)


def _restaurar(con, cid, resp, lote):
    """Deja prioridad/Score como estaban antes (respaldo leído al inicio). Por Deudor_id y eliminado, porque el usuario
    de escritura no tiene permiso sobre idObligacion."""
    nulo = lambda v: v is None or str(v).strip() in ("", "None", "nan", "NaN")
    r = pd.DataFrame({"d": resp.Deudor_id.map(lambda v: int(float(v))),
                      "e": resp.eliminado.map(lambda v: 0 if nulo(v) else int(float(v))),
                      "p": resp.prioridad.map(lambda v: None if nulo(v) else str(v)),
                      "s": resp.Score.map(lambda v: None if nulo(v) else str(v))})
    g = r.groupby(["d", "e"]).agg(p=("p", "first"), s=("s", "first"), np_=("p", "nunique"), ns=("s", "nunique")).reset_index()
    irreg = int(((g.np_ > 1) | (g.ns > 1)).sum())
    _ejecutar(con, "UPDATE obligacion SET prioridad = NULL, Score = NULL WHERE Campana_id = :c", {"c": cid})
    g = g[g.p.notna() | g.s.notna()]
    n = 0
    for e, ge in g.groupby("e"):
        filas = list(ge[["d", "p", "s"]].itertuples(index=False))
        for i in range(0, len(filas), lote):
            params, wp, ws, inn = {"c": cid, "e": int(e)}, [], [], []
            for j, (d, p, s) in enumerate(filas[i:i + lote]):
                params[f"d{j}"], params[f"p{j}"], params[f"s{j}"] = int(d), p, s
                wp.append(f"WHEN :d{j} THEN :p{j}"); ws.append(f"WHEN :d{j} THEN :s{j}"); inn.append(f":d{j}")
            n += _ejecutar(con, f"UPDATE obligacion SET prioridad = CASE Deudor_id {' '.join(wp)} END, "
                                f"Score = CASE Deudor_id {' '.join(ws)} END "
                                f"WHERE Campana_id = :c AND eliminado = :e AND Deudor_id IN ({', '.join(inn)})", params)
    return n, irreg
