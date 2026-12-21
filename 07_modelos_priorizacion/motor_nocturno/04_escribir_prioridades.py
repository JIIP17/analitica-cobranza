# =============================================================================
# 04_escribir_prioridades.py — prioridad y Score del motor en Crm_Sistema (TAREA-067, fase 1)
# -----------------------------------------------------------------------------
# Analista (2026-11-03): «quisiera poner las prioridades de CARTERA_B y Cartera_C ya directamente también en Crm_Sistema para ya no
# estar haciéndolas manualmente … yo soy el que usa y mira esa columna … ahora que lo comparta para todo el área de
# data». Lo corre correr_prioridades_noche.py después de 00_motor_priorizacion.py y 03_scoring_telefonos.py.
#
# Qué escribe en obligacion (campaña vigente de la cartera), por deudor (todas sus obligaciones igual):
#   prioridad = P1, P2, P3 o P4 del motor (Cuadrante_Cobranza); PAGO_EN_EL_MES si ya pagó en el mes (Pagos.csv del
#               día); vacío si el motor no lo trae.
#   Score     = 100 para el primero y baja hasta ~0 para el último, en el orden del motor: seguimiento primero (negociación
#               activa o alarma) y luego valor_negociacion. Texto con dos decimales, como Cartera_A. Sin Score si pagó.
# Mismo esquema seguro que Cartera_A (app_modelo_cartera_a\cartera_a\escritura.py, ANALISIS-012):
#   1. solo si la cartera tiene UNA campaña vigente que empezó en este mes y el scoring del motor es de hoy;
#   2. respaldo de prioridad/Score de la campaña (CSV en la carpeta del día) antes de tocar nada (TAREA-079: se borra si
#      la escritura y la verificación salen bien; la vista previa solo se deja en seco);
#   3. solo UPDATE de prioridad y Score de esa campaña (se rechaza cualquier otra sentencia);
#   4. por lotes; con --pausa (de día) espera entre lotes para no frenar Crm_Sistema (obligacion es MyISAM: cada UPDATE
#      bloquea la tabla mientras dura);
#   5. verifica los conteos por prioridad; si algo falla, restaura desde el respaldo.
# Usuario de escritura y llaves en el .env junto a los scripts: DB_ESCRITURA_USER, DB_ESCRITURA_PASSWORD,
# DB_ESCRITURA_HOST (servidor principal; el DB_HOST de lectura es réplica), DB_ESCRITURA_PORT y
# EMPRESA_ESCRIBIR_PRIORIDADES=si. Sin esa última, corre en seco: arma todo y deja la vista previa, sin escribir.
#
# Uso: python 04_escribir_prioridades.py CARTERA_C [CARTERA_B] [--pausa 0.2] [--seco]
# Códigos: 0 ok · 1 error · 3 no hay qué escribir (sin campaña única del mes o scoring viejo) · 6 falló la escritura
#          (se restauró) · 7 falló la escritura y también la restauración (ver el respaldo).
# =============================================================================
import argparse
import glob
import json
import os
import re
import sys
import time
from datetime import datetime
from urllib.parse import quote_plus

import pandas as pd

try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
except Exception:
    pass

import cartera_config as cfgmod

LOTE = 500
HORAS_SCORING_VALIDO = 12                 # el scoring del motor debe tener menos de 12 h
VENTANA_SUPERVISOR = ((16, 25), (16, 45))      # Supervisor lee obligacion a las 16:35 (Cartera_A): no se escribe en ese rato
ETIQUETAS = {v: k for k, v in cfgmod.CUADRANTES.items()}   # "P1" -> "P1" (TAREA-083)
# TAREA-083: un scoring armado con los textos de antes ("Prioridad 1: ...") se sigue entendiendo
ETIQUETAS.update({v: k for k, v in getattr(cfgmod, "CUADRANTES_ANTES", {}).items()})
PREFIJO_CARPETA = {"CARTERA_C": "19", "CARTERA_B": "50"}


class NoHayQueEscribir(Exception):
    pass


def log(*a):
    print(f"[{datetime.now():%Y-%m-%d %H:%M:%S}]", *a, flush=True)


# ----------------------------------------------------------------------------- motores
def motor_lectura():
    from db_config import get_engine
    return get_engine()


def motor_escritura():
    from sqlalchemy import create_engine
    req = lambda n: os.environ.get(n) or (_ for _ in ()).throw(RuntimeError(f"Falta la variable {n} en el .env"))
    url = (f"mysql+pymysql://{quote_plus(req('DB_ESCRITURA_USER'))}:{quote_plus(req('DB_ESCRITURA_PASSWORD'))}@"
           f"{os.getenv('DB_ESCRITURA_HOST') or req('DB_HOST')}:{os.getenv('DB_ESCRITURA_PORT') or os.getenv('DB_PORT', '3306')}/"
           f"{os.getenv('DB_NAME', 'bd_crm')}?charset=utf8mb4")
    return create_engine(url, pool_pre_ping=True)


def leer(motor, sql, params):
    from sqlalchemy import text
    with motor.connect() as con:
        return pd.read_sql(text(sql), con, params=params)


_PROHIBIDAS = re.compile(r"\b(insert|delete|drop|create|alter|truncate|replace|grant|revoke|call|load|lock)\b", re.I)


def ejecutar(con, sql, params):
    """Solo deja pasar UPDATE de prioridad/Score de obligacion filtrado por la campaña :c."""
    from sqlalchemy import text
    s = " ".join(sql.split())
    if not (s.startswith("UPDATE obligacion SET prioridad = ") and " WHERE Campana_id = :c AND eliminado = 0 AND Deudor_id IN (" in s) \
            or _PROHIBIDAS.search(s) or ";" in s:
        raise PermissionError("Sentencia rechazada: solo se permite actualizar prioridad/Score de la campaña indicada")
    return con.execute(text(sql), params).rowcount


# ----------------------------------------------------------------------------- datos
def campana_del_mes(motor, id_cartera, hoy):
    df = leer(motor, "SELECT idCampana, nombre, fecha_inicio, fecha_fin FROM campana "
                     "WHERE Cartera_id = :k AND activo = 1 AND eliminado = 0", {"k": int(id_cartera)})
    if len(df) != 1:
        raise NoHayQueEscribir(f"la cartera {id_cartera} tiene {len(df)} campañas vigentes (debe ser 1)")
    ini = pd.Timestamp(df.fecha_inicio.iloc[0])
    if (ini.year, ini.month) != (hoy.year, hoy.month):
        raise NoHayQueEscribir(f"la campaña vigente {int(df.idCampana.iloc[0])} empezó el {ini:%Y-%m-%d}, no en este mes")
    return int(df.idCampana.iloc[0]), str(df.nombre.iloc[0])


def obligaciones_vivas(motor, campana):
    return leer(motor, "SELECT o.idObligacion, o.Deudor_id, d.documento FROM obligacion o "
                       "INNER JOIN deudor d ON d.idDeudor = o.Deudor_id "
                       "WHERE o.Campana_id = :c AND o.activo = 1 AND o.eliminado = 0 AND IFNULL(o.retirado, 0) = 0",
                {"c": campana})


def respaldo_actual(motor, campana):
    return leer(motor, "SELECT idObligacion, Deudor_id, prioridad, Score FROM obligacion "
                       "WHERE Campana_id = :c AND eliminado = 0", {"c": campana})


def carpeta_del_dia(cfg, nombre, hoy):
    patron = os.path.join(cfg["dir"], "ESTRATEGIA_DIARIA", f"{hoy:%Y-%m}",
                          f"Estrategia {hoy:%d-%m} ({PREFIJO_CARPETA.get(nombre, cfg.get('id_cartera'))}-*)")
    hits = sorted(glob.glob(patron))
    return hits[-1] if hits else None


def docs_que_pagaron(carpeta):
    p = os.path.join(carpeta, "Pagos.csv") if carpeta else None
    if not p or not os.path.isfile(p):
        return set()
    df = pd.read_csv(p, dtype=str, encoding="utf-8-sig")
    col = next((c for c in df.columns if c.strip().lower() in ("documento", "doc")), None)
    return set(df[col].dropna().astype(str).str.strip()) if col else set()


def valores(scoring, vivas, pagaron):
    """Una fila por deudor vivo de la campaña: (Deudor_id, prioridad, score). Se escribe por Deudor_id, igual que
    Cartera_A: el usuario de escritura solo puede leer Campana_id, Deudor_id, eliminado, prioridad y Score."""
    s = scoring.copy()
    s["Doc_Cartera"] = s["Doc_Cartera"].astype(str).str.strip()
    s["prioridad"] = s["Cuadrante_Cobranza"].map(ETIQUETAS)
    if s["prioridad"].isna().any():
        raise RuntimeError(f"Cuadrante_Cobranza con textos desconocidos: {sorted(s.loc[s.prioridad.isna(), 'Cuadrante_Cobranza'].astype(str).unique())[:5]}")
    s = s.drop_duplicates("Doc_Cartera")
    s["pago"] = s["Doc_Cartera"].isin(pagaron)
    act = s[~s.pago].copy()
    act["_seg"] = pd.to_numeric(act["En_Seguimiento"], errors="coerce").fillna(0)
    act["_val"] = pd.to_numeric(act["valor_negociacion"], errors="coerce").fillna(0)
    act["_pn"] = pd.to_numeric(act.get("p_negociacion", 0), errors="coerce").fillna(0)
    act = act.sort_values(["_seg", "_val", "_pn", "Doc_Cartera"], ascending=[False, False, False, True], kind="mergesort")
    n = len(act)
    act["score"] = [f"{100 * (1 - i / max(n, 1)):.2f}" for i in range(n)]
    pag = s[s.pago].assign(prioridad="PAGO_EN_EL_MES", score=None)
    por_doc = pd.concat([act[["Doc_Cartera", "prioridad", "score"]], pag[["Doc_Cartera", "prioridad", "score"]]])
    v = vivas.copy()
    v["documento"] = v["documento"].astype(str).str.strip()
    # Pagó en el mes pero el motor no lo trae: igual va como PAGO_EN_EL_MES
    sin_motor_pago = v[~v.documento.isin(por_doc.Doc_Cartera) & v.documento.isin(pagaron)][["documento"]].drop_duplicates()
    por_doc = pd.concat([por_doc, sin_motor_pago.rename(columns={"documento": "Doc_Cartera"}).assign(prioridad="PAGO_EN_EL_MES", score=None)])
    out = v.merge(por_doc.drop_duplicates("Doc_Cartera"), left_on="documento", right_on="Doc_Cartera", how="inner")
    out = out.drop_duplicates("Deudor_id")
    return out[["Deudor_id", "prioridad", "score"]].astype({"Deudor_id": int}).reset_index(drop=True)


# ----------------------------------------------------------------------------- escritura
def _sentencia(n):
    whens_p = " ".join(f"WHEN :d{j} THEN :p{j}" for j in range(n))
    whens_s = " ".join(f"WHEN :d{j} THEN :s{j}" for j in range(n))
    ins = ", ".join(f":d{j}" for j in range(n))
    return (f"UPDATE obligacion SET prioridad = CASE Deudor_id {whens_p} END, "
            f"Score = CASE Deudor_id {whens_s} END WHERE Campana_id = :c AND eliminado = 0 AND Deudor_id IN ({ins})")


def _por_lotes(con, campana, filas, pausa, lote=LOTE):
    """filas: lista de (Deudor_id, prioridad, score). Devuelve filas (obligaciones) actualizadas."""
    total = 0
    for i in range(0, len(filas), lote):
        parte = filas[i:i + lote]
        params = {"c": campana}
        for j, (o, p, s) in enumerate(parte):
            params[f"d{j}"], params[f"p{j}"], params[f"s{j}"] = int(o), p, s
        total += ejecutar(con, _sentencia(len(parte)), params)
        if pausa:
            time.sleep(pausa)
    return total


def _nulo(v):
    """None si el valor es vacío (None, NaN, NA o texto vacío); si no, el texto."""
    try:
        if v is None or pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    t = str(v).strip()
    return None if t in ("", "None", "nan", "<NA>") else t


def escribir(motor_esc, campana, nuevos, respaldo, pausa):
    """Escribe los valores nuevos y deja vacíos los deudores que tenían valor y ya no lo tienen."""
    nuevos_ids = set(nuevos.Deudor_id)
    con_valor = respaldo[respaldo.prioridad.map(_nulo).notna() | respaldo.Score.map(_nulo).notna()]
    limpiar = [(int(d), None, None) for d in sorted(set(con_valor.Deudor_id.astype(int)) - nuevos_ids)]
    filas = [(int(r.Deudor_id), r.prioridad, _nulo(r.score)) for r in nuevos.itertuples(index=False)]
    with motor_esc.begin() as con:
        n = _por_lotes(con, campana, filas, pausa) + _por_lotes(con, campana, limpiar, pausa)
    return n, len(limpiar)


def verificar(motor, campana, nuevos):
    """Lee lo escrito con el usuario de escritura (servidor principal: la réplica de lectura puede ir atrasada)."""
    df = leer(motor, "SELECT Deudor_id, prioridad, Score FROM obligacion WHERE Campana_id = :c AND eliminado = 0",
              {"c": campana})
    m = nuevos.merge(df, on="Deudor_id", how="left")
    return sum(1 for p1, s1, p2, s2 in zip(m.prioridad_x, m.score, m.prioridad_y, m.Score)
               if _nulo(p1) != _nulo(p2) or _nulo(s1) != _nulo(s2))


def restaurar(motor_esc, campana, respaldo, pausa):
    """Vuelve prioridad/Score por deudor a lo del respaldo (si un deudor tenía valores distintos en sus obligaciones,
    toma el de la primera; se avisa cuántos)."""
    r1 = respaldo.drop_duplicates("Deudor_id")
    distintos = int(respaldo.groupby("Deudor_id")[["prioridad", "Score"]].nunique(dropna=False).max(axis=1).gt(1).sum())
    if distintos:
        log(f"   [Aviso] {distintos} deudores tenían valores distintos entre sus obligaciones: se restaura el de la primera.")
    filas = [(int(r.Deudor_id), _nulo(r.prioridad), _nulo(r.Score)) for r in r1.itertuples(index=False)]
    with motor_esc.begin() as con:
        return _por_lotes(con, campana, filas, pausa)


def fecha_noche():
    """TAREA-070: con EMPRESA_FECHA_NOCHE (corrida nocturna) la carpeta del día y la campaña del mes son las de esa noche."""
    f = (os.environ.get("EMPRESA_FECHA_NOCHE") or "").strip()
    return datetime.strptime(f, "%Y-%m-%d") if f else None


def esperar_ventana_supervisor(ahora=None, dormir=time.sleep):
    ahora = ahora or datetime.now()
    (h1, m1), (h2, m2) = VENTANA_SUPERVISOR
    ini, fin = ahora.replace(hour=h1, minute=m1, second=0), ahora.replace(hour=h2, minute=m2, second=0)
    if ini <= ahora < fin:
        log(f"Son las {ahora:%H:%M}: Supervisor lee la base a las 16:35. Se espera hasta las {fin:%H:%M} para escribir.")
        dormir((fin - ahora).total_seconds())


# ----------------------------------------------------------------------------- cartera
def borrar_respaldo(p_resp):
    """TAREA-079: borra el respaldo de una escritura que salió bien y verificada. Devuelve el texto para el registro.
    Si no se puede borrar (p. ej. OneDrive lo tiene tomado), lo deja y avisa: no es un error."""
    try:
        os.remove(p_resp)
        return "borrado (escritura verificada)"
    except OSError as e:
        return f"{os.path.basename(p_resp)} (no se pudo borrar: {e})"


def correr_cartera(nombre, pausa, seco, hoy=None, lectura=None, escritura=None):
    hoy = hoy or datetime.now()
    cfg = cfgmod.CARTERAS[nombre]
    lectura = lectura or motor_lectura()
    p_scoring = os.path.join(cfg["dir"], f"scoring_motor_{nombre}.csv")
    if not os.path.isfile(p_scoring):
        raise NoHayQueEscribir(f"no existe {p_scoring} (¿corrió el motor?)")
    edad_h = (time.time() - os.path.getmtime(p_scoring)) / 3600
    if edad_h > HORAS_SCORING_VALIDO:
        raise NoHayQueEscribir(f"el scoring del motor tiene {edad_h:.0f} h (máximo {HORAS_SCORING_VALIDO} h): no se escribe uno viejo")
    campana, nombre_camp = campana_del_mes(lectura, cfg["id_cartera"], hoy)
    carpeta = carpeta_del_dia(cfg, nombre, hoy)
    scoring = pd.read_csv(p_scoring, dtype=str, encoding="utf-8-sig")
    vivas = obligaciones_vivas(lectura, campana)
    pagaron = docs_que_pagaron(carpeta)
    nuevos = valores(scoring, vivas, pagaron)
    conteo = nuevos.prioridad.value_counts().to_dict()
    log(f"{nombre} · campaña {campana} ({nombre_camp}) · {len(vivas):,} obligaciones vivas · "
        f"{len(nuevos):,} deudores con valor · por prioridad {conteo} · pagaron {len(pagaron):,} (Pagos.csv)")
    destino = carpeta or cfg["dir"]
    # Hora real (TAREA-072): con la fecha de la noche salía _000000 y una 2.ª escritura de la misma noche pisaba el respaldo.
    marca = f"{datetime.now():%Y%m%d_%H%M%S}"
    # TAREA-079 (Analista 2026-11-06: «la menor cantidad de archivos basura posible, para no saturar de data la nube»): la vista
    # previa solo en seco (para revisar); en la noche lo escrito queda en la BD y en la foto del día siguiente.
    if seco:
        nuevos.to_csv(os.path.join(destino, f"prioridades_a_escribir_{campana}_{marca}.csv"), index=False, encoding="utf-8-sig")
    resumen = {"cartera": nombre, "campana": campana, "obligaciones_vivas": int(len(vivas)), "deudores_con_valor": int(len(nuevos)),
               "deudores_por_prioridad": conteo, "seco": bool(seco), "inicio": hoy.isoformat(timespec="seconds")}
    if seco:
        log(f"{nombre}: EN SECO (falta EMPRESA_ESCRIBIR_PRIORIDADES=si o se pidió --seco): no se escribe nada.")
        return resumen
    respaldo = respaldo_actual(lectura, campana)
    p_resp = os.path.join(destino, f"respaldo_obligacion_{campana}_{marca}.csv")
    respaldo.to_csv(p_resp, index=False, encoding="utf-8-sig")
    escritura = escritura or motor_escritura()
    esperar_ventana_supervisor()
    t0 = time.perf_counter()
    try:
        filas, limpiadas = escribir(escritura, campana, nuevos, respaldo, pausa)
        mal = verificar(escritura, campana, nuevos)
        if mal:
            raise RuntimeError(f"la verificación encontró {mal} obligaciones con valores distintos de los escritos")
    except Exception as e:
        log(f"{nombre}: FALLÓ la escritura ({e}). Se restaura desde {os.path.basename(p_resp)}...")
        try:
            restaurar(escritura, campana, respaldo, pausa)
        except Exception as e2:
            raise SystemExit(7) from RuntimeError(f"restauración fallida ({e2}); restaurar a mano desde {p_resp}")
        raise SystemExit(6) from e
    # TAREA-079: el respaldo solo sirve mientras se escribe (si la vuelta atrás automática fallara). Escritura y verificación
    # OK -> se borra; si algo falla, se queda (arriba). Lo de antes también está en la foto del día (se arma antes del 04).
    resp_txt = borrar_respaldo(p_resp)
    resumen.update(filas_actualizadas=int(filas), limpiadas=int(limpiadas), segundos=round(time.perf_counter() - t0, 1),
                   respaldo=resp_txt)
    with open(os.path.join(destino, f"escritura_prioridades_{campana}.json"), "w", encoding="utf-8") as fh:
        json.dump(resumen, fh, ensure_ascii=False, indent=1)
    log(f"{nombre}: obligacion actualizada (campaña {campana}) · {filas:,} filas · {limpiadas:,} limpiadas · "
        f"{resumen['segundos']} s · respaldo {resp_txt}")
    return resumen


def main(argv=None):
    for f in (sys.stdout, sys.stderr):
        try:
            f.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="Escribe en Crm_Sistema la prioridad y el Score del motor (19 y 50).")
    ap.add_argument("carteras", nargs="+", help="CARTERA_C y/o CARTERA_B (nombres de cartera_config)")
    ap.add_argument("--pausa", type=float, default=0.0, help="segundos entre lotes (de día, para no frenar Crm_Sistema)")
    ap.add_argument("--seco", action="store_true", help="arma todo y deja la vista previa, sin escribir")
    ap.add_argument("--revisar-campana", action="store_true",
                    help="solo revisa que haya UNA campaña vigente del mes de la noche (0 sí, 3 no); no lee ni escribe nada más")
    a = ap.parse_args(argv)
    if a.revisar_campana:      # TAREA-070 r2: la corrida nocturna lo llama antes de master_strategy
        hoy = fecha_noche() or datetime.now()
        codigo = 0
        for nombre in [c.strip().upper() for c in a.carteras]:
            try:
                camp, nom = campana_del_mes(motor_lectura(), cfgmod.CARTERAS[nombre]["id_cartera"], hoy)
                log(f"{nombre}: campaña del mes {hoy:%Y-%m}: {camp} ({nom})")
            except NoHayQueEscribir as e:
                log(f"{nombre}: SIN CAMPAÑA DEL MES {hoy:%Y-%m}: {e}")
                codigo = 3
        return codigo
    seco = a.seco or os.getenv("EMPRESA_ESCRIBIR_PRIORIDADES", "no").strip().lower() != "si"
    codigo = 0
    for nombre in [c.strip().upper() for c in a.carteras]:
        if nombre not in cfgmod.CARTERAS or nombre not in PREFIJO_CARPETA:
            log(f"[Error] Cartera no válida para escribir: {nombre} (solo {', '.join(PREFIJO_CARPETA)})")
            codigo = max(codigo, 1)
            continue
        try:
            correr_cartera(nombre, a.pausa, seco, hoy=fecha_noche())
        except NoHayQueEscribir as e:
            log(f"{nombre}: no se escribe nada: {e}")
            codigo = max(codigo, 3)
        except SystemExit as e:
            log(f"{nombre}: {e.__cause__}")
            codigo = max(codigo, int(e.code))
        except Exception as e:
            import traceback
            traceback.print_exc()
            log(f"{nombre}: error: {e}")
            codigo = max(codigo, 1)
    return codigo


if __name__ == "__main__":
    sys.exit(main())
